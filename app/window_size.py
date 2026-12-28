"""투위치 전용 창을 맞춰요. 게임·일반 브라우저·다른 프로필은 대상이 아니에요."""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from dataclasses import asdict, dataclass, replace
import json
import os
from pathlib import Path
import threading
import time

from . import brand
from .dock import (
    _Win32Api, SW_MAXIMIZE, SW_RESTORE, SWP_NOZORDER, SWP_NOACTIVATE,
    SWP_ASYNCWINDOWPOS, SWP_NOSIZE, SWP_NOMOVE, WINDOW_MOVE_LOCK,
)
from .storage import atomic_write_json


@dataclass(frozen=True)
class Size:
    # x·y는 화면의 실제 위치, 폭·높이는 창 테두리까지 포함한 100% 눈금이에요.
    x: int
    y: int
    width: int
    height: int
    locked: bool = False
    maximized: bool = False


@dataclass(frozen=True)
class Desk:
    left: int
    top: int
    right: int
    bottom: int
    dpi: int

    @property
    def width(self) -> int:
        return max(1, round((self.right - self.left) * 96 / self.dpi))

    @property
    def height(self) -> int:
        return max(1, round((self.bottom - self.top) * 96 / self.dpi))

    def rect(self, want: Size) -> tuple[int, int, int, int]:
        """작업 표시줄을 비우고, 가능한 한 창의 왼쪽 위를 그대로 둬요."""
        wide = min(self.right - self.left, round(want.width * self.dpi / 96))
        tall = min(self.bottom - self.top, round(want.height * self.dpi / 96))
        return (max(self.left, min(want.x, self.right - wide)),
                max(self.top, min(want.y, self.bottom - tall)), wide, tall)

    def default(self) -> Size:
        wide = min(self.width, max(560, min(960, self.width // 2)))
        tall = min(self.height, max(680, self.height - 40))
        return Size(self.right - round(wide * self.dpi / 96),
                    self.top + round((20 if tall + 20 <= self.height else 0) * self.dpi / 96), wide, tall)


def read_size(folder: Path) -> Size | None:
    path = folder / "window-size.json"
    try:
        if path.is_symlink() or path.stat().st_size > 2048:
            return None
        item = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(item, dict) or set(item) != set(Size.__annotations__):
            return None
        if any(type(item[k]) is not int for k in ("x", "y", "width", "height")):
            return None
        if any(type(item[k]) is not bool for k in ("maximized", "locked")):
            return None
        size = Size(**item)
        if (max(abs(size.x), abs(size.y)) <= 1_000_000
                and 50 <= size.width <= 16384 and 50 <= size.height <= 16384):
            # 손으로 너무 좁혀 닫아도 다음에는 다시 설정을 열 수 있는 폭을 확보해요.
            return replace(size, width=max(320, size.width), height=max(300, size.height))
    except (OSError, ValueError, TypeError):
        pass
    return None


def requested(size: Size, area: Desk, body: dict) -> Size:
    mode = body.get("mode")
    if mode == "lock" and set(body) == {"mode", "locked"} and type(body["locked"]) is bool:
        return replace(size, locked=body["locked"])
    normal = replace(size, maximized=False)
    if mode == "size" and set(body) == {"mode", "width", "height"}:
        wide, tall = body["width"], body["height"]
        if type(wide) is int and type(tall) is int and 360 <= wide <= 16384 and 360 <= tall <= 16384:
            return replace(normal, width=wide, height=tall)
        raise ValueError("가로와 세로에 360~16384 사이의 정수를 입력해 주세요.")
    if set(body) == {"mode"}:
        if mode == "reset":
            return area.default()
        if mode == "default":
            return replace(area.default(), locked=size.locked)
        if mode == "fit":
            return Size(area.left, area.top, area.width, area.height, size.locked)
        if mode == "maximize":
            return replace(size, maximized=True)
        if mode == "restore":
            return normal
    raise ValueError("창 크기 설정을 다시 골라 주세요.")


class _Monitor(c.Structure):
    _fields_ = [("size", w.DWORD), ("rect", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


class _GuiInfo(c.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), ("active", w.HWND), ("focus", w.HWND),
                ("capture", w.HWND), ("menu", w.HWND), ("move_size", w.HWND),
                ("caret", w.HWND), ("rect", w.RECT)]


class NativeWindow(_Win32Api):
    """전용 프로필의 메시지 창으로 소유자를 검증해요. 화면에서 창 번호를 받지 않아요."""

    _RESIZE_PROP = "Twoitch.RestoreResizeStyle"

    def __init__(self, profile: Path, browser: str):
        super().__init__()
        self.profile = os.path.abspath(profile)
        self.browser = os.path.normcase(os.path.realpath(browser))
        u = self._u()
        u.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
        u.FindWindowExW.restype = w.HWND
        u.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
        u.MonitorFromWindow.restype = w.HMONITOR
        u.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
        u.MonitorFromPoint.restype = w.HMONITOR
        u.GetMonitorInfoW.argtypes = [w.HMONITOR, c.POINTER(_Monitor)]
        u.GetMonitorInfoW.restype = w.BOOL
        u.GetWindowLongW.argtypes = [w.HWND, c.c_int]
        u.GetWindowLongW.restype = w.LONG
        u.SetWindowLongW.argtypes = [w.HWND, c.c_int, w.LONG]
        u.SetWindowLongW.restype = w.LONG
        u.GetGUIThreadInfo.argtypes = [w.DWORD, c.POINTER(_GuiInfo)]
        u.GetGUIThreadInfo.restype = w.BOOL
        u.SetPropW.argtypes = [w.HWND, w.LPCWSTR, w.HANDLE]
        u.SetPropW.restype = w.BOOL
        for fn in (u.GetPropW, u.RemovePropW):
            fn.argtypes = [w.HWND, w.LPCWSTR]
            fn.restype = w.HANDLE
        self.styles: dict[int, int] = {}

    def _pid(self, hwnd: int) -> int:
        n = w.DWORD()
        if hwnd and self._u().GetWindowThreadProcessId(hwnd, c.byref(n)):
            return n.value
        return 0

    def _owner(self) -> int:
        hwnd = self._u().FindWindowExW(-3, None, "Chrome_MessageWindow", self.profile)
        return self._pid(hwnd)

    def _ours(self, hwnd: int) -> bool:
        u = self._u()
        pid = self._pid(hwnd)
        if not pid or pid != self._owner() or not u.IsWindowVisible(hwnd) or self.get_owner(hwnd):
            return False
        s = c.create_unicode_buffer(64)
        if not u.GetClassNameW(hwnd, s, len(s)) or s.value != "Chrome_WidgetWin_1":
            return False
        if not u.GetWindowTextW(hwnd, s, len(s)) or s.value != brand.SHORT:
            return False
        k = self._k()
        process = k.OpenProcess(0x1000, False, pid)
        if not process:
            return False
        try:
            path = c.create_unicode_buffer(1024)
            n = w.DWORD(len(path))
            return bool(k.QueryFullProcessImageNameW(process, 0, path, c.byref(n))) and (
                os.path.normcase(os.path.realpath(path.value)) == self.browser)
        finally:
            k.CloseHandle(process)

    def target(self) -> int:
        u = self._u()
        owner = self._owner()
        if not owner:
            self.styles.clear()
            return 0
        for hwnd in tuple(self.styles):
            if self._pid(hwnd) != owner:
                self.styles.pop(hwnd, None)
        foreground = self.get_foreground_window()
        found = prev = 0
        while True:
            hwnd = u.FindWindowExW(None, prev, "Chrome_WidgetWin_1", brand.SHORT)
            if not hwnd or hwnd == prev:
                return found
            prev = hwnd
            if self._pid(hwnd) != owner or not self._ours(hwnd):
                continue
            if hwnd == foreground:
                return hwnd
            if not found:
                found = hwnd

    def area(self, hwnd: int, at: Size | None = None) -> Desk:
        u = self._u()
        monitor = u.MonitorFromWindow(hwnd, 2)
        dpi = self.get_dpi_for_window(hwnd) or 96
        if at:
            other = u.MonitorFromPoint(w.POINT(at.x + 8, at.y + 8), 0)
            if other and other != monitor:
                try:
                    read = c.WinDLL("shcore").GetDpiForMonitor
                    read.argtypes = [w.HMONITOR, c.c_int, c.POINTER(w.UINT), c.POINTER(w.UINT)]
                    dx, dy = w.UINT(), w.UINT()
                    if read(other, 0, c.byref(dx), c.byref(dy)) == 0 and dx.value:
                        monitor, dpi = other, dx.value
                except (OSError, AttributeError):
                    pass
        info = _Monitor()
        info.size = c.sizeof(info)
        if not u.GetMonitorInfoW(monitor, c.byref(info)):
            raise OSError
        r = info.work
        if r.right <= r.left or r.bottom <= r.top:
            raise OSError
        return Desk(r.left, r.top, r.right, r.bottom, dpi)

    def _guard(self, hwnd: int) -> None:
        if not self._ours(hwnd) or self.is_hung(hwnd) or self.is_iconic(hwnd):
            raise OSError

    def moving(self, hwnd: int) -> bool:
        u = self._u()
        tid = u.GetWindowThreadProcessId(hwnd, None)
        info = _GuiInfo()
        info.size = c.sizeof(info)
        return bool(tid and u.GetGUIThreadInfo(tid, c.byref(info)) and info.flags & 2 and info.move_size == hwnd)

    def lock_frame(self, hwnd: int, locked: bool) -> None:
        # 잠그면서 뺀 크기 조절·최대화 비트만 되돌려요. 이동과 최소화·닫기는 남겨요.
        self._guard(hwnd)
        u = self._u()
        resize = 0x00040000 | 0x00010000
        # 앱이 갑자기 꺼져도 브라우저 창이 남아 있으면 처음 뺀 비트를 찾을 수 있어요.
        prior = int(u.GetPropW(hwnd, self._RESIZE_PROP) or 0) & resize
        if not locked and not prior and hwnd not in self.styles:
            return
        flags = u.GetWindowLongW(hwnd, -16)
        if not flags:
            raise OSError
        if locked:
            original = self.styles.get(hwnd, 0) | prior | (flags & resize)
            if original and not u.SetPropW(hwnd, self._RESIZE_PROP, original):
                raise OSError
            self.styles[hwnd] = original
            after = flags & ~resize
        else:
            after = flags | prior | self.styles.get(hwnd, 0)
        if after != flags:
            c.set_last_error(0)
            if not u.SetWindowLongW(hwnd, -16, after) and c.get_last_error():
                raise OSError
            self._guard(hwnd)
            if not self.set_window_pos(hwnd, 0, 0, 0, 0, 0,
                    SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS | 0x20):
                raise OSError
        if not locked:
            if prior:
                u.RemovePropW(hwnd, self._RESIZE_PROP)
            self.styles.pop(hwnd, None)

    def apply(self, hwnd: int, target: Size, area: Desk) -> None:
        self._guard(hwnd)
        x, y, wide, tall = area.rect(target)
        zoomed = self.is_zoomed(hwnd)
        if zoomed and target.maximized:
            self.lock_frame(hwnd, target.locked)
            return
        self.lock_frame(hwnd, False)
        if zoomed:
            self._guard(hwnd)
            self.show_window_async(hwnd, SW_RESTORE)
            self._wait(hwnd, False)
        with WINDOW_MOVE_LOCK:
            self._guard(hwnd)
            if not self.set_window_pos(hwnd, 0, x, y, wide, tall, SWP_NOZORDER | SWP_NOACTIVATE | SWP_ASYNCWINDOWPOS):
                raise OSError
        if target.maximized:
            self._guard(hwnd)
            self.show_window_async(hwnd, SW_MAXIMIZE)
            self._wait(hwnd, True)
        else:
            deadline = time.monotonic() + .35
            while time.monotonic() < deadline:
                if self.get_window_rect(hwnd) == (x, y, x + wide, y + tall):
                    break
                time.sleep(.015)
        self.lock_frame(hwnd, target.locked)

    def _wait(self, hwnd: int, zoomed: bool) -> None:
        deadline = time.monotonic() + .6
        while self.is_zoomed(hwnd) != zoomed and time.monotonic() < deadline:
            time.sleep(.015)
        if self.is_zoomed(hwnd) != zoomed:
            raise OSError


class WindowSize:
    """표시 중인 실제 크기와 나중에 복원할 정상 크기를 나눠요."""

    def __init__(self, folder: Path, native: NativeWindow):
        self.native = native
        self.path = folder / "window-size.json"
        self.lock = threading.RLock()
        self.saved = self.size = read_size(folder)
        self.hwnd = 0
        self.last: tuple[Size, Desk] | None = None
        self.last_write = 0.0
        self.closed = self.failed = False

    def in_front(self) -> bool:
        with self.lock:
            hwnd = self.native.target()
            return bool(hwnd and hwnd == self.native.get_foreground_window())

    def _save(self, now: bool = False) -> None:
        if self.saved == self.size or self.size is None:
            self.failed = False
            return
        if not now and time.monotonic() - self.last_write < (.4 if not self.failed else 5):
            return
        self.last_write = time.monotonic()
        try:
            if self.path.is_symlink():
                raise OSError
            atomic_write_json(self.path, asdict(self.size))
            self.saved = self.size
            self.failed = False
        except OSError:
            self.failed = True

    def _measure(self, hwnd: int) -> tuple[Size, Desk]:
        area = self.native.area(hwnd)
        rect = self.native.get_window_rect(hwnd)
        if not rect or self.native.is_iconic(hwnd):
            raise OSError
        x, y, right, bottom = rect
        if right - x < 50 or bottom - y < 50:
            raise OSError
        return Size(x, y, round((right - x) * 96 / area.dpi), round((bottom - y) * 96 / area.dpi),
                    maximized=self.native.is_zoomed(hwnd)), area

    def _place(self, hwnd: int, want: Size, area: Desk) -> None:
        self.native.apply(hwnd, want, area)
        actual, screen = self._measure(hwnd)
        self.size = want if actual.maximized else replace(want, x=actual.x, y=actual.y)
        self.last = actual, screen

    def _track(self, hwnd: int) -> None:
        actual, area = self._measure(hwnd)
        old = self.size
        if old is None:
            self.native.lock_frame(hwnd, False)
            self.size = replace(area.default(), maximized=True) if actual.maximized else actual
            self.last = actual, area
            if not actual.maximized and area.rect(actual)[:2] != (actual.x, actual.y):
                self._place(hwnd, actual, area)
        elif hwnd != self.hwnd or self.last is None:
            self._place(hwnd, old, self.native.area(hwnd, old))
        elif self.last != (actual, area):
            prev, old_area = self.last
            if actual.maximized and (not old.locked or old.maximized):
                self.size = replace(old, maximized=True)
                self.last = actual, area
            elif old_area != area or old.locked:
                # 다른 화면으로 옮겼거나 작업 표시줄이 바뀌면 원래 크기를 기억하고 표시만 줄여요.
                want = old if actual.maximized else replace(old, x=actual.x, y=actual.y)
                if not old.locked:
                    want = replace(want, maximized=False)
                if (old_area == area and not old.maximized and not actual.maximized
                        and (actual.width, actual.height) == (prev.width, prev.height)):
                    self.size, self.last = want, (actual, area)
                else:
                    self._place(hwnd, want, area)
            else:
                _, _, fitted_w, fitted_h = area.rect(old)
                restored = (prev.maximized and abs(actual.width - fitted_w * 96 / area.dpi) <= 1
                            and abs(actual.height - fitted_h * 96 / area.dpi) <= 1)
                if restored or (not prev.maximized and (actual.width, actual.height) == (prev.width, prev.height)):
                    self.size = replace(old, x=actual.x, y=actual.y, maximized=False)
                else:
                    self.size = actual
                self.last = actual, area
        self.hwnd = hwnd
        self._save()

    def tick(self) -> bool:
        with self.lock:
            if self.closed:
                return False
            hwnd = self.native.target()
            if not hwnd or self.native.is_iconic(hwnd):
                self._save(not self.failed)
                if not hwnd:
                    self.hwnd = 0
                return False
            # 화면 경계를 넘는 중에 강제로 제자리로 옮기면 손에 잡힌 창이 튕겨요.
            if getattr(self.native, "moving", lambda _: False)(hwnd):
                return False
            self._track(hwnd)
            return True

    def _release_first(self, command: dict) -> None:
        if command.get("locked") is not None and type(command["locked"]) is not bool:
            raise ValueError("고정 여부를 다시 골라 주세요.")
        hwnd = self.native.target()
        if not hwnd or hwnd != self.native.get_foreground_window() or self.native.is_iconic(hwnd):
            return
        self.native.lock_frame(hwnd, False)
        actual, area = self._measure(hwnd)
        base = self.size or (area.default() if actual.maximized else actual)
        self.size = replace(base, locked=False, maximized=actual.maximized)
        self.last, self.hwnd = (actual, area), hwnd
        self._save(True)

    def handle(self, command: dict) -> dict:
        with self.lock:
            # 잠근 크기 재적용이 실패하더라도 사용자의 해제 요청을 먼저 받아요.
            if not self.closed and command in ({"mode": "reset"}, {"mode": "lock", "locked": False}):
                self._release_first(command)
            if not self.tick() or self.last is None or self.size is None:
                return {"available": False}
            hwnd = self.hwnd
            if command:
                target = requested(self.size, self.last[1], command)
                if self.native.get_foreground_window() != hwnd:
                    raise RuntimeError("전용 창을 맨 앞에 두고 다시 골라 주세요.")
                try:
                    self._place(hwnd, target, self.last[1])
                except OSError:
                    self.last = None
                    raise
                self._save(True)
            elif self.failed:
                self._save(True)
            shown, area = self.last
            current = self.size
            return {"available": True, "width": area.width if shown.maximized else shown.width,
                    "height": area.height if shown.maximized else shown.height,
                    "maximized": shown.maximized, "locked": current.locked,
                    "normalWidth": current.width, "normalHeight": current.height,
                    "limitWidth": area.width, "limitHeight": area.height, "saved": not self.failed}

    def watch(self, stop: threading.Event) -> None:
        while not stop.is_set() and not self.closed:
            try:
                watching = self.tick()
            except OSError:
                watching = False
            stop.wait(.18 if watching else .45)

    def close(self) -> None:
        with self.lock:
            if self.closed:
                return
            try:
                if self.hwnd and self.native.target() == self.hwnd and not self.native.is_iconic(self.hwnd):
                    self._track(self.hwnd)
            except OSError:
                pass
            self.closed = True
            self._save(True)
            for hwnd in list(self.native.styles):
                try:
                    self.native.lock_frame(hwnd, False)
                except OSError:
                    pass
