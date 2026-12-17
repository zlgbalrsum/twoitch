"""화면 감시, 스마트 자동 트리거, 비동기 LLM 워커, SSE 브로드캐스트 엔진."""

from __future__ import annotations

from collections import deque
import contextlib
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import inspect
import json
import math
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
from . import pilot as pilot_mod
from .config import ConfigStore
from .pilot import (
    GamePilot,
    PilotError,
    has_destructive_keyword,
    overlay_coord_grid,
    validate_action,
)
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
_PILOT_HISTORY_MAXLEN = 6
_PILOT_CLIENT_TYPING_TTL = 4.0
_PILOT_CLIENT_TTS_TTL = 28.0
_PILOT_LOG_MAX_BYTES = 1 * 1024 * 1024
_PILOT_STALL_RADIUS = 0.035
_PILOT_STALL_DIFF_LIMIT = 1.5
_PILOT_STALL_WARN_STREAK = 2
_PILOT_STALL_STOP_STREAK = 4
_PILOT_MAX_CONSEC_ERRORS = 3
_PILOT_CAPTURE_MIN_WIDTH = 1280
_PILOT_CLICK_TYPES = frozenset({"click", "double_click", "right_click"})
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


def _call_has_destructive_keyword(action: dict[str, Any], *, strict: bool) -> bool:
    """strict=False면 하드 파괴 키워드만, strict=True면 하드+소프트 키워드를 판별합니다."""
    fn = getattr(pilot_mod, "has_destructive_keyword", has_destructive_keyword)
    try:
        return bool(fn(action, strict=strict))
    except TypeError:
        return bool(fn(action))


VALID_WATCH_MODES = frozenset({"auto", "game", "video", "general"})

VIDEO_PLAYER_EXES = frozenset({
    "vlc.exe",
    "potplayermini64.exe",
    "potplayermini.exe",
    "potplayer64.exe",
    "potplayer.exe",
    "mpv.exe",
    "mpc-hc64.exe",
    "mpc-hc.exe",
    "mpc-be64.exe",
    "mpc-be.exe",
    "wmplayer.exe",
    "video.ui.exe",
    "mediaplayer.exe",
    "kmplayer.exe",
    "kmplayer64.exe",
    "kmp64.exe",
    "smplayer.exe",
    "gom.exe",
    "gom64.exe",
    "daumpotplayer.exe",
    "iina.exe",
})

VIDEO_TITLE_KEYWORDS = (
    "youtube",
    "유튜브",
    "netflix",
    "넷플릭스",
    "chzzk",
    "치지직",
    "soop",
    "afreecatv",
    "아프리카tv",
    "twitch",
    "트위치",
    "bilibili",
    "vimeo",
    "ニコニコ",
    "niconico",
    "watcha",
    "왓챠",
    "tving",
    "티빙",
    "wavve",
    "웨이브",
    "disney+",
    "디즈니+",
    "laftel",
    "라프텔",
    "coupang play",
    "쿠팡플레이",
    "prime video",
    "crunchyroll",
)

BROWSER_EXES = frozenset({
    "msedge.exe",
    "chrome.exe",
    "whale.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
    "iexplore.exe",
})

GENERAL_EXES = frozenset({
    "explorer.exe",
    "applicationframehost.exe",
    "photosapp.exe",
    "microsoft.photos.exe",
    "photos.exe",
    "honeyview.exe",
    "bandiview.exe",
    "photoshop.exe",
    "clipstudiopaint.exe",
    "sai.exe",
    "sai2.exe",
    "krita.exe",
    "blender.exe",
    "figma.exe",
    "discord.exe",
    "kakaotalk.exe",
    "slack.exe",
    "notion.exe",
    "obsidian.exe",
    "code.exe",
    "notepad.exe",
    "notepad++.exe",
    "winword.exe",
    "excel.exe",
    "powerpnt.exe",
    "hwp.exe",
    "acrobat.exe",
    "acrord32.exe",
    "spotify.exe",
    "music.ui.exe",
    "applemusic.exe",
})

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\S+@\S+")
_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s|—\"'<>]+")
_BROWSER_PROFILE_TAG = (
    r"(?:personal|work|guest|inprivate|incognito|private|"
    r"profile\s*\d*|개인|회사|직장|게스트|프로필\s*\d*)"
)
_BROWSER_TITLE_SUFFIX_RE = re.compile(
    r"(?:\s*[-–—|]\s*" + _BROWSER_PROFILE_TAG + r")*"
    r"\s*[-–—|]\s*"
    r"(?:google\s+chrome|chromium|"
    r"microsoft\s+edge(?:\s*[\[(]?(?:inprivate|beta|dev|canary)[\])]?)?|"
    r"naver\s+whale|mozilla\s+firefox|"
    r"firefox(?:\s+(?:developer\s+edition|nightly|esr))?|"
    r"brave(?:\s+browser)?|opera(?:\s+gx)?|vivaldi|internet\s+explorer)"
    r"(?:\s*[-–—|]?\s*[\[(]?(?:inprivate|private\s+browsing|incognito)[\])]?)?\s*$",
    re.IGNORECASE,
)
_DUP_TITLE_SEP_RE = re.compile(r"\s+[-–—|](?:\s+[-–—|])+\s+")
_EDGE_TITLE_SEP_RE = re.compile(r"^(?:\s*[-–—|]\s*)+|(?:\s*[-–—|]\s*)+$")
_MAX_SANITIZED_TITLE_LEN = 80


def _normalize_process_name(process_name: str) -> str:
    raw = str(process_name or "").strip().replace("\\", "/")
    if not raw:
        return ""
    return raw.rsplit("/", 1)[-1].strip().lower()


def detect_watch_mode(window_title: str, process_name: str, *, pilot_active: bool = False) -> str:
    """창 제목과 프로세스 이름으로 감시 모드(game/video/general)를 경량 판별합니다."""
    if pilot_active:
        return "game"
    proc = _normalize_process_name(process_name)
    title_low = str(window_title or "").strip().lower()
    if proc in VIDEO_PLAYER_EXES:
        return "video"
    has_video_kw = any(kw in title_low for kw in VIDEO_TITLE_KEYWORDS)
    if proc in BROWSER_EXES:
        return "video" if has_video_kw else "general"
    if has_video_kw:
        return "video"
    if proc in GENERAL_EXES:
        return "general"
    if not proc and not title_low:
        return ""
    return "game"


def sanitize_window_title(title: str) -> str:
    """프롬프트에 넣기 전 창 제목에서 브라우저 접미사와 개인정보 패턴을 제거합니다."""
    s = _ZERO_WIDTH_RE.sub("", str(title or ""))
    s = _CTRL_CHAR_RE.sub(" ", s)
    s = _URL_RE.sub(" ", s)
    s = _EMAIL_RE.sub(" ", s)
    s = _WIN_PATH_RE.sub(" ", s)
    s = _BROWSER_TITLE_SUFFIX_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = _DUP_TITLE_SEP_RE.sub(" - ", s)
    s = _EDGE_TITLE_SEP_RE.sub("", s).strip()
    if len(s) > _MAX_SANITIZED_TITLE_LEN:
        s = s[:_MAX_SANITIZED_TITLE_LEN].rstrip()
    return s


def _format_screen_context(effective_mode: str, title: str, *, is_pilot: bool = False) -> str:
    """감시 모드에 맞는 1줄 화면 컨텍스트 안내문을 만듭니다."""
    mode = "game" if is_pilot else str(effective_mode or "").strip().lower()
    clean_title = sanitize_window_title(title).replace('"', "'").strip()
    title_part = f' Title: "{clean_title}".' if clean_title else ""
    if mode == "video":
        return (
            "[Screen Context: Watching a video/MV/stream together (NOT a game)."
            f"{title_part} "
            "React naturally to scenes, expressions, cinematography, pacing, and visible subtitles/lyrics. "
            "Remember you can ONLY see the screen and captions — do NOT pretend to hear audio, singing, or unspoken sounds.]"
        )
    if mode == "general":
        return (
            "[Screen Context: Viewing a general screen together (web page, comic, artwork, chat, etc. — do NOT assume it is a game unless clearly shown)."
            f"{title_part} "
            "React naturally to what is actually visible.]"
        )
    if mode == "game":
        return (
            "[Screen Context: Game screen."
            f"{title_part} "
            "Match the visible genre and mood (horror/mystery, story, slice-of-life, action, etc.).]"
        )
    return ""


def _summarize_card_compat(card: Any, selected_entries: Any, **kwargs: Any) -> dict[str, Any] | None:
    """card_loader.summarize_card_public의 신규/구버전 시그니처와 호환되게 호출합니다."""
    fn = card_loader.summarize_card_public
    try:
        sig = inspect.signature(fn)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if not has_var_kw:
            kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
    except (TypeError, ValueError):
        pass
    return fn(card, selected_entries, **kwargs)


class WatcherEngine:
    """폴링 스레드 + LLM 워커 스레드 + SSE 구독자 관리."""

    def __init__(
        self,
        config_store: ConfigStore,
        port: int = 18770,
        capture_mod: Any = default_capture,
        llm_mod: Any = default_llm,
        poll_interval: float = 1.0,
        pilot: GamePilot | None = None,
    ) -> None:
        self._store = config_store
        self._port = int(port)
        self._capture = capture_mod
        self._llm = llm_mod
        self._poll_interval = max(0.1, float(poll_interval))
        self._pilot = pilot if pilot is not None else GamePilot()

        self._lock = threading.RLock()
        self._running = False
        self._paused = False
        self._busy = False
        self._pending = False
        self._status = "idle"
        self._status_text = "대기 중"
        self._target_hwnd: int = 0
        self._target_title: str = ""
        self._proc_name_cache_hwnd: int = 0
        self._proc_name_cache_val: str = ""
        self._detected_watch_mode: str = ""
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
        self._dropped_ua_total: int = 0
        self._memory_summarizing: bool = False
        self._session_epoch: int = 0
        self._summarize_thread: threading.Thread | None = None

        self._pilot_auto_running: bool = False
        self._pilot_action_count: int = 0
        self._pilot_pending_action: dict[str, Any] | None = None
        self._pilot_last_action: dict[str, Any] | None = None
        self._pilot_last_error: str = ""
        self._pilot_next_ts: float = 0.0
        self._pilot_hwnd: int = 0
        self._pilot_epoch: int = 0
        self._pilot_resume_auto_after_pending: bool = False
        self._pilot_deferred_action: dict[str, Any] | None = None
        self._pilot_history: deque[dict[str, Any]] = deque(maxlen=_PILOT_HISTORY_MAXLEN)
        self._pilot_history_seq: int = 0
        self._pilot_consec_errors: int = 0
        self._pilot_client_tts_playing: bool = False
        self._pilot_client_tts_pending: int = 0
        self._pilot_client_tts_ts: float = 0.0
        self._pilot_client_typing: bool = False
        self._pilot_client_typing_ts: float = 0.0
        self._pilot_last_emitted_ts: float = 0.0
        self._pilot_wake_event = threading.Event()
        self._pilot_log_lock = threading.Lock()

        self._subscribers: list[queue.Queue[tuple[str, dict[str, Any]]]] = []
        self._sub_lock = threading.Lock()

        self._job_queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=8)
        self._shutdown_event = threading.Event()

        self._autoload_saved_card()
        self._load_or_init_session()

        self._poll_thread = threading.Thread(target=self._poll_loop, name="watcher-poll", daemon=True)
        self._worker_thread = threading.Thread(target=self._worker_loop, name="llm-worker", daemon=True)
        self._pilot_thread = threading.Thread(target=self._pilot_loop, name="pilot-loop", daemon=True)
        self._poll_thread.start()
        self._worker_thread.start()
        self._pilot_thread.start()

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
        self._dropped_ua_total = 0
        self._session_epoch += 1
        self._pilot_epoch += 1
        self._pilot_auto_running = False
        self._pilot_next_ts = 0.0
        self._pilot_pending_action = None
        self._reset_pilot_session_state_locked()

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

    def _get_process_name_cached(self, hwnd: int, *, force: bool = False) -> str:
        """같은 hwnd에 대해 프로세스 이름을 캐시해 폴링 오버헤드를 없앱니다."""
        h = int(hwnd or 0)
        if h <= 0:
            return ""
        if not force:
            with self._lock:
                if self._proc_name_cache_hwnd == h:
                    return self._proc_name_cache_val
        val = ""
        cap_getter = getattr(self._capture, "get_window_process_name", None)
        if callable(cap_getter):
            try:
                val = _normalize_process_name(str(cap_getter(h) or ""))
            except Exception:
                val = ""
        else:
            api = getattr(self._pilot, "_api", None)
            api_getter = getattr(api, "get_process_name", None) if api is not None else None
            if callable(api_getter):
                try:
                    val = _normalize_process_name(str(api_getter(h) or ""))
                except Exception:
                    val = ""
        with self._lock:
            self._proc_name_cache_hwnd = h
            self._proc_name_cache_val = val
        return val

    def _resolve_watch_mode_locked(
        self,
        cfg: dict[str, Any],
        *,
        pilot_active: bool | None = None,
        title: str | None = None,
        proc: str | None = None,
    ) -> tuple[str, str]:
        """설정된 watch_mode와 실제 적용될(감지된) 모드를 반환합니다."""
        raw_cfg = str(cfg.get("watch_mode") or "auto").strip().lower()
        configured = raw_cfg if raw_cfg in VALID_WATCH_MODES else "auto"
        is_pilot = bool(self._pilot_auto_running) if pilot_active is None else bool(pilot_active)
        if configured != "auto":
            return configured, configured
        if not (self._running or self._pilot_auto_running or is_pilot):
            return "auto", ""
        cur_title = self._target_title if title is None else str(title or "")
        if proc is None:
            hwnd = int(self._target_hwnd or self._pilot_hwnd or 0)
            cur_proc = self._proc_name_cache_val if (hwnd and self._proc_name_cache_hwnd == hwnd) else ""
        else:
            cur_proc = str(proc or "")
        return "auto", detect_watch_mode(cur_title, cur_proc, pilot_active=is_pilot)

    def _sync_watch_mode_locked(self, cfg: dict[str, Any], *, proc: str | None = None) -> bool:
        """내부 감지 모드를 갱신하고 이전 값과 달라졌는지 반환합니다."""
        _, effective = self._resolve_watch_mode_locked(cfg, proc=proc)
        changed = effective != self._detected_watch_mode
        self._detected_watch_mode = effective
        return changed

    def on_config_updated(self) -> None:
        with self._lock:
            self._warned_no_key = False
            cfg = self._store.get_config()
            if self._sent_count < cfg["max_calls"]:
                self._warned_limit = False
            if not cfg.get("preview_enabled", True):
                self._latest_preview = None
            if not cfg.get("pilot_enabled", False):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
            self._sync_watch_mode_locked(cfg)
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
            watch_mode_cfg, detected_watch_mode = self._resolve_watch_mode_locked(cfg)
            card_summary = None
            if self._card is not None:
                raw_cohosts = cfg.get("pilot_cohosts")
                cohosts = [str(x).strip() for x in raw_cohosts if str(x).strip()] if isinstance(raw_cohosts, list) else []
                card_summary = _summarize_card_compat(
                    self._card,
                    self._selected_entries,
                    prompt_mode=cfg["prompt_mode"],
                    output_lang=cfg["output_lang"],
                    user_note=cfg["user_note"],
                    game_title=sanitize_window_title(self._target_title),
                    include_entries=False,
                    persona_name=str(cfg.get("persona_name") or ""),
                    persona_desc=str(cfg.get("persona_desc") or ""),
                    emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                    stickers=cfg.get("stickers"),
                    sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                    memory_summary=self._memory_summary,
                    tts_enabled=bool(cfg.get("tts_enabled", False)),
                    tts_lang=str(cfg.get("tts_lang") or "same"),
                    pilot_enabled=bool(cfg.get("pilot_enabled", False) and (self._pilot_auto_running or self._pilot_deferred_action is not None)),
                    pilot_speaker=str(cfg.get("pilot_speaker") or ""),
                    pilot_confirm_choices=bool(cfg.get("pilot_confirm_choices", False)),
                    pilot_cohosts=cohosts,
                    pilot_read_mode=str(cfg.get("pilot_read_mode") or "summary"),
                    preview_shield=str(cfg.get("preview_shield") or "none"),
                    watch_mode=detected_watch_mode or "game",
                )
            pilot_next_in = (
                round(max(0.0, self._pilot_next_ts - now), 1)
                if (self._pilot_auto_running and self._pilot_next_ts > 0.0)
                else 0.0
            )
            _tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
            pilot_phase = self._compute_pilot_phase_locked(cfg, now)
            return {
                "running": self._running,
                "paused": self._paused,
                "busy": self._busy,
                "status": self._status,
                "status_text": self._status_text,
                "target_hwnd": self._target_hwnd,
                "target_title": self._target_title,
                "watch_mode": watch_mode_cfg,
                "detected_watch_mode": detected_watch_mode,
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
                "pilot": {
                    "auto_running": self._pilot_auto_running,
                    "action_count": self._pilot_action_count,
                    "max_actions": int(cfg.get("pilot_max_actions", 30)),
                    "pending_action": dict(self._pilot_pending_action) if isinstance(self._pilot_pending_action, dict) else None,
                    "last_action": dict(self._pilot_last_action) if isinstance(self._pilot_last_action, dict) else None,
                    "last_error": self._pilot_last_error,
                    "next_in_sec": pilot_next_in,
                    "phase": pilot_phase,
                    "has_deferred_action": self._pilot_deferred_action is not None,
                    "resume_auto_after_pending": self._pilot_resume_auto_after_pending,
                    "pause_on_mouse": bool(cfg.get("pilot_pause_on_mouse", False)),
                    "tts_playing": tts_playing_eff,
                    "typing": typing_active,
                },
            }

    def get_preview_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_preview

    # --- 카드 관리 ---
    def get_current_card(self) -> dict[str, Any] | None:
        cfg = self._store.get_config()
        raw_cohosts = cfg.get("pilot_cohosts")
        cohosts = [str(x).strip() for x in raw_cohosts if str(x).strip()] if isinstance(raw_cohosts, list) else []
        with self._lock:
            _, detected_watch_mode = self._resolve_watch_mode_locked(cfg)
            return _summarize_card_compat(
                self._card,
                self._selected_entries,
                prompt_mode=cfg["prompt_mode"],
                output_lang=cfg["output_lang"],
                user_note=cfg["user_note"],
                game_title=sanitize_window_title(self._target_title),
                include_entries=True,
                persona_name=str(cfg.get("persona_name") or ""),
                persona_desc=str(cfg.get("persona_desc") or ""),
                emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                stickers=cfg.get("stickers"),
                sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                memory_summary=self._memory_summary,
                tts_enabled=bool(cfg.get("tts_enabled", False)),
                tts_lang=str(cfg.get("tts_lang") or "same"),
                pilot_enabled=bool(cfg.get("pilot_enabled", False) and (self._pilot_auto_running or self._pilot_deferred_action is not None)),
                pilot_speaker=str(cfg.get("pilot_speaker") or ""),
                pilot_confirm_choices=bool(cfg.get("pilot_confirm_choices", False)),
                pilot_cohosts=cohosts,
                pilot_read_mode=str(cfg.get("pilot_read_mode") or "summary"),
                preview_shield=str(cfg.get("preview_shield") or "none"),
                watch_mode=detected_watch_mode or "game",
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

    def _build_prompt_locked(self, pilot_mode: bool | None = None) -> str:
        cfg = self._store.get_config()
        if pilot_mode is None:
            use_pilot = bool(cfg.get("pilot_enabled", False) and (self._pilot_auto_running or self._pilot_deferred_action is not None))
        else:
            use_pilot = bool(pilot_mode)
        _, detected_watch_mode = self._resolve_watch_mode_locked(cfg, pilot_active=use_pilot)
        raw_cohosts = cfg.get("pilot_cohosts")
        cohosts = [str(x).strip() for x in raw_cohosts if str(x).strip()] if isinstance(raw_cohosts, list) else []
        kwargs: dict[str, Any] = {
            "card": self._card,
            "selected_entries": self._selected_entries,
            "prompt_mode": cfg["prompt_mode"],
            "output_lang": cfg["output_lang"],
            "user_note": cfg["user_note"],
            "game_title": sanitize_window_title(self._target_title),
            "persona_name": str(cfg.get("persona_name") or ""),
            "persona_desc": str(cfg.get("persona_desc") or ""),
            "emoji_mode": str(cfg.get("emoji_mode") or "auto"),
            "stickers": cfg.get("stickers"),
            "sticker_mode": str(cfg.get("sticker_mode") or "auto"),
            "memory_summary": self._memory_summary,
            "tts_enabled": bool(cfg.get("tts_enabled", False)),
            "tts_lang": str(cfg.get("tts_lang") or "same"),
            "pilot_enabled": use_pilot,
            "pilot_speaker": str(cfg.get("pilot_speaker") or ""),
            "pilot_confirm_choices": bool(cfg.get("pilot_confirm_choices", False)),
            "pilot_cohosts": cohosts,
            "pilot_read_mode": str(cfg.get("pilot_read_mode") or "summary"),
            "preview_shield": str(cfg.get("preview_shield") or "none"),
            "watch_mode": "game" if use_pilot else (detected_watch_mode or "game"),
        }
        try:
            sig = inspect.signature(card_loader.build_system_prompt)
            has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
            if not has_var_kw:
                kwargs = {k: v for k, v in kwargs.items() if k in sig.parameters}
        except (TypeError, ValueError):
            pass
        return card_loader.build_system_prompt(**kwargs)

    def _default_speaker_locked(self, pilot_mode: bool = False) -> str:
        if pilot_mode:
            pspk = str(self._store.get_config().get("pilot_speaker") or "").strip()
            if pspk:
                return card_loader.clean_speaker_label(pspk)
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
        try:
            fetched_title = str(self._capture.get_window_title(h_int) or "").strip()
        except Exception:
            fetched_title = ""
        resolved_title = fetched_title or (title or "").strip()
        proc_name = self._get_process_name_cached(h_int, force=True)
        cfg = self._store.get_config()
        with self._lock:
            if (self._target_hwnd and self._target_hwnd != h_int) or (self._pilot_hwnd and self._pilot_hwnd != h_int):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_pending_action = None
                self._pilot_hwnd = 0
                self._reset_pilot_session_state_locked()
            if self._target_hwnd != h_int:
                self._latest_preview = None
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
            self._sync_watch_mode_locked(cfg, proc=proc_name)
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
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._clear_pilot_pending_and_deferred_locked()
            self._proc_name_cache_hwnd = 0
            self._proc_name_cache_val = ""
            self._sync_watch_mode_locked(cfg)
            self._refresh_status_locked(cfg)
        self.broadcast_state()
        return self.get_state()

    def stop_watcher(self) -> dict[str, Any]:
        """stop()의 호환 별칭입니다."""
        return self.stop()

    def set_paused(self, val: bool | None = None) -> dict[str, Any]:
        cfg = self._store.get_config()
        stopped_pilot = False
        with self._lock:
            was_pilot = bool(
                self._pilot_auto_running
                or self._pilot_resume_auto_after_pending
                or self._pilot_deferred_action is not None
            )
            if val is None and was_pilot:
                self._paused = True
            else:
                self._paused = (not self._paused) if val is None else bool(val)
            if self._paused or (val is None and was_pilot):
                self._pending = False
                self._pilot_epoch += 1
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                if was_pilot:
                    stopped_pilot = True
                    self._sync_watch_mode_locked(cfg)
            self._refresh_status_locked(cfg)
        if stopped_pilot:
            self.emit_notice("일시정지(F9)로 대리 플레이를 즉시 멈췄어요.", "info")
        self.broadcast_state()
        return self.get_state()

    def toggle_pause(self) -> dict[str, Any]:
        """set_paused(None)의 호환 별칭입니다."""
        return self.set_paused(None)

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
            self._dropped_ua_total += dropped_ua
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
            self._dropped_ua_total = 0
            self._session_epoch += 1
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._pilot_pending_action = None
            self._reset_pilot_session_state_locked()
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
                start_dropped = self._dropped_ua_total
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
                    delta_dropped = max(0, self._dropped_ua_total - start_dropped)
                    adjusted_end = max(0, end_idx - delta_dropped)
                    ua_now = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
                    self._memory_summary = summary
                    self._summarized_count = min(ua_now, max(self._summarized_count, adjusted_end))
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
        secrets = self._store.get_all_secrets()
        safe_title = default_llm.redact(str(title), secrets).replace("\r\n", " ").replace("\n", " ")
        safe_card_name = default_llm.redact(str(card_name), secrets).replace("\r\n", " ").replace("\n", " ")
        lines = [
            f"# 투위치 대화 기록 ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})",
            "",
            f"- 대상 창: {safe_title}",
            f"- 캐릭터 카드: {safe_card_name}",
            f"- 메시지 수: {len(msgs)}",
            "",
            "---",
            "",
        ]
        for m in msgs:
            img_tag = " [화면 첨부]" if m.get("has_image") else ""
            body = default_llm.redact(str(m.get("text") or ""), secrets).replace("\r\n", "\n")
            safe_spk = default_llm.redact(str(m.get("speaker") or ""), secrets)
            lines.append(f"**[{m.get('ts', '')}] {safe_spk}**{img_tag}")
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
            if self._busy:
                return {"ok": True, "accepted": False, "reason": "이전 응답을 생성 중이에요.", "state": self.get_state()}
            if self._target_hwnd != hwnd:
                return {"ok": True, "accepted": False, "reason": "대상 창이 변경되어 요청을 취소했어요.", "state": self.get_state()}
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
                "session_id": self._active_session_id,
                "session_epoch": self._session_epoch,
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
        cancelled_deferred: dict[str, Any] | None = None
        with self._lock:
            hwnd = self._target_hwnd
            pilot_hwnd = int(self._target_hwnd or self._pilot_hwnd or 0)
            start_pilot_epoch = self._pilot_epoch
            cached_preview = self._latest_preview
            if self._pilot_deferred_action is not None:
                cancelled_deferred = self._pilot_deferred_action
                self._pilot_deferred_action = None
            had_deferred = cancelled_deferred is not None
            integrate_candidate = bool(
                attach_screen
                and cfg.get("pilot_enabled", False)
                and pilot_hwnd > 0
                and (self._pilot_auto_running or self._pilot_resume_auto_after_pending or had_deferred)
            )
        if cancelled_deferred is not None:
            self._pilot_wake_event.set()
            self._write_pilot_log(cancelled_deferred.get("action") or {}, "cancelled", error="superseded_by_user_chat")

        integrate_pilot = False
        pilot_send_jpeg: bytes | None = None
        pilot_before_sig: Any = None
        if integrate_candidate:
            try:
                self._pilot.validate_target_window(pilot_hwnd)
                p_img, p_sig, p_prev_jpeg, p_send_jpeg = self._capture_pilot_frame(pilot_hwnd, cfg)
                if p_img is not None and p_send_jpeg:
                    integrate_pilot = True
                    pilot_send_jpeg = p_send_jpeg
                    pilot_before_sig = p_sig
                    jpeg = p_prev_jpeg or p_send_jpeg
                    with self._lock:
                        if not self._target_hwnd or self._target_hwnd == pilot_hwnd:
                            if cfg.get("preview_enabled", True) and p_prev_jpeg:
                                self._latest_preview = p_prev_jpeg
                            self._last_sent_sig = p_sig
            except Exception:
                integrate_pilot = False

        if attach_screen and not integrate_pilot:
            if hwnd:
                img = self._capture.capture_client_rgb(hwnd, cfg["max_width"])
                if img is not None:
                    sig = self._capture.frame_signature(img)
                    jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
                    with self._lock:
                        if self._target_hwnd == hwnd:
                            if cfg.get("preview_enabled", True):
                                self._latest_preview = jpeg
                            self._last_sent_sig = sig
            if jpeg is None and cached_preview is not None:
                jpeg = cached_preview

        llm_text = render_stickers_for_llm(cleaned, _sticker_name_map(cfg))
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
            job_sid = self._active_session_id
            job_session_epoch = self._session_epoch
            self._save_active_session_locked()
            cur_cfg = self._store.get_config()
            if integrate_pilot and (
                not cur_cfg.get("pilot_enabled", False)
                or self._paused
                or not (
                    self._pilot_auto_running
                    or self._pilot_resume_auto_after_pending
                    or (had_deferred and self._pilot_epoch == start_pilot_epoch)
                )
            ):
                integrate_pilot = False
            job: dict[str, Any] | None = None
            has_creds = self._store.has_credentials(cur_cfg["provider"])
            if has_creds:
                if integrate_pilot:
                    self._pilot_epoch += 1
                    self._pilot_pending_action = None
                    self._pilot_deferred_action = None
                    self._pilot_last_error = ""
                    if self._pilot_auto_running:
                        self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
                    prompt_text = (
                        f"The player chimes in during pilot mode: {llm_text}\n"
                        "Reply naturally together as active companions (responding to the player's remark, "
                        "with the pilot character leading and co-hosts chiming in) "
                        "and choose the single best next game action matching the screenshot and the player's hint."
                    )
                    prompt_text = self._append_pilot_context_locked(prompt_text)
                    self._busy = True
                    self._refresh_status_locked(cur_cfg)
                    job = {
                        "trigger": "pilot",
                        "pilot": True,
                        "pilot_hwnd": pilot_hwnd,
                        "pilot_from_auto": False,
                        "pilot_from_chat": True,
                        "pilot_epoch": self._pilot_epoch,
                        "pilot_speaker": self._default_speaker_locked(pilot_mode=True),
                        "pilot_before_sig": pilot_before_sig,
                        "user_text": prompt_text,
                        "image_jpeg": pilot_send_jpeg,
                        "cfg": cur_cfg,
                        "exclude_msg_id": user_msg["id"],
                        "session_id": job_sid,
                        "session_epoch": job_session_epoch,
                    }
                else:
                    prompt_text = (
                        f"The player says to you: {llm_text}\n"
                        + ("The latest game screenshot is attached." if jpeg is not None else "No screenshot is attached; reply to the player directly.")
                    )
                    job = {
                        "trigger": "user",
                        "user_text": prompt_text,
                        "image_jpeg": jpeg,
                        "cfg": cur_cfg,
                        "exclude_msg_id": user_msg["id"],
                        "session_id": job_sid,
                        "session_epoch": job_session_epoch,
                    }
        self._broadcast("message", user_msg)

        if job is None:
            msg = "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요." if cfg["provider"] == "vertex_sa" else "설정에서 API 키를 먼저 저장해 주세요."
            self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "message": user_msg}

        ok = self._enqueue_job(job)
        if not ok:
            if integrate_pilot:
                with self._lock:
                    self._pilot_resume_auto_after_pending = False
                    self._busy = not self._job_queue.empty()
                    self._refresh_status_locked(cfg)
            self.emit_notice("요청 대기열이 가득 차 잠시 후 다시 시도해 주세요.", "warn")
            return {"ok": True, "accepted": False, "reason": "대기열 가득 참", "message": user_msg}
        if integrate_pilot or had_deferred:
            self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "message": user_msg}

    # --- AI 대리 플레이 (Pilot Mode) ---
    def _clear_pilot_pending_and_deferred_locked(self) -> None:
        self._pilot_pending_action = None
        self._pilot_deferred_action = None
        self._pilot_resume_auto_after_pending = False

    def _maybe_resume_auto_from_chat_locked(self, cur_cfg: dict[str, Any]) -> bool:
        """확인 대기 중 사용자 채팅 통합 턴 완료 후 자동 진행 재개 여부를 처리합니다."""
        if not self._pilot_resume_auto_after_pending:
            return False
        self._pilot_resume_auto_after_pending = False
        if (
            self._paused
            or self._shutdown_event.is_set()
            or not cur_cfg.get("pilot_enabled", False)
            or self._pilot_action_count >= int(cur_cfg.get("pilot_max_actions", 30))
            or self._sent_count >= int(cur_cfg.get("max_calls", 60))
        ):
            return False
        self._pilot_auto_running = True
        self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
        self._sync_watch_mode_locked(cur_cfg)
        return True

    def _reset_pilot_session_state_locked(self) -> None:
        self._pilot_history.clear()
        self._pilot_history_seq = 0
        self._pilot_deferred_action = None
        self._pilot_consec_errors = 0
        self._pilot_resume_auto_after_pending = False

    def _client_wait_flags_locked(self, now: float) -> tuple[bool, bool, bool]:
        """(tts_active, tts_playing_eff, typing_active)를 TTL 기준으로 반환합니다."""
        tts_fresh = self._pilot_client_tts_ts > 0.0 and (now - self._pilot_client_tts_ts) <= _PILOT_CLIENT_TTS_TTL
        tts_playing_eff = bool(tts_fresh and self._pilot_client_tts_playing)
        tts_active = bool(tts_fresh and (self._pilot_client_tts_playing or self._pilot_client_tts_pending > 0))
        typing_fresh = self._pilot_client_typing_ts > 0.0 and (now - self._pilot_client_typing_ts) <= _PILOT_CLIENT_TYPING_TTL
        typing_active = bool(typing_fresh and self._pilot_client_typing)
        return tts_active, tts_playing_eff, typing_active

    def _compute_pilot_phase_locked(self, cfg: dict[str, Any], now: float) -> str:
        if not cfg.get("pilot_enabled", False):
            return "off"
        if self._paused:
            return "paused"
        if self._pilot_pending_action is not None:
            return "pending_confirm"
        if self._busy:
            return "thinking"
        tts_active, _, typing_active = self._client_wait_flags_locked(now)
        deferred = self._pilot_deferred_action
        if (deferred is not None or self._pilot_auto_running) and typing_active:
            return "waiting_typing"
        if deferred is not None and bool(deferred.get("wait_tts")):
            if (not deferred.get("tts_seen") and now < float(deferred.get("min_exec_ts", 0.0))) or tts_active:
                return "waiting_tts"
        if self._pilot_auto_running and tts_active:
            return "waiting_tts"
        if self._pilot_auto_running:
            return "running"
        return "idle"

    def update_pilot_client_state(
        self,
        *,
        tts_playing: bool | None = None,
        tts_pending: int | None = None,
        typing: bool | None = None,
    ) -> dict[str, Any]:
        """클라이언트의 TTS 재생 및 채팅 입력 상태를 TTL과 함께 갱신합니다."""
        cfg = self._store.get_config()
        now = time.monotonic()
        should_wake = False
        should_broadcast = False
        with self._lock:
            prev_phase = self._compute_pilot_phase_locked(cfg, now)
            if tts_playing is not None:
                self._pilot_client_tts_playing = bool(tts_playing)
                self._pilot_client_tts_ts = now
            if tts_pending is not None:
                self._pilot_client_tts_pending = max(0, min(100, int(tts_pending)))
                self._pilot_client_tts_ts = now
            if typing is not None:
                self._pilot_client_typing = bool(typing)
                self._pilot_client_typing_ts = now
            if self._pilot_deferred_action is not None:
                if (tts_playing is True) or (tts_pending is not None and int(tts_pending) > 0):
                    self._pilot_deferred_action["tts_seen"] = True
            tts_done = (tts_playing is False and self._pilot_client_tts_pending == 0) or (
                tts_pending == 0 and not self._pilot_client_tts_playing
            )
            if tts_done or typing is False:
                should_wake = True
            tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
            tts_fresh = self._pilot_client_tts_ts > 0.0 and (now - self._pilot_client_tts_ts) <= _PILOT_CLIENT_TTS_TTL
            new_phase = self._compute_pilot_phase_locked(cfg, now)
            should_broadcast = new_phase != prev_phase
            res = {
                "tts_playing": tts_playing_eff,
                "tts_pending": self._pilot_client_tts_pending if tts_fresh else 0,
                "tts_active": tts_active,
                "typing": typing_active,
                "has_deferred_action": self._pilot_deferred_action is not None,
                "phase": new_phase,
            }
        if should_wake:
            self._pilot_wake_event.set()
        if should_broadcast:
            self.broadcast_state()
        return res

    def _get_window_dpi(self, hwnd: int) -> int:
        if os.name != "nt" or hwnd <= 0:
            return 96
        api = getattr(self._pilot, "_api", None)
        if api is not None:
            getter = getattr(api, "get_window_dpi", None)
            if callable(getter):
                try:
                    val = int(getter(int(hwnd)) or 0)
                    return val if val >= 48 else 96
                except Exception:
                    return 96
            if not hasattr(api, "_u"):
                return 96
        try:
            u32 = ctypes.WinDLL("user32", use_last_error=True)
            fn = getattr(u32, "GetDpiForWindow", None)
            if fn is None:
                return 96
            fn.argtypes = [wintypes.HWND]
            fn.restype = wintypes.UINT
            dpi = int(fn(wintypes.HWND(int(hwnd))) or 0)
            return dpi if dpi >= 48 else 96
        except Exception:
            return 96

    def _check_mouse_interrupt(self, hwnd: int) -> bool:
        dpi = self._get_window_dpi(hwnd)
        try:
            return bool(self._pilot.check_mouse_interrupt(game_hwnd=hwnd or None, dpi=dpi))
        except TypeError:
            return bool(self._pilot.check_mouse_interrupt())

    def _capture_pilot_frame(self, hwnd: int, cfg: dict[str, Any]) -> tuple[Any, Any, bytes, bytes]:
        """대리 플레이 전용 1280px 이상 단일 JPEG 인코딩 캡처를 수행합니다."""
        target_w = max(int(cfg.get("max_width", 960)), _PILOT_CAPTURE_MIN_WIDTH)
        img: Any = None
        cap_pil = getattr(self._capture, "capture_window_pil", None)
        cap_pil_done = False
        if callable(cap_pil):
            try:
                res = cap_pil(hwnd, max_width=target_w)
                img = res[0] if (isinstance(res, tuple) and res) else (None if isinstance(res, tuple) else res)
                cap_pil_done = True
            except Exception:
                img = None
        if not cap_pil_done:
            cap_rgb = getattr(self._capture, "capture_client_rgb", None)
            if callable(cap_rgb):
                img = cap_rgb(hwnd, target_w)
        if img is None:
            return None, None, b"", b""
        sig = self._capture.frame_signature(img)
        use_grid = bool(cfg.get("pilot_grid_overlay", True))
        draw_fn = getattr(pilot_mod, "draw_coord_grid_on_image", None)
        enc_fn = getattr(pilot_mod, "encode_pilot_jpeg", None)
        prev_q = int(cfg.get("jpeg_quality", 80))
        if use_grid and callable(draw_fn) and callable(enc_fn):
            grid_img = draw_fn(img)
            send_jpeg = enc_fn(grid_img, quality=85)
            preview_jpeg = enc_fn(img, quality=prev_q) if cfg.get("preview_enabled", True) else b""
        elif callable(enc_fn):
            raw_jpeg = enc_fn(img, quality=85)
            send_jpeg = overlay_coord_grid(raw_jpeg) if use_grid else raw_jpeg
            preview_jpeg = raw_jpeg
        else:
            raw_jpeg = self._capture.encode_jpeg(img, max(85, prev_q))
            send_jpeg = overlay_coord_grid(raw_jpeg) if use_grid else raw_jpeg
            preview_jpeg = raw_jpeg
        return img, sig, preview_jpeg, send_jpeg

    def _measure_after_action_diff(self, hwnd: int, before_sig: Any, action: dict[str, Any]) -> float | None:
        if before_sig is None or hwnd <= 0 or self._shutdown_event.is_set():
            return None
        if str(action.get("type") or "") == "wait":
            return None
        try:
            sleep_fn = getattr(self._pilot, "_sleep", None)
            if callable(sleep_fn):
                sleep_fn(0.15)
            if self._shutdown_event.is_set():
                return None
            img: Any = None
            cap_pil = getattr(self._capture, "capture_window_pil", None)
            cap_pil_done = False
            if callable(cap_pil):
                try:
                    res = cap_pil(hwnd, max_width=640)
                    img = res[0] if (isinstance(res, tuple) and res) else (None if isinstance(res, tuple) else res)
                    cap_pil_done = True
                except Exception:
                    img = None
            if not cap_pil_done:
                cap_rgb = getattr(self._capture, "capture_client_rgb", None)
                if callable(cap_rgb):
                    img = cap_rgb(hwnd, 640)
            if img is None:
                return None
            after_sig = self._capture.frame_signature(img)
            diff = float(self._capture.mean_diff(after_sig, before_sig))
            with self._lock:
                self._last_diff = round(diff, 2)
                self._last_sent_sig = after_sig
            return round(diff, 2)
        except Exception:
            return None

    def _record_pilot_history_locked(
        self,
        action: dict[str, Any],
        status: str,
        *,
        mean_diff: float | None = None,
        error: str = "",
    ) -> None:
        self._pilot_history_seq += 1
        self._pilot_history.append(
            {
                "seq": self._pilot_history_seq,
                "type": str(action.get("type") or ""),
                "x": action.get("x"),
                "y": action.get("y"),
                "direction": str(action.get("direction") or ""),
                "key": str(action.get("key") or ""),
                "reason": str(action.get("reason") or "").replace("\r", " ").replace("\n", " ").strip()[:120],
                "status": str(status or ""),
                "mean_diff": mean_diff,
                "error": str(error or "")[:160],
            }
        )

    def _write_pilot_log(
        self,
        action: dict[str, Any],
        status: str,
        *,
        mean_diff: float | None = None,
        error: str = "",
        latency_ms: int | None = None,
        secrets: list[str] | None = None,
    ) -> None:
        """메타데이터 전용 pilot.jsonl 로그를 기록합니다(대사·키·토큰·이메일 제외, 1MB 로테이션)."""
        safe_err = ""
        if error:
            sec_list = secrets if secrets is not None else self._store.get_all_secrets()
            redacted_err = default_llm.redact(str(error), sec_list)
            safe_err = _WIN_PATH_RE.sub("[PATH]", _EMAIL_RE.sub("[EMAIL]", redacted_err))[:240]
        rec = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "type": str(action.get("type") or ""),
            "x": action.get("x"),
            "y": action.get("y"),
            "direction": str(action.get("direction") or ""),
            "key": str(action.get("key") or ""),
            "status": str(status or ""),
            "mean_diff": mean_diff,
            "error": safe_err,
            "latency_ms": latency_ms,
        }
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        log_path = self._store.path.parent / "logs" / "pilot.jsonl"
        with self._pilot_log_lock:
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                if log_path.exists() and log_path.stat().st_size >= _PILOT_LOG_MAX_BYTES:
                    rot_path = log_path.with_name("pilot.jsonl.1")
                    os.replace(log_path, rot_path)
                with open(log_path, "a", encoding="utf-8", newline="\n") as fp:
                    fp.write(line)
            except OSError:
                pass

    def _count_click_stall_locked(self) -> int:
        done_items = [e for e in self._pilot_history if e.get("status") == "done"]
        if not done_items:
            return 0
        last = done_items[-1]
        if last.get("type") not in _PILOT_CLICK_TYPES or last.get("x") is None or last.get("y") is None:
            return 0
        if last.get("mean_diff") is None or float(last["mean_diff"]) >= _PILOT_STALL_DIFF_LIMIT:
            return 0
        rx = float(last["x"])
        ry = float(last["y"])
        streak = 0
        for item in reversed(done_items):
            if item.get("type") not in _PILOT_CLICK_TYPES or item.get("x") is None or item.get("y") is None:
                break
            md = item.get("mean_diff")
            if md is None or float(md) >= _PILOT_STALL_DIFF_LIMIT:
                break
            if math.hypot(float(item["x"]) - rx, float(item["y"]) - ry) > _PILOT_STALL_RADIUS:
                break
            streak += 1
        return streak

    def _append_pilot_context_locked(self, prompt_text: str) -> str:
        if not self._pilot_history:
            return prompt_text
        lines = ["[Recent Pilot Actions]"]
        for e in self._pilot_history:
            parts = [f"#{e['seq']} {e['type'] or 'unknown'}"]
            if e.get("x") is not None and e.get("y") is not None:
                parts.append(f"({float(e['x']):.2f},{float(e['y']):.2f})")
            if e.get("direction"):
                parts.append(f"dir={e['direction']}")
            if e.get("key"):
                parts.append(f"key={e['key']}")
            parts.append(f"-> {e['status']}")
            if e.get("mean_diff") is not None:
                parts.append(f"diff={e['mean_diff']}")
            if e.get("reason"):
                parts.append(f"[{e['reason']}]")
            lines.append("- " + " ".join(parts))
        if self._count_click_stall_locked() >= _PILOT_STALL_WARN_STREAK:
            lines.append(
                "WARNING: Previous clicks at nearly the same coordinate did not change the screen. "
                "Try a different button, scroll, or key."
            )
        return f"{prompt_text}\n\n" + "\n".join(lines)

    def _resolve_pilot_hwnd(self, hwnd: int | None) -> int:
        if hwnd is not None and not isinstance(hwnd, bool) and str(hwnd).strip() != "":
            try:
                return int(hwnd)
            except (TypeError, ValueError) as exc:
                raise ValueError("대상 창 핸들(hwnd)이 올바르지 않습니다.") from exc
        with self._lock:
            return int(self._target_hwnd or self._pilot_hwnd or 0)

    def _require_pilot_enabled(self, cfg: dict[str, Any]) -> None:
        if not cfg.get("pilot_enabled", False):
            raise ValueError("대리 플레이 기능이 꺼져 있습니다. 설정에서 먼저 활성화해 주세요.")

    def _require_pilot_credentials(self, cfg: dict[str, Any]) -> None:
        if not self._store.has_credentials(cfg["provider"]):
            msg = (
                "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요."
                if cfg["provider"] == "vertex_sa"
                else "설정에서 API 키를 먼저 저장해 주세요."
            )
            raise ValueError(msg)

    def _validate_pilot_window(self, hwnd: int) -> None:
        try:
            self._pilot.validate_target_window(hwnd)
        except PilotError as exc:
            with self._lock:
                self._pilot_last_error = str(exc)
            self.broadcast_state()
            raise

    def pilot_step(
        self,
        user_text: str = "",
        hwnd: int | None = None,
        *,
        _from_auto: bool = False,
    ) -> dict[str, Any]:
        """현재 게임 화면을 보고 안전한 단일 행동을 1회 요청·실행합니다."""
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        h = self._resolve_pilot_hwnd(hwnd)
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")
        self._validate_pilot_window(h)
        self._require_pilot_credentials(cfg)

        max_actions = int(cfg.get("pilot_max_actions", 30))
        max_calls = int(cfg.get("max_calls", 60))
        with self._lock:
            start_epoch = self._pilot_epoch
            start_sid = self._active_session_id
            start_session_epoch = self._session_epoch
            if self._sent_count >= max_calls:
                was_auto = self._pilot_auto_running
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                msg = "설정한 최대 호출 횟수에 도달해 대리 플레이를 정지했어요. 초기화 버튼으로 계속할 수 있어요."
                notice = msg if (was_auto or not _from_auto) else ""
                return_early = msg
            elif self._pilot_action_count >= max_actions:
                was_auto = self._pilot_auto_running
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                msg = "설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요."
                notice = msg if (was_auto or not _from_auto) else ""
                return_early = msg
            elif self._busy:
                notice = "" if _from_auto else "이전 응답을 생성 중이에요."
                return_early = "이전 응답을 생성 중이에요."
            elif self._pilot_pending_action is not None:
                notice = "" if _from_auto else "확인 대기 중인 대리 플레이 동작이 있어요. 먼저 승인하거나 취소해 주세요."
                return_early = "확인 대기 중인 대리 플레이 동작이 있어요."
            elif _from_auto and self._pilot_deferred_action is not None:
                notice = ""
                return_early = "지연된 대리 플레이 동작 실행을 대기 중이에요."
            elif _from_auto and not self._pilot_auto_running:
                notice = ""
                return_early = "대리 플레이 자동 모드가 중지되었어요."
            else:
                notice = ""
                return_early = ""
        if return_early:
            if notice:
                self.emit_notice(notice, "warn" if "최대" in notice else "info")
            self.broadcast_state()
            return {"ok": True, "accepted": False, "reason": return_early, "state": self.get_state()}

        img, sig, preview_jpeg, send_jpeg = self._capture_pilot_frame(h, cfg)
        if img is None:
            err = "화면 캡처에 실패했어요. 게임 창이 화면에 보이고 최소화되어 있지 않은지 확인해 주세요."
            with self._lock:
                self._pilot_last_error = err
            self.emit_notice(err, "warn")
            self.broadcast_state()
            raise PilotError(err)

        cleaned_user = str(user_text or "").strip()
        if not _from_auto:
            self._pilot.reset_mouse_anchor()

        cur_cfg = self._store.get_config()
        cur_max_actions = int(cur_cfg.get("pilot_max_actions", 30))
        cur_max_calls = int(cur_cfg.get("max_calls", 60))
        user_msg: dict[str, Any] | None = None
        abort_reason = ""
        abort_notice = ""
        with self._lock:
            if self._shutdown_event.is_set() or not cur_cfg.get("pilot_enabled", False):
                abort_reason = "대리 플레이 기능이 비활성화되어 요청을 취소했어요."
            elif (
                self._pilot_epoch != start_epoch
                or self._active_session_id != start_sid
                or self._session_epoch != start_session_epoch
            ):
                abort_reason = "요청 처리 중 상태가 바뀌어 취소했어요."
            elif _from_auto and self._pilot_deferred_action is not None:
                abort_reason = "지연된 대리 플레이 동작 실행을 대기 중이에요."
            elif _from_auto and not self._pilot_auto_running:
                abort_reason = "대리 플레이 자동 모드가 중지되었어요."
            elif self._busy:
                abort_reason = "이전 응답을 생성 중이에요."
            elif self._pilot_pending_action is not None:
                abort_reason = "확인 대기 중인 대리 플레이 동작이 있어요."
            elif self._sent_count >= cur_max_calls:
                was_auto = self._pilot_auto_running
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                abort_reason = "설정한 최대 호출 횟수에 도달해 대리 플레이를 정지했어요. 초기화 버튼으로 계속할 수 있어요."
                if was_auto or not _from_auto:
                    abort_notice = abort_reason
            elif self._pilot_action_count >= cur_max_actions:
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                abort_reason = "설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요."
            else:
                if cleaned_user:
                    spk = str(cur_cfg.get("persona_name") or "").strip() or "나"
                    user_msg = self._append_message_locked(
                        role="user",
                        speaker=spk,
                        text=cleaned_user,
                        has_image=True,
                        trigger="pilot",
                    )
                    self._save_active_session_locked()
                if cur_cfg.get("preview_enabled", True) and preview_jpeg and (not self._target_hwnd or self._target_hwnd == h):
                    self._latest_preview = preview_jpeg
                self._last_sent_sig = sig
                self._pending = False
                self._busy = True
                self._pilot_last_error = ""
                self._refresh_status_locked(cur_cfg)
                if cleaned_user:
                    llm_text = render_stickers_for_llm(cleaned_user, _sticker_name_map(cur_cfg))
                    prompt_text = (
                        f"Pilot mode instruction from the player: {llm_text}\n"
                        "Inspect the current game screenshot, react naturally together as active companions "
                        "(let the pilot character lead and co-hosts chime in), and choose the single best next action."
                    )
                else:
                    prompt_text = (
                        "Pilot mode step: inspect the current game screenshot, react naturally together as active companions "
                        "(let the pilot character lead and co-hosts chime in), and choose the single best next action."
                    )
                prompt_text = self._append_pilot_context_locked(prompt_text)
                job: dict[str, Any] = {
                    "trigger": "pilot_auto" if _from_auto else "pilot",
                    "pilot": True,
                    "pilot_hwnd": h,
                    "pilot_from_auto": bool(_from_auto),
                    "pilot_epoch": start_epoch,
                    "pilot_speaker": self._default_speaker_locked(pilot_mode=True),
                    "pilot_before_sig": sig,
                    "user_text": prompt_text,
                    "image_jpeg": send_jpeg,
                    "cfg": cur_cfg,
                    "session_id": start_sid,
                    "session_epoch": start_session_epoch,
                }
                if user_msg is not None:
                    job["exclude_msg_id"] = user_msg["id"]

        if abort_reason:
            if abort_notice:
                self.emit_notice(abort_notice, "warn")
            self.broadcast_state()
            return {"ok": True, "accepted": False, "reason": abort_reason, "state": self.get_state()}

        if user_msg is not None:
            self._broadcast("message", user_msg)

        if not self._enqueue_job(job):
            with self._lock:
                self._busy = False
                self._refresh_status_locked(cfg)
            return {"ok": True, "accepted": False, "reason": "요청 대기열이 가득 찼어요.", "state": self.get_state()}
        self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "state": self.get_state()}

    def pilot_start_auto(self, hwnd: int | None = None) -> dict[str, Any]:
        """AI 대리 플레이 자동 반복 모드를 시작합니다."""
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        h = self._resolve_pilot_hwnd(hwnd)
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")
        self._validate_pilot_window(h)
        self._require_pilot_credentials(cfg)
        max_actions = int(cfg.get("pilot_max_actions", 30))
        max_calls = int(cfg.get("max_calls", 60))
        with self._lock:
            if self._sent_count >= max_calls:
                raise ValueError("설정한 최대 호출 횟수에 도달했어요. 초기화 버튼으로 계속할 수 있어요.")
            if self._pilot_action_count >= max_actions:
                raise ValueError("설정한 대리 플레이 최대 행동 횟수에 도달했어요. 횟수를 초기화해 주세요.")
        self._pilot.reset_mouse_anchor()
        with self._lock:
            self._pilot_epoch += 1
            self._pilot_hwnd = h
            self._pilot_auto_running = True
            self._clear_pilot_pending_and_deferred_locked()
            self._pilot_consec_errors = 0
            self._pilot_last_error = ""
            self._pending = False
            self._pilot_next_ts = time.monotonic()
            self._sync_watch_mode_locked(cfg)
        self._pilot_wake_event.set()
        if bool(cfg.get("pilot_pause_on_mouse", False)):
            start_msg = "AI 대리 플레이 자동 모드를 시작했어요. F9 또는 마우스 이동으로 즉시 멈출 수 있어요."
        else:
            start_msg = "AI 대리 플레이 자동 모드를 시작했어요. F9를 누르면 언제든 멈출 수 있어요."
        self.emit_notice(start_msg, "info")
        self.broadcast_state()
        return {"ok": True, "state": self.get_state()}

    def pilot_stop_auto(self, reason: str = "") -> dict[str, Any]:
        """AI 대리 플레이 자동 반복 모드를 즉시 중지합니다."""
        cfg = self._store.get_config()
        with self._lock:
            was_running = bool(
                self._pilot_auto_running
                or self._pilot_resume_auto_after_pending
                or self._pilot_deferred_action is not None
            )
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._clear_pilot_pending_and_deferred_locked()
            self._sync_watch_mode_locked(cfg)
        self._pilot_wake_event.set()
        note = str(reason or "").strip()
        if was_running and note:
            self.emit_notice(note, "info")
        self.broadcast_state()
        return {"ok": True, "stopped": was_running, "state": self.get_state()}

    def pilot_confirm_pending(self, approve: bool) -> dict[str, Any]:
        """확인 대기 중인 대리 플레이 동작을 승인 실행하거나 취소합니다."""
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        over_limit = False
        stale_pending = False
        reserved = False
        want_resume = False
        pend_epoch_cur = 0
        fallback_hwnd = 0
        spk = "동행"
        before_sig: Any = None
        with self._lock:
            pend = self._pilot_pending_action
            if pend is None:
                raise ValueError("확인 대기 중인 대리 플레이 동작이 없습니다.")
            pend_epoch = pend.get("epoch")
            if pend_epoch is not None and pend_epoch != self._pilot_epoch:
                self._clear_pilot_pending_and_deferred_locked()
                stale_pending = True
            else:
                max_actions = int(cfg.get("pilot_max_actions", 30))
                cur_count = self._pilot_action_count
                fallback_hwnd = int(self._pilot_hwnd or self._target_hwnd or 0)
                spk = str(pend.get("speaker") or self._default_speaker_locked(pilot_mode=True))
                pend_epoch_cur = self._pilot_epoch
                before_sig = self._last_sent_sig
                if approve and cur_count >= max_actions:
                    over_limit = True
                    self._pilot_resume_auto_after_pending = False
                else:
                    want_resume = bool(self._pilot_resume_auto_after_pending)
                    self._pilot_pending_action = None
                    self._pilot_resume_auto_after_pending = False
                    if approve and pend.get("type") not in ("wait", "ask_user"):
                        self._pilot_action_count += 1
                        reserved = True

        if stale_pending:
            self.broadcast_state()
            raise ValueError("만료된 대리 플레이 확인 요청이에요. 다시 시도해 주세요.")

        if over_limit:
            self.broadcast_state()
            raise ValueError("설정한 대리 플레이 최대 행동 횟수에 도달했어요. 횟수를 초기화해 주세요.")

        def _try_resume_locked(cur_c: dict[str, Any]) -> bool:
            if not want_resume or self._paused or self._shutdown_event.is_set():
                return False
            if not cur_c.get("pilot_enabled", False):
                return False
            if self._pilot_epoch != pend_epoch_cur:
                return False
            if self._pilot_action_count >= int(cur_c.get("pilot_max_actions", 30)):
                return False
            if self._sent_count >= int(cur_c.get("max_calls", 60)):
                return False
            self._pilot_auto_running = True
            self._pilot_next_ts = time.monotonic() + int(cur_c.get("pilot_interval_sec", 5))
            self._sync_watch_mode_locked(cur_c)
            return True

        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        if not approve:
            cancelled = {**pend, "speaker": spk, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
            cur_cfg = self._store.get_config()
            with self._lock:
                self._pilot_last_action = cancelled
                self._record_pilot_history_locked(pend, "cancelled")
                resumed = _try_resume_locked(cur_cfg)
            self._write_pilot_log(pend, "cancelled")
            if resumed:
                self._pilot_wake_event.set()
                self.emit_notice("동작을 건너뛰고 자동 진행을 이어갈게요.", "info")
            else:
                self.emit_notice("대리 플레이 동작을 취소했어요.", "info")
            self.broadcast_state()
            return {"ok": True, "approved": False, "executed": False, "resumed": resumed, "action": cancelled, "state": self.get_state()}

        h = int(pend.get("hwnd") or fallback_hwnd or 0)
        try:
            exec_res = self._pilot.execute_action(h, pend)
        except PilotError as exc:
            err = str(exc)
            blocked_act = {**pend, "speaker": spk, "status": "blocked", "error": err, "ts": ts, "ts_ms": ts_ms}
            with self._lock:
                if reserved:
                    self._pilot_action_count = max(0, self._pilot_action_count - 1)
                self._pilot_consec_errors += 1
                self._pilot_last_error = err
                self._pilot_last_action = blocked_act
                self._record_pilot_history_locked(pend, "blocked", error=err)
            self._write_pilot_log(pend, "blocked", error=err)
            self.emit_notice(f"대리 플레이 입력이 차단되었어요: {err}", "warn")
            self.broadcast_state()
            raise
        except Exception:
            if reserved:
                with self._lock:
                    self._pilot_action_count = max(0, self._pilot_action_count - 1)
            raise

        executed = bool(exec_res.get("executed"))
        mean_diff = self._measure_after_action_diff(h, before_sig, exec_res["action"]) if executed else None
        done = {**exec_res["action"], "speaker": spk, "status": "done" if executed else "wait", "ts": ts, "ts_ms": ts_ms}
        cur_cfg = self._store.get_config()
        with self._lock:
            if executed and not reserved:
                self._pilot_action_count += 1
            elif (not executed) and reserved:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            self._pilot_consec_errors = 0
            self._pilot_last_action = done
            self._pilot_last_error = ""
            self._record_pilot_history_locked(exec_res["action"], done["status"], mean_diff=mean_diff)
            resumed = _try_resume_locked(cur_cfg)
        self._write_pilot_log(exec_res["action"], done["status"], mean_diff=mean_diff)
        if resumed:
            self._pilot_wake_event.set()
            self.emit_notice("승인한 동작을 실행했고 자동 진행을 이어갈게요.", "info")
        self.broadcast_state()
        return {"ok": True, "approved": True, "executed": executed, "resumed": resumed, "action": done, "state": self.get_state()}

    def pilot_advance_once(self, method: str = "click", hwnd: int | None = None) -> dict[str, Any]:
        """AI API 호출 없이 대사 넘기기 입력(클릭 또는 Space)을 1회 실행합니다."""
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        h = self._resolve_pilot_hwnd(hwnd)
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")
        max_actions = int(cfg.get("pilot_max_actions", 30))
        with self._lock:
            if self._pilot_action_count >= max_actions:
                raise ValueError("설정한 대리 플레이 최대 행동 횟수에 도달했어요. 횟수를 초기화해 주세요.")
            self._pilot_action_count += 1
            spk = self._default_speaker_locked(pilot_mode=True)
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        try:
            exec_res = self._pilot.advance_dialogue(h, method=method)
        except PilotError as exc:
            err = str(exc)
            with self._lock:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
                self._pilot_consec_errors += 1
                self._pilot_last_error = err
                if self._pilot_consec_errors >= _PILOT_MAX_CONSEC_ERRORS:
                    self._pilot_epoch += 1
                    self._pilot_auto_running = False
                    self._pilot_next_ts = 0.0
                    self._pilot_resume_auto_after_pending = False
                self._pilot_last_action = {"type": "advance", "speaker": spk, "status": "blocked", "error": err, "ts": ts, "ts_ms": ts_ms}
            self._write_pilot_log({"type": "advance"}, "blocked", error=err)
            self.broadcast_state()
            raise
        except Exception:
            with self._lock:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            raise
        executed = bool(exec_res.get("executed", True))
        done = {**exec_res["action"], "speaker": spk, "status": "done" if executed else "wait", "ts": ts, "ts_ms": ts_ms}
        with self._lock:
            if not executed:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            self._pilot_consec_errors = 0
            self._pilot_last_action = done
            self._pilot_last_error = ""
        self._write_pilot_log(exec_res["action"], done["status"])
        self.broadcast_state()
        return {"ok": True, "executed": executed, "action": done, "state": self.get_state()}

    def pilot_reset_count(self) -> dict[str, Any]:
        """대리 플레이 누적 행동 횟수 및 보조 상태를 초기화합니다."""
        with self._lock:
            self._pilot_action_count = 0
            self._pilot_last_error = ""
            self._reset_pilot_session_state_locked()
        self._pilot_wake_event.set()
        self.broadcast_state()
        return {"ok": True, "state": self.get_state()}

    def _pilot_loop(self) -> None:
        while not self._shutdown_event.is_set():
            self._pilot_wake_event.wait(0.25)
            self._pilot_wake_event.clear()
            if self._shutdown_event.is_set():
                break
            try:
                self._pilot_tick()
            except Exception as exc:
                self.emit_notice(f"대리 플레이 루프 오류가 발생했어요: {exc}", "error")

    def _pilot_tick(self) -> None:
        cfg = self._store.get_config()
        now = time.monotonic()

        # 1) 지연 클릭(TTS 완료 대기 / 타이핑 유예) 처리 (수동/자동 공통)
        deferred_to_exec: dict[str, Any] | None = None
        deferred_discarded: dict[str, Any] | None = None
        deferred_waiting = False
        deferred_hwnd = 0
        auto_for_mouse = False
        with self._lock:
            deferred = self._pilot_deferred_action
            if deferred is not None:
                if (
                    self._shutdown_event.is_set()
                    or self._paused
                    or not cfg.get("pilot_enabled", False)
                    or deferred.get("epoch") != self._pilot_epoch
                ):
                    deferred_discarded = deferred
                    self._pilot_deferred_action = None
                else:
                    deferred_hwnd = int(deferred.get("hwnd") or self._pilot_hwnd or self._target_hwnd or 0)
                    auto_for_mouse = bool(self._pilot_auto_running)
                    past_deadline = now >= float(deferred.get("deadline_ts", 0.0))
                    tts_active, _, typing_active = self._client_wait_flags_locked(now)
                    wait_typing = typing_active
                    wait_tts = bool(deferred.get("wait_tts")) and (
                        (not deferred.get("tts_seen") and now < float(deferred.get("min_exec_ts", 0.0)))
                        or tts_active
                    )
                    if not past_deadline and (wait_typing or wait_tts):
                        deferred_waiting = True
                    else:
                        deferred_to_exec = deferred
                        self._pilot_deferred_action = None

        if deferred_discarded is not None:
            self._write_pilot_log(deferred_discarded.get("action") or {}, "cancelled", error="deferred_stale_or_paused")
            self.broadcast_state()

        if deferred_waiting:
            if auto_for_mouse and cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(deferred_hwnd):
                self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
            return

        if deferred_to_exec is not None:
            if auto_for_mouse and cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(deferred_hwnd):
                self._write_pilot_log(deferred_to_exec.get("action") or {}, "cancelled", error="mouse_interrupt")
                self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
                return
            self._execute_pilot_action_now(
                action=deferred_to_exec["action"],
                hwnd=int(deferred_to_exec.get("hwnd") or 0),
                speaker=str(deferred_to_exec.get("speaker") or "동행"),
                expected_epoch=deferred_to_exec.get("epoch"),
                from_auto=bool(deferred_to_exec.get("from_auto")),
                from_chat=bool(deferred_to_exec.get("from_chat")),
                secrets=list(self._store.get_all_secrets()),
                before_sig=deferred_to_exec.get("before_sig"),
                latency_ms=deferred_to_exec.get("latency_ms"),
            )
            self.broadcast_state()
            return

        # 2) 자동 반복 다음 LLM 턴 예약
        with self._lock:
            if not self._pilot_auto_running:
                return
            if not cfg.get("pilot_enabled", False):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                disabled = True
            else:
                disabled = False
            busy = self._busy
            has_pending = self._pilot_pending_action is not None
            has_deferred = self._pilot_deferred_action is not None
            next_ts = self._pilot_next_ts
            h = int(self._pilot_hwnd or self._target_hwnd or 0)
            action_count = self._pilot_action_count
            sent_count = self._sent_count
            tts_active, _, typing_active = self._client_wait_flags_locked(now)
        if disabled:
            self.broadcast_state()
            return
        if cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(h):
            self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
            return
        wait_tts_next = tts_active and bool(cfg.get("pilot_wait_tts", True))
        if busy or has_pending or has_deferred or wait_tts_next or typing_active:
            return
        if sent_count >= int(cfg.get("max_calls", 60)):
            self.pilot_stop_auto("설정한 최대 호출 횟수에 도달해 대리 플레이를 정지했어요.")
            return
        if action_count >= int(cfg.get("pilot_max_actions", 30)):
            self.pilot_stop_auto("설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요.")
            return
        if now < next_ts:
            return
        try:
            self.pilot_step(hwnd=h, _from_auto=True)
            with self._lock:
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cfg.get("pilot_interval_sec", 5))
        except PilotError as exc:
            err = str(exc)
            stopped = False
            with self._lock:
                self._pilot_consec_errors += 1
                self._pilot_last_error = err
                if self._pilot_consec_errors >= _PILOT_MAX_CONSEC_ERRORS:
                    self._pilot_auto_running = False
                    self._pilot_next_ts = 0.0
                    self._pilot_resume_auto_after_pending = False
                    stopped = True
                elif self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cfg.get("pilot_interval_sec", 5))
                err_cnt = self._pilot_consec_errors
            self._write_pilot_log({"type": "capture"}, "error", error=err)
            if stopped:
                self.emit_notice(f"대리 플레이가 연속 {err_cnt}회 실패해 멈췄어요: {err}", "warn")
            else:
                self.emit_notice(f"대리 플레이 단계 실패 ({err_cnt}/{_PILOT_MAX_CONSEC_ERRORS}): {err}", "warn")
            self.broadcast_state()
        except ValueError as exc:
            err = str(exc)
            with self._lock:
                self._pilot_last_error = err
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_resume_auto_after_pending = False
            self._write_pilot_log({"type": "step"}, "error", error=err)
            self.emit_notice(f"대리 플레이를 멈췄어요: {err}", "warn")
            self.broadcast_state()

    def _is_pilot_job_stale_locked(self, job: dict[str, Any], cur_cfg: dict[str, Any]) -> bool:
        if self._shutdown_event.is_set() or not cur_cfg.get("pilot_enabled", False):
            return True
        if job.get("pilot_epoch") != self._pilot_epoch:
            return True
        if bool(job.get("pilot_from_auto")) and not self._pilot_auto_running:
            return True
        h = int(job.get("pilot_hwnd") or 0)
        if self._running and self._target_hwnd and self._target_hwnd != h:
            return True
        return False

    def _execute_pilot_action_now(
        self,
        *,
        action: dict[str, Any],
        hwnd: int,
        speaker: str,
        expected_epoch: Any,
        from_auto: bool,
        from_chat: bool,
        secrets: list[str],
        before_sig: Any = None,
        latency_ms: int | None = None,
    ) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        cur_cfg_exec = self._store.get_config()
        exec_max_actions = int(cur_cfg_exec.get("pilot_max_actions", 30))
        pseudo_job = {"pilot_epoch": expected_epoch, "pilot_from_auto": from_auto, "pilot_hwnd": hwnd}
        over_limit_exec = False
        auto_now = False
        with self._lock:
            if self._is_pilot_job_stale_locked(pseudo_job, cur_cfg_exec):
                self._pilot_last_action = {**action, "speaker": speaker, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                return
            auto_now = bool(self._pilot_auto_running)
        if auto_now and cur_cfg_exec.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(hwnd):
            with self._lock:
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_last_action = {**action, "speaker": speaker, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
            self._write_pilot_log(action, "cancelled", error="mouse_interrupt", latency_ms=latency_ms, secrets=secrets)
            self.emit_notice("마우스 움직임을 감지해 실행 직전에 대리 플레이를 멈췄어요.", "info")
            return

        with self._lock:
            if self._is_pilot_job_stale_locked(pseudo_job, self._store.get_config()):
                self._pilot_last_action = {**action, "speaker": speaker, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                return
            if self._pilot_action_count >= exec_max_actions:
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_last_action = {**action, "speaker": speaker, "status": "limit", "ts": ts, "ts_ms": ts_ms}
                over_limit_exec = True
            else:
                self._pilot_action_count += 1
        if over_limit_exec:
            self._write_pilot_log(action, "limit", latency_ms=latency_ms, secrets=secrets)
            self.emit_notice("설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요.", "warn")
            return

        try:
            exec_res = self._pilot.execute_action(hwnd, action)
        except PilotError as exc:
            pmsg = default_llm.redact(str(exc), secrets)
            stopped = False
            with self._lock:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
                self._pilot_consec_errors += 1
                err_cnt = self._pilot_consec_errors
                self._pilot_last_error = pmsg
                self._pilot_last_action = {**action, "speaker": speaker, "status": "blocked", "error": pmsg, "ts": ts, "ts_ms": ts_ms}
                self._record_pilot_history_locked(action, "blocked", error=pmsg)
                if err_cnt >= _PILOT_MAX_CONSEC_ERRORS:
                    self._pilot_epoch += 1
                    self._pilot_auto_running = False
                    self._pilot_next_ts = 0.0
                    self._pilot_resume_auto_after_pending = False
                    stopped = True
                elif self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_cfg_exec.get("pilot_interval_sec", 5))
                if from_chat:
                    self._pilot_resume_auto_after_pending = False
            self._write_pilot_log(action, "blocked", error=pmsg, latency_ms=latency_ms, secrets=secrets)
            if stopped:
                self.emit_notice(f"대리 플레이 입력이 연속 {err_cnt}회 실패해 자동 진행을 멈췄어요: {pmsg}", "warn")
            else:
                self.emit_notice(f"대리 플레이 입력이 차단되었어요 ({err_cnt}/{_PILOT_MAX_CONSEC_ERRORS}): {pmsg}", "warn")
            return
        except Exception as exc:
            with self._lock:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
                self._pilot_consec_errors += 1
            self._write_pilot_log(action, "error", error=str(exc), latency_ms=latency_ms, secrets=secrets)
            raise

        executed = bool(exec_res.get("executed"))
        final_act = exec_res["action"]
        mean_diff = self._measure_after_action_diff(hwnd, before_sig, final_act) if executed else None
        status_str = "done" if executed else "wait"
        stall_stopped = False
        cur_after = self._store.get_config()
        with self._lock:
            if not executed:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            self._pilot_consec_errors = 0
            self._pilot_last_action = {**final_act, "speaker": speaker, "status": status_str, "ts": ts, "ts_ms": ts_ms}
            self._pilot_last_error = ""
            self._record_pilot_history_locked(final_act, status_str, mean_diff=mean_diff)
            stall_streak = self._count_click_stall_locked() if executed else 0
            if stall_streak >= _PILOT_STALL_STOP_STREAK and self._pilot_auto_running:
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_resume_auto_after_pending = False
                self._pilot_last_error = f"같은 위치를 연속 {stall_streak}회 눌렀지만 화면 변화가 없어 자동 진행을 멈췄어요."
                stall_stopped = True
            else:
                if from_chat:
                    self._maybe_resume_auto_from_chat_locked(cur_after)
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_after.get("pilot_interval_sec", 5))
        self._write_pilot_log(final_act, status_str, mean_diff=mean_diff, latency_ms=latency_ms, secrets=secrets)
        if stall_stopped:
            self.emit_notice(self._pilot_last_error, "warn")

    def _handle_pilot_action(
        self,
        raw_action: Any,
        job: dict[str, Any],
        secrets: list[str],
        *,
        emitted_count: int = 0,
        latency_ms: int | None = None,
    ) -> None:
        cur_cfg = self._store.get_config()
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        with self._lock:
            spk = str(job.get("pilot_speaker") or self._default_speaker_locked(pilot_mode=True))
            stale_early = self._is_pilot_job_stale_locked(job, cur_cfg)
        if stale_early:
            with self._lock:
                self._pilot_last_action = {"type": "wait", "speaker": spk, "reason": "중단되어 취소됨", "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
            return

        action = validate_action(raw_action)
        if action is None:
            err_msg = "AI 응답에 행동(action)이 포함되지 않았어요." if raw_action is None else "허용되지 않은 대리 플레이 동작을 건너뛰었어요."
            with self._lock:
                self._pilot_last_error = err_msg
                self._pilot_last_action = {"type": "wait", "speaker": spk, "reason": "유효한 행동 없음", "status": "skipped", "error": err_msg, "ts": ts, "ts_ms": ts_ms}
                self._record_pilot_history_locked({"type": "wait", "reason": "유효한 행동 없음"}, "skipped", error=err_msg)
                if job.get("pilot_from_chat"):
                    self._pilot_resume_auto_after_pending = False
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
            self._write_pilot_log(
                raw_action if isinstance(raw_action, dict) else {"type": ""},
                "skipped",
                error="missing_action" if raw_action is None else "invalid_action",
                latency_ms=latency_ms,
                secrets=secrets,
            )
            if raw_action is not None:
                self.emit_notice("허용되지 않은 대리 플레이 동작을 건너뛰었어요.", "warn")
            return

        action["reason"] = default_llm.redact(str(action.get("reason") or ""), secrets)[:160]
        if action["type"] == "wait":
            with self._lock:
                self._pilot_consec_errors = 0
                self._pilot_last_error = ""
                self._pilot_last_action = {**action, "speaker": spk, "status": "wait", "ts": ts, "ts_ms": ts_ms}
                self._record_pilot_history_locked(action, "wait")
                if job.get("pilot_from_chat"):
                    self._maybe_resume_auto_from_chat_locked(cur_cfg)
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
            self._write_pilot_log(action, "wait", latency_ms=latency_ms, secrets=secrets)
            return

        max_actions = int(cur_cfg.get("pilot_max_actions", 30))
        with self._lock:
            if self._is_pilot_job_stale_locked(job, cur_cfg):
                self._pilot_last_action = {**action, "speaker": spk, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                return
            over_limit = self._pilot_action_count >= max_actions
        if over_limit:
            with self._lock:
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_last_action = {**action, "speaker": spk, "status": "limit", "ts": ts, "ts_ms": ts_ms}
            self._write_pilot_log(action, "limit", latency_ms=latency_ms, secrets=secrets)
            self.emit_notice("설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요.", "warn")
            return

        h = int(job.get("pilot_hwnd") or 0)
        confirm_choices = bool(cur_cfg.get("pilot_confirm_choices", False))
        needs_gate = (
            _call_has_destructive_keyword(action, strict=confirm_choices)
            or action["type"] == "ask_user"
            or (confirm_choices and bool(action.get("needs_confirm")))
        )
        if needs_gate:
            with self._lock:
                if self._is_pilot_job_stale_locked(job, self._store.get_config()):
                    self._pilot_last_action = {**action, "speaker": spk, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                    return
                self._pilot_epoch += 1
                pend = {
                    **action,
                    "hwnd": h,
                    "speaker": spk,
                    "status": "pending",
                    "epoch": self._pilot_epoch,
                    "ts": ts,
                    "ts_ms": ts_ms,
                }
                self._pilot_resume_auto_after_pending = bool(
                    self._pilot_auto_running or self._pilot_resume_auto_after_pending
                )
                self._pilot_pending_action = pend
                self._pilot_deferred_action = None
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_last_action = dict(pend)
                self._record_pilot_history_locked(action, "pending")
            self._write_pilot_log(action, "pending", latency_ms=latency_ms, secrets=secrets)
            desc = action.get("reason") or action["type"]
            self.emit_notice(f"확인이 필요한 동작이 있어 잠시 멈췄어요: {desc}", "warn")
            return

        # 비차단 지연 클릭 판정 (TTS 완료 대기 / 타이핑 유예)
        now = time.monotonic()
        wait_tts = (
            bool(cur_cfg.get("pilot_wait_tts", True))
            and bool(cur_cfg.get("tts_enabled", False))
            and bool(cur_cfg.get("tts_auto_play", False))
            and int(emitted_count) > 0
        )
        deferred_saved = False
        with self._lock:
            if self._is_pilot_job_stale_locked(job, self._store.get_config()):
                self._pilot_last_action = {**action, "speaker": spk, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                return
            _, _, typing_active = self._client_wait_flags_locked(now)
            if wait_tts:
                tts_seen_init = bool(
                    self._pilot_client_tts_ts >= self._pilot_last_emitted_ts
                    and (self._pilot_client_tts_playing or self._pilot_client_tts_pending > 0)
                )
                self._pilot_deferred_action = {
                    "epoch": self._pilot_epoch,
                    "action": dict(action),
                    "hwnd": h,
                    "speaker": spk,
                    "created_ts": now,
                    "min_exec_ts": now + 2.2,
                    "deadline_ts": now + 24.0,
                    "tts_seen": tts_seen_init,
                    "wait_tts": True,
                    "message_count": int(emitted_count),
                    "from_auto": bool(job.get("pilot_from_auto")),
                    "from_chat": bool(job.get("pilot_from_chat")),
                    "before_sig": job.get("pilot_before_sig"),
                    "latency_ms": latency_ms,
                }
                self._pilot_last_action = {**action, "speaker": spk, "status": "deferred", "ts": ts, "ts_ms": ts_ms}
                deferred_saved = True
            elif typing_active:
                self._pilot_deferred_action = {
                    "epoch": self._pilot_epoch,
                    "action": dict(action),
                    "hwnd": h,
                    "speaker": spk,
                    "created_ts": now,
                    "min_exec_ts": now + 0.4,
                    "deadline_ts": now + 10.0,
                    "tts_seen": False,
                    "wait_tts": False,
                    "message_count": int(emitted_count),
                    "from_auto": bool(job.get("pilot_from_auto")),
                    "from_chat": bool(job.get("pilot_from_chat")),
                    "before_sig": job.get("pilot_before_sig"),
                    "latency_ms": latency_ms,
                }
                self._pilot_last_action = {**action, "speaker": spk, "status": "deferred", "ts": ts, "ts_ms": ts_ms}
                deferred_saved = True
        if deferred_saved:
            return

        self._execute_pilot_action_now(
            action=action,
            hwnd=h,
            speaker=spk,
            expected_epoch=job.get("pilot_epoch"),
            from_auto=bool(job.get("pilot_from_auto")),
            from_chat=bool(job.get("pilot_from_chat")),
            secrets=secrets,
            before_sig=job.get("pilot_before_sig"),
            latency_ms=latency_ms,
        )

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
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                self._proc_name_cache_hwnd = 0
                self._proc_name_cache_val = ""
                self._sync_watch_mode_locked(cfg)
                self._refresh_status_locked(cfg, override=("error", "대상 창이 닫혔어요"))
            self.emit_notice("감시하던 게임 창이 닫혀 감시를 멈췄어요.", "warn")
            self.broadcast_state()
            return

        try:
            new_title = str(self._capture.get_window_title(hwnd) or "")
        except Exception:
            new_title = ""
        proc_name = self._get_process_name_cached(hwnd)
        img = self._capture.capture_client_rgb(hwnd, cfg["max_width"])
        if img is None:
            with self._lock:
                if not self._running or self._target_hwnd != hwnd:
                    return
                if new_title:
                    self._target_title = new_title
                mode_changed = self._sync_watch_mode_locked(cfg, proc=proc_name)
                if self._capture.is_window_minimized(hwnd):
                    self._refresh_status_locked(cfg, override=("paused" if paused else "watching", "대상 창이 최소화되어 있어요"))
                else:
                    self._refresh_status_locked(cfg, override=("watching", "화면을 캡처할 수 없어요"))
                changed = (self._status, self._status_text) != prev_status
            if changed or mode_changed:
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
            if not self._running or self._target_hwnd != hwnd:
                return
            if new_title:
                self._target_title = new_title
            self._sync_watch_mode_locked(cfg, proc=proc_name)
            if preview_jpeg is not None:
                self._latest_preview = preview_jpeg

            diff_vs_prev = 0.0 if self._prev_sig is None else self._capture.mean_diff(sig, self._prev_sig)
            diff_vs_last_sent = 100.0 if self._last_sent_sig is None else self._capture.mean_diff(sig, self._last_sent_sig)
            self._last_diff = round(diff_vs_last_sent, 2)

            pilot_auto = bool(
                self._pilot_auto_running
                or self._pilot_deferred_action is not None
                or self._pilot_resume_auto_after_pending
            )
            if pilot_auto:
                self._pending = False
            elif not paused and diff_vs_last_sent >= float(cfg["threshold"]):
                self._pending = True

            if diff_vs_prev < _STABILITY_DIFF_LIMIT:
                if self._stable_since is None:
                    self._stable_since = now
            else:
                self._stable_since = None

            stable_elapsed = (now - self._stable_since) if self._stable_since is not None else 0.0
            cooldown_left = max(0.0, self._cooldown_until - now)

            if self._pending and stable_elapsed >= float(cfg["stability_sec"]) and cooldown_left == 0.0 and not self._busy and not paused and not pilot_auto:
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
                            "session_id": self._active_session_id,
                            "session_epoch": self._session_epoch,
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
            try:
                self._process_job(job)
            except Exception:
                with self._lock:
                    self._busy = (not self._shutdown_event.is_set()) and (not self._job_queue.empty())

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
        cfg: dict[str, Any] = {}
        secrets: list[str] = []
        is_pilot = bool(job.get("pilot"))
        try:
            exclude_id = job.get("exclude_msg_id")
            job_sid = job.get("session_id")
            job_session_epoch = job.get("session_epoch")
            store_lock = getattr(self._store, "_lock", None)
            with (store_lock if store_lock is not None else contextlib.nullcontext()):
                cfg = self._store.get_config()
                provider = cfg["provider"]
                api_key = self._store.get_api_key(provider)
                vertex_sa = self._store.get_vertex_sa() if provider == "vertex_sa" else None
                vertex_proxy_key = self._store.get_vertex_proxy_key() if provider == "vertex_sa" else ""
                secrets = list(self._store.get_all_secrets())
            if api_key and api_key not in secrets:
                secrets.append(api_key)

            with self._lock:
                if (job_sid is not None and job_sid != self._active_session_id) or (
                    job_session_epoch is not None and job_session_epoch != self._session_epoch
                ):
                    return
                self._busy = True
                start_sid = self._active_session_id
                start_session_epoch = self._session_epoch
                self._refresh_status_locked(cfg)
                system_prompt = self._build_prompt_locked(pilot_mode=is_pilot)
                _, screen_watch_mode = self._resolve_watch_mode_locked(cfg, pilot_active=is_pilot)
                screen_title = self._target_title
                default_speaker = self._default_speaker_locked(pilot_mode=is_pilot)
                max_hist = int(cfg.get("max_history", 10))
                hist_src = [m for m in self._messages if m.get("role") in ("user", "assistant") and m.get("id") != exclude_id]
                smap = _sticker_name_map(cfg)
                raw_hist = hist_src[-max_hist:] if max_hist > 0 else []
                history = [
                    {**m, "text": render_stickers_for_llm(str(m.get("text") or ""), smap)}
                    for m in raw_hist
                ]
            self.broadcast_state()

            tts_enabled = bool(cfg.get("tts_enabled", False))
            tts_lang = str(cfg.get("tts_lang") or "same").strip().lower()
            output_lang = str(cfg.get("output_lang") or "ko").strip().lower()
            tts_required = tts_enabled and tts_lang in ("ja", "ko", "en") and output_lang != tts_lang

            raw_user_text = str(job.get("user_text") or "")
            prefix_parts: list[str] = []
            author_note = str(cfg.get("author_note") or "").strip()
            if author_note:
                prefix_parts.append(
                    "[Author's Note / Current Scenario — follow this closely in tone and premise:\n"
                    f"{author_note}\n"
                    "]"
                )
            screen_ctx = _format_screen_context(screen_watch_mode, screen_title, is_pilot=is_pilot)
            if screen_ctx:
                prefix_parts.append(screen_ctx)
            if prefix_parts:
                raw_user_text = "\n\n".join(prefix_parts) + f"\n\n{raw_user_text}"

            call_kwargs: dict[str, Any] = {
                "cfg": cfg,
                "api_key": api_key,
                "system_prompt": system_prompt,
                "history": history,
                "user_text": raw_user_text,
                "image_jpeg": job.get("image_jpeg"),
                "max_tokens": int(cfg.get("max_tokens", 4096)),
                "timeout": 90,
            }
            if tts_required:
                call_kwargs["tts_required"] = True
                call_kwargs["tts_lang"] = tts_lang
                call_kwargs["output_lang"] = output_lang
            if is_pilot:
                call_kwargs["pilot_enabled"] = True
                extra_pilot_kw = {
                    "pilot_confirm_choices": bool(cfg.get("pilot_confirm_choices", False)),
                    "pilot_read_mode": str(cfg.get("pilot_read_mode") or "summary"),
                }
                try:
                    sig_llm = inspect.signature(self._llm.call_llm)
                    has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_llm.parameters.values())
                    for ek, ev in extra_pilot_kw.items():
                        if has_var_kw or ek in sig_llm.parameters:
                            call_kwargs[ek] = ev
                except (TypeError, ValueError):
                    call_kwargs.update(extra_pilot_kw)
            if provider == "vertex_sa":
                call_kwargs["vertex_sa"] = vertex_sa
                call_kwargs["vertex_proxy_key"] = vertex_proxy_key
            emitted_count = 0
            t_llm_start = time.monotonic()
            raw = self._llm.call_llm(**call_kwargs)
            latency_ms = int(round((time.monotonic() - t_llm_start) * 1000))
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
                with self._lock:
                    self._sent_count += 1
                    self._cooldown_until = time.monotonic() + float(cfg.get("cooldown_sec", 20))
            else:
                prepared: list[tuple[str, str, str]] = []
                for item in parsed:
                    raw_spk = str(item.get("speaker") or default_speaker).strip() or default_speaker
                    spk = default_llm.redact(card_loader.clean_speaker_label(raw_spk), secrets)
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
                    same_session = (
                        self._active_session_id == start_sid
                        and self._session_epoch == start_session_epoch
                    )
                    if same_session:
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
                if new_msgs:
                    emitted_count = len(new_msgs)
                    with self._lock:
                        self._pilot_last_emitted_ts = time.monotonic()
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
            if is_pilot and not self._shutdown_event.is_set():
                parse_action_fn = getattr(self._llm, "parse_llm_pilot_action", default_llm.parse_llm_pilot_action)
                raw_action = parse_action_fn(raw)
                self._handle_pilot_action(
                    raw_action,
                    job,
                    secrets,
                    emitted_count=emitted_count,
                    latency_ms=latency_ms,
                )
        except Exception as exc:
            if not secrets:
                try:
                    secrets = list(self._store.get_all_secrets())
                except Exception:
                    secrets = []
            err_text = default_llm.redact(str(exc), secrets)
            with self._lock:
                self._cooldown_until = max(
                    self._cooldown_until,
                    time.monotonic() + min(5.0, float(cfg.get("cooldown_sec", 20))),
                )
                if is_pilot:
                    self._pilot_consec_errors += 1
                    self._pilot_last_error = err_text
                    if job.get("pilot_from_auto"):
                        if self._pilot_consec_errors >= _PILOT_MAX_CONSEC_ERRORS:
                            self._pilot_auto_running = False
                            self._pilot_next_ts = 0.0
                            self._pilot_resume_auto_after_pending = False
                        else:
                            self._pilot_next_ts = time.monotonic() + int(cfg.get("pilot_interval_sec", 5))
                    elif job.get("pilot_from_chat"):
                        self._pilot_resume_auto_after_pending = False
            if is_pilot:
                self._write_pilot_log({"type": "llm"}, "error", error=err_text, secrets=secrets)
            try:
                self.emit_notice(f"AI 호출에 실패했어요: {err_text}", "error")
            except Exception:
                pass
        finally:
            try:
                cur_cfg = self._store.get_config()
            except Exception:
                cur_cfg = cfg
            with self._lock:
                self._busy = (not self._shutdown_event.is_set()) and (not self._job_queue.empty())
                self._refresh_status_locked(cur_cfg)
            try:
                self.broadcast_state()
            except Exception:
                pass

    def shutdown(self) -> None:
        with self._lock:
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._clear_pilot_pending_and_deferred_locked()
        self._shutdown_event.set()
        self._pilot_wake_event.set()
        try:
            self._job_queue.put_nowait(None)
        except queue.Full:
            pass
        if self._poll_thread.is_alive():
            self._poll_thread.join(timeout=2.0)
        if self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        if self._pilot_thread.is_alive():
            self._pilot_thread.join(timeout=2.0)
        t_sum = self._summarize_thread
        if t_sum is not None and t_sum.is_alive():
            t_sum.join(timeout=2.0)
