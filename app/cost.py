"""AI 가 알려 준 토큰 수를 공용 요금표로 셈합니다. 어림값이고, 청구서가 맞아요."""

from __future__ import annotations

from datetime import date
from typing import Any

from .shared_info import model_info
from .shared_ways import SHARED as _WAYS


def _price_row(model: str, day: str) -> dict[str, Any] | None:
    rows = (model_info(model) or {}).get("price")
    if not isinstance(rows, list):
        return None
    return next((r for r in rows if r.get("from", "") <= day <= r.get("until", "9999")), None)


def usd(conn: str, model: str, usage: dict[str, Any], day: str | None = None) -> float | None:
    """한 번 부른 값(달러). 중계 서버나 요금표에 없는 모델처럼 모르면 None."""
    row = _price_row(model, day or date.today().isoformat()) if conn else None
    if row is None or row.get("input") is None or row.get("output") is None:
        return None
    total = int(usage.get("input") or 0)
    read = min(total, int(usage.get("cached") or 0))
    write = min(total - read, int(usage.get("cache_write") or 0))
    extra = row.get("long") or {}
    is_long = bool(extra) and total > int(extra["above"])
    served = str(usage.get("served") or "standard")
    listed = (row.get("tierRows") or {}).get(served)
    if listed:
        p_in, p_read, p_write, p_out = (listed[4:8] if is_long and listed[4] is not None else listed[:4])
        times = 1.0
    else:
        p_in, p_read, p_write, p_out = (row.get(k) for k in ("input", "cacheRead", "cacheWrite", "output"))
        times = 1.0
        if served not in ("standard", "unknown"):
            way = (_WAYS["ways"]["table"].get(conn) or {}).get(served) or {}
            times = float((row.get("tiers") or {}).get(served) or way.get("x") or 1.0)
        if is_long:
            in_x, out_x = float(extra.get("inputX") or 1), float(extra.get("outputX") or 1)
            p_in = extra.get("input", p_in * in_x)
            p_read = extra.get("cacheRead", p_read * in_x if p_read is not None else None)
            p_write = p_write * in_x if p_write is not None else None
            p_out = extra.get("output", p_out * out_x)
    p_read = p_in if p_read is None else p_read
    p_write = p_in if p_write is None else p_write
    spent = (total - read - write) * p_in + read * p_read + write * p_write + int(usage.get("output") or 0) * p_out
    return spent * times / 1_000_000
