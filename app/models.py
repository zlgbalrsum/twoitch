"""모델 이름을 쓰는 곳은 모두 여기를 봅니다. 이름 · 종료일 · 기본값의 원본은 생성 파일 shared_info.py 예요."""

from __future__ import annotations

from datetime import date, timedelta
import re
from typing import Any
import urllib.parse

from .shared_info import SHARED, is_ended, model_info

_CHAT = SHARED["defaults"]["chat"]
OPENAI_CHAT = str(_CHAT["openai"]["standard"])
GEMINI_CHAT = str(_CHAT["gemini"]["standard"])
ELEVENLABS_TTS = str(SHARED["defaults"]["voice"]["elevenlabs"])
_VOICE_ROWS = [r for r in SHARED["voices"] if not r.get("use")]
ELEVENLABS_TTS_ORDER = tuple(str(r["id"]) for r in _VOICE_ROWS if r["provider"] == "elevenlabs")
OPENAI_TTS = next((str(r["id"]) for r in _VOICE_ROWS if r["provider"] == "openai"), "")
_GEMINI_GEN_RE = re.compile(r"gemini-(\d+)")


def gemini_suggestions() -> list[dict[str, Any]]:
    return [{"id": m, "label": m, "vision": True} for m in _CHAT["gemini"]["suggest"] if not is_ended(m)]


def openai_tts_models(day: str | None = None) -> list[dict[str, str]]:
    """OpenAI 읽어 주기 모델. 종료일이 되면 저절로 목록에서 빠집니다."""
    return [
        {"id": str(r["id"]), "name": str(r["id"])}
        for r in _VOICE_ROWS
        if r["provider"] == "openai" and not re.search(r"\d{4}-\d{2}-\d{2}$", r["id"]) and not is_ended(r["id"], day)
    ]


def is_official_openai(base_url: Any) -> bool:
    return urllib.parse.urlsplit(str(base_url or "https://api.openai.com")).hostname == "api.openai.com"


VOICE_INSTEAD = "ElevenLabs · VOICEVOX · 브라우저 목소리"
_VOICE_NOTICE_DAYS = 30


def voice_ending(cfg: dict[str, Any], day: str | None = None) -> str:
    """쓰고 있는 OpenAI 목소리가 끝났거나 곧 끝나면 알릴 말을 돌려줍니다. 아니면 빈 글."""
    if not cfg.get("tts_enabled") or cfg.get("tts_provider") != "openai_tts" or not is_official_openai(cfg.get("openai_tts_base_url")):
        return ""
    name = str(cfg.get("openai_tts_model") or OPENAI_TTS)
    row = next((r for r in _VOICE_ROWS if r["id"] == name), None)
    if row is None or not row.get("ends"):
        return ""
    ends = str(row["ends"])
    today = date.fromisoformat(day) if day else date.today()
    if today >= date.fromisoformat(ends):
        return f"음성 모델 「{name}」은 {ends} 에 끝났어요. {VOICE_INSTEAD}로 바꿔 주세요."
    if today + timedelta(days=_VOICE_NOTICE_DAYS) >= date.fromisoformat(ends):
        return f"음성 모델 「{name}」이 {ends} 에 끝나요. 그 전에 {VOICE_INSTEAD}로 바꿔 주세요."
    return ""


def _is_official_chat(provider: str, cfg: dict[str, Any]) -> bool:
    """공식 주소인지. 중계 · 사설 서버는 같은 이름으로 다른 모델을 줄 수 있어 종료일을 견주지 않아요."""
    if provider == "openai_compat":
        return is_official_openai(cfg.get("openai_base_url"))
    base = str(cfg.get("gemini_base_url" if provider == "gemini_native" else "vertex_base_url") or "").strip()
    host = urllib.parse.urlsplit(base).hostname or ""
    return not base or host == "googleapis.com" or host.endswith(".googleapis.com")


def openai_effort(model: str, effort: str) -> str:
    """그 모델이 받는 생각 단계로 맞춥니다. 못 받는 단계를 고르면 생각을 켠 채 가장 낮은 단계로 보내요(최소를 끄기로 내리지는 않아요)."""
    levels = ((model_info(model) or {}).get("think") or {}).get("levels")
    if not levels or effort in levels:
        return effort
    return next((lv for lv in levels if lv != "none"), effort)


def gemini_thinking_config(model: str, effort: str, budgets: dict[str, int]) -> dict[str, Any]:
    """3세대부터는 생각 단계(thinkingLevel), 그 전은 토큰 수(thinkingBudget)로 보냅니다."""
    levels = ((model_info(model) or {}).get("think") or {}).get("levels")
    if not levels:
        gen = _GEMINI_GEN_RE.search(str(model or "").lower())
        if not gen or int(gen.group(1)) < 3:
            return {"thinkingBudget": budgets[effort]}
        levels = ["low", "medium", "high"]
    return {"thinkingLevel": effort if effort in levels else levels[0]}


def ended_choices(cfg: dict[str, Any], day: str | None = None) -> list[dict[str, str]]:
    """지금 고른 모델 가운데 끝난 것. 요금이 달라질 수 있어 말없이 바꾸지 않고 알리기만 합니다."""
    provider = str(cfg.get("provider") or "")
    fields = {"openai_compat": "openai_model", "gemini_native": "gemini_model", "vertex_sa": "vertex_model"}
    picked = [fields[provider]] if provider in fields and _is_official_chat(provider, cfg) else []
    if cfg.get("tts_provider") == "openai_tts" and is_official_openai(cfg.get("openai_tts_base_url")):
        picked.append("openai_tts_model")
    out: list[dict[str, str]] = []
    for field in picked:
        name = str(cfg.get(field) or "")
        if is_ended(name, day):
            default = {"openai_model": OPENAI_CHAT, "openai_tts_model": ""}.get(field, GEMINI_CHAT)
            out.append({"field": field, "model": name, "suggest": default})
    return out
