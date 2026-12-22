"""설정·세션·아바타 등 로컬 파일의 원자적 저장 도우미."""

from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
from typing import Any

# 백신·색인·동기화 프로그램이 파일을 잠깐 잡았을 때 나는 Windows 오류
# (5: 액세스 거부, 32: 다른 프로세스가 사용 중, 33: 잠긴 영역)
_TRANSIENT_WINERRORS = frozenset({5, 32, 33})
_REPLACE_DELAYS = (0.02, 0.05, 0.1, 0.2, 0.4)


def replace_with_retry(src: Path, dst: Path) -> None:
    """os.replace를 실행하되 일시적인 파일 잠금 오류면 짧게 기다렸다 다시 시도합니다."""
    for delay in (*_REPLACE_DELAYS, None):
        try:
            os.replace(src, dst)
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in _TRANSIENT_WINERRORS:
                raise
            time.sleep(delay)


def unlink_with_retry(path: Path) -> None:
    """파일을 지우되 일시적인 파일 잠금 오류면 짧게 기다렸다 다시 시도합니다."""
    for delay in (*_REPLACE_DELAYS, None):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in _TRANSIENT_WINERRORS:
                raise
            time.sleep(delay)


def atomic_write_bytes(path: Path, data: bytes, *, durable: bool = True) -> None:
    """같은 폴더의 임시 파일에 다 쓴 뒤 교체합니다. 실패하면 임시 파일을 남기지 않습니다.

    durable=True면 교체 전에 디스크까지 내려써 정전·강제 종료 때 빈 파일이 남는 것을 막습니다.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    replaced = False
    try:
        with tmp.open("wb") as fp:
            fp.write(data)
            fp.flush()
            if durable:
                os.fsync(fp.fileno())
        replace_with_retry(tmp, path)
        replaced = True
    finally:
        if not replaced:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


def atomic_write_text(path: Path, text: str, *, durable: bool = True) -> None:
    atomic_write_bytes(path, text.encode("utf-8"), durable=durable)


def atomic_write_json(path: Path, obj: Any, *, indent: int | None = 2, durable: bool = True) -> None:
    separators = (",", ":") if indent is None else None
    text = json.dumps(obj, ensure_ascii=False, indent=indent, separators=separators) + "\n"
    atomic_write_text(path, text, durable=durable)
