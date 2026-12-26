"""키 보관함 글의 원본. 멈춘 까닭과 단추의 말만 이음 부품(key_vault.SAY)이 원본이고, 나머지는 여기예요. 화면 몫(SCREEN)은 features/keyvault.py 가 보내 줘요."""

from __future__ import annotations

from . import key_vault

STOP_CODE = "key_stop"  # 고른 키가 없어 보내지 않은 오류의 이름
NO_NAME = "이름 없는 키"
WHERE_CHAT = "「연결」 탭의 키 칸에서 다시 골라 주세요."
WHERE_VOICE = "「음성」 탭의 키 칸에서 다시 골라 주세요."
STATUS = "키를 못 써서 쉬는 중"

REFUSED_NEXT = "키 보관함의 「{label}」 키가 거절됐어요. 다음부터 「{other}」 키로 보내요."

SCREEN: dict[str, str] = {
    "toggle": "키 보관함에서 받기",
    "toggled_on": "이제 보관함에서 키를 받아요",
    "toggled_off": "이제 이 PC 에서는 보관함 키를 받지 않아요",
    "about_closed": "이 PC 에서만 보관함 키를 받지 않아요. 보관함 키로 쓰던 칸은 멈추고, 나머지는 이 앱에 넣은 키를 써요.",
    "about_on": "보관함에 등록한 키를 알아서 받아 써요. 이 앱에 넣은 키는 지우지 않아요.",
    "about_locked": "보관함이 잠겨 있어요. 이미 받은 키가 있으면 이 앱을 끌 때까지 사용해요.",
    "about_starting": "보관함에 연결하고 있어요.",
    "about_off_held": "보관함이 꺼져 있어서, 받아 둔 키를 이 앱을 끌 때까지 써요.",
    "about_off": "보관함이 꺼져 있어요. 보관함 키로 쓰던 칸은 멈추고, 나머지는 이 앱에 넣은 키를 써요. 보관함을 켜면 알아서 이어져요.",
    "used": "보관함에서 가져옴 · {label}",
    "used_pinned": "보관함에서 가져옴 · {label} · 이 키만 써요",
    "used_refused": "보관함의 「{label}」 키가 거절됐어요",
    "own": "직접 넣은 키를 써요",
    "own_pinned": "직접 넣은 키만 써요",
    "choose": "쓸 키",
    "auto": "자동으로 고르기",
    "pin_vault": "보관함의 「{label}」만 쓰기",
    "pin_own": "직접 넣은 키만 쓰기",
    "pinned_vault": "이제 보관함의 「{label}」 키만 써요",
    "pinned_own": "이제 직접 넣은 키만 써요",
    "now_auto": "이제 자동으로 골라요. 키가 없거나 거절되면 보관함의 다음 키까지만 이어 가요",
    "again": key_vault.SAY["again"],
    "ask_title": "키 보관함의 키로 바꿀까요?",
    "ask_about": "이 PC 의 키 보관함에 쓸 수 있는 키가 있어요. 지금은 직접 넣은 키를 그대로 쓰고 있어요.",
    "ask_row": "{name} → 보관함의 「{label}」 키",
    "ask_note": "바꾸면 요금이 보관함 키의 계정에 붙어요. 직접 넣은 키는 지우지 않아요. 「연결」 · 「음성」 탭의 키 칸에서 언제든 다시 고를 수 있어요.",
    "need_title": "키 보관함의 키를 쓸까요?",
    "need_about": "지금 주소로 보낼 수 있는 직접 넣은 키가 없어요. 이 PC 의 키 보관함에는 쓸 수 있는 키가 있어요.",
    "need_note": "쓰면 요금이 보관함 키의 계정에 붙어요. 「연결」 · 「음성」 탭의 키 칸에서 언제든 다시 고를 수 있어요.",
    "need_keep": "쓰지 않기",
    "need_go": "보관함 키 쓰기",
    "need_kept": "보관함 키를 쓰지 않아요. 키가 필요한 서버면 직접 넣어 주세요",
    "ask_keep": "지금 쓰는 키 그대로",
    "ask_go": "보관함 키로 바꾸기",
    "ask_kept": "지금 쓰는 키를 그대로 써요",
    "ask_gone": "이제 보관함의 키를 써요",
    "off_note": "이 PC 에서만 그래요. 다시 켜면 이어져요.",
    "off_go": "받기 끄기",
    "off_keep": "그대로 두기",
}

# 받기를 끄는 창에 보일 칸 이름
SLOTS: dict[str, str] = {
    "openai": "OpenAI 호환",
    "gemini": "Gemini",
    "vertex": "Vertex",
    "elevenlabs": "ElevenLabs 음성",
    "openai_tts": "OpenAI 호환 음성",
}
PROFILE = "{slot} · 「{name}」"
