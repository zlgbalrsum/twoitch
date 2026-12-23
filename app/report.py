"""문제 기록: 무슨 일이 있었는지 다른 사람이나 AI 에게 보여 줄 글 파일 하나를 만듭니다. 키 · 대사 · 화면은 넣지 않아요."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import platform
import re
from typing import Any
import urllib.request

from . import __version__, deps, speed
from .config import DEFAULT_CONFIG
from .llm_client import redact
from .storage import atomic_write_text

OUT_DIR = Path(__file__).resolve().parent.parent
_FILE_NAME = "문제-기록.txt"
_NOTICE_LINES = 100
_TIME_LINES = 60
# 글로 된 설정은 여기 적은 것만 실어요. 나머지는 이름 · 주소 · 직접 쓴 글일 수 있어요.
_TEXT_SETTINGS = (
    "provider", "openai_model", "gemini_model", "vertex_model", "reasoning_effort", "prompt_mode", "output_lang",
    "watch_mode", "layout_mode", "pilot_reasoning_effort", "pilot_read_mode", "tts_provider", "tts_lang",
    "elevenlabs_model", "openai_tts_model", "speed_chat", "speed_memory",
)  # fmt: skip
_USER_PATH_RE = re.compile(r"[A-Z]:[\\/]+Users[\\/]+[^\\/\s\"']+", re.IGNORECASE)
_SAID_RE = re.compile(r"(답하지 않겠다고 했어요):.*", re.DOTALL)  # 거절하는 말에는 화면이나 대사 이야기가 섞여요.


def scrub(text: str) -> str:
    """기록에 남길 글에서 키 모양 · 사용자 폴더 이름 · AI 가 한 말을 뺍니다."""
    out = _SAID_RE.sub(r"\1", redact(text))
    home = str(Path.home())
    for form in (home.replace("\\", "\\\\"), home, home.replace("\\", "/")):
        out = out.replace(form, "(내 폴더)")
    return _USER_PATH_RE.sub("(내 폴더)", out)


def _tail(path: Path, count: int, kind: str = "") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for part in (path.with_name(f"{path.name}.1"), path):
        try:
            lines = part.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and (not kind or row.get("kind") == kind):
                rows.append(row)
    return rows[-count:]


def _settings(data_dir: Path) -> list[str]:
    try:
        cfg = json.loads((data_dir / "config.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return ["저장한 설정이 없어요."]
    except (OSError, ValueError) as exc:
        return [f"설정 파일을 읽지 못했어요: {type(exc).__name__}"]
    if not isinstance(cfg, dict):
        return ["설정 파일 모양이 이상해요."]
    lines = [f"AI 연결: {speed.connection(cfg) or '중계 · 내 서버'}"]
    for key, base in DEFAULT_CONFIG.items():
        val = cfg.get(key, base)
        if isinstance(val, (bool, int, float)) or (key in _TEXT_SETTINGS and isinstance(val, str)):
            lines.append(f"{key}: {val}" + ("" if val == base else " (바꿈)"))
    return lines


def _parts() -> list[str]:
    try:
        return [f"{name} {ver or '없음'}" for name, ver in deps.installed().items()]
    except OSError:
        return ["부품 목록(requirements.txt)이 없어요."]


def _diagnostics(port: int) -> list[str]:
    if not port:
        return ["투위치가 꺼져 있어요. 문제가 있을 때 켜 둔 채로 만들면 점검 결과도 실려요."]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/diagnostics", timeout=10) as resp:
            checks = json.loads(resp.read())["checks"]
        return [f"[{c['level']}] {c['title']}: {c['detail']} {c.get('hint') or ''}".rstrip() for c in checks]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"점검 결과를 받지 못했어요: {type(exc).__name__}"]


def _times(data_dir: Path) -> list[str]:
    names = (("wait_sec", "기다림"), ("ai_sec", "AI"), ("first_line_sec", "첫 줄까지"), ("voice_sec", "목소리"))
    lines = []
    for row in _tail(data_dir / "logs" / "usage.jsonl", _TIME_LINES, "timing"):
        parts = [f"{label} {row[key]}초" for key, label in names if key in row]
        extra = " · 실패" if row.get("failed") else " · 받아 둔 것" if row.get("cached") else ""
        lines.append(f"{row.get('ts')} #{row.get('turn')} {row.get('trigger')}: {' · '.join(parts)}{extra}")
    return lines or ["아직 없어요."]


def build(data_dir: Path, port: int) -> str:
    parts = {
        "판 번호": [
            f"투위치 {__version__}",
            f"파이썬 {platform.python_version()} · {platform.platform()}",
            *_parts(),
        ],
        "지금 점검": _diagnostics(port),
        "최근 안내": [f"{r.get('ts')} [{r.get('level')}] {r.get('text')}" for r in _tail(data_dir / "logs" / "notices.jsonl", _NOTICE_LINES)]
        or ["아직 없어요."],
        "반응마다 걸린 시간": _times(data_dir),
        "설정": _settings(data_dir),
    }
    head = f"투위치 문제 기록 · {datetime.now().isoformat(sep=' ', timespec='seconds')}\n키 · 대사 · 화면은 들어 있지 않아요."
    text = "\n\n".join([head, *(f"== {name} ==\n" + "\n".join(lines) for name, lines in parts.items())]) + "\n"
    return "\n".join(scrub(line) for line in text.split("\n"))


def write(data_dir: Path, port: int) -> Path:
    """앱 폴더에 문제-기록.txt 를 만듭니다. 거기에 못 쓰면 자료 폴더에 둬요."""
    text = "\ufeff" + build(data_dir, port)
    try:
        if OUT_DIR.is_dir():
            atomic_write_text(OUT_DIR / _FILE_NAME, text)
            return OUT_DIR / _FILE_NAME
    except OSError:
        pass
    data_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(data_dir / _FILE_NAME, text)
    return data_dir / _FILE_NAME
