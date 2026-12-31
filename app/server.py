"""로컬 전용 HTTP/SSE 서버 (127.0.0.1, Origin CSRF 가드 포함)."""

from __future__ import annotations

import base64
from collections.abc import Iterable
import contextlib
import errno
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
import secrets
import select
import socket
import sys
import threading
import time
from typing import Any
import urllib.parse

from PIL import Image, ImageOps

from . import brand
from . import capture as capture_mod
from . import card_loader
from . import config as config_mod
from . import features
from . import llm_client
from . import tts as tts_mod
from . import vault_text
from .tts import TTSError
from .appearance import (
    THEME_CHROME_PALETTE,
    _get_favicon_bytes,
    _list_installed_fonts,
    _normalize_theme_key,
    _parse_favicon_size,
    build_chromium_theme_prefs,  # noqa: F401  (start.py가 이 모듈에서 가져다 씁니다)
    render_favicon_png,
)
from .config import (
    ConfigStore,
    PROJECT_ROOT,
    get_cards_dir,
    get_logs_dir,
    is_local_url,
    parse_vertex_sa_json,
    resolve_cards_dir,
    same_url_origin,
    with_url_scheme,
)
from .diagnostics import run_diagnostics
from .dock import WindowDocker
from .window_size import WindowSize
from .engine import WatcherEngine
from .instance import key_cookie
from .pilot import PilotError
from .storage import atomic_write_bytes, replace_with_retry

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
_UPLOAD_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")  # 화면의 고르기 창이 받는 것과 같은 목록
_STICKER_FILENAME_RE = re.compile(r"^[a-f0-9]{16}\.(?:png|webp|gif|jpg|jpeg)$")
_STICKER_MIME = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
SSE_PING_INTERVAL = 15.0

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


_SAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/design-shared.css": ("design-shared.css", "text/css; charset=utf-8"),
    "/theme.css": ("theme.css", "text/css; charset=utf-8"),
    "/icons.css": ("icons.css", "text/css; charset=utf-8"),
    "/parts.css": ("parts.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/controls.css": ("controls.css", "text/css; charset=utf-8"),
    "/shared-info.js": ("shared-info.js", "application/javascript; charset=utf-8"),
    "/brand.js": ("brand.js", "application/javascript; charset=utf-8"),
    "/icons.js": ("icons.js", "application/javascript; charset=utf-8"),
    "/icon-motion.js": ("icon-motion.js", "application/javascript; charset=utf-8"),
    "/controls.js": ("controls.js", "application/javascript; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/overlay.css": ("overlay.css", "text/css; charset=utf-8"),
    "/overlay.js": ("overlay.js", "application/javascript; charset=utf-8"),
}
# 로컬 열쇠 없이 여는 길: 누구에게나 같은 화면 파일과, 자막 전용 열쇠를 스스로 보는 방송 자막(app/features/overlay.py).
_KEYLESS_PATHS = frozenset({*_STATIC_FILES, "/favicon.svg", "/favicon.png", "/favicon.ico", "/overlay", "/overlay/events"}) - {"/", "/index.html"}
_NO_KEY_PAGE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>투위치</title>
<link rel="stylesheet" href="/design-shared.css"><link rel="stylesheet" href="/theme.css">
<link rel="stylesheet" href="/style.css">
<style>
body{display:grid;place-items:center;min-height:100vh;height:auto;padding:var(--tw-page);overflow:auto;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:34em;border:1px solid var(--line2);border-top:3px solid var(--accent);background:var(--panel);padding:clamp(18px,4vw,36px);border-radius:6px;letter-spacing:.05em}
h1{display:flex;align-items:center;gap:12px;margin-bottom:var(--ds-space-md);font:700 var(--ds-text-heading)/1.5 var(--air-headline);color:var(--title)}
h1::before{content:"";flex:none;width:16px;height:16px;border-left:5px solid var(--accent-icon);border-right:5px solid var(--green)}
p{margin:0;line-height:1.7}
</style>
</head><body><main><h1>이 창으로는 열 수 없어요</h1><p>대화를 지키려고 투위치가 직접 연 창에서만 보여요.<br>투위치를 한 번 더 켜 주세요. 이미 켜져 있으면 창만 새로 열려요.</p></main></body></html>
""".encode()

_FEATURE_FILE_RE = re.compile(r"/(features/[a-z0-9_]+\.(js|css))")  # web/features 바로 아래 파일만 내줘요.
_FEATURE_TYPES = {"js": _STATIC_FILES["/app.js"][1], "css": _STATIC_FILES["/style.css"][1]}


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


def _store_by_hash(dest_dir: Path, data: bytes, ext: str) -> str:
    """내용 해시 이름으로 한 번만 저장하고 파일 이름을 돌려줍니다."""
    fname = f"{hashlib.sha256(data).hexdigest()[:16]}{ext}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / fname
    if not dest.is_file():
        atomic_write_bytes(dest, data)
    return fname


_PICTURE_LOCK = threading.Lock()  # 올리기와 지우기가 엇갈려, 막 쓰기 시작한 파일을 지우지 않게 해요.


def _free_or_same(path: Path, data: bytes) -> bool:
    """이 이름에 저장해도 되는지. 비어 있거나 똑같은 파일이면 돼요. 폴더이거나 못 읽는 파일이면 비켜 가요."""
    if not os.path.lexists(path):
        return True
    try:
        return path.is_file() and not path.is_symlink() and path.read_bytes() == data
    except OSError:
        return False


def _remove_unused_picture(folder: Path, filename: str, used: Iterable[str]) -> None:
    """설정에서 빠진 사진 · 스티커 파일을 지웁니다. 다른 곳에서 같은 그림을 쓰고 있으면 두어요."""
    name = str(filename or "")
    if name in set(used) or not (_AVATAR_FILENAME_RE.fullmatch(name) or _STICKER_FILENAME_RE.fullmatch(name)):
        return
    try:
        if not folder.is_symlink():
            (folder / name).unlink(missing_ok=True)
    except OSError:
        pass  # 파일이 하나 남을 뿐이에요.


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
        for p in chars_dir.iterdir():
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
    items.sort(key=lambda x: x["mtime"], reverse=True)
    return {"available": True, "source": source, "cards": items}


def _resolve_st_filename(st_filename: str, cfg: dict[str, Any]) -> Path:
    """st_filename의 경로 탈출·심볼릭 링크·secrets.json을 차단하고 실제 경로를 반환합니다."""
    name = str(st_filename or "").strip()
    if not name or "/" in name or "\\" in name or "\x00" in name:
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
# 화면을 새로고침하거나 닫으면 흔히 나는, 받을 쪽이 사라진 오류
_CLIENT_GONE = (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)
_SLOW_POST_TIMEOUTS: dict[str, float] = {
    "/api/tts/speak": 120.0,
    "/api/test-connection": 60.0,
    "/api/models": 60.0,
}


_MEDIA_ROUTES = (
    ("/api/avatars/", "avatars", _AVATAR_FILENAME_RE, "프로필 사진"),
    ("/api/stickers/", "stickers", _STICKER_FILENAME_RE, "스티커"),
)
_GET_ROUTES: dict[str, str] = {
    "/api/diagnostics": "_get_diagnostics",
    "/custom-theme.css": "_get_custom_theme_css",
    "/api/state": "_get_state",
    "/api/windows": "_get_windows",
    "/api/config": "_get_config",
    "/api/st-cards": "_get_st_cards",
    "/api/fonts": "_get_fonts",
    "/api/dock/status": "_get_dock_status",
    "/api/card/current": "_get_card_current",
    "/api/chat/messages": "_get_chat_messages",
    "/api/config/export": "_get_config_export",
    "/api/tts/cache": "_get_tts_cache",
    "/api/sessions/export": "_get_sessions_export",
    "/api/sessions": "_get_sessions",
    "/api/preview.jpg": "_get_preview_jpg",
    "/api/pilot/log": "_get_pilot_log",
    "/api/events": "_get_events",
}
_POST_ROUTES: dict[str, str] = {
    "/api/app/quit": "_post_app_quit",
    "/api/config": "_post_config",
    "/api/config/import": "_post_config_import",
    "/api/card/load": "_post_card_load",
    "/api/card/upload": "_post_card_upload",
    "/api/card/select": "_post_card_select",
    "/api/watcher/start": "_post_watcher_start",
    "/api/watcher/stop": "_post_watcher_stop",
    "/api/watcher/pause": "_post_watcher_pause",
    "/api/watcher/reset-count": "_post_watcher_reset_count",
    "/api/watcher/capture-now": "_post_watcher_capture_now",
    "/api/chat/send": "_post_chat_send",
    "/api/chat/clear": "_post_chat_clear",
    "/api/chat/undo-clear": "_post_chat_undo_clear",
    "/api/chat/save": "_post_chat_save",
    "/api/chat/delete": "_post_chat_delete",
    "/api/chat/edit": "_post_chat_edit",
    "/api/chat/regenerate": "_post_chat_regenerate",
    "/api/chat/cancel": "_post_chat_cancel",
    "/api/speed/now": "_post_speed_now",
    "/api/test-connection": "_post_test_connection",
    "/api/models": "_post_models",
    "/api/profiles/save": "_post_profiles_save",
    "/api/profiles/activate": "_post_profiles_activate",
    "/api/profiles/delete": "_post_profiles_delete",
    "/api/dock/enable": "_post_dock_enable",
    "/api/dock/update": "_post_dock_update",
    "/api/dock/disable": "_post_dock_disable",
    "/api/window/theme": "_post_window_theme",
    "/api/window/size": "_post_window_size",
    "/api/pilot/step": "_post_pilot_step",
    "/api/pilot/start": "_post_pilot_start",
    "/api/pilot/stop": "_post_pilot_stop",
    "/api/pilot/confirm": "_post_pilot_confirm",
    "/api/pilot/advance": "_post_pilot_advance",
    "/api/pilot/reset": "_post_pilot_reset",
    "/api/pilot/client-state": "_post_pilot_client_state",
    "/api/avatars/upload": "_post_avatars_upload",
    "/api/avatars/delete": "_post_avatars_delete",
    "/api/colors/set": "_post_colors_set",
    "/api/colors/delete": "_post_colors_delete",
    "/api/stickers/upload": "_post_stickers_upload",
    "/api/stickers/update": "_post_stickers_update",
    "/api/stickers/delete": "_post_stickers_delete",
    "/api/sessions/create": "_post_sessions_create",
    "/api/sessions/switch": "_post_sessions_switch",
    "/api/sessions/rename": "_post_sessions_rename",
    "/api/sessions/delete": "_post_sessions_delete",
    "/api/sessions/duplicate": "_post_sessions_duplicate",
    "/api/sessions/author-note": "_post_sessions_author_note",
    "/api/memory/update": "_post_memory_update",
    "/api/memory/summarize": "_post_memory_summarize",
    "/api/tts/cache/clear": "_post_tts_cache_clear",
    "/api/tts/models": "_post_tts_models",
    "/api/tts/voices": "_post_tts_voices",
    "/api/tts/voice-map/set": "_post_tts_voice_map_set",
    "/api/tts/voice-map/delete": "_post_tts_voice_map_delete",
    "/api/tts/speak": "_post_tts_speak",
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


class PayloadTooLarge(OverflowError):
    """요청·파일 크기 제한 초과 (HTTP 413)."""


def _hwnd_field(raw: Any) -> int:
    if isinstance(raw, bool):
        raise ValueError("창 번호(hwnd)가 올바르지 않아요. 창 목록을 새로고침해 다시 골라 주세요.")
    try:
        val = int(raw)
    except (TypeError, ValueError, OverflowError):
        val = -1
    if not 0 <= val <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError("창 번호(hwnd)가 올바르지 않아요. 창 목록을 새로고침해 다시 골라 주세요.")
    return val


def _opt_hwnd_field(raw: Any) -> int | None:
    return None if raw is None or raw == "" else _hwnd_field(raw)


def _bool_field(raw: Any, default: bool) -> bool:
    """"false"·"0" 같은 글자도 뜻대로 읽습니다 (bool("false")는 True라서)."""
    if raw is None:
        return default
    if isinstance(raw, str):
        low = raw.strip().lower()
        if low in ("false", "0", "no", "off", ""):
            return False
        return True
    return bool(raw)


def _dpr_field(raw: Any) -> float:
    if raw is None or raw == "":
        return 1.0
    try:
        val = float(raw)
    except (TypeError, ValueError, OverflowError):
        val = math.nan
    if not math.isfinite(val) or val <= 0:
        raise ValueError("화면 배율(dpr)은 0보다 큰 숫자여야 해요.")
    return val


def _http_url_field(raw: Any, label: str = "base_url") -> str:
    val = with_url_scheme(str(raw or "").strip())
    if val and not val.lower().startswith(("http://", "https://")):
        raise ValueError(f"{label}은 http:// 또는 https:// 주소여야 합니다.")
    return val


def _decode_image_base64(raw: Any) -> bytes:
    text = str(raw or "").strip()
    if text.lower().startswith("data:") and "," in text:
        text = text.split(",", 1)[1].strip()
    if not text:
        raise ValueError("이미지 데이터가 비어 있습니다.")
    try:
        data = base64.b64decode(text)
    except Exception as exc:
        raise ValueError("이미지 base64 형식이 올바르지 않습니다.") from exc
    if not data:
        raise ValueError("이미지 데이터가 비어 있습니다.")
    return data


class GameBuddyHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"
    request_queue_size = 64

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
        access_key: str = "",
    ) -> None:
        self.access_key = access_key  # 로컬 열쇠. 빈 글자면 묻지 않아요(시험). start.py 는 늘 새로 만들어 넣어요.
        self.config_store = config_store
        self.window_size: WindowSize | None = None
        self.engine = engine
        self.docker = docker if docker is not None else _make_default_docker(config_store)
        self.web_dir = web_dir if web_dir is not None else (PROJECT_ROOT / "web")
        self.logs_dir = logs_dir if logs_dir is not None else get_logs_dir()
        self.cards_dir = cards_dir if cards_dir is not None else get_cards_dir()
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        super().__init__(server_address, GameBuddyHandler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        if isinstance(sys.exc_info()[1], (*_CLIENT_GONE, TimeoutError)):
            return
        super().handle_error(request, client_address)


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
        # 같은 PC 의 다른 포트 페이지(same-site)가 게임 화면이나 대화를 열어 가지 못하게 해요. 주소를 눌러 여는 것은 돼요.
        if sfs == "cross-site" or (sfs == "same-site" and self.path.startswith("/api/")):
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

    def _has_key(self) -> bool:
        if not self.server.access_key:
            return True
        want = key_cookie(self.server.server_address[1], self.server.access_key).encode()
        cookies = str(self.headers.get("Cookie") or "").split(";")
        return any(secrets.compare_digest(c.strip().encode(), want) for c in cookies)

    def _refuse_no_key(self) -> None:
        self._send_json({"ok": False, "error": "투위치가 직접 연 창에서만 쓸 수 있어요. 투위치를 한 번 더 켜면 창이 새로 열려요."}, status=HTTPStatus.FORBIDDEN)

    def _let_in(self, path: str, query: str) -> bool:
        """로컬 열쇠를 봐요. 주소에 실려 온 열쇠는 쿠키로 바꾸고 주소에서 지워요. False 면 답을 이미 보냈어요."""
        if path in _KEYLESS_PATHS or _FEATURE_FILE_RE.fullmatch(path):
            return True
        front = path in ("/", "/index.html")
        given = (urllib.parse.parse_qs(query).get("k") or [""])[0] if front else ""
        if self.server.access_key and secrets.compare_digest(given.encode(), self.server.access_key.encode()):
            cookie = key_cookie(self.server.server_address[1], self.server.access_key)
            self._send_bytes(
                b"",
                "text/html; charset=utf-8",
                status=HTTPStatus.SEE_OTHER,
                extra_headers={"Location": "/", "Set-Cookie": f"{cookie}; Path=/; HttpOnly; SameSite=Strict"},
            )
            return False
        if self._has_key():
            return True
        if front:
            self._send_bytes(_NO_KEY_PAGE, "text/html; charset=utf-8", status=HTTPStatus.FORBIDDEN)
        else:
            self._refuse_no_key()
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

    def end_headers(self) -> None:
        # 다른 사이트가 투위치 화면을 액자(iframe)로 겹쳐 놓고 대신 누르게 하지 못하게 해요.
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        super().end_headers()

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
            and not getattr(self, "_body_consumed", False)  # 안 읽은 본문이 같은 연결의 다음 요청으로 읽히지 않게 닫아요.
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
        # 화면이 아는 판을 알려 줬으면 답에 딸린 상태도 그 뒤에 바뀐 덩이만 보내요.
        if isinstance(obj, dict) and isinstance(obj.get("state"), dict):
            boot, _, known = str(self.headers.get("X-State-Rev") or "").partition(".")
            if known.isascii() and known.isdecimal():
                obj = {**obj, "state": self.server.engine.state_since(obj["state"], boot, int(known))}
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
            raise PayloadTooLarge(f"요청 크기가 제한({lim_lbl})을 초과했습니다.")
        if length == 0:
            self._body_consumed = True
            return b""
        data = self.rfile.read(length)
        self._body_consumed = True
        if len(data) < length:
            self.close_connection = True
            raise ValueError("요청이 중간에 끊겨 다 받지 못했어요. 다시 시도해 주세요.")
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

    def _resolve_tts_key(self, body: dict[str, Any], provider: str, *, allow_saved_key: bool = True, base_url: str = "") -> str:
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
                return self.server.config_store.get_tts_api_key("openai_tts", reuse=reuse_override, base_url=base_url)
        if not raw_key and provider in ("elevenlabs", "openai_tts"):
            raw_key = self.server.config_store.get_tts_api_key(provider, base_url=base_url)
        return raw_key

    def _tts_request(self, body: dict[str, Any]) -> tuple[dict[str, Any], str, str, str]:
        """TTS 요청 공통 준비: (설정, 공급자, 요청 주소, 쓸 키). 저장된 주소와 다른 곳에는 저장된 키를 보내지 않습니다."""
        base_url = _http_url_field(body.get("base_url"))
        store = self.server.config_store

        def look() -> tuple[dict[str, Any], str, bool]:
            cfg = store.get_config()
            if body.get("auto_read") is True and not (cfg.get("tts_enabled") and cfg.get("tts_auto_play")):
                raise ValueError("자동 낭독을 꺼서 음성을 만들지 않았어요.")
            prov = str(body.get("provider") or cfg.get("tts_provider") or "browser").strip().lower()
            if not base_url or prov not in ("openai_tts", "elevenlabs"):
                return cfg, prov, True
            saved_base = (
                str(cfg.get("openai_tts_base_url") or _DEFAULT_OPENAI_BASE).strip()
                if prov == "openai_tts"
                else _DEFAULT_ELEVENLABS_BASE
            )
            return cfg, prov, same_url_origin(base_url, saved_base)

        cfg, prov, allow_saved = look()
        reuse = body.get("reuse_key") if isinstance(body.get("reuse_key"), bool) else None
        if allow_saved and not self._resolve_tts_key(body, prov, allow_saved_key=False):
            # 아직 설정에 저장하지 않은 연결을 확인해도 마지막으로 쓴 계정은 바꾸지 않아요.
            stopped = store.wait_for_tts_key(prov, reuse=reuse, base_url=base_url,
                                             remember=not base_url and prov == cfg.get("tts_provider"))
            if stopped:
                raise ValueError(f"{stopped} {vault_text.WHERE_VOICE}")
        with store._lock:  # 기다리는 사이에 음성 연결을 바꿨을 수 있어, 주소와 그 주소의 키를 한 짝으로 다시 읽어요.
            cfg, prov, allow_saved = look()
            raw_key = self._resolve_tts_key(body, prov, allow_saved_key=allow_saved, base_url=base_url)
        keyless = prov == "openai_tts" and is_local_url(base_url)  # 로컬 서버는 키 없이도 써요.
        if not allow_saved and not raw_key and not keyless and prov in ("openai_tts", "elevenlabs"):
            raise ValueError("저장된 주소와 다른 TTS base_url을 사용할 때는 API 키를 직접 입력해 주세요.")
        return cfg, prov, base_url, raw_key

    def _send_tts_error(self, exc: TTSError, raw_key: str) -> None:
        status = max(400, min(599, exc.status_code))
        error = self._safe_error(exc, self._req_secrets + [raw_key])
        store = self.server.config_store
        if raw_key and raw_key not in self._req_secrets:
            slot = "elevenlabs" if raw_key == store.get_tts_api_key("elevenlabs") else "openai_tts"
            _, note = store.vault_refused(slot, raw_key, exc.status_code, str(exc))
            if note:
                error = f"{error} {note}"
                self.server.engine.broadcast_state()
        self._send_json({"ok": False, "error": error}, status=status)

    def _note_tts_ok(self, raw_key: str) -> None:
        """음성 서버가 이 키로 잘 답했을 때. 키 보관함의 거절 표시가 남아 있으면 풀고 화면에도 알려요."""
        if raw_key and raw_key not in self._req_secrets and self.server.config_store.vault_accepted(raw_key):
            self.server.engine.broadcast_state()

    # --- GET ---
    def do_GET(self) -> None:
        if not self._check_host():
            return
        parsed_url = urllib.parse.urlsplit(self.path)
        path = parsed_url.path
        try:
            if not self._let_in(path, parsed_url.query):
                return
            feature_file = _FEATURE_FILE_RE.fullmatch(path)
            if path in _STATIC_FILES or feature_file:
                fname, ctype = _STATIC_FILES[path] if feature_file is None else (feature_file[1], _FEATURE_TYPES[feature_file[2]])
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
                # 윈도우와 브라우저가 주소만으로 찾는 아이콘은 옛 설정에 관계없이 바로가기와 같아요.
                raw_theme = q_theme if has_q_theme else "default"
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

            for prefix, folder, name_re, label in _MEDIA_ROUTES:
                if path.startswith(prefix):
                    self._send_media(folder, path[len(prefix) :], name_re, label)
                    return
            handler_name = _GET_ROUTES.get(path)
            if handler_name is not None:
                getattr(self, handler_name)(parsed_url.query)
                return
            if path in features.GET_ROUTES:
                features.GET_ROUTES[path](self, parsed_url.query)
                return

            self._send_json({"ok": False, "error": "요청한 경로를 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
        except _CLIENT_GONE:
            self.close_connection = True
        except Exception as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def _get_custom_theme_css(self, query: str) -> None:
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

    def _get_state(self, query: str) -> None:
        st = self.server.engine.get_state()
        st["config"] = self.server.config_store.to_public_dict()
        self._send_json(st)

    def _get_windows(self, query: str) -> None:
        self._send_json({"windows": capture_mod.list_windows()})

    def _get_config(self, query: str) -> None:
        self._send_json(self.server.config_store.to_public_dict())

    def _get_st_cards(self, query: str) -> None:
        self._send_json(_list_st_cards(self.server.config_store.get_config()))

    def _get_fonts(self, query: str) -> None:
        self._send_json({"ok": True, "fonts": _list_installed_fonts()})

    def _get_dock_status(self, query: str) -> None:
        self._send_json(self.server.docker.status())

    def _get_card_current(self, query: str) -> None:
        self._send_json({"card": self.server.engine.get_current_card()})

    def _get_chat_messages(self, query: str) -> None:
        # 번호를 주소에 싣지 않아요. 보통 목록 조회는 예전과 같은 모양으로 돌려줘요.
        pending = self.headers.get("X-Pending-Sends", "")
        if re.fullmatch(r"[a-z0-9-]{1,64}(?:,[a-z0-9-]{1,64}){0,31}", pending):
            self._send_json(self.server.engine.chat_snapshot(tuple(pending.split(","))))
        else:
            self._send_json(self.server.engine.chat_snapshot())

    def _get_config_export(self, query: str) -> None:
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
                "Content-Disposition": f'attachment; filename="{brand.SLUG}-config.json"; filename*=UTF-8\'\'{brand.SLUG}-config.json'
            },
        )

    def _get_tts_cache(self, query: str) -> None:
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

    def _get_sessions_export(self, query: str) -> None:
        qs = urllib.parse.parse_qs(query)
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
        ascii_fallback = f"{brand.SLUG}-chat.{ext}"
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

    def _get_sessions(self, query: str) -> None:
        st = self.server.engine.get_state()
        self._send_json(
            {
                "ok": True,
                "active_session_id": st.get("active_session_id", ""),
                "sessions": st.get("sessions", []),
            }
        )

    def _get_preview_jpg(self, query: str) -> None:
        jpeg = self.server.engine.get_preview_jpeg()
        if not jpeg:
            self.send_response(int(HTTPStatus.NO_CONTENT))
            self.send_header("Content-Length", "0")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        self._send_bytes(jpeg, "image/jpeg", status=HTTPStatus.OK, cache_control="no-store")

    def _get_pilot_log(self, query: str) -> None:
        qs = urllib.parse.parse_qs(query)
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
                    lines = [ln for ln in log_path.read_text(encoding="utf-8", errors="replace").split("\n") if ln.strip()]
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

    def _get_events(self, query: str) -> None:
        origin = self.headers.get("Origin")
        if origin is not None and (not origin.strip() or origin.strip().rstrip("/").lower() not in self._allowed_origins()):
            self._send_json({"ok": False, "error": "허용되지 않은 Origin 요청입니다."}, status=HTTPStatus.FORBIDDEN)
            return
        self._handle_sse()

    def _send_media(self, folder: str, fname: str, name_re: re.Pattern[str], label: str) -> None:
        if not name_re.fullmatch(fname):
            self._send_json({"ok": False, "error": f"올바르지 않은 {label} 파일 이름입니다."}, status=HTTPStatus.BAD_REQUEST)
            return
        root = (self.server.config_store.path.parent / folder).resolve()
        target = (root / fname).resolve()
        if root not in target.parents or not target.is_file():
            self._send_json({"ok": False, "error": f"{label} 파일을 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_bytes(
            target.read_bytes(),
            _STICKER_MIME.get(target.suffix.lower(), "application/octet-stream"),
            cache_control="public, max-age=31536000, immutable",
        )

    def _get_diagnostics(self, query: str) -> None:
        self._send_json(run_diagnostics(self.server.config_store, self.server.engine, capture_mod))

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

        q = self.server.engine.subscribe(with_room=True)
        next_ping = time.monotonic() + SSE_PING_INTERVAL
        try:
            # 붙을 때 한 번만 통째로 주고, 뒤로는 이 화면에 마지막으로 보낸 판 뒤에 바뀐 덩이만 보내요.
            first = self.server.engine.get_state()
            boot, sent_rev = first["state_boot"], first["state_rev"]
            self.wfile.write(f"event: state\ndata: {json.dumps(first, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.flush()
            while not self.server.engine._shutdown_event.is_set():  # noqa: SLF001
                try:
                    ev, data = q.get(timeout=min(1.0, max(0.01, next_ping - time.monotonic())))
                    if ev is None:
                        break
                    if ev == "state":
                        rev = int(data.get("state_rev") or 0)
                        data = self.server.engine.state_since(data, boot, sent_rev)
                        sent_rev = max(rev, sent_rev)
                    body = json.dumps(data, ensure_ascii=False)
                    self.wfile.write(f"event: {ev}\ndata: {body}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    # 창이 닫힌 것을 다음 알림 때까지 기다리지 않고 알아채요.
                    if select.select([self.connection], [], [], 0)[0] and not self.connection.recv(1024):
                        break
                    if time.monotonic() < next_ping:
                        continue
                    next_ping = time.monotonic() + SSE_PING_INTERVAL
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
        if not self._has_key():
            self._refuse_no_key()
            return
        self._req_secrets = []
        slow_timeout = _SLOW_POST_TIMEOUTS.get(path)
        if slow_timeout is not None:
            self._set_request_timeout(slow_timeout)
        try:
            handler_name = _POST_ROUTES.get(path)
            if handler_name is not None:
                getattr(self, handler_name)()
                return
            if path in features.POST_ROUTES:
                features.POST_ROUTES[path](self)
                return

            self._send_json({"ok": False, "error": "요청한 경로를 찾을 수 없습니다."}, status=HTTPStatus.NOT_FOUND)
        except _CLIENT_GONE:
            self.close_connection = True
        except PayloadTooLarge as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        except PermissionError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.FORBIDDEN)
        except (ValueError, OverflowError, FileNotFoundError, PilotError) as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.BAD_REQUEST)
        except RuntimeError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.CONFLICT)
        except Exception as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)
        finally:
            if slow_timeout is not None:
                self._set_request_timeout(_DEFAULT_REQUEST_TIMEOUT)
            self._req_secrets = []

    def _post_app_quit(self) -> None:
        """감시를 멈추고 답을 보낸 뒤 서버를 닫습니다. 나머지 정리는 start.py 가 이어서 해요."""
        self._read_body(MAX_JSON_BYTES)
        self.server.engine.stop()
        self.close_connection = True
        self._send_json({"ok": True})
        threading.Thread(target=self.server.shutdown, name="app-quit", daemon=True).start()

    def _post_config(self) -> None:
        body = self._read_json()
        pub = self.server.config_store.update(body)
        if "vertex_sa_json" in body or body.get("clear_vertex_sa"):
            llm_client.clear_token_cache()
        self.server.engine.on_config_updated()
        self._send_json({"ok": True, **pub, "adjusted": config_mod.describe_adjustments(body, pub)})

    def _post_config_import(self) -> None:
        raw = self._read_body(MAX_CONFIG_IMPORT_BYTES)
        if not raw.strip():
            raise ValueError("가져올 설정 JSON 본문이 비어 있습니다.")
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError("설정 파일이 올바른 JSON이 아닙니다.") from exc
        if not isinstance(obj, dict):
            raise ValueError("JSON 객체 형식이 필요합니다.")
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        preview = query.get("preview") == ["1"]
        with_addresses = query.get("addresses") == ["1"]  # 묻지 않았으면 주소는 바꾸지 않아요.
        res = self.server.config_store.import_config(obj, with_addresses=with_addresses, preview=preview)
        if not res["known"]:
            raise ValueError("이 파일에는 투위치 설정이 없어요. 「설정 내보내기」로 만든 파일인지 확인해 주세요.")
        if res["backup"]:
            self.server.engine.on_config_updated()
        self._send_json(
            {
                "ok": True,
                "preview": preview,
                "applied_keys": res["changed"],
                "addresses": res["addresses"],
                "addresses_applied": with_addresses and not preview,
                "backup": res["backup"],
                "adjusted": res["adjusted"],
                "held_keys": self.server.config_store.to_public_dict()["held_keys"],
            }
        )

    def _post_card_load(self) -> None:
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

    def _post_card_upload(self) -> None:
        self._handle_card_upload()

    def _post_card_select(self) -> None:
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

    def _post_watcher_start(self) -> None:
        body = self._read_json()
        hwnd = body.get("hwnd")
        if hwnd is None:
            raise ValueError("hwnd 값이 필요합니다.")
        state = self.server.engine.start(_hwnd_field(hwnd), title=body.get("title"))
        self._send_json({"ok": True, "state": state})

    def _post_watcher_stop(self) -> None:
        self._read_body(MAX_JSON_BYTES)
        state = self.server.engine.stop()
        self._send_json({"ok": True, "state": state})

    def _post_watcher_pause(self) -> None:
        body = self._read_json()
        val = body.get("paused") if "paused" in body else None
        state = self.server.engine.set_paused(None if val is None else _bool_field(val, True))
        self._send_json({"ok": True, "state": state})

    def _post_watcher_reset_count(self) -> None:
        self._read_body(MAX_JSON_BYTES)
        state = self.server.engine.reset_count()
        self._send_json({"ok": True, "state": state})

    def _post_watcher_capture_now(self) -> None:
        self._read_body(MAX_JSON_BYTES)
        res = self.server.engine.capture_now()
        self._send_json(res)

    def _post_chat_send(self) -> None:
        body = self._read_json()
        text = str(body.get("text") or "")
        attach = _bool_field(body.get("attach_screen"), True)
        way = str(body.get("way") or "")
        send_id = body.get("send_id", "")
        if not isinstance(send_id, str) or not re.fullmatch(r"[a-z0-9-]{0,64}", send_id):
            raise ValueError("전송 번호가 올바르지 않아요.")
        res = self.server.engine.send_user_message(
            text, attach_screen=attach, way=way, expected_sid=body.get("session_id"), send_id=send_id,
            expected_hwnd=_opt_hwnd_field(body.get("expected_hwnd")),
        )
        self._send_json(res)

    def _post_chat_clear(self) -> None:
        self.server.engine.clear_messages(expected_sid=self._read_json().get("session_id"))
        self._send_json({"ok": True, "can_undo_clear": self.server.engine.get_state()["can_undo_clear"]})

    def _post_chat_undo_clear(self) -> None:
        restored = self.server.engine.undo_clear(expected_sid=self._read_json().get("session_id"))
        self._send_json({"ok": True, "restored": restored})

    def _post_chat_save(self) -> None:
        res = self.server.engine.save_log(self.server.logs_dir, expected_sid=self._read_json().get("session_id"))
        self._send_json(res)

    def _post_chat_delete(self) -> None:
        body = self._read_json()
        msg_id = body.get("id")
        if msg_id is None or (isinstance(msg_id, str) and not msg_id.strip()):
            raise ValueError("삭제할 메시지 id가 필요합니다.")
        if not self.server.engine.delete_message(msg_id, expected_sid=body.get("session_id")):
            self._send_json({"ok": False, "error": "해당 메시지를 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json({"ok": True, "id": msg_id})

    def _post_chat_edit(self) -> None:
        body = self._read_json()
        msg_id = body.get("id")
        if msg_id is None or (isinstance(msg_id, str) and not msg_id.strip()):
            raise ValueError("수정할 메시지 id가 필요합니다.")
        raw_text = body.get("text")
        if not isinstance(raw_text, str):
            raise ValueError("수정할 메시지 text가 필요합니다.")
        raw_tts = body.get("tts") if "tts" in body else None
        res = self.server.engine.edit_message(
            msg_id, raw_text, tts=raw_tts, expected_sid=body.get("session_id"), expected_text=body.get("expected_text"),
        )
        if res is None:
            self._send_json({"ok": False, "error": "해당 메시지를 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json(res)

    def _post_chat_regenerate(self) -> None:
        body = self._read_json()
        res = self.server.engine.regenerate_last_turn(
            way=str(body.get("way") or ""), expected_sid=body.get("session_id"), expected_id=body.get("id"),
        )
        if not res.get("ok"):
            st = int(res.get("status") or HTTPStatus.BAD_REQUEST)
            self._send_json({"ok": False, "error": str(res.get("error") or "재생성에 실패했어요.")}, status=st)
            return
        self._send_json({"ok": True, "removed_ids": list(res.get("removed_ids") or [])})

    def _post_chat_cancel(self) -> None:
        res = self.server.engine.cancel_current_generation(expected_sid=self._read_json().get("session_id"))
        self._send_json(res)

    def _post_speed_now(self) -> None:
        body = self._read_json()
        res = self.server.engine.answer_now(
            str(body.get("job") or "chat"), force=_bool_field(body.get("force"), False),
            expected_sid=body.get("session_id"), wait_id=body.get("wait_id"),
        )
        self._send_json({"ok": True, **res})

    def _post_test_connection(self) -> None:
        body = self._read_json()
        saved_cfg = self.server.config_store.get_config()
        cfg = dict(saved_cfg)
        prov = str(body.get("provider") or cfg["provider"]).strip()
        if prov in ("openai_compat", "gemini_native", "vertex_sa"):
            cfg["provider"] = prov
        conn_fields = (
            "openai_base_url",
            "openai_model",
            "gemini_base_url",
            "gemini_model",
            "vertex_project_id",
            "vertex_region",
            "vertex_model",
            "vertex_base_url",
        )
        for k in conn_fields:
            if isinstance(body.get(k), str):
                val = body[k].strip()
                if k.endswith("_url"):
                    val = with_url_scheme(val)
                if k.endswith("_url") and val and not (val.startswith("http://") or val.startswith("https://")):
                    raise ValueError(f"{k}는 http:// 또는 https:// 주소여야 합니다.")
                if val or k in ("vertex_base_url", "vertex_project_id"):
                    cfg[k] = val
        if isinstance(body.get("base_url"), str) and body["base_url"].strip():
            bu = with_url_scheme(body["base_url"].strip())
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
            req_origin = config_mod.key_origin(cfg, "vertex")  # {region} 을 채운 뒤의 서버. 공식 주소는 지역이 달라도 같은 곳이에요.
            same_v_origin = bool(req_origin) and req_origin == config_mod.key_origin(saved_cfg, "vertex")
            raw_sa = body.get("vertex_sa_json")
            has_explicit_sa = raw_sa is not None and not (isinstance(raw_sa, str) and not raw_sa.strip())
            if has_explicit_sa:
                sa_obj = parse_vertex_sa_json(raw_sa)
            elif not same_v_origin:
                raise ValueError("저장된 주소와 다른 base_url을 테스트할 때는 서비스 계정 JSON을 직접 입력해 주세요.")
            else:
                self._require_picked_key(cfg["provider"], cfg)
                sa_obj = self.server.config_store.get_vertex_sa(cfg)
            vpk = str(body.get("vertex_proxy_key") or "").strip()
            if not vpk and same_v_origin:
                vpk = self.server.config_store.get_vertex_proxy_key(cfg)
            res = llm_client.test_connection(cfg, "", vertex_sa=sa_obj, vertex_proxy_key=vpk)
            self._note_vault_refusal(res, "vertex", (sa_obj or {}).get("private_key", ""), cfg)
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
            same_origin = same_url_origin(req_base, saved_base)
            if not raw_key:
                if same_origin:
                    self._require_picked_key(cfg["provider"], cfg)
                    raw_key = self.server.config_store.get_api_key(cfg["provider"], cfg)
                elif not (cfg["provider"] == "openai_compat" and is_local_url(req_base)):  # 로컬 서버는 키 없이 시험해요.
                    raise ValueError("저장된 주소와 다른 base_url을 테스트할 때는 API 키를 직접 입력해 주세요.")
            res = llm_client.test_connection(cfg, raw_key)
            self._note_vault_refusal(res, "gemini" if cfg["provider"] == "gemini_native" else "openai", raw_key, cfg)
        # 저장하지 않은 값으로 시험했는지 알려 줘요. 시험은 설정을 바꾸지 않아요.
        saved = not any(body.get(f) for f in _REQ_SECRET_FIELDS) and all(
            str(cfg.get(k) or "").rstrip("/") == str(saved_cfg.get(k) or "").rstrip("/") for k in ("provider", *conn_fields)
        )
        self._send_json({**res, "saved": saved})

    def _note_vault_refusal(self, res: dict[str, Any], slot: str, secret: str, cfg: dict[str, Any]) -> None:
        """시험한 키가 키 보관함의 것인데 거절됐으면 어느 키인지 알려요. 다시 통하면 거절 표시를 풀어요."""
        if res.get("ok") and self.server.config_store.vault_accepted(secret):
            self.server.engine.broadcast_state()
        _, note = self.server.config_store.vault_refused(slot, secret, res.pop("status", None), str(res.get("error") or ""), cfg)
        if note:
            res["error"] = f"{res.get('error') or ''} {note}".strip()
            self.server.engine.broadcast_state()

    def _require_picked_key(self, provider: str, cfg: dict[str, Any]) -> None:
        """쓰던 키나 고른 키를 못 쓰면 다른 키로 묻지 않고 여기서 멈춰요."""
        store = self.server.config_store
        stopped = store.wait_for_key(provider, cfg)
        if stopped:
            raise ValueError(f"{stopped} {vault_text.WHERE_CHAT}")

    def _post_models(self) -> None:
        body = self._read_json()
        cfg = self.server.config_store.get_config()
        prov = str(body.get("provider") or cfg["provider"]).strip()
        if prov not in ("openai_compat", "gemini_native", "vertex_sa"):
            raise ValueError("지원하지 않는 공급자입니다.")
        base_url = _http_url_field(body.get("base_url"))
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
            allow_saved = same_url_origin(base_url, saved_base)
        if not raw_key and prov in ("openai_compat", "gemini_native"):
            if allow_saved:
                url_field = "gemini_base_url" if prov == "gemini_native" else "openai_base_url"
                at = {**cfg, url_field: base_url or cfg[url_field]}
                self._require_picked_key(prov, at)
                raw_key = self.server.config_store.get_api_key(prov, at)
            elif not (prov == "openai_compat" and is_local_url(base_url)):  # 로컬 서버는 키 없이 조회해요.
                raise ValueError("저장된 주소와 다른 base_url에서 모델을 조회할 때는 API 키를 직접 입력해 주세요.")
        vpk = str(body.get("vertex_proxy_key") or "").strip() or (raw_key if prov == "vertex_sa" else "")
        if not vpk and prov == "vertex_sa":
            if not allow_saved:
                raise ValueError("저장된 주소와 다른 Vertex base_url에서 모델을 조회할 때는 API 키를 직접 입력해 주세요.")
            at = {**cfg, "vertex_base_url": base_url or cfg["vertex_base_url"]}
            self._require_picked_key(prov, at)
            vpk = self.server.config_store.get_vertex_proxy_key(at)
        res = llm_client.list_models(
            cfg,
            api_key=raw_key,
            base_url=base_url,
            provider=prov,
            vertex_proxy_key=vpk,
        )
        self._send_json({**res, "key_sent": bool(raw_key or vpk)})

    def _post_profiles_save(self) -> None:
        body = self._read_json()
        prof = self.server.config_store.save_profile(body)
        if prof.get("provider") == "vertex_sa" and body.get("activate", True):
            llm_client.clear_token_cache()
        self.server.engine.on_config_updated()
        self._send_json({"ok": True, "profile": prof, "config": self.server.config_store.to_public_dict()})

    def _post_profiles_activate(self) -> None:
        body = self._read_json()
        pid = str(body.get("id") or body.get("profile_id") or "").strip()
        prof = self.server.config_store.activate_profile(pid)
        if prof.get("provider") == "vertex_sa":
            llm_client.clear_token_cache()
        self.server.engine.on_config_updated()
        self._send_json({"ok": True, "config": self.server.config_store.to_public_dict()})

    def _post_profiles_delete(self) -> None:
        body = self._read_json()
        pid = str(body.get("id") or body.get("profile_id") or "").strip()
        self.server.config_store.delete_profile(pid)
        self.server.engine.on_config_updated()
        self._send_json({"ok": True, "config": self.server.config_store.to_public_dict()})

    def _post_dock_enable(self) -> None:
        body = self._read_json()
        game_hwnd = body.get("game_hwnd")
        if game_hwnd is None:
            game_hwnd = body.get("hwnd")
        if game_hwnd is None:
            game_hwnd = self.server.engine.get_state().get("target_hwnd")
        rect_css = body.get("rect_css") if "rect_css" in body else body.get("rect")
        dpr = _dpr_field(body.get("dpr"))
        default_aspect = str(self.server.config_store.get_config().get("dock_aspect") or "native")
        aspect = str(body.get("aspect") or default_aspect)
        maximize_app = _bool_field(body.get("maximize_app"), True)
        app_title = str(body.get("app_title") or brand.SHORT)
        client_id = str(body.get("client_id") or "")
        res = self.server.docker.enable(
            game_hwnd=_hwnd_field(game_hwnd or 0),
            rect_css=rect_css,
            dpr=dpr,
            aspect=aspect,
            maximize_app=maximize_app,
            app_title=app_title,
            client_id=client_id,
            manage_app=self.server.window_size is None,
        )
        self._send_json(res)

    def _post_dock_update(self) -> None:
        body = self._read_json()
        rect_css = body.get("rect_css") if "rect_css" in body else body.get("rect")
        dpr = _dpr_field(body.get("dpr"))
        default_aspect = str(self.server.config_store.get_config().get("dock_aspect") or "native")
        aspect = str(body.get("aspect") or default_aspect)
        res = self.server.docker.update(rect_css=rect_css, dpr=dpr, aspect=aspect, client_id=str(body.get("client_id") or ""))
        self._send_json(res)

    def _post_dock_disable(self) -> None:
        body = self._read_json()
        restore_game = _bool_field(body.get("restore_game"), True)
        restore_app = _bool_field(body.get("restore_app"), True)
        client_id = str(body.get("client_id") or "")
        res = self.server.docker.disable(
            restore_game=restore_game,
            restore_app=restore_app,
            client_id=client_id,
        )
        self._send_json(res)

    def _post_window_size(self) -> None:
        body = self._read_json()
        control = self.server.window_size
        if control is None or (not body and not control.in_front()):
            self._send_json({"available": False})
            return
        try:
            self._send_json(control.handle(body))
        except OSError as exc:
            raise RuntimeError("전용 창을 확인할 수 없어요. 창을 열고 다시 시도해 주세요.") from exc

    def _post_window_theme(self) -> None:
        body = self._read_json()
        raw_theme = body.get("theme")
        if raw_theme is None or not str(raw_theme).strip():
            raw_theme = self.server.config_store.get_config().get("theme")
        norm_theme = _normalize_theme_key(raw_theme)
        app_title = str(body.get("app_title") or brand.SHORT).strip()[:120] or brand.SHORT
        pal = THEME_CHROME_PALETTE[norm_theme]
        applied = bool(
            self.server.docker.apply_window_theme(
                norm_theme,
                app_title=app_title,
                dark=bool(pal["dark"]),
                caption_hex=str(pal["caption"]),
                text_hex=str(pal["text"]),
                border_hex=str(pal.get("border") or ""),
                icon_provider=lambda sz: render_favicon_png("default", sz),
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

    def _post_pilot_step(self) -> None:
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
        res = self.server.engine.pilot_step(
            user_text=user_text, hwnd=_opt_hwnd_field(body.get("hwnd")), hint_x=hint_x, hint_y=hint_y,
            expected_sid=body.get("session_id"),
        )
        self._send_json(res)

    def _post_pilot_start(self) -> None:
        body = self._read_json()
        res = self.server.engine.pilot_start_auto(hwnd=_opt_hwnd_field(body.get("hwnd")))
        self._send_json(res)

    def _post_pilot_stop(self) -> None:
        body = self._read_json()
        reason = str(body.get("reason") or "")
        res = self.server.engine.pilot_stop_auto(reason=reason)
        self._send_json(res)

    def _post_pilot_confirm(self) -> None:
        body = self._read_json()
        approve_raw = body.get("approve")
        if not isinstance(approve_raw, bool):
            raise ValueError("approve(true/false) 값이 필요합니다.")
        res = self.server.engine.pilot_confirm_pending(approve=approve_raw)
        self._send_json(res)

    def _post_pilot_advance(self) -> None:
        body = self._read_json()
        method = body.get("method") if "method" in body else "click"
        res = self.server.engine.pilot_advance_once(method=str(method) if method is not None else "", hwnd=_opt_hwnd_field(body.get("hwnd")))
        self._send_json(res)

    def _post_pilot_reset(self) -> None:
        self._read_json()
        res = self.server.engine.pilot_reset_count()
        self._send_json(res)

    def _post_pilot_client_state(self) -> None:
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
            client=str(body.get("client") or "")[:64],
        )
        self._send_json({"ok": True, **res})

    def _post_avatars_upload(self) -> None:
        self._handle_avatar_upload()

    def _post_avatars_delete(self) -> None:
        body = self._read_json()
        speaker = str(body.get("speaker") or "").strip()
        if not speaker:
            raise ValueError("화자 이름(speaker)이 필요합니다.")
        store = self.server.config_store
        with _PICTURE_LOCK:
            old = (store.get_config().get("speaker_avatars") or {}).get(speaker, "")
            avatars = store.delete_speaker_avatar(speaker)
            _remove_unused_picture(store.path.parent / "avatars", old, avatars.values())
        self.server.engine.broadcast_state()
        self._send_json({"ok": True, "speaker_avatars": avatars})

    def _post_colors_set(self) -> None:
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

    def _post_colors_delete(self) -> None:
        body = self._read_json()
        speaker = str(body.get("speaker") or "").strip()
        if not speaker:
            raise ValueError("화자 이름(speaker)이 필요합니다.")
        colors = self.server.config_store.delete_speaker_color(speaker)
        self.server.engine.broadcast_state()
        self._send_json({"ok": True, "speaker_colors": colors})

    def _post_stickers_upload(self) -> None:
        self._handle_stickers_upload()

    def _post_stickers_update(self) -> None:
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

    def _post_stickers_delete(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip()
        store = self.server.config_store
        with _PICTURE_LOCK:
            before = store.get_config().get("stickers") or []
            stickers = store.delete_sticker(sid)
            used = [s["filename"] for s in stickers]
            for gone in before:
                _remove_unused_picture(store.path.parent / "stickers", gone["filename"], used)
        self.server.engine.broadcast_state()
        self._send_json({"ok": True, "stickers": stickers})

    def _post_sessions_create(self) -> None:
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

    def _post_sessions_switch(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip()
        res = self.server.engine.switch_session(sid)
        self._send_json({"ok": True, "state": res["state"], "messages": res["messages"]})

    def _post_sessions_rename(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip()
        title = str(body.get("title") or "")
        summary = self.server.engine.rename_session(sid, title)
        self._send_json({"ok": True, "session": summary, "state": self.server.engine.get_state()})

    def _post_sessions_delete(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip()
        res = self.server.engine.delete_session(sid)
        self._send_json({"ok": True, **res})

    def _post_sessions_duplicate(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip() or None
        switch_val = _bool_field(body.get("switch"), True)
        res = self.server.engine.duplicate_session(sid=sid, switch=switch_val)
        if res is None:
            self._send_json({"ok": False, "error": "해당 대화방을 찾을 수 없어요."}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json({"ok": True, "id": res["id"], "session": res["session"]})

    def _post_sessions_author_note(self) -> None:
        body = self._read_json()
        sid = str(body.get("id") or "").strip() or None
        note = str(body.get("author_note") or "") if "author_note" in body else ""
        try:
            res = self.server.engine.update_session_author_note(sid, note)
        except FileNotFoundError as exc:
            self._send_json({"ok": False, "error": self._safe_error(exc, self._req_secrets)}, status=HTTPStatus.NOT_FOUND)
            return
        self._send_json({"ok": True, "id": res["id"], "author_note": res["author_note"]})

    def _post_memory_update(self) -> None:
        body = self._read_json()
        summary = str(body.get("summary") if "summary" in body else "")
        updated = self.server.engine.update_memory(summary, expected_sid=body.get("session_id"))
        self._send_json({"ok": True, "memory_summary": updated, "state": self.server.engine.get_state()})

    def _post_memory_summarize(self) -> None:
        body = self._read_json()
        res = self.server.engine.trigger_summarize(manual=True, expected_sid=body.get("session_id"))
        self._send_json(res)

    def _post_tts_cache_clear(self) -> None:
        self._read_body(MAX_JSON_BYTES)
        cache_dir = self.server.config_store.path.parent / "tts-cache"
        clr_fn = getattr(tts_mod, "clear_cache", None)
        if callable(clr_fn):
            res = clr_fn(cache_dir)
        else:
            res = {"removed_files": 0, "freed_bytes": 0}
        self._send_json({"ok": True, **res})

    def _post_tts_models(self) -> None:
        body = self._read_json()
        cfg, prov, base_url, raw_key = self._tts_request(body)
        try:
            res = tts_mod.list_tts_models(cfg, provider=prov, api_key=raw_key, base_url=base_url)
        except TTSError as exc:
            self._send_tts_error(exc, raw_key)
            return
        if res.get("source") == "remote":  # 못 받아서 기본 목록을 준 때는 키가 통한 것이 아니에요.
            self._note_tts_ok(raw_key)
        self._send_json(res)

    def _post_tts_voices(self) -> None:
        body = self._read_json()
        cfg, prov, base_url, raw_key = self._tts_request(body)
        try:
            res = tts_mod.list_tts_voices(cfg, provider=prov, api_key=raw_key, base_url=base_url)
        except TTSError as exc:
            self._send_tts_error(exc, raw_key)
            return
        if res.get("source") == "remote":  # 못 받아서 기본 목록을 준 때는 키가 통한 것이 아니에요.
            self._note_tts_ok(raw_key)
        self._send_json(res)

    def _post_tts_voice_map_set(self) -> None:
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

    def _post_tts_voice_map_delete(self) -> None:
        body = self._read_json()
        speaker = str(body.get("speaker") or "").strip()
        if not speaker:
            raise ValueError("화자 이름(speaker)이 필요해요.")
        vmap = self.server.config_store.delete_tts_voice(speaker)
        self.server.engine.broadcast_state()
        self._send_json({"ok": True, "tts_voice_map": vmap})

    def _post_tts_speak(self) -> None:
        body = self._read_json()
        cfg, prov, base_url, raw_key = self._tts_request(body)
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
        started = time.monotonic()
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
                **({"cache_only": True} if body.get("cache_only") is True else {}),
            )
            audio, ctype, hit = synth_res[:3]
        except TTSError as exc:
            self._send_tts_error(exc, raw_key)
            return
        if not hit:  # 저장해 둔 음성은 키를 안 써요.
            self._note_tts_ok(raw_key)
        self.server.engine.note_voice_time(time.monotonic() - started, cached=bool(hit))
        resp_headers: dict[str, str] = {"X-TTS-Cache": "hit" if hit else "miss"}
        if tts_mod.was_shortened(str(body.get("text") or "")):
            resp_headers["X-TTS-Cut"] = "1"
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

    def _handle_card_upload(self) -> None:
        ctype = self.headers.get("Content-Type", "")
        is_json = "application/json" in ctype.lower()
        body_limit = (MAX_UPLOAD_BYTES * 4 // 3 + 2 * 1024 * 1024) if is_json else (MAX_UPLOAD_BYTES + 1024 * 1024)
        raw_body = self._read_body(body_limit)
        if "multipart/form-data" in ctype.lower():
            orig_name, file_bytes = _parse_multipart_file(ctype, raw_body)
        elif is_json:
            try:
                obj = json.loads(raw_body.decode("utf-8"))
            except ValueError as exc:
                raise ValueError("요청 본문이 올바른 JSON이 아닙니다.") from exc
            if not isinstance(obj, dict):
                raise ValueError("JSON 객체 형식이 필요합니다.")
            orig_name = str(obj.get("filename") or "card.png")
            b64 = str(obj.get("data_base64") or obj.get("data") or "")
            if not b64:
                raise ValueError("파일 데이터가 비어 있습니다.")
            try:
                file_bytes = base64.b64decode(b64)
            except ValueError as exc:
                raise ValueError("파일 데이터(base64)가 손상됐어요. 다시 올려 주세요.") from exc
        else:
            orig_name = urllib.parse.unquote(self.headers.get("X-Filename", "card.png"))
            file_bytes = raw_body

        if not file_bytes:
            raise ValueError("비어 있는 파일입니다.")
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            raise PayloadTooLarge("카드 파일 크기가 30MB 제한을 초과했습니다.")

        safe_name = _sanitize_upload_filename(orig_name)
        dest_dir = self.server.cards_dir.resolve()
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = (dest_dir / safe_name).resolve()
        if dest_dir not in dest.parents:
            raise ValueError("잘못된 파일 이름입니다.")
        # 열리지 않는 카드로 같은 이름의 멀쩡한 카드를 덮어쓰지 않도록, 먼저 임시 이름으로 열어 봅니다.
        tmp: Path | None = dest_dir / f".{secrets.token_hex(8)}.tmp{dest.suffix.lower()}"
        try:
            atomic_write_bytes(tmp, file_bytes)
            card_loader.load_card(tmp, source="upload")
            # 이름은 같고 내용이 다른 카드가 이미 있으면 덮어쓰지 않고 「이름 (2)」로 나란히 둬요.
            stem, n = dest.stem, 1
            with _PICTURE_LOCK:
                while not _free_or_same(dest, file_bytes):
                    n += 1
                    dest = dest_dir / f"{stem} ({n}){dest.suffix}"
                replace_with_retry(tmp, dest)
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
        img_bytes = _decode_image_base64(body.get("data_base64"))
        if len(img_bytes) > MAX_AVATAR_BYTES:
            raise PayloadTooLarge("프로필 사진 크기는 10MB 이하만 가능해요.")

        try:
            with Image.open(io.BytesIO(img_bytes), formats=_UPLOAD_IMAGE_FORMATS) as opened:
                im = ImageOps.exif_transpose(opened)
                has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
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

        store = self.server.config_store
        folder = store.path.parent / "avatars"
        with _PICTURE_LOCK:
            old = (store.get_config().get("speaker_avatars") or {}).get(speaker, "")
            fname = _store_by_hash(folder, png_bytes, ".png")
            avatars = store.set_speaker_avatar(speaker, fname)
            _remove_unused_picture(folder, old, avatars.values())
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
            try:
                img_bytes = _decode_image_base64(item.get("data_base64"))
            except ValueError as exc:
                errors.append({"index": idx, "name": name, "error": str(exc)})
                continue
            if len(img_bytes) > MAX_STICKER_FILE_BYTES:
                errors.append({"index": idx, "name": name, "error": "파일 크기가 8MB를 초과합니다."})
                continue
            if total_decoded + len(img_bytes) > MAX_STICKER_TOTAL_BYTES:
                errors.append({"index": idx, "name": name, "error": "한 번에 올리는 전체 크기(30MB)를 초과했습니다."})
                continue
            total_decoded += len(img_bytes)

            try:
                with Image.open(io.BytesIO(img_bytes), formats=_UPLOAD_IMAGE_FORMATS) as opened:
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
                        has_alpha = im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info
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

            try:
                with _PICTURE_LOCK:
                    fname = _store_by_hash(stickers_dir, out_bytes, ext)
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


class NoFreePort(OSError):
    """쓸 수 있는 포트를 하나도 못 찾았어요."""


def create_server(
    config_store: ConfigStore,
    engine: WatcherEngine,
    preferred_port: int = DEFAULT_PORT,
    web_dir: Path | None = None,
    logs_dir: Path | None = None,
    cards_dir: Path | None = None,
    docker: WindowDocker | None = None,
    access_key: str = "",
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
                access_key=access_key,
            )
        except OSError as exc:
            number = getattr(exc, "winerror", None) or exc.errno
            if exc.filename is not None or number not in (errno.EADDRINUSE, errno.EACCES, 10013, 10048):
                raise  # 기록이나 카드 폴더를 만들지 못했을 때 포트 문제로 알리지 않아요.
            last_err = exc
            continue
        try:
            engine.set_port(port)
        except BaseException:
            with contextlib.suppress(OSError):
                srv.server_close()
            raise
        return srv, port
    raise NoFreePort(f"포트 {start_port}~{end_port}을(를) 모두 사용할 수 없습니다.") from last_err
