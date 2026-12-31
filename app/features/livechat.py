"""방송 채팅 읽기. 고리 이름은 features/__init__.py 에 있어요. 채팅을 받아 오는 일은 app/livechat 이 해요.

시청자 글은 메모리에만 두고, 다음 반응에 인용으로 한 번 실은 뒤 잊어요. 대리 플레이를 켜 두면 아예 읽지 않아요.
"""

from __future__ import annotations

from collections import OrderedDict
import contextlib
import json
import queue
import threading
import time
from typing import Any

from ..livechat import Gone, Item, Reader, Said, Trouble, chzzk, twitch
from ..livechat.digest import AGE_SEC, Digest

DEFAULTS: dict[str, Any] = {
    "livechat_enabled": False,
    "livechat_platform": "twitch",
    "livechat_private_channel": "",  # 이름에 private · secret 이 있어 설정 내보내기 · 불러오기에서 저절로 빠져요.
    "livechat_on_overlay": False,
    "livechat_secret_enc": "",  # 등록 값과 로그인을 다른 키와 같은 방법(DPAPI)으로 잠근 한 덩이
}
PLATFORMS = ("twitch", "chzzk")
_PUSH_SEC = 1.0
_SEEN_LIMIT = 2048
_OVERLAY_SEC = 3.0  # 채팅이 빨라도 캐릭터 대사가 밀려나지 않게 뜸하게 띄워요.


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    from ..config import _to_bool

    cfg["livechat_enabled"] = _to_bool(raw.get("livechat_enabled"), False)
    cfg["livechat_on_overlay"] = _to_bool(raw.get("livechat_on_overlay"), False)
    if raw.get("livechat_platform") in PLATFORMS:
        cfg["livechat_platform"] = raw["livechat_platform"]
    cfg["livechat_private_channel"] = twitch.channel_name(raw.get("livechat_private_channel"))
    enc = raw.get("livechat_secret_enc")
    cfg["livechat_secret_enc"] = enc if isinstance(enc, str) and len(enc) <= 32768 else ""


def _open_secrets(enc: str) -> dict[str, str]:
    from ..config import unprotect_secret

    try:
        kept = json.loads(unprotect_secret(enc) or "{}")
    except ValueError:
        return {}
    return {str(k): str(v) for k, v in kept.items()} if isinstance(kept, dict) else {}


class _Live:
    """켜고 끄기와 지금 상태. _lock 을 쥔 채로는 엔진이나 설정을 부르지 않아요."""

    def __init__(self, engine: Any, store: Any) -> None:
        self._engine, self._store = engine, store
        self._lock = threading.Lock()
        self._push_lock = threading.Lock()
        self._closed = False
        self._captions: dict[str, tuple[float, str, str]] = {}
        self._save_lock = threading.Lock()  # 등록 값을 읽고 고쳐 쓰는 동안만. 고리에서는 잡지 않아요.
        self._digest = Digest()
        self._seen: OrderedDict[str, float] = OrderedDict()
        self._reader: Reader | None = None
        self._want: tuple[Any, ...] | None = None
        self._round = 0  # 등록 값이나 로그인을 사용자가 바꿀 때마다 올려 새로 붙게 해요.
        self._level, self._text = "off", ""
        self._enc: str | None = None
        self._has: dict[str, bool] = {}
        self._login: dict[str, str] = {}
        self._login_stop = threading.Event()
        self._pushed: dict[str, Any] = {}
        self._pushed_at = self._shown_at = 0.0

    # --- 켜고 끄기 ---
    def _plan(self, cfg: dict[str, Any]) -> tuple[tuple[Any, ...] | None, str, str]:
        """(붙을 곳, 상태, 글). 붙지 않을 때는 붙을 곳이 None 이에요."""
        if not cfg["livechat_enabled"]:
            return None, "off", ""
        if cfg.get("pilot_enabled"):
            return None, "rest", "대리 플레이가 켜져 있어 채팅 읽기를 쉬어요. 시청자 말이 게임을 조종하지 못하게 하려는 거예요."
        if cfg["livechat_platform"] == "chzzk":
            if not self._has["chzzk_keys"]:
                return None, "need", "등록이 필요해요. 치지직 개발자 센터에서 앱을 등록하고 아래에 값을 넣어 주세요."
            if not self._has["chzzk_login"]:
                return None, "need", "치지직 로그인이 필요해요."
            return ("chzzk", self._round), "", ""
        if not cfg["livechat_private_channel"]:
            return None, "need", "채널 이름을 넣어 주세요."
        return ("twitch", cfg["livechat_private_channel"], self._round), "", ""

    def apply(self) -> None:
        while True:
            cfg = self._store.get_config()
            with self._lock:
                if self._closed:
                    return
                if not cfg.get("livechat_on_overlay") or not cfg.get("overlay_enabled"):
                    self._remove_captions_locked()
                if not cfg["livechat_enabled"]:
                    self._login_stop.set()
                    self._login = {}
                if cfg["livechat_secret_enc"] != self._enc:
                    self._enc = cfg["livechat_secret_enc"]
                    kept = _open_secrets(self._enc)
                    self._has = {
                        "chzzk_keys": bool(kept.get("chzzk_id") and kept.get("chzzk_secret")),
                        "chzzk_login": bool(kept.get("chzzk_refresh")),
                        "twitch_id": bool(kept.get("twitch_id")),
                        "twitch_login": bool(kept.get("twitch_refresh")),
                    }
                want, level, text = self._plan(cfg)
                if want != self._want or want is None:
                    self._quit_locked()
                    self._want = want
                    if want is None:
                        self._level, self._text = level, text
                    else:
                        self._level, self._text = "wait", "채팅을 연결하고 있어요."
                        self._reader = Reader(self._source(want), self._tell, self._take)
                        self._reader.start()
            if self._store.get_config() == cfg:  # 그사이 설정이 또 바뀌었으면(대리 플레이를 켰다든지) 그것까지 맞춰요.
                break
        self.push(force=True)

    def _source(self, want: tuple[Any, ...]):
        if want[0] == "chzzk":
            return lambda stop: chzzk.read(stop, self.load, self._renewed)
        return lambda stop: twitch.read(want[1], stop, self.load, self._renewed)

    def _quit_locked(self) -> None:
        if self._reader is not None:
            self._reader.stop()
            self._reader = None
        self._digest.clear()
        self._seen.clear()
        self._remove_captions_locked()
        self._shown_at = 0.0

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._quit_locked()
            self._want = None
            self._login_stop.set()
            self._login = {}
            self._level, self._text = "off", ""

    # --- 읽는 스레드가 불러요 ---
    def _tell(self, reader: Reader, level: str, text: str) -> None:
        with self._lock:
            if reader is not self._reader:
                return
            self._level, self._text = level, text
            if level in ("wait", "err"):
                self._digest.clear()  # 끊긴 동안 지워진 글을 알 수 없어요.
                self._remove_captions_locked()
            if level == "err":
                self._seen.clear()
                self._reader = None
        self.push(force=True)

    def _take(self, reader: Reader, item: Item) -> None:
        cfg = self._store.get_config() if isinstance(item, Said) else {}
        with self._lock:
            if self._closed or reader is not self._reader:
                return
            # 잠깐 끊겼다 다시 온 글도 한 번만 써. 본문은 남기지 않아.
            now = time.monotonic()
            while self._seen and next(iter(self._seen.values())) <= now:
                self._seen.popitem(last=False)
            if isinstance(item, Said):
                if not cfg.get("livechat_enabled") or cfg.get("pilot_enabled") or self._plan(cfg)[0] != self._want:
                    return
                if item.id:
                    if item.id in self._seen:
                        return
                    self._seen[item.id] = now + AGE_SEC
                    if len(self._seen) > _SEEN_LIMIT:
                        self._seen.popitem(last=False)
                text = self._digest.add(item)
                if text:
                    self._show_locked(text, item, cfg)
            elif isinstance(item, Gone):
                self._digest.remove(item)
                self._remove_captions_locked(item)
        self.push()

    def _remove_captions_locked(self, gone: Gone | None = None) -> None:
        if not self._captions:
            return
        from . import overlay

        now = time.monotonic()
        with overlay._open_lock:
            for mid, (until, ident, user) in list(self._captions.items()):
                if until <= now:
                    self._captions.pop(mid)
                    continue
                if gone and (gone.id != ident if gone.id else bool(gone.user and gone.user != user)):
                    continue
                self._captions.pop(mid)
                for q in overlay._open:
                    # 아직 기다리는 자막은 보내지 않아. 이미 보냈으면 지우기를 먼저 알려.
                    with q.mutex:
                        if q.queue and q.queue[0][0] is None:
                            continue
                        for i, (event, data) in enumerate(q.queue):
                            if event == "message" and data.get("id") == mid:
                                del q.queue[i]
                                q.not_full.notify()
                                break
                        else:
                            q.queue.appendleft(("message_deleted", {"id": mid}))
                            q.not_empty.notify()

    def _show_locked(self, text: str, item: Said, cfg: dict[str, Any]) -> None:
        """방송 자막 화면에만 보내요. 대화 기록에는 남지 않아요."""
        from . import overlay

        now = time.monotonic()
        if now - self._shown_at < _OVERLAY_SEC:
            return
        if not (cfg["livechat_on_overlay"] and cfg["overlay_enabled"]) or cfg.get("pilot_enabled"):
            return
        self._shown_at = now
        line = text if cfg["overlay_show_name"] else f"시청자: {text}"
        mid = f"chat-{now}"
        with overlay._open_lock:
            for q in overlay._open:
                with contextlib.suppress(queue.Full):
                    q.put_nowait(("message", {"id": mid, "role": "assistant", "speaker": "시청자", "text": line,
                                              "_overlay_room": self._engine._active_session_id}))
                    self._captions[mid] = (now + overlay.HOLD_SEC[1], item.id, item.user)
        self._captions = {k: v for k, v in self._captions.items() if v[0] > now}

    # --- 화면 ---
    def view(self) -> dict[str, Any]:
        with self._lock:
            return {"level": self._level, "text": self._text, "lines": self._digest.count(), **self._has, "login": dict(self._login), "back": chzzk.BACK}

    def push(self, force: bool = False) -> None:
        with self._push_lock:
            now = time.monotonic()
            if not force and now - self._pushed_at < _PUSH_SEC:
                return
            view = self.view()
            if view != self._pushed:
                self._pushed, self._pushed_at = view, now
                self._engine._broadcast("livechat", view)

    # --- AI 요청 ---
    def note(self) -> str:
        with self._lock:
            return self._digest.take() if self._reader is not None else ""

    # --- 등록 값과 로그인 ---
    def load(self) -> dict[str, str]:
        return _open_secrets(self._store.get_config()["livechat_secret_enc"])

    def _keep_locked(self, kept: dict[str, str]) -> None:
        from ..config import protect_secret

        kept = {k: v for k, v in kept.items() if v}
        self._store.update({"livechat_secret_enc": protect_secret(json.dumps(kept)) if kept else ""})

    def _renewed(self, old: str, fresh: dict[str, str]) -> None:
        """읽는 중에 새로 받은 토큰. 그사이 로그아웃했거나 다시 로그인했으면 버려요."""
        slot = next(k for k in fresh if k.endswith("_refresh"))
        with self._save_lock:
            kept = self.load()
            if kept.get(slot, "") != old:
                return
            self._keep_locked(kept | fresh)
            with self._lock:
                self._has[slot.replace("_refresh", "_login")] = bool(fresh[slot])

    def change(self, platform: str, fresh: dict[str, str]) -> None:
        """사용자가 등록 값이나 로그인을 바꿨어요. 빈 값은 지워요. 하던 로그인은 그만둬요."""
        with self._save_lock:
            with self._lock:
                self._login_stop.set()
                self._login = {}
            self._keep_locked(self.load() | {f"{platform}_{k}": v for k, v in fresh.items()})
            with self._lock:
                self._round += 1
        self.apply()

    def login(self, platform: str) -> dict[str, str]:
        try:
            return self._login_start(platform)
        except ValueError:
            self.push(force=True)
            raise

    def _login_start(self, platform: str) -> dict[str, str]:
        stop = threading.Event()
        with self._save_lock:
            kept = self.load()
            with self._lock:
                if self._closed:
                    raise ValueError("채팅 읽기를 종료했어요.")
                self._login_stop.set()
                self._login_stop = stop
                self._login = {}

        def done(fresh: dict[str, str], why: str) -> None:
            saved = False
            if fresh:
                with self._save_lock:
                    with self._lock:
                        if stop.is_set():
                            return
                        self._login = {"platform": platform, "error": why} if why else {}
                    try:
                        self._keep_locked(self.load() | {f"{platform}_{k.removeprefix(f'{platform}_')}": v for k, v in fresh.items()})
                    except OSError:
                        with self._lock:
                            if not stop.is_set():
                                self._login = {"platform": platform, "error": "로그인을 저장하지 못했어요. 다시 눌러 주세요."}
                    else:
                        with self._lock:
                            stop.set()
                            self._login = {}
                            self._round += 1
                        saved = True
            else:
                with self._lock:
                    if stop.is_set():
                        return
                    self._login = {"platform": platform, "error": why} if why else {}
                    stop.set()
            if saved:
                self.apply()
            else:
                self.push(force=True)

        if platform == "chzzk":
            if not (kept.get("chzzk_id") and kept.get("chzzk_secret")):
                raise ValueError("등록이 필요해요. Client ID 와 Secret 을 먼저 저장해 주세요.")
            for _ in range(20):  # 방금 그만둔 로그인이 포트를 놓을 틈을 줘요.
                try:
                    shown = chzzk.login(kept["chzzk_id"], kept["chzzk_secret"], stop, done, str(self._store.get_config().get("theme") or ""))
                    break
                except Trouble as exc:
                    trouble = exc
                    time.sleep(0.1)
            else:
                raise ValueError(str(trouble))
        else:
            if not kept.get("twitch_id"):
                raise ValueError("등록이 필요해요. Client ID 를 먼저 저장해 주세요.")
            try:
                shown = twitch.login(kept["twitch_id"], stop, done)
            except Trouble as exc:
                raise ValueError(str(exc)) from exc
        with self._lock:
            if not stop.is_set():
                self._login = {"platform": platform, **shown}
        self.push(force=True)
        return shown


_live: _Live | None = None


def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    global _live
    if _live is not None:
        _live.close()
    _live = _Live(engine, store)
    _live.apply()


def on_config(cfg: dict[str, Any]) -> None:
    if _live is not None:
        _live.apply()


def state_extra() -> dict[str, Any] | None:
    return _live.view() if _live is not None else None


OUTSIDE = True


def prompt_notes(cfg: dict[str, Any], purpose: str) -> str:
    # 틀도 대리 플레이에는 붙이지 않지만, 여기서도 화면 반응과 말 걸기에만 내줘요.
    if _live is None or purpose not in ("watch", "chat") or not cfg.get("livechat_enabled") or cfg.get("pilot_enabled"):
        return ""
    return _live.note()


# --- 길 ---
def _asked(handler: Any) -> tuple[_Live, str, dict[str, Any]]:
    body = handler._read_json()
    if _live is None or body.get("platform") not in PLATFORMS:
        raise ValueError("어느 방송 채팅인지 알 수 없어요.")
    return _live, body["platform"], body


def _post_keys(handler: Any) -> None:
    live, platform, body = _asked(handler)
    fresh = {"id": "", "secret": "", "access": "", "refresh": ""}
    if not body.get("clear"):
        names = ("id", "secret") if platform == "chzzk" else ("id",)
        for name in names:
            fresh[name] = str(body.get(name) or "").strip()
            if not fresh[name] or len(fresh[name]) > 200 or not fresh[name].isascii() or not fresh[name].isprintable():
                raise ValueError("값을 다시 확인해 주세요. 비어 있거나 쓸 수 없는 글자가 있어요.")
    live.change(platform, fresh)
    handler._send_json({"ok": True})


def _post_login(handler: Any) -> None:
    live, platform, _body = _asked(handler)
    handler._send_json({"ok": True, **live.login(platform)})


def _post_logout(handler: Any) -> None:
    live, platform, _body = _asked(handler)
    live.change(platform, {"access": "", "refresh": ""})
    handler._send_json({"ok": True})


POST_ROUTES = {"/api/livechat/keys": _post_keys, "/api/livechat/login": _post_login, "/api/livechat/logout": _post_logout}
