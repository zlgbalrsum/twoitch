"""찍는 방식 고르기. "screen" 은 창이 있는 화면 자리를, "window" 는 그 창만 찍어요. 고리 이름은 features/__init__.py 에 있어요."""

from __future__ import annotations

from typing import Any

from .. import capture

DEFAULTS: dict[str, Any] = {"capture_method": "screen"}

_engine: Any = None


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    method = raw.get("capture_method")
    cfg["capture_method"] = method if method in capture.METHODS else "screen"


def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    global _engine
    _engine = engine
    capture.on_window_failed = _tell_window_failed
    capture.keep_open = lambda: _watching(engine)
    on_config(store.get_config())


def on_config(cfg: dict[str, Any]) -> None:
    before = capture.get_method()
    capture.set_method(str(cfg.get("capture_method") or "screen"))
    if _engine is not None and before != "window" and capture.get_method() == "window":
        # 「화면 자리」로 찍은 그림에는 겹친 다른 창이 들어 있을 수 있어요. 방식부터 바꾸고 버려야 그 틈에 찍힌 것도 걸러져요.
        _engine.forget_screens()


def _tell_window_failed() -> None:
    if _engine is not None:
        _engine.emit_notice(
            "창만 찍지 못해서 AI에게 화면을 보내지 않고 있어요. 계속 이러면 게임 창을 다시 띄우거나, "
            "겹친 창까지 찍혀도 괜찮을 때만 「찍는 방식」을 「화면 자리」로 바꿔 주세요.",
            "warn",
        )


def _watching(engine: Any) -> bool:
    # 값만 잠깐 봐요. 엔진 잠금을 잡으면 서로 기다리다 멈출 수 있어요.
    return bool((engine._running and not engine._paused) or engine._pilot_active_locked())


_was_watching = False


def state_extra() -> dict[str, Any] | None:
    """「창만」일 때만 상태를 줘요. 멈추면 엔진이 상태를 꼭 다시 보내니, 그때 찍기 세션도 닫아요."""
    global _was_watching
    active = _engine is not None and _watching(_engine)
    ended = _was_watching and not active
    _was_watching = active
    if _engine is not None and ended:
        capture.close_window_shots()
    if capture.get_method() != "window":
        return None
    info = capture.window_info()
    return {"failed": info["failed"], "border": info["border"], "hdr": info["hdr"]}


def _get_support(handler: Any, query: str) -> None:
    handler._send_json(capture.window_support())


GET_ROUTES = {"/api/capture/support": _get_support}
