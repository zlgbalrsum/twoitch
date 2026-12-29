"""답 받는 속도 — 같은 모델을 반값 길(플렉스)로 천천히 받기.

켜는 칸 · 되는 모델 · 쉬는 초 · 문구는 생성 파일 shared_ways.py 에서만 읽어요.
한 답에 값을 두 번 내지 않는 것이 첫째예요. 앞 요청이 거절됐거나 값 없이 끊긴 것이 분명할 때만 다시 보냅니다.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable
import urllib.parse
from uuid import uuid4

import requests

from .shared_ways import SHARED, way_info, ways_of

_SPEED = SHARED["ways"]["speed"]
_WAIT = _SPEED["wait"]["main"]
# 이 프로그램에서 뜻이 있는 것만 골라요. 화면 반응 · 대리 플레이는 늦게 오면 쓸모가 없어 늘 빠르게예요.
WAYS = ("standard", "flex")
JOBS = {"chat": "speed_chat", "memory": "speed_memory"}
WAIT_CHOICES = tuple(int(m) for m in _WAIT["totalChoices"] if m <= 60)
OVER_CHOICES = tuple(_SPEED["overChoices"])
DEFAULTS: dict[str, Any] = {
    "speed_chat": _SPEED["jobs"]["realtime"],
    "speed_memory": _SPEED["jobs"]["memory"],
    "speed_wait_min": min(WAIT_CHOICES),
    "speed_over": _WAIT["over"],
}
_MODEL_FIELDS = {"openai_compat": "openai_model", "gemini_native": "gemini_model", "vertex_sa": "vertex_model"}
_OPENAI_HOST = "api.openai.com"
_GEMINI_HOST = "generativelanguage.googleapis.com"
_VERTEX_HOST = "aiplatform.googleapis.com"
_NEVER_SENT_RE = re.compile(r"NewConnectionError|NameResolutionError|SSLError|ProxyError")
_VERTEX_MAX_SEC = 1800  # Vertex 플렉스가 한 요청을 붙들어 주는 가장 긴 시간 (공식 문서)
_UNSURE = "앞 요청의 값이 나갔을 수 있어 자동으로 다시 보내지 않았어요. 필요하면 다시 보내 주세요."


def connection(cfg: dict[str, Any]) -> str:
    """요금 길을 확인할 수 있는 공식 연결 이름. 중계 · 사설 서버는 빈 글자예요."""
    provider = str(cfg.get("provider") or "openai_compat")
    if provider == "openai_compat":
        host = urllib.parse.urlsplit(str(cfg.get("openai_base_url") or f"https://{_OPENAI_HOST}")).hostname
        return "openai" if host == _OPENAI_HOST else ""
    if provider == "gemini_native":
        host = urllib.parse.urlsplit(str(cfg.get("gemini_base_url") or f"https://{_GEMINI_HOST}")).hostname
        return "gemini" if host == _GEMINI_HOST else ""
    if provider != "vertex_sa":
        return ""
    base = str(cfg.get("vertex_base_url") or "").strip()
    return "vertex" if not base or urllib.parse.urlsplit(base).hostname == _VERTEX_HOST else ""


def model_of(cfg: dict[str, Any]) -> str:
    from . import models

    field = _MODEL_FIELDS.get(str(cfg.get("provider") or ""), "openai_model")
    model = str(cfg.get(field) or "").strip()
    return model or (models.OPENAI_CHAT if field == "openai_model" else models.GEMINI_CHAT)


def why_not(cfg: dict[str, Any], way: str) -> str:
    """이 길을 못 쓰는 까닭. 쓸 수 있으면 빈 글자예요."""
    if way == "standard":
        return ""
    conn = connection(cfg)
    if not conn:
        return str(_SPEED["why"]["relay"])
    info = way_info(conn, model_of(cfg), way)
    if not info:
        return str(_SPEED["why"]["model"])
    need = info.get("location")
    if need and str(cfg.get("vertex_region") or "global").strip() != need:
        return f"리전이 {need} 일 때만 돼요."
    return ""


def options(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"id": w, **_SPEED["labels"][w], "why": why_not(cfg, w)} for w in WAYS]


def over_note(cfg: dict[str, Any]) -> str:
    """「그 시간이 넘으면」이 그대로 안 되는 연결이면 고르는 자리에 적을 말."""
    if why_not(cfg, "flex") or connection(cfg) != "openai":
        return ""
    return (
        "OpenAI 는 이미 보낸 요청을 끊어도 값이 나갈 수 있어서, 이 시간이 넘어도 자동으로 바꾸지 않고 기다려요. "
        "기다리는 중에 「지금 바로 받기」를 누르면 물어본 뒤 바꿔요."
    )


def request_extras(cfg: dict[str, Any], way: str) -> tuple[dict[str, Any], dict[str, str]]:
    """요청에 더할 (본문 칸, 머리 칸). 보통 값도 적어 보내야 서버 쪽 기본 설정에 끌려가지 않아요."""
    conn, model = connection(cfg), model_of(cfg)
    if not conn or not ways_of(conn, model):
        return {}, {}
    info = way_info(conn, model, way) or {}
    return dict(info.get("send") or {}), dict(info.get("headers") or {})


def read_served(conn: str, data: Any) -> str:
    """답에 적힌, 실제로 처리된 길. 적혀 있지 않으면 빈 글자예요."""
    table = SHARED["ways"]["table"].get(conn) or {}
    fallback = ""
    for way in WAYS:
        proof = (table.get(way) or {}).get("proof") or {}
        val: Any = data
        for part in str(proof.get("path") or "-").split("."):
            val = val.get(part) if isinstance(val, dict) else None
        if not isinstance(val, str) or not val:
            continue
        if val.lower() in [str(x).lower() for x in proof.get("is") or []]:
            return way
        fallback = fallback or val.lower()[:40]
    return fallback


def _refused_free(conn: str, exc: BaseException) -> bool:
    """값이 나가지 않는 거절인지 (붐빔)."""
    status = getattr(exc, "status_code", None)
    if status is None:
        return False
    if conn in ("gemini", "vertex"):
        return status == 429 or status >= 500
    busy = ((SHARED["ways"]["table"].get(conn) or {}).get("flex") or {}).get("busy") or []
    return any(status == b.get("status") and getattr(exc, "code", "") == b.get("code") for b in busy)


class Waiting:
    """반값 길로 기다리는 답 하나. 화면에 보이고, 「지금 바로 받기」를 받아요."""

    def __init__(self, cfg: dict[str, Any], on_change: Callable[[], None] | None = None) -> None:
        self.conn = connection(cfg)
        self.wait_sec = int(cfg.get("speed_wait_min") or DEFAULTS["speed_wait_min"]) * 60
        self.over = str(cfg.get("speed_over") or DEFAULTS["speed_over"])
        self.started = time.monotonic()
        self.started_ms = int(time.time() * 1000)
        self.wait_id = uuid4().hex
        self.tries = 0
        self.sent = False  # 보내 놓고 답을 기다리는 중
        self.opened = False  # 답이 오기 시작함
        self.late = False
        self._now = threading.Event()
        self._forced = False
        self._cut = False
        self._lock = threading.Lock()
        self._on_change = on_change

    @property
    def can_cut(self) -> bool:
        """첫 글자 전에 끊으면 값이 안 나간다고 공식 문서에 적힌 곳(제미나이 스트리밍)만 스스로 끊어요."""
        return self.conn == "gemini"

    def public(self) -> dict[str, Any]:
        return {
            "name": _SPEED["labels"]["flex"]["name"],
            "since_ms": self.started_ms,
            "wait_id": self.wait_id,
            "refused": max(0, self.tries - (1 if self.sent else 0)),
            "resting": not self.sent,
            "late": self.late,
        }

    def _changed(self) -> None:
        if self._on_change is not None:
            self._on_change()

    def press_now(self, force: bool = False) -> dict[str, Any]:
        with self._lock:
            if self.opened:
                return {"accepted": False, "reason": "이미 답이 오고 있어요."}
            if self.sent and not self.can_cut and not force:
                return {
                    "accepted": False,
                    "confirm": "앞 요청을 끊어도 반값이 이미 나갔을 수 있어요. 그래도 보통 값으로 새로 받을까요?",
                }
            self._forced = self._forced or force
            self._now.set()
        return {"accepted": True, "reason": ""}

    def _open(self) -> None:
        with self._lock:
            self.opened = True
        self._changed()

    def _past(self) -> bool:
        return time.monotonic() - self.started >= self.wait_sec

    def _want_cut(self) -> bool:
        if self._now.is_set() and (self.can_cut or self._forced):
            return True
        if not self._past():
            return False
        if self.over == "standard" and self.can_cut:
            return True
        if not self.late:
            self.late = True
            self._changed()
        return False

    def _try_sec(self) -> int:
        """이번 요청 하나를 얼마나 붙들지."""
        one, left = int(_WAIT["oneTryMin"]) * 60, int(self.wait_sec - (time.monotonic() - self.started)) + 60
        if self.conn == "vertex":
            return min(_VERTEX_MAX_SEC, max(60, left)) if self.over == "standard" else _VERTEX_MAX_SEC
        if self.conn == "openai":  # 중간에 끊지 못하니 고른 시간만큼은 붙들어요.
            return max(one, left, max(WAIT_CHOICES) * 60)
        return one

    def _begin(self) -> bool:
        with self._lock:
            if self._now.is_set():
                return False
            self.sent, self._cut = True, False
            self.tries += 1
        self._changed()
        return True

    def _rest(self, exc: BaseException, cancelled: Callable[[], bool]) -> None:
        steps = _WAIT["rest"]
        pause = max(float(steps[min(self.tries, len(steps)) - 1]), float(getattr(exc, "retry_after", None) or 0.0))
        until = time.monotonic() + pause
        while time.monotonic() < until and not cancelled():
            if self.over == "standard" and self._past():
                return
            if self._past() and not self.late:
                self.late = True
                self._changed()
            if self._now.wait(0.1):
                return

    def call(self, llm_call: Callable[..., str], kwargs: dict[str, Any], notify: Callable[[str, str], None]) -> str:
        """반값으로 부르고, 정한 때가 되면 보통 값으로 바꿔 한 번만 받아요. kwargs 는 보통 값으로 부를 때 그대로예요."""
        base_cancel = kwargs.get("should_cancel")
        cancelled = base_cancel if callable(base_cancel) else (lambda: False)
        on_usage = kwargs.get("on_usage")
        why = ""
        proved = False  # 답에 처리 등급이 적혀 있었는지

        def noted(usage: dict[str, Any]) -> None:
            nonlocal proved
            proved = proved or bool(usage.get("served"))
            if usage.get("served") == "standard" and not why:
                notify("플렉스로 부탁했지만 AI 서버가 보통 값으로 처리했어요.", "warn")
            if callable(on_usage):
                on_usage(
                    {
                        **usage,
                        "asked": "flex",
                        "served": usage.get("served") or "unknown",
                        "tries": self.tries + (1 if why else 0),
                        "waited": round(time.monotonic() - self.started, 1),
                        **({"why": why} if why else {}),
                    }
                )

        def cancel() -> bool:
            if cancelled():
                return True
            with self._lock:
                if self.opened:
                    return False
            if self._want_cut():
                self._cut = True
                return True
            return False

        while not cancelled():
            if self.over == "standard" and self._past():
                why = "late"
                break
            if not self._begin():
                why = "now"
                break
            try:
                raw = llm_call(
                    **{
                        **kwargs,
                        "way": "flex",
                        "stream": True,
                        "max_retries": 0,
                        "timeout": self._try_sec(),
                        "should_cancel": cancel,
                        "on_open": self._open,
                        "on_usage": noted,
                    }
                )
            except Exception as exc:
                if self.opened:
                    raise
                cause, status = exc.__cause__, getattr(exc, "status_code", None)
                if getattr(exc, "response_accepted", False):
                    raise type(exc)(f"{exc} {_UNSURE}", status, response_accepted=True) from exc
                timed_out = isinstance(cause, (requests.Timeout, TimeoutError))
                if not (_refused_free(self.conn, exc) or isinstance(cause, requests.ConnectTimeout) or (timed_out and self.can_cut)):
                    lost = isinstance(cause, (requests.RequestException, TimeoutError)) and not _NEVER_SENT_RE.search(str(cause))
                    if lost or status == 408 or (status or 0) >= 500:
                        raise type(exc)(f"{exc} {_UNSURE}", status) from exc
                    raise
                if status == 429 and callable(kwargs.get("_on_refused")):
                    kwargs["_on_refused"]()
                self.sent = False
                self._changed()
                self._rest(exc, cancelled)
                continue
            if raw and not proved and not cancelled():
                notify("플렉스로 받았지만 답에 처리 등급이 없어 반값인지 확인하지 못했어요.", "info")
            if raw or not self._cut or self.opened or cancelled():
                return raw
            why = "now" if self._now.is_set() else "late"
            break
        if cancelled():
            return ""
        with self._lock:
            self.sent, self.opened = False, True
        self._changed()
        if why == "late":
            notify("반값 자리가 붐벼서 이번 답은 보통 값으로 받아요.", "info")
        return llm_call(**{**kwargs, **({"on_usage": noted} if callable(on_usage) else {})})
