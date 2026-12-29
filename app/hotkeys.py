"""Windows 전역 단축키 (지금 보기 · 일시정지 · 누르고 말하기). 어떤 키인지는 설정이 정하고, 쓸 수 있는 키 이름은 이 파일이 원본이에요."""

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
HOTKEY_IDS = {"capture": 1, "pause": 2}
_PROBE_ID = 99
DEFAULT_NAMES = {"capture": "F8", "pause": "F9"}
DEBOUNCE_SEC = 0.35
_HOLD_ID = 3
_HOLD_POLL_SEC = 0.02

_MODS = {"Ctrl": 0x0002, "Alt": 0x0001, "Shift": 0x0004}  # 이름에 적는 차례이기도 해요.
# 키 이름은 브라우저의 ev.key 와 같아야 해요(투위치 창 안에서 눌렀을 때 web/app.js 가 그 글자와 견줘요).
_ALONE_KEYS = {**{f"F{n}": 0x6F + n for n in range(1, 25)}, "Pause": 0x13, "ScrollLock": 0x91, "Insert": 0x2D}
_PAIR_KEYS = {
    **{chr(c): c for c in (*range(ord("A"), ord("Z") + 1), *range(ord("0"), ord("9") + 1))},
    **{"PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Delete": 0x2E},
}
# 전역으로 잡으면 다른 프로그램의 복사 · 닫기 같은 기본 동작이 멈춰요.
_BUSY_KEYS = {
    *(f"{mods}+{k}" for mods in ("Ctrl", "Ctrl+Shift") for k in _PAIR_KEYS if not k.isdigit()),
    *("Ctrl+Insert", "Shift+Insert", "Ctrl+F4", "Alt+F4", "Alt+D", "Alt+Home", "Shift+F10", "Ctrl+Alt+Delete"),
}

_register_lock = threading.Lock()  # 비었는지 잠깐 잡아 보는 일(is_free)과 진짜로 잡는 일이 겹치지 않게 해요.


def normalize(text: str, *, saved: bool = False) -> str:
    """키 이름을 「Ctrl+Alt+F10」 꼴로 맞춰요. 빈 글자는 끔이에요. 옛 설정에서 창 복구와 겹친 키만 꺼요."""
    parts = [p.strip().lower() for p in str(text).split("+")]
    if parts == [""]:
        return ""
    *mods, last = parts
    key = next((k for k in (*_ALONE_KEYS, *_PAIR_KEYS) if k.lower() == last), "")
    held = [m for m in _MODS if m.lower() in mods]
    if not key or len(held) != len(mods):
        raise ValueError("이 키는 단축키로 쓸 수 없어요. F1~F24 나 Ctrl · Alt 를 함께 누르는 키를 골라 주세요.")
    if key in _PAIR_KEYS and not {"Ctrl", "Alt"} & set(held):
        raise ValueError("글자를 쓸 때 누르는 키라 혼자서는 못 써요. Alt 나 Ctrl+Alt 를 함께 눌러 주세요.")
    if key == "Pause" and "Ctrl" in held:
        raise ValueError("Pause 는 Ctrl 과 함께 누르면 윈도우가 다른 키로 바꿔요. 다른 키를 골라 주세요.")
    name = "+".join([*held, key])
    if name == "Ctrl+Alt+0":
        # 옛 설정을 읽을 때 다른 단축키까지 기본값으로 덮지 않아요.
        if saved:
            return ""
        raise ValueError("Ctrl+Alt+0은 창 고정을 풀고 처음 크기로 돌아가는 키예요. 다른 키를 골라 주세요.")
    if name in ("F12", "Shift+F12"):
        raise ValueError(f"{name} 키는 윈도우가 따로 맡아 둔 키라 고를 수 없어요. 다른 키를 골라 주세요.")
    if name in _BUSY_KEYS:
        raise ValueError(f"{name} 키는 다른 프로그램에서 늘 쓰는 키라 고를 수 없어요.")
    return name


def key_names(cfg: dict[str, Any]) -> dict[str, str]:
    """설정에서 기능마다의 키 이름을 꺼냅니다. 빈 글자는 끔이에요."""
    return {action: str(cfg.get(f"hotkey_{action}", name) or "") for action, name in DEFAULT_NAMES.items()}


def _codes(name: str) -> tuple[int, int]:
    *mods, key = name.split("+")
    return sum(_MODS[m] for m in mods) | MOD_NOREPEAT, (_ALONE_KEYS.get(key) or _PAIR_KEYS[key])


def _load_user32() -> Any:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.PeekMessageW.argtypes = [ctypes.POINTER(_MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
    user32.PeekMessageW.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.GetMessageW.restype = ctypes.c_int
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostThreadMessageW.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    return user32


def is_free(name: str) -> bool:
    """잠깐 잡았다 놓아 보고, 다른 프로그램이 이미 쓰는 키인지 알려 줍니다."""
    if os.name != "nt":
        return True
    user32 = _load_user32()
    with _register_lock:
        if not user32.RegisterHotKey(None, _PROBE_ID, *_codes(name)):
            return False
        user32.UnregisterHotKey(None, _PROBE_ID)
        return True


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
    """별도 데몬 스레드에서 전역 단축키를 받습니다. on_f8 은 지금 보기, on_f9 는 일시정지예요(키가 바뀌어도 이름은 그대로예요)."""

    def __init__(
        self,
        on_f8: Callable[[], None] | None = None,
        on_f9: Callable[[], None] | None = None,
    ) -> None:
        self._actions = {"capture": on_f8, "pause": on_f9}
        self._names = dict(DEFAULT_NAMES)
        self._thread: threading.Thread | None = None
        self._tid: int = 0
        self._started_event = threading.Event()
        self._ready = threading.Event()
        self._status = self._none_held()
        self._last_fire: dict[int, float] = {}
        self._stopped = False

    def _none_held(self) -> dict[str, bool]:
        return dict.fromkeys(self._actions, False)

    @property
    def status(self) -> dict[str, bool]:
        return dict(self._status)

    def start(self, names: dict[str, str] | None = None) -> dict[str, bool]:
        """names 의 키를 잡고, 기능마다 잡았는지 돌려줍니다. 다른 키로 바꾸려면 먼저 stop() 을 불러요."""
        if os.name != "nt":
            return dict(self._status)
        if self._thread is not None and self._thread.is_alive():
            return self._none_held() if self._stopped else dict(self._status)
        self._names = dict(DEFAULT_NAMES if names is None else names)
        if not any(self._names.get(action) for action in self._actions):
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
        if os.name == "nt" and tid and t is not None and t.is_alive():  # 끝난 스레드의 번호는 남이 이어 쓸 수 있어요.
            try:
                _load_user32().PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception:
                pass
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        if t is None or not t.is_alive():
            self._thread = None
            self._tid = 0
            self._status = self._none_held()

    def _run(self) -> None:
        user32: Any = None
        held: dict[int, str] = {}
        try:
            user32 = _load_user32()
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

            kernel32.GetCurrentThreadId.argtypes = []
            kernel32.GetCurrentThreadId.restype = wintypes.DWORD

            self._tid = int(kernel32.GetCurrentThreadId())
            # 스레드 메시지 큐 초기화 보장
            msg = _MSG()
            user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)
            self._started_event.set()

            with _register_lock:
                for action in self._actions:
                    name = self._names.get(action)
                    if name and user32.RegisterHotKey(None, HOTKEY_IDS[action], *_codes(name)):
                        held[HOTKEY_IDS[action]] = action
            self._status = {action: action in held.values() for action in self._actions}
            self._ready.set()

            if not held or self._stopped:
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
                        # 부른 일이 단축키를 놓을(stop) 수도 있어, 이 고리 밖에서 불러요.
                        cb = self._actions.get(held.get(hid, ""))
                        if cb is not None:

                            def _run_callback(fn: Callable[[], None] = cb) -> None:
                                try:
                                    fn()
                                except Exception:
                                    pass

                            threading.Thread(target=_run_callback, name=f"hotkey-{hid}", daemon=True).start()
                    except Exception:
                        pass
        except Exception:
            self._status = self._none_held()
            self._started_event.set()
            self._ready.set()
        finally:
            self._started_event.set()
            if user32 is not None:
                try:
                    for hid in held:
                        user32.UnregisterHotKey(None, hid)
                except Exception:
                    pass


class HoldKey:
    """키를 누르고 있는 동안을 알려 줍니다. 눌리면 on_down(), 떼면 on_up(False) 를 이 스레드에서 차례로 불러요.

    RegisterHotKey 는 떼는 때를 안 알려 줘서, 눌린 뒤에만 뗄 때까지 지켜봐요. max_sec 가 지나면 뗀 것으로 봐요.
    누른 채로 stop() 을 부르면 on_up(True) 로 그만둔 것을 알려요.
    """

    def __init__(self, on_down: Callable[[], None], on_up: Callable[[bool], None], max_sec: float) -> None:
        self._on_down = on_down
        self._on_up = on_up
        self._max_sec = max_sec
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._tid = 0

    def start(self, name: str) -> bool:
        """키를 잡고, 잡았는지 돌려줍니다. 다른 키로 바꾸려면 먼저 stop() 을 불러요."""
        if os.name != "nt" or not name:
            return False
        if self._thread is not None and self._thread.is_alive():
            return False  # 앞의 녹음이 늦게 닫혀도 한 키에 두 스레드를 붙이지 않아요.
        self._tid = 0
        self._stop, ready, held = threading.Event(), threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, args=(name, self._stop, ready, held), name="hold-key", daemon=True)
        self._thread.start()
        if not ready.wait(timeout=2.0) or not held.is_set():
            self.stop()
            return False
        return True

    @property
    def finishing(self) -> threading.Thread | None:
        return self._thread if self._stop.is_set() else None

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            if self._tid:
                _load_user32().PostThreadMessageW(self._tid, WM_QUIT, 0, 0)
            if thread is not threading.current_thread():
                thread.join(timeout=2.0)
        if self._thread is thread and thread is not None and not thread.is_alive():
            self._thread, self._tid = None, 0

    def _run(self, name: str, stop: threading.Event, ready: threading.Event, held: threading.Event) -> None:
        user32 = _load_user32()
        msg = _MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)  # 신호를 받을 줄을 먼저 만들어요.
        self._tid = threading.get_native_id()
        mods, code = _codes(name)
        with _register_lock:
            if user32.RegisterHotKey(None, _HOLD_ID, mods, code):
                held.set()
        ready.set()
        if not held.is_set():
            return
        try:
            while not stop.is_set() and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message != WM_HOTKEY:
                    continue
                self._on_down()
                until = time.monotonic() + self._max_sec
                while user32.GetAsyncKeyState(code) & 0x8000 and time.monotonic() < until:
                    if stop.wait(_HOLD_POLL_SEC):
                        break
                self._on_up(stop.is_set())
        finally:
            user32.UnregisterHotKey(None, _HOLD_ID)
