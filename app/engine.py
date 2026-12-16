"""화면 감시, 스마트 자동 트리거, 비동기 LLM 워커, SSE 브로드캐스트 엔진."""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import threading
import time
from typing import Any

from . import capture as default_capture
from . import card_loader
from . import llm_client as default_llm
from .config import ConfigStore
from .sessions import MAX_MEMORY_CHARS, SessionStore

_PASTEL_PALETTE = [
    "#f28b82",
    "#fbbc04",
    "#fff475",
    "#ccff90",
    "#a7ffeb",
    "#cbf0f8",
    "#aecbfa",
    "#d7aefb",
    "#fdcfe8",
    "#f6c28b",
    "#b7e4c7",
    "#a8dadc",
    "#cdb4db",
    "#ffafcc",
    "#bde0fe",
    "#ffd166",
    "#95d5b2",
    "#e5989b",
]
_PLAYER_COLOR = "#5b8def"
_SYSTEM_COLOR = "#94a3b8"
_MAX_STORED_MESSAGES = 400
_STABILITY_DIFF_LIMIT = 1.2
_FLAT_STD_LIMIT = 3.0
_STICKER_TOKEN_RE = re.compile(r"\[sticker:(st_[a-f0-9]{8})\]")
_MEMORY_SYSTEM_PROMPT = (
    "Summarize the earlier game-watching conversation concisely in Korean "
    "(5 to 10 short bullet points, max 1200 Korean chars). "
    "Focus on concrete story events, clues, passwords, choices, character names, and player preferences. "
    "Merge with the existing summary without duplication. Output plain text only."
)
_MIN_MANUAL_SUMMARIZE_MSGS = 4
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3\u3131-\u318e]")
_JA_SCRIPT_RE = re.compile(r"[\u3041-\u3096\u30a1-\u30fa\u4e00-\u9fff]")
_KANA_RE = re.compile(r"[\u3040-\u30ff]")
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")
_TTS_REPAIR_LANG_LABELS = {
    "ja": "natural spoken Japanese (日本語)",
    "ko": "natural spoken Korean (한국어)",
    "en": "natural spoken English",
}
_OPENAI_TTS_REPAIR_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "tts_translations",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "translations": {
                    "type": "array",
                    "items": {"type": "string"},
                }
            },
            "required": ["translations"],
            "additionalProperties": False,
        },
    },
}
_GEMINI_TTS_REPAIR_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "translations": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        }
    },
    "required": ["translations"],
}


def _needs_tts_repair(text: str, tts: str, tts_lang: str, output_lang: str) -> bool:
    """스티커 전용이 아닌 대사에서 tts 필드가 비어 있거나 대상 언어와 다른 문자인지 판별합니다."""
    spoken_src = _STICKER_TOKEN_RE.sub("", str(text or "")).strip()
    if not spoken_src:
        return False
    tts_val = str(tts or "").strip()
    if not tts_val:
        return True
    tl = str(tts_lang or "").strip().lower()
    ol = str(output_lang or "").strip().lower()
    if tl == "ja":
        if _HANGUL_RE.search(tts_val):
            return True
        if not _JA_SCRIPT_RE.search(tts_val):
            return True
    elif tl == "ko" and ol != "ko":
        if not _HANGUL_RE.search(tts_val):
            return True
    elif tl == "en" and ol != "en":
        if _HANGUL_RE.search(tts_val) or _KANA_RE.search(tts_val) or not _ASCII_LETTER_RE.search(tts_val):
            return True
    return False


def _parse_tts_repair_list(raw: str, expected: int) -> list[str]:
    text = str(raw or "").strip()
    if not text or expected <= 0:
        return []
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text, re.IGNORECASE)
    cands = [fence.group(1).strip(), text] if fence else [text]
    for cand in cands:
        for snippet in (cand,):
            try:
                obj = json.loads(snippet)
            except Exception:
                obj = None
                for lch, rch in (("{", "}"), ("[", "]")):
                    lb, rb = snippet.find(lch), snippet.rfind(rch)
                    if lb != -1 and rb > lb:
                        try:
                            obj = json.loads(snippet[lb : rb + 1])
                            break
                        except Exception:
                            pass
            if isinstance(obj, list):
                out = [str(x or "").strip()[:600] for x in obj]
                if len(out) == expected:
                    return out
            elif isinstance(obj, dict):
                for key in ("translations", "tts", "items", "lines"):
                    val = obj.get(key)
                    if isinstance(val, list):
                        out = [
                            str(x.get("tts") if isinstance(x, dict) else x or "").strip()[:600]
                            for x in val
                        ]
                        if len(out) == expected:
                            return out
    return []


def _sticker_name_map(cfg: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for st in cfg.get("stickers") or []:
        if isinstance(st, dict) and st.get("id") and st.get("name"):
            out[str(st["id"])] = str(st["name"])
    return out


def render_stickers_for_llm(text: str, sticker_map: dict[str, str]) -> str:
    """LLM 전달용으로 [sticker:st_xxxxxxxx] 토큰을 [스티커: 이름]으로 치환합니다."""
    if not text or not sticker_map or "[sticker:" not in text:
        return text

    def _repl(m: re.Match[str]) -> str:
        name = sticker_map.get(m.group(1))
        return f"[스티커: {name}]" if name else m.group(0)

    return _STICKER_TOKEN_RE.sub(_repl, text)


def speaker_color(name: str) -> str:
    """화자 이름에 대한 결정론적 배지 색상을 반환합니다."""
    norm = str(name or "").strip().lower()
    if norm in ("na", "나", "me", "user", "플레이어"):
        return _PLAYER_COLOR
    if norm in ("시스템", "system", "알림"):
        return _SYSTEM_COLOR
    digest = hashlib.sha256(norm.encode("utf-8")).digest()
    return _PASTEL_PALETTE[digest[0] % len(_PASTEL_PALETTE)]


class WatcherEngine:
    """폴링 스레드 + LLM 워커 스레드 + SSE 구독자 관리."""

    def __init__(
        self,
        config_store: ConfigStore,
        port: int = 18770,
        capture_mod: Any = default_capture,
        llm_mod: Any = default_llm,
        poll_interval: float = 1.0,
    ) -> None:
        self._store = config_store
        self._port = int(port)
        self._capture = capture_mod
        self._llm = llm_mod
        self._poll_interval = max(0.1, float(poll_interval))

        self._lock = threading.RLock()
        self._running = False
        self._paused = False
        self._busy = False
        self._pending = False
        self._status = "idle"
        self._status_text = "대기 중"
        self._target_hwnd: int = 0
        self._target_title: str = ""
        self._last_diff: float = 0.0
        self._cooldown_until: float = 0.0
        self._sent_count: int = 0
        self._hotkeys: dict[str, bool] = {"f8": False, "f9": False}

        self._prev_sig: Any = None
        self._last_sent_sig: Any = None
        self._stable_since: float | None = None
        self._latest_preview: bytes | None = None
        self._warned_no_key = False
        self._warned_limit = False

        self._card: dict[str, Any] | None = None
        self._selected_entries: list[str] = []
        self._messages: list[dict[str, Any]] = []
        self._next_msg_id = 1

        self._sessions = SessionStore(self._store.path.parent)
        self._active_session_id: str = ""
        self._session_title: str = "기본 대화방"
        self._session_game_title: str = ""
        self._memory_summary: str = ""
        self._summarized_count: int = 0
        self._memory_summarizing: bool = False
        self._session_epoch: int = 0
        self._summarize_thread: threading.Thread | None = None

        self._subscribers: list[queue.Queue[tuple[str, dict[str, Any]]]] = []
        self._sub_lock = threading.Lock()

        self._job_queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=8)
        self._shutdown_event = threading.Event()

        self._autoload_saved_card()
        self._load_or_init_session()

        self._poll_thread = threading.Thread(target=self._poll_loop, name="watcher-poll", daemon=True)
        self._worker_thread = threading.Thread(target=self._worker_loop, name="llm-worker", daemon=True)
        self._poll_thread.start()
        self._worker_thread.start()

    def _autoload_saved_card(self) -> None:
        cfg = self._store.get_config()
        cpath = str(cfg.get("card_path") or "").strip()
        if not cpath:
            return
        try:
            card = card_loader.load_card(cpath, source="saved")
            valid_ids = {e["id"] for e in (card.get("entries") or [])}
            saved_sel = [str(x) for x in (cfg.get("selected_entries") or []) if str(x) in valid_ids]
            self._card = card
            self._selected_entries = saved_sel if (saved_sel or not valid_ids) else card_loader.default_selected_entries(card)
        except Exception:
            self._card = None
            self._selected_entries = []

    def _apply_loaded_session_locked(self, sess: dict[str, Any]) -> None:
        self._active_session_id = str(sess["id"])
        self._session_title = str(sess.get("title") or "기본 대화방")
        self._session_game_title = str(sess.get("game_title") or "")
        msgs = [m for m in (sess.get("messages") or []) if isinstance(m, dict)]
        if len(msgs) > _MAX_STORED_MESSAGES:
            msgs = msgs[-_MAX_STORED_MESSAGES:]
        self._messages = msgs
        max_id = 0
        for m in msgs:
            raw_id = m.get("id")
            if isinstance(raw_id, int) and not isinstance(raw_id, bool) and raw_id > max_id:
                max_id = raw_id
        self._next_msg_id = max_id + 1
        self._memory_summary = str(sess.get("memory_summary") or "").replace("\r\n", "\n").strip()[:MAX_MEMORY_CHARS]
        ua_total = sum(1 for m in msgs if m.get("role") in ("user", "assistant"))
        try:
            sum_cnt = max(0, int(sess.get("summarized_count") or 0))
        except (TypeError, ValueError):
            sum_cnt = 0
        self._summarized_count = min(sum_cnt, ua_total)
        self._session_epoch += 1

    def _save_active_session_locked(self) -> None:
        if not self._active_session_id:
            return
        game_title = self._target_title or self._session_game_title
        if self._target_title:
            self._session_game_title = self._target_title
        self._sessions.save_session(
            {
                "id": self._active_session_id,
                "title": self._session_title,
                "game_title": game_title,
                "messages": list(self._messages),
                "memory_summary": self._memory_summary,
                "summarized_count": self._summarized_count,
            }
        )

    def _load_or_init_session(self) -> None:
        cfg_sid = str(self._store.get_config().get("active_session_id") or "").strip().lower()
        sess = self._sessions.load_session(cfg_sid) if cfg_sid else None
        created = False
        if sess is None:
            try:
                sess = self._sessions.create_session(title="기본 대화방", game_title="")
                created = True
            except Exception:
                existing = self._sessions.list_sessions()
                if existing:
                    sess = self._sessions.load_session(existing[0]["id"])
                if sess is None:
                    sess = self._sessions.create_session(title="기본 대화방", game_title="")
                    created = True
        with self._lock:
            self._apply_loaded_session_locked(sess)
        if created or cfg_sid != sess["id"]:
            self._store.set_active_session_id(sess["id"])

    def set_port(self, port: int) -> None:
        with self._lock:
            self._port = int(port)

    def set_hotkeys_status(self, status: dict[str, bool]) -> None:
        with self._lock:
            self._hotkeys = {"f8": bool(status.get("f8")), "f9": bool(status.get("f9"))}
        self.broadcast_state()

    def on_config_updated(self) -> None:
        with self._lock:
            self._warned_no_key = False
            cfg = self._store.get_config()
            if self._sent_count < cfg["max_calls"]:
                self._warned_limit = False
            if not cfg.get("preview_enabled", True):
                self._latest_preview = None
            self._refresh_status_locked(cfg)
        self.broadcast_state()

    def _refresh_status_locked(self, cfg: dict[str, Any], override: tuple[str, str] | None = None) -> None:
        if override is not None:
            self._status, self._status_text = override
            return
        if self._busy:
            self._status = "busy"
            self._status_text = "AI 응답 생성 중"
        elif not self._running:
            self._status = "idle"
            self._status_text = "대기 중"
        elif self._paused:
            self._status = "paused"
            self._status_text = "일시정지"
        elif self._sent_count >= int(cfg.get("max_calls", 60)):
            self._status = "limit"
            self._status_text = "호출 한도 도달"
        elif self._pending:
            self._status = "settling"
            self._status_text = "화면 안정 대기 중"
        else:
            self._status = "watching"
            self._status_text = "감시 중"

    # --- SSE 구독 ---
    def subscribe(self) -> queue.Queue[tuple[str, dict[str, Any]]]:
        q: queue.Queue[tuple[str, dict[str, Any]]] = queue.Queue(maxsize=64)
        with self._sub_lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str, dict[str, Any]]]) -> None:
        with self._sub_lock:
            try:
                self._subscribers.remove(q)
            except ValueError:
                pass

    def _broadcast(self, event: str, data: dict[str, Any]) -> None:
        with self._sub_lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait((event, data))
            except queue.Full:
                try:
                    q.get_nowait()
                    q.put_nowait((event, data))
                except Exception:
                    pass

    def broadcast_state(self) -> None:
        self._broadcast("state", self.get_state())

    def emit_notice(self, text: str, level: str = "info") -> None:
        safe = default_llm.redact(text, self._store.get_all_secrets())
        self._broadcast("notice", {"level": level, "text": safe, "ts": datetime.now().strftime("%H:%M:%S")})

    # --- 상태 / 미리보기 ---
    def get_state(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        now = time.monotonic()
        with self._lock:
            cd_left = round(max(0.0, self._cooldown_until - now), 1)
            card_summary = None
            if self._card is not None:
                card_summary = card_loader.summarize_card_public(
                    self._card,
                    self._selected_entries,
                    prompt_mode=cfg["prompt_mode"],
                    output_lang=cfg["output_lang"],
                    user_note=cfg["user_note"],
                    game_title=self._target_title,
                    include_entries=False,
                    persona_name=str(cfg.get("persona_name") or ""),
                    persona_desc=str(cfg.get("persona_desc") or ""),
                    emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                    stickers=cfg.get("stickers"),
                    sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                    memory_summary=self._memory_summary,
                    tts_enabled=bool(cfg.get("tts_enabled", False)),
                    tts_lang=str(cfg.get("tts_lang") or "same"),
                )
            return {
                "running": self._running,
                "paused": self._paused,
                "busy": self._busy,
                "status": self._status,
                "status_text": self._status_text,
                "target_hwnd": self._target_hwnd,
                "target_title": self._target_title,
                "last_diff": self._last_diff,
                "cooldown_left": cd_left,
                "sent_count": self._sent_count,
                "max_calls": int(cfg["max_calls"]),
                "hotkeys": dict(self._hotkeys),
                "card": card_summary,
                "port": self._port,
                "active_session_id": self._active_session_id,
                "sessions": self._sessions.list_sessions(),
                "memory_summary": self._memory_summary,
                "memory_summarizing": self._memory_summarizing,
            }

    def get_preview_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_preview

    # --- 카드 관리 ---
    def get_current_card(self) -> dict[str, Any] | None:
        cfg = self._store.get_config()
        with self._lock:
            return card_loader.summarize_card_public(
                self._card,
                self._selected_entries,
                prompt_mode=cfg["prompt_mode"],
                output_lang=cfg["output_lang"],
                user_note=cfg["user_note"],
                game_title=self._target_title,
                include_entries=True,
                persona_name=str(cfg.get("persona_name") or ""),
                persona_desc=str(cfg.get("persona_desc") or ""),
                emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                stickers=cfg.get("stickers"),
                sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                memory_summary=self._memory_summary,
                tts_enabled=bool(cfg.get("tts_enabled", False)),
                tts_lang=str(cfg.get("tts_lang") or "same"),
            )

    def load_card(self, path: Path | str, source: str = "file") -> dict[str, Any]:
        card = card_loader.load_card(path, source=source)
        cfg = self._store.get_config()
        valid_ids = {e["id"] for e in (card.get("entries") or [])}
        if str(cfg.get("card_path") or "") == card["path"] and cfg.get("selected_entries"):
            sel = [str(x) for x in cfg["selected_entries"] if str(x) in valid_ids]
        else:
            sel = card_loader.default_selected_entries(card)
        with self._lock:
            self._card = card
            self._selected_entries = sel
        self._store.update({"card_path": card["path"], "selected_entries": sel})
        detail = self.get_current_card()
        self.broadcast_state()
        assert detail is not None
        return detail

    def unload_card(self) -> None:
        with self._lock:
            self._card = None
            self._selected_entries = []
        self._store.update({"card_path": "", "selected_entries": []})
        self.broadcast_state()

    def select_card_entries(self, entry_ids: list[Any]) -> dict[str, Any]:
        with self._lock:
            if self._card is None:
                return {"selected_entries": [], "prompt_chars": len(self._build_prompt_locked())}
            valid_ids = {e["id"] for e in (self._card.get("entries") or [])}
            cleaned: list[str] = []
            seen: set[str] = set()
            for item in entry_ids:
                sid = str(item).strip()
                if sid in valid_ids and sid not in seen:
                    seen.add(sid)
                    cleaned.append(sid)
            self._selected_entries = cleaned
            p_chars = len(self._build_prompt_locked())
        self._store.update({"selected_entries": cleaned})
        self.broadcast_state()
        return {"selected_entries": cleaned, "prompt_chars": p_chars}

    def _build_prompt_locked(self) -> str:
        cfg = self._store.get_config()
        return card_loader.build_system_prompt(
            card=self._card,
            selected_entries=self._selected_entries,
            prompt_mode=cfg["prompt_mode"],
            output_lang=cfg["output_lang"],
            user_note=cfg["user_note"],
            game_title=self._target_title,
            persona_name=str(cfg.get("persona_name") or ""),
            persona_desc=str(cfg.get("persona_desc") or ""),
            emoji_mode=str(cfg.get("emoji_mode") or "auto"),
            stickers=cfg.get("stickers"),
            sticker_mode=str(cfg.get("sticker_mode") or "auto"),
            memory_summary=self._memory_summary,
            tts_enabled=bool(cfg.get("tts_enabled", False)),
            tts_lang=str(cfg.get("tts_lang") or "same"),
        )

    def _default_speaker_locked(self) -> str:
        if not self._card:
            return "동행"
        entries = self._card.get("entries") or []
        sel = set(self._selected_entries)
        for e in entries:
            if e["id"] in sel and e.get("is_character"):
                return card_loader.clean_speaker_label(e["title"])
        name = str(self._card.get("name") or "").strip()
        return name[:24] if name else "동행"

    # --- 감시 제어 ---
    def start(self, hwnd: int, title: str | None = None) -> dict[str, Any]:
        h_int = int(hwnd)
        if not h_int:
            raise ValueError("대상 창 핸들(hwnd)이 필요합니다.")
        if not self._capture.is_window_valid(h_int):
            raise ValueError("선택한 창을 찾을 수 없습니다. 창 목록을 새로고침해 주세요.")
        resolved_title = self._capture.get_window_title(h_int) or (title or "").strip()
        cfg = self._store.get_config()
        with self._lock:
            self._target_hwnd = h_int
            self._target_title = resolved_title or f"창 #{h_int}"
            self._running = True
            self._paused = False
            self._pending = False
            self._prev_sig = None
            self._last_sent_sig = None
            self._stable_since = None
            self._last_diff = 0.0
            self._warned_no_key = False
            self._warned_limit = False
            self._refresh_status_locked(cfg)
            self._save_active_session_locked()
        self.broadcast_state()
        return self.get_state()

    def stop(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            self._running = False
            self._paused = False
            self._pending = False
            self._prev_sig = None
            self._stable_since = None
            self._refresh_status_locked(cfg)
        self.broadcast_state()
        return self.get_state()

    def set_paused(self, val: bool | None = None) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            self._paused = (not self._paused) if val is None else bool(val)
            if self._paused:
                self._pending = False
            self._refresh_status_locked(cfg)
        self.broadcast_state()
        return self.get_state()

    def reset_count(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            self._sent_count = 0
            self._cooldown_until = 0.0
            self._warned_limit = False
            self._refresh_status_locked(cfg)
        self.broadcast_state()
        return self.get_state()

    # --- 메시지 / 요청 ---
    def _append_message_locked(
        self,
        role: str,
        speaker: str,
        text: str,
        has_image: bool = False,
        trigger: str = "",
        tts: str = "",
    ) -> dict[str, Any]:
        now_dt = datetime.now()
        msg = {
            "id": self._next_msg_id,
            "role": role,
            "speaker": speaker,
            "text": text,
            "tts": str(tts or "").strip()[:600],
            "color": speaker_color(speaker),
            "ts": now_dt.strftime("%H:%M:%S"),
            "ts_iso": now_dt.isoformat(timespec="seconds"),
            "has_image": bool(has_image),
            "trigger": trigger,
        }
        self._next_msg_id += 1
        self._messages.append(msg)
        if len(self._messages) > _MAX_STORED_MESSAGES:
            overflow = len(self._messages) - _MAX_STORED_MESSAGES
            dropped = self._messages[:overflow]
            dropped_ua = sum(1 for m in dropped if m.get("role") in ("user", "assistant"))
            self._summarized_count = max(0, self._summarized_count - dropped_ua)
            self._messages = self._messages[overflow:]
        return msg

    def get_messages(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._messages)

    def clear_messages(self) -> None:
        with self._lock:
            self._messages = []
            self._summarized_count = 0
            self._session_epoch += 1
            self._save_active_session_locked()
        self._broadcast("messages_cleared", {})
        self.broadcast_state()

    # --- 대화방 세션 / 장기 기억 ---
    def _ensure_not_busy_locked(self) -> None:
        if self._busy or not self._job_queue.empty():
            raise RuntimeError("AI 응답 생성 중에는 방을 바꿀 수 없어요.")

    def list_sessions(self) -> list[dict[str, Any]]:
        return self._sessions.list_sessions()

    def create_session(self, title: str = "새 대화") -> dict[str, Any]:
        with self._lock:
            self._ensure_not_busy_locked()
            self._save_active_session_locked()
            sess = self._sessions.create_session(title=title, game_title=self._target_title)
            self._apply_loaded_session_locked(sess)
            new_sid = sess["id"]
        self._store.set_active_session_id(new_sid)
        self._broadcast("messages_cleared", {"session_id": new_sid})
        self.broadcast_state()
        return sess

    def switch_session(self, sid: str) -> dict[str, Any]:
        norm = str(sid or "").strip().lower()
        with self._lock:
            self._ensure_not_busy_locked()
            if norm == self._active_session_id:
                return {"state": self.get_state(), "messages": list(self._messages)}
            target = self._sessions.load_session(norm)
            if target is None:
                raise FileNotFoundError("해당 대화방을 찾을 수 없어요.")
            self._save_active_session_locked()
            self._apply_loaded_session_locked(target)
        self._store.set_active_session_id(norm)
        self.broadcast_state()
        return {"state": self.get_state(), "messages": self.get_messages()}

    def rename_session(self, sid: str, title: str) -> dict[str, Any]:
        summary = self._sessions.rename_session(sid, title)
        with self._lock:
            if summary["id"] == self._active_session_id:
                self._session_title = summary["title"]
        self.broadcast_state()
        return summary

    def delete_session(self, sid: str) -> dict[str, Any]:
        norm = str(sid or "").strip().lower()
        new_active: str | None = None
        with self._lock:
            deleting_active = norm == self._active_session_id
            if deleting_active:
                self._ensure_not_busy_locked()
            deleted = self._sessions.delete_session(norm)
            if deleting_active:
                remaining = self._sessions.list_sessions()
                loaded = self._sessions.load_session(remaining[0]["id"]) if remaining else None
                if loaded is None:
                    loaded = self._sessions.create_session(title="기본 대화방", game_title=self._target_title)
                self._apply_loaded_session_locked(loaded)
                new_active = loaded["id"]
            cur_sid = self._active_session_id
        if new_active is not None:
            self._store.set_active_session_id(new_active)
        self.broadcast_state()
        return {
            "deleted": deleted,
            "active_session_id": cur_sid,
            "state": self.get_state(),
            "messages": self.get_messages(),
        }

    def update_memory(self, summary: str) -> str:
        cleaned = str(summary if summary is not None else "").replace("\r\n", "\n").strip()[:MAX_MEMORY_CHARS]
        with self._lock:
            self._memory_summary = cleaned
            self._save_active_session_locked()
        self.broadcast_state()
        return cleaned

    def trigger_summarize(self, manual: bool = True) -> dict[str, Any]:
        cfg = self._store.get_config()
        if not self._store.has_credentials(cfg["provider"]):
            msg = (
                "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요."
                if cfg["provider"] == "vertex_sa"
                else "설정에서 API 키를 먼저 저장해 주세요."
            )
            if manual:
                self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}
        with self._lock:
            if self._memory_summarizing:
                msg = "이미 대화를 요약 중이에요."
                if manual:
                    self.emit_notice(msg, "info")
                return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}
            ua_count = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
            if manual and (ua_count - self._summarized_count) < _MIN_MANUAL_SUMMARIZE_MSGS:
                msg = f"요약할 새 대화가 부족해요 (최소 {_MIN_MANUAL_SUMMARIZE_MSGS}개 필요)."
                self.emit_notice(msg, "info")
                return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}
            self._memory_summarizing = True
            sid = self._active_session_id
            epoch = self._session_epoch
            t_sum = threading.Thread(
                target=self._run_summarize,
                args=(manual, sid, epoch),
                name="memory-summarize",
                daemon=True,
            )
            self._summarize_thread = t_sum
        t_sum.start()
        self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "state": self.get_state()}

    def _run_summarize(
        self,
        manual: bool = False,
        session_id: str | None = None,
        epoch: int | None = None,
    ) -> None:
        secrets: list[str] = []
        try:
            cfg = self._store.get_config()
            with self._lock:
                self._memory_summarizing = True
                target_sid = session_id if session_id is not None else self._active_session_id
                target_epoch = epoch if epoch is not None else self._session_epoch
                if target_sid != self._active_session_id or target_epoch != self._session_epoch:
                    return
                max_hist = int(cfg.get("max_history", 10))
                ua_msgs = [m for m in self._messages if m.get("role") in ("user", "assistant")]
                end_idx = len(ua_msgs) if manual else max(0, len(ua_msgs) - max_hist)
                start_idx = min(self._summarized_count, end_idx)
                chunk = ua_msgs[start_idx:end_idx]
                min_needed = _MIN_MANUAL_SUMMARIZE_MSGS if manual else 1
                if len(chunk) < min_needed:
                    return
                smap = _sticker_name_map(cfg)
                lines = [
                    f"{m.get('speaker') or m.get('role')}: {render_stickers_for_llm(str(m.get('text') or ''), smap)}"
                    for m in chunk
                ]
                existing_mem = self._memory_summary

            if existing_mem:
                user_text = (
                    f"Existing summary:\n{existing_mem}\n\n"
                    "New conversation turns to merge:\n" + "\n".join(lines)
                )
            else:
                user_text = "Conversation turns to summarize:\n" + "\n".join(lines)

            provider = cfg["provider"]
            api_key = self._store.get_api_key(provider)
            vertex_sa = self._store.get_vertex_sa() if provider == "vertex_sa" else None
            vertex_proxy_key = self._store.get_vertex_proxy_key() if provider == "vertex_sa" else ""
            secrets = self._store.get_all_secrets()
            if api_key and api_key not in secrets:
                secrets.append(api_key)

            call_kwargs: dict[str, Any] = {
                "cfg": cfg,
                "api_key": api_key,
                "system_prompt": _MEMORY_SYSTEM_PROMPT,
                "history": [],
                "user_text": user_text,
                "image_jpeg": None,
                "max_tokens": 1024,
                "timeout": 60,
                "json_mode": False,
                "max_retries": 1,
            }
            if provider == "vertex_sa":
                call_kwargs["vertex_sa"] = vertex_sa
                call_kwargs["vertex_proxy_key"] = vertex_proxy_key

            raw = self._llm.call_llm(**call_kwargs)
            summary = default_llm.redact(str(raw or "").replace("\r\n", "\n").strip(), secrets)[:MAX_MEMORY_CHARS]
            if not summary:
                if manual:
                    self.emit_notice("장기 기억 요약 결과가 비어 있어요.", "warn")
                return

            applied = False
            with self._lock:
                if self._active_session_id == target_sid and self._session_epoch == target_epoch:
                    self._memory_summary = summary
                    self._summarized_count = max(self._summarized_count, end_idx)
                    self._save_active_session_locked()
                    applied = True
            if applied and manual:
                self.emit_notice("장기 기억 요약을 업데이트했어요.", "info")
        except Exception as exc:
            err_text = default_llm.redact(str(exc), secrets)
            if manual:
                self.emit_notice(f"장기 기억 요약에 실패했어요: {err_text}", "warn")
            else:
                self.emit_notice("자동 기억 요약을 잠시 건너뛰었어요.", "warn")
        finally:
            with self._lock:
                self._memory_summarizing = False
            self.broadcast_state()

    def save_log(self, logs_dir: Path) -> dict[str, Any]:
        logs_dir.mkdir(parents=True, exist_ok=True)
        with self._lock:
            msgs = list(self._messages)
            title = self._target_title or "미지정"
            card_name = str(self._card.get("name")) if self._card else "기본 동행"
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        fname = f"chat-{stamp}.md"
        target = logs_dir / fname
        seq = 1
        while target.exists():
            fname = f"chat-{stamp}-{seq}.md"
            target = logs_dir / fname
            seq += 1
        lines = [
            f"# 투위치 대화 기록 ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})",
            "",
            f"- 대상 창: {title}",
            f"- 캐릭터 카드: {card_name}",
            f"- 메시지 수: {len(msgs)}",
            "",
            "---",
            "",
        ]
        secrets = self._store.get_all_secrets()
        for m in msgs:
            img_tag = " [화면 첨부]" if m.get("has_image") else ""
            body = default_llm.redact(str(m.get("text") or ""), secrets).replace("\r\n", "\n")
            lines.append(f"**[{m.get('ts', '')}] {m.get('speaker', '')}**{img_tag}")
            lines.append(body)
            lines.append("")
        tmp = target.with_suffix(f".md.{os.getpid()}.tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines).rstrip() + "\n")
        os.replace(tmp, target)
        return {"ok": True, "filename": fname, "rel_path": f"logs/{fname}", "count": len(msgs)}

    def _enqueue_job(self, job: dict[str, Any]) -> bool:
        try:
            self._job_queue.put_nowait(job)
            return True
        except queue.Full:
            return False

    def capture_now(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            if self._busy:
                busy_now = True
            else:
                busy_now = False
            hwnd = self._target_hwnd
        if busy_now:
            self.emit_notice("이전 응답을 생성 중이에요.", "info")
            return {"ok": True, "accepted": False, "reason": "이전 응답을 생성 중이에요.", "state": self.get_state()}
        if not hwnd:
            self.emit_notice("감시할 게임 창을 먼저 선택해 주세요.", "warn")
            return {"ok": True, "accepted": False, "reason": "감시할 게임 창을 먼저 선택해 주세요.", "state": self.get_state()}
        if not self._store.has_credentials(cfg["provider"]):
            msg = "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요." if cfg["provider"] == "vertex_sa" else "설정에서 API 키를 먼저 저장해 주세요."
            self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}

        img = self._capture.capture_client_rgb(hwnd, cfg["max_width"])
        if img is None:
            self.emit_notice("화면 캡처에 실패했어요. 창이 최소화되어 있지 않은지 확인해 주세요.", "warn")
            return {
                "ok": True,
                "accepted": False,
                "reason": "화면 캡처에 실패했어요. 창이 최소화되어 있지 않은지 확인해 주세요.",
                "state": self.get_state(),
            }
        sig = self._capture.frame_signature(img)
        jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
        with self._lock:
            if cfg.get("preview_enabled", True):
                self._latest_preview = jpeg
            self._last_sent_sig = sig
            self._pending = False
            self._busy = True
            self._refresh_status_locked(cfg)
            job = {
                "trigger": "manual",
                "user_text": "The player pressed the instant reaction hotkey. React right now to the current game screen!",
                "image_jpeg": jpeg,
                "cfg": cfg,
            }
        if not self._enqueue_job(job):
            with self._lock:
                self._busy = False
                self._refresh_status_locked(cfg)
            return {"ok": True, "accepted": False, "reason": "요청 대기열이 가득 찼어요.", "state": self.get_state()}
        self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "state": self.get_state()}

    def send_user_message(self, text: str, attach_screen: bool = True) -> dict[str, Any]:
        cleaned = str(text or "").strip()
        if not cleaned:
            raise ValueError("보낼 메시지를 입력해 주세요.")
        cfg = self._store.get_config()
        jpeg: bytes | None = None
        with self._lock:
            hwnd = self._target_hwnd
            cached_preview = self._latest_preview
        if attach_screen:
            if hwnd:
                img = self._capture.capture_client_rgb(hwnd, cfg["max_width"])
                if img is not None:
                    sig = self._capture.frame_signature(img)
                    jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
                    with self._lock:
                        if cfg.get("preview_enabled", True):
                            self._latest_preview = jpeg
                        self._last_sent_sig = sig
            if jpeg is None and cached_preview is not None:
                jpeg = cached_preview

        with self._lock:
            speaker = str(cfg.get("persona_name") or "").strip() or "나"
            user_msg = self._append_message_locked(
                role="user",
                speaker=speaker,
                text=cleaned,
                has_image=jpeg is not None,
                trigger="user",
            )
            self._pending = False
            self._save_active_session_locked()
        self._broadcast("message", user_msg)

        if not self._store.has_credentials(cfg["provider"]):
            msg = "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요." if cfg["provider"] == "vertex_sa" else "설정에서 API 키를 먼저 저장해 주세요."
            self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "message": user_msg}

        llm_text = render_stickers_for_llm(cleaned, _sticker_name_map(cfg))
        prompt_text = (
            f"The player says to you: {llm_text}\n"
            + ("The latest game screenshot is attached." if jpeg is not None else "No screenshot is attached; reply to the player directly.")
        )
        ok = self._enqueue_job(
            {
                "trigger": "user",
                "user_text": prompt_text,
                "image_jpeg": jpeg,
                "cfg": cfg,
                "exclude_msg_id": user_msg["id"],
            }
        )
        if not ok:
            self.emit_notice("요청 대기열이 가득 차 잠시 후 다시 시도해 주세요.", "warn")
            return {"ok": True, "accepted": False, "reason": "대기열 가득 참", "message": user_msg}
        return {"ok": True, "accepted": True, "reason": "", "message": user_msg}

    # --- 백그라운드 루프 ---
    def _poll_loop(self) -> None:
        next_tick = time.monotonic()
        while not self._shutdown_event.is_set():
            now = time.monotonic()
            if now < next_tick:
                self._shutdown_event.wait(min(0.25, next_tick - now))
                continue
            next_tick = now + self._poll_interval
            try:
                self._poll_once()
            except Exception as exc:
                self.emit_notice(f"감시 중 오류가 발생했어요: {exc}", "error")

    def _poll_once(self) -> None:
        cfg = self._store.get_config()
        with self._lock:
            if not self._running:
                return
            hwnd = self._target_hwnd
            paused = self._paused
            prev_status = (self._status, self._status_text)

        if not self._capture.is_window_valid(hwnd):
            with self._lock:
                self._running = False
                self._pending = False
                self._refresh_status_locked(cfg, override=("error", "대상 창이 닫혔어요"))
            self.emit_notice("감시하던 게임 창이 닫혀 감시를 멈췄어요.", "warn")
            self.broadcast_state()
            return

        new_title = self._capture.get_window_title(hwnd)
        img = self._capture.capture_client_rgb(hwnd, cfg["max_width"])
        if img is None:
            with self._lock:
                if new_title:
                    self._target_title = new_title
                if self._capture.is_window_minimized(hwnd):
                    self._refresh_status_locked(cfg, override=("paused" if paused else "watching", "대상 창이 최소화되어 있어요"))
                else:
                    self._refresh_status_locked(cfg, override=("watching", "화면을 캡처할 수 없어요"))
                changed = (self._status, self._status_text) != prev_status
            if changed:
                self.broadcast_state()
            return

        sig = self._capture.frame_signature(img)
        preview_jpeg: bytes | None = None
        if cfg.get("preview_enabled", True):
            preview_jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])

        now = time.monotonic()
        should_enqueue: dict[str, Any] | None = None
        notice_to_emit: tuple[str, str] | None = None

        with self._lock:
            if new_title:
                self._target_title = new_title
            if preview_jpeg is not None:
                self._latest_preview = preview_jpeg

            diff_vs_prev = 0.0 if self._prev_sig is None else self._capture.mean_diff(sig, self._prev_sig)
            diff_vs_last_sent = 100.0 if self._last_sent_sig is None else self._capture.mean_diff(sig, self._last_sent_sig)
            self._last_diff = round(diff_vs_last_sent, 2)

            if not paused and diff_vs_last_sent >= float(cfg["threshold"]):
                self._pending = True

            if diff_vs_prev < _STABILITY_DIFF_LIMIT:
                if self._stable_since is None:
                    self._stable_since = now
            else:
                self._stable_since = None

            stable_elapsed = (now - self._stable_since) if self._stable_since is not None else 0.0
            cooldown_left = max(0.0, self._cooldown_until - now)

            if self._pending and stable_elapsed >= float(cfg["stability_sec"]) and cooldown_left == 0.0 and not self._busy and not paused:
                if self._sent_count >= int(cfg["max_calls"]):
                    self._pending = False
                    if not self._warned_limit:
                        self._warned_limit = True
                        notice_to_emit = ("설정한 최대 호출 횟수에 도달해 자동 감시를 멈췄어요. 초기화 버튼으로 계속할 수 있어요.", "warn")
                elif cfg.get("skip_flat", True) and self._capture.frame_std(sig) < _FLAT_STD_LIMIT:
                    self._pending = False
                else:
                    if not self._store.has_credentials(cfg["provider"]):
                        self._pending = False
                        if not self._warned_no_key:
                            self._warned_no_key = True
                            notice_to_emit = ("인증 정보(API 키 또는 서비스 계정)가 없어 자동 전송을 건너뛰었어요. 설정에서 먼저 저장해 주세요.", "warn")
                    else:
                        send_jpeg = preview_jpeg if preview_jpeg is not None else self._capture.encode_jpeg(img, cfg["jpeg_quality"])
                        self._last_sent_sig = sig
                        self._pending = False
                        self._busy = True
                        should_enqueue = {
                            "trigger": "auto",
                            "user_text": "The game screen just changed and settled. React naturally to what is currently on screen!",
                            "image_jpeg": send_jpeg,
                            "cfg": cfg,
                        }

            self._prev_sig = sig
            self._refresh_status_locked(cfg)

        if should_enqueue is not None and not self._enqueue_job(should_enqueue):
            with self._lock:
                self._busy = False
                self._refresh_status_locked(cfg)

        if notice_to_emit is not None:
            self.emit_notice(notice_to_emit[0], notice_to_emit[1])

        self.broadcast_state()

    def _worker_loop(self) -> None:
        while not self._shutdown_event.is_set():
            try:
                job = self._job_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if job is None:
                break
            self._process_job(job)

    def _repair_missing_tts(
        self,
        cfg: dict[str, Any],
        api_key: str,
        vertex_sa: dict[str, Any] | None,
        vertex_proxy_key: str,
        items: list[tuple[int, str, str]],
        tts_lang: str,
        secrets: list[str],
    ) -> dict[int, str]:
        """누락되거나 언어가 틀린 tts 줄만 텍스트 전용 1회 호출로 일괄 번역합니다."""
        if not items:
            return {}
        tl_label = _TTS_REPAIR_LANG_LABELS.get(tts_lang, tts_lang)
        extra_rule = " Do NOT include any Korean Hangul characters." if tts_lang == "ja" else ""
        sys_prompt = (
            f"Translate each short live-commentary line into {tl_label} in natural spoken conversational style "
            f"matching each speaker's tone.{extra_rule} "
            "Omit sticker tokens (like [sticker:...]), emojis, parenthetical stage directions, and markdown. "
            f'Return ONLY JSON matching {{"translations": ["line1", ...]}} with EXACTLY {len(items)} strings in the same order.'
        )
        lines = [
            f"{pos + 1}. {spk}: {_STICKER_TOKEN_RE.sub('', txt).strip()}"
            for pos, (_, spk, txt) in enumerate(items)
        ]
        user_text = "\n".join(lines)
        kwargs: dict[str, Any] = {
            "cfg": cfg,
            "api_key": api_key,
            "system_prompt": sys_prompt,
            "history": [],
            "user_text": user_text,
            "image_jpeg": None,
            "max_tokens": 1024,
            "timeout": 45,
            "json_mode": True,
            "max_retries": 1,
            "openai_response_format": _OPENAI_TTS_REPAIR_SCHEMA,
            "gemini_response_schema": _GEMINI_TTS_REPAIR_SCHEMA,
        }
        if cfg.get("provider") == "vertex_sa":
            kwargs["vertex_sa"] = vertex_sa
            kwargs["vertex_proxy_key"] = vertex_proxy_key
        try:
            raw = self._llm.call_llm(**kwargs)
        except Exception:
            return {}
        translated = _parse_tts_repair_list(raw, len(items))
        if not translated:
            return {}
        out: dict[int, str] = {}
        for (orig_idx, _, _), val in zip(items, translated):
            out[orig_idx] = default_llm.redact(val, secrets).strip()[:600]
        return out

    def _process_job(self, job: dict[str, Any]) -> None:
        cfg = job.get("cfg") or self._store.get_config()
        exclude_id = job.get("exclude_msg_id")
        with self._lock:
            self._busy = True
            self._refresh_status_locked(cfg)
            system_prompt = self._build_prompt_locked()
            default_speaker = self._default_speaker_locked()
            max_hist = int(cfg.get("max_history", 10))
            hist_src = [m for m in self._messages if m.get("role") in ("user", "assistant") and m.get("id") != exclude_id]
            smap = _sticker_name_map(cfg)
            raw_hist = hist_src[-max_hist:] if max_hist > 0 else []
            history = [
                {**m, "text": render_stickers_for_llm(str(m.get("text") or ""), smap)}
                for m in raw_hist
            ]
        self.broadcast_state()

        provider = cfg["provider"]
        api_key = self._store.get_api_key(provider)
        vertex_sa = self._store.get_vertex_sa() if provider == "vertex_sa" else None
        vertex_proxy_key = self._store.get_vertex_proxy_key() if provider == "vertex_sa" else ""
        secrets = self._store.get_all_secrets()
        if api_key and api_key not in secrets:
            secrets.append(api_key)

        tts_enabled = bool(cfg.get("tts_enabled", False))
        tts_lang = str(cfg.get("tts_lang") or "same").strip().lower()
        output_lang = str(cfg.get("output_lang") or "ko").strip().lower()
        tts_required = tts_enabled and tts_lang in ("ja", "ko", "en") and output_lang != tts_lang

        try:
            call_kwargs: dict[str, Any] = {
                "cfg": cfg,
                "api_key": api_key,
                "system_prompt": system_prompt,
                "history": history,
                "user_text": str(job.get("user_text") or ""),
                "image_jpeg": job.get("image_jpeg"),
                "max_tokens": int(cfg.get("max_tokens", 4096)),
                "timeout": 90,
            }
            if tts_required:
                call_kwargs["tts_required"] = True
                call_kwargs["tts_lang"] = tts_lang
                call_kwargs["output_lang"] = output_lang
            if provider == "vertex_sa":
                call_kwargs["vertex_sa"] = vertex_sa
                call_kwargs["vertex_proxy_key"] = vertex_proxy_key
            raw = self._llm.call_llm(**call_kwargs)
            parsed = self._llm.parse_llm_messages(raw, default_speaker=default_speaker)
            if not parsed:
                is_empty_list = False
                try:
                    raw_obj = json.loads(str(raw or "").strip())
                    if isinstance(raw_obj, dict) and raw_obj.get("messages") == []:
                        is_empty_list = True
                except Exception:
                    pass
                if is_empty_list:
                    self.emit_notice("AI가 이번 장면에는 할 말이 없다고 응답했어요(빈 목록).", "info")
                else:
                    self.emit_notice("AI가 빈 응답을 반환했어요 (응답 형식을 해석하지 못함).", "warn")
            else:
                prepared: list[tuple[str, str, str]] = []
                for item in parsed:
                    raw_spk = str(item.get("speaker") or default_speaker).strip() or default_speaker
                    spk = card_loader.clean_speaker_label(raw_spk)
                    txt = default_llm.redact(str(item.get("text") or "").strip(), secrets)
                    if not txt:
                        continue
                    tts_txt = default_llm.redact(str(item.get("tts") or "").strip(), secrets)[:600]
                    prepared.append((spk, txt, tts_txt))

                tts_repair_warn = False
                if tts_required and prepared:
                    need_items = [
                        (i, spk, txt)
                        for i, (spk, txt, tts_txt) in enumerate(prepared)
                        if _needs_tts_repair(txt, tts_txt, tts_lang, output_lang)
                    ]
                    if need_items:
                        repaired = self._repair_missing_tts(
                            cfg, api_key, vertex_sa, vertex_proxy_key, need_items, tts_lang, secrets
                        )
                        for idx, _, _ in need_items:
                            spk, txt, old_tts = prepared[idx]
                            cand = repaired.get(idx, "")
                            if cand and not _needs_tts_repair(txt, cand, tts_lang, output_lang):
                                prepared[idx] = (spk, txt, cand)
                            else:
                                tts_repair_warn = True
                                if _needs_tts_repair(txt, old_tts, tts_lang, output_lang):
                                    prepared[idx] = (spk, txt, "")

                new_msgs: list[dict[str, Any]] = []
                with self._lock:
                    for spk, txt, tts_txt in prepared:
                        new_msgs.append(
                            self._append_message_locked(
                                role="assistant",
                                speaker=spk,
                                text=txt,
                                has_image=False,
                                trigger=str(job.get("trigger") or ""),
                                tts=tts_txt,
                            )
                        )
                    self._sent_count += 1
                    self._cooldown_until = time.monotonic() + float(cfg.get("cooldown_sec", 20))
                    if new_msgs:
                        self._save_active_session_locked()
                if tts_repair_warn:
                    self.emit_notice("일부 대사의 TTS 전용 번역이 비어 있어 보정을 건너뛰었어요.", "warn")
                for m in new_msgs:
                    self._broadcast("message", m)
                if new_msgs and not self._shutdown_event.is_set():
                    cur_cfg_sum = self._store.get_config()
                    if cur_cfg_sum.get("memory_enabled", True) and self._store.has_credentials(cur_cfg_sum["provider"]):
                        mem_interval = int(cur_cfg_sum.get("memory_interval", 20))
                        m_hist = int(cur_cfg_sum.get("max_history", 10))
                        t_sum: threading.Thread | None = None
                        with self._lock:
                            ua_count = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
                            if (not self._memory_summarizing) and (ua_count - self._summarized_count >= mem_interval + m_hist):
                                self._memory_summarizing = True
                                t_sum = threading.Thread(
                                    target=self._run_summarize,
                                    args=(False, self._active_session_id, self._session_epoch),
                                    name="memory-summarize",
                                    daemon=True,
                                )
                                self._summarize_thread = t_sum
                        if t_sum is not None:
                            t_sum.start()
        except Exception as exc:
            err_text = default_llm.redact(str(exc), secrets)
            with self._lock:
                self._cooldown_until = max(
                    self._cooldown_until,
                    time.monotonic() + min(5.0, float(cfg.get("cooldown_sec", 20))),
                )
            self.emit_notice(f"AI 호출에 실패했어요: {err_text}", "error")
        finally:
            cur_cfg = self._store.get_config()
            with self._lock:
                self._busy = False
                self._refresh_status_locked(cur_cfg)
            self.broadcast_state()

    def shutdown(self) -> None:
        self._shutdown_event.set()
        try:
            self._job_queue.put_nowait(None)
        except queue.Full:
            pass
        if self._poll_thread.is_alive():
            self._poll_thread.join(timeout=2.0)
        if self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        t_sum = self._summarize_thread
        if t_sum is not None and t_sum.is_alive():
            t_sum.join(timeout=2.0)
