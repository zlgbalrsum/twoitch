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


def _numbers(ver: str) -> tuple[tuple[int, ...], int, int]:
    """정식판의 숫자와 미리 보기 판의 번호를 따로 비교해요."""
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)(?:[-_.]?(dev|alpha|beta|a|b|rc|post)[-_.]?(\d*))?", ver, re.I)
    if not match:
        return (), -1, 0
    nums = [int(n) for n in match[1].split(".")]
    while len(nums) > 1 and not nums[-1]:
        nums.pop()
    kind = {"dev":-4,"a":-3,"alpha":-3,"b":-2,"beta":-2,"rc":-1,"post":1}
    return tuple(nums), kind.get((match[2] or "").lower(),0), int(match[3] or 0)


def required(*, with_audio: bool = False) -> list[tuple[str, list[tuple[str, str]]]]:
    out = []
    entries = _REQUIREMENTS.read_text(encoding="utf-8-sig").splitlines()
    if with_audio:
        entries.extend(OPTIONAL["2"])
    for line in entries:
        line = line.partition("#")[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:\[[A-Za-z0-9_,.-]+\])?\s*(.*)", line)
        if not m:
            raise ValueError("설치할 부품 이름을 읽지 못했어요.")
        limits = []
        for rule in m[2].split(",") if m[2] else ():
            parsed = re.fullmatch(r"\s*([<>]=?|==|!=|~=)\s*(\d+(?:\.\d+)*)\s*", rule)
            if not parsed:
                raise ValueError(f"{m[1]}의 설치 조건을 확인해 주세요.")
            op,bound = parsed.groups()
            if op == "~=":
                nums = bound.split(".")
                if len(nums) < 2:
                    raise ValueError(f"{m[1]}의 버전 범위를 확인해 주세요.")
                top = ".".join([*nums[:-2], str(int(nums[-2])+1)])
                limits.extend([(">=",bound),("<",top)])
            else:
                limits.append((op,bound))
        out.append((m[1], limits))
    return out


def installed(*, with_audio: bool = False) -> dict[str, str]:
    out = {}
    for name, _limits in required(with_audio=with_audio):
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = ""
    return out


def problems(*, with_audio: bool = False) -> list[str]:
    """없거나 판이 안 맞는 부품을 사람이 읽을 글로 돌려줍니다. 다 괜찮으면 빈 목록."""
    have = installed(with_audio=True) if with_audio else installed()
    out = []
    for name, limits in required(with_audio=with_audio):
        if not have[name]:
            out.append(f"{name}: 없어요")
            continue
        now = _numbers(have[name])
        fits = {">=": lambda b: now >= b, ">": lambda b: now > b, "<": lambda b: now < b, "<=": lambda b: now <= b}
        fits.update({"==": lambda b: now == b, "!=": lambda b: now != b})
        if not all(fits[op](_numbers(bound)) for op, bound in limits):
            out.append(f"{name}: 지금 {have[name]} · 필요한 판 {','.join(op + bound for op, bound in limits)}")
    return out


def ask_optional() -> int:
    """골라서 까는 부품을 물어보고 깝니다. pip 의 끝 번호를 돌려줘요."""
    try:
        choice = input(_ASK).strip().removesuffix(".")
        if choice and choice != "1" and choice not in OPTIONAL:
            print("선택한 번호를 확인해 주세요. 음성 부품을 설치하지 않았어요.")
            return 1
        parts = OPTIONAL.get(choice)
    except (EOFError, KeyboardInterrupt):
        return 0
    return subprocess.call([sys.executable, "-B", "-m", "pip", "install", *parts]) if parts else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--ask"]:
        sys.exit(ask_optional())
    try:
        found = problems(with_audio="--with-audio" in sys.argv[1:])
    except (OSError, ValueError):
        found = ["필요한 부품 목록을 확인할 수 없어요. 설치 파일을 다시 확인해 주세요."]
    for text in found:
        print(f" - {text}")
    sys.exit(1 if found else 0)
