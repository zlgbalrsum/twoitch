"""requirements.txt 의 부품이 알맞은 판으로 깔려 있는지 봅니다. run.bat 이 켜기 전에 불러요(부품 없이도 돌아야 해요)."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re
import subprocess
import sys

_REQUIREMENTS = Path(__file__).resolve().parent.parent / "requirements.txt"
# 골라서 까는 「누르고 말하기」 부품. install-deps.bat 이 `deps.py --ask` 로 물어봐요.
OPTIONAL = {
    "2": ["sounddevice>=0.5.5,<0.6"],
    "3": ["sounddevice>=0.5.5,<0.6", "faster-whisper>=1.2.1,<2"],
}
_ASK = """
필수 패키지를 다 깔았어요. 「누르고 말하기」 부품도 깔까요?
키를 누른 채 말하면 글로 바꿔 보내는 기능이에요. 나중에 이 파일을 다시 눌러 깔아도 돼요.
  1. 안 깔아요 (그냥 Enter 를 눌러도 돼요)
  2. AI 열쇠로 받아쓰기 (약 2MB)
  3. PC 안에서 받아쓰기까지 (약 300MB · 모델 490MB는 앱에서 따로 받아요)
번호를 적고 Enter 를 눌러 주세요: """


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


def ask_optional() -> int:
    """골라서 까는 부품을 물어보고 깝니다. pip 의 끝 번호를 돌려줘요."""
    try:
        parts = OPTIONAL.get(input(_ASK).strip())
    except EOFError:
        parts = None
    return subprocess.call([sys.executable, "-B", "-m", "pip", "install", *parts]) if parts else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--ask"]:
        sys.exit(ask_optional())
    found = problems()
    for text in found:
        print(f" - {text}")
    sys.exit(1 if found else 0)
