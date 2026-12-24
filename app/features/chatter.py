"""수다 정도 3단계. 고리 이름은 features/__init__.py 에 있어요.

단계는 따로 저장하지 않아요. 쿨다운 · 민감도 · 안정화 시간이 표의 한 줄과 같으면 그 단계, 아니면 「직접 맞춤」이에요.
"""

from __future__ import annotations

from typing import Any

# 세 값의 원본이에요. 값은 화면 슬라이더의 범위와 눈금(web/index.html)에 맞아야 해요. 「보통」은 설정 기본값과 같아요.
LEVELS: tuple[dict[str, Any], ...] = (
    {"id": "quiet", "label": "조용히", "cooldown_sec": 45, "threshold": 7.0, "stability_sec": 2.0},
    {"id": "normal", "label": "보통", "cooldown_sec": 20, "threshold": 4.5, "stability_sec": 1.2},
    {"id": "chatty", "label": "수다쟁이", "cooldown_sec": 10, "threshold": 3.0, "stability_sec": 0.8},
)


def _levels(handler: Any, _query: str) -> None:
    handler._send_json({"ok": True, "levels": LEVELS})


GET_ROUTES = {"/api/chatter/levels": _levels}
