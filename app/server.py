"""로컬 전용 HTTP/SSE 서버 (127.0.0.1, Origin CSRF 가드 포함)."""

from __future__ import annotations

import base64
import contextlib
from email.parser import BytesParser
from email.policy import default as email_default_policy
import hashlib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import inspect
import io
import json
import math
import os
from pathlib import Path
import queue
import re
import socket
import tempfile
import threading
import time
from typing import Any
import urllib.parse

from PIL import Image, ImageDraw, ImageFilter, ImageOps

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

from . import capture as capture_mod
from . import card_loader
from . import config as config_mod
from . import llm_client
from . import tts as tts_mod
from .tts import TTSError
from .config import (
    ConfigStore,
    PROJECT_ROOT,
    get_cards_dir,
    get_logs_dir,
    parse_vertex_sa_json,
    resolve_cards_dir,
)
from .dock import WindowDocker
from .engine import WatcherEngine
from .pilot import PilotError

DEFAULT_PORT = 18770
MAX_PORT_SCAN = 20  # 18770 ~ 18790
MAX_JSON_BYTES = 2 * 1024 * 1024
MAX_CONFIG_IMPORT_BYTES = 256 * 1024
MAX_UPLOAD_BYTES = 30 * 1024 * 1024
MAX_AVATAR_BYTES = 10 * 1024 * 1024
AVATAR_SIZE_PX = 256
_AVATAR_FILENAME_RE = re.compile(r"^[a-f0-9]{16}\.(?:png|webp)$")
MAX_STICKER_BATCH = 40
MAX_STICKER_FILE_BYTES = 8 * 1024 * 1024
MAX_STICKER_TOTAL_BYTES = 30 * 1024 * 1024
STICKER_MAX_PX = 256
_STICKER_FILENAME_RE = re.compile(r"^[a-f0-9]{16}\.(?:png|webp|gif|jpg|jpeg)$")
_STICKER_MIME = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
SSE_PING_INTERVAL = 15.0

THEME_CHROME_PALETTE: dict[str, dict[str, Any]] = {
    "folklore": {
        "dark": True,
        "caption": "#1c0709",
        "text": "#f5e9ea",
        "icon_bg": "#5c141c",
        "icon_fg": "#f7e8ea",
        "dot": "#ff4d5a",
        "border": "#8a2430",
    },
    "halo_dark": {
        "dark": True,
        "caption": "#0f172a",
        "text": "#e2e8f0",
        "icon_bg": "#1e3a5f",
        "icon_fg": "#e0f2fe",
        "dot": "#38bdf8",
        "border": "#335c8a",
    },
    "halo_light": {
        "dark": False,
        "caption": "#f2efe8",
        "text": "#1f2430",
        "icon_bg": "#233044",
        "icon_fg": "#f8f6f1",
        "dot": "#c2410c",
        "border": "#3b4c66",
    },
    "default": {
        "dark": True,
        "caption": "#121216",
        "text": "#efeff1",
        "icon_bg": "#3b2d66",
        "icon_fg": "#f3efff",
        "dot": "#a970ff",
        "border": "#604aa3",
    },
    "light": {
        "dark": False,
        "caption": "#f6f7f9",
        "text": "#18181b",
        "icon_bg": "#27272a",
        "icon_fg": "#ffffff",
        "dot": "#772ce8",
        "border": "#3f3f46",
    },
}
_FAVICON_ALLOWED_SIZES: frozenset[int] = frozenset({16, 20, 24, 32, 36, 40, 48, 64, 96, 128, 192, 256})
_FAVICON_DEFAULT_PNG_SIZE = 256
_FAVICON_ICO_SIZES: tuple[tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)
_FAVICON_CACHE_LOCK = threading.Lock()
_FAVICON_CACHE: dict[tuple[str, str], bytes] = {}
_FAVICON_PNG_CACHE: dict[tuple[str, int], bytes] = {}


def _normalize_theme_key(raw: Any) -> str:
    key = str(raw or "").strip().lower()
    if key == "office":
        return "halo_dark"
    if key in THEME_CHROME_PALETTE:
        return key
    return "folklore"


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "").strip().lstrip("#")
    val = int(s, 16)
    return (val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF


def build_chromium_theme_prefs(theme: Any) -> dict[str, Any]:
    """THEME_CHROME_PALETTE 단일 원본에서 Chromium browser.theme 딕셔너리를 생성합니다."""
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    caption = str(pal["caption"]).strip().lstrip("#")
    r, g, b = _hex_to_rgb(caption)
    return {
        "color_scheme2": 2 if bool(pal["dark"]) else 1,
        "user_color2": (0xFF000000 | int(caption, 16)) - 0x100000000,
        "color_variant2": 1,
        "is_grayscale2": (max(r, g, b) - min(r, g, b)) <= 6,
        "follows_system_colors": False,
    }


_LAUNCHED_THEME_LOCK = threading.Lock()
_ENV_WINDOW_THEME = str(os.environ.get("GAME_BUDDY_WINDOW_THEME") or "").strip()
_LAUNCHED_WINDOW_THEME: str = _normalize_theme_key(_ENV_WINDOW_THEME) if _ENV_WINDOW_THEME else ""


def set_launched_window_theme(theme: Any) -> str:
    """전용 앱 창 실행 시점에 프로필에 기록된 테마를 저장합니다."""
    global _LAUNCHED_WINDOW_THEME
    raw = str(theme or "").strip() if theme is not None else ""
    val = _normalize_theme_key(raw) if raw else ""
    with _LAUNCHED_THEME_LOCK:
        _LAUNCHED_WINDOW_THEME = val
        return _LAUNCHED_WINDOW_THEME


def _render_favicon_svg(theme: str) -> bytes:
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    bg = pal["icon_bg"]
    fg = pal["icon_fg"]
    dot = pal["dot"]
    border = pal["border"]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f'<path d="M 15.5 5.5 H 47 A 12 12 0 0 1 59 17.5 V 39 A 12 12 0 0 1 47 51 '
        f'H 24.5 L 12.2 59.6 Q 10.2 61 11.1 58.6 L 14.3 50.8 A 12 12 0 0 1 3.5 39 V 17.5 '
        f'A 12 12 0 0 1 15.5 5.5 Z" fill="{bg}" stroke="{border}" stroke-width="2.4" stroke-linejoin="round"/>'
        f'<polygon points="24,16.8 42.2,28.2 24,39.8" fill="{fg}" stroke="{fg}" stroke-width="2.4" stroke-linejoin="round"/>'
        f'<circle cx="53.2" cy="11" r="8.8" fill="{bg}"/>'
        f'<circle cx="53.2" cy="11" r="6" fill="{dot}"/>'
        "</svg>"
    )
    return svg.encode("utf-8")


def _render_favicon_master_image(theme: str) -> Image.Image:
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    bg = str(pal["icon_bg"])
    fg = str(pal["icon_fg"])
    dot = str(pal["dot"])
    border = str(pal["border"])
    br, bg_c, bb = _hex_to_rgb(border)
    # 투명 배경의 RGB를 테두리 색과 맞춰 리사이즈·샤픈 시 어두운 헤일로 방지
    img = Image.new("RGBA", (512, 512), (br, bg_c, bb, 0))
    draw = ImageDraw.Draw(img)
    # 둥근 방송 말풍선 테두리 (512x512 슈퍼샘플링, 패딩 최소화)
    draw.rounded_rectangle((18, 36, 480, 416), radius=104, fill=border)
    tail_outer = [(208, 402), (96, 476), (122, 394)]
    draw.polygon(tail_outer, fill=border)
    draw.line(tail_outer, fill=border, width=16, joint="curve")
    # 말풍선 내부 채움
    draw.rounded_rectangle((36, 54, 462, 398), radius=86, fill=bg)
    draw.polygon([(190, 394), (112, 450), (132, 386)], fill=bg)
    # 중앙 약간 오른쪽 재생 삼각형 (둥근 꼭짓점)
    tri = [(192, 134), (338, 226), (192, 318)]
    draw.polygon(tri, fill=fg)
    draw.line(tri + [tri[0]], fill=fg, width=16, joint="curve")
    for px, py in tri:
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=fg)
    # 우측 상단 LIVE 점 (icon_bg 얇은 링으로 선명하게 분리)
    draw.ellipse((356, 18, 496, 158), fill=bg)
    draw.ellipse((378, 40, 474, 136), fill=dot)
    return img


def _resize_favicon_image(master: Image.Image, size: int) -> Image.Image:
    resized = master.resize((size, size), Image.Resampling.LANCZOS)
    if size <= 64:
        rgb = resized.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.6, percent=90, threshold=2))
        alpha = resized.getchannel("A")
        resized = Image.merge("RGBA", (*rgb.split(), alpha))
    return resized


def render_favicon_png(theme: str, size: int = _FAVICON_DEFAULT_PNG_SIZE) -> bytes | None:
    """테마와 허용 크기에 맞는 RGBA PNG 파비콘 바이트를 생성·캐시합니다."""
    norm = _normalize_theme_key(theme)
    sz = size if size in _FAVICON_ALLOWED_SIZES else _FAVICON_DEFAULT_PNG_SIZE
    cache_key = (norm, sz)
    with _FAVICON_CACHE_LOCK:
        cached = _FAVICON_PNG_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        master = _render_favicon_master_image(norm)
        resized = _resize_favicon_image(master, sz)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        data = buf.getvalue()
    except Exception:
        return None
    with _FAVICON_CACHE_LOCK:
        _FAVICON_PNG_CACHE[cache_key] = data
    return data


def _parse_favicon_size(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return _FAVICON_DEFAULT_PNG_SIZE
    try:
        sz = int(str(raw).strip())
    except ValueError:
        return _FAVICON_DEFAULT_PNG_SIZE
    return sz if sz in _FAVICON_ALLOWED_SIZES else _FAVICON_DEFAULT_PNG_SIZE


def _get_favicon_bytes(kind: str, theme: str, size: int = _FAVICON_DEFAULT_PNG_SIZE) -> bytes | None:
    norm = _normalize_theme_key(theme)
    if kind == "png":
        return render_favicon_png(norm, size)
    cache_key = (kind, norm)
    with _FAVICON_CACHE_LOCK:
        cached = _FAVICON_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        if kind == "svg":
            data = _render_favicon_svg(norm)
        elif kind == "ico":
            master = _render_favicon_master_image(norm)
            frames = [_resize_favicon_image(master, sz) for sz, _ in _FAVICON_ICO_SIZES]
            buf = io.BytesIO()
            frames[-1].save(buf, format="ICO", append_images=frames[:-1])
            data = buf.getvalue()
        else:
            return None
    except Exception:
        return None
    with _FAVICON_CACHE_LOCK:
        _FAVICON_CACHE[cache_key] = data
    return data

_SAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_FONT_TYPE_SUFFIX_RE = re.compile(r"\s*\((?:TrueType|OpenType|All\s*res|Type\s*1|Bitmap)\)\s*$", re.IGNORECASE)
_FONT_STYLE_SUFFIX_RE = re.compile(
    r"[\s\-]+(?:Regular|Bold|Italic|Oblique|Medium|Semi\s*Bold|Demi\s*Bold|Extra\s*Bold|Ultra\s*Bold|"
    r"Light|Extra\s*Light|Ultra\s*Light|Thin|Black|Heavy|Condensed|Narrow|Extended|Book|Roman|Normal|"
    r"Variable|VF)\s*$",
    re.IGNORECASE,
)
_FONT_UNSAFE_RE = re.compile(r'[;{}()<>\\/"\'`\r\n:]')
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_PRIORITY_FONTS = (
    "pretendard",
    "wanted",
    "suit",
    "noto",
    "nanum",
    "malgun",
    "batang",
    "gungsuh",
    "gulim",
    "dotum",
    "ridi",
    "kopub",
    "gmarket",
    "d2coding",
    "maruburi",
    "paperlogy",
    "ibm plex",
)
_MAX_FONTS = 300


def _clean_font_display_names(val_name: str, blocked_token: str) -> list[str]:
    base = _FONT_TYPE_SUFFIX_RE.sub("", str(val_name or "").strip())
    if not base:
        return []
    out: list[str] = []
    for part in base.split("&"):
        name = part.strip()
        while True:
            nxt = _FONT_STYLE_SUFFIX_RE.sub("", name).strip()
            if not nxt or nxt == name:
                break
            name = nxt
        if not name or name.startswith("@") or len(name) > 80:
            continue
        if _FONT_UNSAFE_RE.search(name):
            continue
        if blocked_token and blocked_token in name.lower():
            continue
        out.append(name)
    return out


def _list_installed_fonts() -> list[str]:
    """Windows 레지스트리에서 설치된 폰트 표시명만 수집합니다 (경로·계정명 비노출)."""
    if os.name != "nt" or winreg is None:
        return []
    blocked = (os.environ.get("USERNAME") or "").strip().lower()
    if len(blocked) < 3:
        blocked = ""
    subkey = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    seen: dict[str, str] = {}
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                idx = 0
                while True:
                    try:
                        val_name, _val_data, _val_type = winreg.EnumValue(key, idx)
                    except OSError:
                        break
                    idx += 1
                    for fname in _clean_font_display_names(val_name, blocked):
                        lk = fname.lower()
                        if lk not in seen:
                            seen[lk] = fname
        except OSError:
            continue

    def _sort_key(item: tuple[str, str]) -> tuple[int, str]:
        lk, orig = item
        if _HANGUL_RE.search(orig) or any(lk.startswith(p) for p in _PRIORITY_FONTS):
            return (0, lk)
        return (1, lk)

    ordered = [orig for _lk, orig in sorted(seen.items(), key=_sort_key)]
    return ordered[:_MAX_FONTS]
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


_REQ_SECRET_FIELDS = (
    "api_key",
    "openai_api_key",
    "gemini_api_key",
    "proxy_key",
    "vertex_proxy_key",
    "elevenlabs_api_key",
    "openai_tts_api_key",
    "vertex_sa_json",
    "service_account_json",
    "sa_json",
    "private_key",
    "access_token",
)
_SA_SECRET_FIELDS = ("vertex_sa_json", "service_account_json", "sa_json")
_DEFAULT_OPENAI_BASE = "https://api.openai.com/v1"
_DEFAULT_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_DEFAULT_ELEVENLABS_BASE = "https://api.elevenlabs.io"
_BLOCKED_CARD_FILENAMES = frozenset({"secrets.json", "config.json"})


def _url_origin(raw: Any) -> tuple[str, str, int] | None:
    s = str(raw or "").strip()
    if not s:
        return None
    parsed = urllib.parse.urlsplit(s)
    if parsed.username is not None or parsed.password is not None:
        return None
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if scheme not in ("http", "https") or not host:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return scheme, host, int(port)


def _same_url_origin(a: Any, b: Any) -> bool:
    oa = _url_origin(a)
    ob = _url_origin(b)
    return oa is not None and ob is not None and oa == ob


def _official_vertex_base(region: str) -> str:
    reg = str(region or "global").strip() or "global"
    if reg == "global":
        return "https://aiplatform.googleapis.com"
    return f"https://{reg}-aiplatform.googleapis.com"


def _collect_req_secrets(body: Any, out: list[str]) -> None:
    if not isinstance(body, dict):
        return
    for field in _REQ_SECRET_FIELDS:
        val = body.get(field)
        if isinstance(val, str):
            s = val.strip()
            if s and s not in out:
                out.append(s)
            if field in _SA_SECRET_FIELDS and s.startswith("{"):
                try:
                    parsed = json.loads(s)
                except Exception:
                    parsed = None
                if isinstance(parsed, dict):
                    for sf in ("private_key", "client_email"):
                        sv = str(parsed.get(sf) or "").strip()
                        if sv and sv not in out:
                            out.append(sv)
        elif isinstance(val, dict) and field in _SA_SECRET_FIELDS:
            for sf in ("private_key", "client_email"):
                sv = str(val.get(sf) or "").strip()
                if sv and sv not in out:
                    out.append(sv)


def _write_temp_file(dest_dir: Path, data: bytes, suffix: str = ".tmp") -> Path:
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", delete=False, dir=dest_dir, prefix=".", suffix=suffix) as tf:
            tmp_path = Path(tf.name)
            tf.write(data)
        return tmp_path
    except Exception:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def _sanitize_upload_filename(raw_name: str) -> str:
    base = Path(str(raw_name or "").replace("\\", "/")).name.strip()
    base = _SAFE_FILENAME_RE.sub("_", base).strip(". ")
    if not base:
        return "card.png"
    stem = Path(base).stem[:100] or "card"
    ext = Path(base).suffix.lower()
    if ext not in card_loader.SUPPORTED_CARD_EXTS:
        raise ValueError(f"지원하지 않는 파일 형식입니다 ({ext or '없음'}). .png/.json/.txt/.md만 가능해요.")
    return f"{stem}{ext}"


def _list_st_cards(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    chars_dir, source = resolve_cards_dir(cfg)
    if chars_dir is None:
        return {"available": False, "source": "none", "cards": []}
    try:
        root_resolved = chars_dir.resolve()
    except OSError:
        return {"available": False, "source": "none", "cards": []}
    items: list[dict[str, Any]] = []
    try:
        for p in sorted(chars_dir.iterdir(), key=lambda x: x.stat().st_mtime if x.is_file() else 0, reverse=True):
            if not p.is_file() or p.is_symlink():
                continue
            ext = p.suffix.lower()
            if ext not in card_loader.SUPPORTED_CARD_EXTS:
                continue
            if p.name.lower() in _BLOCKED_CARD_FILENAMES:
                continue
            try:
                resolved = p.resolve()
                if root_resolved not in resolved.parents:
                    continue
                st = resolved.stat()
            except OSError:
                continue
            items.append(
                {
                    "name": p.stem,
                    "filename": p.name,
                    "path": str(resolved),
                    "size_bytes": int(st.st_size),
                    "mtime": int(st.st_mtime),
                    "ext": ext,
                }
            )
    except OSError:
        return {"available": False, "source": "none", "cards": []}
    return {"available": True, "source": source, "cards": items}


def _resolve_st_filename(st_filename: str, cfg: dict[str, Any]) -> Path:
    """st_filename의 경로 탈출·심볼릭 링크·secrets.json을 차단하고 실제 경로를 반환합니다."""
    name = str(st_filename or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name or "\x00" in name:
        raise ValueError("올바르지 않은 카드 파일 이름입니다.")
    if Path(name).name != name:
        raise ValueError("올바르지 않은 카드 파일 이름입니다.")
    if name.lower() in _BLOCKED_CARD_FILENAMES:
        raise ValueError("보안상 해당 파일은 열 수 없습니다.")
    if Path(name).suffix.lower() not in card_loader.SUPPORTED_CARD_EXTS:
        raise ValueError("지원하지 않는 카드 파일 형식입니다.")
    chars_dir, _source = resolve_cards_dir(cfg)
    if chars_dir is None:
        raise FileNotFoundError("캐릭터 카드 폴더를 찾을 수 없습니다.")
    root_resolved = chars_dir.resolve()
    candidate = root_resolved / name
    if candidate.is_symlink():
        raise ValueError("심볼릭 링크 카드 파일은 열 수 없습니다.")
    resolved = candidate.resolve()
    if root_resolved not in resolved.parents or resolved.name.lower() != name.lower():
        raise ValueError("허용된 카드 폴더 밖의 파일은 열 수 없습니다.")
    return resolved


def _parse_multipart_file(content_type: str, body: bytes) -> tuple[str, bytes]:
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin1", errors="ignore")
    msg = BytesParser(policy=email_default_policy).parsebytes(header + body)
    if not msg.is_multipart():
        raise ValueError("multipart/form-data 형식이 올바르지 않습니다.")
    for part in msg.iter_parts():
        fname = part.get_filename()
        disp = part.get("Content-Disposition", "")
        if fname or 'name="file"' in disp:
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            return (fname or "card.png", payload)
    raise ValueError("업로드할 파일(file 필드)을 찾지 못했습니다.")


_PILOT_LOG_ALLOWED_KEYS = frozenset(
    {
        "ts",
        "type",
        "x",
        "y",
        "direction",
        "key",
        "status",
        "mean_diff",
        "error",
        "latency_ms",
        "ttft_ms",
        "llm_ms",
        "tts_repair_ms",
        "tts_wait_ms",
        "settle_ms",
        "amount",
        "deferred_ts",
    }
)

_DEFAULT_REQUEST_TIMEOUT = 30.0
_SLOW_POST_TIMEOUTS: dict[str, float] = {
    "/api/tts/speak": 120.0,
    "/api/test-connection": 60.0,
    "/api/models": 60.0,
}


def _make_default_docker(config_store: ConfigStore) -> WindowDocker:
    state_file = config_store.path.parent / "dock_state.json"
    try:
        sig = inspect.signature(WindowDocker.__init__)
        has_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
        if has_var_kw or "state_file" in sig.parameters:
            return WindowDocker(state_file=state_file)
    except (TypeError, ValueError):
        pass
    return WindowDocker()


class GameBuddyHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            try:
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            except OSError:
                pass
        super().server_bind()

    def __init__(
        self,
        server_address: tuple[str, int],
        config_store: ConfigStore,
        engine: WatcherEngine,
        web_dir: Path | None = None,
        logs_dir: Path | None = None,
        cards_dir: Path | None = None,
        docker: WindowDocker | None = None,
    ) -> None:
        self.config_store = config_store
        self.engine = engine
        self.docker = docker if docker is not None else _make_default_docker(config_store)
        self.web_dir = web_dir if web_dir is not None else (PROJECT_ROOT / "web")
        self.logs_dir = logs_dir if logs_dir is not None else get_logs_dir()
        self.cards_dir = cards_dir if cards_dir is not None else get_cards_dir()
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        super().__init__(server_address, GameBuddyHandler)


class GameBuddyHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: GameBuddyHTTPServer  # type: ignore[assignment]

    def setup(self) -> None:
        req = getattr(self, "request", None)
        if req is not None and hasattr(req, "settimeout"):
            try:
                req.settimeout(30.0)
            except OSError:
                pass
        super().setup()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # 키·쿼리·개인 경로가 stderr에 남지 않도록 기본 액세스 로그를 비활성화합니다.
        return

    def _allowed_origins(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}

    def _allowed_hosts(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost"}

    def _check_host(self) -> bool:
        host = str(self.headers.get("Host") or "").strip().lower()
        if not host or host not in self._allowed_hosts():
            self._send_json({"ok": False, "error": "허용되지 않은 Host 헤더입니다."}, status=HTTPStatus.FORBIDDEN)
            return False
        sfs = str(self.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sfs == "cross-site":
            self._send_json({"ok": False, "error": "교차 출처(cross-site) 요청은 허용되지 않습니다."}, status=HTTPStatus.FORBIDDEN)
            return False
        return True

    def _check_origin_csrf(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None or not origin.strip():
            self._send_json({"ok": False, "error": "허용되지 않은 Origin 요청입니다."}, status=HTTPStatus.FORBIDDEN)
            return False
        if origin.strip().rstrip("/").lower() in self._allowed_origins():
            return True
        self._send_json({"ok": False, "error": "허용되지 않은 Origin 요청입니다."}, status=HTTPStatus.FORBIDDEN)
        return False

    def _graceful_close_after_early_error(self) -> None:
        conn = getattr(self, "connection", None)
        if conn is None or not hasattr(conn, "settimeout"):
            return
        try:
            conn.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        cl_raw = self.headers.get("Content-Length")
        has_te = bool(self.headers.get("Transfer-Encoding"))
        malformed_cl = False
        expected = 0
        if cl_raw is not None:
            try:
                expected = int(str(cl_raw).strip())
            except ValueError:
                malformed_cl = True
        if expected <= 0 and not has_te and not malformed_cl:
            return
        try:
            known_small = 0 < expected <= 65536 and not has_te and not malformed_cl
            limit = expected if known_small else 65536
            drained = 0
            deadline = time.monotonic() + (0.15 if known_small else 0.05)
            rfile = getattr(self, "rfile", None)
            while drained < limit:
                rem_t = deadline - time.monotonic()
                if rem_t <= 0:
                    break
                conn.settimeout(rem_t)
                to_read = min(4096, limit - drained)
                try:
                    if rfile is not None and hasattr(rfile, "read1"):
                        chunk = rfile.read1(to_read)
                    else:
                        chunk = conn.recv(to_read)
                except (OSError, ValueError):
                    break
                if not chunk:
                    break
                drained += len(chunk)
        except OSError:
            pass

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        status: int = HTTPStatus.OK,
        cache_control: str = "no-store",
        extra_headers: dict[str, str] | None = None,
    ) -> None:
        self.send_response(int(status))
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache_control)
        self.send_header("X-Content-Type-Options", "nosniff")
        early_close = (
            getattr(self, "command", "") == "POST"
            and not getattr(self, "_body_consumed", False)
            and int(status) in (400, 403, 411, 413)
        )
        if early_close:
            self.close_connection = True
            self.send_header("Connection", "close")
        if extra_headers:
            for hk, hv in extra_headers.items():
                self.send_header(str(hk), str(hv))
        self.end_headers()
        if data:
            self.wfile.write(data)
        if early_close:
            try:
                self.wfile.flush()
            except OSError:
                pass
            self._graceful_close_after_early_error()

    def _send_json(self, obj: Any, status: int = HTTPStatus.OK) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(raw, "application/json; charset=utf-8", status=status)

    def _read_body(self, max_bytes: int) -> bytes:
        te_raw = str(self.headers.get("Transfer-Encoding") or "").strip().lower()
        if te_raw and te_raw != "identity":
            raise ValueError("Transfer-Encoding(chunked 등) 요청은 지원하지 않습니다. Content-Length 헤더를 사용해 주세요.")
        cl_raw = self.headers.get("Content-Length")
        if cl_raw is None:
            self._body_consumed = True
            return b""
        try:
            length = int(cl_raw.strip())
        except ValueError as exc:
            raise ValueError("Content-Length 헤더가 올바르지 않습니다.") from exc
        if length < 0:
            raise ValueError("Content-Length가 음수입니다.")
        if length > max_bytes:
            if max_bytes >= 1024 * 1024 and max_bytes % (1024 * 1024) == 0:
                lim_lbl = f"{max_bytes // (1024 * 1024)}MB"
            else:
                lim_lbl = f"{max(1, max_bytes // 1024)}KB"
            raise OverflowError(f"요청 크기가 제한({lim_lbl})을 초과했습니다.")
        if length == 0:
            self._body_consumed = True
            return b""
        data = self.rfile.read(length)
        self._body_consumed = True
        return data

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_body(MAX_JSON_BYTES)
        if not raw.strip():
            return {}
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError("요청 본문이 올바른 JSON이 아닙니다.") from exc
        if not isinstance(obj, dict):
            raise ValueError("JSON 객체 형식이 필요합니다.")
        req_secrets = getattr(self, "_req_secrets", None)
        if isinstance(req_secrets, list):
            _collect_req_secrets(obj, req_secrets)
        return obj

    def _safe_error(self, exc: Exception, extra_secrets: list[str] | None = None) -> str:
        secrets = self.server.config_store.get_all_secrets()
        if extra_secrets:
            for s in extra_secrets:
                if s and s not in secrets:
                    secrets.append(s)
        return llm_client.redact(str(exc), secrets)

    def _resolve_tts_key(self, body: dict[str, Any], provider: str, *, allow_saved_key: bool = True) -> str:
        raw_key = str(body.get("api_key") or "").strip()
        if not raw_key:
            field = "elevenlabs_api_key" if provider == "elevenlabs" else ("openai_tts_api_key" if provider == "openai_tts" else "")
            if field:
                raw_key = str(body.get(field) or "").strip()
        if not allow_saved_key:
            return raw_key
        if not raw_key and provider == "openai_tts":
            reuse_override = body.get("reuse_key")
            if isinstance(reuse_override, bool):
                if reuse_override:
                    raw_key = self.server.config_store.get_tts_api_key("openai_tts") or self.server.config_store.get_api_key("openai_compat")
                elif self.server.config_store.to_public_dict().get("has_openai_tts_key"):
                    raw_key = self.server.config_store.get_tts_api_key("openai_tts")
                return raw_key
        if not raw_key and provider in ("elevenlabs", "openai_tts"):
            raw_key = self.server.config_store.get_tts_api_key(provider)
        return raw_key

    # --- GET ---
    def do_GET(self) -> None:
        if not self._check_host():
            return
        parsed_url = urllib.parse.urlsplit(self.path)
        path = parsed_url.path
        try:
            if path in _STATIC_FILES:
                fname, ctype = _STATIC_FILES[path]
                target = (self.server.web_dir / fname).resolve()
                web_root = self.server.web_dir.resolve()
                if web_root not in target.parents or not target.is_file():
                    self._send_json(
                        {"ok": False, "error": "웹 화면 파일이 아직 준비되지 않았습니다."},
                        status=HTTPStatus.SERVICE_UNAVAILABLE,
                    )
                    return
                self._send_bytes(target.read_bytes(), ctype, status=HTTPStatus.OK, cache_control="no-cache")
                return

            if path in ("/favicon.svg", "/favicon.png", "/favicon.ico"):
                qs = urllib.parse.parse_qs(parsed_url.query)
                q_theme = (qs.get("theme") or [None])[0]
                has_q_theme = q_theme is not None and bool(str(q_theme).strip())
                raw_theme = q_theme if has_q_theme else self.server.config_store.get_config().get("theme")
                norm_theme = _normalize_theme_key(raw_theme)
                if path == "/favicon.svg":
                    data = _get_favicon_bytes("svg", norm_theme)
                    ctype = "image/svg+xml; charset=utf-8"
                    cc = "public, max-age=300" if has_q_theme else "no-cache"
                elif path == "/favicon.png":
                    q_size = (qs.get("size") or [None])[0]
                    req_size = _parse_favicon_size(q_size)
                    data = render_favicon_png(norm_theme, req_size)
                    ctype = "image/png"
                    cc = "public, max-age=300" if has_q_theme else "no-cache"
                else:
                    data = _get_favicon_bytes("ico", norm_theme)
                    ctype = "image/x-icon"
                    cc = "no-cache"
                if data is None:
                    self.send_response(int(HTTPStatus.NO_CONTENT))
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    return
                self._send_bytes(data, ctype, status=HTTPStatus.OK, cache_control=cc)
                return

            if path == "/custom-theme.css":
                data_root = self.server.config_store.path.parent.resolve()
                raw_data_css = data_root / "custom-theme.css"
                themes_root = (PROJECT_ROOT / "themes").resolve()
                raw_local_css = themes_root / "custom.css"
                for raw_cand, allowed_root in ((raw_data_css, data_root), (raw_local_css, themes_root)):
                    if raw_cand.is_symlink():
                        continue
                    try:
                        cand = raw_cand.resolve()
                    except OSError:
                        continue
                    if cand.parent == allowed_root and cand.is_file():
                        self._send_bytes(
                            cand.read_bytes(),
                            "text/css; charset=utf-8",
                            status=HTTPStatus.OK,
                            cache_control="no-store",
                        )
                        return
                self._send_bytes(
                    b"/* optional custom theme */\n",
                    "text/css; charset=utf-8",
                    status=HTTPStatus.OK,
                    cache_control="no-store",
                )
                return

            if path == "/api/state":
                st = self.server.engine.get_state()
                st["config"] = self.server.config_store.to_public_dict()
                self._send_json(st)
                return
            if path == "/api/windows":
                self._send_json({"windows": capture_mod.list_windows()})
                return
            if path == "/api/config":
                self._send_json(self.server.config_store.to_public_dict())
                return
            if path == "/api/st-cards":
                self._send_json(_list_st_cards(self.server.config_store.get_config()))
                return
            if path == "/api/fonts":
                self._send_json({"ok": True, "fonts": _list_installed_fonts()})
                return
            if path == "/api/dock/status":
                self._send_json(self.server.docker.status())
                return
            if path.startswith("/api/avatars/"):
                fname = path[len("/api/avatars/") :]
                if not _AVATAR_FILENAME_RE.fullmatch(fname):
                    self._send_json({"ok": False, "error": "올바르지 않은 프로필 사진 이름입니다."}, status=HTTPStatus.BAD_REQUEST)
                    return
                avatars_dir = (self.server.config_store.path.parent / "avatars").resolve()
                target = (avatars_dir / fname).resolve()
                if avatars_dir not in target.parents or not target.is_file():
                    self._send_json({"ok": False, "error": "프로필 사진을 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
                    return
                ctype = "image/webp" if fname.endswith(".webp") else "image/png"
                self._send_bytes(
                    target.read_bytes(),
                    ctype,
                    status=HTTPStatus.OK,
                    cache_control="public, max-age=31536000, immutable",
                )
                return
            if path.startswith("/api/stickers/"):
                fname = path[len("/api/stickers/") :]
                if not _STICKER_FILENAME_RE.fullmatch(fname):
                    self._send_json({"ok": False, "error": "올바르지 않은 스티커 파일 이름입니다."}, status=HTTPStatus.BAD_REQUEST)
                    return
                stickers_dir = (self.server.config_store.path.parent / "stickers").resolve()
                target = (stickers_dir / fname).resolve()
                if stickers_dir not in target.parents or not target.is_file():
                    self._send_json({"ok": False, "error": "스티커를 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
                    return
                ctype = _STICKER_MIME.get(Path(fname).suffix.lower(), "application/octet-stream")
                self._send_bytes(
                    target.read_bytes(),
                    ctype,
                    status=HTTPStatus.OK,
                    cache_control="public, max-age=31536000, immutable",
                )
                return
            if path == "/api/card/current":
                self._send_json({"card": self.server.engine.get_current_card()})
                return
            if path == "/api/chat/messages":
                self._send_json({"messages": self.server.engine.get_messages()})
                return
            if path == "/api/config/export":
                exp_fn = getattr(self.server.config_store, "export_safe_config", None)
                if callable(exp_fn):
                    safe_cfg = exp_fn()
                else:
                    mod_exp = getattr(config_mod, "export_safe_config", None)
                    if not callable(mod_exp):
                        raise RuntimeError("설정 내보내기 기능을 사용할 수 없습니다.")
                    safe_cfg = mod_exp(self.server.config_store.get_config())
                payload = json.dumps(safe_cfg, ensure_ascii=False, indent=2).encode("utf-8") + b"\n"
                self._send_bytes(
                    payload,
                    "application/json; charset=utf-8",
                    status=HTTPStatus.OK,
                    cache_control="no-store",
                    extra_headers={
                        "Content-Disposition": 'attachment; filename="twoitch-config.json"; filename*=UTF-8\'\'twoitch-config.json'
                    },
                )
                return
            if path == "/api/tts/cache":
                cache_dir = self.server.config_store.path.parent / "tts-cache"
                stats_fn = getattr(tts_mod, "get_cache_stats", None)
                if callable(stats_fn):
                    stats = stats_fn(cache_dir)
                else:
                    stats = {
                        "files": 0,
                        "bytes": 0,
                        "max_files": int(getattr(tts_mod, "_MAX_CACHE_FILES", 300)),
                        "max_bytes": int(getattr(tts_mod, "_MAX_CACHE_BYTES", 150 * 1024 * 1024)),
                    }
                self._send_json({"ok": True, **stats})
                return
            if path == "/api/sessions/export":
                qs = urllib.parse.parse_qs(parsed_url.query)
                sid = (qs.get("id") or [""])[0].strip() or None
                fmt = (qs.get("format") or ["md"])[0].strip().lower() or "md"
                try:
                    exp_res = self.server.engine.export_session(sid=sid, fmt=fmt)
                except ValueError as exc:
                    self._send_json({"ok": False, "error": self._safe_error(exc)}, status=HTTPStatus.BAD_REQUEST)
                    return
                if exp_res is None:
                    self._send_json({"ok": False, "error": "해당 대화방을 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
                    return
                fname, payload, ctype = exp_res
                ext = fmt if fmt in ("md", "txt", "json") else "md"
                ascii_fallback = f"twoitch-chat.{ext}"
                encoded_name = urllib.parse.quote(fname, safe="")
                self._send_bytes(
                    payload,
                    ctype,
                    status=HTTPStatus.OK,
                    cache_control="no-store",
                    extra_headers={
                        "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded_name}'
                    },
                )
                return
            if path == "/api/sessions":
                st = self.server.engine.get_state()
                self._send_json(
                    {
                        "ok": True,
                        "active_session_id": st.get("active_session_id", ""),
                        "sessions": st.get("sessions", []),
                    }
                )
                return
            if path == "/api/preview.jpg":
                jpeg = self.server.engine.get_preview_jpeg()
                if not jpeg:
                    self.send_response(int(HTTPStatus.NO_CONTENT))
                    self.send_header("Content-Length", "0")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                self._send_bytes(jpeg, "image/jpeg", status=HTTPStatus.OK, cache_control="no-store")
                return
            if path == "/api/pilot/log":
                qs = urllib.parse.parse_qs(parsed_url.query)
                raw_lim = (qs.get("limit") or ["30"])[0]
                try:
                    lim = int(str(raw_lim).strip())
                except (TypeError, ValueError):
                    lim = 30
                lim = max(1, min(100, lim))
                log_path = self.server.config_store.path.parent / "logs" / "pilot.jsonl"
                log_lock = getattr(self.server.engine, "_pilot_log_lock", None)
                entries: list[dict[str, Any]] = []
                total = 0
                with (log_lock if log_lock is not None else contextlib.nullcontext()):
                    if log_path.is_file() and not log_path.is_symlink():
                        try:
                            lines = [ln for ln in log_path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                        except OSError:
                            lines = []
                        total = len(lines)
                        for ln in lines[-lim:]:
                            try:
                                obj = json.loads(ln)
                            except Exception:
                                continue
                            if isinstance(obj, dict):
                                entries.append({k: obj[k] for k in _PILOT_LOG_ALLOWED_KEYS if k in obj})
                self._send_json({"ok": True, "entries": entries, "total": total})
                return
            if path == "/api/events":
                origin = self.headers.get("Origin")
                if origin is not None and (not origin.strip() or origin.strip().rstrip("/").lower() not in self._allowed_origins()):
                    self._send_json({"ok": False, "error": "허용되지 않은 Origin 요청입니다."}, status=HTTPStatus.FORBIDDEN)
                    return
                self._handle_sse()
                return

            self._send_json({"ok": False, "error": "요청한 경로를 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def _set_request_timeout(self, timeout: float | None) -> None:
        req = getattr(self, "request", None)
        if req is not None and hasattr(req, "settimeout"):
            try:
                req.settimeout(timeout)
            except OSError:
                pass

    def _handle_sse(self) -> None:
        self._set_request_timeout(None)
        self.send_response(int(HTTPStatus.OK))
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        self.close_connection = True

        q = self.server.engine.subscribe()
        try:
            init_payload = json.dumps(self.server.engine.get_state(), ensure_ascii=False)
            self.wfile.write(f"event: state\ndata: {init_payload}\n\n".encode("utf-8"))
            self.wfile.flush()
            while not self.server.engine._shutdown_event.is_set():  # noqa: SLF001
                try:
                    ev, data = q.get(timeout=SSE_PING_INTERVAL)
                    if ev is None:
                        break
                    body = json.dumps(data, ensure_ascii=False)
                    self.wfile.write(f"event: {ev}\ndata: {body}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    self.wfile.write(b"event: ping\ndata: {}\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
            pass
        finally:
            self.server.engine.unsubscribe(q)

    # --- POST ---
    def do_POST(self) -> None:
        self._body_consumed = False
        if not self._check_host():
            return
        path = urllib.parse.urlsplit(self.path).path
        if not self._check_origin_csrf():
            return
        self._req_secrets = []
        slow_timeout = _SLOW_POST_TIMEOUTS.get(path)
        if slow_timeout is not None:
            self._set_request_timeout(slow_timeout)
        try:
            if path == "/api/config":
                body = self._read_json()
                pub = self.server.config_store.update(body)
                if "vertex_sa_json" in body or body.get("clear_vertex_sa"):
                    llm_client.clear_token_cache()
                self.server.engine.on_config_updated()
                self._send_json({"ok": True, **pub})
                return

            if path == "/api/config/import":
                raw = self._read_body(MAX_CONFIG_IMPORT_BYTES)
                if not raw.strip():
                    raise ValueError("가져올 설정 JSON 본문이 비어 있습니다.")
                try:
                    obj = json.loads(raw.decode("utf-8"))
                except Exception as exc:
                    raise ValueError("설정 파일이 올바른 JSON이 아닙니다.") from exc
                if not isinstance(obj, dict):
                    raise ValueError("JSON 객체 형식이 필요합니다.")
                filt_fn = getattr(config_mod, "filter_importable_config", None)
                if not callable(filt_fn):
                    raise RuntimeError("설정 불러오기 기능을 사용할 수 없습니다.")
                filtered = filt_fn(obj)
                if not isinstance(filtered, dict):
                    filtered = {}
                applied_keys = sorted(str(k) for k in filtered.keys())
                if filtered:
                    self.server.config_store.update(filtered)
                    self.server.engine.on_config_updated()
                self._send_json({"ok": True, "applied_keys": applied_keys})
                return

            if path == "/api/card/load":
                body = self._read_json()
                raw_path = str(body.get("path") or "").strip()
                st_filename = str(body.get("st_filename") or "").strip()
                source = str(body.get("source") or "file").strip() or "file"
                if st_filename:
                    resolved = _resolve_st_filename(st_filename, self.server.config_store.get_config())
                    raw_path = str(resolved)
                elif raw_path:
                    if "\x00" in raw_path:
                        raise ValueError("올바르지 않은 카드 파일 경로입니다.")
                    cand = Path(raw_path)
                    if cand.is_symlink():
                        raise PermissionError("심볼릭 링크 카드 파일은 열 수 없습니다.")
                    resolved = cand.resolve()
                    if resolved.name.lower() in _BLOCKED_CARD_FILENAMES:
                        raise PermissionError("보안상 해당 파일은 열 수 없습니다.")
                    cur_cfg = self.server.config_store.get_config()
                    allowed_roots = [self.server.cards_dir.resolve()]
                    st_dir, _src = resolve_cards_dir(cur_cfg)
                    if st_dir is not None:
                        allowed_roots.append(st_dir.resolve())
                    if not any(root in resolved.parents for root in allowed_roots):
                        raise PermissionError("허용된 카드 폴더 밖의 파일은 열 수 없습니다.")
                    raw_path = str(resolved)
                if not raw_path:
                    self.server.engine.unload_card()
                    self._send_json({"ok": True, "card": None})
                    return
                detail = self.server.engine.load_card(raw_path, source=source)
                self._send_json({"ok": True, "card": detail})
                return

            if path == "/api/card/upload":
                self._handle_card_upload()
                return

            if path == "/api/card/select":
                body = self._read_json()
                ids = body.get("selected_entries")
                if ids is None:
                    ids = body.get("entry_ids")
                if not isinstance(ids, list):
                    raise ValueError("selected_entries 목록이 필요합니다.")
                pmode = str(body.get("prompt_mode") or "").strip()
                if pmode in ("compact", "full"):
                    self.server.config_store.update({"prompt_mode": pmode})
                res = self.server.engine.select_card_entries(ids)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/watcher/start":
                body = self._read_json()
                hwnd = body.get("hwnd")
                if hwnd is None:
                    raise ValueError("hwnd 값이 필요합니다.")
                state = self.server.engine.start(int(hwnd), title=body.get("title"))
                self._send_json({"ok": True, "state": state})
                return

            if path == "/api/watcher/stop":
                self._read_body(MAX_JSON_BYTES)
                state = self.server.engine.stop()
                self._send_json({"ok": True, "state": state})
                return

            if path == "/api/watcher/pause":
                body = self._read_json()
                val = body.get("paused") if "paused" in body else None
                state = self.server.engine.set_paused(None if val is None else bool(val))
                self._send_json({"ok": True, "state": state})
                return

            if path == "/api/watcher/reset-count":
                self._read_body(MAX_JSON_BYTES)
                state = self.server.engine.reset_count()
                self._send_json({"ok": True, "state": state})
                return

            if path == "/api/watcher/capture-now":
                self._read_body(MAX_JSON_BYTES)
                res = self.server.engine.capture_now()
                self._send_json(res)
                return

            if path == "/api/chat/send":
                body = self._read_json()
                text = str(body.get("text") or "")
                attach = bool(body.get("attach_screen", True))
                res = self.server.engine.send_user_message(text, attach_screen=attach)
                self._send_json(res)
                return

            if path == "/api/chat/clear":
                self._read_body(MAX_JSON_BYTES)
                self.server.engine.clear_messages()
                self._send_json({"ok": True})
                return

            if path == "/api/chat/save":
                self._read_body(MAX_JSON_BYTES)
                res = self.server.engine.save_log(self.server.logs_dir)
                self._send_json(res)
                return

            if path == "/api/chat/delete":
                body = self._read_json()
                msg_id = body.get("id")
                if msg_id is None or (isinstance(msg_id, str) and not msg_id.strip()):
                    raise ValueError("삭제할 메시지 id가 필요합니다.")
                if not self.server.engine.delete_message(msg_id):
                    self._send_json({"ok": False, "error": "해당 메시지를 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"ok": True, "id": msg_id})
                return

            if path == "/api/chat/edit":
                body = self._read_json()
                msg_id = body.get("id")
                if msg_id is None or (isinstance(msg_id, str) and not msg_id.strip()):
                    raise ValueError("수정할 메시지 id가 필요합니다.")
                raw_text = body.get("text")
                if not isinstance(raw_text, str):
                    raise ValueError("수정할 메시지 text가 필요합니다.")
                raw_tts = body.get("tts") if "tts" in body else None
                res = self.server.engine.edit_message(msg_id, raw_text, tts=raw_tts)
                if res is None:
                    self._send_json({"ok": False, "error": "해당 메시지를 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json(res)
                return

            if path == "/api/chat/regenerate":
                self._read_body(MAX_JSON_BYTES)
                res = self.server.engine.regenerate_last_turn()
                if not res.get("ok"):
                    st = int(res.get("status") or HTTPStatus.BAD_REQUEST)
                    self._send_json({"ok": False, "error": str(res.get("error") or "재생성에 실패했어요.")}, status=st)
                    return
                self._send_json({"ok": True, "removed_ids": list(res.get("removed_ids") or [])})
                return

            if path == "/api/chat/cancel":
                self._read_body(MAX_JSON_BYTES)
                res = self.server.engine.cancel_current_generation()
                self._send_json(res)
                return

            if path == "/api/test-connection":
                body = self._read_json()
                saved_cfg = self.server.config_store.get_config()
                cfg = dict(saved_cfg)
                prov = str(body.get("provider") or cfg["provider"]).strip()
                if prov in ("openai_compat", "gemini_native", "vertex_sa"):
                    cfg["provider"] = prov
                for k in (
                    "openai_base_url",
                    "openai_model",
                    "gemini_base_url",
                    "gemini_model",
                    "vertex_project_id",
                    "vertex_region",
                    "vertex_model",
                    "vertex_base_url",
                ):
                    if isinstance(body.get(k), str):
                        val = body[k].strip()
                        if k.endswith("_url") and val and not (val.startswith("http://") or val.startswith("https://")):
                            raise ValueError(f"{k}는 http:// 또는 https:// 주소여야 합니다.")
                        if val or k in ("vertex_base_url", "vertex_project_id"):
                            cfg[k] = val
                if isinstance(body.get("base_url"), str) and body["base_url"].strip():
                    bu = body["base_url"].strip()
                    if not (bu.startswith("http://") or bu.startswith("https://")):
                        raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
                    if cfg["provider"] == "gemini_native":
                        cfg["gemini_base_url"] = bu
                    elif cfg["provider"] == "vertex_sa":
                        cfg["vertex_base_url"] = bu
                    else:
                        cfg["openai_base_url"] = bu
                if isinstance(body.get("model"), str) and body["model"].strip():
                    md = body["model"].strip()
                    if cfg["provider"] == "gemini_native":
                        cfg["gemini_model"] = md
                    elif cfg["provider"] == "vertex_sa":
                        cfg["vertex_model"] = md
                    else:
                        cfg["openai_model"] = md

                if cfg["provider"] == "vertex_sa":
                    saved_vbase = str(saved_cfg.get("vertex_base_url") or "").strip() or _official_vertex_base(
                        str(saved_cfg.get("vertex_region") or "global")
                    )
                    req_vbase = str(cfg.get("vertex_base_url") or "").strip() or _official_vertex_base(
                        str(cfg.get("vertex_region") or "global")
                    )
                    same_v_origin = _same_url_origin(req_vbase, saved_vbase)
                    raw_sa = body.get("vertex_sa_json")
                    has_explicit_sa = raw_sa is not None and not (isinstance(raw_sa, str) and not raw_sa.strip())
                    if has_explicit_sa:
                        sa_obj = parse_vertex_sa_json(raw_sa)
                    elif not same_v_origin:
                        raise ValueError("저장된 주소와 다른 base_url을 테스트할 때는 서비스 계정 JSON을 직접 입력해 주세요.")
                    else:
                        sa_obj = self.server.config_store.get_vertex_sa()
                    vpk = str(body.get("vertex_proxy_key") or "").strip()
                    if not vpk and same_v_origin:
                        vpk = self.server.config_store.get_vertex_proxy_key()
                    res = llm_client.test_connection(cfg, "", vertex_sa=sa_obj, vertex_proxy_key=vpk)
                else:
                    raw_key = str(body.get("api_key") or "").strip()
                    if not raw_key:
                        field = "gemini_api_key" if cfg["provider"] == "gemini_native" else "openai_api_key"
                        raw_key = str(body.get(field) or "").strip()
                    if cfg["provider"] == "gemini_native":
                        saved_base = str(saved_cfg.get("gemini_base_url") or _DEFAULT_GEMINI_BASE).strip()
                        req_base = str(cfg.get("gemini_base_url") or saved_base).strip()
                    else:
                        saved_base = str(saved_cfg.get("openai_base_url") or _DEFAULT_OPENAI_BASE).strip()
                        req_base = str(cfg.get("openai_base_url") or saved_base).strip()
                    same_origin = _same_url_origin(req_base, saved_base)
                    if not raw_key:
                        if not same_origin:
                            raise ValueError("저장된 주소와 다른 base_url을 테스트할 때는 API 키를 직접 입력해 주세요.")
                        raw_key = self.server.config_store.get_api_key(cfg["provider"])
                    res = llm_client.test_connection(cfg, raw_key)
                self._send_json(res)
                return

            if path == "/api/models":
                body = self._read_json()
                cfg = self.server.config_store.get_config()
                prov = str(body.get("provider") or cfg["provider"]).strip()
                if prov not in ("openai_compat", "gemini_native", "vertex_sa"):
                    raise ValueError("지원하지 않는 공급자입니다.")
                base_url = str(body.get("base_url") or "").strip()
                if base_url and not (base_url.startswith("http://") or base_url.startswith("https://")):
                    raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
                raw_key = str(body.get("api_key") or "").strip()
                if not raw_key:
                    field = "gemini_api_key" if prov == "gemini_native" else ("vertex_proxy_key" if prov == "vertex_sa" else "openai_api_key")
                    raw_key = str(body.get(field) or "").strip()
                allow_saved = True
                if base_url:
                    if prov == "gemini_native":
                        saved_base = str(cfg.get("gemini_base_url") or _DEFAULT_GEMINI_BASE).strip()
                    elif prov == "vertex_sa":
                        saved_base = str(cfg.get("vertex_base_url") or "").strip() or _official_vertex_base(
                            str(cfg.get("vertex_region") or "global")
                        )
                    else:
                        saved_base = str(cfg.get("openai_base_url") or _DEFAULT_OPENAI_BASE).strip()
                    allow_saved = _same_url_origin(base_url, saved_base)
                if not raw_key and prov in ("openai_compat", "gemini_native"):
                    if not allow_saved:
                        raise ValueError("저장된 주소와 다른 base_url에서 모델을 조회할 때는 API 키를 직접 입력해 주세요.")
                    raw_key = self.server.config_store.get_api_key(prov)
                vpk = str(body.get("vertex_proxy_key") or "").strip() or (raw_key if prov == "vertex_sa" else "")
                if not vpk and prov == "vertex_sa":
                    if not allow_saved:
                        raise ValueError("저장된 주소와 다른 Vertex base_url에서 모델을 조회할 때는 API 키를 직접 입력해 주세요.")
                    vpk = self.server.config_store.get_vertex_proxy_key()
                res = llm_client.list_models(
                    cfg,
                    api_key=raw_key,
                    base_url=base_url,
                    provider=prov,
                    vertex_proxy_key=vpk,
                )
                self._send_json(res)
                return

            if path == "/api/profiles/save":
                body = self._read_json()
                prof = self.server.config_store.save_profile(body)
                if prof.get("provider") == "vertex_sa" and body.get("activate", True):
                    llm_client.clear_token_cache()
                self.server.engine.on_config_updated()
                self._send_json({"ok": True, "profile": prof, "config": self.server.config_store.to_public_dict()})
                return

            if path == "/api/profiles/activate":
                body = self._read_json()
                pid = str(body.get("id") or body.get("profile_id") or "").strip()
                prof = self.server.config_store.activate_profile(pid)
                if prof.get("provider") == "vertex_sa":
                    llm_client.clear_token_cache()
                self.server.engine.on_config_updated()
                self._send_json({"ok": True, "config": self.server.config_store.to_public_dict()})
                return

            if path == "/api/profiles/delete":
                body = self._read_json()
                pid = str(body.get("id") or body.get("profile_id") or "").strip()
                self.server.config_store.delete_profile(pid)
                self.server.engine.on_config_updated()
                self._send_json({"ok": True, "config": self.server.config_store.to_public_dict()})
                return

            if path == "/api/dock/enable":
                body = self._read_json()
                game_hwnd = body.get("game_hwnd")
                if game_hwnd is None:
                    game_hwnd = body.get("hwnd")
                if game_hwnd is None:
                    game_hwnd = self.server.engine.get_state().get("target_hwnd")
                rect_css = body.get("rect_css") if "rect_css" in body else body.get("rect")
                raw_dpr = body.get("dpr", 1.0)
                dpr = float(1.0 if raw_dpr is None or raw_dpr == "" else raw_dpr)
                default_aspect = str(self.server.config_store.get_config().get("dock_aspect") or "native")
                aspect = str(body.get("aspect") or default_aspect)
                maximize_app = bool(body.get("maximize_app", True))
                app_title = str(body.get("app_title") or "투위치")
                client_id = str(body.get("client_id") or "")
                res = self.server.docker.enable(
                    game_hwnd=int(game_hwnd or 0),
                    rect_css=rect_css,
                    dpr=dpr,
                    aspect=aspect,
                    maximize_app=maximize_app,
                    app_title=app_title,
                    client_id=client_id,
                )
                self._send_json(res)
                return

            if path == "/api/dock/update":
                body = self._read_json()
                rect_css = body.get("rect_css") if "rect_css" in body else body.get("rect")
                raw_dpr = body.get("dpr", 1.0)
                dpr = float(1.0 if raw_dpr is None or raw_dpr == "" else raw_dpr)
                default_aspect = str(self.server.config_store.get_config().get("dock_aspect") or "native")
                aspect = str(body.get("aspect") or default_aspect)
                res = self.server.docker.update(rect_css=rect_css, dpr=dpr, aspect=aspect)
                self._send_json(res)
                return

            if path == "/api/dock/disable":
                body = self._read_json()
                restore_game = bool(body.get("restore_game", True))
                restore_app = bool(body.get("restore_app", True))
                client_id = str(body.get("client_id") or "")
                res = self.server.docker.disable(
                    restore_game=restore_game,
                    restore_app=restore_app,
                    client_id=client_id,
                )
                self._send_json(res)
                return

            if path == "/api/window/theme":
                body = self._read_json()
                raw_theme = body.get("theme")
                if raw_theme is None or not str(raw_theme).strip():
                    raw_theme = self.server.config_store.get_config().get("theme")
                norm_theme = _normalize_theme_key(raw_theme)
                app_title = str(body.get("app_title") or "투위치").strip()[:120] or "투위치"
                pal = THEME_CHROME_PALETTE[norm_theme]
                applied = bool(
                    self.server.docker.apply_window_theme(
                        norm_theme,
                        app_title=app_title,
                        dark=bool(pal["dark"]),
                        caption_hex=str(pal["caption"]),
                        text_hex=str(pal["text"]),
                        border_hex=str(pal.get("border") or ""),
                        icon_provider=lambda sz, _t=norm_theme: render_favicon_png(_t, sz),
                    )
                )
                with _LAUNCHED_THEME_LOCK:
                    launched_theme = _LAUNCHED_WINDOW_THEME or ""
                self._send_json(
                    {
                        "ok": True,
                        "theme": norm_theme,
                        "applied": applied,
                        "launched_theme": launched_theme,
                        "titlebar_restart_required": bool(launched_theme and norm_theme != launched_theme),
                    }
                )
                return

            if path == "/api/pilot/step":
                body = self._read_json()
                raw_ut = body.get("user_text")
                if raw_ut is None:
                    raw_ut = body.get("text")
                user_text = str(raw_ut or "")
                raw_hx = body.get("hint_x")
                raw_hy = body.get("hint_y")
                has_hx = raw_hx is not None
                has_hy = raw_hy is not None
                hint_x: float | None = None
                hint_y: float | None = None
                if has_hx != has_hy:
                    raise ValueError("hint_x와 hint_y는 함께 전달해야 합니다.")
                if has_hx and has_hy:
                    if isinstance(raw_hx, bool) or isinstance(raw_hy, bool):
                        raise ValueError("hint_x/hint_y는 0..1 범위의 숫자여야 합니다.")
                    try:
                        hx_val = float(raw_hx)
                        hy_val = float(raw_hy)
                    except (TypeError, ValueError) as exc:
                        raise ValueError("hint_x/hint_y는 0..1 범위의 숫자여야 합니다.") from exc
                    if not (math.isfinite(hx_val) and math.isfinite(hy_val) and 0.0 <= hx_val <= 1.0 and 0.0 <= hy_val <= 1.0):
                        raise ValueError("hint_x/hint_y는 0..1 범위의 유한한 숫자여야 합니다.")
                    hint_x = hx_val
                    hint_y = hy_val
                res = self.server.engine.pilot_step(user_text=user_text, hwnd=body.get("hwnd"), hint_x=hint_x, hint_y=hint_y)
                self._send_json(res)
                return

            if path == "/api/pilot/start":
                body = self._read_json()
                res = self.server.engine.pilot_start_auto(hwnd=body.get("hwnd"))
                self._send_json(res)
                return

            if path == "/api/pilot/stop":
                body = self._read_json()
                reason = str(body.get("reason") or "")
                res = self.server.engine.pilot_stop_auto(reason=reason)
                self._send_json(res)
                return

            if path == "/api/pilot/confirm":
                body = self._read_json()
                approve_raw = body.get("approve")
                if not isinstance(approve_raw, bool):
                    raise ValueError("approve(true/false) 값이 필요합니다.")
                res = self.server.engine.pilot_confirm_pending(approve=approve_raw)
                self._send_json(res)
                return

            if path == "/api/pilot/advance":
                body = self._read_json()
                method = body.get("method") if "method" in body else "click"
                res = self.server.engine.pilot_advance_once(method=str(method) if method is not None else "", hwnd=body.get("hwnd"))
                self._send_json(res)
                return

            if path == "/api/pilot/reset":
                self._read_json()
                res = self.server.engine.pilot_reset_count()
                self._send_json(res)
                return

            if path == "/api/pilot/client-state":
                body = self._read_json()
                tts_playing: bool | None = None
                tts_pending: int | None = None
                typing: bool | None = None
                seq: int | None = None
                turn_id: str | None = None
                is_lead: bool | None = None
                if "tts_playing" in body and body["tts_playing"] is not None:
                    if not isinstance(body["tts_playing"], bool):
                        raise ValueError("tts_playing 값은 불리언(true/false)이어야 합니다.")
                    tts_playing = body["tts_playing"]
                if "tts_pending" in body and body["tts_pending"] is not None:
                    raw_tp = body["tts_pending"]
                    if isinstance(raw_tp, bool) or not isinstance(raw_tp, int):
                        raise ValueError("tts_pending 값은 정수여야 합니다.")
                    tts_pending = max(0, min(100, raw_tp))
                if "typing" in body and body["typing"] is not None:
                    if not isinstance(body["typing"], bool):
                        raise ValueError("typing 값은 불리언(true/false)이어야 합니다.")
                    typing = body["typing"]
                if "seq" in body and body["seq"] is not None:
                    raw_seq = body["seq"]
                    if isinstance(raw_seq, bool) or not isinstance(raw_seq, int) or raw_seq < 0:
                        raise ValueError("seq 값은 0 이상의 정수여야 합니다.")
                    seq = raw_seq
                if "turn_id" in body and body["turn_id"] is not None:
                    if not isinstance(body["turn_id"], str):
                        raise ValueError("turn_id 값은 문자열이어야 합니다.")
                    turn_id = body["turn_id"].strip()[:64]
                if "is_lead" in body and body["is_lead"] is not None:
                    if not isinstance(body["is_lead"], bool):
                        raise ValueError("is_lead 값은 불리언(true/false)이어야 합니다.")
                    is_lead = body["is_lead"]
                res = self.server.engine.update_pilot_client_state(
                    tts_playing=tts_playing,
                    tts_pending=tts_pending,
                    typing=typing,
                    seq=seq,
                    turn_id=turn_id,
                    is_lead=is_lead,
                )
                self._send_json({"ok": True, **res})
                return

            if path == "/api/avatars/upload":
                self._handle_avatar_upload()
                return

            if path == "/api/avatars/delete":
                body = self._read_json()
                speaker = str(body.get("speaker") or "").strip()
                if not speaker:
                    raise ValueError("화자 이름(speaker)이 필요합니다.")
                avatars = self.server.config_store.delete_speaker_avatar(speaker)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "speaker_avatars": avatars})
                return

            if path == "/api/colors/set":
                body = self._read_json()
                speaker = str(body.get("speaker") or "").strip()
                if not speaker:
                    raise ValueError("화자 이름(speaker)이 필요합니다.")
                raw_color = body.get("color")
                if not isinstance(raw_color, str):
                    raise ValueError("색상(color) 값이 필요합니다.")
                colors = self.server.config_store.set_speaker_color(speaker, raw_color)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "speaker_colors": colors})
                return

            if path == "/api/colors/delete":
                body = self._read_json()
                speaker = str(body.get("speaker") or "").strip()
                if not speaker:
                    raise ValueError("화자 이름(speaker)이 필요합니다.")
                colors = self.server.config_store.delete_speaker_color(speaker)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "speaker_colors": colors})
                return

            if path == "/api/stickers/upload":
                self._handle_stickers_upload()
                return

            if path == "/api/stickers/update":
                body = self._read_json()
                sid = str(body.get("id") or "").strip()
                stickers = self.server.config_store.update_sticker(
                    sid,
                    name=body.get("name") if "name" in body else None,
                    speaker=body.get("speaker") if "speaker" in body else None,
                    hint=body.get("hint") if "hint" in body else None,
                )
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "stickers": stickers})
                return

            if path == "/api/stickers/delete":
                body = self._read_json()
                sid = str(body.get("id") or "").strip()
                stickers = self.server.config_store.delete_sticker(sid)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "stickers": stickers})
                return

            if path == "/api/sessions/create":
                body = self._read_json()
                title = str(body.get("title") or "새 대화")
                sess = self.server.engine.create_session(title=title)
                self._send_json(
                    {
                        "ok": True,
                        "session": sess,
                        "state": self.server.engine.get_state(),
                        "messages": self.server.engine.get_messages(),
                    }
                )
                return

            if path == "/api/sessions/switch":
                body = self._read_json()
                sid = str(body.get("id") or "").strip()
                res = self.server.engine.switch_session(sid)
                self._send_json({"ok": True, "state": res["state"], "messages": res["messages"]})
                return

            if path == "/api/sessions/rename":
                body = self._read_json()
                sid = str(body.get("id") or "").strip()
                title = str(body.get("title") or "")
                summary = self.server.engine.rename_session(sid, title)
                self._send_json({"ok": True, "session": summary, "state": self.server.engine.get_state()})
                return

            if path == "/api/sessions/delete":
                body = self._read_json()
                sid = str(body.get("id") or "").strip()
                res = self.server.engine.delete_session(sid)
                self._send_json({"ok": True, **res})
                return

            if path == "/api/sessions/duplicate":
                body = self._read_json()
                sid = str(body.get("id") or "").strip() or None
                switch_val = bool(body.get("switch", True))
                res = self.server.engine.duplicate_session(sid=sid, switch=switch_val)
                if res is None:
                    self._send_json({"ok": False, "error": "해당 대화방을 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"ok": True, "id": res["id"], "session": res["session"]})
                return

            if path == "/api/sessions/author-note":
                body = self._read_json()
                sid = str(body.get("id") or "").strip() or None
                note = str(body.get("author_note") or "") if "author_note" in body else ""
                try:
                    res = self.server.engine.update_session_author_note(sid, note)
                except FileNotFoundError as exc:
                    self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"ok": True, "id": res["id"], "author_note": res["author_note"]})
                return

            if path == "/api/memory/update":
                body = self._read_json()
                summary = str(body.get("summary") if "summary" in body else "")
                updated = self.server.engine.update_memory(summary)
                self._send_json({"ok": True, "memory_summary": updated, "state": self.server.engine.get_state()})
                return

            if path == "/api/memory/summarize":
                self._read_json()
                res = self.server.engine.trigger_summarize(manual=True)
                self._send_json(res)
                return

            if path == "/api/tts/cache/clear":
                self._read_body(MAX_JSON_BYTES)
                cache_dir = self.server.config_store.path.parent / "tts-cache"
                clr_fn = getattr(tts_mod, "clear_cache", None)
                if callable(clr_fn):
                    res = clr_fn(cache_dir)
                else:
                    res = {"removed_files": 0, "freed_bytes": 0}
                self._send_json({"ok": True, **res})
                return

            if path == "/api/tts/models":
                body = self._read_json()
                cfg = self.server.config_store.get_config()
                prov = str(body.get("provider") or cfg.get("tts_provider") or "browser").strip().lower()
                base_url = str(body.get("base_url") or "").strip()
                if base_url and not (base_url.startswith("http://") or base_url.startswith("https://")):
                    raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
                allow_saved = True
                if base_url and prov in ("openai_tts", "elevenlabs"):
                    saved_base = (
                        str(cfg.get("openai_tts_base_url") or _DEFAULT_OPENAI_BASE).strip()
                        if prov == "openai_tts"
                        else _DEFAULT_ELEVENLABS_BASE
                    )
                    allow_saved = _same_url_origin(base_url, saved_base)
                raw_key = self._resolve_tts_key(body, prov, allow_saved_key=allow_saved)
                if not allow_saved and not raw_key and prov in ("openai_tts", "elevenlabs"):
                    raise ValueError("저장된 주소와 다른 TTS base_url을 사용할 때는 API 키를 직접 입력해 주세요.")
                try:
                    res = tts_mod.list_tts_models(cfg, provider=prov, api_key=raw_key, base_url=base_url)
                except TTSError as exc:
                    st = max(400, min(599, exc.status_code))
                    self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets + [raw_key])}, status=st)
                    return
                self._send_json(res)
                return

            if path == "/api/tts/voices":
                body = self._read_json()
                cfg = self.server.config_store.get_config()
                prov = str(body.get("provider") or cfg.get("tts_provider") or "browser").strip().lower()
                base_url = str(body.get("base_url") or "").strip()
                if base_url and not (base_url.startswith("http://") or base_url.startswith("https://")):
                    raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
                allow_saved = True
                if base_url and prov in ("openai_tts", "elevenlabs"):
                    saved_base = (
                        str(cfg.get("openai_tts_base_url") or _DEFAULT_OPENAI_BASE).strip()
                        if prov == "openai_tts"
                        else _DEFAULT_ELEVENLABS_BASE
                    )
                    allow_saved = _same_url_origin(base_url, saved_base)
                raw_key = self._resolve_tts_key(body, prov, allow_saved_key=allow_saved)
                if not allow_saved and not raw_key and prov in ("openai_tts", "elevenlabs"):
                    raise ValueError("저장된 주소와 다른 TTS base_url을 사용할 때는 API 키를 직접 입력해 주세요.")
                try:
                    res = tts_mod.list_tts_voices(cfg, provider=prov, api_key=raw_key, base_url=base_url)
                except TTSError as exc:
                    st = max(400, min(599, exc.status_code))
                    self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets + [raw_key])}, status=st)
                    return
                self._send_json(res)
                return

            if path == "/api/tts/voice-map/set":
                body = self._read_json()
                speaker = str(body.get("speaker") or "").strip()
                if not speaker:
                    raise ValueError("화자 이름(speaker)이 필요해요.")
                if isinstance(body.get("entry"), dict):
                    entry = dict(body["entry"])
                else:
                    entry = {
                        "voice_id": body.get("voice_id", ""),
                        "label": body.get("label", ""),
                        "lang": body.get("lang", ""),
                        "muted": body.get("muted", False),
                    }
                vmap = self.server.config_store.set_tts_voice(speaker, entry)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "tts_voice_map": vmap})
                return

            if path == "/api/tts/voice-map/delete":
                body = self._read_json()
                speaker = str(body.get("speaker") or "").strip()
                if not speaker:
                    raise ValueError("화자 이름(speaker)이 필요해요.")
                vmap = self.server.config_store.delete_tts_voice(speaker)
                self.server.engine.broadcast_state()
                self._send_json({"ok": True, "tts_voice_map": vmap})
                return

            if path == "/api/tts/speak":
                body = self._read_json()
                cfg = self.server.config_store.get_config()
                prov = str(body.get("provider") or cfg.get("tts_provider") or "browser").strip().lower()
                base_url = str(body.get("base_url") or "").strip()
                if base_url and not (base_url.startswith("http://") or base_url.startswith("https://")):
                    raise ValueError("base_url은 http:// 또는 https:// 주소여야 합니다.")
                allow_saved = True
                if base_url and prov in ("openai_tts", "elevenlabs"):
                    saved_base = (
                        str(cfg.get("openai_tts_base_url") or _DEFAULT_OPENAI_BASE).strip()
                        if prov == "openai_tts"
                        else _DEFAULT_ELEVENLABS_BASE
                    )
                    allow_saved = _same_url_origin(base_url, saved_base)
                if base_url:
                    if prov == "openai_tts":
                        cfg["openai_tts_base_url"] = base_url
                    elif prov == "voicevox":
                        cfg["voicevox_base_url"] = base_url
                if isinstance(body.get("model"), str) and body["model"].strip():
                    if prov == "elevenlabs":
                        cfg["elevenlabs_model"] = body["model"].strip()[:100]
                    elif prov == "openai_tts":
                        cfg["openai_tts_model"] = body["model"].strip()[:120]
                raw_key = self._resolve_tts_key(body, prov, allow_saved_key=allow_saved)
                if not allow_saved and not raw_key and prov in ("openai_tts", "elevenlabs"):
                    raise ValueError("저장된 주소와 다른 TTS base_url을 사용할 때는 API 키를 직접 입력해 주세요.")
                req_speaker = str(body.get("speaker") or "").strip()
                req_voice_id = str(body.get("voice_id") or "").strip()
                req_lang = str(body.get("lang") or "").strip()
                if req_speaker:
                    vmap = cfg.get("tts_voice_map") or {}
                    resolved_entry = (
                        vmap.get(req_speaker)
                        if (isinstance(vmap, dict) and req_speaker in vmap)
                        else self.server.config_store.get_tts_voice(req_speaker)
                    )
                    if isinstance(resolved_entry, dict):
                        if bool(resolved_entry.get("muted", False)):
                            self._send_json(
                                {"ok": False, "error": "음소거된 화자는 음성을 합성하지 않아요."},
                                status=HTTPStatus.BAD_REQUEST,
                            )
                            return
                        if not req_voice_id:
                            req_voice_id = str(resolved_entry.get("voice_id") or "").strip()
                        if not req_lang:
                            req_lang = str(resolved_entry.get("lang") or "").strip()
                try:
                    synth_res = tts_mod.synthesize_speech(
                        cfg=cfg,
                        data_dir=self.server.config_store.path.parent,
                        text=str(body.get("text") or ""),
                        speaker=req_speaker,
                        voice_id=req_voice_id,
                        lang=req_lang,
                        provider=prov,
                        api_key=raw_key,
                    )
                    audio, ctype, hit = synth_res[:3]
                except TTSError as exc:
                    st = max(400, min(599, exc.status_code))
                    self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets + [raw_key])}, status=st)
                    return
                resp_headers: dict[str, str] = {"X-TTS-Cache": "hit" if hit else "miss"}
                try:
                    req_speed = round(max(0.5, min(2.0, float(cfg.get("tts_speed", 1.0)))), 2)
                except (TypeError, ValueError):
                    req_speed = 1.0
                eff_speed = req_speed
                if len(synth_res) >= 4 and synth_res[3] is not None:
                    try:
                        eff_speed = round(float(synth_res[3]), 2)
                    except (TypeError, ValueError):
                        eff_speed = req_speed
                else:
                    eff_fn = getattr(tts_mod, "get_effective_tts_speed", None) or getattr(tts_mod, "get_effective_speed", None)
                    if callable(eff_fn):
                        try:
                            eff_speed = round(float(eff_fn(prov, req_speed)), 2)
                        except Exception:
                            eff_speed = req_speed
                    elif prov == "elevenlabs":
                        eff_speed = round(max(0.7, min(1.2, req_speed)), 2)
                if eff_speed != req_speed or prov == "elevenlabs":
                    resp_headers["X-TTS-Effective-Speed"] = f"{eff_speed:g}"
                self._send_bytes(
                    audio,
                    ctype,
                    status=HTTPStatus.OK,
                    cache_control="no-store",
                    extra_headers=resp_headers,
                )
                return

            self._send_json({"ok": False, "error": "요청한 경로를 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
        except OverflowError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        except PermissionError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.FORBIDDEN)
        except (ValueError, FileNotFoundError, PilotError) as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.CONFLICT)
        except Exception as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
        finally:
            if slow_timeout is not None:
                self._set_request_timeout(_DEFAULT_REQUEST_TIMEOUT)
            self._req_secrets = []

    def _handle_card_upload(self) -> None:
        ctype = self.headers.get("Content-Type", "")
        is_json = "application/json" in ctype.lower()
        body_limit = (MAX_UPLOAD_BYTES * 4 // 3 + 2 * 1024 * 1024) if is_json else (MAX_UPLOAD_BYTES + 1024 * 1024)
        raw_body = self._read_body(body_limit)
        if "multipart/form-data" in ctype.lower():
            orig_name, file_bytes = _parse_multipart_file(ctype, raw_body)
        elif is_json:
            obj = json.loads(raw_body.decode("utf-8"))
            if not isinstance(obj, dict):
                raise ValueError("JSON 객체 형식이 필요합니다.")
            orig_name = str(obj.get("filename") or "card.png")
            b64 = str(obj.get("data_base64") or obj.get("data") or "")
            if not b64:
                raise ValueError("파일 데이터가 비어 있습니다.")
            file_bytes = base64.b64decode(b64)
        else:
            orig_name = urllib.parse.unquote(self.headers.get("X-Filename", "card.png"))
            file_bytes = raw_body

        if not file_bytes:
            raise ValueError("비어 있는 파일입니다.")
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise OverflowError("카드 파일 크기가 30MB 제한을 초과했습니다.")

        safe_name = _sanitize_upload_filename(orig_name)
        dest_dir = self.server.cards_dir.resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = (dest_dir / safe_name).resolve()
        if dest_dir not in dest.parents:
            raise ValueError("잘못된 파일 이름입니다.")
        tmp = _write_temp_file(dest_dir, file_bytes, suffix=f".tmp{dest.suffix.lower()}")
        try:
            card_loader.load_card(tmp, source="upload")
            os.replace(tmp, dest)
            tmp = None
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass

        detail = self.server.engine.load_card(dest, source="upload")
        self._send_json({"ok": True, "card": detail})

    def _handle_avatar_upload(self) -> None:
        raw_body = self._read_body(MAX_AVATAR_BYTES * 4 // 3 + 1024 * 1024)
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise ValueError("요청 본문이 올바른 JSON이 아닙니다.") from exc
        if not isinstance(body, dict):
            raise ValueError("JSON 객체 형식이 필요합니다.")
        speaker = str(body.get("speaker") or "").strip()
        if not (1 <= len(speaker) <= 60):
            raise ValueError("화자 이름은 1~60자여야 합니다.")
        raw_b64 = str(body.get("data_base64") or "").strip()
        if not raw_b64:
            raise ValueError("이미지 데이터가 비어 있습니다.")
        if raw_b64.lower().startswith("data:") and "," in raw_b64:
            raw_b64 = raw_b64.split(",", 1)[1].strip()
        try:
            img_bytes = base64.b64decode(raw_b64)
        except Exception as exc:
            raise ValueError("이미지 base64 형식이 올바르지 않습니다.") from exc
        if not img_bytes:
            raise ValueError("이미지 데이터가 비어 있습니다.")
        if len(img_bytes) > MAX_AVATAR_BYTES:
            raise OverflowError("프로필 사진 크기는 10MB 이하만 가능해요.")

        try:
            with Image.open(io.BytesIO(img_bytes)) as opened:
                im = ImageOps.exif_transpose(opened)
                has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                conv = im.convert("RGBA" if has_alpha else "RGB")
                w, h = conv.size
                if w <= 0 or h <= 0:
                    raise ValueError("이미지 크기가 올바르지 않습니다.")
                side = min(w, h)
                left = (w - side) // 2
                top = (h - side) // 2
                cropped = conv.crop((left, top, left + side, top + side))
                resized = cropped.resize((AVATAR_SIZE_PX, AVATAR_SIZE_PX), Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                resized.save(buf, format="PNG", optimize=True)
                png_bytes = buf.getvalue()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("손상되었거나 지원하지 않는 이미지 파일이에요.") from exc

        fname = f"{hashlib.sha256(png_bytes).hexdigest()[:16]}.png"
        avatars_dir = self.server.config_store.path.parent / "avatars"
        avatars_dir.mkdir(parents=True, exist_ok=True)
        dest = avatars_dir / fname
        if not dest.is_file():
            tmp = _write_temp_file(avatars_dir, png_bytes, suffix=".tmp")
            try:
                os.replace(tmp, dest)
                tmp = None
            finally:
                if tmp is not None:
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
        avatars = self.server.config_store.set_speaker_avatar(speaker, fname)
        self.server.engine.broadcast_state()
        self._send_json(
            {
                "ok": True,
                "speaker": speaker,
                "url": f"/api/avatars/{fname}",
                "speaker_avatars": avatars,
            }
        )

    def _handle_stickers_upload(self) -> None:
        raw_body = self._read_body(MAX_STICKER_TOTAL_BYTES * 4 // 3 + 4 * 1024 * 1024)
        try:
            body = json.loads(raw_body.decode("utf-8"))
        except Exception as exc:
            raise ValueError("요청 본문이 올바른 JSON이 아닙니다.") from exc
        if not isinstance(body, dict):
            raise ValueError("JSON 객체 형식이 필요합니다.")
        items = body.get("items")
        if not isinstance(items, list) or not items:
            raise ValueError("업로드할 스티커 목록(items)이 비어 있습니다.")
        if len(items) > MAX_STICKER_BATCH:
            raise ValueError(f"한 번에 최대 {MAX_STICKER_BATCH}개까지 업로드할 수 있습니다.")

        stickers_dir = self.server.config_store.path.parent / "stickers"
        stickers_dir.mkdir(parents=True, exist_ok=True)
        added: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        total_decoded = 0

        for idx, item in enumerate(items):
            if not isinstance(item, dict):
                errors.append({"index": idx, "name": "", "error": "항목 형식이 올바르지 않습니다."})
                continue
            raw_name = str(item.get("name") or "").strip()
            fallback_fn = str(item.get("filename") or "").strip()
            stem = Path(fallback_fn.replace("\\", "/")).stem.strip() if fallback_fn else ""
            name = (raw_name or stem or "스티커")[:32]
            raw_b64 = str(item.get("data_base64") or "").strip()
            if not raw_b64:
                errors.append({"index": idx, "name": name, "error": "이미지 데이터가 비어 있습니다."})
                continue
            if raw_b64.lower().startswith("data:") and "," in raw_b64:
                raw_b64 = raw_b64.split(",", 1)[1].strip()
            try:
                img_bytes = base64.b64decode(raw_b64)
            except Exception:
                errors.append({"index": idx, "name": name, "error": "base64 형식이 올바르지 않습니다."})
                continue
            if not img_bytes:
                errors.append({"index": idx, "name": name, "error": "이미지 데이터가 비어 있습니다."})
                continue
            if len(img_bytes) > MAX_STICKER_FILE_BYTES:
                errors.append({"index": idx, "name": name, "error": "파일 크기가 8MB를 초과합니다."})
                continue
            if total_decoded + len(img_bytes) > MAX_STICKER_TOTAL_BYTES:
                errors.append({"index": idx, "name": name, "error": "한 번에 올리는 전체 크기(30MB)를 초과했습니다."})
                continue
            total_decoded += len(img_bytes)

            try:
                with Image.open(io.BytesIO(img_bytes)) as opened:
                    fmt = (opened.format or "").upper()
                    is_anim = bool(getattr(opened, "is_animated", False) and getattr(opened, "n_frames", 1) > 1)
                    if is_anim and fmt in ("GIF", "WEBP"):
                        # 첫 프레임 디코드로 손상 여부 검증 후 애니메이션 보존을 위해 원본 바이트 저장
                        opened.load()
                        out_bytes = img_bytes
                        ext = ".gif" if fmt == "GIF" else ".webp"
                        animated_flag = True
                    else:
                        im = ImageOps.exif_transpose(opened)
                        has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                        conv = im.convert("RGBA" if has_alpha else "RGB")
                        conv.thumbnail((STICKER_MAX_PX, STICKER_MAX_PX), Image.Resampling.LANCZOS)
                        buf = io.BytesIO()
                        conv.save(buf, format="PNG", optimize=True)
                        out_bytes = buf.getvalue()
                        ext = ".png"
                        animated_flag = False
            except Exception:
                errors.append({"index": idx, "name": name, "error": "손상되었거나 지원하지 않는 이미지입니다."})
                continue

            fname = f"{hashlib.sha256(out_bytes).hexdigest()[:16]}{ext}"
            dest = stickers_dir / fname
            if not dest.is_file():
                tmp = _write_temp_file(stickers_dir, out_bytes, suffix=".tmp")
                try:
                    os.replace(tmp, dest)
                    tmp = None
                finally:
                    if tmp is not None:
                        try:
                            tmp.unlink(missing_ok=True)
                        except OSError:
                            pass

            try:
                entry = self.server.config_store.add_sticker(
                    {
                        "name": name,
                        "speaker": item.get("speaker", ""),
                        "hint": item.get("hint", ""),
                        "filename": fname,
                        "animated": animated_flag,
                    }
                )
                added.append(entry)
            except ValueError as exc:
                errors.append({"index": idx, "name": name, "error": str(exc)})

        if added:
            self.server.engine.broadcast_state()
        self._send_json(
            {
                "ok": True,
                "added": added,
                "errors": errors,
                "stickers": self.server.config_store.to_public_dict()["stickers"],
            }
        )


def create_server(
    config_store: ConfigStore,
    engine: WatcherEngine,
    preferred_port: int = DEFAULT_PORT,
    web_dir: Path | None = None,
    logs_dir: Path | None = None,
    cards_dir: Path | None = None,
    docker: WindowDocker | None = None,
) -> tuple[GameBuddyHTTPServer, int]:
    """preferred_port부터 최대 +20 범위에서 빈 포트를 찾아 서버를 생성합니다."""
    start_port = max(1024, min(65535, int(preferred_port)))
    end_port = min(start_port + MAX_PORT_SCAN, 65535)
    last_err: OSError | None = None
    dock_inst = docker if docker is not None else _make_default_docker(config_store)
    for port in range(start_port, end_port + 1):
        try:
            srv = GameBuddyHTTPServer(
                ("127.0.0.1", port),
                config_store=config_store,
                engine=engine,
                web_dir=web_dir,
                logs_dir=logs_dir,
                cards_dir=cards_dir,
                docker=dock_inst,
            )
            engine.set_port(port)
            return srv, port
        except OSError as exc:
            last_err = exc
    raise OSError(f"포트 {start_port}~{end_port}을(를) 모두 사용할 수 없습니다.") from last_err
