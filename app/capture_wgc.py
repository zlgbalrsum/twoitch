"""「창만 찍기」 — 윈도우 그래픽 캡처(WGC)로 창 하나만 찍습니다. 위에 겹친 다른 창은 그림에 들어가지 않습니다.

`app.capture` 의 `capture_window_pil` · `capture_client_rgb` 와 같은 꼴(그림 또는 None)로 돌려줍니다.

- 새로 깔 부품이 없습니다. 윈도우에 들어 있는 기능을 ctypes 로 바로 부릅니다. 못 쓰는 PC 에서는 불러와도 죽지 않고
  `available()` 이 False, 찍기는 None 입니다.
- 모든 윈도우 호출은 일꾼 스레드 하나에서만 합니다. 창마다 찍기 세션을 열어 두고 가장 새 장만 쥐고 있다가,
  달라고 할 때만 그래픽 메모리에서 꺼냅니다.
- 다 쓰면 `close()` 를 부릅니다. 잊어도 `IDLE_CLOSE_SEC` 동안 부르지 않으면 스스로 닫습니다.
"""

from __future__ import annotations

import atexit
import ctypes
from ctypes import wintypes
import math
import os
import queue
import struct
import sys
import threading
import time
from typing import Any, Callable
import uuid

from PIL import Image

IDLE_CLOSE_SEC = 20.0  # 이만큼 부르지 않은 세션은 닫습니다(노란 테두리 · 그래픽 자원을 남기지 않게).
CALL_TIMEOUT_SEC = 3.0  # 그래픽 드라이버가 멈춰도 감시가 여기서 더 기다리지 않습니다.
FIRST_FRAME_SEC = 0.6
RESIZE_FRAME_SEC = 0.1  # 커진 창의 새 장. 움직임이 없는 창은 기다려도 안 오므로 짧게 보고 새로 엽니다.
SETTLE_SEC = 0.25
DEAD_WINDOW_WAIT_SEC = 0.5
CLOSE_WAIT_SEC = 0.4
GIVE_UP_SEC = 10.0  # 일꾼이 이만큼 안 풀리면 버리고 새 일꾼을 씁니다.
MAX_STUCK_WORKERS = 4
_MAX_WAITING = 8
MAX_SESSIONS = 2  # 창을 바꾸는 사이에 잠깐 둘이 됩니다.
_TICK_SEC = 0.05  # 가장 새 장으로 갈아 쥐는 간격. 윈도우에도 이보다 자주 보내지 말라고 합니다.
_BUFFERS = 3
_RETRY_SEC = 2.0
_COLOR_CHECK_SEC = 5.0
_MIN_BUILD = 18362  # 윈도우 10 1903. 창 하나를 골라 찍는 길이 여기서 생겼습니다.
_SDR_WHITE_NITS = 80.0

_BGRA8, _RGBA16F = 87, 10  # DXGI 와 WinRT 의 번호가 같습니다.
_E_NOINTERFACE = -2147467262


class _SizeInt32(ctypes.Structure):
    _fields_ = [("w", ctypes.c_int32), ("h", ctypes.c_int32)]


class _GUID(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_ubyte * 16)]


class _TexDesc(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_uint32)
        for name in (
            "width", "height", "mips", "array", "format", "sample_count", "sample_quality",
            "usage", "bind", "cpu", "misc",
        )
    ]


class _Mapped(ctypes.Structure):
    _fields_ = [("data", ctypes.c_void_p), ("row", ctypes.c_uint32), ("depth", ctypes.c_uint32)]


class _Box(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint32) for name in ("left", "top", "front", "right", "bottom", "back")]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("monitor", wintypes.RECT),
        ("work", wintypes.RECT),
        ("flags", wintypes.DWORD),
        ("device", wintypes.WCHAR * 32),
    ]


def _guid(text: str) -> _GUID:
    return _GUID((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


_IID_ITEM = _guid("79c3f95b-31f7-4ec2-a464-632ef5d30760")
_IID_ITEM_INTEROP = _guid("3628e81b-3cac-4c60-b7f4-23ce0e0c3356")
_IID_POOL_STATICS2 = _guid("589b103f-6bbc-5df5-a991-02e28b3b66d5")
_IID_SESSION_STATICS = _guid("2224a540-5974-49aa-b232-0882536f4cb5")
_IID_SESSION2 = _guid("2c39ae40-7d2e-5044-804e-8b6799d4cf9e")
_IID_SESSION3 = _guid("f2cdd966-22ae-5ea1-9596-3a289344c3be")
_IID_SESSION5 = _guid("67c0ea62-1f85-5061-925a-239be0ac09cb")
_IID_CLOSABLE = _guid("30d5a829-7fa4-4026-83bb-d75bae4ea99e")
_IID_D3D_DEVICE = _guid("a37624ab-8d5f-4650-9d3e-9eae3d9bc670")
_IID_DXGI_ACCESS = _guid("a9b3d012-3df2-4ee3-b8d1-8695f457d3c1")
_IID_DXGI_DEVICE = _guid("54ec77fa-1377-44e6-8c32-88fd5f44c84c")
_IID_TEXTURE2D = _guid("6f15aaf2-d208-4e89-9ab4-489535d34f9c")
_IID_MULTITHREAD = _guid("9b7e4e00-342c-4106-a19f-4f2704f689f0")


class WgcError(RuntimeError):
    """윈도우가 거절한 까닭(단계 이름과 오류 번호)."""

    def __init__(self, step: str, hr: int = 0) -> None:
        self.hr = int(hr)
        super().__init__(f"{step} 0x{self.hr & 0xFFFFFFFF:08X}" if hr else step)


class _NoFrame(Exception):
    """기다려도 장이 안 왔습니다."""


# ---- COM 을 부르는 가장 작은 도구 -------------------------------------------------

_protos: dict[tuple[Any, ...], Any] = {}


def _method(ptr: int, index: int, *argtypes: Any, restype: Any = ctypes.c_long) -> Callable[..., Any]:
    key = (restype, *argtypes)
    proto = _protos.get(key)
    if proto is None:
        proto = _protos[key] = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)
    table = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    fn = proto(table[index])
    return lambda *args: fn(ptr, *args)


def _check(step: str, hr: int) -> None:
    if hr < 0:
        raise WgcError(step, hr)


def _query(ptr: int, iid: _GUID) -> int:
    """다른 인터페이스를 얻습니다. 이 윈도우에 없는 기능이면 0 입니다."""
    if not ptr:
        raise WgcError("윈도우가 빈 값을 줬어요")
    out = ctypes.c_void_p()
    hr = _method(ptr, 0, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(iid), ctypes.byref(out))
    if hr == _E_NOINTERFACE:
        return 0
    _check("QueryInterface", hr)
    return int(out.value or 0)


def _release(ptr: int | None) -> None:
    if ptr:
        _method(ptr, 2, restype=ctypes.c_ulong)()


def _close_release(ptr: int | None) -> None:
    """WinRT 물건을 닫고(IClosable) 놓습니다."""
    if not ptr:
        return
    try:
        try:
            closable = _query(ptr, _IID_CLOSABLE)
            if closable:
                try:
                    _method(closable, 6)()
                finally:
                    _release(closable)
        except WgcError:
            pass
    finally:
        _release(ptr)


def _put_bool(ptr: int, iid: _GUID, value: bool) -> bool:
    """켜고 끄는 값 하나(6 = 읽기 · 7 = 쓰기)를 바꾸고, 정말 바뀌었는지 돌려줍니다."""
    target = _query(ptr, iid)
    if not target:
        return False
    try:
        if _method(target, 7, ctypes.c_ubyte)(int(value)) < 0:
            return False
        got = ctypes.c_ubyte(2)
        return _method(target, 6, ctypes.c_void_p)(ctypes.byref(got)) >= 0 and bool(got.value) == value
    finally:
        _release(target)


# ---- 색 -------------------------------------------------------------------------

_hdr_tables: dict[float, list[int]] = {}


def _hdr_table(white_nits: float) -> list[int]:
    """HDR 화면의 16비트 실수(선형 · 1.0 = 80니트)를 보통 그림 밝기(0~255)로 바꾸는 표입니다.

    윈도우의 「SDR 콘텐츠 밝기」를 흰색으로 삼습니다. 그보다 밝은 빛은 흰색이 됩니다.
    """
    key = round(max(_SDR_WHITE_NITS, float(white_nits)), 1)
    table = _hdr_tables.get(key)
    if table is None:
        gain = _SDR_WHITE_NITS / key
        table = []
        for (value,) in struct.iter_unpack("<e", struct.pack("<65536H", *range(65536))):
            x = value * gain
            if not x > 0.0:  # 음수와 숫자가 아닌 값
                table.append(0)
            elif x >= 1.0:
                table.append(255)
            else:
                table.append(round(255 * (12.92 * x if x <= 0.0031308 else 1.055 * math.pow(x, 1 / 2.4) - 0.055)))
        _hdr_tables.clear()
        _hdr_tables[key] = table
    return table


def _hdr_to_rgb(data: Any, width: int, height: int, row: int, white_nits: float) -> Image.Image:
    table = _hdr_table(white_nits)
    # 빛깔을 나누지 않고 한 줄에 늘어놓은 채로 표를 거칩니다(나눠서 하는 것보다 1.5배쯤 빠릅니다).
    flat = Image.frombuffer("I;16", (row // 2, height), data, "raw", "I;16", 0, 1).convert("I").point(table, "L")
    return Image.frombytes("RGB", (width, height), flat.tobytes(), "raw", "RGBX", row // 2, 1)


def _shrink_level(width: int, limit: int) -> int:
    """반으로 몇 번 줄여도 폭이 limit 아래로 안 내려가는가."""
    level = 0
    while width >> (level + 1) >= limit:
        level += 1
    return level


def _to_rgb(address: int, width: int, height: int, row: int, white_nits: float | None) -> Image.Image:
    data = (ctypes.c_ubyte * (row * height)).from_address(address)
    if white_nits is None:
        # RGB 로 바꾸면서 새 메모리에 옮기므로 따로 복사하지 않습니다.
        return Image.frombuffer("RGB", (width, height), data, "raw", "BGRX", row, 1)
    return _hdr_to_rgb(data, width, height, row, white_nits)


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """두 네모가 겹치는 자리. 안 겹치면 폭이나 높이가 0 이하입니다."""
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def _client_box(
    frame: tuple[int, int, int, int], client: tuple[int, int, int, int], content: tuple[int, int]
) -> tuple[int, int, int, int] | None:
    """찍힌 그림(보이는 창 전체) 안에서 제목 줄 · 테두리를 뺀 안쪽 자리를 구합니다. 앞의 둘은 화면 좌표입니다."""
    left = max(0, client[0] - frame[0])
    top = max(0, client[1] - frame[1])
    right = min(content[0], client[2] - frame[0])
    bottom = min(content[1], client[3] - frame[1])
    return (left, top, right, bottom) if right - left >= 16 and bottom - top >= 16 else None


# ---- 윈도우 함수 ----------------------------------------------------------------


class _Api:
    """일꾼 스레드에서 한 번 만듭니다. 이 PC 가 못 하면 WgcError 입니다."""

    def __init__(self) -> None:
        if os.name != "nt":
            raise WgcError("윈도우가 아니에요")
        if sys.getwindowsversion().build < _MIN_BUILD:
            raise WgcError("윈도우 10 1903 보다 오래된 윈도우예요")
        try:
            self.user32 = ctypes.WinDLL("user32")
            self.dwmapi = ctypes.WinDLL("dwmapi")
            self.combase = ctypes.WinDLL("combase")
            self.d3d11 = ctypes.WinDLL("d3d11")
        except OSError as exc:
            raise WgcError(f"윈도우 부품을 못 열었어요({exc})") from None
        u = self.user32
        hwnd, ptr = wintypes.HWND, ctypes.c_void_p
        for name, args, res in (
            ("IsWindow", (hwnd,), wintypes.BOOL),
            ("IsWindowVisible", (hwnd,), wintypes.BOOL),
            ("IsIconic", (hwnd,), wintypes.BOOL),
            ("GetClientRect", (hwnd, ptr), wintypes.BOOL),
            ("GetWindowRect", (hwnd, ptr), wintypes.BOOL),
            ("ClientToScreen", (hwnd, ptr), wintypes.BOOL),
            ("GetWindowThreadProcessId", (hwnd, ptr), wintypes.DWORD),
            ("GetSystemMetrics", (ctypes.c_int,), ctypes.c_int),
            ("MonitorFromWindow", (hwnd, wintypes.DWORD), ptr),
            ("GetMonitorInfoW", (ptr, ptr), wintypes.BOOL),
            ("SetThreadDpiAwarenessContext", (ptr,), ptr),
            ("GetDisplayConfigBufferSizes", (wintypes.UINT, ptr, ptr), ctypes.c_long),
            ("QueryDisplayConfig", (wintypes.UINT, ptr, ptr, ptr, ptr, ptr), ctypes.c_long),
            ("DisplayConfigGetDeviceInfo", (ptr,), ctypes.c_long),
        ):
            fn = getattr(u, name)
            fn.argtypes, fn.restype = args, res
        self.dwmapi.DwmGetWindowAttribute.argtypes = (hwnd, wintypes.DWORD, ptr, wintypes.DWORD)
        self.dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
        self.combase.WindowsCreateString.argtypes = (wintypes.LPCWSTR, ctypes.c_uint32, ptr)
        self.combase.WindowsDeleteString.argtypes = (ptr,)
        self.combase.RoGetActivationFactory.argtypes = (ptr, ptr, ptr)
        self.d3d11.D3D11CreateDevice.argtypes = (
            ptr, ctypes.c_int, ptr, ctypes.c_uint, ptr, ctypes.c_uint, ctypes.c_uint, ptr, ptr, ptr,
        )
        self.d3d11.CreateDirect3D11DeviceFromDXGIDevice.argtypes = (ptr, ptr)

        u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # 이 스레드만 진짜 화소 좌표로 봅니다.
        self.combase.RoInitialize(1)
        statics = self.factory("Windows.Graphics.Capture.GraphicsCaptureSession", _IID_SESSION_STATICS)
        try:
            yes = ctypes.c_ubyte(0)
            _check("IsSupported", _method(statics, 6, ctypes.c_void_p)(ctypes.byref(yes)))
        finally:
            _release(statics)
        if not yes.value:
            raise WgcError("이 윈도우는 창만 찍기를 지원하지 않아요")

    def factory(self, name: str, iid: _GUID) -> int:
        text = ctypes.c_void_p()
        _check("WindowsCreateString", self.combase.WindowsCreateString(name, len(name), ctypes.byref(text)))
        out = ctypes.c_void_p()
        try:
            hr = self.combase.RoGetActivationFactory(text, ctypes.byref(iid), ctypes.byref(out))
        finally:
            self.combase.WindowsDeleteString(text)
        _check(f"RoGetActivationFactory({name.rsplit('.', 1)[-1]})", hr)
        return int(out.value or 0)

    def shootable(self, hwnd: int) -> bool:
        u = self.user32
        if not u.IsWindow(hwnd) or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
            return False
        cloaked = wintypes.DWORD(0)  # 다른 바탕 화면에 있거나 윈도우가 숨긴 창
        hr = self.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
        return hr != 0 or not cloaked.value

    def owner(self, hwnd: int) -> tuple[int, int]:
        pid = wintypes.DWORD(0)
        tid = self.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(tid), int(pid.value)

    def geometry(self, hwnd: int) -> tuple[tuple[int, int, int, int], tuple[int, int, int, int]] | None:
        """(보이는 창 전체, 안쪽) 의 화면 좌표."""
        rect, origin, frame = wintypes.RECT(), wintypes.POINT(0, 0), wintypes.RECT()
        if not self.user32.GetClientRect(hwnd, ctypes.byref(rect)):
            return None
        origin, corner = wintypes.POINT(rect.left, rect.top), wintypes.POINT(rect.right, rect.bottom)
        if not self.user32.ClientToScreen(hwnd, ctypes.byref(origin)) or not self.user32.ClientToScreen(hwnd, ctypes.byref(corner)):
            return None
        client = (origin.x, origin.y, corner.x, corner.y)
        if self.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(frame), ctypes.sizeof(frame)) != 0:
            if not self.user32.GetWindowRect(hwnd, ctypes.byref(frame)):
                return None
        return (frame.left, frame.top, frame.right, frame.bottom), client

    def screen(self) -> tuple[int, int, int, int]:
        """모니터를 모두 합친 자리의 화면 좌표."""
        left, top, width, height = (self.user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        return left, top, left + width, top + height

    def inset(self, hwnd: int) -> tuple[int, int]:
        """창 자리와 보이는 창 사이의 왼쪽 · 위쪽 틈. 최대화하거나 테두리를 없애면 달라집니다."""
        whole, where = wintypes.RECT(), self.geometry(hwnd)
        if where is None or not self.user32.GetWindowRect(hwnd, ctypes.byref(whole)):
            return 0, 0
        return where[0][0] - whole.left, where[0][1] - whole.top

    def hdr_white(self, hwnd: int) -> float | None:
        """창이 있는 모니터가 HDR 이면 「SDR 콘텐츠 밝기」(니트), 아니면 None."""
        info = _MonitorInfo()
        info.size = ctypes.sizeof(info)
        if not self.user32.GetMonitorInfoW(self.user32.MonitorFromWindow(hwnd, 2), ctypes.byref(info)):
            return None
        n_paths, n_modes = ctypes.c_uint32(0), ctypes.c_uint32(0)
        if self.user32.GetDisplayConfigBufferSizes(2, ctypes.byref(n_paths), ctypes.byref(n_modes)):
            return None
        paths = ctypes.create_string_buffer(72 * max(1, n_paths.value))
        modes = ctypes.create_string_buffer(64 * max(1, n_modes.value))
        if self.user32.QueryDisplayConfig(2, ctypes.byref(n_paths), paths, ctypes.byref(n_modes), modes, None):
            return None

        def ask(kind: int, size: int, adapter: bytes, target: int) -> bytes | None:
            packet = ctypes.create_string_buffer(struct.pack("<II8sI", kind, size, adapter, target), size)
            return packet.raw if self.user32.DisplayConfigGetDeviceInfo(packet) == 0 else None

        for i in range(n_paths.value):
            path = paths.raw[72 * i : 72 * (i + 1)]
            source = ask(1, 84, path[0:8], struct.unpack_from("<I", path, 8)[0])
            if source is None or source[20:84].decode("utf-16-le", "replace").split("\0")[0] != info.device:
                continue
            adapter, target = path[20:28], struct.unpack_from("<I", path, 28)[0]
            mode = ask(15, 36, adapter, target)  # 윈도우 11 24H2 부터 있는 정확한 답
            if mode is not None:
                hdr = struct.unpack_from("<I", mode, 32)[0] == 2  # wingdi.h: 0 보통 · 1 자동 색 관리 · 2 HDR
            else:
                color = ask(9, 32, adapter, target)
                # 2 = 고급 색이 켜짐 · 4 = HDR 이 아니라 「자동 색 관리」로 켜짐
                hdr = color is not None and struct.unpack_from("<I", color, 20)[0] & 6 == 2
            if not hdr:
                return None
            white = ask(11, 24, adapter, target)
            level = struct.unpack_from("<I", white, 20)[0] if white else 0
            return level * _SDR_WHITE_NITS / 1000.0 if level else 200.0
        return None


class _Device:
    """그래픽 장치 하나를 세션들이 같이 씁니다."""

    def __init__(self, api: _Api) -> None:
        self.device = self.context = self.winrt = 0
        self._staging = 0
        self._staging_key: tuple[int, int, int] | None = None
        self._half = self._half_view = 0
        self._half_key: tuple[int, int, int, int] | None = None
        device, context = ctypes.c_void_p(), ctypes.c_void_p()
        hr = -1
        for driver in (1, 5):  # 그래픽 카드, 안 되면 CPU 로 흉내 내기
            hr = api.d3d11.D3D11CreateDevice(
                None, driver, None, 0x20, None, 0, 7, ctypes.byref(device), None, ctypes.byref(context)
            )
            if hr >= 0:
                break
        _check("D3D11CreateDevice", hr)
        self.device, self.context = int(device.value or 0), int(context.value or 0)
        try:
            guard = _query(self.context, _IID_MULTITHREAD)
            if guard:  # 윈도우도 이 장치로 그림을 옮깁니다.
                try:
                    _method(guard, 5, wintypes.BOOL, restype=wintypes.BOOL)(1)
                finally:
                    _release(guard)
            dxgi = _query(self.device, _IID_DXGI_DEVICE)
            if not dxgi:
                raise WgcError("IDXGIDevice", _E_NOINTERFACE)
            out = ctypes.c_void_p()
            try:
                hr = api.d3d11.CreateDirect3D11DeviceFromDXGIDevice(dxgi, ctypes.byref(out))
            finally:
                _release(dxgi)
            _check("CreateDirect3D11DeviceFromDXGIDevice", hr)
            try:
                self.winrt = _query(int(out.value or 0), _IID_D3D_DEVICE)
            finally:
                _release(out.value)
            if not self.winrt:
                raise WgcError("IDirect3DDevice", _E_NOINTERFACE)
        except Exception:
            self.close()
            raise

    def alive(self) -> bool:
        """드라이버가 다시 켜지면 옛 장치는 끝내 새 장을 못 받습니다."""
        return _method(self.device, 39)() >= 0

    def read(
        self, texture: int, box: tuple[int, int, int, int], white_nits: float | None, level: int = 0
    ) -> Image.Image:
        """그래픽 메모리의 그림에서 box 자리만 꺼냅니다. level 이 있으면 그래픽 카드가 그 번만큼 반으로 줄인 뒤 꺼냅니다."""
        desc = _TexDesc()
        _method(texture, 10, ctypes.c_void_p, restype=None)(ctypes.byref(desc))
        right, bottom = min(box[2], desc.width), min(box[3], desc.height)
        width, height = right - box[0], bottom - box[1]
        if width < 16 or height < 16:
            raise WgcError("찍힌 그림이 너무 작아요")
        part = _Box(box[0], box[1], 0, right, bottom, 1)
        if level:
            try:
                texture = self._shrink(texture, part, width, height, desc.format, level)
            except WgcError:
                level = 0  # 줄이기를 못 하는 그래픽 카드면 통째로 꺼냅니다(느릴 뿐입니다).
            else:
                width, height = max(1, width >> level), max(1, height >> level)
                part = _Box(0, 0, 0, width, height, 1)
        key = (width, height, desc.format)
        if key != self._staging_key:
            _release(self._staging)
            self._staging, self._staging_key = 0, None
            self._staging = self._make_texture(_TexDesc(width, height, 1, 1, desc.format, 1, 0, 3, 0, 0x20000, 0))
            self._staging_key = key
        self._copy(self._staging, texture, level, part)
        u32, ptr = ctypes.c_uint32, ctypes.c_void_p
        mapped = _Mapped()
        _check("Map", _method(self.context, 14, ptr, u32, u32, u32, ptr)(self._staging, 0, 1, 0, ctypes.byref(mapped)))
        try:
            return _to_rgb(int(mapped.data), width, height, int(mapped.row), white_nits)
        finally:
            _method(self.context, 15, ptr, u32, restype=None)(self._staging, 0)

    def _make_texture(self, want: _TexDesc) -> int:
        out = ctypes.c_void_p()
        make = _method(self.device, 5, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
        _check("CreateTexture2D", make(ctypes.byref(want), None, ctypes.byref(out)))
        return int(out.value or 0)

    def _copy(self, target: int, source: int, level: int, part: _Box) -> None:
        u32, ptr = ctypes.c_uint32, ctypes.c_void_p
        _method(self.context, 46, ptr, u32, u32, u32, u32, ptr, u32, ptr, restype=None)(
            target, 0, 0, 0, 0, source, level, ctypes.byref(part)
        )

    def _shrink(self, texture: int, part: _Box, width: int, height: int, form: int, level: int) -> int:
        """part 자리를 옮겨 담고 반씩 줄인 장들(밉맵)을 만듭니다. 돌려준 그림은 이 장치가 계속 쥡니다."""
        key = (width, height, form, level)
        if key != self._half_key:
            self._drop_half()
            # 0x28 = 셰이더가 읽고(8) 그리는(0x20) 그림 · 끝의 1 = 밉맵 만들기
            self._half = self._make_texture(_TexDesc(width, height, level + 1, 1, form, 1, 0, 0, 0x28, 0, 1))
            out = ctypes.c_void_p()
            view = _method(self.device, 7, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
            try:
                _check("CreateShaderResourceView", view(self._half, None, ctypes.byref(out)))
            except Exception:
                self._drop_half()
                raise
            self._half_view, self._half_key = int(out.value or 0), key
        self._copy(self._half, texture, 0, part)
        _method(self.context, 54, ctypes.c_void_p, restype=None)(self._half_view)
        return self._half

    def _drop_half(self) -> None:
        _release(self._half_view)
        _release(self._half)
        self._half = self._half_view = 0
        self._half_key = None

    def close(self) -> None:
        self._drop_half()
        for ptr in (self._staging, self.winrt, self.context, self.device):
            _release(ptr)
        self._staging = self.winrt = self.context = self.device = 0
        self._staging_key = None


class _Session:
    """창 하나를 계속 찍는 세션. 가장 새 장 하나만 쥐고 있습니다."""

    def __init__(self, api: _Api, device: _Device, hwnd: int) -> None:
        self._api, self._device, self.hwnd = api, device, hwnd
        self.owner = api.owner(hwnd)
        self.inset = api.inset(hwnd)
        self.white = api.hdr_white(hwnd)
        self.used = self.color_checked = time.monotonic()
        self.border_off = self.cursor_off = False
        self._item = self._pool = self._session = self._frame = 0
        self._size = self._pool_size = (0, 0)  # 창 크기, 윈도우가 찍어 주는 종이 크기(창보다 클 수 있음)
        self._odd: tuple[int, ...] | None = None
        self._cache: tuple[Any, Image.Image] | None = None
        try:
            self._open()
        except Exception:
            self.close()
            raise

    def _open(self) -> None:
        ptr = ctypes.c_void_p
        out = ptr()
        interop = self._api.factory("Windows.Graphics.Capture.GraphicsCaptureItem", _IID_ITEM_INTEROP)
        try:
            make = _method(interop, 3, wintypes.HWND, ptr, ptr)
            _check("CreateForWindow", make(self.hwnd, ctypes.byref(_IID_ITEM), ctypes.byref(out)))
        finally:
            _release(interop)
        self._item = int(out.value or 0)
        size = _SizeInt32()
        _check("Size", _method(self._item, 7, ptr)(ctypes.byref(size)))
        self._size = self._pool_size = (max(1, size.w), max(1, size.h))
        statics = self._api.factory("Windows.Graphics.Capture.Direct3D11CaptureFramePool", _IID_POOL_STATICS2)
        out = ptr()
        try:
            create = _method(statics, 6, ptr, ctypes.c_int32, ctypes.c_int32, _SizeInt32, ptr)
            hr = create(self._device.winrt, self._format, _BUFFERS, _SizeInt32(*self._size), ctypes.byref(out))
        finally:
            _release(statics)
        _check("CreateFreeThreaded", hr)
        self._pool = int(out.value or 0)
        out = ptr()
        _check("CreateCaptureSession", _method(self._pool, 10, ptr, ptr)(self._item, ctypes.byref(out)))
        self._session = int(out.value or 0)
        self.cursor_off = _put_bool(self._session, _IID_SESSION2, False)
        self.border_off = _put_bool(self._session, _IID_SESSION3, False)
        pace = _query(self._session, _IID_SESSION5)
        if pace:
            try:
                _method(pace, 7, ctypes.c_int64)(int(_TICK_SEC * 10_000_000))
            finally:
                _release(pace)
        _check("StartCapture", _method(self._session, 6)())

    @property
    def _format(self) -> int:
        return _BGRA8 if self.white is None else _RGBA16F

    def drain(self) -> bool:
        """밀린 장을 버리고 가장 새 장을 쥡니다. 새 장이 있었으면 True."""
        fresh = False
        take = _method(self._pool, 7, ctypes.c_void_p)
        for _ in range(_BUFFERS * 2):
            out = ctypes.c_void_p()
            _check("TryGetNextFrame", take(ctypes.byref(out)))
            frame = int(out.value or 0)
            if not frame:
                break
            size = _SizeInt32()
            hr = _method(frame, 8, ctypes.c_void_p)(ctypes.byref(size))
            if hr < 0:
                _close_release(frame)
                _check("ContentSize", hr)
            self.drop_frame()
            if size.w <= 0 or size.h <= 0:  # 접히거나 닫히는 중
                _close_release(frame)
                fresh = False
                continue
            self._size = (size.w, size.h)
            if size.w > self._pool_size[0] or size.h > self._pool_size[1]:
                # 커진 창은 옛 크기 종이에 찍혀 잘려 있습니다. 새 크기로 다시 받습니다. 작아진 창은 그대로 씁니다.
                _close_release(frame)
                self._pool_size = self._size
                again = _method(self._pool, 6, ctypes.c_void_p, ctypes.c_int32, ctypes.c_int32, _SizeInt32)
                _check("Recreate", again(self._device.winrt, self._format, _BUFFERS, size))
                fresh = False
                continue
            self._frame, fresh = frame, True
        return fresh

    def drop_frame(self) -> None:
        frame, self._frame, self._cache = self._frame, 0, None
        _close_release(frame)

    def wait(self, seconds: float) -> bool:
        until = time.monotonic() + seconds
        while not self._frame:
            self.drain()
            if self._frame:
                break
            if time.monotonic() >= until or not self._api.shootable(self.hwnd):
                return False
            time.sleep(0.004)
        return True

    def shoot(self, limit: int) -> tuple[Image.Image, tuple[int, int, int, int], tuple[int, int, int, int]] | None:
        """(안쪽 그림, 그 그림의 화면 좌표, 안쪽 전체의 화면 좌표).

        옛 방식처럼 화면 밖으로 나간 부분은 뺍니다(거기는 검게 찍히기도 합니다). HDR 그림은 폭이 limit 아래로
        내려가지 않는 만큼 미리 줄어 있을 수 있습니다.
        """
        self.drain()
        if not self.wait(RESIZE_FRAME_SEC):
            raise _NoFrame
        until = time.monotonic() + SETTLE_SEC
        while True:
            where = self._api.geometry(self.hwnd)
            if where is None:
                return None
            frame, client = where
            sizes = (frame[2] - frame[0], frame[3] - frame[1], *self._size, *(client[i] - frame[i] for i in range(4)))
            if sizes[0:2] == sizes[2:4] and min(sizes[4:6]) >= 0 and max(sizes[6:8]) <= 0:
                self._odd = None
                break
            # 창은 이미 바뀌었는데 바뀐 뒤의 장이나 보이는 자리가 아직 안 왔습니다. 늘 이런 창이면 한 번만 기다립니다.
            if sizes == self._odd or time.monotonic() >= until:
                self._odd = sizes
                break
            time.sleep(0.01)
            self.drain()
            if not self.wait(RESIZE_FRAME_SEC):
                raise _NoFrame
        box = _client_box(frame, _overlap(client, self._api.screen()), self._size)
        if box is None:
            return None
        level = 0 if self.white is None else _shrink_level(box[2] - box[0], limit)
        if self._cache is None or self._cache[0] != (box, level):
            texture = self._texture()
            try:
                self._cache = ((box, level), self._device.read(texture, box, self.white, level))
            finally:
                _release(texture)
        rect = (frame[0] + box[0], frame[1] + box[1], frame[0] + box[2], frame[1] + box[3])
        return self._cache[1], rect, client

    def _texture(self) -> int:
        """쥐고 있는 장의 그래픽 그림. 부른 쪽이 `_release` 로 놓습니다."""
        surface, access, out = ctypes.c_void_p(), 0, ctypes.c_void_p()
        _check("Surface", _method(self._frame, 6, ctypes.c_void_p)(ctypes.byref(surface)))
        try:
            access = _query(int(surface.value or 0), _IID_DXGI_ACCESS)
            if not access:
                raise WgcError("GetInterface")
            hr = _method(access, 3, ctypes.c_void_p, ctypes.c_void_p)(ctypes.byref(_IID_TEXTURE2D), ctypes.byref(out))
            _check("GetInterface", hr)
            return int(out.value or 0)
        finally:
            _release(access)
            _release(surface.value)

    def close(self) -> None:
        """세션을 닫습니다.

        창이 막 닫힌 순간에 닫으면 윈도우 안에서 영영 멈추는 일이 있습니다(2026-12-24 재현 · 부르는 차례와 무관).
        그래서 닫는 일은 따로 도는 스레드에 맡기고, 닫힌 창이면 윈도우가 뒷정리를 마칠 때까지 조금 기다렸다 닫습니다.
        """
        try:
            self.drop_frame()
        finally:
            parts, self._session, self._pool, self._item = (self._pool, self._session, self._item), 0, 0, 0
            if any(parts):
                gone = not self._api.user32.IsWindow(self.hwnd)
                if not gone and hasattr(self, "owner"):
                    gone = self._api.owner(self.hwnd) != self.owner

                def finish() -> None:
                    if gone:
                        time.sleep(DEAD_WINDOW_WAIT_SEC)
                    try:
                        _close_release(parts[0])
                    finally:
                        try:
                            _close_release(parts[1])
                        finally:
                            _release(parts[2])

                closer = threading.Thread(target=finish, name="wgc-close", daemon=True)
                closer.start()
                if not gone:
                    closer.join(CLOSE_WAIT_SEC)


# ---- 일꾼 스레드 ----------------------------------------------------------------


class _Worker:
    def __init__(self) -> None:
        self._jobs: queue.Queue[tuple[Callable[[], Any] | None, dict[str, Any], threading.Event | None]] = queue.Queue()
        self._lock = threading.Lock()
        self._api: _Api | None = None
        self._device: _Device | None = None
        self._sessions: dict[int, _Session] = {}
        self._failed: dict[int, float] = {}
        self._busy_since = 0.0
        self._retired = False
        self._closed = False
        self.reason = ""
        self.last_error = ""
        self.thread = threading.Thread(target=self._loop, name="wgc-capture", daemon=True)
        self.thread.start()

    def call(self, job: Callable[[], Any], timeout: float | None = None, must: bool = False) -> Any:
        """일꾼에게 시키고 기다립니다. 제때 못 끝내면 None 이고, 일꾼이 풀릴 때까지 새 일을 쌓지 않습니다.

        must 인 일(닫기)은 기다리다 지쳐도 버리지 않고, 일꾼이 풀리면 꼭 합니다.
        """
        wait = CALL_TIMEOUT_SEC if timeout is None else timeout
        box: dict[str, Any] = {}
        done = threading.Event()
        with self._lock:
            if self._retired or self._closed:
                return None
            if not must and (self.stuck() or self._jobs.qsize() >= _MAX_WAITING):
                return None
            self._jobs.put((job, box, done))
        if not done.wait(wait):
            box["skip"] = not must
            if wait > 0:
                self.last_error = "윈도우가 제때 대답하지 않았어요"
            return None
        return box.get("result")

    def stuck(self, seconds: float | None = None) -> bool:
        since = self._busy_since
        return bool(since) and time.monotonic() - since > (CALL_TIMEOUT_SEC if seconds is None else seconds)

    def retire(self) -> None:
        """멈춘 일꾼을 버립니다. 나중에라도 풀리면 쥔 것을 닫고 끝납니다."""
        with self._lock:
            if self._retired:
                return
            self._retired = True
            self._wake_pending()
            self._jobs.put((None, {}, None))

    def _wake_pending(self) -> None:
        while True:
            try:
                _job, _box, done = self._jobs.get_nowait()
            except queue.Empty:
                return
            if done is not None:
                done.set()

    def _loop(self) -> None:
        try:
            self._busy_since = time.monotonic()
            try:
                self._api = _Api()
            except Exception as exc:
                self.reason = str(exc)
            self._busy_since = 0.0
            ticked = time.monotonic()
            while not self._retired:
                try:
                    job, box, done = self._jobs.get(timeout=_TICK_SEC if self._sessions else None)
                except queue.Empty:
                    job, box, done = None, {}, None
                self._busy_since = time.monotonic()
                try:
                    if not self._retired and job is not None and not box.get("skip"):
                        box["result"] = job()
                except Exception as exc:
                    self.last_error = str(exc)
                    self._try_drop_all()  # 그래픽 장치가 사라졌을 수도 있으니 통째로 새로 엽니다.
                finally:
                    if done is not None:
                        done.set()
                # 부르는 쪽이 쉬지 않아도 밀린 장 비우기와 안 쓰는 세션 닫기는 제때 합니다.
                if not self._retired and time.monotonic() - ticked >= _TICK_SEC:
                    try:
                        self._tick()
                    except Exception as exc:
                        self.last_error = str(exc)
                        self._try_drop_all()
                    ticked = time.monotonic()
                self._busy_since = 0.0
        finally:
            with self._lock:
                self._closed = True
                self._wake_pending()
            self._try_drop_all()
            self._busy_since = 0.0

    def _try_drop_all(self) -> None:
        try:
            self.drop_all()
        except Exception as exc:
            self.last_error = str(exc)

    def _tick(self) -> None:
        now = time.monotonic()
        for hwnd, session in list(self._sessions.items()):
            try:
                if now - session.used > IDLE_CLOSE_SEC or not self._api.user32.IsWindow(hwnd) or self._api.owner(hwnd) != session.owner:
                    self.drop(hwnd)
                else:
                    session.drain()
            except Exception as exc:
                self.last_error = str(exc)
                self._try_drop_all()
                return

    def drop(self, hwnd: int, reopen: bool = False) -> None:
        """세션을 닫습니다. 곧바로 다시 열 때는(reopen) 새로 만드는 데 오래 걸리는 그래픽 장치를 쥐고 있습니다."""
        if threading.current_thread() is not self.thread:
            raise RuntimeError("다른 일꾼 스레드에서 세션을 닫을 수 없어요")
        session = self._sessions.pop(hwnd, None)
        try:
            if session is not None:
                session.close()
        finally:
            if not reopen:
                self._drop_idle_device()

    def _drop_idle_device(self) -> None:
        if not self._sessions and self._device is not None:
            device, self._device = self._device, None
            device.close()

    def drop_all(self) -> None:
        if threading.current_thread() is not self.thread:
            raise RuntimeError("다른 일꾼 스레드에서 세션을 닫을 수 없어요")
        first_err: Exception | None = None
        try:
            for hwnd in list(self._sessions):
                try:
                    self.drop(hwnd, reopen=True)
                except Exception as exc:
                    self.last_error = str(exc)
                    if first_err is None:
                        first_err = exc
        finally:
            self._failed.clear()
            self._drop_idle_device()
        if first_err is not None:
            raise first_err

    def shoot(self, hwnd: int, limit: int) -> Any:
        api = self._api
        if api is None:
            return None
        if not api.shootable(hwnd):
            self.drop(hwnd)  # 접힌 동안은 붙들지 않습니다. 다시 펴졌을 때 접히기 전 장이 나가지도 않습니다.
            return None
        now = time.monotonic()
        if self._device is not None and not self._device.alive():
            self.drop_all()
        session = self._sessions.get(hwnd)
        if session is not None and session.owner != api.owner(hwnd):
            self.drop(hwnd, reopen=True)  # 닫힌 창의 번호를 다른 창이 물려받았습니다.
            session = None
        if session is not None and session.inset != api.inset(hwnd):
            # 최대화 · 테두리 없는 창으로 바뀌면 윈도우가 옛 틈으로 잘라 줘서 그림이 밀립니다. 새로 엽니다.
            self.drop(hwnd, reopen=True)
            session = None
        if session is not None and now - session.color_checked > _COLOR_CHECK_SEC:
            session.color_checked = now
            if session.white != api.hdr_white(hwnd):
                self.drop(hwnd, reopen=True)
                session = None
        for again in (True, False):
            if session is None:
                session = self._open(hwnd)
                if session is None:
                    return None
            session.used = time.monotonic()
            try:
                return session.shoot(limit)
            except _NoFrame:
                # 움직임이 없는 창은 연 직후나 크기가 바뀐 뒤에 장이 끝내 안 오는 때가 드물게 있습니다. 새로 열면 옵니다.
                again = again and api.shootable(hwnd)
                if self._device is not None and not self._device.alive():
                    self.drop_all()
                else:
                    self.drop(hwnd, reopen=again)
                session = None
                if not again:
                    return None
        return None

    def _open(self, hwnd: int, *, retry_device: bool = True) -> _Session | None:
        now = time.monotonic()
        if now - self._failed.get(hwnd, -_RETRY_SEC) < _RETRY_SEC:
            self._drop_idle_device()
            return None
        while len(self._sessions) >= MAX_SESSIONS:
            self.drop(min(self._sessions, key=lambda h: self._sessions[h].used))
        try:
            if self._device is None:
                self._device = _Device(self._api)
            session = _Session(self._api, self._device, hwnd)
        except Exception as exc:
            if self._device is not None and not self._device.alive():
                self.drop_all()
                if retry_device:
                    return self._open(hwnd, retry_device=False)
            self._failed = {h: at for h, at in self._failed.items() if now - at < _RETRY_SEC}
            self._failed[hwnd] = now
            self.last_error = str(exc)
            self._drop_idle_device()
            return None
        self._sessions[hwnd] = session
        session.wait(FIRST_FRAME_SEC)
        return session

    def snapshot(self) -> dict[str, Any]:
        sessions = [
            {"hwnd": s.hwnd, "border_off": s.border_off, "cursor_off": s.cursor_off, "hdr": s.white is not None}
            for s in self._sessions.values()
        ]
        return {"available": self._api is not None, "reason": self.reason, "sessions": sessions}


_worker: _Worker | None = None
_stuck_workers: list[_Worker] = []
_worker_lock = threading.Lock()


def _get_worker() -> _Worker:
    global _worker
    with _worker_lock:
        if _worker is None:
            _worker = _Worker()
            atexit.register(close)
        elif _worker._closed or _worker._retired or not _worker.thread.is_alive():
            old = _worker
            _worker = _Worker()
            old.retire()
            if old.thread.is_alive():
                _stuck_workers[:] = [w for w in _stuck_workers if w.thread.is_alive()]
                _stuck_workers.append(old)
        elif _worker.stuck(GIVE_UP_SEC):
            _stuck_workers[:] = [old for old in _stuck_workers if old.thread.is_alive()]
            if len(_stuck_workers) < MAX_STUCK_WORKERS:
                old = _worker
                _worker = _Worker()
                _stuck_workers.append(old)
                old.retire()
        return _worker


# ---- 바깥에서 쓰는 것 -------------------------------------------------------------


def status() -> dict[str, Any]:
    """지금 상태. `available` 이 False 면 `reason` 에 까닭이 있습니다.

    `sessions` 의 `border_off` 가 False 면 그 창에 윈도우가 노란 테두리를 그립니다(윈도우 10 은 못 끕니다).
    """
    if os.name != "nt":
        return {"available": False, "reason": "윈도우가 아니에요", "sessions": [], "last_error": ""}
    worker = _get_worker()
    snap = worker.call(worker.snapshot) or {
        "available": False, "reason": "윈도우가 제때 대답하지 않았어요", "sessions": [],
    }
    return {**snap, "last_error": worker.last_error}


def available() -> bool:
    """이 PC 에서 창만 찍기를 쓸 수 있는가."""
    return bool(status()["available"])


def capture_window_pil(hwnd: int, max_width: int = 1280) -> tuple[Image.Image, dict[str, Any]] | None:
    """창의 안쪽만 찍어 (RGB 그림, 메타)로 돌려줍니다. 최소화 · 닫힘 · 못 쓰는 PC 는 None 입니다."""
    if os.name != "nt" or not hwnd:
        return None
    try:
        h_int = int(hwnd)
        worker = _get_worker()
        limit = max(64, int(max_width or 1280))
        shot = worker.call(lambda w=worker, h=h_int, lim=limit: w.shoot(h, lim))
        if shot is None:
            return None
        img, rect, client = shot
        width, height = rect[2] - rect[0], rect[3] - rect[1]
        size = (limit, max(1, round(height * (limit / width)))) if width > limit else (width, height)
        if img.size != size:
            img = img.resize(size, Image.Resampling.LANCZOS, reducing_gap=1.0)
        else:
            img = img.copy()  # 쥐고 있는 그림을 부른 쪽이 고쳐도 다음 장에 묻지 않게 합니다.
        return img, {
            "hwnd": h_int,
            "width": img.width,
            "height": img.height,
            "orig_width": width,
            "orig_height": height,
            "client_width": client[2] - client[0],
            "client_height": client[3] - client[1],
            "rect": rect,
            "client_rect": client,
            "scale": round(img.width / width, 6),
        }
    except Exception:
        return None


def capture_client_rgb(hwnd: int, max_width: int = 960) -> Image.Image | None:
    """창의 안쪽만 찍어 비율을 지킨 RGB 그림으로 돌려줍니다."""
    shot = capture_window_pil(hwnd, max(64, int(max_width or 960)))
    return shot[0] if shot is not None else None


def queue_close() -> None:
    """닫기 요청을 지금 쓰는 일꾼에게만 바로 맡겨요."""
    with _worker_lock:
        worker = _worker
        if worker is not None:
            worker.call(worker.drop_all, timeout=0, must=True)


def close(hwnd: int | None = None) -> None:
    """찍기를 멈춥니다. 창 번호를 주면 그 창만, 안 주면 모두 닫습니다. 여러 번 불러도 됩니다."""
    target = None if hwnd is None else int(hwnd)
    deadline = time.monotonic() + CALL_TIMEOUT_SEC * 2
    seen: list[_Worker] = []
    worker = _worker
    while worker is not None and all(worker is not prev for prev in seen):
        seen.append(worker)
        remaining = deadline - time.monotonic()
        job = worker.drop_all if target is None else (lambda w=worker, h=target: w.drop(h))
        if remaining <= 0:
            worker.call(job, timeout=0, must=True)
            return
        worker.call(job, timeout=min(CALL_TIMEOUT_SEC, remaining), must=True)
        latest = _worker
        if worker is latest:
            return
        worker = latest  # 기다리는 사이에 일꾼이 바뀌었으면 새 일꾼의 것도 닫습니다.
