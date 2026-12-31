"""트위치 채팅 읽기. 채널 이름만 있으면 로그인 없이 읽기 전용으로 받아요(보내는 기능은 없어요).

로그인은 안 해도 돼요. 앱을 「공개(Public)」로 등록한 사람만 비밀 값 없는 기기 코드 방식으로 할 수 있어요.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import random
import re
import socket
import ssl
import threading
import time

import requests

from . import Gone, Item, Said, Trouble, Up

HOST = "irc.chat.twitch.tv"
PORT = 6697
AUTH = "https://id.twitch.tv/oauth2"
_JOIN_SEC = 15.0
_QUIET_SEC = 60.0  # 이만큼 조용하면 살아 있는지 물어보고, 또 이만큼 답이 없으면 끊긴 것으로 봐요.
_MAX_LINE = 32 * 1024
_CHANNEL_RE = re.compile(r"(?:https?://)?(?:(?:www|m)\.)?(?:twitch\.tv/)?[@#]?([a-z0-9_]{2,25})/?(?:\?.*)?", re.IGNORECASE)
_LINE_RE = re.compile(r"(?:@(?P<tags>\S+) +)?(?::(?P<who>\S+) +)?(?P<cmd>\S+)(?P<rest>.*)", re.DOTALL)
_refresh_lock = threading.Lock()

Load = Callable[[], dict[str, str]]
Save = Callable[[str, dict[str, str]], None]


def channel_name(raw: object) -> str:
    """채널 이름이나 채널 주소에서 이름만. 알아볼 수 없으면 빈 글자예요."""
    found = _CHANNEL_RE.fullmatch(str(raw or "").strip())
    return found[1].lower() if found else ""


def parse(line: str) -> tuple[dict[str, str], str, str, list[str]]:
    """IRC 한 줄 → (꼬리표, 보낸 이, 명령, 값들)"""
    m = _LINE_RE.fullmatch(line)
    if m is None:
        return {}, "", "", []
    tags = dict(part.partition("=")[::2] for part in (m["tags"] or "").split(";") if part)
    front, colon, last = f" {m['rest'].lstrip(' ')}".partition(" :")
    return tags, (m["who"] or "").partition("!")[0], m["cmd"], [*front.split(), *([last] if colon else [])]


def _dial() -> socket.socket:
    raw = socket.create_connection((HOST, PORT), timeout=10)
    try:
        return ssl.create_default_context().wrap_socket(raw, server_hostname=HOST)
    except BaseException:
        raw.close()
        raise


def read(channel: str, stop: threading.Event, load: Load = dict, save: Save = lambda old, new: None) -> Iterator[Item]:
    nick, token = _account(load, save)
    conn = _dial()

    def send(*lines: str) -> None:
        conn.sendall("".join(f"{line}\r\n" for line in lines).encode())

    try:
        conn.settimeout(10)
        send(
            "CAP REQ :twitch.tv/tags twitch.tv/commands",
            *([f"PASS oauth:{token}"] if token else []),
            f"NICK {nick or f'justinfan{random.randint(10000, 99999)}'}",
            f"JOIN #{channel}",
        )
        conn.settimeout(1.0)
        buf = b""
        joined = False
        began = heard = time.monotonic()
        asked = False
        while not stop.is_set():
            now = time.monotonic()
            if not joined and now - began > _JOIN_SEC:
                raise Trouble("채널을 찾지 못했어요. 이름이 맞는지 봐 주세요.")
            if now - heard > _QUIET_SEC * 2:
                return
            if now - heard > _QUIET_SEC and not asked:
                asked = True
                send("PING :twoitch")
            try:
                got = conn.recv(16384)
            except TimeoutError:
                yield None
                continue
            if not got:
                return
            heard, asked = time.monotonic(), False
            *lines, buf = (buf + got).split(b"\n")
            if len(buf) > _MAX_LINE:
                raise ValueError
            for raw in lines:
                tags, who, cmd, args = parse(raw.decode("utf-8", errors="replace").rstrip("\r"))
                if cmd == "PING":
                    send(f"PONG :{args[-1] if args else ''}")
                elif cmd == "RECONNECT":
                    return
                elif cmd == "ROOMSTATE" and not joined:
                    joined = True
                    yield Up()
                elif cmd == "PRIVMSG" and len(args) == 2:
                    text = args[1].removeprefix("\x01ACTION ").removesuffix("\x01")
                    yield Said(tags.get("user-id") or who, text, tags.get("id", ""))
                elif cmd == "CLEARMSG" and tags.get("target-msg-id"):
                    yield Gone(id=tags["target-msg-id"])
                elif cmd == "CLEARCHAT":
                    yield Gone(user=tags.get("target-user-id") or (args[1] if len(args) > 1 else ""))
                elif cmd == "NOTICE" and tags.get("msg-id") in ("msg_channel_suspended", "msg_banned"):
                    raise Trouble("이 채널의 채팅은 읽을 수 없어요. 채널이 닫혔거나 막혀 있어요.", final=True)
    finally:
        conn.close()


# --- 로그인(안 해도 돼요) ---
def _account(load: Load, save: Save) -> tuple[str, str]:
    """(이름, 토큰). 로그인을 안 했거나 풀렸으면 빈 글자 둘이고, 그때는 이름 없이 읽어요."""
    with _refresh_lock:
        kept = load()
        token = kept.get("twitch_access", "")
        for renewed in (False, True):
            if not token:
                return "", ""
            res = requests.get(f"{AUTH}/validate", headers={"Authorization": f"OAuth {token}"}, timeout=10)
            if res.ok:
                return str(res.json()["login"]), token
            if res.status_code != 401:
                raise OSError
            old = kept.get("twitch_refresh", "")
            if renewed or not old:
                break
            body = {"client_id": kept.get("twitch_id", ""), "grant_type": "refresh_token", "refresh_token": old}
            res = requests.post(f"{AUTH}/token", data=body, timeout=10)
            if res.status_code in (400, 401):
                break  # 갱신 토큰이 못 쓰게 됐다는 답은 이 둘뿐이에요.
            if not res.ok:
                raise OSError  # 쉬어 달라(429) · 늦음(408) · 잠깐 막힘(403 · 5xx)이면 로그인을 두고 나중에 다시 해요.
            fresh = res.json()
            token = str(fresh["access_token"])
            save(old, {"twitch_access": token, "twitch_refresh": str(fresh["refresh_token"])})
        save(kept.get("twitch_refresh", ""), {"twitch_access": "", "twitch_refresh": ""})
        return "", ""


def login(client_id: str, stop: threading.Event, done: Callable[[dict[str, str], str], None]) -> dict[str, str]:
    """기기 코드를 받아 돌려줘요. 사용자가 허락하면 done(토큰들, "") · 안 되면 done({}, 까닭)."""
    ask = {"client_id": client_id, "scopes": "chat:read"}
    try:
        res = requests.post(f"{AUTH}/device", data=ask, timeout=10)
    except OSError as exc:
        raise Trouble("트위치 로그인 서버에 닿지 못했어요. 인터넷 연결을 확인하고 다시 눌러 주세요.") from exc
    if not res.ok:
        raise Trouble("트위치가 이 Client ID 를 받지 않았어요. 「공개(Public)」 앱의 ID 인지 봐 주세요.")
    got = res.json()
    url = str(got["verification_uri"])
    if not url.startswith("https://"):
        raise ValueError("트위치가 보낸 로그인 주소가 이상해요.")
    end = time.monotonic() + float(got["expires_in"])
    ask |= {"device_code": str(got["device_code"]), "grant_type": "urn:ietf:params:oauth:grant-type:device_code"}

    def wait() -> None:
        while not stop.wait(max(1.0, float(got.get("interval") or 5))):
            if time.monotonic() > end:
                return done({}, "시간이 지나 코드가 끝났어요. 다시 눌러 주세요.")
            try:
                res = requests.post(f"{AUTH}/token", data=ask, timeout=10)
                fresh = res.json()
                if res.ok:
                    return done({"twitch_access": str(fresh["access_token"]), "twitch_refresh": str(fresh["refresh_token"])}, "")
                if res.status_code < 500 and fresh.get("message") not in ("authorization_pending", "slow_down"):
                    return done({}, "로그인이 되지 않았어요. 다시 눌러 주세요.")
            except (OSError, ValueError, KeyError, AttributeError):
                continue  # 잠깐 끊긴 것일 수 있어 코드가 끝날 때까지 다시 물어요.

    threading.Thread(target=wait, name="twitch-login", daemon=True).start()
    return {"url": url, "code": str(got["user_code"])}
