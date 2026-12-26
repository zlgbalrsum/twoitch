"""콘 묶음 넣고 빼기. 고리 이름은 features/__init__.py 에 있어요.

묶음 목록(sticker_packs)과 스티커의 pack 칸은 config.py 가 저장하고, 여기서는 넣기 · 켜고 끄기 · 빼기 · 내보내기와
AI 에게 알려 줄 것 고르기를 맡아요.
"""

from __future__ import annotations

import io
import json
from pathlib import PurePosixPath
import re
import stat
from typing import Any
import unicodedata
import urllib.parse
import zipfile
import zlib

from PIL import Image, ImageOps

PROMPT_STICKERS = 60  # card_loader 가 지시문에 싣는 수. 바꾸면 거기도 같이 바꿔요(시험이 견줘요)
MAX_PACK_PICTURES = 100
MAX_PICTURE_BYTES = 8 * 1024 * 1024
MAX_PACK_BYTES = 100 * 1024 * 1024
MAX_PICTURE_PIXELS = 4096 * 4096
MAX_PACK_PIXELS = 100 * 2048 * 2048  # 용량은 작아도 화소가 큰 그림은 줄이는 데 오래 걸려요
MAX_ZIP_ENTRIES = 1000
MAX_LIST_BYTES = 256 * 1024
UPLOAD_TIMEOUT = 180.0
LIST_NAME = "pack.json"  # 내보낼 때 같이 넣는 이름표(이름 · 화자 · 힌트). 넣을 때 그림이 아닌 것 가운데 이것만 읽어요
_PICTURE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
_FORMATS = ("PNG", "JPEG", "WEBP", "GIF")
_JUNK = ("__macosx", ".ds_store", "thumbs.db", "desktop.ini")

_store: Any = None


# --- 고리 ---
def bind(engine: Any, store: Any, hotkeys: Any) -> None:
    global _store
    _store = store


def state_extra() -> dict[str, Any] | None:
    return {"packs": _store.sticker_pack_counts(), "prompt_max": PROMPT_STICKERS, "import_max": MAX_PACK_PICTURES} if _store is not None else None


def active_stickers(cfg: dict[str, Any], stickers: Any) -> Any:
    """꺼 둔 묶음의 스티커를 빼요. 켜진 것이 지시문에 싣는 수를 넘으면, 뒤에 넣은 묶음이 통째로 밀리지 않게 묶음마다 고르게 앞에 둬요."""
    if not stickers:
        return stickers
    off = {p["id"] for p in cfg.get("sticker_packs") or [] if not p["on"]}
    if off:
        stickers = [s for s in stickers if (s.get("pack") or "base") not in off]
    if len(stickers) <= PROMPT_STICKERS:
        return stickers
    groups: dict[str, list[Any]] = {}
    for st in stickers:
        groups.setdefault(st.get("pack") or "base", []).append(st)
    front: list[Any] = []
    back: list[Any] = []
    room = PROMPT_STICKERS
    # 작은 묶음부터 채우면 남은 자리가 큰 묶음에 돌아가요.
    share: dict[str, int] = {}
    for i, (key, group) in enumerate(sorted(groups.items(), key=lambda kv: len(kv[1]))):
        share[key] = min(len(group), room // (len(groups) - i))
        room -= share[key]
    for key, group in groups.items():
        front += group[: share[key]]
        back += group[share[key] :]
    return front + back


def prompt_notes(cfg: dict[str, Any], purpose: str) -> str:
    memos = [p["memo"] for p in cfg.get("sticker_packs") or [] if p["on"] and p["memo"]]
    return f"[Today's mood — a light touch on tone only, stay in character: {' / '.join(memos)}]" if memos else ""


# --- 그림 읽기 ---
def _pixels(data: bytes) -> int:
    """풀지 않고 머리만 읽어 화소 수를 봐요."""
    if len(data) > MAX_PICTURE_BYTES:
        raise ValueError("8MB 를 넘어요")
    with Image.open(io.BytesIO(data), formats=_FORMATS) as im:
        count = im.width * im.height
    if count > MAX_PICTURE_PIXELS:
        raise ValueError("그림이 너무 커요")
    return count


def _picture(data: bytes) -> tuple[bytes, str, bool]:
    """저장할 바이트 · 확장자 · 움직이는지. 한 장씩 올릴 때(server.py)와 같은 규칙이에요."""
    from ..server import STICKER_MAX_PX

    with Image.open(io.BytesIO(data), formats=_FORMATS) as im:
        if getattr(im, "is_animated", False) and im.format in ("GIF", "WEBP"):
            im.load()
            return data, "." + im.format.lower(), True
        flat = ImageOps.exif_transpose(im)
        clear = flat.mode in ("RGBA", "LA") or (flat.mode == "P" and "transparency" in flat.info)
        flat = flat.convert("RGBA" if clear else "RGB")
        flat.thumbnail((STICKER_MAX_PX, STICKER_MAX_PX), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        flat.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), ".png", False


def _safe_path(raw: str) -> PurePosixPath:
    """폴더 밖으로 나가는 경로가 하나라도 있으면 묶음 전체를 받지 않아요."""
    name = unicodedata.normalize("NFC", raw).replace("\\", "/")
    path = PurePosixPath(name)
    if not name or "\x00" in name or ":" in name or path.is_absolute() or ".." in path.parts:
        raise ValueError("묶음 안에 폴더 밖을 가리키는 파일이 있어서 넣지 않았어요.")
    return path


def _wanted(path: PurePosixPath) -> bool:
    return path.suffix.lower() in _PICTURE_EXTS or path.name.lower() == LIST_NAME


def _is_junk(path: PurePosixPath) -> bool:
    return any(part.lower() in _JUNK or part.startswith("._") for part in path.parts)


def _zip_name(info: zipfile.ZipInfo) -> str:
    """깃발이 없으면 맥은 UTF-8 로, 옛 윈도우 도구는 cp949 로 적은 이름이에요."""
    name = info.orig_filename
    if info.flag_bits & 0x800:
        return name
    read = []
    for table in ("utf-8", "cp949"):
        try:
            read.append(name.encode("cp437").decode(table))
        except UnicodeError:
            read.append("")
    mac, windows = read
    # UTF-8 한글은 늘 세 바이트예요. 두 바이트 글자만 있으면 cp949 한글(「징」 같은 것)이 우연히 읽힌 것일 수 있어요.
    return mac if any(ch >= "\u0800" for ch in mac) else windows or mac or name


def _read_zip(data: bytes) -> tuple[list[tuple[PurePosixPath, bytes]], list[str]]:
    files: list[tuple[PurePosixPath, bytes]] = []
    skipped: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise ValueError("ZIP 안에 파일이 너무 많아요.")
            picked = []
            for info in infos:
                path = _safe_path(_zip_name(info))
                kind = stat.S_IFMT(info.external_attr >> 16)
                if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                    raise ValueError("ZIP 안에 링크가 들어 있어서 넣지 않았어요.")
                if info.is_dir() or _is_junk(path):
                    continue
                if info.flag_bits & 0x1:
                    raise ValueError("암호가 걸린 ZIP 은 넣을 수 없어요.")
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise NotImplementedError
                if _wanted(path):
                    picked.append((path, info))
                else:
                    skipped.append(path.name)
            _check_count(path for path, _ in picked)
            total = 0
            for path, info in picked:
                with zf.open(info) as fh:  # 적힌 크기를 믿지 않고, 푸는 양을 세며 읽어요.
                    body = fh.read(MAX_PICTURE_BYTES + 1)
                total += len(body)
                if total > MAX_PACK_BYTES:
                    raise ValueError(f"묶음이 너무 커요. 푼 크기로 {MAX_PACK_BYTES // 1024 // 1024}MB 까지 넣을 수 있어요.")
                files.append((path, body))
    except (zipfile.BadZipFile, NotImplementedError, EOFError, OSError, RuntimeError, zlib.error) as exc:
        raise ValueError("ZIP 을 열지 못했어요. 파일이 깨졌거나 모르는 방식으로 눌러 담은 ZIP 이에요.") from exc
    return files, skipped


def _check_count(paths: Any) -> None:
    n = sum(p.name.lower() != LIST_NAME for p in paths)
    if n > MAX_PACK_PICTURES:
        raise ValueError(f"한 묶음에는 그림을 {MAX_PACK_PICTURES}개까지 넣을 수 있어요. 이 묶음에는 {n}개가 있어요.")


def _labels(files: list[tuple[PurePosixPath, bytes]]) -> tuple[str, str, dict[str, dict[str, Any]]]:
    """파일마다 같은 폴더의 이름표를 먼저 써요. 한 줄이 잘못돼도 나머지는 살려요."""
    rows: dict[str, dict[str, Any]] = {}
    name = memo = ""
    for path, raw in sorted(files, key=lambda pair: len(pair[0].parts)):
        if path.name.lower() != LIST_NAME or not raw or len(raw) > MAX_LIST_BYTES:
            continue
        try:
            obj = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            continue
        if not isinstance(obj, dict) or not isinstance(obj.get("stickers"), list):
            continue
        if not name:
            name = str(obj.get("name") or "").strip()
        if not memo:
            memo = obj.get("memo") if isinstance(obj.get("memo"), str) else ""
        for row in obj["stickers"]:
            if isinstance(row, dict) and isinstance(row.get("file"), str):
                try:
                    child = _safe_path(row["file"])
                except ValueError:
                    continue
                rows[unicodedata.normalize("NFC", (path.parent / child).as_posix())] = row
    return name, memo, rows


def _natural(path: PurePosixPath) -> list[Any]:
    """바깥 폴더 것이 먼저, 숫자는 크기 차례로(2 다음에 10)."""
    return [(0, len(path.parts), "")] + [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in re.split(r"(\d+)", str(path).lower()) if part]


def add_pack(store: Any, name: str, files: list[tuple[PurePosixPath, bytes]], skipped: list[str]) -> dict[str, Any]:
    from ..server import _PICTURE_LOCK, _remove_unused_picture, _store_by_hash

    label, memo, rows = _labels(files)
    pictures: list[tuple[PurePosixPath, bytes]] = []
    pixels = same = 0
    for path, data in sorted((f for f in files if f[0].name.lower() != LIST_NAME), key=lambda f: _natural(f[0])):
        try:
            pixels += _pixels(data)
        except Exception:
            skipped.append(path.name)
            continue
        pictures.append((path, data))
    if pixels > MAX_PACK_PIXELS:
        raise ValueError("그림들이 너무 커요. 그림 크기를 줄이거나 묶음을 나눠 넣어 주세요.")
    ready: list[tuple[dict[str, Any], bytes, str]] = []
    seen: set[tuple[bytes, str]] = set()
    for path, data in pictures:
        try:
            out, ext, animated = _picture(data)
        except Exception:
            skipped.append(path.name)
            continue
        row = rows.get(unicodedata.normalize("NFC",path.as_posix()), {})
        key = (out, str(row.get("id") or "").strip().lower())  # 이름표에 따로 적힌 스티커는 그림이 같아도 다른 스티커예요
        if key in seen:
            same += 1
            continue
        seen.add(key)
        item = {"id": row.get("id"), "name": str(row.get("name") or "").strip() or path.stem, "speaker": row.get("speaker"), "hint": row.get("hint"), "animated": animated}
        ready.append((item, out, ext))
    if not ready:
        raise ValueError("넣을 수 있는 그림(PNG · JPG · WEBP · GIF)이 없어요.")
    folder = store.path.parent / "stickers"
    with _PICTURE_LOCK:
        try:
            for item, out, ext in ready:
                item["filename"] = _store_by_hash(folder, out, ext)
            pack = store.add_sticker_pack(label or name, [item for item, _, _ in ready], memo=memo)
        except Exception:
            used = [s["filename"] for s in store.get_config().get("stickers") or []]
            for item, _, _ in ready:
                if item.get("filename"):
                    _remove_unused_picture(folder, item["filename"], used)
            raise
    return {"pack": pack, "count": len(ready), "same": same, "skipped": skipped}


# --- 주소 ---
def _tell(handler: Any, **extra: Any) -> None:
    """바뀐 스티커 목록을 열려 있는 모든 화면에 알려요."""
    engine = handler.server.engine
    stickers = handler.server.config_store.get_config()["stickers"]
    engine._broadcast("state", {**engine.get_state(), "stickers": stickers})  # noqa: SLF001
    handler._send_json({"ok": True, **extra})


def _post_add(handler: Any) -> None:
    """본문: 첫 줄은 {"name", "zip", "files": [{"name", "size"}]}, 그 뒤로 파일 바이트가 차례대로 이어져요."""
    from ..server import _DEFAULT_REQUEST_TIMEOUT

    handler._set_request_timeout(UPLOAD_TIMEOUT)
    try:
        body = memoryview(handler._read_body(MAX_PACK_BYTES + 1024 * 1024))
        head, sep, _ = bytes(body[: 1024 * 1024]).partition(b"\n")
        try:
            meta = json.loads(head.decode("utf-8"))
            name = str(meta["name"])
            listed = [(str(f["name"]), int(f["size"])) for f in meta["files"]]
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
            raise ValueError("묶음 요청의 모양이 맞지 않아요.") from exc
        pos = len(head) + len(sep)
        if any(size < 0 for _, size in listed) or sum(size for _, size in listed) != len(body) - pos:
            raise ValueError("묶음을 다 받지 못했어요. 다시 넣어 주세요.")
        parts = []
        for fname, size in listed:
            parts.append((fname, bytes(body[pos : pos + size])))
            pos += size
        del body
        skipped: list[str] = []
        if meta.get("zip"):
            if len(parts) != 1:
                raise ValueError("ZIP 은 한 번에 하나씩 넣어 주세요.")
            files, skipped = _read_zip(parts[0][1])
        else:
            files = []
            for fname, data in parts:
                path = _safe_path(fname)
                if _wanted(path) and not _is_junk(path):
                    files.append((path, data))
            _check_count(path for path, _ in files)
        res = add_pack(handler.server.config_store, name, files, skipped)
        _tell(handler, **res)
    finally:
        handler._set_request_timeout(_DEFAULT_REQUEST_TIMEOUT)


def _post_update(handler: Any) -> None:
    body = handler._read_json()
    on, memo = body.get("on"), body.get("memo")
    changed = handler.server.config_store.update_sticker_pack(
        str(body.get("id") or ""),
        on=on if isinstance(on, bool) else None,
        memo=memo if isinstance(memo, str) else None,
    )
    _tell(handler, pack=changed)


def _post_delete(handler: Any) -> None:
    from ..server import _PICTURE_LOCK, _remove_unused_picture

    body = handler._read_json()
    store = handler.server.config_store
    with _PICTURE_LOCK:
        gone = store.delete_sticker_pack(str(body.get("id") or ""))
        used = [s["filename"] for s in store.get_config()["stickers"]]
        for st in gone:
            _remove_unused_picture(store.path.parent / "stickers", st["filename"], used)
    _tell(handler, count=len(gone))


def export_zip(store: Any, pack_id: str) -> tuple[str, bytes]:
    cfg = store.get_config()
    pack = next((p for p in cfg["sticker_packs"] if p["id"] == pack_id), None)
    if pack is None:
        raise ValueError("그 묶음을 찾을 수 없어요.")
    rows: list[dict[str, str]] = []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as zf:
        for st in cfg["stickers"]:
            if (st.get("pack") or "base") != pack_id:
                continue
            try:
                data = (store.path.parent / "stickers" / st["filename"]).read_bytes()
            except OSError:
                continue  # 그림 파일이 없어진 스티커는 건너뛰어요.
            safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", st["name"]).strip(". ") or "sticker"
            # 번호를 앞에 붙여, 다시 넣어도 차례가 그대로이고 이름이 겹치지 않아요.
            fname = f"{len(rows) + 1:03d} {safe}.{st['filename'].rpartition('.')[2]}"
            zf.writestr(fname, data)
            rows.append({"file": fname, **{k: st.get(k, "") for k in ("id", "name", "speaker", "hint")}})
        if not rows:
            raise ValueError("이 묶음에는 내보낼 스티커가 없어요.")
        zf.writestr(LIST_NAME, json.dumps({"name": pack["name"], "memo": pack.get("memo", ""), "stickers": rows}, ensure_ascii=False, indent=1))
    return pack["name"], buf.getvalue()


def _get_export(handler: Any, query: str) -> None:
    pack_id = (urllib.parse.parse_qs(query).get("id") or [""])[0]
    try:
        name, data = export_zip(handler.server.config_store, pack_id)
    except ValueError as exc:
        handler._send_json({"ok": False, "error": str(exc)}, status=400)
        return
    fname = urllib.parse.quote(f"{name}.zip", safe="")
    handler._send_bytes(
        data,
        "application/zip",
        extra_headers={"Content-Disposition": f"attachment; filename=\"twoitch-stickers.zip\"; filename*=UTF-8''{fname}"},
    )


GET_ROUTES = {"/api/stickerpacks/export": _get_export}
POST_ROUTES = {
    "/api/stickerpacks/add": _post_add,
    "/api/stickerpacks/update": _post_update,
    "/api/stickerpacks/delete": _post_delete,
}
