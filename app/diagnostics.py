"""준비 상태 점검: 왜 반응이 없는지 스스로 찾을 수 있게 막힌 곳을 짚어 줍니다 (외부 호출·비용 없음)."""

from __future__ import annotations

import shutil
from typing import Any
import uuid

from . import vault_text
from .capture import FLAT_STD_LIMIT, blank_tip, is_dark, window_failed_text
from .config import is_local_url

_PROVIDER_LABELS = {
    "openai_compat": "OpenAI 호환",
    "gemini_native": "Gemini",
    "vertex_sa": "Vertex AI",
}
_MODEL_FIELDS = {
    "openai_compat": "openai_model",
    "gemini_native": "gemini_model",
    "vertex_sa": "vertex_model",
}
_MIN_FREE_BYTES = 200 * 1024 * 1024


def _check(cid: str, title: str, level: str, detail: str, hint: str = "") -> dict[str, str]:
    return {"id": cid, "title": title, "level": level, "detail": detail, "hint": hint}


def _check_llm(store: Any, cfg: dict[str, Any]) -> dict[str, str]:
    prov = str(cfg.get("provider") or "")
    label = _PROVIDER_LABELS.get(prov, prov)
    model = str(cfg.get(_MODEL_FIELDS.get(prov, "")) or "").strip()
    stop = store.key_stop(prov)
    if stop:
        return _check("llm", "AI 연결", "error", stop["text"], vault_text.WHERE_CHAT)
    if not store.has_credentials(prov):
        slot = {"openai_compat": "openai", "gemini_native": "gemini", "vertex_sa": "vertex_sa"}.get(prov, "")
        if slot in store.to_public_dict()["held_keys"]:
            return _check("llm", "AI 연결", "error", f"{label} 주소가 다른 서버로 바뀌어 저장된 키를 쓰지 않아요.", "새 주소의 키를 넣거나 원래 주소로 되돌려 주세요.")
        if prov == "vertex_sa":
            return _check("llm", "AI 연결", "error", f"{label} 서비스 계정 JSON이 저장돼 있지 않아요.", "설정에서 서비스 계정 JSON을 저장해 주세요.")
        return _check("llm", "AI 연결", "error", f"{label} API 키가 저장돼 있지 않아요.", "설정에서 API 키를 저장해 주세요.")
    if not model:
        return _check("llm", "AI 연결", "error", f"{label} 모델이 비어 있어요.", "설정에서 모델을 골라 주세요.")
    local = prov == "openai_compat" and is_local_url(cfg.get("openai_base_url"))
    extra = " (내 서버)" if local else ""
    return _check("llm", "AI 연결", "ok", f"{label}{extra} · {model} 준비됨", "실제 응답은 연결 시험 버튼으로 확인해 주세요.")


def _check_window(state: dict[str, Any], capture_mod: Any, selected_frame: Any) -> dict[str, str]:
    title = "화면 보기"
    if getattr(capture_mod, "mss", None) is None:
        return _check("window", title, "error", "화면 캡처 부품이 설치돼 있지 않아요.", "실행 파일을 다시 켜서 설치를 마쳐 주세요.")
    hwnd = int(state.get("target_hwnd") or 0)
    if not hwnd:
        return _check("window", title, "warn", "볼 창을 아직 고르지 않았어요.", "창 목록에서 게임이나 영상 창을 골라 주세요.")
    if not capture_mod.is_window_valid(hwnd):
        return _check("window", title, "error", "골라 둔 창이 닫혔어요.", "창 목록을 새로고침해 다시 골라 주세요.")
    if capture_mod.is_window_minimized(hwnd):
        return _check("window", title, "warn", "골라 둔 창이 최소화돼 있어 볼 수 없어요.", "창을 다시 띄워 주세요.")
    if not state.get("running"):
        return _check("window", title, "warn", "창은 골랐지만 보기가 꺼져 있어요.", "시작 버튼을 눌러 주세요.")
    img = selected_frame(hwnd, 320)
    failed = window_failed_text() if img is None else ""
    if failed:
        return _check("window", title, "error", f"{failed}.", "게임 창을 다시 띄워 보세요. 겹친 창까지 찍혀도 괜찮을 때만 「찍는 방식」을 「화면 자리」로 바꿔 주세요.")
    if img is None:
        return _check("window", title, "error", "창 화면을 읽지 못했어요.", "다른 창에 완전히 가려졌는지 보고, 전체 화면 게임이면 테두리 없는 창 모드로 바꿔 주세요.")
    sig = capture_mod.frame_signature(img)
    if capture_mod.frame_std(sig) < FLAT_STD_LIMIT:
        look = "검게만" if is_dark(sig) else "한 가지 색으로만"
        return _check("window", title, "error", f"창 화면이 {look} 보여요.", "로딩 중이 아니라면 게임 설정에서 테두리 없는 창 모드로 바꿔 주세요." + blank_tip())
    return _check("window", title, "ok", "창 화면을 잘 읽고 있어요.")


def _check_calls(state: dict[str, Any], cfg: dict[str, Any]) -> dict[str, str]:
    sent = int(state.get("sent_count") or 0)
    limit = int(cfg.get("max_calls") or 0)
    text = f"이번에 {sent}번 / 최대 {limit}번 불렀어요."
    if sent >= limit:
        return _check("calls", "호출 한도", "error", text, "호출 횟수를 초기화하거나 한도를 늘려 주세요.")
    if state.get("paused"):
        key = (state.get("hotkey_names") or {}).get("pause")
        return _check("calls", "호출 한도", "warn", text + " 지금은 일시정지 상태예요.", f"{f'{key} 키나 ' if key else ''}일시정지 버튼으로 다시 시작해 주세요.")
    return _check("calls", "호출 한도", "ok", text)


def _check_storage(store: Any) -> dict[str, str]:
    title = "저장 공간"
    warning = str(getattr(store, "startup_warning", "") or "")
    folder = store.path.parent
    probe = folder / f".diag-{uuid.uuid4().hex}.tmp"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"ok")
    except OSError as exc:
        why = exc.strerror or type(exc).__name__
        return _check("storage", title, "error", f"설정 폴더에 쓸 수 없어요 ({why}).", "백신이나 폴더 접근 제한을 확인해 주세요.")
    finally:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        free = shutil.disk_usage(folder).free
    except OSError:
        free = _MIN_FREE_BYTES
    if free < _MIN_FREE_BYTES:
        return _check("storage", title, "warn", f"디스크 여유가 {free // (1024 * 1024)}MB뿐이에요.", "대화가 저장되지 않을 수 있으니 공간을 비워 주세요.")
    if warning:
        return _check("storage", title, "warn", warning)
    return _check("storage", title, "ok", "설정과 대화를 저장할 수 있어요.")


def _check_tts(store: Any, cfg: dict[str, Any]) -> dict[str, str]:
    title = "음성 읽기"
    if not cfg.get("tts_enabled"):
        return _check("tts", title, "ok", "꺼져 있어요.")
    prov = str(cfg.get("tts_provider") or "browser")
    if prov == "browser":
        return _check("tts", title, "ok", "브라우저 내장 음성을 써요.")
    needs_key = prov == "elevenlabs" or (prov == "openai_tts" and not is_local_url(cfg.get("openai_tts_base_url")))
    stop = store.tts_key_stop(prov)
    if stop:
        return _check("tts", title, "error", stop["text"], vault_text.WHERE_VOICE)
    if needs_key and not store.get_tts_api_key(prov):
        return _check("tts", title, "error", "음성 서비스 API 키가 없어요.", "음성 (TTS) 설정에서 키를 저장해 주세요.")
    if prov == "elevenlabs" and not (cfg.get("tts_default_voice") or cfg.get("tts_voice_map")):
        return _check("tts", title, "warn", "기본 목소리를 고르지 않았어요.", "음성 (TTS) 설정에서 목소리를 골라 주세요.")
    return _check("tts", title, "ok", "음성 서비스가 준비됐어요.")


def _check_hotkeys(state: dict[str, Any]) -> dict[str, str]:
    names = {action: name for action, name in (state.get("hotkey_names") or {}).items() if name}
    if not names:
        return _check("hotkeys", "단축키", "ok", "단축키를 모두 꺼 뒀어요.")
    if not state.get("hotkeys_wanted"):
        return _check("hotkeys", "단축키", "ok", f"보기나 대리 플레이를 시작하면 {' · '.join(names.values())} 키를 잡아요.")
    dead = [name for action, name in names.items() if not (state.get("hotkeys") or {}).get(action)]
    if dead:
        return _check("hotkeys", "단축키", "warn", f"{', '.join(dead)} 단축키를 쓸 수 없어요.", "다른 프로그램이 같은 키를 쓰고 있을 수 있어요. 설정의 「단축키」에서 다른 키를 골라 주세요.")
    return _check("hotkeys", "단축키", "ok", "단축키를 쓸 수 있어요.")


def run_diagnostics(store: Any, engine: Any, capture_mod: Any) -> dict[str, Any]:
    """항목별 {id, title, level(ok|warn|error), detail, hint}와 전체 수준을 돌려줍니다."""
    cfg = store.get_config()
    state = engine.get_state()
    steps = (
        ("llm", "AI 연결", lambda: _check_llm(store, cfg)),
        ("window", "화면 보기", lambda: _check_window(state, capture_mod, engine._selected_frame)),
        ("calls", "호출 한도", lambda: _check_calls(state, cfg)),
        ("storage", "저장 공간", lambda: _check_storage(store)),
        ("tts", "음성 읽기", lambda: _check_tts(store, cfg)),
        ("hotkeys", "단축키", lambda: _check_hotkeys(state)),
    )
    checks: list[dict[str, str]] = []
    for cid, title, run in steps:
        try:
            checks.append(run())
        except Exception as exc:  # 점검 하나가 실패해도 나머지는 보여 줍니다.
            checks.append(_check(cid, title, "warn", f"점검하지 못했어요 ({type(exc).__name__})."))
    levels = {c["level"] for c in checks}
    overall = "error" if "error" in levels else ("warn" if "warn" in levels else "ok")
    return {"ok": True, "level": overall, "checks": checks}
