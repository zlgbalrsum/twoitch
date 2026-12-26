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
import time
from typing import Any
import uuid

from .storage import atomic_write_json, replace_with_retry, unlink_with_retry

SESSION_ID_RE = re.compile(r"^s_[a-f0-9]{10}$")
MAX_SESSIONS = 100
MAX_TITLE_LEN = 60
MAX_GAME_TITLE_LEN = 120
MAX_SOURCE_PROCESS_LEN = 120
VALID_SOURCE_MODES = {"", "game", "video", "general"}
MAX_AUTHOR_NOTE_CHARS = 3000
MAX_MEMORY_CHARS = 6000
MAX_TRASH_FILES = 50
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
    # 개수로 자르지 않아요. 보관 파일로 옮기지 못한 오래된 대화도 옮길 때까지 방 파일에 있어야 해요.
    out = [m for m in raw if isinstance(m, dict)]
    # 메시지는 대부분 단순 값뿐이라 얕은 복사로 충분하고, 중첩 값이 있을 때만 깊은 복사합니다.
    return [
        copy.deepcopy(m) if any(isinstance(v, (dict, list)) for v in m.values()) else dict(m)
        for m in out
    ]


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


def _atomic_write_json(path: Path, data: Any, *, durable: bool = True) -> None:
    # 들여쓰기를 넣으면 순수 파이썬 인코더로 떨어져 몇 배 느려지므로 한 줄로 씁니다 (대사마다 저장).
    atomic_write_json(path, data, indent=None, durable=durable)


def _read_json(path: Path) -> Any:
    """JSON을 읽습니다. 다른 프로그램이 잠깐 잡고 있으면(공유 위반) 짧게 다시 시도합니다."""
    for delay in (0.03, 0.08, 0.2, None):
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            raise
        except OSError:
            if delay is None:
                raise
            time.sleep(delay)


def _count_ua(msgs: list[Any]) -> int:
    return sum(1 for m in msgs if isinstance(m, dict) and m.get("role") in ("user", "assistant"))


def _adjust_summarized_count(raw_msgs: Any, kept: list[dict[str, Any]], count: int) -> int:
    """오래된 메시지를 잘라 냈으면 요약 완료 개수도 잘린 만큼 줄여 요약 누락을 막습니다."""
    if not isinstance(raw_msgs, list):
        return count
    dropped = max(0, _count_ua(raw_msgs) - _count_ua(kept))
    return max(0, count - dropped)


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
        self._index_partial = False
        self._index_retry = False
        self._check_summaries = self._index_path.is_file()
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

    def _rebuild_index_from_files_locked(self, *, write: bool = True) -> list[dict[str, Any]]:
        base = self._dir.resolve()
        recovered: list[dict[str, Any]] = []
        seen: set[str] = set()
        try:
            paths = sorted(base.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            self._index_partial = True
            return []
        for p in paths:
            if p.suffix.lower() != ".json":
                continue
            sid = p.stem.lower()
            if not SESSION_ID_RE.fullmatch(sid) or sid in seen:
                continue
            try:
                if p.is_symlink() or not stat.S_ISREG(p.stat().st_mode) or p.resolve().parent != base:
                    continue
                raw = _read_json(p)
            except OSError:
                self._index_partial = True
                continue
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
                    "message_count": msg_count,
                    "updated_at": str(raw.get("updated_at") or ""),
                }
            )
        recovered.sort(key=lambda x: x["updated_at"], reverse=True)
        recovered = recovered[:MAX_SESSIONS]
        if write and not self._index_partial and (recovered or self._index_retry):
            try:
                self._write_index_locked(recovered)
            except OSError:
                self._index_retry = True
        return recovered

    def _read_index_locked(self, *, include_missing: bool = False) -> list[dict[str, Any]]:
        self._index_partial = False
        if self._index_retry or not self._index_path.is_file():
            # 목록 파일만 없어졌고 대화 파일은 남아 있으면 파일에서 목록을 되살립니다.
            return self._rebuild_index_from_files_locked()
        try:
            raw = _read_json(self._index_path)
        except OSError:
            # 읽기 실패(잠금 등)는 손상이 아니므로 백업·덮어쓰기 없이 파일에서만 목록을 만듭니다.
            self._index_partial = True
            return self._rebuild_index_from_files_locked(write=False)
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
        # 방 파일을 지운 뒤 목록을 못 고쳤으면 목록에만 남은 방이 있어요. 보이지도 세지도 않고, 다음 저장 때 목록에서 빠져요.
        if not include_missing:
            existing = []
            for e in out:
                try:
                    (self._dir / f"{e['id']}.json").lstat()
                except FileNotFoundError:
                    continue
                except OSError:
                    self._index_partial = True
                existing.append(e)
            out = existing
        out.sort(key=lambda x: x["updated_at"], reverse=True)
        if self._check_summaries and not self._index_partial:
            # 지난번 방 본문을 쓴 뒤 목록 파일만 잠겼을 수 있어요. 더 새 방만 확인해요.
            self._check_summaries = False
            changed = False
            try:
                stamp = self._index_path.stat().st_mtime_ns
                for i, entry in enumerate(out):
                    path = self._session_path(entry["id"])
                    if path.is_file() and path.stat().st_mtime_ns >= stamp:
                        room = self.load_session(entry["id"])
                        if room is not None and (actual := _make_summary(room)) != entry:
                            out[i] = actual
                            changed = True
                if changed:
                    out.sort(key=lambda x: x["updated_at"], reverse=True)
                    self._write_index_locked(out)
            except (OSError, ValueError):
                self._check_summaries = True
        return out[:MAX_SESSIONS]

    def _write_index_locked(self, entries: list[dict[str, Any]]) -> None:
        ordered = sorted(entries, key=lambda x: str(x.get("updated_at") or ""), reverse=True)[:MAX_SESSIONS]
        # 목록은 대화 파일에서 언제든 되살릴 수 있어 디스크 동기화를 기다리지 않습니다.
        _atomic_write_json(self._index_path, {"sessions": ordered}, durable=False)
        self._index_retry = False

    def _upsert_index_locked(self, summary: dict[str, Any]) -> None:
        entries = [e for e in self._read_index_locked() if e["id"] != summary["id"]]
        if self._index_partial:
            raise OSError("읽지 못한 방이 있어 대화 목록을 그대로 뒀어요.")
        entries.insert(0, dict(summary))
        self._write_index_locked(entries)

    def list_sessions(self) -> list[dict[str, Any]]:
        """저장된 대화방 요약 목록을 최신순으로 반환합니다."""
        with self._lock:
            return [dict(e) for e in self._read_index_locked()]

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
            self._list_new_room_locked(data)
            return copy.deepcopy(data)

    def _list_new_room_locked(self, data: dict[str, Any], *, archive_of: str = "") -> None:
        """새 방을 목록에 올립니다. 못 올리면 목록에 없는 방 파일이 남지 않게 치워요."""
        try:
            if archive_of:
                source = self._archive_path(archive_of)
                try:
                    source.stat()
                except FileNotFoundError:
                    pass
                else:
                    shutil.copy2(source, self._archive_path(data["id"]))
            self._upsert_index_locked(_make_summary(data))
        except BaseException:
            for path in (self._session_path(data["id"]), self._archive_path(data["id"])):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise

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
            self._list_new_room_locked(data, archive_of=norm)
            return copy.deepcopy(data)

    def why_unreadable(self, sid: str) -> str:
        """load_session 이 None 을 준 까닭을 사람이 읽을 글로 돌려줍니다. 파일이 없으면 빈 글, 깨졌으면 사본도 남깁니다."""
        try:
            path = self._session_path(sid)
        except ValueError:
            return ""
        if not path.is_file():
            return ""
        try:
            with self._lock:
                raw = _read_json(path)
        except OSError:
            return "대화방 파일이 잠겨 있어요. 다른 프로그램이 열고 있는지 확인해 주세요."
        except ValueError:
            raw = None
        return "" if isinstance(raw, dict) else self._keep_broken(path)

    def _keep_broken(self, path: Path) -> str:
        where = "사본은 남기지 못했어요"
        try:
            copy_path = self._dir / "broken" / f"{path.stem}.{path.stat().st_mtime_ns}.json"
            copy_path.parent.mkdir(exist_ok=True)
            if not copy_path.exists():
                shutil.copy2(path, copy_path)
            where = f"사본은 자료 폴더의 sessions\\broken\\{copy_path.name} 에 있어요"
        except OSError:
            pass
        return f"대화방 파일이 깨져 읽지 못했어요. 원본은 그대로 두었고, {where}."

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
                raw = _read_json(path)
            except Exception:
                return None
            if not isinstance(raw, dict):
                return None
            msgs = _sanitize_messages(raw.get("messages"))
            sum_cnt = _adjust_summarized_count(
                raw.get("messages"), msgs, _parse_summarized_count(raw.get("summarized_count"))
            )
            return {
                "id": norm,
                "title": _sanitize_title(raw.get("title"), "새 대화"),
                "game_title": _sanitize_game_title(raw.get("game_title")),
                "source_mode": _sanitize_source_mode(raw.get("source_mode")),
                "source_process": _sanitize_source_process(raw.get("source_process")),
                "author_note": _sanitize_author_note(raw.get("author_note")),
                "messages": msgs,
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
            msgs = _sanitize_messages(data.get("messages"))
            sum_cnt = _adjust_summarized_count(data.get("messages"), msgs, sum_cnt)
            payload = {
                "id": sid,
                "title": _sanitize_title(data.get("title"), "새 대화"),
                "game_title": _sanitize_game_title(data.get("game_title")),
                "source_mode": _sanitize_source_mode(data.get("source_mode")) if has_sm else prev_sm,
                "source_process": _sanitize_source_process(data.get("source_process")) if has_sp else prev_sp,
                "author_note": _sanitize_author_note(data.get("author_note")) if has_an else prev_an,
                "messages": msgs,
                "memory_summary": _sanitize_memory(data.get("memory_summary")),
                "summarized_count": sum_cnt,
                "updated_at": _now_iso(),
            }
            _atomic_write_json(path, payload)
            try:
                self._upsert_index_locked(_make_summary(payload))
            except OSError:
                # 방 파일에는 이미 저장됐어요. 다음 조회 때 파일에서 목록만 다시 만들어요.
                self._index_retry = True
            return payload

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

    def discard_empty_placeholder(self, room: dict[str, Any]) -> None:
        """기존 방을 옮기지 못했으면 바뀌지 않은 빈 대체 방만 휴지 폴더로 옮겨요."""
        with self._lock:
            sid = room["id"]
            path = self._session_path(sid)
            if room.get("messages") or _read_json(path) != room or self._archive_path(sid).exists():
                return
            replace_with_retry(path, self._trash_path(sid, "unused"))
            self._index_retry = True
            self._read_index_locked()

    def delete_session(self, sid: str) -> bool:
        """세션을 index.json에서 제거하고 sessions 폴더 내부 JSON 파일을 안전하게 삭제합니다."""
        norm = str(sid or "").strip().lower()
        if not SESSION_ID_RE.fullmatch(norm):
            raise ValueError("올바르지 않은 세션 ID입니다.")
        with self._lock:
            base = self._dir.resolve()
            raw_path = base / f"{norm}.json"
            entries = self._read_index_locked(include_missing=True)
            if self._index_partial:
                raise OSError("대화 목록을 다 읽지 못해 방을 지우지 않았어요.")
            removed_file = False
            if not _is_link_or_junction(raw_path):
                path = raw_path.resolve()
                if path.parent == base and path.is_file():
                    # 파일을 다 옮긴 뒤에만 목록에서 뺍니다. 중간에 실패하면 방이 그대로 남아 다시 지울 수 있어요.
                    trash = self._trash_path(norm, "deleted")
                    archive, archive_trash = self._archive_path(norm), trash.with_suffix(".jsonl")
                    has_archive = archive.exists()
                    if has_archive:
                        replace_with_retry(archive, archive_trash)
                    try:
                        replace_with_retry(path, trash)
                    except OSError:
                        if has_archive:
                            replace_with_retry(archive_trash, archive)
                        raise
                    self._prune_trash(trash)
                    removed_file = True
            kept = [e for e in entries if e["id"] != norm]
            removed_index = len(kept) != len(entries)
            if removed_index or removed_file:
                try:
                    self._write_index_locked(kept)
                except OSError:
                    self._index_retry = True
            return removed_index or removed_file

    # --- 넘친 대화 보관 / 휴지 폴더 ---
    def _archive_path(self, sid: str) -> Path:
        return self._dir / "archive" / f"{self._session_path(sid).stem}.jsonl"

    def archive_messages(self, sid: str, msgs: list[dict[str, Any]], *, skip_saved: bool = False) -> bool:
        """방에 다 못 담는 오래된 대화를 보관 파일 끝에 덧붙입니다. 그 방의 첫 보관이면 True 입니다.

        skip_saved: 보관은 됐는데 방 파일을 못 줄인 채 다시 열었을 때, 보관 끝과 겹치는 앞부분은 또 적지 않습니다.
        """
        with self._lock:
            path = self._archive_path(sid)
            first = not path.exists()
            if skip_saved and not first:
                mark = [(m.get("id"), m.get("role"), m.get("text")) for m in msgs]
                tail = [(m.get("id"), m.get("role"), m.get("text")) for m in self.load_archived(sid)[-len(mark) :]]
                same = next((n for n in range(min(len(mark), len(tail)), 0, -1) if tail[-n:] == mark[:n]), 0)
                msgs = msgs[same:]
                if not msgs:
                    return False
            path.parent.mkdir(parents=True, exist_ok=True)
            data = "".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs).encode("utf-8")
            for delay in (0.03, 0.08, 0.2, None):
                try:
                    handle = path.open("a+b")
                    break
                except OSError:
                    if delay is None:
                        raise
                    time.sleep(delay)
            with handle as fp:
                if fp.seek(0, os.SEEK_END) > 0:
                    fp.seek(-1, os.SEEK_END)
                    if fp.read(1) != b"\n":
                        data = b"\n" + data  # 쓰다가 꺼진 반쪽 줄에 이어 붙지 않게 새 줄에서 시작해요.
                fp.write(data)
                fp.flush()
                os.fsync(fp.fileno())
            return first

    def load_archived(self, sid: str) -> list[dict[str, Any]]:
        return self._read_archive(sid)[0]

    def _read_archive(self, sid: str) -> tuple[list[dict[str, Any]], bool]:
        """(보관한 대화, 못 읽은 줄이 있는지)를 돌려줍니다. 깨진 줄은 그 줄만 건너뜁니다."""
        out: list[dict[str, Any]] = []
        broken = False
        with self._lock:
            for delay in (0.03, 0.08, 0.2, None):
                try:
                    raw = self._archive_path(sid).read_bytes()
                    break
                except FileNotFoundError:
                    return out, broken
                except OSError:
                    if delay is None:
                        raise
                    time.sleep(delay)
        # str.splitlines 는 U+2028 · U+0085 같은 글자에서도 줄을 나눠 대화가 빠지므로 쓰지 않아요.
        for line in raw.split(b"\n"):
            if not line.strip():
                continue
            try:
                item = json.loads(line.decode("utf-8"))
            except ValueError:
                broken = True
                continue
            if isinstance(item, dict):
                out.append(item)
        return out, broken

    def _drop_archive(self, sid: str, move_to: Path | None = None) -> None:
        path = self._archive_path(sid)
        if move_to is not None and path.exists():
            replace_with_retry(path, move_to)
        unlink_with_retry(path)

    def _trash_path(self, sid: str, why: str) -> Path:
        folder = self._dir / "trash"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"{self._session_path(sid).stem}.{why}.{time.time_ns():020d}.json"

    def _prune_trash(self, just_made: Path) -> None:
        """휴지 폴더에는 최근 것만 남깁니다. 방금 만든 것은 시계가 뒤로 갔어도 지우지 않습니다."""
        try:
            # 짝을 잃은 보관 원본(.jsonl)도 한 묶음으로 세요.
            groups = {p.with_suffix("") for p in (self._dir / "trash").glob("s_*.json*") if p.suffix in (".json", ".jsonl")}
            groups.discard(just_made.with_suffix(""))
            for old in sorted(groups, key=lambda p: p.name.split(".")[-1], reverse=True)[MAX_TRASH_FILES - 1 :]:
                for suffix in (".json", ".jsonl"):
                    old.with_name(old.name + suffix).unlink(missing_ok=True)
        except OSError:
            pass

    def trash_cleared(self, sid: str, messages: list[dict[str, Any]], summarized_count: int) -> str:
        """비우기 직전의 대화(보관분 포함)를 휴지 폴더에 적고 파일 이름을 돌려줍니다."""
        with self._lock:
            archived, broken = self._read_archive(sid)
            path = self._trash_path(sid, "cleared")
            _atomic_write_json(
                path,
                {"messages": [*archived, *messages], "archived_count": len(archived), "summarized_count": summarized_count},
            )
            try:
                # 못 읽은 줄이 있으면 보관 원본도 버리지 않고 휴지 폴더에 같이 둡니다.
                self._drop_archive(sid, path.with_suffix(".jsonl") if broken else None)
            except OSError:
                path.unlink(missing_ok=True)  # 비우지 못했으니 방금 만든 사본도 남기지 않아요.
                raise
            self._prune_trash(path)
            return path.name

    def latest_cleared(self, sid: str) -> str:
        """이 방에서 마지막으로 비운 대화의 휴지 파일 이름(없으면 빈 글)."""
        try:
            return max((p.name for p in (self._dir / "trash").glob(f"{self._session_path(sid).stem}.cleared.*.json")), default="")
        except (OSError, ValueError):
            return ""

    def read_cleared(self, name: str) -> dict[str, Any]:
        return _read_json(self._dir / "trash" / Path(name).name)

    def forget_cleared(self, name: str) -> None:
        (self._dir / "trash" / Path(name).name).unlink(missing_ok=True)
