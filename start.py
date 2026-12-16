"""투위치 실행 진입점."""

from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import threading
import webbrowser

from app.config import ConfigStore
from app.dock import WindowDocker
from app.engine import WatcherEngine
from app.hotkeys import HotkeyManager
from app.server import DEFAULT_PORT, create_server

SPI_GETWORKAREA = 0x0030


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


def open_app_window(url: str, data_dir: Path, prefer_tab: bool = False) -> str:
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
            width = max(560, min(960, (right - left) // 2))
            height = max(680, bottom - top)
            x = right - width
            y = top
            geom_args = [f"--window-size={width},{height}", f"--window-position={x},{y}"]
        else:
            geom_args = ["--window-size=680,920"]

        cmd = [
            browser,
            f"--app={url}",
            f"--user-data-dir={profile_dir}",
            *geom_args,
            "--no-first-run",
            "--no-default-browser-check",
        ]
        popen_kwargs: dict[str, object] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(cmd, **popen_kwargs)  # type: ignore[call-overload]
        return "app"
    except Exception:
        webbrowser.open(url)
        return "tab"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="투위치 로컬 서버를 실행합니다.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"시작 포트 (기본: {DEFAULT_PORT}, 점유 시 자동 탐색)")
    parser.add_argument("--no-browser", action="store_true", help="실행 시 브라우저 창을 자동으로 열지 않습니다.")
    parser.add_argument("--tab", action="store_true", help="전용 앱 창 대신 기본 브라우저 일반 탭으로 엽니다.")
    return parser.parse_args(argv)


def _enable_dpi_awareness() -> None:
    """Windows 고DPI 환경에서 창 좌표와 캡처 좌표가 어긋나지 않도록 조기 설정합니다."""
    if os.name != "nt":
        return
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    _enable_dpi_awareness()
    args = parse_args(argv)
    store = ConfigStore()
    engine = WatcherEngine(store, port=args.port)
    docker = WindowDocker()
    hotkeys = HotkeyManager(
        on_f8=lambda: engine.capture_now(),
        on_f9=lambda: engine.set_paused(None),
    )
    server = None
    timer: threading.Timer | None = None
    try:
        server, port = create_server(store, engine, preferred_port=args.port, docker=docker)
        hk_status = hotkeys.start()
        engine.set_hotkeys_status(hk_status)
        url = f"http://127.0.0.1:{port}"
        print(f"투위치 서버를 시작했어요: {url}")
        print(f"전역 단축키 — F8(즉시 반응): {'사용 가능' if hk_status['f8'] else '등록 안 됨'} / F9(일시정지): {'사용 가능' if hk_status['f9'] else '등록 안 됨'}")
        print("종료하려면 이 창에서 Ctrl+C를 누르세요.")
        if not args.no_browser:
            timer = threading.Timer(
                0.4,
                open_app_window,
                args=(url, store.path.parent),
                kwargs={"prefer_tab": args.tab},
            )
            timer.daemon = True
            timer.start()
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print("\n종료 요청을 받았어요. 정리 중...")
    finally:
        if timer is not None:
            timer.cancel()
        try:
            docker.shutdown()
        except Exception:
            pass
        hotkeys.stop()
        engine.stop()
        engine.shutdown()
        if server is not None:
            server.server_close()
        print("투위치를 종료했어요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
