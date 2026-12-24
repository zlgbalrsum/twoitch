"""방송 채팅을 읽어 오는 곳. 앱에 붙이는 일은 app/features/livechat.py 가 해요.

읽는 쪽(twitch.read · chzzk.read)은 아래 셋을 하나씩 내놓아요. 조용하면 약 1초마다 None 을 내놓아 멈출 틈을 줘요.
채팅 글과 채널 이름은 화면 · 콘솔 · 파일 어디에도 적지 않아요. 오류 글에도 넣지 않아요.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
import random
import threading
import time
from typing import Union

_WAIT_SEC = (2.0, 120.0)  # 끊긴 뒤 쉬는 시간. 두 배씩 늘려요.
_STEADY_SEC = 60.0  # 이만큼 붙어 있었으면 다음에 끊겼을 때 처음부터 다시 세요.


@dataclass(frozen=True)
class Up:
    """채널에 붙었어요."""


@dataclass(frozen=True)
class Said:
    user: str
    text: str
    id: str = ""


@dataclass(frozen=True)
class Gone:
    """방송 쪽에서 지운 글. 둘 다 비면 모두 지운 거예요."""

    user: str = ""
    id: str = ""


Item = Union[Up, Said, Gone, None]


class Trouble(Exception):
    """사용자에게 그대로 보여 줄 까닭. final 이면 사용자가 무언가 고치기 전에는 다시 해도 소용없어요."""

    def __init__(self, text: str, final: bool = False) -> None:
        super().__init__(text)
        self.final = final


class Reader:
    """채널 하나를 읽는 스레드. tell(reader, 상태, 글) · take(reader, 받은 것) 을 자기 스레드에서 불러요."""

    def __init__(
        self,
        source: Callable[[threading.Event], Iterator[Item]],
        tell: Callable[["Reader", str, str], None],
        take: Callable[["Reader", Item], None],
    ) -> None:
        self._source, self._tell, self._take = source, tell, take
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._run, name="livechat", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        wait = _WAIT_SEC[0]
        while not self._stop.is_set():
            self._tell(self, "busy", "채팅에 붙는 중이에요.")
            up_at = 0.0
            why = "연결이 끊겼어요."
            items = self._source(self._stop)
            try:
                for item in items:
                    if self._stop.is_set():
                        return
                    if isinstance(item, Up):
                        up_at = up_at or time.monotonic()
                        self._tell(self, "ok", "채팅을 읽고 있어요.")
                    else:
                        self._take(self, item)
            except Trouble as exc:
                if exc.final:
                    self._tell(self, "err", str(exc))
                    return
                why = str(exc)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass  # 끊김이거나 알 수 없는 답이에요. 글이 섞일 수 있어 내용은 적지 않아요.
            finally:
                items.close()
            if up_at and time.monotonic() - up_at >= _STEADY_SEC:
                wait = _WAIT_SEC[0]
            self._tell(self, "wait", f"{why} {round(wait)}초쯤 뒤에 다시 이어요.")
            self._stop.wait(wait * random.uniform(0.8, 1.2))
            wait = min(wait * 2, _WAIT_SEC[1])
