"""Windows 전역 단축키 (F8 즉시 캡처, F9 일시정지 토글)."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading
import time
from typing import Any, Callable

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000
MOD_NOREPEAT = 0x4000
VK_F8 = 0x77
VK_F9 = 0x78
HOTKEY_ID_F8 = 1
HOTKEY_ID_F9 = 2
DEBOUNCE_SEC = 0.35


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", _POINT),
    ]


class HotkeyManager:
    """별도 데몬 스레드에서 F8/F9 전역 단축키를 수신합니다."""

    def __init__(
        self,
        on_f8: Callable[[], None] | None = None,
        on_f9: Callable[[], None] | None = None,
    ) -> None:
        self._on_f8 = on_f8
        self._on_f9 = on_f9
        self._thread: threading.Thread | None = None
        self._tid: int = 0
        self._started_event = threading.Event()
        self._ready = threading.Event()
        self._status: dict[str, bool] = {"f8": False, "f9": False}
        self._last_fire: dict[int, float] = {}
        self._stopped = False

    @property
    def status(self) -> dict[str, bool]:
        return dict(self._status)

    def start(self) -> dict[str, bool]:
        if os.name != "nt":
            return dict(self._status)
        if self._thread is not None and self._thread.is_alive():
            return dict(self._status)
        self._stopped = False
        self._tid = 0
        self._started_event.clear()
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="hotkey-loop", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=2.0)
        return dict(self._status)

    def stop(self) -> None:
        self._stopped = True
        t = self._thread
        if os.name == "nt" and t is not None and t.is_alive() and not self._tid:
            self._started_event.wait(timeout=0.5)
        tid = self._tid
        if os.name == "nt" and tid:
            try:
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                user32.PostThreadMessageW.argtypes = [
                    wintypes.DWORD,
                    wintypes.UINT,
                    wintypes.WPARAM,
                    wintypes.LPARAM,
                ]
                user32.PostThreadMessageW.restype = wintypes.BOOL
                user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        if t is None or not t.is_alive():
            self._thread = None
            self._tid = 0
            self._status = {"f8": False, "f9": False}

    def _run(self) -> None:
        user32: Any = None
        reg_f8 = False
        reg_f9 = False
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            kernel32.GetCurrentThreadId.argtypes = []
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD

            user32.RegisterHotKey.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                wintypes.UINT,
                wintypes.UINT,
            ]
            user32.RegisterHotKey.restype = wintypes.BOOL

            user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.UnregisterHotKey.restype = wintypes.BOOL

            user32.PeekMessageW.argtypes = [
                ctypes.POINTER(_MSG),
                wintypes.HWND,
                wintypes.UINT,
                wintypes.UINT,
                wintypes.UINT,
            ]
            user32.PeekMessageW.restype = wintypes.BOOL

            user32.GetMessageW.argtypes = [
                ctypes.POINTER(_MSG),
                wintypes.HWND,
                wintypes.UINT,
                wintypes.UINT,
            ]
            user32.GetMessageW.restype = ctypes.c_int

            self._tid = int(kernel32.GetCurrentThreadId())
            # 스레드 메시지 큐 초기화 보장
            msg = _MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)
            self._started_event.set()

            reg_f8 = bool(user32.RegisterHotKey(None, HOTKEY_ID_F8, MOD_NOREPEAT, VK_F8))
            reg_f9 = bool(user32.RegisterHotKey(None, HOTKEY_ID_F9, MOD_NOREPEAT, VK_F9))
            self._status = {"f8": reg_f8, "f9": reg_f9}
            self._ready.set()

            if not (reg_f8 or reg_f9) or self._stopped:
                return

            while not self._stopped:
                ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    hid = int(msg.wParam)
                    now = time.monotonic()
                    if now - self._last_fire.get(hid, 0.0) < DEBOUNCE_SEC:
                        continue
                    self._last_fire[hid] = now
                    try:
                        if hid == HOTKEY_ID_F8 and self._on_f8 is not None:
                            cb = self._on_f8

                            def _run_f8(fn: Callable[[], None] = cb) -> None:
                                try:
                                    fn()
                                except Exception:
                                    pass

                            threading.Thread(target=_run_f8, name="hotkey-f8", daemon=True).start()
                        elif hid == HOTKEY_ID_F9 and self._on_f9 is not None:
                            self._on_f9()
                    except Exception:
                        pass
        except Exception:
            self._status = {"f8": False, "f9": False}
            self._started_event.set()
            self._ready.set()
        finally:
            self._started_event.set()
            if user32 is not None:
                try:
                    if reg_f8:
                        user32.UnregisterHotKey(None, HOTKEY_ID_F8)
                    if reg_f9:
                        user32.UnregisterHotKey(None, HOTKEY_ID_F9)
                except Exception:
                    pass
