"""단축키 바꾸기. 고리 이름은 features/__init__.py 에 있어요. 키를 잡고 놓는 일은 engine 과 app/hotkeys.py 가 해요."""

from __future__ import annotations

from typing import Any

from ..hotkeys import DEFAULT_NAMES, is_free, normalize

DEFAULTS: dict[str, Any] = {f"hotkey_{action}": name for action, name in DEFAULT_NAMES.items()}  # 빈 글자는 끔이에요.


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    for field in DEFAULTS:
        try:
            if isinstance(raw.get(field), str):
                cfg[field] = normalize(raw[field], saved=True)
        except ValueError:
            pass  # 못 쓰는 키면 기본값을 그대로 둬요.
    if cfg["hotkey_capture"] == cfg["hotkey_pause"]:
        cfg["hotkey_capture"] = ""  # 한 키를 둘이 못 써요. 멈추는 쪽을 남겨요.


def _check(handler: Any) -> None:
    """화면에서 누른 키를 쓸 수 있는지. 못 쓰는 키면 까닭을 오류로 돌려줘요."""
    name = normalize(str(handler._read_json().get("key") or ""))
    if not name:
        raise ValueError("키를 눌러 주세요.")
    handler._send_json({"ok": True, "key": name, "free": is_free(name)})


POST_ROUTES = {"/api/hotkeys/check": _check}
