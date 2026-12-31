"""치지직 채팅 읽기. 공식 API 만 써요(https://chzzk.gitbook.io/chzzk).

앱 등록 값(Client ID · Secret)과 방송하는 계정의 로그인이 있어야 하고, 로그인한 그 채널의 채팅만 와요.
계정마다 연결이 3개까지라 한 번에 하나만 열고, 끝낼 때 닫는다고 알려요.
공식 소켓은 Socket.IO 1.0 ~ 2.0.3 이라, 거기서 받기에 꼭 필요한 만큼만 여기서 직접 해요(새 부품 없음).
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
import secrets
import socket
import ssl
import struct
import threading
import time
from typing import Any
import urllib.parse

import requests

from ..appearance import notice_page
from . import Item, Said, Trouble, Up

API = "https://openapi.chzzk.naver.com"
LOGIN = "https://chzzk.naver.com/account-interlock"
BACK_PORT = 18795
BACK = f"http://localhost:{BACK_PORT}/chzzk"  # 앱을 등록할 때 「로그인 리디렉션 URL」에 넣는 주소
_LOGIN_SEC = 300.0
_JOIN_SEC = 20.0
_MAX_FRAME = 1024 * 1024
_EMOJI_RE = re.compile(r"\{:[^{}:]{1,60}:\}")
_AGAIN = "치지직 로그인이 끝났어요. 다시 로그인해 주세요."
_refresh_lock = threading.Lock()

Load = Callable[[], dict[str, str]]
Save = Callable[[str, dict[str, str]], None]


# --- 공식 API ---
def _content(res: requests.Response) -> dict[str, Any]:
    body = res.json()
    return body.get("content") or {}


def _token(body: dict[str, str]) -> dict[str, str] | None:
    """새 토큰 한 벌. 치지직이 거절하면 None 이에요."""
    res = requests.post(f"{API}/auth/v1/token", json=body, timeout=10)
    if res.status_code >= 500 or res.status_code in (403, 408, 429):  # 잠깐 막힌 것이라 로그인을 두고 나중에 다시 해요.
        raise OSError
    if not res.ok:
        return None
    got = _content(res)
    return {"chzzk_access": str(got["accessToken"]), "chzzk_refresh": str(got["refreshToken"])}


def _renew(used: str, load: Load, save: Save) -> str:
    with _refresh_lock:
        kept = load()
        if kept.get("chzzk_access", "") not in ("", used):
            return kept["chzzk_access"]  # 다른 스레드가 방금 새로 받았어요. 갱신 토큰은 한 번만 쓸 수 있어요.
        old = kept.get("chzzk_refresh", "")
        ask = {"grantType": "refresh_token", "refreshToken": old, "clientId": kept.get("chzzk_id", ""), "clientSecret": kept.get("chzzk_secret", "")}
        fresh = _token(ask) if old else None
        if fresh is None:
            save(old, {"chzzk_access": "", "chzzk_refresh": ""})
            raise Trouble(_AGAIN, final=True)
        save(old, fresh)
        return fresh["chzzk_access"]


def _call(method: str, path: str, load: Load, save: Save) -> dict[str, Any]:
    token = load().get("chzzk_access", "")
    if not token:
        raise Trouble(_AGAIN, final=True)
    for renewed in (False, True):
        res = requests.request(method, API + path, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}, timeout=10)
        if res.status_code != 401 or renewed:
            break
        token = _renew(token, load, save)
    if res.status_code == 401:
        raise Trouble(_AGAIN, final=True)
    if res.status_code == 403:
        raise Trouble("치지직 앱에 「채팅 메시지 조회」 권한이 없어요. 앱 등록 화면에서 켜고 다시 로그인해 주세요.", final=True)
    if res.status_code == 429:
        raise Trouble("치지직이 잠시 쉬어 달라고 해요.")
    if not res.ok:
        raise OSError
    return _content(res)


# --- 소켓 ---
class _Socket:
    """받기만 하는 작은 웹소켓."""

    def __init__(self, url: str) -> None:
        to = urllib.parse.urlsplit(url)
        if not to.hostname or to.scheme != urllib.parse.urlsplit(API).scheme:
            raise ValueError
        tls = to.scheme == "https"
        port = to.port or (443 if tls else 80)
        self._sock: socket.socket = socket.create_connection((to.hostname, port), timeout=10)
        self._buf = b""
        self._parts: list[bytes] = []
        try:
            if tls:
                self._sock = ssl.create_default_context().wrap_socket(self._sock, server_hostname=to.hostname)
            query = "&".join(part for part in (to.query, "EIO=3&transport=websocket") if part)
            key = base64.b64encode(os.urandom(16)).decode()
            self._sock.sendall(
                f"GET /socket.io/?{query} HTTP/1.1\r\nHost: {to.hostname}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode("ascii")
            )
            while b"\r\n\r\n" not in self._buf:
                self._fill()
            head, _, self._buf = self._buf.partition(b"\r\n\r\n")
            want = base64.b64encode(hashlib.sha1(f"{key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11".encode()).digest())
            if b" 101 " not in head.split(b"\r\n")[0] + b" " or want not in head:
                raise ValueError
            self._sock.settimeout(1.0)
        except BaseException:
            self._sock.close()
            raise

    def _fill(self) -> None:
        got = self._sock.recv(65536)
        self._buf += got
        if not got or len(self._buf) > _MAX_FRAME * 2:
            raise OSError

    def _frame(self) -> tuple[int, bool, bytes] | None:
        buf = self._buf
        if len(buf) < 2:
            return None
        size, at = buf[1] & 0x7F, 2
        if size >= 126:
            at = 4 if size == 126 else 10
            if len(buf) < at:
                return None
            size = int.from_bytes(buf[2:at], "big")
        if buf[1] & 0x80 or size > _MAX_FRAME:  # 서버가 보낸 것은 가려져 있으면 안 돼요.
            raise ValueError
        if len(buf) < at + size:
            return None
        self._buf = buf[at + size :]
        return buf[0] & 0x0F, bool(buf[0] & 0x80), buf[at : at + size]

    def send(self, text: str, kind: int = 1) -> None:
        self._write(text.encode(), kind)

    def _write(self, data: bytes, kind: int) -> None:
        size = bytes([0x80 | len(data)]) if len(data) < 126 else b"\xfe" + struct.pack(">H", len(data))
        mask = os.urandom(4)
        self._sock.sendall(bytes([0x80 | kind]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def receive(self) -> str | None:
        """글 하나. 1초 동안 없으면 None 이에요."""
        while True:
            frame = self._frame()
            if frame is None:
                try:
                    self._fill()
                except TimeoutError:
                    return None
                continue
            kind, last, data = frame
            if kind == 8:
                raise OSError
            if kind == 9:
                self._write(data[:125], 10)
            elif kind in (0, 1, 2):
                self._parts.append(data)
                if sum(map(len, self._parts)) > _MAX_FRAME:
                    raise ValueError
                if last:
                    whole, self._parts = b"".join(self._parts), []
                    return whole.decode("utf-8", errors="replace")

    def close(self) -> None:
        with contextlib.suppress(OSError):  # 치지직이 연결 자리를 바로 비우게 떠난다고 알려요.
            self.send("41")
            self._write(struct.pack(">H", 1000), 8)
        self._sock.close()


def _event(packet: str) -> tuple[str, dict[str, Any]]:
    """Socket.IO 의 42[이름, 자료]. 자료는 객체로도, 글자로 싼 JSON 으로도 와요."""
    name, data = json.loads(packet[packet.index("[") :])[:2]
    if isinstance(data, str):
        data = json.loads(data)
    return str(name).upper(), data


def read(stop: threading.Event, load: Load, save: Save) -> Iterator[Item]:
    url = str(_call("GET", "/open/v1/sessions/auth", load, save)["url"])
    conn = _Socket(url)
    try:
        began = heard = pinged = time.monotonic()
        every, patience = 25.0, 60.0
        up = False
        while not stop.is_set():
            now = time.monotonic()
            if now - heard > every + patience or (not up and now - began > _JOIN_SEC):
                return
            if now - pinged >= every:
                pinged = now
                conn.send("2")
            packet = conn.receive()
            if packet is None:
                yield None
                continue
            heard = time.monotonic()
            if packet.startswith("0"):
                hello = json.loads(packet[1:])
                every, patience = max(1.0, hello["pingInterval"] / 1000), max(5.0, hello["pingTimeout"] / 1000)
            elif packet.startswith("2"):
                conn.send("3" + packet[1:])
            elif packet.startswith(("1", "41", "44")):
                return
            elif packet.startswith("42"):
                name, data = _event(packet)
                if name == "SYSTEM":
                    kind, more = data.get("type"), data.get("data") or {}
                    if kind == "connected":
                        key = urllib.parse.quote(str(more["sessionKey"]), safe="")
                        _call("POST", f"/open/v1/sessions/events/subscribe/chat?sessionKey={key}", load, save)
                    elif kind == "subscribed" and more.get("eventType") == "CHAT":
                        up = True
                        yield Up()
                    elif kind == "revoked":
                        raise Trouble("치지직에서 채팅 읽기 허락이 풀렸어요. 다시 로그인해 주세요.", final=True)
                elif name == "CHAT":
                    yield Said(str(data.get("senderChannelId") or ""), _EMOJI_RE.sub(" ", str(data.get("content") or "")))
    finally:
        conn.close()


# --- 로그인 ---
def login(client_id: str, secret: str, stop: threading.Event, done: Callable[[dict[str, str], str], None], theme: str = "") -> dict[str, str]:
    """로그인 주소를 돌려주고, 허락한 뒤 돌아오는 것을 이 PC 안에서 기다려요. 끝나면 done(토큰들, 까닭)."""
    state = secrets.token_urlsafe(24)
    result: list[tuple[dict[str, str], str]] = []

    class Back(BaseHTTPRequestHandler):
        timeout = 5

        def do_GET(self) -> None:
            to = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(to.query)
            given = (query.get("state") or [""])[0]
            code = (query.get("code") or [""])[0]
            if to.path != "/chzzk" or not secrets.compare_digest(given.encode(), state.encode()):
                self._show(404, "이 주소로는 로그인할 수 없어요", "이 창을 닫고 투위치에서 로그인 단추를 다시 눌러 주세요.", bad=True)
                return
            fresh = None
            with contextlib.suppress(OSError, ValueError, KeyError, AttributeError):
                if code:
                    fresh = _token({"grantType": "authorization_code", "clientId": client_id, "clientSecret": secret, "code": code, "state": state})
            why = "" if fresh else "로그인이 되지 않았어요. 등록 값과 돌아올 주소를 확인하고 다시 눌러 주세요."
            result.append((fresh or {}, why))
            if why:
                self._show(200, "로그인이 되지 않았어요", "등록 값과 돌아올 주소를 확인하고, 투위치에서 다시 눌러 주세요.", bad=True)
            else:
                self._show(200, "로그인됐어요", "이 창을 닫고 투위치로 돌아가 주세요.")

        def _show(self, status: int, title: str, text: str, *, bad: bool = False) -> None:
            page = notice_page(theme, title, text, bad=bad, alone=True)
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(page)

        def log_message(self, *_args: object) -> None:
            """주소에 로그인 코드가 있어 콘솔에 적지 않아요."""

    class Desk(HTTPServer):
        allow_reuse_address = False  # 윈도우에서 켜 두면 다른 프로그램이 같은 포트를 가로챌 수 있어요.

        def handle_error(self, *_args: object) -> None:
            pass

    try:
        desk = Desk(("127.0.0.1", BACK_PORT), Back)
    except OSError as exc:
        raise Trouble(f"로그인하고 돌아올 자리({BACK_PORT}번 포트)를 다른 프로그램이 쓰고 있어요.") from exc
    desk.timeout = 0.5

    def wait() -> None:
        end = time.monotonic() + _LOGIN_SEC
        with desk:
            while not result and not stop.is_set() and time.monotonic() < end:
                desk.handle_request()
        if not stop.is_set():
            done(*(result[0] if result else ({}, "시간이 지나 로그인을 그만뒀어요. 다시 눌러 주세요.")))

    threading.Thread(target=wait, name="chzzk-login", daemon=True).start()
    return {"url": f"{LOGIN}?{urllib.parse.urlencode({'clientId': client_id, 'redirectUri': BACK, 'state': state})}", "code": ""}
