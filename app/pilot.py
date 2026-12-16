"""안전 제한형 AI 대리 플레이(Pilot Mode) 입력 검증, 격자 오버레이, Windows 입력 실행."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import io
import math
import os
from pathlib import Path
import threading
import time
from typing import Any

from PIL import Image, ImageDraw, ImageFont


class PilotError(RuntimeError):
    """대리 플레이 창 검증 또는 입력 실행 오류."""


ALLOWED_ACTION_TYPES = {"click", "right_click", "key", "wait", "ask_user"}
ALLOWED_KEYS = {"space", "enter", "escape", "up", "down", "left", "right"}
BLOCKED_PROCESS_NAMES = {
    "msedge.exe",
    "msedgewebview2.exe",
    "chrome.exe",
    "brave.exe",
    "firefox.exe",
    "opera.exe",
    "vivaldi.exe",
    "whale.exe",
    "arc.exe",
    "explorer.exe",
    "applicationframehost.exe",
    "shellexperiencehost.exe",
    "searchhost.exe",
    "startmenuexperiencehost.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "wt.exe",
    "conhost.exe",
    "python.exe",
    "pythonw.exe",
    "taskmgr.exe",
    "regedit.exe",
    "mmc.exe",
    "control.exe",
    "systemsettings.exe",
    "code.exe",
    "antigravity.exe",
}
DESTRUCTIVE_KEYWORDS = (
    "quit",
    "exit",
    "종료",
    "delete",
    "삭제",
    "remove",
    "overwrite",
    "덮어쓰기",
    "new game",
    "새 게임",
    "처음부터",
    "초기화",
    "reset",
    "uninstall",
    "purchase",
    "결제",
    "buy",
    "구매",
    "save",
    "저장",
    "load",
    "불러오기",
    "로드",
    "나가기",
    "끝내기",
    "닫기",
    "타이틀",
    "재시작",
)

_VK_MAP: dict[str, int] = {
    "space": 0x20,
    "enter": 0x0D,
    "escape": 0x1B,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}
_EXTENDED_VKS = {0x25, 0x26, 0x27, 0x28}
_MODIFIER_VKS = (0x11, 0x12, 0x5B, 0x5C, 0x10)  # CTRL, ALT, LWIN, RWIN, SHIFT

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
GA_ROOT = 2
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
MIN_CLIENT_SIZE_PX = 40
MIN_GRID_IMAGE_PX = 120

_ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", _ULONG_PTR),
    ]


class _HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", _MOUSEINPUT),
        ("ki", _KEYBDINPUT),
        ("hi", _HARDWAREINPUT),
    ]


class _INPUT(ctypes.Structure):
    _anonymous_ = ("union",)
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


def overlay_coord_grid(jpeg_bytes: bytes) -> bytes:
    """JPEG 사본 위에 옅은 반투명 10x10 정규화 좌표 격자(0.1..0.9)를 그려 반환합니다."""
    if not jpeg_bytes:
        return jpeg_bytes
    try:
        with Image.open(io.BytesIO(jpeg_bytes)) as opened:
            w, h = opened.size
            if w < MIN_GRID_IMAGE_PX or h < MIN_GRID_IMAGE_PX:
                return jpeg_bytes
            has_alpha = opened.mode in ("RGBA", "LA") or (opened.mode == "P" and "transparency" in opened.info)
            if has_alpha:
                black_bg = Image.new("RGBA", (w, h), (0, 0, 0, 255))
                base = Image.alpha_composite(black_bg, opened.convert("RGBA"))
            else:
                base = opened.convert("RGBA")
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        font = ImageFont.load_default()
        for idx in range(1, 10):
            frac = idx / 10.0
            label = f"0.{idx}"
            gx = int(round(w * frac))
            gy = int(round(h * frac))
            draw.line([(gx + 1, 0), (gx + 1, h)], fill=(0, 0, 0, 48), width=1)
            draw.line([(gx, 0), (gx, h)], fill=(255, 255, 255, 72), width=1)
            draw.line([(0, gy + 1), (w, gy + 1)], fill=(0, 0, 0, 48), width=1)
            draw.line([(0, gy), (w, gy)], fill=(255, 255, 255, 72), width=1)

            if w >= 240 or idx % 2 == 0:
                tx = max(2, min(w - 22, gx + 2))
                draw.rectangle([tx - 1, 1, tx + 20, 12], fill=(0, 0, 0, 110))
                draw.text((tx, 1), label, fill=(255, 255, 255, 195), font=font)

            if h >= 240 or idx % 2 == 0:
                ty = max(14, min(h - 13, gy + 2))
                draw.rectangle([1, ty - 1, 22, ty + 10], fill=(0, 0, 0, 110))
                draw.text((2, ty - 1), label, fill=(255, 255, 255, 195), font=font)

        merged = Image.alpha_composite(base, overlay).convert("RGB")
        buf = io.BytesIO()
        merged.save(buf, format="JPEG", quality=84)
        return buf.getvalue()
    except Exception:
        return jpeg_bytes


def validate_action(raw: Any) -> dict[str, Any] | None:
    """LLM이 제안한 행동을 화이트리스트 기준으로 검증·정규화합니다."""
    if not isinstance(raw, dict):
        return None
    atype = str(raw.get("type") or "").strip().lower()
    if atype not in ALLOWED_ACTION_TYPES:
        return None
    reason = str(raw.get("reason") or "").replace("\r", " ").replace("\n", " ").strip()[:160]
    raw_nc = raw.get("needs_confirm", False)
    if isinstance(raw_nc, bool):
        needs_confirm = raw_nc
    elif isinstance(raw_nc, (int, float)):
        needs_confirm = bool(raw_nc)
    else:
        needs_confirm = str(raw_nc or "").strip().lower() in ("true", "1", "yes", "on")

    if atype in ("click", "right_click"):
        rx = raw.get("x")
        ry = raw.get("y")
        if isinstance(rx, bool) or isinstance(ry, bool) or rx is None or ry is None:
            return None
        try:
            fx = float(rx)
            fy = float(ry)
        except (TypeError, ValueError):
            return None
        if not (math.isfinite(fx) and math.isfinite(fy)):
            return None
        if not (0.0 <= fx <= 1.0 and 0.0 <= fy <= 1.0):
            return None
        cx = round(max(0.01, min(0.99, fx)), 4)
        cy = round(max(0.01, min(0.99, fy)), 4)
        return {
            "type": atype,
            "x": cx,
            "y": cy,
            "key": "",
            "reason": reason,
            "needs_confirm": needs_confirm,
        }

    if atype == "key":
        key = str(raw.get("key") or "").strip().lower()
        if key not in ALLOWED_KEYS:
            return None
        return {
            "type": "key",
            "x": None,
            "y": None,
            "key": key,
            "reason": reason,
            "needs_confirm": needs_confirm,
        }

    return {
        "type": atype,
        "x": None,
        "y": None,
        "key": "",
        "reason": reason,
        "needs_confirm": needs_confirm,
    }


def has_destructive_keyword(action: dict[str, Any]) -> bool:
    """동작 사유(reason)에 명시적 파괴·중요 키워드가 포함되어 있는지 판별합니다."""
    if not isinstance(action, dict):
        return False
    reason_low = str(action.get("reason") or "").lower()
    return any(kw in reason_low for kw in DESTRUCTIVE_KEYWORDS)


def is_destructive_action(action: dict[str, Any]) -> bool:
    """사용자 확인이 필요한 선택지·위험 동작인지 판별합니다."""
    if not isinstance(action, dict):
        return False
    if bool(action.get("needs_confirm")):
        return True
    if str(action.get("type") or "").strip().lower() == "ask_user":
        return True
    return has_destructive_keyword(action)


class _Win32PilotApi:
    """user32 / kernel32 64비트 안전 입력·창 조회 래퍼."""

    def __init__(self) -> None:
        self._user32: Any = None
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
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        u.GetClientRect.restype = wintypes.BOOL
        u.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(_POINT)]
        u.ClientToScreen.restype = wintypes.BOOL
        u.GetForegroundWindow.argtypes = []
        u.GetForegroundWindow.restype = wintypes.HWND
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.SetForegroundWindow.restype = wintypes.BOOL
        u.WindowFromPoint.argtypes = [_POINT]
        u.WindowFromPoint.restype = wintypes.HWND
        u.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetAncestor.restype = wintypes.HWND
        u.GetSystemMetrics.argtypes = [ctypes.c_int]
        u.GetSystemMetrics.restype = ctypes.c_int
        u.GetAsyncKeyState.argtypes = [ctypes.c_int]
        u.GetAsyncKeyState.restype = ctypes.c_short
        u.GetCursorPos.argtypes = [ctypes.POINTER(_POINT)]
        u.GetCursorPos.restype = wintypes.BOOL
        u.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
        u.SetCursorPos.restype = wintypes.BOOL
        u.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
        u.MapVirtualKeyW.restype = wintypes.UINT
        u.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_INPUT), ctypes.c_int]
        u.SendInput.restype = wintypes.UINT
        self._user32 = u
        return u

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

    def is_window(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsWindow(int(hwnd)))

    def is_window_visible(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsWindowVisible(int(hwnd)))

    def is_iconic(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().IsIconic(int(hwnd)))

    def get_window_title(self, hwnd: int) -> str:
        if not hwnd:
            return ""
        u = self._u()
        ln = u.GetWindowTextLengthW(int(hwnd))
        if ln <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(ln + 1)
        u.GetWindowTextW(int(hwnd), buf, ln + 1)
        return buf.value.strip()

    def get_window_pid(self, hwnd: int) -> int:
        if not hwnd:
            return 0
        pid = wintypes.DWORD(0)
        self._u().GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        return int(pid.value)

    def get_process_name(self, hwnd: int) -> str:
        """대상 창의 실행 파일 이름만 소문자로 반환합니다 (전체 경로 비노출)."""
        pid_val = self.get_window_pid(hwnd)
        if not pid_val:
            return ""
        k = self._k()
        hproc = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_val)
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

    def window_from_point(self, px: int, py: int) -> int:
        return int(self._u().WindowFromPoint(_POINT(int(px), int(py))) or 0)

    def get_root_window(self, hwnd: int) -> int:
        if not hwnd:
            return 0
        root = int(self._u().GetAncestor(int(hwnd), GA_ROOT) or 0)
        return root or int(hwnd)

    def get_virtual_screen_rect(self) -> tuple[int, int, int, int] | None:
        u = self._u()
        vx = int(u.GetSystemMetrics(SM_XVIRTUALSCREEN))
        vy = int(u.GetSystemMetrics(SM_YVIRTUALSCREEN))
        vw = int(u.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = int(u.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        if vw <= 0 or vh <= 0:
            return None
        return vx, vy, vx + vw, vy + vh

    def is_modifier_pressed(self) -> bool:
        u = self._u()
        return any(bool(u.GetAsyncKeyState(vk) & 0x8000) for vk in _MODIFIER_VKS)

    def get_client_rect_screen(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not hwnd:
            return None
        u = self._u()
        r = _RECT()
        if not u.GetClientRect(int(hwnd), ctypes.byref(r)):
            return None
        pt = _POINT(0, 0)
        if not u.ClientToScreen(int(hwnd), ctypes.byref(pt)):
            return None
        w = max(0, int(r.right - r.left))
        h = max(0, int(r.bottom - r.top))
        return int(pt.x), int(pt.y), int(pt.x + w), int(pt.y + h)

    def get_foreground_window(self) -> int:
        return int(self._u().GetForegroundWindow() or 0)

    def set_foreground_window(self, hwnd: int) -> bool:
        return bool(hwnd and self._u().SetForegroundWindow(int(hwnd)))

    def get_cursor_pos(self) -> tuple[int, int] | None:
        pt = _POINT(0, 0)
        if not self._u().GetCursorPos(ctypes.byref(pt)):
            return None
        return int(pt.x), int(pt.y)

    def set_cursor_pos(self, x: int, y: int) -> bool:
        return bool(self._u().SetCursorPos(int(x), int(y)))

    def send_mouse(self, flags: int) -> int:
        inp = _INPUT()
        inp.type = INPUT_MOUSE
        inp.mi = _MOUSEINPUT(0, 0, 0, int(flags), 0, 0)
        return int(self._u().SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))

    def send_key(self, vk: int, key_up: bool = False) -> int:
        u = self._u()
        scan = int(u.MapVirtualKeyW(int(vk), 0))
        flags = 0
        if int(vk) in _EXTENDED_VKS:
            flags |= KEYEVENTF_EXTENDEDKEY
        if key_up:
            flags |= KEYEVENTF_KEYUP
        inp = _INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki = _KEYBDINPUT(int(vk), scan, flags, 0, 0)
        return int(u.SendInput(1, ctypes.byref(inp), ctypes.sizeof(_INPUT)))


class GamePilot:
    """차단 창 보호와 마우스 이동 인터럽트를 갖춘 안전 입력 실행기."""

    def __init__(
        self,
        winapi: Any | None = None,
        platform_name: str | None = None,
        sleep_fn: Any = time.sleep,
        monotonic_fn: Any = time.monotonic,
    ) -> None:
        self._platform = platform_name if platform_name is not None else os.name
        self._api = winapi if winapi is not None else (_Win32PilotApi() if self._platform == "nt" else None)
        self._sleep = sleep_fn
        self._monotonic = monotonic_fn
        self._lock = threading.RLock()
        self._last_cursor_pos: tuple[int, int] | None = None
        self._last_exec_ts: float = 0.0

    def _require_api(self) -> Any:
        if self._platform != "nt" or self._api is None:
            raise PilotError("대리 플레이는 Windows 환경에서만 사용할 수 있습니다.")
        return self._api

    def is_blocked_window(self, hwnd: int) -> tuple[bool, str]:
        """대상 창이 차단 목록·자체 창·비표시·최소화 상태인지 확인합니다."""
        if self._platform != "nt" or self._api is None:
            return True, "대리 플레이는 Windows 환경에서만 사용할 수 있습니다."
        try:
            h = int(hwnd or 0)
        except (TypeError, ValueError):
            return True, "유효한 대상 창 핸들이 아닙니다."
        if h <= 0 or not self._api.is_window(h):
            return True, "유효한 대상 창을 찾을 수 없습니다."
        if not self._api.is_window_visible(h):
            return True, "대상 창이 화면에 표시되어 있지 않습니다."
        if self._api.is_iconic(h):
            return True, "대상 창이 최소화되어 있어 입력할 수 없습니다."
        get_pid = getattr(self._api, "get_window_pid", None)
        if callable(get_pid):
            try:
                pid_val = int(get_pid(h) or 0)
            except Exception:
                pid_val = 0
            if pid_val and pid_val == os.getpid():
                return True, "투위치 자체 프로세스 창에는 입력을 보낼 수 없습니다."
        proc = str(self._api.get_process_name(h) or "").strip().lower()
        if not proc:
            return True, "권한 또는 시스템 보호 창이라 대리 플레이할 수 없어요."
        if proc in BLOCKED_PROCESS_NAMES:
            return True, f"안전을 위해 차단된 프로그램입니다 ({proc})."
        title = str(self._api.get_window_title(h) or "").strip()
        if "투위치" in title:
            return True, "투위치 자체 창에는 입력을 보낼 수 없습니다."
        return False, ""

    def validate_target_window(self, hwnd: int) -> tuple[int, int, int, int]:
        """대상 창을 검증하고 클라이언트 영역 스크린 좌표 (left, top, right, bottom)를 반환합니다."""
        api = self._require_api()
        blocked, reason = self.is_blocked_window(hwnd)
        if blocked:
            raise PilotError(reason)
        rect = api.get_client_rect_screen(int(hwnd))
        if not rect or len(rect) != 4:
            raise PilotError("대상 창의 화면 좌표를 확인할 수 없습니다.")
        left, top, right, bottom = (int(rect[0]), int(rect[1]), int(rect[2]), int(rect[3]))
        get_vscr = getattr(api, "get_virtual_screen_rect", None)
        if callable(get_vscr):
            try:
                vrect = get_vscr()
            except Exception:
                vrect = None
            if vrect and len(vrect) == 4:
                left = max(left, int(vrect[0]))
                top = max(top, int(vrect[1]))
                right = min(right, int(vrect[2]))
                bottom = min(bottom, int(vrect[3]))
        if (right - left) < MIN_CLIENT_SIZE_PX or (bottom - top) < MIN_CLIENT_SIZE_PX:
            raise PilotError(
                f"대상 창 영역이 너무 작아 입력할 수 없습니다 (최소 {MIN_CLIENT_SIZE_PX}x{MIN_CLIENT_SIZE_PX})."
            )
        return left, top, right, bottom

    def execute_action(self, hwnd: int, action: dict[str, Any]) -> dict[str, Any]:
        """검증된 단일 입력 동작을 대상 게임 창에 실행합니다."""
        clean = validate_action(action)
        if clean is None:
            raise PilotError("허용되지 않거나 올바르지 않은 입력 동작입니다.")
        atype = clean["type"]
        if atype in ("wait", "ask_user"):
            return {"executed": False, "action": clean}

        api = self._require_api()
        h = int(hwnd or 0)
        with self._lock:
            left, top, right, bottom = self.validate_target_window(h)
            target_root = int(api.get_root_window(h) or h)
            try:
                fg = int(api.get_foreground_window() or 0)
                fg_root = int(api.get_root_window(fg) or fg) if fg else 0
            except Exception:
                fg = 0
                fg_root = 0
            if fg != h and fg_root != target_root:
                try:
                    api.set_foreground_window(h)
                except Exception:
                    pass
                self._sleep(0.12)
                left, top, right, bottom = self.validate_target_window(h)
                target_root = int(api.get_root_window(h) or h)

            if atype in ("click", "right_click"):
                width = right - left
                height = bottom - top
                px = max(left, min(right - 1, int(round(left + float(clean["x"]) * width))))
                py = max(top, min(bottom - 1, int(round(top + float(clean["y"]) * height))))
                hit = int(api.window_from_point(px, py) or 0)
                hit_root = int(api.get_root_window(hit) or hit) if hit else 0
                if not hit_root or hit_root != h:
                    raise PilotError(
                        "게임 창이 다른 창에 가려져 있어 클릭할 수 없어요. 게임 창을 앞으로 가져온 뒤 다시 시도해 주세요."
                    )
                if not api.set_cursor_pos(px, py):
                    raise PilotError("마우스 커서를 이동하지 못했습니다.")
                cur_after = api.get_cursor_pos()
                if cur_after is None or math.hypot(int(cur_after[0]) - px, int(cur_after[1]) - py) > 2.0:
                    raise PilotError("마우스 커서가 목표 위치에 도달하지 못해 클릭을 취소했어요.")
                hit_after = int(api.window_from_point(px, py) or 0)
                hit_after_root = int(api.get_root_window(hit_after) or hit_after) if hit_after else 0
                if not hit_after_root or hit_after_root != h:
                    raise PilotError(
                        "클릭 직전 게임 창이 다른 창에 가려져 입력을 취소했어요. 게임 창을 앞으로 가져온 뒤 다시 시도해 주세요."
                    )
                down_flag = MOUSEEVENTF_RIGHTDOWN if atype == "right_click" else MOUSEEVENTF_LEFTDOWN
                up_flag = MOUSEEVENTF_RIGHTUP if atype == "right_click" else MOUSEEVENTF_LEFTUP
                sent_down = int(api.send_mouse(down_flag))
                if sent_down <= 0:
                    raise PilotError("마우스 클릭 입력 전송에 실패했습니다.")
                sent_up = 0
                try:
                    self._sleep(0.04)
                finally:
                    try:
                        sent_up = int(api.send_mouse(up_flag))
                    except Exception:
                        sent_up = 0
                if sent_up <= 0:
                    raise PilotError("마우스 클릭 입력 전송에 실패했습니다.")
                self._last_cursor_pos = (px, py)
                self._last_exec_ts = float(self._monotonic())
                return {"executed": True, "action": clean, "screen_pos": [px, py]}

            fg_now = int(api.get_foreground_window() or 0)
            fg_now_root = int(api.get_root_window(fg_now) or fg_now) if fg_now else 0
            if fg_now != h and fg_now_root != target_root:
                raise PilotError(
                    "게임 창이 활성 상태가 아니라 키를 입력할 수 없어요. 게임 창을 한 번 클릭한 뒤 다시 시도해 주세요."
                )
            mod_fn = getattr(api, "is_modifier_pressed", None)
            if callable(mod_fn) and bool(mod_fn()):
                raise PilotError("보조키(Ctrl/Alt/Shift/Win)가 눌려 있어 키 입력을 건너뛰었어요.")
            vk = _VK_MAP[clean["key"]]
            sent_down = int(api.send_key(vk, key_up=False))
            if sent_down <= 0:
                raise PilotError("키보드 입력 전송에 실패했습니다.")
            sent_up = 0
            try:
                self._sleep(0.04)
            finally:
                try:
                    sent_up = int(api.send_key(vk, key_up=True))
                except Exception:
                    sent_up = 0
            if sent_up <= 0:
                raise PilotError("키보드 입력 전송에 실패했습니다.")
            self._last_exec_ts = float(self._monotonic())
            return {"executed": True, "action": clean}

    def advance_dialogue(self, hwnd: int, method: str = "click") -> dict[str, Any]:
        """API 호출 없이 대사 넘기기 입력을 1회 실행합니다."""
        mode = str(method or "").strip().lower()
        if mode not in ("click", "key"):
            raise PilotError("지원하지 않는 대사 넘기기 방식입니다 (click 또는 key만 가능해요).")
        if mode == "key":
            act = {"type": "key", "key": "space", "reason": "대사 넘기기 (Space)", "needs_confirm": False}
        else:
            act = {"type": "click", "x": 0.5, "y": 0.78, "reason": "대사 넘기기 (클릭)", "needs_confirm": False}
        return self.execute_action(hwnd, act)

    def reset_mouse_anchor(self) -> None:
        """현재 마우스 커서 위치를 인터럽트 감지 기준점으로 저장합니다."""
        if self._platform != "nt" or self._api is None:
            return
        try:
            cur = self._api.get_cursor_pos()
        except Exception:
            cur = None
        with self._lock:
            self._last_cursor_pos = (int(cur[0]), int(cur[1])) if cur is not None else None

    def check_mouse_interrupt(self, threshold_px: int = 24) -> bool:
        """사용자가 마우스를 threshold_px 이상 움직였는지 확인합니다."""
        if self._platform != "nt" or self._api is None:
            return False
        with self._lock:
            anchor = self._last_cursor_pos
            last_ts = self._last_exec_ts
        if anchor is None:
            return False
        if last_ts > 0.0 and (float(self._monotonic()) - last_ts) <= 0.3:
            return False
        try:
            cur = self._api.get_cursor_pos()
        except Exception:
            return False
        if cur is None:
            return False
        dist = math.hypot(int(cur[0]) - anchor[0], int(cur[1]) - anchor[1])
        return dist >= max(1, int(threshold_px))
