"""SillyTavern PNG(V2/V3) · JSON · TXT/MD 캐릭터 카드 로더 및 시스템 프롬프트 빌더."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import struct
from typing import Any
import zlib

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SUPPORTED_CARD_EXTS = {".png", ".json", ".txt", ".md"}
MAX_CARD_BYTES = 30 * 1024 * 1024
_EMPTY_CARD_WARNING = "읽어 들인 캐릭터 설명이나 항목이 없습니다. 파일 형식을 확인해 주세요."
_FALLBACK_DEFAULT_USER_NOTE = "공포게임이라 무서우니까 옆에서 재치 있게 같이 반응해 줘. 스포일러는 하지 마."


def _get_default_user_note() -> str:
    try:
        from . import config as _cfg_mod

        val = getattr(_cfg_mod, "DEFAULT_USER_NOTE", None)
        if isinstance(val, str) and val.strip():
            return val.strip()
        dc = getattr(_cfg_mod, "DEFAULT_CONFIG", None)
        if isinstance(dc, dict) and isinstance(dc.get("user_note"), str):
            return dc["user_note"].strip()
    except Exception:
        pass
    return _FALLBACK_DEFAULT_USER_NOTE

_WORLD_TAG_RE = re.compile(
    r"\[(?:설정|tmi|비하인드|고함|세계관|세계|규칙|시스템|로어|메모|참고|안내|요약|용어|lore|world|system|note|rule|rules|meta|ooc|guide|behind)\]",
    re.IGNORECASE,
)

_PRIORITY_HEADING_RE = re.compile(
    r"(?:^|\n)\s*(?:#{1,4}\s*|\*\*|\[|<)?(?:basics?|profile|overview|core|personality|traits?|speech|voice|tone|dialogue|mannerisms?|quirks?|habits?|relationships?|기본|개요|프로필|성격|특징|말투|화법|어조|대사|습관|관계)",
    re.IGNORECASE,
)

_SPEAKER_TAG_CLEAN_RE = re.compile(r"^\s*(?:\[[^\]]{1,24}\]\s*)+")
_LEADING_EMOJI_RE = re.compile(
    r"^[\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D\u00B7\u2022\u2013\u2014\-_:;|/\\~]+"
)


def _decode_text(raw: bytes) -> str:
    """UTF-8을 먼저 보고, 메모장·옛 도구가 만든 UTF-16·CP949 파일도 글자가 깨지지 않게 읽습니다."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        encodings: tuple[str, ...] = ("utf-16",)
    else:
        encodings = ("utf-8-sig", "cp949")
    for enc in encodings:
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("파일의 글자 인코딩을 알 수 없어요. UTF-8로 다시 저장해 주세요.")


def _load_json_object(text: str) -> dict[str, Any]:
    try:
        obj = json.loads(text, strict=False)
    except json.JSONDecodeError as exc:
        raise ValueError(f"카드 JSON 형식이 올바르지 않아요 ({exc.lineno}번째 줄 근처).") from exc
    except RecursionError as exc:
        raise ValueError("카드 JSON이 너무 깊게 겹쳐 있어 읽을 수 없어요.") from exc
    if not isinstance(obj, dict):
        raise ValueError("JSON 카드는 객체 형식이어야 합니다.")
    return obj


def _b64_decode_utf8(data: bytes) -> str:
    """base64로 감싼 카드 글을 풉니다. 감싸지 않고 JSON을 그대로 넣은 카드도 받습니다."""
    if data.lstrip()[:1] == b"{":
        return data.decode("utf-8")
    cleaned = re.sub(rb"\s+", b"", data)
    pad = (-len(cleaned)) % 4
    if pad:
        cleaned += b"=" * pad
    raw = base64.b64decode(cleaned)
    return raw.decode("utf-8")


_MACRO_RE = re.compile(r"\{\{\s*(char|user)\s*\}\}|<(bot|user)>", re.IGNORECASE)
_MACRO_COMMENT_RE = re.compile(r"\{\{//.*?\}\}", re.DOTALL)


def fill_name_macros(text: str, char_name: str, user_name: str) -> str:
    """카드에 적힌 {{char}}·{{user}} 자리표시를 실제 이름으로 바꿉니다."""
    if not text or ("{{" not in text and "<" not in text):
        return text

    def _name(m: re.Match[str]) -> str:
        return char_name if (m.group(1) or m.group(2)).lower() in ("char", "bot") else user_name

    return _MACRO_RE.sub(_name, _MACRO_COMMENT_RE.sub("", text))


def _decompress_bounded(data: bytes, max_bytes: int = MAX_CARD_BYTES) -> bytes:
    """zlib 압축 청크를 상한(max_bytes) 내에서 안전하게 해제합니다."""
    decomp = zlib.decompressobj()
    out = decomp.decompress(data, max_bytes + 1)
    if len(out) > max_bytes or not decomp.eof:
        raise ValueError("압축된 PNG 카드 데이터가 허용 크기를 초과했습니다.")
    return out


def _extract_png_card_json(raw: bytes) -> tuple[dict[str, Any], str]:
    if not raw.startswith(PNG_SIGNATURE):
        raise ValueError("올바른 PNG 파일이 아닙니다.")
    pos = len(PNG_SIGNATURE)
    found: dict[str, str] = {}
    while pos + 8 <= len(raw):
        length, ctype = struct.unpack(">I4s", raw[pos : pos + 8])
        chunk_start = pos + 8
        chunk_end = chunk_start + length
        if chunk_end + 4 > len(raw):
            break
        data = raw[chunk_start:chunk_end]
        pos = chunk_end + 4
        if ctype == b"tEXt" and b"\x00" in data:
            kw_b, val_b = data.split(b"\x00", 1)
            kw = kw_b.decode("latin1", errors="ignore").strip().lower()
            if kw in ("ccv3", "chara") and kw not in found:
                try:
                    found[kw] = _b64_decode_utf8(val_b)
                except Exception:
                    pass
        elif ctype == b"zTXt" and b"\x00" in data:
            kw_b, rest = data.split(b"\x00", 1)
            kw = kw_b.decode("latin1", errors="ignore").strip().lower()
            if kw in ("ccv3", "chara") and kw not in found and len(rest) >= 2 and rest[0] == 0:
                try:
                    found[kw] = _b64_decode_utf8(_decompress_bounded(rest[1:]))
                except Exception:
                    pass
        elif ctype == b"iTXt" and b"\x00" in data:
            kw_b, rest = data.split(b"\x00", 1)
            kw = kw_b.decode("latin1", errors="ignore").strip().lower()
            # iTXt: keyword\0compression_flag(1)compression_method(1)lang\0translated\0text
            if kw in ("ccv3", "chara") and kw not in found and len(rest) >= 4:
                comp_flag = rest[0]
                comp_method = rest[1]
                tail = rest[2:].split(b"\x00", 2)
                if len(tail) == 3:
                    try:
                        if comp_flag == 0:
                            found[kw] = _b64_decode_utf8(tail[2])
                        elif comp_flag == 1 and comp_method == 0:
                            found[kw] = _b64_decode_utf8(_decompress_bounded(tail[2]))
                    except Exception:
                        pass
        elif ctype == b"IEND":
            break

    for key in ("ccv3", "chara"):
        if key in found:
            try:
                return _load_json_object(found[key]), key
            except ValueError:
                continue
    raise ValueError("PNG 파일에 SillyTavern 캐릭터 카드 메타데이터(ccv3/chara)가 없습니다.")


def _extract_key_title(entry: dict[str, Any]) -> str:
    for field in ("keys", "key"):
        raw_keys = entry.get(field)
        if isinstance(raw_keys, list):
            picked = [str(k).strip() for k in raw_keys[:3] if str(k).strip()]
            if picked:
                return ", ".join(picked)
        elif isinstance(raw_keys, str) and raw_keys.strip():
            picked = [k.strip() for k in raw_keys.split(",") if k.strip()][:3]
            if picked:
                return ", ".join(picked)
    return ""


def _parse_entries(book: Any) -> list[dict[str, Any]]:
    if not isinstance(book, dict):
        return []
    raw_entries = book.get("entries")
    if isinstance(raw_entries, dict):
        items: list[tuple[str | None, Any]] = [(str(k), v) for k, v in raw_entries.items()]
    elif isinstance(raw_entries, list):
        items = [(None, v) for v in raw_entries]
    else:
        return []

    parsed: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, (dict_key, entry) in enumerate(items):
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get("id")
        if raw_id is None:
            raw_id = entry.get("uid")
        if raw_id is None and dict_key is not None and dict_key.strip():
            raw_id = dict_key
        eid = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else f"idx_{idx}"
        base_id, bump = eid, idx
        while eid in seen_ids:
            eid = f"{base_id}_{bump}"
            bump += 1
        seen_ids.add(eid)

        title = str(entry.get("comment") or entry.get("name") or "").strip()
        if not title:
            title = _extract_key_title(entry)
        if not title:
            title = f"항목 {idx + 1}"

        content = str(entry.get("content") or "").replace("\r\n", "\n").strip()
        if entry.get("disable") is True:
            enabled = False
        elif "enabled" in entry and entry["enabled"] is not None:
            enabled = bool(entry["enabled"])
        elif entry.get("disable") is False:
            enabled = True
        else:
            enabled = True

        raw_order = entry.get("insertion_order")
        if raw_order is None:
            raw_order = entry.get("order")
        try:
            order_val = int(raw_order) if raw_order is not None else 0
        except (TypeError, ValueError, OverflowError):
            order_val = 0

        is_world = bool(_WORLD_TAG_RE.search(title))
        is_character = not is_world
        parsed.append(
            {
                "id": eid,
                "title": title,
                "is_character": is_character,
                "is_world": is_world,
                "enabled": enabled,
                "constant": bool(entry.get("constant", False)),
                "order": order_val,
                "chars": len(content),
                "content": content,
            }
        )
    return parsed


def _normalize_st_card(obj: dict[str, Any], fallback_name: str, spec_hint: str) -> dict[str, Any]:
    inner = obj.get("data") if isinstance(obj.get("data"), dict) else obj
    orig_data = obj.get("originalData") if isinstance(obj.get("originalData"), dict) else None

    char_book = inner.get("character_book")
    is_lorebook = False
    if not isinstance(char_book, dict):
        if isinstance(obj.get("entries"), (dict, list)):
            char_book = {"entries": obj["entries"]}
            is_lorebook = True
        elif orig_data is not None and isinstance(orig_data.get("entries"), (dict, list)):
            char_book = {"entries": orig_data["entries"]}
            is_lorebook = True
        elif isinstance(inner.get("entries"), (dict, list)):
            char_book = {"entries": inner["entries"]}
            is_lorebook = True

    orig_name = orig_data.get("name") if orig_data is not None else ""
    name = str(inner.get("name") or obj.get("name") or orig_name or fallback_name).strip() or fallback_name
    description = str(inner.get("description") or "").replace("\r\n", "\n").strip()
    personality = str(inner.get("personality") or "").replace("\r\n", "\n").strip()
    scenario = str(inner.get("scenario") or "").replace("\r\n", "\n").strip()
    mes_example = str(inner.get("mes_example") or "").replace("\r\n", "\n").strip()
    if is_lorebook:
        spec = str(obj.get("spec") or "st_lorebook")
        fmt = "st_lorebook"
    else:
        spec = str(obj.get("spec") or spec_hint or "unknown")
        fmt = "st_card"
    entries = _parse_entries(char_book)
    return {
        "name": name,
        "spec": spec,
        "format": fmt,
        "description": description,
        "personality": personality,
        "scenario": scenario,
        "mes_example": mes_example,
        "entries": entries,
    }


def load_card(path: Path | str, source: str = "file") -> dict[str, Any]:
    """캐릭터 카드 파일을 읽어 정규화된 딕셔너리를 반환합니다."""
    p = Path(path)
    if p.name.lower() == "secrets.json":
        raise ValueError("보안상 해당 파일은 열 수 없습니다.")
    if not p.is_file():
        raise FileNotFoundError("캐릭터 카드 파일을 찾을 수 없습니다.")
    ext = p.suffix.lower()
    if ext not in SUPPORTED_CARD_EXTS:
        raise ValueError(f"지원하지 않는 파일 형식입니다 ({ext}).")
    size = p.stat().st_size
    if size <= 0:
        raise ValueError("비어 있는 파일입니다.")
    if size > MAX_CARD_BYTES:
        raise ValueError("카드 파일 크기가 30MB 제한을 초과합니다.")

    raw = p.read_bytes()
    fallback_name = p.stem or "동행"
    if ext == ".png":
        obj, chunk_key = _extract_png_card_json(raw)
        card = _normalize_st_card(obj, fallback_name, f"png:{chunk_key}")
    elif ext == ".json":
        obj = _load_json_object(_decode_text(raw))
        card = _normalize_st_card(obj, fallback_name, "json")
    else:
        text = _decode_text(raw).replace("\r\n", "\n").strip()
        card = {
            "name": fallback_name,
            "spec": ext.lstrip("."),
            "description": text,
            "personality": "",
            "scenario": "",
            "mes_example": "",
            "entries": [],
        }

    card["path"] = str(p.resolve())
    card["filename"] = p.name
    card["source"] = source
    card["size_bytes"] = size
    card["warning"] = _EMPTY_CARD_WARNING if (not card.get("entries") and not str(card.get("description") or "").strip()) else ""
    return card


def default_selected_entries(card: dict[str, Any] | None) -> list[str]:
    """카드의 기본 선택 항목 ID 목록(활성 상태인 캐릭터 항목 우선)."""
    if not card:
        return []
    entries = card.get("entries") or []
    chars = [e["id"] for e in entries if e.get("enabled") and e.get("is_character")]
    if chars:
        return chars
    return [e["id"] for e in entries if e.get("enabled")]


def _compact_entry_text(content: str, limit: int) -> str:
    text = (content or "").strip()
    if len(text) <= limit:
        return text
    if limit <= 120:
        return text[:limit].rstrip() + "..."

    # 앞부분 핵심 65% + BASICS/성격/말투 등 우선 섹션 보강
    head_len = int(limit * 0.65)
    head = text[:head_len]
    cut = head.rfind("\n")
    if cut >= int(head_len * 0.5):
        head = head[:cut]
    head = head.rstrip()

    rem = limit - len(head) - 10
    if rem <= 120:
        return head + "\n[...]"

    tail_snippets: list[str] = []
    used = 0
    for m in _PRIORITY_HEADING_RE.finditer(text):
        if m.start() < len(head):
            continue
        start = m.start()
        if text[start : start + 1] == "\n":
            start += 1
        chunk = text[start : start + min(rem - used, 600)]
        nl = chunk.rfind("\n")
        if nl > 120 and start + len(chunk) < len(text):
            chunk = chunk[:nl]
        chunk = chunk.strip()
        if not chunk:
            continue
        tail_snippets.append(chunk)
        used += len(chunk) + 2
        if used >= rem - 40:
            break

    if tail_snippets:
        combined = head + "\n...\n" + "\n".join(tail_snippets)
        if len(combined) > limit:
            combined = combined[: limit - 4].rstrip() + "\n..."
        return combined

    simple = text[: limit - 6]
    nl = simple.rfind("\n")
    if nl >= int(limit * 0.7):
        simple = simple[:nl]
    return simple.rstrip() + "\n[...]"


def clean_speaker_label(title: str) -> str:
    raw = (title or "").strip()
    if not raw:
        return "동행"
    if raw in ("__self__", "__user__"):
        return raw
    cur = raw
    for _ in range(4):
        nxt = _SPEAKER_TAG_CLEAN_RE.sub("", cur).strip()
        nxt = _LEADING_EMOJI_RE.sub("", nxt).strip()
        nxt = _SPEAKER_TAG_CLEAN_RE.sub("", nxt).strip()
        if nxt == cur:
            break
        cur = nxt
    return cur or raw or "동행"


def _build_persona_block(persona_name: str, persona_desc: str) -> str:
    p_name = str(persona_name or "").strip()[:32]
    p_desc = str(persona_desc or "").strip()[:4000]
    if not p_name and not p_desc:
        return ""
    lines = [
        "\n\n## Player Persona",
        "Address the player naturally using this persona when appropriate.",
    ]
    if p_name:
        lines.append(f"- Name: {p_name}")
    if p_desc:
        lines.append(f"- Profile:\n{p_desc}")
    return "\n".join(lines)


_MEMORY_BUDGET_STEP = 1500


def _build_memory_block(memory_summary: str = "") -> str:
    mem = str(memory_summary or "").strip()[:6000]
    if not mem:
        return ""
    return (
        "\n\n## Story Memory (Earlier Events & Clues)\n"
        f"{mem}\n"
        "Use these remembered clues and earlier events naturally without repeating them verbatim."
    )


def _build_stickers_block(stickers: list[dict[str, Any]] | None, sticker_mode: str = "auto") -> str:
    mode = str(sticker_mode or "auto").strip()
    if mode == "off" or not stickers:
        return ""
    if mode == "on":
        usage_line = (
            "IMPORTANT: Use stickers frequently. Include at least 1 fitting [sticker:st_xxxxxxxx] token "
            "in roughly every 1 to 2 turns, and strongly prefer [sticker:...] tokens over plain Unicode emojis "
            "when expressing emotions."
        )
    else:
        usage_line = (
            "Sticker usage: use naturally when a reaction fits (about 1 every 3 to 4 turns), "
            "preferring [sticker:...] over plain Unicode emojis when a matching sticker exists."
        )
    lines = [
        "\n\n## Custom Stickers",
        f"{usage_line} Insert a sticker by writing its exact token like [sticker:st_xxxxxxxx] "
        "(either standalone as its own message or at the end of a short line). Never invent sticker IDs not listed below. "
        "Attach ONLY stickers belonging to the speaking character (or untagged shared stickers), and NEVER repeat the exact same sticker token back-to-back.",
    ]
    for st in stickers[:60]:
        if not isinstance(st, dict):
            continue
        sid = str(st.get("id") or "").strip()
        name = str(st.get("name") or "").strip()
        if not sid or not name:
            continue
        spk = str(st.get("speaker") or "").strip()
        hint = str(st.get("hint") or "").strip()
        line = f"- [sticker:{sid}] {name}"
        if spk:
            line += f" (for {spk})"
        if hint:
            line += f": {hint}"
        lines.append(line)
    if len(lines) <= 2:
        return ""
    return "\n".join(lines)


def _build_system_prompt_with_stats(
    card: dict[str, Any] | None,
    selected_entries: list[str] | None,
    prompt_mode: str = "compact",
    output_lang: str = "ko",
    user_note: str = "",
    game_title: str = "",
    persona_name: str = "",
    persona_desc: str = "",
    emoji_mode: str = "auto",
    stickers: list[dict[str, Any]] | None = None,
    sticker_mode: str = "auto",
    memory_summary: str = "",
    tts_enabled: bool = False,
    tts_lang: str = "same",
    pilot_enabled: bool = False,
    pilot_speaker: str = "",
    pilot_confirm_choices: bool = False,
    pilot_cohosts: list[str] | None = None,
    pilot_cohost_mode: str = "auto",
    pilot_read_mode: str = "summary",
    preview_shield: str = "none",
    watch_mode: str = "game",
) -> tuple[str, dict[str, tuple[int, bool]]]:
    """모델에게 전달할 영어 시스템 프롬프트와 항목별 반영 통계(included_chars, truncated)를 생성합니다."""
    is_compact = prompt_mode != "full"
    total_cap = 24_000 if is_compact else 180_000
    entry_stats: dict[str, tuple[int, bool]] = {}

    lang_rules = {
        "ko": (
            "Write every message text strictly in natural Korean (한국어), adapting each character's "
            "personality, honorifics, and speech quirks naturally into Korean."
        ),
        "ja": (
            "Write every message text strictly in natural Japanese, adapting each character's "
            "personality, speech register, and quirks naturally into Japanese."
        ),
        "en": (
            "Write every message text strictly in natural English, keeping each character's "
            "distinct voice, tone, and attitude."
        ),
        "card": (
            "Write every message text in the primary language used by the character card, "
            "matching each character's distinct voice naturally."
        ),
    }
    lang_instruction = lang_rules.get(output_lang, lang_rules["ko"])
    speaker_hint = "Character Name (in Korean)" if output_lang == "ko" else "Character Name"

    emoji_rules = {
        "off": "- Do NOT use emojis, emoticons, or kaomoji (like ^^, ㅜㅜ, (>_<)) (custom [sticker:...] tokens are still allowed if listed below).",
        "auto": "- Use emojis, Korean emoticons (like ㅋㅋ, ㅠㅠ), or kaomoji only sparingly when they naturally fit the character's personality.",
        "on": "- Use expressive emojis, emoticons, or kaomoji freely (like ^^, :D, (>_<), ㅠㅠ) when they match each character's personality and mood.",
    }
    emoji_instruction = emoji_rules.get(str(emoji_mode or "auto").strip(), emoji_rules["auto"])

    tts_lang_labels = {
        "ja": "natural spoken Japanese (日本語)",
        "ko": "natural spoken Korean (한국어)",
        "en": "natural spoken English",
    }
    norm_output_lang = str(output_lang or "ko").strip().lower()
    norm_tts_lang = str(tts_lang or "same").strip().lower()
    tts_label = tts_lang_labels.get(norm_tts_lang, "") if (tts_enabled and norm_output_lang != norm_tts_lang) else ""
    if tts_label:
        msg_item_schema = (
            f'{{"speaker": "{speaker_hint}", '
            '"text": "1-2 short natural live-commentary sentences", '
            f'"tts": "same line written in {tts_label} for voice playback"}}'
        )
    else:
        msg_item_schema = f'{{"speaker": "{speaker_hint}", "text": "1-2 short natural live-commentary sentences"}}'
    raw_pilot_speaker = re.sub(r"[\r\n]+", " ", str(pilot_speaker or "")).strip()[:60]
    clean_pilot_speaker = clean_speaker_label(raw_pilot_speaker) if raw_pilot_speaker else ""
    norm_read_mode = str(pilot_read_mode or "summary").strip().lower()
    if norm_read_mode not in ("summary", "detailed", "off"):
        norm_read_mode = "summary"
    norm_shield = str(preview_shield or "none").strip().lower()
    raw_watch = str(watch_mode or "game").strip().lower()
    effective_watch_mode = "game" if pilot_enabled else (raw_watch if raw_watch in ("game", "video", "general") else "game")

    entries = (card.get("entries") or []) if card else []
    chosen_entries: list[dict[str, Any]] = []
    char_entries: list[dict[str, Any]] = []
    active_char_names: list[str] = []
    if entries and card:
        sel_set = {str(x) for x in (selected_entries if selected_entries is not None else default_selected_entries(card))}
        chosen_entries = [e for e in entries if e["id"] in sel_set and e.get("content")]
        char_entries = [e for e in chosen_entries if e.get("is_character")]
        seen_active: set[str] = set()
        for ce in char_entries:
            cname = clean_speaker_label(ce["title"])
            if cname and cname not in seen_active:
                seen_active.add(cname)
                active_char_names.append(cname)

    clean_cohosts: list[str] = []
    seen_cohosts: set[str] = set()
    if isinstance(pilot_cohosts, list):
        for raw_ch in pilot_cohosts:
            if not isinstance(raw_ch, str):
                continue
            raw_ch_clean = re.sub(r"[\r\n]+", " ", raw_ch).strip()[:60]
            ch_name = clean_speaker_label(raw_ch_clean) if raw_ch_clean else ""
            if ch_name and ch_name != clean_pilot_speaker and ch_name not in seen_cohosts:
                seen_cohosts.add(ch_name)
                clean_cohosts.append(ch_name)
                if len(clean_cohosts) >= 20:
                    break
    norm_cohost_mode = str(pilot_cohost_mode or "auto").strip().lower()
    if norm_cohost_mode not in ("auto", "selected", "solo"):
        norm_cohost_mode = "auto"
    if norm_cohost_mode == "solo":
        explicit_cohosts = False
        effective_cohosts: list[str] = []
        has_cohosts = False
    elif norm_cohost_mode == "selected" and clean_cohosts:
        explicit_cohosts = True
        effective_cohosts = clean_cohosts
        has_cohosts = True
    else:
        explicit_cohosts = bool(clean_cohosts)
        effective_cohosts = clean_cohosts if explicit_cohosts else [n for n in active_char_names if n != clean_pilot_speaker]
        has_cohosts = bool(effective_cohosts) if (clean_pilot_speaker or explicit_cohosts) else (len(effective_cohosts) >= 2)

    if pilot_enabled:
        action_schema = (
            '{"type": "click|double_click|right_click|scroll|key|wait|ask_user", '
            '"x": 0.5, "y": 0.8, "key": "", "direction": "", "amount": 0, '
            '"reason": "short Korean reason", "needs_confirm": false}'
        )
        lead_label = clean_pilot_speaker or speaker_hint
        lead_text_hint = (
            "read/summarize key new on-screen text (2-4 short sentences), react, and state next move"
            if norm_read_mode == "detailed"
            else (
                "briefly read/summarize key new on-screen text, react, and state next move"
                if norm_read_mode == "summary"
                else "1-2 short natural sentences reacting and stating next move"
            )
        )
        if tts_label:
            msg_lead = (
                f'{{"speaker": "{lead_label}", "text": "{lead_text_hint}", '
                f'"tts": "same line written in {tts_label} for voice playback"}}'
            )
        else:
            msg_lead = f'{{"speaker": "{lead_label}", "text": "{lead_text_hint}"}}'
        if has_cohosts:
            cohost_label = effective_cohosts[0]
            if tts_label:
                msg_cohost = (
                    f'{{"speaker": "{cohost_label}", "text": "1-2 short witty banter/reaction sentences", '
                    f'"tts": "same line written in {tts_label} for voice playback"}}'
                )
            else:
                msg_cohost = f'{{"speaker": "{cohost_label}", "text": "1-2 short witty banter/reaction sentences"}}'
            schema_line = f'{{"messages": [{msg_lead}, {msg_cohost}], "action": {action_schema}}}'
        elif norm_cohost_mode == "solo":
            schema_line = f'{{"messages": [{msg_lead}], "action": {action_schema}}}'
        else:
            schema_line = f'{{"messages": [{msg_item_schema}], "action": {action_schema}}}'
    else:
        schema_line = f'{{"messages": [{msg_item_schema}]}}'

    watch_ctx = "watching" if effective_watch_mode != "game" else "playing"
    audience = "player" if effective_watch_mode == "game" else "user"
    length_rule = (
        f"- Keep banter snappy, lively, and easy to glance at while {watch_ctx}: output 1 to 3 short messages per turn (1 to 2 short natural sentences per message)."
    )

    if effective_watch_mode == "video":
        opening_lines = [
            "You are a live watch-party companion sitting next to the user on a couch or in voice chat, watching a video, music video, or stream together (NOT a game).",
            "Watch each screenshot of the video and react naturally to visible subtitles, lyrics, scene direction, cinematography, facial expressions, and mood right now, or reply directly when the user talks to you.",
        ]
        scene_rules = [
            "- React directly to concrete visual details, subtitles, lyrics, expressions, or staging on screen. You CANNOT hear audio, voices, or music — NEVER invent or pretend to hear sounds, singing, or melodies not visible as text.",
            "- NEVER spoil unseen plot twists, endings, or later parts of the video or series.",
        ]
    elif effective_watch_mode == "general":
        opening_lines = [
            "You are a live screen-sharing companion sitting next to the user, viewing a live screen together (web page, comic, artwork, article, chat, etc. — do NOT assume it is a game unless clearly shown).",
            "Look at each screenshot and react naturally to what is visibly shown on screen right now, or reply directly when the user talks to you.",
        ]
        scene_rules = [
            "- React directly to concrete visible text, images, layout, artwork, or mood on screen. Never invent unseen content or assume it is a game unless a game is clearly shown.",
            "- NEVER spoil unseen plot twists, endings, or later parts if viewing a story, comic, or media.",
        ]
    else:
        opening_lines = [
            "You are a live game-watching companion sitting next to the player on a couch or in voice chat.",
            "Watch each screenshot of the player's PC game and react naturally to what is visibly happening on screen right now, or reply directly when the player talks to you.",
        ]
        scene_rules = [
            "- React directly to concrete visual details, dialogue, choices, or mood on screen. Never invent fake plot facts not visible on screen.",
            "- NEVER spoil unseen plot twists, endings, hidden identities, or future events of the game.",
            "- Match your energy, tone, and pacing to the genre and atmosphere visibly shown on screen.",
        ]

    header_lines = [
        *opening_lines,
        "Core rules:",
        "- Stay strictly in character using the cast profiles below.",
        *scene_rules,
        length_rule,
        "- Avoid narration blocks, stage directions, markdown fences, or system commentary.",
        (
            "- If multiple characters are active, vary the rhythm naturally (1 to 3 messages; avoid a rigid 1-then-1 pattern every turn) "
            "and avoid repeating the exact same opening address or filler words (such as '일단', '어', '야') used in the previous 2 turns. "
            f"When the {audience} addresses one character directly, let that character answer first."
        ),
        '- In the "speaker" field, write ONLY the plain character name (no bracket tags or emoji prefixes like [tag]).',
        emoji_instruction,
        f"- {lang_instruction}",
    ]
    if tts_label:
        if norm_tts_lang == "ja" and norm_output_lang == "ko":
            header_lines.append(
                '- REQUIRED "tts" field: For every message, write "text" in natural Korean, and write "tts" as the same line '
                "in natural spoken Japanese (日本語) with NO Korean Hangul characters (only Japanese kana, kanji, and punctuation). "
                'Omit sticker tokens, emojis, parenthetical stage directions, and markdown from "tts". '
                '(Only set "tts": "" when a message is strictly a sticker token with no spoken words.)'
            )
        else:
            header_lines.append(
                f'- REQUIRED "tts" field: Include a "tts" field in every message object containing the same line in {tts_label} '
                '(natural spoken conversational style). Omit sticker tokens, emojis, parenthetical stage directions, and markdown from "tts". '
                '(Only set "tts": "" when a message is strictly a sticker token with no spoken words.)'
            )

    raw_user_note = str(user_note or "").strip()
    if effective_watch_mode in ("video", "general") and raw_user_note == _get_default_user_note():
        raw_user_note = ""
    if raw_user_note:
        note_label = "Player preference note" if effective_watch_mode == "game" else "User preference note"
        header_lines.append(f"{note_label} (follow this closely): {raw_user_note}")

    # 가변 블록(창 제목·파일럿 규칙·출력 스키마)은 정적 카드 본문 뒤로 배치해 프리픽스 캐시를 유지
    dynamic_parts: list[str] = []
    safe_game_title = re.sub(r"[\r\n]+", " ", str(game_title or "")).strip()[:200]
    title_block = ""
    if safe_game_title:
        title_label = "Current game window title" if effective_watch_mode == "game" else "Current window title"
        title_block = f"\n\n{title_label}: {safe_game_title}"
        dynamic_parts.append(title_block)

    if pilot_enabled:
        pilot_lines = [
            "\n\n## Pilot Mode",
            "Pilot mode (game control) rules:",
            '- REQUIRED top-level "action" object: choose exactly ONE safe next action for the single-player game screenshot.',
            '- Types: "click", "double_click", "right_click" (normalized x/y in 0.0..1.0 matching 4-edge ticks; key="", direction="", amount=0); '
            '"scroll" (direction="up"|"down", amount=1..10, x/y on scrollable area, default 0.5/0.5; key=""); '
            '"key" (one of space/enter/escape/up/down/left/right; x=0.5, y=0.5, direction="", amount=0); '
            '"wait" or "ask_user" (x=0, y=0, key="", direction="", amount=0). Write a short Korean "reason".',
            '- Do NOT choose "wait" on a stationary screen with visible popups, dialogue, choices, or buttons. '
            'Use "wait" ONLY during genuine loading or transition animations, and keep a "wait" turn to a single ultra-short message.',
        ]
        if pilot_confirm_choices:
            pilot_lines.append(
                '- Set "needs_confirm": true or "type": "ask_user" for story choices, save/load/delete/overwrite/quit/exit/new game/reset/purchase menus, text input, drags/puzzles, or uncertainty.'
            )
        else:
            pilot_lines.append(
                '- Play autonomously with confidence ("needs_confirm": false for ordinary clicks, menus, closing popups, advancing dialogue, scrolling, or story choices). '
                'Only use "ask_user" or "needs_confirm": true for direct text input, irreversible destructive actions (delete/overwrite/payment/reset/quit game), or being stuck after retries.'
            )
        if clean_pilot_speaker:
            pilot_lines.append(
                f'- "{clean_pilot_speaker}" is currently holding the mouse/controller and leads message 1 and the game action.'
            )
        if norm_cohost_mode == "solo":
            solo_name = f'"{clean_pilot_speaker}"' if clean_pilot_speaker else "the lead speaker"
            pilot_lines.append(
                f"- Solo mode (strictly overrides Active Cast for pilot turns): ONLY {solo_name} may speak. "
                'Output strictly ONE message in "messages" (no co-hosts or other cast members).'
            )
        elif has_cohosts:
            cohost_str = ", ".join(effective_cohosts)
            if explicit_cohosts:
                pilot_lines.append(
                    f"- Co-stream banter (overrides Active Cast for pilot turns): designated co-hosts are {cohost_str}. "
                    "Vary naturally between 1 and 3 short messages per turn (do not force a rigid 1-then-1 pattern every turn); keep unlisted characters quiet unless directly addressed."
                )
            else:
                pilot_lines.append(
                    f"- Co-stream banter: active co-hosts are {cohost_str}. "
                    "Vary naturally between 1 and 3 short messages per turn (lead reacts/acts first, co-hosts chime in when lively or helpful)."
                )
        pilot_lines.append(
            "- Timing: the action executes right after message 1's voice line finishes, so state it as an upcoming move rather than already done."
        )
        if norm_read_mode == "summary":
            pilot_lines.append(
                "- On-screen reading (summary): When new visible text appears, message 1 concisely reads or summarizes the key point in brisk spoken phrasing "
                "(keep it brief so voice playback stays snappy) before reacting. Never guess blurry text or repeat text read last turn."
            )
        elif norm_read_mode == "detailed":
            pilot_lines.append(
                "- On-screen reading (detailed): When new visible text appears, message 1 faithfully reads the important lines "
                "(2 to 4 short sentences allowed; co-hosts stay 1 to 2 short sentences) before reacting. Never guess blurry text or repeat text read last turn."
            )
        if norm_read_mode != "off" and norm_shield != "none":
            pilot_lines.append(
                "- Screen shield is enabled for the viewer: soften or omit graphic gore or disturbing visual descriptions, and focus on reading or summarizing key visible text cleanly."
            )
        dynamic_parts.append("\n".join(pilot_lines))

    dynamic_parts.append(
        "\n\nOutput format:\nRespond ONLY with a single valid JSON object matching this exact schema:\n" + schema_line
    )
    dynamic_tail = "".join(dynamic_parts)

    footer_lines = [
        "\n\n## Final Output & Style Reminder",
        '- Follow each character\'s speech patterns, tone, and honorifics above. Output ONLY valid JSON with plain names in "speaker".',
    ]
    if tts_label:
        if norm_tts_lang == "ja" and norm_output_lang == "ko":
            footer_lines.append(
                '- CRITICAL: Include "tts" in natural spoken Japanese (no Hangul, stickers, emojis, or markdown) and "text" in Korean for every spoken message ("" only for sticker-only).'
            )
        else:
            footer_lines.append(
                f'- CRITICAL: Include "tts" in {tts_label} (no stickers, emojis, or markdown) for every spoken message ("" only for sticker-only).'
            )
    if pilot_enabled:
        footer_lines.append(
            '- CRITICAL (Pilot mode): ALWAYS place the "messages" array BEFORE "action" in the JSON object (for live streaming), '
            'and include top-level "action" with normalized 0.0..1.0 coordinates, "direction", "amount", and a short Korean "reason".'
        )
    footer_block = "\n".join(footer_lines)

    header = "\n".join(header_lines)
    persona_block = _build_persona_block(persona_name, persona_desc)
    memory_block = _build_memory_block(memory_summary)
    stickers_block = _build_stickers_block(stickers, sticker_mode)

    # 창 제목 길이는 한도에서 빼지 않아요. 제목이 바뀔 때마다 카드가 다른 자리에서 잘리면 캐시가 깨져요.
    fixed_tail_len = len(dynamic_tail) - len(title_block) + len(footer_block)
    base_body_cap = max(800, total_cap - fixed_tail_len)
    final_mem = ""
    if memory_block:
        mem_budget = base_body_cap - len(header) - 400
        if len(memory_block) <= mem_budget:
            final_mem = memory_block
        elif mem_budget >= 200:
            final_mem = memory_block[:mem_budget]
    # 기억도 요약할 때마다 길이가 조금씩 달라져서 단계로 끊어 뺍니다. 남는 몫만큼은 한도를 조금 넘을 수 있어요.
    mem_over_step = max(0, len(final_mem) - len(_build_memory_block("x")) + 1) % _MEMORY_BUDGET_STEP
    body_cap = max(800, total_cap - fixed_tail_len - len(final_mem) + mem_over_step)

    if not card:
        if effective_watch_mode == "video":
            companion_role = "watching the video beside the user"
        elif effective_watch_mode == "general":
            companion_role = "viewing the screen beside the user"
        else:
            companion_role = "watching the game beside the player"
        default_block = (
            "\n\n## Companion Profile\n"
            f"- Name: 동행 (a single warm, witty, supportive friend {companion_role}).\n"
            "- Tone: Friendly, natural, conversational, mildly humorous when appropriate, genuinely empathetic during tense or scary moments."
        )
        return (header + persona_block + stickers_block + default_block)[:body_cap] + final_mem + dynamic_tail + footer_block, entry_stats

    sections: list[str] = [header]
    used_len = len(header)
    if persona_block and used_len + len(persona_block) < body_cap - 400:
        sections.append(persona_block)
        used_len += len(persona_block)
    if stickers_block and used_len + len(stickers_block) < body_cap - 400:
        sections.append(stickers_block)
        used_len += len(stickers_block)

    card_name = str(card.get("name") or "동행").strip()
    meta_parts = [f"\n\n## Card Overview: {card_name}"]
    user_label = re.sub(r"\s+", " ", str(persona_name or "")).strip()[:60] or "the user"

    def _fill(raw_text: Any) -> str:
        return fill_name_macros(str(raw_text or "").strip(), card_name, user_label).strip()

    desc = _fill(card.get("description"))
    pers = _fill(card.get("personality"))
    scen = _fill(card.get("scenario"))
    examples = re.sub(r"(?:\s*<START>\s*)+", "\n---\n", _fill(card.get("mes_example")), flags=re.IGNORECASE).strip("- \n")
    # [붙일 제목, 원문, 글자 한도] — 자리가 모자라면 뒤쪽(말투 예시 → 배경 → 성격 → 소개)부터 줄입니다.
    overview: list[list[Any]] = [["", desc, 2200 if is_compact else 16000]]
    overview.append(["Personality:\n", pers, 1000 if is_compact else 6000])
    if not is_compact:
        if effective_watch_mode == "video":
            scen_ctx = "watching a video together with the user"
        elif effective_watch_mode == "general":
            scen_ctx = "viewing a shared screen together with the user"
        else:
            scen_ctx = "watching the player play a PC game together"
        overview.append([f"Background scenario (context only; remember you are currently {scen_ctx}):\n", scen, 6000])
    overview.append(
        ["Speech examples (copy only the voice and wording style, never the events):\n", examples, 900 if is_compact else 6000]
    )

    def _overview_block() -> str:
        lines = [f"\n\n## Card Overview: {card_name}"]
        lines += [title + _compact_entry_text(text, cap) for title, text, cap in overview if text and cap > 0]
        return "\n".join(lines)

    meta_block = _overview_block()
    room = body_cap - used_len
    if len(meta_block) > room:
        if chosen_entries and room > 2000:
            room = int(room * 0.6)  # 고른 항목이 들어갈 자리는 남겨 둡니다.
        for part in reversed(overview):
            over = len(meta_block) - room
            if over <= 0:
                break
            cap = min(part[2], len(part[1])) - over - 20
            part[2] = cap if cap >= 80 else 0
            meta_block = _overview_block()
        meta_block = meta_block[: max(0, room)]
    sections.append(meta_block)
    used_len += len(meta_block)

    if chosen_entries:
        world_entries = [e for e in chosen_entries if e.get("is_world") and not e.get("is_character")]
        other_entries = [e for e in chosen_entries if not e.get("is_character") and not e.get("is_world")]
        ordered = char_entries + world_entries + other_entries

        if active_char_names:
            names_list = ", ".join(active_char_names)
            cast_line = f"\n\n## Active Cast\nYou may speak as (plain names only): {names_list}."
            if used_len + len(cast_line) < body_cap:
                sections.append(cast_line)
                used_len += len(cast_line)

        per_item_default = 2400 if is_compact else 25000

        sections.append("\n\n## Character & Reference Entries")
        used_len += 34
        total_ord = len(ordered)
        for idx, entry in enumerate(ordered):
            eid = str(entry["id"])
            orig_text = _fill(entry.get("content"))
            orig_len = len(orig_text)
            left = body_cap - used_len
            if left < 160:
                entry_stats[eid] = (0, orig_len > 0)
                continue
            is_char = bool(entry.get("is_character"))
            heading_title = clean_speaker_label(entry["title"]) if is_char else entry["title"]
            role_tag = "Character" if is_char else "Reference"
            prefix = f"\n\n### [{role_tag}] {heading_title}\n"
            rem_count = max(1, total_ord - idx)
            share = max(280, max(0, left - 60) // rem_count)
            allowance = min(per_item_default, share, left - len(prefix) - 4)
            if allowance < 120:
                entry_stats[eid] = (0, orig_len > 0)
                continue
            body = _compact_entry_text(orig_text, allowance)
            block = prefix + body
            sections.append(block)
            used_len += len(block)
            truncated = orig_len > allowance
            entry_stats[eid] = (orig_len if not truncated else len(body), truncated)

    return "".join(sections)[:body_cap] + final_mem + dynamic_tail + footer_block, entry_stats


def build_system_prompt(
    card: dict[str, Any] | None,
    selected_entries: list[str] | None,
    prompt_mode: str = "compact",
    output_lang: str = "ko",
    user_note: str = "",
    game_title: str = "",
    persona_name: str = "",
    persona_desc: str = "",
    emoji_mode: str = "auto",
    stickers: list[dict[str, Any]] | None = None,
    sticker_mode: str = "auto",
    memory_summary: str = "",
    tts_enabled: bool = False,
    tts_lang: str = "same",
    pilot_enabled: bool = False,
    pilot_speaker: str = "",
    pilot_confirm_choices: bool = False,
    pilot_cohosts: list[str] | None = None,
    pilot_cohost_mode: str = "auto",
    pilot_read_mode: str = "summary",
    preview_shield: str = "none",
    watch_mode: str = "game",
) -> str:
    """모델에게 전달할 영어 시스템 프롬프트를 생성합니다."""
    prompt, _ = _build_system_prompt_with_stats(
        card=card,
        selected_entries=selected_entries,
        prompt_mode=prompt_mode,
        output_lang=output_lang,
        user_note=user_note,
        game_title=game_title,
        persona_name=persona_name,
        persona_desc=persona_desc,
        emoji_mode=emoji_mode,
        stickers=stickers,
        sticker_mode=sticker_mode,
        memory_summary=memory_summary,
        tts_enabled=tts_enabled,
        tts_lang=tts_lang,
        pilot_enabled=pilot_enabled,
        pilot_speaker=pilot_speaker,
        pilot_confirm_choices=pilot_confirm_choices,
        pilot_cohosts=pilot_cohosts,
        pilot_cohost_mode=pilot_cohost_mode,
        pilot_read_mode=pilot_read_mode,
        preview_shield=preview_shield,
        watch_mode=watch_mode,
    )
    return prompt


def summarize_card_public(
    card: dict[str, Any] | None,
    selected_entries: list[str] | None,
    prompt_mode: str = "compact",
    output_lang: str = "ko",
    user_note: str = "",
    game_title: str = "",
    include_entries: bool = False,
    persona_name: str = "",
    persona_desc: str = "",
    emoji_mode: str = "auto",
    stickers: list[dict[str, Any]] | None = None,
    sticker_mode: str = "auto",
    memory_summary: str = "",
    tts_enabled: bool = False,
    tts_lang: str = "same",
    pilot_enabled: bool = False,
    pilot_speaker: str = "",
    pilot_confirm_choices: bool = False,
    pilot_cohosts: list[str] | None = None,
    pilot_cohost_mode: str = "auto",
    pilot_read_mode: str = "summary",
    preview_shield: str = "none",
    watch_mode: str = "game",
) -> dict[str, Any] | None:
    """API 응답용 카드 요약/상세 딕셔너리."""
    if not card:
        return None
    entries = card.get("entries") or []
    sel = list(selected_entries) if selected_entries is not None else default_selected_entries(card)
    valid_ids = {e["id"] for e in entries}
    sel = [x for x in sel if x in valid_ids]
    prompt, entry_stats = _build_system_prompt_with_stats(
        card,
        sel,
        prompt_mode,
        output_lang,
        user_note,
        game_title,
        persona_name=persona_name,
        persona_desc=persona_desc,
        emoji_mode=emoji_mode,
        stickers=stickers,
        sticker_mode=sticker_mode,
        memory_summary=memory_summary,
        tts_enabled=tts_enabled,
        tts_lang=tts_lang,
        pilot_enabled=pilot_enabled,
        pilot_speaker=pilot_speaker,
        pilot_confirm_choices=pilot_confirm_choices,
        pilot_cohosts=pilot_cohosts,
        pilot_cohost_mode=pilot_cohost_mode,
        pilot_read_mode=pilot_read_mode,
        preview_shield=preview_shield,
        watch_mode=watch_mode,
    )
    truncated_count = sum(1 for _, (_, tr) in entry_stats.items() if tr)
    desc = str(card.get("description") or "")
    warning = str(card.get("warning") or "")
    if not warning and not entries and not desc.strip():
        warning = _EMPTY_CARD_WARNING
    out: dict[str, Any] = {
        "name": card.get("name", ""),
        "filename": card.get("filename", ""),
        "path": card.get("path", ""),
        "source": card.get("source", "file"),
        "spec": card.get("spec", ""),
        "format": card.get("format", ""),
        "warning": warning,
        "description_preview": (desc[:240] + "...") if len(desc) > 240 else desc,
        "char_count": sum(1 for e in entries if e.get("is_character")),
        "world_count": sum(1 for e in entries if e.get("is_world")),
        "total_entries": len(entries),
        "selected_entries": sel,
        "selected_count": len(sel),
        "prompt_chars": len(prompt),
        "prompt_mode": prompt_mode,
        "truncated_count": truncated_count,
    }
    if include_entries:
        sel_set = set(sel)
        entry_rows: list[dict[str, Any]] = []
        for e in entries:
            eid = str(e["id"])
            clean_t = clean_speaker_label(e["title"])
            inc_chars, is_trunc = entry_stats.get(eid, (0, False)) if eid in sel_set else (0, False)
            entry_rows.append(
                {
                    "id": e["id"],
                    "title": e["title"],
                    "display_name": clean_t,
                    "clean_title": clean_t,
                    "is_character": bool(e["is_character"]),
                    "is_world": bool(e["is_world"]),
                    "enabled": bool(e["enabled"]),
                    "chars": int(e["chars"]),
                    "included_chars": int(inc_chars),
                    "truncated": bool(is_trunc),
                    "preview": (e["content"][:160] + "...") if len(e["content"]) > 160 else e["content"],
                }
            )
        out["entries"] = entry_rows
    return out
