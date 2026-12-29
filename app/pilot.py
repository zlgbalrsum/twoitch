"""안전 제한형 AI 대리 플레이(Pilot Mode) 입력 검증, 격자 오버레이, Windows 입력 실행."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import functools
import io
import math
import os
from pathlib import Path
import re
import threading
import time
from typing import Any, Callable

from PIL import Image, ImageDraw, ImageFont

from . import brand


class PilotError(RuntimeError):
    """대리 플레이 창 검증 또는 입력 실행 오류."""


class PilotStopped(PilotError):
    """입력을 보내기 전에 사용자가 멈췄어요."""


PILOT_ACTION_TYPES = ("click", "double_click", "right_click", "scroll", "key", "wait", "ask_user")
ALLOWED_ACTION_TYPES = set(PILOT_ACTION_TYPES)
ALLOWED_SCROLL_DIRECTIONS = {"up", "down"}
ALLOWED_KEYS = {"space", "enter", "escape", "up", "down", "left", "right"}
BLOCKED_PROCESS_NAMES = {
    f"{brand.SHORT}.exe".lower(),  # 파이썬을 품은 묶음판의 검은 창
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
    # 메신저 · 메일 — 잘못 누르면 남에게 글이 나가요.
    "kakaotalk.exe",
    "discord.exe",
    "discordptb.exe",
    "discordcanary.exe",
    "slack.exe",
    "telegram.exe",
    "line.exe",
    "whatsapp.exe",
    "whatsapp.root.exe",
    "teams.exe",
    "ms-teams.exe",
    "skype.exe",
    "signal.exe",
    "wechat.exe",
    "weixin.exe",
    "qq.exe",
    "zoom.exe",
    "nateonmain.exe",
    "outlook.exe",
    "olk.exe",
    "thunderbird.exe",
    # 게임 상점 · 실행기 — 결제와 지우기 단추가 있어요. 게임 자체는 다른 프로그램이라 막히지 않아요.
    "steam.exe",
    "steamwebhelper.exe",
    "epicgameslauncher.exe",
    "battle.net.exe",
    "galaxyclient.exe",
    "eadesktop.exe",
    "origin.exe",
    "ubisoftconnect.exe",
    "upc.exe",
    "riotclientservices.exe",
    "riotclientux.exe",
    "riot client.exe",
    "xboxpcapp.exe",
    "winstore.app.exe",
    "stove.exe",
    "nexonplug.exe",
    "hoyoplay.exe",
}
HARD_DESTRUCTIVE_KEYWORDS = (
    "결제",
    "구매",
    "구입",
    "충전",
    "환불",
    "삭제",
    "지우기",
    "지움",
    "제거",
    "초기화",
    "리셋",
    "덮어쓰",
    "게임 종료",
    "앱 종료",
    "프로그램 종료",
    "포맷",
    "탈퇴",
    "로그아웃",
    "purchase",
    "payment",
    "buy",
    "checkout",
    "refund",
    "delete",
    "erase",
    "remove",
    "reset",
    "overwrite",
    "quit game",
    "exit game",
    "uninstall",
    "format",
    "logout",
)
SOFT_CONFIRM_KEYWORDS = (
    "닫기",
    "나가기",
    "끝내기",
    "타이틀",
    "저장",
    "불러오기",
    "로드",
    "새 게임",
    "처음부터",
    "취소",
    "save",
    "load",
    "new game",
    "exit",
    "close",
    "quit",
    "back",
    "cancel",
    "title",
)
DESTRUCTIVE_KEYWORDS = HARD_DESTRUCTIVE_KEYWORDS + SOFT_CONFIRM_KEYWORDS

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
_MOUSE_BUTTON_VKS = (0x01, 0x02, 0x04)  # LBUTTON, RBUTTON, MBUTTON
_RECENT_INPUT_DEFER_SEC = 1.5

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
GA_ROOT = 2
SM_SWAPBUTTON = 23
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


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


class _TOKEN_ELEVATION(ctypes.Structure):
    _fields_ = [("TokenIsElevated", wintypes.DWORD)]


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


@functools.lru_cache(maxsize=8)
def _load_grid_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """격자 라벨용 TrueType 글꼴을 로드하고 실패 시 기본 글꼴로 폴백합니다."""
    px = max(9, int(size))
    candidates: list[str] = []
    windir = str(os.environ.get("WINDIR") or "").strip()
    if windir:
        fonts_dir = Path(windir) / "Fonts"
        for name in ("malgunbd.ttf", "arialbd.ttf", "malgun.ttf", "arial.ttf"):
            candidates.append(str(fonts_dir / name))
    candidates.extend(("malgunbd.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"))
    for path in candidates:
        try:
            return ImageFont.truetype(path, px)
        except Exception:
            continue
    return ImageFont.load_default()


def _flatten_to_rgba(img: Image.Image) -> Image.Image:
    """알파 채널이 있는 이미지를 불투명 검정 배경에 합성한 RGBA 사본으로 반환합니다."""
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    if has_alpha:
        black_bg = Image.new("RGBA", img.size, (0, 0, 0, 255))
        return Image.alpha_composite(black_bg, img.convert("RGBA"))
    return img.convert("RGBA")


def draw_coord_grid_on_image(img: Image.Image) -> Image.Image:
    """PIL.Image 사본(원본 크기 유지) 위에 고가독성 4변 눈금·교차점 십자 격자를 그립니다."""
    base = _flatten_to_rgba(img)
    w, h = base.size
    if w < MIN_GRID_IMAGE_PX or h < MIN_GRID_IMAGE_PX:
        return base.convert("RGB")
    return Image.alpha_composite(base, _grid_overlay(w, h)).convert("RGB")


@functools.lru_cache(maxsize=4)
def _grid_overlay(w: int, h: int) -> Image.Image:
    """격자 그림은 크기만 같으면 똑같으므로 한 번 그려 다시 씁니다 (돌려받은 그림은 고치지 않습니다)."""
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    short_side = min(w, h)
    if short_side < 280 or w < 420:
        font_size = 10
        tick_len = 7
        cross_r = 3
    elif w < 900:
        font_size = 12
        tick_len = 10
        cross_r = 4
    else:
        font_size = 14
        tick_len = 11
        cross_r = 5
    font = _load_grid_font(font_size)

    dash_len = 4
    dash_step = 14
    dash_color = (255, 255, 255, 30)
    coords_x = [int(round(w * (idx / 10.0))) for idx in range(1, 10)]
    coords_y = [int(round(h * (idx / 10.0))) for idx in range(1, 10)]

    # 1) 극도로 옅은 보조 점선 (글자 획 가림 최소화)
    for gx in coords_x:
        for yy in range(tick_len + 2, max(tick_len + 2, h - tick_len - 2), dash_step):
            draw.line([(gx, yy), (gx, min(h - tick_len - 2, yy + dash_len - 1))], fill=dash_color, width=1)
    for gy in coords_y:
        for xx in range(tick_len + 2, max(tick_len + 2, w - tick_len - 2), dash_step):
            draw.line([(xx, gy), (min(w - tick_len - 2, xx + dash_len - 1), gy)], fill=dash_color, width=1)

    # 2) 내부 교차점 작은 '+' 십자 표시
    cross_shadow = (0, 0, 0, 70)
    cross_white = (255, 255, 255, 95)
    for gx in coords_x:
        for gy in coords_y:
            draw.line([(gx - cross_r + 1, gy + 1), (gx + cross_r + 1, gy + 1)], fill=cross_shadow, width=1)
            draw.line([(gx + 1, gy - cross_r + 1), (gx + 1, gy + cross_r + 1)], fill=cross_shadow, width=1)
            draw.line([(gx - cross_r, gy), (gx + cross_r, gy)], fill=cross_white, width=1)
            draw.line([(gx, gy - cross_r), (gx, gy + cross_r)], fill=cross_white, width=1)

    # 3) 4변 안쪽 짧은 눈금(tick) 및 4변 라벨
    tick_shadow = (0, 0, 0, 150)
    tick_white = (255, 255, 255, 215)
    chip_bg = (0, 0, 0, 155)
    chip_fg = (255, 255, 255, 238)
    pad_x = 3
    pad_y = 1

    def _draw_chip(label: str, cx: int, cy: int, min_x: int, max_x: int, min_y: int, max_y: int) -> None:
        bbox = draw.textbbox((0, 0), label, font=font)
        tw = max(1, int(bbox[2] - bbox[0]))
        th = max(1, int(bbox[3] - bbox[1]))
        bw = tw + pad_x * 2
        bh = th + pad_y * 2
        bx = max(min_x, min(max_x - bw, cx - bw // 2))
        by = max(min_y, min(max_y - bh, cy - bh // 2))
        draw.rectangle([bx, by, bx + bw - 1, by + bh - 1], fill=chip_bg)
        draw.text((bx + pad_x - bbox[0], by + pad_y - bbox[1]), label, fill=chip_fg, font=font)

    sample_bb = draw.textbbox((0, 0), "0.5", font=font)
    sample_w = max(14, int(sample_bb[2] - sample_bb[0]) + pad_x * 2)
    sample_h = max(10, int(sample_bb[3] - sample_bb[1]) + pad_y * 2)
    corner_x = tick_len + sample_w + 4
    corner_y = tick_len + sample_h + 4
    if corner_x * 2 >= w - 20:
        corner_x = tick_len + 2
    if corner_y * 2 >= h - 20:
        corner_y = tick_len + 2

    show_all_x = w >= 240
    show_all_y = h >= 240
    for idx in range(1, 10):
        label = f"0.{idx}"
        gx = coords_x[idx - 1]
        gy = coords_y[idx - 1]

        # 상·하단 눈금
        draw.line([(gx + 1, 0), (gx + 1, tick_len)], fill=tick_shadow, width=1)
        draw.line([(gx, 0), (gx, tick_len)], fill=tick_white, width=1)
        draw.line([(gx + 1, h - 1 - tick_len), (gx + 1, h - 1)], fill=tick_shadow, width=1)
        draw.line([(gx, h - 1 - tick_len), (gx, h - 1)], fill=tick_white, width=1)
        if show_all_x or idx % 2 == 0:
            _draw_chip(label, gx, tick_len + 2 + sample_h // 2, corner_x, w - corner_x, 1, h - 1)
            _draw_chip(label, gx, h - tick_len - 2 - sample_h // 2, corner_x, w - corner_x, 1, h - 1)

        # 좌·우단 눈금
        draw.line([(0, gy + 1), (tick_len, gy + 1)], fill=tick_shadow, width=1)
        draw.line([(0, gy), (tick_len, gy)], fill=tick_white, width=1)
        draw.line([(w - 1 - tick_len, gy + 1), (w - 1, gy + 1)], fill=tick_shadow, width=1)
        draw.line([(w - 1 - tick_len, gy), (w - 1, gy)], fill=tick_white, width=1)
        if show_all_y or idx % 2 == 0:
            _draw_chip(label, tick_len + 2 + sample_w // 2, gy, 1, w - 1, corner_y, h - corner_y)
            _draw_chip(label, w - tick_len - 2 - sample_w // 2, gy, 1, w - 1, corner_y, h - corner_y)

    return overlay


def encode_pilot_jpeg(img: Image.Image, quality: int = 80) -> bytes:
    """PIL.Image를 4:4:4(subsampling=0) 단일 고가독성 JPEG 바이트로 인코딩합니다."""
    q = max(20, min(95, int(quality or 80)))
    rgb = img if img.mode == "RGB" else _flatten_to_rgba(img).convert("RGB")
    buf = io.BytesIO()
    rgb.save(buf, format="JPEG", quality=q, subsampling=0)
    return buf.getvalue()


def overlay_coord_grid(img_bytes: bytes, quality: int = 80) -> bytes:
    """JPEG/PNG 사본 위에 고가독성 10x10 정규화 좌표 격자(0.1..0.9)를 그려 반환합니다."""
    if not img_bytes:
        return img_bytes
    try:
        with Image.open(io.BytesIO(img_bytes), formats=("JPEG", "PNG")) as opened:
            w, h = opened.size
            if w < MIN_GRID_IMAGE_PX or h < MIN_GRID_IMAGE_PX:
                return img_bytes
            src = opened.copy()
        return encode_pilot_jpeg(draw_coord_grid_on_image(src), quality=quality)
    except Exception:
        return img_bytes


def _parse_norm_coord(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fv) or not (0.0 <= fv <= 1.0):
        return None
    return round(max(0.01, min(0.99, fv)), 4)


def _is_zero_coord(val: Any) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    if isinstance(val, str) and not val.strip():
        return False
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(fv) and fv == 0.0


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

    if atype in ("click", "double_click", "right_click"):
        cx = _parse_norm_coord(raw.get("x"))
        cy = _parse_norm_coord(raw.get("y"))
        if cx is None or cy is None:
            return None
        return {
            "type": atype,
            "x": cx,
            "y": cy,
            "key": "",
            "direction": "",
            "amount": 0,
            "reason": reason,
            "needs_confirm": needs_confirm,
        }

    if atype == "scroll":
        raw_dir = raw.get("direction")
        if raw_dir is None or (isinstance(raw_dir, str) and not raw_dir.strip()):
            direction = "down"
        else:
            direction = str(raw_dir).strip().lower()
            if direction not in ALLOWED_SCROLL_DIRECTIONS:
                return None
        raw_amt = raw.get("amount")
        if isinstance(raw_amt, bool):
            return None
        if raw_amt is None or (isinstance(raw_amt, str) and not raw_amt.strip()):
            amount = 3
        else:
            try:
                f_amt = float(raw_amt)
            except (TypeError, ValueError):
                return None
            if not math.isfinite(f_amt):
                return None
            i_amt = int(round(f_amt))
            if i_amt < 0:
                direction = "up" if direction == "down" else "down"
                i_amt = abs(i_amt)
            amount = 3 if i_amt == 0 else max(1, min(10, i_amt))
        rx = raw.get("x")
        ry = raw.get("y")
        if _is_zero_coord(rx) and _is_zero_coord(ry):
            cx, cy = 0.5, 0.5
        else:
            if rx is None or (isinstance(rx, str) and not rx.strip()):
                cx = 0.5
            else:
                cx = _parse_norm_coord(rx)
                if cx is None:
                    return None
            if ry is None or (isinstance(ry, str) and not ry.strip()):
                cy = 0.5
            else:
                cy = _parse_norm_coord(ry)
                if cy is None:
                    return None
        return {
            "type": "scroll",
            "x": cx,
            "y": cy,
            "key": "",
            "direction": direction,
            "amount": amount,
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
            "direction": "",
            "amount": 0,
            "reason": reason,
            "needs_confirm": needs_confirm,
        }

    return {
        "type": atype,
        "x": None,
        "y": None,
        "key": "",
        "direction": "",
        "amount": 0,
        "reason": reason,
        "needs_confirm": needs_confirm,
    }


_ASCII_WORD_KW_CACHE: dict[str, re.Pattern[str]] = {}


def _keyword_matches_reason(reason_low: str, kw: str) -> bool:
    """영문 ASCII 키워드는 단어 경계로 매칭해 information/background 등의 오탐을 막습니다."""
    if kw.isascii():
        pat = _ASCII_WORD_KW_CACHE.get(kw)
        if pat is None:
            pat = re.compile(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])")
            _ASCII_WORD_KW_CACHE[kw] = pat
        return bool(pat.search(reason_low))
    return kw in reason_low


def has_destructive_keyword(action: dict[str, Any], *, strict: bool = False) -> bool:
    """동작 사유(reason)에 파괴·중요 키워드가 포함되어 있는지 판별합니다."""
    if not isinstance(action, dict):
        return False
    reason_low = str(action.get("reason") or "").lower()
    keywords = DESTRUCTIVE_KEYWORDS if strict else HARD_DESTRUCTIVE_KEYWORDS
    return any(_keyword_matches_reason(reason_low, kw) for kw in keywords)


def is_destructive_action(action: dict[str, Any], *, strict: bool = True) -> bool:
    """사용자 확인이 필요한 선택지·위험 동작인지 판별합니다."""
    if not isinstance(action, dict):
        return False
    if bool(action.get("needs_confirm")):
        return True
    if str(action.get("type") or "").strip().lower() == "ask_user":
        return True
    return has_destructive_keyword(action, strict=strict)


class _Win32PilotApi:
    """user32 / kernel32 64비트 안전 입력·창 조회 래퍼."""

    def __init__(self) -> None:
        self._user32: Any = None
        self._kernel32: Any = None
        self._advapi32: Any = None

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
        try:
            u.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
            u.GetLastInputInfo.restype = wintypes.BOOL
        except Exception:
            pass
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
        try:
            k.GetTickCount.argtypes = []
            k.GetTickCount.restype = wintypes.DWORD
        except Exception:
            pass
        try:
            k.GetCurrentProcess.argtypes = []
            k.GetCurrentProcess.restype = wintypes.HANDLE
        except Exception:
            pass
        self._kernel32 = k
        return k

    def _a(self) -> Any:
        if self._advapi32 is not None:
            return self._advapi32
        a = ctypes.WinDLL("advapi32", use_last_error=True)
        a.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
        a.OpenProcessToken.restype = wintypes.BOOL
        a.GetTokenInformation.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        a.GetTokenInformation.restype = wintypes.BOOL
        self._advapi32 = a
        return a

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

    def get_window_owner(self, hwnd: int) -> tuple[int, int]:
        if hwnd <= 0 or hwnd.bit_length() > ctypes.sizeof(ctypes.c_void_p) * 8:
            return 0, 0
        pid = wintypes.DWORD(0)
        tid = self._u().GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        return int(tid), int(pid.value)

    def get_window_pid(self, hwnd: int) -> int:
        return self.get_window_owner(hwnd)[1]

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

    def is_mouse_button_pressed(self) -> bool:
        u = self._u()
        return any(bool(u.GetAsyncKeyState(vk) & 0x8000) for vk in _MOUSE_BUTTON_VKS)

    def is_mouse_swapped(self) -> bool:
        try:
            return bool(self._u().GetSystemMetrics(SM_SWAPBUTTON))
        except Exception:
            return False

    def _is_handle_elevated(self, hproc: int) -> tuple[bool | None, int]:
        if not hproc:
            return None, 0
        try:
            a = self._a()
            k = self._k()
            htok = wintypes.HANDLE(0)
            if not a.OpenProcessToken(hproc, TOKEN_QUERY, ctypes.byref(htok)):
                return None, int(ctypes.get_last_error() or 0)
            try:
                elev = _TOKEN_ELEVATION(0)
                ret_len = wintypes.DWORD(0)
                if not a.GetTokenInformation(
                    htok,
                    TOKEN_ELEVATION,
                    ctypes.byref(elev),
                    ctypes.sizeof(elev),
                    ctypes.byref(ret_len),
                ):
                    return None, int(ctypes.get_last_error() or 0)
                return bool(int(elev.TokenIsElevated) != 0), 0
            finally:
                k.CloseHandle(htok)
        except Exception:
            return None, 0

    def is_target_elevated_over_current(self, hwnd: int) -> bool:
        """대상이 관리자 권한이고 현재 프로세스가 일반 권한이면 True를 반환합니다."""
        try:
            pid_val = self.get_window_pid(hwnd)
            if not pid_val or pid_val == os.getpid():
                return False
            k = self._k()
            cur_elev, _ = self._is_handle_elevated(int(k.GetCurrentProcess() or 0))
            if cur_elev is not False:
                return False
            hproc = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid_val)
            if not hproc:
                return False
            try:
                tgt_elev, err = self._is_handle_elevated(int(hproc))
                # 비승격 프로세스가 상위 무결성(관리자) 토큰을 조회하면 ERROR_ACCESS_DENIED(5) 발생
                return tgt_elev is True or err == 5
            finally:
                k.CloseHandle(hproc)
        except Exception:
            return False

    def get_idle_seconds(self) -> float | None:
        try:
            u = self._u()
            k = self._k()
            lii = _LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if not u.GetLastInputInfo(ctypes.byref(lii)):
                return None
            now_ms = int(k.GetTickCount()) & 0xFFFFFFFF
            last_ms = int(lii.dwTime) & 0xFFFFFFFF
            return ((now_ms - last_ms) & 0xFFFFFFFF) / 1000.0
        except Exception:
            return None

    def get_client_rect_screen(self, hwnd: int) -> tuple[int, int, int, int] | None:
        if not hwnd:
            return None
        u = self._u()
        r = _RECT()
        if not u.GetClientRect(int(hwnd), ctypes.byref(r)):
            return None
        pt_tl = _POINT(int(r.left), int(r.top))
        pt_br = _POINT(int(r.right), int(r.bottom))
        if not u.ClientToScreen(int(hwnd), ctypes.byref(pt_tl)):
            return None
        if not u.ClientToScreen(int(hwnd), ctypes.byref(pt_br)):
            return None
        left, top = int(pt_tl.x), int(pt_tl.y)
        right, bottom = int(pt_br.x), int(pt_br.y)
        if right < left or bottom < top:
            return None
        return left, top, right, bottom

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

    def send_mouse(self, flags: int, mouse_data: int = 0) -> int:
        inp = _INPUT()
        inp.type = INPUT_MOUSE
        data_u32 = ctypes.c_uint32(int(mouse_data) & 0xFFFFFFFF).value
        inp.mi = _MOUSEINPUT(0, 0, data_u32, int(flags), 0, 0)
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


def _get_window_move_lock() -> Any | None:
    try:
        from .dock import WINDOW_MOVE_LOCK

        return WINDOW_MOVE_LOCK
    except Exception:
        return None


def _safe_window_pid(api: Any, hwnd: int) -> int:
    get_pid = getattr(api, "get_window_pid", None)
    if not callable(get_pid):
        return 0
    try:
        return int(get_pid(int(hwnd)) or 0)
    except Exception:
        return 0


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
        if brand.SHORT.casefold() in title.casefold():
            return True, "투위치 자체 창에는 입력을 보낼 수 없습니다."
        elev_fn = getattr(self._api, "is_target_elevated_over_current", None)
        if callable(elev_fn):
            try:
                if bool(elev_fn(h)):
                    return True, "대상 게임이 관리자 권한으로 실행 중이라 입력을 보낼 수 없어요. 게임을 일반 권한으로 실행하거나 투위치를 관리자 권한으로 열어 주세요."
            except Exception:
                pass
        return False, ""

    def _is_allowed_hit_window(self, api: Any, h: int, target_root: int, target_pid: int, hit_root: int) -> bool:
        if not hit_root:
            return False
        if hit_root in (h, target_root):
            return True
        if target_pid > 0 and _safe_window_pid(api, hit_root) == target_pid:
            blocked, _ = self.is_blocked_window(hit_root)
            return not blocked
        return False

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

    def execute_action(
        self, hwnd: int, action: dict[str, Any], *, expected_owner: tuple[int, int] | None = None,
        can_continue: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """검증된 단일 입력 동작을 대상 게임 창에 실행합니다."""
        clean = validate_action(action)
        if clean is None:
            raise PilotError("허용되지 않거나 올바르지 않은 입력 동작입니다.")
        atype = clean["type"]
        if atype in ("wait", "ask_user"):
            return {"executed": False, "action": clean}

        api = self._require_api()
        h = int(hwnd or 0)
        if h <= 0 or h.bit_length() > ctypes.sizeof(ctypes.c_void_p) * 8:
            raise PilotError("대상 창 번호를 확인하지 못했어요.")
        with self._lock:
            if can_continue is not None and not can_continue():
                raise PilotStopped("입력 전에 대리 플레이를 멈췄어요.")
            get_owner = getattr(api, "get_window_owner", None)

            def owner() -> tuple[int, int]:
                if not callable(get_owner):
                    return 0, _safe_window_pid(api, h)
                try:
                    tid, pid = get_owner(h)
                except (OSError, RuntimeError, TypeError, ValueError, OverflowError, ctypes.ArgumentError) as exc:
                    raise PilotError("대상 창을 확인하지 못해 입력을 멈췄어요.") from exc
                if not tid or not pid:
                    raise PilotError("대상 창을 확인하지 못해 입력을 멈췄어요.")
                return tid, pid

            selected = owner()
            if expected_owner is not None and selected != expected_owner:
                raise PilotError("창을 고른 뒤 대상이 바뀌어 입력을 멈췄어요.")

            def check_owner(*, repeated: bool = False) -> bool:
                # 창을 앞으로 가져오거나 커서를 옮기는 사이에도 멈출 수 있어요.
                # 이미 누른 건 떼고, 더블클릭과 스크롤에서 남은 입력만 건너뛰어요.
                if repeated and can_continue is not None and not can_continue():
                    return False
                try:
                    same_owner = owner() == selected
                except PilotError:
                    if repeated and can_continue is not None and not can_continue():
                        return False
                    raise
                if can_continue is not None and not can_continue():
                    if repeated:
                        return False
                    raise PilotStopped("입력 전에 대리 플레이를 멈췄어요.")
                if not same_owner:
                    raise PilotError("대상 창이 바뀌어서 입력을 멈췄어요. 창을 다시 골라 주세요.")
                return True

            left, top, right, bottom = self.validate_target_window(h)
            target_root = int(api.get_root_window(h) or h)
            is_pointer = atype in ("click", "double_click", "right_click", "scroll")
            orig_pos: tuple[int, int] | None = None
            orig_was_outside = False
            if is_pointer:
                mb_fn = getattr(api, "is_mouse_button_pressed", None)
                if callable(mb_fn) and bool(mb_fn()):
                    raise PilotError("마우스 버튼이 눌려 있어 입력을 건너뛰었어요.")
                mod_fn = getattr(api, "is_modifier_pressed", None)
                if callable(mod_fn) and bool(mod_fn()):
                    raise PilotError("보조키(Ctrl/Alt/Shift/Win)가 눌려 있어 입력을 건너뛰었어요.")
                try:
                    raw_orig = api.get_cursor_pos()
                    if raw_orig is not None:
                        orig_pos = (int(raw_orig[0]), int(raw_orig[1]))
                        orig_hit = int(api.window_from_point(orig_pos[0], orig_pos[1]) or 0)
                        orig_root = int(api.get_root_window(orig_hit) or orig_hit) if orig_hit else 0
                        orig_was_outside = (not orig_root) or (orig_root not in (h, target_root))
                except Exception:
                    orig_pos = None
                    orig_was_outside = False
            try:
                fg = int(api.get_foreground_window() or 0)
                fg_root = int(api.get_root_window(fg) or fg) if fg else 0
            except Exception:
                fg = 0
                fg_root = 0
            if fg != h and fg_root != target_root:
                idle_fn = getattr(api, "get_idle_seconds", None)
                if callable(idle_fn):
                    try:
                        idle_sec = idle_fn()
                    except Exception:
                        idle_sec = None
                    if idle_sec is not None and float(idle_sec) < _RECENT_INPUT_DEFER_SEC:
                        raise PilotError("다른 창에서 방금 입력 중이라 잠시 대기했어요.")
                check_owner()
                try:
                    api.set_foreground_window(h)
                except Exception:
                    pass
                self._sleep(0.12)
                left, top, right, bottom = self.validate_target_window(h)
                target_root = int(api.get_root_window(h) or h)

            if is_pointer:
                moved = False
                sent_input = False
                restored_pos: tuple[int, int] | None = None
                px = 0
                py = 0
                try:
                    move_lock = _get_window_move_lock()
                    move_locked = False
                    if move_lock is not None:
                        try:
                            move_locked = bool(move_lock.acquire(timeout=0.3))
                        except Exception:
                            move_locked = False
                    try:
                        left, top, right, bottom = self.validate_target_window(h)
                        target_root = int(api.get_root_window(h) or h)
                        target_pid = _safe_window_pid(api, h)
                        width = right - left
                        height = bottom - top
                        px = max(left, min(right - 1, int(round(left + float(clean["x"]) * width))))
                        py = max(top, min(bottom - 1, int(round(top + float(clean["y"]) * height))))
                        hit = int(api.window_from_point(px, py) or 0)
                        hit_root = int(api.get_root_window(hit) or hit) if hit else 0
                        if not self._is_allowed_hit_window(api, h, target_root, target_pid, hit_root):
                            raise PilotError(
                                "게임 창이 다른 창에 가려져 있어 클릭할 수 없어요. 게임 창을 앞으로 가져온 뒤 다시 시도해 주세요."
                            )
                        check_owner()
                        if not api.set_cursor_pos(px, py):
                            raise PilotError("마우스 커서를 이동하지 못했습니다.")
                        moved = True
                        self._sleep(0.025)
                        cur_after = api.get_cursor_pos()
                        if cur_after is None or math.hypot(int(cur_after[0]) - px, int(cur_after[1]) - py) > 2.0:
                            raise PilotError("마우스 커서가 목표 위치에 도달하지 못해 클릭을 취소했어요.")
                        hit_after = int(api.window_from_point(px, py) or 0)
                        hit_after_root = int(api.get_root_window(hit_after) or hit_after) if hit_after else 0
                        if not self._is_allowed_hit_window(api, h, target_root, target_pid, hit_after_root):
                            raise PilotError(
                                "클릭 직전 게임 창이 다른 창에 가려져 입력을 취소했어요. 게임 창을 앞으로 가져온 뒤 다시 시도해 주세요."
                            )

                        if atype == "scroll":
                            amt = max(1, int(clean.get("amount") or 3))
                            direction = str(clean.get("direction") or "down")
                            step_delta = WHEEL_DELTA if direction == "up" else -WHEEL_DELTA
                            mouse_data = ctypes.c_uint32(step_delta & 0xFFFFFFFF).value
                            for s_idx in range(amt):
                                if s_idx > 0:
                                    self._sleep(0.01)
                                if not check_owner(repeated=s_idx > 0):
                                    break
                                sent_input = True
                                sent = int(api.send_mouse(MOUSEEVENTF_WHEEL, mouse_data))
                                if sent <= 0:
                                    raise PilotError("마우스 스크롤 입력 전송에 실패했습니다.")
                        else:
                            swap_fn = getattr(api, "is_mouse_swapped", None)
                            swapped = False
                            if callable(swap_fn):
                                try:
                                    swapped = bool(swap_fn())
                                except Exception:
                                    swapped = False
                            want_right = atype == "right_click"
                            if swapped:
                                want_right = not want_right
                            down_flag = MOUSEEVENTF_RIGHTDOWN if want_right else MOUSEEVENTF_LEFTDOWN
                            up_flag = MOUSEEVENTF_RIGHTUP if want_right else MOUSEEVENTF_LEFTUP
                            clicks = 2 if atype == "double_click" else 1
                            for c_idx in range(clicks):
                                if c_idx > 0:
                                    self._sleep(0.06)
                                if not check_owner(repeated=c_idx > 0):
                                    break
                                sent_input = True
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
                    finally:
                        if move_locked and move_lock is not None:
                            try:
                                move_lock.release()
                            except Exception:
                                pass
                finally:
                    if moved and orig_was_outside and orig_pos is not None:
                        if sent_input:
                            try:
                                self._sleep(0.04)
                            except Exception:
                                pass
                        try:
                            if api.set_cursor_pos(orig_pos[0], orig_pos[1]):
                                restored_pos = orig_pos
                        except Exception:
                            restored_pos = None
                self._last_cursor_pos = restored_pos if restored_pos is not None else (px, py)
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
            check_owner()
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

    def advance_dialogue(
        self, hwnd: int, method: str = "click", *, expected_owner: tuple[int, int] | None = None,
        can_continue: Callable[[], bool] | None = None,
    ) -> dict[str, Any]:
        """API 호출 없이 대사 넘기기 입력을 1회 실행합니다."""
        mode = str(method or "").strip().lower()
        if mode not in ("click", "key"):
            raise PilotError("지원하지 않는 대사 넘기기 방식입니다 (click 또는 key만 가능해요).")
        if mode == "key":
            act = {"type": "key", "key": "space", "reason": "대사 넘기기 (Space)", "needs_confirm": False}
        else:
            act = {"type": "click", "x": 0.5, "y": 0.78, "reason": "대사 넘기기 (클릭)", "needs_confirm": False}
        opts: dict[str, Any] = {}
        if expected_owner is not None:
            opts["expected_owner"] = expected_owner
        if can_continue is not None:
            opts["can_continue"] = can_continue
        return self.execute_action(hwnd, act, **opts)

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

    def check_mouse_interrupt(
        self,
        game_hwnd: int | None = None,
        dpi: int = 96,
        *,
        threshold_px: int | None = None,
    ) -> bool:
        """사용자가 마우스를 임계 거리 이상 움직였는지 확인합니다.

        game_hwnd가 주어지면 현재 커서 아래 루트 창이 해당 게임 창일 때만 True를 반환합니다.
        """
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
        cx, cy = int(cur[0]), int(cur[1])
        gh = 0
        if game_hwnd is not None:
            try:
                gh = int(game_hwnd or 0)
            except (TypeError, ValueError):
                gh = 0
        if gh > 0:
            try:
                hit = int(self._api.window_from_point(cx, cy) or 0)
                hit_root = int(self._api.get_root_window(hit) or hit) if hit else 0
                target_root = int(self._api.get_root_window(gh) or gh)
            except Exception:
                return False
            if not hit_root or hit_root not in (gh, target_root):
                return False
        if threshold_px is not None:
            eff_threshold = max(1, int(threshold_px))
        else:
            try:
                dpi_val = int(dpi) if dpi else 96
            except (TypeError, ValueError):
                dpi_val = 96
            eff_threshold = max(24, round(32 * dpi_val / 96))
        dist = math.hypot(cx - anchor[0], cy - anchor[1])
        return dist >= eff_threshold
