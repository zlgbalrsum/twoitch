"""화면 감시, 스마트 자동 트리거, 비동기 LLM 워커, SSE 브로드캐스트 엔진."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
import contextlib
import copy
import ctypes
from ctypes import wintypes
from datetime import datetime
import functools
import hashlib
import inspect
import itertools
import json
import math
import os
from pathlib import Path
import queue
import re
import threading
import time
from typing import Any

from . import brand
from . import capture as default_capture
from . import card_loader
from . import cost
from . import features
from . import llm_client as default_llm
from . import models
from . import pilot as pilot_mod
from . import report
from . import speed
from . import tts as tts_mod
from . import vault_text
from . import vault_keys
from .config import ConfigStore
from .hotkeys import HOTKEY_IDS, key_names
from .pilot import (
    GamePilot,
    PilotError,
    PilotStopped,
    has_destructive_keyword,
    overlay_coord_grid,
    validate_action,
)
from .sessions import MAX_MEMORY_CHARS, SessionStore
from .storage import atomic_write_text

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
# 답은 한 줄씩 오는데 방 파일은 통째로 다시 써야 해서, 이만큼 모았다가 한 번에 써요. 답이 끝나면 기다리지 않아요.
_SAVE_BATCH_SEC = 1.5
_SAVE_RETRY_SEC = 10.0
_NOTICE_REPEAT_SEC = 30.0
_DELTA_COALESCE_AT = 16
_AUTO_SUMMARIZE_RETRY_SEC = 300.0
_STABILITY_DIFF_LIMIT = 1.2
_HURRY_POLL_SEC = 0.25
_HURRY_MAX_SEC = 4.0  # 계속 움직이는 화면에서 CPU 를 계속 쓰지 않게
_HURRY_BEFORE_COOLDOWN_SEC = 1.0
_FLAT_STD_LIMIT = default_capture.FLAT_STD_LIMIT
_MOVING_MIN_SEC = 6.0  # 쿨다운을 아주 짧게 둔 때도, 글자가 써지는 중인 화면을 섣불리 보내지 않아요.
_BLANK_NOTICE_SEC = 25.0  # 로딩 · 암전은 보통 이 안에 끝나요. 더 길면 화면을 못 찍는 것으로 보고 알려요.
_PILOT_HISTORY_MAXLEN = 6
_PILOT_CLIENT_TYPING_TTL = 4.0
_PILOT_CLIENT_TTS_TTL = 28.0
_PILOT_LOG_MAX_BYTES = 1 * 1024 * 1024
_PILOT_STALL_RADIUS = 0.035
_PILOT_STALL_DIFF_LIMIT = 1.5
_PILOT_STALL_WARN_STREAK = 2
_PILOT_STALL_STOP_STREAK = 4
_PILOT_MAX_CONSEC_ERRORS = 3
_PILOT_WAIT_RECHECK_MAX_SEC = 30.0  # 대리 플레이 간격 설정의 최댓값과 같아요.
_PILOT_CAPTURE_MIN_WIDTH = 1280
_PILOT_CLICK_TYPES = frozenset({"click", "double_click", "right_click"})
_STICKER_TOKEN_RE = re.compile(r"\[sticker:(st_[a-f0-9]{8})\]")
_MEMORY_SYSTEM_PROMPT = (
    "Summarize the earlier watch-party or game-watching conversation concisely in Korean "
    "(5 to 10 short bullet points, max 1200 Korean chars). "
    "Focus on concrete story events, clues, passwords, choices, character names, and user preferences. "
    "Merge with the existing summary without duplication. Output plain text only."
)
_CHAT_OVERRIDE_KO_KEYWORDS = (
    "하지 마",
    "잠깐",
    "멈춰",
    "스톱",
    "그만",
    "취소",
    "대신",
    "눌러",
    "클릭",
    "열어",
    "닫아",
    "스크롤",
    "올려",
    "내려",
    "뒤로",
    "앞으로",
    "왼쪽",
    "오른쪽",
    "위쪽",
    "아래쪽",
    "다른",
    "말고",
    "건너뛰",
)
_CHAT_OVERRIDE_EN_KEYWORDS = (
    "stop",
    "wait",
    "don't",
    "dont",
    "cancel",
    "instead",
    "click",
    "press",
    "open",
    "close",
    "scroll",
    "back",
    "left",
    "right",
)
_CHAT_OVERRIDE_KEYWORDS = _CHAT_OVERRIDE_KO_KEYWORDS + _CHAT_OVERRIDE_EN_KEYWORDS
_CHAT_OVERRIDE_EN_RE = re.compile(
    r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in _CHAT_OVERRIDE_EN_KEYWORDS) + r")(?![a-z0-9])",
    re.IGNORECASE,
)


def _has_chat_override_keyword(text: str) -> bool:
    s = str(text or "").strip().lower()
    if not s:
        return False
    if any(kw in s for kw in _CHAT_OVERRIDE_KO_KEYWORDS):
        return True
    return bool(_CHAT_OVERRIDE_EN_RE.search(s))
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


def _others_busy(busy: dict[str, float], client: str, on: bool, now: float, ttl: float) -> bool:
    """이 창의 소식을 적고, 이 창은 끝났지만 다른 창이 아직 바쁘면 True 예요."""
    busy.pop(client, None)
    for name in [name for name, at in busy.items() if now - at > ttl]:
        del busy[name]
    if on:
        busy[client] = now
    return not on and bool(busy)


def _said_together(a: dict[str, Any], b: dict[str, Any], gap: float = 10.0) -> bool:
    try:
        return abs((datetime.fromisoformat(b["ts_iso"]) - datetime.fromisoformat(a["ts_iso"])).total_seconds()) <= gap
    except (KeyError, TypeError, ValueError):
        return True


def _tts_repair_text(item: Any) -> str:
    if isinstance(item, dict):
        item = next((item[key] for key in ("tts", "text", "translation") if isinstance(item.get(key), str)), "")
    return str(item or "").strip()[:600]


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
                pairs = [("{", "}"), ("[", "]")]
                if 0 <= snippet.find("[") < snippet.find("{"):
                    pairs.reverse()  # 앞말 뒤에 온 목록에서 안쪽 하나만 꺼내지 않게 바깥 괄호부터 봐요.
                for lch, rch in pairs:
                    lb, rb = snippet.find(lch), snippet.rfind(rch)
                    if lb != -1 and rb > lb:
                        try:
                            obj = json.loads(snippet[lb : rb + 1])
                            break
                        except Exception:
                            pass
            if isinstance(obj, list):
                out = [_tts_repair_text(x) for x in obj]
                if len(out) == expected:
                    return out
            elif isinstance(obj, dict):
                for key in ("translations", "tts", "items", "lines"):
                    val = obj.get(key)
                    if isinstance(val, list):
                        out = [_tts_repair_text(x) for x in val]
                        if len(out) == expected:
                            return out
    return []


def _sticker_name_map(cfg: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for st in cfg.get("stickers") or []:
        if isinstance(st, dict) and st.get("id") and st.get("name"):
            out[str(st["id"])] = str(st["name"])
    return out


MAX_MESSAGE_CHARS = 12000
_ANSWER_NOT_SAVED = "답은 받았는데 저장을 못 했어요."


def _why_not_saved(exc: BaseException) -> str:
    """파일 경로(사용자 이름이 들어 있어요) 없이 저장 실패의 까닭만 적습니다."""
    return str(getattr(exc, "strerror", None) or (type(exc).__name__ if isinstance(exc, OSError) and exc.filename else exc))[:200]


_HISTORY_MESSAGE_CHARS = 4000


def _checked_length(text: str) -> str:
    if len(text) > MAX_MESSAGE_CHARS:
        raise ValueError(f"한 번에 {MAX_MESSAGE_CHARS:,}자까지 보낼 수 있어요. 지금은 {len(text):,}자예요.")
    return text


def _clip_for_history(text: str) -> str:
    """지난 대화의 아주 긴 한 마디는 앞뒤만 실어요. 저장된 글은 그대로예요."""
    if len(text) <= _HISTORY_MESSAGE_CHARS:
        return text
    head = _HISTORY_MESSAGE_CHARS * 3 // 4
    return f"{text[:head]}\n[...]\n{text[head - _HISTORY_MESSAGE_CHARS:]}"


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
_WIN_PATH_RE = re.compile(r"[A-Za-z]:[\\/][^\s|—\"'<>]+")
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


_VIDEO_ASCII_KW_RE = re.compile(
    r"(?<![a-z0-9])(?:"
    + "|".join(re.escape(kw) for kw in VIDEO_TITLE_KEYWORDS if kw.isascii() and " " not in kw and "+" not in kw)
    + r")(?![a-z0-9])"
)
_VIDEO_SUBSTR_KEYWORDS = tuple(
    kw for kw in VIDEO_TITLE_KEYWORDS if (not kw.isascii()) or " " in kw or "+" in kw
)


def _matches_video_title_keyword(title_low: str) -> bool:
    if not title_low:
        return False
    if any(kw in title_low for kw in _VIDEO_SUBSTR_KEYWORDS):
        return True
    return bool(_VIDEO_ASCII_KW_RE.search(title_low))


def detect_watch_mode(window_title: str, process_name: str, *, pilot_active: bool = False) -> str:
    """창 제목과 프로세스 이름으로 감시 모드(game/video/general)를 경량 판별합니다."""
    if pilot_active:
        return "game"
    proc = _normalize_process_name(process_name)
    title_low = str(window_title or "").strip().lower()
    if proc in VIDEO_PLAYER_EXES:
        return "video"
    has_video_kw = _matches_video_title_keyword(title_low)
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
    if clean_title:
        return f'[Screen Context: Not watching right now. Last viewed window title: "{clean_title}".]'
    return ""


def _format_pilot_action_summary(action: dict[str, Any] | None) -> str:
    if not isinstance(action, dict):
        return ""
    atype = str(action.get("type") or "").strip().lower()
    labels = {
        "click": "클릭",
        "double_click": "더블클릭",
        "right_click": "우클릭",
        "scroll": "스크롤",
        "key": "키",
        "wait": "대기",
        "ask_user": "확인 요청",
        "advance": "대사 넘김",
    }
    head = labels.get(atype, atype or "동작")
    detail = ""
    if atype in ("click", "double_click", "right_click") and action.get("x") is not None and action.get("y") is not None:
        try:
            detail = f" ({float(action['x']):.2f}, {float(action['y']):.2f})"
        except (TypeError, ValueError):
            detail = ""
    elif atype == "scroll":
        d_raw = str(action.get("direction") or "down").lower()
        d_kor = "위" if d_raw == "up" else "아래"
        amt = action.get("amount") or 3
        detail = f" {d_kor} x{amt}"
    elif atype == "key" and action.get("key"):
        detail = f" {str(action['key']).strip()}"
    reason = str(action.get("reason") or "").replace("\r", " ").replace("\n", " ").strip()[:40]
    status = str(action.get("status") or "").strip().lower()
    st_map = {
        "cancelled": "취소",
        "blocked": "차단",
        "skipped": "건너뜀",
        "limit": "한도 도달",
        "pending": "승인 대기",
        "deferred": "실행 대기",
    }
    st_tag = f" [{st_map[status]}]" if status in st_map else ""
    out = f"{head}{detail}"
    if reason:
        out += f" - {reason}"
    return (out + st_tag).strip()


# (화면을 붙였을 때, 안 붙였을 때) 채팅 지시문
_SCREEN_NOTES = (
    ("The latest screenshot is attached.", "No screenshot is attached; reply to the user directly."),
    ("The latest game screenshot is attached.", "No screenshot is attached; reply to the player directly."),
)


@functools.lru_cache(maxsize=1)
def _dpi_for_window_fn() -> Any:
    fn = getattr(ctypes.WinDLL("user32", use_last_error=True), "GetDpiForWindow", None)
    if fn is not None:
        fn.argtypes = [wintypes.HWND]
        fn.restype = wintypes.UINT
    return fn


def _accepts_param(fn: Any, name: str) -> bool:
    """대체 LLM 모듈처럼 일부 인자를 받지 않는 함수에도 안전하게 넘길 수 있는지 확인합니다."""
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False
    return name in params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values())


# 화면(브라우저)이 모두 닫힌 채 이만큼 지나면 감시를 멈춰요. 새로고침 · 재접속은 이 안에 끝나요.
_VIEWER_GONE_SEC = 15.0
# 연결 자체가 거절된 응답(키 오류 · 잔액 부족 · 권한 없음). 다시 보내도 같은 결과라 바로 멈춰요.
_FATAL_LLM_STATUS = frozenset({401, 402, 403})
_MAX_CONSEC_FAILURES = 3
_LIMIT_MESSAGE = "설정한 최대 호출 횟수에 도달했어요. 「횟수 초기화」를 누르면 계속할 수 있어요."


class _ChatEvents(queue.Queue[tuple[str | None, dict[str, Any]]]):
    """브라우저로 보낼 때만 글과 작성 중인 답에 방 번호를 붙여요."""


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
        self._paused_flag = False
        self._pause_held = False  # 일시정지한 채 시작한 대리 플레이 — 끝나면 일시정지로 돌아가요.
        self._watch_epoch = 0  # 감시를 켜고 끄거나 대상 창이 바뀔 때마다 늘어요. 앞서 찍은 화면을 가려내는 데 써요.
        self._start_ticket = 0  # 창 확인이 늦어져도 마지막으로 고른 창과 멈춤이 우선이에요.
        self._remember_lock = threading.Lock()  # 지난 프로그램 저장끼리만 기다려요.
        self._busy = False
        self._pending = False
        self._status = "idle"
        self._status_text = "대기 중"
        self._target_hwnd: int = 0
        self._target_owner: tuple[int, int] | None = None
        self._suggested_hwnd: int | None = None  # 지난번 게임 창. 고르는 칸에만 미리 보이고, 화면은 읽지 않아요.
        self._target_title: str = ""
        self._proc_name_cache_hwnd: int = 0
        self._proc_name_cache_val: str = ""
        self._detected_watch_mode: str = ""
        self._last_diff: float = 0.0
        self._cooldown_until: float = 0.0
        self._sent_count: int = 0
        self._count_epoch = 0
        self._reaction_no = 0
        self._spent: dict[str, Any] = {"calls": 0, "priced": 0, "usd": 0.0}  # 켠 뒤로 부른 횟수와 어림값
        self._hotkeys: dict[str, bool] = dict.fromkeys(HOTKEY_IDS, False)
        self._hotkey_names = key_names(self._store.get_config())
        self._hotkeys_manager: Any = None
        self._hotkeys_held: dict[str, str] | None = None  # 지금 맡겨 둔 키 이름. None 이면 놓은 것이에요.
        self._hotkeys_lock = threading.RLock()
        self._job_pilot = False  # 지금 하는 일이 대리 플레이인지

        self._prev_sig: Any = None
        self._last_sent_sig: Any = None
        self._recent_sent_sigs: deque[Any] = deque(maxlen=4)
        self._stable_since: float | None = None
        self._stable_sig: Any = None
        self._hurry_until: float | None = None  # 장면이 멈추기를 기다리며 자주 살피는 것을 그만둘 때
        self._pending_since: float | None = None  # 달라진 화면을 보내려고 기다리기 시작한 때
        self._blank_since: float | None = None  # 한 가지 색만 찍히기 시작한 때
        self._blank_text: str = ""  # 비어 있지 않으면 상태 글에 「보는 중」 대신 보여 줘요.
        self._blank_told = False
        self._latest_preview: bytes | None = None
        self._preview_allowed = True  # 찍기 시작할 때의 설정과 끝날 때의 설정을 모두 확인해요.
        self._latest_send_jpeg: bytes | None = None
        self._warned_no_key = False
        self._warned_limit = False
        self._consec_failures = 0
        self._pause_label = ""
        self._viewer_gone_since: float | None = None

        self._card: dict[str, Any] | None = None
        self._selected_entries: list[str] = []
        self._messages: list[dict[str, Any]] = []
        self._next_msg_id = 1
        # 응답만 끊겨 같은 전송을 다시 누를 때 써요. 글이나 그림은 여기에 두지 않아요.
        self._saved_sends: dict[tuple[str, str], None] = {}
        self._reading_chat_screens: set[tuple[str, str]] = set()

        self._sessions = SessionStore(self._store.path.parent)
        self._active_session_id: str = ""
        self._session_title: str = "기본 대화방"
        self._session_game_title: str = ""
        self._session_source_mode: str = ""
        self._session_source_process: str = ""
        self._session_author_note: str = ""
        self._stream_turn_seq: int = 0
        self._last_commented_ts: float = 0.0
        self._last_commented_sig: Any = None
        self._memory_summary: str = ""
        self._summarized_count: int = 0
        self._dropped_ua_total: int = 0
        self._memory_summarizing: bool = False
        self._speed_waiting: dict[str, speed.Waiting] = {}  # 반값 길로 기다리는 답 (chat · memory)
        self._last_way: tuple[Any, Any, str] = (None, None, "")  # 마지막 말의 (방, 번호, 이번 답만 고른 속도) — 다시 말하기가 이어 써요
        self._memory_summarize_epoch: int = 0
        self._gen_cancel_epoch: int = 0
        self._in_job: bool = False
        self._job_screen: bool = False  # 지금 기다리는 답에 화면을 붙였는지
        self._job_idle_event = threading.Event()
        self._job_idle_event.set()
        self._session_epoch: int = 0
        self._regen_job: dict[str, Any] | None = None  # 다시 말하기 중 — 옛 답은 새 답이 끝날 때까지 파일에 남겨요.
        self._clear_undo: str = ""
        self._summarize_thread: threading.Thread | None = None

        self._pilot_auto_running: bool = False
        self._pilot_action_count: int = 0
        self._pilot_count_epoch = 0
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
        self._pilot_client_seqs: dict[str, int] = {}  # 화면마다 따로 세요. 새로고침하면 1부터 다시 와요.
        self._pilot_client_tts_from: dict[str, float] = {}  # 말하는 중이라고 알린 창과 그때
        self._pilot_client_typing_from: dict[str, float] = {}
        self._pilot_client_turn_id: str = ""
        self._pilot_client_is_lead: bool | None = None
        self._pilot_last_lead_done_turn_id: str = ""
        self._pilot_turn_seq: int = 0
        self._pilot_active_turn_id: str = ""
        self._pilot_last_phase: str = ""
        self._pilot_last_after_sig: Any = None
        self._pilot_last_wait_active: bool = False
        self._pilot_last_wait_sig: Any = None
        self._pilot_wait_prev_sig: Any = None
        self._pilot_wait_settled_since: float | None = None
        self._pilot_wait_streak: int = 0
        self._pilot_wait_recheck_ts: float = 0.0
        self._pilot_settle_after_action: bool = False
        self._pilot_settle_start_ts: float = 0.0
        self._pilot_settle_stable_since: float | None = None
        self._pilot_settle_prev_sig: Any = None
        self._pilot_settle_saw_motion: bool = False
        self._pilot_last_settle_ms: int | None = None
        self._pilot_last_action_exec_ts: float = 0.0
        self._pilot_first_auto_turn: bool = False
        self._pilot_pipeline_active: bool = False
        self._pilot_last_latency_breakdown: dict[str, int | None] = {
            "ttft_ms": None,
            "llm_ms": None,
            "tts_repair_ms": None,
            "tts_wait_ms": None,
            "settle_ms": None,
        }
        self._pilot_last_emitted_ts: float = 0.0
        self._pilot_wake_event = threading.Event()
        self._pilot_wake_lock = threading.Lock()
        self._pilot_wake_pending: bool = False
        self._pilot_log_lock = threading.Lock()

        self._card_summary_cache_key: Any = None
        self._card_summary_cache_val: dict[str, Any] | None = None
        self._sessions_cache: list[dict[str, Any]] | None = None
        self._sessions_cache_stat: tuple[int, int] | None = None

        self._state_boot = os.urandom(4).hex()  # 다시 켠 서버의 판 번호를 앞 서버의 것과 견주지 않게 해요.
        self._state_rev = 0
        self._state_values: dict[tuple[str, ...], Any] = {}
        self._state_key_revs: dict[tuple[str, ...], int] = {}  # 고치지 않고 새로 갈아 끼워요(잠금 없이 읽어요).
        self._state_tickets = itertools.count(1)
        self._state_ticket = 0
        self._voice_map_snapshot: dict[str, Any] = {}
        self._voice_map_rev = 0
        self._feature_cfg_snapshot: dict[str, Any] | None = None
        self._feature_cfg_rev = 0
        self._sent_state_rev = 0
        self._unsaved = ""  # 아직 방 파일에 안 쓴 답이 있으면, 못 썼을 때 알릴 말
        self._save_due: float | None = None
        self._save_wake = threading.Event()
        self._repeat_notices: dict[str, float] = {}
        self._repeat_notice_lock = threading.Lock()
        self._auto_summarize_after: float = 0.0

        self._subscribers: list[queue.Queue[tuple[str | None, dict[str, Any]]]] = []
        self._listeners: list[queue.Queue[tuple[str | None, dict[str, Any]]]] = []  # 방송 자막처럼 보는 화면으로 치지 않는 쪽
        self._sub_lock = threading.Lock()

        self._job_queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=8)
        self._shutdown_event = threading.Event()

        self._autoload_saved_card()
        self._room_warning = ""
        self._locked_sid = ""  # 켤 때 잠겨 있어 못 연 마지막 방
        self._room_opened: tuple[str, int] = ("", 0)
        self._room_retry_at = 0.0
        self._load_or_init_session()

        self._poll_thread = threading.Thread(target=self._poll_loop, name="watcher-poll", daemon=True)
        self._worker_thread = threading.Thread(target=self._worker_loop, name="llm-worker", daemon=True)
        self._pilot_thread = threading.Thread(target=self._pilot_loop, name="pilot-loop", daemon=True)
        self._save_thread = threading.Thread(target=self._save_loop, name="room-save", daemon=True)
        self._poll_thread.start()
        self._worker_thread.start()
        self._save_thread.start()
        self._pilot_thread.start()

    @property
    def _paused(self) -> bool:
        return self._paused_flag or (self._pause_held and not self._pilot_active_locked())

    @_paused.setter
    def _paused(self, val: bool) -> None:
        if val:
            self._start_ticket += 1
        if val and not self._paused_flag:
            # 바로 재개해도 일시정지 전에 찍던 화면과 대기 중이던 요청은 이어 쓰지 않아요.
            # 보냈던 화면은 남겨서 다시 말하기와 같은 장면 거르기에 써요.
            self._watch_epoch += 1
            self._prev_sig = self._stable_sig = None
            self._stable_since = self._pending_since = self._hurry_until = None
        self._paused_flag = bool(val)
        self._pause_held = False

    def _autoload_saved_card(self) -> None:
        cfg = self._store.get_config()
        cpath = str(cfg.get("card_path") or "").strip()
        if not cpath:
            return
        try:
            card = card_loader.load_card(cpath, source="saved")
            self._card = card
            self._selected_entries = self._saved_entries(card, cfg)
        except Exception:
            self._card = None
            self._selected_entries = []

    @staticmethod
    def _saved_entries(card: dict[str, Any], cfg: dict[str, Any]) -> list[str]:
        """이 카드에서 골라 둔 항목. 다 꺼 뒀으면 꺼진 채로 두고, 카드가 바뀌어 남은 것이 없을 때만 처음 값으로 돌려요."""
        saved = [str(x) for x in (cfg.get("selected_entries") or [])]
        valid_ids = {e["id"] for e in (card.get("entries") or [])}
        kept = [x for x in saved if x in valid_ids]
        return kept if kept or not saved else card_loader.default_selected_entries(card)

    def _apply_loaded_session_locked(self, sess: dict[str, Any]) -> None:
        self._active_session_id = str(sess["id"])
        self._unsaved, self._save_due = "", None
        self._session_title = str(sess.get("title") or "기본 대화방")
        self._session_game_title = str(sess.get("game_title") or "")
        raw_sm = str(sess.get("source_mode") or "").strip().lower()
        self._session_source_mode = raw_sm if raw_sm in ("game", "video", "general") else ""
        self._session_source_process = str(sess.get("source_process") or "").strip().lower()[:80]
        self._session_author_note = str(sess.get("author_note") or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:3000]
        self._latest_send_jpeg = None
        msgs = [m for m in (sess.get("messages") or []) if isinstance(m, dict)]
        self._messages = msgs
        self._regen_job = None
        self._clear_undo = "" if msgs else self._sessions.latest_cleared(self._active_session_id)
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
        self._memory_summarize_epoch += 1
        self._pilot_epoch += 1
        self._pilot_auto_running = False
        self._pilot_next_ts = 0.0
        self._pilot_pending_action = None
        self._reset_pilot_session_state_locked()
        if len(self._messages) > _MAX_STORED_MESSAGES:
            # 지난번에 보관하지 못해 방 파일에 남겨 둔 것을 이제 옮겨요. 이번에도 안 되면 그대로 들고 있어요.
            self._trim_messages_locked(reopened=True)
            if len(self._messages) <= _MAX_STORED_MESSAGES:
                self._save_tidied_session_locked()

    def _retry_tidy_locked(self) -> None:
        """전체 쓰기가 끝난 뒤 보관이나 정리가 늦어져도 다시 확인해요."""
        self._unsaved = "대화 내용은 저장했지만 오래된 대화를 아직 정리하지 못했어요."
        if not self._shutdown_event.is_set():
            self._save_due = time.monotonic() + _SAVE_RETRY_SEC
            self._save_wake.set()

    def _save_tidied_session_locked(self) -> None:
        """넘친 대화를 보관으로 옮긴 뒤의 정리 저장. 방 파일에는 이미 모두 있어 실패해도 다음 저장이 이어서 합니다."""
        try:
            self._save_active_session_locked()
        except Exception:
            self._retry_tidy_locked()
            with contextlib.suppress(Exception):
                self._emit_repeating_notice(self._unsaved, "warn")

    def _save_active_session_locked(
        self,
        expected_sid: str | None = None,
        source_mode_override: str | None = None,
        source_process_override: str | None = None,
    ) -> None:
        if expected_sid is not None and expected_sid != self._active_session_id:
            if expected_sid and source_mode_override in ("game", "video", "general"):
                try:
                    existing = self._sessions.load_session(expected_sid)
                except Exception:
                    existing = None
                if isinstance(existing, dict) and not str(existing.get("source_mode") or "").strip():
                    sp_val = str(source_process_override or "").strip().lower()[:80]
                    upd_fn = getattr(self._sessions, "update_session_source", None)
                    try:
                        if callable(upd_fn):
                            upd_fn(expected_sid, source_mode=source_mode_override, source_process=sp_val)
                        else:
                            existing["source_mode"] = source_mode_override
                            if sp_val:
                                existing["source_process"] = sp_val
                            self._sessions.save_session(existing)
                        self._sessions_cache = None
                    except Exception:
                        pass
            return
        if not self._active_session_id:
            return
        self._note_room_source_locked(source_mode_override, source_process_override)
        # 먼저 넘친 글까지 방 파일에 담아요. 이 쓰기에 실패하면 편집과 삭제를 온전히 되돌릴 수 있어요.
        overflowing = self._unsaved and len(self._messages) > _MAX_STORED_MESSAGES
        self._sessions.save_session(
            {
                "id": self._active_session_id,
                "title": self._session_title,
                "game_title": self._session_game_title,
                "source_mode": self._session_source_mode,
                "source_process": self._session_source_process,
                "author_note": self._session_author_note,
                "messages": self._messages_with_old_answer_locked(),
                "memory_summary": self._memory_summary,
                "summarized_count": self._summarized_count,
            }
        )
        self._unsaved, self._save_due = "", None
        self._sessions_cache = None
        if overflowing:
            self._trim_messages_locked(reopened=True)
            if len(self._messages) <= _MAX_STORED_MESSAGES:
                self._save_tidied_session_locked()

    def _note_room_source_locked(self, source_mode_override: str | None, source_process_override: str | None) -> None:
        """이 방이 어떤 화면을 보며 나눈 대화인지 처음 한 번 적어 둡니다."""
        if self._target_title and (self._running or self._pilot_active_locked() or source_mode_override is not None):
            self._session_game_title = self._target_title  # 멈춘 뒤에 다른 방에서 한 말에 앞 게임을 적지 않아요.
        if not self._session_source_mode and any(m.get("role") in ("user", "assistant") for m in self._messages):
            if source_mode_override in ("game", "video", "general"):
                eff_sm = source_mode_override
            else:
                eff_sm = self._detected_watch_mode
                if eff_sm not in ("game", "video", "general"):
                    _, eff_sm = self._resolve_watch_mode_locked(self._store.get_config())
            if eff_sm in ("game", "video", "general"):
                self._session_source_mode = eff_sm
                if source_process_override is not None:
                    self._session_source_process = str(source_process_override or "").strip().lower()[:80]
                else:
                    h_cur = int(self._target_hwnd or self._pilot_hwnd or 0)
                    if h_cur and self._proc_name_cache_hwnd == h_cur:
                        self._session_source_process = str(self._proc_name_cache_val or "").strip().lower()[:80]

    def _save_soon_locked(self, source_mode_override: str | None, source_process_override: str | None) -> None:
        """받은 답을 잠깐 모았다가 씁니다. 사용자가 한 일(보내기 · 고치기 · 지우기 …)은 되돌릴 수 있어야 해서 여기로 오지 않아요."""
        self._note_room_source_locked(source_mode_override, source_process_override)
        self._unsaved = _ANSWER_NOT_SAVED
        if self._shutdown_event.is_set():
            self._write_unsaved_locked()
        elif self._save_due is None:
            self._save_due = time.monotonic() + _SAVE_BATCH_SEC
            self._save_wake.set()

    def _write_unsaved_locked(self) -> None:
        if not self._unsaved:
            return
        with contextlib.suppress(Exception):  # 알리는 것까지 실패해도 답을 받던 일꾼과 저장 일꾼이 멈추면 안 돼요.
            self._save_or_tell_locked(self._unsaved)
        if self._unsaved:
            self._save_due = time.monotonic() + _SAVE_RETRY_SEC
            self._save_wake.set()

    def save_unsaved(self, timeout: float = 1.5) -> None:
        """모아 둔 답을 지금 씁니다. 콘솔이 닫힐 때처럼 오래 못 기다리는 곳에서 불러요."""
        if self._lock.acquire(timeout=timeout):
            try:
                self._write_unsaved_locked()
            finally:
                self._lock.release()

    def _save_loop(self) -> None:
        wait = None
        while not self._shutdown_event.is_set():
            self._save_wake.wait(wait)
            with self._lock:
                self._save_wake.clear()
                wait = None
                if self._shutdown_event.is_set():
                    return
                due = self._save_due
                if due is None:
                    continue
                left = due - time.monotonic()
                if left > 0:
                    wait = left
                    continue
                self._write_unsaved_locked()
            try:
                self._broadcast_state_if_changed()  # 방 목록의 개수와 시각이 바뀌었어요.
            except Exception:
                pass

    def _save_or_tell_locked(self, text: str, **kwargs: Any) -> None:
        """저장이 안 돼도 하던 일을 이어 가고 까닭만 알려요. 대화는 메모리에 있어 다음 저장 때 같이 적혀요."""
        try:
            self._save_active_session_locked(**kwargs)
        except Exception as exc:
            if not self._unsaved:
                self._unsaved = text
            if not self._shutdown_event.is_set() and self._save_due is None:
                self._save_due = time.monotonic() + _SAVE_RETRY_SEC
                self._save_wake.set()
            self._emit_repeating_notice(f"{text} 화면에는 그대로 있고, 다음에 저장할 때 같이 적어요. ({_why_not_saved(exc)})", "error")

    def _save_or_undo_locked(self, undo: Callable[[], None], what: str) -> None:
        """저장하지 못하면 undo 로 메모리도 되돌려, 화면 속 대화와 파일이 어긋나지 않게 해요."""
        try:
            self._save_active_session_locked()
        except Exception as exc:
            undo()
            raise OSError(f"대화를 저장하지 못해 {what}. 디스크에 빈자리가 있는지 보고 다시 해 주세요. ({_why_not_saved(exc)})") from exc

    def _drop_message_locked(self, msg: dict[str, Any]) -> None:
        self._messages = [m for m in self._messages if m is not msg]

    def _load_or_init_session(self) -> None:
        cfg_sid = str(self._store.get_config().get("active_session_id") or "").strip().lower()
        sess = self._sessions.load_session(cfg_sid) if cfg_sid else None
        created = False
        why = self._sessions.why_unreadable(cfg_sid) if cfg_sid and sess is None else ""
        if why:
            self._room_warning = f"마지막에 쓰던 {why} 우선 다른 방을 열었어요."
            self._locked_sid = cfg_sid if "잠겨" in why else ""
        if sess is None:
            # 마지막으로 쓰던 방을 못 찾아도 빈 방을 늘리지 않고, 남아 있는 가장 최근 방부터 엽니다.
            for item in self._sessions.list_sessions():
                sess = self._sessions.load_session(item["id"])
                if sess is not None:
                    break
        if sess is None:
            sess = self._sessions.create_session(title="기본 대화방", game_title="")
            created = True
        with self._lock:
            self._apply_loaded_session_locked(sess)
            self._room_opened = (self._active_session_id, self._next_msg_id)
        if (created or cfg_sid != sess["id"]) and not self._locked_sid and not getattr(self._store, "unread", False):
            self._store.set_active_session_id(sess["id"])

    def _recover_room(self) -> None:
        """켤 때 잠겨 있던 마지막 방이 풀렸으면 돌아갑니다. 그사이 다른 방에서 말을 했으면 알리기만 해요."""
        sid = self._locked_sid
        if not sid:
            return
        sess = self._sessions.load_session(sid)
        why = self._sessions.why_unreadable(sid) if sess is None else ""
        if "잠겨" in why:
            return
        with self._lock:
            untouched = (self._active_session_id, self._next_msg_id) == self._room_opened and not self._busy and not self._clear_undo
            self._locked_sid = ""
            self._room_warning = f"마지막에 쓰던 {why} 우선 다른 방을 열었어요." if why else ""
            if sess is not None and untouched:
                self._apply_loaded_session_locked(sess)
            now_open = self._active_session_id
        try:
            self._store.set_active_session_id(now_open)  # 다음에 켤 때 지금 쓰는 방부터 열어요.
        except OSError:
            pass
        if sess is None or (not untouched and self._active_session_id == sid):
            self.broadcast_state()
            return
        if untouched:
            self._broadcast("messages_reload", {}, origin=now_open)
            self.emit_notice("잠겨 있던 마지막 방을 다시 열었어요.", "info")
        else:
            self.emit_notice(f"잠겨 있던 방 「{sess['title']}」을 다시 읽을 수 있어요. 대화방 목록에서 골라 주세요.", "info", logged="잠겨 있던 방을 다시 읽을 수 있어요.")
        self.broadcast_state()

    def _recover_settings(self) -> None:
        """시작할 때 잠겨 있던 설정 파일이 풀렸으면 원래 설정으로 돌아갑니다."""
        if not getattr(self._store, "unread", False) or not self._store.retry_unread():
            return
        self._autoload_saved_card()
        self._store.set_active_session_id(self._active_session_id)
        self.on_config_updated()
        self._broadcast("config_reloaded", {})
        broken = str(getattr(self._store, "startup_warning", "") or "")
        self.emit_notice(broken or "저장된 설정을 다시 불러왔어요.", "warn" if broken else "info")

    def set_port(self, port: int) -> None:
        with self._lock:
            self._port = int(port)

    def attach_hotkeys(self, manager: Any) -> None:
        """전역 단축키를 맡깁니다. 감시나 대리 플레이를 하는 동안만 잡고, 끝나면 다른 프로그램에 돌려줘요."""
        with self._hotkeys_lock:
            self._hotkeys_manager = manager

    def _sync_hotkeys(self) -> None:
        with self._hotkeys_lock:
            # self._lock 을 쥔 채 불리기도 해서, 여기서는 그 잠금을 다시 기다리지 않아요(서로 기다리다 멈출 수 있어요).
            manager = self._hotkeys_manager
            names = self._hotkey_names if self._hotkeys_wanted() else None
            if manager is None or names == self._hotkeys_held:
                return
            if self._hotkeys_held is not None:
                manager.stop()
            self._hotkeys_held = names
            status = manager.start(names) if names is not None else {}
            self._hotkeys = {action: bool(status.get(action)) for action in HOTKEY_IDS}
            # 단축키를 못 잡았다는 안내가 다음 상태 알림보다 먼저 도착해야 해요.
            taken = [name for action, name in (names or {}).items() if name and not status.get(action)]
            if taken:
                self._emit_repeating_notice(
                    f"{' · '.join(taken)} 단축키를 못 잡았어요. 다른 프로그램이 쓰고 있어요. 설정의 「단축키」에서 다른 키를 고르거나 화면 단추를 써 주세요.",
                    "warn",
                )

    def _hotkeys_wanted(self) -> bool:
        return not self._shutdown_event.is_set() and bool(
            self._running
            or self._pilot_auto_running
            or self._pilot_resume_auto_after_pending
            or self._pilot_pipeline_active
            or self._pilot_pending_action is not None
            or self._pilot_deferred_action is not None
            or (self._busy and self._job_pilot)
        )

    def _read_process_name(self, hwnd: int) -> str:
        getter = getattr(self._capture, "get_window_process_name", None)
        if not callable(getter):
            getter = getattr(getattr(self._pilot, "_api", None), "get_process_name", None)
        try:
            return _normalize_process_name(str(getter(hwnd) or "")) if callable(getter) else ""
        except Exception:
            return ""

    def _get_process_name_cached(self, hwnd: int, *, force: bool = False) -> str:
        """같은 hwnd에 대해 프로세스 이름을 캐시해 폴링 오버헤드를 없앱니다."""
        h = int(hwnd or 0)
        if h <= 0:
            return ""
        if not force:
            with self._lock:
                if self._proc_name_cache_hwnd == h:
                    return self._proc_name_cache_val
        val = self._read_process_name(h)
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
            self._consec_failures = 0
            cfg = self._store.get_config()
            self._hotkey_names = key_names(cfg)
            if self._sent_count < cfg["max_calls"]:
                self._warned_limit = False
            self._preview_allowed = bool(cfg.get("preview_enabled", True))
            if not self._preview_allowed:
                self._latest_preview = None
            if not cfg.get("pilot_enabled", False):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
            self._sync_watch_mode_locked(cfg)
            self._refresh_status_locked(cfg)
        features.on_config(cfg)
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
            self._status_text = self._pause_label or "일시정지"
        elif self._sent_count >= int(cfg.get("max_calls", 60)):
            self._status = "limit"
            self._status_text = "전송 상한에 닿았어요 — 횟수 초기화"
        elif self._pending:
            self._status = "settling"
            self._status_text = "화면 안정 대기 중"
        else:
            self._status = "watching"
            if self._store.key_stop(cfg.get("provider")):
                self._status_text = vault_text.STATUS
            elif not self._store.has_credentials(cfg.get("provider")):
                self._status_text = "키가 없어 쉬는 중"
            else:
                self._status_text = self._blank_text or "보는 중"

    # --- SSE 구독 ---
    def _wake_pilot(self) -> None:
        with self._pilot_wake_lock:
            self._pilot_wake_pending = True
            self._pilot_wake_event.set()

    def _list_sessions_cached_locked(self) -> list[dict[str, Any]]:
        idx_path = getattr(self._sessions, "_index_path", None)
        cur_stat: tuple[int, int] | None = None
        if isinstance(idx_path, Path):
            try:
                st = idx_path.stat()
                cur_stat = (int(st.st_mtime_ns), int(st.st_size))
            except OSError:
                cur_stat = (-1, -1)
        if self._sessions_cache is not None and cur_stat is not None and cur_stat == self._sessions_cache_stat:
            return [dict(item) for item in self._sessions_cache]
        items = self._sessions.list_sessions()
        self._sessions_cache = [dict(item) for item in items]
        self._sessions_cache_stat = cur_stat
        return items

    def subscribe(self, viewer: bool = True, *, with_room: bool = False) -> queue.Queue[tuple[str | None, dict[str, Any]]]:
        """viewer=False 는 듣기만 해요. 앱 창이 닫히면 그것이 붙어 있어도 보기를 멈춰요."""
        q: queue.Queue[tuple[str | None, dict[str, Any]]] = _ChatEvents(maxsize=64) if with_room else queue.Queue(maxsize=64)
        with self._sub_lock:
            if not viewer:
                self._listeners.append(q)
                return q
            self._subscribers.append(q)
            self._viewer_gone_since = None
        return q

    def unsubscribe(self, q: queue.Queue[tuple[str | None, dict[str, Any]]]) -> None:
        with self._sub_lock:
            if q in self._listeners:
                self._listeners.remove(q)
                return
            try:
                self._subscribers.remove(q)
            except ValueError:
                return
            if not self._subscribers:
                self._viewer_gone_since = time.monotonic()

    def has_viewer(self) -> bool:
        with self._sub_lock:
            return bool(self._subscribers)

    def _check_viewers(self) -> None:
        """보는 화면이 모두 닫힌 채로 있으면 감시와 대리 플레이를 멈춥니다(한 번도 안 붙었으면 그대로)."""
        with self._sub_lock:
            gone = self._viewer_gone_since
        if gone is None or time.monotonic() - gone < _VIEWER_GONE_SEC:
            return
        with self._lock:
            if not (self._running or self._pilot_active_locked()):
                return
        self.stop()
        with self._lock:
            self._refresh_status_locked(self._store.get_config(), override=("idle", "창이 닫혀 보기를 멈췄어요"))

    def _broadcast(self, event: str, data: dict[str, Any], *, origin: str | None = None) -> None:
        tagged = event in (
            "message", "message_updated", "message_deleted", "messages_reload", "messages_cleared",
            "message_delta", "message_draft_clear",
        )
        if tagged:
            with self._lock:
                if origin is None:
                    origin = data.get("session_id", self._active_session_id)
                if origin != self._active_session_id:
                    return
        with self._sub_lock:
            subs = [*self._subscribers, *self._listeners]
            listeners = tuple(self._listeners)
        # 자막과 일반 화면 모두 방이 바뀌기 전 쌓인 대사를 구별해야 해요.
        for q in subs:
            with q.mutex:
                packet = data
                if tagged and q in listeners:
                    packet = {**data, "_overlay_room": origin}
                elif tagged and isinstance(q, _ChatEvents):
                    packet = {**data, "_chat_room": origin}
                self._push_event_locked(q, event, packet)
                q.not_empty.notify()

    @staticmethod
    def _push_event_locked(q: queue.Queue[tuple[str | None, dict[str, Any]]], event: str, data: dict[str, Any]) -> None:
        """느린 화면에는 최신 상태·초안만 남기고, 확정 대사 같은 이벤트는 끝까지 지킵니다."""
        items = q.queue
        if event == "state":
            kept = [it for it in items if it[0] != "state"]
            for name, old in items:
                if name == "state":
                    # 더 새 판의 값을 쓰되, 한쪽에만 얹혀 있던 칸은 잃지 않아요.
                    newer = old.get("state_rev", 0) > data.get("state_rev", 0)
                    data = {**data, **old} if newer else {**old, **data}
        elif event == "message_delta" and len(items) >= _DELTA_COALESCE_AT:
            # 초안은 늘 누적된 전체 글이라, 아직 못 보낸 같은 칸의 옛 초안은 필요 없습니다.
            slot = (data.get("turn_id"), data.get("msg_idx"))
            kept = [
                it
                for it in items
                if not (it[0] == "message_delta" and (it[1].get("turn_id"), it[1].get("msg_idx")) == slot)
            ]
        else:
            kept = list(items)
        limit = q.maxsize
        if limit > 0 and len(kept) >= limit:
            if event in ("state", "message_delta"):
                kept = [it for it in kept if it[0] != "message_delta"]
                if len(kept) >= limit and event == "message_delta":
                    items.clear()
                    items.extend(kept)
                    return
            else:
                for disposable in ("message_delta", "state", "notice"):
                    victim = next((i for i, it in enumerate(kept) if it[0] == disposable), None)
                    if victim is not None:
                        kept.pop(victim)
                        break
                else:
                    if len(kept) >= limit * 8:
                        kept.pop(0)
        kept.append((event, data))
        items.clear()
        items.extend(kept)

    def broadcast_state(self) -> None:
        self._sync_hotkeys()
        state = self.get_state()
        self._sent_state_rev = max(self._sent_state_rev, state["state_rev"])
        self._broadcast("state", state)

    def emit_notice(self, text: str, level: str = "info", logged: str | None = None) -> None:
        """안내 띠를 띄우고 기록에도 남깁니다. 글에 대사나 방 이름이 들어가면 logged 에 그것을 뺀 말을 주세요."""
        secrets = self._store.get_all_secrets()
        safe = default_llm.redact(text, secrets)
        kept = safe if logged is None else default_llm.redact(logged, secrets)
        self._append_log_line("notices.jsonl", {"ts": datetime.now().isoformat(timespec="seconds"), "level": level, "text": report.scrub(kept)[:500]})
        self._broadcast("notice", {"level": level, "text": safe, "ts": datetime.now().strftime("%H:%M:%S")})

    def _emit_repeating_notice(self, text: str, level: str = "warn") -> None:
        """루프에서 되풀이되는 같은 알림은 한동안 한 번만 보냅니다."""
        now = time.monotonic()
        # 단축키를 등록하다가 엔진 잠금을 거꾸로 기다리지 않아요.
        with self._repeat_notice_lock:
            last = self._repeat_notices.get(text)
            if last is not None and now - last < _NOTICE_REPEAT_SEC:
                return
            if len(self._repeat_notices) >= 32:
                self._repeat_notices.clear()
            self._repeat_notices[text] = now
        self.emit_notice(text, level)

    def _broadcast_state_if_changed(self) -> None:
        """감시 폴링용: 마지막으로 알린 뒤 바뀐 것이 없으면 아무것도 보내지 않습니다."""
        self._sync_hotkeys()
        state = self.get_state()
        if state["state_rev"] <= self._sent_state_rev:
            return
        self._sent_state_rev = state["state_rev"]
        self._broadcast("state", state)

    def _stamp_state_locked(self, state: dict[str, Any]) -> dict[str, Any]:
        """덩이(맨 위 칸 하나 · 기능은 기능마다 · 방 목록은 방마다)별로 마지막에 바뀐 판 번호를 적어 둡니다.

        잠금 안에서 불러 번호와 값의 순서가 같아요.
        """
        now = {(key,): val for key, val in state.items() if key != "features"}
        now.update({("features", name): val for name, val in state["features"].items()})
        now[("sessions",)] = [room["id"] for room in state["sessions"]]
        now.update({("sessions", room["id"]): room for room in state["sessions"]})
        gone = self._state_values.keys() - now.keys()
        for part in gone:
            # 사라진 방은 새 방 순서로 알려. 기능만 빈 값으로 남겨야 해.
            if part[0] != "sessions":
                now[part] = None
        changed = [part for part, val in now.items() if part not in self._state_values or self._state_values[part] != val]
        if changed:
            self._state_rev += 1
            self._state_values = now
            revs = {**self._state_key_revs, **dict.fromkeys(changed, self._state_rev)}
            for part in gone:
                if part[0] == "sessions":
                    revs.pop(part, None)
            self._state_key_revs = revs
        return {**state, "state_boot": self._state_boot, "state_rev": self._state_rev}

    def state_since(self, state: dict[str, Any], boot: str, rev: int) -> dict[str, Any]:
        """get_state() 가 준 상태에서, 화면이 이미 아는 판(rev) 뒤에 바뀐 덩이만 남깁니다. 다른 서버의 판이면 통째로 돌려줘요.

        덩이에 없는 칸(기능이 한 번만 얹어 보내는 것)은 늘 남겨요. 사라진 기능 상태는 null 로 보내요.
        방 목록은 바뀐 방(sessions_changed)과, 순서나 방이 바뀌었을 때만 번호 차례(sessions_order)로 나눠 보내요.
        """
        if boot != self._state_boot or state.get("state_boot") != boot:
            return state
        revs = self._state_key_revs
        out: dict[str, Any] = {"state_delta": True}
        for key, val in state.items():
            if key not in ("features", "sessions") and revs.get((key,), rev + 1) > rev:
                out[key] = val
        rooms = state.get("sessions") or []
        changed = [room for room in rooms if revs.get(("sessions", room["id"]), rev + 1) > rev]
        if changed:
            out["sessions_changed"] = changed
        if revs.get(("sessions",), rev + 1) > rev:
            out["sessions_order"] = [room["id"] for room in rooms]
        features_now = state.get("features") or {}
        parts = {part[1]: features_now.get(part[1]) for part, at in revs.items() if part[0] == "features" and at > rev}
        if parts:
            out["features"] = parts
        return out

    # --- 상태 / 미리보기 ---
    def get_state(self) -> dict[str, Any]:
        def read() -> tuple[dict[str, Any], dict[str, Any], Any]:
            cfg = self._store.get_config()
            # 기능이 같은 것을 고쳐 가며 돌려줘도 바뀐 줄 알 수 있게 베껴 둬요.
            return cfg, copy.deepcopy(features.state_extra()), features.active_stickers(cfg)

        ticket = next(self._state_tickets)
        cfg, feature_state, active_stickers = read()
        with self._lock:
            if ticket < self._state_ticket:
                # 나보다 늦게 읽은 쪽이 먼저 들어왔어요. 낡은 값에 새 판 번호가 붙지 않게 다시 읽어요.
                cfg, feature_state, active_stickers = read()
            else:
                self._state_ticket = ticket
            # 화자 이름과 목소리 값은 상태에 싣지 않아요. 설정 사본이 달라질 때만 각 창이 다시 읽어요.
            voice_map = cfg.get("tts_voice_map") or {}
            if self._voice_map_snapshot != voice_map:
                self._voice_map_snapshot = voice_map
                self._voice_map_rev += 1
            # 기능 설정도 값은 싣지 않고 번호만 알려요. 다른 창이 바꾼 때만 각 창이 설정을 다시 읽어요.
            feature_cfg = {name: cfg.get(name) for name in features.DEFAULTS}
            if self._feature_cfg_snapshot != feature_cfg:
                self._feature_cfg_snapshot = feature_cfg
                self._feature_cfg_rev += 1
            now = time.monotonic()
            cd_left = round(max(0.0, self._cooldown_until - now), 1)
            watch_mode_cfg, detected_watch_mode = self._resolve_watch_mode_locked(cfg)
            card_summary = None
            if self._card is not None:
                raw_cohosts = cfg.get("pilot_cohosts")
                cohosts = [str(x).strip() for x in raw_cohosts if str(x).strip()] if isinstance(raw_cohosts, list) else []
                use_pilot_sum = bool(cfg.get("pilot_enabled", False) and (self._pilot_auto_running or self._pilot_deferred_action is not None))
                stickers_sig = tuple(
                    (
                        str(st.get("id") or ""),
                        str(st.get("name") or ""),
                        str(st.get("speaker") or ""),
                        str(st.get("hint") or ""),
                    )
                    for st in (active_stickers or [])
                    if isinstance(st, dict)
                )
                cache_key = (
                    id(self._card),
                    self._card.get("path"),
                    tuple(self._selected_entries),
                    cfg["prompt_mode"],
                    cfg["output_lang"],
                    cfg["user_note"],
                    str(cfg.get("persona_name") or ""),
                    str(cfg.get("persona_desc") or ""),
                    str(cfg.get("emoji_mode") or "auto"),
                    stickers_sig,
                    str(cfg.get("sticker_mode") or "auto"),
                    self._memory_summary,
                    bool(cfg.get("tts_enabled", False)),
                    str(cfg.get("tts_lang") or "same"),
                    use_pilot_sum,
                    str(cfg.get("pilot_speaker") or ""),
                    bool(cfg.get("pilot_confirm_choices", False)),
                    tuple(cohosts),
                    str(cfg.get("pilot_cohost_mode") or "auto"),
                    str(cfg.get("pilot_read_mode") or "summary"),
                    str(cfg.get("preview_shield") or "none"),
                    detected_watch_mode or "game",
                )
                if cache_key == self._card_summary_cache_key and self._card_summary_cache_val is not None:
                    card_summary = dict(self._card_summary_cache_val)
                else:
                    card_summary = card_loader.summarize_card_public(
                        self._card,
                        self._selected_entries,
                        prompt_mode=cfg["prompt_mode"],
                        output_lang=cfg["output_lang"],
                        user_note=cfg["user_note"],
                        include_entries=False,
                        persona_name=str(cfg.get("persona_name") or ""),
                        persona_desc=str(cfg.get("persona_desc") or ""),
                        emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                        stickers=active_stickers,
                        sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                        memory_summary=self._memory_summary,
                        tts_enabled=bool(cfg.get("tts_enabled", False)),
                        tts_lang=str(cfg.get("tts_lang") or "same"),
                        pilot_enabled=use_pilot_sum,
                        pilot_speaker=str(cfg.get("pilot_speaker") or ""),
                        pilot_confirm_choices=bool(cfg.get("pilot_confirm_choices", False)),
                        pilot_cohosts=cohosts,
                        pilot_cohost_mode=str(cfg.get("pilot_cohost_mode") or "auto"),
                        pilot_read_mode=str(cfg.get("pilot_read_mode") or "summary"),
                        preview_shield=str(cfg.get("preview_shield") or "none"),
                        watch_mode=detected_watch_mode or "game",
                    )
                    self._card_summary_cache_key = cache_key
                    self._card_summary_cache_val = dict(card_summary) if card_summary is not None else None
            pilot_next_in = (
                round(max(0.0, self._pilot_next_ts - now), 1)
                if (self._pilot_auto_running and self._pilot_next_ts > 0.0)
                else 0.0
            )
            _tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
            pilot_phase = self._compute_pilot_phase_locked(cfg, now)
            self._pilot_last_phase = pilot_phase
            config_warning = str(getattr(self._store, "startup_warning", "") or "") or self._room_warning or models.voice_ending(cfg)
            eff_mode_now = detected_watch_mode if detected_watch_mode in ("game", "video", "general") else ""
            ua_msg_cnt = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
            session_context_mismatch = bool(
                self._session_source_mode
                and eff_mode_now
                and self._session_source_mode != eff_mode_now
                and ua_msg_cnt >= 2
            )
            return self._stamp_state_locked({
                "running": self._running,
                "paused": self._paused,
                "busy": self._busy,
                "busy_screen": self._busy and self._job_screen,
                "speed_options": speed.options(cfg),
                "speed_over_note": speed.over_note(cfg),
                "speed_waiting": {k: w.public() for k, w in self._speed_waiting.items() if not w.opened},
                "status": self._status,
                "status_text": self._status_text,
                "target_hwnd": self._target_hwnd or self._suggested_hwnd or 0,
                "target_title": self._target_title,
                "watch_mode": watch_mode_cfg,
                "detected_watch_mode": detected_watch_mode,
                "last_diff": self._last_diff,
                "cooldown_left": cd_left,
                "cooldown_remaining_sec": cd_left,
                "config_warning": config_warning,
                "tts_enabled": bool(cfg.get("tts_enabled", False)),
                "tts_auto_play": bool(cfg.get("tts_auto_play", False)),
                "tts_voice_rev": self._voice_map_rev,
                "feature_cfg_rev": self._feature_cfg_rev,
                "session_context_mismatch": session_context_mismatch,
                "session_source_mode": self._session_source_mode,
                "session_author_note": self._session_author_note,
                "sent_count": self._sent_count,
                "spent": {**self._spent, "usd": round(self._spent["usd"], 6), "text": self.spent_text()},
                "max_calls": int(cfg["max_calls"]),
                # f8 · f9 는 web/app.js 가 읽는 옛 이름이에요(키가 바뀌어도 f8 = 지금 보기 · f9 = 일시정지).
                "hotkeys": {**self._hotkeys, "f8": self._hotkeys["capture"], "f9": self._hotkeys["pause"]},
                "hotkey_names": dict(self._hotkey_names),
                "hotkeys_wanted": self._hotkeys_wanted(),
                "features": feature_state,
                "card": card_summary,
                "port": self._port,
                "active_session_id": self._active_session_id,
                "can_undo_clear": bool(self._clear_undo),
                "sessions": self._list_sessions_cached_locked(),
                "memory_summary": self._memory_summary,
                "memory_summarizing": self._memory_summarizing,
                "pilot": {
                    "auto_running": self._pilot_auto_running,
                    "action_count": self._pilot_action_count,
                    "max_actions": int(cfg.get("pilot_max_actions", 30)),
                    "pending_action": dict(self._pilot_pending_action) if isinstance(self._pilot_pending_action, dict) else None,
                    "last_action": dict(self._pilot_last_action) if isinstance(self._pilot_last_action, dict) else None,
                    "last_action_summary": _format_pilot_action_summary(self._pilot_last_action),
                    "last_latency_breakdown": dict(self._pilot_last_latency_breakdown),
                    "pipeline_active": bool(self._pilot_pipeline_active),
                    "last_error": self._pilot_last_error,
                    "next_in_sec": pilot_next_in,
                    "phase": pilot_phase,
                    "turn_id": self._pilot_active_turn_id,
                    "has_deferred_action": self._pilot_deferred_action is not None,
                    "resume_auto_after_pending": self._pilot_resume_auto_after_pending,
                    "pause_on_mouse": bool(cfg.get("pilot_pause_on_mouse", False)),
                    "tts_playing": tts_playing_eff,
                    "typing": typing_active,
                },
            })

    def get_preview_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_preview

    # --- 카드 관리 ---
    def get_current_card(self) -> dict[str, Any] | None:
        cfg = self._store.get_config()
        raw_cohosts = cfg.get("pilot_cohosts")
        cohosts = [str(x).strip() for x in raw_cohosts if str(x).strip()] if isinstance(raw_cohosts, list) else []
        active_stickers = features.active_stickers(cfg)
        with self._lock:
            _, detected_watch_mode = self._resolve_watch_mode_locked(cfg)
            return card_loader.summarize_card_public(
                self._card,
                self._selected_entries,
                prompt_mode=cfg["prompt_mode"],
                output_lang=cfg["output_lang"],
                user_note=cfg["user_note"],
                include_entries=True,
                persona_name=str(cfg.get("persona_name") or ""),
                persona_desc=str(cfg.get("persona_desc") or ""),
                emoji_mode=str(cfg.get("emoji_mode") or "auto"),
                stickers=active_stickers,
                sticker_mode=str(cfg.get("sticker_mode") or "auto"),
                memory_summary=self._memory_summary,
                tts_enabled=bool(cfg.get("tts_enabled", False)),
                tts_lang=str(cfg.get("tts_lang") or "same"),
                pilot_enabled=bool(cfg.get("pilot_enabled", False) and (self._pilot_auto_running or self._pilot_deferred_action is not None)),
                pilot_speaker=str(cfg.get("pilot_speaker") or ""),
                pilot_confirm_choices=bool(cfg.get("pilot_confirm_choices", False)),
                pilot_cohosts=cohosts,
                pilot_cohost_mode=str(cfg.get("pilot_cohost_mode") or "auto"),
                pilot_read_mode=str(cfg.get("pilot_read_mode") or "summary"),
                preview_shield=str(cfg.get("preview_shield") or "none"),
                watch_mode=detected_watch_mode or "game",
            )

    def load_card(self, path: Path | str, source: str = "file") -> dict[str, Any]:
        card = card_loader.load_card(path, source=source)
        cfg = self._store.get_config()
        if str(cfg.get("card_path") or "") == card["path"]:
            sel = self._saved_entries(card, cfg)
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
            self._card_summary_cache_key = None
            self._card_summary_cache_val = None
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
            "persona_name": str(cfg.get("persona_name") or ""),
            "persona_desc": str(cfg.get("persona_desc") or ""),
            "emoji_mode": str(cfg.get("emoji_mode") or "auto"),
            "stickers": features.active_stickers(cfg),
            "sticker_mode": str(cfg.get("sticker_mode") or "auto"),
            "memory_summary": self._memory_summary,
            "tts_enabled": bool(cfg.get("tts_enabled", False)),
            "tts_lang": str(cfg.get("tts_lang") or "same"),
            "pilot_enabled": use_pilot,
            "pilot_speaker": str(cfg.get("pilot_speaker") or ""),
            "pilot_confirm_choices": bool(cfg.get("pilot_confirm_choices", False)),
            "pilot_cohosts": cohosts,
            "pilot_cohost_mode": str(cfg.get("pilot_cohost_mode") or "auto"),
            "pilot_read_mode": str(cfg.get("pilot_read_mode") or "summary"),
            "preview_shield": str(cfg.get("preview_shield") or "none"),
            "watch_mode": "game" if use_pilot else (detected_watch_mode or "game"),
        }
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
    def _window_owner(self, hwnd: int) -> tuple[int, int] | None:
        if hwnd <= 0 or hwnd.bit_length() > ctypes.sizeof(ctypes.c_void_p) * 8:
            return 0, 0
        owner = getattr(self._capture, "get_window_owner", None)
        if not callable(owner):
            return None  # 가상 창만 쓰는 시험용 캡처예요.
        try:
            thread, process = owner(hwnd)
        except (OSError, TypeError, ValueError, RuntimeError, OverflowError, ctypes.ArgumentError):
            return 0, 0
        return (thread, process) if thread and process else (0, 0)

    def _selected_window(self, hwnd: int, expected_epoch: int | None = None) -> bool:
        with self._lock:
            target, owner, epoch = self._target_hwnd, self._target_owner, self._watch_epoch
            if not hwnd or target != hwnd or (expected_epoch is not None and expected_epoch != epoch):
                return False
            if owner is None:
                return not callable(getattr(self._capture, "get_window_owner", None))
        if self._window_owner(hwnd) != owner:
            self._lost_window(hwnd, epoch)
            return False
        with self._lock:
            return epoch == self._watch_epoch and owner == self._target_owner and hwnd == self._target_hwnd

    def _pilot_input_current(self, watch_epoch: int, pilot_epoch: int) -> bool:
        # 입력 쪽에서도 부르니 창 이동 잠금과 엔진 잠금을 함께 잡지 않아요.
        return (not self._shutdown_event.is_set() and self._watch_epoch == watch_epoch
                and self._pilot_epoch == pilot_epoch)

    def _checked_pilot_owner(
        self, hwnd: int, watch_epoch: int, pilot_epoch: int, *, advance: bool = False,
    ) -> dict[str, Any]:
        """처음 고른 창과 멈춤 여부를 실제 입력 직전까지 이어서 확인해요."""
        def current() -> bool:
            return self._pilot_input_current(watch_epoch, pilot_epoch)

        with self._lock:
            owner = self._target_owner
        if not current():
            raise PilotStopped("입력 전에 대리 플레이를 멈췄어요.")
        if not self._selected_window(hwnd, watch_epoch):
            raise PilotError("대상 창이 바뀌어서 입력을 멈췄어요. 창을 다시 골라 주세요.")
        opts: dict[str, Any] = {"expected_owner": owner} if owner is not None else {}
        fn = self._pilot.advance_dialogue if advance else self._pilot.execute_action
        if _accepts_param(fn, "can_continue"):
            opts["can_continue"] = current
        if not current():
            raise PilotStopped("입력 전에 대리 플레이를 멈췄어요.")
        return opts

    def _cancel_pilot_input(self, count_epoch: int, reserved: bool = True) -> None:
        with self._lock:
            if reserved and count_epoch == self._pilot_count_epoch:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
        self.broadcast_state()

    def _lost_window(self, hwnd: int, epoch: int) -> None:
        cfg = self._store.get_config()
        with self._lock:
            if self._target_hwnd != hwnd or self._watch_epoch != epoch:
                return  # 그사이 다른 창을 골랐어요.
            self._running = self._paused = self._pending = False
            self._target_hwnd = self._pilot_hwnd = 0
            self._suggested_hwnd = 0
            self._target_title = ""
            self._target_owner = None
            self._watch_epoch += 1
            self._forget_screens_locked()
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._clear_pilot_pending_and_deferred_locked()
            self._proc_name_cache_hwnd = 0
            self._proc_name_cache_val = ""
            self._sync_watch_mode_locked(cfg)
            self._refresh_status_locked(cfg, override=("error", "대상 창이 닫혔어요"))
        self.emit_notice("보던 게임 창이 닫혀 보기를 멈췄어요. 창을 다시 골라 주세요.", "warn")
        self.broadcast_state()

    def _selected_frame(self, hwnd: int, width: int, *, pilot: bool = False, epoch: int | None = None) -> Any:
        # 선택 뒤나 촬영 도중에 창 주인이 바뀌면 그 장을 미리보기나 AI 요청에 넣지 않아요.
        if epoch is None:
            with self._lock:
                epoch = self._watch_epoch
        if not self._selected_window(hwnd, epoch):
            return None
        if pilot and callable(getattr(self._capture, "capture_window_pil", None)):
            try:
                result = self._capture.capture_window_pil(hwnd, max_width=width)
            except Exception:
                if not self._selected_window(hwnd, epoch):
                    return None
            else:
                if not self._selected_window(hwnd, epoch):
                    return None
                return (result[0] if result else None) if isinstance(result, tuple) else result
        read = getattr(self._capture, "capture_client_rgb", None)
        if not callable(read):
            return None
        image = read(hwnd, width)
        return image if self._selected_window(hwnd, epoch) else None

    def _adopt_pilot_window(self, hwnd: int, pilot_epoch: int | None = None) -> None:
        """감시가 꺼진 채 대리 플레이할 창을 대상 창으로 삼습니다. 채팅 · F8 이 지난 게임을 찍지 않게 해요."""
        with self._lock:
            if pilot_epoch is None:
                pilot_epoch = self._pilot_epoch
            if pilot_epoch != self._pilot_epoch:
                return
            check = self._running or self._target_hwnd == hwnd
            epoch = self._watch_epoch
        if check:
            if self._selected_window(hwnd, epoch):
                return
            raise ValueError("대상 창이 바뀌었어요. 창을 다시 골라 주세요.")
        owner = self._window_owner(hwnd)
        if owner == (0, 0):
            raise ValueError("대상 창을 확인하지 못했어요. 창을 다시 골라 주세요.")
        try:
            title = str(self._capture.get_window_title(hwnd) or "").strip()
        except Exception:
            title = ""
        proc_name = self._read_process_name(hwnd)
        if self._window_owner(hwnd) != owner:
            raise ValueError("고르는 사이에 대상 창이 바뀌었어요. 창을 다시 골라 주세요.")
        with self._lock:
            if pilot_epoch != self._pilot_epoch:
                return
            if self._watch_epoch != epoch or self._running:
                raise ValueError("대상 창이 바뀌었어요. 창을 다시 골라 주세요.")
            self._watch_epoch += 1
            self._proc_name_cache_hwnd, self._proc_name_cache_val = hwnd, proc_name
            self._forget_screens_locked()
            self._last_sent_sig = None
            self._target_hwnd = hwnd
            self._target_owner = owner
            self._target_title = title or f"창 #{hwnd}"
            if self._pilot_hwnd:
                self._pilot_hwnd = hwnd

    def _check_pilot_target(self, hwnd: int) -> None:
        with self._lock:
            if self._running and self._target_hwnd and self._target_hwnd != hwnd:
                raise ValueError("보고 있는 창과 다른 창이에요. 보기를 멈춘 뒤 다시 시작해 주세요.")

    def suggest_window(self, windows: list[dict[str, Any]]) -> None:
        """켤 때 한 번, 지난번에 본 프로그램의 창이 딱 하나면 미리 골라 둡니다. 감시는 사용자가 켜야 시작해요."""
        with self._lock:
            if self._suggested_hwnd is not None or self._target_hwnd:
                return
            self._suggested_hwnd = 0  # 고르는 도중에 바꾸지 않게 한 번만 봐요.
        want = str(self._store.get_config().get("last_process") or "")
        if not want:
            return
        same = [int(w["hwnd"]) for w in windows if self._read_process_name(int(w["hwnd"])) == want]
        if len(same) == 1:
            with self._lock:
                self._suggested_hwnd = same[0]
            self.broadcast_state()

    def _remember_process(self, name: str) -> None:
        if name and name != self._store.get_config().get("last_process"):
            try:
                self._store.update({"last_process": name})
            except (OSError, ValueError):
                pass  # 다음에 직접 고르면 돼요.

    def start(self, hwnd: int, title: str | None = None) -> dict[str, Any]:
        h_int = int(hwnd)
        if not h_int:
            raise ValueError("대상 창 핸들(hwnd)이 필요합니다.")
        with self._lock:
            self._start_ticket += 1
            ticket = self._start_ticket
        owner = self._window_owner(h_int)
        if owner == (0, 0) or not self._capture.is_window_valid(h_int):
            raise ValueError("선택한 창을 찾을 수 없습니다. 창 목록을 새로고침해 주세요.")
        try:
            fetched_title = str(self._capture.get_window_title(h_int) or "").strip()
        except Exception:
            fetched_title = ""
        resolved_title = fetched_title or (title or "").strip()
        proc_name = self._read_process_name(h_int)
        if self._window_owner(h_int) != owner:
            raise ValueError("고르는 사이에 대상 창이 바뀌었어요. 창을 다시 골라 주세요.")
        cfg = self._store.get_config()
        with self._lock:
            moved = self._target_hwnd != h_int or self._target_owner != owner
            if ticket != self._start_ticket or self._shutdown_event.is_set():
                return self.get_state()  # 창을 확인하는 사이 멈추거나 다른 창을 골랐어요.
            self._proc_name_cache_hwnd, self._proc_name_cache_val = h_int, proc_name
            if (self._target_hwnd and moved) or (self._pilot_hwnd and (moved or self._pilot_hwnd != h_int)):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_pending_action = None
                self._pilot_hwnd = 0
                self._reset_pilot_session_state_locked()
            if moved:
                self._forget_screens_locked()
            if moved or not self._running:
                self._watch_epoch += 1
                # 같은 창으로 다시 시작하면 제목은 갱신하되 이미 보낸 장면은 기억해요.
                self._last_sent_sig = None
            self._target_hwnd = h_int
            self._target_owner = owner
            self._target_title = resolved_title or f"창 #{h_int}"
            self._running = True
            self._paused = False
            self._pause_label = ""
            self._consec_failures = 0
            self._pending = False
            self._prev_sig = None
            self._stable_since = None
            self._last_diff = 0.0
            self._pending_since = None
            self._blank_since = None
            self._blank_text = ""
            self._blank_told = False
            self._warned_no_key = False
            self._warned_limit = False
            self._sync_watch_mode_locked(cfg, proc=proc_name)
            self._refresh_status_locked(cfg)
            self._save_or_tell_locked("방의 게임 이름을 저장하지 못했어요.")
            at_limit = self._limit_reached_locked(cfg)
            if at_limit:
                self._warned_limit = True
        with self._remember_lock:
            if ticket == self._start_ticket:
                self._remember_process(proc_name)
        if at_limit:
            self.emit_notice(self._limit_words(), "warn")
        self.broadcast_state()
        return self.get_state()

    def stop(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            self._start_ticket += 1
            self._running = False
            self._paused = False
            self._watch_epoch += 1
            self._forget_screens_locked()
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

    def forget_screens(self) -> None:
        """앞서 찍은 화면을 버리고, 찍는 중이거나 줄 서 있던 것도 못 쓰게 합니다."""
        with self._lock:
            self._watch_epoch += 1
            self._pilot_epoch += 1
            self._clear_pilot_pending_and_deferred_locked()
            self._forget_screens_locked()

    def _forget_screens_locked(self) -> None:
        """감시가 끝나면 찍어 둔 화면을 남기지 않습니다."""
        self._latest_preview = None
        self._latest_send_jpeg = None
        self._last_sent_sig = self._last_commented_sig = self._prev_sig = None
        self._stable_sig = self._pilot_last_after_sig = self._hurry_until = None
        self._recent_sent_sigs.clear()
        self._pending, self._stable_since, self._pending_since = False, None, None
        close = getattr(self._capture, "close_window_shots", None)
        if callable(close):
            close()

    def _pilot_active_locked(self) -> bool:
        return bool(
            self._pilot_auto_running
            or self._pilot_resume_auto_after_pending
            or self._pilot_pending_action is not None
            or self._pilot_deferred_action is not None
        )

    def _screen_off_reason_locked(self) -> str:
        """지금 화면을 보내면 안 되는 까닭. 보내도 되면 빈 글입니다."""
        if self._pilot_active_locked() or (self._running and not self._paused):
            return ""
        if self._running:
            return "일시정지 중이라 화면을 보내지 않아요. 다시 시작한 뒤 눌러 주세요."
        return "보기가 꺼져 있어 화면을 보내지 않아요. 「보기 시작」을 누른 뒤 다시 해 주세요."

    def _limit_reached_locked(self, cfg: dict[str, Any]) -> bool:
        """이미 보냈거나 보내려고 줄 서 있는 요청까지 더해 호출 한도에 닿았는지 봅니다."""
        waiting = self._job_queue.qsize() + (1 if self._in_job else 0)
        return self._sent_count + waiting >= int(cfg.get("max_calls", 60))

    def spent_text(self) -> str:
        """켠 뒤로 AI 를 부른 횟수와 어림값 한 줄. 한 번도 안 불렀으면 빈 글."""
        with self._lock:
            calls, priced, usd = self._spent["calls"], self._spent["priced"], self._spent["usd"]
        if not calls:
            return ""
        if not priced:
            return f"켠 뒤로 AI 를 {calls}번 불렀고, 값은 알 수 없는 연결이에요."
        known = "" if priced == calls else f"값을 아는 {priced}번에 "
        return f"켠 뒤로 AI 를 {calls}번 불렀고, {known}약 ${usd:.4f} 썼어요(음성은 빼고 셈한 어림값)."

    def _limit_words(self) -> str:
        return f"{_LIMIT_MESSAGE} {self.spent_text()}".rstrip()

    def _note_failure_locked(self, exc: Exception) -> str:
        """연달아 실패하면 감시를 일시정지하고, 멈췄으면 알릴 말을 돌려줍니다."""
        if getattr(exc, "code", "") == vault_text.STOP_CODE:
            return ""  # 보내지 않은 것이에요. 키를 다시 고르면 이어지게 보기는 켜 둬요.
        fatal = getattr(exc, "status_code", None) in _FATAL_LLM_STATUS
        self._consec_failures += 1
        if fatal and not self._running and self._pilot_active_locked():
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._clear_pilot_pending_and_deferred_locked()
            return "키 · 잔액 · 권한 문제로 거절돼 대리 플레이를 멈췄어요. 연결 설정을 확인한 뒤 다시 시작해 주세요."
        if not self._running or self._paused or not (fatal or self._consec_failures >= _MAX_CONSEC_FAILURES):
            return ""
        self._paused = True
        self._pending = False
        self._pause_label = "연결 오류로 일시정지"
        # 자동 진행 표시가 남으면 첫 누름이 「멈추기」로 먹혀 감시가 안 풀려요.
        self._pilot_epoch += 1
        self._pilot_auto_running = False
        self._pilot_next_ts = 0.0
        self._clear_pilot_pending_and_deferred_locked()
        why = "키 · 잔액 · 권한 문제로 거절돼" if fatal else f"AI 호출이 {self._consec_failures}번 이어서 실패해"
        return f"{why} 보기를 일시정지했어요. 연결 설정을 확인한 뒤 다시 시작해 주세요."

    def stop_watcher(self) -> dict[str, Any]:
        """stop()의 호환 별칭입니다."""
        return self.stop()

    def set_paused(self, val: bool | None = None) -> dict[str, Any]:
        cfg = self._store.get_config()
        stopped_pilot = False
        cleared_pending: dict[str, Any] | None = None
        cleared_deferred: dict[str, Any] | None = None
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        with self._lock:
            was_pilot = bool(
                self._pilot_auto_running
                or self._pilot_resume_auto_after_pending
                or self._pilot_pending_action is not None
                or self._pilot_deferred_action is not None
            )
            if val is None and was_pilot:
                self._paused = True
            else:
                self._paused = (not self._paused) if val is None else bool(val)
            self._pause_label = ""
            if not self._paused:
                self._consec_failures = 0
            if self._paused or (val is None and was_pilot):
                self._pending = False
                self._pilot_epoch += 1
                cleared_pending = self._pilot_pending_action
                cleared_deferred = self._pilot_deferred_action
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                if cleared_deferred is not None or cleared_pending is not None:
                    act_src = (
                        dict(cleared_deferred.get("action") or {})
                        if isinstance(cleared_deferred, dict)
                        else dict(cleared_pending or {})
                    )
                    spk_c = str(
                        (cleared_deferred.get("speaker") if isinstance(cleared_deferred, dict) else None)
                        or (cleared_pending.get("speaker") if isinstance(cleared_pending, dict) else None)
                        or self._default_speaker_locked(pilot_mode=True)
                    )
                    self._pilot_last_action = {
                        **act_src,
                        "speaker": spk_c,
                        "status": "cancelled",
                        "error": "paused_f9",
                        "ts": ts,
                        "ts_ms": ts_ms,
                    }
                if was_pilot:
                    stopped_pilot = True
                    self._sync_watch_mode_locked(cfg)
            self._refresh_status_locked(cfg)
        if cleared_pending is not None:
            self._write_pilot_log(cleared_pending, "cancelled", error="paused_f9")
        if cleared_deferred is not None:
            self._write_pilot_log(cleared_deferred.get("action") or {}, "cancelled", error="paused_f9")
        if stopped_pilot:
            self._wake_pilot()
            key = self._hotkey_names["pause"]
            self.emit_notice(f"일시정지{f'({key})' if key else ''}로 대리 플레이를 즉시 멈췄어요.", "info")
        self.broadcast_state()
        return self.get_state()

    def toggle_pause(self) -> dict[str, Any]:
        """set_paused(None)의 호환 별칭입니다."""
        return self.set_paused(None)

    def reset_count(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            self._sent_count = 0
            self._count_epoch += 1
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
        pilot_turn_id: str = "",
        pilot_msg_idx: int | None = None,
        trim: bool = True,
        outside: bool = False,
        turn: int | None = None,
        screen: bool = False,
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
        if pilot_turn_id:
            msg["pilot_turn_id"] = str(pilot_turn_id)[:64]
            msg["pilot_msg_idx"] = int(pilot_msg_idx) if pilot_msg_idx is not None else 0
        if outside:
            msg["outside"] = True  # 모르는 사람의 글(방송 채팅)을 읽고 한 답. 대리 플레이와 장기 기억에는 안 넘겨요.
        if turn is not None:
            msg["turn"] = int(turn)  # 한 번의 답에 온 줄끼리 같은 번호예요. 다시 받을 때 그 답만 바꿔요.
        if screen:
            msg["screen"] = True  # 내 말이 아니라 화면을 보고 한 답. 다시 받을 때 앞의 옛 말에 대답하지 않게 해요.
        self._next_msg_id += 1
        self._messages.append(msg)
        if trim:
            self._trim_messages_locked()
        return msg

    def _trim_messages_locked(self, *, reopened: bool = False) -> None:
        """방에 담는 개수를 넘으면 오래된 대화를 보관 파일로 옮깁니다."""
        overflow = len(self._messages) - _MAX_STORED_MESSAGES
        if overflow <= 0:
            return
        dropped = self._messages[:overflow]
        try:
            first = self._sessions.archive_messages(self._active_session_id, dropped, skip_saved=reopened)
        except (OSError, ValueError) as exc:
            # 보관하지 못했으면 버리지 않고 들고 있다가 다음에 다시 옮겨요.
            if reopened:
                self._retry_tidy_locked()
            with contextlib.suppress(Exception):
                self._emit_repeating_notice(f"오래된 대화를 보관 파일로 옮기지 못했어요: {exc}", "warn")
            return
        dropped_ua = sum(1 for m in dropped if m.get("role") in ("user", "assistant"))
        self._dropped_ua_total += dropped_ua
        self._summarized_count = max(0, self._summarized_count - dropped_ua)
        self._messages = self._messages[overflow:]
        if first:
            self.emit_notice(
                f"이 방의 대화가 {_MAX_STORED_MESSAGES}개를 넘어 오래된 것부터 보관 파일로 옮겨요. 「내보내기」에는 모두 들어가요.",
                "info",
            )

    def get_messages(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._messages)

    def chat_snapshot(self, pending_sends: tuple[str, ...] = ()) -> dict[str, Any]:
        """목록을 보내는 동안 방을 바꾸거나 글을 고쳐도 서로 섞이지 않게 해요."""
        with self._lock:
            sid = self._active_session_id
            snapshot = {"session_id": sid, "messages": [dict(m) for m in self._messages]}
            if pending_sends:
                # 새로고침 직전 보냈던 번호만 확인해요. 메시지·보관 파일·AI 입력에는 남기지 않아요.
                snapshot["send_check"] = {
                    "boot": self._state_boot,
                    "saved": [number for number in pending_sends if (sid, number) in self._saved_sends],
                    "at_limit": len(self._saved_sends) >= _MAX_STORED_MESSAGES,
                }
            return snapshot

    def _check_chat_room_locked(self, expected_sid: str | None) -> None:
        # 방마다 글 번호가 1부터 시작해요. 확인과 변경 사이에 방을 바꿀 수 없게 같은 잠금에서 봐요.
        if expected_sid is not None and expected_sid != self._active_session_id:
            raise RuntimeError("대화방이 바뀌었어요. 지금 보고 있는 방을 확인해 주세요.")

    def clear_messages(self, *, expected_sid: str | None = None) -> None:
        """대화를 비웁니다. 비우기 전 내용은 휴지 폴더에 두고 undo_clear 로 되돌릴 수 있습니다."""
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            before = (self._messages, self._regen_job, self._clear_undo, self._summarized_count, self._dropped_ua_total)
            source = (self._session_source_mode, self._session_source_process)
            trashed = ""
            if self._regen_job is not None:
                self._drop_partial_answer_locked(self._regen_job)
            kept = self._messages_with_old_answer_locked()
            if kept:
                trashed = self._clear_undo = self._sessions.trash_cleared(self._active_session_id, kept, self._summarized_count)
            self._regen_job = None
            self._messages = []
            self._summarized_count = 0
            self._dropped_ua_total = 0
            self._session_source_mode = ""
            self._session_source_process = ""

            def undo() -> None:
                self._messages, self._regen_job, self._clear_undo, self._summarized_count, self._dropped_ua_total = before
                self._session_source_mode, self._session_source_process = source
                if not trashed:
                    return
                data = self._sessions.read_cleared(trashed)
                archived = data["messages"][: data["archived_count"]]
                if archived:
                    # 보관분은 휴지 사본에만 남았어요. 메모리로 되살려 두면 다음에 다시 보관돼요(사본은 그대로 둬요).
                    self._messages = [*archived, *self._messages]
                    self._summarized_count += sum(1 for m in archived if m.get("role") in ("user", "assistant"))
                else:
                    self._sessions.forget_cleared(trashed)

            self._save_or_undo_locked(undo, "비우지 않았어요")
            self._latest_send_jpeg = None
            self._session_epoch += 1
            self._memory_summarize_epoch += 1
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            self._pilot_pending_action = None
            self._reset_pilot_session_state_locked()
            room = self._active_session_id
        self._broadcast("messages_cleared", {}, origin=room)
        self.broadcast_state()

    def undo_clear(self, *, expected_sid: str | None = None) -> int:
        """마지막으로 비운 대화를 되돌리고 되살린 개수를 돌려줍니다."""
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            name = self._clear_undo
            if not name:
                raise ValueError("되돌릴 대화가 없어요.")
            if self._unsaved:
                self._save_active_session_locked()
            data = self._sessions.read_cleared(name)
            old = [dict(m) for m in data.get("messages") or [] if isinstance(m, dict)]
            merged = [*old, *self._messages]
            ids = [m["id"] for m in merged if isinstance(m.get("id"), int)]
            next_id = max([self._next_msg_id - 1, *ids]) + 1
            # 앱을 다시 켠 뒤 쓴 글과 번호가 같으면 복구하는 쪽만 바꿔요.
            # 지금 편집·재생 중인 번호를 바꾸면 저장할 때 다른 글을 가리켜요.
            occupied = {str(m.get("id")) for m in self._messages}
            for message in old:
                if str(message.get("id")) in occupied:
                    while str(next_id) in occupied:
                        next_id += 1
                    message["id"] = next_id
                    next_id += 1
                occupied.add(str(message.get("id")))
            # 요약을 어디까지 했는지는 방에 담겨 있던 부분을 기준으로 세요.
            cut = data.get("archived_count")
            if not isinstance(cut, int):  # 3.7.3 까지 비운 것에는 경계가 없어요.
                cut = max(0, len(old) - _MAX_STORED_MESSAGES)
            archived_ua = sum(1 for m in old[:cut] if m.get("role") in ("user", "assistant"))
            before = (self._messages, self._summarized_count, self._memory_summarize_epoch)
            self._messages = merged
            self._summarized_count = archived_ua + max(0, int(data.get("summarized_count") or 0))
            self._memory_summarize_epoch += 1
            try:
                self._save_active_session_locked()  # 되살린 것을 방 파일에 모두 적은 뒤에만 휴지 원본을 지워요.
            except Exception:
                self._messages, self._summarized_count, self._memory_summarize_epoch = before
                raise
            self._next_msg_id = next_id
            # 여기서부터는 되돌린 것이에요. 뒤 정리가 실패해도 다시 눌러 두 번 합치지 않게 표시부터 지워요.
            self._clear_undo = ""
            self._trim_messages_locked()
            if len(self._messages) != len(merged):
                self._save_tidied_session_locked()
            try:
                self._sessions.forget_cleared(name)
            except OSError:
                pass  # 휴지 사본이 하나 남을 뿐이에요.
            room = self._active_session_id
        self._broadcast("messages_reload", {}, origin=room)
        self.broadcast_state()
        return len(old)

    # --- 대화방 세션 / 장기 기억 ---
    def _ensure_not_busy_locked(self) -> None:
        if self._busy or not self._job_queue.empty():
            raise RuntimeError("AI 응답 생성 중에는 방을 바꿀 수 없어요.")

    def list_sessions(self) -> list[dict[str, Any]]:
        return self._sessions.list_sessions()

    def _remember_active_locked(self) -> None:
        try:
            self._store.set_active_session_id(self._active_session_id)
        except OSError:
            self._emit_repeating_notice("방을 열었지만 다음에 시작할 방을 기억하지 못했어요.", "warn")

    def _room_snapshot(self) -> dict[str, Any]:
        # 기능 상태를 읽을 때 방 잠금은 놓고, 같은 방에서 읽은 대화와 묶어요.
        while True:
            with self._lock:
                epoch = self._session_epoch
            state = self.get_state()
            with self._lock:
                if epoch == self._session_epoch:
                    return {"state": state, "messages": [dict(m) for m in self._messages]}

    def create_session(self, title: str = "새 대화") -> dict[str, Any]:
        with self._lock:
            self._ensure_not_busy_locked()
            self._save_active_session_locked()
            sess = self._sessions.create_session(title=title, game_title=self._target_title if self._running or self._pilot_active_locked() else "")
            self._sessions_cache = None
            self._apply_loaded_session_locked(sess)
            new_sid = sess["id"]
            self._remember_active_locked()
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
                why = self._sessions.why_unreadable(norm)
                if why:
                    raise RuntimeError(why)
                raise FileNotFoundError("해당 대화방을 찾을 수 없어요.")
            self._save_active_session_locked()
            self._apply_loaded_session_locked(target)
            self._remember_active_locked()
        self.broadcast_state()
        return self._room_snapshot()

    def rename_session(self, sid: str, title: str) -> dict[str, Any]:
        with self._lock:
            if self._unsaved and str(sid).strip().lower() == self._active_session_id:
                self._save_active_session_locked()
            summary = self._sessions.rename_session(sid, title)
            self._sessions_cache = None
            if summary["id"] == self._active_session_id:
                self._session_title = summary["title"]
        self.broadcast_state()
        return summary

    def delete_session(self, sid: str) -> dict[str, Any]:
        norm = str(sid or "").strip().lower()
        with self._lock:
            deleting_active = norm == self._active_session_id
            placeholder = None
            if deleting_active:
                self._ensure_not_busy_locked()
                if self._unsaved:
                    self._save_active_session_locked()  # 휴지 폴더로 가는 사본에도 마지막 답까지 담겨요. 못 쓰면 지우지 않아요.
                # 다음 방을 실제로 열 수 있을 때만 지금 방을 옮겨요.
                loaded = None
                for other in self._sessions.list_sessions():
                    if other["id"] != norm:
                        loaded = self._sessions.load_session(other["id"])
                        if loaded is not None:
                            break
                if loaded is None:
                    placeholder = loaded = self._sessions.create_session(title="기본 대화방", game_title=self._target_title if self._running or self._pilot_active_locked() else "")
            try:
                deleted = self._sessions.delete_session(norm)
            except OSError:
                if placeholder is not None:
                    with contextlib.suppress(OSError):
                        self._sessions.discard_empty_placeholder(placeholder)
                raise
            finally:
                self._sessions_cache = None
            if deleting_active:
                self._apply_loaded_session_locked(loaded)
                self._remember_active_locked()
        self.broadcast_state()
        snapshot = self._room_snapshot()
        return {"deleted": deleted, "active_session_id": snapshot["state"]["active_session_id"], **snapshot}

    def delete_message(self, msg_id: Any, *, expected_sid: str | None = None) -> bool:
        """개별 메시지를 삭제하고 요약 카운터·지연 동작을 정리합니다."""
        if msg_id is None or isinstance(msg_id, bool):
            return False
        target_str = str(msg_id).strip()
        if not target_str:
            return False
        removed_id: Any = None
        cancelled_deferred: dict[str, Any] | None = None
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            found_idx = -1
            for i, m in enumerate(self._messages):
                mid = m.get("id")
                if mid is not None and not isinstance(mid, bool) and (mid == msg_id or str(mid) == target_str):
                    found_idx = i
                    break
            if found_idx < 0:
                return False
            removed = self._messages.pop(found_idx)
            removed_id = removed.get("id")
            summarized, sum_epoch = self._summarized_count, self._memory_summarize_epoch
            if removed.get("role") in ("user", "assistant"):
                ua_before = sum(1 for m in self._messages[:found_idx] if m.get("role") in ("user", "assistant"))
                if ua_before < self._summarized_count:
                    self._summarized_count = max(0, self._summarized_count - 1)
                ua_left = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
                self._summarized_count = min(self._summarized_count, ua_left)
                self._memory_summarize_epoch += 1

            def undo() -> None:
                self._messages.insert(found_idx, removed)
                self._summarized_count, self._memory_summarize_epoch = summarized, sum_epoch

            self._save_or_undo_locked(undo, "지우지 않았어요")
            room = self._active_session_id
            deferred = self._pilot_deferred_action
            if deferred is not None:
                rem_tid = str(removed.get("pilot_turn_id") or "")
                def_tid = str(deferred.get("turn_id") or "")
                if (rem_tid and rem_tid == def_tid) or (not def_tid) or found_idx >= len(self._messages):
                    cancelled_deferred = deferred
                    self._pilot_deferred_action = None
                    self._pilot_epoch += 1
                    self._pilot_pipeline_active = False
        if cancelled_deferred is not None:
            self._wake_pilot()
            self._write_pilot_log(cancelled_deferred.get("action") or {}, "cancelled", error="message_deleted")
        self._broadcast("message_deleted", {"id": removed_id}, origin=room)
        self.broadcast_state()
        return True

    def _no_key_words(self, cfg: dict[str, Any]) -> str:
        """보낼 키가 없을 때 알릴 말. 쓰던 키가 없어져 멈춘 때면 무엇이 왜 없고 어디서 다시 고르는지예요."""
        stop = self._store.key_stop(cfg["provider"])
        if stop:
            return f"{stop['text']} {vault_text.WHERE_CHAT}"
        if cfg["provider"] == "vertex_sa":
            return "설정에서 Vertex 서비스 계정 JSON을 먼저 저장해 주세요."
        return "설정에서 API 키를 먼저 저장해 주세요."

    def _last_answer_start_locked(self) -> int:
        """마지막 답 한 번이 시작한 자리. 그 앞의 다른 화면 반응까지 함께 지우지 않게 해요."""
        cut = len(self._messages)
        after: dict[str, Any] | None = None
        while cut > 0 and self._messages[cut - 1].get("role") == "assistant":
            msg = self._messages[cut - 1]
            if after is not None:
                if any(msg.get(k) != after.get(k) for k in ("turn", "trigger", "pilot_turn_id")):
                    break
                if msg.get("turn") is None and not _said_together(msg, after):  # 전 판에서 받은 답에는 번호가 없어요.
                    break
            after = msg
            cut -= 1
        return cut

    def regenerate_last_turn(
        self, way: str = "", *, expected_sid: str | None = None, expected_id: str | None = None,
    ) -> dict[str, Any]:
        """마지막 연속 assistant 턴을 삭제하고 안전하게(is_pilot=False) 재실행합니다. way 가 비면 그 말에 골랐던 속도를 이어 써요."""
        cfg = self._store.get_config()
        if not self._store.has_credentials(cfg["provider"]):
            msg = self._no_key_words(cfg)
            return {"ok": False, "status": 400, "error": msg}
        with self._lock:
            if self._limit_reached_locked(cfg):
                return {"ok": False, "status": 400, "error": self._limit_words()}
        removed_msgs: list[dict[str, Any]] = []
        removed_ids: list[Any] = []
        cancelled_deferred: dict[str, Any] | None = None
        cancelled_pending: dict[str, Any] | None = None
        prev_summarized = 0
        prev_sum_epoch = 0
        prev_epoch = 0
        new_epoch = 0
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            if self._shutdown_event.is_set() or self._busy or not self._job_queue.empty():
                return {"ok": False, "status": 409, "error": "이전 응답을 생성 중이에요."}
            if expected_id is not None and (not self._messages or str(self._messages[-1].get("id")) != str(expected_id)):
                raise RuntimeError("마지막 글이 바뀌어서 다시 받지 않았어요.")
            cut = self._last_answer_start_locked()
            has_trailing_ai = cut < len(self._messages)
            remaining = self._messages[:cut]
            last_user: dict[str, Any] | None = None
            screen_answer = has_trailing_ai and (
                bool(self._messages[-1].get("screen")) or self._messages[-1].get("trigger") in ("auto", "manual")
            )
            if remaining and remaining[-1].get("role") == "user" and not screen_answer:
                last_user = remaining[-1]
            if not has_trailing_ai and last_user is None:
                return {"ok": False, "status": 400, "error": "다시 생성할 마지막 AI 응답이 없어요."}
            # 이미 보냈던 그림만 다시 써요. 그 뒤에 찍힌 미리보기는 감시가 켜져 있을 때만 대신 쓸 수 있어요.
            last_img = self._latest_send_jpeg
            resent = last_img is not None
            if last_img is None and not self._screen_off_reason_locked():
                last_img = self._latest_preview
            if last_user is None and last_img is None:
                return {"ok": False, "status": 400, "error": "다시 생성할 이전 메시지나 화면 캡처가 없어요."}
            removed_msgs = self._messages[cut:]
            removed_ids = [m.get("id") for m in removed_msgs]
            prev_summarized = self._summarized_count
            prev_sum_epoch = self._memory_summarize_epoch
            self._messages = remaining
            ua_left = sum(1 for m in remaining if m.get("role") in ("user", "assistant"))
            self._summarized_count = min(self._summarized_count, ua_left)
            if removed_msgs:
                self._memory_summarize_epoch += 1
            prev_epoch = self._pilot_epoch
            cancelled_deferred = self._pilot_deferred_action
            cancelled_pending = self._pilot_pending_action
            if cancelled_deferred is not None or cancelled_pending is not None or self._pilot_pipeline_active:
                self._pilot_epoch += 1
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_pipeline_active = False
            new_epoch = self._pilot_epoch
            self._busy = True
            self._pending = False
            self._refresh_status_locked(cfg)
            if last_user is not None:
                raw_u = str(last_user.get("text") or "").strip()
                llm_u = render_stickers_for_llm(raw_u, _sticker_name_map(cfg)) if raw_u else ""
                prompt_text = llm_u or "React to the current game screen."
                img_to_send = last_img if bool(last_user.get("has_image", False)) else None
                if way not in speed.WAYS:
                    way = self._last_way[2] if self._last_way[:2] == (self._active_session_id, last_user.get("id")) else ""
                job: dict[str, Any] = {
                    "trigger": "regenerate",
                    "way": way,
                    "pilot": False,
                    "user_text": prompt_text,
                    "image_jpeg": img_to_send,
                    "exclude_msg_id": last_user.get("id"),
                    "session_id": self._active_session_id,
                    "session_epoch": self._session_epoch,
                }
            else:
                _, wm_now = self._resolve_watch_mode_locked(cfg, pilot_active=False)
                if wm_now == "video":
                    prompt_text = "React freshly to the current video screen."
                elif wm_now == "general":
                    prompt_text = "React freshly to the current screen."
                else:
                    prompt_text = "React freshly to the current game screen."
                job = {
                    "trigger": "regenerate",
                    "pilot": False,
                    "screen_again": True,
                    "user_text": prompt_text,
                    "image_jpeg": last_img,
                    "session_id": self._active_session_id,
                    "session_epoch": self._session_epoch,
                }
            # 대기열에 넣기 전 창이나 방이 바뀌어도, 옛 그림에는 처음 고른 때의 번호를 붙여요.
            job["watch_epoch"] = self._watch_epoch
            job["cancel_epoch"] = self._gen_cancel_epoch
            job["image_resent"] = resent
            job["restore_msgs"] = removed_msgs
            job["restore_from_id"] = self._next_msg_id
            job["restore_after"] = remaining[-1] if remaining else None
            job["restore_summarized"] = (prev_summarized, self._memory_summarize_epoch)
            self._regen_job = job if removed_msgs else None

        if not self._enqueue_job(job):
            with self._lock:
                self._regen_job = None
                self._messages.extend(removed_msgs)
                self._summarized_count = prev_summarized
                self._memory_summarize_epoch = prev_sum_epoch
                if self._pilot_epoch == new_epoch:
                    self._pilot_epoch = prev_epoch
                    self._pilot_deferred_action = cancelled_deferred
                    self._pilot_pending_action = cancelled_pending
                self._busy = False
                self._refresh_status_locked(cfg)
                self._save_active_session_locked()
            return {"ok": False, "status": 409, "error": "요청 대기열이 가득 찼어요."}

        if cancelled_pending is not None:
            self._write_pilot_log(cancelled_pending, "cancelled", error="regenerated")
        if cancelled_deferred is not None:
            self._wake_pilot()
            self._write_pilot_log(cancelled_deferred.get("action") or {}, "cancelled", error="regenerated")
        for rid in removed_ids:
            self._broadcast("message_deleted", {"id": rid}, origin=job.get("session_id"))
        self.broadcast_state()
        return {"ok": True, "removed_ids": removed_ids}

    def _messages_with_old_answer_locked(self) -> list[dict[str, Any]]:
        """다시 말하기 중이면 아직 버리지 않은 옛 답을 제자리에 끼운 목록입니다."""
        job = self._regen_job
        old = (job or {}).get("restore_msgs") or []
        if not old:
            return list(self._messages)
        after = job.get("restore_after")
        at = next((i for i, m in enumerate(self._messages, 1) if m is after), -1)
        if at < 0:  # 바로 앞 글이 그사이 지워졌어요.
            at = sum(1 for m in self._messages if int(m.get("id") or 0) < int(old[0].get("id") or 0))
        return [*self._messages[:at], *old, *self._messages[at:]]

    def _drop_partial_answer_locked(self, job: dict[str, Any]) -> None:
        """다시 말하기로 오다 만 새 답을 뺍니다."""
        if job.get("restore_msgs"):
            self._messages = [
                m
                for m in self._messages
                if not (m.get("trigger") == "regenerate" and int(m.get("id") or 0) >= job["restore_from_id"])
            ]

    def _finish_regenerated(self, job: dict[str, Any]) -> bool:
        """새 답이 끝까지 왔으면 옛 답을 놓아주고, 실패·취소면 되돌립니다. 되돌렸으면 True 입니다."""
        with self._lock:
            if not job.get("restore_msgs") or self._regen_job is not job:
                return False
            restore = not job.get("regen_done")
            if restore:
                self._drop_partial_answer_locked(job)
                self._messages = self._messages_with_old_answer_locked()
                count, epoch = job["restore_summarized"]
                if epoch == self._memory_summarize_epoch:
                    self._summarized_count = count
            self._regen_job = None
            self._trim_messages_locked()
            self._save_or_tell_locked("대화를 저장하지 못했어요." if restore else _ANSWER_NOT_SAVED)
        if restore:
            self._broadcast("messages_reload", {}, origin=job.get("session_id"))
        return restore

    def cancel_current_generation(self, *, expected_sid: str | None = None) -> dict[str, Any]:
        """진행 중이거나 대기 중인 AI 응답 생성을 안전하게 취소합니다."""
        cfg = self._store.get_config()
        had_work = False
        cleared_deferred: dict[str, Any] | None = None
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            room = self._active_session_id
            had_queue = False
            dropped_jobs: list[dict[str, Any]] = []
            while True:
                try:
                    queued = self._job_queue.get_nowait()
                    if queued is None:
                        try:
                            self._job_queue.put_nowait(None)
                        except queue.Full:
                            pass
                        break
                    had_queue = True
                    dropped_jobs.append(queued)
                except queue.Empty:
                    break
            had_work = bool(self._busy or self._in_job or had_queue or self._pilot_pipeline_active)
            if had_work:
                self._gen_cancel_epoch += 1
                self._pending = False
                if self._pilot_pipeline_active:
                    self._pilot_pipeline_active = False
                    self._pilot_epoch += 1
                    cleared_deferred = self._pilot_deferred_action
                    self._pilot_deferred_action = None
                if not self._in_job:
                    self._busy = False
                self._refresh_status_locked(cfg)
        if cleared_deferred is not None:
            self._write_pilot_log(cleared_deferred.get("action") or {}, "cancelled", error="user_cancelled")
            self._wake_pilot()
        for dropped in dropped_jobs:
            self._finish_regenerated(dropped)
        if had_work:
            self._job_idle_event.wait(0.25)
            self._broadcast("message_draft_clear", {}, origin=room)
            self.emit_notice("응답 생성을 취소했어요.", "info")
            self.broadcast_state()
        return {"ok": True, "cancelled": had_work, "state": self.get_state()}

    def update_session_author_note(self, sid: str | None, note: str) -> dict[str, Any]:
        """세션별 작가 노트를 저장합니다(비면 전역 author_note 사용)."""
        clean = str(note or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:3000]
        with self._lock:
            target_sid = str(sid or "").strip().lower() or self._active_session_id
            if not target_sid:
                raise FileNotFoundError("활성 대화방을 찾을 수 없어요.")
            upd_fn = getattr(self._sessions, "update_session_author_note", None)
            if callable(upd_fn):
                res = upd_fn(target_sid, clean)
                if res is None:
                    raise FileNotFoundError("해당 대화방을 찾을 수 없어요.")
            else:
                sess = self._sessions.load_session(target_sid)
                if sess is None:
                    raise FileNotFoundError("해당 대화방을 찾을 수 없어요.")
                sess["author_note"] = clean
                self._sessions.save_session(sess)
            self._sessions_cache = None
            if target_sid == self._active_session_id:
                self._session_author_note = clean
        self.broadcast_state()
        return {"ok": True, "id": target_sid, "author_note": clean}

    def edit_message(
        self, msg_id: Any, text: str, tts: Any = None, *,
        expected_sid: str | None = None, expected_text: str | None = None,
    ) -> dict[str, Any] | None:
        """개별 메시지를 인라인 편집하고 세션 저장 및 SSE message_updated를 방출합니다."""
        if msg_id is None or isinstance(msg_id, bool):
            return None
        target_str = str(msg_id).strip()
        if not target_str:
            return None
        clean_text = str(text if text is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip()
        if not clean_text or len(clean_text) > MAX_MESSAGE_CHARS:
            raise ValueError("메시지 내용은 1자 이상 12000자까지 입력할 수 있어요.")
        cfg = self._store.get_config()
        tts_lang = str(cfg.get("tts_lang") or "same").strip().lower()
        output_lang = str(cfg.get("output_lang") or "ko").strip().lower()
        if tts is not None:
            new_tts = str(tts).replace("\r\n", "\n").replace("\r", "\n").strip()[:MAX_MESSAGE_CHARS]
        elif tts_lang in ("", "same") or tts_lang == output_lang:
            new_tts = clean_text
        else:
            new_tts = ""
        actual_id: Any = None
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            target_msg: dict[str, Any] | None = None
            for m in self._messages:
                mid = m.get("id")
                if mid is not None and not isinstance(mid, bool) and (mid == msg_id or str(mid) == target_str):
                    target_msg = m
                    actual_id = mid
                    break
            if target_msg is None:
                return None
            if expected_text is not None and expected_text != target_msg.get("text", ""):
                raise RuntimeError("편집하는 동안 원문이 바뀌었어요. 최신 글을 확인해 주세요.")
            old_msg = dict(target_msg)
            target_msg.update(text=clean_text, tts=new_tts, edited=True)

            def undo() -> None:
                target_msg.clear()
                target_msg.update(old_msg)

            self._save_or_undo_locked(undo, "고치지 않았어요")
            room = self._active_session_id
        self._broadcast("message_updated", {"id": actual_id, "text": clean_text, "tts": new_tts, "edited": True}, origin=room)
        self.broadcast_state()
        return {"ok": True, "id": actual_id, "text": clean_text, "tts": new_tts, "edited": True}

    def duplicate_session(self, sid: str | None = None, switch: bool = True) -> dict[str, Any] | None:
        """대화방을 복제하고 switch=True면 활성 방으로 전환하며 지연 동작을 정리합니다."""
        cancelled_deferred: dict[str, Any] | None = None
        new_sid = ""
        summary: dict[str, Any] = {}
        with self._lock:
            if switch:
                self._ensure_not_busy_locked()
            target_sid = str(sid or "").strip().lower() or self._active_session_id
            if not target_sid:
                return None
            if target_sid == self._active_session_id or self._unsaved:
                self._save_active_session_locked()
            dup_fn = getattr(self._sessions, "duplicate_session", None)
            if callable(dup_fn):
                dup_res = dup_fn(target_sid, title_suffix=" (복사)")
            else:
                orig = self._sessions.load_session(target_sid)
                if orig is None:
                    dup_res = None
                else:
                    new_title = (str(orig.get("title") or "대화방")[:40] + " (복사)").strip()
                    created = self._sessions.create_session(title=new_title, game_title=str(orig.get("game_title") or ""))
                    created["messages"] = json.loads(json.dumps(orig.get("messages") or [], ensure_ascii=False))
                    created["memory_summary"] = str(orig.get("memory_summary") or "")
                    created["summarized_count"] = int(orig.get("summarized_count") or 0)
                    created["source_mode"] = str(orig.get("source_mode") or "")
                    created["source_process"] = str(orig.get("source_process") or "")
                    created["author_note"] = str(orig.get("author_note") or "")
                    self._sessions.save_session(created)
                    dup_res = created
            if dup_res is None:
                return None
            self._sessions_cache = None
            new_sid = str(dup_res.get("id") or "")
            if not new_sid:
                return None
            if "messages" in dup_res:
                loaded = dup_res
                summary = {k: v for k, v in dup_res.items() if k != "messages"}
                summary.setdefault("message_count", len(dup_res.get("messages") or []))
            else:
                summary = dict(dup_res)
                loaded = self._sessions.load_session(new_sid) if switch else None
            if switch and loaded is not None:
                cancelled_deferred = self._pilot_deferred_action
                self._apply_loaded_session_locked(loaded)
                self._remember_active_locked()
                self._pilot_deferred_action = None
                self._pilot_pending_action = None
                self._pilot_pipeline_active = False
        if cancelled_deferred is not None:
            self._wake_pilot()
            self._write_pilot_log(cancelled_deferred.get("action") or {}, "cancelled", error="session_duplicated")
        if switch and new_sid:
            self._broadcast("messages_cleared", {"session_id": new_sid})
        self.broadcast_state()
        return {"id": new_sid, "session": summary}

    def export_session(self, sid: str | None = None, fmt: str = "md") -> tuple[str, bytes, str] | None:
        """대화방을 md/txt/json 형식으로 내보냅니다(키·이메일·로컬 경로 제외)."""
        norm_fmt = str(fmt or "md").strip().lower()
        if norm_fmt not in ("md", "txt", "json"):
            raise ValueError("지원하지 않는 내보내기 형식입니다. (md, txt, json)")
        with self._lock:
            target_sid = str(sid or "").strip().lower() or self._active_session_id
            if not target_sid:
                return None
            if target_sid == self._active_session_id:
                snap: dict[str, Any] = {
                    "id": self._active_session_id,
                    "title": self._session_title,
                    "game_title": self._session_game_title,
                    "source_mode": self._session_source_mode,
                    "author_note": self._session_author_note,
                    "memory_summary": self._memory_summary,
                    "messages": [dict(m) for m in self._messages_with_old_answer_locked()],
                }
            else:
                loaded = self._sessions.load_session(target_sid)
                if loaded is None:
                    return None
                snap = loaded
            snap["messages"] = [*self._sessions.load_archived(target_sid), *snap["messages"]]
        secrets = list(self._store.get_all_secrets())

        def _clean(val: Any) -> str:
            s = default_llm.redact(str(val or ""), secrets)
            return _WIN_PATH_RE.sub("[PATH]", _EMAIL_RE.sub("[EMAIL]", s))

        title = _clean(snap.get("title") or "대화방").strip() or "대화방"
        game_title = _clean(snap.get("game_title") or "").strip()
        source_mode = _clean(snap.get("source_mode") or "").strip()
        author_note = _clean(snap.get("author_note") or "").strip()
        memory_summary = _clean(snap.get("memory_summary") or "").strip()
        raw_msgs = [m for m in (snap.get("messages") or []) if isinstance(m, dict)]
        safe_title_part = re.sub(r'[\\/:*?"<>|\r\n\t\x00-\x1f]+', "_", title).strip(" .")[:48]
        filename = f"{brand.SLUG}-chat-{safe_title_part}.{norm_fmt}" if safe_title_part else f"{brand.SLUG}-chat.{norm_fmt}"

        if norm_fmt == "json":
            export_msgs: list[dict[str, Any]] = []
            for m in raw_msgs:
                entry: dict[str, Any] = {
                    "id": m.get("id"),
                    "role": str(m.get("role") or ""),
                    "speaker": _clean(m.get("speaker") or ""),
                    "text": _clean(m.get("text") or ""),
                    "ts": str(m.get("ts") or ""),
                    "ts_iso": str(m.get("ts_iso") or ""),
                }
                if bool(m.get("edited", False)):
                    entry["edited"] = True
                export_msgs.append(entry)
            doc = {
                "title": title,
                "game_title": game_title,
                "source_mode": source_mode,
                "author_note": author_note,
                "memory_summary": memory_summary,
                "exported_at": datetime.now().isoformat(timespec="seconds"),
                "messages": export_msgs,
            }
            return (
                filename,
                (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
                "application/json; charset=utf-8",
            )
        if norm_fmt == "txt":
            lines: list[str] = [f"[{title}]"]
            if game_title:
                lines.append(f"대상: {game_title}")
            lines.append("")
            for m in raw_msgs:
                ts_s = str(m.get("ts") or "")
                spk_s = _clean(m.get("speaker") or m.get("role") or "")
                txt_s = _clean(m.get("text") or "")
                ed_s = " (수정됨)" if bool(m.get("edited", False)) else ""
                lines.append(f"[{ts_s}] {spk_s}{ed_s}: {txt_s}")
            return (
                filename,
                ("\n".join(lines).rstrip() + "\n").encode("utf-8"),
                "text/plain; charset=utf-8",
            )
        md_lines: list[str] = [f"# {title}", ""]
        if game_title:
            md_lines.append(f"- 대상: {game_title}")
        if source_mode:
            md_lines.append(f"- 모드: {source_mode}")
        if game_title or source_mode:
            md_lines.append("")
        if author_note:
            md_lines.extend(["## 작가 노트", "", author_note, ""])
        if memory_summary:
            md_lines.extend(["## 장기 기억", "", memory_summary, ""])
        md_lines.extend(["## 대화", ""])
        for m in raw_msgs:
            ts_s = str(m.get("ts") or "")
            spk_s = _clean(m.get("speaker") or m.get("role") or "")
            txt_s = _clean(m.get("text") or "")
            ed_s = " (수정됨)" if bool(m.get("edited", False)) else ""
            md_lines.extend([f"### {spk_s} ({ts_s}){ed_s}", "", txt_s, ""])
        return (
            filename,
            ("\n".join(md_lines).rstrip() + "\n").encode("utf-8"),
            "text/markdown; charset=utf-8",
        )

    def update_memory(self, summary: str, *, expected_sid: str | None = None) -> str:
        cleaned = str(summary if summary is not None else "").replace("\r\n", "\n").strip()[:MAX_MEMORY_CHARS]
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            before = self._memory_summary, self._memory_summarize_epoch
            if cleaned != self._memory_summary:
                self._memory_summarize_epoch += 1  # 기다리던 요약이 늦게 와도 방금 고친 글을 덮지 않아요.
            self._memory_summary = cleaned

            def undo() -> None:
                self._memory_summary, self._memory_summarize_epoch = before

            self._save_or_undo_locked(undo, "기억을 바꾸지 않았어요")
        self.broadcast_state()
        return cleaned

    def trigger_summarize(self, manual: bool = True, *, expected_sid: str | None = None) -> dict[str, Any]:
        if expected_sid is not None:
            with self._lock:
                self._check_chat_room_locked(expected_sid)
        cfg = self._store.get_config()
        if not self._store.has_credentials(cfg["provider"]):
            msg = self._no_key_words(cfg)
            if manual:
                self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            if self._limit_reached_locked(cfg):
                if manual:
                    self.emit_notice(self._limit_words(), "warn")
                return {"ok": True, "accepted": False, "reason": self._limit_words(), "state": self.get_state()}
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
                start_sum_epoch = self._memory_summarize_epoch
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
                    if not m.get("outside")
                ]
                if not lines:
                    self._summarized_count = end_idx
                    if manual:
                        self.emit_notice("방송 채팅에 한 답만 있어서 기억할 대화가 없어요.", "info")
                    return
                if self._sent_count >= int(cfg.get("max_calls", 60)):
                    if manual:
                        self.emit_notice(self._limit_words(), "warn")
                    return
                existing_mem = self._memory_summary

            if existing_mem:
                user_text = (
                    f"Existing summary:\n{existing_mem}\n\n"
                    "New conversation turns to merge:\n" + "\n".join(lines)
                )
            else:
                user_text = "Conversation turns to summarize:\n" + "\n".join(lines)

            def _memory_gone() -> bool:
                return (
                    self._shutdown_event.is_set() or self._active_session_id != target_sid
                    or self._session_epoch != target_epoch or self._memory_summarize_epoch != start_sum_epoch
                )

            self._store.wait_for_key()
            if _memory_gone():
                return
            cfg, api_key, vertex_sa, vertex_proxy_key = self._store.connection()  # 기다리는 사이에 연결을 바꿨으면 바꾼 연결로 보내요.
            provider = cfg["provider"]
            secrets = self._store.get_all_secrets()
            if api_key and api_key not in secrets:
                secrets.append(api_key)

            sub_cfg = dict(cfg)
            if not str(sub_cfg.get("reasoning_effort") or "").strip():
                sub_cfg["reasoning_effort"] = "low"
            call_kwargs: dict[str, Any] = {
                "cfg": sub_cfg,
                "api_key": api_key,
                "system_prompt": _MEMORY_SYSTEM_PROMPT,
                "history": [],
                "user_text": user_text,
                "image_jpeg": None,
                "max_tokens": 2048,
                "timeout": 60,
                "json_mode": False,
                "max_retries": 1,
            }
            if provider == "vertex_sa":
                call_kwargs["vertex_sa"] = vertex_sa
                call_kwargs["vertex_proxy_key"] = vertex_proxy_key

            reserved: int | None = None
            limit_hit = False

            def _before_summary() -> bool:
                nonlocal reserved, limit_hit
                with self._lock:
                    if _memory_gone():
                        return False
                    if reserved is None:
                        if self._sent_count >= int(self._store.get_config()["max_calls"]):
                            limit_hit = True
                            return False
                        # 보관함·반값 대기 중 취소됐다면 횟수에 넣지 않아요. 이미 보낸 일은 한 번만 세요.
                        self._sent_count += 1
                        reserved = self._count_epoch
                    return True

            def _refused_summary() -> None:
                nonlocal reserved
                with self._lock:
                    # 인증 거절이 확인된 요청만 돌려줘요. 사용자가 초기화한 뒤의 새 횟수는 건드리지 않아요.
                    if reserved is not None and reserved == self._count_epoch:
                        self._sent_count = max(0, self._sent_count - 1)
                    reserved = None

            if _memory_gone():
                return
            call_kwargs["_before_send"] = _before_summary
            call_kwargs["_on_refused"] = _refused_summary
            uncount = self._add_usage_log(call_kwargs, "memory")
            try:
                raw = self._call_at_speed("memory", str(cfg.get("speed_memory") or ""), call_kwargs, _memory_gone)
            except Exception:
                uncount()
                if _memory_gone():
                    return
                raise
            if reserved is None:
                uncount()
                if manual and limit_hit and not _memory_gone():
                    self.emit_notice(self._limit_words(), "warn")
                return
            if _memory_gone():
                uncount()
                return
            summary = default_llm.redact(str(raw or "").replace("\r\n", "\n").strip(), secrets)[:MAX_MEMORY_CHARS]
            if not summary:
                uncount()
                if manual:
                    self.emit_notice("장기 기억 요약 결과가 비어 있어요.", "warn")
                else:
                    with self._lock:
                        self._auto_summarize_after = time.monotonic() + _AUTO_SUMMARIZE_RETRY_SEC
                return

            applied = False
            with self._lock:
                if (
                    self._active_session_id == target_sid
                    and self._session_epoch == target_epoch
                    and self._memory_summarize_epoch == start_sum_epoch
                ):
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
                with self._lock:
                    self._auto_summarize_after = time.monotonic() + _AUTO_SUMMARIZE_RETRY_SEC
                self.emit_notice(
                    f"자동 기억 요약에 실패해 {int(_AUTO_SUMMARIZE_RETRY_SEC // 60)}분 동안 쉬었다가 다시 시도할게요: {err_text}",
                    "warn",
                )
        finally:
            with self._lock:
                self._memory_summarizing = False
            self.broadcast_state()

    def save_log(self, logs_dir: Path, *, expected_sid: str | None = None) -> dict[str, Any]:
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            msgs = [*self._sessions.load_archived(self._active_session_id), *(dict(m) for m in self._messages_with_old_answer_locked())]
            title = self._target_title or "미지정"
            card_name = str(self._card.get("name")) if self._card else "기본 동행"
        logs_dir.mkdir(parents=True, exist_ok=True)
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
            f"# {brand.SHORT} 대화 기록 ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})",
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
        atomic_write_text(target, "\n".join(lines).rstrip() + "\n")
        return {"ok": True, "filename": fname, "rel_path": f"logs/{fname}", "count": len(msgs)}

    def _enqueue_job(self, job: dict[str, Any]) -> bool:
        with self._lock:
            if job.setdefault("cancel_epoch", self._gen_cancel_epoch) != self._gen_cancel_epoch or self._shutdown_event.is_set():
                return False
            job.setdefault("watch_epoch", self._watch_epoch)
            job.setdefault("asked_at", time.monotonic())
            if not self._in_job and self._job_queue.empty():
                self._job_screen = bool(job.get("image_jpeg"))
            try:
                self._job_queue.put_nowait(job)
                return True
            except queue.Full:
                return False

    def capture_now(self) -> dict[str, Any]:
        cfg = self._store.get_config()
        with self._lock:
            start_room = (self._active_session_id, self._session_epoch, self._gen_cancel_epoch)
            if self._busy:
                busy_now = True
            else:
                busy_now = False
            hwnd = self._target_hwnd
            watch_epoch = self._watch_epoch
        if busy_now:
            self.emit_notice("이전 응답을 생성 중이에요.", "info")
            return {"ok": True, "accepted": False, "reason": "이전 응답을 생성 중이에요.", "state": self.get_state()}
        if not hwnd:
            self.emit_notice("볼 게임 창을 먼저 선택해 주세요.", "warn")
            return {"ok": True, "accepted": False, "reason": "볼 게임 창을 먼저 선택해 주세요.", "state": self.get_state()}
        with self._lock:
            refused = self._screen_off_reason_locked() or (self._limit_words() if self._limit_reached_locked(cfg) else "")
        if refused:
            self.emit_notice(refused, "warn")
            return {"ok": True, "accepted": False, "reason": refused, "state": self.get_state()}
        if not self._store.has_credentials(cfg["provider"]):
            msg = self._no_key_words(cfg)
            self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "state": self.get_state()}

        img = self._selected_frame(hwnd, cfg["max_width"])
        if img is None:
            if self._watch_epoch != watch_epoch:
                return {"ok": True, "accepted": False, "reason": "대상 창이 바뀌었어요.", "state": self.get_state()}
            failed = default_capture.window_failed_text()
            reason = f"{failed}." if failed else "화면 캡처에 실패했어요. 창이 최소화되어 있지 않은지 확인해 주세요."
            self.emit_notice(reason, "warn")
            return {
                "ok": True,
                "accepted": False,
                "reason": reason,
                "state": self.get_state(),
            }
        sig = self._capture.frame_signature(img)
        jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
        prev_last_sent_sig: Any = None
        with self._lock:
            if start_room != (self._active_session_id, self._session_epoch, self._gen_cancel_epoch):
                return {"ok": True, "accepted": False, "reason": "대화가 바뀌어 찍은 화면을 보내지 않았어요.", "state": self.get_state()}
            if self._busy:
                return {"ok": True, "accepted": False, "reason": "이전 응답을 생성 중이에요.", "state": self.get_state()}
            if self._target_hwnd != hwnd or self._watch_epoch != watch_epoch:
                return {"ok": True, "accepted": False, "reason": "대상 창이 변경되어 요청을 취소했어요.", "state": self.get_state()}
            refused = self._screen_off_reason_locked()
            if refused:
                return {"ok": True, "accepted": False, "reason": refused, "state": self.get_state()}
            if self._preview_allowed and cfg.get("preview_enabled", True):
                self._latest_preview = jpeg
            prev_last_sent_sig = self._last_sent_sig
            self._last_sent_sig = sig
            self._pending = False
            self._busy = True
            self._refresh_status_locked(cfg)
            _, wm_now = self._resolve_watch_mode_locked(cfg, pilot_active=False)
            if wm_now == "video":
                manual_prompt = "The user pressed the instant reaction hotkey. React right now to the current video screen!"
            elif wm_now == "general":
                manual_prompt = "The user pressed the instant reaction hotkey. React right now to the current screen!"
            else:
                manual_prompt = "The player pressed the instant reaction hotkey. React right now to the current game screen!"
            job = {
                "trigger": "manual",
                "cancel_epoch": start_room[2],
                "watch_epoch": watch_epoch,
                "user_text": manual_prompt,
                "image_jpeg": jpeg,
                "cfg": cfg,
                "session_id": self._active_session_id,
                "session_epoch": self._session_epoch,
            }
        if not self._enqueue_job(job):
            with self._lock:
                if self._last_sent_sig is sig:
                    self._last_sent_sig = prev_last_sent_sig
                self._busy = False
                self._refresh_status_locked(cfg)
            return {"ok": True, "accepted": False, "reason": "요청 대기열이 가득 찼어요.", "state": self.get_state()}
        self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "state": self.get_state()}

    def send_user_message(
        self, text: str, attach_screen: bool = True, way: str = "", *, voice_from: tuple[str, int] | None = None,
        expected_sid: str | None = None, send_id: str = "", expected_hwnd: int | None = None,
    ) -> dict[str, Any]:
        # 첫 화면을 읽는 동안 같은 전송 번호로 다른 창을 다시 찍지 않아요.
        if not send_id and expected_hwnd is None:
            return self._send_chat(text, attach_screen, way, voice_from, expected_sid, send_id)
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            room = self._active_session_id
            receipt = (room, send_id)
            if receipt in self._saved_sends:
                return {"ok": True, "accepted": False, "already_saved": True}
            if send_id and receipt in self._reading_chat_screens:
                return {"ok": False, "accepted": False, "pending": True, "error": "앞서 보낸 글을 확인하고 있어요."}
            # 다른 탭에서 창을 바꾼 사실을 아직 못 받은 화면도 있어요.
            target = int(self._target_hwnd or self._pilot_hwnd or 0)
            changed = attach_screen and expected_hwnd is not None and expected_hwnd != target
            if attach_screen and not changed:
                if send_id:
                    self._reading_chat_screens.add(receipt)
                origin = (self._watch_epoch, self._pilot_epoch)
        if changed:
            result = self._send_chat(text, False, way, voice_from, room, send_id)
            if result.get("message"):
                self.emit_notice("보는 창이 바뀌어서 화면 없이 글만 보냈어요.", "info")
            return result
        if not attach_screen:
            return self._send_chat(text, False, way, voice_from, room, send_id)
        try:
            return self._send_chat(text, attach_screen, way, voice_from, room, send_id, origin)
        finally:
            if send_id:
                with self._lock:
                    self._reading_chat_screens.discard(receipt)

    def _send_chat(
        self, text: str, attach_screen: bool, way: str, voice_from: tuple[str, int] | None,
        expected_sid: str | None, send_id: str, origin: tuple[int, int] | None = None,
    ) -> dict[str, Any]:
        def voice_changed() -> bool:
            return voice_from is not None and (
                self._shutdown_event.is_set() or voice_from != (self._active_session_id, self._store.ptt_turn)
            )

        dropped = {"ok": False, "accepted": False, "error": "말하는 동안 대화방이나 설정이 바뀌어서 보내지 않았어요."}
        cleaned = str(text or "").strip()
        if not cleaned:
            raise ValueError("보낼 메시지를 입력해 주세요.")
        _checked_length(cleaned)
        cfg = self._store.get_config()
        jpeg: bytes | None = None
        is_override = _has_chat_override_keyword(cleaned)
        asked_screen = attach_screen
        voice_sig = None
        finish_pipeline = False
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            receipt = (self._active_session_id, send_id)
            if send_id and receipt in self._saved_sends:
                return {"ok": True, "accepted": False, "already_saved": True}
            start_room = (self._active_session_id, self._session_epoch, self._gen_cancel_epoch)
            if voice_changed():
                return dropped
            if voice_from is not None and self._pilot_active_locked():
                asked_screen = False
            if origin is not None and origin != (self._watch_epoch, self._pilot_epoch):
                asked_screen = False
            if self._limit_reached_locked(cfg):
                return {"ok": False, "accepted": False, "error": self._limit_words(), "reason": self._limit_words()}
            attach_screen = asked_screen and not self._screen_off_reason_locked()
            hwnd = self._target_hwnd
            pilot_hwnd = int(self._target_hwnd or self._pilot_hwnd or 0)
            watch_epoch = self._watch_epoch
            start_pilot_epoch = self._pilot_epoch
            had_deferred = self._pilot_deferred_action is not None
            has_pending_or_resume = bool(self._pilot_resume_auto_after_pending or self._pilot_pending_action is not None)
            # 단순 응원·맞장구(오버라이드 키워드 없음)는 지연 클릭·자동 진행 턴을 유지한 채 빠르게 채팅 답장만 수행
            if not is_override and not has_pending_or_resume:
                integrate_candidate = False
                if self._pilot_pipeline_active and not had_deferred:
                    if voice_from is None:
                        self._pilot_epoch += 1
                        self._pilot_pipeline_active = False
                    else:
                        finish_pipeline = True
            else:
                integrate_candidate = bool(
                    attach_screen
                    and cfg.get("pilot_enabled", False)
                    and pilot_hwnd > 0
                    and (self._pilot_auto_running or has_pending_or_resume or (had_deferred and is_override))
                )

        integrate_pilot = False
        pilot_send_jpeg: bytes | None = None
        pilot_before_sig: Any = None
        if integrate_candidate:
            try:
                self._pilot.validate_target_window(pilot_hwnd)
                p_img, p_sig, p_prev_jpeg, p_send_jpeg = self._capture_pilot_frame(pilot_hwnd, cfg, epoch=watch_epoch)
                if p_img is not None and p_send_jpeg:
                    integrate_pilot = True
                    pilot_send_jpeg = p_send_jpeg
                    pilot_before_sig = p_sig
                    jpeg = p_prev_jpeg or p_send_jpeg
                    voice_sig = p_sig
            except Exception:
                integrate_pilot = False

        if attach_screen and not integrate_pilot:
            if hwnd:
                # 대리 촬영 중 멈췄다면 같은 창을 다시 켜도 이 글에 쓸 사진은 더 찍지 않아요.
                img = self._selected_frame(hwnd, cfg["max_width"], epoch=watch_epoch)
                if img is not None:
                    sig = self._capture.frame_signature(img)
                    jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
                    voice_sig = sig

        llm_text = render_stickers_for_llm(cleaned, _sticker_name_map(cfg))
        cancelled_deferred: dict[str, Any] | None = None
        cancelled_pending: dict[str, Any] | None = None
        prev_epoch = 0
        new_epoch = 0
        prev_resume = False
        prev_next_ts = 0.0
        with self._lock:
            if start_room != (self._active_session_id, self._session_epoch, self._gen_cancel_epoch):
                return {"ok": False, "accepted": False, "error": "대화가 바뀌어서 입력한 글과 화면을 보내지 않았어요."}
            # 화면을 받는 동안 먼저 저장된 요청도 한 번만 처리해요.
            if send_id and receipt in self._saved_sends:
                return {"ok": True, "accepted": False, "already_saved": True}
            if voice_changed():
                return dropped
            if voice_from is not None and self._pilot_active_locked():
                jpeg = None
                integrate_pilot = asked_screen = False
            if self._watch_epoch != watch_epoch or self._screen_off_reason_locked():
                jpeg = None  # 찍는 사이에 감시를 끄거나 창을 바꿨으면 방금 찍은 것도 보내지 않아요.
                integrate_pilot = False
            speaker = str(cfg.get("persona_name") or "").strip() or "나"
            user_msg = self._append_message_locked(
                role="user",
                speaker=speaker,
                text=cleaned,
                has_image=jpeg is not None,
                trigger="user",
            )
            self._save_or_undo_locked(lambda: self._drop_message_locked(user_msg), "보내지 않았어요")
            if send_id:
                self._saved_sends[receipt] = None
                if len(self._saved_sends) > _MAX_STORED_MESSAGES:
                    self._saved_sends.pop(next(iter(self._saved_sends)))
            # 받아쓰기는 취소되거나 저장에 실패하면 진행 중인 동작과 미리보기를 그대로 둬요.
            if finish_pipeline and self._pilot_epoch == start_pilot_epoch and not self._pilot_active_locked():
                self._pilot_epoch += 1
                self._pilot_pipeline_active = False
            if voice_sig is not None and jpeg is not None:
                if self._preview_allowed and cfg.get("preview_enabled", True):
                    self._latest_preview = jpeg
                self._last_sent_sig = voice_sig
            self._pending = False
            job_sid = self._active_session_id
            job_session_epoch = self._session_epoch
            cur_cfg = self._store.get_config()
            if integrate_pilot and (
                not cur_cfg.get("pilot_enabled", False)
                or self._paused
                # 함께 보기를 켠 채 대리만 껐다 켜도 이전 지시는 이어받지 않아요.
                or self._pilot_epoch != start_pilot_epoch
                or not (
                    self._pilot_auto_running
                    or self._pilot_resume_auto_after_pending
                    or self._pilot_pending_action is not None
                    or (had_deferred and is_override)
                )
            ):
                integrate_pilot = False
            job: dict[str, Any] | None = None
            has_creds = self._store.has_credentials(cur_cfg["provider"])
            if has_creds:
                if integrate_pilot:
                    prev_epoch = self._pilot_epoch
                    prev_resume = self._pilot_resume_auto_after_pending
                    prev_next_ts = self._pilot_next_ts
                    cancelled_deferred = self._pilot_deferred_action
                    cancelled_pending = self._pilot_pending_action
                    self._pilot_epoch += 1
                    new_epoch = self._pilot_epoch
                    self._pilot_pending_action = None
                    self._pilot_deferred_action = None
                    self._pilot_last_error = ""
                    self._clear_pilot_wait_and_settle_locked()
                    if self._pilot_auto_running:
                        self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
                    prompt_text = (
                        f"The player chimes in during pilot mode: {llm_text}\n"
                        "Reply naturally together as active companions (responding to the player's remark, "
                        "with the pilot character leading and co-hosts chiming in) "
                        "and choose the single best next game action matching the screenshot and the player's hint."
                    )
                    if cancelled_deferred is not None:
                        c_act = cancelled_deferred.get("action") or {}
                        c_type = str(c_act.get("type") or "action")
                        c_coord = (
                            f" ({float(c_act['x']):.2f}, {float(c_act['y']):.2f})"
                            if (c_act.get("x") is not None and c_act.get("y") is not None)
                            else ""
                        )
                        c_reason = str(c_act.get("reason") or "").strip()
                        prompt_text += f"\n[Just Cancelled Planned Action: {c_type}{c_coord}" + (f" - {c_reason}]" if c_reason else "]")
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
                        "watch_epoch": watch_epoch,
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
                    _, wm_chat = self._resolve_watch_mode_locked(cur_cfg, pilot_active=False)
                    if wm_chat in ("video", "general"):
                        screen_desc = _SCREEN_NOTES[0][jpeg is None]
                        prompt_text = f"The user says to you: {llm_text}\n{screen_desc}"
                    else:
                        screen_desc = _SCREEN_NOTES[1][jpeg is None]
                        prompt_text = f"The player says to you: {llm_text}\n{screen_desc}"
                    self._busy = True
                    self._refresh_status_locked(cur_cfg)
                    self._last_way = (job_sid, user_msg["id"], way if way in speed.WAYS else "")
                    job = {
                        "trigger": "user",
                        "way": way if way in speed.WAYS else "",  # 이번 답만 고른 속도 (비면 설정대로)
                        "watch_epoch": watch_epoch,
                        "user_text": prompt_text,
                        "image_jpeg": jpeg,
                        "cfg": cur_cfg,
                        "exclude_msg_id": user_msg["id"],
                        "session_id": job_sid,
                        "session_epoch": job_session_epoch,
                    }
            if job is not None:
                job["cancel_epoch"] = start_room[2]
        # 저장된 글과 AI에 보낼 내용에는 전송 번호를 남기지 않아요.
        event = {**user_msg, "_send_id": send_id} if send_id else user_msg
        self._broadcast("message", event, origin=job_sid)
        if asked_screen and hwnd and jpeg is None:
            self._emit_repeating_notice(
                "화면을 찍지 못해 글만 보냈어요. 게임 창이 최소화되어 있지 않은지 확인해 주세요."
                if attach_screen
                else "보기가 꺼져 있거나 일시정지라 화면 없이 글만 보냈어요.",
                "info",
            )

        if job is None:
            msg = self._no_key_words(cfg)
            self.emit_notice(msg, "warn")
            return {"ok": True, "accepted": False, "reason": msg, "message": user_msg}

        ok = self._enqueue_job(job)
        if not ok:
            with self._lock:
                if integrate_pilot and self._pilot_epoch == new_epoch:
                    self._pilot_epoch = prev_epoch
                    self._pilot_deferred_action = cancelled_deferred
                    self._pilot_pending_action = cancelled_pending
                    self._pilot_resume_auto_after_pending = prev_resume
                    self._pilot_next_ts = prev_next_ts
                self._busy = not self._job_queue.empty()
                self._refresh_status_locked(cfg)
            self.emit_notice("요청 대기열이 가득 차 잠시 후 다시 시도해 주세요.", "warn")
            return {"ok": True, "accepted": False, "reason": "대기열 가득 참", "message": user_msg}

        if (way if way in speed.WAYS else str(cfg.get("speed_chat") or "")) != "flex" or speed.why_not(cfg, "flex"):
            self._hurry_answer_ahead()

        if integrate_pilot and (cancelled_deferred is not None or cancelled_pending is not None):
            with self._lock:
                if cancelled_deferred is not None:
                    self._record_pilot_history_locked(
                        cancelled_deferred.get("action") or {}, "cancelled", error="superseded_by_user_chat"
                    )
                if cancelled_pending is not None:
                    self._record_pilot_history_locked(cancelled_pending, "cancelled", error="superseded_by_user_chat")
            self._wake_pilot()
            if cancelled_deferred is not None:
                self._write_pilot_log(cancelled_deferred.get("action") or {}, "cancelled", error="superseded_by_user_chat")
                self.emit_notice("새 채팅 지시로 예정된 동작을 취소하고 다시 판단할게요.", "info")
            if cancelled_pending is not None:
                self._write_pilot_log(cancelled_pending, "cancelled", error="superseded_by_user_chat")
        if integrate_pilot or cancelled_deferred is not None or cancelled_pending is not None:
            self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "message": user_msg}

    # --- AI 대리 플레이 (Pilot Mode) ---
    def _clear_pilot_wait_and_settle_locked(self) -> None:
        self._pilot_last_wait_active = False
        self._pilot_last_wait_sig = None
        self._pilot_wait_prev_sig = None
        self._pilot_wait_settled_since = None
        self._pilot_wait_streak = 0
        self._pilot_wait_recheck_ts = 0.0
        self._pilot_settle_after_action = False
        self._pilot_settle_start_ts = 0.0
        self._pilot_settle_stable_since = None
        self._pilot_settle_prev_sig = None
        self._pilot_settle_saw_motion = False

    def _note_pilot_wait_locked(self, sig: Any, cfg: dict[str, Any]) -> None:
        """「기다림」을 고른 화면을 기억하고, 화면이 그대로일 때 언제 다시 물을지 정합니다(이어질수록 두 배)."""
        same = self._pilot_wait_streak > 0 and not self._pilot_screen_changed(sig, self._pilot_last_wait_sig, cfg)
        self._pilot_wait_streak = self._pilot_wait_streak + 1 if same else 1
        gap = int(cfg.get("pilot_interval_sec", 5)) * 2.0 ** min(self._pilot_wait_streak, 5)
        self._pilot_wait_recheck_ts = time.monotonic() + min(gap, _PILOT_WAIT_RECHECK_MAX_SEC)

    def _pilot_screen_changed(self, sig: Any, old: Any, cfg: dict[str, Any]) -> bool:
        """감시와 같은 민감도로 두 화면이 다른지 봅니다. 견줄 수 없으면 달라진 것으로 칩니다."""
        if sig is None or old is None:
            return True
        try:
            return float(self._capture.scene_change(sig, old)) >= float(cfg.get("threshold", 4.5))
        except Exception:
            return True

    def _clear_pilot_pending_and_deferred_locked(self) -> None:
        self._pilot_pending_action = None
        self._pilot_deferred_action = None
        self._pilot_resume_auto_after_pending = False
        self._pilot_pipeline_active = False
        self._pilot_first_auto_turn = False
        self._pilot_last_lead_done_turn_id = ""
        self._clear_pilot_wait_and_settle_locked()

    def _maybe_resume_auto_from_chat_locked(self, cur_cfg: dict[str, Any]) -> bool:
        """확인 대기 중 사용자 채팅 통합 턴 완료 후 자동 진행 재개 여부를 처리합니다."""
        if not self._pilot_resume_auto_after_pending:
            return False
        self._pilot_resume_auto_after_pending = False
        if (
            self._paused_flag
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
        self._pilot_active_turn_id = ""
        self._pilot_last_lead_done_turn_id = ""
        self._pilot_pipeline_active = False
        self._pilot_first_auto_turn = False
        self._pilot_last_action_exec_ts = 0.0
        self._pilot_last_settle_ms = None
        self._clear_pilot_wait_and_settle_locked()

    def _client_wait_flags_locked(self, now: float) -> tuple[bool, bool, bool]:
        """(tts_active, tts_playing_eff, typing_active)를 TTL 기준으로 반환합니다."""
        tts_fresh = self._pilot_client_tts_ts > 0.0 and (now - self._pilot_client_tts_ts) <= _PILOT_CLIENT_TTS_TTL
        tts_playing_eff = bool(tts_fresh and self._pilot_client_tts_playing)
        tts_active = bool(tts_fresh and (self._pilot_client_tts_playing or self._pilot_client_tts_pending > 0))
        typing_fresh = self._pilot_client_typing_ts > 0.0 and (now - self._pilot_client_typing_ts) <= _PILOT_CLIENT_TYPING_TTL
        typing_active = bool(typing_fresh and self._pilot_client_typing)
        return tts_active, tts_playing_eff, typing_active

    def _deferred_wait_tts_locked(self, deferred: dict[str, Any], now: float, tts_active: bool) -> bool:
        if not bool(deferred.get("wait_tts")):
            return False
        if deferred.get("lead_done"):
            return False
        d_tid = str(deferred.get("turn_id") or "")
        if deferred.get("wait_lead_only") and d_tid:
            if not deferred.get("tts_seen") and not deferred.get("lead_seen"):
                if now < float(deferred.get("min_exec_ts", 0.0)):
                    return True
                return bool(tts_active and self._pilot_client_turn_id in ("", d_tid))
            if deferred.get("lead_seen") and self._pilot_client_turn_id == d_tid and self._pilot_client_is_lead is False:
                return False
            return bool(tts_active)
        return (not deferred.get("tts_seen") and now < float(deferred.get("min_exec_ts", 0.0))) or tts_active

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
        if deferred is not None and self._deferred_wait_tts_locked(deferred, now, tts_active):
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
        seq: int | None = None,
        turn_id: str | None = None,
        is_lead: bool | None = None,
        client: str = "",
    ) -> dict[str, Any]:
        """클라이언트의 TTS 재생 및 채팅 입력 상태를 TTL·seq·turn_id와 함께 갱신합니다."""
        cfg = self._store.get_config()
        now = time.monotonic()
        should_wake = False
        should_broadcast = False
        with self._lock:
            if seq is not None:
                seq_int = int(seq)
                if seq_int < self._pilot_client_seqs.get(client, 0):
                    tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
                    tts_fresh = self._pilot_client_tts_ts > 0.0 and (now - self._pilot_client_tts_ts) <= _PILOT_CLIENT_TTS_TTL
                    return {
                        "tts_playing": tts_playing_eff,
                        "tts_pending": self._pilot_client_tts_pending if tts_fresh else 0,
                        "tts_active": tts_active,
                        "typing": typing_active,
                        "has_deferred_action": self._pilot_deferred_action is not None,
                        "phase": self._compute_pilot_phase_locked(cfg, now),
                        "ignored": True,
                    }
                self._pilot_client_seqs.pop(client, None)
                self._pilot_client_seqs[client] = seq_int
                while len(self._pilot_client_seqs) > 32:
                    del self._pilot_client_seqs[next(iter(self._pilot_client_seqs))]
            # 두 창 가운데 하나가 말하거나 글을 쓰는 중이면, 조용한 다른 창의 「끝났어요」로 풀지 않아요.
            if tts_playing is not None or tts_pending is not None:
                if _others_busy(self._pilot_client_tts_from, client, bool(tts_playing or tts_pending), now, _PILOT_CLIENT_TTS_TTL):
                    tts_playing = tts_pending = turn_id = is_lead = None
                    self._pilot_client_tts_ts = max(self._pilot_client_tts_from.values())  # 남은 창이 알린 때부터만 기다려요.
            if typing is not None and _others_busy(self._pilot_client_typing_from, client, typing, now, _PILOT_CLIENT_TYPING_TTL):
                typing = None
                self._pilot_client_typing_ts = max(self._pilot_client_typing_from.values())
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
            has_turn_id = turn_id is not None
            norm_turn_id = str(turn_id or "").strip()[:64] if has_turn_id else ""
            prev_tid = self._pilot_client_turn_id
            prev_is_lead = self._pilot_client_is_lead
            if has_turn_id:
                self._pilot_client_turn_id = norm_turn_id
            if is_lead is not None:
                self._pilot_client_is_lead = bool(is_lead)

            tts_done = (tts_playing is False and self._pilot_client_tts_pending == 0) or (
                tts_pending == 0 and not self._pilot_client_tts_playing
            )
            if prev_tid and prev_is_lead is True:
                if (
                    tts_done
                    or (is_lead is False and (not has_turn_id or norm_turn_id in ("", prev_tid)))
                    or (has_turn_id and norm_turn_id != prev_tid)
                ):
                    self._pilot_last_lead_done_turn_id = prev_tid
            deferred = self._pilot_deferred_action
            lead_just_done = False
            if deferred is not None:
                d_tid = str(deferred.get("turn_id") or "")
                if d_tid and has_turn_id:
                    if norm_turn_id == d_tid:
                        if (tts_playing is True) or (tts_pending is not None and int(tts_pending) > 0):
                            deferred["tts_seen"] = True
                            if is_lead is True:
                                deferred["lead_seen"] = True
                        if is_lead is False and deferred.get("lead_seen"):
                            deferred["lead_done"] = True
                            lead_just_done = True
                        if tts_done and (deferred.get("tts_seen") or deferred.get("lead_seen") or is_lead is False):
                            deferred["lead_done"] = True
                            deferred["tts_seen"] = True
                            lead_just_done = True
                    elif norm_turn_id == "" and tts_done and (deferred.get("tts_seen") or deferred.get("lead_seen")):
                        deferred["lead_done"] = True
                        deferred["tts_seen"] = True
                        lead_just_done = True
                else:
                    if (tts_playing is True) or (tts_pending is not None and int(tts_pending) > 0):
                        deferred["tts_seen"] = True
                        if is_lead is True:
                            deferred["lead_seen"] = True
                    if is_lead is False and deferred.get("lead_seen"):
                        deferred["lead_done"] = True
                        lead_just_done = True
            if tts_done or typing is False or lead_just_done:
                should_wake = True
            tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
            tts_fresh = self._pilot_client_tts_ts > 0.0 and (now - self._pilot_client_tts_ts) <= _PILOT_CLIENT_TTS_TTL
            new_phase = self._compute_pilot_phase_locked(cfg, now)
            self._pilot_last_phase = new_phase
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
            self._wake_pilot()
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
            fn = _dpi_for_window_fn()
            if fn is None:
                return 96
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

    def _capture_pilot_frame(
        self, hwnd: int, cfg: dict[str, Any], *, epoch: int | None = None,
    ) -> tuple[Any, Any, bytes, bytes]:
        """대리 플레이 전용 1280px 이상 단일 JPEG 인코딩 캡처를 수행합니다."""
        target_w = max(int(cfg.get("max_width", 960)), _PILOT_CAPTURE_MIN_WIDTH)
        img = self._selected_frame(hwnd, target_w, pilot=True, epoch=epoch)
        if img is None:
            return None, None, b"", b""
        sig = self._capture.frame_signature(img)
        use_grid = bool(cfg.get("pilot_grid_overlay", True))
        draw_fn = getattr(pilot_mod, "draw_coord_grid_on_image", None)
        enc_fn = getattr(pilot_mod, "encode_pilot_jpeg", None)
        prev_q = int(cfg.get("jpeg_quality", 80))
        if use_grid and callable(draw_fn) and callable(enc_fn):
            grid_img = draw_fn(img)
            send_jpeg = enc_fn(grid_img, quality=80)
            preview_jpeg = self._capture.encode_jpeg(img, prev_q) if cfg.get("preview_enabled", True) else b""
        elif callable(enc_fn):
            raw_jpeg = enc_fn(img, quality=80)
            send_jpeg = overlay_coord_grid(raw_jpeg) if use_grid else raw_jpeg
            preview_jpeg = self._capture.encode_jpeg(img, prev_q) if cfg.get("preview_enabled", True) else b""
        else:
            raw_jpeg = self._capture.encode_jpeg(img, max(85, prev_q))
            send_jpeg = overlay_coord_grid(raw_jpeg) if use_grid else raw_jpeg
            preview_jpeg = raw_jpeg
        return img, sig, preview_jpeg, send_jpeg

    def _capture_small_sig(self, hwnd: int) -> Any:
        if hwnd <= 0 or self._shutdown_event.is_set():
            return None
        try:
            img = self._selected_frame(hwnd, 320, pilot=True)
            if img is None:
                return None
            return self._capture.frame_signature(img)
        except Exception:
            return None

    def _measure_after_action_diff(
        self, hwnd: int, before_sig: Any, action: dict[str, Any], watch_epoch: int, pilot_epoch: int,
    ) -> float | None:
        if before_sig is None or hwnd <= 0 or self._shutdown_event.is_set():
            return None
        if str(action.get("type") or "") == "wait" or not self._pilot_input_current(watch_epoch, pilot_epoch):
            return None
        try:
            sleep_fn = getattr(self._pilot, "_sleep", None)
            if callable(sleep_fn):
                sleep_fn(0.30)
            if not self._pilot_input_current(watch_epoch, pilot_epoch):
                return None
            img = self._selected_frame(hwnd, 640, pilot=True)
            if img is None:
                return None
            after_sig = self._capture.frame_signature(img)
            diff = float(self._capture.mean_diff(after_sig, before_sig))
            with self._lock:
                if not self._pilot_input_current(watch_epoch, pilot_epoch):
                    return None
                self._last_diff = round(diff, 2)
                self._last_sent_sig = after_sig
                self._pilot_last_after_sig = after_sig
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

    def _append_log_line(self, name: str, rec: dict[str, Any]) -> None:
        """사용자 자료 폴더의 logs 에 한 줄을 덧붙입니다(1MB 가 넘으면 앞 파일 하나만 남겨요)."""
        log_path = self._store.path.parent / "logs" / name
        line = json.dumps(rec, ensure_ascii=False) + "\n"
        with self._pilot_log_lock:
            try:
                log_path.parent.mkdir(parents=True, exist_ok=True)
                if log_path.exists() and log_path.stat().st_size >= _PILOT_LOG_MAX_BYTES:
                    os.replace(log_path, log_path.with_name(f"{name}.1"))
                with open(log_path, "a", encoding="utf-8", newline="\n") as fp:
                    fp.write(line)
            except OSError:
                pass

    def _call_llm(
        self, *, _before_send: Callable[[], bool] | None = None, _on_refused: Callable[[], None] | None = None,
        _before_screen: Callable[[dict[str, Any]], bool] | None = None,
        _retry_credentials: dict[str, Any] | None = None, **kwargs: Any,
    ) -> str:
        """AI 를 부릅니다. 키 보관함에서 온 키가 거절되면 보관함의 다음 키로 이어 보내요(거절된 요청에는 값이 안 나가요).

        콕 집어 고른 키가 없거나, 쓰던 보관함 키가 다 없어지면 보내지 않고 멈춰요. 기다리던 반값 요청을 다시 보낼 때도 여기를 지나요.
        """
        provider = str(kwargs["cfg"].get("provider") or "")
        slot = {"gemini_native": "gemini", "vertex_sa": "vertex"}.get(provider, "openai")
        while True:
            sa = kwargs.get("vertex_sa") or {}
            secret = str(sa.get("private_key") or "") if slot == "vertex" else str(kwargs.get("api_key") or "")
            stop_msg = self._store.verify_call_credentials(
                kwargs["cfg"],
                api_key=str(kwargs.get("api_key") or ""),
                vertex_sa=kwargs.get("vertex_sa"),
                vertex_proxy_key=str(kwargs.get("vertex_proxy_key") or ""),
            )
            if stop_msg:
                self.broadcast_state()
                raise default_llm.LLMError(stop_msg, code=vault_text.STOP_CODE)
            if _before_send is not None and not _before_send():
                return ""
            if _before_screen is not None and not _before_screen(kwargs):
                return ""
            try:
                reply = self._llm.call_llm(**kwargs)
                if self._store.vault_accepted(secret):
                    self.broadcast_state()
                return reply
            except default_llm.LLMError as exc:
                if _on_refused is not None and vault_keys.is_key_refusal(exc.status_code, str(exc), slot):
                    _on_refused()
                other, note = self._store.vault_refused(slot, secret, exc.status_code, str(exc), kwargs["cfg"])
                if note:
                    self._emit_repeating_notice(note, "warn")
                    self.broadcast_state()
                if other is None:
                    raise
                replacement = {"vertex_sa": self._store.parse_vault_sa(other)} if slot == "vertex" else {"api_key": other["value"]}
                kwargs.update(replacement)
                if _retry_credentials is not None:
                    _retry_credentials.update(replacement)

    def _call_at_speed(self, job_kind: str, way: str, call_kwargs: dict[str, Any], gone: Any = None) -> str:
        """고른 속도로 부릅니다. 이 모델 · 연결에 반값 길이 없으면 보통 값으로 바로 받아요."""
        cfg = call_kwargs["cfg"]
        if gone is not None and gone():
            return ""
        if way != "flex" or speed.why_not(cfg, way) or not _accepts_param(self._llm.call_llm, "way"):
            if gone is not None and _accepts_param(self._llm.call_llm, "should_cancel"):
                call_kwargs = {**call_kwargs, "should_cancel": gone}
            return self._call_llm(**call_kwargs)
        if gone is not None:
            call_kwargs = {**call_kwargs, "should_cancel": gone}
        waiting = speed.Waiting(cfg, on_change=self.broadcast_state)
        with self._lock:
            self._speed_waiting[job_kind] = waiting
        try:
            # 같은 요청 안의 재시도만 이어서 써요. 매번 실제 보내기 직전에 주소와 선택을 다시 확인해요.
            rotated: dict[str, Any] = {}
            def retry(**kwargs: Any) -> str:
                return self._call_llm(_retry_credentials=rotated, **{**kwargs, **rotated})
            return waiting.call(retry, call_kwargs, self.emit_notice)
        finally:
            with self._lock:
                if self._speed_waiting.get(job_kind) is waiting:
                    del self._speed_waiting[job_kind]

    def answer_now(
        self, job_kind: str, force: bool = False, *, expected_sid: str | None = None, wait_id: str | None = None,
    ) -> dict[str, Any]:
        """반값 길로 기다리던 답을 보통 값으로 바로 받습니다. 여러 번 눌러도 한 번만 나가요."""
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            waiting = self._speed_waiting.get(job_kind)
        if waiting is None:
            return {"accepted": False, "reason": "기다리는 답이 없어요."}
        if wait_id is not None and wait_id != waiting.wait_id:
            return {"accepted": False, "reason": "기다리던 답이 바뀌어서 속도를 그대로 뒀어요."}
        return waiting.press_now(force=force)

    def _hurry_answer_ahead(self) -> None:
        """빠르게 받을 말이 반값으로 기다리는 앞 답 뒤에 줄을 섰을 때. 값 없이 바꿀 수 있으면 앞 답도 보통 값으로 바로 받아요."""
        with self._lock:
            waiting = self._speed_waiting.get("chat")
        if waiting is None or waiting.opened:
            return
        if waiting.press_now().get("accepted"):
            self.emit_notice("이번 말을 빠르게 받으려고, 기다리던 앞 답도 보통 값으로 바로 받아요.", "info")
        elif not waiting.opened:
            self.emit_notice("앞 답을 반값으로 기다리는 중이라 이번 답은 그다음에 와요. 빨리 받으려면 「지금 바로 받기」를 눌러 주세요.", "info")

    def _note_reaction_time(self, job: dict[str, Any], started: float, failed: bool = False) -> None:
        """이번 반응의 「기다림 · AI」 초를 남깁니다. 기다림은 장면이 바뀐 때(채팅은 보낸 때)부터 AI 를 부르기까지예요."""
        now = time.monotonic()
        with self._lock:
            self._reaction_no += 1
            turn = self._reaction_no
        rec = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "kind": "timing",
            "turn": turn,
            "trigger": "pilot" if job.get("pilot") else str(job.get("trigger") or ""),
            "wait_sec": round(max(0.0, started - float(job.get("asked_at") or started)), 1),
            "ai_sec": round(now - started, 1),
        }
        if job.get("first_line_at"):
            rec["first_line_sec"] = round(job["first_line_at"] - started, 1)
        if failed:
            rec["failed"] = True
        self._append_log_line("usage.jsonl", rec)

    def note_voice_time(self, seconds: float, cached: bool) -> None:
        """목소리를 만드는 데 걸린 초를, 바로 앞 반응 번호와 함께 남깁니다."""
        self._append_log_line(
            "usage.jsonl",
            {
                "ts": datetime.now().isoformat(timespec="seconds"),
                "kind": "timing",
                "turn": self._reaction_no,
                "trigger": "voice",
                "voice_sec": round(seconds, 1),
                "cached": cached,
            },
        )

    def _add_usage_log(self, call_kwargs: dict[str, Any], kind: str) -> Callable[[], None]:
        """AI 가 알려 준 토큰 수를 usage.jsonl 에 남기게 합니다. 대사 · 화면 · 키는 적지 않아요. 부르기에 실패했을 때 횟수에서 뺄 함수를 돌려줘요."""
        if not _accepts_param(self._llm.call_llm, "on_usage"):
            return lambda: None
        cfg = call_kwargs["cfg"]
        model = speed.model_of(cfg)

        with self._lock:
            self._spent["calls"] += 1
        first, answered = True, False

        def _failed() -> None:
            if not answered:
                with self._lock:
                    self._spent["calls"] -= 1

        def _on_usage(usage: dict[str, Any]) -> None:
            nonlocal first, answered
            answered = True
            usd = cost.usd(speed.connection(cfg), model, usage)
            if usd is not None:
                with self._lock:
                    self._spent["usd"] += usd
                    self._spent["priced"] += int(first)
                first = False
            self._append_log_line(
                "usage.jsonl",
                {
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "kind": kind,
                    "model": model,
                    "image_bytes": len(call_kwargs.get("image_jpeg") or b""),
                    **usage,
                },
            )

        call_kwargs["on_usage"] = _on_usage
        return _failed

    def _write_pilot_log(
        self,
        action: dict[str, Any],
        status: str,
        *,
        mean_diff: float | None = None,
        error: str = "",
        latency_ms: int | None = None,
        secrets: list[str] | None = None,
        llm_ms: int | None = None,
        tts_repair_ms: int | None = None,
        tts_wait_ms: int | None = None,
        settle_ms: int | None = None,
        ttft_ms: int | None = None,
        deferred_ts: str = "",
    ) -> None:
        """메타데이터 전용 pilot.jsonl 로그를 기록합니다(대사·키·토큰·이메일 제외, 1MB 로테이션)."""
        safe_err = ""
        if error:
            sec_list = secrets if secrets is not None else self._store.get_all_secrets()
            redacted_err = default_llm.redact(str(error), sec_list)
            safe_err = _WIN_PATH_RE.sub("[PATH]", _EMAIL_RE.sub("[EMAIL]", redacted_err))[:240]
        rec: dict[str, Any] = {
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
        if rec["type"] == "scroll" and action.get("amount") is not None:
            try:
                rec["amount"] = int(action.get("amount") or 0)
            except (TypeError, ValueError):
                pass
        if ttft_ms is not None:
            rec["ttft_ms"] = max(0, int(ttft_ms))
        if llm_ms is not None:
            rec["llm_ms"] = max(0, int(llm_ms))
        if tts_repair_ms is not None:
            rec["tts_repair_ms"] = max(0, int(tts_repair_ms))
        if tts_wait_ms is not None:
            rec["tts_wait_ms"] = max(0, int(tts_wait_ms))
        if settle_ms is not None:
            rec["settle_ms"] = max(0, int(settle_ms))
        if deferred_ts:
            rec["deferred_ts"] = str(deferred_ts)[:32]
        self._append_log_line("pilot.jsonl", rec)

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
        same_streak = 0
        low_clicks: list[tuple[float, float]] = []
        for item in reversed(done_items):
            if item.get("type") not in _PILOT_CLICK_TYPES or item.get("x") is None or item.get("y") is None:
                break
            md = item.get("mean_diff")
            if md is None or float(md) >= _PILOT_STALL_DIFF_LIMIT:
                break
            ix, iy = float(item["x"]), float(item["y"])
            low_clicks.append((ix, iy))
        for ix, iy in low_clicks:
            if math.hypot(ix - rx, iy - ry) > _PILOT_STALL_RADIUS:
                break
            same_streak += 1
        # 최근 연속 저변화 클릭의 2점 왕복(핑퐁) 정체 감지 (예: A->B->A 경고, A->B->A->B 중단)
        pingpong_streak = 0
        if len(low_clicks) >= 3:
            clusters: list[tuple[float, float]] = []
            matched_len = 0
            for ix, iy in low_clicks:
                if any(math.hypot(ix - cx, iy - cy) <= _PILOT_STALL_RADIUS for cx, cy in clusters):
                    matched_len += 1
                elif len(clusters) < 2:
                    clusters.append((ix, iy))
                    matched_len += 1
                else:
                    break
            if len(clusters) == 2 and matched_len >= 3:
                pingpong_streak = matched_len if matched_len >= _PILOT_STALL_STOP_STREAK else _PILOT_STALL_WARN_STREAK
        return max(same_streak, pingpong_streak)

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
            msg = self._no_key_words(cfg)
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
        hint_x: float | None = None,
        hint_y: float | None = None,
        expected_sid: str | None = None,
        _from_auto: bool = False,
        _pipeline: bool = False,
    ) -> dict[str, Any]:
        """현재 게임 화면을 보고 안전한 단일 행동을 1회 요청·실행합니다."""
        norm_hint: tuple[float, float] | None = None
        if (hint_x is None) != (hint_y is None):
            raise ValueError("hint_x와 hint_y는 함께 전달해야 합니다.")
        if hint_x is not None and hint_y is not None:
            if isinstance(hint_x, bool) or isinstance(hint_y, bool):
                raise ValueError("hint_x/hint_y는 0..1 범위의 숫자여야 합니다.")
            hx = float(hint_x)
            hy = float(hint_y)
            if not (math.isfinite(hx) and math.isfinite(hy) and 0.0 <= hx <= 1.0 and 0.0 <= hy <= 1.0):
                raise ValueError("hint_x/hint_y는 0..1 범위의 유한한 숫자여야 합니다.")
            norm_hint = (hx, hy)
        with self._lock:
            self._check_chat_room_locked(expected_sid)
            start_epoch = self._pilot_epoch
            start_sid = self._active_session_id
            start_session_epoch = self._session_epoch
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        h = self._resolve_pilot_hwnd(hwnd)
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")
        self._validate_pilot_window(h)
        self._require_pilot_credentials(cfg)
        self._check_pilot_target(h)

        max_actions = int(cfg.get("pilot_max_actions", 30))
        max_calls = int(cfg.get("max_calls", 60))
        manual_cancelled_deferred: dict[str, Any] | None = None
        with self._lock:
            if (self._pilot_epoch, self._active_session_id, self._session_epoch) != (start_epoch, start_sid, start_session_epoch):
                notice = ""
                return_early = "요청 처리 중 상태가 바뀌어 취소했어요."
            elif self._paused:
                msg = "일시정지 상태에서는 대리 플레이를 실행할 수 없어요."
                notice = "" if _from_auto else msg
                return_early = msg
            elif self._sent_count >= max_calls:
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
                if not _from_auto:
                    if self._pilot_deferred_action is not None:
                        manual_cancelled_deferred = self._pilot_deferred_action
                        self._pilot_deferred_action = None
                    self._pilot_resume_auto_after_pending = False  # 채팅 뒤 이어 가려던 자동 진행을 다음 단계가 물려받지 않게 해요.
                    self._pilot_epoch += 1
                    start_epoch = self._pilot_epoch
                    self._clear_pilot_wait_and_settle_locked()
        if manual_cancelled_deferred is not None:
            self._wake_pilot()
            self._write_pilot_log(manual_cancelled_deferred.get("action") or {}, "cancelled", error="superseded_by_manual_step")
        if return_early:
            if notice:
                self.emit_notice(notice, "warn" if "최대" in notice else "info")
            self.broadcast_state()
            return {"ok": True, "accepted": False, "reason": return_early, "state": self.get_state()}

        self._adopt_pilot_window(h, start_epoch)
        with self._lock:
            if self._pilot_epoch != start_epoch:
                return {"ok": True, "accepted": False, "reason": "대리 플레이를 멈췄어요.", "state": self.get_state()}
            watch_epoch = self._watch_epoch
        img, sig, preview_jpeg, send_jpeg = self._capture_pilot_frame(h, cfg)
        if img is None:
            if self._watch_epoch != watch_epoch:
                return {"ok": True, "accepted": False, "reason": "대상 창이 바뀌었어요.", "state": self.get_state()}
            failed = default_capture.window_failed_text()
            err = f"{failed}." if failed else "화면 캡처에 실패했어요. 게임 창이 화면에 보이고 최소화되어 있지 않은지 확인해 주세요."
            with self._lock:
                self._pilot_last_error = err
            self.emit_notice(err, "warn")
            self.broadcast_state()
            raise PilotError(err)

        cleaned_user = _checked_length(str(user_text or "").strip())
        if not _from_auto:
            self._pilot.reset_mouse_anchor()

        cur_cfg = self._store.get_config()
        cur_max_actions = int(cur_cfg.get("pilot_max_actions", 30))
        cur_max_calls = int(cur_cfg.get("max_calls", 60))
        slot_claimed = False
        user_msg: dict[str, Any] | None = None
        abort_reason = ""
        abort_notice = ""
        with self._lock:
            if self._shutdown_event.is_set() or not cur_cfg.get("pilot_enabled", False):
                abort_reason = "대리 플레이 기능이 비활성화되어 요청을 취소했어요."
            elif self._paused:
                abort_reason = "일시정지 상태에서는 대리 플레이를 실행할 수 없어요."
            elif (
                self._pilot_epoch != start_epoch
                or self._watch_epoch != watch_epoch  # 찍는 사이에 화면을 버리게 됐어요.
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
                    self._save_or_undo_locked(lambda: self._drop_message_locked(user_msg), "보내지 않았어요")
                if self._preview_allowed and cur_cfg.get("preview_enabled", True) and preview_jpeg and self._target_hwnd == h:
                    self._latest_preview = preview_jpeg
                self._last_sent_sig = sig
                self._pending = False
                self._busy = True
                self._pilot_pipeline_active = bool(_pipeline)
                slot_claimed = True
                if _pipeline:
                    self._pilot_last_action_exec_ts = 0.0
                step_settle_ms = self._pilot_last_settle_ms
                self._pilot_last_settle_ms = None
                self._pilot_last_error = ""
                self._refresh_status_locked(cur_cfg)
                is_solo_mode = str(cur_cfg.get("pilot_cohost_mode") or "auto").strip().lower() == "solo"
                if is_solo_mode:
                    react_hint = "react naturally in 1 ultra-short solo line (no co-hosts), and choose the single best next action."
                else:
                    react_hint = (
                        "react naturally together as active companions "
                        "(let the pilot character lead and co-hosts chime in), and choose the single best next action."
                    )
                if cleaned_user:
                    llm_text = render_stickers_for_llm(cleaned_user, _sticker_name_map(cur_cfg))
                    prompt_text = (
                        f"Pilot mode instruction from the player: {llm_text}\n"
                        f"Inspect the current game screenshot, {react_hint}"
                    )
                else:
                    prompt_text = f"Pilot mode step: inspect the current game screenshot, {react_hint}"
                if _from_auto and self._pilot_first_auto_turn:
                    self._pilot_first_auto_turn = False
                    if (
                        self._last_commented_ts > 0.0
                        and (time.monotonic() - self._last_commented_ts) <= 20.0
                        and self._last_commented_sig is not None
                    ):
                        try:
                            same_diff = float(self._capture.mean_diff(sig, self._last_commented_sig))
                        except Exception:
                            same_diff = 999.0
                        if same_diff < 1.2:
                            prompt_text += (
                                "\n[Same screen already discussed seconds ago — do NOT repeat the same commentary; "
                                "briefly announce your click in 1 ultra-short line and act immediately!]"
                            )
                if norm_hint is not None:
                    hx_p, hy_p = norm_hint
                    prompt_text += (
                        f"\n[User pointed directly at normalized coordinate ({hx_p:.3f}, {hy_p:.3f}) on the screen — "
                        "prioritize inspecting or clicking that exact spot unless unsafe or impossible.]"
                    )
                prompt_text = self._append_pilot_context_locked(prompt_text)
                job: dict[str, Any] = {
                    "trigger": "pilot_auto" if _from_auto else "pilot",
                    "pilot": True,
                    "pilot_hwnd": h,
                    "pilot_from_auto": bool(_from_auto),
                    "pilot_pipeline": bool(_pipeline),
                    "pilot_settle_ms": step_settle_ms,
                    "pilot_epoch": start_epoch,
                    "watch_epoch": watch_epoch,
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

        enqueued = False
        try:
            if user_msg is not None:
                self._broadcast("message", user_msg, origin=start_sid)

            if not self._enqueue_job(job):
                return {"ok": True, "accepted": False, "reason": "요청 대기열이 가득 찼어요.", "state": self.get_state()}
            enqueued = True
        finally:
            if slot_claimed and not enqueued:
                with self._lock:
                    self._busy = False
                    self._pilot_pipeline_active = False
                    self._refresh_status_locked(cfg)
        self.broadcast_state()
        return {"ok": True, "accepted": True, "reason": "", "state": self.get_state()}

    def pilot_start_auto(self, hwnd: int | None = None) -> dict[str, Any]:
        """AI 대리 플레이 자동 반복 모드를 시작합니다."""
        with self._lock:
            start_epoch = self._pilot_epoch
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        h = self._resolve_pilot_hwnd(hwnd)
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")
        self._validate_pilot_window(h)
        self._require_pilot_credentials(cfg)
        self._check_pilot_target(h)
        max_actions = int(cfg.get("pilot_max_actions", 30))
        max_calls = int(cfg.get("max_calls", 60))
        with self._lock:
            if self._sent_count >= max_calls:
                raise ValueError("설정한 최대 호출 횟수에 도달했어요. 초기화 버튼으로 계속할 수 있어요.")
            if self._pilot_action_count >= max_actions:
                raise ValueError("설정한 대리 플레이 최대 행동 횟수에 도달했어요. 횟수를 초기화해 주세요.")
        self._pilot.reset_mouse_anchor()
        self._adopt_pilot_window(h, start_epoch)
        with self._lock:
            if self._pilot_epoch != start_epoch or self._shutdown_event.is_set():
                return {"ok": True, "state": self.get_state()}
            self._check_pilot_target(h)
            if self._pilot_auto_running and int(self._pilot_hwnd or 0) == h and not self._paused:
                already_running = True
            else:
                already_running = False
                hold = self._running and (self._paused_flag or self._pause_held)
                self._paused = False
                self._pause_held = hold
                self._pilot_epoch += 1
                self._pilot_hwnd = h
                self._pilot_auto_running = True
                self._clear_pilot_pending_and_deferred_locked()
                self._pilot_first_auto_turn = True
                self._pilot_consec_errors = 0
                self._pilot_last_error = ""
                self._pending = False
                self._pilot_next_ts = time.monotonic()
                self._sync_watch_mode_locked(cfg)
                self._refresh_status_locked(cfg)
        if already_running:
            return {"ok": True, "state": self.get_state()}
        self._wake_pilot()
        key = self._hotkey_names["pause"]
        stop_by = f"{key} 키" if key else "「자동 진행 멈춤」 단추"
        if bool(cfg.get("pilot_pause_on_mouse", False)):
            start_msg = f"AI 대리 플레이 자동 모드를 시작했어요. {stop_by}나 마우스 이동으로 즉시 멈출 수 있어요."
        else:
            start_msg = f"AI 대리 플레이 자동 모드를 시작했어요. {stop_by}를 누르면 언제든 멈출 수 있어요."
        self.emit_notice(start_msg, "info")
        self.broadcast_state()
        return {"ok": True, "state": self.get_state()}

    def pilot_stop_auto(self, reason: str = "") -> dict[str, Any]:
        """AI 대리 플레이 자동 반복 모드를 즉시 중지합니다."""
        cfg = self._store.get_config()
        cleared_pending: dict[str, Any] | None = None
        cleared_deferred: dict[str, Any] | None = None
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        with self._lock:
            was_running = bool(
                self._pilot_auto_running
                or self._pilot_resume_auto_after_pending
                or self._pilot_pending_action is not None
                or self._pilot_deferred_action is not None
            )
            self._pilot_epoch += 1
            self._pilot_auto_running = False
            self._pilot_next_ts = 0.0
            cleared_pending = self._pilot_pending_action
            cleared_deferred = self._pilot_deferred_action
            self._clear_pilot_pending_and_deferred_locked()
            if was_running and (not self._running or self._paused):
                # 함께 보기도 끝난 상태라면 곧바로 대리를 다시 켜도 지난 화면은 쓰지 않아요.
                self._watch_epoch += 1
                self._forget_screens_locked()
            if cleared_deferred is not None or cleared_pending is not None:
                act_src = (
                    dict(cleared_deferred.get("action") or {})
                    if isinstance(cleared_deferred, dict)
                    else dict(cleared_pending or {})
                )
                spk_c = str(
                    (cleared_deferred.get("speaker") if isinstance(cleared_deferred, dict) else None)
                    or (cleared_pending.get("speaker") if isinstance(cleared_pending, dict) else None)
                    or self._default_speaker_locked(pilot_mode=True)
                )
                self._pilot_last_action = {
                    **act_src,
                    "speaker": spk_c,
                    "status": "cancelled",
                    "error": "stopped",
                    "ts": ts,
                    "ts_ms": ts_ms,
                }
            self._sync_watch_mode_locked(cfg)
            if self._paused:
                self._refresh_status_locked(cfg)
        if cleared_pending is not None:
            self._write_pilot_log(cleared_pending, "cancelled", error="stopped")
        if cleared_deferred is not None:
            self._write_pilot_log(cleared_deferred.get("action") or {}, "cancelled", error="stopped")
        self._wake_pilot()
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
                watch_epoch = self._watch_epoch
                count_epoch = self._pilot_count_epoch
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
            if not want_resume or self._paused_flag or self._shutdown_event.is_set():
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
                self._wake_pilot()
                self.emit_notice("동작을 건너뛰고 자동 진행을 이어갈게요.", "info")
            else:
                self.emit_notice("대리 플레이 동작을 취소했어요.", "info")
            self.broadcast_state()
            return {"ok": True, "approved": False, "executed": False, "resumed": resumed, "action": cancelled, "state": self.get_state()}

        h = int(pend.get("hwnd") or fallback_hwnd or 0)
        try:
            exec_res = self._pilot.execute_action(h, pend, **self._checked_pilot_owner(h, watch_epoch, pend_epoch_cur))
        except PilotError as exc:
            if isinstance(exc, PilotStopped) or not self._pilot_input_current(watch_epoch, pend_epoch_cur):
                self._cancel_pilot_input(count_epoch, reserved)
                return {"ok": True, "approved": True, "executed": False, "resumed": False, "state": self.get_state()}
            err = str(exc)
            blocked_act = {**pend, "speaker": spk, "status": "blocked", "error": err, "ts": ts, "ts_ms": ts_ms}
            with self._lock:
                if reserved and count_epoch == self._pilot_count_epoch:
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
            self._cancel_pilot_input(count_epoch, reserved)
            raise

        executed = bool(exec_res.get("executed"))
        mean_diff = self._measure_after_action_diff(h, before_sig, exec_res["action"], watch_epoch, pend_epoch_cur) if executed else None
        done = {**exec_res["action"], "speaker": spk, "status": "done" if executed else "wait", "ts": ts, "ts_ms": ts_ms}
        cur_cfg = self._store.get_config()
        with self._lock:
            if count_epoch == self._pilot_count_epoch:
                if executed and not reserved:
                    self._pilot_action_count += 1
                elif not executed and reserved:
                    self._pilot_action_count = max(0, self._pilot_action_count - 1)
            resumed = False
            if self._pilot_input_current(watch_epoch, pend_epoch_cur):
                self._pilot_consec_errors = 0
                self._pilot_last_action = done
                self._pilot_last_error = ""
                self._record_pilot_history_locked(exec_res["action"], done["status"], mean_diff=mean_diff)
                resumed = _try_resume_locked(cur_cfg)
        self._write_pilot_log(exec_res["action"], done["status"], mean_diff=mean_diff)
        if resumed:
            self._wake_pilot()
            self.emit_notice("승인한 동작을 실행했고 자동 진행을 이어갈게요.", "info")
        self.broadcast_state()
        return {"ok": True, "approved": True, "executed": executed, "resumed": resumed, "action": done, "state": self.get_state()}

    def pilot_advance_once(self, method: str = "click", hwnd: int | None = None) -> dict[str, Any]:
        """AI API 호출 없이 대사 넘기기 입력(클릭 또는 Space)을 1회 실행합니다."""
        cfg = self._store.get_config()
        self._require_pilot_enabled(cfg)
        with self._lock:
            h = self._resolve_pilot_hwnd(hwnd)
            previously_selected = self._target_hwnd
            watch_epoch = self._watch_epoch
            pilot_epoch = self._pilot_epoch
        if h <= 0:
            raise ValueError("대상 게임 창을 먼저 선택해 주세요.")

        def stopped() -> dict[str, Any]:
            # 사용자가 멈춘 경우와 창을 잃은 경우를 구분해요. 창을 잃었다면 다시 골라야 해요.
            with self._lock:
                if self._target_hwnd != h:
                    raise PilotError("대상 창이 바뀌어서 입력을 멈췄어요. 창을 다시 골라 주세요.")
            return {"ok": True, "executed": False, "state": self.get_state()}

        if not previously_selected:
            self._adopt_pilot_window(h, pilot_epoch)
            with self._lock:
                watch_epoch = self._watch_epoch
        max_actions = int(cfg.get("pilot_max_actions", 30))
        with self._lock:
            if not self._pilot_input_current(watch_epoch, pilot_epoch):
                return stopped()
            if self._pilot_action_count >= max_actions:
                raise ValueError("설정한 대리 플레이 최대 행동 횟수에 도달했어요. 횟수를 초기화해 주세요.")
            self._pilot_action_count += 1
            count_epoch = self._pilot_count_epoch
            spk = self._default_speaker_locked(pilot_mode=True)
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        try:
            opts = self._checked_pilot_owner(h, watch_epoch, pilot_epoch, advance=True)
            exec_res = self._pilot.advance_dialogue(h, method=method, **opts)
        except PilotError as exc:
            if isinstance(exc, PilotStopped) or not self._pilot_input_current(watch_epoch, pilot_epoch):
                self._cancel_pilot_input(count_epoch)
                return stopped()
            err = str(exc)
            with self._lock:
                if count_epoch == self._pilot_count_epoch:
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
            self._cancel_pilot_input(count_epoch)
            raise
        executed = bool(exec_res.get("executed", True))
        done = {**exec_res["action"], "speaker": spk, "status": "done" if executed else "wait", "ts": ts, "ts_ms": ts_ms}
        with self._lock:
            if not executed and count_epoch == self._pilot_count_epoch:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            if self._pilot_input_current(watch_epoch, pilot_epoch):
                self._pilot_consec_errors = 0
                self._pilot_last_action = done
                self._pilot_last_error = ""
        self._write_pilot_log(exec_res["action"], done["status"])
        self.broadcast_state()
        return {"ok": True, "executed": executed, "action": done, "state": self.get_state()}

    def pilot_reset_count(self) -> dict[str, Any]:
        """대리 플레이 누적 행동 횟수 및 보조 상태를 초기화합니다."""
        with self._lock:
            cleared_pending = self._pilot_pending_action
            cleared_deferred = self._pilot_deferred_action
            self._pilot_epoch += 1
            self._pilot_action_count = 0
            self._pilot_count_epoch += 1
            self._pilot_last_error = ""
            self._pilot_pending_action = None
            self._reset_pilot_session_state_locked()
        if cleared_pending is not None:
            self._write_pilot_log(cleared_pending, "cancelled", error="pilot_reset")
        if cleared_deferred is not None:
            self._write_pilot_log(cleared_deferred.get("action") or {}, "cancelled", error="pilot_reset")
        self._wake_pilot()
        self.broadcast_state()
        return {"ok": True, "state": self.get_state()}

    def _pilot_loop(self) -> None:
        while not self._shutdown_event.is_set():
            need_wait = False
            with self._pilot_wake_lock:
                if self._pilot_wake_pending:
                    self._pilot_wake_pending = False
                    self._pilot_wake_event.clear()
                else:
                    self._pilot_wake_event.clear()
                    need_wait = True
            if need_wait:
                self._pilot_wake_event.wait(0.25)
                with self._pilot_wake_lock:
                    self._pilot_wake_pending = False
            if self._shutdown_event.is_set():
                break
            try:
                self._pilot_tick()
            except Exception as exc:
                self._emit_repeating_notice(f"대리 플레이 루프 오류가 발생했어요: {exc}", "error")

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
                    wait_tts = self._deferred_wait_tts_locked(deferred, now, tts_active)
                    if not past_deadline and (wait_typing or wait_tts):
                        deferred_waiting = True
                    else:
                        deferred_to_exec = deferred
                        self._pilot_deferred_action = None
            cur_phase_pre = self._compute_pilot_phase_locked(cfg, now)
            phase_changed_pre = cur_phase_pre != self._pilot_last_phase
            if phase_changed_pre:
                self._pilot_last_phase = cur_phase_pre

        if deferred_discarded is not None:
            self._write_pilot_log(deferred_discarded.get("action") or {}, "cancelled", error="deferred_stale_or_paused")
            self.broadcast_state()
            phase_changed_pre = False

        if deferred_waiting:
            if auto_for_mouse and cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(deferred_hwnd):
                self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
                return
            if phase_changed_pre:
                self.broadcast_state()
            return

        if deferred_to_exec is not None:
            if auto_for_mouse and cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(deferred_hwnd):
                self._write_pilot_log(deferred_to_exec.get("action") or {}, "cancelled", error="mouse_interrupt")
                self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
                return
            created_ts = float(deferred_to_exec.get("created_ts") or now)
            tts_wait_ms = int(round(max(0.0, now - created_ts) * 1000))
            deferred_iso = str(deferred_to_exec.get("created_iso") or "")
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
                llm_ms=deferred_to_exec.get("llm_ms"),
                tts_repair_ms=deferred_to_exec.get("tts_repair_ms"),
                tts_wait_ms=tts_wait_ms,
                settle_ms=deferred_to_exec.get("settle_ms"),
                ttft_ms=deferred_to_exec.get("ttft_ms"),
                deferred_ts=deferred_iso,
            )
            self.broadcast_state()
            return

        # 2) 자동 반복 다음 LLM 턴 예약
        with self._lock:
            if not self._pilot_auto_running or self._paused:
                auto_stopped_or_paused = True
            else:
                auto_stopped_or_paused = False
            if auto_stopped_or_paused:
                disabled = False
                busy = False
                has_pending = False
                has_deferred = False
                next_ts = 0.0
                h = 0
                action_count = 0
                sent_count = 0
                tts_active = False
                tts_playing_eff = False
                typing_active = False
                client_is_lead: bool | None = None
                client_tts_pending = 0
                last_exec_ts = 0.0
                wait_bypass_sig: Any = None
                wait_bypass_prev: Any = None
                need_settle = False
            elif not cfg.get("pilot_enabled", False):
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._clear_pilot_pending_and_deferred_locked()
                disabled = True
                busy = False
                has_pending = False
                has_deferred = False
                next_ts = 0.0
                h = 0
                action_count = 0
                sent_count = 0
                tts_active = False
                tts_playing_eff = False
                typing_active = False
                client_is_lead = None
                client_tts_pending = 0
                last_exec_ts = 0.0
                wait_bypass_sig = None
                wait_bypass_prev = None
                need_settle = False
            else:
                disabled = False
                busy = self._busy
                has_pending = self._pilot_pending_action is not None
                has_deferred = self._pilot_deferred_action is not None
                next_ts = self._pilot_next_ts
                h = int(self._pilot_hwnd or self._target_hwnd or 0)
                action_count = self._pilot_action_count
                sent_count = self._sent_count
                tts_active, tts_playing_eff, typing_active = self._client_wait_flags_locked(now)
                client_is_lead = self._pilot_client_is_lead
                client_tts_pending = self._pilot_client_tts_pending
                last_exec_ts = self._pilot_last_action_exec_ts
                wait_bypass_sig = self._pilot_last_wait_sig if self._pilot_last_wait_active else None
                wait_bypass_prev = self._pilot_wait_prev_sig
                need_settle = bool(self._pilot_settle_after_action)
        if auto_stopped_or_paused:
            if phase_changed_pre:
                self.broadcast_state()
            return
        if disabled:
            self.broadcast_state()
            return
        if cfg.get("pilot_pause_on_mouse", False) and self._check_mouse_interrupt(h):
            self.pilot_stop_auto("마우스 움직임을 감지해 대리 플레이를 즉시 멈췄어요.")
            return
        wait_tts_next = tts_active and bool(cfg.get("pilot_wait_tts", True))
        # wait 턴 후 화면이 크게 변하고 안정(diff >= 8.0, 연속 diff < 1.5 0.8초)되면 wait TTS 종료 전에도 다음 LLM 허용
        if wait_tts_next and wait_bypass_sig is not None and not busy and not has_pending and not has_deferred and not typing_active:
            cur_w_sig = self._capture_small_sig(h)
            if cur_w_sig is not None:
                diff_vs_wait = float(self._capture.mean_diff(cur_w_sig, wait_bypass_sig))
                diff_vs_prev = float(self._capture.mean_diff(cur_w_sig, wait_bypass_prev)) if wait_bypass_prev is not None else diff_vs_wait
                with self._lock:
                    self._pilot_wait_prev_sig = cur_w_sig
                    if diff_vs_wait >= 8.0 and diff_vs_prev < 1.5:
                        if self._pilot_wait_settled_since is None:
                            self._pilot_wait_settled_since = now
                        elif (now - self._pilot_wait_settled_since) >= 0.8:
                            self._pilot_last_wait_active = False
                            self._pilot_last_wait_sig = None
                            self._pilot_wait_settled_since = None
                            wait_tts_next = False
                            next_ts = 0.0
                    elif diff_vs_wait < 8.0 or diff_vs_prev >= 1.5:
                        self._pilot_wait_settled_since = None
        # 후속 합방 TTS만 재생 중(is_lead=False, pending<=1)이면 화면 안정화 후 다음 LLM 파이프라인 프리페치 허용
        pipeline_candidate = bool(
            wait_tts_next
            and wait_bypass_sig is None
            and tts_playing_eff
            and client_is_lead is False
            and client_tts_pending <= 1
            and last_exec_ts > 0.0
            and (now - last_exec_ts) >= 0.8
            and not busy
            and not has_pending
            and not has_deferred
            and not typing_active
        )
        if busy or has_pending or has_deferred or typing_active or (wait_tts_next and not pipeline_candidate):
            if phase_changed_pre:
                self.broadcast_state()
            return
        if sent_count >= int(cfg.get("max_calls", 60)):
            self.pilot_stop_auto("설정한 최대 호출 횟수에 도달해 대리 플레이를 정지했어요.")
            return
        if action_count >= int(cfg.get("pilot_max_actions", 30)):
            self.pilot_stop_auto("설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요.")
            return
        if not pipeline_candidate and now < next_ts:
            if phase_changed_pre:
                self.broadcast_state()
            return
        # 「기다림」 뒤 화면이 그대로면 같은 그림을 또 보내지 않고, 늘어난 간격이 지났을 때만 다시 묻습니다.
        with self._lock:
            still_waiting = self._pilot_last_wait_active and now < self._pilot_wait_recheck_ts
            wait_sig = self._pilot_last_wait_sig
        if still_waiting:
            cur_sig = self._capture_small_sig(h)
            if cur_sig is None or not self._pilot_screen_changed(cur_sig, wait_sig, cfg):
                if phase_changed_pre:
                    self.broadcast_state()
                return
            with self._lock:
                # 넘어가는 중간 장면을 보내지 않게, 행동 뒤와 똑같이 화면이 멎기를 기다립니다.
                self._pilot_wait_recheck_ts = 0.0
                self._pilot_settle_after_action = True
                self._pilot_settle_start_ts = 0.0
                self._pilot_settle_stable_since = None
                self._pilot_settle_prev_sig = cur_sig
                self._pilot_settle_saw_motion = True
            need_settle = True
        # 클릭/키/스크롤 실행 후 다음 자동 LLM 캡처 전 화면 전환 안정화 대기 (diff >= 1.5이면 0.8초 안정 또는 최대 6.0초)
        if need_settle:
            cur_s_sig = self._capture_small_sig(h)
            if cur_s_sig is None:
                with self._lock:
                    self._pilot_settle_after_action = False
            else:
                still_settling = False
                with self._lock:
                    if self._pilot_settle_start_ts <= 0.0:
                        self._pilot_settle_start_ts = now
                    prev_s_sig = self._pilot_settle_prev_sig
                    self._pilot_settle_prev_sig = cur_s_sig
                    elapsed_s = now - self._pilot_settle_start_ts
                    if prev_s_sig is None:
                        still_settling = elapsed_s < 6.0
                    else:
                        d_s = float(self._capture.mean_diff(cur_s_sig, prev_s_sig))
                        if d_s >= 1.5:
                            self._pilot_settle_saw_motion = True
                            self._pilot_settle_stable_since = None
                            still_settling = elapsed_s < 6.0
                        elif self._pilot_settle_saw_motion:
                            if self._pilot_settle_stable_since is None:
                                self._pilot_settle_stable_since = now
                                still_settling = elapsed_s < 6.0
                            else:
                                still_settling = (now - self._pilot_settle_stable_since) < 0.8 and elapsed_s < 6.0
                    if not still_settling:
                        self._pilot_last_settle_ms = int(round(max(0.0, elapsed_s) * 1000)) if (self._pilot_settle_saw_motion or elapsed_s >= 0.05) else 0
                        self._pilot_settle_after_action = False
                        self._pilot_settle_start_ts = 0.0
                        self._pilot_settle_stable_since = None
                        self._pilot_settle_saw_motion = False
                if still_settling:
                    if phase_changed_pre:
                        self.broadcast_state()
                    return
        try:
            self.pilot_step(hwnd=h, _from_auto=True, _pipeline=pipeline_candidate)
            with self._lock:
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cfg.get("pilot_interval_sec", 5))
        except PilotError as exc:
            err = str(exc)
            stopped = False
            with self._lock:
                if pipeline_candidate:
                    self._pilot_last_action_exec_ts = 0.0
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
        if self._shutdown_event.is_set() or self._paused or not cur_cfg.get("pilot_enabled", False):
            return True
        if job.get("pilot_epoch") != self._pilot_epoch or job.get("watch_epoch", self._watch_epoch) != self._watch_epoch:
            return True
        if job.get("cancel_epoch") is not None and job["cancel_epoch"] != self._gen_cancel_epoch:
            return True
        if bool(job.get("pilot_from_auto")) and not self._pilot_auto_running:
            return True
        h = int(job.get("pilot_hwnd") or 0)
        if self._running and self._target_hwnd and self._target_hwnd != h:
            return True
        if bool(job.get("pilot_pipeline")):
            _, _, typing_active = self._client_wait_flags_locked(time.monotonic())
            if typing_active:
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
        llm_ms: int | None = None,
        tts_repair_ms: int | None = None,
        tts_wait_ms: int | None = None,
        settle_ms: int | None = None,
        ttft_ms: int | None = None,
        deferred_ts: str = "",
    ) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        ts_ms = int(time.time() * 1000)
        cur_cfg_exec = self._store.get_config()
        exec_max_actions = int(cur_cfg_exec.get("pilot_max_actions", 30))
        pseudo_job = {"pilot_epoch": expected_epoch, "pilot_from_auto": from_auto, "pilot_hwnd": hwnd}
        over_limit_exec = False
        auto_now = False
        with self._lock:
            watch_epoch = pseudo_job["watch_epoch"] = self._watch_epoch
            if self._is_pilot_job_stale_locked(pseudo_job, cur_cfg_exec):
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
                count_epoch = self._pilot_count_epoch
        if over_limit_exec:
            self._write_pilot_log(action, "limit", latency_ms=latency_ms, secrets=secrets)
            self.emit_notice("설정한 대리 플레이 최대 행동 횟수에 도달해 정지했어요.", "warn")
            return
        # 누적 실행 카운터가 UI에 즉시 반영되도록 브로드캐스트
        self.broadcast_state()

        fresh_before = self._capture_small_sig(hwnd) if str(action.get("type") or "") not in ("wait", "ask_user") else None
        eff_before_sig = fresh_before if fresh_before is not None else before_sig

        try:
            opts = self._checked_pilot_owner(hwnd, watch_epoch, expected_epoch)
            exec_res = self._pilot.execute_action(hwnd, action, **opts)
        except PilotError as exc:
            if isinstance(exc, PilotStopped) or not self._pilot_input_current(watch_epoch, expected_epoch):
                self._cancel_pilot_input(count_epoch)
                return
            pmsg = default_llm.redact(str(exc), secrets)
            stopped = False
            with self._lock:
                if count_epoch == self._pilot_count_epoch:
                    self._pilot_action_count = max(0, self._pilot_action_count - 1)
                if not self._pilot_input_current(watch_epoch, expected_epoch):
                    return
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
                if count_epoch == self._pilot_count_epoch:
                    self._pilot_action_count = max(0, self._pilot_action_count - 1)
                if self._pilot_input_current(watch_epoch, expected_epoch):
                    self._pilot_consec_errors += 1
            self._write_pilot_log(action, "error", error=str(exc), latency_ms=latency_ms, secrets=secrets)
            raise

        executed = bool(exec_res.get("executed"))
        final_act = exec_res["action"]
        mean_diff = self._measure_after_action_diff(hwnd, eff_before_sig, final_act, watch_epoch, expected_epoch) if executed else None
        status_str = "done" if executed else "wait"
        stall_stopped = False
        # 이미 보낸 입력은 멈춤 뒤에도 기록하고, 다음 창의 동작 목록에는 섞지 않아요.
        self._write_pilot_log(
            final_act,
            status_str,
            mean_diff=mean_diff,
            latency_ms=latency_ms,
            secrets=secrets,
            llm_ms=llm_ms,
            tts_repair_ms=tts_repair_ms,
            tts_wait_ms=tts_wait_ms,
            settle_ms=settle_ms,
            ttft_ms=ttft_ms,
            deferred_ts=deferred_ts,
        )
        cur_after = self._store.get_config()
        with self._lock:
            if not executed and count_epoch == self._pilot_count_epoch:
                self._pilot_action_count = max(0, self._pilot_action_count - 1)
            if not self._pilot_input_current(watch_epoch, expected_epoch):
                return
            self._pilot_consec_errors = 0
            self._pilot_last_action = {**final_act, "speaker": speaker, "status": status_str, "ts": ts, "ts_ms": ts_ms}
            self._pilot_last_error = ""
            self._pilot_last_wait_active = False
            self._pilot_last_wait_sig = None
            self._pilot_wait_settled_since = None
            self._pilot_wait_streak = 0
            self._pilot_wait_recheck_ts = 0.0
            if executed:
                self._pilot_last_action_exec_ts = time.monotonic()
            eff_llm_ms = llm_ms if llm_ms is not None else latency_ms
            if any(v is not None for v in (eff_llm_ms, tts_repair_ms, tts_wait_ms, settle_ms, ttft_ms)):
                self._pilot_last_latency_breakdown = {
                    "ttft_ms": ttft_ms,
                    "llm_ms": eff_llm_ms,
                    "tts_repair_ms": tts_repair_ms,
                    "tts_wait_ms": tts_wait_ms,
                    "settle_ms": settle_ms,
                }
            self._record_pilot_history_locked(final_act, status_str, mean_diff=mean_diff)
            stall_streak = self._count_click_stall_locked() if executed else 0
            if stall_streak >= _PILOT_STALL_STOP_STREAK and self._pilot_auto_running:
                self._pilot_epoch += 1
                self._pilot_auto_running = False
                self._pilot_next_ts = 0.0
                self._pilot_resume_auto_after_pending = False
                self._clear_pilot_wait_and_settle_locked()
                self._pilot_last_error = f"같은 위치를 연속 {stall_streak}회 눌렀지만 화면 변화가 없어 자동 진행을 멈췄어요."
                stall_stopped = True
            else:
                if from_chat:
                    self._maybe_resume_auto_from_chat_locked(cur_after)
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_after.get("pilot_interval_sec", 5))
                    if executed and str(final_act.get("type") or "") in ("click", "double_click", "right_click", "key", "scroll"):
                        self._pilot_settle_after_action = True
                        self._pilot_settle_start_ts = 0.0
                        self._pilot_settle_stable_since = None
                        self._pilot_settle_saw_motion = False
                        self._pilot_settle_prev_sig = self._pilot_last_after_sig
        if stall_stopped:
            self.emit_notice(self._pilot_last_error, "warn")

    def _handle_pilot_action(
        self,
        raw_action: Any,
        job: dict[str, Any],
        secrets: list[str],
        *,
        emitted_count: int = 0,
        speakable_count: int | None = None,
        turn_id: str = "",
        lead_speakable: bool = True,
        lead_tts_chars: int = 0,
        total_tts_chars: int = 0,
        latency_ms: int | None = None,
        tts_repair_ms: int | None = None,
        settle_ms: int | None = None,
        ttft_ms: int | None = None,
        already_emitted_lead: bool = False,
        lead_emitted_ts: float = 0.0,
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
                from_chat = bool(job.get("pilot_from_chat"))
                if from_chat:
                    self._pilot_resume_auto_after_pending = False
                else:  # 채팅에 대답만 한 것은 자동 진행의 실패로 세지 않아요.
                    self._pilot_consec_errors += 1
                err_cnt = self._pilot_consec_errors
                gave_up = bool(not from_chat and self._pilot_auto_running and err_cnt >= _PILOT_MAX_CONSEC_ERRORS)
                if gave_up:  # 움직이지도 못하면서 한도까지 요청만 보내지 않게 해요.
                    self._pilot_epoch += 1
                    self._pilot_auto_running = False
                    self._pilot_next_ts = 0.0
                    self._clear_pilot_wait_and_settle_locked()
                elif self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
            self._write_pilot_log(
                raw_action if isinstance(raw_action, dict) else {"type": ""},
                "skipped",
                error="missing_action" if raw_action is None else "invalid_action",
                latency_ms=latency_ms,
                secrets=secrets,
            )
            if gave_up:
                self.emit_notice(f"대리 플레이가 연속 {err_cnt}회 실패해 멈췄어요: {err_msg}", "warn")
            elif raw_action is not None:
                self.emit_notice("허용되지 않은 대리 플레이 동작을 건너뛰었어요.", "warn")
            return

        action["reason"] = default_llm.redact(str(action.get("reason") or ""), secrets)[:160]
        if action["type"] == "wait":
            with self._lock:
                self._pilot_consec_errors = 0
                self._pilot_last_error = ""
                self._pilot_last_action = {**action, "speaker": spk, "status": "wait", "ts": ts, "ts_ms": ts_ms}
                self._record_pilot_history_locked(action, "wait")
                w_sig = job.get("pilot_before_sig")
                self._note_pilot_wait_locked(w_sig, cur_cfg)
                self._pilot_last_wait_active = w_sig is not None
                self._pilot_last_wait_sig = w_sig
                self._pilot_wait_prev_sig = w_sig
                self._pilot_wait_settled_since = None
                if any(v is not None for v in (latency_ms, tts_repair_ms, settle_ms, ttft_ms)):
                    self._pilot_last_latency_breakdown = {
                        "ttft_ms": ttft_ms,
                        "llm_ms": latency_ms,
                        "tts_repair_ms": tts_repair_ms,
                        "tts_wait_ms": None,
                        "settle_ms": settle_ms,
                    }
                if job.get("pilot_from_chat"):
                    self._maybe_resume_auto_from_chat_locked(cur_cfg)
                if self._pilot_auto_running:
                    self._pilot_next_ts = time.monotonic() + int(cur_cfg.get("pilot_interval_sec", 5))
            self._write_pilot_log(
                action,
                "wait",
                latency_ms=latency_ms,
                secrets=secrets,
                llm_ms=latency_ms,
                tts_repair_ms=tts_repair_ms,
                settle_ms=settle_ms,
                ttft_ms=ttft_ms,
            )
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
            or bool(action.get("needs_confirm"))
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
            self.emit_notice(f"확인이 필요한 동작이 있어 잠시 멈췄어요: {desc}", "warn", logged="확인이 필요한 동작이 있어 잠시 멈췄어요.")
            return

        # 비차단 지연 클릭 판정 (TTS 완료 대기 / 타이핑 유예)
        now = time.monotonic()
        eff_speakable = int(emitted_count) if speakable_count is None else int(speakable_count)
        wait_tts = (
            bool(cur_cfg.get("pilot_wait_tts", True))
            and bool(cur_cfg.get("tts_enabled", False))
            and bool(cur_cfg.get("tts_auto_play", False))
            and eff_speakable > 0
        )
        deferred_saved = False
        created_iso = datetime.now().isoformat(timespec="seconds")
        with self._lock:
            if self._is_pilot_job_stale_locked(job, self._store.get_config()):
                self._pilot_last_action = {**action, "speaker": spk, "status": "cancelled", "ts": ts, "ts_ms": ts_ms}
                return
            _, _, typing_active = self._client_wait_flags_locked(now)
            if wait_tts:
                norm_tid = str(turn_id or "").strip()[:64]
                wait_lead_only = bool(norm_tid and lead_speakable)
                if wait_lead_only:
                    deadline_span = max(18.0, min(32.0, 6.0 + max(0, int(lead_tts_chars)) * 0.25))
                else:
                    deadline_span = max(18.0, min(36.0, 6.0 + max(0, int(total_tts_chars)) * 0.25))
                ref_emit_ts = lead_emitted_ts if (already_emitted_lead and lead_emitted_ts > 0.0) else self._pilot_last_emitted_ts
                if norm_tid:
                    tts_seen_init = bool(
                        self._pilot_client_tts_ts >= ref_emit_ts
                        and self._pilot_client_turn_id == norm_tid
                        and (self._pilot_client_tts_playing or self._pilot_client_tts_pending > 0)
                    )
                else:
                    tts_seen_init = bool(
                        self._pilot_client_tts_ts >= ref_emit_ts
                        and (self._pilot_client_tts_playing or self._pilot_client_tts_pending > 0)
                    )
                lead_seen_init = bool(tts_seen_init and self._pilot_client_is_lead is True)
                lead_done_init = bool(
                    already_emitted_lead
                    and wait_lead_only
                    and norm_tid
                    and (
                        (
                            self._pilot_client_turn_id == norm_tid
                            and self._pilot_client_tts_ts >= ref_emit_ts
                            and self._pilot_client_is_lead is False
                        )
                        or self._pilot_last_lead_done_turn_id == norm_tid
                    )
                )
                min_exec_span = 0.5 if already_emitted_lead else 2.8
                self._pilot_deferred_action = {
                    "epoch": self._pilot_epoch,
                    "turn_id": norm_tid,
                    "wait_lead_only": wait_lead_only,
                    "lead_seen": lead_seen_init or lead_done_init,
                    "lead_done": lead_done_init,
                    "action": dict(action),
                    "hwnd": h,
                    "speaker": spk,
                    "created_ts": now,
                    "created_iso": created_iso,
                    "min_exec_ts": now + min_exec_span,
                    "deadline_ts": now + deadline_span,
                    "tts_seen": tts_seen_init,
                    "wait_tts": True,
                    "message_count": int(emitted_count),
                    "from_auto": bool(job.get("pilot_from_auto")),
                    "from_chat": bool(job.get("pilot_from_chat")),
                    "before_sig": job.get("pilot_before_sig"),
                    "latency_ms": latency_ms,
                    "llm_ms": latency_ms,
                    "tts_repair_ms": tts_repair_ms,
                    "settle_ms": settle_ms,
                    "ttft_ms": ttft_ms,
                }
                self._pilot_last_action = {**action, "speaker": spk, "status": "deferred", "ts": ts, "ts_ms": ts_ms}
                deferred_saved = True
            elif typing_active:
                self._pilot_deferred_action = {
                    "epoch": self._pilot_epoch,
                    "turn_id": str(turn_id or "").strip()[:64],
                    "wait_lead_only": False,
                    "lead_seen": False,
                    "lead_done": False,
                    "action": dict(action),
                    "hwnd": h,
                    "speaker": spk,
                    "created_ts": now,
                    "created_iso": created_iso,
                    "min_exec_ts": now + 0.4,
                    "deadline_ts": now + 10.0,
                    "tts_seen": False,
                    "wait_tts": False,
                    "message_count": int(emitted_count),
                    "from_auto": bool(job.get("pilot_from_auto")),
                    "from_chat": bool(job.get("pilot_from_chat")),
                    "before_sig": job.get("pilot_before_sig"),
                    "latency_ms": latency_ms,
                    "llm_ms": latency_ms,
                    "tts_repair_ms": tts_repair_ms,
                    "settle_ms": settle_ms,
                    "ttft_ms": ttft_ms,
                }
                self._pilot_last_action = {**action, "speaker": spk, "status": "deferred", "ts": ts, "ts_ms": ts_ms}
                deferred_saved = True
        if deferred_saved:
            self._wake_pilot()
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
            llm_ms=latency_ms,
            tts_repair_ms=tts_repair_ms,
            settle_ms=settle_ms,
            ttft_ms=ttft_ms,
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
                self._recover_settings()
                if self._locked_sid and now >= self._room_retry_at:
                    self._room_retry_at = now + 5.0
                    self._recover_room()
                self._check_viewers()
                self._poll_once()
                wait = self._poll_wait(now)
                # 한 번 찍는 데 오래 걸리는 PC 에서도 숨 돌릴 틈을 둬요.
                next_tick = max(now + wait, time.monotonic() + min(0.1, wait))
            except Exception as exc:
                self._emit_repeating_notice(f"보는 중 오류가 발생했어요: {exc}", "error")

    def _poll_wait(self, now: float) -> float:
        """다음에 살필 때까지 기다릴 초. 새 장면이 멈추면 바로 보낼 수 있을 때만 잠깐 자주 살펴요.

        자주 살피면 짧게 멈춘 장면까지 보내서 요금이 늘어요. 그래서 움직이는 화면도 보내기로 고른 때(moving_sec)만이에요.
        """
        with self._lock:
            waiting = (
                self._running
                and int(self._store.get_config()["moving_sec"]) > 0
                and self._pending
                and not self._paused
                and not self._busy
                and self._cooldown_until - now <= _HURRY_BEFORE_COOLDOWN_SEC
            )
            if not waiting:
                self._hurry_until = None
                return self._poll_interval
            if self._hurry_until is None:
                self._hurry_until = now + _HURRY_MAX_SEC
            return min(_HURRY_POLL_SEC, self._poll_interval) if now < self._hurry_until else self._poll_interval

    def _note_blank_locked(self, sig: Any, is_blank: bool, now: float) -> tuple[str, str] | None:
        """한 가지 색만 오래 찍히면 상태 글을 바꾸고, 감시를 켠 동안 한 번만 알릴 말을 돌려줍니다."""
        if not is_blank:
            self._blank_since = None
            self._blank_text = ""
            return None
        if self._blank_since is None:
            self._blank_since = now
        if now - self._blank_since < _BLANK_NOTICE_SEC:
            return None
        look = "검게만" if default_capture.is_dark(sig) else "한 가지 색으로만"
        self._blank_text = f"화면이 {look} 보여요"
        if self._blank_told:
            return None
        self._blank_told = True
        return f"게임 화면이 {look} 찍혀서 AI에게 보내지 않고 있어요. 게임 설정에서 「테두리 없는 창 모드」로 바꿔 보세요.{default_capture.blank_tip()}", "warn"

    def _poll_once(self) -> None:
        with self._lock:
            if not self._running:
                return
            cfg = self._store.get_config()
            hwnd = self._target_hwnd
            watch_epoch = self._watch_epoch
            paused = self._paused
            prev_status = (self._status, self._status_text)
            capped = self._sent_count >= int(cfg["max_calls"])
            skip_capture = bool(
                not cfg.get("preview_enabled", True)
                and (capped or self._pilot_auto_running or self._pilot_deferred_action is not None or self._pilot_resume_auto_after_pending)
            )

        if not self._capture.is_window_valid(hwnd):
            self._lost_window(hwnd, watch_epoch)
            return
        if not self._selected_window(hwnd):
            return

        try:
            new_title = str(self._capture.get_window_title(hwnd) or "")
        except Exception:
            new_title = ""
        proc_name = self._get_process_name_cached(hwnd)
        if skip_capture or paused:
            tell_limit = False
            with self._lock:
                if not self._running or self._watch_epoch != watch_epoch or self._paused != paused:
                    return
                if capped and not paused and not self._warned_limit and self._sent_count >= int(cfg["max_calls"]):
                    self._warned_limit = tell_limit = True
                if new_title:
                    self._target_title = new_title
                self._sync_watch_mode_locked(cfg, proc=proc_name)
                self._pending = False
                self._refresh_status_locked(cfg)
            if tell_limit:
                self.emit_notice(self._limit_words(), "warn")
            self._broadcast_state_if_changed()
            return
        img = self._selected_frame(hwnd, cfg["max_width"])
        if img is None:
            with self._lock:
                if not self._running or self._watch_epoch != watch_epoch or self._paused:
                    return
                title_changed = bool(new_title and new_title != self._target_title)
                if new_title:
                    self._target_title = new_title
                mode_changed = self._sync_watch_mode_locked(cfg, proc=proc_name)
                if self._capture.is_window_minimized(hwnd):
                    self._refresh_status_locked(cfg, override=("paused" if paused else "watching", "대상 창이 최소화되어 있어요"))
                else:
                    self._refresh_status_locked(cfg, override=("watching", default_capture.window_failed_text() or "화면을 캡처할 수 없어요"))
                changed = (self._status, self._status_text) != prev_status
            if changed or mode_changed or title_changed:
                self.broadcast_state()
            return

        sig = self._capture.frame_signature(img)
        preview_jpeg: bytes | None = None
        if cfg.get("preview_enabled", True):
            preview_jpeg = self._capture.encode_jpeg(img, cfg["jpeg_quality"])

        is_blank = bool(cfg.get("skip_flat", True)) and self._capture.frame_std(sig) < _FLAT_STD_LIMIT

        now = time.monotonic()
        should_enqueue: dict[str, Any] | None = None
        need_encode_for_enqueue = False
        notice_to_emit: tuple[str, str] | None = None

        with self._lock:
            if not self._running or self._paused or self._watch_epoch != watch_epoch:
                return  # 찍는 사이에 멈췄으면 그 화면은 남기지도 보내지도 않아요.
            if new_title:
                self._target_title = new_title
            self._sync_watch_mode_locked(cfg, proc=proc_name)
            if self._preview_allowed and preview_jpeg is not None:
                self._latest_preview = preview_jpeg
            notice_to_emit = self._note_blank_locked(sig, is_blank, now)

            diff_vs_prev = 0.0 if self._prev_sig is None else self._capture.mean_diff(sig, self._prev_sig)
            if self._last_sent_sig is None:
                self._recent_sent_sigs.clear()
            elif not self._recent_sent_sigs or self._recent_sent_sigs[-1] is not self._last_sent_sig:
                default_capture.keep_unseen_spots(self._last_sent_sig, self._recent_sent_sigs)
                self._recent_sent_sigs.append(self._last_sent_sig)
            # 방금 본 화면으로 되돌아온 것(메뉴를 열었다 닫기 등)은 새 장면으로 치지 않습니다.
            # 그대로인 장면은 보통 마지막 한 장만 견주면 돼요.
            diff_vs_last_sent = 100.0
            for i, old in enumerate(reversed(self._recent_sent_sigs)):
                change = self._capture.scene_change(sig, old)
                if not i or change < diff_vs_last_sent:
                    diff_vs_last_sent = change
                if diff_vs_last_sent == 0.0:
                    break
            self._last_diff = round(diff_vs_last_sent, 2)

            pilot_auto = bool(
                self._pilot_auto_running
                or self._pilot_deferred_action is not None
                or self._pilot_resume_auto_after_pending
            )
            if not self._pending:
                self._pending_since = None  # 앞 장면을 기다리던 때가 새 장면에 이어지지 않게 해요.
            changed_scene = diff_vs_last_sent >= float(cfg["threshold"])
            if pilot_auto:
                self._pending = False
            elif changed_scene:
                self._pending = True

            if self._stable_since is not None and diff_vs_prev < _STABILITY_DIFF_LIMIT:
                # 자주 살피면 천천히 움직이는 화면도 바로 앞과는 비슷해요. 멈춘 것으로 보기 시작한 때와도 견줘요.
                ticks = max(1.0, (now - self._stable_since) / self._poll_interval)
                if self._capture.mean_diff(sig, self._stable_sig) >= _STABILITY_DIFF_LIMIT * ticks:
                    self._stable_since = None
            if diff_vs_prev >= _STABILITY_DIFF_LIMIT:
                self._stable_since = None
            elif self._stable_since is None:
                self._stable_since = now
                self._stable_sig = sig

            stable_elapsed = (now - self._stable_since) if self._stable_since is not None else 0.0
            cooldown_left = max(0.0, self._cooldown_until - now)
            if not self._pending:
                self._pending_since = None
            elif self._pending_since is None or is_blank:
                self._pending_since = now  # 로딩 · 암전은 기다린 시간으로 치지 않아요.
            need_still = float(cfg["stability_sec"])
            if self._hurry_until is not None:
                need_still = max(need_still, min(1.0, self._poll_interval))  # 자주 살필 때도 적어도 앞의 1초와는 견줘요.
            settled = stable_elapsed >= need_still
            # 달리기 · 액션 · 영상처럼 끝내 안 멈추는 화면은 정해 둔 간격(moving_sec)마다 움직이는 채로 한 장만 보내요. 요금이 말없이 늘지 않게 드물게 가요.
            moving_sec = int(cfg["moving_sec"])
            keeps_moving = (
                not settled
                and moving_sec > 0
                and self._pending_since is not None
                and now - self._pending_since >= max(moving_sec, float(cfg["cooldown_sec"]), _MOVING_MIN_SEC) + float(cfg["stability_sec"])
            )

            # 같은 장면으로 돌아오면 기다리던 전송도 거둬요. 달리는 동안 잠깐 스친 건 간격을 다시 세지 않아요.
            if not changed_scene and (settled or not moving_sec):
                self._pending = False
                self._pending_since = None
            if self._pending and changed_scene and (settled or keeps_moving) and cooldown_left == 0.0 and not self._busy and not paused and not pilot_auto:
                if self._sent_count >= int(cfg["max_calls"]):
                    self._pending = False
                    if not self._warned_limit:
                        self._warned_limit = True
                        notice_to_emit = (f"설정한 최대 호출 횟수에 도달해 자동 보기를 멈췄어요. 초기화 버튼으로 계속할 수 있어요. {self.spent_text()}".rstrip(), "warn")
                elif is_blank:
                    self._pending = False
                else:
                    stopped = self._store.key_stop(cfg["provider"])
                    if stopped or not self._store.has_credentials(cfg["provider"]):
                        self._pending = False
                        if not self._warned_no_key:
                            self._warned_no_key = True
                            notice_to_emit = (
                                self._no_key_words(cfg)
                                if stopped
                                else "인증 정보(API 키 또는 서비스 계정)가 없어 자동 전송을 건너뛰었어요. 설정에서 먼저 저장해 주세요.",
                                "warn",
                            )
                    else:
                        if preview_jpeg is None:
                            need_encode_for_enqueue = True
                        _, wm_auto = self._resolve_watch_mode_locked(cfg, pilot_active=False, proc=proc_name)
                        if wm_auto == "video":
                            auto_prompt = "The video screen just changed and settled. React naturally to what is currently visible on screen!"
                        elif wm_auto == "general":
                            auto_prompt = "The screen just changed and settled. React naturally to what is currently visible on screen!"
                        else:
                            auto_prompt = "The game screen just changed and settled. React naturally to what is currently on screen!"
                        if keeps_moving:
                            auto_prompt = auto_prompt.replace("just changed and settled", "keeps moving (this is one moment of it)")
                        prev_auto_sent_sig = self._last_sent_sig
                        self._last_sent_sig = sig
                        asked_at = self._pending_since
                        self._pending = False
                        self._pending_since = None
                        self._busy = True
                        should_enqueue = {
                            "asked_at": asked_at,
                            "trigger": "auto",
                            "cancel_epoch": self._gen_cancel_epoch,
                            "watch_epoch": watch_epoch,
                            "user_text": auto_prompt,
                            "image_jpeg": preview_jpeg,
                            "cfg": cfg,
                            "session_id": self._active_session_id,
                            "session_epoch": self._session_epoch,
                        }

            self._prev_sig = sig
            self._refresh_status_locked(cfg)

        if should_enqueue is not None and need_encode_for_enqueue:
            try:
                should_enqueue["image_jpeg"] = self._capture.encode_jpeg(img, cfg["jpeg_quality"])
            except Exception:
                should_enqueue = None
                with self._lock:
                    if self._last_sent_sig is sig:
                        self._last_sent_sig = prev_auto_sent_sig
                    self._busy = not self._job_queue.empty()
                    self._refresh_status_locked(cfg)

        if should_enqueue is not None and not self._enqueue_job(should_enqueue):
            with self._lock:
                if self._last_sent_sig is sig:
                    self._last_sent_sig = prev_auto_sent_sig
                self._busy = False
                self._refresh_status_locked(cfg)

        if notice_to_emit is not None:
            self.emit_notice(notice_to_emit[0], notice_to_emit[1])

        self._broadcast_state_if_changed()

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
            except Exception as exc:
                self._emit_repeating_notice(f"AI 작업 처리 중 오류가 발생했어요: {exc}", "error")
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
        should_cancel: Any = None,
    ) -> dict[int, str]:
        """누락되거나 언어가 틀린 tts 줄만 텍스트 전용 1회 호출로 일괄 번역합니다."""
        if not items:
            return {}
        if callable(should_cancel) and should_cancel():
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
        sub_cfg = dict(cfg)
        if not str(sub_cfg.get("reasoning_effort") or "").strip():
            sub_cfg["reasoning_effort"] = "low"
        kwargs: dict[str, Any] = {
            "cfg": sub_cfg,
            "api_key": api_key,
            "system_prompt": sys_prompt,
            "history": [],
            "user_text": user_text,
            "image_jpeg": None,
            "max_tokens": 2048,
            "timeout": 45,
            "json_mode": True,
            "max_retries": 1,
            "openai_response_format": _OPENAI_TTS_REPAIR_SCHEMA,
            "gemini_response_schema": _GEMINI_TTS_REPAIR_SCHEMA,
        }
        if cfg.get("provider") == "vertex_sa":
            kwargs["vertex_sa"] = vertex_sa
            kwargs["vertex_proxy_key"] = vertex_proxy_key
        if callable(should_cancel) and _accepts_param(self._llm.call_llm, "should_cancel"):
            kwargs["should_cancel"] = should_cancel
        with self._lock:
            # 부르는 본 요청(아직 안 센 1건)까지 더해 한도를 넘으면 보정을 건너뜁니다.
            if self._sent_count + 1 >= int(cfg.get("max_calls", 60)):
                return {}
            self._sent_count += 1
        uncount = self._add_usage_log(kwargs, "tts_repair")
        try:
            raw = self._call_llm(**kwargs)
        except Exception:
            uncount()
            return {}
        translated = _parse_tts_repair_list(raw, len(items))
        if not translated:
            return {}
        out: dict[int, str] = {}
        for (orig_idx, _, _), val in zip(items, translated):
            out[orig_idx] = default_llm.redact(val, secrets).strip()[:600]
        return out

    def _detach_screen_locked(self, job: dict[str, Any]) -> None:
        """줄 서 있던 요청에서 화면을 떼고 글만 남깁니다."""
        job["image_jpeg"] = None
        for attached, none in _SCREEN_NOTES:
            job["user_text"] = str(job.get("user_text") or "").replace(attached, none)
        if job.get("trigger") != "user":
            return
        for m in self._messages:
            if m.get("id") == job.get("exclude_msg_id") and m.get("has_image"):
                m["has_image"] = False
                self._save_or_tell_locked("대화를 저장하지 못했어요.")
        self._emit_repeating_notice("그사이 보기를 멈추거나 창을 바꿔 화면 없이 글만 보냈어요.", "info")

    def _process_job(self, job: dict[str, Any]) -> None:
        cfg: dict[str, Any] = {}
        secrets: list[str] = []
        is_pilot = bool(job.get("pilot"))
        draft_turn_id = ""
        delta_emitted = False
        delta_cleared = False

        def _clear_draft_once() -> None:
            nonlocal delta_cleared
            if delta_emitted and not delta_cleared and draft_turn_id:
                delta_cleared = True
                try:
                    self._broadcast("message_draft_clear", {"turn_id": draft_turn_id}, origin=job.get("session_id"))
                except Exception:
                    pass

        try:
            exclude_id = job.get("exclude_msg_id")
            job_sid = job.get("session_id")
            job_session_epoch = job.get("session_epoch")
            job_cancel_epoch = job.setdefault("cancel_epoch", self._gen_cancel_epoch)
            self._store.wait_for_key()
            valid_frame = not job.get("image_jpeg") or self._selected_window(self._target_hwnd, job.get("watch_epoch"))
            cfg, api_key, vertex_sa, vertex_proxy_key = self._store.connection()
            provider = cfg["provider"]
            secrets = list(self._store.get_all_secrets())
            if api_key and api_key not in secrets:
                secrets.append(api_key)

            with self._lock:
                if (
                    (job_sid is not None and job_sid != self._active_session_id)
                    or (job_session_epoch is not None and job_session_epoch != self._session_epoch)
                    or (job_cancel_epoch is not None and job_cancel_epoch != self._gen_cancel_epoch)
                ):
                    return
                same_watch = valid_frame and job.get("watch_epoch", self._watch_epoch) == self._watch_epoch
                if is_pilot and (self._paused or not same_watch or job.get("pilot_epoch") != self._pilot_epoch):
                    return
                if job.get("image_jpeg") and not is_pilot and (not same_watch or self._screen_off_reason_locked()):
                    # 줄 서 있는 사이 감시를 끄거나 일시정지했거나 다른 창으로 바꿨어요. 화면이 목적이던 요청은 그만두고, 채팅은 글만 보냅니다.
                    trigger = str(job.get("trigger") or "")
                    # 일시정지 중의 다시 말하기는 이미 보냈던 그림을 다시 쓰는 것이라 그대로 둬요.
                    if not (same_watch and self._running and job.get("image_resent")):
                        if trigger in ("auto", "manual") or (trigger == "regenerate" and exclude_id is None):
                            return
                        self._detach_screen_locked(job)
                if self._sent_count >= int(cfg.get("max_calls", 60)):
                    # 한도가 하나 남았을 때 거의 동시에 들어온 요청은 앞의 것만 보내요.
                    self.emit_notice(self._limit_words(), "warn")
                    return
                self._busy = True
                self._in_job = True
                self._job_idle_event.clear()
                start_sid = self._active_session_id
                start_session_epoch = self._session_epoch
                start_cancel_epoch = job_cancel_epoch if job_cancel_epoch is not None else self._gen_cancel_epoch
                job_img = job.get("image_jpeg")
                self._job_screen = bool(job_img)
                self._job_pilot = is_pilot
                job_session_author_note = self._session_author_note
                self._refresh_status_locked(cfg)
                system_prompt = self._build_prompt_locked(pilot_mode=is_pilot)
                _, screen_watch_mode = self._resolve_watch_mode_locked(cfg, pilot_active=is_pilot)
                job_source_mode = screen_watch_mode if screen_watch_mode in ("game", "video", "general") else ""
                h_snap = int(self._target_hwnd or self._pilot_hwnd or 0)
                job_source_process = (
                    str(self._proc_name_cache_val or "").strip().lower()[:80]
                    if (h_snap and self._proc_name_cache_hwnd == h_snap)
                    else ""
                )
                screen_title = self._target_title
                default_speaker = self._default_speaker_locked(pilot_mode=is_pilot)
                max_hist = int(cfg.get("max_history", 10))
                hist_src = [
                    m
                    for m in self._messages
                    if m.get("role") in ("user", "assistant") and m.get("id") != exclude_id
                    and not ((is_pilot or not cfg.get("livechat_enabled")) and m.get("outside"))
                ]
                smap = _sticker_name_map(cfg)
                raw_hist = hist_src[-max_hist:] if max_hist > 0 else []
                history = [
                    {**m, "text": render_stickers_for_llm(_clip_for_history(str(m.get("text") or "")), smap)}
                    for m in raw_hist
                ]
            self.broadcast_state()

            tts_enabled = bool(cfg.get("tts_enabled", False))
            tts_lang = str(cfg.get("tts_lang") or "same").strip().lower()
            output_lang = str(cfg.get("output_lang") or "ko").strip().lower()
            tts_required = tts_enabled and tts_lang in ("ja", "ko", "en") and output_lang != tts_lang

            raw_user_text = str(job.get("user_text") or "")
            prefix_parts: list[str] = []
            author_note = job_session_author_note.strip() or str(cfg.get("author_note") or "").strip()
            if author_note:
                prefix_parts.append(
                    "[Author's Note / Current Scenario — follow this closely in tone and premise:\n"
                    f"{author_note}\n"
                    "]"
                )
            screen_ctx = _format_screen_context(screen_watch_mode, screen_title, is_pilot=is_pilot)
            if screen_ctx:
                prefix_parts.append(screen_ctx)
            outside = False
            if not is_pilot:  # 대리 플레이가 바깥 글(방송 채팅 등)에 휘둘리지 않게, 기능이 붙이는 글은 넣지 않아요.
                by_screen = job.get("trigger") in ("auto", "manual") or (job.get("trigger") == "regenerate" and exclude_id is None)
                notes, outside = features.prompt_notes_from(cfg, "watch" if by_screen else "chat")
                if notes:
                    prefix_parts.append(notes)
            if prefix_parts:
                raw_user_text = "\n\n".join(prefix_parts) + f"\n\n{raw_user_text}"

            # 스티커 오부착(다른 화자 전용/라벨 포함) 및 직전 메시지 연속 중복 필터 상태를 스트리밍/완료 경로에서 공유
            stickers_by_id: dict[str, dict[str, str]] = {}
            known_speakers: set[str] = set()
            for st_item in cfg.get("stickers") or []:
                if isinstance(st_item, dict) and st_item.get("id"):
                    st_id = str(st_item["id"]).strip().lower()
                    st_spk = card_loader.clean_speaker_label(str(st_item.get("speaker") or "")) if str(st_item.get("speaker") or "").strip() else ""
                    st_name = str(st_item.get("name") or "").strip()
                    stickers_by_id[st_id] = {"name": st_name, "speaker": st_spk}
                    if len(st_spk) >= 2:
                        known_speakers.add(st_spk)
            last_sticker_ids: set[str] = set()
            with self._lock:
                if self._card:
                    for ce in self._card.get("entries") or []:
                        if isinstance(ce, dict) and ce.get("is_character") and ce.get("title"):
                            cn = card_loader.clean_speaker_label(str(ce["title"]))
                            if len(cn) >= 2:
                                known_speakers.add(cn)
                for prev_m in reversed(self._messages):
                    if prev_m.get("role") == "assistant":
                        last_sticker_ids = {m.group(1).lower() for m in _STICKER_TOKEN_RE.finditer(str(prev_m.get("text") or ""))}
                        break

            def _prepare_one_item(item: dict[str, Any]) -> tuple[str, str, str] | None:
                nonlocal last_sticker_ids
                raw_spk = str(item.get("speaker") or default_speaker).strip() or default_speaker
                spk = default_llm.redact(card_loader.clean_speaker_label(raw_spk), secrets)
                txt = default_llm.redact(str(item.get("text") or "").strip(), secrets)
                if not txt:
                    return None
                if "[sticker:" in txt:
                    spk_low = spk.strip().lower()
                    other_spks = [
                        ks.lower()
                        for ks in known_speakers
                        if ks.lower() != spk_low and ks.lower() not in spk_low and len(ks) >= 2
                    ]
                    cur_kept_ids: set[str] = set()

                    def _filter_sticker(m: re.Match[str]) -> str:
                        sid = m.group(1).lower()
                        if sid in last_sticker_ids or sid in cur_kept_ids:
                            return ""
                        meta = stickers_by_id.get(sid)
                        if meta is not None:
                            m_spk = meta["speaker"].strip().lower()
                            if m_spk and spk_low and m_spk != spk_low:
                                return ""
                            m_name_low = meta["name"].lower()
                            if m_name_low and (len(spk_low) < 2 or spk_low not in m_name_low):
                                if any(os_name in m_name_low for os_name in other_spks):
                                    return ""
                        cur_kept_ids.add(sid)
                        return m.group(0)

                    txt = re.sub(r"[ \t]{2,}", " ", _STICKER_TOKEN_RE.sub(_filter_sticker, txt)).strip()
                    if not txt:
                        return None
                    last_sticker_ids = cur_kept_ids
                else:
                    last_sticker_ids = set()
                tts_txt = default_llm.redact(str(item.get("tts") or "").strip(), secrets)[:600]
                return (spk, txt, tts_txt)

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
            sig_llm_params: Any = None
            has_llm_var_kw = False
            try:
                sig_llm = inspect.signature(self._llm.call_llm)
                sig_llm_params = sig_llm.parameters
                has_llm_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig_llm_params.values())
            except (TypeError, ValueError):
                sig_llm_params = None
            if is_pilot:
                pilot_re = str(cfg.get("pilot_reasoning_effort") or "").strip().lower()
                if pilot_re in ("none", "minimal", "low", "medium", "high"):
                    pilot_call_cfg = dict(cfg)
                    pilot_call_cfg["reasoning_effort"] = pilot_re
                    call_kwargs["cfg"] = pilot_call_cfg
                call_kwargs["pilot_enabled"] = True
                extra_pilot_kw = {
                    "pilot_confirm_choices": bool(cfg.get("pilot_confirm_choices", False)),
                    "pilot_read_mode": str(cfg.get("pilot_read_mode") or "summary"),
                }
                if sig_llm_params is None:
                    call_kwargs.update(extra_pilot_kw)
                else:
                    for ek, ev in extra_pilot_kw.items():
                        if has_llm_var_kw or ek in sig_llm_params:
                            call_kwargs[ek] = ev
            if provider == "vertex_sa":
                call_kwargs["vertex_sa"] = vertex_sa
                call_kwargs["vertex_proxy_key"] = vertex_proxy_key
            emitted_count = 0
            speakable_count = 0
            lead_speakable = False
            lead_tts_chars = 0
            total_tts_chars = 0
            turn_id = ""
            tts_repair_ms: int | None = None
            ttft_ms: int | None = None
            pipeline_stale = False
            stream_cancelled = False
            streamed_parsed_count = 0
            streamed_records: list[list[Any]] = []
            already_emitted_lead = False
            lead_emitted_ts = 0.0
            delta_last_ts = 0.0
            delta_last_len: dict[int, int] = {}
            t_llm_start = time.monotonic()

            def _ensure_draft_turn_id_locked() -> str:
                nonlocal turn_id, draft_turn_id
                if is_pilot:
                    if not turn_id:
                        self._pilot_turn_seq += 1
                        turn_id = f"pt_{self._pilot_turn_seq}"
                        self._pilot_active_turn_id = turn_id
                    draft_turn_id = turn_id
                elif not draft_turn_id:
                    self._stream_turn_seq += 1
                    draft_turn_id = f"st_{self._stream_turn_seq}"
                return draft_turn_id

            def _on_text_delta(msg_idx: int, speaker_so_far: str, text_so_far: str) -> None:
                nonlocal delta_last_ts, delta_emitted
                if not text_so_far:
                    return
                if _should_cancel_stream():
                    return
                now_d = time.monotonic()
                is_first_for_idx = msg_idx not in delta_last_len
                prev_len = delta_last_len.get(msg_idx, 0)
                if (not is_first_for_idx) and (now_d - delta_last_ts) < 0.08 and (len(text_so_far) - prev_len) < 12:
                    return
                with self._lock:
                    if _should_cancel_stream():
                        return
                    dtid = _ensure_draft_turn_id_locked()
                spk_clean = (
                    default_llm.redact(card_loader.clean_speaker_label(speaker_so_far), secrets)
                    if speaker_so_far
                    else ""
                )
                txt_clean = default_llm.redact(text_so_far, secrets)
                delta_last_ts = now_d
                delta_last_len[msg_idx] = len(text_so_far)
                delta_emitted = True
                # 원시 배열 인덱스 대신 확정 인덱스(앞선 객체는 같은 스레드에서 이미 확정/드롭 처리됨)를 써서
                # 스티커 필터·빈 텍스트로 드롭된 항목이 있어도 확정 메시지의 msg_idx/pilot_msg_idx와 맞춥니다.
                draft_idx = len(streamed_records)
                with self._lock:
                    if not _should_cancel_stream():
                        self._broadcast(
                            "message_delta",
                            {"turn_id": dtid, "msg_idx": int(draft_idx), "speaker": spk_clean, "text": txt_clean},
                            origin=start_sid,
                        )

            def _should_cancel_stream() -> bool:
                nonlocal stream_cancelled, pipeline_stale
                if stream_cancelled or self._shutdown_event.is_set():
                    stream_cancelled = True
                    return True
                with self._lock:
                    if (
                        self._active_session_id != start_sid
                        or self._session_epoch != start_session_epoch
                        or self._gen_cancel_epoch != start_cancel_epoch
                    ):
                        stream_cancelled = True
                        return True
                    if (job.get("trigger") in ("auto", "manual") or (job.get("trigger") == "regenerate" and exclude_id is None)) and (
                        (self._paused and not (job.get("image_resent") and self._running))
                        or job.get("watch_epoch", self._watch_epoch) != self._watch_epoch
                    ):
                        stream_cancelled = True
                        return True
                    if is_pilot and self._is_pilot_job_stale_locked(job, self._store.get_config()):
                        stream_cancelled = True
                        if bool(job.get("pilot_pipeline")):
                            pipeline_stale = True
                        return True
                    if outside:
                        live_cfg = self._store.get_config()
                        if not live_cfg.get("livechat_enabled") or any(
                            cfg.get(k) != live_cfg.get(k) for k in ("livechat_platform", "livechat_private_channel", "pilot_enabled")
                        ):
                            stream_cancelled = True
                            return True
                return False

            def _on_stream_message(raw_msg: Any) -> None:
                nonlocal ttft_ms, streamed_parsed_count, turn_id, already_emitted_lead, lead_emitted_ts
                nonlocal stream_cancelled, pipeline_stale
                if not isinstance(raw_msg, dict):
                    return
                if ttft_ms is None:
                    ttft_ms = int(round(max(0.0, time.monotonic() - t_llm_start) * 1000))
                if _should_cancel_stream():
                    return
                try:
                    one_parsed = self._llm.parse_llm_messages(
                        json.dumps({"messages": [raw_msg]}, ensure_ascii=False),
                        default_speaker=default_speaker,
                    )
                except Exception:
                    one_parsed = []
                if not one_parsed:
                    return
                streamed_parsed_count += 1
                prep = _prepare_one_item(one_parsed[0])
                if prep is None:
                    return
                spk, txt, tts_txt = prep
                msg_obj: dict[str, Any] | None = None
                cur_m_idx = len(streamed_records)
                now_emit = time.monotonic()
                with self._lock:
                    if _should_cancel_stream():
                        return
                    same_s = self._active_session_id == start_sid and self._session_epoch == start_session_epoch
                    if not same_s:
                        self._save_active_session_locked(
                            expected_sid=start_sid,
                            source_mode_override=job_source_mode or None,
                            source_process_override=job_source_process if job_source_mode else None,
                        )
                        stream_cancelled = True
                        return
                    if is_pilot and self._is_pilot_job_stale_locked(job, self._store.get_config()):
                        stream_cancelled = True
                        if bool(job.get("pilot_pipeline")):
                            pipeline_stale = True
                        return
                    if is_pilot and not turn_id:
                        _ensure_draft_turn_id_locked()
                    msg_obj = self._append_message_locked(
                        role="assistant",
                        speaker=spk,
                        text=txt,
                        has_image=False,
                        trigger=str(job.get("trigger") or ""),
                        tts=tts_txt,
                        pilot_turn_id=turn_id if is_pilot else "",
                        pilot_msg_idx=cur_m_idx if is_pilot else None,
                        trim=False,
                        outside=outside,
                        turn=job.setdefault("turn", self._next_msg_id),
                        screen=job.get("trigger") in ("auto", "manual") or bool(job.get("screen_again")),
                    )
                    self._pilot_last_emitted_ts = now_emit
                    self._save_soon_locked(job_source_mode or None, job_source_process if job_source_mode else None)
                if msg_obj is not None:
                    job["got_lines"] = True
                    job.setdefault("first_line_at", time.monotonic())
                    streamed_records.append([msg_obj, spk, txt, tts_txt])
                    if is_pilot and cur_m_idx == 0:
                        already_emitted_lead = True
                        lead_emitted_ts = now_emit
                    if (not is_pilot) and draft_turn_id:
                        self._broadcast("message", {**msg_obj, "turn_id": draft_turn_id, "msg_idx": cur_m_idx}, origin=start_sid)
                    else:
                        self._broadcast("message", msg_obj, origin=start_sid)

            stream_enabled = bool(cfg.get("stream_enabled", True))
            if stream_enabled and sig_llm_params is not None and (
                has_llm_var_kw or {"stream", "on_message", "should_cancel"}.issubset(sig_llm_params.keys())
            ):
                call_kwargs["stream"] = True
                call_kwargs["on_message"] = _on_stream_message
                call_kwargs["should_cancel"] = _should_cancel_stream
                if has_llm_var_kw or "on_text_delta" in sig_llm_params:
                    call_kwargs["on_text_delta"] = _on_text_delta
            elif sig_llm_params is not None and (has_llm_var_kw or "should_cancel" in sig_llm_params):
                call_kwargs["should_cancel"] = _should_cancel_stream

            if _accepts_param(self._llm.call_llm, "on_warning"):
                call_kwargs["on_warning"] = self._emit_repeating_notice
            job["uncount"] = self._add_usage_log(call_kwargs, str(job.get("trigger") or ""))

            t_llm_start = job["ai_at"] = time.monotonic()
            # 늦게 와도 되는 것은 사용자가 말을 건 답뿐이에요. 화면 반응 · 대리 플레이는 늘 보통 값으로 바로 받아요.
            is_chat = not is_pilot and exclude_id is not None and job.get("trigger") in ("user", "regenerate")
            chat_way = str(job.get("way") or cfg.get("speed_chat") or "") if is_chat else ""
            skipped = False

            def _before_screen(request: dict[str, Any]) -> bool:
                """연결을 기다리는 사이 멈추거나 다른 창으로 바꾼 경우에도 옛 화면은 보내지 않아요."""
                nonlocal skipped
                same_target = not job.get("image_jpeg") or self._selected_window(self._target_hwnd, job.get("watch_epoch"))
                with self._lock:
                    if _should_cancel_stream() or (not same_target and not is_chat):
                        skipped = True
                        return False
                    if is_chat and job.get("image_jpeg") and (
                        not same_target or job.get("watch_epoch") != self._watch_epoch
                        or (self._screen_off_reason_locked() and not (self._running and job.get("image_resent")))
                    ):
                        self._detach_screen_locked(job)
                        self._job_screen = False
                        call_kwargs["image_jpeg"] = None
                        for attached, none in _SCREEN_NOTES:
                            call_kwargs["user_text"] = call_kwargs["user_text"].replace(attached, none)
                    if not job.get("image_jpeg"):
                        request["image_jpeg"] = None
                        request["user_text"] = call_kwargs["user_text"]
                    else:
                        self._latest_send_jpeg = bytes(job["image_jpeg"])
                return True

            if job_img:
                call_kwargs["_before_screen"] = _before_screen
            raw = self._call_at_speed("chat", chat_way, call_kwargs)
            if skipped:
                job["uncount"]()
                return
            latency_ms = int(round((time.monotonic() - t_llm_start) * 1000))
            if stream_cancelled or _should_cancel_stream():
                need_cancel_broadcast = False
                with self._lock:
                    if not (self._active_session_id == start_sid and self._session_epoch == start_session_epoch) and job_source_mode:
                        self._save_active_session_locked(
                            expected_sid=start_sid,
                            source_mode_override=job_source_mode,
                            source_process_override=job_source_process,
                        )
                    if is_pilot and not pipeline_stale and not self._shutdown_event.is_set():
                        spk_cancel = str(job.get("pilot_speaker") or self._default_speaker_locked(pilot_mode=True))
                        self._pilot_last_action = {
                            "type": "wait",
                            "speaker": spk_cancel,
                            "reason": "중단되어 취소됨",
                            "status": "cancelled",
                            "ts": datetime.now().strftime("%H:%M:%S"),
                            "ts_ms": int(time.time() * 1000),
                        }
                        need_cancel_broadcast = True
                    self._sent_count += 1
                    self._cooldown_until = time.monotonic() + float(cfg.get("cooldown_sec", 20))
                if need_cancel_broadcast:
                    self.broadcast_state()
                _clear_draft_once()
                return
            self._note_reaction_time(job, t_llm_start)
            job["ai_at"] = None
            with self._lock:
                self._consec_failures = 0
            parsed = self._llm.parse_llm_messages(raw, default_speaker=default_speaker)
            remaining_parsed = parsed[streamed_parsed_count:] if streamed_parsed_count < len(parsed) else []
            if not streamed_records and not remaining_parsed:
                is_empty_list = False
                try:
                    raw_obj = json.loads(re.sub(r"^```(?:json)?|```$", "", str(raw or "").strip(), flags=re.IGNORECASE).strip())
                    if isinstance(raw_obj, dict) and raw_obj.get("messages") == []:
                        is_empty_list = True
                except Exception:
                    pass
                if is_empty_list:
                    self.emit_notice("AI가 이번 장면에는 할 말이 없다고 응답했어요(빈 목록).", "info")
                elif default_llm._is_unfinished_json(str(raw or "")) and not str(raw).rstrip("` \r\n").endswith("}"):
                    self.emit_notice("대사가 오기 전에 답이 끊겨 보여 드릴 말이 없어요. 한 번 더 불러 주세요.", "warn")
                else:
                    self.emit_notice("AI가 빈 응답을 반환했어요 (응답 형식을 해석하지 못함).", "warn")
                with self._lock:
                    self._sent_count += 1
                    self._cooldown_until = time.monotonic() + float(cfg.get("cooldown_sec", 20))
            else:
                remaining_prepared: list[tuple[str, str, str]] = []
                for item in remaining_parsed:
                    prep = _prepare_one_item(item)
                    if prep is not None:
                        remaining_prepared.append(prep)

                if is_pilot and bool(job.get("pilot_pipeline")):
                    with self._lock:
                        if self._is_pilot_job_stale_locked(job, self._store.get_config()):
                            pipeline_stale = True

                tts_repair_warn = False
                updated_stream_events: list[dict[str, Any]] = []
                stream_tts_dirty = False
                if tts_required and (streamed_records or remaining_prepared) and not pipeline_stale:
                    combined_need: list[tuple[str, int, str, str]] = []
                    for si, rec in enumerate(streamed_records):
                        if _needs_tts_repair(rec[2], rec[3], tts_lang, output_lang):
                            combined_need.append(("s", si, rec[1], rec[2]))
                    for ri, (spk, txt, tts_txt) in enumerate(remaining_prepared):
                        if _needs_tts_repair(txt, tts_txt, tts_lang, output_lang):
                            combined_need.append(("r", ri, spk, txt))
                    if combined_need and not _should_cancel_stream():
                        need_items = [(i, spk, txt) for i, (_, _, spk, txt) in enumerate(combined_need)]
                        t_rep_start = time.monotonic()
                        repaired = self._repair_missing_tts(
                            cfg,
                            api_key,
                            vertex_sa,
                            vertex_proxy_key,
                            need_items,
                            tts_lang,
                            secrets,
                            should_cancel=_should_cancel_stream,
                        )
                        tts_repair_ms = int(round((time.monotonic() - t_rep_start) * 1000))
                        for i, (kind, orig_i, spk, txt) in enumerate(combined_need):
                            cand = repaired.get(i, "")
                            if kind == "s":
                                old_tts = streamed_records[orig_i][3]
                                if cand and not _needs_tts_repair(txt, cand, tts_lang, output_lang):
                                    new_tts = cand
                                else:
                                    tts_repair_warn = True
                                    new_tts = "" if _needs_tts_repair(txt, old_tts, tts_lang, output_lang) else old_tts
                                if new_tts != old_tts:
                                    streamed_records[orig_i][3] = new_tts
                                    stream_tts_dirty = True
                            else:
                                _, _, old_tts = remaining_prepared[orig_i]
                                if cand and not _needs_tts_repair(txt, cand, tts_lang, output_lang):
                                    remaining_prepared[orig_i] = (spk, txt, cand)
                                else:
                                    tts_repair_warn = True
                                    if _needs_tts_repair(txt, old_tts, tts_lang, output_lang):
                                        remaining_prepared[orig_i] = (spk, txt, "")

                new_msgs: list[dict[str, Any]] = []
                with self._lock:
                    if _should_cancel_stream():
                        # 답이 온 뒤의 취소도 호출 수에는 넣되 대화와 조작에 반영하지 않아요.
                        self._sent_count += 1
                        return
                    same_session = (
                        self._active_session_id == start_sid
                        and self._session_epoch == start_session_epoch
                    )
                    if is_pilot and bool(job.get("pilot_pipeline")) and self._is_pilot_job_stale_locked(job, self._store.get_config()):
                        pipeline_stale = True
                    if same_session and not pipeline_stale:
                        if stream_tts_dirty:
                            msg_by_id = {m.get("id"): m for m in self._messages}
                            for rec in streamed_records:
                                mid = rec[0].get("id")
                                target_m = msg_by_id.get(mid)
                                if target_m is not None and target_m.get("tts") != rec[3]:
                                    target_m["tts"] = rec[3]
                                    updated_stream_events.append({"id": mid, "tts": rec[3]})
                        if is_pilot and remaining_prepared and not turn_id:
                            self._pilot_turn_seq += 1
                            turn_id = f"pt_{self._pilot_turn_seq}"
                            self._pilot_active_turn_id = turn_id
                        base_idx = len(streamed_records)
                        for r_idx, (spk, txt, tts_txt) in enumerate(remaining_prepared):
                            new_msgs.append(
                                self._append_message_locked(
                                    role="assistant",
                                    speaker=spk,
                                    text=txt,
                                    has_image=False,
                                    trigger=str(job.get("trigger") or ""),
                                    tts=tts_txt,
                                    pilot_turn_id=turn_id if is_pilot else "",
                                    pilot_msg_idx=(base_idx + r_idx) if is_pilot else None,
                                    trim=False,
                                    outside=outside,
                                    turn=job.setdefault("turn", self._next_msg_id),
                                    screen=job.get("trigger") in ("auto", "manual") or bool(job.get("screen_again")),
                                )
                            )
                    elif not same_session and (streamed_records or remaining_prepared) and job_source_mode:
                        self._save_active_session_locked(
                            expected_sid=start_sid,
                            source_mode_override=job_source_mode,
                            source_process_override=job_source_process,
                        )
                    self._sent_count += 1
                    self._cooldown_until = time.monotonic() + float(cfg.get("cooldown_sec", 20))
                    if streamed_records or new_msgs:
                        trig = str(job.get("trigger") or "")
                        if trig in ("auto", "user", "pilot", "pilot_auto", "manual", "regenerate"):
                            self._last_commented_ts = time.monotonic()
                            if job.get("pilot_before_sig") is not None:
                                self._last_commented_sig = job.get("pilot_before_sig")
                            elif self._last_sent_sig is not None:
                                self._last_commented_sig = self._last_sent_sig
                    if same_session and (new_msgs or updated_stream_events):
                        self._save_soon_locked(job_source_mode or None, job_source_process if job_source_mode else None)
                all_emitted_tuples = [(rec[1], rec[2], rec[3]) for rec in streamed_records] + (
                    remaining_prepared if new_msgs else []
                )
                if is_pilot and all_emitted_tuples:
                    vmap = cfg.get("tts_voice_map") or {}
                    for m_idx, (spk, txt, tts_txt) in enumerate(all_emitted_tuples):
                        v_entry = vmap.get(spk) if (isinstance(vmap, dict) and spk in vmap) else None
                        if v_entry is None and hasattr(self._store, "get_tts_voice"):
                            try:
                                v_entry = self._store.get_tts_voice(spk)
                            except Exception:
                                v_entry = None
                        if isinstance(v_entry, dict) and bool(v_entry.get("muted", False)):
                            continue
                        spoken_raw = tts_txt if tts_required else (tts_txt or txt)
                        clean_spoken = tts_mod.strip_text_for_tts(spoken_raw)
                        if clean_spoken:
                            speakable_count += 1
                            total_tts_chars += len(clean_spoken)
                            if m_idx == 0:
                                lead_speakable = True
                                lead_tts_chars = len(clean_spoken)
                if tts_repair_warn:
                    self.emit_notice("일부 대사의 TTS 전용 번역이 비어 있어 보정을 건너뛰었어요.", "warn")
                emitted_count = len(streamed_records) + len(new_msgs)
                job["regen_done"] = emitted_count > 0
                if new_msgs:
                    with self._lock:
                        self._pilot_last_emitted_ts = time.monotonic()
                for upd_ev in updated_stream_events:
                    self._broadcast("message_updated", upd_ev, origin=start_sid)
                for r_idx, m in enumerate(new_msgs):
                    if (not is_pilot) and draft_turn_id:
                        self._broadcast("message", {**m, "turn_id": draft_turn_id, "msg_idx": len(streamed_records) + r_idx}, origin=start_sid)
                    else:
                        self._broadcast("message", m, origin=start_sid)
                _clear_draft_once()
                if (streamed_records or new_msgs) and not self._shutdown_event.is_set():
                    cur_cfg_sum = self._store.get_config()
                    if cur_cfg_sum.get("memory_enabled", True) and self._store.has_credentials(cur_cfg_sum["provider"]):
                        mem_interval = int(cur_cfg_sum.get("memory_interval", 20))
                        m_hist = int(cur_cfg_sum.get("max_history", 10))
                        t_sum: threading.Thread | None = None
                        with self._lock:
                            ua_count = sum(1 for m in self._messages if m.get("role") in ("user", "assistant"))
                            if (not self._memory_summarizing) and self._sent_count < int(cur_cfg_sum.get("max_calls", 60)) and time.monotonic() >= self._auto_summarize_after and (ua_count - self._summarized_count >= mem_interval + m_hist):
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
            if is_pilot and not pipeline_stale and not self._shutdown_event.is_set():
                parse_action_fn = getattr(self._llm, "parse_llm_pilot_action", default_llm.parse_llm_pilot_action)
                raw_action = parse_action_fn(raw)
                if _should_cancel_stream():
                    return
                self._handle_pilot_action(
                    raw_action,
                    job,
                    secrets,
                    emitted_count=emitted_count,
                    speakable_count=speakable_count,
                    turn_id=turn_id,
                    lead_speakable=lead_speakable,
                    lead_tts_chars=lead_tts_chars,
                    total_tts_chars=total_tts_chars,
                    latency_ms=latency_ms,
                    tts_repair_ms=tts_repair_ms,
                    settle_ms=job.get("pilot_settle_ms"),
                    ttft_ms=ttft_ms,
                    already_emitted_lead=already_emitted_lead,
                    lead_emitted_ts=lead_emitted_ts,
                )
        except Exception as exc:
            with self._lock:
                cancelled_by_user = bool(
                    self._shutdown_event.is_set()
                    or (job.get("trigger") in ("manual", "auto") and (self._paused or job.get("watch_epoch", self._watch_epoch) != self._watch_epoch))
                    or (job.get("cancel_epoch") is not None and job["cancel_epoch"] != self._gen_cancel_epoch)
                    or (job.get("session_epoch") is not None and job["session_epoch"] != self._session_epoch)
                )
            if cancelled_by_user:
                return
            if not secrets:
                try:
                    secrets = list(self._store.get_all_secrets())
                except Exception:
                    secrets = []
            err_text = default_llm.redact(str(exc), secrets)
            if job.get("ai_at") is not None:
                self._note_reaction_time(job, job["ai_at"], failed=True)
                if not job.get("got_lines"):
                    job["uncount"]()
            with self._lock:
                paused_note = self._note_failure_locked(exc)
                self._cooldown_until = max(
                    self._cooldown_until,
                    time.monotonic() + min(5.0, float(cfg.get("cooldown_sec", 20))),
                )
                if job.get("got_lines"):
                    self._sent_count += 1  # 답을 받다가 끊긴 것도 값이 나간 한 번이에요.
                if is_pilot:
                    self._pilot_consec_errors += 1
                    self._pilot_last_error = err_text
                    if job.get("pilot_from_auto"):
                        if (
                            self._pilot_consec_errors >= _PILOT_MAX_CONSEC_ERRORS
                            or getattr(exc, "status_code", None) in _FATAL_LLM_STATUS
                            or getattr(exc, "code", "") == vault_text.STOP_CODE
                        ):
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
                if job.get("got_lines"):
                    self.emit_notice(f"답이 중간에 끊겼어요: {err_text}", "error")
                elif getattr(exc, "code", "") == vault_text.STOP_CODE:
                    self.emit_notice(err_text, "warn")
                else:
                    self.emit_notice(f"AI 호출에 실패했어요: {err_text}", "error")
                if paused_note:
                    self.emit_notice(paused_note, "warn")
            except Exception:
                pass
        finally:
            _clear_draft_once()
            try:
                if self._finish_regenerated(job):
                    self.emit_notice("새 답을 만들지 못해 이전 답을 되돌려 놓았어요.", "info")
            except Exception:
                pass
            try:
                cur_cfg = self._store.get_config()
            except Exception:
                cur_cfg = cfg
            with self._lock:
                self._write_unsaved_locked()
                self._in_job = False
                self._job_idle_event.set()
                if is_pilot and bool(job.get("pilot_pipeline")):
                    self._pilot_pipeline_active = False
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
        self._save_wake.set()
        self.save_unsaved()  # 아래에서 기다리는 동안 꺼져도 잃지 않게 먼저 써요.
        self._wake_pilot()
        with self._sub_lock:
            subs = [*self._subscribers, *self._listeners]
        for q in subs:
            with q.mutex:
                q.queue.clear()
                q.queue.append((None, {}))
                q.not_empty.notify()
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
        if self._save_thread.is_alive():
            self._save_thread.join(timeout=2.0)
        self.save_unsaved(timeout=3.0)
