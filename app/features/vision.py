"""그림 값 줄이기. "same" 은 원래 요청 그대로, "saver" 는 아껴 보내요(보내는 일은 llm_client.py). 고리 이름은 features/__init__.py 에 있어요.

"saver" 가 하는 일: 제미나이 · 버텍스는 화면 반응의 그림을 중간 크기로, 공식 OpenAI 새 모델은 지시문을 둘로 나눠 보내요.
대리 플레이(화면 글 낭독 포함)는 작은 글자가 보여야 해서 늘 원래 크기예요.

처음 값이 "same" 인 까닭(2026-12-24, gemini-3.8-flash, 화면 4장을 한 번씩): 그림 토큰은 장마다 1,100 → 527 로 줄고 글자도 똑같이 읽었지만,
생각 토큰이 모두 1,668 → 3,452 로 늘어 값은 0.0135 → 0.0184달러로 올랐어요. 다시 재기: tools/measure_vision.py
"""

from __future__ import annotations

from typing import Any

DEFAULTS: dict[str, Any] = {"vision_cost": "same"}


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    cfg["vision_cost"] = "saver" if raw.get("vision_cost") == "saver" else "same"
