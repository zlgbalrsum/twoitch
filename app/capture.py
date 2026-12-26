"""Windows 창 목록 조회, 클라이언트 영역 캡처, 프레임 변화량 계산."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import math
import os
import threading
import time
from types import ModuleType
from typing import Any, Callable

from PIL import Image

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


def get_window_owner(hwnd: int) -> tuple[int, int]:
    """창 번호가 재사용됐는지 확인할 스레드와 프로세스 번호를 읽어요."""
    if not hwnd or os.name != "nt":
        return 0, 0
    pid = wintypes.DWORD(0)
    tid = _get_user32().GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
    return int(tid), int(pid.value)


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


# ---- 찍는 방식 --------------------------------------------------------------------
# "screen" 은 창이 있는 화면 자리를, "window" 는 그 창만(app/capture_wgc.py) 찍습니다. 고르는 일은 features/capture.py 가 합니다.

METHODS = ("screen", "window")
_INFO_SEC = 5.0

_CLOSED = {"open": False, "failed": False, "border": False, "hdr": False}

_method = "screen"
_window_mod: ModuleType | None = None
_window_lock = threading.Lock()  # 고른 방식과 아래 네 값을 지킵니다. 쥔 채로 찍거나 엔진을 부르지 않습니다.
_window_round = 0  # 닫을 때마다 늘어, 닫는 사이에 찍던 것을 알아봅니다.
_window_told = 0  # 「창만」이 안 된다고 이미 알린 창
_window_seen = (0, 0.0)  # 테두리 · HDR 을 마지막으로 물어본 창과 시각
_window_info: dict[str, Any] = dict(_CLOSED)
_window_missed = False  # 마지막 「창만」 한 장이 실패했는가. 세션을 닫아도 남아, 방금 찍은 쪽이 까닭을 말할 수 있습니다.
on_window_failed: Callable[[], None] | None = None  # 창이 떠 있는데 「창만」으로 못 찍은 첫 순간에 창마다 한 번 불립니다.

keep_open: Callable[[], bool] = lambda: True  # 찍은 뒤에도 세션을 열어 둘지. 보는 중이 아니면 False 입니다.


def _load_window_mod() -> ModuleType | None:
    """「창만」 부품은 고른 사람만 불러옵니다. 파일이 없거나 깨졌으면 None 입니다."""
    global _window_mod
    if _window_mod is None:
        try:
            from . import capture_wgc
        except Exception:
            return None
        _window_mod = capture_wgc
    return _window_mod


def window_support() -> dict[str, Any]:
    """「창만」을 쓸 수 있는지와, 못 쓰면 까닭."""
    mod = _load_window_mod()
    if mod is None:
        return {"available": False, "reason": "창만 찍기 파일(app/capture_wgc.py)이 없어요"}
    status = mod.status()
    return {"available": bool(status["available"]), "reason": str(status["reason"] or "")}


def get_method() -> str:
    return _method


def set_method(name: str) -> None:
    global _method, _window_told, _window_missed
    name = name if name in METHODS else "screen"
    with _window_lock:
        if name == _method:
            return
        _method = name
        _window_told = 0
        _window_missed = False
        if _reset_window_locked():
            _close_soon()


def window_info() -> dict[str, Any]:
    """open: 찍기 세션을 열었는가 · failed: 창이 떠 있는데 못 찍고 있는가 · border: 노란 테두리를 못 껐는가 · hdr."""
    return dict(_window_info)


def close_window_shots() -> None:
    """찍기 세션을 닫습니다. 윈도우를 기다릴 수 있어 따로 도는 스레드에 맡기고 바로 돌아옵니다."""
    with _window_lock:
        if _reset_window_locked():
            _close_soon()


def _reset_window_locked() -> bool:
    global _window_info, _window_seen, _window_round, _window_told
    global _watched, _shown_part, _small_regions
    was_open = bool(_window_info["open"])
    _window_info = dict(_CLOSED)
    _window_seen = (0, 0.0)
    _window_round += 1
    _window_told = 0
    _watched, _shown_part, _small_regions = (_watched[0], {}), _FULL, ()
    return was_open


def _close_soon() -> None:
    if _window_mod is not None:
        # 새 촬영보다 먼저 같은 대기열에 닫기를 넣고, 장치 응답은 기다리지 않아요.
        getattr(_window_mod, "queue_close", _window_mod.close)()


def blank_tip() -> str:
    """검은 화면 안내 뒤에 붙일 말. 이미 「창만」이면 빈 글입니다."""
    return "" if _method == "window" else " 그래도 같으면 「찍는 방식」을 「창만」으로 바꿔 보세요."


def window_failed_text() -> str:
    """그림을 못 받은 바로 뒤에 묻습니다. 「창만」이 안 돼서였으면 보일 말, 아니면 빈 글입니다."""
    return "창만 찍지 못해서 화면을 보내지 않고 있어요" if _method == "window" and _window_missed else ""


def _set_window_info(started: int, seen: tuple[int, float] | None = None, told: int = 0, **values: bool) -> bool:
    """찍기를 시작한 뒤로 닫지 않았을 때만 상태를 적습니다. told 를 주면 그 창을 처음 알리는 때만 True 입니다."""
    global _window_info, _window_seen, _window_told
    with _window_lock:
        if started != _window_round:
            return False
        _window_info = {**_window_info, **values}
        if seen is not None:
            _window_seen = seen
        if told:
            first, _window_told = _window_told != told, told
            return first
        return True


def capture_window_pil(hwnd: int, max_width: int = 1280) -> tuple[Image.Image, dict[str, Any]] | None:
    """대상 창의 안쪽을 고른 방식으로 찍어 (RGB PIL.Image, 메타 딕셔너리)로 반환합니다.

    「창만」이 안 되면 None 입니다. 화면 자리로 대신 찍으면 위에 겹친 다른 창이 AI 로 나가므로 절대 넘어가지 않습니다.
    최소화처럼 어느 방식으로도 못 찍는 때와, 이미 멈춘 뒤에는 알리지 않습니다.
    """
    global _window_missed
    with _window_lock:
        started, method = _window_round, _method
    if method != "window":
        shot = _capture_screen_pil(hwnd, max_width)
        # 찍는 사이에 「창만」으로 바꿨으면 겹친 창이 든 이 한 장도 버립니다.
        with _window_lock:
            return _note_part(shot) if started == _window_round and _method == method else None
    mod = _load_window_mod()
    shot, tried = None, mod is None
    if mod is not None and _set_window_info(started, open=True):  # 그림이 안 나와도 세션은 열렸을 수 있습니다.
        shot, tried = mod.capture_window_pil(hwnd, max_width), True
    failed = shot is None and tried and _is_window_showing(hwnd)
    with _window_lock:
        if started == _window_round:
            _window_missed = failed
    if shot is not None:
        now = time.monotonic()
        if _window_info["failed"] or _window_seen[0] != hwnd or now - _window_seen[1] >= _INFO_SEC:
            mine = next((s for s in mod.status()["sessions"] if s["hwnd"] == int(hwnd)), None)
            border = mine is not None and not mine["border_off"]
            hdr = mine is not None and bool(mine["hdr"])
            seen = (hwnd, now) if mine is not None else (0, 0.0)
            _set_window_info(started, seen, failed=False, border=border, hdr=hdr)
    else:
        tell = failed and keep_open()
        first = _set_window_info(started, (0, 0.0), int(hwnd) if tell else 0, failed=failed, border=False, hdr=False)
        if tell and first and on_window_failed is not None:
            on_window_failed()
    keep = keep_open()
    with _window_lock:
        if started != _window_round:
            if tried and mod is not None and not _window_info["open"]:
                _close_soon()
            return None
        if not keep and _reset_window_locked():
            _close_soon()
        return _note_part(shot)


def _is_window_showing(hwnd: int) -> bool:
    """창이 닫히거나 접히거나 숨지 않고 떠 있는가. 화면은 찍지 않습니다."""
    if os.name != "nt" or not hwnd:
        return False
    try:
        u = _get_user32()
        h_int = int(hwnd)
        return bool(u.IsWindow(h_int) and u.IsWindowVisible(h_int) and not u.IsIconic(h_int) and not _is_window_cloaked(h_int))
    except Exception:
        return False


def _capture_screen_pil(hwnd: int, max_width: int = 1280) -> tuple[Image.Image, dict[str, Any]] | None:
    """창이 있는 화면 자리를 찍습니다. 위에 겹친 창도 같이 찍힙니다."""
    if os.name != "nt" or mss is None or not hwnd:
        return None
    try:
        u = _get_user32()
        h_int = int(hwnd)
        if not _is_window_showing(h_int):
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


# ---- 작은 곳만 견주기 --------------------------------------------------------------
# 네모는 창 안쪽 크기에 대한 비율 (x, y, w, h) 입니다. 고르는 일은 features/roi.py 가 합니다.

Region = tuple[float, float, float, float]
_FULL = (0.0, 0.0, 1.0, 1.0)
_SPOT_MAX = 24, 12  # 네모 하나를 줄여 담는 가장 큰 가로 · 세로 점 수
_SPOT_MIN_PX = 3.5  # 대리 플레이가 320 으로 줄여 찍은 그림처럼 이보다 얇으면, 같은 화면도 크게 찍은 것과 달라 보입니다.
_SPOT_SKIP = 0.03  # 가장 많이 바뀐 이만큼의 점은 빼서, 대사 칸의 깜빡이는 화살표 하나에 흔들리지 않게 합니다.

# 볼 네모들과, 네모마다 처음 찍힌 모습. 함께 바뀌어야 해서 한 번에 갈아 끼웁니다.
_watched: tuple[tuple[Region, ...], dict[Region, bytes]] = ((), {})
_shown_part: Region = _FULL  # 마지막으로 찍은 그림이 창 안쪽의 어디인가. 창이 화면 밖으로 나가면 줄어듭니다.
_small_regions: tuple[int, ...] = ()


class _RegionSignature(tuple):
    """화면 전체 서명에 네모별 작은 서명을 덧붙인 것. 네모가 없으면 쓰지 않습니다."""

    spots: dict[Region, bytes | None]  # None 은 그 그림에서 볼 수 없던 네모


def set_regions(regions: Any) -> None:
    global _watched, _small_regions
    rects = tuple(dict.fromkeys(tuple(float(v) for v in rect) for rect in regions))
    with _window_lock:
        kept, first = _watched
        if rects != kept:
            _watched = rects, {rect: first[rect] for rect in rects if rect in first}
            _small_regions = ()


def shown_part() -> Region:
    return _shown_part


def small_regions() -> tuple[int, ...]:
    """화면을 줄여 찍은 뒤에도 따로 견주기에 너무 작은 네모 번호예요."""
    return _small_regions


def _note_part(shot: tuple[Image.Image, dict[str, Any]] | None) -> tuple[Image.Image, dict[str, Any]] | None:
    """찍힌 그림이 창 안쪽의 어디인지 그림에 적어 둡니다. 창이 화면 밖으로 나가도 네모가 제자리를 보게 합니다."""
    global _shown_part
    if shot is not None:
        img, meta = shot
        part = _FULL
        if meta.get("rect") and meta.get("client_rect") and meta["rect"] != meta["client_rect"]:
            left, top, right, bottom = meta["client_rect"]
            x0, y0, x1, y1 = meta["rect"]
            width, height = max(1, right - left), max(1, bottom - top)
            part = ((x0 - left) / width, (y0 - top) / height, (x1 - x0) / width, (y1 - y0) / height)
        img.info["part"] = part
        _shown_part = part
    return shot


def _spot(img: Image.Image, rect: Region) -> bytes | None:
    """네모 안을 줄인 RGB 점들. 네모가 그림 밖으로 나가 있거나 너무 작게 찍혔으면 None 입니다."""
    px, py, pw, ph = img.info.get("part") or _FULL
    x, y, w, h = rect
    left, top = (x - px) / pw * img.width, (y - py) / ph * img.height
    right, bottom = left + w / pw * img.width, top + h / ph * img.height
    if left < -1 or top < -1 or right > img.width + 1 or bottom > img.height + 1:
        return None
    if right - left < _SPOT_MIN_PX or bottom - top < _SPOT_MIN_PX:
        return None
    box = (max(0.0, left), max(0.0, top), min(float(img.width), right), min(float(img.height), bottom))
    # 점 수를 네모 크기로만 정해, 크기를 달리 찍은 그림끼리도 견줄 수 있게 합니다.
    size = tuple(max(2, min(most, round(part * per))) for part, per, most in zip((w, h), (160, 90), _SPOT_MAX))
    rgb = img if img.mode == "RGB" else img.convert("RGB")
    return rgb.resize(size, Image.Resampling.BILINEAR, box=box).tobytes()


def keep_unseen_spots(new: Any, before: Any) -> None:
    """AI 에게 보낸 화면(new)에서 안 보인 네모에, 바로 앞에 보낸 화면의 모습을 이어 적습니다. AI 가 마지막으로 본 모습입니다.

    before 는 앞서 보낸 화면들(오래된 것부터)입니다. 거기서 아직 모르던 네모는 이번에 보낸 모습으로 채웁니다.
    """
    spots = getattr(new, "spots", {})
    seen = getattr(before[-1], "spots", {}) if before else {}
    for rect, spot in spots.items():
        if spot is None:
            spots[rect] = seen.get(rect)
    for old in before:
        for rect, spot in getattr(old, "spots", {}).items():
            if spot is None:
                old.spots[rect] = spots.get(rect)


def _spots_change(new: Any, old: Any, shift: float = 0.0, sent: bool = False) -> float:
    """가장 많이 바뀐 네모의 평균 변화(0~255). 화면 전체가 고르게 밝아진 만큼(shift)까지는 바뀐 것으로 치지 않습니다.

    체력 막대처럼 배경 위에 덧그린 것은 배경만 밝아질 때 그대로라서, 그대로인 점도 배경만큼 밝아진 점도 0 으로 봅니다.
    체력 막대는 밝기가 같은 초록에서 빨강으로도 바뀌어서 색도 봅니다. 회색만 있는 곳에서는 화면 전체와 눈금이 같습니다.
    네모를 그리기 전에 찍은 화면에는 네모 서명이 없으니, 그때는 네모를 그린 뒤 처음 찍힌 모습과 견줍니다.
    old 가 AI 에게 보낸 화면(sent)이면 그 네모가 화면 밖이었을 때도 그렇게 합니다. 안 그러면 그사이의 변화를 놓칩니다.
    """
    spots = getattr(new, "spots", None)
    if not spots:
        return 0.0
    before, first = getattr(old, "spots", {}), _watched[1]
    most = 0.0
    low, high = min(0.0, shift), max(0.0, shift)
    for rect, now in spots.items():
        was = before.get(rect)
        if was is None and (sent or rect not in before):
            was = first.get(rect)
        if now is None or was is None or was == now:
            continue
        gaps = [max(a - b - high, low - (a - b), 0.0) for a, b in zip(now, was)]
        points = sorted(map(max, gaps[0::3], gaps[1::3], gaps[2::3]))
        most = max(most, sum(points[: len(points) - int(len(points) * _SPOT_SKIP)]) / len(points))
    return most


def frame_signature(img: Image.Image) -> Any:
    """변화량 비교용 64x36 그레이스케일 시그니처를 반환합니다. 고른 네모가 있으면 네모별 작은 서명도 함께 담습니다."""
    small = img.convert("L").resize((64, 36), Image.Resampling.BILINEAR)
    whole = tuple(small.tobytes())
    rects, first = _watched
    if not rects:
        return whole
    sig = _RegionSignature(whole)
    sig.spots = {rect: _spot(img, rect) for rect in rects}
    global _small_regions
    _, _, pw, ph = img.info.get("part") or _FULL
    if first is _watched[1] and pw > 0 and ph > 0:
        _small_regions = tuple(i for i, r in enumerate(rects, 1) if
                               min(r[2] * img.width / pw, r[3] * img.height / ph) < _SPOT_MIN_PX)
    for rect, spot in sig.spots.items():
        if spot is not None:
            first.setdefault(rect, spot)
    return sig


def mean_diff(a: Any, b: Any) -> float:
    """두 프레임 시그니처의 평균 절대 차이(0~255)를 반환합니다. 고른 네모 안이 더 바뀌었으면 그 값입니다. a 가 새 화면입니다."""
    if a is None or b is None:
        return 255.0
    seq_a = a.ravel().tolist() if hasattr(a, "ravel") else a
    seq_b = b.ravel().tolist() if hasattr(b, "ravel") else b
    if len(seq_a) == 0 or len(seq_a) != len(seq_b):
        return 255.0
    whole = sum(abs(float(x) - float(y)) for x, y in zip(seq_a, seq_b)) / len(seq_a)
    return max(whole, _spots_change(a, b))


_CELL = 8, 6  # 64x36 서명을 8x6 칸으로 나눌 때 한 칸의 가로·세로 점 수
_MAX_BRIGHTNESS_SHIFT = 16.0  # 이보다 크게 밝아지거나 어두워지면 진짜 장면 전환으로 봅니다.
_UPPER_CELL_WEIGHT = 0.5
FLAT_STD_LIMIT = 3.0  # 밝기가 이보다 고르면 한 가지 색만 찍힌 화면으로 봅니다.
_DIALOGUE_CELL_WEIGHT = 2.0


def scene_change(a: Any, b: Any) -> float:
    """새로 말을 걸 만큼 화면이 달라졌는지 재는 값(민감도 설정과 같은 눈금)을 반환합니다.

    화면 전체가 고르게 밝아진 만큼은 빼고, 평균과 함께 많이 바뀐 칸도 봅니다. 아래쪽 1/3 은 대사창일 때가 많아
    더 크게 칩니다. 깜빡이는 커서 하나에 반응하지 않게 가장 많이 바뀐 칸이 아니라 두 번째 칸을 씁니다.
    고른 네모 안이 더 바뀌었으면 그 값입니다. a 가 새 화면입니다.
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
    whole = max(sum(cells) / len(cells), upper[-2] * _UPPER_CELL_WEIGHT, lower[-2] * _DIALOGUE_CELL_WEIGHT)
    return max(whole, _spots_change(a, b, shift, sent=True))


def frame_std(a: Any) -> float:
    """프레임 시그니처의 밝기 표준편차를 반환합니다 (단색 화면 판별)."""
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
