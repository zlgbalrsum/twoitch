"""Windows 창 목록 조회, 클라이언트 영역 캡처, 프레임 변화량 계산."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import math
import os
import threading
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
DWMWA_CLOAKED = 14
GA_ROOT = 2
_OCCLUSION_POINTS = ((0.5, 0.5), (0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75))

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
_dwmapi: Any = None
_thread_local = threading.local()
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
    u.WindowFromPoint.argtypes = [_POINT]
    u.WindowFromPoint.restype = wintypes.HWND
    u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    u.GetAncestor.restype = wintypes.HWND

    _user32 = u
    return u


def _get_dwmapi() -> Any:
    global _dwmapi
    if _dwmapi is not None:
        return _dwmapi
    if os.name != "nt":
        return None
    try:
        d = ctypes.WinDLL("dwmapi", use_last_error=True)
        d.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        d.DwmGetWindowAttribute.restype = ctypes.c_long
        _dwmapi = d
        return d
    except Exception:
        return None


def _is_window_cloaked(hwnd: int) -> bool:
    d = _get_dwmapi()
    if d is None or not hwnd:
        return False
    try:
        cloaked = wintypes.DWORD(0)
        hr = d.DwmGetWindowAttribute(int(hwnd), DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return int(hr) == 0 and int(cloaked.value) != 0
    except Exception:
        return False


def _is_window_fully_occluded(u: Any, hwnd: int, left: int, top: int, right: int, bottom: int) -> bool:
    """중앙 및 4사분면 5점이 모두 다른 PID 창에 가려져 있으면 True를 반환합니다."""
    cw = right - left
    ch = bottom - top
    if cw <= 0 or ch <= 0:
        return False
    try:
        tpid = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(int(hwnd), ctypes.byref(tpid))
        target_pid = int(tpid.value)
        if target_pid == 0:
            return False
        for fx, fy in _OCCLUSION_POINTS:
            px = max(left, min(right - 1, int(round(left + cw * fx))))
            py = max(top, min(bottom - 1, int(round(top + ch * fy))))
            hit = int(u.WindowFromPoint(_POINT(px, py)) or 0)
            if not hit:
                return False
            root = int(u.GetAncestor(hit, GA_ROOT) or 0) or hit
            if hit == hwnd or root == hwnd:
                return False
            hpid = wintypes.DWORD(0)
            u.GetWindowThreadProcessId(root, ctypes.byref(hpid))
            if int(hpid.value) == 0 or int(hpid.value) == target_pid:
                return False
        return True
    except Exception:
        return False


def _get_thread_mss() -> Any:
    factory = getattr(mss, "MSS", None) or mss.mss  # mss.mss 는 없어질 이름이에요.
    sct = getattr(_thread_local, "sct", None)
    if sct is not None and getattr(_thread_local, "sct_factory", None) is factory:
        return sct
    if sct is not None:
        _reset_thread_mss()
    sct = factory()
    _thread_local.sct = sct
    _thread_local.sct_factory = factory
    return sct


def _reset_thread_mss() -> None:
    sct = getattr(_thread_local, "sct", None)
    _thread_local.sct = None
    _thread_local.sct_factory = None
    if sct is not None:
        close_fn = getattr(sct, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except Exception:
                pass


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
        if not u.IsWindow(h_int) or not u.IsWindowVisible(h_int) or u.IsIconic(h_int) or _is_window_cloaked(h_int):
            return None
        rect = _RECT()
        if not u.GetClientRect(h_int, ctypes.byref(rect)):
            return None
        pt_tl = _POINT(int(rect.left), int(rect.top))
        pt_br = _POINT(int(rect.right), int(rect.bottom))
        if not u.ClientToScreen(h_int, ctypes.byref(pt_tl)) or not u.ClientToScreen(h_int, ctypes.byref(pt_br)):
            return None
        left, top = int(pt_tl.x), int(pt_tl.y)
        right, bottom = int(pt_br.x), int(pt_br.y)
        w = right - left
        h = bottom - top
        if w <= 0 or h <= 0:
            return None

        try:
            sct = _get_thread_mss()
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

            if _is_window_fully_occluded(u, h_int, c_left, c_top, c_right, c_bottom):
                return None

            shot = sct.grab({"left": c_left, "top": c_top, "width": cw, "height": ch})
            if isinstance(getattr(shot, "bgra", None), (bytes, bytearray, memoryview)):
                # BGRX→RGB 변환 자체가 새 메모리에 복사하므로 따로 copy()하지 않습니다.
                img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
            else:
                img = Image.frombytes("RGB", shot.size, shot.rgb)
        except Exception:
            _reset_thread_mss()
            return None

        mw = max(64, int(max_width or 1280))
        if img.width > mw:
            nh = max(1, round(img.height * (mw / img.width)))
            img = img.resize((mw, nh), Image.Resampling.LANCZOS, reducing_gap=1.0)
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


_CELL = 8, 6  # 64x36 서명을 8x6 칸으로 나눌 때 한 칸의 가로·세로 점 수
_MAX_BRIGHTNESS_SHIFT = 16.0  # 이보다 크게 밝아지거나 어두워지면 진짜 장면 전환으로 봅니다.
_UPPER_CELL_WEIGHT = 0.5
FLAT_STD_LIMIT = 3.0  # 밝기가 이보다 고르면 한 가지 색만 찍힌 화면으로 봅니다.
_DIALOGUE_CELL_WEIGHT = 2.0


def scene_change(a: Any, b: Any) -> float:
    """새로 말을 걸 만큼 화면이 달라졌는지 재는 값(민감도 설정과 같은 눈금)을 반환합니다.

    화면 전체가 고르게 밝아진 만큼은 빼고, 평균과 함께 많이 바뀐 칸도 봅니다. 아래쪽 1/3 은 대사창일 때가 많아
    더 크게 칩니다. 깜빡이는 커서 하나에 반응하지 않게 가장 많이 바뀐 칸이 아니라 두 번째 칸을 씁니다.
    """
    if a is None or b is None:
        return 255.0
    seq_a = a.ravel().tolist() if hasattr(a, "ravel") else a
    seq_b = b.ravel().tolist() if hasattr(b, "ravel") else b
    if len(seq_a) != 64 * 36 or len(seq_b) != 64 * 36:
        return mean_diff(a, b)
    diffs = [float(x) - float(y) for x, y in zip(seq_a, seq_b)]
    shift = max(-_MAX_BRIGHTNESS_SHIFT, min(_MAX_BRIGHTNESS_SHIFT, sorted(diffs)[len(diffs) // 2]))
    cell_w, cell_h = _CELL
    cells: list[float] = [0.0] * 48
    for i, value in enumerate(diffs):
        cells[(i // 64 // cell_h) * 8 + (i % 64) // cell_w] += abs(value - shift)
    cells = [total / (cell_w * cell_h) for total in cells]
    upper, lower = sorted(cells[:32]), sorted(cells[32:])
    return max(sum(cells) / len(cells), upper[-2] * _UPPER_CELL_WEIGHT, lower[-2] * _DIALOGUE_CELL_WEIGHT)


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


def is_dark(a: Any) -> bool:
    """단색 화면이 검은 쪽인지 봅니다 (안내 글을 고르는 데만 써요)."""
    seq = a.ravel().tolist() if hasattr(a, "ravel") else a
    return len(seq) > 0 and sum(float(x) for x in seq) / len(seq) < 16.0


def encode_jpeg(img: Image.Image, quality: int = 76) -> bytes:
    """PIL.Image를 JPEG 바이트로 인코딩합니다."""
    q = max(20, min(95, int(quality or 76)))
    buf = io.BytesIO()
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    rgb.save(buf, format="JPEG", quality=q, optimize=True)
    return buf.getvalue()
