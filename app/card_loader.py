"""SillyTavern PNG(V2/V3) · JSON · TXT/MD 캐릭터 카드 로더 및 시스템 프롬프트 빌더."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import re
import struct
from typing import Any

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SUPPORTED_CARD_EXTS = {".png", ".json", ".txt", ".md"}
MAX_CARD_BYTES = 30 * 1024 * 1024
_EMPTY_CARD_WARNING = "읽어 들인 캐릭터 설명이나 항목이 없습니다. 파일 형식을 확인해 주세요."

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


def _b64_decode_utf8(data: bytes) -> str:
    cleaned = re.sub(rb"\s+", b"", data)
    pad = (-len(cleaned)) % 4
    if pad:
        cleaned += b"=" * pad
    raw = base64.b64decode(cleaned)
    return raw.decode("utf-8")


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
        elif ctype == b"iTXt" and b"\x00" in data:
            parts = data.split(b"\x00", 2)
            if len(parts) == 3:
                kw = parts[0].decode("latin1", errors="ignore").strip().lower()
                if kw in ("ccv3", "chara") and kw not in found and len(parts[1]) == 0:
                    # iTXt: keyword\0compression_flag(1)compression_method(1)lang\0translated\0text
                    rest = data[len(parts[0]) + 1 :]
                    if len(rest) >= 4 and rest[0] == 0:
                        tail = rest[2:].split(b"\x00", 2)
                        if len(tail) == 3:
                            try:
                                found[kw] = _b64_decode_utf8(tail[2])
                            except Exception:
                                pass
        elif ctype == b"IEND":
            break

    for key in ("ccv3", "chara"):
        if key in found:
            obj = json.loads(found[key])
            if isinstance(obj, dict):
                return obj, key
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
        if eid in seen_ids:
            eid = f"{eid}_{idx}"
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
        except (TypeError, ValueError):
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
        obj = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(obj, dict):
            raise ValueError("JSON 카드는 객체 형식이어야 합니다.")
        card = _normalize_st_card(obj, fallback_name, "json")
    else:
        text = raw.decode("utf-8-sig").replace("\r\n", "\n").strip()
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
        "(either standalone as its own message or at the end of a short line). Never invent sticker IDs not listed below.",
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
    clean_pilot_speaker = re.sub(r"[\r\n]+", " ", str(pilot_speaker or "")).strip()[:60]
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
            ch_name = re.sub(r"[\r\n]+", " ", raw_ch).strip()[:60]
            if ch_name and ch_name != clean_pilot_speaker and ch_name not in seen_cohosts:
                seen_cohosts.add(ch_name)
                clean_cohosts.append(ch_name)
                if len(clean_cohosts) >= 20:
                    break
    explicit_cohosts = bool(clean_cohosts)
    effective_cohosts = clean_cohosts if explicit_cohosts else [n for n in active_char_names if n != clean_pilot_speaker]
    has_cohosts = bool(effective_cohosts) if (clean_pilot_speaker or explicit_cohosts) else (len(effective_cohosts) >= 2)

    if pilot_enabled:
        action_schema = (
            '{"type": "click|double_click|right_click|scroll|key|wait|ask_user", '
            '"x": 0.5, "y": 0.8, "key": "", "direction": "", "amount": 0, '
            '"reason": "short Korean reason", "needs_confirm": false}'
        )
        if has_cohosts:
            lead_label = clean_pilot_speaker or speaker_hint
            cohost_label = effective_cohosts[0]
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
                msg_cohost = (
                    f'{{"speaker": "{cohost_label}", "text": "1-2 short witty banter/reaction sentences", '
                    f'"tts": "same line written in {tts_label} for voice playback"}}'
                )
            else:
                msg_lead = f'{{"speaker": "{lead_label}", "text": "{lead_text_hint}"}}'
                msg_cohost = f'{{"speaker": "{cohost_label}", "text": "1-2 short witty banter/reaction sentences"}}'
            schema_line = f'{{"messages": [{msg_lead}, {msg_cohost}], "action": {action_schema}}}'
        else:
            schema_line = f'{{"messages": [{msg_item_schema}], "action": {action_schema}}}'
    else:
        schema_line = f'{{"messages": [{msg_item_schema}]}}'

    watch_ctx = "watching" if effective_watch_mode != "game" else "playing"
    length_rule = (
        "- Keep banter snappy, lively, and easy to glance at while playing: output 2 to 3 short messages per turn when co-hosts are present (1 to 3 otherwise). "
        "The lead streamer's first message may use 2 to 4 short natural sentences to faithfully read important on-screen text; co-hosts stay 1 to 2 short natural sentences per message."
        if (pilot_enabled and norm_read_mode == "detailed")
        else f"- Keep banter snappy, lively, and easy to glance at while {watch_ctx}: output 1 to 3 short messages per turn (1 to 2 short natural sentences per message)."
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
        "- If multiple characters are active, let the 1 to 3 most fitting characters chime in and bounce off each other briefly. When the player addresses one character directly, let that character answer first.",
        '- In the "speaker" field, write ONLY the plain character name (no bracket tags or emoji prefixes like [tag]).',
        emoji_instruction,
        f"- {lang_instruction}",
    ]
    if tts_label:
        if norm_tts_lang == "ja" and output_lang == "ko":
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
    if pilot_enabled:
        header_lines.extend(
            [
                "Pilot mode (game control) rules:",
                '- REQUIRED top-level "action" object: choose exactly ONE safe next action for the single-player game screenshot.',
                '- Allowed "type" values: "click", "double_click", "right_click", "scroll", "key", "wait", "ask_user".',
                '- For "click"/"double_click"/"right_click", provide normalized "x" and "y" in 0.0..1.0 (0.0 is left/top, 1.0 is right/bottom, matching the 4-edge tick labels and intersection crosshairs when visible). Set "key": "", "direction": "", "amount": 0.',
                '- For "scroll", set "direction" to "up" or "down", "amount" to an integer 1..10 (default 3), and "x"/"y" in 0.0..1.0 pointing at the scrollable area (default 0.5, 0.5). Set "key": "".',
                '- For "key", provide ONE key from: "space", "enter", "escape", "up", "down", "left", "right" (no modifier combos or typed text). Set "x": 0.5, "y": 0.5, "direction": "", "amount": 0.',
                '- For "wait" or "ask_user", set "x": 0, "y": 0, "key": "", "direction": "", "amount": 0.',
                '- Write a concise Korean explanation in "reason" (what button/area is targeted and why).',
            ]
        )
        if pilot_confirm_choices:
            header_lines.append(
                '- You MUST set "needs_confirm": true or "type": "ask_user" for story choices, save/load/delete/overwrite/quit/exit/new game/reset/purchase menus, text input fields, dragging or complex puzzles, or whenever you are uncertain.'
            )
        else:
            header_lines.append(
                "- You are playing and streaming live autonomously with confidence. Do NOT ask the user for permission on ordinary clicks, menus, closing popups, advancing dialogue, scrolling, or story choices. "
                'Only use "ask_user" (or "needs_confirm": true) if direct text input is required, a truly irreversible destructive action (delete/overwrite/payment/reset/quit game) appears, or you are stuck after multiple retries. '
                "Speak like an engaging, proactive streamer — never passively waiting for 'OK'. Set \"needs_confirm\": false for normal moves."
            )
        if clean_pilot_speaker:
            header_lines.append(
                f'- "{clean_pilot_speaker}" is currently holding the mouse/controller and MUST lead the first message and decide the game action.'
            )
        if has_cohosts:
            cohost_str = ", ".join(effective_cohosts)
            if explicit_cohosts:
                header_lines.append(
                    f"- Co-stream banter: The designated co-hosts joining the stream are: {cohost_str}. "
                    "Output 2 to 3 messages EVERY turn whenever natural: message 1 is the lead streamer (reading any new text, reacting, and announcing the action), "
                    "and messages 2 to 3 are from these co-hosts reacting, teasing, agreeing, or giving quick tips. Keep other unlisted characters quiet unless directly addressed."
                )
            else:
                header_lines.append(
                    f"- Co-stream banter: Other active cast members joining the stream are: {cohost_str}. "
                    "Output 2 to 3 messages EVERY turn whenever natural: message 1 is the lead streamer (reading any new text, reacting, and announcing the action), "
                    "and messages 2 to 3 are from 1 to 2 co-hosts bouncing off the lead's reaction and action."
                )
        if norm_read_mode == "summary":
            header_lines.append(
                "- On-screen reading (summary): When new visible dialogue, narration, forum post, document, popup, or choice text appears that was NOT already read in the previous turn, "
                "the lead streamer (message 1) MUST naturally read aloud or summarize the key/important sentence(s) in their own voice so viewers who cannot see the screen can follow along, before reacting and advancing. "
                "Do NOT silently skip past new text. NEVER invent or guess blurry or illegible text (briefly say if it is too small/blurry). Do NOT repeat the exact same text already read in the previous turn."
            )
        elif norm_read_mode == "detailed":
            header_lines.append(
                "- On-screen reading (detailed): When new visible dialogue, narration, forum post, document, popup, or choice text appears that was NOT already read in the previous turn, "
                "the lead streamer (message 1) MUST quote and read the important lines more faithfully in their own voice (2 to 4 short sentences allowed for message 1; co-hosts stay 1 to 2 short sentences), before reacting and advancing. "
                "Do NOT silently skip past new text. NEVER invent or guess blurry or illegible text (briefly say if it is too small/blurry). Do NOT repeat the exact same text already read in the previous turn."
            )
        if norm_read_mode != "off" and norm_shield != "none":
            header_lines.append(
                "- Screen shield is enabled for the viewer: soften or omit graphic gore or disturbing visual descriptions, and focus on reading or summarizing the key visible text cleanly."
            )
    header_lines.extend(
        [
            "Output format:",
            "Respond ONLY with a single valid JSON object matching this exact schema:",
            schema_line,
        ]
    )

    safe_game_title = re.sub(r"[\r\n]+", " ", str(game_title or "")).strip()[:200]
    if safe_game_title:
        title_label = "Current game window title" if effective_watch_mode == "game" else "Current window title"
        header_lines.append(f"{title_label}: {safe_game_title}")
    if user_note and user_note.strip():
        header_lines.append(f"Player preference note (follow this closely): {user_note.strip()}")

    footer_lines = [
        "\n\n## Final Output & Style Reminder",
        "- Faithfully follow each selected character's speech patterns, tone, honorifics, and world/reference rules above (including sections such as SPEECH PATTERNS or speech correction notes).",
        '- Output ONLY valid JSON matching the schema. Use ONLY the plain character name in "speaker" (no bracket tags or emoji prefixes).',
    ]
    if tts_label:
        if norm_tts_lang == "ja" and output_lang == "ko":
            footer_lines.append(
                '- CRITICAL: Every message object MUST include a "tts" field in natural spoken Japanese (日本語) '
                'matching the character\'s voice — NO Hangul in "tts", and keep "text" in Korean. '
                '(Only set "tts": "" for strictly sticker-only messages.)'
            )
        else:
            footer_lines.append(
                f'- CRITICAL: Every message object MUST include a "tts" field in {tts_label} '
                "matching the character's spoken voice (no stickers, emojis, parenthetical stage directions, or markdown). "
                '(Only set "tts": "" for strictly sticker-only messages.)'
            )
    if pilot_enabled:
        lead_note = f' "{clean_pilot_speaker}" leads the first line and action.' if clean_pilot_speaker else ""
        cohost_note = " Include 1-2 co-host reactions (2-3 messages total)." if has_cohosts else ""
        read_note = (
            " Read/summarize any new on-screen text in message 1 without inventing blurry text."
            if norm_read_mode == "summary"
            else (
                " Faithfully read important new on-screen text in message 1 (2-4 short sentences ok) without inventing blurry text."
                if norm_read_mode == "detailed"
                else ""
            )
        )
        if pilot_confirm_choices:
            footer_lines.append(
                '- CRITICAL (Pilot mode): Include the top-level "action" object with normalized 0.0..1.0 coordinates '
                'and a short Korean "reason". Always set "needs_confirm": true or "type": "ask_user" for choices, '
                f'save/load/delete/quit/new game/purchase menus, text input, drags/puzzles, or uncertainty.{lead_note}{cohost_note}{read_note}'
            )
        else:
            footer_lines.append(
                '- CRITICAL (Pilot mode): Include the top-level "action" object with normalized 0.0..1.0 coordinates '
                '(including "direction" and "amount", using "scroll"/"double_click" when helpful) and a short Korean "reason". '
                'Play autonomously with "needs_confirm": false — only use "ask_user" or "needs_confirm": true for direct text input, '
                f'irreversible destructive actions (delete/overwrite/payment/reset/quit game), or being stuck after retries.{lead_note}{cohost_note}{read_note}'
            )
    footer_block = "\n".join(footer_lines)
    body_cap = max(800, total_cap - len(footer_block))

    header = "\n".join(header_lines)
    persona_block = _build_persona_block(persona_name, persona_desc)
    memory_block = _build_memory_block(memory_summary)
    stickers_block = _build_stickers_block(stickers, sticker_mode)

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
        return (header + persona_block + memory_block + stickers_block + default_block)[:body_cap] + footer_block, entry_stats

    sections: list[str] = [header]
    used_len = len(header)
    if persona_block and used_len + len(persona_block) < body_cap - 400:
        sections.append(persona_block)
        used_len += len(persona_block)
    if memory_block:
        mem_budget = body_cap - used_len - 400
        if len(memory_block) < mem_budget:
            sections.append(memory_block)
            used_len += len(memory_block)
        elif mem_budget >= 200:
            clipped_mem = memory_block[:mem_budget]
            sections.append(clipped_mem)
            used_len += len(clipped_mem)
    if stickers_block and used_len + len(stickers_block) < body_cap - 400:
        sections.append(stickers_block)
        used_len += len(stickers_block)

    card_name = str(card.get("name") or "동행").strip()
    meta_parts = [f"\n\n## Card Overview: {card_name}"]
    desc = str(card.get("description") or "").strip()
    pers = str(card.get("personality") or "").strip()
    scen = str(card.get("scenario") or "").strip()
    base_budget = 2200 if is_compact else 16000
    if desc:
        meta_parts.append(_compact_entry_text(desc, base_budget))
    if pers:
        meta_parts.append("Personality:\n" + _compact_entry_text(pers, 1000 if is_compact else 6000))
    if scen and not is_compact:
        if effective_watch_mode == "video":
            scen_ctx = "watching a video together with the user"
        elif effective_watch_mode == "general":
            scen_ctx = "viewing a shared screen together with the user"
        else:
            scen_ctx = "watching the player play a PC game together"
        meta_parts.append(f"Background scenario (context only; remember you are currently {scen_ctx}):\n" + _compact_entry_text(scen, 6000))

    meta_block = "\n".join(meta_parts)
    if used_len + len(meta_block) <= body_cap:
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
        used_len += 32
        total_ord = len(ordered)
        for idx, entry in enumerate(ordered):
            eid = str(entry["id"])
            orig_text = str(entry.get("content") or "").strip()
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

    return "".join(sections)[:body_cap] + footer_block, entry_stats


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
