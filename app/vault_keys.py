"""키 보관함에서 받은 키를 어느 칸에 쓸지 골라요. 붙는 일은 key_vault.py, 켜고 끄는 일은 features/keyvault.py 가 해요.

보관함은 이 PC 의 여러 프로그램이 키를 함께 쓰는 따로 있는 프로그램이에요. 없는 PC 가 보통이고, 그때는 아무 일도 안 해요.
받은 값은 메모리에만 두고 설정 파일 · 기록 · 화면으로 보내지 않아요.
"""

from __future__ import annotations

import re
import threading
from typing import Any

from . import key_vault, vault_text

# 키 칸마다 쓸 수 있는 회사. 주소에 맞는 키만 골라서(allowed) OpenAI 호환 칸에는 여러 회사가 올 수 있어요.
_CHAT = ("openai", "gemini", "claude", "deepseek", "openrouter", "xai", "nanogpt", "custom")
COMPANIES: dict[str, tuple[str, ...]] = {
    "openai": _CHAT,
    "gemini": ("gemini", "custom"),
    "vertex": ("vertex",),
    "elevenlabs": ("elevenlabs",),
    "openai_tts": _CHAT,
}
SLOTS: tuple[str, ...] = tuple(COMPANIES)
_ALL = tuple(dict.fromkeys(c for companies in COMPANIES.values() for c in companies))
_BAD_KEY_RE = re.compile(r"api_key_invalid|api key not valid|invalid_api_key|incorrect api key|invalid_grant|invalid_client", re.IGNORECASE)
# 음성 서버의 403 에서 키 자체가 못 쓰게 됐다는 말만. 「API key 에 이 목소리 권한이 없다」 같은 말은 걸리지 않게 바로 이어진 말만 봐요.
_DEAD = r"(?:invalid|incorrect|expired|revoked|disabled|deleted|leaked|suspended)"
_DEAD_KEY_RE = re.compile(
    rf"\b{_DEAD}\s+api[ _-]?key\b"
    rf"|\bapi[ _-]?key(?:\s+(?:you\s+)?(?:provided|used|supplied))?(?::\s*\S+)?\s+(?:is|was|has\s+been)\s+(?:\w+ly\s+)?(?:reported\s+as\s+)?{_DEAD}\b",
    re.IGNORECASE,
)
_VOICE = ("elevenlabs", "openai_tts")
LABEL_MAX = 40
_ID_RE = re.compile(r"[\w.:-]{1,80}")


def is_key_refusal(status: Any, text: str = "", slot: str = "") -> bool:
    """회사가 키 때문에 거절한 답인지. Gemini 와 구글 계정은 틀린 키에 400 을 줘요.

    음성의 403 은 그 목소리 · 모델 · 지역만 안 되는 때가 많아, 키가 못 쓰게 됐다고 말할 때만 거절로 봐요.
    """
    if status == 403 and slot in _VOICE:
        return bool(_BAD_KEY_RE.search(text) or _DEAD_KEY_RE.search(text))
    return status in (401, 403) or (status == 400 and bool(_BAD_KEY_RE.search(text)))


def label_of(key: dict[str, Any]) -> str:
    name = str(key.get("label") or key.get("name") or vault_text.NO_NAME)
    if key.get("value"):
        name = name.replace(key["value"], "[가림]")  # 이름표에 키를 적어 둔 때도 화면 · 설정 파일에 값이 안 남아요.
    return " ".join(name.split())[:LABEL_MAX]


def clean_picks(raw: Any, own: list[str]) -> dict[str, dict[str, str]]:
    """칸마다 콕 집어 고른 보관함 키의 번호와 이름표. 값은 안 적어요. 직접 넣은 키를 고른 칸에는 두지 않아요."""
    out: dict[str, dict[str, str]] = {}
    for slot in SLOTS:
        item = raw.get(slot) if isinstance(raw, dict) and slot not in own else None
        if isinstance(item, dict) and isinstance(item.get("id"), str) and _ID_RE.fullmatch(item["id"]):
            label = item.get("label")
            out[slot] = {"id": item["id"], "label": label_of({"label": label if isinstance(label, str) else ""})}
    return out


class VaultKeys:
    def __init__(self, vault: Any) -> None:
        self._vault = vault
        self._lock = threading.Lock()
        self._refused: set[str] = set()  # 거절된 값. 같은 값이 두 번 등록돼 있어도 함께 걸리고, 보관함에서 값을 바꾸면 저절로 풀려요.
        self._seen: dict[str, None] = {}

    @property
    def state(self) -> str:
        return str(self._vault.state)

    def _of(self, slot: str) -> list[dict[str, Any]]:
        kind = "service-account" if slot == "vertex" else "key"
        return [key for company in COMPANIES[slot] for key in self._vault.keys(company) if key.get("kind") == kind and key.get("value")]

    def pick(self, slot: str, url: str) -> dict[str, Any] | None:
        """그 칸의 주소로 보내도 되는 첫 키. 거절된 키는 뒤로 가고, 다 거절됐으면 첫 키를 refused 표시와 함께 줘요."""
        fits = [key for key in self._of(slot) if self._vault.allowed(key, url)]
        with self._lock:
            for key in fits:
                key["refused"] = key["value"] in self._refused
        best = next((key for key in fits if not key["refused"]), fits[0] if fits else None)
        if best is not None:
            self._remember(best["value"])  # 내준 키는 보관함에서 바로 빠져도 가려야 해요.
        return best

    @staticmethod
    def _ask(slot: str, url: str, pick: dict[str, str]) -> dict[str, Any]:
        kind = "service-account" if slot == "vertex" else "key"
        # 주소를 모르면 어디로도 안 보내요(이음 부품은 빈 주소를 「안 가림」으로 봐요).
        return {"pick": f"vault:{pick['id']}", "company": COMPANIES[slot], "kind": kind, "url": url, "fits": lambda key: bool(url and key["value"]), "label": pick["label"]}

    def pinned(self, slot: str, url: str, pick: dict[str, str]) -> tuple[dict[str, Any] | None, str, bool]:
        """콕 집은 키를 (키, 못 받는 까닭, 기다리면 올 수도 있나)로. 규칙은 이음 부품의 decide 한 곳에 있어요."""
        view = {"state": self.state, "keys": [key for c in _ALL for key in self._vault.keys(c)], "removed": self._vault.removed()}
        ask = self._ask(slot, url, pick)
        got = key_vault.decide(view, ask)
        waits = bool(got.get("wait"))
        if waits:
            got = key_vault.decide(view, ask, waited=True)
        key = got["key"]
        if key is not None:
            with self._lock:
                key["refused"] = key["value"] in self._refused
            self._remember(key["value"])
        return key, got.get("stop", ""), waits

    def wait(self, slot: str, url: str, pick: dict[str, str]) -> None:
        """그 키가 올 때까지, 길어도 key_vault.WAIT 만큼 기다려요."""
        self._vault.choose(**self._ask(slot, url, pick))

    def refuse(self, secret: str) -> None:
        values = {key["value"] for key in self._matches(secret)}
        with self._lock:
            self._refused |= values

    def accept(self, secret: str) -> bool:
        """거절로 적어 둔 키가 다시 통하면 표시를 풀어요. 바뀐 것이 있으면 True."""
        if not self._refused:
            return False
        values = {key["value"] for key in self._matches(secret)}
        with self._lock:
            found = bool(self._refused & values)
            self._refused -= values
        return found

    def find(self, secret: str) -> dict[str, Any] | None:
        """이 값(서비스 계정은 그 안의 비밀 열쇠)이 보관함에서 온 것이면 그 항목."""
        return next(iter(self._matches(secret)), None)

    def _matches(self, secret: str) -> list[dict[str, Any]]:
        if not secret:
            return []
        return [k for c in _ALL for k in self._vault.keys(c) if secret in (k["value"], _private_key(k["value"]))]

    def _remember(self, value: str) -> None:
        with self._lock:
            if value in self._seen:
                return
        found = (value, _private_key(value), _field(value, "client_email"))
        with self._lock:
            self._seen.update((val, None) for val in found if val)

    def secrets(self) -> list[str]:
        """가릴 값. 바꾸거나 뺀 키도 아직 오가는 요청에 있을 수 있어 끌 때까지 가려요."""
        for company in _ALL:
            for key in self._vault.keys(company):
                self._remember(key["value"])
        with self._lock:
            return list(self._seen)


def _field(value: str, name: str) -> str:
    if not value.startswith("{"):
        return ""
    from .config import parse_vertex_sa_json  # config 가 이 파일을 먼저 읽어요.

    try:
        return parse_vertex_sa_json(value)[name]
    except (ValueError, KeyError):
        return ""


def _private_key(value: str) -> str:
    return _field(value, "private_key")
