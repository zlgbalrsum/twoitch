"""requirements.txt 의 부품이 알맞은 판으로 깔려 있는지 봅니다. run.bat 이 켜기 전에 불러요(부품 없이도 돌아야 해요)."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re
import sys

_REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"


def _numbers(ver: str) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", ver)[:3]]
    return tuple(nums + [0] * (3 - len(nums)))


def required() -> list[tuple[str, list[tuple[str, str]]]]:
    out = []
    for line in _REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        m = re.match(r"([A-Za-z0-9_-]+)\s*((?:[<>]=?[\d.]+,?\s*)+)", line.split("#")[0])
        if m:
            out.append((m.group(1), re.findall(r"([<>]=?)([\d.]+)", m.group(2))))
    return out


def installed() -> dict[str, str]:
    out = {}
    for name, _limits in required():
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = ""
    return out


def problems() -> list[str]:
    """없거나 판이 안 맞는 부품을 사람이 읽을 글로 돌려줍니다. 다 괜찮으면 빈 목록."""
    have = installed()
    out = []
    for name, limits in required():
        if not have[name]:
            out.append(f"{name}: 없어요")
            continue
        now = _numbers(have[name])
        fits = {">=": lambda b: now >= b, ">": lambda b: now > b, "<": lambda b: now < b, "<=": lambda b: now <= b}
        if not all(fits[op](_numbers(bound)) for op, bound in limits):
            out.append(f"{name}: 지금 {have[name]} · 필요한 판 {','.join(op + bound for op, bound in limits)}")
    return out


if __name__ == "__main__":
    found = problems()
    for text in found:
        print(f" - {text}")
    sys.exit(1 if found else 0)
