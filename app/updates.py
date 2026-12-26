"""새 판이 나왔는지 하루 한 번 GitHub 에 판 번호만 물어봅니다. 내려받거나 설치하지 않고, 이 PC 에 대한 것은 아무것도 보내지 않아요."""

from __future__ import annotations

from datetime import date
import http.client
import json
from pathlib import Path
import re
import urllib.request

from . import __version__, brand
from .storage import atomic_write_json

_LATEST_URL = "https://api.github.com/repositories/1499561928/releases/latest"  # 투위치 공개 저장소의 번호
_FILE_NAME = "update-check.json"
_VERSION_RE = re.compile(r"v?(\d+(?:\.\d+){1,3})")


def _numbers(ver: str) -> tuple[int, ...]:
    nums = [int(n) for n in ver.split(".")]
    return tuple(nums + [0] * (4 - len(nums)))


def _ask_latest() -> str:
    req = urllib.request.Request(_LATEST_URL, headers={"User-Agent": brand.SLUG, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=8) as resp:
        return str(json.loads(resp.read(1_000_000)).get("tag_name") or "")


def newer_version(data_dir: Path, now: str = __version__, day: str | None = None) -> str:
    """지금보다 새 판이 있으면 그 판 번호, 없거나 모르면 빈 글. 오늘 이미 물었으면 그때 답을 씁니다."""
    today = day or date.today().isoformat()
    path = data_dir / _FILE_NAME
    try:
        seen = json.loads(path.read_text(encoding="utf-8"))
        latest = str(seen["latest"] or "") if seen["day"] == today else ""
        if not _VERSION_RE.fullmatch(latest):
            latest = ""
    except (OSError, ValueError, KeyError, TypeError):
        latest = ""
    if not latest:
        try:
            latest = _ask_latest()
        except (OSError, ValueError, AttributeError, http.client.HTTPException):
            return ""  # 인터넷이 없거나 답이 이상하면 조용히 넘어가고 다음에 켤 때 다시 물어요.
        if not _VERSION_RE.fullmatch(latest):
            return ""
        try:
            atomic_write_json(path, {"day": today, "latest": latest}, durable=False)
        except OSError:
            pass
    found, mine = _VERSION_RE.fullmatch(latest), _VERSION_RE.match(now)  # 지금 판은 3.9.0-rc1 처럼 뒤에 글자가 붙을 수 있어요.
    if not found or not mine:
        return ""
    published, local = _numbers(found.group(1)), _numbers(mine.group(1))
    preview = re.fullmatch(r"[-.]?(?:alpha|beta|rc|dev|pre|a|b)[-_.]?\d*", now[mine.end():], re.IGNORECASE)
    return found.group(1) if published > local or (published == local and preview) else ""
