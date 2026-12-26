"""누르고 말하기의 마이크 쪽. 소리는 기억에만 두고 파일로 남기지 않아요."""

from __future__ import annotations

from array import array
import contextlib
import importlib.util
import os
import time
from typing import Any

RATE = 16_000  # 받아쓰기 모델이 듣는 빠르기 (16비트 · 한 갈래)
MAX_SEC = 30.0
MIN_SEC = 0.3
_TAIL_SEC = 0.2  # 윈도우가 소리를 0.15초쯤 늦게 줘요. 떼자마자 닫으면 끝말이 잘려요.
_QUIET_PEAK = 100  # 32768 가운데. 말소리는 아주 작아도 수백은 돼요.

NO_PART = "마이크 부품이 없어요. 투위치 폴더의 install-deps.bat 을 다시 눌러 「누르고 말하기」 부품을 고른 뒤 투위치를 다시 켜 주세요."
_WHERE = "윈도우 설정 → 개인 정보 및 보안 → 마이크"
BLOCKED = f"윈도우가 마이크를 막고 있어요. {_WHERE}에서 「마이크 액세스」와 「데스크톱 앱이 마이크에 액세스하도록 허용」을 켜 주세요."


class MicError(RuntimeError):
    """마이크를 못 쓰는 까닭. 그대로 화면에 보여 줘요."""


def _windows_blocks_mic() -> bool:
    if os.name != "nt":
        return False
    import winreg

    base = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, base), (winreg.HKEY_CURRENT_USER, base), (winreg.HKEY_CURRENT_USER, base + r"\NonPackaged")):
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                    return True
        except OSError:
            continue  # 그 칸이 없으면 막지 않은 것이에요.
    return False


def why_not() -> str:
    """마이크를 못 쓰는 까닭. 쓸 수 있어 보이면 빈 글이에요. 마이크는 열지 않아요."""
    if importlib.util.find_spec("sounddevice") is None:
        return NO_PART
    return BLOCKED if _windows_blocks_mic() else ""


def _sounddevice() -> Any:
    try:
        import sounddevice
    except (ImportError, OSError) as exc:
        raise MicError(NO_PART) from exc
    return sounddevice


def warm_up() -> None:
    """부품을 미리 읽어 첫 말이 안 잘리게 해요. 마이크는 열지 않아요."""
    with contextlib.suppress(MicError):
        _sounddevice()


def _default_mic(sd: Any) -> int | None:
    """윈도우가 지금 기본으로 고른 마이크를 따라가는 자리(MME 의 첫 입력). 없으면 부품이 고르게 둬요."""
    for api in sd.query_hostapis():
        if api["name"] == "MME":
            return next((i for i in api["devices"] if sd.query_devices(i)["max_input_channels"] > 0), None)
    return None


class Recording:
    """만들면 바로 듣기 시작하고, stop() 이 들은 소리(16비트 PCM)를 돌려줍니다."""

    def __init__(self) -> None:
        self._chunks: list[bytes] = []
        sd = _sounddevice()
        self._lost = sd.PortAudioError
        try:
            self._stream = self._open(sd)
        except sd.PortAudioError:
            # 켠 뒤에 마이크를 꽂거나 바꾸면 목록이 낡아 있어요. 새로 읽고 한 번만 더 해요.
            sd._terminate()
            sd._initialize()
            try:
                self._stream = self._open(sd)
            except sd.PortAudioError as exc:
                raise MicError(why_not() or f"마이크를 열지 못했어요. 마이크가 꽂혀 있는지, {_WHERE}에서 허락돼 있는지 봐 주세요.") from exc

    def _open(self, sd: Any) -> Any:
        stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", device=_default_mic(sd), callback=self._take)
        try:
            stream.start()
        except Exception:
            with contextlib.suppress(Exception):
                stream.close()
            raise
        return stream

    def _take(self, data: Any, _frames: int, _time: Any, _status: Any) -> None:
        self._chunks.append(bytes(data))

    def stop(self) -> bytes:
        try:
            time.sleep(_TAIL_SEC)
            with contextlib.suppress(self._lost):
                self._stream.stop()
        finally:  # 멈추지 못했어도 꼭 닫아요. 안 닫으면 마이크가 열린 채 남아요.
            with contextlib.suppress(self._lost):
                self._stream.close()
        return b"".join(self._chunks)


def seconds(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE


def why_silent(pcm: bytes) -> str:
    """보낼 말소리가 없으면 그 까닭. 있으면 빈 글이에요."""
    samples = array("h", pcm)
    peak = max(max(samples), -min(samples)) if samples else 0
    if not peak:
        return why_not() or f"마이크에서 소리가 하나도 안 들어왔어요. 마이크가 음소거인지, {_WHERE}에서 허락돼 있는지 봐 주세요."
    return "말소리가 안 들려서 보내지 않았어요. 마이크에 조금 더 가까이 말해 주세요." if peak < _QUIET_PEAK else ""
