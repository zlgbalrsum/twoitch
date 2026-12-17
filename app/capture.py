"""Windows 창 목록 조회, 클라이언트 영역 캡처, 프레임 변화량 계산."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import math
import os
from typing import Any

from PIL import Image

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None  # type: ignore[assignment]

try:
    import mss
except ImportError:  # pragma: no cover
    mss = None  # type: ignore[assignment]

MIN_WINDOW_W = 200
MIN_WINDOW_H = 150

_EXCLUDED_TITLES = {
    "Program Manager",
    "Windows Input Experience",
    "Microsoft Text Input Application",
    "Default IME",
    "MSCTFIME UI",
    "NVIDIA GeForce Overlay",
    "PopupHost",
}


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


_user32: Any = None
_ENUM_CALLBACK = (
    ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if os.name == "nt" else None
)


def _get_user32() -> Any:
    global _user32
    if _user32 is not None:
        return _user32
    if os.name != "nt":
        raise RuntimeError("Windows 창 캡처는 Windows 환경에서만 지원됩니다.")
    u = ctypes.WinDLL("user32", use_last_error=True)

    # DPI-awareness (Per-Monitor V2 = -4)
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
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    u.GetWindowTextLengthW.restype = ctypes.c_int
    u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowTextW.restype = ctypes.c_int
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    u.GetClientRect.restype = wintypes.BOOL
    u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(_POINT)]
    u.ClientToScreen.restype = wintypes.BOOL
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowThreadProcessId.restype = wintypes.DWORD
    u.GetWindowPlacement.argtypes = [wintypes.HWND, ctypes.POINTER(_WINDOWPLACEMENT)]
    u.GetWindowPlacement.restype = wintypes.BOOL
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.restype = ctypes.c_int

    _user32 = u
    return u


def _read_title(u: Any, hwnd: int) -> str:
    ln = u.GetWindowTextLengthW(hwnd)
    if ln <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(ln + 1)
    u.GetWindowTextW(hwnd, buf, ln + 1)
    return buf.value.strip()


def _read_class(u: Any, hwnd: int) -> str:
    buf = ctypes.create_unicode_buffer(128)
    ln = u.GetClassNameW(hwnd, buf, 128)
    return buf.value[:ln] if ln > 0 else ""


def is_window_valid(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    u = _get_user32()
    return bool(u.IsWindow(int(hwnd)))


def is_window_minimized(hwnd: int) -> bool:
    if os.name != "nt" or not hwnd:
        return False
    u = _get_user32()
    return bool(u.IsIconic(int(hwnd)))


def get_window_title(hwnd: int) -> str:
    if os.name != "nt" or not hwnd:
        return ""
    u = _get_user32()
    if not u.IsWindow(int(hwnd)):
        return ""
    return _read_title(u, int(hwnd))


def list_windows() -> list[dict[str, Any]]:
    """보이는 PC 창 목록을 반환합니다 (클라이언트 200x150 이상, 시스템 쉘 제외)."""
    if os.name != "nt":
        return []
    u = _get_user32()
    my_pid = os.getpid()
    results: list[dict[str, Any]] = []

    def _cb(hwnd: int, _lparam: int) -> bool:
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            title = _read_title(u, hwnd)
            if not title or title in _EXCLUDED_TITLES:
                return True
            cls = _read_class(u, hwnd)
            if cls in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd", "Windows.UI.Core.CoreWindow"):
                return True

            pid = wintypes.DWORD(0)
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == my_pid:
                return True

            minimized = bool(u.IsIconic(hwnd))
            rect = _RECT()
            u.GetClientRect(hwnd, ctypes.byref(rect))
            w = int(rect.right - rect.left)
            h = int(rect.bottom - rect.top)
            if minimized:
                wp = _WINDOWPLACEMENT()
                wp.length = ctypes.sizeof(_WINDOWPLACEMENT)
                if u.GetWindowPlacement(hwnd, ctypes.byref(wp)):
                    nw = int(wp.rcNormalPosition.right - wp.rcNormalPosition.left)
                    nh = int(wp.rcNormalPosition.bottom - wp.rcNormalPosition.top)
                    if nw < MIN_WINDOW_W or nh < MIN_WINDOW_H:
                        return True
                    w, h = nw, nh
                else:
                    return True
            elif w < MIN_WINDOW_W or h < MIN_WINDOW_H:
                return True

            results.append(
                {
                    "hwnd": int(hwnd),
                    "title": title,
                    "width": w,
                    "height": h,
                    "minimized": minimized,
                }
            )
        except Exception:
            pass
        return True

    cb = _ENUM_CALLBACK(_cb)
    u.EnumWindows(cb, 0)
    return results


def capture_window_pil(hwnd: int, max_width: int = 1280) -> tuple[Image.Image, dict[str, Any]] | None:
    """대상 창의 클라이언트 영역을 캡처해 (RGB PIL.Image, 메타 딕셔너리)로 반환합니다."""
    if os.name != "nt" or mss is None or not hwnd:
        return None
    try:
        u = _get_user32()
        h_int = int(hwnd)
        if not u.IsWindow(h_int) or u.IsIconic(h_int):
            return None
        rect = _RECT()
        if not u.GetClientRect(h_int, ctypes.byref(rect)):
            return None
        w = int(rect.right - rect.left)
        h = int(rect.bottom - rect.top)
        if w <= 0 or h <= 0:
            return None
        pt = _POINT(0, 0)
        if not u.ClientToScreen(h_int, ctypes.byref(pt)):
            return None
        left, top = int(pt.x), int(pt.y)
        right, bottom = left + w, top + h

        with mss.mss() as sct:
            virt = sct.monitors[0]
            v_left = int(virt["left"])
            v_top = int(virt["top"])
            v_right = v_left + int(virt["width"])
            v_bottom = v_top + int(virt["height"])

            c_left = max(left, v_left)
            c_top = max(top, v_top)
            c_right = min(right, v_right)
            c_bottom = min(bottom, v_bottom)
            cw = c_right - c_left
            ch = c_bottom - c_top
            if cw < 16 or ch < 16:
                return None

            shot = sct.grab({"left": c_left, "top": c_top, "width": cw, "height": ch})
            img = Image.frombytes("RGB", shot.size, shot.rgb)

        mw = max(64, int(max_width or 1280))
        if img.width > mw:
            nh = max(1, round(img.height * (mw / img.width)))
            img = img.resize((mw, nh), Image.Resampling.LANCZOS)
        meta: dict[str, Any] = {
            "hwnd": h_int,
            "width": int(img.width),
            "height": int(img.height),
            "orig_width": int(cw),
            "orig_height": int(ch),
            "client_width": int(w),
            "client_height": int(h),
            "rect": (c_left, c_top, c_right, c_bottom),
            "client_rect": (left, top, right, bottom),
            "scale": round(img.width / cw, 6) if cw > 0 else 1.0,
        }
        return img, meta
    except Exception:
        return None


def capture_client_rgb(hwnd: int, max_width: int = 960) -> Image.Image | None:
    """대상 창의 클라이언트 영역을 캡처해 비율 유지 RGB PIL.Image로 반환합니다."""
    mw = max(64, int(max_width or 960))
    res = capture_window_pil(hwnd, max_width=mw)
    return res[0] if res is not None else None


def frame_signature(img: Image.Image) -> Any:
    """변화량 비교용 64x36 그레이스케일 시그니처를 반환합니다."""
    small = img.convert("L").resize((64, 36), Image.Resampling.BILINEAR)
    if np is not None:
        return np.asarray(small, dtype=np.float32)
    return tuple(small.tobytes())


def mean_diff(a: Any, b: Any) -> float:
    """두 프레임 시그니처의 평균 절대 차이(0~255)를 반환합니다."""
    if np is not None and isinstance(a, np.ndarray) and isinstance(b, np.ndarray):
        if a.shape != b.shape or a.size == 0:
            return 255.0
        return float(np.mean(np.abs(a - b)))
    if a is None or b is None:
        return 255.0
    seq_a = a.ravel().tolist() if hasattr(a, "ravel") else a
    seq_b = b.ravel().tolist() if hasattr(b, "ravel") else b
    if len(seq_a) == 0 or len(seq_a) != len(seq_b):
        return 255.0
    return sum(abs(float(x) - float(y)) for x, y in zip(seq_a, seq_b)) / len(seq_a)


def frame_std(a: Any) -> float:
    """프레임 시그니처의 밝기 표준편차를 반환합니다 (단색 화면 판별)."""
    if np is not None and isinstance(a, np.ndarray):
        if a.size == 0:
            return 0.0
        return float(np.std(a))
    if a is None:
        return 0.0
    seq = a.ravel().tolist() if hasattr(a, "ravel") else a
    if len(seq) == 0:
        return 0.0
    mean = sum(float(x) for x in seq) / len(seq)
    var = sum((float(x) - mean) ** 2 for x in seq) / len(seq)
    return math.sqrt(var)


def encode_jpeg(img: Image.Image, quality: int = 76) -> bytes:
    """PIL.Image를 JPEG 바이트로 인코딩합니다."""
    q = max(20, min(95, int(quality or 76)))
    buf = io.BytesIO()
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    rgb.save(buf, format="JPEG", quality=q, optimize=True)
    return buf.getvalue()
