"""기능 틀. 새 기능은 이 폴더의 자기 파일에만 쓰고, 다른 곳은 아래 일곱 고리로만 만나요.

기능 파일(app/features/<이름>.py)이 가질 수 있는 것(없으면 그 고리는 건너뛰어요):
- DEFAULTS: 설정 기본값. 새 동작은 꺼진 값으로 둬요. 이름이 다른 기능과 겹치면 켜지지 않아요.
- sanitize(raw, cfg): raw 의 자기 값을 다듬어 cfg 에 바로 적어요(cfg 에는 기본값이 들어 있어요).
- GET_ROUTES {주소: 함수(handler, query)} · POST_ROUTES {주소: 함수(handler)}: 주소는 글자 그대로 맞아야 해요.
  POST 는 같은 화면에서 온 요청인지 이미 확인했어요. GET 은 그 확인이 없으니 무엇을 바꾸는 일은 POST 로 해요.
  handler 로 답을 흘려 보낼 수 있어요. 머리글을 보낸 뒤의 오류는 기능이 스스로 받아 연결을 닫아요.
- bind(engine, store, hotkeys): 켤 때 한 번. 시험이나 다른 도구에서는 안 불릴 수 있어요.
- on_config(cfg): 설정이 바뀐 뒤.
- active_stickers(cfg, stickers): AI 에게 알려 줄 스티커 목록을 돌려줘요. 앞 기능이 고른 목록이 stickers 로 와요.
  고정 지시문에 들어가니 요청마다 바뀌는 값을 주지 않아요(캐시가 깨져요). 엔진 잠금 안에서도 불려요.
- prompt_notes(cfg, purpose): 이번 요청에 붙일 글(없으면 빈 글자). purpose 는 "watch"(화면 반응) · "chat"(말 걸기).
  매번 새로 값을 치르는 자리라 짧게 써요. 대리 플레이에는 붙지 않아요.
- OUTSIDE = True: prompt_notes 가 모르는 사람의 글(방송 채팅)을 실어요. 그 글을 읽고 한 답은 대리 플레이와 장기 기억에 안 넘겨요.
- state_extra(): 화면으로 보낼 상태. state.features.<이름> 에 들어가요. 자주 불리니 가볍게, 그대로면 같은 값을 줘요.

기능이 자기 잠금을 두면, 그 잠금을 쥔 채 엔진이나 설정을 부르지 않아요. 엔진도 이 고리로 기능을 불러 서로 기다리다 멈춰요.
config.py 가 이 폴더를 먼저 읽어요. 기능 파일 맨 위에서 `from ..config import …` 를 쓰면 서로 물리니 함수 안에서 가져와요.
"""

from __future__ import annotations

from collections.abc import Callable
import sys
import threading
import traceback
from types import ModuleType
from typing import Any

from . import capture, chatter, hotkeys, keyvault, livechat, overlay, ptt, roi, stickerpacks, vision, voicefast

MODULES: tuple[ModuleType, ...] = (capture, voicefast, stickerpacks, chatter, hotkeys, vision, ptt, overlay, livechat, roi, keyvault)


def _name(mod: ModuleType) -> str:
    return mod.__name__.rpartition(".")[2]


def _gather(field: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for mod in MODULES:
        for key, val in getattr(mod, field, {}).items():
            if key in out:
                raise RuntimeError(f"기능 두 개가 같은 이름을 써요: {key} ({field} · {_name(mod)})")
            out[key] = val
    return out


DEFAULTS: dict[str, Any] = _gather("DEFAULTS")
GET_ROUTES: dict[str, Callable[[Any, str], None]] = _gather("GET_ROUTES")
POST_ROUTES: dict[str, Callable[[Any], None]] = _gather("POST_ROUTES")

_told: set[tuple[str, str]] = set()
_told_lock = threading.Lock()


def _call(mod: ModuleType, hook: str, *args: Any, default: Any = None) -> Any:
    """기능 하나가 틀려도 나머지는 그대로 돌게 해요. 같은 자리의 오류는 콘솔에 한 번만 적어요."""
    fn = getattr(mod, hook, None)
    if fn is None:
        return default
    try:
        return fn(*args)
    except Exception:
        spot = (_name(mod), hook)
        with _told_lock:
            first = spot not in _told
            _told.add(spot)
        if first:
            print(f"[기능 오류] {spot[0]}.{hook}\n{traceback.format_exc()}", file=sys.stderr)
        return default


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    for mod in MODULES:
        _call(mod, "sanitize", raw, cfg)


def bind(engine: Any, config_store: Any, hotkeys_manager: Any) -> None:
    for mod in MODULES:
        _call(mod, "bind", engine, config_store, hotkeys_manager)


def on_config(cfg: dict[str, Any]) -> None:
    for mod in MODULES:
        _call(mod, "on_config", cfg)


def active_stickers(cfg: dict[str, Any]) -> Any:
    stickers = cfg.get("stickers")
    for mod in MODULES:
        stickers = _call(mod, "active_stickers", cfg, stickers, default=stickers)
    return stickers


def prompt_notes_from(cfg: dict[str, Any], purpose: str) -> tuple[str, bool]:
    """(붙일 글, 모르는 사람의 글이 섞였는지)"""
    if purpose not in ("watch", "chat"):
        return "", False
    found = [(mod, str(_call(mod, "prompt_notes", cfg, purpose) or "").strip()) for mod in MODULES]
    found = [(mod, note) for mod, note in found if note]
    return "\n\n".join(note for _mod, note in found), any(getattr(mod, "OUTSIDE", False) for mod, _note in found)


def prompt_notes(cfg: dict[str, Any], purpose: str) -> str:
    return prompt_notes_from(cfg, purpose)[0]


def state_extra() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for mod in MODULES:
        extra = _call(mod, "state_extra")
        if extra is not None:
            out[_name(mod)] = extra
    return out
