"""방송용 자막 화면. 고리 이름은 features/__init__.py 에 있어요.

OBS 브라우저 소스는 앱 창의 쿠키를 못 받아요. 그래서 자막에만 쓰는 열쇠를 주소에 실어요(/overlay?k=…).
이 열쇠로는 앞으로 나올 캐릭터 대사만 받아요. 설정 · 지난 대화 · 내가 쓴 말 · 화면 그림은 못 읽어요.
"""

from __future__ import annotations

from collections import deque
import contextlib
from http import HTTPStatus
import json
import queue
import re
import secrets
import select
import threading
import time
from typing import Any
import urllib.parse

DEFAULTS: dict[str, Any] = {
    "overlay_enabled": False,
    "overlay_font_size": 32,
    "overlay_hold_sec": 8,
    "overlay_show_name": True,
    "overlay_key": "",  # 이름에 key 가 있어 설정 내보내기 · 불러오기에서 저절로 빠져요.
}
FONT_SIZE = (16, 80)
HOLD_SEC = (2, 60)
_KEY_RE = re.compile(r"[\w-]{22}", re.ASCII)
_PING_SEC = 15.0
_REMEMBER = 50  # 고치거나 지운 것을 알려 줄 최근 대사 수

_open: set[queue.Queue[Any]] = set()
_open_lock = threading.Lock()
_connections: dict[queue.Queue[Any], str] = {}


def on_config(cfg: dict[str, Any]) -> None:
    # 끈 뒤 바로 다시 켜도 이전 연결은 끝내요.
    with _open_lock:
        for q, key in tuple(_connections.items()):
            if _refusal(cfg, key) is not None:
                with q.mutex:
                    q.queue.clear()
                    q.queue.append((None, {}))
                    q.not_empty.notify()


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    from ..config import _clamp_int, _to_bool

    cfg["overlay_enabled"] = _to_bool(raw.get("overlay_enabled"), DEFAULTS["overlay_enabled"])
    cfg["overlay_show_name"] = _to_bool(raw.get("overlay_show_name"), DEFAULTS["overlay_show_name"])
    cfg["overlay_font_size"] = _clamp_int(raw.get("overlay_font_size"), *FONT_SIZE, DEFAULTS["overlay_font_size"])
    cfg["overlay_hold_sec"] = _clamp_int(raw.get("overlay_hold_sec"), *HOLD_SEC, DEFAULTS["overlay_hold_sec"])
    key = raw.get("overlay_key")
    if isinstance(key, str) and _KEY_RE.fullmatch(key):
        cfg["overlay_key"] = key
    elif cfg["overlay_enabled"]:  # 처음 켰거나, 화면이 빈 글자를 보내 새로 만들어 달라고 했어요.
        cfg["overlay_key"] = secrets.token_urlsafe(16)


def _refusal(cfg: dict[str, Any], key: str) -> HTTPStatus | None:
    if not cfg["overlay_enabled"]:
        return HTTPStatus.NOT_FOUND
    if not cfg["overlay_key"] or not secrets.compare_digest(key.encode(), cfg["overlay_key"].encode()):
        return HTTPStatus.FORBIDDEN
    return None


def _key_from(handler: Any, query: str) -> str:
    """주소의 자막 열쇠. 못 들어오면 답을 보내고 빈 글자를 돌려줘요."""
    key = (urllib.parse.parse_qs(query).get("k") or [""])[0]
    status = _refusal(handler.server.config_store.get_config(), key)
    if status is None:
        return key
    off = status == HTTPStatus.NOT_FOUND
    handler._send_json({"ok": False, "error": "방송 자막이 꺼져 있어요." if off else "자막 주소가 바뀌었어요. 「꾸미기」 탭에서 다시 복사해 주세요."}, status=status)
    return ""


def _get_page(handler: Any, query: str) -> None:
    if _key_from(handler, query):
        page = (handler.server.web_dir / "overlay.html").read_bytes()
        handler._send_bytes(page, "text/html; charset=utf-8", extra_headers={"Referrer-Policy": "no-referrer"})


def _line(event: str, data: dict[str, Any], shown: deque[Any], with_name: bool) -> tuple[str, dict[str, Any]] | None:
    """엔진 알림에서 자막에 필요한 것만 골라요. 내가 쓴 말과 안내는 여기서 걸러져요."""
    if event in ("messages_cleared", "messages_reload"):
        shown.clear()
        return "clear", {}
    if event == "overlay_test":
        return "line", {"id": 0, "name": "투위치" if with_name else "", "text": "자막이 이렇게 보여요."}
    mid = data.get("id")
    if isinstance(mid, str) and mid.startswith("chat-"):
        if event == "message_deleted":
            return "remove", {"id": mid}
        if event == "message":
            return "line", {"id": mid, "name": "시청자" if with_name else "", "text": data["text"]}
        return None
    if event == "message" and data.get("role") == "assistant":
        shown.append(mid)
    elif event not in ("message_updated", "message_deleted") or mid not in shown:
        return None
    if event == "message_deleted":
        return "remove", {"id": mid}
    from ..engine import _STICKER_TOKEN_RE

    text = _STICKER_TOKEN_RE.sub("", str(data.get("text") or "")).strip()
    if event == "message_updated":
        return "edit", {"id": mid, "text": text}
    return ("line", {"id": mid, "name": str(data.get("speaker") or "") if with_name else "", "text": text}) if text else None


def _get_events(handler: Any, query: str) -> None:
    key = _key_from(handler, query)
    if not key:
        return
    store, engine = handler.server.config_store, handler.server.engine
    handler.send_response(int(HTTPStatus.OK))
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True

    def send(event: str, data: dict[str, Any]) -> None:
        handler.wfile.write(f"event: {event}\ndata: {json.dumps(data)}\n\n".encode("ascii"))
        handler.wfile.flush()

    shown: deque[Any] = deque(maxlen=_REMEMBER)
    look: dict[str, Any] = {}
    room = engine._active_session_id
    next_ping = time.monotonic() + _PING_SEC
    q = engine.subscribe(viewer=False)  # OBS 만 켜져 있는 것은 보고 있는 것으로 치지 않아요.
    with _open_lock:
        _open.add(q)
        _connections[q] = key
    try:
        while True:
            try:
                event, data = q.get(timeout=1.0) if look else ("", {})
            except queue.Empty:
                event, data = "", {}
            if event is None:
                return
            cfg = store.get_config()
            if _refusal(cfg, key) is not None:  # 자막을 끄거나 열쇠를 바꾸면 이미 열린 화면도 끊어요.
                return
            now_look = {"size": cfg["overlay_font_size"], "hold": cfg["overlay_hold_sec"]}
            if now_look != look:
                look = now_look
                send("look", look)
            now_room = engine._active_session_id
            if now_room != room:
                room = now_room
                shown.clear()
                send("clear", {})
                if event in ("messages_reload", "messages_cleared"):
                    event = ""
            if data.get("_overlay_room", room) != room:
                event = ""
            if event == "message" and str(data.get("id", "")).startswith("chat-") and (
                not cfg.get("livechat_enabled") or not cfg.get("livechat_on_overlay") or cfg.get("pilot_enabled")
            ):
                event = ""
            line = _line(event, data, shown, cfg["overlay_show_name"]) if event else None
            if line:
                send(*line)
            elif time.monotonic() >= next_ping:
                next_ping = time.monotonic() + _PING_SEC
                send("ping", {})
            if select.select([handler.connection], [], [], 0)[0] and not handler.connection.recv(1024):
                return
    except OSError:
        pass
    finally:
        with _open_lock:
            _open.discard(q)
            _connections.pop(q, None)
        engine.unsubscribe(q)


def _post_test(handler: Any) -> None:
    """지금 붙어 있는 자막 화면에 시험 대사를 보내고, 몇 곳인지 알려 줘요."""
    handler._read_json()
    if not handler.server.config_store.get_config().get("overlay_enabled"):
        handler._send_json({"ok": True, "count": 0})
        return
    count = 0
    with _open_lock:
        for q in _open:
            with contextlib.suppress(queue.Full):  # 멈춘 화면 하나 때문에 나머지가 못 받지 않게 해요.
                q.put_nowait(("overlay_test", {}))
                count += 1
    handler._send_json({"ok": True, "count": count})


GET_ROUTES = {"/overlay": _get_page, "/overlay/events": _get_events}
POST_ROUTES = {"/api/overlay/test": _post_test}
