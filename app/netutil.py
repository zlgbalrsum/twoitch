"""LLM·TTS 통신 공용 도우미: 글자 해독, 즉시 취소, 사람이 읽을 오류 설명."""

from __future__ import annotations

import codecs
import json
import re
import socket
import threading
from typing import Any, Callable, Iterator

import requests
from requests.adapters import HTTPAdapter
from urllib3 import HTTPConnectionPool, HTTPSConnectionPool

from .config import is_local_url

_CANCEL_POLL_SEC = 0.1
_MAX_IDLE_WORKERS = 4


def response_text(resp: Any) -> str:
    """응답 본문을 UTF-8 우선으로 해독합니다.

    requests는 charset이 없는 text/* 응답을 ISO-8859-1로 읽어 한글이 깨지므로 .text를 바로 쓰지 않습니다.
    """
    raw = getattr(resp, "content", None)
    if isinstance(raw, (bytes, bytearray)) and raw:
        data = bytes(raw)
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            pass
        declared = getattr(resp, "encoding", None)
        for enc in (declared, "cp949"):
            if not isinstance(enc, str) or enc.lower() in ("iso-8859-1", "latin-1"):
                continue
            try:
                codecs.lookup(enc)
                return data.decode(enc)
            except (LookupError, UnicodeDecodeError):
                continue
        return data.decode("utf-8", errors="replace")
    text = getattr(resp, "text", None)
    return text if isinstance(text, str) else ""


def response_json(resp: Any) -> Any:
    """JSON 본문을 읽습니다. charset 없이 text/plain 으로 온 한글도 깨지지 않게 UTF-8 로 해독합니다."""
    if isinstance(getattr(resp, "content", None), (bytes, bytearray)) and resp.content:
        return json.loads(response_text(resp))
    return resp.json()


# --- 즉시 취소 ---
class CancelledCall(Exception):
    """사용자가 취소해 응답을 기다리지 않고 빠져나왔음을 알리는 내부 신호."""


class _Task:
    def __init__(self, fn: Callable[[], Any], on_abandoned: Callable[[Any], None]) -> None:
        self.fn = fn
        self._on_abandoned = on_abandoned
        self.done = threading.Event()
        self._lock = threading.Lock()
        self._abandoned = False
        self.conn: Any = None
        self.result: Any = None
        self.error: BaseException | None = None

    def finish(self, result: Any, error: BaseException | None) -> None:
        with self._lock:
            abandoned = self._abandoned
            if not abandoned:
                self.result, self.error = result, error
                self.done.set()
        if abandoned:
            try:
                self._on_abandoned(result)
            except Exception:
                pass

    def abandon(self) -> bool:
        """아직 안 끝났으면 결과를 버리기로 표시합니다. 이미 끝났으면 False를 반환합니다."""
        with self._lock:
            if self.done.is_set():
                return False
            self._abandoned = True
        _shutdown_socket(getattr(self.conn, "sock", None))
        return True

    def attach(self, conn: Any) -> None:
        """지금 쓰는 연결을 기억합니다. 이미 취소됐으면 요청을 보내기 전에 그만둡니다."""
        with self._lock:
            self.conn = conn
            if self._abandoned:
                raise CancelledCall()


class _Worker(threading.Thread):
    """요청 하나를 대신 기다려 주는 재사용 스레드 (연결 재사용용 HTTP 세션이 스레드에 묶여 있어 계속 씁니다)."""

    def __init__(self) -> None:
        super().__init__(name="http-wait", daemon=True)
        self._wake = threading.Semaphore(0)
        self._task: _Task | None = None

    def submit(self, task: _Task) -> None:
        self._task = task
        self._wake.release()

    def run(self) -> None:
        keep = True
        while keep:
            self._wake.acquire()
            task, self._task = self._task, None
            assert task is not None
            result: Any = None
            error: BaseException | None = None
            _local.task = task
            try:
                result = task.fn()
            except BaseException as exc:  # noqa: BLE001 - 호출한 스레드로 그대로 넘깁니다.
                error = exc
            finally:
                _local.task = None
            # 결과를 알리기 전에 대기 목록으로 돌아가야 바로 이어지는 호출이 같은 연결을 다시 씁니다.
            with _idle_lock:
                keep = len(_idle_workers) < _MAX_IDLE_WORKERS
                if keep:
                    _idle_workers.append(self)
            task.finish(result, error)


_local = threading.local()


def _shutdown_socket(sock: Any) -> None:
    """기다리던 읽기를 끝내고 서버에도 끊겼음을 알립니다. 다른 스레드가 읽는 중이라 닫지는 않습니다."""
    if isinstance(sock, socket.socket):
        try:
            socket.socket.shutdown(sock, socket.SHUT_RDWR)
        except OSError:
            pass


def _tracked(conn_cls: Any) -> Any:
    class _TrackedConnection(conn_cls):  # type: ignore[misc, valid-type]
        def _attach(self) -> None:
            task = getattr(_local, "task", None)
            if task is not None:
                task.attach(self)

        def connect(self) -> None:
            super().connect()
            self._attach()

        def putrequest(self, *args: Any, **kwargs: Any) -> None:
            self._attach()
            super().putrequest(*args, **kwargs)

    return _TrackedConnection


class _HttpPool(HTTPConnectionPool):
    ConnectionCls = _tracked(HTTPConnectionPool.ConnectionCls)


class _HttpsPool(HTTPSConnectionPool):
    ConnectionCls = _tracked(HTTPSConnectionPool.ConnectionCls)


class _CancellableAdapter(HTTPAdapter):
    """첫 응답을 기다리는 동안에도 취소하면 연결을 끊을 수 있게, 쓰는 연결을 작업에 알려 주는 어댑터."""

    def init_poolmanager(self, *args: Any, **kwargs: Any) -> None:
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"http": _HttpPool, "https": _HttpsPool}

    def proxy_manager_for(self, proxy: str, **kwargs: Any) -> Any:
        manager = super().proxy_manager_for(proxy, **kwargs)
        manager.pool_classes_by_scheme = {"http": _HttpPool, "https": _HttpsPool}
        return manager


class AppSession(requests.Session):
    """PC 의 프록시 설정은 바깥 주소에만 쓰고, .netrc 값이 사용자가 넣은 키를 덮지 못하게 하는 세션."""

    def prepare_request(self, request: requests.Request) -> requests.PreparedRequest:
        kept, self.trust_env = self.trust_env, False  # 이 단계에서 trust_env 가 하는 일은 .netrc 읽기뿐이에요.
        try:
            return super().prepare_request(request)
        finally:
            self.trust_env = kept

    def merge_environment_settings(self, url: Any, proxies: Any, stream: Any, verify: Any, cert: Any) -> Any:
        settings = super().merge_environment_settings(url, proxies, stream, verify, cert)
        if is_local_url(url):
            settings["proxies"] = {}
        return settings


def mount_cancellable(session: requests.Session) -> None:
    for scheme in ("http://", "https://"):
        session.mount(scheme, _CancellableAdapter())


_idle_lock = threading.Lock()
_idle_workers: list[_Worker] = []


def close_quietly(resp: Any) -> None:
    close_fn = getattr(resp, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def call_cancellable(
    fn: Callable[[], Any],
    cancel_fn: Callable[[], bool] | None,
    on_abandoned: Callable[[Any], None] = close_quietly,
) -> Any:
    """fn()을 실행하되 cancel_fn()이 참이 되면 0.1초 안에 CancelledCall로 빠져나옵니다.

    응답을 기다리던 연결은 바로 끊어 서버가 생성을 멈추게 하고, 늦게 도착한 응답은 뒤에서 닫습니다.
    """
    if cancel_fn is None:
        return fn()
    task = _Task(fn, on_abandoned)
    with _idle_lock:
        worker = _idle_workers.pop() if _idle_workers else None
    if worker is None:
        worker = _Worker()
        worker.start()
    worker.submit(task)
    while not task.done.wait(_CANCEL_POLL_SEC):
        if cancel_fn() and task.abandon():
            raise CancelledCall()
    if task.error is not None:
        raise task.error
    return task.result


def _response_socket(resp: Any) -> Any:
    raw = getattr(resp, "raw", None)
    for path in (("_connection", "sock"), ("_fp", "fp", "raw", "_sock"), ("connection", "sock")):
        cur = raw
        for name in path:
            cur = getattr(cur, name, None)
            if cur is None:
                break
        if isinstance(cur, socket.socket):
            return cur
    return None


def _hang_up(resp: Any) -> None:
    """서버에 더 받지 않겠다고 알려 남은 생성을 멈추게 합니다 (읽기 중인 스레드는 건드리지 않음)."""
    _shutdown_socket(_response_socket(resp))


def iter_cancellable(source: Any, resp: Any, cancel_fn: Callable[[], bool] | None) -> Iterator[Any]:
    """스트림 조각을 차례로 넘기되, 다음 조각을 기다리는 동안에도 취소되면 CancelledCall로 바로 빠져나옵니다.

    CancelledCall이 나면 응답 정리는 뒤에서 대신하므로 호출한 쪽에서 close()하지 않습니다.
    (Windows에서는 다른 스레드가 읽는 중인 응답을 close()하면 그 읽기가 끝날 때까지 함께 멈춥니다.)
    """
    items = iter(source)
    if cancel_fn is None:
        yield from items
        return
    end = object()
    while True:
        try:
            item = call_cancellable(lambda: next(items, end), cancel_fn, lambda _res: close_quietly(resp))
        except CancelledCall:
            _hang_up(resp)
            raise
        if item is end:
            return
        yield item


# --- 사람이 읽을 오류 설명 ---
_MODEL_MISSING_RE = re.compile(r"model|모델", re.IGNORECASE)
_QUOTA_RE = re.compile(r"quota|billing|credit|insufficient|balance|payment", re.IGNORECASE)
# 다시 물어도 풀리지 않는 잔액 부족. 「quota」 낱말만으로는 분당 한도(제미나이)와 가려지지 않아 확실한 표시만 봐요.
_OUT_OF_CREDIT_RE = re.compile(
    r"insufficient[\s_-]*(?:quota|balance|credits?|funds)|billing_hard_limit|billing_not_active|credit balance is too low|out of credits?",
    re.IGNORECASE,
)
OUT_OF_CREDIT_MESSAGE = "잔액이 떨어졌어요. 공급자 페이지에서 충전해 주세요."
_KEY_RE = re.compile(r"api[\s_-]*key|credential|unauthenticated|unauthorized", re.IGNORECASE)
_CONTEXT_RE = re.compile(r"context|too\s+(?:long|large|many)|maximum.*token|token.*(?:limit|exceed)|at most", re.IGNORECASE)
_IMAGE_RE = re.compile(r"image|vision|multimodal|image_url", re.IGNORECASE)


def is_out_of_credit(status: int, body: str) -> bool:
    """잔액이 없어 거절된 답인지 봅니다. body 는 오류 본문 전체입니다."""
    return status == 402 or (status in (400, 403, 429) and bool(_OUT_OF_CREDIT_RE.search(str(body or "")[:4000])))


def describe_http_error(status: int, detail: str = "") -> str:
    """HTTP 상태와 서버가 준 말을 보고 무엇을 하면 되는지 한 문장으로 알려 줍니다."""
    d = str(detail or "")
    if is_out_of_credit(status, d):
        return OUT_OF_CREDIT_MESSAGE
    if status in (400, 403) and _KEY_RE.search(d) and re.search(r"invalid|not valid|expired|missing|incorrect", d, re.IGNORECASE):
        return "API 키가 맞지 않아요. 설정에서 키를 다시 붙여 넣어 주세요."
    if status == 401:
        return "API 키가 틀렸거나 만료됐어요. 설정에서 키를 다시 붙여 넣어 주세요."
    if status in (400, 403, 429) and _QUOTA_RE.search(d):
        return "이 키의 잔액이나 사용 한도가 부족해요. 공급자 페이지에서 결제·한도를 확인해 주세요."
    if status == 403:
        return "이 키로는 쓸 수 없는 모델이거나 지역·권한 제한에 걸렸어요. 모델과 키 권한을 확인해 주세요."
    if status == 404:
        if _MODEL_MISSING_RE.search(d):
            return "그 이름의 모델을 찾지 못했어요. 모델 목록을 새로 불러와 다시 골라 주세요."
        return "주소 또는 모델 이름을 찾지 못했어요. 기본 주소 끝이 /v1 처럼 맞는지 확인해 주세요."
    if status == 405:
        return "이 주소는 채팅 요청을 받지 않아요. 기본 주소를 확인해 주세요."
    if status == 408:
        return "서버가 제때 답하지 못했어요. 잠시 뒤 다시 시도해 주세요."
    if status == 413:
        return "보낸 화면이나 글이 너무 커요. 캡처 가로 크기나 기억할 대화 수를 줄여 주세요."
    if status == 429:
        return "요청이 잠깐 몰렸어요. 조금 뒤 다시 시도하거나 자동 반응 간격을 늘려 주세요."
    if status in (400, 422):
        if _CONTEXT_RE.search(d):
            return "보낸 글이나 최대 출력 토큰이 이 모델의 한도를 넘었어요. 프롬프트를 '요약'으로 낮추거나 최대 토큰을 줄여 주세요."
        if _IMAGE_RE.search(d):
            return "이 모델은 화면(이미지)을 읽지 못하는 것 같아요. 이미지를 지원하는 모델로 바꿔 주세요."
        return "서버가 요청 내용을 받아들이지 않았어요. 모델 이름과 고급 설정을 확인해 주세요."
    if status >= 500:
        return "AI 서버 쪽에 문제가 생겼어요. 잠시 뒤 다시 시도해 주세요."
    return ""


def describe_network_error(exc: BaseException) -> str:
    """연결 자체가 안 된 이유를 쉬운 말로 풀어 줍니다."""
    low = str(exc).lower()
    if isinstance(exc, requests.exceptions.ProxyError):
        return "프록시(VPN) 설정 때문에 연결하지 못했어요. 프록시를 끄거나 설정을 확인해 주세요."
    if isinstance(exc, requests.exceptions.SSLError):
        return "보안 연결(인증서) 확인에 실패했어요. PC 시계와 백신의 HTTPS 검사, 주소의 http/https를 확인해 주세요."
    if isinstance(exc, requests.exceptions.Timeout):
        return "서버가 제때 답하지 않았어요. 인터넷 상태를 확인하고 다시 시도해 주세요."
    if "getaddrinfo" in low or "name or service not known" in low or "nameresolution" in low or "failed to resolve" in low:
        return "서버 주소를 찾지 못했어요. 기본 주소의 철자와 인터넷 연결을 확인해 주세요."
    if "10061" in low or "refused" in low:
        return "서버가 꺼져 있거나 포트가 달라요. 로컬 서버라면 먼저 켜 주세요."
    if isinstance(exc, (requests.exceptions.InvalidURL, requests.exceptions.MissingSchema, requests.exceptions.InvalidSchema)):
        return "기본 주소 형식이 잘못됐어요. https:// 로 시작하는 주소를 넣어 주세요."
    if "10054" in low or "reset" in low or "aborted" in low or "remotedisconnected" in low:
        return "서버가 연결을 중간에 끊었어요. 잠시 뒤 다시 시도해 주세요."
    return "서버에 연결하지 못했어요. 인터넷 연결과 기본 주소를 확인해 주세요."


def is_stale_connection_error(exc: BaseException) -> bool:
    """재사용하던 연결을 서버가 먼저 닫아 둔 경우(요청이 처리되지 않음)인지 판별합니다."""
    if not isinstance(exc, requests.exceptions.ConnectionError) or isinstance(
        exc, (requests.exceptions.Timeout, requests.exceptions.SSLError, requests.exceptions.ProxyError)
    ):
        return False
    low = str(exc).lower()
    return "remotedisconnected" in low or "without response" in low or "10054" in low or "10053" in low or "connection reset" in low
