"""작은 곳만 견주기. 고른 네모 안이 바뀌면 화면 전체가 그대로여도 새 장면으로 쳐요. 견주는 일은 app/capture.py 가 해요.

고리 이름은 features/__init__.py 에 있어요.
"""

from __future__ import annotations

import math
from typing import Any

from .. import capture

MAX_REGIONS = 4  # web/features/roi.js 의 MAX_REGIONS 와 같아요.
MIN_SIDE = 0.01  # web/features/roi.js 의 MIN_SIDE 와 같아요. 이보다 작으면 줄여 찍은 그림에 남지 않아요.
MAX_NAME = 20

DEFAULTS: dict[str, Any] = {"watch_regions": []}  # [{name, x, y, w, h}] · 창 안쪽 크기에 대한 비율


_regions: list[dict[str, Any]] = []


def _clean(item: Any) -> dict[str, Any] | None:
    try:
        x, y, w, h = (float(item[key]) for key in "xywh")
    except (TypeError, KeyError, ValueError, OverflowError):
        return None
    if not all(map(math.isfinite, (x, y, w, h))):
        return None
    left, top = max(0.0, min(1.0, x)), max(0.0, min(1.0, y))
    right, bottom = max(0.0, min(1.0, x + w)), max(0.0, min(1.0, y + h))
    side = round(right - left, 4), round(bottom - top, 4)
    if min(side) < MIN_SIDE:
        return None
    name = " ".join(str(item.get("name") or "").split())[:MAX_NAME].strip()
    return {"name": name, "x": round(left, 4), "y": round(top, 4), "w": side[0], "h": side[1]}


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    given = raw.get("watch_regions")
    kept: dict[tuple[float, ...], dict[str, Any]] = {}
    for item in given if isinstance(given, list) else []:
        region = _clean(item) if isinstance(item, dict) else None
        if region is not None and len(kept) < MAX_REGIONS:
            kept.setdefault(_rect(region), region)
    for number, region in enumerate(kept.values(), 1):
        region["name"] = region["name"] or f"네모 {number}"
    cfg["watch_regions"] = list(kept.values())


def _rect(region: dict[str, Any]) -> tuple[float, ...]:
    return tuple(region[key] for key in "xywh")


def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    on_config(store.get_config())


def on_config(cfg: dict[str, Any]) -> None:
    global _regions
    _regions = [dict(region) for region in cfg.get("watch_regions") or []]
    capture.set_regions(_rect(region) for region in _regions)


def state_extra() -> dict[str, Any] | None:
    """고른 네모와, 창이 화면 밖으로 나가 일부만 찍힐 때 그 찍힌 자리를 알려요. 미리보기 위의 네모가 그만큼 옮겨져요."""
    part = [round(v, 4) for v in capture.shown_part()]
    extra: dict[str, Any] = {} if part == [0, 0, 1, 1] else {"part": part}
    if _regions:
        extra["regions"] = _regions
        if small := capture.small_regions():
            extra["small"] = list(small)
    return extra or None
