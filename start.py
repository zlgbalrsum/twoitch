"""투위치 실행 진입점."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
from collections.abc import Callable
import contextlib
import ctypes
from ctypes import wintypes
import errno
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import webbrowser

from app import brand, features, report, updates
from app.features import keyvault
from app.appearance import shown_theme, write_window_theme
from app.capture import list_windows
from app.config import ConfigStore, get_data_dir
from app.dock import WindowDocker
from app.engine import WatcherEngine
from app.hotkeys import HotkeyManager, key_names
from app.instance import InstanceLock, entry_url
from app.server import (
    DEFAULT_PORT,
    MAX_PORT_SCAN,
    NoFreePort,
    THEME_CHROME_PALETTE,
    build_chromium_theme_prefs,
    create_server,
    set_launched_window_theme,
)

SPI_GETWORKAREA = 0x0030
_MONITOR_DEFAULTTOPRIMARY = 1
_MDT_EFFECTIVE_DPI = 0
_SM_XVIRTUALSCREEN = 76
_SM_YVIRTUALSCREEN = 77
_SM_CXVIRTUALSCREEN = 78
_SM_CYVIRTUALSCREEN = 79
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_SHOWWINDOW = 0x0040
_MIN_VISIBLE_OVERLAP_PX = 200
_DPI_AWARE: bool = False
_KEPT_HANDLERS: list[object] = []


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


def _get_work_area() -> tuple[int, int, int, int] | None:
    """Windows 기본 모니터의 작업영역(left, top, right, bottom)을 반환합니다."""
    if os.name != "nt":
        return None
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SystemParametersInfoW.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            ctypes.c_void_p,
            wintypes.UINT,
        ]
        user32.SystemParametersInfoW.restype = wintypes.BOOL
        rect = _RECT()
        if not user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return None
        if rect.right <= rect.left or rect.bottom <= rect.top:
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
    except Exception:
        return None


def _get_monitor_rects() -> list[tuple[int, int, int, int]]:
    """켜져 있는 모니터마다 (left, top, right, bottom). 못 읽으면 빈 목록."""
    if os.name != "nt":
        return []
    found: list[tuple[int, int, int, int]] = []
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(_RECT), wintypes.LPARAM)

        def _cb(_mon: int, _dc: int, rect: "ctypes._Pointer[_RECT]", _lparam: int) -> bool:
            r = rect.contents
            found.append((int(r.left), int(r.top), int(r.right), int(r.bottom)))
            return True

        user32.EnumDisplayMonitors.argtypes = [wintypes.HDC, ctypes.POINTER(_RECT), cb_type, wintypes.LPARAM]
        user32.EnumDisplayMonitors.restype = wintypes.BOOL
        user32.EnumDisplayMonitors(None, None, cb_type(_cb), 0)
    except Exception:
        return []
    return found


def _get_primary_dpi_scale() -> float:
    """DPI 인식 프로세스에서 기본 모니터 배율(1.0~4.0)을 반환합니다."""
    if os.name != "nt" or not _DPI_AWARE:
        return 1.0
    dpi = 0
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        try:
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = wintypes.HMONITOR
            hmon = user32.MonitorFromPoint(wintypes.POINT(0, 0), _MONITOR_DEFAULTTOPRIMARY)
            if hmon:
                shcore = ctypes.WinDLL("shcore", use_last_error=True)
                shcore.GetDpiForMonitor.argtypes = [
                    wintypes.HMONITOR,
                    ctypes.c_int,
                    ctypes.POINTER(wintypes.UINT),
                    ctypes.POINTER(wintypes.UINT),
                ]
                shcore.GetDpiForMonitor.restype = ctypes.c_long
                dpi_x = wintypes.UINT(0)
                dpi_y = wintypes.UINT(0)
                if shcore.GetDpiForMonitor(hmon, _MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
                    dpi = int(dpi_x.value)
        except Exception:
            dpi = 0
        if dpi <= 0:
            try:
                user32.GetDpiForSystem.argtypes = []
                user32.GetDpiForSystem.restype = wintypes.UINT
                dpi = int(user32.GetDpiForSystem())
            except Exception:
                dpi = 0
    except Exception:
        return 1.0
    if dpi <= 0:
        return 1.0
    return max(1.0, min(4.0, dpi / 96.0))


def _compute_clamp_rect(
    rect: tuple[int, int, int, int],
    work: tuple[int, int, int, int],
    virtual: tuple[int, int, int, int] | None = None,
    scale: float = 1.0,
    monitors: list[tuple[int, int, int, int]] | None = None,
) -> tuple[int, int, int, int] | None:
    """창이 화면 밖으로 벗어났으면 기본 작업영역 오른쪽 절반의 (x, y, w, h)를, 정상이면 None을 반환합니다."""
    rl, rt, rr, rb = rect
    if rr - rl < 50 or rb - rt < 50:
        return None
    wl, wt, wr, wb = work
    if wr <= wl or wb <= wt:
        return None
    # 모니터가 계단 모양이면 전체를 감싼 네모 안에도 아무 모니터에 안 걸린 빈 구석이 있어, 모니터마다 따로 봐요.
    outer = virtual if (virtual is not None and virtual[2] > virtual[0] and virtual[3] > virtual[1]) else work
    seen = title_seen = False
    for vl, vt, vr, vb in monitors or [outer]:
        if min(rr, vr) - max(rl, vl) < _MIN_VISIBLE_OVERLAP_PX:
            continue
        seen = seen or min(rb, vb) - max(rt, vt) >= _MIN_VISIBLE_OVERLAP_PX
        title_seen = title_seen or vt <= rt < vb
    if seen and title_seen:
        return None
    eff_scale = max(1.0, min(4.0, float(scale or 1.0)))
    ww = wr - wl
    wh = wb - wt
    min_w = int(round(560 * eff_scale))
    max_w = int(round(960 * eff_scale))
    nw = min(ww, max(min(min_w, ww), min(max_w, ww // 2)))
    margin_y = int(round(20 * eff_scale))
    min_h = int(round(680 * eff_scale))
    nh = min(wh, max(min_h, wh - 2 * margin_y))
    nx = max(wl, wr - nw)
    ny = wt + margin_y
    if ny + nh > wb:
        ny = wt
        nh = wh
    return nx, ny, nw, nh


def _ensure_app_window_onscreen(
    title: str = brand.SHORT,
    timeout_sec: float = 6.0,
    stop_event: threading.Event | None = None,
) -> bool:
    """전용 앱 창이 화면 밖에 열렸을 때만 기본 작업영역 오른쪽 절반 안쪽으로 1회 이동합니다."""
    if os.name != "nt":
        return False
    target_title = str(title or "").strip()
    if not target_title:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        enum_cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_cb_type, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.IsZoomed.argtypes = [wintypes.HWND]
        user32.IsZoomed.restype = wintypes.BOOL
        user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetClassNameW.restype = ctypes.c_int
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetSystemMetrics.argtypes = [ctypes.c_int]
        user32.GetSystemMetrics.restype = ctypes.c_int
        user32.SetWindowPos.argtypes = [
            wintypes.HWND,
            wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.SetWindowPos.restype = wintypes.BOOL
    except Exception:
        return False

    deadline = time.monotonic() + max(0.0, float(timeout_sec))
    while True:
        if stop_event is not None and stop_event.is_set():
            return False
        try:
            work = _get_work_area()
            if work is not None:
                vx = int(user32.GetSystemMetrics(_SM_XVIRTUALSCREEN))
                vy = int(user32.GetSystemMetrics(_SM_YVIRTUALSCREEN))
                vw = int(user32.GetSystemMetrics(_SM_CXVIRTUALSCREEN))
                vh = int(user32.GetSystemMetrics(_SM_CYVIRTUALSCREEN))
                virtual = (vx, vy, vx + vw, vy + vh) if (vw > 0 and vh > 0) else work
                scale = _get_primary_dpi_scale()

                matches: list[tuple[int, tuple[int, int, int, int]]] = []

                def _cb(hwnd: int, _lparam: int) -> bool:
                    if not user32.IsWindowVisible(hwnd):
                        return True
                    if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
                        return True
                    cls_buf = ctypes.create_unicode_buffer(128)
                    cls_len = user32.GetClassNameW(hwnd, cls_buf, len(cls_buf))
                    if cls_len <= 0 or cls_buf.value != "Chrome_WidgetWin_1":
                        return True
                    t_len = user32.GetWindowTextLengthW(hwnd)
                    if t_len <= 0 or t_len > 256:
                        return True
                    t_buf = ctypes.create_unicode_buffer(t_len + 1)
                    user32.GetWindowTextW(hwnd, t_buf, len(t_buf))
                    win_title = t_buf.value.strip()
                    if win_title != target_title:
                        return True
                    rc = _RECT()
                    if user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                        rect = (int(rc.left), int(rc.top), int(rc.right), int(rc.bottom))
                        if rect[2] - rect[0] >= 50 and rect[3] - rect[1] >= 50:
                            matches.append((int(hwnd), rect))
                    return True

                cb = enum_cb_type(_cb)
                user32.EnumWindows(cb, 0)
                if matches:
                    moved = False
                    for hwnd, rect in matches:
                        target = _compute_clamp_rect(rect, work, virtual, scale=scale, monitors=_get_monitor_rects())
                        if target is not None:
                            nx, ny, nw, nh = target
                            if user32.SetWindowPos(
                                hwnd,
                                0,
                                nx,
                                ny,
                                nw,
                                nh,
                                _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_SHOWWINDOW,
                            ):
                                moved = True
                    return moved
        except Exception:
            return False

        rem = deadline - time.monotonic()
        if rem <= 0:
            return False
        wait_s = min(0.25, rem)
        if stop_event is not None:
            if stop_event.wait(wait_s):
                return False
        else:
            time.sleep(wait_s)


def find_app_browser() -> str | None:
    """Windows에서 --app 모드를 지원하는 Chromium 브라우저를 탐색합니다."""
    if os.name != "nt":
        for name in ("microsoft-edge", "msedge", "google-chrome", "chrome", "brave-browser", "brave"):
            found = shutil.which(name)
            if found:
                return found
        return None

    bases = [
        os.environ.get("PROGRAMFILES(X86)", "").strip(),
        os.environ.get("PROGRAMFILES", "").strip(),
        os.environ.get("LOCALAPPDATA", "").strip(),
    ]
    base_paths = [Path(b) for b in bases if b]

    candidates = [
        (("msedge", "msedge.exe"), ("Microsoft", "Edge", "Application", "msedge.exe")),
        (("chrome", "chrome.exe"), ("Google", "Chrome", "Application", "chrome.exe")),
        (("brave", "brave.exe"), ("BraveSoftware", "Brave-Browser", "Application", "brave.exe")),
    ]
    for which_names, rel_parts in candidates:
        for wn in which_names:
            found = shutil.which(wn)
            if found:
                return found
        for bp in base_paths:
            exe = bp.joinpath(*rel_parts)
            try:
                if exe.is_file():
                    return str(exe)
            except OSError:
                continue
    return None


def _is_win_file_locked(path: Path) -> bool:
    """Windows에서 파일이 다른 프로세스에 배타 잠금되어 있는지 비파괴적으로 확인합니다."""
    if os.name != "nt":
        return False
    try:
        if path.is_symlink():
            return True
        if not path.exists():
            return False
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateFileW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
            wintypes.DWORD,
            ctypes.c_void_p,
        ]
        kernel32.CreateFileW.restype = ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel32.CloseHandle.restype = wintypes.BOOL
        invalid = ctypes.c_void_p(-1).value
        handle = kernel32.CreateFileW(str(path), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)
        if handle in (None, 0, invalid):
            err = ctypes.get_last_error()
            return err != 2  # ERROR_FILE_NOT_FOUND 외(공유 위반 32 등)는 잠금으로 간주
        kernel32.CloseHandle(ctypes.c_void_p(handle))
        return False
    except Exception:
        return True


def sync_browser_profile_theme(profile_dir: Path | str, theme: str) -> bool:
    """Chromium app-profile이 미실행일 때만 Default/Preferences의 browser.theme를 원자적으로 갱신합니다."""
    prof = Path(profile_dir)
    if prof.is_symlink():
        return False
    if _is_win_file_locked(prof / "lockfile"):
        return False
    default_dir = prof / "Default"
    prefs_path = default_dir / "Preferences"
    if default_dir.is_symlink() or prefs_path.is_symlink():
        return False
    try:
        if prefs_path.exists():
            if not prefs_path.is_file():
                return False
            data = json.loads(prefs_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return False
            if "browser" in data and not isinstance(data["browser"], dict):
                return False
        else:
            default_dir.mkdir(parents=True, exist_ok=True)
            data = {}
    except Exception:
        return False

    browser_obj = data.setdefault("browser", {})
    browser_obj["theme"] = build_chromium_theme_prefs(theme)
    tmp_name: str | None = None
    try:
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        fd, tmp_name = tempfile.mkstemp(prefix=".Preferences.", suffix=".tmp", dir=str(default_dir))
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, prefs_path)
        tmp_name = None
        return True
    except Exception:
        if tmp_name:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
        return False


def _detect_profile_browser_theme(profile_dir: Path | str) -> str:
    """잠긴 프로필의 Default/Preferences browser.theme를 읽기 전용으로 확인해 테마 키를 반환합니다."""
    try:
        prof = Path(profile_dir)
        prefs_path = prof / "Default" / "Preferences"
        if prof.is_symlink() or (prof / "Default").is_symlink() or prefs_path.is_symlink():
            return ""
        if not prefs_path.is_file():
            return ""
        data = json.loads(prefs_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return ""
        # 폴더와 그 안의 캐시 경로를 함께 읽어요. 잘못된 값이면 기존 색 설정을 확인해요.
        extensions = data.get("extensions")
        theme = extensions.get("theme") if isinstance(extensions, dict) else None
        worn = theme.get("pack") if isinstance(theme, dict) else None
        if isinstance(worn, str) and worn:
            folder = Path(worn)
            if folder.name.lower() == "cached theme.pak":
                folder = folder.parent
            key, _, stamp = folder.name.partition("-")
            if (folder.parent.name == "window-theme" and key in ("default", "light")
                    and len(stamp) == 8 and all(c in "0123456789abcdef" for c in stamp)):
                return key
        browser_obj = data.get("browser")
        if not isinstance(browser_obj, dict):
            return ""
        bt = browser_obj.get("theme")
        if not isinstance(bt, dict):
            return ""
        for theme_key in THEME_CHROME_PALETTE:
            expected = build_chromium_theme_prefs(theme_key)
            if (
                bt.get("user_color2") == expected["user_color2"]
                and bt.get("color_scheme2") == expected["color_scheme2"]
            ):
                return str(theme_key)
    except Exception:
        pass
    return ""


def _read_saved_theme_readonly(data_dir: Path) -> str:
    cfg_path = Path(data_dir) / "config.json"
    try:
        if not cfg_path.is_file() or cfg_path.is_symlink():
            return ""
        obj = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        if isinstance(obj, dict):
            return str(obj.get("theme") or "").strip()
    except Exception:
        pass
    return ""


def open_app_window(url: str, data_dir: Path, prefer_tab: bool = False, theme: str | None = None) -> str:
    """주소창 없는 전용 앱 창(오른쪽 절반)으로 열거나 기본 브라우저 탭으로 엽니다."""
    if prefer_tab:
        webbrowser.open(url)
        return "tab"
    browser = find_app_browser()
    if not browser:
        webbrowser.open(url)
        return "tab"

    try:
        profile_dir = Path(data_dir) / "app-profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        area = _get_work_area()
        if area is not None:
            left, top, right, bottom = area
            scale = max(1.0, float(_get_primary_dpi_scale() or 1.0))
            l_dip = int(round(left / scale))
            t_dip = int(round(top / scale))
            r_dip = int(round(right / scale))
            b_dip = int(round(bottom / scale))
            avail_w = max(400, r_dip - l_dip)
            avail_h = max(480, b_dip - t_dip)
            width = min(avail_w, max(560, min(960, avail_w // 2)))
            height = min(avail_h, max(680, avail_h - 40))
            x = max(l_dip, r_dip - width)
            y = t_dip + 20
            if y + height > b_dip:
                y = t_dip
                height = avail_h
            geom_args = [f"--window-size={width},{height}", f"--window-position={x},{y}"]
        else:
            geom_args = ["--window-size=680,920"]

        eff_theme = str(theme).strip() if (theme is not None and str(theme).strip()) else _read_saved_theme_readonly(Path(data_dir))
        if not eff_theme:
            eff_theme = "default"
        eff_theme = shown_theme(eff_theme)
        window_theme = write_window_theme(profile_dir, eff_theme)
        synced_theme = False
        try:
            synced_theme = sync_browser_profile_theme(profile_dir, eff_theme)
        except Exception:
            synced_theme = False

        cmd = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            *geom_args,
            "--no-first-run",
            "--no-default-browser-check",
            # 새 프로필이면 Edge가 PC의 Microsoft 계정으로 저절로 로그인하고 동기화 안내를 앱 위에 띄워요.
            "--disable-features=msImplicitSignin",
        ]
        if window_theme is not None:
            cmd.append(f"--load-extension={window_theme}")
        popen_kwargs: dict[str, object] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[call-overload]
        if synced_theme:
            set_launched_window_theme(eff_theme)
        else:
            detected_theme = _detect_profile_browser_theme(profile_dir)
            if detected_theme:
                set_launched_window_theme(detected_theme)
        return "app"
    except Exception:
        webbrowser.open(url)
        return "tab"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="투위치 로컬 서버를 실행합니다.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"시작 포트 (기본: {DEFAULT_PORT}, 점유 시 자동 탐색)")
    parser.add_argument("--no-browser", action="store_true", help="실행 시 브라우저 창을 자동으로 열지 않습니다.")
    parser.add_argument("--tab", action="store_true", help="전용 앱 창 대신 기본 브라우저 일반 탭으로 엽니다.")
    parser.add_argument("--report", action="store_true", help="켜지 않고 문제 기록 파일(문제-기록.txt)만 만듭니다. 키 · 대사 · 화면은 넣지 않아요.")
    return parser.parse_args(argv)


def _enable_dpi_awareness() -> None:
    """Windows 고DPI 환경에서 창 좌표와 캡처 좌표가 어긋나지 않도록 조기 설정합니다."""
    global _DPI_AWARE
    if os.name != "nt":
        _DPI_AWARE = False
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            _DPI_AWARE = True
    except Exception:
        pass


def _console_close_handler(cleanup: Callable[[], None]) -> Callable[[int], bool]:
    """콘솔 창 닫기(2) · 로그아웃(5) · 윈도우 종료(6) 신호가 오면 cleanup 을 부릅니다. 윈도우가 5초쯤 기다려 줘요."""

    def _handle(signal: int) -> bool:
        if signal in (2, 5, 6):
            with contextlib.suppress(Exception):
                cleanup()
        return False

    return _handle


def _put_away(docker: WindowDocker, engine: WatcherEngine) -> None:
    """콘솔이 닫힐 때 꼭 할 일: 모아 둔 답을 쓰고, 옮겨 둔 게임 창을 돌려놔요."""
    try:
        engine.save_unsaved()
    finally:
        docker.shutdown()


def _watch_console_close(cleanup: Callable[[], None]) -> Callable[[], None] | None:
    if os.name != "nt":
        return
    try:
        handler = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)(_console_close_handler(cleanup))
        kernel = ctypes.WinDLL("kernel32")
        if not kernel.SetConsoleCtrlHandler(handler, True):
            return None
        _KEPT_HANDLERS.append(handler)  # 지워지면 신호가 왔을 때 죽어요.
        def unregister() -> None:
            if handler in _KEPT_HANDLERS and kernel.SetConsoleCtrlHandler(handler, False):
                _KEPT_HANDLERS.remove(handler)
        return unregister
    except Exception:
        pass


def _use_safe_console() -> None:
    """출력을 파일로 돌리거나 옛 콘솔에서 켜도, 못 찍는 글자 때문에 꺼지지 않게 합니다."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="replace", line_buffering=True)
            except (OSError, ValueError):
                pass


def _tell_entry(entry: str, args: argparse.Namespace) -> None:
    if args.tab or args.no_browser:
        print(f"브라우저로 열 때는 이 주소를 써요. 열쇠가 들어 있으니 방송이나 다른 사람에게 보이지 마세요: {entry}")


def _open_running_instance(lock: InstanceLock, args: argparse.Namespace, pair: tuple[int, str] | None = None) -> int:
    port, key = pair if pair is not None else lock.find_running()
    if not port:
        print("투위치가 이미 켜져 있는데 응답이 없어요. 잠시 뒤 다시 켜거나, 먼저 켠 창을 닫아 주세요.")
        return 1
    url = f"http://127.0.0.1:{port}"
    entry = entry_url(port, key)
    print(f"투위치가 이미 켜져 있어요: {url}")
    _tell_entry(entry, args)
    if not args.no_browser:
        open_app_window(entry, get_data_dir(), prefer_tab=args.tab)
    return 0


def _explain_start_error(exc: OSError, args: argparse.Namespace) -> str:
    if isinstance(exc, NoFreePort):
        first = max(1024, min(65535, int(args.port)))
        end = min(first + MAX_PORT_SCAN, 65535)
        number = getattr(exc.__cause__, "winerror", None) or getattr(exc.__cause__, "errno", None)
        cause = f" (오류 번호 {number})" if number else ""
        return (
            f"[켜지 못했어요] 내 PC의 포트 {first}~{end}을 사용할 수 없어요.{cause}\n"
            "PC 를 다시 켜거나, 명령 창에서 run.bat --port 19000 처럼 다른 번호로 켜 주세요."
        )
    full = getattr(exc, "winerror", None) == 112 or exc.errno == errno.ENOSPC
    todo = (
        "디스크에 빈자리가 없어요. 자리를 비운 뒤 다시 켜 주세요."
        if full
        else "이 폴더가 읽기 전용이거나, 백신 · 동기화 프로그램이 막고 있거나, 같은 이름의 파일이 있는지 봐 주세요."
    )
    if not full and exc.filename is None and exc.errno not in (errno.EACCES, errno.EROFS, errno.EPERM):
        return f"[켜지 못했어요] 준비하는 동안 오류가 났어요. 오류 번호 {exc.errno or '미확인'}"
    return f"[켜지 못했어요] 자료 폴더에 저장하지 못해요: {exc.filename or get_data_dir()}\n{todo}\n자세한 까닭: {exc}"


def main(argv: list[str] | None = None) -> int:
    _use_safe_console()
    _enable_dpi_awareness()
    args = parse_args(argv)
    lock = InstanceLock(get_data_dir())
    try:
        if args.report:
            made = report.write(get_data_dir(), lock.find_running_port(wait_sec=0))
            print(f"문제 기록을 만들었어요: {made}")
            print("이 파일을 AI 나 도와줄 사람에게 보여 주세요.")
            return 0
        if not lock.acquire():
            pair = lock.find_running()
            if pair[0] or not lock.acquire():
                return _open_running_instance(lock, args, pair)
        return _run(args, lock)
    except KeyboardInterrupt:
        return 0
    except OSError as exc:
        if getattr(args, "started", False):
            raise  # 잘 켜진 뒤에 난 오류예요.
        print(_explain_start_error(exc, args))
        return 1
    finally:
        lock.release()


_VIEWER_POLL_SEC = 1.0


def _tell_new_version(store: ConfigStore, engine: WatcherEngine, stopped: threading.Event) -> None:
    """새 판이 있으면 콘솔에 한 줄 적고, 화면이 열리면 안내도 한 번 띄웁니다."""
    if not store.get_config().get("update_check", True):
        return
    found = updates.newer_version(store.path.parent)
    if not found:
        return
    text = f"투위치 새 판 {found} 이 나왔어요. 처음 받은 곳(GitHub 의 Releases)에서 내려받을 수 있어요."
    print(text)
    while not stopped.wait(_VIEWER_POLL_SEC):
        if engine.has_viewer():
            engine.emit_notice(text, "info")
            return


def _run(args: argparse.Namespace, lock: InstanceLock) -> int:
    store = ConfigStore()
    keyvault.start(store)
    engine = WatcherEngine(store, port=args.port)
    docker = hotkeys = None
    started = False
    unwatch = None
    server = None
    timer: threading.Timer | None = None
    stop_clamp = threading.Event()
    access_key = secrets.token_urlsafe(24)  # 켤 때마다 새로 만드는 로컬 열쇠
    try:
        docker = WindowDocker(state_file=store.path.parent / "dock_state.json")
        hotkeys = HotkeyManager(
            on_f8=lambda: engine.capture_now(),
            on_f9=lambda: engine.set_paused(None),
        )
        server, port = create_server(
            store,
            engine,
            preferred_port=args.port,
            logs_dir=store.path.parent / "logs",
            docker=docker,
            access_key=access_key,
        )
        def closing() -> None:
            try:
                _put_away(docker, engine)
            finally:
                lock.clear_registration()
        unwatch = _watch_console_close(closing)
        with contextlib.suppress(OSError):  # 창을 못 골라도 켜지는 데는 지장이 없어요.
            engine.suggest_window(list_windows())
        features.bind(engine, store, hotkeys)
        engine.attach_hotkeys(hotkeys)
        names = key_names(store.get_config())
        started = args.started = True
        lock.publish_port(port, access_key)
        threading.Thread(target=_tell_new_version, args=(store, engine, stop_clamp), name="new-version", daemon=True).start()
        url = f"http://127.0.0.1:{port}"
        entry = entry_url(port, access_key)
        print(f"투위치 서버를 시작했어요: {url}")
        _tell_entry(entry, args)
        keys = " · ".join(f"{names[k]}({what})" for k, what in (("capture", "즉시 반응"), ("pause", "일시정지")) if names[k])
        print(f"전역 단축키 — {keys}는 보기나 대리 플레이를 하는 동안만 써요." if keys else "전역 단축키는 모두 꺼 뒀어요.")
        print("종료하려면 이 창에서 Ctrl+C를 누르세요.")
        if not args.no_browser:

            def _launch_browser() -> None:
                if stop_clamp.is_set():
                    return
                cur_theme = str(store.get_config().get("theme") or "folklore")
                mode = open_app_window(entry, store.path.parent, prefer_tab=args.tab, theme=cur_theme)
                if mode == "app" and not stop_clamp.is_set():
                    clamp_thread = threading.Thread(
                        target=_ensure_app_window_onscreen,
                        kwargs={"title": brand.SHORT, "timeout_sec": 6.0, "stop_event": stop_clamp},
                        name="app-window-clamp",
                        daemon=True,
                    )
                    clamp_thread.start()

            timer = threading.Timer(0.4, _launch_browser)
            timer.daemon = True
            timer.start()
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n종료 요청을 받았어요. 정리 중...")
    finally:
        stop_clamp.set()
        if timer is not None:
            timer.cancel()
        cleanup = [
            unwatch, docker.shutdown if docker is not None else None, lambda: engine.attach_hotkeys(None),
            hotkeys.stop if hotkeys is not None else None, engine.stop, engine.shutdown,
            server.server_close if server is not None else None,
        ]
        for finish in cleanup:
            if finish is not None:
                with contextlib.suppress(Exception):
                    finish()
        if started:
            if engine.spent_text():
                print(engine.spent_text())
            print("투위치를 종료했어요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
