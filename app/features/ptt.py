"""누르고 말하기. 고리 이름은 features/__init__.py 에 있어요. 키는 app/hotkeys.py, 마이크는 app/ptt.py, 받아쓰기는 app/stt.py 가 해요."""

from __future__ import annotations

from datetime import datetime
import queue
import threading
import time
from typing import Any, NamedTuple

from .. import ptt
from .. import vault_text
from ..hotkeys import HoldKey, normalize

WAYS = ("api", "local")  # 쓰는 AI 열쇠로(소리가 바깥으로 나가요) · PC 안에서
DEFAULTS: dict[str, Any] = {"ptt_enabled": False, "ptt_key": "", "ptt_way": ""}  # 셋을 다 골라야 키를 잡아요.


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    cfg["ptt_enabled"] = raw.get("ptt_enabled") is True
    cfg["ptt_way"] = raw.get("ptt_way") if raw.get("ptt_way") in WAYS else ""
    try:
        key = normalize(str(raw.get("ptt_key") or ""))
    except ValueError:
        key = ""
    cfg["ptt_key"] = "" if key in (cfg["hotkey_capture"], cfg["hotkey_pause"]) else key  # 한 키를 둘이 못 써요.


class _Speech(NamedTuple):
    pcm: bytes
    way: str
    room: str
    turn: int  # 말할 때의 _Talk._turn


class _Talk:
    """키 하나를 맡아, 누른 동안 듣고 뗀 뒤 받아써서 채팅으로 보내요."""

    def __init__(self, engine: Any, store: Any) -> None:
        from .. import stt  # config 를 부르는 파일이라 여기서 가져와요.

        self._stt = stt
        self._engine = engine
        self._store = store
        self.local = stt.LocalModel(store.path.parent / "stt-model-small")
        self._key = HoldKey(self._down, self._up, ptt.MAX_SEC)
        self._sync_lock = threading.Lock()  # 키를 잡고 놓는 일만 지켜요. 키 스레드는 이 잠금을 안 써요.
        self._held_name = ""
        self._held = False
        self._picked = dict(DEFAULTS)
        self._recording: ptt.Recording | None = None
        self._way = self._room = ""
        self._turn = 0  # 끄거나 길을 바꿀 때마다 올려요. 그 앞에 한 말은 다시 켜도 안 보내요.
        self._turn_way = ""
        self._pressed = 0
        self._since = 0.0
        self._todo: queue.SimpleQueue[_Speech] = queue.SimpleQueue()
        self._waiting = 0
        self._count_lock = threading.Lock()
        self.downloading = False
        threading.Thread(target=self._work, name="ptt-listen", daemon=True).start()

    # --- 키 ---
    @staticmethod
    def _wanted(cfg: dict[str, Any]) -> str:
        return cfg["ptt_key"] if cfg["ptt_enabled"] and cfg["ptt_way"] else ""

    def sync(self) -> None:
        while True:
            cfg = self._store.get_config()
            picked = {name: cfg[name] for name in DEFAULTS}
            way = cfg["ptt_way"] if cfg["ptt_enabled"] else ""
            name = self._wanted(cfg)  # 잠금 밖에서 읽고, 그사이 바뀌었으면 한 번 더 돌아요.
            with self._sync_lock:
                self._picked = picked
                if way != self._turn_way:
                    self._turn_way = way
                    self._turn += 1
                moved = name != self._held_name
                if moved:
                    self._key.stop()
                    self._held_name = name
                    self._held = self._key.start(name)
            if not moved:
                now = self._store.get_config()
                if all(now[key] == value for key, value in picked.items()):
                    return
            elif name:
                threading.Thread(target=ptt.warm_up, name="ptt-warm-up", daemon=True).start()

    def _down(self) -> None:
        self._pressed = self._turn
        cfg = self._store.get_config()
        self._way = cfg["ptt_way"]
        why = self._why_not_now(cfg)
        if why:
            self._engine.emit_notice(why, "warn")
            return
        try:
            self._recording = ptt.Recording()
        except ptt.MicError as exc:
            self._engine.emit_notice(str(exc), "warn")
            return
        except Exception as exc:  # 여기서 새면 키 스레드가 끝나 다시 못 눌러요.
            self._engine.emit_notice(f"마이크를 열지 못했어요 ({type(exc).__name__}).", "err")
            return
        self._since = time.monotonic()
        self._room = self._engine._active_session_id
        self._engine.broadcast_state()

    def _up(self, cancelled: bool) -> None:
        recording, self._recording = self._recording, None
        if recording is None:
            return
        held_sec = time.monotonic() - self._since
        pcm = recording.stop()
        if not cancelled:
            if held_sec < ptt.MIN_SEC:
                self._engine._emit_repeating_notice("너무 짧아서 보내지 않았어요. 키를 누르고 있는 동안 말해 주세요.", "info")
            else:
                self._count(1)
                self._todo.put(_Speech(pcm, self._way, self._room, self._pressed))
        self._engine.broadcast_state()

    def _why_not_now(self, cfg: dict[str, Any]) -> str:
        if self._way == "local":
            why = self.local.why_not()
            if why:
                return why
        elif not self._store.has_credentials():
            stop = self._store.key_stop()
            if stop:
                return f"{stop['text']} {vault_text.WHERE_CHAT}"
            return "AI 열쇠가 없어요. 「연결」 탭에서 먼저 저장해 주세요."
        with self._engine._lock:
            return self._no_room_locked(cfg, self._way)

    def _no_room_locked(self, cfg: dict[str, Any], way: str) -> str:
        """호출 상한에 걸리면 그 까닭. 열쇠로 받아쓰면 받아쓰기와 답까지 두 번이 남아 있어야 해요."""
        if self._engine._limit_reached_locked(cfg):
            return self._engine._limit_words()
        waiting = self._engine._job_queue.qsize() + int(self._engine._in_job)
        if way == "api" and self._engine._sent_count + waiting + 2 > cfg["max_calls"]:
            return "호출이 한 번만 남아서 받아쓰지 않았어요. 받아쓰기와 답에 한 번씩 들어요. 「자동」 탭에서 「횟수 초기화」를 눌러 주세요."
        return ""

    # --- 받아쓰기 ---
    def _count(self, step: int) -> None:
        with self._count_lock:
            self._waiting += step

    def _work(self) -> None:
        while True:
            speech = self._todo.get()
            try:
                self._deliver(speech)
            except (self._stt.SttError, ValueError) as exc:
                self._engine.emit_notice(str(exc), "err")
            except Exception as exc:
                self._engine.emit_notice(f"말을 글로 바꾸지 못했어요 ({type(exc).__name__}). 다시 말해 주세요.", "err")
            finally:
                self._count(-1)
                self._engine.broadcast_state()

    def _allowed(self, speech: _Speech) -> bool:
        """말한 뒤로 끄거나 길을 바꾸지 않았는가. 허락한 길로만 보내요."""
        cfg = self._store.get_config()
        return cfg["ptt_enabled"] and cfg["ptt_way"] == speech.way and speech.turn == self._turn

    def _deliver(self, speech: _Speech) -> None:
        why = ptt.why_silent(speech.pcm)
        if why:
            self._engine.emit_notice(why, "warn")
            return
        if not self._allowed(speech):
            return
        text = self._hear_by_api(speech.pcm) if speech.way == "api" else self.local.hear(speech.pcm)
        if not self._allowed(speech):  # 받아쓰는 몇 초 사이에 껐을 수도 있어요.
            return
        if not text:
            self._engine.emit_notice("말을 알아듣지 못했어요. 조금 더 또렷하게 다시 말해 주세요.", "warn")
            return
        with self._engine._lock:
            moved = self._engine._active_session_id != speech.room
            piloting = self._engine._pilot_active_locked()
        if moved:
            self._engine.emit_notice("말하는 사이 대화방이 바뀌어서 보내지 않았어요.", "warn")
            return
        # 대리 플레이 중에 화면을 붙이면 채팅이 조작 지시로 이어져요. 글만 보내 보통 채팅으로 둬요.
        res = self._engine.send_user_message(text, attach_screen=not piloting)
        if not res["ok"]:
            self._engine.emit_notice(res["error"], "warn")

    def _hear_by_api(self, pcm: bytes) -> str:
        store, engine = self._store, self._engine
        stopped = store.wait_for_key()
        if stopped:
            raise self._stt.SttError(f"{stopped} {vault_text.WHERE_CHAT}")
        cfg, *found = store.connection()
        vertex, keys = cfg["provider"] == "vertex_sa", self._stt.Keys(*found)
        with engine._lock:
            why = self._no_room_locked(cfg, "api")
            if why:
                raise self._stt.SttError(why)
            engine._sent_count += 1
        try:
            heard = self._stt.by_api(cfg, keys, pcm)
        except self._stt.SttError as exc:
            slot = "vertex" if vertex else "gemini" if cfg["provider"] == "gemini_native" else "openai"
            secret = (keys.vertex_sa or {}).get("private_key", "") if vertex else keys.api_key
            _, note = store.vault_refused(slot, secret, exc.status, str(exc), cfg)
            if not note:
                raise
            raise self._stt.SttError(f"{exc} {note}") from exc
        with engine._lock:
            engine._spent["calls"] += 1
            if heard.usd is not None:
                engine._spent["priced"] += 1
                engine._spent["usd"] += heard.usd
        engine._append_log_line(
            "usage.jsonl",
            {"ts": datetime.now().isoformat(timespec="seconds"), "kind": "listen", "model": heard.model, "audio_sec": round(ptt.seconds(pcm), 1), **heard.usage},
        )
        return heard.text

    # --- PC 안 모델 받기 ---
    def download(self) -> None:
        with self._count_lock:
            if self.downloading:
                return
            self.downloading = True
        threading.Thread(target=self._download, name="ptt-model", daemon=True).start()

    def _download(self) -> None:
        self._engine.broadcast_state()
        try:
            self.local.download()
            self._engine.emit_notice("받아쓰기 모델을 다 받았어요. 이제 키를 누르고 말해 주세요.", "ok")
        except self._stt.SttError as exc:
            self._engine.emit_notice(str(exc), "err")
        finally:
            self.downloading = False
            self._engine.broadcast_state()

    def state(self) -> dict[str, Any]:
        doing = "listening" if self._recording is not None else "writing" if self._waiting else ""
        # 고른 값도 실어요. 다른 창에서 바꾸면 화면에는 상태만 와요.
        return {**self._picked, "held": self._held, "doing": doing, "downloading": self.downloading}


_talk: _Talk | None = None


def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    global _talk
    _talk = _Talk(engine, store)
    _talk.sync()


def on_config(cfg: dict[str, Any]) -> None:
    if _talk is None:
        return
    _talk.sync()
    if not cfg["ptt_enabled"] or cfg["ptt_way"] != "local":
        _talk.local.unload()


def state_extra() -> dict[str, Any] | None:
    return _talk.state() if _talk is not None else None


def _get_ready(handler: Any, query: str) -> None:
    """설정 칸에 보여 줄 것: 마이크와 두 길을 지금 쓸 수 있는지."""
    from .. import stt

    if _talk is None:
        raise ValueError("투위치를 다시 켜 주세요.")
    handler._send_json(
        {
            "mic": ptt.why_not(),
            "api": stt.api_plan(handler.server.config_store.get_config()),
            "local": {"why": _talk.local.why_not(), "can_download": _talk.local.why_not() == stt.LOCAL_NO_MODEL, "mb": stt.LOCAL_MB},
        }
    )


def _post_download(handler: Any) -> None:
    if _talk is None:
        raise ValueError("투위치를 다시 켜 주세요.")
    why = _talk.local.why_not()
    from .. import stt

    if why == stt.LOCAL_NO_PART:
        raise ValueError(why)
    if why:
        _talk.download()
    handler._send_json({"ok": True})


GET_ROUTES = {"/api/ptt/ready": _get_ready}
POST_ROUTES = {"/api/ptt/model": _post_download}
