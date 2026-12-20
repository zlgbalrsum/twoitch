"""게임별 대화방 세션 영속 저장소 (공유 폴더 외부 data_dir/sessions 사용)."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import stat
import threading
from typing import Any
import uuid

SESSION_ID_RE = re.compile(r"^s_[a-f0-9]{10}$")
MAX_SESSIONS = 100
MAX_TITLE_LEN = 60
MAX_GAME_TITLE_LEN = 120
MAX_SOURCE_PROCESS_LEN = 120
VALID_SOURCE_MODES = {"", "game", "video", "general"}
MAX_AUTHOR_NOTE_CHARS = 3000
MAX_MEMORY_CHARS = 6000
MAX_SESSION_MESSAGES = 400
_CTRL_RE = re.compile(r"[\r\n\t\x00-\x1f\x7f]+")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def is_valid_session_id(sid: Any) -> bool:
    return isinstance(sid, str) and bool(SESSION_ID_RE.fullmatch(sid))


def _sanitize_title(title: Any, default: str = "새 대화") -> str:
    cleaned = _CTRL_RE.sub(" ", str(title if title is not None else "")).strip()[:MAX_TITLE_LEN]
    return cleaned or default


def _sanitize_game_title(title: Any) -> str:
    return _CTRL_RE.sub(" ", str(title if title is not None else "")).strip()[:MAX_GAME_TITLE_LEN]


def _sanitize_source_mode(mode: Any) -> str:
    val = str(mode if mode is not None else "").strip().lower()
    return val if val in VALID_SOURCE_MODES else ""


def _sanitize_source_process(proc: Any) -> str:
    return _CTRL_RE.sub(" ", str(proc if proc is not None else "")).strip()[:MAX_SOURCE_PROCESS_LEN]


def _sanitize_author_note(raw: Any) -> str:
    return str(raw if raw is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip()[:MAX_AUTHOR_NOTE_CHARS]


def _sanitize_messages(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    out = [copy.deepcopy(m) for m in raw if isinstance(m, dict)]
    if len(out) > MAX_SESSION_MESSAGES:
        out = out[-MAX_SESSION_MESSAGES:]
    return out


def _is_link_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    try:
        st = os.lstat(path)
        if stat.S_ISLNK(st.st_mode):
            return True
        attrs = getattr(st, "st_file_attributes", 0)
        if attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400):
            return True
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def _sanitize_memory(raw: Any) -> str:
    return str(raw if raw is not None else "").replace("\r\n", "\n").replace("\r", "\n").strip()[:MAX_MEMORY_CHARS]


def _parse_summarized_count(raw: Any) -> int:
    if isinstance(raw, bool):
        return 0
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _make_summary(data: dict[str, Any]) -> dict[str, Any]:
    msgs = data.get("messages")
    msg_count = len(msgs) if isinstance(msgs, list) else max(0, int(data.get("message_count") or 0))
    return {
        "id": str(data["id"]),
        "title": _sanitize_title(data.get("title"), "새 대화"),
        "game_title": _sanitize_game_title(data.get("game_title")),
        "source_mode": _sanitize_source_mode(data.get("source_mode")),
        "source_process": _sanitize_source_process(data.get("source_process")),
        "author_note": _sanitize_author_note(data.get("author_note")),
        "message_count": msg_count,
        "updated_at": str(data.get("updated_at") or _now_iso()),
    }


class SessionStore:
    """data_dir/sessions 아래에 index.json과 {sid}.json을 원자적으로 관리합니다."""

    def __init__(self, data_dir: Path | str) -> None:
        self._dir = Path(data_dir) / "sessions"
        self._index_path = self._dir / "index.json"
        self._lock = threading.RLock()
        self._dir.mkdir(parents=True, exist_ok=True)

    @property
    def dir(self) -> Path:
        return self._dir

    def _session_path(self, sid: str) -> Path:
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        base = self._dir.resolve()
        raw_cand = base / f"{norm}.json"
        if _is_link_or_junction(raw_cand):
            raise ValueError("심볼릭 링크 세션 파일은 허용되지 않습니다.")
        cand = raw_cand.resolve()
        if cand.parent != base:
            raise ValueError("올바르지 않은 세션 경로입니다.")
        return cand

    def _backup_corrupt_index_locked(self) -> None:
        try:
            if not self._index_path.is_file() or self._index_path.stat().st_size <= 0:
                return
        except OSError:
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        cand = self._index_path.with_name(f"index.json.corrupt.{stamp}.bak")
        seq = 1
        while cand.exists() and seq < 1000:
            cand = self._index_path.with_name(f"index.json.corrupt.{stamp}.{seq}.bak")
            seq += 1
        try:
            shutil.copy2(self._index_path, cand)
        except OSError:
            pass

    def _rebuild_index_from_files_locked(self) -> list[dict[str, Any]]:
        base = self._dir.resolve()
        recovered: list[dict[str, Any]] = []
        seen: set[str] = set()
        try:
            paths = sorted(base.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            return []
        for p in paths:
            if p.suffix.lower() != ".json":
                continue
            sid = p.stem.lower()
            if not SESSION_ID_RE.fullmatch(sid) or sid in seen:
                continue
            try:
                if p.is_symlink() or not p.is_file() or p.resolve().parent != base:
                    continue
                raw = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(raw, dict):
                continue
            seen.add(sid)
            msgs = raw.get("messages")
            if isinstance(msgs, list):
                msg_count = sum(1 for m in msgs if isinstance(m, dict))
            else:
                try:
                    msg_count = max(0, int(raw.get("message_count") or 0))
                except (TypeError, ValueError):
                    msg_count = 0
            recovered.append(
                {
                    "id": sid,
                    "title": _sanitize_title(raw.get("title"), "새 대화"),
                    "game_title": _sanitize_game_title(raw.get("game_title")),
                    "source_mode": _sanitize_source_mode(raw.get("source_mode")),
                    "source_process": _sanitize_source_process(raw.get("source_process")),
                    "author_note": _sanitize_author_note(raw.get("author_note")),
                    "message_count": min(MAX_SESSION_MESSAGES, msg_count),
                    "updated_at": str(raw.get("updated_at") or ""),
                }
            )
        recovered.sort(key=lambda x: x["updated_at"], reverse=True)
        recovered = recovered[:MAX_SESSIONS]
        try:
            self._write_index_locked(recovered)
        except OSError:
            pass
        return recovered

    def _read_index_locked(self) -> list[dict[str, Any]]:
        if not self._index_path.is_file():
            return []
        try:
            raw = json.loads(self._index_path.read_text(encoding="utf-8"))
        except Exception:
            self._backup_corrupt_index_locked()
            return self._rebuild_index_from_files_locked()
        items = raw.get("sessions") if isinstance(raw, dict) else None
        if not isinstance(items, list):
            self._backup_corrupt_index_locked()
            return self._rebuild_index_from_files_locked()
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("id") or "").strip().lower()
            if not SESSION_ID_RE.fullmatch(sid) or sid in seen:
                continue
            seen.add(sid)
            try:
                cnt = max(0, int(item.get("message_count") or 0))
            except (TypeError, ValueError):
                cnt = 0
            out.append(
                {
                    "id": sid,
                    "title": _sanitize_title(item.get("title"), "새 대화"),
                    "game_title": _sanitize_game_title(item.get("game_title")),
                    "source_mode": _sanitize_source_mode(item.get("source_mode")),
                    "source_process": _sanitize_source_process(item.get("source_process")),
                    "author_note": _sanitize_author_note(item.get("author_note")),
                    "message_count": cnt,
                    "updated_at": str(item.get("updated_at") or ""),
                }
            )
        out.sort(key=lambda x: x["updated_at"], reverse=True)
        return out[:MAX_SESSIONS]

    def _write_index_locked(self, entries: list[dict[str, Any]]) -> None:
        ordered = sorted(entries, key=lambda x: str(x.get("updated_at") or ""), reverse=True)[:MAX_SESSIONS]
        _atomic_write_json(self._index_path, {"sessions": ordered})

    def _upsert_index_locked(self, summary: dict[str, Any]) -> None:
        entries = [e for e in self._read_index_locked() if e["id"] != summary["id"]]
        entries.insert(0, dict(summary))
        self._write_index_locked(entries)

    def list_sessions(self) -> list[dict[str, Any]]:
        """저장된 대화방 요약 목록을 최신순으로 반환합니다."""
        with self._lock:
            return copy.deepcopy(self._read_index_locked())

    def create_session(
        self,
        title: str = "새 대화",
        game_title: str = "",
        source_mode: str = "",
        source_process: str = "",
        author_note: str = "",
    ) -> dict[str, Any]:
        """새 대화방 세션을 생성하고 저장합니다 (최대 100개)."""
        with self._lock:
            entries = self._read_index_locked()
            if len(entries) >= MAX_SESSIONS:
                raise ValueError(f"대화방은 최대 {MAX_SESSIONS}개까지 만들 수 있어요.")
            existing_ids = {e["id"] for e in entries}
            sid = ""
            for _ in range(32):
                cand = f"s_{uuid.uuid4().hex[:10]}"
                if cand not in existing_ids and not (self._dir / f"{cand}.json").exists():
                    sid = cand
                    break
            if not sid:
                raise RuntimeError("새 세션 ID를 생성하지 못했어요.")
            data = {
                "id": sid,
                "title": _sanitize_title(title, "새 대화"),
                "game_title": _sanitize_game_title(game_title),
                "source_mode": _sanitize_source_mode(source_mode),
                "source_process": _sanitize_source_process(source_process),
                "author_note": _sanitize_author_note(author_note),
                "messages": [],
                "memory_summary": "",
                "summarized_count": 0,
                "updated_at": _now_iso(),
            }
            _atomic_write_json(self._session_path(sid), data)
            self._upsert_index_locked(_make_summary(data))
            return copy.deepcopy(data)

    def duplicate_session(self, sid: str, title_suffix: str = " (복사)") -> dict[str, Any] | None:
        """기존 대화방 세션을 새 ID로 복제해 원자적으로 저장합니다 (원본 미존재 시 None)."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            return None
        raw_suffix = _CTRL_RE.sub(" ", str(title_suffix if title_suffix is not None else ""))
        suffix = raw_suffix[: max(0, MAX_TITLE_LEN // 2)]
        with self._lock:
            orig = self.load_session(norm)
            if orig is None:
                return None
            entries = self._read_index_locked()
            if len(entries) >= MAX_SESSIONS:
                raise ValueError(f"대화방은 최대 {MAX_SESSIONS}개까지 만들 수 있어요.")
            existing_ids = {e["id"] for e in entries}
            existing_ids.add(norm)
            new_sid = ""
            for _ in range(32):
                cand = f"s_{uuid.uuid4().hex[:10]}"
                if cand not in existing_ids and not (self._dir / f"{cand}.json").exists():
                    new_sid = cand
                    break
            if not new_sid:
                raise RuntimeError("새 세션 ID를 생성하지 못했어요.")
            base_title = _sanitize_title(orig.get("title"), "새 대화")
            max_base = max(1, MAX_TITLE_LEN - len(suffix))
            new_title = _sanitize_title(base_title[:max_base].rstrip() + suffix, "새 대화")
            raw_sum_cnt = orig.get("summarized_count")
            try:
                sum_cnt = 0 if isinstance(raw_sum_cnt, bool) else max(0, int(raw_sum_cnt or 0))
            except (TypeError, ValueError):
                sum_cnt = 0
            data = {
                "id": new_sid,
                "title": new_title,
                "game_title": _sanitize_game_title(orig.get("game_title")),
                "source_mode": _sanitize_source_mode(orig.get("source_mode")),
                "source_process": _sanitize_source_process(orig.get("source_process")),
                "author_note": _sanitize_author_note(orig.get("author_note")),
                "messages": _sanitize_messages(orig.get("messages")),
                "memory_summary": _sanitize_memory(orig.get("memory_summary")),
                "summarized_count": sum_cnt,
                "updated_at": _now_iso(),
            }
            _atomic_write_json(self._session_path(new_sid), data)
            self._upsert_index_locked(_make_summary(data))
            return copy.deepcopy(data)

    def load_session(self, sid: str) -> dict[str, Any] | None:
        """지정 ID의 세션 전체 데이터를 읽습니다. 없거나 손상되면 None을 반환합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            return None
        with self._lock:
            try:
                path = self._session_path(norm)
            except ValueError:
                return None
            if not path.is_file():
                return None
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return None
            if not isinstance(raw, dict):
                return None
            sum_cnt = _parse_summarized_count(raw.get("summarized_count"))
            return {
                "id": norm,
                "title": _sanitize_title(raw.get("title"), "새 대화"),
                "game_title": _sanitize_game_title(raw.get("game_title")),
                "source_mode": _sanitize_source_mode(raw.get("source_mode")),
                "source_process": _sanitize_source_process(raw.get("source_process")),
                "author_note": _sanitize_author_note(raw.get("author_note")),
                "messages": _sanitize_messages(raw.get("messages")),
                "memory_summary": _sanitize_memory(raw.get("memory_summary")),
                "summarized_count": sum_cnt,
                "updated_at": str(raw.get("updated_at") or _now_iso()),
            }

    def save_session(self, data: dict[str, Any]) -> dict[str, Any]:
        """세션 전체 데이터를 원자적으로 저장하고 index.json을 갱신합니다."""
        if not isinstance(data, dict):
            raise ValueError("세션 데이터는 객체여야 합니다.")
        sid = str(data.get("id") or "").strip().lower()
        path = self._session_path(sid)
        sum_cnt = _parse_summarized_count(data.get("summarized_count"))
        with self._lock:
            has_sm = "source_mode" in data
            has_sp = "source_process" in data
            has_an = "author_note" in data
            prev_sm = ""
            prev_sp = ""
            prev_an = ""
            if not (has_sm and has_sp and has_an):
                existing = self.load_session(sid)
                if existing is not None:
                    prev_sm = existing.get("source_mode", "")
                    prev_sp = existing.get("source_process", "")
                    prev_an = existing.get("author_note", "")
            payload = {
                "id": sid,
                "title": _sanitize_title(data.get("title"), "새 대화"),
                "game_title": _sanitize_game_title(data.get("game_title")),
                "source_mode": _sanitize_source_mode(data.get("source_mode")) if has_sm else prev_sm,
                "source_process": _sanitize_source_process(data.get("source_process")) if has_sp else prev_sp,
                "author_note": _sanitize_author_note(data.get("author_note")) if has_an else prev_an,
                "messages": _sanitize_messages(data.get("messages")),
                "memory_summary": _sanitize_memory(data.get("memory_summary")),
                "summarized_count": sum_cnt,
                "updated_at": _now_iso(),
            }
            _atomic_write_json(path, payload)
            self._upsert_index_locked(_make_summary(payload))
            return copy.deepcopy(payload)

    def update_session_source(self, sid: str, source_mode: str = "", source_process: str = "") -> dict[str, Any] | None:
        """세션의 최초/현재 출처 모드와 프로세스 메타데이터를 갱신합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        sm = _sanitize_source_mode(source_mode)
        sp = _sanitize_source_process(source_process)
        with self._lock:
            data = self.load_session(norm)
            if data is None:
                return None
            if data.get("source_mode", "") == sm and data.get("source_process", "") == sp:
                return _make_summary(data)
            data["source_mode"] = sm
            data["source_process"] = sp
            saved = self.save_session(data)
            return _make_summary(saved)

    def update_session_author_note(self, sid: str, note: Any) -> dict[str, Any] | None:
        """세션 전용 작가 노트·상황 메모를 갱신합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        cleaned = _sanitize_author_note(note)
        with self._lock:
            data = self.load_session(norm)
            if data is None:
                return None
            if data.get("author_note", "") == cleaned:
                return _make_summary(data)
            data["author_note"] = cleaned
            saved = self.save_session(data)
            return _make_summary(saved)

    def rename_session(self, sid: str, title: str) -> dict[str, Any]:
        """대화방 이름을 변경합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        cleaned = _CTRL_RE.sub(" ", str(title if title is not None else "")).strip()[:MAX_TITLE_LEN]
        if not cleaned:
            raise ValueError("대화방 이름을 입력해 주세요.")
        with self._lock:
            data = self.load_session(norm)
            if data is None:
                raise FileNotFoundError("해당 대화방을 찾을 수 없어요.")
            data["title"] = cleaned
            saved = self.save_session(data)
            return _make_summary(saved)

    def delete_session(self, sid: str) -> bool:
        """세션을 index.json에서 제거하고 sessions 폴더 내부 JSON 파일을 안전하게 삭제합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        with self._lock:
            entries = self._read_index_locked()
            kept = [e for e in entries if e["id"] != norm]
            removed_index = len(kept) != len(entries)
            if removed_index:
                self._write_index_locked(kept)
            base = self._dir.resolve()
            raw_path = base / f"{norm}.json"
            removed_file = False
            if not _is_link_or_junction(raw_path):
                path = raw_path.resolve()
                if path.parent == base and path.is_file():
                    path.unlink(missing_ok=True)
                    removed_file = True
            return removed_index or removed_file
