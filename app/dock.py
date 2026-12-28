"""Windows 전용 스마트 창 도킹 (SetParent 없이 지정 프레임에 게임 창 배치)."""

from __future__ import annotations

import atexit
from collections import deque
import ctypes
from ctypes import wintypes
import json
import math
import os
from pathlib import Path
import threading
import time
from typing import Any
import weakref

from . import brand
from .appearance import WINDOW_ICON_SIZES
from .storage import atomic_write_text

HWND_TOP = 0
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
GA_ROOT = 2
GA_ROOTOWNER = 3
GW_OWNER = 4
SW_MAXIMIZE = 3
SW_RESTORE = 9
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SWP_ASYNCWINDOWPOS = 0x4000
DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36
WM_GETICON = 0x007F
WM_SETICON = 0x0080
ICON_SMALL = 0
ICON_BIG = 1

_BROWSER_CLASSES = ("Chrome_WidgetWin", "MozillaWindowClass")
_VALID_ASPECTS = ("native", "contain", "16:9", "fill")
_ZORDER_INTERVAL_SEC = 0.1
_FIXED_SIZE_TOLERANCE_PX = 16
_MOVE_SETTLE_STEPS = 10
_MOVE_SETTLE_STEP_SEC = 0.015
_FIT_STABLE_SEC = 0.5  # 크기를 바꿔 달라고 한 뒤 이만큼 그대로면 크기가 고정된 게임으로 봐요.
_FIT_WATCH_SEC = 3.0
_RELEASE_RETRY_SEC = 0.1
_NON_WIN_ERR = {"ok": False, "error": "Windows에서만 지원해요."}
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# pilot 클릭(좌표 조회~SendInput)과 dock 창 이동(SetWindowPos) 간 경합 완화용 공유 락
WINDOW_MOVE_LOCK = threading.RLock()


def _atexit_shutdown(ref: weakref.ReferenceType[WindowDocker]) -> None:
    docker = ref()
    if docker is not None:
        docker.shutdown()


def _hex_to_colorref(hex_str: str) -> int:
    """#RRGGBB 문자열을 Windows COLORREF(0x00BBGGRR) 정수로 변환합니다."""
    s = str(hex_str or "").strip()
    if s.startswith("#"):
        s = s[1:]
    if len(s) != 6:
        raise ValueError("색상은 #RRGGBB 6자리 16진수여야 해요.")
    val = int(s, 16)
    r = (val >> 16) & 0xFF
    g = (val >> 8) & 0xFF
    b = val & 0xFF
    return (b << 16) | (g << 8) | r


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [
        ("length", wintypes.UINT),
        ("flags", wintypes.UINT),
        ("showCmd", wintypes.UINT),
        ("ptMinPosition", _POINT),
        ("ptMaxPosition", _POINT),
        ("rcNormalPosition", _RECT),
    ]


_ENUM_CALLBACK = (
    ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if os.name == "nt" else None
)


class _Win32Api:
    """user32 / dwmapi 64비트 안전 래퍼."""

    def __init__(self) -> None:
        self._user32: Any = None
        self._dwmapi: Any = None
        self._kernel32: Any = None

    def _u(self) -> Any:
        if self._user32 is not None:
            return self._user32
        u = ctypes.WinDLL("user32", use_last_error=True)
        try:
            u.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            u.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            u.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception:
            pass
        u.EnumWindows.argtypes = [_ENUM_CALLBACK, wintypes.LPARAM]
        u.EnumWindows.restype = wintypes.BOOL
        u.IsWindow.argtypes = [wintypes.HWND]
        u.IsWindow.restype = wintypes.BOOL
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.IsWindowVisible.restype = wintypes.BOOL
        u.IsIconic.argtypes = [wintypes.HWND]
        u.IsIconic.restype = wintypes.BOOL
        u.IsZoomed.argtypes = [wintypes.HWND]
        u.IsZoomed.restype = wintypes.BOOL
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.restype = ctypes.c_int
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.restype = ctypes.c_int
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetClassNameW.restype = ctypes.c_int
        u.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u.GetWindowRect.restype = wintypes.BOOL
        u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u.GetClientRect.restype = wintypes.BOOL
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(_POINT)]
        u.ClientToScreen.restype = wintypes.BOOL
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.ShowWindow.restype = wintypes.BOOL
        try:
            u.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
            u.ShowWindowAsync.restype = wintypes.BOOL
        except Exception:
            pass
        try:
            u.IsHungAppWindow.argtypes = [wintypes.HWND]
            u.IsHungAppWindow.restype = wintypes.BOOL
        except Exception:
            pass
        try:
            u.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_WINDOWPLACEMENT)]
            u.GetWindowPlacement.restype = wintypes.BOOL
        except Exception:
            pass
        u.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        u.SetWindowPos.restype = wintypes.BOOL
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetWindow.restype = wintypes.HWND
        try:
            u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            u.GetWindowThreadProcessId.restype = wintypes.DWORD
        except Exception:
            pass
        try:
            u.GetDpiForWindow.argtypes = [wintypes.HWND]
            u.GetDpiForWindow.restype = wintypes.UINT
        except Exception:
            pass
        try:
            u.CreateIconFromResourceEx.argtypes = [
                ctypes.c_void_p,
                wintypes.DWORD,
                wintypes.BOOL,
                wintypes.DWORD,
                ctypes.c_int,
                ctypes.c_int,
                wintypes.UINT,
            ]
            u.CreateIconFromResourceEx.restype = ctypes.c_void_p
            u.DestroyIcon.argtypes = [ctypes.c_void_p]
            u.DestroyIcon.restype = wintypes.BOOL
            u.SendMessageTimeoutW.argtypes = [
                wintypes.HWND,
                wintypes.UINT,
                ctypes.c_size_t,
                ctypes.c_void_p,
                wintypes.UINT,
                wintypes.UINT,
                ctypes.POINTER(ctypes.c_size_t),
            ]
            u.SendMessageTimeoutW.restype = ctypes.c_size_t
        except Exception:
            pass
        self._user32 = u
        return u

    def _d(self) -> Any:
        if self._dwmapi is not None:
            return self._dwmapi
        try:
            d = ctypes.WinDLL("dwmapi", use_last_error=True)
            d.DwmGetWindowAttribute.argtypes = [
                wintypes.HWND,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
            ]
            d.DwmGetWindowAttribute.restype = ctypes.c_long
            try:
                d.DwmSetWindowAttribute.argtypes = [
                    wintypes.HWND,
                    wintypes.DWORD,
                    ctypes.c_void_p,
                    wintypes.DWORD,
                ]
                d.DwmSetWindowAttribute.restype = ctypes.c_long
            except Exception:
                pass
            self._dwmapi = d
            return d
        except Exception:
            return None

    def is_window(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsWindow(int(hwnd)))

    def is_iconic(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsIconic(int(hwnd)))

    def is_zoomed(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsZoomed(int(hwnd)))

    def get_window_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        r = _RECT()
        if not self._u().GetWindowRect(int(hwnd), ctypes.byref(r)):
            return None
        return int(r.left), int(r.top), int(r.right), int(r.bottom)

    def get_client_size(self, hwnd: int) -> tuple[int, int] | None:
        u = self._u()
        r = _RECT()
        if not u.GetClientRect(int(hwnd), ctypes.byref(r)):
            return None
        pt_tl = _POINT(int(r.left), int(r.top))
        pt_br = _POINT(int(r.right), int(r.bottom))
        if u.ClientToScreen(int(hwnd), ctypes.byref(pt_tl)) and u.ClientToScreen(int(hwnd), ctypes.byref(pt_br)):
            if pt_br.x >= pt_tl.x and pt_br.y >= pt_tl.y:
                return int(pt_br.x - pt_tl.x), int(pt_br.y - pt_tl.y)
        return max(0, int(r.right - r.left)), max(0, int(r.bottom - r.top))

    def get_normal_rect(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not hwnd:
            return None
        try:
            fn = getattr(self._u(), "GetWindowPlacement", None)
            if fn is None:
                return None
            wp = _WINDOWPLACEMENT()
            wp.length = ctypes.sizeof(_WINDOWPLACEMENT)
            if not fn(int(hwnd), ctypes.byref(wp)):
                return None
            nr = wp.rcNormalPosition
            return int(nr.left), int(nr.top), int(nr.right), int(nr.bottom)
        except Exception:
            return None

    def is_hung(self, hwnd: int) -> bool:
        if not hwnd:
            return False
        try:
            fn = getattr(self._u(), "IsHungAppWindow", None)
            return bool(fn is not None and fn(int(hwnd)))
        except Exception:
            return False

    def client_to_screen(self, hwnd: int) -> tuple[int, int] | None:
        pt = _POINT(0, 0)
        if not self._u().ClientToScreen(int(hwnd), ctypes.byref(pt)):
            return None
        return int(pt.x), int(pt.y)

    def get_extended_frame_bounds(self, hwnd: int) -> tuple[int, int, int, int] | None:
        d = self._d()
        if d is None:
            return None
        r = _RECT()
        hr = d.DwmGetWindowAttribute(int(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(r), ctypes.sizeof(r))
        if hr != 0:
            return None
        return int(r.left), int(r.top), int(r.right), int(r.bottom)

    def set_dwm_attribute(self, hwnd: int, attr: int, value: int, *, unsigned: bool = False) -> bool:
        d = self._d()
        if d is None or not hwnd:
            return False
        try:
            cval = ctypes.c_uint32(int(value) & 0xFFFFFFFF) if unsigned else ctypes.c_int(int(value))
            hr = d.DwmSetWindowAttribute(int(hwnd), int(attr), ctypes.byref(cval), ctypes.sizeof(cval))
            return int(hr) == 0
        except Exception:
            return False

    def get_dpi_for_window(self, hwnd: int) -> int:
        if not hwnd:
            return 96
        try:
            fn = getattr(self._u(), "GetDpiForWindow", None)
            if fn is None:
                return 96
            dpi = int(fn(int(hwnd)) or 0)
            return dpi if dpi > 0 else 96
        except Exception:
            return 96

    def create_icon_from_png(self, png_bytes: bytes, width: int, height: int) -> int:
        if not png_bytes or width <= 0 or height <= 0:
            return 0
        try:
            buf = ctypes.create_string_buffer(png_bytes, len(png_bytes))
            hicon = self._u().CreateIconFromResourceEx(
                buf,
                len(png_bytes),
                True,
                0x00030000,
                int(width),
                int(height),
                0,
            )
            return int(hicon or 0)
        except Exception:
            return 0

    def get_icon(self, hwnd: int, icon_type: int) -> int | None:
        """앱 창이 실제로 쓰는 아이콘을 읽어요. 창이 응답하지 않으면 그대로 둬요."""
        res = ctypes.c_size_t(0)
        ok = self._u().SendMessageTimeoutW(
            int(hwnd), WM_GETICON, int(icon_type), None, 0x0002, 250, ctypes.byref(res)
        )
        return int(res.value) if ok else None

    def send_set_icon(self, hwnd: int, icon_type: int, hicon: int) -> bool:
        if not hwnd or not hicon:
            return False
        try:
            res = ctypes.c_size_t(0)
            ok = self._u().SendMessageTimeoutW(
                int(hwnd),
                WM_SETICON,
                int(icon_type),
                ctypes.c_void_p(int(hicon)),
                0x0002,
                500,
                ctypes.byref(res),
            )
            return bool(ok)
        except Exception:
            return False

    def destroy_icon(self, hicon: int) -> bool:
        if not hicon:
            return False
        try:
            return bool(self._u().DestroyIcon(ctypes.c_void_p(int(hicon))))
        except Exception:
            return False

    def show_window(self, hwnd: int, cmd: int) -> bool:
        return bool(self._u().ShowWindow(int(hwnd), int(cmd)))

    def show_window_async(self, hwnd: int, cmd: int) -> bool:
        fn = getattr(self._u(), "ShowWindowAsync", None)
        if fn is not None:
            return bool(fn(int(hwnd), int(cmd)))
        return bool(self._u().ShowWindow(int(hwnd), int(cmd)))

    def set_window_pos(self, hwnd: int, insert_after: int, x: int, y: int, w: int, h: int, flags: int) -> bool:
        return bool(self._u().SetWindowPos(int(hwnd), ctypes.c_void_p(int(insert_after)), int(x), int(y), int(w), int(h), int(flags)))

    def get_foreground_window(self) -> int:
        val = self._u().GetForegroundWindow()
        return int(val or 0)

    def get_ancestor(self, hwnd: int, flags: int = GA_ROOT) -> int:
        if not hwnd:
            return 0
        val = self._u().GetAncestor(int(hwnd), int(flags))
        return int(val or 0)

    def get_owner(self, hwnd: int) -> int:
        if not hwnd:
            return 0
        val = self._u().GetWindow(int(hwnd), GW_OWNER)
        return int(val or 0)

    def _k(self) -> Any:
        if self._kernel32 is not None:
            return self._kernel32
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.OpenProcess.restype = wintypes.HANDLE
        k.QueryFullProcessImageNameW.argtypes = [
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.LPWSTR,
            ctypes.POINTER(wintypes.DWORD),
        ]
        k.QueryFullProcessImageNameW.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        self._kernel32 = k
        return k

    def get_process_name(self, hwnd: int) -> str:
        """대상 창의 실행 파일 이름만 소문자로 반환합니다."""
        if not hwnd:
            return ""
        try:
            pid = wintypes.DWORD(0)
            self._u().GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
            pid_val = int(pid.value)
            if not pid_val:
                return ""
            k = self._k()
            hproc = k.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid_val)
            if not hproc:
                return ""
            try:
                size = wintypes.DWORD(1024)
                buf = ctypes.create_unicode_buffer(size.value)
                if not k.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                    return ""
                return Path(buf.value[: size.value]).name.lower()
            finally:
                k.CloseHandle(hproc)
        except Exception:
            return ""

    def enum_visible_windows(self) -> list[tuple[int, str, str]]:
        u = self._u()
        items: list[tuple[int, str, str]] = []

        def _cb(hwnd: int, _lparam: int) -> bool:
            try:
                if not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
                    return True
                ln = u.GetWindowTextLengthW(hwnd)
                if ln <= 0:
                    return True
                tbuf = ctypes.create_unicode_buffer(ln + 1)
                u.GetWindowTextW(hwnd, tbuf, ln + 1)
                title = tbuf.value.strip()
                if not title:
                    return True
                cbuf = ctypes.create_unicode_buffer(128)
                cln = u.GetClassNameW(hwnd, cbuf, 128)
                cls = cbuf.value[:cln] if cln > 0 else ""
                items.append((int(hwnd), title, cls))
            except Exception:
                pass
            return True

        u.EnumWindows(_ENUM_CALLBACK(_cb), 0)
        return items


def _normalize_aspect(aspect: Any) -> str:
    val = str(aspect or "").strip().lower()
    if val in _VALID_ASPECTS:
        return val
    return "native"


def _parse_rect_css(rect_css: Any) -> tuple[float, float, float, float] | None:
    if not isinstance(rect_css, dict):
        return None
    try:
        left = float(rect_css.get("left", 0.0))
        top = float(rect_css.get("top", 0.0))
        width = float(rect_css.get("width", 0.0))
        height = float(rect_css.get("height", 0.0))
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(v) for v in (left, top, width, height)):
        return None
    if width < 64 or height < 64:
        return None
    return left, top, width, height


def _icon_sizes_for_dpi(dpi: int) -> tuple[int, int]:
    """작업 표시줄 24와 제목 줄 16을 윈도우의 25% 간격에 맞춰 바로 그려요."""
    step = min(max(WINDOW_ICON_SIZES), max(min(WINDOW_ICON_SIZES), (int(dpi or 96) + 12) // 24))
    return WINDOW_ICON_SIZES[step]


class WindowDocker:
    """앱 창 빈 프레임 위에 외부 게임 창을 1px 정확도로 겹쳐 올리는 관리자."""

    def __init__(
        self,
        api: Any | None = None,
        platform_name: str | None = None,
        state_file: Path | str | None = None,
    ) -> None:
        self._platform = platform_name if platform_name is not None else os.name
        self._api = api if api is not None else (_Win32Api() if self._platform == "nt" else None)
        self._lock = threading.RLock()
        self._state_file: Path | None = self._normalize_state_file(state_file)
        self._active = False
        self._is_topmost = False
        self._game_hwnd = 0
        self._app_hwnd = 0
        self._aspect = "native"
        self._last_rect: dict[str, int] | None = None
        self._last_frame: tuple[tuple[float, float, float, float], float] | None = None
        self._app_origin: tuple[int, int] | None = None
        self._frame_dpi = 0
        self._asked_sizes: deque[tuple[int, int]] = deque(maxlen=8)  # 이 게임에 달라고 했던 크기들
        self._fixed_fit: dict[str, Any] | None = None  # 크기가 고정된 게임으로 확인되면 그 크기
        self._fit_watch: dict[str, Any] | None = None  # 늦게 움직이는 게임이 자리를 잡는지 지켜보는 중
        self._pending_release: dict[int, dict[str, Any] | None] = {}  # 응답이 없어 아직 못 풀어 준 게임 창
        self._release_thread: threading.Thread | None = None
        self._orig_game: dict[str, Any] | None = None
        self._orig_app: dict[str, Any] | None = None
        self._stop_event: threading.Event | None = None
        self._z_thread: threading.Thread | None = None
        self._last_error: str = ""
        self._last_reason: str = "never_enabled"
        self._owner_client_id: str = ""
        # 동시에 열린 창마다 두 손잡이를 따로 보관하고 교체와 해제를 한 줄로 처리해요.
        self._window_icons: dict[tuple[int, int], int] = {}
        self._icon_checks: dict[int, threading.Timer] = {}
        self._icon_apply_lock = threading.Lock()
        self._icons_closed = False
        self._atexit_registered = False
        if self._is_windows():
            self._recover_stale_topmost()
            self._atexit_registered = True
            atexit.register(_atexit_shutdown, weakref.ref(self))

    @staticmethod
    def _is_link_or_junction(path: Path) -> bool:
        try:
            if path.is_symlink():
                return True
        except OSError:
            return True
        jfn = getattr(path, "is_junction", None)
        if callable(jfn):
            try:
                if bool(jfn()):
                    return True
            except OSError:
                return True
        return False

    @classmethod
    def _normalize_state_file(cls, raw: Path | str | None) -> Path | None:
        if not raw:
            return None
        try:
            p = Path(raw)
            if cls._is_link_or_junction(p) or cls._is_link_or_junction(p.parent):
                return None
            resolved = p.resolve()
            if resolved.is_relative_to(_PROJECT_ROOT):
                return None
            return resolved
        except Exception:
            return None

    def _safe_process_name(self, hwnd: int) -> str:
        fn = getattr(self._api, "get_process_name", None) if self._api is not None else None
        if not callable(fn) or not hwnd:
            return ""
        try:
            raw_name = str(fn(int(hwnd)) or "").strip()
            return Path(raw_name).name.lower() if raw_name else ""
        except Exception:
            return ""

    def _sync_state_file_locked(self) -> None:
        """도킹 중인 창과 아직 못 풀어 준 창을 적어 둡니다. 남은 창이 없으면 파일을 지웁니다."""
        hwnds = [self._game_hwnd] if self._active and self._game_hwnd else []
        hwnds += [h for h in self._pending_release if h not in hwnds]
        if not hwnds:
            self._clear_state_file_locked()
            return
        sf = self._state_file
        if sf is None:
            return
        try:
            if self._is_link_or_junction(sf) or self._is_link_or_junction(sf.parent):
                return
            sf.parent.mkdir(parents=True, exist_ok=True)
            items = []
            for h in hwnds:
                orig = (self._orig_game if self._active and h == self._game_hwnd else self._pending_release.get(h)) or {}
                normal = orig.get("normal_rect")
                items.append({
                    "hwnd": int(h),
                    "exe": self._safe_process_name(h),
                    "rect": list(normal or orig["rect"]) if normal or orig.get("rect") else None,
                    "has_normal_rect": bool(normal),
                    "zoomed": bool(orig.get("zoomed")),
                })
            data: dict[str, Any] = dict(items[0])
            if items[1:]:
                data["more"] = items[1:]
            atomic_write_text(sf, json.dumps(data, ensure_ascii=False) + "\n")
        except Exception:
            pass

    @staticmethod
    def _saved_place(hwnd: int, item: dict[str, Any]) -> dict[str, Any] | None:
        """갑자기 꺼지기 전에 적어 둔 원래 자리를 읽습니다. 이상한 값이면 자리는 안 건드려요."""
        rect = item.get("rect")
        if not isinstance(rect, list) or len(rect) != 4 or not all(type(v) is int and abs(v) < 32000 for v in rect):
            rect = None
        elif rect[2] - rect[0] < 50 or rect[3] - rect[1] < 50:
            rect = None
        zoomed = item.get("zoomed") is True
        if not rect and not zoomed:
            return None
        saved = {"hwnd": hwnd, "rect": tuple(rect) if rect else None, "zoomed": zoomed}
        # 옛 복구 기록의 최대화 좌표를 보통 창 좌표로 잘못 쓰지 않아요.
        if zoomed and rect and item.get("has_normal_rect") is True:
            saved["normal_rect"] = tuple(rect)
        return saved

    def _clear_state_file_locked(self) -> None:
        sf = self._state_file
        if sf is None:
            return
        try:
            if self._is_link_or_junction(sf) or self._is_link_or_junction(sf.parent) or not sf.is_file():
                return
            if sf.resolve().is_relative_to(_PROJECT_ROOT):
                return
            sf.unlink(missing_ok=True)
        except Exception:
            pass

    def _recover_stale_topmost(self) -> None:
        """이전 비정상 종료로 남은 dock_state.json의 창 TOPMOST를 풀고 원래 자리로 돌려놓습니다."""
        sf = self._state_file
        if sf is None or not self._is_windows():
            return
        try:
            if self._is_link_or_junction(sf) or self._is_link_or_junction(sf.parent) or not sf.is_file():
                return
            if sf.stat().st_size > 16384:
                self._clear_state_file_locked()
                return
            data = json.loads(sf.read_text(encoding="utf-8"))
        except Exception:
            self._clear_state_file_locked()
            return
        more = data.get("more") if isinstance(data, dict) else None
        for item in (data, *(more if isinstance(more, list) else [])):
            try:
                raw_h = item.get("hwnd")
                if isinstance(raw_h, bool):
                    continue
                hwnd = int(raw_h or 0)
                raw_exe = item.get("exe")
                saved_exe = raw_exe.strip().lower() if isinstance(raw_exe, str) else ""
                if hwnd > 0 and self._api.is_window(hwnd):
                    cur_exe = self._safe_process_name(hwnd)
                    if (not saved_exe) or (cur_exe and cur_exe == saved_exe):
                        with self._lock:
                            self._release_window_locked(hwnd, self._saved_place(hwnd, item))
            except Exception:
                pass
        with self._lock:
            self._sync_state_file_locked()

    def _release_window_locked(self, hwnd: int, orig: dict[str, Any] | None) -> None:
        """게임 창의 항상 위를 풀고 원래 자리로 돌려놓습니다. 응답이 없으면 깨어날 때까지 뒤에서 다시 시도합니다."""
        if not hwnd or not self._is_windows() or not self._api.is_window(hwnd):
            return
        if self._is_hung(hwnd):
            self._pending_release[hwnd] = orig
            if self._release_thread is None or not self._release_thread.is_alive():
                self._release_thread = threading.Thread(target=self._release_loop, name="dock-release", daemon=True)
                self._release_thread.start()
            return
        try:
            self._safe_set_window_pos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE)
        except Exception:
            pass
        self._restore_saved_locked(orig)

    def _release_loop(self) -> None:
        while True:
            time.sleep(_RELEASE_RETRY_SEC)
            with self._lock:
                for hwnd, orig in list(self._pending_release.items()):
                    if self._api.is_window(hwnd) and self._is_hung(hwnd):
                        continue
                    del self._pending_release[hwnd]
                    self._release_window_locked(hwnd, orig)
                if self._pending_release:
                    continue
                self._release_thread = None
                self._sync_state_file_locked()
                return

    def _is_windows(self) -> bool:
        return self._platform == "nt" and self._api is not None

    def _is_hung(self, hwnd: int) -> bool:
        if not hwnd or not self._is_windows():
            return False
        fn = getattr(self._api, "is_hung", None)
        if not callable(fn):
            return False
        try:
            return bool(fn(int(hwnd)))
        except Exception:
            return False

    def _safe_show_window(self, hwnd: int, cmd: int) -> bool:
        if not hwnd or not self._is_windows() or self._is_hung(hwnd):
            return False
        fn = getattr(self._api, "show_window_async", None)
        if callable(fn):
            return bool(fn(hwnd, cmd))
        return bool(self._api.show_window(hwnd, cmd))

    def _move_with_lock(
        self,
        hwnd: int,
        insert_after: int,
        x: int,
        y: int,
        w: int,
        h: int,
        flags: int,
    ) -> bool:
        acquired = WINDOW_MOVE_LOCK.acquire(timeout=0.3)
        try:
            return self._safe_set_window_pos(hwnd, insert_after, x, y, w, h, flags)
        finally:
            if acquired:
                WINDOW_MOVE_LOCK.release()

    def _safe_set_window_pos(
        self,
        hwnd: int,
        insert_after: int,
        x: int,
        y: int,
        w: int,
        h: int,
        flags: int,
    ) -> bool:
        if not hwnd or not self._is_windows() or self._is_hung(hwnd):
            return False
        return bool(self._api.set_window_pos(hwnd, insert_after, x, y, w, h, int(flags) | SWP_ASYNCWINDOWPOS))

    def _capture_orig_rect_locked(self, hwnd: int) -> tuple[int, int, int, int] | None:
        """최소화(-32000) 좌표를 피해서 원래 창 좌표를 읽습니다."""
        if not hwnd or not self._is_windows():
            return None
        try:
            if self._api.is_iconic(hwnd):
                get_normal = getattr(self._api, "get_normal_rect", None)
                if callable(get_normal):
                    nr = get_normal(hwnd)
                    if (
                        nr is not None
                        and (nr[2] - nr[0]) >= 50
                        and (nr[3] - nr[1]) >= 50
                        and nr[0] > -10000
                        and nr[1] > -10000
                    ):
                        return int(nr[0]), int(nr[1]), int(nr[2]), int(nr[3])
                return None
            r = self._api.get_window_rect(hwnd)
            if r is not None and r[0] > -10000 and r[1] > -10000:
                return int(r[0]), int(r[1]), int(r[2]), int(r[3])
        except Exception:
            pass
        return None

    def _set_topmost_locked(self, game_hwnd: int, want: bool, *, force: bool = False) -> bool:
        """게임 창의 TOPMOST 상태를 변경합니다. 상태가 같으면 호출을 건너뜁니다."""
        want_bool = bool(want)
        if not force and want_bool == self._is_topmost:
            return False
        if not game_hwnd or not self._is_windows() or not self._api.is_window(game_hwnd):
            self._is_topmost = False
            return False
        insert_after = HWND_TOPMOST if want_bool else HWND_NOTOPMOST
        flags = SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOSIZE
        try:
            ok = self._safe_set_window_pos(game_hwnd, insert_after, 0, 0, 0, 0, flags)
            if ok:
                self._is_topmost = want_bool  # 실패하면 그대로 두어 다음 바퀴에 다시 시도해요.
            return ok
        except Exception:
            return False

    def _is_related_foreground(self, fg: int, app_hwnd: int, game_hwnd: int) -> bool:
        """포그라운드 창이 앱/게임 창 자신이거나 그 소유 팝업·하위 창인지 판별합니다."""
        if not fg or not self._is_windows():
            return False
        targets = {int(app_hwnd), int(game_hwnd)}
        targets.discard(0)
        if not targets:
            return False
        if int(fg) in targets:
            return True
        get_ancestor = getattr(self._api, "get_ancestor", None)
        get_owner = getattr(self._api, "get_owner", None)
        queue: list[int] = [int(fg)]
        seen: set[int] = {int(fg)}
        for _ in range(8):
            if not queue:
                break
            cur = queue.pop(0)
            candidates: list[int] = []
            if callable(get_ancestor):
                for flag in (GA_ROOT, GA_ROOTOWNER):
                    try:
                        candidates.append(int(get_ancestor(cur, flag) or 0))
                    except Exception:
                        pass
            if callable(get_owner):
                try:
                    candidates.append(int(get_owner(cur) or 0))
                except Exception:
                    pass
            for nxt in candidates:
                if nxt in targets:
                    return True
                if nxt and nxt not in seen:
                    seen.add(nxt)
                    queue.append(nxt)
        return False

    def _should_be_topmost(self, app_hwnd: int, game_hwnd: int) -> bool:
        if not self._is_windows() or not app_hwnd or not game_hwnd:
            return False
        try:
            if self._api.is_iconic(app_hwnd) or self._api.is_iconic(game_hwnd):
                return False
            fg = int(self._api.get_foreground_window() or 0)
        except Exception:
            return False
        return self._is_related_foreground(fg, app_hwnd, game_hwnd)

    def find_app_window(self, title_hint: str = brand.SHORT, exclude_hwnd: int = 0) -> int | None:
        """제목에 title_hint가 포함된 가시·비최소화 앱(브라우저) 창을 찾습니다."""
        if not self._is_windows():
            return None
        hint = str(title_hint or brand.SHORT).strip().lower()
        if not hint:
            hint = brand.SHORT.lower()
        excl = int(exclude_hwnd or 0)
        try:
            fg = int(self._api.get_foreground_window() or 0)
        except Exception:
            fg = 0
        browser_match: int | None = None
        for hwnd, title, cls in self._api.enum_visible_windows():
            if hwnd == excl:
                continue
            if hint not in title.lower():
                continue
            if any(cls.startswith(pref) for pref in _BROWSER_CLASSES):
                if fg and hwnd == fg:
                    return hwnd
                if browser_match is None:
                    browser_match = hwnd
        return browser_match  # 이름이 같은 탐색기 창 등은 앱 창으로 치지 않아요.

    def _get_dwm_padding(self, hwnd: int, win_rect: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
        try:
            ext = self._api.get_extended_frame_bounds(hwnd)
        except Exception:
            ext = None
        if ext is None:
            return (0, 0, 0, 0)
        wl, wt, wr, wb = win_rect
        el, et, er, eb = ext
        pad_l = max(0, el - wl)
        pad_t = max(0, et - wt)
        pad_r = max(0, wr - er)
        pad_b = max(0, wb - eb)
        # 비정상적으로 큰 값 방어 (고DPI 400% 환경까지 허용)
        if pad_l + pad_r > 100 or pad_t + pad_b > 100:
            return (0, 0, 0, 0)
        return pad_l, pad_t, pad_r, pad_b

    def _orig_game_size_locked(self, game_hwnd: int) -> tuple[int, int] | None:
        saved = self._orig_game
        if not saved or int(saved.get("hwnd") or 0) != int(game_hwnd):
            return None
        rect = saved.get("normal_rect" if saved.get("zoomed") else "rect")
        if rect is None:
            return None
        l, t, r, b = rect
        return max(100, int(r - l)), max(80, int(b - t))

    def _restore_for_fit_locked(
        self, hwnd: int, was_iconic: bool, first: bool = False, saved: dict[str, Any] | None = None
    ) -> bool:
        """비동기 복원이 끝난 뒤에만 게임 안쪽 너비와 높이를 재요."""
        self._safe_show_window(hwnd, SW_RESTORE)
        again = was_iconic
        remaining = 20
        while True:
            if not self._api.is_iconic(hwnd):
                if not self._api.is_zoomed(hwnd):
                    normal = self._capture_orig_rect_locked(hwnd)
                    if saved and normal:
                        if saved.get("zoomed"):
                            saved.setdefault("normal_rect", normal)
                        elif saved.get("rect") is None:
                            saved["rect"] = normal
                    return True
                # 최대화했다가 최소화한 창은 첫 복원에서 최대화로 돌아올 수 있어요.
                if again:
                    again = False
                    if first and saved:
                        saved["zoomed"] = True
                    self._safe_show_window(hwnd, SW_RESTORE)
                    # 첫 복원이 늦어도 일반 창으로 돌아오는 두 번째 복원에 0.2초를 온전히 줘요.
                    remaining = 20
            if not remaining or self._is_hung(hwnd):
                break
            remaining -= 1
            time.sleep(0.01)
        return False

    def _compute_placement(
        self,
        app_hwnd: int,
        game_hwnd: int,
        rect_css: tuple[float, float, float, float],
        dpr: float,
        aspect: str,
        size_override: tuple[int, int] | None = None,
        origin: tuple[int, int] | None = None,
    ) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int], tuple[int, int, int, int]] | None:
        if origin is None:
            origin = self._api.client_to_screen(app_hwnd)
        if origin is None:
            return None
        cx, cy = origin
        left_c, top_c, width_c, height_c = rect_css
        scale = max(0.5, min(4.0, float(dpr or 1.0)))
        tx = round(cx + left_c * scale)
        ty = math.ceil(cy + top_c * scale)
        tw = max(64, round(width_c * scale))
        th = max(64, round(height_c * scale))

        win_rect = self._api.get_window_rect(game_hwnd)
        cli_size = self._api.get_client_size(game_hwnd)
        if win_rect is not None:
            pads = self._get_dwm_padding(game_hwnd, win_rect)
            win_w = max(0, win_rect[2] - win_rect[0])
            win_h = max(0, win_rect[3] - win_rect[1])
        else:
            pads = (0, 0, 0, 0)
            win_w, win_h = 0, 0
        pad_l, pad_t, pad_r, pad_b = pads

        measured = (cli_size is not None and 0 < cli_size[0] <= win_w and 0 < cli_size[1] <= win_h)
        if measured:
            chrome_w = max(0, win_w - cli_size[0])
            chrome_h = max(0, win_h - cli_size[1])
        else:
            chrome_w, chrome_h = 0, 0
        vis_chrome_w = max(0, chrome_w - pad_l - pad_r)
        vis_chrome_h = max(0, chrome_h - pad_t - pad_b)

        # 첫 도킹에서만 창 안쪽 크기를 기억해요. 다른 맞춤을 거친 뒤에도
        # 이전에 요청한 크기나 반올림 오차가 원래 화면 비율을 바꾸지 않아요.
        saved = self._orig_game
        source = None
        if saved and saved.get("hwnd") == game_hwnd:
            if measured and not saved.get("client"):
                original = self._orig_game_size_locked(game_hwnd)
                if original and original[0] > chrome_w and original[1] > chrome_h:
                    saved["client"] = (original[0] - chrome_w, original[1] - chrome_h)
                else:
                    saved["client"] = cli_size
            source = saved.get("client")
        if aspect == "contain" and (not measured or not source):
            # 안쪽을 잴 수 없는 창은 임의의 비율로 늘리지 않아요.
            aspect = "native"

        if aspect == "native":
            if size_override is not None:
                gw, gh = max(1, int(size_override[0])), max(1, int(size_override[1]))
            else:
                if win_rect is None or win_w <= 0 or win_h <= 0:
                    return None
                gw, gh = win_w, win_h
            vis_w = max(1, gw - pad_l - pad_r)
            vis_h = max(1, gh - pad_t - pad_b)
            vis_x = tx + (tw - vis_w) // 2
            vis_y = ty + (th - vis_h) // 2
            x = vis_x - pad_l
            y = vis_y - pad_t
            w = gw
            h = gh
        elif aspect == "fill":
            x = tx - pad_l
            y = ty - pad_t
            w = tw + pad_l + pad_r
            h = th + pad_t + pad_b
        else:
            rw, rh = source if aspect == "contain" else (16, 9)
            avail_cw = max(1, tw - vis_chrome_w)
            # 윗줄을 가리지 않도록 보이지 않는 위 테두리도 자리를 잡아 둬요.
            avail_ch = max(1, th - vis_chrome_h - pad_t)
            if avail_cw * rh <= avail_ch * rw:
                fit_cw = avail_cw
                fit_ch = max(1, round(avail_cw * rh / rw))
            else:
                fit_ch = avail_ch
                fit_cw = max(1, round(avail_ch * rw / rh))
            vis_w = fit_cw + vis_chrome_w
            vis_h = fit_ch + vis_chrome_h
            vis_x = tx + (tw - vis_w) // 2
            vis_y = ty + (th - vis_h) // 2
            x = vis_x - pad_l
            y = vis_y - pad_t
            w = vis_w + pad_l + pad_r
            h = vis_h + pad_t + pad_b
            y = max(ty, y)

        if y < ty:
            dy = ty - y
            y = ty
            if aspect != "native":
                h = max(64, h - dy)

        return (x, y, w, h), (tx, ty, tw, th), pads

    def _move_flags_locked(self, game_hwnd: int, app_hwnd: int) -> tuple[int, int]:
        """옮길 때 쓸 (앞뒤 순서, 플래그)입니다."""
        if self._is_topmost:
            return HWND_TOPMOST, SWP_NOACTIVATE | SWP_SHOWWINDOW
        try:
            fg = int(self._api.get_foreground_window() or 0)
        except Exception:
            fg = 0
        if fg and self._is_related_foreground(fg, app_hwnd, game_hwnd):
            return HWND_TOP, SWP_NOACTIVATE | SWP_SHOWWINDOW
        return 0, SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOZORDER

    @staticmethod
    def _near_size(rect: tuple[int, int, int, int], size: tuple[int, int], tol: int) -> bool:
        return abs(rect[2] - rect[0] - size[0]) <= tol and abs(rect[3] - rect[1] - size[1]) <= tol

    @staticmethod
    def _center_place(
        size: tuple[int, int], target: tuple[int, int, int, int], pads: tuple[int, int, int, int]
    ) -> tuple[int, int, int, int]:
        tx, ty, tw, th = target
        pad_l, pad_t, pad_r, pad_b = pads
        vis_w = max(1, size[0] - pad_l - pad_r)
        vis_h = max(1, size[1] - pad_t - pad_b)
        return tx + (tw - vis_w) // 2 - pad_l, max(ty, ty + (th - vis_h) // 2 - pad_t), size[0], size[1]

    def _known_fixed_place_locked(
        self,
        game_hwnd: int,
        place: tuple[int, int, int, int],
        target: tuple[int, int, int, int],
        pads: tuple[int, int, int, int],
    ) -> tuple[int, int, int, int] | None:
        """이 크기로는 안 바뀌는 게임이면 구석을 거치지 않고 바로 갈 가운데 자리를 돌려줍니다."""
        fit = self._fixed_fit
        if fit is None or fit["hwnd"] != game_hwnd:
            return None
        if abs(fit["asked"][0] - place[2]) > 1 or abs(fit["asked"][1] - place[3]) > 1:
            return None
        rect = self._api.get_window_rect(game_hwnd)
        if rect is None or not self._near_size(rect, fit["size"], 2):
            return None
        return self._center_place(fit["size"], target, pads)

    def _recenter_fixed_locked(
        self,
        game_hwnd: int,
        app_hwnd: int,
        actual: tuple[int, int, int, int],
        place: tuple[int, int, int, int],
        target: tuple[int, int, int, int],
        pads: tuple[int, int, int, int],
    ) -> dict[str, int]:
        """크기가 고정된 게임을 그 크기 그대로 프레임 가운데에 놓습니다."""
        size = (actual[2] - actual[0], actual[3] - actual[1])
        x, y, w, h = self._center_place(size, target, pads)
        insert_after, flags = self._move_flags_locked(game_hwnd, app_hwnd)
        self._move_with_lock(game_hwnd, insert_after, x, y, w, h, flags | SWP_NOSIZE)
        self._fixed_fit = {"hwnd": game_hwnd, "asked": (place[2], place[3]), "size": size}
        return {"x": x, "y": y, "w": w, "h": h}

    def _check_fit_locked(self) -> None:
        """바로 자리를 잡지 못한 게임을 잠깐 지켜보다가, 크기가 고정됐으면 가운데로 · 늦게 바뀌었으면 제자리로 보냅니다."""
        watch = self._fit_watch
        if watch is None:
            return
        g_hwnd = watch["hwnd"]
        now = time.monotonic()
        if g_hwnd != self._game_hwnd or now > watch["until"]:
            self._fit_watch = None
            return
        rect = self._api.get_window_rect(g_hwnd)
        if rect is None or self._is_hung(g_hwnd) or self._api.is_iconic(g_hwnd):
            watch["since"] = now
            watch["until"] = now + _FIT_WATCH_SEC
            return
        x, y, w, h = watch["place"]
        if self._near_size(rect, (w, h), _FIXED_SIZE_TOLERANCE_PX):
            self._fit_watch = None
            if watch["fixed"]:  # 고정된 줄 알았는데 늦게 바뀐 것이었어요.
                self._fixed_fit = None
                insert_after, flags = self._move_flags_locked(g_hwnd, self._app_hwnd)
                self._move_with_lock(g_hwnd, insert_after, x, y, w, h, flags | SWP_NOSIZE)
                self._last_rect = {"x": x, "y": y, "w": w, "h": h}
            return
        if watch["fixed"]:
            return
        if rect != watch["seen"]:
            watch["seen"] = rect
            watch["since"] = now
        elif now - watch["since"] >= _FIT_STABLE_SEC:
            self._last_rect = self._recenter_fixed_locked(
                g_hwnd, self._app_hwnd, rect, watch["place"], watch["target"], watch["pads"]
            )
            watch["fixed"] = True

    def _apply_placement(
        self,
        game_hwnd: int,
        place: tuple[int, int, int, int],
        target: tuple[int, int, int, int],
        pads: tuple[int, int, int, int],
        *,
        keep_size: bool = False,
        allow_fixed_recenter: bool = True,
        app_hwnd: int | None = None,
    ) -> dict[str, int]:
        x, y, w, h = place
        ty = target[1]
        eff_app = self._app_hwnd if app_hwnd is None else int(app_hwnd or 0)
        insert_after, base_flags = self._move_flags_locked(game_hwnd, eff_app)
        flags = base_flags | (SWP_NOSIZE if keep_size else 0)
        pre_rect = self._api.get_window_rect(game_hwnd)
        moved_ok = self._move_with_lock(game_hwnd, insert_after, x, y, w, h, flags)
        res = {"x": x, "y": y, "w": w, "h": h}
        self._fit_watch = None

        actual = self._api.get_window_rect(game_hwnd)
        late = not moved_ok
        if not keep_size and allow_fixed_recenter:
            # 창 이동은 비동기라 바로 읽으면 옛 자리이거나 앞서 시킨 이동이 이제 도착한 것일 수 있어요.
            # 그래서 「새 자리에 왔는데 크기가, 우리가 달라고 한 적 없는 값 그대로」일 때만 고정 크기로 봐요.
            if moved_ok and actual is not None and not (
                pre_rect is not None and self._near_size(pre_rect, (w, h), _FIXED_SIZE_TOLERANCE_PX)
            ):
                fixed = False
                seen: tuple[int, int, int, int] | None = None
                for step in range(_MOVE_SETTLE_STEPS + 1):
                    if actual is None or self._near_size(actual, (w, h), _FIXED_SIZE_TOLERANCE_PX):
                        break
                    settled = (
                        abs(actual[0] - x) <= 2
                        and abs(actual[1] - y) <= 2
                        and not any(self._near_size(actual, s, 2) for s in self._asked_sizes)
                    )
                    if settled and ((actual == seen and actual != pre_rect) or step == _MOVE_SETTLE_STEPS):
                        fixed = True
                        break
                    seen = actual
                    if step < _MOVE_SETTLE_STEPS:
                        time.sleep(_MOVE_SETTLE_STEP_SEC)
                        actual = self._api.get_window_rect(game_hwnd)
                if actual is not None and not self._near_size(actual, (w, h), _FIXED_SIZE_TOLERANCE_PX):
                    if fixed:
                        res = self._recenter_fixed_locked(game_hwnd, eff_app, actual, place, target, pads)
                        flags |= SWP_NOSIZE
                        actual = self._api.get_window_rect(game_hwnd)
                    else:
                        late = True
                    now = time.monotonic()
                    self._fit_watch = {
                        "hwnd": game_hwnd,
                        "place": place,
                        "target": target,
                        "pads": pads,
                        "fixed": fixed,
                        "seen": actual,
                        "since": now,
                        "until": now + _FIT_WATCH_SEC,
                    }
            self._asked_sizes.append((w, h))

        # 극장 상단 바 가림 방지: 실제 외곽 상단이 slot_top(ty) 위로 올라가면 엄격 클램프
        last = self._last_rect
        if actual is not None and last is not None and (actual[0], actual[1]) == (last["x"], last["y"]):
            late = True  # 앞서 시킨 자리에 있는 것이라 이번 이동의 결과가 아니에요.
        if not late and actual is not None and (pre_rect is None or actual != pre_rect):
            try:
                ext_after = self._api.get_extended_frame_bounds(game_hwnd)
            except Exception:
                ext_after = None
            top_cands = [int(actual[1])]
            if ext_after is not None:
                top_cands.append(int(ext_after[1]))
            outer_top = min(top_cands)
            if outer_top < ty:
                shift = ty - outer_top
                ny = res["y"] + shift
                nh = res["h"] if flags & SWP_NOSIZE else max(64, res["h"] - shift)
                self._move_with_lock(game_hwnd, insert_after, res["x"], ny, res["w"], nh, flags)
                res = {"x": res["x"], "y": ny, "w": res["w"], "h": nh}

        return res

    def _app_dpi(self, hwnd: int) -> int:
        fn = getattr(self._api, "get_dpi_for_window", None)
        try:
            return int(fn(hwnd) or 0) if callable(fn) else 0
        except Exception:
            return 0

    def _remember_frame_locked(
        self, game_hwnd: int, app_hwnd: int, frame: tuple[tuple[float, float, float, float], float], origin: Any
    ) -> None:
        """따라가기의 기준을 적습니다. 응답 없는 게임은 못 옮겼으니 기준 자리를 비워 깨어날 때까지 다시 시도합니다."""
        self._last_frame = frame
        self._frame_dpi = self._app_dpi(app_hwnd)
        self._app_origin = None if self._is_hung(game_hwnd) else origin

    def enable(
        self,
        game_hwnd: int,
        rect_css: dict[str, Any],
        dpr: float = 1.0,
        aspect: str = "native",
        maximize_app: bool = True,
        app_title: str = brand.SHORT,
        client_id: str = "",
        manage_app: bool = True,
    ) -> dict[str, Any]:
        """극장(도킹) 모드를 활성화합니다."""
        if not self._is_windows():
            return dict(_NON_WIN_ERR)
        try:
            g_hwnd = int(game_hwnd or 0)
        except (TypeError, ValueError):
            return {"ok": False, "error": "올바른 게임 창 핸들이 아닙니다."}
        if not self._api.is_window(g_hwnd):
            self._last_error = "선택한 게임 창을 찾을 수 없어요."
            self._last_reason = "enable_failed"
            return {"ok": False, "error": self._last_error}
        parsed_rect = _parse_rect_css(rect_css)
        if parsed_rect is None:
            self._last_error = "올바른 프레임 좌표(rect_css)가 필요해요."
            self._last_reason = "enable_failed"
            return {"ok": False, "error": self._last_error}
        norm_aspect = _normalize_aspect(aspect)

        a_hwnd = self.find_app_window(title_hint=app_title, exclude_hwnd=g_hwnd)
        if not a_hwnd or a_hwnd == g_hwnd:
            self._last_error = "투위치 앱 창을 찾지 못했어요. 창이 최소화되어 있지 않은지 확인해 주세요."
            self._last_reason = "enable_failed"
            return {"ok": False, "error": self._last_error}

        with self._lock:
            same_active_game = self._active and self._game_hwnd == g_hwnd
            prev_aspect = self._aspect
            # 처음 활성화 시 1회 원래 위치·최대화 상태 저장 (최소화 -32000 좌표 방지)
            g_was_iconic = self._api.is_iconic(g_hwnd)
            switched_game = False
            if not self._active:
                gr = self._capture_orig_rect_locked(g_hwnd)
                ar = self._capture_orig_rect_locked(a_hwnd)
                self._orig_game = {"hwnd": g_hwnd, "rect": gr, "zoomed": self._api.is_zoomed(g_hwnd)}
                # 전용 창 크기와 위치는 사용자가 직접 조절해요. 극장을 나갈 때도 그 선택을 지켜요.
                self._orig_app = ({"hwnd": a_hwnd, "rect": ar, "zoomed": self._api.is_zoomed(a_hwnd)}
                                  if manage_app else None)
            elif self._game_hwnd and self._game_hwnd != g_hwnd:
                # 다른 게임 창으로 교체 시 이전 게임 창은 최상위 해제 후 복원
                switched_game = True
                self._release_window_locked(self._game_hwnd, self._orig_game)
                self._is_topmost = False
                gr = self._capture_orig_rect_locked(g_hwnd)
                self._orig_game = {"hwnd": g_hwnd, "rect": gr, "zoomed": self._api.is_zoomed(g_hwnd)}
            if g_hwnd in self._pending_release:
                # 아직 못 돌려놓은 창을 다시 도킹해요. 지금 자리가 아니라 그때 적어 둔 원래 자리를 이어받아요.
                # 계산에 실패할 수 있어 복구 목록에서는 도킹이 확정될 때 빼요.
                self._orig_game = self._pending_release[g_hwnd] or self._orig_game
            if not same_active_game:
                self._asked_sizes.clear()
            self._fixed_fit = None

            grow_app = manage_app and maximize_app and not self._api.is_zoomed(a_hwnd)
            if grow_app:
                self._safe_show_window(a_hwnd, SW_MAXIMIZE)
                time.sleep(0.08)

            restore_game = g_was_iconic or self._api.is_zoomed(g_hwnd)
            ready = not restore_game or self._restore_for_fit_locked(
                g_hwnd, g_was_iconic, not same_active_game and g_hwnd not in self._pending_release,
                self._orig_game,
            )

            size_override: tuple[int, int] | None = None
            keep_size = norm_aspect == "native"
            if same_active_game and prev_aspect != "native" and norm_aspect == "native":
                orig_sz = self._orig_game_size_locked(g_hwnd)
                cur_rect = self._api.get_window_rect(g_hwnd)
                cur_sz = (cur_rect[2] - cur_rect[0], cur_rect[3] - cur_rect[1]) if cur_rect is not None else None
                if orig_sz is not None and cur_sz != orig_sz:
                    size_override = orig_sz
                    keep_size = False

            origin = self._api.client_to_screen(a_hwnd)
            calc = self._compute_placement(
                a_hwnd, g_hwnd, parsed_rect, dpr, norm_aspect, size_override=size_override, origin=origin
            ) if ready else None
            if calc is None:
                if not same_active_game:
                    # 대기 직후 첫 요청이 도착할 수도 있어요. 창을 다시 읽어 추측하지 않고
                    # 복원이 끝났거나 원래 최대화를 확인한 때에만 되돌려요.
                    known_zoom = bool(self._orig_game and self._orig_game.get("zoomed"))
                    if restore_game and g_hwnd not in self._pending_release and (ready or known_zoom):
                        self._restore_saved_locked(self._orig_game)
                    if grow_app or switched_game:
                        self._restore_saved_locked(self._orig_app)
                    self._active = False
                    self._game_hwnd = 0
                    self._app_hwnd = 0
                    self._orig_game = None
                    self._orig_app = None
                    self._last_rect = None
                    self._last_frame = None
                    self._fit_watch = None
                    self._sync_state_file_locked()
                self._last_error = ("앱 창 좌표를 계산하지 못했어요." if ready
                                    else "게임 창이 원래 크기로 돌아온 뒤 다시 맞춰 주세요.")
                self._last_reason = "enable_failed"
                return {"ok": False, "error": self._last_error}
            place, target, pads = calc
            self._remember_frame_locked(g_hwnd, a_hwnd, (parsed_rect, dpr), origin)
            final_rect = self._apply_placement(
                g_hwnd,
                place,
                target,
                pads,
                keep_size=keep_size,
                allow_fixed_recenter=(norm_aspect != "native"),
                app_hwnd=a_hwnd,
            )

            self._active = True
            self._pending_release.pop(g_hwnd, None)
            self._game_hwnd = g_hwnd
            self._app_hwnd = a_hwnd
            self._aspect = norm_aspect
            self._last_rect = final_rect
            self._owner_client_id = str(client_id or "").strip()[:80]
            self._last_error = ""
            self._last_reason = "enabled"
            if self._should_be_topmost(a_hwnd, g_hwnd):
                self._set_topmost_locked(g_hwnd, True)
            elif self._is_topmost:
                self._set_topmost_locked(g_hwnd, False)
            self._sync_state_file_locked()
            self._ensure_z_thread_locked(force_restart=True)
            return {"ok": True, **self.status()}

    def update(
        self, rect_css: dict[str, Any], dpr: float = 1.0, aspect: str = "native", client_id: str = ""
    ) -> dict[str, Any]:
        """활성 상태일 때 프레임 좌표에 맞춰 게임 창 위치를 갱신합니다."""
        if not self._is_windows():
            return dict(_NON_WIN_ERR)
        parsed_rect = _parse_rect_css(rect_css)
        if parsed_rect is None:
            return {"ok": False, "error": "올바른 프레임 좌표(rect_css)가 필요해요."}
        norm_aspect = _normalize_aspect(aspect)

        disable_req: tuple[bool, bool, str, str] | None = None
        cid = str(client_id or "").strip()[:80]
        with self._lock:
            if cid and self._owner_client_id and cid != self._owner_client_id:
                return {"ok": True, "ignored": True, "reason": "stale_client"}
            if not self._active:
                return {"ok": True, "skipped": True, **self.status()}
            g_hwnd = self._game_hwnd
            a_hwnd = self._app_hwnd
            if not self._api.is_window(g_hwnd):
                self._last_reason = "game_closed"
                disable_req = (False, True, "game_closed", "게임 창이 닫혀 도킹을 해제했어요.")
            elif not self._api.is_window(a_hwnd):
                self._last_reason = "app_closed"
                disable_req = (True, False, "app_closed", "앱 창이 닫혀 도킹을 해제했어요.")
            elif self._api.is_iconic(g_hwnd):
                return {"ok": True, "skipped": True, **self.status()}
        if disable_req is not None:
            rg, ra, rsn, err_msg = disable_req
            res_dis = self.disable(restore_game=rg, restore_app=ra, reason=rsn, expected_game_hwnd=g_hwnd, client_id=cid)
            if res_dis.get("ignored"):
                return res_dis
            return {"ok": False, "error": err_msg}

        with self._lock:
            if cid and self._owner_client_id and cid != self._owner_client_id:
                return {"ok": True, "ignored": True, "reason": "stale_client"}
            if not self._active:
                return {"ok": True, "skipped": True, **self.status()}
            g_hwnd = self._game_hwnd
            a_hwnd = self._app_hwnd

            size_override: tuple[int, int] | None = None
            keep_size = norm_aspect == "native"
            if self._aspect != "native" and norm_aspect == "native":
                orig_sz = self._orig_game_size_locked(g_hwnd)
                cur_rect = self._api.get_window_rect(g_hwnd)
                cur_sz = (cur_rect[2] - cur_rect[0], cur_rect[3] - cur_rect[1]) if cur_rect is not None else None
                if orig_sz is not None and cur_sz != orig_sz:
                    size_override = orig_sz
                    keep_size = False

            origin = self._api.client_to_screen(a_hwnd)
            calc = self._compute_placement(
                a_hwnd, g_hwnd, parsed_rect, dpr, norm_aspect, size_override=size_override, origin=origin
            )
            if calc is None:
                self._last_error = "앱 창 좌표를 계산하지 못했어요."
                self._last_reason = "enable_failed"
                return {"ok": False, "error": self._last_error}
            place, target, pads = calc
            self._remember_frame_locked(g_hwnd, a_hwnd, (parsed_rect, dpr), origin)
            if not keep_size:
                known = self._known_fixed_place_locked(g_hwnd, place, target, pads)
                if known is not None:
                    place, keep_size = known, True
            x, y, w, h = place
            prev = self._last_rect
            cur_g_rect = self._api.get_window_rect(g_hwnd)
            still_at_prev = True
            if cur_g_rect is not None and prev is not None:
                still_at_prev = (
                    abs(cur_g_rect[0] - prev["x"]) <= 2
                    and abs(cur_g_rect[1] - prev["y"]) <= 2
                    and abs((cur_g_rect[2] - cur_g_rect[0]) - prev["w"]) <= 2
                    and abs((cur_g_rect[3] - cur_g_rect[1]) - prev["h"]) <= 2
                )
            if (
                prev is not None
                and still_at_prev
                and self._aspect == norm_aspect
                and abs(prev["x"] - x) <= 1
                and abs(prev["y"] - y) <= 1
                and abs(prev["w"] - w) <= 1
                and abs(prev["h"] - h) <= 1
            ):
                return {"ok": True, "skipped": True, **self.status()}

            final_rect = self._apply_placement(
                g_hwnd,
                place,
                target,
                pads,
                keep_size=keep_size,
                allow_fixed_recenter=(norm_aspect != "native"),
                app_hwnd=a_hwnd,
            )
            self._aspect = norm_aspect
            self._last_rect = final_rect
            self._last_error = ""
            self._last_reason = "enabled"
            return {"ok": True, "skipped": False, **self.status()}

    def _restore_saved_locked(self, saved: dict[str, Any] | None) -> None:
        if not saved or not self._is_windows():
            return
        hwnd = int(saved.get("hwnd") or 0)
        if not self._api.is_window(hwnd):
            return
        try:
            zoomed = saved.get("zoomed")
            rect = saved.get("normal_rect" if zoomed else "rect")
            if rect is not None:
                # 최대화를 나중에 풀어도 도킹 전 위치와 크기로 돌아가게 해요.
                iconic = self._api.is_iconic(hwnd)
                if not (iconic or self._api.is_zoomed(hwnd)) or self._restore_for_fit_locked(hwnd, iconic):
                    l, t, r, b = rect
                    w = max(100, r - l)
                    h = max(80, b - t)
                    self._move_with_lock(hwnd, 0, l, t, w, h, SWP_NOACTIVATE | SWP_NOZORDER)
            if zoomed:
                self._safe_show_window(hwnd, SW_MAXIMIZE)
        except Exception:
            pass

    def disable(
        self,
        restore_game: bool = True,
        restore_app: bool = True,
        reason: str = "disable",
        client_id: str = "",
        expected_game_hwnd: int = 0,
        expected_app_hwnd: int = 0,
        watcher: threading.Event | None = None,
    ) -> dict[str, Any]:
        """도킹을 해제하고 저장된 원래 창 위치·상태를 복원합니다."""
        if not self._is_windows():
            return dict(_NON_WIN_ERR)
        with self._lock:
            cid = str(client_id or "").strip()[:80]
            if cid and self._owner_client_id and cid != self._owner_client_id:
                return {"ok": True, "ignored": True, "reason": "stale_client"}
            exp = int(expected_game_hwnd or 0)
            if exp and self._game_hwnd != exp:
                return {"ok": True, "ignored": True, "reason": "stale_game"}
            exp_app = int(expected_app_hwnd or 0)
            if (exp_app and self._app_hwnd != exp_app) or (watcher is not None and watcher.is_set()):
                return {"ok": True, "ignored": True, "reason": "stale_app"}  # 그사이 새로 도킹했어요.
            was_active = self._active
            prev_game = self._game_hwnd
            prev_app = self._app_hwnd
            had_topmost = self._is_topmost
            self._active = False
            self._owner_client_id = ""
            if was_active:
                self._last_reason = str(reason or "disable")
            stop_ev = self._stop_event
            self._stop_event = None
            if stop_ev is not None:
                stop_ev.set()
            z_thread = self._z_thread
            self._z_thread = None
            orig_game = self._orig_game
            orig_app = self._orig_app
            self._orig_game = None
            self._orig_app = None
            self._game_hwnd = 0
            self._app_hwnd = 0
            self._last_rect = None
            self._last_frame = None
            self._app_origin = None
            self._is_topmost = False
            self._fixed_fit = None
            self._fit_watch = None
            self._asked_sizes.clear()

        if z_thread is not None and z_thread.is_alive() and z_thread is not threading.current_thread():
            z_thread.join(timeout=1.5)

        with self._lock:
            same_game_reenabled = bool(self._active and prev_game and self._game_hwnd == prev_game)
            same_app_reenabled = bool(self._active and prev_app and self._app_hwnd == prev_app)
            if prev_game and not same_game_reenabled and (was_active or had_topmost):
                self._release_window_locked(prev_game, orig_game if was_active and restore_game else None)
            self._sync_state_file_locked()
            if was_active and restore_app and not same_app_reenabled:
                self._restore_saved_locked(orig_app)
        return {"ok": True, **self.status()}

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active": self._active,
                "game_hwnd": self._game_hwnd,
                "app_hwnd": self._app_hwnd,
                "aspect": self._aspect,
                "last_rect": dict(self._last_rect) if self._last_rect is not None else None,
                "last_reason": self._last_reason,
                "last_error": self._last_error,
            }

    def _ensure_z_thread_locked(self, *, force_restart: bool = False) -> None:
        if (
            not force_restart
            and self._z_thread is not None
            and self._z_thread.is_alive()
            and self._stop_event is not None
            and not self._stop_event.is_set()
        ):
            return
        if self._stop_event is not None:
            self._stop_event.set()
        stop_ev = threading.Event()
        self._stop_event = stop_ev
        self._z_thread = threading.Thread(target=self._zorder_loop, args=(stop_ev,), name="dock-zorder", daemon=True)
        self._z_thread.start()

    def _zorder_loop(self, stop_ev: threading.Event) -> None:
        while not stop_ev.wait(_ZORDER_INTERVAL_SEC):
            with self._lock:
                if stop_ev.is_set() or not self._active:
                    break
                g_hwnd = self._game_hwnd
                a_hwnd = self._app_hwnd
            try:
                if not self._api.is_window(g_hwnd):
                    self.disable(restore_game=False, restore_app=True, reason="game_closed", expected_game_hwnd=g_hwnd, watcher=stop_ev)
                    break
                if not self._api.is_window(a_hwnd):
                    self.disable(
                        restore_game=True,
                        restore_app=False,
                        reason="app_closed",
                        expected_game_hwnd=g_hwnd,
                        expected_app_hwnd=a_hwnd,
                        watcher=stop_ev,
                    )
                    break
                want_top = self._should_be_topmost(a_hwnd, g_hwnd)
                with self._lock:
                    if stop_ev.is_set() or not self._active or self._game_hwnd != g_hwnd or self._app_hwnd != a_hwnd:
                        break
                    self._set_topmost_locked(g_hwnd, want_top)
                    self._follow_app_move_locked(a_hwnd)
                    self._check_fit_locked()
            except Exception:
                pass

    def _follow_app_move_locked(self, app_hwnd: int) -> None:
        """앱 창을 크기 그대로 옮기면 페이지에 resize 가 오지 않아서, 여기서 게임 창을 따라 옮깁니다."""
        frame = self._last_frame
        if frame is None or self._api.is_iconic(app_hwnd):
            return
        origin = self._api.client_to_screen(app_hwnd)
        dpi = self._app_dpi(app_hwnd)
        if origin is None or (origin == self._app_origin and dpi == self._frame_dpi):
            return
        scale = frame[1]
        if dpi and self._frame_dpi:
            scale = scale * dpi / self._frame_dpi  # 배율이 다른 모니터로 옮긴 것이에요.
        left, top, width, height = frame[0]
        rect_css = {"left": left, "top": top, "width": width, "height": height}
        self.update(rect_css, dpr=scale, aspect=self._aspect)

    def _release_icon(self, hicon: int) -> None:
        if hicon:
            try:
                self._api.destroy_icon(hicon)
            except Exception:
                pass

    def _release_closed_icons_locked(self) -> None:
        for key in tuple(self._window_icons):
            if not self._icons_closed:
                try:
                    if self._api.is_window(key[0]):
                        continue
                except Exception:
                    continue
            self._release_icon(self._window_icons.pop(key))

    def _schedule_icon_check_locked(self, hwnd: int, *, last: bool = False) -> None:
        """늦게 읽은 탭 그림이 작업 표시줄 아이콘을 덮었는지 두 번만 확인해요."""
        get_icon = getattr(self._api, "get_icon", None)
        if not callable(get_icon):
            return

        def check() -> None:
            with self._icon_apply_lock:
                if self._icons_closed or self._icon_checks.get(hwnd) is not timer:
                    return
                del self._icon_checks[hwnd]
                self._release_closed_icons_locked()
                if not any(window == hwnd for window, _ in self._window_icons):
                    return
                for kind in (ICON_BIG, ICON_SMALL):
                    wanted = self._window_icons.get((hwnd, kind))
                    if not wanted:
                        continue
                    try:
                        actual = get_icon(hwnd, kind)
                        if actual is not None and actual != wanted:
                            self._api.send_set_icon(hwnd, kind, wanted)
                    except OSError:
                        continue
                if not last:
                    self._schedule_icon_check_locked(hwnd, last=True)

        previous = self._icon_checks.get(hwnd)
        if previous is not None:
            previous.cancel()
        timer = threading.Timer(3.0 if last else 1.0, check)
        timer.daemon = True
        self._icon_checks[hwnd] = timer
        timer.start()

    def apply_window_theme(
        self,
        theme: str,
        app_title: str = brand.SHORT,
        dark: bool = True,
        caption_hex: str = "",
        text_hex: str = "",
        border_hex: str = "",
        icon_provider: Any = None,
    ) -> bool:
        """Windows 11(및 일부 Windows 10) 앱 창의 제목표시줄 색상과 네이티브 DPI 아이콘을 동기화합니다."""
        _ = theme
        if not self._is_windows():
            return False
        title_hint = str(app_title or brand.SHORT).strip()[:120] or brand.SHORT
        with self._lock:
            active_app = int(self._app_hwnd or 0) if self._active else 0
        hwnd: int | None = None
        if active_app and self._api.is_window(active_app):
            hwnd = active_app
        else:
            hwnd = self.find_app_window(title_hint=title_hint)
        if not hwnd:
            return False
        applied = False
        setter = getattr(self._api, "set_dwm_attribute", None)
        if callable(setter):
            try:
                if setter(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1 if dark else 0, unsigned=False):
                    applied = True
            except Exception:
                pass
            if caption_hex:
                try:
                    if setter(hwnd, DWMWA_CAPTION_COLOR, _hex_to_colorref(caption_hex), unsigned=True):
                        applied = True
                except Exception:
                    pass
            if text_hex:
                try:
                    if setter(hwnd, DWMWA_TEXT_COLOR, _hex_to_colorref(text_hex), unsigned=True):
                        applied = True
                except Exception:
                    pass
            if border_hex:
                try:
                    if setter(hwnd, DWMWA_BORDER_COLOR, _hex_to_colorref(border_hex), unsigned=True):
                        applied = True
                except Exception:
                    pass
        if callable(icon_provider):
            create_fn = getattr(self._api, "create_icon_from_png", None)
            send_fn = getattr(self._api, "send_set_icon", None)
            get_dpi_fn = getattr(self._api, "get_dpi_for_window", None)
            if callable(create_fn) and callable(send_fn):
                try:
                    dpi = int(get_dpi_fn(hwnd) or 96) if callable(get_dpi_fn) else 96
                except Exception:
                    dpi = 96
                big_sz, small_sz = _icon_sizes_for_dpi(dpi)
                with self._icon_apply_lock:
                    if self._icons_closed:
                        return applied
                    self._release_closed_icons_locked()
                    for icon_type, sz in ((ICON_BIG, big_sz), (ICON_SMALL, small_sz)):
                        retired = 0
                        try:
                            png_data = icon_provider(sz)
                            if not png_data:
                                continue
                            new_hicon = int(create_fn(png_data, sz, sz) or 0)
                            if not new_hicon:
                                continue
                            retired = new_hicon
                            if send_fn(hwnd, icon_type, new_hicon):
                                key = hwnd, icon_type
                                old_hicon = self._window_icons.get(key, 0)
                                self._window_icons[key] = new_hicon
                                retired = old_hicon if old_hicon != new_hicon else 0
                                applied = True
                        except Exception:
                            pass
                        finally:
                            self._release_icon(retired)
                    self._schedule_icon_check_locked(hwnd)
        return applied

    def shutdown(self) -> None:
        try:
            self.disable()
        except Exception:
            pass
        with self._icon_apply_lock:
            self._icons_closed = True
            for timer in self._icon_checks.values():
                timer.cancel()
            self._icon_checks.clear()
            self._release_closed_icons_locked()
