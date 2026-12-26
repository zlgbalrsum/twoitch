"""목소리 빨리 나오기. 음성을 다 받기 전에 오는 대로 틀게 해요. 고리 이름은 features/__init__.py 에 있어요.

POST 로 준비하면 첫 조각이 온 때 표 한 장을 주고, 화면이 그 표로 GET 해서 이어 받아요. 표는 한 번 쓰면 사라져요.
돈이 드는 부르기는 POST 에서만 일어나요. 표를 안 써도 음성은 끝까지 받아 저장돼서 다시 부를 때 값이 안 들어요.
"""

from __future__ import annotations

from collections.abc import Iterator
from itertools import chain
import secrets
import socket
import threading
import time
from typing import Any
import urllib.parse

PATH = "/api/tts/stream"
DEFAULTS = {"tts_stream": True}

_TICKET_TTL = 600.0  # 미리 받은 표는 앞 대사가 끝날 때까지 기다려요. 넘으면 화면이 옛 길로 저장된 음성을 받아요.
_TICKET_MAX = 16
_tickets: dict[str, tuple[float, Iterator[bytes], str]] = {}
_lock = threading.Lock()


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    # 전에 꺼 뒀는지 여기서는 알 수 없어요. 이상한 값이 꺼 둔 것을 켜지 않게 꺼짐으로 읽어요.
    if "tts_stream" in raw:
        cfg["tts_stream"] = raw["tts_stream"] is True


def _is_mp3(head: bytes) -> bool:
    """화면은 MP3 만 이어 틀 수 있어요. 시작 표식이 비슷한 AAC 는 층 자리(0x06)가 비어 있어요."""
    return head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06 != 0)


def _issue(chunks: Iterator[bytes], ctype: str) -> str:
    ticket = secrets.token_urlsafe(18)
    now = time.monotonic()
    with _lock:
        for old in [t for t, (until, _, _) in _tickets.items() if until < now]:
            del _tickets[old]
        while len(_tickets) >= _TICKET_MAX:
            del _tickets[next(iter(_tickets))]
        _tickets[ticket] = (now + _TICKET_TTL, chunks, ctype)
    return ticket


def _take(ticket: str) -> tuple[Iterator[bytes], str] | None:
    with _lock:
        until, chunks, ctype = _tickets.pop(ticket, (0.0, iter(()), ""))
    return (chunks, ctype) if until >= time.monotonic() else None


def _prepare(handler: Any) -> None:
    from .. import tts
    from ..config import resolve_speaker_mapping

    body = handler._read_json()
    body.pop("base_url", None)  # 저장한 주소로만 보내요. 다른 주소를 시험하는 길은 /api/tts/speak 예요.
    cfg, prov, _, key = handler._tts_request(body)
    speaker = str(body.get("speaker") or "").strip()
    if speaker and (resolve_speaker_mapping(cfg.get("tts_voice_map") or {}, speaker) or {}).get("muted"):
        raise ValueError("음소거된 화자는 음성을 합성하지 않아요.")
    started = time.monotonic()
    try:
        chunks, ctype, hit = tts.stream_speech(
            cfg=cfg,
            data_dir=handler.server.config_store.path.parent,
            text=str(body.get("text") or ""),
            speaker=speaker,
            voice_id=str(body.get("voice_id") or "").strip(),
            lang=str(body.get("lang") or "").strip(),
            provider=prov,
            api_key=key,
        )
        first = next(chunks)
    except tts.TTSError as exc:
        handler._send_tts_error(exc, key)
        return
    if not hit:  # 저장해 둔 음성은 키를 안 써요.
        handler._note_tts_ok(key)
    # 반응 시간표의 「목소리」는 소리를 틀 수 있을 때까지의 초예요. 흘려 받을 때는 첫 조각까지예요.
    handler.server.engine.note_voice_time(time.monotonic() - started, cached=hit)
    speed = tts.get_effective_tts_speed(prov, cfg.get("tts_speed", 1.0))
    # MP3가 아니어도 이미 받은 묶음을 한 번만 건네요. 디스크에 저장하지 못해도 다시 합성하지 않아요.
    stream = _is_mp3(first)
    if not stream:
        ctype = next((mime for mark, mime in (
            (b"RIFF", "audio/wav"), (b"OggS", "audio/ogg"), (b"fLaC", "audio/flac"),
            (b"\x1aE\xdf\xa3", "audio/webm"),
        ) if first.startswith(mark)), "audio/mp4" if first[4:8] == b"ftyp" else ctype)
    def playable() -> Iterator[bytes]:
        if isinstance(chunks, tts._StreamChunks) and chunks.failed():
            return
        yield first
        yield from chunks

    ticket = f"{PATH}?ticket={_issue(playable(), ctype)}"
    handler._send_json({
        "ok": True, "speed": speed, "cached": hit,
        "cut": tts.was_shortened(str(body.get("text") or "")),
        "url": ticket if stream else "", "whole_url": "" if stream else ticket,
    })


def _stream(handler: Any, query: str) -> None:
    found = _take((urllib.parse.parse_qs(query).get("ticket") or [""])[0])
    if found is None:
        handler._send_json({"ok": False, "error": "이미 틀었거나 오래된 음성이에요."}, status=404)
        return
    chunks, ctype = found
    first = next(chunks, None)
    if not first:
        handler._send_json({"ok": False, "error": "소리를 받던 중 연결이 끊겼어요."}, status=502)
        return
    handler.close_connection = True
    try:
        handler.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)  # 작은 조각을 모았다 보내면 첫 소리가 늦어져요.
        handler.send_response(200)
        for name, val in (
            ("Content-Type", ctype),
            ("Transfer-Encoding", "chunked"),
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Connection", "close"),
        ):
            handler.send_header(name, val)
        handler.end_headers()
        for chunk in chain([first], chunks):
            handler.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
        handler.wfile.write(b"0\r\n\r\n")
    except Exception:
        pass  # 듣는 쪽이 떠났거나 음성 서버가 중간에 끊었어요. 이미 소리를 보내는 중이라 오류 글을 붙일 수 없어요. 끝 표시 없이 닫아 화면이 끊긴 줄 알게 해요.


def _discard(handler: Any) -> None:
    # 재생을 건너뛴 음성은 한 번 쓰는 표와 메모리에서 바로 놓아요.
    ticket = handler._read_json().get("ticket")
    if isinstance(ticket, str):
        _take(ticket)
    handler._send_json({"ok": True})


GET_ROUTES = {PATH: _stream}
POST_ROUTES = {PATH: _prepare, PATH + "/discard": _discard}
