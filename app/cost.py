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
    return next((r for r in rows if (r.get("from") or "") <= day <= (r.get("until") or "9999")), None)


def _nonneg_int(value: Any) -> int:
    return max(0, int(value or 0))


def usd(conn: str, model: str, usage: dict[str, Any], day: str | None = None) -> float | None:
    """한 번 부른 값(달러). 중계 서버나 요금표에 없는 모델처럼 모르면 None."""
    row = _price_row(model, day or date.today().isoformat()) if conn else None
    if row is None or row.get("input") is None or row.get("output") is None:
        return None
    total = _nonneg_int(usage.get("input"))
    read = min(total, _nonneg_int(usage.get("cached")))
    write_long = min(total - read, _nonneg_int(usage.get("cache_write_long")))
    write = min(total - read - write_long, _nonneg_int(usage.get("cache_write")))
    output = _nonneg_int(usage.get("output"))
    extra = row.get("long") or {}
    is_long = bool(extra) and extra.get("above") is not None and total > int(extra["above"])
    served = str(usage.get("served") or "standard")
    listed = (row.get("tierRows") or {}).get(served)
    if listed:
        p_in, p_read, p_write, p_out = (
            listed[4:8] if is_long and len(listed) >= 8 and listed[4] is not None else listed[:4]
        )
        p_write_long = None
        times = 1.0
    else:
        p_in, p_read, p_write, p_write_long, p_out = (
            row.get(k) for k in ("input", "cacheRead", "cacheWrite", "cacheWriteLong", "output")
        )
        times = 1.0
        if served not in ("standard", "unknown"):
            way = (_WAYS["ways"]["table"].get(conn) or {}).get(served) or {}
            tier_x = (row.get("tiers") or {}).get(served)
            if tier_x is None:
                tier_x = way.get("x")
            times = float(1.0 if tier_x is None else tier_x)
        if is_long:
            in_x = (
                float(extra["inputX"])
                if extra.get("inputX") is not None
                else (float(extra["input"]) / p_in if extra.get("input") is not None and p_in else 1.0)
            )
            out_x = (
                float(extra["outputX"])
                if extra.get("outputX") is not None
                else (float(extra["output"]) / p_out if extra.get("output") is not None and p_out else 1.0)
            )
            p_in = extra["input"] if extra.get("input") is not None else p_in * in_x
            p_read = extra["cacheRead"] if extra.get("cacheRead") is not None else (p_read * in_x if p_read is not None else None)
            p_write = extra["cacheWrite"] if extra.get("cacheWrite") is not None else (p_write * in_x if p_write is not None else None)
            p_write_long = (
                extra["cacheWriteLong"]
                if extra.get("cacheWriteLong") is not None
                else (p_write_long * in_x if p_write_long is not None else None)
            )
            p_out = extra["output"] if extra.get("output") is not None else p_out * out_x
    p_read = p_in if p_read is None else p_read
    p_write = p_in if p_write is None else p_write
    p_write_long = p_write if p_write_long is None else p_write_long
    spent = (
        (total - read - write - write_long) * p_in
        + read * p_read
        + write * p_write
        + write_long * p_write_long
        + output * p_out
    )
    return spent * times / 1_000_000
