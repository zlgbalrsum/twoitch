"""같은 설정 폴더로 두 번 켜는 것을 막습니다 (두 벌이 돌면 서로의 대화·설정을 덮어씁니다)."""

from __future__ import annotations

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
        except OSError:
            handle.close()
            return False
        self._file = handle
        return True

    def publish_port(self, port: int) -> None:
        if self._file is None:
            return
        try:
            atomic_write_json(self._info_path, {"port": int(port), "pid": os.getpid()}, durable=False)
        except OSError:
            pass

    def find_running_port(self, wait_sec: float = 3.0) -> int:
        """먼저 켜진 투위치가 실제로 응답하는 포트를 찾습니다. 없으면 0."""
        deadline = time.monotonic() + wait_sec
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        while True:
            try:
                info = json.loads(self._info_path.read_text(encoding="utf-8"))
                port = int(info["port"])
                if 0 < port < 65536:
                    with opener.open(f"http://127.0.0.1:{port}/api/sessions", timeout=1.0) as resp:
                        if json.loads(resp.read()).get("ok") is True:
                            return port
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            if time.monotonic() >= deadline:
                return 0
            time.sleep(0.2)

    def release(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            self._info_path.unlink(missing_ok=True)
        except OSError:
            pass
        try:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
        handle.close()
