"""키 보관함 잇기. 이 PC 에 키 보관함 프로그램이 있으면 거기 등록한 키를 받아 써요. 없으면 아무 일도 안 하고 화면에도 안 보여요.

고르는 규칙은 vault_keys.py, 칸마다의 순서는 config.py 의 ConfigStore 에 있어요. 고리 이름은 features/__init__.py 에 있어요.
key_vault: 이 PC 에서 보관함 키를 받을지. 끄면 이 PC 만 안 받고, 칸마다 골라 둔 것과 보관함의 키는 그대로예요.
key_vault_own: 이 앱에 직접 넣은 키만 쓰기로 고른 칸. key_vault_pick: 보관함의 그 키만 쓰기로 고른 칸(번호와 이름표).
둘 다 아닌 칸은 자동이에요. 고른 키를 못 쓰면 다른 키로 안 넘어가고 멈춰요. 자동은 보관함의 다음 키까지만 이어 가요.
key_vault_used: 칸마다 이 PC 에서 마지막으로 쓴 보관함 키(번호와 이름표). 아직 안 보냈어도 화면에 쓰는 키로 보이면 적어요. 이것이 있는 자동 칸은 말없이 직접 넣은 키로 넘어가지 않아요. 글은 vault_text.py 에 있어요.
key_vault_ok: 직접 넣은 키가 있어도 보관함 키를 써도 된다고 답한 칸. 아직 답이 없는 칸은 직접 넣은 키를 그대로 쓰고, 보관함에 맞는 키가 생기면 화면이 한 번 물어봐요.
key_vault_wait: 답하기 전에 직접 넣은 키가 없어진 칸. 보관함 키가 있어도 말없이 쓰지 않고 물어봐요. 답하면 비워요.
key_vault_no: 직접 넣은 키를 고른 칸 가운데, 보낼 키가 없을 때 물었더니 「쓰지 않기」라고 답한 칸. 키가 다시 생기면 비우고, 또 없어지면 다시 물어봐요.
화면은 key_vault_choose({칸: "auto" | "own" | "vault:<번호>"})로 고른 칸만 보내요. 저장하는 칸이 아니라 부탁이에요.
"""

from __future__ import annotations

import os
import threading
from typing import Any

from .. import vault_keys, vault_text

DEFAULTS: dict[str, Any] = {"key_vault": True, "key_vault_own": [], "key_vault_pick": {}, "key_vault_used": {}, "key_vault_ok": [], "key_vault_wait": [], "key_vault_no": []}

_lock = threading.Lock()
_store: Any = None
_engine: Any = None
_vault: Any = None


def sanitize(raw: dict[str, Any], cfg: dict[str, Any]) -> None:
    cfg["key_vault"] = raw.get("key_vault") is not False
    own = raw.get("key_vault_own")
    cfg["key_vault_own"] = [slot for slot in vault_keys.SLOTS if slot in own] if isinstance(own, list) else []
    cfg["key_vault_pick"] = vault_keys.clean_picks(raw.get("key_vault_pick"), cfg["key_vault_own"])
    cfg["key_vault_used"] = vault_keys.clean_picks(raw.get("key_vault_used"), [])
    ok = raw.get("key_vault_ok")
    ok = ok if isinstance(ok, list) else list(cfg["key_vault_used"])  # 이 칸이 없던 설정이면, 보관함 키를 쓰던 칸은 이미 바꾼 거예요.
    cfg["key_vault_ok"] = [slot for slot in vault_keys.SLOTS if slot in ok and slot not in cfg["key_vault_own"]]
    wait = raw.get("key_vault_wait")
    done = {*cfg["key_vault_ok"], *cfg["key_vault_own"], *cfg["key_vault_pick"]}
    cfg["key_vault_wait"] = [slot for slot in vault_keys.SLOTS if slot in wait and slot not in done] if isinstance(wait, list) else []
    no = raw.get("key_vault_no")
    cfg["key_vault_no"] = [slot for slot in cfg["key_vault_own"] if slot in no] if isinstance(no, list) else []


def start(store: Any) -> None:
    """프로그램을 켤 때만 불러요. 시험이나 다른 도구는 진짜 보관함에 붙지 않아요."""
    global _store
    _store = store
    on_config(store.get_config())


def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    global _engine
    _engine = engine


def on_config(cfg: dict[str, Any]) -> None:
    global _vault
    if _store is None:
        return
    from .. import key_vault

    with _lock:
        if bool(cfg["key_vault"]) == (_vault is not None):
            return
        if _vault is not None:
            _store.attach_vault(None)
            _vault.close()
            _vault = None
            return
        vault = _vault = key_vault.connect("twoitch")
        _store.attach_vault(vault)  # 붙는 사이에 나가는 요청도 규칙대로 기다리게 먼저 이어요.
        vault.on_change(_changed)
        _store.vault_changed()  # 알림을 걸기 전에 이미 받은 키도 적어요.
    vault.ready(key_vault.WAIT)  # 보관함이 없으면 바로 돌아와요.


def _changed() -> None:
    if _store is not None:
        _store.vault_changed()
    if _engine is not None:
        _engine.on_config_updated()


def state_extra() -> dict[str, Any] | None:
    if _store is None:
        return None
    from .. import key_vault

    info = _store.vault_info()
    if info["state"] == "none" and _vault is None and os.path.isdir(key_vault.home_of()):
        info["state"] = "closed"  # 보관함은 있는데 이 앱에서 받기를 꺼 뒀어요.
    info["words"] = vault_text.SCREEN
    return info
