"""설정 저장, Windows DPAPI 시크릿 보호, 카드 폴더 찾기."""

from __future__ import annotations

import base64
from collections import Counter
from collections.abc import Callable, Iterable
import copy
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import functools
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import threading
import time
from typing import Any
import urllib.parse
import uuid

from . import features
from . import key_vault
from . import models
from . import speed
from . import vault_keys
from . import vault_text
from .storage import atomic_write_bytes, atomic_write_json, replace_with_retry

CRYPTPROTECT_UI_FORBIDDEN = 0x1
PROJECT_ROOT = Path(__file__).resolve().parent.parent
# 비워 둬요. 재치 있게 반응하기 · 스포일러 금지는 기본 지시문에 이미 있고, 이 글은 매 호출에 실려요.
DEFAULT_USER_NOTE = ""
# 3.7.4 까지의 기본값. 저장해 둔 사용자가 있어 영상 · 일반 화면에서 빼는 데만 써요.
LEGACY_DEFAULT_USER_NOTE = "공포게임이라 무서우니까 옆에서 재치 있게 같이 반응해 줘. 스포일러는 하지 마."

DEFAULT_CONFIG: dict[str, Any] = {
    "provider": "openai_compat",  # "openai_compat" | "gemini_native"
    "openai_base_url": "https://api.openai.com/v1",
    "openai_model": models.OPENAI_CHAT,
    "openai_detail": "auto",  # "auto" | "low" | "high"
    "gemini_base_url": "https://generativelanguage.googleapis.com/v1beta",
    "gemini_model": models.GEMINI_CHAT,
    "vertex_project_id": "",
    "vertex_region": "global",
    "vertex_model": models.GEMINI_CHAT,
    "vertex_base_url": "",
    "cooldown_sec": 20,
    "moving_sec": 0,  # 끝내 안 멈추는 화면(달리기 · 영상)을 저절로 보내는 간격. 0 은 안 보냄이고, 보내는 횟수가 3.8.4 와 같아요. 0 보다 크면 바뀐 장면도 더 빨리 알아채서 횟수가 늘어요. 고를 값은 features/chatter.py
    "threshold": 4.5,
    "stability_sec": 1.2,
    "max_width": 960,
    "jpeg_quality": 76,
    "skip_flat": True,
    "max_calls": 60,
    "max_history": 10,
    "max_tokens": 4096,
    "temperature": 0.85,
    "top_p": None,
    "reasoning_effort": "",  # "" | "none"(끄기) | "minimal" | "low" | "medium" | "high"
    "stream_enabled": True,
    **speed.DEFAULTS,  # 답 받는 속도 (채팅 · 기억 요약마다 standard | flex) · 기다릴 분 · 넘었을 때
    **features.DEFAULTS,
    "notify_sound": "soft",  # "off" | "soft" | "pop"
    "notify_volume": 0.5,
    "memory_enabled": True,
    "memory_interval": 20,
    "active_session_id": "",
    "prompt_mode": "compact",  # "compact" | "full"
    "output_lang": "ko",  # "ko" | "ja" | "en" | "card"
    "user_note": DEFAULT_USER_NOTE,
    "card_path": "",
    "selected_entries": [],
    "preview_enabled": True,
    "preview_shield": "none",  # "none" | "dim" | "blur" | "hide"
    "watch_mode": "auto",  # "auto" | "game" | "video" | "general"
    "theme": "folklore",  # VALID_THEMES 중 하나
    "chat_style": "bubble",  # "bubble" | "vn" | "stream"
    "font_family": "system",  # "system" | "malgun" | "serif" | "gungsuh" | "rounded" | "mono" | "custom"
    "custom_font": "",
    "font_size": "md",  # "sm" | "md" | "lg" | "xl"
    "line_height": "normal",  # "tight" | "normal" | "relaxed"
    "letter_spacing": "normal",  # "tight" | "normal" | "wide"
    "bubble_radius": "normal",  # "sharp" | "normal" | "round"
    "chat_density": "normal",  # "compact" | "normal"
    "icon_motion": "rich",  # "off" | "soft" | "rich"
    "emoji_mode": "auto",  # "off" | "auto" | "on"
    "speaker_avatars": {},
    "speaker_colors": {},
    "sticker_mode": "auto",  # "off" | "auto" | "on"
    "stickers": [],
    "sticker_packs": [{"id": "base", "name": "기본", "on": True, "memo": ""}],  # 스티커 묶음. 스티커의 pack 칸이 이 id 를 가리켜요
    "layout_mode": "split",  # "split" | "theater"
    "theater_ratio": 64,
    "dock_aspect": "native",  # "native" | "contain" | "16:9" | "fill"
    "pilot_enabled": False,
    "pilot_speaker": "",
    "pilot_cohost_mode": "auto",  # "auto" | "selected" | "solo"
    "pilot_cohosts": [],
    "pilot_reasoning_effort": "",  # "" | "none"(끄기) | "minimal" | "low" | "medium"
    "pilot_interval_sec": 5,
    "pilot_max_actions": 30,
    "pilot_confirm_choices": False,
    "pilot_grid_overlay": True,
    "pilot_pause_on_mouse": False,
    "pilot_read_mode": "summary",  # "summary" | "detailed" | "off"
    "pilot_wait_tts": True,
    "cards_dir": "",
    "api_profiles": [],
    "active_profile_id": "",
    "update_check": True,  # 하루 한 번 GitHub 에 새 판 번호만 물어보기
    "last_process": "",  # 지난번에 본 프로그램의 파일 이름. 다음에 켤 때 그 창을 미리 골라 둬요.
    "persona_name": "",
    "persona_desc": "",
    "author_note": "",
    "tts_enabled": False,
    "tts_auto_play": True,
    "tts_provider": "browser",  # "browser" | "elevenlabs" | "openai_tts" | "voicevox"
    "tts_lang": "same",  # "same" | "ja" | "ko" | "en"
    "tts_volume": 0.85,
    "tts_speed": 1.0,
    "tts_default_voice": "",
    "tts_voice_map": {},
    "elevenlabs_model": models.ELEVENLABS_TTS,
    "elevenlabs_stability": 1.0,
    "elevenlabs_similarity": 1.0,
    "elevenlabs_style": 0.0,
    "elevenlabs_speaker_boost": True,
    "elevenlabs_text_norm": "auto",  # "auto" | "on" | "off"
    "openai_tts_base_url": "https://api.openai.com/v1",
    "openai_tts_reuse_key": True,
    "openai_tts_model": models.OPENAI_TTS,
    "voicevox_base_url": "http://127.0.0.1:50021",
}

VALID_PROVIDERS = {"openai_compat", "gemini_native", "vertex_sa"}
MAX_API_PROFILES = 30
# 화면에는 default(어두운 판) · light(밝은 판)만 보여요. 나머지는 이미 저장된 설정을 읽으려고 남긴 옛 값이에요.
VALID_THEMES = {"folklore", "halo_light", "halo_dark", "default", "light"}
VALID_CHAT_STYLES = {"bubble", "vn", "stream"}
VALID_FONT_FAMILIES = {"system", "malgun", "serif", "gungsuh", "rounded", "mono", "custom"}
VALID_FONT_SIZES = {"sm", "md", "lg", "xl"}
VALID_LINE_HEIGHTS = {"tight", "normal", "relaxed"}
VALID_LETTER_SPACINGS = {"tight", "normal", "wide"}
VALID_BUBBLE_RADII = {"sharp", "normal", "round"}
VALID_CHAT_DENSITIES = {"compact", "normal"}
VALID_ICON_MOTIONS = {"off", "soft", "rich"}
VALID_EMOJI_MODES = {"off", "auto", "on"}
VALID_STICKER_MODES = {"off", "auto", "on"}
VALID_LAYOUT_MODES = {"split", "theater"}
VALID_DOCK_ASPECTS = {"native", "contain", "16:9", "fill"}
VALID_PREVIEW_SHIELDS = {"none", "dim", "blur", "hide"}
VALID_PILOT_READ_MODES = {"summary", "detailed", "off"}
VALID_PILOT_COHOST_MODES = {"auto", "selected", "solo"}
VALID_PILOT_REASONING_EFFORTS = {"", "none", "minimal", "low", "medium"}
VALID_WATCH_MODES = {"auto", "game", "video", "general"}
VALID_REASONING_EFFORTS = {"", "none", "minimal", "low", "medium", "high"}
VALID_NOTIFY_SOUNDS = {"off", "soft", "pop"}
VALID_TTS_PROVIDERS = {"browser", "elevenlabs", "openai_tts", "voicevox"}
VALID_TTS_LANGS = {"same", "ja", "ko", "en"}
VALID_TTS_VOICE_LANGS = {"", "ja", "ko", "en"}
VALID_ELEVENLABS_TEXT_NORMS = {"auto", "on", "off"}
MAX_SPEAKER_AVATARS = 120
MAX_SPEAKER_COLORS = 120
MAX_STICKERS = 600  # 저장하는 수예요. 지시문에는 켜진 것 60개까지만 실어요(card_loader)
MAX_STICKER_PACKS = 20  # 「기본」 포함
MAX_PACK_MEMO = 120
BASE_PACK = "base"  # 하나씩 올린 스티커가 들어가는 「기본」 묶음
MAX_TTS_VOICES = 120
_AVATAR_FILENAME_RE = re.compile(r"^[a-f0-9]{16}\.(?:png|webp)$")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-f]{6}$")
_SHORT_HEX_RE = re.compile(r"^#[0-9a-f]{3}$")
_STICKER_ID_RE = re.compile(r"^st_[a-f0-9]{8}$")
_PACK_ID_RE = re.compile(r"^pk_[a-f0-9]{8}$")
_STICKER_FILENAME_RE = re.compile(r"^[a-f0-9]{16}\.(?:png|webp|gif|jpg|jpeg)$")
_SESSION_ID_RE = re.compile(r"^s_[a-f0-9]{10}$")
_SPEAKER_PREFIX_TAG_RE = re.compile(r"^\s*(?:\[[^\]]{1,24}\]\s*)+")
_SPEAKER_LEADING_EMOJI_RE = re.compile(
    r"^[\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D\u00B7\u2022\u2013\u2014\-_:;|/\\~]+"
)


def normalize_speaker_key(name: Any) -> str:
    """화자명 앞의 대괄호 태그([태그])와 선행 장식/이모지를 반복 제거한 정규화 키를 반환합니다."""
    raw = str(name or "").strip()
    if not raw or raw in ("__self__", "__user__"):
        return raw
    cur = raw
    for _ in range(4):
        nxt = _SPEAKER_PREFIX_TAG_RE.sub("", cur).strip()
        nxt = _SPEAKER_LEADING_EMOJI_RE.sub("", nxt).strip()
        nxt = _SPEAKER_PREFIX_TAG_RE.sub("", nxt).strip()
        if nxt == cur:
            break
        cur = nxt
    return cur or raw


def resolve_speaker_mapping(mapping: Any, speaker: Any) -> Any:
    """정확 일치 → 정규화 이름 일치 → 저장된 키 정규화 일치 순으로 매핑을 찾습니다."""
    if not isinstance(mapping, dict):
        return None
    raw = str(speaker or "").strip()
    if not raw:
        return None
    if raw in mapping:
        return mapping[raw]
    norm = normalize_speaker_key(raw)
    if norm in mapping:
        return mapping[norm]
    for k, v in mapping.items():
        if normalize_speaker_key(k) == norm:
            return v
    return None
_UNSAFE_FONT_RE = re.compile(r'[;{}()<>\\/"\'`\r\n]+')


def _sanitize_speaker_avatars(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        if len(out) >= MAX_SPEAKER_AVATARS:
            break
        spk = str(k or "").strip()
        fn = str(v or "").strip().lower()
        if 1 <= len(spk) <= 60 and _AVATAR_FILENAME_RE.fullmatch(fn):
            out[spk] = fn
    return out


def normalize_hex_color(raw: Any) -> str:
    """색상 문자열을 소문자 #rrggbb로 정규화합니다 (#rgb 확장, 유효하지 않으면 빈 문자열)."""
    if not isinstance(raw, str):
        return ""
    s = raw.strip().lower()
    if _HEX_COLOR_RE.fullmatch(s):
        return s
    if _SHORT_HEX_RE.fullmatch(s):
        return f"#{s[1] * 2}{s[2] * 2}{s[3] * 2}"
    return ""


def _sanitize_speaker_colors(raw: Any) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for k, v in raw.items():
        if len(out) >= MAX_SPEAKER_COLORS:
            break
        spk = str(k or "").strip()
        color = normalize_hex_color(v)
        if 1 <= len(spk) <= 60 and color:
            out[spk] = color
    return out


def _one_line(val: Any, limit: int) -> str:
    """지시문에 실리는 짧은 글을 한 줄로 접어요. 줄바꿈이 남으면 남이 만든 묶음이 지시문에 새 절을 끼워 넣을 수 있어요."""
    return " ".join(str(val or "").split())[:limit].strip()


def _sticker_labels(item: dict[str, Any]) -> dict[str, str]:
    return {
        "name": _one_line(item.get("name"), 32) or "스티커",
        "speaker": _one_line(item.get("speaker"), 40),
        "hint": _one_line(item.get("hint"), 80),
    }


def _sanitize_sticker_packs(raw: Any) -> list[dict[str, Any]]:
    """「기본」 묶음이 늘 맨 앞에 하나 있어요. 묶음 칸이 없던 옛 설정 파일도 「기본」 하나로 열려요."""
    base = {"id": BASE_PACK, "name": "기본", "on": True, "memo": ""}
    out = [base]
    seen: set[str] = set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("id") or "").strip().lower()
        on = _to_bool(item.get("on"), True)
        memo = _one_line(item.get("memo"), MAX_PACK_MEMO)
        if pid in seen:
            continue
        if pid == BASE_PACK:
            base.update(on=on, memo=memo)
        elif _PACK_ID_RE.fullmatch(pid) and len(out) < MAX_STICKER_PACKS:
            out.append({"id": pid, "name": _one_line(item.get("name"), 32) or "묶음", "on": on, "memo": memo})
        else:
            continue
        seen.add(pid)
    return out


def _sanitize_stickers(raw: Any, packs: Iterable[str] = ()) -> list[dict[str, Any]]:
    known = set(packs)
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw:
        if len(out) >= MAX_STICKERS:
            break
        if not isinstance(item, dict):
            continue
        sid = str(item.get("id") or "").strip().lower()
        fn = str(item.get("filename") or "").strip().lower()
        if not _STICKER_ID_RE.fullmatch(sid) or sid in seen:
            continue
        if not _STICKER_FILENAME_RE.fullmatch(fn):
            continue
        seen.add(sid)
        pack = str(item.get("pack") or "").strip().lower()
        out.append(
            {
                "id": sid,
                **_sticker_labels(item),
                "filename": fn,
                "animated": bool(item.get("animated", False)),
                "pack": pack if pack in known else BASE_PACK,
            }
        )
    return out

_SECRET_FIELDS = (
    "openai_api_key_enc",
    "gemini_api_key_enc",
    "vertex_sa_enc",
    "vertex_proxy_key_enc",
    "elevenlabs_api_key_enc",
    "openai_tts_api_key_enc",
)
_EXPORT_EXCLUDE_KEYS: frozenset[str] = frozenset(
    {
        "api_profiles",
        "active_profile_id",
        "active_session_id",
        "last_process",
        "card_path",
        "cards_dir",
        "st_dir",
        "speaker_avatars",
        "speaker_colors",
        "stickers",
        "sticker_packs",
        "tts_default_voice",
        "tts_voice_map",
        "vertex_sa_json",
        "vertex_sa",
        *_SECRET_FIELDS,
    }
)
_EXPORT_NON_SECRET_KEYS: frozenset[str] = frozenset({"max_tokens", "openai_tts_reuse_key"})
_SECRET_OR_PRIVATE_KEY_TOKENS: tuple[str, ...] = (
    "key",
    "secret",
    "token",
    "password",
    "passwd",
    "credential",
    "sa_json",
    "vertex_sa",
    "private",
    "profile",
    "voice_map",
    "voice_id",
    "_enc",
    "_dir",
    "_path",
)


def _is_secret_or_private_config_key(k: Any) -> bool:
    """키 이름이 시크릿·프로필·목소리 ID·개인 로컬 경로에 해당하는지 판별합니다."""
    if not isinstance(k, str):
        return True
    low = k.strip().lower()
    if not low or low in _EXPORT_EXCLUDE_KEYS:
        return True
    if low in _EXPORT_NON_SECRET_KEYS:
        return False
    return any(tok in low for tok in _SECRET_OR_PRIVATE_KEY_TOKENS)


def _sanitize_tts_voice_entry(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        return {"voice_id": raw.strip()[:100], "label": "", "lang": "", "muted": False}
    if not isinstance(raw, dict):
        return {"voice_id": "", "label": "", "lang": "", "muted": False}
    vid = str(raw.get("voice_id") or "").strip()[:100]
    label = str(raw.get("label") or "").strip()[:80]
    lang = str(raw.get("lang") or "").strip().lower()
    if lang not in VALID_TTS_VOICE_LANGS:
        lang = ""
    muted_raw = raw.get("muted", False)
    muted = muted_raw if isinstance(muted_raw, bool) else str(muted_raw).strip().lower() in ("1", "true", "yes", "on")
    return {"voice_id": vid, "label": label, "lang": lang, "muted": muted}


def _sanitize_tts_voice_map(raw: Any) -> dict[str, dict[str, Any]]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for k, v in raw.items():
        if len(out) >= MAX_TTS_VOICES:
            break
        spk = str(k or "").strip()
        if 1 <= len(spk) <= 60:
            out[spk] = _sanitize_tts_voice_entry(v)
    return out


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


_dpapi_ready = False
_dpapi_lock = threading.Lock()
_crypt32: Any = None
_kernel32: Any = None


def _init_dpapi() -> tuple[Any, Any]:
    global _dpapi_ready, _crypt32, _kernel32
    if _dpapi_ready:
        return _crypt32, _kernel32
    with _dpapi_lock:
        if _dpapi_ready:
            return _crypt32, _kernel32
        if os.name != "nt":
            raise RuntimeError("Windows DPAPI는 Windows 환경에서만 사용할 수 있습니다.")
        crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        pblob = ctypes.POINTER(_DATA_BLOB)
        crypt32.CryptProtectData.argtypes = [
            pblob,
            wintypes.LPCWSTR,
            pblob,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            pblob,
        ]
        crypt32.CryptProtectData.restype = wintypes.BOOL

        crypt32.CryptUnprotectData.argtypes = [
            pblob,
            ctypes.POINTER(wintypes.LPWSTR),
            pblob,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wintypes.DWORD,
            pblob,
        ]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL

        kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
        kernel32.LocalFree.restype = wintypes.HLOCAL

        _crypt32 = crypt32
        _kernel32 = kernel32
        _dpapi_ready = True
        return crypt32, kernel32


def protect_secret(plaintext: str) -> str:
    """Windows DPAPI로 문자열을 암호화해 base64로 반환합니다."""
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    crypt32, kernel32 = _init_dpapi()
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        "game-buddy",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(f"DPAPI 암호화에 실패했습니다 (code={err}).")
    try:
        protected = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return base64.b64encode(protected).decode("ascii")
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def unprotect_secret(encoded: str) -> str:
    """base64로 저장된 Windows DPAPI 암호문을 복호화합니다."""
    if not encoded:
        return ""
    try:
        raw = base64.b64decode(encoded.encode("ascii"), validate=True)
    except Exception:
        return ""
    if not raw:
        return ""
    crypt32, kernel32 = _init_dpapi()
    buf = ctypes.create_string_buffer(raw, len(raw))
    in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
    out_blob = _DATA_BLOB()
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        return ""
    try:
        plain = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        return plain.decode("utf-8", errors="strict")
    except Exception:
        return ""
    finally:
        if out_blob.pbData:
            kernel32.LocalFree(out_blob.pbData)


def mask_key_hint(secret: str) -> str:
    """API 키 끝자리만 남긴 짧은 힌트를 반환합니다."""
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) >= 8:
        return f"****{s[-4:]}"
    return f"****{s[-1:]}"


def mask_email_hint(email: str) -> str:
    """서비스 계정 이메일 전체를 숨긴 짧은 힌트를 반환합니다."""
    s = (email or "").strip()
    if not s or "@" not in s:
        return ""
    local, domain = s.split("@", 1)
    l_head = local[:2] if len(local) > 2 else local[:1]
    d_head = domain[:4] if len(domain) > 4 else domain[:2]
    return f"{l_head}***@{d_head}..."


def parse_vertex_sa_json(raw: Any) -> dict[str, str]:
    """Vertex AI 서비스 계정 JSON을 검증하고 필수 필드만 추출합니다."""
    if isinstance(raw, str):
        text = raw.strip().lstrip("\ufeff").strip()
        if not text:
            raise ValueError("서비스 계정 JSON이 비어 있습니다.")
        try:
            obj = json.loads(text)
        except Exception as exc:
            raise ValueError("서비스 계정 JSON 형식이 올바르지 않습니다.") from exc
    elif isinstance(raw, dict):
        obj = raw
    else:
        raise ValueError("서비스 계정 JSON은 문자열 또는 객체여야 합니다.")

    if not isinstance(obj, dict):
        raise ValueError("서비스 계정 JSON은 객체 형식이어야 합니다.")

    client_email = str(obj.get("client_email") or "").strip()
    if not client_email or "@" not in client_email:
        raise ValueError("서비스 계정 JSON에 올바른 client_email이 없습니다.")

    private_key = str(obj.get("private_key") or "").replace("\r\n", "\n").strip()
    if ("BEGIN PRIVATE KEY" not in private_key) and ("BEGIN RSA PRIVATE KEY" not in private_key):
        raise ValueError("서비스 계정 JSON에 올바른 PEM private_key가 없습니다.")

    project_id = str(obj.get("project_id") or "").strip()
    token_uri = str(obj.get("token_uri") or "https://oauth2.googleapis.com/token").strip()
    parsed_uri = urllib.parse.urlsplit(token_uri)
    if parsed_uri.scheme.lower() != "https" or not parsed_uri.netloc or not parsed_uri.hostname:
        raise ValueError("서비스 계정 JSON의 token_uri는 https:// 주소여야 합니다.")
    if parsed_uri.username is not None or parsed_uri.password is not None:
        raise ValueError("서비스 계정 JSON의 token_uri에는 인증 정보를 포함할 수 없습니다.")
    host = parsed_uri.hostname.strip().lower().rstrip(".")
    if (
        not host
        or host in ("localhost", "localhost.localdomain", "metadata", "metadata.google.internal")
        or host.endswith(".localhost")
        or host.endswith(".internal")
    ):
        raise ValueError("서비스 계정 JSON의 token_uri 호스트가 허용되지 않습니다.")
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        checks = [ip_obj]
        mapped = getattr(ip_obj, "ipv4_mapped", None)
        if mapped is not None:
            checks.append(mapped)
        for cand_ip in checks:
            if (
                cand_ip.is_private
                or cand_ip.is_loopback
                or cand_ip.is_link_local
                or cand_ip.is_multicast
                or cand_ip.is_reserved
                or cand_ip.is_unspecified
            ):
                raise ValueError("서비스 계정 JSON의 token_uri에 내부·예약 IP는 사용할 수 없습니다.")

    out = {
        "type": str(obj.get("type") or "service_account").strip(),
        "project_id": project_id,
        "client_email": client_email,
        "private_key": private_key,
        "token_uri": token_uri,
    }
    pk_id = str(obj.get("private_key_id") or "").strip()
    if pk_id:
        out["private_key_id"] = pk_id
    return out


def get_data_dir() -> Path:
    """사용자 설정·업로드 카드 저장 디렉터리를 반환합니다."""
    override = os.environ.get("GAME_BUDDY_DATA_DIR", "").strip()
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA", "").strip() or "."
    return Path(base) / "game-buddy"


def get_cards_dir() -> Path:
    """업로드된 캐릭터 카드 저장 디렉터리를 반환합니다."""
    d = get_data_dir() / "cards"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_logs_dir() -> Path:
    """대화 기록 저장 디렉터리를 반환합니다."""
    d = get_data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_paths_json_path() -> Path:
    """경로 목록 JSON의 자리를 찾습니다(환경 변수 > 개발용 지정 파일 tools/paths-file.txt > 없음)."""
    override = os.environ.get("GAME_BUDDY_PATHS_JSON", "").strip()
    if override:
        return Path(override)
    root = Path(__file__).resolve().parent.parent
    try:
        rel = (root / "tools" / "paths-file.txt").read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        rel = ""
    return root / (rel or "paths.json")


def find_st_characters_dir() -> Path | None:
    """경로 목록 JSON에서 SillyTavern 캐릭터 폴더를 읽기 전용으로 찾습니다."""
    try:
        p = get_paths_json_path()
        if not p.is_file():
            return None
        data = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return None
        st_raw = data.get("sillytavern.current")
        if not isinstance(st_raw, str) or not st_raw.strip():
            return None
        chars_dir = Path(st_raw) / "data" / "default-user" / "characters"
        if chars_dir.is_dir():
            return chars_dir
        return None
    except Exception:
        return None


def resolve_cards_dir(cfg: dict[str, Any] | None = None) -> tuple[Path | None, str]:
    """카드 목록 폴더를 우선순위(사용자 지정 > 경로 목록 JSON > 없음)로 찾습니다."""
    try:
        custom = str((cfg or {}).get("cards_dir") or "").strip()
        if custom:
            cp = Path(custom)
            if cp.is_dir():
                return cp.resolve(), "custom"
    except Exception:
        pass
    st_dir = find_st_characters_dir()
    if st_dir is not None:
        try:
            return st_dir.resolve(), "paths"
        except Exception:
            return st_dir, "paths"
    return None, "none"


def _clamp_int(val: Any, lo: int, hi: int, default: int) -> int:
    try:
        n = int(val)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(lo, min(hi, n))


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        n = float(val)
    except (TypeError, ValueError, OverflowError):
        return default
    if n != n:  # NaN
        return default
    return max(lo, min(hi, n))


def _to_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "on"):
            return True
        if low in ("false", "0", "no", "off"):
            return False
    return default


_BARE_HOST_RE = re.compile(r"^(?:localhost|[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)(?::\d{1,5})?(?:/\S*)?$", re.IGNORECASE)


def is_local_url(url: Any) -> bool:
    """이 PC(루프백)나 사설망에서 도는 로컬 서버 주소인지 판별합니다."""
    try:
        host = (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").lower()
    except ValueError:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def url_origin(raw: Any) -> tuple[str, str, int] | None:
    """주소의 출처(방식 · 서버 · 포트)입니다. 읽을 수 없으면 None 입니다."""
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        parsed = urllib.parse.urlsplit(s)
        port = parsed.port
    except ValueError:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return None
    return scheme, host, int(port if port is not None else (443 if scheme == "https" else 80))


def same_url_origin(a: Any, b: Any) -> bool:
    oa = url_origin(a)
    return oa is not None and oa == url_origin(b)


def with_url_scheme(raw: str) -> str:
    """http(s):// 없이 붙여 넣은 주소를 보정합니다 (로컬은 http, 그 외는 https)."""
    if not _BARE_HOST_RE.fullmatch(raw):
        return raw
    return f"http://{raw}" if is_local_url(f"http://{raw}") else f"https://{raw}"


def _sanitize_url(val: Any, default: str) -> str:
    if not isinstance(val, str):
        return default
    s = with_url_scheme(val.strip())
    if not s:
        return default
    if not (s.startswith("http://") or s.startswith("https://")):
        return default
    return s.rstrip("/")


def _sanitize_config(raw: dict[str, Any]) -> dict[str, Any]:
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if not isinstance(raw, dict):
        return cfg
    raw = {k: v for k, v in raw.items() if v is not None}  # null 은 적지 않은 것과 같아요(글자 "None" 이 되지 않게).

    prov = str(raw.get("provider", cfg["provider"])).strip()
    if prov in ("openai_compat", "gemini_native", "vertex_sa"):
        cfg["provider"] = prov

    cfg["openai_base_url"] = _sanitize_url(raw.get("openai_base_url"), cfg["openai_base_url"])
    model_oa = str(raw.get("openai_model", cfg["openai_model"])).strip()
    if model_oa:
        cfg["openai_model"] = model_oa[:160]
    detail = str(raw.get("openai_detail", cfg["openai_detail"])).strip()
    if detail in ("auto", "low", "high"):
        cfg["openai_detail"] = detail

    cfg["gemini_base_url"] = _sanitize_url(raw.get("gemini_base_url"), cfg["gemini_base_url"])
    model_gm = str(raw.get("gemini_model", cfg["gemini_model"])).strip()
    if model_gm:
        cfg["gemini_model"] = model_gm[:160]

    if isinstance(raw.get("vertex_project_id"), str):
        cfg["vertex_project_id"] = raw["vertex_project_id"].strip()[:160]
    v_region = str(raw.get("vertex_region", cfg["vertex_region"])).strip()
    if v_region:
        cfg["vertex_region"] = v_region[:64]
    v_model = str(raw.get("vertex_model", cfg["vertex_model"])).strip()
    if v_model:
        cfg["vertex_model"] = v_model[:160]
    if isinstance(raw.get("vertex_base_url"), str):
        v_url = raw["vertex_base_url"].strip()
        cfg["vertex_base_url"] = "" if not v_url else _sanitize_url(v_url, "")

    cfg["cooldown_sec"] = _clamp_int(raw.get("cooldown_sec"), 3, 600, cfg["cooldown_sec"])
    cfg["moving_sec"] = _clamp_int(raw.get("moving_sec"), 0, 3600, cfg["moving_sec"])
    cfg["threshold"] = round(_clamp_float(raw.get("threshold"), 0.5, 50.0, cfg["threshold"]), 2)
    cfg["stability_sec"] = round(_clamp_float(raw.get("stability_sec"), 0.0, 15.0, cfg["stability_sec"]), 2)
    cfg["max_width"] = _clamp_int(raw.get("max_width"), 320, 1920, cfg["max_width"])
    cfg["jpeg_quality"] = _clamp_int(raw.get("jpeg_quality"), 30, 95, cfg["jpeg_quality"])
    cfg["skip_flat"] = _to_bool(raw.get("skip_flat"), cfg["skip_flat"])
    cfg["max_calls"] = _clamp_int(raw.get("max_calls"), 1, 2000, cfg["max_calls"])
    cfg["max_history"] = _clamp_int(raw.get("max_history"), 0, 40, cfg["max_history"])
    cfg["max_tokens"] = _clamp_int(raw.get("max_tokens"), 64, 32768, cfg["max_tokens"])
    cfg["temperature"] = round(_clamp_float(raw.get("temperature"), 0.0, 2.0, cfg["temperature"]), 2)
    raw_top_p = raw.get("top_p", None)
    if raw_top_p is None or isinstance(raw_top_p, bool) or (isinstance(raw_top_p, str) and not raw_top_p.strip()):
        cfg["top_p"] = None
    else:
        try:
            tp = float(raw_top_p)
            cfg["top_p"] = round(max(0.0, min(1.0, tp)), 4) if tp == tp else None
        except (TypeError, ValueError):
            cfg["top_p"] = None
    re_val = str(raw.get("reasoning_effort") or "").strip().lower()
    cfg["reasoning_effort"] = re_val if re_val in VALID_REASONING_EFFORTS else ""
    cfg["stream_enabled"] = _to_bool(raw.get("stream_enabled"), cfg["stream_enabled"])
    for sp_key, sp_valid in (*((k, speed.WAYS) for k in speed.JOBS.values()), ("speed_over", speed.OVER_CHOICES)):
        if raw.get(sp_key) in sp_valid:
            cfg[sp_key] = raw[sp_key]
    sp_wait = _clamp_int(raw.get("speed_wait_min"), 0, 1440, cfg["speed_wait_min"])
    cfg["speed_wait_min"] = min(speed.WAIT_CHOICES, key=lambda m: abs(m - sp_wait))
    ns_val = str(raw.get("notify_sound", cfg["notify_sound"])).strip().lower()
    if ns_val in VALID_NOTIFY_SOUNDS:
        cfg["notify_sound"] = ns_val
    cfg["notify_volume"] = round(_clamp_float(raw.get("notify_volume"), 0.0, 1.0, cfg["notify_volume"]), 2)
    cfg["memory_enabled"] = _to_bool(raw.get("memory_enabled"), cfg["memory_enabled"])
    cfg["memory_interval"] = _clamp_int(raw.get("memory_interval"), 8, 60, cfg["memory_interval"])
    raw_sid = str(raw.get("active_session_id") or "").strip().lower()
    cfg["active_session_id"] = raw_sid if _SESSION_ID_RE.fullmatch(raw_sid) else ""

    pmode = str(raw.get("prompt_mode", cfg["prompt_mode"])).strip()
    if pmode in ("compact", "full"):
        cfg["prompt_mode"] = pmode

    lang = str(raw.get("output_lang", cfg["output_lang"])).strip()
    if lang in ("ko", "ja", "en", "card"):
        cfg["output_lang"] = lang

    if isinstance(raw.get("user_note"), str):
        cfg["user_note"] = raw["user_note"][:2000]

    if isinstance(raw.get("card_path"), str):
        cfg["card_path"] = raw["card_path"].strip()[:1024]

    sel = raw.get("selected_entries")
    if isinstance(sel, list):
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in sel:
            sid = str(item).strip()
            if sid and sid not in seen:
                seen.add(sid)
                cleaned.append(sid)
        cfg["selected_entries"] = cleaned

    cfg["preview_enabled"] = _to_bool(raw.get("preview_enabled"), cfg["preview_enabled"])
    psh = str(raw.get("preview_shield", cfg["preview_shield"])).strip().lower()
    if psh in VALID_PREVIEW_SHIELDS:
        cfg["preview_shield"] = psh
    wmode = str(raw.get("watch_mode", cfg["watch_mode"])).strip().lower()
    cfg["watch_mode"] = wmode if wmode in VALID_WATCH_MODES else "auto"

    theme = str(raw.get("theme", cfg["theme"])).strip()
    if theme == "office":
        theme = "halo_dark"
    if theme in VALID_THEMES:
        cfg["theme"] = theme
    chat_style = str(raw.get("chat_style", cfg["chat_style"])).strip()
    if chat_style in VALID_CHAT_STYLES:
        cfg["chat_style"] = chat_style
    font_family = str(raw.get("font_family", cfg["font_family"])).strip()
    if font_family in VALID_FONT_FAMILIES:
        cfg["font_family"] = font_family
    if isinstance(raw.get("custom_font"), str):
        cfg["custom_font"] = _UNSAFE_FONT_RE.sub("", raw["custom_font"]).strip()[:80]
    font_size = str(raw.get("font_size", cfg["font_size"])).strip()
    if font_size in VALID_FONT_SIZES:
        cfg["font_size"] = font_size
    line_height = str(raw.get("line_height", cfg["line_height"])).strip()
    if line_height in VALID_LINE_HEIGHTS:
        cfg["line_height"] = line_height
    letter_spacing = str(raw.get("letter_spacing", cfg["letter_spacing"])).strip()
    if letter_spacing in VALID_LETTER_SPACINGS:
        cfg["letter_spacing"] = letter_spacing
    bubble_radius = str(raw.get("bubble_radius", cfg["bubble_radius"])).strip()
    if bubble_radius in VALID_BUBBLE_RADII:
        cfg["bubble_radius"] = bubble_radius
    chat_density = str(raw.get("chat_density", cfg["chat_density"])).strip()
    if chat_density in VALID_CHAT_DENSITIES:
        cfg["chat_density"] = chat_density

    icon_motion = str(raw.get("icon_motion", cfg["icon_motion"])).strip()
    if icon_motion in VALID_ICON_MOTIONS:
        cfg["icon_motion"] = icon_motion
    emoji_mode = str(raw.get("emoji_mode", cfg["emoji_mode"])).strip()
    if emoji_mode in VALID_EMOJI_MODES:
        cfg["emoji_mode"] = emoji_mode
    cfg["speaker_avatars"] = _sanitize_speaker_avatars(raw.get("speaker_avatars"))
    cfg["speaker_colors"] = _sanitize_speaker_colors(raw.get("speaker_colors"))
    sticker_mode = str(raw.get("sticker_mode", cfg["sticker_mode"])).strip()
    if sticker_mode in VALID_STICKER_MODES:
        cfg["sticker_mode"] = sticker_mode
    cfg["sticker_packs"] = _sanitize_sticker_packs(raw.get("sticker_packs"))
    cfg["stickers"] = _sanitize_stickers(raw.get("stickers"), [p["id"] for p in cfg["sticker_packs"]])
    layout_mode = str(raw.get("layout_mode", cfg["layout_mode"])).strip()
    if layout_mode in VALID_LAYOUT_MODES:
        cfg["layout_mode"] = layout_mode
    cfg["theater_ratio"] = _clamp_int(raw.get("theater_ratio"), 45, 78, cfg["theater_ratio"])
    dock_aspect = str(raw.get("dock_aspect", cfg["dock_aspect"])).strip().lower()
    if dock_aspect in VALID_DOCK_ASPECTS:
        cfg["dock_aspect"] = dock_aspect
    cfg["pilot_enabled"] = _to_bool(raw.get("pilot_enabled"), cfg["pilot_enabled"])
    if isinstance(raw.get("pilot_speaker"), str):
        cfg["pilot_speaker"] = raw["pilot_speaker"].strip()[:60]
    pcm = str(raw.get("pilot_cohost_mode", cfg["pilot_cohost_mode"]) or "").strip().lower()
    cfg["pilot_cohost_mode"] = pcm if pcm in VALID_PILOT_COHOST_MODES else "auto"
    raw_cohosts = raw.get("pilot_cohosts")
    if isinstance(raw_cohosts, list):
        cleaned_cohosts: list[str] = []
        seen_cohosts: set[str] = set()
        for item in raw_cohosts:
            if not isinstance(item, str):
                continue
            cname = item.strip()[:60]
            if cname and cname not in seen_cohosts:
                seen_cohosts.add(cname)
                cleaned_cohosts.append(cname)
                if len(cleaned_cohosts) >= 20:
                    break
        cfg["pilot_cohosts"] = cleaned_cohosts
    pre = str(raw.get("pilot_reasoning_effort", cfg["pilot_reasoning_effort"]) or "").strip().lower()
    cfg["pilot_reasoning_effort"] = pre if pre in VALID_PILOT_REASONING_EFFORTS else ""
    cfg["pilot_interval_sec"] = _clamp_int(raw.get("pilot_interval_sec"), 3, 30, cfg["pilot_interval_sec"])
    cfg["pilot_max_actions"] = _clamp_int(raw.get("pilot_max_actions"), 1, 200, cfg["pilot_max_actions"])
    cfg["pilot_confirm_choices"] = _to_bool(raw.get("pilot_confirm_choices"), cfg["pilot_confirm_choices"])
    cfg["pilot_grid_overlay"] = _to_bool(raw.get("pilot_grid_overlay"), cfg["pilot_grid_overlay"])
    cfg["pilot_pause_on_mouse"] = _to_bool(raw.get("pilot_pause_on_mouse"), cfg["pilot_pause_on_mouse"])
    prm = str(raw.get("pilot_read_mode", cfg["pilot_read_mode"])).strip().lower()
    cfg["pilot_read_mode"] = prm if prm in VALID_PILOT_READ_MODES else "summary"
    cfg["pilot_wait_tts"] = _to_bool(raw.get("pilot_wait_tts"), cfg["pilot_wait_tts"])
    if isinstance(raw.get("cards_dir"), str):
        cfg["cards_dir"] = raw["cards_dir"].strip()[:1024]
    if isinstance(raw.get("active_profile_id"), str):
        cfg["active_profile_id"] = raw["active_profile_id"].strip()[:64]
    if isinstance(raw.get("update_check"), bool):
        cfg["update_check"] = raw["update_check"]
    if isinstance(raw.get("last_process"), str):
        cfg["last_process"] = raw["last_process"].strip()[:120]
    if isinstance(raw.get("persona_name"), str):
        cfg["persona_name"] = raw["persona_name"].strip()[:32]
    if isinstance(raw.get("persona_desc"), str):
        cfg["persona_desc"] = raw["persona_desc"].strip()[:4000]
    if isinstance(raw.get("author_note"), str):
        cfg["author_note"] = raw["author_note"].replace("\r\n", "\n").replace("\r", "\n").strip()[:3000]
    cfg["tts_enabled"] = _to_bool(raw.get("tts_enabled"), cfg["tts_enabled"])
    cfg["tts_auto_play"] = _to_bool(raw.get("tts_auto_play"), cfg["tts_auto_play"])
    t_prov = str(raw.get("tts_provider", cfg["tts_provider"])).strip().lower()
    if t_prov in VALID_TTS_PROVIDERS:
        cfg["tts_provider"] = t_prov
    t_lang = str(raw.get("tts_lang", cfg["tts_lang"])).strip().lower()
    if t_lang in VALID_TTS_LANGS:
        cfg["tts_lang"] = t_lang
    cfg["tts_volume"] = round(_clamp_float(raw.get("tts_volume"), 0.0, 1.0, cfg["tts_volume"]), 2)
    cfg["tts_speed"] = round(_clamp_float(raw.get("tts_speed"), 0.5, 2.0, cfg["tts_speed"]), 2)
    if isinstance(raw.get("tts_default_voice"), str):
        cfg["tts_default_voice"] = raw["tts_default_voice"].strip()[:100]
    cfg["tts_voice_map"] = _sanitize_tts_voice_map(raw.get("tts_voice_map"))
    if isinstance(raw.get("elevenlabs_model"), str):
        el_m = raw["elevenlabs_model"].strip()[:100]
        if el_m:
            cfg["elevenlabs_model"] = el_m
    cfg["elevenlabs_stability"] = round(_clamp_float(raw.get("elevenlabs_stability"), 0.0, 1.0, cfg["elevenlabs_stability"]), 2)
    cfg["elevenlabs_similarity"] = round(_clamp_float(raw.get("elevenlabs_similarity"), 0.0, 1.0, cfg["elevenlabs_similarity"]), 2)
    cfg["elevenlabs_style"] = round(_clamp_float(raw.get("elevenlabs_style"), 0.0, 1.0, cfg["elevenlabs_style"]), 2)
    cfg["elevenlabs_speaker_boost"] = _to_bool(raw.get("elevenlabs_speaker_boost"), cfg["elevenlabs_speaker_boost"])
    el_norm = str(raw.get("elevenlabs_text_norm", cfg["elevenlabs_text_norm"])).strip().lower()
    if el_norm in VALID_ELEVENLABS_TEXT_NORMS:
        cfg["elevenlabs_text_norm"] = el_norm
    if isinstance(raw.get("openai_tts_base_url"), str):
        ot_u = raw["openai_tts_base_url"].strip()
        if ot_u:
            cfg["openai_tts_base_url"] = _sanitize_url(ot_u, cfg["openai_tts_base_url"])
    cfg["openai_tts_reuse_key"] = _to_bool(raw.get("openai_tts_reuse_key"), cfg["openai_tts_reuse_key"])
    if isinstance(raw.get("openai_tts_model"), str):
        ot_m = raw["openai_tts_model"].strip()[:120]
        if ot_m:
            cfg["openai_tts_model"] = ot_m
    if isinstance(raw.get("voicevox_base_url"), str):
        vv_u = raw["voicevox_base_url"].strip()
        if vv_u:
            cfg["voicevox_base_url"] = _sanitize_url(vv_u, cfg["voicevox_base_url"])
    cfg["api_profiles"] = []
    features.sanitize(raw, cfg)

    return cfg


def _is_importable_url(key: str, val: Any) -> bool:
    if not isinstance(val, str):
        return False
    if not val.strip():
        return key == "vertex_base_url" and not val  # 빈 글이 「공식 주소」라는 뜻인 칸은 이것뿐이에요.
    return url_origin(_sanitize_url(val, "")) is not None


def filter_importable_config(raw: Any) -> dict[str, Any]:
    """가져오기 JSON에서 비민감·비경로 DEFAULT_CONFIG 키만 화이트리스트로 추출·정규화합니다."""
    if not isinstance(raw, dict):
        return {}
    selected: dict[str, Any] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or k not in DEFAULT_CONFIG:
            continue
        if _is_secret_or_private_config_key(k):
            continue
        if k in _URL_KEYS and not _is_importable_url(k, v):
            continue  # 깨졌거나 빈 주소를 기본 주소로 바꿔 덮지 않고 지금 주소를 둡니다.
        selected[k] = v
    if not selected:
        return {}
    sanitized = _sanitize_config(selected)
    return {k: copy.deepcopy(sanitized[k]) for k in selected}


def export_safe_config(cfg: Any) -> dict[str, Any]:
    """설정 객체에서 시크릿·프로필·목소리 ID·개인 로컬 경로를 제외한 안전한 사본을 반환합니다."""
    return filter_importable_config(cfg)


def _copy_plain(val: Any) -> Any:
    """JSON 값(dict·list·스칼라)만 담긴 설정을 빠르게 깊은 복사합니다."""
    if isinstance(val, dict):
        return {k: (_copy_plain(v) if isinstance(v, (dict, list)) else v) for k, v in val.items()}
    if isinstance(val, list):
        return [_copy_plain(v) if isinstance(v, (dict, list)) else v for v in val]
    return val


def _transactional(fn: Any) -> Any:
    """저장에 실패하면 메모리 상태도 호출 전으로 되돌려 화면과 디스크가 어긋나지 않게 합니다."""

    @functools.wraps(fn)
    def wrapper(self: ConfigStore, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            snap_config = dict(self._config)
            snap_secrets = dict(self._secrets_enc)
            snap_hints = dict(self._key_hints)
            snap_origins = dict(self._key_origins)
            snap_profiles = list(self._profiles)
            snap_profile_hints = dict(self._profile_hints)
            try:
                result = fn(self, *args, **kwargs)
                self._note_ptt_keys_locked(snap_secrets)
                return result
            except BaseException:
                self._config = snap_config
                self._secrets_enc = snap_secrets
                self._key_hints = snap_hints
                self._key_origins = snap_origins
                self._profiles = snap_profiles
                self._profile_hints = snap_profile_hints
                self._invalidate_secrets_cache_locked()
                raise

    return wrapper


_URL_KEYS = ("openai_base_url", "gemini_base_url", "vertex_base_url", "openai_tts_base_url", "voicevox_base_url")
# 키 칸마다 그 키를 보내는 주소 칸. 키는 넣을 때의 서버에만 보내요.
_KEY_URL_FIELDS = {
    "openai": "openai_base_url",
    "gemini": "gemini_base_url",
    "vertex": "vertex_base_url",
    "openai_tts": "openai_tts_base_url",
}
_URL_KEY_INPUTS = {
    "openai_base_url": ("openai_api_key",),
    "gemini_base_url": ("gemini_api_key",),
    "vertex_base_url": ("vertex_sa_json", "vertex_proxy_key"),
    "openai_tts_base_url": ("openai_tts_api_key",),
}
_KEY_SLOTS = {
    "openai_api_key_enc": "openai",
    "gemini_api_key_enc": "gemini",
    "vertex_sa_enc": "vertex",
    "vertex_proxy_key_enc": "vertex",
    "openai_tts_api_key_enc": "openai_tts",
}
_HELD_NAMES = {**_KEY_SLOTS, "vertex_sa_enc": "vertex_sa", "vertex_proxy_key_enc": "vertex_proxy"}  # 화면에 알리는 이름
# 키 보관함(vault_keys.py)의 칸마다 이 앱에 든 키가 있는 자리
_OWN_FIELDS = {
    "openai": "openai_api_key_enc",
    "gemini": "gemini_api_key_enc",
    "vertex": "vertex_sa_enc",
    "elevenlabs": "elevenlabs_api_key_enc",
    "openai_tts": "openai_tts_api_key_enc",
}
_PROVIDER_SLOTS = {"openai_compat": "openai", "gemini_native": "gemini", "vertex_sa": "vertex"}
_OFFICIAL_VERTEX = "official"  # 공식 Vertex 는 지역마다 서버 이름이 달라 한 이름으로 묶어요.


_OFFICIAL_VERTEX_RE = re.compile(r"https://(?:[a-z0-9-]+-)?aiplatform\.googleapis\.com:443")


def _origin_label(url: Any) -> str:
    # 주소 속 계정(user:pass@)은 떼고 서버만 봐요.
    origin = url_origin(re.sub(r"^(https?://)[^/?#]*@", r"\1", str(url or "").strip(), flags=re.IGNORECASE))
    return f"{origin[0]}://{origin[1]}:{origin[2]}" if origin else ""


def key_origin(cfg: dict[str, Any], slot: str) -> str:
    """그 키를 지금 설정으로 보내면 닿는 서버입니다."""
    url = str(cfg.get(_KEY_URL_FIELDS[slot]) or "").strip()
    if slot == "vertex":
        if not url:
            return _OFFICIAL_VERTEX
        url = url.replace("{region}", str(cfg.get("vertex_region") or "global"))
        if _OFFICIAL_VERTEX_RE.fullmatch(_origin_label(url)):
            return _OFFICIAL_VERTEX
    return _origin_label(url)


_ADJUST_SKIP_KEYS = frozenset(
    {"api_profiles", "active_profile_id", "active_session_id", "speaker_avatars", "speaker_colors", "stickers", "sticker_packs", "tts_voice_map"}
)


def describe_adjustments(patch: Any, applied: dict[str, Any]) -> list[dict[str, Any]]:
    """요청한 값과 실제 저장된 값이 다른 설정 항목을 알려 줍니다 (비밀 항목은 제외)."""
    if not isinstance(patch, dict):
        return []
    out: list[dict[str, Any]] = []
    for key, sent in patch.items():
        if key not in DEFAULT_CONFIG or key in _ADJUST_SKIP_KEYS or key not in applied:
            continue
        got = applied[key]
        if isinstance(sent, (dict, list)) or isinstance(got, (dict, list)) or sent is None:
            continue
        if sent == "":
            continue  # 비워 둔 칸은 기본값을 쓰겠다는 뜻이에요.
        if isinstance(got, bool):
            same = _to_bool(sent, not got) == got
        elif isinstance(got, (int, float)) and not isinstance(sent, bool):
            try:
                same = abs(float(sent) - float(got)) < 0.011
            except (TypeError, ValueError, OverflowError):
                same = False
        else:
            a = str(sent).replace("\r\n", "\n").replace("\r", "\n").strip()
            b = str(got if got is not None else "").strip()
            same = a == b or a.rstrip("/") == b or a.lower() == b.lower()
        if not same:
            out.append({"field": key, "requested": str(sent)[:120], "applied": got if not isinstance(got, str) else got[:120]})
    return out


_ENC_VALUE_RE = re.compile(r'"\w+_enc":\s*"([^"]+)"')


class ConfigStore:
    """스레드 안전 설정 저장소 (API 키는 DPAPI 암호문으로만 저장)."""

    def __init__(self, config_path: Path | None = None) -> None:
        self._path = config_path if config_path is not None else (get_data_dir() / "config.json")
        self._lock = threading.RLock()
        self._config: dict[str, Any] = copy.deepcopy(DEFAULT_CONFIG)
        self._secrets_enc: dict[str, str] = {k: "" for k in _SECRET_FIELDS}
        # 키를 넣을 때의 서버. 주소가 다른 서버로 바뀌면 그 키는 보관만 하고 쓰지 않아요.
        self._key_origins: dict[str, str] = {}
        self._profiles: list[dict[str, Any]] = []
        self._profile_hints: dict[str, str] = {}
        self._key_hints: dict[str, str] = {
            "openai": "",
            "gemini": "",
            "vertex_sa_email": "",
            "vertex_proxy": "",
            "elevenlabs": "",
            "openai_tts": "",
        }
        self._load_backup_failed = False
        self._unread = False
        self._file_ok = False  # 디스크의 설정 파일이 제대로 된 내용인지 (직전 사본으로 남겨도 되는지)
        self._unknown: dict[str, Any] = {}
        self._startup_warning: str = ""
        self._secrets_version: int = 0
        self._unprotect_cache: dict[tuple[int, int, str], str] = {}
        self._all_secrets_cache: tuple[int, int, list[str]] | None = None
        self._vault: vault_keys.VaultKeys | None = None  # 이 PC 의 키 보관함(없는 것이 보통)
        self._ptt_turn = 0
        self._ptt_route: tuple[Any, ...] = ()
        self._vault_past: list[str] = []  # 보관함을 끊은 뒤에도 가릴 값. 이미 나간 요청의 오류 글에 남을 수 있어요.
        self._load((0.05, 0.15, 0.4, 0.8, 1.6))
        self._note_ptt_locked(self._config)

    @property
    def unread(self) -> bool:
        """설정 파일이 있는데 아직 못 읽은 상태인지. 이동안은 저장하지 않습니다."""
        with self._lock:
            return self._unread

    def retry_unread(self) -> bool:
        """못 읽었던 설정 파일을 다시 읽습니다. 이번에 읽었으면 True 입니다."""
        with self._lock:
            if not self._unread:
                return False
            self._unread = False
            self._startup_warning = ""
            self._load((), known=True)
            if not self._unread:
                self._note_ptt_locked(self._config)
                self.vault_changed()
            return not self._unread

    def _invalidate_secrets_cache_locked(self) -> None:
        self._secrets_version += 1
        self._unprotect_cache.clear()
        self._all_secrets_cache = None

    def _unprotect_cached_locked(self, encoded: str) -> str:
        if not encoded:
            return ""
        fn = unprotect_secret
        key = (self._secrets_version, id(fn), encoded)
        if key in self._unprotect_cache:
            return self._unprotect_cache[key]
        plain = fn(encoded)
        self._unprotect_cache[key] = plain
        return plain

    @property
    def path(self) -> Path:
        return self._path

    @property
    def startup_warning(self) -> str:
        with self._lock:
            return self._startup_warning

    def _backup_corrupt_file_locked(self) -> bool:
        try:
            if not self._path.is_file() or self._path.stat().st_size <= 0:
                return True
        except OSError:
            return False
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        cand = self._path.with_name(f"config.json.corrupt.{stamp}.bak")
        seq = 1
        while cand.exists() and seq < 1000:
            cand = self._path.with_name(f"config.json.corrupt.{stamp}.{seq}.bak")
            seq += 1
        try:
            shutil.copy2(self._path, cand)
            return True
        except OSError:
            return False

    @property
    def _prev_path(self) -> Path:
        return self._path.with_name(f"{self._path.name}.prev")

    def _keep_prev_copy_locked(self) -> str:
        """설정이 비었거나 깨졌을 때, 직전 사본을 다음 저장이 덮지 못할 이름으로 옮기고 알릴 말을 돌려줍니다."""
        if not self._prev_path.is_file():
            return ""
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        kept = self._path.with_name(f"{self._path.name}.prev.{stamp}.bak")
        try:
            replace_with_retry(self._prev_path, kept)
        except OSError:
            return ""
        return f" 바로 전 설정은 자료 폴더의 {kept.name} 에 있어요. 투위치를 끄고 이름을 {self._path.name} 으로 바꾸면 돌아와요."

    def _blank_in_rescue_copies_locked(self, gone: list[str]) -> None:
        """설정이 깨졌을 때 남긴 사본(.corrupt · .prev 의 .bak)에서도 지운 키만 비웁니다. 되살릴 때 쓸 나머지 설정은 그대로 둬요."""
        for pattern in ("corrupt", "prev"):
            for copy in self._path.parent.glob(f"{self._path.name}.{pattern}.*.bak"):
                try:
                    old = copy.read_bytes()
                    new = old
                    for enc in gone:
                        new = new.replace(enc.encode("utf-8"), b"")
                    if new != old:
                        atomic_write_bytes(copy, new, durable=False)
                except OSError:
                    continue  # 잠긴 사본 하나 때문에 키 지우기가 막히지 않게 해요.

    def _write_file_locked(self, payload: dict[str, Any]) -> None:
        """저장하면서 바로 전 내용을 사본 하나로 남깁니다. 지우거나 바꾼 키가 사본에 남으면 사본도 지워요."""
        old: bytes = b""
        if self._file_ok:
            try:
                old = self._path.read_bytes()
            except OSError:
                # 앞 내용을 못 봤으면 지운 키가 사본에 남는지 알 수 없어, 사본을 치워요.
                try:
                    self._prev_path.unlink(missing_ok=True)
                except OSError:
                    pass
        atomic_write_json(self._path, payload)
        self._file_ok = True
        try:
            text = json.dumps(payload, ensure_ascii=False)
            # 이번에 빠진 암호문이 하나라도 있으면 옛 사본을 남기지 않아요.
            gone = [enc for enc in _ENC_VALUE_RE.findall(old.decode("utf-8", "replace")) if enc not in text]
            if gone:
                self._blank_in_rescue_copies_locked(gone)
                self._prev_path.unlink(missing_ok=True)
            elif old:
                atomic_write_bytes(self._prev_path, old, durable=False)
        except OSError:
            pass  # 사본은 덤이에요. 설정은 이미 저장했어요.

    def _load(self, retry_delays: tuple[float, ...], *, known: bool = False) -> None:
        """known=True 는 설정 파일이 있는 것을 이미 아는 경우입니다. 그때는 파일이 안 보여도 첫 실행으로 치지 않습니다."""
        with self._lock:
            self._invalidate_secrets_cache_locked()
            raw: Any = None
            read_error: OSError | None = None
            for delay in (*retry_delays, None):
                try:
                    raw_bytes = self._path.read_bytes()
                    read_error = None
                    break
                except OSError as exc:
                    if isinstance(exc, FileNotFoundError) and not known:
                        return
                    known = True
                    read_error = exc
                    if delay is not None:
                        time.sleep(delay)
            if read_error is not None:
                # 잠금·권한 때문에 못 읽은 것은 손상이 아니에요. 다시 읽을 때까지 원본을 절대 덮어쓰지 않습니다.
                self._unread = True
                if isinstance(read_error, FileNotFoundError):
                    self._startup_warning = "설정 파일이 잠깐 보이지 않아 기본값으로 보여 드려요. 다시 나타나면 불러올게요. 파일을 일부러 지웠다면 투위치를 껐다 켜 주세요."
                    return
                self._startup_warning = "설정 파일을 읽지 못해 잠시 기본값으로 보여 드려요. 저장된 설정은 그대로 있고, 읽히는 대로 다시 불러올게요. 다른 프로그램이 config.json을 열고 있는지 확인해 주세요."
                return
            if not raw_bytes.strip():
                self._startup_warning = "설정 파일이 비어 있어 기본값으로 불러왔어요." + self._keep_prev_copy_locked()
                return
            try:
                raw = json.loads(raw_bytes.decode("utf-8-sig"))
            except Exception:
                if not self._backup_corrupt_file_locked():
                    self._load_backup_failed = True
                    self._startup_warning = "설정 파일이 손상되었고 백업에도 실패해 덮어쓰기를 중단했어요. config.json을 먼저 확인해 주세요."
                else:
                    self._startup_warning = "설정 파일이 손상되어 백업(.corrupt.*.bak) 후 기본값으로 불러왔어요." + self._keep_prev_copy_locked()
                return
            if not isinstance(raw, dict):
                if not self._backup_corrupt_file_locked():
                    self._load_backup_failed = True
                    self._startup_warning = "설정 파일이 손상되었고 백업에도 실패해 덮어쓰기를 중단했어요. config.json을 먼저 확인해 주세요."
                else:
                    self._startup_warning = "설정 파일이 손상되어 백업(.corrupt.*.bak) 후 기본값으로 불러왔어요." + self._keep_prev_copy_locked()
                return
            self._file_ok = True
            self._config = _sanitize_config(raw)
            known = {*DEFAULT_CONFIG, *_SECRET_FIELDS, "api_profiles", "key_origins"}
            self._unknown = {k: v for k, v in raw.items() if k not in known}  # 새 판이 적은 칸은 그대로 돌려 적어요.
            for field in _SECRET_FIELDS:
                val = raw.get(field, "")
                self._secrets_enc[field] = val if isinstance(val, str) else ""
            raw_origins = raw.get("key_origins")
            legacy = not isinstance(raw_origins, dict)  # 3.7.4 까지의 파일에는 없어요. 지금 주소의 키로 봐요.
            self._key_origins = {}
            for slot in _KEY_URL_FIELDS:
                kept = None if legacy else raw_origins.get(slot)
                self._key_origins[slot] = kept if isinstance(kept, str) else (key_origin(self._config, slot) if legacy else "")
            if (
                legacy
                and self._config["openai_tts_reuse_key"]
                and self._config["tts_provider"] == "openai_tts"
                and not self._secrets_enc["openai_tts_api_key_enc"]
            ):  # 정말로 본 키를 음성에 쓰고 있던 사람만 이어 줘요.
                self._key_origins["tts_reuse"] = key_origin(self._config, "openai_tts")
            elif not legacy and isinstance(raw_origins.get("tts_reuse"), str):
                self._key_origins["tts_reuse"] = raw_origins["tts_reuse"]
            # 힌트 계산 (DPAPI 복호화 실패 시 암호문 보존 + 경고)
            oa_plain = unprotect_secret(self._secrets_enc["openai_api_key_enc"])
            gm_plain = unprotect_secret(self._secrets_enc["gemini_api_key_enc"])
            vp_plain = unprotect_secret(self._secrets_enc["vertex_proxy_key_enc"])
            sa_plain = unprotect_secret(self._secrets_enc["vertex_sa_enc"])
            el_plain = unprotect_secret(self._secrets_enc["elevenlabs_api_key_enc"])
            ot_plain = unprotect_secret(self._secrets_enc["openai_tts_api_key_enc"])
            self._key_hints["openai"] = mask_key_hint(oa_plain)
            self._key_hints["gemini"] = mask_key_hint(gm_plain)
            self._key_hints["vertex_proxy"] = mask_key_hint(vp_plain)
            self._key_hints["elevenlabs"] = mask_key_hint(el_plain)
            self._key_hints["openai_tts"] = mask_key_hint(ot_plain)
            self._key_hints["vertex_sa_email"] = ""
            dpapi_failed = False
            sa_invalid = False
            for field, plain in (
                ("openai_api_key_enc", oa_plain),
                ("gemini_api_key_enc", gm_plain),
                ("vertex_proxy_key_enc", vp_plain),
                ("elevenlabs_api_key_enc", el_plain),
                ("openai_tts_api_key_enc", ot_plain),
            ):
                if self._secrets_enc[field] and not plain:
                    dpapi_failed = True
            if sa_plain:
                try:
                    sa_obj = parse_vertex_sa_json(sa_plain)
                    self._key_hints["vertex_sa_email"] = mask_email_hint(sa_obj["client_email"])
                except Exception:
                    sa_invalid = True
            elif self._secrets_enc["vertex_sa_enc"]:
                dpapi_failed = True

            # 저장된 API 연결 프로필 복원
            raw_profiles = raw.get("api_profiles")
            loaded_profiles: list[dict[str, Any]] = []
            seen_pids: set[str] = set()
            if isinstance(raw_profiles, list):
                for item in raw_profiles:
                    if len(loaded_profiles) >= MAX_API_PROFILES:
                        break
                    if not isinstance(item, dict):
                        continue
                    pid = str(item.get("id") or "").strip()[:32]
                    if not pid or pid in seen_pids:
                        continue
                    prov = str(item.get("provider") or "").strip()
                    if prov not in VALID_PROVIDERS:
                        continue
                    seen_pids.add(pid)
                    api_enc = str(item.get("api_key_enc") or "") if isinstance(item.get("api_key_enc"), str) else ""
                    px_enc = str(item.get("proxy_key_enc") or "") if isinstance(item.get("proxy_key_enc"), str) else ""
                    sa_enc = str(item.get("sa_json_enc") or "") if isinstance(item.get("sa_json_enc"), str) else ""
                    api_plain = unprotect_secret(api_enc) if api_enc else ""
                    if api_enc and not api_plain:
                        dpapi_failed = True
                    if px_enc and not unprotect_secret(px_enc):
                        dpapi_failed = True
                    if sa_enc:
                        sp = unprotect_secret(sa_enc)
                        if not sp:
                            dpapi_failed = True
                        else:
                            try:
                                parse_vertex_sa_json(sp)
                            except Exception:
                                sa_invalid = True
                    b_url_raw = str(item.get("base_url") or "").strip()
                    b_url = "" if not b_url_raw else _sanitize_url(b_url_raw, "")
                    prof = {
                        "id": pid,
                        "name": (str(item.get("name") or "").strip() or f"{prov} 프로필")[:40],
                        "provider": prov,
                        "base_url": b_url,
                        "model": str(item.get("model") or "").strip()[:160],
                        "region": str(item.get("region") or ("global" if prov == "vertex_sa" else "")).strip()[:64],
                        "project_id": str(item.get("project_id") or "").strip()[:160],
                        "api_key_enc": api_enc,
                        "proxy_key_enc": px_enc,
                        "sa_json_enc": sa_enc,
                        "from_vault": item.get("from_vault") is True,
                        **{
                            name: vault_keys.clean_picks({_PROVIDER_SLOTS[prov]: item.get(name)}, []).get(_PROVIDER_SLOTS[prov], {})
                            for name in ("vault_pick", "vault_used")
                        },
                        "updated_at": str(item.get("updated_at") or "").strip()[:40],
                    }
                    loaded_profiles.append(prof)
                    self._profile_hints[pid] = mask_key_hint(api_plain)
            self._profiles = loaded_profiles
            if self._config["active_profile_id"] and self._config["active_profile_id"] not in seen_pids:
                self._config["active_profile_id"] = ""
            if dpapi_failed:
                self._startup_warning = "일부 저장된 API 키를 복호화하지 못했어요(암호문은 보존됨). 다른 Windows 계정으로 옮겼다면 키를 다시 입력해 주세요."
            elif sa_invalid:
                self._startup_warning = "일부 저장된 서비스 계정 설정을 확인하지 못했어요(원본은 보존됨). 설정을 다시 확인해 주세요."

    def _public_profile(self, prof: dict[str, str]) -> dict[str, Any]:
        pid = prof["id"]
        return {
            "id": pid,
            "name": prof["name"],
            "provider": prof["provider"],
            "base_url": prof["base_url"],
            "model": prof["model"],
            "region": prof["region"],
            "project_id": prof["project_id"],
            "has_api_key": bool(prof.get("api_key_enc")),
            "api_key_hint": self._profile_hints.get(pid, ""),
            "has_proxy_key": bool(prof.get("proxy_key_enc")),
            "has_sa_json": bool(prof.get("sa_json_enc")),
            "from_vault": bool(prof.get("from_vault")),
            "updated_at": prof.get("updated_at", ""),
        }

    def _save_locked(
        self,
        *,
        config: dict[str, Any] | None = None,
        secrets_enc: dict[str, str] | None = None,
        key_origins: dict[str, str] | None = None,
    ) -> None:
        if self._unread:
            raise OSError("설정 파일을 아직 읽지 못해서 저장하지 않았어요. 저장된 설정을 다시 불러온 뒤에 바꿔 주세요.")
        if self._load_backup_failed:
            if not self._backup_corrupt_file_locked():
                raise OSError("손상된 기존 config.json 백업에 실패해 덮어쓰기를 중단했습니다.")
            self._load_backup_failed = False
        cfg_src = self._config if config is None else config
        enc_src = self._secrets_enc if secrets_enc is None else secrets_enc
        payload = {**self._unknown, **_copy_plain(cfg_src)}
        payload["api_profiles"] = [
            {
                "id": p["id"],
                "name": p["name"],
                "provider": p["provider"],
                "base_url": p["base_url"],
                "model": p["model"],
                "region": p["region"],
                "project_id": p["project_id"],
                "api_key_enc": p.get("api_key_enc", ""),
                "proxy_key_enc": p.get("proxy_key_enc", ""),
                "sa_json_enc": p.get("sa_json_enc", ""),
                **({"from_vault": True} if p.get("from_vault") else {}),
                **{name: dict(p[name]) for name in ("vault_pick", "vault_used") if p.get(name)},
                "updated_at": p.get("updated_at", ""),
            }
            for p in self._profiles
        ]
        for field in _SECRET_FIELDS:
            if enc_src.get(field):
                payload[field] = enc_src[field]
        payload["key_origins"] = dict(self._key_origins if key_origins is None else key_origins)
        # 절대 평문 키 키명이 포함되지 않도록 보장
        for forbidden in (
            "openai_api_key",
            "gemini_api_key",
            "api_key",
            "vertex_sa_json",
            "vertex_sa",
            "vertex_proxy_key",
            "elevenlabs_api_key",
            "openai_tts_api_key",
            "private_key",
            "access_token",
        ):
            payload.pop(forbidden, None)
        self._write_file_locked(payload)
        self._note_ptt_locked(cfg_src)

    def _note_ptt_keys_locked(self, previous: dict[str, str]) -> None:
        """같은 서버에서 받아쓰기 계정만 바꾼 경우도 앞에 한 말을 취소해요."""
        if not self._config.get("ptt_enabled"):
            return
        slot = _PROVIDER_SLOTS.get(self._config.get("provider"), "openai")
        if any(previous.get(field) != self._secrets_enc.get(field) for field, name in _KEY_SLOTS.items() if name == slot):
            self._ptt_turn += 1

    def _note_ptt_locked(self, cfg: dict[str, Any]) -> None:
        """제대로 저장한 순간에만 회차를 바꿔요. 빠르게 껐다 켜도 앞에 한 말은 보내지 않아요."""
        slot = _PROVIDER_SLOTS.get(cfg.get("provider"), "openai")
        route = (
            cfg.get("ptt_enabled"), cfg.get("ptt_key"), cfg.get("ptt_way"), slot,
            cfg.get(_KEY_URL_FIELDS[slot]), cfg.get("active_profile_id"),
            cfg.get("key_vault"), slot in (cfg.get("key_vault_own") or ()),
            ((cfg.get("key_vault_pick") or {}).get(slot) or {}).get("id"),
            cfg.get("vertex_project_id") if slot == "vertex" else None,
            cfg.get("vertex_region") if slot == "vertex" else None,
            cfg.get("provider"), slot in (cfg.get("key_vault_ok") or ()),
            slot in (cfg.get("key_vault_wait") or ()), slot in (cfg.get("key_vault_no") or ()),
            ((cfg.get("key_vault_used") or {}).get(slot) or {}).get("id"),
        )
        if self._ptt_route != route:
            first = (self._ptt_route[:-1] == route[:-1] and not self._ptt_route[-1] and route[-1]
                     and not self._secrets_enc.get(_OWN_FIELDS[slot]))
            self._ptt_route = route
            if not first:  # 기다리던 첫 키를 방금 받은 경우는 계정을 바꾼 것이 아니에요.
                self._ptt_turn += 1

    @property
    def ptt_turn(self) -> int:
        with self._lock:
            return self._ptt_turn

    def ptt_start(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            return self._ptt_turn, self.get_config()

    def get_config(self) -> dict[str, Any]:
        """내부용 설정 사본(시크릿 미포함)을 반환합니다."""
        with self._lock:
            return _copy_plain(self._config)

    def _key_usable_locked(self, field: str) -> bool:
        """저장된 키가 있고, 그 키를 넣을 때의 서버로 보내는지 봅니다."""
        if not self._secrets_enc.get(field):
            return False
        slot = _KEY_SLOTS.get(field)
        dest = "" if slot is None else key_origin(self._config, slot)
        return slot is None or (bool(dest) and self._key_origins.get(slot, "") == dest)

    def _usable_key_locked(self, field: str) -> str:
        return self._unprotect_cached_locked(self._secrets_enc[field]) if self._key_usable_locked(field) else ""

    def _tts_reuse_ok_locked(self, cfg: dict[str, Any] | None = None) -> bool:
        """본 연결 키를 음성 주소로 보내도 되는지. 같은 서버이거나 예전부터 그렇게 쓰던 서버만 됩니다."""
        dest = key_origin(self._config if cfg is None else cfg, "openai_tts")
        return bool(dest) and dest in (self._key_origins.get("openai"), self._key_origins.get("tts_reuse"))

    def to_public_dict(self) -> dict[str, Any]:
        """UI/API 응답용 공개 설정 딕셔너리(평문·암호문 키 미포함)."""
        with self._lock:
            out = _copy_plain(self._config)
            out.pop("livechat_secret_enc", None)  # 잠근 등록 값은 화면으로 보내지 않아요.
            out["ended_models"] = models.ended_choices(self._config)
            out["openai_tts_models"] = [m["id"] for m in models.openai_tts_models()]
            out["has_openai_key"] = self._key_usable_locked("openai_api_key_enc")
            out["openai_key_hint"] = self._key_hints["openai"]
            out["has_gemini_key"] = self._key_usable_locked("gemini_api_key_enc")
            out["gemini_key_hint"] = self._key_hints["gemini"]
            out["has_vertex_sa"] = self._key_usable_locked("vertex_sa_enc")
            out["vertex_sa_email_hint"] = self._key_hints["vertex_sa_email"]
            out["has_vertex_proxy_key"] = self._key_usable_locked("vertex_proxy_key_enc")
            out["vertex_proxy_key_hint"] = self._key_hints["vertex_proxy"]
            out["has_elevenlabs_key"] = bool(self._secrets_enc["elevenlabs_api_key_enc"])
            out["elevenlabs_key_hint"] = self._key_hints["elevenlabs"]
            out["has_openai_tts_key"] = self._key_usable_locked("openai_tts_api_key_enc")
            out["openai_tts_key_hint"] = self._key_hints["openai_tts"]
            # 주소가 다른 서버로 바뀌어 쓰지 않고 보관만 하는 키
            out["held_keys"] = [name for f, name in _HELD_NAMES.items() if self._secrets_enc.get(f) and not self._key_usable_locked(f)]
            out["key_vault_info"] = self.vault_info()
            out["api_profiles"] = [self._public_profile(p) for p in self._profiles]
            out["active_profile_id"] = self._config.get("active_profile_id", "")
            return out

    def export_safe_config(self) -> dict[str, Any]:
        """공유·백업에 안전한 비민감 설정 사본을 반환합니다."""
        with self._lock:
            return export_safe_config(self._config)

    # --- 키 보관함 ---
    # 칸마다 보관함에 맞는 키가 있으면 그것을 먼저 써요. 이 앱에 든 키는 지우지 않고, 사용자가 고르면(key_vault_own) 그것을 써요.
    # 보관함 키를 쓰던 칸(key_vault_used)은 그 키가 없어져도 말없이 이 앱에 든 키로 안 넘어가요. 규칙은 이음 부품의 decide 예요.
    # 아직 안 보냈어도 화면에 보관함 키로 보이면 쓰던 칸이에요. 그래서 키를 받을 때와 설정이 바뀔 때 바로 적어요(_note_shown_locked).
    def attach_vault(self, vault: Any) -> None:
        with self._lock:
            if self._vault is not None:
                self._vault_past = list(dict.fromkeys([*self._vault_past, *self._vault.secrets()]))
            self._vault = None if vault is None else vault_keys.VaultKeys(vault)

    def vault_changed(self) -> None:
        """보관함에서 키를 받았거나 보관함 상태가 바뀌었을 때 불러요."""
        with self._lock:
            if self._note_shown_locked():
                self._save_used_locked()

    def _choice_locked(self, slot: str, cfg: dict[str, Any]) -> tuple[str, str, dict[str, str]]:
        """이 칸에서 고른 것: ("auto" | "own" | "vault", 고른 칸, 고른 보관함 키의 번호와 이름표)."""
        pick = (cfg.get("key_vault_pick") or {}).get(slot)
        if pick:
            return "vault", slot, pick
        if slot in (cfg.get("key_vault_own") or []) and (
            self._own_key_locked(slot, cfg) or self._secrets_enc[_OWN_FIELDS[slot]] or slot in (cfg.get("key_vault_no") or [])
            or (not self._keyless_locked(slot, cfg) and (self._vault is None or self._vault.state != "on"))
        ):
            return "own", slot, {}  # 직접 넣은 키를 고른 다음 그 키를 지운 칸은 아래에서 다시 물어봐요.
        if self._shares_chat_key_locked(slot, cfg):
            # 채팅 키를 음성에도 같이 쓰는 때는 채팅에서 고른 것을 따라요. 음성이 그 키를 못 보내는 서버면 그 키의 자리가 아니라서 자동이에요.
            chat = self._choice_locked("openai", cfg)
            dest = key_origin(cfg, "openai_tts")
            shared = {key_origin(cfg, "openai")}
            if chat[0] == "own":
                shared |= {self._key_origins.get("openai"), self._key_origins.get("tts_reuse")}
            if chat[0] != "auto" and dest and (dest in shared or (chat[0] == "vault" and self._voice_follows_locked(chat[2], cfg))):
                return chat
        return "own" if self._unasked_locked(slot, cfg) else "auto", slot, {}

    def _unasked_locked(self, slot: str, cfg: dict[str, Any]) -> bool:
        """직접 넣은 키를 쓰던 칸인데 보관함 키로 바꿔도 되는지 아직 답을 못 들었는지. 답을 듣기 전에는 직접 넣은 키 그대로예요.

        주소를 바꾸거나 키를 지워서 지금 보낼 키가 없어도, 보관함 키가 있으면 말없이 쓰지 않고 먼저 물어봐요.
        「지금 쓰는 키 그대로」라고 답했던 칸도 그 키를 못 보내게 되면 똑같이 다시 물어봐요(_asking_locked).
        """
        agreed = cfg.get("key_vault_ok") or []
        if slot in agreed or (not self._secrets_enc[_OWN_FIELDS[slot]] and self._follows_chat_answer_locked(slot, cfg)):
            return False
        if not self._own_key_locked(slot, cfg):
            return self._had_own_locked(slot, cfg) and self._decide_locked(slot, cfg, auto=True)["from"] == "vault"
        return not self._follows_chat_answer_locked(slot, cfg)

    def _follows_chat_answer_locked(self, slot: str, cfg: dict[str, Any]) -> bool:
        """채팅과 같은 서버에서 채팅 키를 같이 쓰는 음성이라, 채팅에서 보관함 키를 써도 된다고 한 답을 따르는지."""
        shares = self._shares_chat_key_locked(slot, cfg) and key_origin(cfg, slot) == key_origin(cfg, "openai")
        return shares and ("openai" in cfg["key_vault_ok"] or "openai" in cfg["key_vault_pick"])

    def _had_own_locked(self, slot: str, cfg: dict[str, Any]) -> bool:
        """지금은 못 보내도 직접 넣은 키를 쓰던 칸인지. 그 키를 쓰기로 고른 칸과, 답하기 전에 키가 없어진 칸(key_vault_wait)도 들어가요."""
        if self._secrets_enc[_OWN_FIELDS[slot]] or slot in (cfg.get("key_vault_own") or []) or slot in (cfg.get("key_vault_wait") or []):
            return True
        reuses = slot == "openai_tts" and cfg.get("openai_tts_reuse_key", True) and "openai" not in (cfg.get("key_vault_ok") or [])
        return bool(reuses) and self._had_own_locked("openai", cfg)

    def _asking_locked(self) -> list[dict[str, Any]]:
        """보관함 키로 바꿀지 물어볼, 지금 쓰는 칸들과 바꾸면 쓸 보관함 키의 이름표. own 은 지금 보낼 수 있는 직접 넣은 키가 있는지예요.

        보낼 키가 있을 때 한 번, 그 키를 못 보내게 되면(지움 · 주소나 프로필을 바꿈) 다시 물어요. 그때도 「쓰지 않기」면 그대로 멈춰요(key_vault_no).
        """
        out: list[dict[str, Any]] = []
        cfg = self._config
        in_use = self._in_use_locked()
        led = [self._choice_locked(slot, cfg)[1] for slot in in_use if slot in _OWN_FIELDS]  # 채팅은 다른 회사인데 음성만 이 칸의 키를 같이 쓰는 때
        for slot, name in vault_text.SLOTS.items():
            own = bool(self._own_key_locked(slot, cfg))
            if slot not in in_use and (own or slot not in led):
                continue  # 안 쓰는 칸은 켤 때 물어봐요.
            answered = slot in cfg["key_vault_own"] and (own or slot in cfg["key_vault_no"])
            if answered or self._choice_locked(slot, cfg)[:2] != ("own", slot):
                continue
            got = self._decide_locked(slot, auto=True)
            if got["from"] == "vault" and not got["key"]["refused"]:
                out.append({"slot": slot, "name": name, "label": vault_keys.label_of(got["key"]), "own": own})
        return out

    def _own_side_locked(self) -> list[str]:
        """직접 넣은 키를 쓰던 칸들. 바꾸기 전에 받아 두었다가 바꾼 다음 _settle_own_locked 에 줘요."""
        return [s for s in vault_keys.SLOTS if self._choice_locked(s, self._config)[0] == "own" or (self._never_chose_locked(s) and self._had_own_locked(s, self._config))]

    def _settle_own_locked(self, was: list[str], declined: set[str] = frozenset()) -> None:
        """설정이나 프로필을 바꾼 다음 늘 불러요. 직접 넣은 키를 쓰던 칸(was)은 그 키가 어떻게 없어졌든 말없이 보관함 키로 안 넘어가요.

        declined 는 방금 직접 넣은 키를 고른 칸이에요. 보낼 키가 없는데도 골랐으면 「쓰지 않기」라서, 키가 다시 생길 때까지 안 물어요.
        """
        cfg = self._config
        cfg["key_vault_no"] = [
            s for s in vault_keys.SLOTS if s in cfg["key_vault_own"] and (s in declined or s in cfg["key_vault_no"]) and not self._own_key_locked(s, cfg)
        ]
        answered = {*cfg["key_vault_ok"], *cfg["key_vault_own"], *cfg["key_vault_pick"]}
        cfg["key_vault_wait"] = [s for s in vault_keys.SLOTS if s in cfg["key_vault_wait"] and s not in answered]
        for slot in was:  # 채팅 칸이 먼저예요. 채팅 키를 같이 쓰는 음성은 채팅이 물어보는 중이면 따로 안 적어요.
            if slot not in answered and not self._had_own_locked(slot, cfg) and not self._follows_chat_answer_locked(slot, cfg):
                cfg["key_vault_wait"] = [*cfg["key_vault_wait"], slot]

    def _voice_follows_locked(self, pick: dict[str, str], cfg: dict[str, Any]) -> bool:
        """채팅 주소만 다른 서버로 바뀌었을 때, 채팅에서 고른 보관함 키가 음성에도 쓰이던 키인지."""
        url = self._vault_url("openai_tts", cfg)
        if self._vault is not None and self._vault.holds(pick["id"]):
            return pick["id"] in [key["id"] for key in self._vault.offers(vault_keys.ask_of("openai_tts", url, "auto", {}, "", {}, []))]
        # 그 키가 사라져서 알 수 없으면, 음성이 딴 키를 쓰던 것이 분명할 때만 자동으로 둬요.
        used = self._config["key_vault_used"].get("openai_tts")
        return not is_local_url(url) and used is not None and used["id"] == pick["id"]

    def _own_ready_locked(self, slot: str, cfg: dict[str, Any]) -> str:
        """직접 넣은 키를 지금 주소로 보낼 수 있으면 빈 글, 아니면 까닭(key_vault.STOPS)."""
        enc = self._secrets_enc.get(_OWN_FIELDS[slot], "")
        plain = self._unprotect_cached_locked(enc) if enc else ""
        if not plain or (slot == "vertex" and self._parse_sa_locked(plain) is None):
            return "gone"
        if slot == "elevenlabs":
            return ""
        origin = key_origin(cfg, slot)
        return "" if origin and self._key_origins.get(slot, "") == origin else "unfit"

    def _own_key_locked(self, slot: str, cfg: dict[str, Any]) -> str:
        """이 칸에서 지금 주소로 보낼 수 있는, 이 앱에 든 키. 음성은 따로 넣은 키가 없으면 같이 쓰기로 한 채팅 키예요."""
        if not self._own_ready_locked(slot, cfg):
            return self._unprotect_cached_locked(self._secrets_enc[_OWN_FIELDS[slot]])
        return self.get_tts_reuse_key(cfg) if slot == "openai_tts" and cfg.get("openai_tts_reuse_key", True) else ""

    def _shares_chat_key_locked(self, slot: str, cfg: dict[str, Any]) -> bool:
        """따로 넣은 키 없이 채팅 키를 같이 쓰는 음성인지."""
        return slot == "openai_tts" and bool(cfg.get("openai_tts_reuse_key", True)) and bool(self._own_ready_locked(slot, cfg))

    def _ask_locked(self, slot: str, cfg: dict[str, Any], tried: list[str], auto: bool) -> tuple[str, str, dict[str, Any]]:
        """(고른 것, 고른 칸, 이음 부품에 물을 것). auto 는 고른 것과 상관없이 자동일 때를 볼 때 줘요."""
        kind, at, pick = ("auto", slot, {}) if auto else self._choice_locked(slot, cfg)
        url = self._vault_url(slot, cfg)
        used = self._config["key_vault_used"].get(slot) or {}
        if not used and kind == "auto" and self._shares_chat_key_locked(slot, cfg) and key_origin(cfg, slot) == key_origin(cfg, "openai"):
            used = self._config["key_vault_used"].get("openai") or {}  # 채팅이 멈췄는데 같은 키를 쓰는 음성만 직접 넣은 채팅 키로 나가면 안 돼요.
        return kind, at, vault_keys.ask_of(slot, url, kind, pick, self._own_key_locked(slot, cfg), used, tried)

    @staticmethod
    def _keyless_locked(slot: str, cfg: dict[str, Any]) -> bool:
        return is_local_url(cfg.get(_KEY_URL_FIELDS.get(slot, "")))

    def _decide_locked(
        self, slot: str, cfg: dict[str, Any] | None = None, *, waited: bool = True, tried: list[str] | None = None, auto: bool = False
    ) -> dict[str, Any]:
        """이 칸에서 어느 키로 보낼지. 이음 부품의 답에 kind(고른 것) · at(고른 칸)을 더해 줘요. 기다리지 않아요."""
        cfg = self._config if cfg is None else cfg
        kind, at, ask = self._ask_locked(slot, cfg, tried or [], auto)
        paused = not self._config.get("key_vault", True)
        if self._vault is None:
            got = key_vault.decide({"state": "none", "paused": paused}, ask, waited)
        else:
            got = self._vault.decide(ask, waited, paused)
        if kind == "own" and got.get("stop") == "gone":
            got["stop"] = self._own_ready_locked(at, cfg) or "unfit"
            unread = at in (cfg.get("key_vault_own") or []) and self._secrets_enc[_OWN_FIELDS[at]]
            if not unread and self._keyless_locked(slot, cfg):
                got["stop"] = "unfit"  # 넣은 키가 없을 뿐이에요. 내 PC 의 서버에는 답하기 전에도, 「쓰지 않기」 뒤에도 키 없이 보내요.
        if self._keyless_locked(slot, cfg) and ((kind != "vault" and got.get("stop") == "unfit") or (kind == "auto" and not tried and not ask["own"])):
            got = {"key": got.get("key"), "from": got.get("from", "")}  # 내 PC 의 서버는 키 없이도 써요. 넘어갈 다른 키도 없을 때만이에요.
        return {**got, "kind": kind, "at": at}

    @staticmethod
    def _value_of(got: dict[str, Any]) -> str:
        return got["key"]["value"] if got["from"] == "vault" else got["key"] or ""

    def _stop_of(self, got: dict[str, Any]) -> dict[str, Any] | None:
        """멈춤을 화면 글로. keep 이 있으면 「직접 넣은 키로 계속」 단추를 보여요."""
        if not got.get("stop"):
            return None
        said = key_vault.stop_say(got, own=got["kind"] == "own")
        return {"via": got["at"], "label": got["label"], "stop": got["stop"], "why": got.get("why", got["stop"]), **said}

    def _stop_locked(self, slot: str, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """이 칸에서 쓸 키가 없어져 멈췄으면 {via, label, stop, why, text, keep}. 이때는 다른 키로 보내지 않아요."""
        return self._stop_of(self._decide_locked(slot, cfg))

    def key_stop(self, provider: str | None = None, cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """AI 연결이 멈췄으면 그 까닭. cfg 는 저장 전 설정으로 시험할 때 줘요."""
        with self._lock:
            return self._stop_locked(_PROVIDER_SLOTS.get(provider or self._config["provider"], "openai"), cfg)

    def tts_key_stop(self, provider: str | None = None, *, reuse: bool | None = None, base_url: str = "") -> dict[str, Any] | None:
        """음성이 멈췄으면 그 까닭."""
        with self._lock:
            slot = str(provider or self._config.get("tts_provider") or "")
            return self._stop_locked(slot, self._tts_cfg_locked(reuse, base_url)) if slot in ("elevenlabs", "openai_tts") else None

    def wait_for_key(self, provider: str | None = None, cfg: dict[str, Any] | None = None, *, still_allowed: Callable[[], bool] | None = None) -> str:
        """AI 로 보내기 바로 전에 불러요. 보낼 수 있으면 빈 글, 멈췄으면 알릴 말. 보관함이 잠깐 없는 것이면 한 번만 기다려요. 잠금을 쥔 채 부르지 않아요."""
        return self._wait(lambda: (_PROVIDER_SLOTS.get(provider or self._config["provider"], "openai"), cfg or self._config),
                          remember=cfg is None, still_allowed=still_allowed)

    def wait_for_tts_key(self, provider: str, *, reuse: bool | None = None, base_url: str = "", remember: bool = True) -> str:
        """음성 서버로 보내기 바로 전에 불러요. 나머지는 wait_for_key 와 같아요."""
        return self._wait(lambda: (provider, self._tts_cfg_locked(reuse, base_url)), remember=remember) if provider in ("elevenlabs", "openai_tts") else ""

    def _wait(self, where: Callable[[], tuple[str, dict[str, Any]]], *, remember: bool = True,
              still_allowed: Callable[[], bool] | None = None) -> str:
        if still_allowed is not None and not still_allowed():
            return ""
        with self._lock:
            slot, cfg = where()
            first_slot = slot
            vault, paused = self._vault, not self._config.get("key_vault", True)
            waits = bool(self._decide_locked(slot, cfg, waited=False).get("wait"))
            ask = self._ask_locked(slot, cfg, [], False)[2]
        if waits and vault is not None:
            vault.wait(ask, paused)
        if still_allowed is not None and not still_allowed():
            return ""
        with self._lock:
            slot, cfg = where()  # 기다리는 사이에 고른 것이 바뀌었을 수 있어요.
            got = self._decide_locked(slot, cfg)
            actual = self._config
            if (remember and slot == first_slot and self._vault_url(slot, cfg) == self._vault_url(slot, actual)
                    and self._choice_locked(slot, cfg) == self._choice_locked(slot, actual)
                    and (slot != "openai_tts" or cfg.get("openai_tts_reuse_key") == actual.get("openai_tts_reuse_key"))):
                self._note_used_locked(slot, got)
            stop = self._stop_of(got)
            return stop["text"] if stop else ""

    @staticmethod
    def _used_of(got: dict[str, Any]) -> dict[str, str]:
        return {"id": got["key"]["id"], "label": vault_keys.label_of(got["key"])} if got["from"] == "vault" else {}

    def _note_used_locked(self, slot: str, got: dict[str, Any]) -> None:
        """이 칸이 보관함 키를 썼다고 이 PC 에만 적어요."""
        if self._remember_used_locked(slot, got):
            self._save_used_locked()

    def _note_shown_locked(self) -> bool:
        """화면에 보관함 키를 쓴다고 보이는 칸을 적어요. 저장은 부른 쪽이 해요. 안 쓰고 이 앱에 든 키도 없는 칸은 넘어갈 키가 없어서 빼요."""
        in_use = self._in_use_locked()
        slots = [slot for slot, field in _OWN_FIELDS.items() if slot in in_use or self._secrets_enc[field]]
        return any([self._remember_used_locked(slot, self._decide_locked(slot)) for slot in slots])

    def _remember_used_locked(self, slot: str, got: dict[str, Any]) -> bool:
        """쓰는 보관함 키를 메모리에 적어요. 쓰고 있는 연결 프로필도 함께 기억해요. 바뀐 것이 있으면 True."""
        used = self._used_of(got)
        if not used:
            return False
        if self._config["key_vault_used"].get(slot) == used:
            needs_profile = got["kind"] == "auto" and any(
                prof["id"] == self._config.get("active_profile_id") and _PROVIDER_SLOTS[prof["provider"]] == slot
                and (not prof.get("from_vault") or prof.get("vault_used") != used)
                for prof in self._profiles
            )
            if not needs_profile:
                return False
        self._config["key_vault_used"] = {**self._config["key_vault_used"], slot: used}
        if got["kind"] == "auto":
            self._profiles = [
                {**prof, "from_vault": True, "vault_used": used}
                if prof["id"] == self._config.get("active_profile_id") and _PROVIDER_SLOTS[prof["provider"]] == slot
                else prof
                for prof in self._profiles
            ]
        return True

    def _save_used_locked(self) -> None:
        try:
            self._save_locked()
        except OSError:
            # 등록 값을 저장하지 못해도 실제 사용 계정은 메모리에서 바뀌었어요.
            self._note_ptt_locked(self._config)

    def _in_use_locked(self) -> list[str]:
        """지금 쓰는 칸: AI 연결과, 켜 두었으면 음성."""
        return [_PROVIDER_SLOTS[self._config["provider"]], *([self._config["tts_provider"]] if self._config.get("tts_enabled") else [])]

    def _tts_cfg_locked(self, reuse: bool | None, base_url: str) -> dict[str, Any]:
        cfg = {**self._config, **({} if reuse is None else {"openai_tts_reuse_key": reuse})}
        return {**cfg, "openai_tts_base_url": base_url} if base_url else cfg

    @staticmethod
    def _vault_url(slot: str, cfg: dict[str, Any]) -> str:
        """그 칸의 요청이 가는 주소. 보관함 계정을 보낼 수 없는 Vertex 중계 주소면 빈 글이에요."""
        if slot == "vertex":
            return "https://aiplatform.googleapis.com" if key_origin(cfg, "vertex") == _OFFICIAL_VERTEX else ""
        return "https://api.elevenlabs.io/v1" if slot == "elevenlabs" else str(cfg.get(_KEY_URL_FIELDS[slot]) or "")

    def _choose_own_locked(self, cfg: dict[str, Any], slot: str) -> None:
        """직접 넣은 키를 쓴다고 적어요. 보관함 키를 쓴 적도 줄 키도 없을 때 넣은 것은 고른 것이 아니라서, 나중에 등록하면 한 번 물어봐요."""
        cfg["key_vault_ok"] = [s for s in cfg.get("key_vault_ok") or [] if s != slot]
        picked = set(cfg.get("key_vault_own") or [])
        picks = dict(cfg.get("key_vault_pick") or {})
        if picks.pop(slot, None) or cfg["key_vault_used"].get(slot) or self._decide_locked(slot, cfg, auto=True)["from"] == "vault":
            picked.add(slot)
        cfg["key_vault_own"] = [s for s in vault_keys.SLOTS if s in picked]
        cfg["key_vault_pick"] = picks

    def _never_chose_locked(self, slot: str) -> bool:
        """이 칸에서 어느 키를 쓸지 고르거나 답한 적도, 보관함 키를 쓴 적도 없는지."""
        return not any(slot in self._config[name] for name in ("key_vault_ok", "key_vault_own", "key_vault_pick", "key_vault_used"))

    def _name_picks_locked(self, cfg: dict[str, Any]) -> None:
        """새로 고른 보관함 키의 이름표를 화면이 준 것 말고 보관함의 것으로 적어요."""
        for slot, pick in cfg["key_vault_pick"].items():
            got = self._decide_locked(slot, cfg)
            if got["from"] == "vault":
                pick["label"] = vault_keys.label_of(got["key"])

    def _forget_used_locked(self, cfg: dict[str, Any]) -> None:
        """사람이 고른 것을 바꾼 칸의 쓴 기록을 이음 부품의 repick 대로 고쳐요. 콕 집었던 키는 자동으로 바꿔도 쓴 기록으로 남아요."""
        kept = dict(cfg["key_vault_used"])
        for slot in vault_keys.SLOTS:
            (*_, pin), (*_, new) = both = [self._choice_locked(slot, c) for c in (self._config, cfg)]
            was, now = map(vault_keys.way_of, both)
            if was == now:
                continue
            old = kept.pop(slot, None) or {}
            seen = new or self._used_of(self._decide_locked(slot))
            got = key_vault.repick({"pick": was, "used": old.get("id", ""), "label": (pin or old).get("label", "")}, now, seen)
            if got["used"]:
                kept[slot] = {"id": got["used"], "label": got["label"]}
        cfg["key_vault_used"] = kept

    def _tell_profile_locked(self, cfg: dict[str, Any]) -> list[dict[str, Any]]:
        """쓰고 있는 연결 프로필도 방금 고른 것을 따르게 한 목록. 다른 프로필에 갔다 와도 고른 키가 말없이 안 바뀌어요."""
        out = list(self._profiles)
        for i, prof in enumerate(out):
            slot = _PROVIDER_SLOTS[prof["provider"]]
            was, now = (self._choice_locked(slot, c) for c in (self._config, cfg))
            if prof["id"] == cfg.get("active_profile_id") and was != now:
                used = cfg["key_vault_used"].get(slot) if now[0] == "auto" else None
                out[i] = {**prof, "from_vault": now[0] != "own", "vault_pick": dict(now[2]), "vault_used": dict(used or {})}
        return out

    def vault_info(self) -> dict[str, Any]:
        """화면에 보일 것: 보관함 상태, 칸마다 쓰는 키와 고른 것, 멈춘 까닭. 키 값은 없어요.

        slots 의 keys 는 콕 집을 수 있는 보관함 키들이에요. stops 는 지금 쓰는 연결 가운데 멈춘 칸, off 는 받기를 끄면 멈출 연결, ask 는 보관함 키로 바꿀지 물어볼 칸이에요.
        """
        with self._lock:
            in_use = self._in_use_locked()
            chat_slot = _PROVIDER_SLOTS[self._config["provider"]]
            chat_ready = False
            slots: dict[str, Any] = {}
            for slot in _OWN_FIELDS:
                got = self._decide_locked(slot)
                key = got["key"] if got["from"] == "vault" else None
                if key and key["refused"] and self._vault is not None:  # 남은 키가 모두 거절됐어요. 보내 볼 수는 있지만 화면에는 멈춘 것으로 보여요.
                    got = self._decide_locked(slot, tried=self._vault.refused_ids(key["value"]))
                stop = self._stop_of(got)
                if slot == chat_slot:
                    # 첫 화면은 지금 쓸 연결만 봐요. 다른 회사의 프로필이나 음성용 키는 세지 않아요.
                    chat_ready = self._chat_ready_locked(slot, got) and not (key and key["refused"])
                keys = [] if self._vault is None else self._vault.offers(self._ask_locked(slot, self._config, [], True)[2])
                if key is None and not keys and stop is None:
                    continue
                slots[slot] = {
                    "label": vault_keys.label_of(key) if key else "",
                    "used": key is not None,
                    "refused": bool(key and key["refused"]),
                    "has_own": bool(self._own_key_locked(slot, self._config)),
                    "pin": "" if got["kind"] == "auto" else got["kind"],
                    "via": got["at"],
                    **({"shared": got["at"] == "openai"} if slot == "openai_tts" else {}),
                    "keys": keys,
                    "stop": stop["text"] if stop else "",
                    "keep": stop["keep"] if stop else "",
                }
            return {
                "state": "none" if self._vault is None else self._vault.state,
                "chat_ready": chat_ready,
                "slots": slots,
                "own": list(self._config["key_vault_own"]),
                "pick": _copy_plain(self._config["key_vault_pick"]),
                "stops": [slot for slot in in_use if slot in slots and slots[slot]["stop"]],
                "off": self._stopping_locked(in_use),
                "ask": self._asking_locked(),
            }

    def _stopping_locked(self, in_use: list[str]) -> dict[str, Any]:
        """받기를 끄면 멈출 연결의 수를 적은 제목과 이름들. 지금 쓰는 칸과, 보관함 키로 저장해 둔 다른 연결 프로필을 봐요."""
        if self._vault is None:
            return {"title": "", "names": []}
        active = next((p for p in self._profiles if p["id"] == self._config.get("active_profile_id")), None)
        items = []
        for slot, name in vault_text.SLOTS.items():
            kind, at, ask = self._ask_locked(slot, self._config, [], False)
            if slot not in in_use and kind == "auto" and not ask.get("own") and not ask.get("used"):
                continue  # 써 본 적 없고 직접 등록한 것도 없는 다른 연결은 끄기 안내에서 빼요.
            if kind == "auto" and not ask["own"] and self._keyless_locked(slot, self._config):
                continue
            follows = at != slot or self._shares_chat_key_locked(slot, self._config)
            if (follows and slot not in in_use) or self._decide_locked(slot).get("stop"):
                continue  # 채팅을 따라갈 뿐 안 쓰는 음성과, 이미 멈춘 칸은 세지 않아요.
            mine = active is not None and _PROVIDER_SLOTS[active["provider"]] == slot
            items.append({"name": vault_text.PROFILE.format(slot=name, name=active["name"]) if mine else name, "ask": ask})
        for prof in self._profiles:
            if prof is active or not prof["from_vault"]:
                continue
            slot = _PROVIDER_SLOTS[prof["provider"]]
            pick, used = prof["vault_pick"], prof["vault_used"]
            field = _KEY_URL_FIELDS[slot]
            url = self._vault_url(slot, {**self._config, field: prof["base_url"] or DEFAULT_CONFIG.get(field, "")})
            if not pick and is_local_url(url):
                continue
            enc = prof["sa_json_enc"] if slot == "vertex" else prof["api_key_enc"]
            own = self._unprotect_cached_locked(enc) if enc else ""
            if slot == "vertex" and own and not self._parse_sa_locked(own):
                own = ""
            ask = vault_keys.ask_of(slot, url, "vault" if pick else "auto", pick, own, used, [])
            items.append({"name": vault_text.PROFILE.format(slot=vault_text.SLOTS[slot], name=prof["name"]), "ask": ask})
        got = self._vault.stopping(items)
        return {"title": got["title"], "names": got["names"]}

    def vault_refused(
        self, slot: str, secret: str, status: Any, text: str = "", cfg: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        """보관함 키가 거절됐을 때 (이어서 쓸 다음 보관함 키, 알릴 말). 다른 계정에서 돈이 나가지 않게 이 앱에 든 키로는 안 넘어가요."""
        with self._lock:
            if self._vault is None or not vault_keys.is_key_refusal(status, text, slot):
                return None, ""
            key = self._vault.find(secret)
            if key is None:
                return None, ""
            self._vault.refuse(secret)
            # 보내는 사이에 골랐을 수도 있어, 보낼 때와 지금의 설정이 모두 자동일 때만 다음 키로 가요.
            both = (self._config if cfg is None else cfg, self._config)
            at = next((c for c in both if self._choice_locked(slot, c)[0] != "auto"), both[0])
            got = self._decide_locked(slot, at, tried=self._vault.refused_ids(secret))
            if got["from"] == "vault":
                if any(self._choice_locked(slot, c)[0] != "auto" for c in both) or self._vault_url(slot, both[0]) != self._vault_url(slot, both[1]):
                    return None, "요청하는 동안 연결이나 열쇠 선택이 바뀌어 다른 열쇠로 다시 보내지 않았어요."
                self._note_used_locked(slot, got)
                return got["key"], vault_text.REFUSED_NEXT.format(label=vault_keys.label_of(key), other=vault_keys.label_of(got["key"]))
            stop = self._stop_of(got)
            return None, f"{stop['text']} {vault_text.WHERE_VOICE if slot in ('elevenlabs', 'openai_tts') else vault_text.WHERE_CHAT}" if stop else ""

    def vault_accepted(self, secret: str) -> bool:
        """보관함 키로 잘 받았을 때. 거절 표시가 풀렸으면 True."""
        with self._lock:
            return self._vault is not None and self._vault.accept(secret)

    def parse_vault_sa(self, key: dict[str, Any]) -> dict[str, str] | None:
        """보관함의 서비스 계정. 프로젝트는 늘 그 계정 것을 쓰고, 토큰은 구글 주소에서만 받아요."""
        sa = self._parse_sa_locked(key["value"])
        if sa is not None:
            sa["token_uri"] = "https://oauth2.googleapis.com/token"
            sa["own_project"] = sa.get("project_id", "")
        return sa

    def get_api_key(self, provider: str | None = None, cfg: dict[str, Any] | None = None) -> str:
        """지정한 제공자의 API 키를 메모리로만 반환합니다. cfg 는 저장 전 설정으로 시험할 때 그 주소를 보려고 받아요."""
        with self._lock:
            prov = provider or self._config["provider"]
            return "" if prov == "vertex_sa" else self._value_of(self._decide_locked(_PROVIDER_SLOTS.get(prov, "openai"), cfg))

    def connection(self) -> tuple[dict[str, Any], str, dict[str, str] | None, str]:
        """지금 연결과 그 연결의 열쇠를 한 짝으로 (설정, API 키, Vertex 계정, 중계 키). 보내는 쪽은 wait_for_key 로 기다린 다음에 불러요."""
        with self._lock:
            cfg = self.get_config()
            vertex = cfg["provider"] == "vertex_sa"
            return cfg, self.get_api_key(), self.get_vertex_sa() if vertex else None, self.get_vertex_proxy_key() if vertex else ""

    def verify_call_credentials(
        self,
        cfg: dict[str, Any],
        *,
        api_key: str = "",
        vertex_sa: dict[str, str] | None = None,
        vertex_proxy_key: str = "",
    ) -> str:
        """현재 설정과 보관함에서 이 호출의 키가 여전히 유효하고 그대로인지 확인합니다. 못 보내면 멈춤 안내를 돌려줘요."""
        with self._lock:
            provider = str(cfg.get("provider") or "")
            slot = _PROVIDER_SLOTS.get(provider, "openai")
            if self._config.get("provider") != provider or key_origin(self._config, slot) != key_origin(cfg, slot):
                return f"연결 설정이 바뀌어 요청을 멈췄어요. {vault_text.WHERE_CHAT}"
            stop = self._stop_locked(slot)
            if stop:
                return f"{stop['text']} {vault_text.WHERE_CHAT}"
            if slot == "vertex":
                cur_sa = self.get_vertex_sa() or {}
                want_sa = vertex_sa or {}
                cur_proxy = self.get_vertex_proxy_key()
                if (
                    str(cur_sa.get("private_key") or "") != str(want_sa.get("private_key") or "")
                    or str(cur_sa.get("client_email") or "") != str(want_sa.get("client_email") or "")
                    or cur_proxy != str(vertex_proxy_key or "")
                ):
                    return f"사용 중인 Vertex 계정이나 키가 바뀌어 요청을 멈췄어요. {vault_text.WHERE_CHAT}"
            else:
                cur_key = self.get_api_key(provider)
                if cur_key != str(api_key or ""):
                    return f"사용 중인 API 키나 보관함 설정이 바뀌어 요청을 멈췄어요. {vault_text.WHERE_CHAT}"
            return ""

    def get_vertex_sa(self, cfg: dict[str, Any] | None = None) -> dict[str, str] | None:
        """복호화된 Vertex AI 서비스 계정 객체를 메모리로만 반환합니다. cfg 는 get_api_key 와 같아요."""
        with self._lock:
            got = self._decide_locked("vertex", cfg)
            return self.parse_vault_sa(got["key"]) if got["from"] == "vault" else self._parse_sa_locked(self._value_of(got))

    @staticmethod
    def _parse_sa_locked(plain: str) -> dict[str, str] | None:
        if not plain:
            return None
        try:
            return parse_vertex_sa_json(plain)
        except Exception:
            return None

    def get_vertex_proxy_key(self, cfg: dict[str, Any] | None = None) -> str:
        """복호화된 Vertex 중계서버용 선택 키를 메모리로만 반환합니다. cfg 는 get_api_key 와 같아요."""
        with self._lock:
            if cfg is not None and key_origin(cfg, "vertex") != self._key_origins.get("vertex", ""):
                return ""
            got = self._decide_locked("vertex", cfg)
            if got["from"] == "vault" or got.get("stop"):
                return ""  # 이 앱에 든 키를 보관함의 계정과 섞어 보내지 않아요.
            return self._usable_key_locked("vertex_proxy_key_enc")

    def get_tts_api_key(self, provider: str | None = None, *, reuse: bool | None = None, base_url: str = "") -> str:
        """지정한 TTS 공급자의 API 키를 메모리로만 반환합니다. reuse · base_url 은 저장 전 값으로 시험할 때 써요."""
        with self._lock:
            prov = str(provider or self._config.get("tts_provider") or "browser").strip().lower()
            if prov not in ("elevenlabs", "openai_tts"):
                return ""
            return self._value_of(self._decide_locked(prov, self._tts_cfg_locked(reuse, base_url)))

    def get_tts_reuse_key(self, cfg: dict[str, Any] | None = None) -> str:
        """음성에 같이 쓸 본 연결 키. 음성 주소가 그 키의 서버가 아니면 빈 글입니다."""
        with self._lock:
            enc = self._secrets_enc.get("openai_api_key_enc", "")
            return self._unprotect_cached_locked(enc) if enc and self._tts_reuse_ok_locked(cfg) else ""

    def _chat_ready_locked(self, slot: str, got: dict[str, Any]) -> bool:
        if got.get("stop"):
            return False
        return got["key"] is not None or (slot == "openai" and self._keyless_locked(slot, self._config))

    def has_credentials(self, provider: str | None = None) -> bool:
        """해당 공급자를 호출할 수 있는 자격 증명이 저장되어 있는지 확인합니다."""
        with self._lock:
            prov = provider or self._config["provider"]
            slot = _PROVIDER_SLOTS.get(prov, "openai")
            got = self._decide_locked(slot, waited=False)
            if got.get("wait"):
                return True  # 기다리면 올 수도 있는 키는 보내기 바로 전에 기다려 봐요(wait_for_key).
            return self._chat_ready_locked(slot, got)

    def get_all_secrets(self) -> list[str]:
        """로그 마스킹용으로 현재 등록된 시크릿 목록을 반환합니다."""
        with self._lock:
            own = self._own_secrets_locked()
            shared = [] if self._vault is None else self._vault.secrets()
            return list(dict.fromkeys([*own, *self._vault_past, *shared])) if shared or self._vault_past else own

    def _own_secrets_locked(self) -> list[str]:
        with self._lock:
            fn_id = id(unprotect_secret)
            cached = self._all_secrets_cache
            if cached is not None and cached[0] == self._secrets_version and cached[1] == fn_id:
                return list(cached[2])
            out: list[str] = []
            for field in (
                "openai_api_key_enc",
                "gemini_api_key_enc",
                "vertex_proxy_key_enc",
                "elevenlabs_api_key_enc",
                "openai_tts_api_key_enc",
            ):
                enc = self._secrets_enc.get(field, "")
                if enc:
                    plain = self._unprotect_cached_locked(enc)
                    if plain:
                        out.append(plain)
            sa = self._parse_sa_locked(self._unprotect_cached_locked(self._secrets_enc.get("vertex_sa_enc", "")))
            if sa:
                if sa.get("private_key"):
                    out.append(sa["private_key"])
                if sa.get("client_email"):
                    out.append(sa["client_email"])
            for prof in self._profiles:
                for pfield in ("api_key_enc", "proxy_key_enc"):
                    enc = prof.get(pfield, "")
                    if enc:
                        plain = self._unprotect_cached_locked(enc)
                        if plain:
                            out.append(plain)
                sa_enc = prof.get("sa_json_enc", "")
                if sa_enc:
                    sp = self._unprotect_cached_locked(sa_enc)
                    if sp:
                        try:
                            psa = parse_vertex_sa_json(sp)
                            if psa.get("private_key"):
                                out.append(psa["private_key"])
                            if psa.get("client_email"):
                                out.append(psa["client_email"])
                        except Exception:
                            pass
            deduped = list(dict.fromkeys(out))
            self._all_secrets_cache = (self._secrets_version, fn_id, deduped)
            return list(deduped)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        """부분 설정 및 API 키를 안전하게 갱신하고 원자적으로 저장합니다."""
        if not isinstance(patch, dict):
            raise ValueError("설정 데이터는 JSON 객체여야 합니다.")
        with self._lock:
            if ("watch_regions" in patch and "watch_regions_if" in patch
                    and patch["watch_regions_if"] != self._config.get("watch_regions", [])):
                raise ValueError("네모 목록이 먼저 바뀌었어요. 최신 목록을 확인한 뒤 다시 수정해 주세요.")
            merged = _copy_plain(self._config)
            chosen = patch.get("key_vault_choose")
            for k in DEFAULT_CONFIG:
                if k in ("api_profiles", "active_profile_id", "speaker_avatars", "speaker_colors", "stickers", "sticker_packs", "active_session_id", "tts_voice_map", "key_vault_used", "key_vault_ok", "key_vault_wait", "key_vault_no"):
                    continue
                if k in patch:
                    if k in _URL_KEYS and (
                        not isinstance(patch[k], str) or (patch[k].strip() and not _origin_label(_sanitize_url(patch[k], "")))
                    ):
                        if any(patch.get(name) for name in _URL_KEY_INPUTS.get(k, ())):
                            # 새 키가 전 주소의 서버로 가지 않게, 둘 다 저장하지 않아요.
                            raise ValueError("주소 모양이 맞지 않아 키도 저장하지 않았어요. 주소를 고친 뒤 다시 저장해 주세요.")
                        # 잘못 적은 주소를 기본 주소로 바꿔 버리면 키가 엉뚱한 서버로 가므로 이전 주소를 지킵니다.
                        continue
                    merged[k] = patch[k]
            if chosen is not None:
                vault_keys.choose(merged, chosen)
            new_cfg = _sanitize_config(merged)
            if str(patch.get("livechat_private_channel") or "").strip() and not new_cfg.get("livechat_private_channel"):
                raise ValueError("채널 이름을 알아보지 못했어요. 이전 채널은 그대로 두었어요. 채널 이름이나 주소를 확인해 주세요.")
            fixed, fixes = ({*c["key_vault_own"], *c["key_vault_pick"]} for c in (self._config, new_cfg))
            agreed = {*new_cfg["key_vault_ok"], *(fixed - fixes)}  # 골라 둔 것을 자동으로 돌린 칸은 보관함 키를 써도 된다는 뜻이에요.
            new_cfg["key_vault_ok"] = [s for s in vault_keys.SLOTS if s in agreed]
            new_cfg["active_profile_id"] = self._config.get("active_profile_id", "")
            new_cfg["speaker_avatars"] = dict(self._config.get("speaker_avatars") or {})
            new_cfg["speaker_colors"] = dict(self._config.get("speaker_colors") or {})
            new_cfg["stickers"] = copy.deepcopy(self._config.get("stickers") or [])
            new_cfg["sticker_packs"] = _sanitize_sticker_packs(self._config.get("sticker_packs"))
            new_cfg["active_session_id"] = self._config.get("active_session_id", "")
            new_cfg["tts_voice_map"] = copy.deepcopy(self._config.get("tts_voice_map") or {})

            new_enc = dict(self._secrets_enc)
            new_hints = dict(self._key_hints)

            if _to_bool(patch.get("clear_openai_key"), False):
                new_enc["openai_api_key_enc"] = ""
                new_hints["openai"] = ""
            elif isinstance(patch.get("openai_api_key"), str):
                raw_key = patch["openai_api_key"].strip()
                if raw_key:
                    new_enc["openai_api_key_enc"] = protect_secret(raw_key)
                    new_hints["openai"] = mask_key_hint(raw_key)

            if _to_bool(patch.get("clear_gemini_key"), False):
                new_enc["gemini_api_key_enc"] = ""
                new_hints["gemini"] = ""
            elif isinstance(patch.get("gemini_api_key"), str):
                raw_key = patch["gemini_api_key"].strip()
                if raw_key:
                    new_enc["gemini_api_key_enc"] = protect_secret(raw_key)
                    new_hints["gemini"] = mask_key_hint(raw_key)

            if _to_bool(patch.get("clear_vertex_sa"), False):
                new_enc["vertex_sa_enc"] = ""
                new_hints["vertex_sa_email"] = ""
            elif "vertex_sa_json" in patch and patch["vertex_sa_json"] is not None:
                raw_sa = patch["vertex_sa_json"]
                is_empty_str = isinstance(raw_sa, str) and not raw_sa.strip()
                if not is_empty_str:
                    sa_obj = parse_vertex_sa_json(raw_sa)
                    sa_serialized = json.dumps(sa_obj, ensure_ascii=False)
                    new_enc["vertex_sa_enc"] = protect_secret(sa_serialized)
                    new_hints["vertex_sa_email"] = mask_email_hint(sa_obj["client_email"])
                    if not new_cfg.get("vertex_project_id") and sa_obj.get("project_id"):
                        new_cfg["vertex_project_id"] = sa_obj["project_id"][:160]

            if _to_bool(patch.get("clear_vertex_proxy_key"), False):
                new_enc["vertex_proxy_key_enc"] = ""
                new_hints["vertex_proxy"] = ""
            elif isinstance(patch.get("vertex_proxy_key"), str):
                raw_pk = patch["vertex_proxy_key"].strip()
                if raw_pk:
                    new_enc["vertex_proxy_key_enc"] = protect_secret(raw_pk)
                    new_hints["vertex_proxy"] = mask_key_hint(raw_pk)

            if _to_bool(patch.get("clear_elevenlabs_key"), False):
                new_enc["elevenlabs_api_key_enc"] = ""
                new_hints["elevenlabs"] = ""
            elif isinstance(patch.get("elevenlabs_api_key"), str):
                raw_el = patch["elevenlabs_api_key"].strip()
                if raw_el:
                    new_enc["elevenlabs_api_key_enc"] = protect_secret(raw_el)
                    new_hints["elevenlabs"] = mask_key_hint(raw_el)

            if _to_bool(patch.get("clear_openai_tts_key"), False):
                new_enc["openai_tts_api_key_enc"] = ""
                new_hints["openai_tts"] = ""
            elif isinstance(patch.get("openai_tts_api_key"), str):
                raw_ot = patch["openai_tts_api_key"].strip()
                if raw_ot:
                    new_enc["openai_tts_api_key_enc"] = protect_secret(raw_ot)
                    new_hints["openai_tts"] = mask_key_hint(raw_ot)

            # 새로 넣은 키만 지금 주소에 묶어요. 주소만 바뀌었으면 묶인 서버가 그대로라 키가 새 주소로 나가지 않아요.
            new_origins = dict(self._key_origins)
            for field, slot in _KEY_SLOTS.items():
                if new_enc.get(field) == self._secrets_enc.get(field):
                    continue
                dest = key_origin(new_cfg, slot)
                if slot == "vertex" and new_enc.get(field) and new_origins.get(slot) != dest:
                    # 서비스 계정과 중계 키는 한 주소로 같이 나가요. 새로 넣지 않은 짝은 옛 서버의 것이라 비워요.
                    other = "vertex_proxy_key_enc" if field == "vertex_sa_enc" else "vertex_sa_enc"
                    if new_enc.get(other) and new_enc[other] == self._secrets_enc.get(other):
                        raise ValueError("Vertex 주소가 다른 서버로 바뀌었어요. 서비스 계정 JSON과 중계 추가 키를 함께 다시 넣거나, 안 쓰는 쪽을 먼저 지워 주세요.")
                new_origins[slot] = dest if new_enc.get(field) else new_origins.get(slot, "")
                if slot == "openai":
                    new_origins.pop("tts_reuse", None)
            for slot, field in _OWN_FIELDS.items():
                if new_enc.get(field) and new_enc[field] != self._secrets_enc.get(field):
                    self._choose_own_locked(new_cfg, slot)
            declined = {s for s in vault_keys.SLOTS if chosen is not None and chosen.get(s) == "own"} | (set(new_cfg["key_vault_own"]) - set(self._config["key_vault_own"]))
            if self._secrets_enc["openai_tts_api_key_enc"] and not new_enc["openai_tts_api_key_enc"] and new_cfg["openai_tts_reuse_key"]:
                # 따로 넣은 음성 키를 지우면 같이 쓰기로 한 채팅을 따라요. 채팅과 갈라지면 그때 물어봐요.
                if "openai_tts" in new_cfg["key_vault_own"] and "openai_tts" not in declined:
                    new_cfg["key_vault_own"] = [s for s in new_cfg["key_vault_own"] if s != "openai_tts"]
                if "openai_tts" not in new_cfg["key_vault_ok"] and "openai_tts" not in new_cfg["key_vault_pick"] and "openai_tts" not in new_cfg["key_vault_own"]:
                    new_cfg["key_vault_wait"] = [*new_cfg["key_vault_wait"], "openai_tts"]
            before = self._config, self._secrets_enc, self._key_origins, self._profiles
            was_own = self._own_side_locked()
            chose = chosen is not None or "key_vault_pick" in patch or "key_vault_own" in patch
            if chose:
                self._name_picks_locked(new_cfg)
            self._forget_used_locked(new_cfg)
            if chose:
                self._profiles = self._tell_profile_locked(new_cfg)

            self._config, self._secrets_enc, self._key_origins = new_cfg, new_enc, new_origins
            try:
                self._settle_own_locked(was_own, declined)
                self._save_locked()
            except BaseException:
                self._config, self._secrets_enc, self._key_origins, self._profiles = before
                raise
            self._key_hints = new_hints
            self._note_ptt_keys_locked(before[1])
            self._invalidate_secrets_cache_locked()
            self.vault_changed()  # 고른 것 · 주소 · 음성이 바뀌어 새로 보관함 키를 쓰게 된 칸도 적어요.
            return self.to_public_dict()

    def import_config(self, raw: Any, *, with_addresses: bool = False, preview: bool = False) -> dict[str, Any]:
        """설정 파일에서 바뀌는 칸만 적용합니다. 덮기 전 설정은 키 없는 사본으로 남깁니다.

        주소 칸은 with_addresses 일 때만 바꿉니다. 돌려주는 값: known(아는 칸 수) · changed · addresses · backup · adjusted.
        """
        with self._lock:
            current = self._config
            filtered = filter_importable_config(raw)
            changed = {k: v for k, v in filtered.items() if v != current.get(k)}
            addresses = [{"field": k, "from": current.get(k, ""), "to": changed[k]} for k in _URL_KEYS if k in changed]
            if not with_addresses:
                changed = {k: v for k, v in changed.items() if k not in _URL_KEYS}
            result: dict[str, Any] = {
                "known": len(filtered),
                "changed": sorted(changed),
                "addresses": addresses,
                "backup": "",
                "adjusted": describe_adjustments({k: raw[k] for k in changed}, filtered),
            }
            if preview or not changed:
                return result
            if self._unread or self._load_backup_failed:
                raise OSError("설정 파일을 아직 읽지 못해서 저장하지 않았어요. 저장된 설정을 다시 불러온 뒤에 바꿔 주세요.")
            # 사본도 「설정 불러오기」로 그대로 되돌릴 수 있는 모양이에요. 사본을 못 남기면 덮지 않아요.
            backup = self._path.with_name(f"config.before-import.{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json")
            atomic_write_json(backup, export_safe_config(current))
            self.update(changed)
            result["backup"] = backup.name
            return result

    def _apply_profile_to_active_locked(self, prof: dict[str, Any], *, choose_key: bool = True) -> None:
        prov = prof["provider"]
        slot = _PROVIDER_SLOTS[prov]
        was_own = self._own_side_locked()
        self._config["provider"] = prov
        self._config["active_profile_id"] = prof["id"]
        if prov == "openai_compat":
            # 주소가 비면 공식 기본 주소예요. 앞 프로필의 주소를 두면 이 키가 그 서버로 가요.
            self._config["openai_base_url"] = prof["base_url"] or DEFAULT_CONFIG["openai_base_url"]
            if prof["model"]:
                self._config["openai_model"] = prof["model"]
            self._secrets_enc["openai_api_key_enc"] = prof.get("api_key_enc", "")
            self._key_hints["openai"] = self._profile_hints.get(prof["id"], "")
            self._key_origins["openai"] = key_origin(self._config, "openai")
            self._key_origins.pop("tts_reuse", None)
        elif prov == "gemini_native":
            self._config["gemini_base_url"] = prof["base_url"] or DEFAULT_CONFIG["gemini_base_url"]
            if prof["model"]:
                self._config["gemini_model"] = prof["model"]
            self._secrets_enc["gemini_api_key_enc"] = prof.get("api_key_enc", "")
            self._key_hints["gemini"] = self._profile_hints.get(prof["id"], "")
            self._key_origins["gemini"] = key_origin(self._config, "gemini")
        elif prov == "vertex_sa":
            self._config["vertex_base_url"] = prof.get("base_url", "")
            if prof["model"]:
                self._config["vertex_model"] = prof["model"]
            self._config["vertex_region"] = prof["region"] or DEFAULT_CONFIG["vertex_region"]
            self._config["vertex_project_id"] = prof.get("project_id", "")
            px_enc = prof.get("proxy_key_enc", "")
            sa_enc = prof.get("sa_json_enc", "")
            self._secrets_enc["vertex_proxy_key_enc"] = px_enc
            self._key_hints["vertex_proxy"] = mask_key_hint(unprotect_secret(px_enc)) if px_enc else ""
            self._secrets_enc["vertex_sa_enc"] = sa_enc
            sa_hint = ""
            if sa_enc:
                sp = unprotect_secret(sa_enc)
                if sp:
                    try:
                        sa_hint = mask_email_hint(parse_vertex_sa_json(sp)["client_email"])
                    except Exception:
                        sa_hint = ""
            self._key_hints["vertex_sa_email"] = sa_hint
            self._key_origins["vertex"] = key_origin(self._config, "vertex")
        if choose_key:
            # 자기 키를 담은 프로필을 고르면 그 계정을 쓰겠다는 뜻이에요. 보관함 키로 쓰던 때 저장한 프로필은 보관함 것을 이어 써요.
            own = bool(self._secrets_enc[_OWN_FIELDS[slot]]) and not prof.get("from_vault")
            unanswered = own and self._never_chose_locked(slot)
            used = {name: item for name, item in self._config["key_vault_used"].items() if name != slot}
            self._config["key_vault_used"] = {**used, **({slot: dict(prof["vault_used"])} if prof.get("vault_used") else {})}
            if own and not unanswered:  # 아직 안 물어본 칸은 프로필을 바꿔도 답한 것이 아니에요. 그 프로필의 키를 쓰면서 물어봐요.
                self._choose_own_locked(self._config, slot)
            if prof.get("from_vault"):
                self._config["key_vault_own"] = [s for s in self._config["key_vault_own"] if s != slot]
                self._config["key_vault_ok"] = list(dict.fromkeys([*self._config["key_vault_ok"], slot]))
            if not own:
                picks = {name: pick for name, pick in self._config["key_vault_pick"].items() if name != slot}
                self._config["key_vault_pick"] = {**picks, **({slot: dict(prof["vault_pick"])} if prof.get("vault_pick") else {})}
        self._settle_own_locked(was_own)

    @_transactional
    def save_profile(self, data: dict[str, Any]) -> dict[str, Any]:
        """API 연결 프로필을 생성하거나 갱신합니다 (비밀은 DPAPI 암호화)."""
        if not isinstance(data, dict):
            raise ValueError("프로필 데이터는 JSON 객체여야 합니다.")
        with self._lock:
            req_id = str(data.get("id") or "").strip()
            existing_idx = next((i for i, p in enumerate(self._profiles) if req_id and p["id"] == req_id), -1)
            existing = self._profiles[existing_idx] if existing_idx >= 0 else None
            if existing is None and len(self._profiles) >= MAX_API_PROFILES:
                raise ValueError(f"API 연결 프로필은 최대 {MAX_API_PROFILES}개까지 저장할 수 있습니다.")

            pid = existing["id"] if existing is not None else uuid.uuid4().hex[:12]
            prov_raw = str(data.get("provider") or (existing["provider"] if existing else self._config["provider"])).strip()
            if prov_raw not in VALID_PROVIDERS:
                raise ValueError("지원하지 않는 공급자입니다.")
            name = (str(data.get("name") or "").strip() or f"{prov_raw} 프로필")[:40]

            if "base_url" in data:
                bu_raw = str(data.get("base_url") or "").strip()
            elif existing is not None:
                bu_raw = existing["base_url"]
            else:
                bu_raw = (
                    self._config["gemini_base_url"]
                    if prov_raw == "gemini_native"
                    else (self._config["vertex_base_url"] if prov_raw == "vertex_sa" else self._config["openai_base_url"])
                )
            bu_raw = with_url_scheme(bu_raw)
            if bu_raw and not (bu_raw.startswith("http://") or bu_raw.startswith("https://")):
                raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
            base_url = bu_raw.rstrip("/") if bu_raw else ""

            model = str(data.get("model") if "model" in data else (existing["model"] if existing else "")).strip()[:160]
            if not model and existing is None:
                model = (
                    self._config["gemini_model"]
                    if prov_raw == "gemini_native"
                    else (self._config["vertex_model"] if prov_raw == "vertex_sa" else self._config["openai_model"])
                )
            region = str(data.get("region") if "region" in data else (existing["region"] if existing else "")).strip()[:64]
            if prov_raw == "vertex_sa" and not region:
                region = self._config.get("vertex_region") or "global"
            project_id = str(data.get("project_id") if "project_id" in data else (existing["project_id"] if existing else "")).strip()[:160]
            if prov_raw == "vertex_sa" and not project_id and existing is None:
                project_id = self._config.get("vertex_project_id", "")

            raw_api = str(data.get("api_key") or "").strip()
            if not raw_api:
                alt_field = "gemini_api_key" if prov_raw == "gemini_native" else ("openai_api_key" if prov_raw == "openai_compat" else "")
                if alt_field:
                    raw_api = str(data.get(alt_field) or "").strip()
            raw_proxy = str(data.get("proxy_key") or data.get("vertex_proxy_key") or "").strip()
            raw_sa = data.get("sa_json") if "sa_json" in data else data.get("vertex_sa_json")
            has_new_sa = raw_sa is not None and not (isinstance(raw_sa, str) and not raw_sa.strip())

            # 저장된 키는 그 키를 넣은 서버의 것이에요. 다른 서버 주소의 프로필에는 담지 않아요.
            slot = _PROVIDER_SLOTS[prov_raw]
            url_field = _KEY_URL_FIELDS[slot]

            def _dest(url: str, region_val: str) -> str:
                return key_origin({url_field: url or DEFAULT_CONFIG[url_field], "vertex_region": region_val}, slot)

            dest = _dest(base_url, region)
            if not dest:
                raise ValueError("주소 모양이 맞지 않아요. 서버 이름까지 들어간 주소를 넣어 주세요.")
            copy_active = existing is None and self._key_origins.get(slot, "") == dest
            if existing is not None and (prov_raw != existing["provider"] or dest != _dest(existing["base_url"], existing["region"])):
                stays = [
                    field
                    for field, fresh, clear in (
                        ("api_key_enc", bool(raw_api), "clear_api_key"),
                        ("proxy_key_enc", bool(raw_proxy), "clear_proxy_key"),
                        ("sa_json_enc", has_new_sa, "clear_sa_json"),
                    )
                    if existing.get(field) and not fresh and not _to_bool(data.get(clear), False)
                ]
                if stays:
                    raise ValueError("주소가 다른 서버로 바뀌었어요. 이 프로필의 키를 새 주소로 보내지 않게 멈췄어요. 새 주소의 키를 함께 넣거나 「새 이름으로」 따로 만들어 주세요.")

            # api_key_enc
            if _to_bool(data.get("clear_api_key"), False):
                api_enc, api_hint = "", ""
            elif raw_api:
                api_enc, api_hint = protect_secret(raw_api), mask_key_hint(raw_api)
            elif existing is not None:
                api_enc = existing.get("api_key_enc", "")
                api_hint = self._profile_hints.get(pid, "")
            elif prov_raw == "openai_compat" and copy_active:
                api_enc = self._secrets_enc.get("openai_api_key_enc", "")
                api_hint = self._key_hints.get("openai", "")
            elif prov_raw == "gemini_native" and copy_active:
                api_enc = self._secrets_enc.get("gemini_api_key_enc", "")
                api_hint = self._key_hints.get("gemini", "")
            else:
                api_enc, api_hint = "", ""

            # proxy_key_enc
            if _to_bool(data.get("clear_proxy_key"), False):
                proxy_enc = ""
            elif raw_proxy:
                proxy_enc = protect_secret(raw_proxy)
            elif existing is not None:
                proxy_enc = existing.get("proxy_key_enc", "")
            elif prov_raw == "vertex_sa" and copy_active:
                proxy_enc = self._secrets_enc.get("vertex_proxy_key_enc", "")
            else:
                proxy_enc = ""

            # sa_json_enc
            if _to_bool(data.get("clear_sa_json"), False):
                sa_enc = ""
            elif has_new_sa:
                sa_obj = parse_vertex_sa_json(raw_sa)
                sa_enc = protect_secret(json.dumps(sa_obj, ensure_ascii=False))
                if not project_id and sa_obj.get("project_id"):
                    project_id = sa_obj["project_id"][:160]
            elif existing is not None:
                sa_enc = existing.get("sa_json_enc", "")
            elif prov_raw == "vertex_sa" and copy_active:
                sa_enc = self._secrets_enc.get("vertex_sa_enc", "")
            else:
                sa_enc = ""

            new_key = bool(raw_api) or has_new_sa
            activate = _to_bool(data.get("activate"), True)
            was_active = self._config.get("active_profile_id", "")
            same_existing = existing is not None and prov_raw == existing["provider"] and dest == _dest(existing["base_url"], existing["region"])
            same_active = dest == key_origin(self._config, slot)
            # 어느 키로 쓰던 프로필인지. 같은 서버의 새 프로필이나 지금 쓰는 프로필은 지금 고른 쪽을 따라요.
            from_vault = same_existing and existing["from_vault"]
            pick = dict(existing.get("vault_pick") or {}) if same_existing else {}
            used = dict(existing.get("vault_used") or {}) if same_existing else {}
            if existing is None or was_active == pid:
                at = {**self._config, url_field: base_url or DEFAULT_CONFIG[url_field], **({"vertex_region": region} if prov_raw == "vertex_sa" else {})}
                if same_active:
                    kind, _, pick = self._choice_locked(slot, at)
                    used = self._used_of(self._decide_locked(slot, at)) or self._config["key_vault_used"].get(slot) or {} if kind == "auto" else {}
                    from_vault = kind == "vault" or (kind == "auto" and (from_vault or bool(used) or slot in self._config["key_vault_ok"]))
                elif activate:
                    got = self._decide_locked(slot, at)
                    if got["from"] == "vault":
                        pick = dict(self._choice_locked(slot, at)[2]) if got["kind"] == "vault" else {}
                        used = self._used_of(got) if got["kind"] == "auto" else {}
                        from_vault = True
            prof = {
                "id": pid,
                "name": name,
                "provider": prov_raw,
                "base_url": base_url,
                "model": model,
                "region": region,
                "project_id": project_id,
                "api_key_enc": api_enc,
                "proxy_key_enc": proxy_enc,
                "sa_json_enc": sa_enc,
                "from_vault": not new_key and from_vault,
                "vault_pick": {} if new_key else dict(pick),
                "vault_used": {} if new_key else dict(used),
                "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }
            if existing_idx >= 0:
                self._profiles[existing_idx] = prof
            else:
                self._profiles.append(prof)
            self._profile_hints[pid] = api_hint

            if activate:
                self._apply_profile_to_active_locked(prof, choose_key=new_key or (existing is not None and was_active != pid))
                self._note_shown_locked()

            self._save_locked()
            self._invalidate_secrets_cache_locked()
            return self._public_profile(prof)

    @_transactional
    def activate_profile(self, profile_id: str) -> dict[str, Any]:
        """지정 프로필을 현재 활성 설정으로 전환합니다 (타 공급자 키 보존)."""
        pid = str(profile_id or "").strip()
        if not pid:
            raise ValueError("프로필 ID가 필요합니다.")
        with self._lock:
            prof = next((p for p in self._profiles if p["id"] == pid), None)
            if prof is None:
                raise ValueError("해당 프로필을 찾을 수 없습니다.")
            self._apply_profile_to_active_locked(prof)
            self._note_shown_locked()
            self._save_locked()
            self._invalidate_secrets_cache_locked()
            return self._public_profile(prof)

    @_transactional
    def delete_profile(self, profile_id: str) -> bool:
        """지정 프로필을 목록에서 제거합니다 (현재 활성 설정은 유지)."""
        pid = str(profile_id or "").strip()
        if not pid:
            return False
        with self._lock:
            before = len(self._profiles)
            self._profiles = [p for p in self._profiles if p["id"] != pid]
            self._profile_hints.pop(pid, None)
            if len(self._profiles) == before:
                return False
            if self._config.get("active_profile_id") == pid:
                self._config["active_profile_id"] = ""
            self._save_locked()
            self._invalidate_secrets_cache_locked()
            return True

    @_transactional
    def set_speaker_avatar(self, speaker: str, filename: str) -> dict[str, str]:
        """화자별 프로필 사진 매핑을 저장합니다."""
        spk = str(speaker or "").strip()
        if not (1 <= len(spk) <= 60):
            raise ValueError("화자 이름은 1~60자여야 합니다.")
        fn = str(filename or "").strip().lower()
        if not _AVATAR_FILENAME_RE.fullmatch(fn):
            raise ValueError("올바르지 않은 프로필 사진 파일 이름입니다.")
        with self._lock:
            avatars = dict(self._config.get("speaker_avatars") or {})
            if spk not in avatars and len(avatars) >= MAX_SPEAKER_AVATARS:
                raise ValueError(f"프로필 사진은 최대 {MAX_SPEAKER_AVATARS}명까지 등록할 수 있습니다.")
            avatars[spk] = fn
            self._config["speaker_avatars"] = avatars
            self._save_locked()
            return dict(avatars)

    @_transactional
    def delete_speaker_avatar(self, speaker: str) -> dict[str, str]:
        """화자별 프로필 사진 매핑을 해제합니다."""
        spk = str(speaker or "").strip()
        with self._lock:
            avatars = dict(self._config.get("speaker_avatars") or {})
            if spk and spk in avatars:
                avatars.pop(spk, None)
                self._config["speaker_avatars"] = avatars
                self._save_locked()
            return dict(avatars)

    @_transactional
    def set_speaker_color(self, speaker: str, color: str) -> dict[str, str]:
        """화자별 이름표 색상 매핑을 저장합니다 (최대 120명)."""
        spk = str(speaker or "").strip()
        if not (1 <= len(spk) <= 60):
            raise ValueError("화자 이름은 1~60자여야 합니다.")
        norm_color = normalize_hex_color(color)
        if not norm_color:
            raise ValueError("색상은 #rrggbb 또는 #rgb 형식의 16진수 값이어야 합니다.")
        with self._lock:
            colors = dict(self._config.get("speaker_colors") or {})
            if spk not in colors and len(colors) >= MAX_SPEAKER_COLORS:
                raise ValueError(f"이름표 색상은 최대 {MAX_SPEAKER_COLORS}명까지 등록할 수 있습니다.")
            colors[spk] = norm_color
            self._config["speaker_colors"] = colors
            self._save_locked()
            return dict(colors)

    @_transactional
    def delete_speaker_color(self, speaker: str) -> dict[str, str]:
        """화자별 이름표 색상 매핑을 해제합니다."""
        spk = str(speaker or "").strip()
        with self._lock:
            colors = dict(self._config.get("speaker_colors") or {})
            if spk and spk in colors:
                colors.pop(spk, None)
                self._config["speaker_colors"] = colors
                self._save_locked()
            return dict(colors)

    @staticmethod
    def _new_sticker(item: Any, taken: set[str], pack: str) -> dict[str, Any]:
        """새 스티커 한 줄. 쓸 수 있는 id 가 오면 그대로 써요(내보낸 묶음을 다시 넣으면 옛 대화의 스티커도 돌아와요)."""
        if not isinstance(item, dict):
            raise ValueError("스티커 정보는 객체여야 합니다.")
        fn = str(item.get("filename") or "").strip().lower()
        if not _STICKER_FILENAME_RE.fullmatch(fn):
            raise ValueError("올바르지 않은 스티커 파일 이름입니다.")
        sid = str(item.get("id") or "").strip().lower()
        while not _STICKER_ID_RE.fullmatch(sid) or sid in taken:
            sid = f"st_{uuid.uuid4().hex[:8]}"
        taken.add(sid)
        return {
            "id": sid,
            **_sticker_labels(item),
            "filename": fn,
            "animated": bool(item.get("animated", False)),
            "pack": pack,
        }

    @_transactional
    def add_sticker(self, item: dict[str, Any]) -> dict[str, Any]:
        """커스텀 스티커 하나를 「기본」 묶음에 추가합니다 (최대 MAX_STICKERS 개)."""
        with self._lock:
            stickers = copy.deepcopy(self._config.get("stickers") or [])
            if len(stickers) >= MAX_STICKERS:
                raise ValueError(f"스티커는 최대 {MAX_STICKERS}개까지 등록할 수 있습니다.")
            entry = self._new_sticker(item, {s["id"] for s in stickers}, BASE_PACK)
            stickers.append(entry)
            self._config["stickers"] = stickers
            self._save_locked()
            return dict(entry)

    @_transactional
    def add_sticker_pack(self, name: str, items: list[dict[str, Any]], *, memo: str = "") -> dict[str, Any]:
        """스티커 여러 장을 새 묶음 하나로 한 번에 넣습니다. 다 못 넣으면 하나도 넣지 않아요."""
        with self._lock:
            packs = _sanitize_sticker_packs(self._config.get("sticker_packs"))
            stickers = copy.deepcopy(self._config.get("stickers") or [])
            if not items:
                raise ValueError("묶음에 넣을 그림이 없어요.")
            if len(packs) >= MAX_STICKER_PACKS:
                raise ValueError(f"묶음은 「기본」까지 {MAX_STICKER_PACKS}개를 둘 수 있어요. 안 쓰는 묶음을 빼 주세요.")
            left = MAX_STICKERS - len(stickers)
            if len(items) > left:
                raise ValueError(f"스티커는 모두 {MAX_STICKERS}개까지예요. 지금은 {max(0, left)}개를 더 넣을 수 있는데 이 묶음은 {len(items)}개예요.")
            ids = {p["id"] for p in packs}
            pid = f"pk_{uuid.uuid4().hex[:8]}"
            while pid in ids:
                pid = f"pk_{uuid.uuid4().hex[:8]}"
            want = _one_line(name, 28) or "묶음"
            names = {p["name"] for p in packs}
            pack_name, n = want, 2
            while pack_name in names:
                suffix = f" {n}"
                pack_name, n = want[:28-len(suffix)].rstrip() + suffix, n + 1
            pack = {"id": pid, "name": pack_name, "on": True, "memo": _one_line(memo, MAX_PACK_MEMO)}
            taken = {s["id"] for s in stickers}
            stickers.extend(self._new_sticker(item, taken, pid) for item in items)
            self._config["sticker_packs"] = [*packs, pack]
            self._config["stickers"] = stickers
            self._save_locked()
            return dict(pack)

    @_transactional
    def update_sticker_pack(self, pack_id: str, *, on: bool | None = None, memo: str | None = None) -> dict[str, Any]:
        """묶음을 켜고 끄거나 말투 메모를 바꿉니다."""
        with self._lock:
            packs = _sanitize_sticker_packs(self._config.get("sticker_packs"))
            pack = next((p for p in packs if p["id"] == pack_id), None)
            if pack is None:
                raise ValueError("그 묶음을 찾을 수 없어요.")
            if on is not None:
                pack["on"] = bool(on)
            if memo is not None:
                pack["memo"] = _one_line(memo, MAX_PACK_MEMO)
            self._config["sticker_packs"] = packs
            self._save_locked()
            return dict(pack)

    @_transactional
    def delete_sticker_pack(self, pack_id: str) -> list[dict[str, Any]]:
        """묶음과 그 안의 스티커를 목록에서 뺍니다. 빠진 스티커를 돌려줘요(파일 지우기는 부른 쪽 몫)."""
        with self._lock:
            packs = _sanitize_sticker_packs(self._config.get("sticker_packs"))
            if pack_id == BASE_PACK:
                raise ValueError("「기본」 묶음은 뺄 수 없어요. 안 쓰면 꺼 주세요.")
            if pack_id not in {p["id"] for p in packs}:
                raise ValueError("그 묶음을 찾을 수 없어요.")
            stickers = copy.deepcopy(self._config.get("stickers") or [])
            self._config["sticker_packs"] = [p for p in packs if p["id"] != pack_id]
            self._config["stickers"] = [s for s in stickers if s.get("pack") != pack_id]
            self._save_locked()
            return [s for s in stickers if s.get("pack") == pack_id]

    def sticker_pack_counts(self) -> list[dict[str, Any]]:
        """묶음 목록에 스티커 수를 붙여 돌려줍니다."""
        with self._lock:
            counts = Counter(s.get("pack") or BASE_PACK for s in self._config.get("stickers") or [])
            return [{**p, "count": counts[p["id"]]} for p in self._config.get("sticker_packs") or []]

    @_transactional
    def update_sticker(
        self,
        sid: str,
        name: str | None = None,
        speaker: str | None = None,
        hint: str | None = None,
    ) -> list[dict[str, Any]]:
        """등록된 스티커의 이름·화자·상황 태그를 수정합니다."""
        target_id = str(sid or "").strip().lower()
        if not target_id:
            raise ValueError("스티커 ID가 필요합니다.")
        with self._lock:
            stickers = copy.deepcopy(self._config.get("stickers") or [])
            found = next((s for s in stickers if s["id"] == target_id), None)
            if found is None:
                raise ValueError("해당 스티커를 찾을 수 없습니다.")
            if name is not None:
                found["name"] = _one_line(name, 32) or found["name"]
            if speaker is not None:
                found["speaker"] = _one_line(speaker, 40)
            if hint is not None:
                found["hint"] = _one_line(hint, 80)
            self._config["stickers"] = stickers
            self._save_locked()
            return copy.deepcopy(stickers)

    @_transactional
    def delete_sticker(self, sid: str) -> list[dict[str, Any]]:
        """등록된 스티커를 목록에서 제거합니다."""
        target_id = str(sid or "").strip().lower()
        with self._lock:
            stickers = [s for s in (self._config.get("stickers") or []) if s["id"] != target_id]
            if len(stickers) != len(self._config.get("stickers") or []):
                self._config["stickers"] = copy.deepcopy(stickers)
                self._save_locked()
            return copy.deepcopy(self._config.get("stickers") or [])

    @_transactional
    def set_active_session_id(self, session_id: str) -> str:
        """현재 활성 대화방 세션 ID를 저장합니다."""
        sid = str(session_id or "").strip().lower()
        if sid and not _SESSION_ID_RE.fullmatch(sid):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        with self._lock:
            if self._config.get("active_session_id", "") != sid:
                self._config["active_session_id"] = sid
                self._save_locked()
            return sid

    @_transactional
    def set_tts_voice(self, speaker: str, entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """화자별 TTS 보이스 매핑을 저장합니다 (최대 120명)."""
        spk = str(speaker or "").strip()
        if not (1 <= len(spk) <= 60):
            raise ValueError("화자 이름은 1~60자여야 해요.")
        if not isinstance(entry, dict):
            raise ValueError("보이스 설정은 객체여야 해요.")
        clean_entry = _sanitize_tts_voice_entry(entry)
        with self._lock:
            vmap = copy.deepcopy(self._config.get("tts_voice_map") or {})
            if spk not in vmap and len(vmap) >= MAX_TTS_VOICES:
                raise ValueError(f"화자별 보이스는 최대 {MAX_TTS_VOICES}명까지 등록할 수 있어요.")
            vmap[spk] = clean_entry
            self._config["tts_voice_map"] = vmap
            self._save_locked()
            return copy.deepcopy(vmap)

    @_transactional
    def delete_tts_voice(self, speaker: str) -> dict[str, dict[str, Any]]:
        """화자별 TTS 보이스 매핑을 삭제합니다."""
        spk = str(speaker or "").strip()
        with self._lock:
            vmap = copy.deepcopy(self._config.get("tts_voice_map") or {})
            if spk and spk in vmap:
                vmap.pop(spk, None)
                self._config["tts_voice_map"] = vmap
                self._save_locked()
            return copy.deepcopy(vmap)

    def get_speaker_avatar(self, speaker: str) -> str:
        """화자명(대괄호/이모지 태그 포함 시 정규화 폴백)으로 프로필 사진 파일명을 조회합니다."""
        with self._lock:
            val = resolve_speaker_mapping(self._config.get("speaker_avatars"), speaker)
            return str(val or "")

    def get_speaker_color(self, speaker: str) -> str:
        """화자명(대괄호/이모지 태그 포함 시 정규화 폴백)으로 이름표 색상을 조회합니다."""
        with self._lock:
            val = resolve_speaker_mapping(self._config.get("speaker_colors"), speaker)
            return str(val or "")

    def get_tts_voice(self, speaker: str) -> dict[str, Any] | None:
        """화자명(대괄호/이모지 태그 포함 시 정규화 폴백)으로 TTS 보이스 매핑을 조회합니다."""
        with self._lock:
            val = resolve_speaker_mapping(self._config.get("tts_voice_map"), speaker)
            return copy.deepcopy(val) if isinstance(val, dict) else None
