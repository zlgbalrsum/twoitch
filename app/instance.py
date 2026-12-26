"""같은 설정 폴더로 두 번 켜는 것을 막습니다 (두 벌이 돌면 서로의 대화·설정을 덮어씁니다)."""

from __future__ import annotations

import errno
import http.client
import json
import os
from pathlib import Path
import time
from typing import Any
import urllib.request

from .storage import atomic_write_json

try:
    import msvcrt
except ImportError:  # pragma: no cover
    msvcrt = None  # type: ignore[assignment]


def key_cookie(port: int, key: str) -> str:
    """화면이 서버에 보여 주는 로컬 열쇠. 쿠키는 포트를 가리지 않아서 이름에 포트를 넣어요."""
    return f"twoitch_key_{port}={key}"


def entry_url(port: int, key: str) -> str:
    """열쇠를 한 번 실어 여는 주소. 서버가 쿠키로 바꾸고 주소에서는 지워요."""
    return f"http://127.0.0.1:{port}" + (f"/?k={key}" if key else "")


def read_running(data_dir: Path) -> tuple[int, str]:
    """켜져 있는 투위치가 적어 둔 (포트, 로컬 열쇠). 없으면 (0, "")."""
    try:
        info = json.loads((Path(data_dir) / "running.json").read_text(encoding="utf-8"))
        port = int(info["port"])
        return (port, str(info.get("key") or "")) if 0 < port < 65536 else (0, "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return 0, ""


class InstanceLock:
    """프로세스가 끝나면(강제 종료 포함) 운영체제가 저절로 풀어 주는 파일 잠금."""

    def __init__(self, data_dir: Path) -> None:
        self._lock_path = Path(data_dir) / "running.lock"
        self._info_path = Path(data_dir) / "running.json"
        self._file: Any = None

    def acquire(self) -> bool:
        """이미 다른 투위치가 켜져 있을 때만 False. 잠금 자체를 못 쓰는 환경이면 막지 않습니다."""
        if msvcrt is None:
            return True
        try:
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            handle = self._lock_path.open("a+b")
        except OSError:
            return True
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            handle.close()
            if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK) and getattr(exc,"winerror",None) not in (32,33):
                raise
            return False
        self._file = handle
        self.clear_registration()
        return True

    def publish_port(self, port: int, key: str = "") -> None:
        if self._file is None:
            return
        try:
            atomic_write_json(self._info_path, {"port": int(port), "pid": os.getpid(), "key": key}, durable=False)
        except OSError:
            pass

    def find_running_port(self, wait_sec: float = 3.0) -> int:
        """먼저 켜진 투위치가 실제로 응답하는 포트를 찾습니다. 없으면 0."""
        return self.find_running(wait_sec)[0]

    def find_running(self, wait_sec: float = 5.0) -> tuple[int, str]:
        """서버의 응답을 확인한 시점의 포트와 열쇠를 한 쌍으로 돌려줘요."""
        deadline = time.monotonic() + wait_sec
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while True:
            try:
                port, key = read_running(self._info_path.parent)
                if port:
                    ask = urllib.request.Request(f"http://127.0.0.1:{port}/api/sessions", headers={"Cookie": key_cookie(port, key)})
                    with opener.open(ask, timeout=1.0) as resp:
                        if json.loads(resp.read(2_000_000)).get("ok") is True:
                            return port, key
            except (OSError, ValueError, AttributeError, http.client.HTTPException):
                pass
            if time.monotonic() >= deadline:
                return 0, ""
            time.sleep(0.2)

    def clear_registration(self) -> None:
        if self._file is None:
            return
        try:
            self._info_path.unlink(missing_ok=True)
        except OSError:
            pass

    def release(self) -> None:
        self.clear_registration()
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        handle.close()
