"""누르고 말하기. 고리 이름은 features/__init__.py 에 있어요. 키는 app/hotkeys.py, 마이크는 app/ptt.py, 받아쓰기는 app/stt.py 가 해요."""

from __future__ import annotations

import contextlib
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
    turn: int  # 말할 때 저장된 설정의 회차예요.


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
        self._finishing: threading.Thread | None = None
        self._picked = dict(DEFAULTS)
        self._recording: ptt.Recording | None = None
        self._mic_lock = threading.Lock()
        self._mic_owner: threading.Thread | None = None
        self._way = self._room = ""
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

    def _after_release(self, previous: threading.Thread) -> None:
        previous.join()
        with self._sync_lock:
            if self._finishing is not previous:
                return
            self._finishing = None
        if not self._engine._shutdown_event.is_set():
            self.sync(retry=False)
            with contextlib.suppress(Exception):
                self._engine.broadcast_state()

    def sync(self, *, retry: bool = True) -> None:
        while True:
            cfg = self._store.get_config()
            picked = {name: cfg[name] for name in DEFAULTS}
            name = self._wanted(cfg)  # 잠금 밖에서 읽고, 그사이 바뀌었으면 한 번 더 돌아요.
            with self._sync_lock:
                self._picked = picked
                moved = name != self._held_name or (bool(name) and not self._held)
                if moved:
                    self._key.stop()
                    self._held_name = name
                    self._held = self._key.start(name)
                    if retry and name and not self._held:
                        old = getattr(self._key, "finishing", None)
                        if old is not None and old is not self._finishing:
                            # 녹음기를 닫는 일이 늦어졌을 때만, 끝난 뒤 최신 설정을 한 번 더 봐요.
                            self._finishing = old
                            threading.Thread(target=self._after_release, args=(old,), name="ptt-release", daemon=True).start()
                warm = moved and name and self._held
            if warm:
                threading.Thread(target=ptt.warm_up, name="ptt-warm-up", daemon=True).start()
            # 다른 프로그램이 쓰는 키는 다음 설정 알림 때 다시 봐요.
            now = self._store.get_config()
            if all(now[key] == value for key, value in picked.items()):
                if not self._wanted(now) or now["ptt_way"] != "local":
                    self.local.unload()
                return

    def _down(self) -> None:
        # 예전 단축키의 마이크 열기가 늦어져도, 새 키와 같은 녹음기를 덮어쓰지 않아요.
        if not self._mic_lock.acquire(blocking=False):
            return
        self._mic_owner = threading.current_thread()
        failure = None
        try:
            self._start_recording()
        except Exception as exc:
            recording, self._recording = self._recording, None
            if recording is not None:
                with contextlib.suppress(Exception):
                    recording.stop()
            failure = exc
        finally:
            if self._recording is None:
                self._mic_owner = None
                self._mic_lock.release()
        if failure is not None:
            self._recording_failed(failure, opening=True)

    def _start_recording(self) -> None:
        with self._engine._lock:
            if self._engine._shutdown_event.is_set():
                return
            self._room = self._engine._active_session_id
            self._pressed, cfg = self._store.ptt_start()
        if not self._wanted(cfg):
            return  # 설정에서 끈 직후 늦게 들어온 누름은 무시해요.
        self._way = cfg["ptt_way"]
        why = self._why_not_now(cfg)
        if why:
            raise ptt.MicError(why)
        self._recording = ptt.Recording()
        self._since = time.monotonic()
        if self._pressed != self._store.ptt_turn or self._engine._shutdown_event.is_set():
            recording, self._recording = self._recording, None
            recording.stop()
            return
        self._engine.broadcast_state()

    def _up(self, cancelled: bool) -> None:
        if self._mic_owner is not threading.current_thread():
            return
        failure = None
        try:
            self._finish_recording(cancelled)
        except Exception as exc:
            failure = exc
        finally:
            self._mic_owner = None
            self._mic_lock.release()
        if failure is not None:
            self._recording_failed(failure)

    def _recording_failed(self, exc: Exception, *, opening: bool = False) -> None:
        # 오류를 알리는 중에 화면 연결이 끊겨도 다음 누름까지 막지 않아요.
        with contextlib.suppress(Exception):
            if isinstance(exc, ptt.MicError):
                self._engine.emit_notice(str(exc), "warn")
            else:
                why = "마이크를 열지 못했어요" if opening else "녹음을 마치지 못했어요"
                self._engine.emit_notice(f"{why} ({type(exc).__name__}). 다시 눌러 주세요.", "err")
        with contextlib.suppress(Exception):
            self._engine.broadcast_state()

    def _finish_recording(self, cancelled: bool) -> None:
        recording, self._recording = self._recording, None
        if recording is None:
            return
        held_sec = time.monotonic() - self._since
        pcm = recording.stop()
        if not cancelled and self._pressed == self._store.ptt_turn:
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
            except Exception as exc:
                # 화면 연결이 끊겨 오류조차 알리지 못해도 다음 말은 계속 받아요.
                with contextlib.suppress(Exception):
                    turn = getattr(exc, "notice_turn", speech.turn)
                    if self._allowed(speech._replace(turn=turn)) and self._wanted(self._store.get_config()):
                        message = str(exc) if isinstance(exc, (self._stt.SttError, ValueError)) else (
                            f"말을 글로 바꾸지 못했어요 ({type(exc).__name__}). 다시 말해 주세요."
                        )
                        self._engine.emit_notice(message, "err")
            finally:
                self._count(-1)
                with contextlib.suppress(Exception):
                    self._engine.broadcast_state()

    def _permission_locked(self, speech: _Speech) -> tuple[bool, bool]:
        if self._engine._shutdown_event.is_set() or speech.turn != self._store.ptt_turn:
            return False, False
        moved = self._engine._active_session_id != speech.room
        return not moved, moved

    def _tell_permission(self, allowed: bool, moved: bool) -> bool:
        if moved:
            self._engine.emit_notice("말하는 사이 대화방이 바뀌어서 보내지 않았어요.", "warn")
        return allowed

    def _allowed(self, speech: _Speech) -> bool:
        with self._engine._lock:
            permission = self._permission_locked(speech)
        return self._tell_permission(*permission)

    def _deliver(self, speech: _Speech) -> None:
        local_turn = self.local.turn()
        if not self._allowed(speech):
            return
        why = ptt.why_silent(speech.pcm)
        if why:
            self._engine.emit_notice(why, "warn")
            return
        text = self._hear_by_api(speech) if speech.way == "api" else self.local.hear(speech.pcm, local_turn)
        if text is None or not self._allowed(speech):  # 받아쓰는 몇 초 사이에 껐을 수도 있어요.
            return
        if speech.way == "local" and self.local.turn() != local_turn:
            return
        if not text:
            self._engine.emit_notice("말을 알아듣지 못했어요. 조금 더 또렷하게 다시 말해 주세요.", "warn")
            return
        with self._engine._lock:
            piloting = self._engine._pilot_active_locked()
        # 대리 플레이 중에 화면을 붙이면 채팅이 조작 지시로 이어져요. 글만 보내 보통 채팅으로 둬요.
        res = self._engine.send_user_message(text, attach_screen=not piloting, voice_from=(speech.room, speech.turn))
        if not res["ok"] and self._allowed(speech):
            self._engine.emit_notice(res["error"], "warn")

    def _hear_by_api(self, speech: _Speech) -> str | None:
        store, engine = self._store, self._engine
        def current() -> bool:
            with engine._lock:
                return self._permission_locked(speech)[0]

        stopped = store.wait_for_key(still_allowed=current)
        if not self._allowed(speech):
            return None
        if stopped:
            raise self._stt.SttError(f"{stopped} {vault_text.WHERE_CHAT}")
        cfg, *found = store.connection()
        if not self._allowed(speech):
            return None
        pcm = speech.pcm
        vertex, keys = cfg["provider"] == "vertex_sa", self._stt.Keys(*found)
        def check_permission(*, count: bool) -> bool:
            with engine._lock:
                allowed, moved = self._permission_locked(speech)
                if allowed:
                    why = store.verify_call_credentials(cfg, **keys._asdict()) or self._no_room_locked(store.get_config(), "api")
                    if why:
                        raise self._stt.SttError(why)
                    if count:
                        engine._sent_count += 1
            return self._tell_permission(allowed, moved)

        def before_send() -> bool:
            return check_permission(count=True)

        if not check_permission(count=False):  # 인증을 시작하기 전에도 먼저 확인해요.
            return None
        try:
            heard = self._stt.by_api(cfg, keys, pcm, before_send)
        except self._stt.SttError as exc:
            if exc.status is None or speech.turn != store.ptt_turn:
                raise
            slot = "vertex" if vertex else "gemini" if cfg["provider"] == "gemini_native" else "openai"
            secret = (keys.vertex_sa or {}).get("private_key", "") if vertex else keys.api_key
            _, note = store.vault_refused(slot, secret, exc.status, str(exc), cfg)
            if not note:
                raise
            refused = self._stt.SttError(f"{exc} {note}")
            refused.notice_turn = store.ptt_turn
            raise refused from exc
        if heard is None:
            return None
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
        try:
            with contextlib.suppress(Exception):
                self._engine.broadcast_state()
            self.local.download()
            cfg = self._store.get_config()
            guide = " 이제 키를 누르고 말해 주세요." if self._wanted(cfg) and cfg["ptt_way"] == "local" else ""
            with contextlib.suppress(Exception):
                self._engine.emit_notice("받아쓰기 모델을 다 받았어요." + guide, "ok")
        except self._stt.SttError as exc:
            with contextlib.suppress(Exception):
                self._engine.emit_notice(str(exc), "err")
        finally:
            with self._count_lock:
                self.downloading = False
            with contextlib.suppress(Exception):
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
