"""키 보관함 글의 원본. 알림 · 오류 · 화면의 말을 모두 여기서 가져가요. 화면 몫(SCREEN)은 features/keyvault.py 가 보내 줘요."""

from __future__ import annotations

STOP_CODE = "key_stop"  # 고른 키가 없어 보내지 않은 오류의 이름
NO_NAME = "이름 없는 키"
OWN_NAME = "직접 넣은 키"
VAULT_NAME = "「{label}」 키"

# 콕 집어 고른 키를 못 쓰는 까닭. 이름은 이음 부품(key_vault.STOPS)의 것이에요.
WHY: dict[str, str] = {
    "gone": "보관함에서 지웠거나 이 앱에 주지 않게 바꿨어요.",
    "paused": "이 PC 에서 키 보관함 받기를 꺼 뒀어요.",
    "none": "이 PC 에 키 보관함이 없어요.",
    "off": "키 보관함이 꺼져 있거나 답이 없어요.",
    "locked": "키 보관함이 잠겨 있어요.",
    "unfit": "지금 주소로는 보낼 수 없는 키예요.",
    "own_gone": "이 앱에 넣은 키가 없거나 읽지 못했어요.",
}
STOP = "골라 둔 {name}를 못 써서 보내지 않고 멈췄어요. {why}"
WHERE_CHAT = "「연결」 탭의 키 칸에서 다시 골라 주세요."
WHERE_VOICE = "「음성」 탭의 키 칸에서 다시 골라 주세요."
STATUS = "고른 키를 못 써서 쉬는 중"

REFUSED_NEXT = "키 보관함의 「{label}」 키가 거절됐어요. 다음부터 「{other}」 키로 보내요."
REFUSED_LAST = "키 보관함의 「{label}」 키가 거절됐어요. 보관함에서 키를 바꾸거나, 설정에서 직접 넣은 키를 골라 주세요."
REFUSED_PINNED = "키 보관함의 「{label}」 키가 거절됐어요. 이 키만 쓰게 골라 둬서 다른 키로는 보내지 않았어요. 설정의 키 칸에서 다시 고를 수 있어요."

SCREEN: dict[str, str] = {
    "toggle": "키 보관함에서 받기",
    "toggled_on": "이제 보관함에서 키를 받아요",
    "toggled_off": "이제 이 PC 에서는 보관함 키를 받지 않아요",
    "about_closed": "이 PC 에서만 보관함 키를 받지 않아요. 보관함 키를 콕 집어 고른 칸은 멈추고, 나머지는 이 앱에 넣은 키를 써요.",
    "about_on": "보관함에 등록한 키를 알아서 받아 써요. 이 앱에 넣은 키는 지우지 않아요.",
    "about_off_held": "보관함이 꺼져 있어서, 받아 둔 키를 이 앱을 끌 때까지 써요.",
    "about_off": "보관함이 꺼져 있어서 이 앱에 넣은 키를 써요. 보관함을 켜면 알아서 이어져요.",
    "used": "보관함에서 가져옴 · {label}",
    "used_pinned": "보관함에서 가져옴 · {label} · 이 키만 써요",
    "used_refused": "보관함의 「{label}」 키가 거절됐어요",
    "own": "직접 넣은 키를 써요",
    "own_pinned": "직접 넣은 키만 써요",
    "pin_this": "이 키만 쓰기",
    "pin_vault": "보관함의 「{label}」만 쓰기",
    "pin_own": "직접 넣은 키만 쓰기",
    "auto": "자동으로 고르기",
    "pinned_vault": "이제 보관함의 「{label}」 키만 써요",
    "pinned_own": "이제 직접 넣은 키만 써요",
    "now_auto": "이제 자동으로 골라요. 키가 없거나 거절되면 다른 키로 넘어가요",
    "back_to_vault": "이제 보관함의 「{label}」 키를 써요",
    "again": "키 다시 고르기",
}


def why_of(why: str, own: bool) -> str:
    return WHY["own_gone" if own and why == "gone" else why]


def stop_text(label: str, why: str) -> str:
    """label 이 비면 직접 넣은 키예요."""
    name = VAULT_NAME.format(label=label) if label else OWN_NAME
    return STOP.format(name=name, why=why_of(why, not label))
