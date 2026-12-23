"""다국어 TTS 4종(browser / elevenlabs / openai_tts / voicevox) 클라이언트 및 디스크 캐시."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat
import threading
import time
from typing import Any
import urllib.parse

import requests

from . import llm_client
from . import models as models_table
from .config import is_local_url
from .netutil import AppSession, describe_http_error, describe_network_error, response_json, response_text
from .storage import atomic_write_bytes

_MAX_TTS_TEXT_CHARS = 500
_MAX_CACHE_FILES = 300
_MAX_CACHE_BYTES = 150 * 1024 * 1024
_MAX_AUDIO_BYTES = 25 * 1024 * 1024
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_ELEVENLABS_BASE = "https://api.elevenlabs.io"
_ELEVENLABS_VOICE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
_VOICEVOX_SPEAKER_RE = re.compile(r"^\d{1,6}$")
_STICKER_RE = re.compile(r"\[sticker:[^\]]*\]", re.IGNORECASE)
_EMOJI_RE = re.compile(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D]")
_PAREN_ASCII_RE = re.compile(r"\([^()]*\)")
_PAREN_WIDE_RE = re.compile(r"（[^（）]*）")
_MARKDOWN_RE = re.compile(r"[*`#~]+")
_WHITESPACE_RE = re.compile(r"\s+")

_OPENAI_TTS_PRESET_VOICES: tuple[str, ...] = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "nova",
    "onyx",
    "sage",
    "shimmer",
)

_CACHE_LOCK = threading.Lock()
_IN_FLIGHT: dict[str, dict[str, Any]] = {}
_HTTP_LOCAL = threading.local()
_ORIG_REQUESTS_GET = requests.get
_ORIG_REQUESTS_POST = requests.post
_ORIG_REQUESTS_SESSION = requests.Session


def get_effective_tts_speed(provider: Any, speed: Any) -> float:
    """TTS 공급자별 실제 적용 배속을 반환합니다 (ElevenLabs는 0.7~1.2 클램프)."""
    if isinstance(speed, bool) or speed is None:
        base = 1.0
    else:
        try:
            fv = float(speed)
            base = fv if fv == fv else 1.0
        except (TypeError, ValueError):
            base = 1.0
    clamped = round(max(0.5, min(2.0, base)), 2)
    prov = str(provider or "").strip().lower()
    if prov == "elevenlabs":
        return round(max(0.7, min(1.2, clamped)), 2)
    return clamped


get_effective_speed = get_effective_tts_speed


def _get_http_session() -> requests.Session:
    factory = requests.Session
    sess = getattr(_HTTP_LOCAL, "session", None)
    if sess is not None and getattr(_HTTP_LOCAL, "factory", None) is factory:
        return sess
    if sess is not None:
        try:
            sess.close()
        except Exception:
            pass
    sess = AppSession() if factory is _ORIG_REQUESTS_SESSION else factory()
    _HTTP_LOCAL.session = sess
    _HTTP_LOCAL.factory = factory
    return sess


def _http_get(*args: Any, **kwargs: Any) -> requests.Response:
    kwargs.setdefault("allow_redirects", False)
    if requests.get is not _ORIG_REQUESTS_GET:
        return requests.get(*args, **kwargs)
    return _get_http_session().get(*args, **kwargs)


def _http_post(*args: Any, **kwargs: Any) -> requests.Response:
    kwargs.setdefault("allow_redirects", False)
    if requests.post is not _ORIG_REQUESTS_POST:
        return requests.post(*args, **kwargs)
    return _get_http_session().post(*args, **kwargs)


class TTSError(RuntimeError):
    """TTS 조회·합성 실패 시 사용하는 예외."""

    def __init__(self, message: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.status_code = int(status_code)


def _check_http_url(raw: str, label: str = "base_url") -> str:
    val = str(raw or "").strip().rstrip("/")
    parsed = urllib.parse.urlsplit(val)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise TTSError(f"{label}은 http:// 또는 https:// 주소여야 해요.", 400)
    return val


def _close_resp(resp: Any) -> None:
    close_fn = getattr(resp, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _read_bounded_audio(resp: requests.Response, label: str) -> bytes:
    try:
        hdrs = getattr(resp, "headers", None)
        if hasattr(hdrs, "get"):
            raw_cl = hdrs.get("content-length") or hdrs.get("Content-Length")
            if raw_cl is not None:
                try:
                    if int(str(raw_cl).strip()) > _MAX_AUDIO_BYTES:
                        raise TTSError(f"{label} 응답 크기가 25MB 제한을 초과했어요.", 502)
                except ValueError:
                    pass
        iter_fn = getattr(resp, "iter_content", None)
        if callable(iter_fn):
            try:
                it = iter(iter_fn(chunk_size=65536))
            except TypeError:
                it = None
            if it is not None:
                buf = bytearray()
                for chunk in it:
                    if not chunk:
                        continue
                    if len(buf) + len(chunk) > _MAX_AUDIO_BYTES:
                        raise TTSError(f"{label} 응답 크기가 25MB 제한을 초과했어요.", 502)
                    buf.extend(chunk)
                return bytes(buf)
        audio = bytes(resp.content or b"")
        if len(audio) > _MAX_AUDIO_BYTES:
            raise TTSError(f"{label} 응답 크기가 25MB 제한을 초과했어요.", 502)
        return audio
    finally:
        _close_resp(resp)


def _extract_http_error(resp: requests.Response, secrets: list[str]) -> str:
    detail = ""
    try:
        data = response_json(resp)
        if isinstance(data, dict):
            err = data.get("detail") or data.get("error") or data.get("message")
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("status") or err)
            elif err:
                detail = str(err)
        elif isinstance(data, list) and data and isinstance(data[0], dict):
            detail = str(data[0].get("message") or data[0].get("error") or data[0])
    except Exception:
        detail = response_text(resp).strip()[:240]
    hint = describe_http_error(resp.status_code, detail)
    detail = llm_client.redact(detail or f"HTTP {resp.status_code}", secrets)[:280]
    return f"{detail} — {hint}" if hint else detail


def _is_audio(data: bytes, content_type: str = "") -> bool:
    """앞부분을 보고 음성인지 가립니다. 서버가 붙인 형식 이름보다 실제 내용을 먼저 믿습니다."""
    head = data[:512]
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return False  # UTF-16 글 표식이에요. MP3 시작 표식과 비슷해서 먼저 걸러요.
    if head.startswith((b"RIFF", b"ID3", b"OggS", b"fLaC", b"\x1aE\xdf\xa3")) or head[4:8] == b"ftyp":
        return True
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0:
        return True
    ctype = content_type.lower()
    if not head or ctype.startswith("text/") or "json" in ctype:
        return False
    try:
        text = head.decode("utf-8", errors="strict" if len(data) <= 512 else "ignore")
    except UnicodeDecodeError:
        try:
            text = head.decode("cp949")
        except UnicodeDecodeError:
            return True
    return any(ch < " " and ch not in "\t\r\n" for ch in text)


def _read_audio(resp: requests.Response, label: str, secrets: list[str]) -> bytes:
    """음성 본문을 읽습니다. 200으로 온 오류 글·안내 페이지는 음성으로 굳히지 않고 오류로 알립니다."""
    hdrs = getattr(resp, "headers", None)
    raw_ct = (hdrs.get("content-type") or hdrs.get("Content-Type")) if hasattr(hdrs, "get") else ""
    audio = _read_bounded_audio(resp, label)
    if audio and not _is_audio(audio, raw_ct if isinstance(raw_ct, str) else ""):
        body = audio[:800].decode("utf-8", errors="replace").strip()[:200]
        raise TTSError(llm_client.redact(f"{label} 서버가 음성 대신 다른 내용을 보냈어요. 주소와 모델을 확인해 주세요. ({body})", secrets), 502)
    return audio


def _cut_at_boundary(text: str, limit: int) -> str:
    """길이 제한에 걸리면 낱말 중간이 아니라 문장(없으면 띄어쓰기) 끝에서 자릅니다."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    floor = limit // 2
    end = max(head.rfind(ch) for ch in ".!?…。！？")
    if end >= floor:
        return head[: end + 1]
    space = head.rfind(" ")
    return head[:space].rstrip() if space >= floor else head


def strip_text_for_tts(text: str) -> str:
    """TTS 낭독 전에 스티커 토큰, 이모지, 괄호 지문, 마크다운 기호를 제거합니다."""
    out = str(text if text is not None else "")
    if not out:
        return ""
    out = _STICKER_RE.sub(" ", out)
    out = _EMOJI_RE.sub(" ", out)
    for _ in range(3):
        prev = out
        out = _PAREN_ASCII_RE.sub(" ", out)
        out = _PAREN_WIDE_RE.sub(" ", out)
        if out == prev:
            break
    out = _MARKDOWN_RE.sub("", out)
    out = _WHITESPACE_RE.sub(" ", out).strip()
    return _cut_at_boundary(out, _MAX_TTS_TEXT_CHARS)


def _elevenlabs_model_rank(model_id: str) -> tuple[int, str]:
    low = model_id.strip().lower()
    for idx, pref in enumerate(models_table.ELEVENLABS_TTS_ORDER):
        if low == pref or low.startswith(pref + "_"):
            return (idx, low)
    return (len(models_table.ELEVENLABS_TTS_ORDER), low)


def _openai_preset_voices() -> list[dict[str, str]]:
    return [
        {"id": v, "name": v, "category": "preset", "preview_url": "", "lang": ""}
        for v in _OPENAI_TTS_PRESET_VOICES
    ]


def list_tts_models(
    cfg: dict[str, Any],
    provider: str = "",
    api_key: str = "",
    base_url: str = "",
    timeout: int = 15,
) -> dict[str, Any]:
    """선택한 TTS 공급자의 모델 목록을 조회합니다."""
    prov = str(provider or cfg.get("tts_provider") or "browser").strip().lower()
    key = str(api_key or "").strip()
    secrets = [key] if key else []

    if prov == "browser":
        return {"ok": True, "provider": "browser", "source": "preset", "models": [], "warning": ""}
    if prov == "voicevox":
        return {
            "ok": True,
            "provider": "voicevox",
            "source": "preset",
            "models": [{"id": "default", "name": "VOICEVOX 기본"}],
            "warning": "",
        }
    if prov == "elevenlabs":
        if not key:
            raise TTSError("ElevenLabs API 키를 먼저 입력하거나 저장해 주세요.", 400)
        url = f"{_ELEVENLABS_BASE}/v1/models"
        try:
            resp = _http_get(url, headers={"xi-api-key": key}, timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise TTSError(llm_client.redact(f"ElevenLabs 모델 조회 실패: {describe_network_error(exc)} ({exc})", secrets), 502) from exc
        if 300 <= resp.status_code < 400:
            _close_resp(resp)
            raise TTSError("ElevenLabs 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
        if resp.status_code >= 400:
            raise TTSError(f"ElevenLabs 모델 조회 실패 ({resp.status_code}): {_extract_http_error(resp, secrets)}", resp.status_code)
        try:
            raw = response_json(resp)
        except Exception as exc:
            raise TTSError("ElevenLabs 모델 응답을 JSON으로 해석하지 못했어요.", 502) from exc
        items = raw if isinstance(raw, list) else (raw.get("models") if isinstance(raw, dict) else [])
        models: list[dict[str, Any]] = []
        for m in items or []:
            if not isinstance(m, dict):
                continue
            if "can_do_text_to_speech" in m and not bool(m.get("can_do_text_to_speech")):
                continue
            mid = str(m.get("model_id") or m.get("id") or "").strip()
            if not mid:
                continue
            name = str(m.get("name") or mid).strip()
            langs: list[str] = []
            for lg in m.get("languages") or []:
                if isinstance(lg, dict) and lg.get("language_id"):
                    langs.append(str(lg["language_id"]).strip())
                elif isinstance(lg, str) and lg.strip():
                    langs.append(lg.strip())
            models.append({"id": mid, "name": name, "languages": langs})
        models.sort(key=lambda x: _elevenlabs_model_rank(x["id"]))
        return {"ok": True, "provider": "elevenlabs", "source": "remote", "models": models, "warning": ""}

    if prov == "openai_tts":
        presets = models_table.openai_tts_models()
        base = _check_http_url(base_url or cfg.get("openai_tts_base_url") or "https://api.openai.com/v1")
        official = models_table.is_official_openai(base)
        if official and not presets:
            return {
                "ok": True,
                "provider": "openai_tts",
                "source": "preset",
                "models": [],
                "warning": f"OpenAI 읽어 주기 모델은 모두 끝났어요. {models_table.VOICE_INSTEAD}로 바꿔 주세요.",
            }
        if not key and not is_local_url(base):
            return {
                "ok": True,
                "provider": "openai_tts",
                "source": "preset",
                "models": presets,
                "warning": "API 키가 없어 기본 모델 목록을 표시해요.",
            }
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        try:
            resp = _http_get(f"{base}/models", headers=headers, timeout=timeout, allow_redirects=False)
            if 300 <= resp.status_code < 400:
                _close_resp(resp)
                return {
                    "ok": True,
                    "provider": "openai_tts",
                    "source": "preset",
                    "models": presets,
                    "warning": "원격 모델 조회의 리디렉션 응답(3xx)이 차단되어 기본 목록을 표시해요.",
                }
            if resp.status_code >= 400:
                return {
                    "ok": True,
                    "provider": "openai_tts",
                    "source": "preset",
                    "models": presets,
                    "warning": f"원격 모델 조회 실패({resp.status_code})로 기본 목록을 표시해요: {_extract_http_error(resp, secrets)}",
                }
            data = response_json(resp)
            raw_list = data.get("data") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            seen: set[str] = set()
            tts_first: list[dict[str, str]] = []
            others: list[dict[str, str]] = []
            for item in raw_list or []:
                mid = str(item.get("id") if isinstance(item, dict) else item or "").strip()
                if not mid or mid in seen or (official and models_table.is_ended(mid)):
                    continue
                seen.add(mid)
                entry = {"id": mid, "name": mid}
                if "tts" in mid.lower():
                    tts_first.append(entry)
                else:
                    others.append(entry)
            tts_first.sort(key=lambda x: x["id"].lower())
            others.sort(key=lambda x: x["id"].lower())
            combined = tts_first + others
            if not combined:
                return {
                    "ok": True,
                    "provider": "openai_tts",
                    "source": "preset",
                    "models": presets,
                    "warning": "조회된 모델이 없어 기본 목록을 표시해요.",
                }
            return {"ok": True, "provider": "openai_tts", "source": "remote", "models": combined, "warning": models_table.voice_ending({**cfg, "tts_enabled": True, "tts_provider": prov, "openai_tts_base_url": base})}
        except Exception as exc:
            return {
                "ok": True,
                "provider": "openai_tts",
                "source": "preset",
                "models": presets,
                "warning": llm_client.redact(f"원격 모델 조회 실패로 기본 목록을 표시해요: {exc}", secrets),
            }

    raise TTSError("지원하지 않는 TTS 공급자예요.", 400)


def list_tts_voices(
    cfg: dict[str, Any],
    provider: str = "",
    api_key: str = "",
    base_url: str = "",
    timeout: int = 15,
) -> dict[str, Any]:
    """선택한 TTS 공급자의 보이스(화자) 목록을 조회합니다."""
    prov = str(provider or cfg.get("tts_provider") or "browser").strip().lower()
    key = str(api_key or "").strip()
    secrets = [key] if key else []

    if prov == "browser":
        return {"ok": True, "provider": "browser", "source": "preset", "voices": [], "warning": ""}

    if prov == "elevenlabs":
        if not key:
            raise TTSError("ElevenLabs API 키를 먼저 입력하거나 저장해 주세요.", 400)
        url = f"{_ELEVENLABS_BASE}/v1/voices"
        try:
            resp = _http_get(url, headers={"xi-api-key": key}, timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise TTSError(llm_client.redact(f"ElevenLabs 보이스 조회 실패: {describe_network_error(exc)} ({exc})", secrets), 502) from exc
        if 300 <= resp.status_code < 400:
            _close_resp(resp)
            raise TTSError("ElevenLabs 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
        if resp.status_code >= 400:
            raise TTSError(f"ElevenLabs 보이스 조회 실패 ({resp.status_code}): {_extract_http_error(resp, secrets)}", resp.status_code)
        try:
            raw = response_json(resp)
        except Exception as exc:
            raise TTSError("ElevenLabs 보이스 응답을 JSON으로 해석하지 못했어요.", 502) from exc
        items = raw.get("voices") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        voices: list[dict[str, str]] = []
        for v in items or []:
            if not isinstance(v, dict):
                continue
            vid = str(v.get("voice_id") or v.get("id") or "").strip()
            if not vid:
                continue
            name = str(v.get("name") or vid).strip()
            cat = str(v.get("category") or "").strip().lower()
            prev = str(v.get("preview_url") or "").strip()
            labels = v.get("labels") if isinstance(v.get("labels"), dict) else {}
            lang = str(labels.get("language") or v.get("language") or "").strip()
            voices.append({"id": vid, "name": name, "category": cat, "preview_url": prev, "lang": lang})

        def _vrank(item: dict[str, str]) -> tuple[int, str]:
            cat = item["category"]
            if cat == "cloned":
                return (0, item["name"].lower())
            if cat == "generated":
                return (1, item["name"].lower())
            return (2, item["name"].lower())

        voices.sort(key=_vrank)
        return {"ok": True, "provider": "elevenlabs", "source": "remote", "voices": voices, "warning": ""}

    if prov == "openai_tts":
        presets = _openai_preset_voices()
        base = _check_http_url(base_url or cfg.get("openai_tts_base_url") or "https://api.openai.com/v1")
        host = (urllib.parse.urlsplit(base).hostname or "").strip().lower()
        if host == "api.openai.com":
            return {"ok": True, "provider": "openai_tts", "source": "preset", "voices": presets, "warning": ""}
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        try:
            resp = _http_get(f"{base}/audio/voices", headers=headers, timeout=timeout, allow_redirects=False)
            if 300 <= resp.status_code < 400:
                _close_resp(resp)
                return {
                    "ok": True,
                    "provider": "openai_tts",
                    "source": "preset",
                    "voices": presets,
                    "warning": "커스텀 보이스 조회의 리디렉션 응답(3xx)이 차단되어 기본 10종을 표시해요.",
                }
            if resp.status_code >= 400:
                return {
                    "ok": True,
                    "provider": "openai_tts",
                    "source": "preset",
                    "voices": presets,
                    "warning": f"커스텀 보이스 조회 실패({resp.status_code})로 기본 10종을 표시해요.",
                }
            data = response_json(resp)
            raw_list = data if isinstance(data, list) else (data.get("voices") or data.get("data") or [] if isinstance(data, dict) else [])
            voices: list[dict[str, str]] = []
            for item in raw_list:
                if isinstance(item, str) and item.strip():
                    vid = item.strip()
                    voices.append({"id": vid, "name": vid, "category": "custom", "preview_url": "", "lang": ""})
                elif isinstance(item, dict):
                    vid = str(item.get("id") or item.get("voice_id") or item.get("name") or "").strip()
                    if vid:
                        voices.append(
                            {
                                "id": vid,
                                "name": str(item.get("name") or vid).strip(),
                                "category": str(item.get("category") or "custom").strip(),
                                "preview_url": str(item.get("preview_url") or "").strip(),
                                "lang": str(item.get("lang") or item.get("language") or "").strip(),
                            }
                        )
            if voices:
                return {"ok": True, "provider": "openai_tts", "source": "remote", "voices": voices, "warning": ""}
            return {"ok": True, "provider": "openai_tts", "source": "preset", "voices": presets, "warning": "보이스가 없어 기본 10종을 표시해요."}
        except Exception as exc:
            return {
                "ok": True,
                "provider": "openai_tts",
                "source": "preset",
                "voices": presets,
                "warning": llm_client.redact(f"커스텀 보이스 조회 실패로 기본 10종을 표시해요: {exc}", secrets),
            }

    if prov == "voicevox":
        base = _check_http_url(base_url or cfg.get("voicevox_base_url") or "http://127.0.0.1:50021")
        try:
            resp = _http_get(f"{base}/speakers", timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise TTSError(llm_client.redact(f"VOICEVOX 연결 실패: {describe_network_error(exc)} ({exc})", secrets), 502) from exc
        if 300 <= resp.status_code < 400:
            raise TTSError("VOICEVOX 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
        if resp.status_code >= 400:
            raise TTSError(f"VOICEVOX 화자 조회 실패 ({resp.status_code}): {_extract_http_error(resp, secrets)}", resp.status_code)
        try:
            raw = response_json(resp)
        except Exception as exc:
            raise TTSError("VOICEVOX 화자 응답을 JSON으로 해석하지 못했어요.", 502) from exc
        voices: list[dict[str, str]] = []
        for sp in raw if isinstance(raw, list) else []:
            if not isinstance(sp, dict):
                continue
            sp_name = str(sp.get("name") or "").strip()
            for st in sp.get("styles") or []:
                if not isinstance(st, dict) or st.get("id") is None:
                    continue
                st_id = str(st["id"]).strip()
                st_name = str(st.get("name") or "").strip()
                label = f"{sp_name} ({st_name})" if (sp_name and st_name) else (sp_name or st_name or st_id)
                voices.append({"id": st_id, "name": label, "category": "local", "preview_url": "", "lang": "ja"})
        return {"ok": True, "provider": "voicevox", "source": "remote", "voices": voices, "warning": ""}

    raise TTSError("지원하지 않는 TTS 공급자예요.", 400)


def _is_link_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
    except OSError:
        return True
    jfn = getattr(path, "is_junction", None)
    if callable(jfn):
        try:
            if bool(jfn()):
                return True
        except OSError:
            return True
    return False


def _resolve_safe_cache_dir(cache_dir: Path | str | None) -> Path | None:
    if not cache_dir:
        return None
    try:
        raw = Path(cache_dir)
    except (TypeError, ValueError):
        return None
    if _is_link_or_junction(raw):
        return None
    try:
        if not raw.exists() or not raw.is_dir():
            return None
        base = raw.resolve()
    except OSError:
        return None
    if base == base.parent or base.is_relative_to(_PROJECT_ROOT):
        return None
    if _is_link_or_junction(base):
        return None
    try:
        if not base.is_dir():
            return None
    except OSError:
        return None
    return base


def _iter_cache_audio_entries_locked(base: Path) -> tuple[list[tuple[float, int, Path]], int]:
    files: list[tuple[float, int, Path]] = []
    total_bytes = 0
    try:
        children = list(base.iterdir())
    except OSError:
        return files, 0
    for p in children:
        if _is_link_or_junction(p) or p.suffix.lower() not in (".mp3", ".wav"):
            continue
        try:
            st = p.lstat()
            if not stat.S_ISREG(st.st_mode):
                continue
            rp = p.resolve()
            if rp.parent != base or rp.is_relative_to(_PROJECT_ROOT):
                continue
            sz = max(0, int(st.st_size))
            files.append((float(st.st_mtime), sz, p))
            total_bytes += sz
        except OSError:
            pass
    return files, total_bytes


def get_cache_stats(cache_dir: Path | str) -> dict[str, int]:
    """TTS 디스크 캐시 폴더의 정규 오디오(.mp3/.wav) 파일 수와 총 크기를 반환합니다."""
    with _CACHE_LOCK:
        base = _resolve_safe_cache_dir(cache_dir)
        if base is None:
            return {
                "files": 0,
                "bytes": 0,
                "max_files": int(_MAX_CACHE_FILES),
                "max_bytes": int(_MAX_CACHE_BYTES),
            }
        files, total_bytes = _iter_cache_audio_entries_locked(base)
        return {
            "files": len(files),
            "bytes": int(total_bytes),
            "max_files": int(_MAX_CACHE_FILES),
            "max_bytes": int(_MAX_CACHE_BYTES),
        }


def clear_cache(cache_dir: Path | str) -> dict[str, int]:
    """TTS 디스크 캐시 폴더의 정규 오디오(.mp3/.wav) 파일만 안전하게 삭제합니다."""
    removed_files = 0
    freed_bytes = 0
    with _CACHE_LOCK:
        base = _resolve_safe_cache_dir(cache_dir)
        if base is None:
            return {"removed_files": 0, "freed_bytes": 0}
        files, _ = _iter_cache_audio_entries_locked(base)
        for _, _, target in files:
            try:
                if _is_link_or_junction(target):
                    continue
                st = target.lstat()
                if not stat.S_ISREG(st.st_mode):
                    continue
                rp = target.resolve()
                if rp.parent != base or rp.is_relative_to(_PROJECT_ROOT):
                    continue
                target.unlink()
                removed_files += 1
                freed_bytes += max(0, int(st.st_size))
            except OSError:
                pass
    return {"removed_files": removed_files, "freed_bytes": freed_bytes}


def _may_exceed_cache_limit(base: Path) -> bool:
    """합성할 때마다 파일별 경로 검증을 돌지 않도록 개수·크기만 먼저 빠르게 셉니다."""
    count = 0
    total = 0
    try:
        with os.scandir(base) as it:
            for entry in it:
                count += 1
                total += entry.stat(follow_symlinks=False).st_size
    except OSError:
        return True
    return count > _MAX_CACHE_FILES or total > _MAX_CACHE_BYTES


def _prune_cache_locked(cache_dir: Path) -> None:
    base = _resolve_safe_cache_dir(cache_dir)
    if base is None:
        return
    if not _may_exceed_cache_limit(base):
        return
    files, total_bytes = _iter_cache_audio_entries_locked(base)
    if len(files) <= _MAX_CACHE_FILES and total_bytes <= _MAX_CACHE_BYTES:
        return
    files.sort(key=lambda x: x[0])
    remaining = len(files)
    for _, sz, old_p in files:
        if remaining <= _MAX_CACHE_FILES and total_bytes <= _MAX_CACHE_BYTES:
            break
        try:
            if _is_link_or_junction(old_p):
                continue
            st = old_p.lstat()
            if not stat.S_ISREG(st.st_mode):
                continue
            rp = old_p.resolve()
            if rp.parent == base and not rp.is_relative_to(_PROJECT_ROOT):
                old_p.unlink(missing_ok=True)
                remaining -= 1
                total_bytes = max(0, total_bytes - sz)
        except OSError:
            pass


def synthesize_speech(
    cfg: dict[str, Any],
    data_dir: Path | str,
    text: str,
    speaker: str = "",
    voice_id: str = "",
    lang: str = "",
    provider: str = "",
    api_key: str = "",
    timeout: int = 30,
) -> tuple[bytes, str, bool]:
    """텍스트를 음성 바이트로 합성하고 (bytes, content_type, cache_hit)를 반환합니다."""
    clean = strip_text_for_tts(text)
    if not clean:
        raise TTSError("낭독할 텍스트가 없어요.", 400)

    prov = str(provider or cfg.get("tts_provider") or "browser").strip().lower()
    if prov == "browser":
        raise TTSError("브라우저 내장 음성은 서버 합성을 사용하지 않아요.", 400)
    if prov not in ("elevenlabs", "openai_tts", "voicevox"):
        raise TTSError("지원하지 않는 TTS 공급자예요.", 400)

    vmap = cfg.get("tts_voice_map") or {}
    sp_entry: Any = None
    if isinstance(vmap, dict):
        sp_entry = vmap.get(str(speaker or "").strip())
        if not isinstance(sp_entry, dict) and speaker:
            try:
                from . import config as _cfg_mod

                sp_entry = _cfg_mod.resolve_speaker_mapping(vmap, speaker)
            except Exception:
                sp_entry = None
    if not isinstance(sp_entry, dict):
        sp_entry = {}

    vid = (
        str(voice_id or "").strip()
        or str(sp_entry.get("voice_id") or "").strip()
        or str(cfg.get("tts_default_voice") or "").strip()
    )
    resolved_lang = (
        str(lang or "").strip().lower()
        or str(sp_entry.get("lang") or "").strip().lower()
        or str(cfg.get("tts_lang") or "").strip().lower()
    )
    if resolved_lang == "same" or resolved_lang not in ("ja", "ko", "en"):
        resolved_lang = ""

    speed = get_effective_tts_speed(prov, cfg.get("tts_speed", 1.0))
    key = str(api_key or "").strip()
    secrets = [key] if key else []

    ext = "wav" if prov == "voicevox" else "mp3"
    content_type = "audio/wav" if prov == "voicevox" else "audio/mpeg"

    cache_spec: dict[str, Any] = {
        "provider": prov,
        "text": clean,
        "speed": speed,
        "lang": resolved_lang,
    }

    if prov == "elevenlabs":
        if not key:
            raise TTSError("ElevenLabs API 키를 먼저 입력하거나 저장해 주세요.", 400)
        if not _ELEVENLABS_VOICE_ID_RE.fullmatch(vid):
            raise TTSError("올바른 ElevenLabs 보이스 ID가 필요해요.", 400)
        model_id = str(cfg.get("elevenlabs_model") or models_table.ELEVENLABS_TTS).strip() or models_table.ELEVENLABS_TTS
        def _unit_float(val: Any, default: float) -> float:
            if isinstance(val, bool) or val is None:
                return default
            try:
                f = float(val)
            except (TypeError, ValueError):
                return default
            if not math.isfinite(f):
                return default
            return round(max(0.0, min(1.0, f)), 3)

        stability = _unit_float(cfg.get("elevenlabs_stability", 1.0), 1.0)
        similarity = _unit_float(cfg.get("elevenlabs_similarity", 1.0), 1.0)
        style = _unit_float(cfg.get("elevenlabs_style", 0.0), 0.0)
        speaker_boost = bool(cfg.get("elevenlabs_speaker_boost", True))
        text_norm = str(cfg.get("elevenlabs_text_norm") or "auto").strip().lower()
        if text_norm not in ("auto", "on", "off"):
            text_norm = "auto"
        cache_spec.update(
            {
                "voice": vid,
                "model": model_id,
                "stability": stability,
                "similarity": similarity,
                "style": style,
                "boost": speaker_boost,
                "norm": text_norm,
            }
        )
    elif prov == "openai_tts":
        base = _check_http_url(cfg.get("openai_tts_base_url") or "https://api.openai.com/v1")
        if not key and not is_local_url(base):
            raise TTSError("OpenAI TTS API 키를 먼저 입력하거나 저장해 주세요.", 400)
        model_id = str(cfg.get("openai_tts_model") or models_table.OPENAI_TTS).strip() or models_table.OPENAI_TTS
        eff_voice = vid or "alloy"
        cache_spec.update({"base": base, "voice": eff_voice, "model": model_id})
    else:
        base = _check_http_url(cfg.get("voicevox_base_url") or "http://127.0.0.1:50021")
        speaker_id = vid or "1"
        if not _VOICEVOX_SPEAKER_RE.fullmatch(speaker_id):
            raise TTSError("VOICEVOX 화자 ID는 숫자여야 해요.", 400)
        cache_spec.update({"base": base, "voice": speaker_id})

    digest = hashlib.sha256(json.dumps(cache_spec, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:24]
    cache_dir = Path(data_dir) / "tts-cache"
    if _is_link_or_junction(cache_dir):
        raise TTSError("올바르지 않은 캐시 경로예요.", 500)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_base = cache_dir.resolve()
    raw_cache_file = cache_base / f"{digest}.{ext}"
    if _is_link_or_junction(raw_cache_file):
        raise TTSError("올바르지 않은 캐시 경로예요.", 500)
    cache_file = raw_cache_file.resolve()
    if cache_file.parent != cache_base:
        raise TTSError("올바르지 않은 캐시 경로예요.", 500)

    flight_key = str(cache_file)
    wait_limit = max(5.0, float(timeout) + 5.0)
    my_flight: dict[str, Any] | None = None
    while True:
        wait_flight: dict[str, Any] | None = None
        with _CACHE_LOCK:
            if not _is_link_or_junction(raw_cache_file) and cache_file.is_file():
                try:
                    data = cache_file.read_bytes()
                    if _is_audio(data):
                        os.utime(cache_file, None)
                        return data, content_type, True
                except OSError:
                    pass
            now_m = time.monotonic()
            existing = _IN_FLIGHT.get(flight_key)
            if existing is not None and not existing["event"].is_set() and now_m > float(existing.get("deadline", 0.0)):
                _IN_FLIGHT.pop(flight_key, None)
                existing = None
            if existing is not None:
                wait_flight = existing
            else:
                my_flight = {
                    "event": threading.Event(),
                    "audio": None,
                    "error": None,
                    "deadline": now_m + wait_limit + 5.0,
                }
                _IN_FLIGHT[flight_key] = my_flight
                break
        wait_flight["event"].wait(timeout=wait_limit)
        if wait_flight["event"].is_set():
            if wait_flight["error"] is not None:
                err = wait_flight["error"]
                if isinstance(err, TTSError):
                    raise TTSError(str(err), err.status_code) from None
                raise TTSError(llm_client.redact(str(err) or "TTS 합성이 중단되었어요.", secrets), 502) from None
            if wait_flight["audio"] is not None:
                return wait_flight["audio"], content_type, True
        else:
            with _CACHE_LOCK:
                if _IN_FLIGHT.get(flight_key) is wait_flight and not wait_flight["event"].is_set() and time.monotonic() > float(wait_flight.get("deadline", 0.0)):
                    _IN_FLIGHT.pop(flight_key, None)
            raise TTSError(f"TTS 응답 시간이 초과됐어요 ({timeout}초).", 504)

    try:
        try:
            if prov == "elevenlabs":
                url = f"{_ELEVENLABS_BASE}/v1/text-to-speech/{urllib.parse.quote(vid, safe='')}?output_format=mp3_44100_128"
                payload: dict[str, Any] = {
                    "text": clean,
                    "model_id": cache_spec["model"],
                    "voice_settings": {
                        "stability": cache_spec["stability"],
                        "similarity_boost": cache_spec["similarity"],
                        "style": cache_spec["style"],
                        "use_speaker_boost": cache_spec["boost"],
                        "speed": speed,
                    },
                    "apply_text_normalization": cache_spec["norm"],
                }
                if resolved_lang in ("ja", "ko", "en"):
                    payload["language_code"] = resolved_lang
                resp = _http_post(
                    url,
                    headers={"xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
                    json=payload,
                    timeout=timeout,
                    allow_redirects=False,
                    stream=True,
                )
                if 300 <= resp.status_code < 400:
                    _close_resp(resp)
                    raise TTSError("ElevenLabs 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
                if resp.status_code >= 400:
                    err_txt = _extract_http_error(resp, secrets)
                    _close_resp(resp)
                    raise TTSError(f"ElevenLabs 합성 실패 ({resp.status_code}): {err_txt}", resp.status_code)
                audio = _read_audio(resp, "ElevenLabs", secrets)
            elif prov == "openai_tts":
                headers = {"Content-Type": "application/json"}
                if key:
                    headers["Authorization"] = f"Bearer {key}"
                payload = {
                    "model": cache_spec["model"],
                    "input": clean,
                    "voice": cache_spec["voice"],
                    "response_format": "mp3",
                    "speed": speed,
                }
                resp = _http_post(
                    f"{cache_spec['base']}/audio/speech",
                    headers=headers,
                    json=payload,
                    timeout=timeout,
                    allow_redirects=False,
                    stream=True,
                )
                if 300 <= resp.status_code < 400:
                    _close_resp(resp)
                    raise TTSError("OpenAI TTS 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
                if resp.status_code >= 400:
                    err_txt = _extract_http_error(resp, secrets)
                    _close_resp(resp)
                    raise TTSError(f"OpenAI TTS 합성 실패 ({resp.status_code}): {err_txt}", resp.status_code)
                audio = _read_audio(resp, "OpenAI TTS", secrets)
            else:
                q_resp = _http_post(
                    f"{cache_spec['base']}/audio_query",
                    params={"text": clean, "speaker": cache_spec["voice"]},
                    timeout=timeout,
                    allow_redirects=False,
                )
                if 300 <= q_resp.status_code < 400:
                    raise TTSError("VOICEVOX 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
                if q_resp.status_code >= 400:
                    raise TTSError(f"VOICEVOX 쿼리 실패 ({q_resp.status_code}): {_extract_http_error(q_resp, secrets)}", q_resp.status_code)
                query_obj = response_json(q_resp)
                if not isinstance(query_obj, dict):
                    raise TTSError("VOICEVOX 쿼리 응답 형식이 올바르지 않아요.", 502)
                query_obj["speedScale"] = speed
                s_resp = _http_post(
                    f"{cache_spec['base']}/synthesis",
                    params={"speaker": cache_spec["voice"]},
                    json=query_obj,
                    timeout=timeout,
                    allow_redirects=False,
                    stream=True,
                )
                if 300 <= s_resp.status_code < 400:
                    _close_resp(s_resp)
                    raise TTSError("VOICEVOX 리디렉션 응답(3xx)은 보안상 차단되었어요.", 502)
                if s_resp.status_code >= 400:
                    err_txt = _extract_http_error(s_resp, secrets)
                    _close_resp(s_resp)
                    raise TTSError(f"VOICEVOX 합성 실패 ({s_resp.status_code}): {err_txt}", s_resp.status_code)
                audio = _read_audio(s_resp, "VOICEVOX", secrets)
        except TTSError:
            raise
        except requests.Timeout as exc:
            raise TTSError(llm_client.redact(f"TTS 응답 시간이 초과됐어요 ({timeout}초).", secrets), 504) from exc
        except requests.RequestException as exc:
            raise TTSError(llm_client.redact(f"TTS 네트워크 오류: {describe_network_error(exc)} ({exc})", secrets), 502) from exc
        except Exception as exc:
            raise TTSError(llm_client.redact(f"TTS 처리 중 오류가 발생했어요: {exc}", secrets), 502) from exc

        if not audio:
            raise TTSError("TTS 서버가 빈 오디오를 반환했어요.", 502)

        with _CACHE_LOCK:
            try:
                atomic_write_bytes(cache_file, audio, durable=False)
                _prune_cache_locked(cache_dir)
            except OSError:
                pass

        assert my_flight is not None
        my_flight["audio"] = audio
        return audio, content_type, False
    except BaseException as exc:
        if my_flight is not None:
            my_flight["error"] = exc
        raise
    finally:
        if my_flight is not None:
            with _CACHE_LOCK:
                if _IN_FLIGHT.get(flight_key) is my_flight:
                    _IN_FLIGHT.pop(flight_key, None)
            my_flight["event"].set()
