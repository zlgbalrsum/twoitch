"""OpenAI 호환 / Gemini 네이티브 / Vertex AI(SA) LLM 클라이언트, 시크릿 마스킹, 응답 파서."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Iterable
import urllib.parse

import requests

from . import models as models_table
from . import speed
from .config import is_local_url
from .netutil import (
    AppSession,
    OUT_OF_CREDIT_MESSAGE,
    CancelledCall,
    call_cancellable,
    describe_http_error,
    describe_network_error,
    is_out_of_credit,
    is_stale_connection_error,
    iter_cancellable,
    mount_cancellable,
    response_json,
    response_text,
)

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-+/=]{6,}", re.IGNORECASE)
_GOOG_KEY_HDR_RE = re.compile(r"(x-goog-api-key\s*[:=]\s*)[A-Za-z0-9._\-+/=]{6,}", re.IGNORECASE)
_XI_KEY_HDR_RE = re.compile(r"(xi-api-key\s*[:=]\s*)[A-Za-z0-9._\-+/=]{6,}", re.IGNORECASE)
_KEY_QUERY_RE = re.compile(r"([?&](?:api_?key|key|token)=)[^&\s'\"]+", re.IGNORECASE)
_PEM_RE = re.compile(
    "-----" + "BEGIN " + r"[A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?" + "-----" + "END " + r"[A-Z0-9 ]*PRIVATE KEY-----",
    re.IGNORECASE,
)
_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)
_LINE_SPEAKER_RE = re.compile(r"^\s*([^:\n：]{1,28}?)\s*[:：]\s*(.+?)\s*$")
_LINE_BULLET_RE = re.compile(r"^(?:[-•]\s*|\*\s+)+")  # 별표는 *행동* 일 수 있어 뒤가 띄어 있을 때만 떼어요.
_LINE_MARK_RE = re.compile(r"\*{1,3}|_{1,3}")
_HIST_SPEAKER_TAG_RE = re.compile(r"^\s*(?:\[[^\]]{1,24}\]\s*)+")
_HIST_LEADING_EMOJI_RE = re.compile(r"^[\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D]+")

_OPENAI_COMPANION_TTS_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "companion_reply",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "messages": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "speaker": {"type": "string"},
                            "text": {"type": "string"},
                            "tts": {"type": "string"},
                        },
                        "required": ["speaker", "text", "tts"],
                        "additionalProperties": False,
                    },
                }
            },
            "required": ["messages"],
            "additionalProperties": False,
        },
    },
}
_GEMINI_COMPANION_TTS_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "messages": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "speaker": {"type": "STRING"},
                    "text": {"type": "STRING"},
                    "tts": {"type": "STRING"},
                },
                "required": ["speaker", "text", "tts"],
            },
        }
    },
    "required": ["messages"],
}
_PILOT_ACTION_ENUM = ["click", "double_click", "right_click", "scroll", "key", "wait", "ask_user"]
_PILOT_KEY_ENUM = ["", "space", "enter", "escape", "up", "down", "left", "right"]
_PILOT_DIRECTION_ENUM = ["", "up", "down"]


def _build_openai_companion_schema(tts_required: bool, pilot_enabled: bool) -> dict[str, Any]:
    if tts_required and not pilot_enabled:
        return _OPENAI_COMPANION_TTS_SCHEMA
    msg_props: dict[str, Any] = {
        "speaker": {"type": "string"},
        "text": {"type": "string"},
    }
    msg_req = ["speaker", "text"]
    if tts_required:
        msg_props["tts"] = {"type": "string"}
        msg_req.append("tts")
    root_props: dict[str, Any] = {
        "messages": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": msg_props,
                "required": msg_req,
                "additionalProperties": False,
            },
        }
    }
    root_req = ["messages"]
    if pilot_enabled:
        root_props["action"] = {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": list(_PILOT_ACTION_ENUM)},
                "x": {"type": "number"},
                "y": {"type": "number"},
                "key": {"type": "string", "enum": list(_PILOT_KEY_ENUM)},
                "direction": {"type": "string", "enum": list(_PILOT_DIRECTION_ENUM)},
                "amount": {"type": "integer"},
                "reason": {"type": "string"},
                "needs_confirm": {"type": "boolean"},
            },
            "required": ["type", "x", "y", "key", "direction", "amount", "reason", "needs_confirm"],
            "additionalProperties": False,
        }
        root_req.append("action")
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "companion_pilot_reply" if pilot_enabled else "companion_reply",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": root_props,
                "required": root_req,
                "additionalProperties": False,
            },
        },
    }


def _build_gemini_companion_schema(tts_required: bool, pilot_enabled: bool) -> dict[str, Any]:
    if tts_required and not pilot_enabled:
        return _GEMINI_COMPANION_TTS_SCHEMA
    msg_props: dict[str, Any] = {
        "speaker": {"type": "STRING"},
        "text": {"type": "STRING"},
    }
    msg_req = ["speaker", "text"]
    if tts_required:
        msg_props["tts"] = {"type": "STRING"}
        msg_req.append("tts")
    root_props: dict[str, Any] = {
        "messages": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": msg_props,
                "required": msg_req,
            },
        }
    }
    root_req = ["messages"]
    if pilot_enabled:
        root_props["action"] = {
            "type": "OBJECT",
            "properties": {
                "type": {"type": "STRING", "enum": list(_PILOT_ACTION_ENUM)},
                "x": {"type": "NUMBER"},
                "y": {"type": "NUMBER"},
                # Gemini 는 고를 값에 빈 글자가 있으면 400 으로 거절해요. 대신 두 칸을 안 채워도 되게 합니다.
                "key": {"type": "STRING", "enum": [k for k in _PILOT_KEY_ENUM if k]},
                "direction": {"type": "STRING", "enum": [d for d in _PILOT_DIRECTION_ENUM if d]},
                "amount": {"type": "INTEGER"},
                "reason": {"type": "STRING"},
                "needs_confirm": {"type": "BOOLEAN"},
            },
            "required": ["type", "x", "y", "amount", "reason", "needs_confirm"],
        }
        root_req.append("action")
    return {
        "type": "OBJECT",
        "properties": root_props,
        "required": root_req,
    }

_VERTEX_SCOPE = "https://www.googleapis.com/auth/cloud-platform"
_THINKING_LIMIT_MSG = (
    "사고(추론) 토큰으로 최대 출력(max_tokens)을 모두 써서 본문이 비었습니다. "
    "설정에서 최대 출력 토큰을 늘려 주세요 (예: 4096~8192)."
)
_GEMINI_SAFETY_REASONS = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}

_MAX_COMPLETION_RE = re.compile(r"^(?:gpt-(?:[5-9]|\d{2,})|o[1-9])")
_GPT_VERSION_RE = re.compile(r"^gpt-(\d+)(?:\.(\d+))?(?=-|$)")
_GPT_VISION_RE = re.compile(r"^gpt-(?:4o|4\.1|4-turbo|4-vision|[5-9]|\d{2,})")
_NON_CHAT_MODEL_TOKENS = (
    "embedding",
    "whisper",
    "tts",
    "dall-e",
    "moderation",
    "realtime",
    "transcribe",
    "babbage",
    "davinci",
    "audio",
)
_CHAT_MODEL_PRIORITY = (
    "gpt-6",
    "gpt-5",
    "gemini-4",
    "gemini-3",
    "claude-5",
    "claude-4",
    "o4",
    "o3",
    "gpt-4.1",
    "gpt-4o",
    "gemini-2.5",
)
_NON_VISION_TOKENS = (
    "o1-mini",
    "o1-preview",
    "deepseek-chat",
    "deepseek-reasoner",
    "deepseek-r1",
    "deepseek-v3",
    "embedding",
    "gpt-3.5",
    "babbage",
    "davinci",
    "whisper",
    "tts",
    "moderation",
)
_VISION_PREFIXES = (
    "o3",
    "o4",
    "gemini-",
    "claude-3",
    "claude-4",
    "claude-5",
    "claude-sonnet",
    "claude-opus",
    "claude-haiku",
    "grok-",
    "llama-4",
)


def _uses_max_completion_tokens(model: str) -> bool:
    """OpenAI 추론/신세대 계열(gpt-5+/o1~o9) 여부를 판별합니다."""
    seg = str(model or "").strip().lower().rsplit("/", 1)[-1]
    return bool(_MAX_COMPLETION_RE.match(seg))


def _takes_cache_marks(model: str) -> bool:
    """지시문 덩이마다 캐시 표시를 받는 모델인지(gpt-5.6 부터). 그 전 모델은 표시 없이도 앞에서부터 맞춰 봐요."""
    found = _GPT_VERSION_RE.match(str(model or "").strip().lower())
    return bool(found) and (int(found.group(1)), int(found.group(2) or 0)) >= (5, 6)


def _is_saver(cfg: dict[str, Any]) -> bool:
    """「아끼기」를 골랐는지. 칸이 없거나 모르는 값이면 예전과 똑같은 요청을 보내요."""
    return str(cfg.get("vision_cost") or "").strip().lower() == "saver"


def _marked_system_messages(system_prompt: str) -> list[dict[str, Any]]:
    """지시문을 「카드」와 「나머지」로 나눠 끝마다 캐시 표시를 답니다. 나눌 자리를 모르면 빈 목록.

    한 지시문 안에서 조각만 나누면 캐시가 안 먹어서 지시문 자체를 둘로 보내요.
    """
    cut = int(getattr(system_prompt, "fixed_len", 0) or 0)
    if not 0 < cut < len(system_prompt):
        return []
    return [
        {"role": "system", "content": [{"type": "text", "text": text, "prompt_cache_breakpoint": {"mode": "explicit"}}]}
        for text in (system_prompt[:cut], system_prompt[cut:])
    ]


def _join_system_messages(payload: dict[str, Any]) -> None:
    """나눠 둔 지시문을 예전처럼 하나로 되돌리고 캐시 칸을 뺍니다."""
    if payload.pop("prompt_cache_options", None) is None:
        return
    marked = [m for m in payload["messages"] if m.get("role") == "system"]
    whole = "".join(part["text"] for m in marked for part in m["content"])
    payload["messages"] = [{"role": "system", "content": whole}, *payload["messages"][len(marked) :]]


def _infer_vision(model_id: str) -> bool | None:
    seg = str(model_id or "").strip().lower().rsplit("/", 1)[-1]
    if not seg:
        return None
    if any(tok in seg for tok in _NON_VISION_TOKENS):
        return False
    if _GPT_VISION_RE.match(seg) or seg.startswith(_VISION_PREFIXES) or "-vl" in seg or "vision" in seg:
        return True
    return None


def _is_excluded_openai_model(model_id: str) -> bool:
    low = str(model_id or "").strip().lower()
    return any(tok in low for tok in _NON_CHAT_MODEL_TOKENS)


def _model_sort_key(item: dict[str, Any]) -> tuple[int, str]:
    mid = str(item.get("id") or "").strip().lower()
    seg = mid.rsplit("/", 1)[-1]
    for idx, pref in enumerate(_CHAT_MODEL_PRIORITY):
        if seg.startswith(pref):
            return (idx, mid)
    return (50, mid)
_DEFAULT_TOKEN_URI = "https://oauth2.googleapis.com/token"
_CREATE_NO_WINDOW = 0x08000000

_NODE_RS256_SCRIPT = (
    "const fs=require('fs'),c=require('crypto');"
    "const p=JSON.parse(fs.readFileSync(0,'utf8'));"
    "process.stdout.write(c.sign('RSA-SHA256',Buffer.from(p.data,'utf8'),p.key).toString('base64url'));"
)

_token_cache_lock = threading.Lock()
_token_cache: dict[str, tuple[str, float]] = {}

_SCHEMA_CACHE_MAX = 256
_schema_cache_lock = threading.Lock()
_schema_fallback_cache: dict[tuple[str, str, str, str], str] = {}
_thinking_cache_lock = threading.Lock()
_thinking_unsupported_cache: set[tuple[str, str, str]] = set()
_media_cache_lock = threading.Lock()
_media_unsupported_cache: set[tuple[str, str, str]] = set()
_MEDIA_ERROR_RE = re.compile(r"media[_\s]?resolution", re.IGNORECASE)
# 구글은 칸 이름을 안 적고 「잘못된 인자」라고만 답할 때도 있어요. 거절당한 요청은 값이 안 나가서 빼고 한 번 더 보내요.
# 진짜 까닭이 다른 칸일 수도 있어, 크기 칸만 빼서 통했을 때만 기억해요.
_VAGUE_REFUSAL_RE = re.compile(r"request contains an invalid argument", re.IGNORECASE)
REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high")  # 설정에서 고를 수 있는 생각 정도. 빈 값은 보내지 않음
_GEMINI_THINKING_BUDGETS: dict[str, int] = {
    "none": 0,
    "minimal": 1024,
    "low": 1024,
    "medium": 4096,
    "high": 8192,
}
_THINKING_ERROR_RE = re.compile(
    r"thinking_?config|thinking_?budget|thinking_?level|unknown\s+name\s+\"thinking|thinking\s+is\s+not\s+supported|"
    r"invalid.*thinking|reasoning_effort",
    re.IGNORECASE,
)
_ORIG_REQUESTS_POST = requests.post
_ORIG_REQUESTS_GET = requests.get
_ORIG_REQUESTS_SESSION = requests.Session
_http_local = threading.local()
_stream_cache_lock = threading.Lock()
_stream_unsupported_cache: set[tuple[str, str, str]] = set()
_openai_param_lock = threading.Lock()
_openai_param_fixes: dict[tuple[str, str], frozenset[str]] = {}
_PARAM_REJECT_RE = re.compile(
    r"not\s+support|unsupported|deprecated|unknown|unrecognized|unexpected|extra\s+inputs|not\s+permitted|"
    r"not\s+allowed|cannot\s+both|only\s+the\s+default|incompatible|instead",
    re.IGNORECASE,
)
_VALUE_REJECT_RE = re.compile(r"invalid\s+value|(?:supported|allowed|valid)\s+values|must\s+be\s+one\s+of|expected\s+one\s+of", re.IGNORECASE)
_ALLOWED_VALUES_RE = re.compile(r"(?:values\s+are|one\s+of)\b(.*)", re.IGNORECASE | re.DOTALL)
_EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
_TRUNCATED_MSG = "답변이 최대 출력 토큰에 걸려 뒷부분이 잘렸어요. 설정에서 최대 토큰을 늘려 주세요."
_RETRYABLE_STATUS = frozenset({429, 502, 503, 504, 529})
_STALE_RETRY_SEC = 2.0
_STREAM_ERROR_RE = re.compile(
    r"\bstream(?:ing)?\b.*(?:not\s+supported|unsupported|invalid|disabled|unknown|denied|not\s+allowed)|"
    r"(?:not\s+supported|unsupported|unknown\s+name|invalid).*\bstream(?:ing)?\b|"
    r"streamGenerateContent|alt=sse",
    re.IGNORECASE,
)
_SCHEMA_ERROR_RE = re.compile(
    r"response_format|response_?schema|json_schema|json_object|structured[\s_]+output|"
    r"additionalproperties|strict\s+mode|schema|unsupported\s+format|grammar",
    re.IGNORECASE,
)
_JSON_STRUCT_LINE_RE = re.compile(
    r"""^["']?(?:messages|speaker|text|tts|action|type|x|y|key|direction|amount|reason|needs_confirm)["']?\s*:""",
    re.IGNORECASE,
)
_JSON_PUNCT_ONLY_RE = re.compile(r"^[\s{}\[\],:]+$")
_EXCLUDED_FALLBACK_SPEAKERS = frozenset(
    {
        "http",
        "https",
        "speaker",
        "text",
        "messages",
        "action",
        "type",
        "reason",
        "needs_confirm",
        "key",
        "direction",
        "amount",
        "x",
        "y",
        "tts",
    }
)


class LLMError(RuntimeError):
    """마스킹된 LLM 호출 오류."""

    def __init__(self, message: str, status_code: int | None = None, code: str = "", retry_after: float | None = None,
                 *, response_accepted: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code  # 서버가 준 오류 이름 (예: flex_unavailable)
        self.retry_after = retry_after
        self.response_accepted = response_accepted


def clear_token_cache() -> None:
    """메모리에 캐시된 OAuth2 액세스 토큰을 모두 비웁니다."""
    with _token_cache_lock:
        _token_cache.clear()


def clear_schema_cache() -> None:
    """메모리에 캐시된 스키마 폴백 결과를 모두 비웁니다."""
    with _schema_cache_lock:
        _schema_fallback_cache.clear()


def clear_thinking_cache() -> None:
    """메모리에 캐시된 thinkingConfig 미지원 목록을 모두 비웁니다."""
    with _thinking_cache_lock:
        _thinking_unsupported_cache.clear()


def clear_media_cache() -> None:
    """그림 크기 칸을 거절한 서버 목록을 비웁니다."""
    with _media_cache_lock:
        _media_unsupported_cache.clear()


def clear_param_cache() -> None:
    """모델별로 기억해 둔 OpenAI 매개변수 조정 결과를 비웁니다."""
    with _openai_param_lock:
        _openai_param_fixes.clear()


def _openai_error_param(resp: requests.Response) -> str:
    """오류에 딸려 온 칸 이름(error.param)을 읽습니다. 없으면 빈 값."""
    try:
        err = response_json(resp).get("error")
        return str(err.get("param") or "") if isinstance(err, dict) else ""
    except Exception:
        return ""


def _effort_value_fix(low: str, param: str, current: str) -> str:
    """생각 깊이의 「값」을 거절한 오류면, 서버가 된다고 한 값 가운데 가장 가까운 것으로 바꾸는 조정 이름을 돌려줍니다."""
    if not _VALUE_REJECT_RE.search(low):
        return ""
    listed = _ALLOWED_VALUES_RE.search(low)
    allowed = [v for v in _EFFORT_ORDER if v != current and listed and re.search(rf"\b{v}\b", listed.group(1))]
    named = "effort" in (param or low)
    if not named and (param or not allowed or not re.search(rf"['\"`]{re.escape(current)}['\"`]", low)):
        return ""
    if not allowed:
        return f"effort_{current}_low" if current in ("none", "minimal") else "drop_reasoning_effort"
    at = _EFFORT_ORDER.index(current) if current in _EFFORT_ORDER else 0
    # 똑같이 가까우면 덜 드는 쪽을 고르되, 생각을 아예 끄는 none 은 마지막이에요.
    nearest = min(allowed, key=lambda v: (abs(_EFFORT_ORDER.index(v) - at), v == "none"))
    return f"effort_{current}_{nearest}"


def _openai_param_fix(detail: str, payload: dict[str, Any], param: str = "") -> str:
    """서버가 특정 매개변수를 거부한 오류면 어떤 조정이 필요한지 이름을 반환합니다."""
    param = str(param or "").lower()
    if "prompt_cache_options" in payload and "prompt_cache" in f"{detail or ''} {param}".lower():
        return "join_system"
    if "reasoning_effort" in payload:
        fix = _effort_value_fix(str(detail or "").lower(), param, str(payload["reasoning_effort"]))
        if fix:
            return fix
    low = f"{detail or ''} {param}".lower()
    if not _PARAM_REJECT_RE.search(low):
        return ""
    if "max_tokens" in payload and "max_completion_tokens" in low:
        return "use_max_completion_tokens"
    if "max_completion_tokens" in payload and "max_completion_tokens" in low:
        return "use_max_tokens"
    if "reasoning_effort" in payload and ("reasoning_effort" in low or "reasoning.effort" in low or "reasoning effort" in low):
        # 칸이 아니라 값만 거절한 것이면 빼지 않고 「낮음」으로 올려요. 빼면 모델 기본값(대개 보통)으로 더 오래 생각해요.
        if payload["reasoning_effort"] in ("none", "minimal") and re.search(r"\bvalues?\b", low):
            return f"effort_{payload['reasoning_effort']}_low"
        return "drop_reasoning_effort"
    if "top_p" in payload and "top_p" in low:
        return "drop_top_p"
    if "temperature" in payload and "temperature" in low:
        return "drop_temperature"
    return ""


def _apply_openai_param_fixes(payload: dict[str, Any], fixes: Iterable[str]) -> dict[str, Any]:
    out = dict(payload)
    fixes = list(fixes)
    effort_done = False
    for fix in fixes:
        if fix == "use_max_completion_tokens" and "max_tokens" in out:
            out["max_completion_tokens"] = out.pop("max_tokens")
        elif fix == "use_max_tokens" and "max_completion_tokens" in out:
            out["max_tokens"] = out.pop("max_completion_tokens")
        elif fix == "join_system":
            _join_system_messages(out)
        elif fix.startswith("effort_"):
            if effort_done or "reasoning_effort" not in out:
                continue
            effort_done = True
            # none → minimal → low 처럼 두 번 옮긴 기억은 끝까지 따라가요(순서와 상관없이, 돌고 돌지는 않게).
            steps = dict(f.split("_")[1:] for f in fixes if f.startswith("effort_"))
            for _ in steps:
                out["reasoning_effort"] = steps.get(out.get("reasoning_effort"), out.get("reasoning_effort"))
        elif fix.startswith("drop_"):
            out.pop(fix[len("drop_") :], None)
    return out


def _forget_access_token(token: str) -> None:
    """서버가 거부한 액세스 토큰을 캐시에서 지워 새로 발급받게 합니다."""
    with _token_cache_lock:
        for cache_key in [k for k, (tok, _exp) in _token_cache.items() if tok == token]:
            _token_cache.pop(cache_key, None)


def _http_error_message(status: int, detail: str) -> str:
    hint = describe_http_error(status, detail)
    return f"{hint} (HTTP {status}: {detail})" if hint else f"HTTP {status}: {detail}"


def _network_error_message(prefix: str, exc: BaseException) -> str:
    return f"{prefix}: {describe_network_error(exc)} ({str(exc)[:200]})"


def clear_stream_cache() -> None:
    """스트리밍 미지원 엔드포인트 캐시를 초기화합니다."""
    with _stream_cache_lock:
        _stream_unsupported_cache.clear()


def _get_http_session() -> requests.Session:
    if requests.Session is not _ORIG_REQUESTS_SESSION:
        return requests.Session()
    sess = getattr(_http_local, "session", None)
    if sess is None or not isinstance(sess, _ORIG_REQUESTS_SESSION):
        sess = AppSession()
        mount_cancellable(sess)
        _http_local.session = sess
    return sess


def _http_post(url: str, *, fresh: bool = False, **kwargs: Any) -> requests.Response:
    """fresh 면 쉬던 연결을 버리고 새 연결로 보냅니다(서버가 이미 닫은 연결을 잡을 일이 없어요)."""
    if requests.post is not _ORIG_REQUESTS_POST:
        return requests.post(url, **kwargs)
    sess = _get_http_session()
    if fresh:
        sess.close()
    return sess.post(url, **kwargs)


def _http_get(url: str, **kwargs: Any) -> requests.Response:
    if requests.get is not _ORIG_REQUESTS_GET:
        return requests.get(url, **kwargs)
    return _get_http_session().get(url, **kwargs)


def _close_resp(resp: Any) -> None:
    close_fn = getattr(resp, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _get_header_ci(resp: Any, name: str) -> str:
    hdrs = getattr(resp, "headers", None)
    if hdrs is None:
        return ""
    target = name.lower()
    if hasattr(hdrs, "items"):
        try:
            for k, v in hdrs.items():
                if str(k).lower() == target and isinstance(v, str):
                    return v.strip()
        except Exception:
            pass
    if hasattr(hdrs, "get"):
        val = hdrs.get(name) or hdrs.get(target) or ""
        return val.strip() if isinstance(val, str) else ""
    return ""


def _loads(raw: str) -> Any:
    """모델이 문자열 안에 줄바꿈·탭을 그대로 넣어도 읽을 수 있는 관대한 JSON 해석입니다."""
    return json.loads(_restore_text_key(raw), strict=False)


_JSON_STR = r'"(?:[^"\\]|\\.)*"'
_MISSING_TEXT_KEY_RE = re.compile(rf'(\{{\s*(?:"(?:speaker|tts)"\s*:\s*(?:{_JSON_STR}|null)\s*,\s*)+)(?={_JSON_STR}\s*[,}}])', re.DOTALL)


def _is_unfinished_json(raw: str) -> bool:
    body = re.sub(r"^```\w*|```$", "", strip_think_block(raw).strip()).strip()
    if not body.startswith("{"):
        return False
    try:
        _loads(body)
        return False
    except ValueError:
        return True


def _restore_text_key(raw: str) -> str:
    """{"speaker":"이름","대사"} · {"speaker":"이름","tts":"소리","대사"} 처럼 "text" 이름표만 빠진 답을 되살립니다. 올바른 JSON 에는 없는 꼴이라 멀쩡한 답은 그대로예요."""
    return _MISSING_TEXT_KEY_RE.sub(r'\1"text":', raw)


_THINK_OPEN_RE = re.compile(r"^\s*<(think|thinking|thought|reasoning)>", re.IGNORECASE)
_THINK_CLOSE_RE = re.compile(r"</(?:think|thinking|thought|reasoning)>\s*", re.IGNORECASE)
_THINK_TAG_MAX = len("<reasoning>")
_ANSWER_START_RE = re.compile(r"(?:```\w*\s*)?\{\s*\"")


def strip_think_block(text: str) -> str:
    """추론 모델이 본문 맨 앞에 붙인 <think>…</think> 생각 과정을 떼어 냅니다."""
    raw = str(text or "")
    closes = list(_THINK_CLOSE_RE.finditer(raw))
    if _THINK_OPEN_RE.match(raw):
        return raw[closes[0].end() :] if closes else ""
    # 여는 태그를 빼고 닫는 태그만 보내는 서버도 있습니다. 생각 글에 JSON 초안이 섞여 있으면
    # 태그 바로 뒤에서 진짜 답이 시작할 때만 뗍니다(답 글 속에 적힌 태그 글자는 건드리지 않아요).
    if closes and '"messages"' not in raw[: closes[0].start()] and not raw.lstrip().startswith(("{", "[", chr(96))):
        return raw[closes[0].end() :]
    for close in reversed(closes):
        if _ANSWER_START_RE.match(raw, close.end()):
            return raw[close.end() :]
    return raw


class _ThinkFilter:
    """스트리밍 조각에서 맨 앞 생각 블록만 걸러 내고 나머지는 그대로 흘려보냅니다."""

    def __init__(self) -> None:
        self._state = "probe"
        self._buf = ""

    def feed(self, chunk: str) -> str:
        if self._state == "pass":
            return chunk
        self._buf += chunk
        if self._state == "probe":
            head = self._buf.lstrip()
            if not head:
                return ""
            if _THINK_OPEN_RE.match(head):
                self._state = "think"
            elif head.startswith("<") and ">" not in head and len(head) < _THINK_TAG_MAX:
                return ""
            elif head[0] in "{[`<":
                self._state = "pass"
                out, self._buf = self._buf, ""
                return out
            else:
                # 답(JSON)이 아닌 글로 시작하면 여는 태그가 빠진 생각일 수 있어 닫는 태그가 올 때까지 내보내지 않아요.
                # 태그가 끝내 없으면 완성된 답을 읽는 단계에서 그대로 처리돼요.
                self._state = "think"
        m = _THINK_CLOSE_RE.search(self._buf)
        if m is None:
            # 닫는 태그가 조각 사이에 걸칠 수 있어 끝부분만 남깁니다.
            self._buf = self._buf[-(_THINK_TAG_MAX + 1) :]
            return ""
        self._state = "pass"
        out, self._buf = self._buf[m.end() :], ""
        return out


def _is_stream_error(resp: requests.Response) -> bool:
    if resp.status_code == 501:
        return True
    detail = _extract_error_detail(resp)
    return bool(detail and _STREAM_ERROR_RE.search(detail))


def _to_gemini_stream_url(url: str) -> str:
    out = url.replace(":generateContent", ":streamGenerateContent", 1) if ":generateContent" in url else url
    parts = urllib.parse.urlsplit(out)
    qs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    if not any(k.lower() == "alt" for k, _ in qs):
        sep = "&" if parts.query else "?"
        out = f"{out}{sep}alt=sse"
    return out


_NOT_KEY_RE = re.compile(r"[^\w.-]")


class IncrementalMessageExtractor:
    """스트리밍 JSON 청크에서 루트 "messages" 배열의 완성 객체와 부분 "text" 드래프트를 추출합니다."""

    _SIMPLE_ESCAPES: dict[str, str] = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "b": "\b",
        "f": "\f",
        "n": "\n",
        "r": "\r",
        "t": "\t",
    }

    def __init__(self, on_message: Any = None, on_text_delta: Any = None) -> None:
        self._on_message = on_message if callable(on_message) else None
        self._on_text_delta = on_text_delta if callable(on_text_delta) else None
        self._root_seen = False
        self._done = False
        self._depth = 0
        self._top_arr_depth = 0
        self._in_str = False
        self._escape = False
        self._expect_root_key = False
        self._capturing_key = False
        self._key_buf: list[str] = []
        self._last_key = ""
        self._after_root_colon = False
        self._in_messages_array = False
        self._msg_arr_depth = 0
        self._capturing_obj = False
        self._obj_depth = 0
        self._obj_buf: list[str] = []
        self._reset_obj_field_state()
        self.count = 0

    def _reset_obj_field_state(self) -> None:
        self._obj_arr_depth = 0
        self._obj_expect_key = True
        self._obj_capturing_key = False
        self._obj_key_buf: list[str] = []
        self._obj_last_key = ""
        self._obj_after_colon = False
        self._obj_capturing_field = ""  # "", "speaker", "text"
        self._obj_speaker_raw: list[str] = []
        self._obj_speaker_so_far = ""
        self._obj_text_decoded: list[str] = []
        self._obj_u_buf: str | None = None
        self._obj_high_surrogate: int | None = None
        self._obj_text_dirty = False
        self._obj_last_emitted_text = ""
        self._obj_last_emitted_speaker = ""
        self._obj_key_may_be_text = False  # speaker · tts 바로 뒤 이름표 자리 — "text" 가 빠지면 대사가 여기 와요

    def _flush_text_delta(self) -> None:
        if self._on_text_delta is None or not self._obj_text_dirty:
            return
        self._obj_text_dirty = False
        cur_text = "".join(self._obj_text_decoded)
        cur_speaker = self._obj_speaker_so_far
        if not cur_text.strip() or (cur_text == self._obj_last_emitted_text and cur_speaker == self._obj_last_emitted_speaker):
            return
        self._obj_last_emitted_text = cur_text
        self._obj_last_emitted_speaker = cur_speaker
        try:
            self._on_text_delta(self.count, cur_speaker, cur_text)
        except Exception:
            pass

    def _start_text(self, decoded: str) -> None:
        """"text" 이름표가 빠져 이름표 자리에 온 글을 대사로 돌립니다."""
        self._obj_key_may_be_text = False
        self._obj_text_decoded = [c for c in decoded if not "\ud800" <= c <= "\udfff"]
        self._obj_u_buf = None
        self._obj_high_surrogate = None
        self._obj_text_dirty = True

    def _promote_key_to_text(self) -> None:
        """이름표 자리의 글이 이름표일 수 없으면(띄어쓰기 · 문장 부호 · 긴 글) 다 오기 전에 대사로 흘려보냅니다."""
        try:
            decoded = json.loads(f'"{"".join(self._obj_key_buf)}"', strict=False)
        except ValueError:
            return  # \uXXXX 가 아직 덜 왔어요
        if "\ud800" <= decoded[-1:] <= "\udbff" or not (_NOT_KEY_RE.search(decoded) or re.search(r"[가-힣ぁ-ヿ一-龥]{5}", decoded)):
            return
        self._obj_key_buf.clear()
        self._obj_capturing_key = False
        self._obj_capturing_field = "text"
        self._start_text(decoded)

    def _append_text_decoded_char(self, ch: str) -> None:
        if self._obj_u_buf is not None:
            if ch in "0123456789abcdefABCDEF":
                self._obj_u_buf += ch
                if len(self._obj_u_buf) == 4:
                    code = int(self._obj_u_buf, 16)
                    self._obj_u_buf = None
                    if 0xD800 <= code <= 0xDBFF:
                        self._obj_high_surrogate = code
                    elif 0xDC00 <= code <= 0xDFFF:
                        if self._obj_high_surrogate is not None:
                            cp = 0x10000 + ((self._obj_high_surrogate - 0xD800) << 10) + (code - 0xDC00)
                            self._obj_high_surrogate = None
                            self._obj_text_decoded.append(chr(cp))
                            self._obj_text_dirty = True
                    else:
                        self._obj_high_surrogate = None
                        self._obj_text_decoded.append(chr(code))
                        self._obj_text_dirty = True
            else:
                self._obj_u_buf = None
                self._obj_high_surrogate = None
            return
        if ch == "\\":
            self._obj_high_surrogate = None
            self._escape = True
            return
        self._obj_high_surrogate = None
        self._obj_text_decoded.append(ch)
        self._obj_text_dirty = True

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        if not chunk or self._done:
            return []
        emitted: list[dict[str, Any]] = []
        track_delta = self._on_text_delta is not None
        for ch in chunk:
            if not self._root_seen:
                if ch == "{":
                    self._root_seen = True
                    self._depth = 1
                    self._expect_root_key = True
                continue
            if self._capturing_obj:
                self._obj_buf.append(ch)
                if self._in_str:
                    if self._escape:
                        self._escape = False
                        if track_delta:
                            if self._obj_capturing_key:
                                self._obj_key_buf.append(ch)
                                if self._obj_key_may_be_text:
                                    self._promote_key_to_text()
                            elif self._obj_capturing_field == "speaker":
                                self._obj_speaker_raw.append(ch)
                            elif self._obj_capturing_field == "text":
                                if ch == "u":
                                    self._obj_u_buf = ""
                                elif ch in self._SIMPLE_ESCAPES:
                                    self._obj_high_surrogate = None
                                    self._obj_text_decoded.append(self._SIMPLE_ESCAPES[ch])
                                    self._obj_text_dirty = True
                                else:
                                    self._obj_high_surrogate = None
                                    self._obj_text_decoded.append(ch)
                                    self._obj_text_dirty = True
                    elif track_delta and self._obj_capturing_field == "text" and self._obj_u_buf is not None:
                        if ch == '"':
                            self._obj_u_buf = None
                            self._obj_high_surrogate = None
                            self._in_str = False
                            self._obj_capturing_field = ""
                            self._flush_text_delta()
                        elif ch == "\\":
                            self._obj_u_buf = None
                            self._obj_high_surrogate = None
                            self._escape = True
                        else:
                            self._append_text_decoded_char(ch)
                    elif ch == "\\":
                        self._escape = True
                        if track_delta:
                            if self._obj_capturing_key:
                                self._obj_key_buf.append(ch)
                            elif self._obj_capturing_field == "speaker":
                                self._obj_speaker_raw.append(ch)
                    elif ch == '"':
                        self._in_str = False
                        if track_delta:
                            if self._obj_capturing_key:
                                raw_ok = "".join(self._obj_key_buf)
                                self._obj_key_buf.clear()
                                self._obj_capturing_key = False
                                try:
                                    dec_ok = json.loads(f'"{raw_ok}"', strict=False)
                                except Exception:
                                    dec_ok = raw_ok
                                self._obj_last_key = dec_ok if isinstance(dec_ok, str) else ""
                            elif self._obj_capturing_field == "speaker":
                                raw_sp = "".join(self._obj_speaker_raw)
                                self._obj_speaker_raw.clear()
                                self._obj_capturing_field = ""
                                try:
                                    dec_sp = json.loads(f'"{raw_sp}"', strict=False)
                                except Exception:
                                    dec_sp = raw_sp
                                if isinstance(dec_sp, str):
                                    self._obj_speaker_so_far = _plain_name(dec_sp)
                                    if self._obj_text_decoded and dec_sp.strip():
                                        self._obj_text_dirty = True
                                        self._flush_text_delta()
                            elif self._obj_capturing_field == "text":
                                self._obj_capturing_field = ""
                                self._obj_high_surrogate = None
                                self._flush_text_delta()
                    elif track_delta:
                        if self._obj_capturing_key:
                            self._obj_key_buf.append(ch)
                            if self._obj_key_may_be_text:
                                self._promote_key_to_text()
                        elif self._obj_capturing_field == "speaker":
                            self._obj_speaker_raw.append(ch)
                        elif self._obj_capturing_field == "text":
                            self._obj_high_surrogate = None
                            self._obj_text_decoded.append(ch)
                            self._obj_text_dirty = True
                else:
                    if ch == '"':
                        self._in_str = True
                        if track_delta and self._obj_depth == 1 and self._obj_arr_depth == 0:
                            if self._obj_expect_key:
                                self._obj_capturing_key = True
                                self._obj_key_buf.clear()
                                self._obj_expect_key = False
                            elif self._obj_after_colon:
                                if self._obj_last_key == "speaker":
                                    self._obj_capturing_field = "speaker"
                                    self._obj_speaker_raw.clear()
                                elif self._obj_last_key in ("text", "content", "message"):
                                    self._obj_capturing_field = "text"
                                    self._obj_text_decoded.clear()
                                    self._obj_u_buf = None
                                    self._obj_high_surrogate = None
                                    self._obj_text_dirty = False
                                self._obj_after_colon = False
                    elif ch == "{":
                        self._obj_depth += 1
                        if track_delta and self._obj_depth == 2 and self._obj_arr_depth == 0:
                            self._obj_after_colon = False
                    elif ch == "}":
                        self._obj_depth -= 1
                        if self._obj_depth == 0:
                            if track_delta:
                                if self._obj_key_may_be_text and self._obj_last_key:
                                    self._start_text(self._obj_last_key)
                                self._flush_text_delta()
                            raw_obj = "".join(self._obj_buf)
                            self._obj_buf.clear()
                            self._capturing_obj = False
                            self._reset_obj_field_state()
                            try:
                                parsed = _loads(raw_obj)
                            except Exception:
                                parsed = None
                            if isinstance(parsed, dict) and _coerce_message_list(parsed, ""):
                                self.count += 1
                                emitted.append(parsed)
                                if self._on_message is not None:
                                    try:
                                        self._on_message(parsed)
                                    except Exception:
                                        pass
                    elif track_delta and self._obj_depth == 1:
                        if ch == ":" and self._obj_arr_depth == 0:
                            self._obj_after_colon = True
                            self._obj_key_may_be_text = False
                        elif ch == "[":
                            self._obj_arr_depth += 1
                            self._obj_after_colon = False
                        elif ch == "]" and self._obj_arr_depth > 0:
                            self._obj_arr_depth -= 1
                        elif ch == "," and self._obj_arr_depth == 0:
                            if self._obj_key_may_be_text and self._obj_last_key:
                                self._start_text(self._obj_last_key)
                                self._flush_text_delta()
                            self._obj_key_may_be_text = self._obj_last_key in ("speaker", "tts") and not self._obj_text_decoded
                            self._obj_expect_key = True
                            self._obj_after_colon = False
                            self._obj_last_key = ""
                continue
            if self._in_str:
                if self._escape:
                    if self._capturing_key:
                        self._key_buf.append(ch)
                    self._escape = False
                elif ch == "\\":
                    if self._capturing_key:
                        self._key_buf.append(ch)
                    self._escape = True
                elif ch == '"':
                    self._in_str = False
                    if self._capturing_key:
                        raw_k = "".join(self._key_buf)
                        self._key_buf.clear()
                        self._capturing_key = False
                        try:
                            dec_k = json.loads(f'"{raw_k}"', strict=False)
                        except Exception:
                            dec_k = raw_k
                        self._last_key = dec_k if isinstance(dec_k, str) else ""
                else:
                    if self._capturing_key:
                        self._key_buf.append(ch)
                continue
            if self._in_messages_array:
                if ch == '"':
                    self._in_str = True
                elif ch == "{" and self._msg_arr_depth == 1:
                    self._capturing_obj = True
                    self._obj_depth = 1
                    self._obj_buf = ["{"]
                    self._reset_obj_field_state()
                elif ch == "[":
                    self._msg_arr_depth += 1
                elif ch == "]":
                    self._msg_arr_depth -= 1
                    if self._msg_arr_depth <= 0:
                        self._in_messages_array = False
                        self._msg_arr_depth = 0
                        self._last_key = ""
                continue
            if self._depth == 1:
                if ch == '"':
                    self._in_str = True
                    if self._expect_root_key and self._top_arr_depth == 0:
                        self._capturing_key = True
                        self._key_buf.clear()
                        self._expect_root_key = False
                elif ch == ":" and self._top_arr_depth == 0:
                    self._after_root_colon = True
                elif ch == "[":
                    if self._after_root_colon and self._top_arr_depth == 0 and self._last_key == "messages":
                        self._in_messages_array = True
                        self._msg_arr_depth = 1
                        self._after_root_colon = False
                    else:
                        self._top_arr_depth += 1
                        self._after_root_colon = False
                elif ch == "]" and self._top_arr_depth > 0:
                    self._top_arr_depth -= 1
                elif ch == "," and self._top_arr_depth == 0:
                    self._expect_root_key = True
                    self._after_root_colon = False
                    self._last_key = ""
                elif ch == "{":
                    self._depth = 2
                    self._after_root_colon = False
                elif ch == "}":
                    self._depth = 0
                    if not self.count:
                        self._root_seen = False
                        self._expect_root_key = self._after_root_colon = False
                        self._last_key = ""
                        continue
                    self._done = True
                    break
            else:
                if ch == '"':
                    self._in_str = True
                elif ch == "{":
                    self._depth += 1
                elif ch == "}":
                    self._depth -= 1
        if track_delta and self._capturing_obj:
            self._flush_text_delta()
        return emitted


def _is_thinking_error(resp: requests.Response) -> bool:
    detail = _extract_error_detail(resp)
    return bool(detail and _THINKING_ERROR_RE.search(detail))


def _schema_cache_base(raw_url: str) -> str:
    s = str(raw_url or "").strip()
    if not s:
        return ""
    try:
        parts = urllib.parse.urlsplit(s)
        if parts.scheme and parts.netloc:
            return f"{parts.scheme.lower()}://{parts.netloc.lower()}{parts.path.rstrip('/')}"
    except Exception:
        pass
    return s.split("?", 1)[0].rstrip("/").lower()


def _is_schema_error(resp: requests.Response) -> bool:
    detail = _extract_error_detail(resp)
    return bool(detail and _SCHEMA_ERROR_RE.search(detail))


def get_cached_tokens() -> list[str]:
    """마스킹용으로 현재 메모리에 캐시된 액세스 토큰 목록을 반환합니다."""
    with _token_cache_lock:
        return [tok for tok, _exp in _token_cache.values() if tok]


def redact(text: str, secrets: Iterable[str] | None = None) -> str:
    """에러·로그 문자열에서 API 키·프라이빗 키·토큰 원문, 앞/뒤 조각, 인증 헤더를 제거합니다."""
    out = str(text or "")
    if not out:
        return ""
    out = _PEM_RE.sub("[REDACTED_PRIVATE_KEY]", out)
    tokens: list[str] = list(get_cached_tokens())
    if secrets:
        for sec in secrets:
            s = str(sec or "").strip()
            if len(s) < 4:
                continue
            tokens.append(s)
            if "\n" in s:
                # 멀티라인 PEM 키의 개별 본문 줄도 부분 노출 방지
                for ln in s.splitlines():
                    part = ln.strip()
                    if len(part) >= 12 and not part.startswith("-----"):
                        tokens.append(part)
                continue
            quoted = urllib.parse.quote(s, safe="")
            if quoted != s:
                tokens.append(quoted)
            if len(s) >= 16:
                tokens.append(s[:12])
                tokens.append(s[-12:])
            if len(s) >= 8:
                tokens.append(s[:8])
                tokens.append(s[-8:])
    # 긴 문자열부터 치환
    for tok in sorted(set(tokens), key=len, reverse=True):
        if tok and tok in out:
            out = out.replace(tok, "[REDACTED]")
    out = _BEARER_RE.sub(r"\1[REDACTED]", out)
    out = _GOOG_KEY_HDR_RE.sub(r"\1[REDACTED]", out)
    out = _XI_KEY_HDR_RE.sub(r"\1[REDACTED]", out)
    out = _KEY_QUERY_RE.sub(r"\1[REDACTED]", out)
    return out


_MARKED_NAME_RE = re.compile(r"^(\*{1,3}|__)(?P<name>(?:(?!__)[^*])+?)\s*[:：]?\s*\1\s*[:：]?$")


def _plain_name(name: str) -> str:
    """**루나** · 루나: 처럼 꾸며 온 이름도 루나 한 사람으로 읽어요. 색과 목소리가 이름을 따라가요."""
    found = _MARKED_NAME_RE.fullmatch(name.strip())
    return (found["name"] if found else name).strip().rstrip(":：").strip()


def _coerce_message_list(obj: Any, default_speaker: str) -> list[dict[str, str]]:
    items: Any = None
    if isinstance(obj, dict):
        if isinstance(obj.get("messages"), list):
            items = obj["messages"]
        elif any(isinstance(obj.get(k), str) for k in ("text", "content", "message")):
            items = [obj]
    elif isinstance(obj, list):
        items = obj
    if not isinstance(items, list):
        return []
    result: list[dict[str, str]] = []
    for item in items:
        if isinstance(item, dict):
            speaker = _plain_name(str(item.get("speaker") or item.get("name") or "")) or default_speaker
            text = str(item.get("text") or item.get("content") or item.get("message") or "").strip()
            if text:
                entry: dict[str, str] = {"speaker": speaker[:40], "text": text}
                if isinstance(item.get("tts"), str):
                    tts_text = item["tts"].strip()[:600]
                    if tts_text:
                        entry["tts"] = tts_text
                result.append(entry)
        elif isinstance(item, str) and item.strip():
            result.append({"speaker": default_speaker, "text": item.strip()})
    return result


def _recover_incomplete_lines(body: str, default_speaker: str) -> list[dict[str, str]]:
    """끊긴 응답에서 대사만 읽어요. 조작 명령을 고쳐 만들지 않아요."""
    if not body.startswith(("{", "[")):
        return []
    closing: list[str] = []
    quoted = escape = False
    for char in body:
        if quoted:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "{[":
            closing.append("}" if char == "{" else "]")
            if len(closing) > 64:
                return []
        elif char in "}]":
            if not closing or closing.pop() != char:
                return []
    if not closing:
        return []
    if quoted:
        body = body[:-1] if escape else re.sub(r"(?<!\\)\\u[0-9a-fA-F]{0,3}$", "", body)
        body += '"'
    try:
        obj = _loads(body.rstrip().removesuffix(",") + "".join(reversed(closing)))
    except ValueError:
        return []
    if isinstance(obj, dict) and "messages" not in obj and "action" in obj:
        return []
    result = _coerce_message_list(obj, default_speaker)
    return [{k: v.encode("utf8", "ignore").decode("utf8") for k, v in item.items()} for item in result]


def _unmark_line(speaker: str, body: str) -> tuple[str, str]:
    """이름만, 이름과 쌍점, 또는 줄 전체를 굵게 쓴 표시를 짝까지 떼어요."""
    found = _LINE_MARK_RE.match(speaker)
    if found is None:
        return speaker, body
    mark, name = found[0], speaker[found.end():]
    if name.endswith(mark):
        name = name[: -len(mark)]
    elif body.startswith(mark + " ") or (mark[0] == "*" and body.startswith(mark) and body.count(mark) % 2):
        body = body[len(mark):]
    elif body.endswith(mark) and body.count(mark) % 2:
        body = body[: -len(mark)]
    elif mark[0] == "_":
        return speaker, body  # 짝이 없는 밑줄은 이름의 일부예요.
    else:
        name = name.replace(mark, "")
    return name.strip("*").strip(), body.strip()


def parse_llm_messages(raw_text: str, default_speaker: str = "동행") -> list[dict[str, str]]:
    """모델 응답에서 [{speaker, text}] 목록을 추출합니다."""
    text = _restore_text_key(strip_think_block(str(raw_text or "")).strip())
    if not text:
        return []

    candidates: list[str] = [text]
    for m in _FENCE_RE.finditer(text):
        inner = m.group(1).strip()
        if inner:
            candidates.insert(0, inner)

    for cand in candidates:
        try:
            obj = _loads(cand)
            parsed = _coerce_message_list(obj, default_speaker)
            if parsed or (isinstance(obj, dict) and isinstance(obj.get("messages"), list)):
                return parsed
        except Exception:
            pass
        # 앞뒤 잡설이 붙은 경우 첫 { ~ 마지막 } 시도
        if recovered := _recover_incomplete_lines(cand, default_speaker):
            return recovered
        lb = cand.find("{")
        rb = cand.rfind("}")
        if lb != -1 and rb > lb:
            try:
                obj = _loads(cand[lb : rb + 1])
                parsed = _coerce_message_list(obj, default_speaker)
                if parsed or (isinstance(obj, dict) and isinstance(obj.get("messages"), list)):
                    return parsed
            except Exception:
                pass

    # 코드블록 껍질 제거 후 잘린 JSON 조각 복구 시도 및 줄 단위 "화자: 대사" 폴백
    plain = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    if not plain:
        return []

    looks_like_json = plain.startswith("{") or bool(re.match(r'^\[\s*[\{"]', plain)) or bool(
        re.search(r'"(?:messages|action)"\s*:', plain)
    )
    if looks_like_json:
        if recovered := _recover_incomplete_lines(plain, default_speaker):
            return recovered
        decoder = json.JSONDecoder(strict=False)
        salvaged: list[dict[str, str]] = []
        pos = 0
        while pos < len(plain):
            brace = plain.find("{", pos)
            if brace == -1:
                break
            try:
                obj, end = decoder.raw_decode(plain, brace)
            except Exception:
                pos = brace + 1
                continue
            if isinstance(obj, dict) and isinstance(obj.get("messages"), list):
                salvaged.extend(_coerce_message_list(obj, default_speaker))
            elif isinstance(obj, dict) and any(isinstance(obj.get(k), str) for k in ("text", "content", "message")):
                if not any(k in obj for k in ("direction", "amount", "needs_confirm")):
                    salvaged.extend(_coerce_message_list(obj, default_speaker))
            pos = max(brace + 1, end)
        if salvaged:
            return salvaged

    line_msgs: list[dict[str, str]] = []
    for raw_line in re.split(r"\r\n|\r|\n", plain):
        line = _LINE_BULLET_RE.sub("", raw_line.strip()).strip()
        if not line.strip("-*•") or _JSON_PUNCT_ONLY_RE.match(line):
            continue
        if _JSON_STRUCT_LINE_RE.match(line) or line.startswith(('{"', "[{")):
            continue
        m = _LINE_SPEAKER_RE.match(line)
        if m:
            spk, body = _unmark_line(m.group(1).strip(), m.group(2).strip())
            spk, body = (part.strip('"').strip("'") for part in (spk, body))
            if spk and body and spk.lower() not in _EXCLUDED_FALLBACK_SPEAKERS and "{" not in spk and not spk.startswith("["):
                line_msgs.append({"speaker": spk[:40], "text": body})
                continue
        if looks_like_json:
            continue
        line_msgs.append({"speaker": default_speaker, "text": line})

    if line_msgs:
        return line_msgs
    if looks_like_json:
        return []
    return [{"speaker": default_speaker, "text": plain}]


def parse_llm_pilot_action(raw: str) -> dict[str, Any] | None:
    """모델 응답의 최상위 JSON 객체에서 action 딕셔너리를 추출합니다."""
    text = _restore_text_key(strip_think_block(str(raw or "")).strip())
    if not text:
        return None
    candidates: list[str] = [text]
    for m in _FENCE_RE.finditer(text):
        inner = m.group(1).strip()
        if inner:
            candidates.insert(0, inner)
    for cand in candidates:
        snippets = [cand]
        lb = cand.find("{")
        rb = cand.rfind("}")
        if lb != -1 and rb > lb and cand[lb : rb + 1] != cand:
            snippets.append(cand[lb : rb + 1])
        for snip in snippets:
            try:
                obj = _loads(snip)
            except Exception:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("action"), dict):
                return dict(obj["action"])
    # 앞뒤 잡설에 중괄호가 섞여 통째로 못 읽으면 온전한 객체만 골라 다시 찾습니다.
    decoder = json.JSONDecoder(strict=False)
    pos = text.find("{")
    while pos != -1:
        try:
            obj, end = decoder.raw_decode(text, pos)
        except ValueError:
            end = pos + 1
        else:
            if isinstance(obj, dict) and isinstance(obj.get("action"), dict):
                return dict(obj["action"])
        pos = text.find("{", end)
    return None


def _extract_error_from_dict(data: dict[str, Any]) -> str:
    err = data.get("error")
    if isinstance(err, dict):
        msg = err.get("message") or err.get("status") or ""
        if msg:
            return str(msg)[:240]
    elif isinstance(err, str) and err:
        return err[:240]
    msg = data.get("message") or data.get("detail")
    if msg:
        return str(msg)[:240]
    return ""


def _extract_error_detail(resp: requests.Response) -> str:
    try:
        data = response_json(resp)
        if isinstance(data, list) and data and isinstance(data[0], dict):
            data = data[0]
        if isinstance(data, dict):
            msg = _extract_error_from_dict(data)
            if msg:
                return msg
    except Exception:
        pass
    body = response_text(resp).strip().replace("\r", " ").replace("\n", " ")
    return body[:200] if body else (resp.reason or "요청 오류")


def _error_body(resp: requests.Response) -> str:
    try:
        return response_text(resp)
    except Exception:
        return ""


def _refusal_info(resp: requests.Response) -> dict[str, Any]:
    """거절 답에서 오류 이름과, 서버가 쉬라고 한 초를 그대로 읽습니다."""
    out: dict[str, Any] = {}
    try:
        payload = response_json(resp) or {}
        if isinstance(payload, list):
            payload = payload[0] if payload else {}
        err = payload.get("error")
        out["code"] = str(err.get("code") or "") if isinstance(err, dict) else ""
    except Exception:
        pass
    try:
        out["retry_after"] = max(0.0, float(_get_header_ci(resp, "retry-after")))
    except (TypeError, ValueError):
        pass
    return out


def _parse_retry_after(resp: requests.Response, attempt: int) -> float:
    default_wait = min(8.0, 2.0 * (2**attempt))
    hdrs = getattr(resp, "headers", None)
    raw = hdrs.get("retry-after") if hasattr(hdrs, "get") else None
    if raw is None and hasattr(hdrs, "get"):
        raw = hdrs.get("Retry-After")
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val >= 0:
            return min(8.0, val)
    elif isinstance(raw, str):
        try:
            val = float(raw.strip())
            if val >= 0:
                return min(8.0, val)
        except ValueError:
            pass
    return default_wait


def _extract_openai_parts(content: Any) -> tuple[str, bool]:
    if isinstance(content, str):
        return content, False
    if isinstance(content, list):
        parts: list[str] = []
        has_reasoning = False
        for p in content:
            if isinstance(p, dict):
                ptype = str(p.get("type") or "").strip().lower()
                if ptype == "reasoning" or p.get("thought") is True:
                    has_reasoning = True
                    continue
                if ptype in ("text", "output_text") and isinstance(p.get("text"), str):
                    parts.append(p["text"])
            elif isinstance(p, str):
                parts.append(p)
        return "".join(parts), has_reasoning
    return "", False


def read_usage(data: Any) -> dict[str, int] | None:
    """응답에 적힌 토큰 수를 한 모양으로 읽습니다. think 는 output 에 들어 있는 몫이에요."""
    if not isinstance(data, dict):
        return None

    def num(src: Any, key: str) -> int:
        val = src.get(key) if isinstance(src, dict) else None
        return int(val) if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0 else 0

    oa = data.get("usage")
    if isinstance(oa, dict):
        out = {
            "input": num(oa, "prompt_tokens"),
            "cached": num(oa.get("prompt_tokens_details"), "cached_tokens"),
            "cache_write": num(oa.get("prompt_tokens_details"), "cache_write_tokens"),
            "output": num(oa, "completion_tokens"),
            "think": num(oa.get("completion_tokens_details"), "reasoning_tokens"),
        }
        return out if out["input"] or out["output"] else None
    gem = data.get("usageMetadata")
    if isinstance(gem, dict):
        think = num(gem, "thoughtsTokenCount")
        out = {
            "input": num(gem, "promptTokenCount"),
            "cached": num(gem, "cachedContentTokenCount"),
            "cache_write": 0,
            "output": num(gem, "candidatesTokenCount") + think,
            "think": think,
        }
        return out if out["input"] or out["output"] else None
    return None


def _refusal_text(msg: dict[str, Any]) -> str:
    found = msg.get("refusal")
    if isinstance(found, str) and found:
        return found
    parts = msg.get("content")
    return "".join(str(p.get("refusal") or p.get("text") or "") for p in parts
                   if isinstance(p, dict) and p.get("type") == "refusal") if isinstance(parts, list) else ""


def _raise_empty_openai(finish_reason: Any, has_reasoning: bool, refusal: str = "") -> None:
    if refusal.strip():
        # 답 틀을 함께 보내면 거절하는 말이 본문이 아니라 refusal 칸으로 와요.
        raise LLMError(f"AI가 이 요청에는 답하지 않겠다고 했어요: {refusal.strip()[:300]}")
    fr = str(finish_reason or "").strip()
    if fr == "content_filter" or fr in _GEMINI_SAFETY_REASONS:
        raise LLMError(f"안전 필터로 응답이 차단되었습니다 ({fr}).")
    if has_reasoning or fr in ("length", "max_tokens", "MAX_TOKENS"):
        raise LLMError(_THINKING_LIMIT_MSG)
    raise LLMError(f"AI 응답 본문이 비어 있습니다 (finish_reason={fr or 'unknown'}).")


def _extract_openai_text(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        if isinstance(data.get("candidates"), list):
            return _extract_gemini_text(data)
        if data.get("error") is not None:
            err_msg = _extract_error_from_dict(data)
            if err_msg:
                raise LLMError(f"API 오류 응답: {err_msg}")
        top_keys = ", ".join(str(k) for k in list(data.keys())[:8]) or "없음"
        raise LLMError(f"응답에 choices가 비어 있습니다 (keys={top_keys}).")
    choice0 = choices[0] if isinstance(choices[0], dict) else {}
    finish_reason = choice0.get("finish_reason")
    msg = choice0.get("message")
    if not isinstance(msg, dict):
        raise LLMError("응답 메시지 형식이 올바르지 않습니다.")
    text, has_list_reasoning = _extract_openai_parts(msg.get("content"))
    has_reasoning = has_list_reasoning or bool(msg.get("reasoning_content") or msg.get("reasoning"))
    if not strip_think_block(text).strip():
        _raise_empty_openai(finish_reason, has_reasoning or bool(text.strip()), _refusal_text(msg))
    return text


def _extract_gemini_text(data: dict[str, Any]) -> str:
    cands = data.get("candidates")
    if not isinstance(cands, list) or not cands:
        block = (data.get("promptFeedback") or {}).get("blockReason") if isinstance(data, dict) else None
        if block:
            raise LLMError(f"안전 필터로 응답이 차단되었습니다 ({block}).")
        raise LLMError("응답에 candidates가 비어 있습니다.")
    cand0 = cands[0] if isinstance(cands[0], dict) else {}
    finish = str(cand0.get("finishReason") or "").strip()
    content = cand0.get("content") if isinstance(cand0.get("content"), dict) else {}
    raw_parts = content.get("parts")
    parts = raw_parts if isinstance(raw_parts, list) else []
    texts: list[str] = []
    has_thought = False
    for p in parts:
        if isinstance(p, dict):
            if p.get("thought"):
                has_thought = True
                continue
            if isinstance(p.get("text"), str):
                texts.append(p["text"])
    joined = "".join(texts)
    if not strip_think_block(joined).strip():
        if finish in _GEMINI_SAFETY_REASONS:
            raise LLMError(f"안전 필터로 응답이 차단되었습니다 ({finish}).")
        if has_thought or joined.strip() or finish == "MAX_TOKENS":
            raise LLMError(_THINKING_LIMIT_MSG)
        raise LLMError(f"AI 응답 본문이 비어 있습니다 ({finish or 'unknown'}).")
    return joined


def _parse_sse_openai_text(raw_text: str, warn: Any = None) -> str | None:
    """SSE(text/event-stream) 응답에서 choices[0].delta.content를 복원합니다."""
    if not raw_text:
        return None
    chunks: list[str] = []
    parsed_any = False
    finish_reason: Any = None
    has_reasoning = False
    refusal = ""
    block = error = ""
    for raw_line in re.split(r"\r\n|\r|\n", raw_text):  # splitlines 는 답 속의 U+2028 에서도 줄을 끊어요.
        line = raw_line.strip()
        if not line.startswith("data:"):
            continue
        payload = line[5:].strip()
        if not payload:
            continue
        if payload == "[DONE]":
            parsed_any = True
            break
        try:
            obj = json.loads(payload)
        except Exception:
            continue
        if not isinstance(obj, dict):
            continue
        parsed_any = True
        if obj.get("error"):
            error = _extract_error_from_dict(obj) or "서버가 응답을 중단했어요."
        feedback = obj.get("promptFeedback")
        if isinstance(feedback, dict):
            block = str(feedback.get("blockReason") or block)
        choices = obj.get("choices")
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            c0 = choices[0]
            if c0.get("finish_reason"):
                finish_reason = c0.get("finish_reason")
            delta = c0.get("delta")
            if isinstance(delta, dict):
                if delta.get("reasoning_content") or delta.get("reasoning"):
                    has_reasoning = True
                refusal += _refusal_text(delta)
                part_txt, list_rsn = _extract_openai_parts(delta.get("content"))
                if list_rsn:
                    has_reasoning = True
                if part_txt:
                    chunks.append(part_txt)
        elif isinstance(obj.get("candidates"), list) and obj["candidates"]:
            cand0 = obj["candidates"][0] if isinstance(obj["candidates"][0], dict) else {}
            if cand0.get("finishReason"):
                finish_reason = cand0.get("finishReason")
            parts = (cand0.get("content") or {}).get("parts") if isinstance(cand0.get("content"), dict) else None
            if isinstance(parts, list):
                for p in parts:
                    if isinstance(p, dict):
                        if p.get("thought"):
                            has_reasoning = True
                        elif isinstance(p.get("text"), str):
                            chunks.append(p["text"])
    if not parsed_any:
        return None
    joined = "".join(chunks)
    if not strip_think_block(joined).strip():
        if error:
            raise LLMError(f"API 스트리밍 오류: {error}")
        if block:
            raise LLMError(f"안전 필터로 응답이 차단되었습니다 ({block}).")
        _raise_empty_openai(finish_reason, has_reasoning or bool(joined.strip()), refusal)
    if callable(warn):
        if error or block or refusal or finish_reason == "content_filter" or finish_reason in _GEMINI_SAFETY_REASONS:
            warn("서버가 응답을 멈춰 받은 대사까지만 보여 드려요.")
        elif str(finish_reason or "").lower() in ("length", "max_tokens"):
            warn(_TRUNCATED_MSG)
    return joined


def _format_history_text(item: dict[str, Any]) -> str:
    role = item.get("role", "")
    text = str(item.get("text") or item.get("content") or "").strip()
    if not text:
        return ""
    if role == "assistant":
        raw_spk = str(item.get("speaker") or "").strip()
        spk = _HIST_LEADING_EMOJI_RE.sub("", _HIST_SPEAKER_TAG_RE.sub("", raw_spk)).strip() or raw_spk
        if spk:
            return f"{spk}: {text}"
    return text


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


_NODE_MISSING_MSG = (
    "Vertex 서비스 계정 직접 서명에는 Node.js 설치가 필요합니다. "
    "Cloudflare 중계서버를 쓰시면 OpenAI 호환 또는 Gemini 공식 탭을 이용하세요."
)


def sign_rs256_via_node(private_key: str, signing_input: str, timeout: int = 10) -> str:
    """Node.js crypto.sign(RSA-SHA256)으로 서명합니다. 키는 stdin으로만 전달합니다."""
    node_bin = shutil.which("node")
    if not node_bin:
        raise LLMError(_NODE_MISSING_MSG)
    payload = json.dumps({"key": private_key, "data": signing_input}).encode("utf-8")
    kwargs: dict[str, Any] = {
        "input": payload,
        "capture_output": True,
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = _CREATE_NO_WINDOW
    try:
        proc = subprocess.run([node_bin, "-e", _NODE_RS256_SCRIPT], **kwargs)
    except FileNotFoundError as exc:
        raise LLMError(_NODE_MISSING_MSG) from exc
    except subprocess.TimeoutExpired as exc:
        raise LLMError("Vertex AI 서비스 계정 서명 시간이 초과되었습니다.") from exc
    except OSError as exc:
        raise LLMError(redact(f"Vertex AI 서명 프로세스 실행 실패: {exc}", [private_key])) from exc

    if proc.returncode != 0:
        err_out = proc.stderr.decode("utf-8", errors="replace").strip()
        short = redact(err_out, [private_key])[:200]
        raise LLMError(f"Vertex AI RS256 서명에 실패했습니다: {short or '알 수 없는 오류'}")

    sig = proc.stdout.decode("ascii", errors="strict").strip()
    if not sig:
        raise LLMError("Vertex AI RS256 서명 결과가 비어 있습니다.")
    return sig


def get_vertex_access_token(sa: dict[str, Any], timeout: int = 15) -> str:
    """서비스 계정 JWT로 OAuth2 액세스 토큰을 발급하고 메모리에만 캐시합니다."""
    if not isinstance(sa, dict):
        raise LLMError("Vertex AI 서비스 계정 정보가 올바르지 않습니다.")
    client_email = str(sa.get("client_email") or "").strip()
    private_key = str(sa.get("private_key") or "").strip()
    token_uri = str(sa.get("token_uri") or _DEFAULT_TOKEN_URI).strip() or _DEFAULT_TOKEN_URI
    private_key_id = str(sa.get("private_key_id") or "").strip()
    if not client_email or not private_key:
        raise LLMError("Vertex AI 서비스 계정에 client_email 또는 private_key가 없습니다.")

    cache_key = hashlib.sha256(
        f"{client_email}|{token_uri}|{private_key[:64]}|{private_key[-64:]}".encode("utf-8")
    ).hexdigest()
    now_mono = time.monotonic()
    with _token_cache_lock:
        cached = _token_cache.get(cache_key)
        if cached is not None and now_mono < cached[1]:
            return cached[0]

    now_epoch = int(time.time())
    header: dict[str, Any] = {"alg": "RS256", "typ": "JWT"}
    if private_key_id:
        header["kid"] = private_key_id
    claims: dict[str, Any] = {
        "iss": client_email,
        "scope": _VERTEX_SCOPE,
        "aud": token_uri,
        "iat": now_epoch,
        "exp": now_epoch + 3600,
    }
    signing_input = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    )
    signature = sign_rs256_via_node(private_key, signing_input, timeout=10)
    assertion = f"{signing_input}.{signature}"
    secrets = [private_key, client_email, assertion]

    try:
        resp = _http_post(
            token_uri,
            data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": assertion,
            },
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.Timeout as exc:
        raise LLMError(f"Vertex OAuth2 토큰 요청 시간이 초과되었습니다 ({timeout}초).") from exc
    except requests.RequestException as exc:
        raise LLMError(redact(_network_error_message("Vertex OAuth2 토큰 네트워크 오류", exc), secrets)) from exc

    if 300 <= resp.status_code < 400:
        raise LLMError(f"Vertex OAuth2 토큰 리디렉션 응답(HTTP {resp.status_code})은 보안상 차단되었습니다.", status_code=resp.status_code)

    if resp.status_code >= 400:
        detail_msg = redact(_extract_error_detail(resp), secrets)
        raise LLMError(f"Vertex OAuth2 토큰 오류 (HTTP {resp.status_code}): {detail_msg}", status_code=resp.status_code)

    try:
        data = response_json(resp)
    except Exception as exc:
        raise LLMError("Vertex OAuth2 응답을 JSON으로 해석하지 못했습니다.") from exc

    token = str(data.get("access_token") or "").strip() if isinstance(data, dict) else ""
    if not token:
        raise LLMError("Vertex OAuth2 응답에 access_token이 없습니다.")
    try:
        expires_in = int(data.get("expires_in", 3600))
    except (TypeError, ValueError):
        expires_in = 3600
    ttl = max(30, expires_in - 120)
    with _token_cache_lock:
        _token_cache[cache_key] = (token, time.monotonic() + ttl)
    return token


def vertex_project(cfg: dict[str, Any], sa: dict[str, Any]) -> str:
    """요청을 보낼 프로젝트. 키 보관함의 계정(own_project)은 설정에 적힌 다른 계정의 프로젝트로 가지 않게 자기 것을 써요."""
    return str(sa.get("own_project") or cfg.get("vertex_project_id") or sa.get("project_id") or "").strip()


def build_vertex_url(cfg: dict[str, Any], project_id: str = "") -> str:
    """Vertex AI 공식 엔드포인트 또는 커스텀 중계 URL을 생성합니다."""
    model = str(cfg.get("vertex_model") or models_table.GEMINI_CHAT).strip() or models_table.GEMINI_CHAT
    region = str(cfg.get("vertex_region") or "global").strip() or "global"
    proj = (str(project_id or "").strip() or str(cfg.get("vertex_project_id") or "").strip())
    base = str(cfg.get("vertex_base_url") or "").strip()

    mod_q = urllib.parse.quote(model, safe="")
    reg_q = urllib.parse.quote(region, safe="")
    proj_q = urllib.parse.quote(proj, safe="") if proj else ""

    if base:
        url = (
            base.replace("{model}", mod_q)
            .replace("{project}", proj_q)
            .replace("{region}", reg_q)
            .strip()
        )
        if not url.endswith(":generateContent"):
            url = f"{url.rstrip('/')}/models/{mod_q}:generateContent"
        return url

    if not proj:
        raise LLMError("Vertex AI 프로젝트 ID(vertex_project_id)가 설정되어 있지 않습니다.")
    if region == "global":
        return f"https://aiplatform.googleapis.com/v1/projects/{proj_q}/locations/global/publishers/google/models/{mod_q}:generateContent"
    return f"https://{reg_q}-aiplatform.googleapis.com/v1/projects/{proj_q}/locations/{reg_q}/publishers/google/models/{mod_q}:generateContent"


def _build_gemini_payload(
    system_prompt: str,
    hist: list[dict[str, Any]],
    user_text: str,
    b64_img: str | None,
    temperature: float,
    max_tokens: int,
    json_mode: bool = True,
    top_p: float | None = None,
    response_schema: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """AI Studio / Vertex AI / Workers 중계 공통 camelCase 요청 본문."""
    contents: list[dict[str, Any]] = []
    for h in hist:
        role_raw = h.get("role")
        if role_raw not in ("user", "assistant"):
            continue
        htxt = _format_history_text(h)
        if not htxt:
            continue
        g_role = "model" if role_raw == "assistant" else "user"
        if contents and contents[-1]["role"] == g_role:
            contents[-1]["parts"].append({"text": htxt})
        else:
            contents.append({"role": g_role, "parts": [{"text": htxt}]})

    last_parts: list[dict[str, Any]] = [{"text": user_text}]
    if b64_img is not None:
        last_parts.append({"inlineData": {"mimeType": "image/jpeg", "data": b64_img}})
    if contents and contents[-1]["role"] == "user":
        contents[-1]["parts"].extend(last_parts)
    else:
        contents.append({"role": "user", "parts": last_parts})

    gen_cfg: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    if top_p is not None:
        gen_cfg["topP"] = top_p
    if json_mode:
        gen_cfg["responseMimeType"] = "application/json"
        if response_schema is not None:
            gen_cfg["responseSchema"] = response_schema
    return {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": contents,
        "generationConfig": gen_cfg,
    }


def call_llm(
    cfg: dict[str, Any],
    api_key: str,
    system_prompt: str,
    history: list[dict[str, Any]] | None,
    user_text: str,
    image_jpeg: bytes | None = None,
    max_tokens: int | None = None,
    timeout: int = 90,
    vertex_sa: dict[str, Any] | None = None,
    vertex_proxy_key: str = "",
    json_mode: bool = True,
    max_retries: int = 2,
    _is_test: bool = False,
    tts_required: bool = False,
    tts_lang: str = "",
    output_lang: str = "",
    pilot_enabled: bool = False,
    openai_response_format: dict[str, Any] | None = None,
    gemini_response_schema: dict[str, Any] | None = None,
    pilot_confirm_choices: bool = False,
    pilot_read_mode: str | None = None,
    stream: bool = False,
    on_message: Any = None,
    on_text_delta: Any = None,
    should_cancel: Any = None,
    on_warning: Any = None,
    on_usage: Any = None,
    way: str = "standard",
    on_open: Any = None,
) -> str:
    """설정된 제공자로 LLM을 호출하고 원시 텍스트 응답을 반환합니다.

    way 는 요금 길(standard · flex), on_open 은 답이 오기 시작할 때 한 번 부릅니다. 기다리고 다시 보내는 일은 speed.py 가 맡아요.
    """
    provider = str(cfg.get("provider") or "openai_compat").strip()
    key = str(api_key or "").strip()
    proxy_key = str(vertex_proxy_key or "").strip()

    secrets: list[str] = []
    if key:
        secrets.append(key)
    if proxy_key:
        secrets.append(proxy_key)
    if isinstance(vertex_sa, dict):
        for f in ("private_key", "client_email"):
            if vertex_sa.get(f):
                secrets.append(str(vertex_sa[f]))

    temp = float(cfg.get("temperature", 0.85))
    raw_top_p = cfg.get("top_p", None)
    top_p: float | None = None
    if raw_top_p is not None and not isinstance(raw_top_p, bool) and str(raw_top_p).strip() != "":
        try:
            tp_val = float(raw_top_p)
            if tp_val == tp_val:
                top_p = round(max(0.0, min(1.0, tp_val)), 4)
        except (TypeError, ValueError):
            top_p = None
    reasoning_effort = str(cfg.get("reasoning_effort") or "").strip().lower()
    if pilot_enabled:
        pilot_re = str(cfg.get("pilot_reasoning_effort") or "").strip().lower()
        if pilot_re in REASONING_EFFORTS:
            reasoning_effort = pilot_re
    if reasoning_effort not in REASONING_EFFORTS:
        reasoning_effort = ""
    mtok = int(max_tokens if max_tokens is not None else cfg.get("max_tokens", 4096))
    if pilot_read_mode is None:
        norm_read_mode = "summary" if pilot_enabled else "off"
    else:
        norm_read_mode = str(pilot_read_mode).strip().lower()
        if norm_read_mode not in ("summary", "detailed", "off"):
            norm_read_mode = "summary" if pilot_enabled else "off"

    hist = history or []
    u_text = str(user_text or "").strip() or "React to the current game screen."
    if tts_required and not pilot_enabled:
        norm_tl = str(tts_lang or "").strip().lower()
        norm_ol = str(output_lang or "").strip().lower()
        if norm_tl == "ja" and norm_ol == "ko":
            u_text += (
                '\n[Reminder: Return JSON {"messages":[{"speaker","text","tts"}]}. '
                '"text" MUST be Korean; "tts" MUST be natural spoken Japanese (no Hangul, no stickers/emojis).]'
            )
        elif norm_tl == "ja":
            u_text += (
                '\n[Reminder: Return JSON {"messages":[{"speaker","text","tts"}]}. '
                'Include natural spoken Japanese in "tts" for every message.]'
            )
        elif norm_tl in ("ko", "en"):
            tl_name = "Korean" if norm_tl == "ko" else "English"
            u_text += (
                '\n[Reminder: Return JSON {"messages":[{"speaker","text","tts"}]}. '
                f'Include natural spoken {tl_name} in "tts" for every message.]'
            )
        else:
            u_text += '\n[Reminder: Return JSON {"messages":[{"speaker","text","tts"}]} with a "tts" field for every message.]'
    elif pilot_enabled:
        tts_hint = ""
        msg_fields = '{"speaker","text"}'
        if tts_required:
            msg_fields = '{"speaker","text","tts"}'
            norm_tl = str(tts_lang or "").strip().lower()
            norm_ol = str(output_lang or "").strip().lower()
            if norm_tl == "ja" and norm_ol == "ko":
                tts_hint = '"text" MUST be Korean and "tts" natural spoken Japanese (no Hangul/stickers/emojis). '
            elif norm_tl == "ja":
                tts_hint = 'Include natural spoken Japanese in "tts" for every message. '
            elif norm_tl in ("ko", "en"):
                tl_name = "Korean" if norm_tl == "ko" else "English"
                tts_hint = f'Include natural spoken {tl_name} in "tts" for every message. '
            else:
                tts_hint = 'Include a "tts" field for every message. '
        if pilot_confirm_choices:
            confirm_hint = 'set "needs_confirm": true or "type": "ask_user" for choices or risky/uncertain actions.'
        else:
            confirm_hint = (
                'play autonomously (use "click", "double_click", "right_click", "scroll", or "key" freely with "needs_confirm": false; '
                'only use "ask_user" or "needs_confirm": true for direct text input, irreversible destructive actions '
                'such as delete/overwrite/payment/reset/quit game, or being stuck after retries).'
            )
        if norm_read_mode == "summary":
            read_hint = " Briefly read or summarize any new on-screen text in message 1 before acting."
        elif norm_read_mode == "detailed":
            read_hint = " Faithfully read important new on-screen text in message 1 before acting."
        else:
            read_hint = ""
        u_text += (
            f'\n[Reminder: Return JSON {{"messages":[{msg_fields}],'
            '"action":{"type","x","y","key","direction","amount","reason","needs_confirm"}}. '
            f'{tts_hint}Use normalized 0.0..1.0 coordinates matching the grid overlay; '
            f'{confirm_hint}{read_hint}]'
        )
    b64_img = base64.b64encode(image_jpeg).decode("ascii") if image_jpeg else None

    if provider == "vertex_sa":
        if not isinstance(vertex_sa, dict) or not vertex_sa.get("private_key"):
            raise LLMError("Vertex AI 서비스 계정 JSON이 설정되어 있지 않습니다.")
        proj = vertex_project(cfg, vertex_sa)
        url = build_vertex_url(cfg, project_id=proj)
        access_token = get_vertex_access_token(vertex_sa, timeout=min(20, timeout))
        secrets.append(access_token)
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }
        if proxy_key:
            headers["x-goog-api-key"] = proxy_key
        payload = _build_gemini_payload(system_prompt, hist, u_text, b64_img, temp, mtok, json_mode=json_mode, top_p=top_p)
    elif provider == "gemini_native":
        if not key:
            raise LLMError("API 키가 설정되어 있지 않습니다.")
        base = str(cfg.get("gemini_base_url") or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")
        model = speed.model_of(cfg)
        mod_q = urllib.parse.quote(model, safe="")
        url = base.replace("{model}", mod_q)
        if not url.endswith(":generateContent"):
            url = f"{url}/models/{mod_q}:generateContent"
        headers = {
            "x-goog-api-key": key,
            "Content-Type": "application/json",
        }
        payload = _build_gemini_payload(system_prompt, hist, u_text, b64_img, temp, mtok, json_mode=json_mode, top_p=top_p)
    else:
        base = str(cfg.get("openai_base_url") or "https://api.openai.com/v1").strip().rstrip("/")
        if not key and not is_local_url(base):
            raise LLMError("API 키가 설정되어 있지 않습니다.")
        url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
        model = speed.model_of(cfg)
        detail = str(cfg.get("openai_detail") or "auto").strip()
        if detail not in ("auto", "low", "high"):
            detail = "auto"
        if (pilot_enabled or norm_read_mode != "off") and detail in ("auto", "low"):
            detail = "high"
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        # 캐시 표시는 공식 주소의 새 모델에만 보내요. 중계 · 사설 서버는 둘로 나눈 지시문을 거절할 수 있고 얻는 것도 없어요.
        marks_cache = _is_saver(cfg) and models_table.is_official_openai(base) and _takes_cache_marks(model)
        marked = _marked_system_messages(system_prompt) if marks_cache else []
        messages: list[dict[str, Any]] = marked or [{"role": "system", "content": system_prompt}]
        for h in hist:
            role_raw = h.get("role")
            if role_raw not in ("user", "assistant"):
                continue
            htxt = _format_history_text(h)
            if not htxt:
                continue
            messages.append({"role": role_raw, "content": htxt})

        if b64_img is not None:
            user_content: Any = [
                {"type": "text", "text": u_text},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_img}", "detail": detail}},
            ]
        else:
            user_content = u_text
        messages.append({"role": "user", "content": user_content})

        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
        }
        if marked:
            # 표시한 자리만 저장해요. 매번 바뀌는 대화와 그림에 저장 값(1.25배)을 내지 않아요.
            payload["prompt_cache_options"] = {"mode": "explicit"}
        if _uses_max_completion_tokens(model):
            payload["max_completion_tokens"] = mtok
        else:
            payload["max_tokens"] = mtok
            payload["temperature"] = temp
            if top_p is not None:
                payload["top_p"] = top_p
        if reasoning_effort and not _is_test:
            payload["reasoning_effort"] = models_table.openai_effort(model, reasoning_effort)
        param_cache_key = (_schema_cache_base(base), model.lower())
        with _openai_param_lock:
            known_fixes = _openai_param_fixes.get(param_cache_key, frozenset())
        if known_fixes:
            payload = _apply_openai_param_fixes(payload, sorted(known_fixes))

    way_conn = speed.connection(cfg)
    way_headers: dict[str, str] = {}
    if not _is_test:
        way_body, way_headers = speed.request_extras(cfg, way)
        payload.update(way_body)
        headers.update(way_headers)
        if way != "standard" and way_headers:
            # Vertex 는 정한 시간에 서버가 스스로 거절하게 하고(글이 나오기 전 거절은 값이 안 나가요) 우리는 1분 더 기다려요.
            headers["X-Server-Timeout"] = str(int(timeout))
    # 반값 길은 첫 글자까지 몇 분이 걸려요. 연결 자체가 안 되는 것은 빨리 알아차립니다.
    http_timeout: Any = timeout if way == "standard" else (min(20, timeout), timeout + (60 if way_headers else 0))

    payload_variants: list[tuple[str, dict[str, Any]]] = []
    schema_cache_key: tuple[str, str, str, str] | None = None
    think_cache_key: tuple[str, str, str] | None = None
    media_cache_key: tuple[str, str, str] | None = None
    if provider in ("gemini_native", "vertex_sa"):
        g_model = speed.model_of(cfg)
        g_base = _schema_cache_base(
            str(cfg.get("vertex_base_url") or url) if provider == "vertex_sa" else str(cfg.get("gemini_base_url") or "https://generativelanguage.googleapis.com/v1beta")
        )
        # 글을 읽거나 대신 누를 때는 작은 글자가 보여야 해서 예전 크기 그대로 보내요.
        if _is_saver(cfg) and b64_img is not None and not pilot_enabled and norm_read_mode == "off":
            m_key = (provider, g_base, g_model.lower())
            with _media_cache_lock:
                m_blocked = m_key in _media_unsupported_cache
            if not m_blocked:
                payload["generationConfig"] = {**payload["generationConfig"], "mediaResolution": "MEDIA_RESOLUTION_MEDIUM"}
                media_cache_key = m_key
        if reasoning_effort in _GEMINI_THINKING_BUDGETS and not _is_test:
            t_key = (provider, g_base, g_model.lower())
            with _thinking_cache_lock:
                t_blocked = t_key in _thinking_unsupported_cache
            if not t_blocked:
                payload["generationConfig"] = dict(payload["generationConfig"])
                payload["generationConfig"]["thinkingConfig"] = models_table.gemini_thinking_config(
                    g_model, reasoning_effort, _GEMINI_THINKING_BUDGETS
                )
                think_cache_key = t_key
        gem_schema = gemini_response_schema if gemini_response_schema is not None else (
            _build_gemini_companion_schema(tts_required, pilot_enabled)
            if (json_mode and (tts_required or pilot_enabled))
            else None
        )
        if json_mode and gem_schema is not None:
            p_schema = dict(payload)
            p_schema["generationConfig"] = dict(payload["generationConfig"])
            p_schema["generationConfig"]["responseSchema"] = gem_schema
            payload_variants = [("response_schema", p_schema), ("plain", payload)]
            if gemini_response_schema is not None:
                props_sig = ",".join(sorted(str(k) for k in (gemini_response_schema.get("properties") or {}).keys()))
                g_tag = f"gemini_custom:{props_sig}"
            else:
                g_tag = "gemini_companion_pilot" if pilot_enabled else "gemini_companion_tts"
            schema_cache_key = (provider, g_base, g_model.lower(), g_tag)
        else:
            payload_variants = [("plain", payload)]
    else:
        # 공식 OpenAI 에는 답 틀을 늘 보내요(없으면 "text" 이름표를 빠뜨린 답이 와요).
        # 중계 · 사설 서버는 틀을 받는지 알 수 없어, 꼭 필요한 음성 · 대리 플레이에서만 보냅니다.
        oa_fmt = openai_response_format if openai_response_format is not None else (
            _build_openai_companion_schema(tts_required, pilot_enabled)
            if (json_mode and (tts_required or pilot_enabled or models_table.is_official_openai(base)))
            else None
        )
        if json_mode and oa_fmt is not None:
            p_schema = dict(payload)
            p_schema["response_format"] = oa_fmt
            if oa_fmt.get("type") == "json_schema":
                p_obj = dict(payload)
                p_obj["response_format"] = {"type": "json_object"}
                payload_variants = [("json_schema", p_schema), ("json_object", p_obj), ("plain", dict(payload))]
                oa_tag = str((oa_fmt.get("json_schema") or {}).get("name") or "json_schema")
            else:
                oa_tag = str(oa_fmt.get("type") or "custom")
                payload_variants = [(oa_tag, p_schema), ("plain", dict(payload))]
            oa_base = _schema_cache_base(str(cfg.get("openai_base_url") or "https://api.openai.com/v1"))
            oa_model = str(cfg.get("openai_model") or models_table.OPENAI_CHAT).strip().lower()
            schema_cache_key = (provider, oa_base, oa_model, oa_tag)
        else:
            payload_variants = [("plain", payload)]

    initial_mode = payload_variants[0][0]
    if schema_cache_key is not None and len(payload_variants) > 1:
        with _schema_cache_lock:
            cached_mode = _schema_fallback_cache.get(schema_cache_key)
        if cached_mode:
            mode_names = [m for m, _ in payload_variants]
            if cached_mode in mode_names:
                payload_variants = payload_variants[mode_names.index(cached_mode) :]

    retries = max(0, int(max_retries))
    resp: requests.Response | None = None
    used_mode = payload_variants[0][0]
    if provider in ("gemini_native", "vertex_sa"):
        s_model = str(cfg.get("vertex_model" if provider == "vertex_sa" else "gemini_model") or models_table.GEMINI_CHAT).strip().lower()
        s_base = _schema_cache_base(
            str(cfg.get("vertex_base_url") or url) if provider == "vertex_sa" else str(cfg.get("gemini_base_url") or "https://generativelanguage.googleapis.com/v1beta")
        )
    else:
        s_model = str(cfg.get("openai_model") or models_table.OPENAI_CHAT).strip().lower()
        s_base = _schema_cache_base(str(cfg.get("openai_base_url") or "https://api.openai.com/v1"))
    stream_cache_key: tuple[str, str, str] | None = (provider, s_base, s_model) if (stream and not _is_test) else None
    use_stream = False
    if stream_cache_key is not None:
        with _stream_cache_lock:
            use_stream = stream_cache_key not in _stream_unsupported_cache

    def _mark_stream_unsupported() -> None:
        if stream_cache_key is None:
            return
        with _stream_cache_lock:
            if len(_stream_unsupported_cache) >= _SCHEMA_CACHE_MAX:
                _stream_unsupported_cache.clear()
            _stream_unsupported_cache.add(stream_cache_key)

    def _record_schema_mode() -> None:
        if schema_cache_key is not None and used_mode != initial_mode:
            with _schema_cache_lock:
                if len(_schema_fallback_cache) >= _SCHEMA_CACHE_MAX and schema_cache_key not in _schema_fallback_cache:
                    _schema_fallback_cache.clear()
                _schema_fallback_cache[schema_cache_key] = used_mode

    cancel_fn = should_cancel if callable(should_cancel) else None
    token_refreshed = False
    tried_param_fixes: set[str] = set()

    announced = False
    def _opened() -> None:
        nonlocal announced
        if not announced and callable(on_open):
            announced = True
            on_open()

    def _finish(raw_text: str) -> str:
        body = strip_think_block(raw_text)
        if not body.strip():
            raise LLMError(_THINKING_LIMIT_MSG)
        return body

    def _warn(message: str) -> None:
        if callable(on_warning):
            try:
                on_warning(message)
            except Exception:
                pass

    served_way = ""

    def _note_usage(data_obj: Any) -> None:
        found = read_usage(data_obj)
        if found is not None and callable(on_usage):
            served = speed.read_served(way_conn, data_obj) or served_way
            try:
                on_usage({**found, "served": served} if served else found)
            except Exception:
                pass

    media_doubt = False  # 칸 이름 없는 거절이라 크기 칸을 빼 보고 답을 기다리는 중

    def _remember_media_refusal() -> None:
        if media_cache_key is None:
            return
        with _media_cache_lock:
            if len(_media_unsupported_cache) >= _SCHEMA_CACHE_MAX:
                _media_unsupported_cache.clear()
            _media_unsupported_cache.add(media_cache_key)

    def _drop_gen_field(field: str, from_idx: int) -> None:
        """현재 및 이후 변형의 generationConfig 에서 거절당한 칸을 뺍니다."""
        for r_idx in range(from_idx, len(payload_variants)):
            rm, rp = payload_variants[r_idx]
            rg = rp.get("generationConfig")
            if isinstance(rg, dict) and field in rg:
                payload_variants[r_idx] = (rm, {**rp, "generationConfig": {k: v for k, v in rg.items() if k != field}})

    stream_result_text: str | None = None
    for v_idx in range(len(payload_variants)):
        v_mode, active_payload = payload_variants[v_idx]
        used_mode = v_mode
        while True:
            if cancel_fn is not None and cancel_fn():
                return ""
            if use_stream:
                if provider in ("gemini_native", "vertex_sa"):
                    req_url = _to_gemini_stream_url(url)
                    req_payload = active_payload
                else:
                    req_url = url
                    req_payload = dict(active_payload)
                    req_payload["stream"] = True
                    if models_table.is_official_openai(base):
                        # 중계 · 사설 서버는 모르는 칸이라며 거절할 수 있어 공식 주소에만 붙여요.
                        req_payload["stream_options"] = {"include_usage": True}
                post_kwargs: dict[str, Any] = {
                    "headers": headers,
                    "json": req_payload,
                    "timeout": http_timeout,
                    "allow_redirects": False,
                    "stream": True,
                }
            else:
                req_url = url
                post_kwargs = {
                    "headers": headers,
                    "json": active_payload,
                    "timeout": http_timeout,
                    "allow_redirects": False,
                }
            for attempt in range(retries + 1):
                if cancel_fn is not None and cancel_fn():
                    return ""
                sent_at = time.monotonic()
                try:
                    try:
                        resp = call_cancellable(lambda: _http_post(req_url, fresh=way != "standard", **post_kwargs), cancel_fn)
                    except requests.RequestException as exc:
                        # 반값 길은 늘 새 연결이라, 끊겼으면 서버가 요청을 받은 뒤예요. 다시 보내면 값이 두 번 나갈 수 있어요.
                        if way != "standard" or not is_stale_connection_error(exc) or time.monotonic() - sent_at > _STALE_RETRY_SEC:
                            raise
                        # 쉬는 동안 서버가 닫아 둔 연결을 잡은 경우라 새 연결로 한 번만 다시 보냅니다.
                        resp = call_cancellable(lambda: _http_post(req_url, **post_kwargs), cancel_fn)
                except CancelledCall:
                    return ""
                except requests.Timeout as exc:
                    raise LLMError(redact(f"API 응답 시간이 초과되었습니다 ({timeout}초).", secrets)) from exc
                except requests.RequestException as exc:
                    raise LLMError(redact(_network_error_message("API 네트워크 오류", exc), secrets)) from exc
                out_of_credit = resp.status_code in (400, 402, 403, 429) and is_out_of_credit(resp.status_code, _error_body(resp))
                if resp.status_code in _RETRYABLE_STATUS and attempt < retries and not out_of_credit:
                    _close_resp(resp)
                    wait_sec = _parse_retry_after(resp, attempt)
                    if cancel_fn is not None and wait_sec > 0.0:
                        deadline_w = time.monotonic() + wait_sec
                        while True:
                            if cancel_fn():
                                return ""
                            rem_w = deadline_w - time.monotonic()
                            if rem_w <= 0.0:
                                break
                            time.sleep(min(0.1, rem_w))
                    else:
                        time.sleep(wait_sec)
                    continue
                break
            assert resp is not None
            if out_of_credit:
                detail_msg = redact(_extract_error_detail(resp), secrets)
                _close_resp(resp)
                # 402 로 알려 감시 · 대리 플레이가 키 오류처럼 바로 멈추게 해요.
                raise LLMError(f"{OUT_OF_CREDIT_MESSAGE} (HTTP {resp.status_code}: {detail_msg})", status_code=402)
            if 300 <= resp.status_code < 400:
                if use_stream:
                    _close_resp(resp)
                raise LLMError(f"API 리디렉션 응답(HTTP {resp.status_code})은 보안상 차단되었습니다.", status_code=resp.status_code)
            if resp.status_code == 401 and provider == "vertex_sa" and not token_refreshed:
                # 만료·폐기된 토큰이 캐시에 남은 경우: 한 번만 새로 발급받아 다시 보냅니다.
                token_refreshed = True
                _close_resp(resp)
                _forget_access_token(access_token)
                access_token = get_vertex_access_token(vertex_sa, timeout=min(20, timeout))
                secrets.append(access_token)
                headers["Authorization"] = f"Bearer {access_token}"
                continue
            if provider == "openai_compat" and resp.status_code in (400, 422):
                fix = _openai_param_fix(_extract_error_detail(resp), active_payload, _openai_error_param(resp))
                if fix and fix not in tried_param_fixes:
                    tried_param_fixes.add(fix)
                    _close_resp(resp)
                    for r_idx in range(v_idx, len(payload_variants)):
                        rm, rp = payload_variants[r_idx]
                        payload_variants[r_idx] = (rm, _apply_openai_param_fixes(rp, (fix,)))
                    active_payload = payload_variants[v_idx][1]
                    with _openai_param_lock:
                        if len(_openai_param_fixes) >= _SCHEMA_CACHE_MAX:
                            _openai_param_fixes.clear()
                        _openai_param_fixes[param_cache_key] = _openai_param_fixes.get(param_cache_key, frozenset()) | {fix}
                    continue
            if media_doubt and resp.status_code < 400:
                media_doubt = False
                _remember_media_refusal()
            elif media_doubt and resp.status_code in (400, 422):
                media_doubt = False  # 빼도 거절됐으니 다른 까닭이 있어요. 다음에도 작은 크기로 보내 봐요.
            gen_cfg_cur = active_payload.get("generationConfig")
            if resp.status_code in (400, 422) and isinstance(gen_cfg_cur, dict) and "mediaResolution" in gen_cfg_cur:
                refusal_detail = _extract_error_detail(resp)
                named = bool(_MEDIA_ERROR_RE.search(refusal_detail))
                if named or _VAGUE_REFUSAL_RE.search(refusal_detail):
                    _close_resp(resp)
                    if named:
                        _remember_media_refusal()
                    else:
                        media_doubt = True
                    _drop_gen_field("mediaResolution", v_idx)
                    active_payload = payload_variants[v_idx][1]
                    continue
            if (
                resp.status_code in (400, 422)
                and isinstance(gen_cfg_cur, dict)
                and "thinkingConfig" in gen_cfg_cur
                and _is_thinking_error(resp)
            ):
                if use_stream:
                    _close_resp(resp)
                if think_cache_key is not None:
                    with _thinking_cache_lock:
                        if len(_thinking_unsupported_cache) >= _SCHEMA_CACHE_MAX:
                            _thinking_unsupported_cache.clear()
                        _thinking_unsupported_cache.add(think_cache_key)
                _drop_gen_field("thinkingConfig", v_idx)
                active_payload = payload_variants[v_idx][1]
                continue
            if use_stream and (
                (resp.status_code in (400, 422, 501) and _is_stream_error(resp))
                or (provider in ("gemini_native", "vertex_sa") and resp.status_code in (404, 405))
            ):
                _close_resp(resp)
                _mark_stream_unsupported()
                use_stream = False
                media_doubt = False  # 바뀐 것이 두 가지라 크기 칸 탓인지 몰라요. 다음 요청에서 가려요.
                continue
            if not use_stream and resp.status_code < 400:
                _opened()
            if use_stream and resp.status_code < 400:
                def _try_extract_nonstream_json(r_obj: Any, collected_lines: list[str] | None = None) -> str | None:
                    cands_obj: list[Any] = []
                    if collected_lines:
                        joined_raw = "\n".join(collected_lines).strip()
                        if joined_raw:
                            try:
                                cands_obj.append(json.loads(joined_raw))
                            except Exception:
                                pass
                    try:
                        cands_obj.append(response_json(r_obj))
                    except Exception:
                        pass
                    try:
                        raw_txt = response_text(r_obj)
                    except Exception:
                        raw_txt = ""  # 줄로 이미 읽은 본문은 다시 못 읽어요. 모아 둔 줄을 씁니다.
                    if raw_txt.strip():
                        try:
                            cands_obj.append(json.loads(raw_txt))
                        except Exception:
                            pass
                    for d_obj in cands_obj:
                        if isinstance(d_obj, dict):
                            try:
                                direct_text = (
                                    _extract_gemini_text(d_obj)
                                    if provider in ("gemini_native", "vertex_sa")
                                    else _extract_openai_text(d_obj)
                                )
                            except LLMError as exc:
                                answered = d_obj.get("choices") or d_obj.get("candidates") or d_obj.get("promptFeedback") or read_usage(d_obj)
                                if d_obj.get("error") and is_out_of_credit(429, json.dumps(d_obj["error"], ensure_ascii=False)):
                                    raise LLMError(f"{OUT_OF_CREDIT_MESSAGE} ({redact(str(exc), secrets)})", status_code=402) from exc
                                if not answered and (d_obj.get("error") or not ("choices" in d_obj or "candidates" in d_obj)):
                                    continue  # 답이 아니라 스트리밍을 못 한다는 알림일 수 있어요.
                                # 제대로 온 답이 비었거나 막힌 것이에요. 다시 물으면 돈만 한 번 더 들어요.
                                _note_usage(d_obj)
                                raise LLMError(redact(str(exc), secrets), status_code=r_obj.status_code) from exc
                            except Exception:
                                continue
                            _note_usage(d_obj)
                            return direct_text
                    return None

                ctype_low = _get_header_ci(resp, "content-type").lower()
                is_sse_ctype = "text/event-stream" in ctype_low
                has_iter = callable(getattr(resp, "iter_lines", None))
                if "application/json" in ctype_low or (not is_sse_ctype and not has_iter):
                    _mark_stream_unsupported()
                    use_stream = False
                    # 이미 유효한 200 JSON 본문이 왔으면 중복 과금 없이 비-스트리밍 파싱으로 폴백
                    try:
                        parsed_direct = _try_extract_nonstream_json(resp)
                    finally:
                        _close_resp(resp)
                    if parsed_direct is not None:
                        _opened()
                        _record_schema_mode()
                        return _finish(parsed_direct)
                    if way != "standard":
                        raise LLMError("AI 답을 읽지 못했어요. 값이 나갔을 수 있어 자동으로 다시 보내지 않았어요.")
                    continue
                extractor = (
                    IncrementalMessageExtractor(on_message=on_message, on_text_delta=on_text_delta)
                    if (callable(on_message) or callable(on_text_delta))
                    else None
                )
                think_filter = _ThinkFilter()

                def _feed_extractor(piece: str) -> None:
                    if extractor is None:
                        return
                    visible = think_filter.feed(piece)
                    if visible:
                        extractor.feed(visible)

                handed_off = False
                interrupted = ""
                chunks: list[str] = []
                raw_non_sse_lines: list[str] = []
                raw_non_sse_chars = 0
                tail_lines: list[str] = []
                parsed_any = False
                iter_not_iterable = False
                fallback_direct: str | None = None
                has_reasoning = False
                finish_reason: Any = None
                saw_done = False
                block_reason: str = ""
                usage_event: dict[str, Any] | None = None
                stream_error_msg: str = ""
                refusal_text = ""
                cancelled = False
                try:
                    try:
                        line_iter = resp.iter_lines(decode_unicode=False)
                        for raw_line in iter_cancellable(line_iter, resp, cancel_fn):
                            if cancel_fn is not None and cancel_fn():
                                cancelled = True
                                break
                            if not raw_line:
                                continue
                            line = (
                                raw_line.decode("utf-8", errors="replace")
                                if isinstance(raw_line, (bytes, bytearray))
                                else str(raw_line)
                            ).strip()
                            if not line.startswith("data:"):
                                if not parsed_any and raw_non_sse_chars < 2_000_000:
                                    raw_non_sse_lines.append(line)
                                    raw_non_sse_chars += len(line) + 1
                                elif parsed_any and len(tail_lines) < 50 and (tail_lines or line.startswith(("{", "["))):
                                    tail_lines.append(line)
                                continue
                            data_str = line[5:].strip()
                            if not data_str:
                                continue
                            if data_str == "[DONE]":
                                parsed_any = True
                                saw_done = True
                                break
                            try:
                                ev_obj = json.loads(data_str)
                            except Exception:
                                continue
                            if not isinstance(ev_obj, dict):
                                continue
                            parsed_any = True
                            if ev_obj.get("choices") or ev_obj.get("candidates") or ev_obj.get("error"):
                                _opened()
                            served_way = speed.read_served(way_conn, ev_obj) or served_way
                            if read_usage(ev_obj) is not None:
                                usage_event = ev_obj  # 조각마다 누계를 보내는 서버가 있어 마지막 것만 써요.
                            err_obj = ev_obj.get("error")
                            if err_obj:
                                if isinstance(err_obj, dict):
                                    em = str(err_obj.get("message") or err_obj.get("status") or err_obj).strip()
                                else:
                                    em = str(err_obj).strip()
                                if em:
                                    stream_error_msg = em[:400]
                            if provider in ("gemini_native", "vertex_sa"):
                                pf = ev_obj.get("promptFeedback")
                                if isinstance(pf, dict) and pf.get("blockReason"):
                                    block_reason = str(pf.get("blockReason"))
                                cands = ev_obj.get("candidates")
                                if isinstance(cands, list) and cands and isinstance(cands[0], dict):
                                    c0 = cands[0]
                                    if c0.get("finishReason"):
                                        finish_reason = str(c0.get("finishReason"))
                                    content = c0.get("content") if isinstance(c0.get("content"), dict) else {}
                                    parts = content.get("parts") if isinstance(content.get("parts"), list) else []
                                    for pt in parts:
                                        if isinstance(pt, dict):
                                            if pt.get("thought"):
                                                has_reasoning = True
                                                continue
                                            ptxt = pt.get("text")
                                            if isinstance(ptxt, str) and ptxt:
                                                chunks.append(ptxt)
                                                _feed_extractor(ptxt)
                            else:
                                choices = ev_obj.get("choices")
                                if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                                    c0 = choices[0]
                                    if c0.get("finish_reason"):
                                        finish_reason = c0.get("finish_reason")
                                    delta = c0.get("delta")
                                    if isinstance(delta, dict):
                                        if delta.get("reasoning_content") or delta.get("reasoning"):
                                            has_reasoning = True
                                        refusal_text += _refusal_text(delta)
                                        ptxt, list_rsn = _extract_openai_parts(delta.get("content"))
                                        if list_rsn:
                                            has_reasoning = True
                                        if ptxt:
                                            chunks.append(ptxt)
                                            _feed_extractor(ptxt)
                            if cancel_fn is not None and cancel_fn():
                                cancelled = True
                                break
                    except TypeError:
                        if not parsed_any and not chunks:
                            iter_not_iterable = True
                        else:
                            raise
                    if tail_lines and not stream_error_msg:
                        # 답을 쓰다가 서버 제한 시간이 넘으면 오류가 data: 없이 맨 끝에 붙어 와요.
                        try:
                            tail = json.loads("\n".join(tail_lines))
                            if isinstance(tail, list):
                                tail = next((v for v in tail if isinstance(v, dict) and v.get("error")), {})
                            if isinstance(tail, dict) and tail.get("error"):
                                stream_error_msg = _extract_error_from_dict(tail)
                        except (ValueError, AttributeError):
                            pass
                    if not cancelled and not parsed_any and not chunks and (iter_not_iterable or not is_sse_ctype):
                        fallback_direct = _try_extract_nonstream_json(resp, raw_non_sse_lines)
                except CancelledCall:
                    cancelled = True
                    handed_off = True
                except Exception as exc:
                    if isinstance(exc, (requests.Timeout, TimeoutError)) or "timed out" in str(exc).lower():
                        if not strip_think_block("".join(chunks)).strip():
                            # 이미 성공 응답을 받았어요. 첫 글자가 안 왔어도 요청이 처리 중일 수 있어요.
                            raise LLMError(redact(f"API 응답 시간이 초과되었습니다 ({timeout}초).", secrets),
                                           response_accepted=True) from exc
                        interrupted = "답변이 오다가 멈춰서 받은 데까지만 보여 드려요."
                    elif isinstance(exc, requests.RequestException):
                        if not strip_think_block("".join(chunks)).strip():
                            raise LLMError(redact(_network_error_message("API 네트워크 오류", exc), secrets)) from exc
                        interrupted = "답변 도중 연결이 끊겨 받은 데까지만 보여 드려요."
                    else:
                        raise
                finally:
                    if not handed_off:
                        _close_resp(resp)
                    _note_usage(usage_event)
                if cancelled:
                    return "".join(chunks)
                if fallback_direct is not None:
                    _opened()
                    _mark_stream_unsupported()
                    _record_schema_mode()
                    return _finish(fallback_direct)
                joined = "".join(chunks)
                if strip_think_block(joined).strip():
                    if stream_error_msg:
                        interrupted = redact(f"답변 도중 서버 오류가 나서 받은 데까지만 보여 드려요: {stream_error_msg}", secrets)[:300]
                    elif refusal_text or block_reason or finish_reason == "content_filter" or finish_reason in _GEMINI_SAFETY_REASONS:
                        interrupted = "서버가 응답을 멈춰 받은 대사까지만 보여 드려요."
                    elif str(finish_reason or "").lower() in ("length", "max_tokens"):
                        interrupted = _TRUNCATED_MSG
                    elif not interrupted and not finish_reason and not saw_done and _is_unfinished_json(joined):
                        # 오류 없이 조용히 끝나는 끊김이에요(중계 서버가 자주 그래요).
                        interrupted = "답변이 중간에 끊겨 받은 데까지만 보여 드려요."
                    if interrupted:
                        _warn(interrupted)
                    stream_result_text = joined
                    break
                has_reasoning = has_reasoning or bool(joined.strip())
                if iter_not_iterable or not parsed_any:
                    if way != "standard":
                        raise LLMError("AI 답이 비어 왔어요. 값이 나갔을 수 있어 자동으로 다시 보내지 않았어요.")
                    _mark_stream_unsupported()
                    use_stream = False
                    continue
                if stream_error_msg:
                    raise LLMError(redact(f"API 스트리밍 오류: {stream_error_msg}", secrets))
                if provider in ("gemini_native", "vertex_sa"):
                    if block_reason or str(finish_reason or "") in _GEMINI_SAFETY_REASONS:
                        raise LLMError(f"안전 필터로 응답이 차단되었습니다 ({block_reason or finish_reason}).")
                    if has_reasoning or str(finish_reason or "") == "MAX_TOKENS":
                        raise LLMError(_THINKING_LIMIT_MSG)
                    raise LLMError(f"AI 응답 본문이 비어 있습니다 ({finish_reason or 'unknown'}).")
                _raise_empty_openai(finish_reason, has_reasoning, refusal_text)
            break
        if stream_result_text is not None:
            _record_schema_mode()
            return _finish(stream_result_text)
        assert resp is not None
        if resp.status_code in (400, 422) and v_idx + 1 < len(payload_variants) and _is_schema_error(resp):
            if use_stream:
                _close_resp(resp)
            continue
        break
    assert resp is not None

    if resp.status_code < 400:
        _record_schema_mode()

    if resp.status_code >= 400:
        detail_msg = redact(_extract_error_detail(resp), secrets)
        refusal = _refusal_info(resp)
        if resp.status_code == 429:
            raise LLMError(
                f"AI 서버 요청이 일시적으로 많거나 한도에 도달했어요 (HTTP 429). 잠시 후 다시 시도하거나 프롬프트를 '요약'으로 낮추고 모델을 바꿔 보세요. ({detail_msg})",
                status_code=429,
                **refusal,
            )
        if resp.status_code == 503:
            raise LLMError(
                f"AI 서버가 일시적으로 혼잡해요 (HTTP 503). 잠시 후 다시 시도해 주세요. ({detail_msg})",
                status_code=503,
                **refusal,
            )
        raise LLMError(_http_error_message(resp.status_code, detail_msg), status_code=resp.status_code, **refusal)

    try:
        data = response_json(resp)
    except Exception as exc:
        hdrs = getattr(resp, "headers", None)
        raw_ct = hdrs.get("content-type", "") if hasattr(hdrs, "get") else ""
        ctype = raw_ct.strip() if isinstance(raw_ct, str) else ""
        raw_body = response_text(resp)
        if "text/event-stream" in ctype.lower() or raw_body.lstrip().startswith("data:"):
            try:
                sse_text = _parse_sse_openai_text(raw_body, _warn)
            except LLMError as sse_exc:
                raise LLMError(redact(str(sse_exc), secrets), status_code=resp.status_code) from sse_exc
            if sse_text is not None:
                for raw_line in reversed(re.split(r"\r\n|\r|\n", raw_body)):
                    try:
                        ev_obj = json.loads(raw_line.strip().removeprefix("data:"))
                    except ValueError:
                        continue
                    if read_usage(ev_obj) is not None:
                        _note_usage(ev_obj)
                        break
                return _finish(sse_text)
        ct_note = f" (Content-Type: {ctype.split(';', 1)[0]})" if ctype else ""
        raise LLMError(f"API 응답을 JSON으로 해석하지 못했습니다{ct_note}.") from exc

    if not isinstance(data, dict):
        raise LLMError("API 응답 형식이 올바르지 않습니다.")
    _note_usage(data)

    try:
        text = _finish(_extract_gemini_text(data) if provider in ("gemini_native", "vertex_sa") else _extract_openai_text(data))
        first = next(iter(data.get("choices") or data.get("candidates") or []), None)
        if isinstance(first, dict):
            reason = str(first.get("finish_reason") or first.get("finishReason") or "")
            if reason.lower() in ("length", "max_tokens"):
                _warn(_TRUNCATED_MSG)
            elif reason == "content_filter" or reason in _GEMINI_SAFETY_REASONS:
                _warn("서버가 응답을 멈춰 받은 대사까지만 보여 드려요.")
        return text
    except LLMError as exc:
        raise LLMError(redact(str(exc), secrets), status_code=resp.status_code) from exc


def test_connection(
    cfg: dict[str, Any],
    api_key: str = "",
    vertex_sa: dict[str, Any] | None = None,
    vertex_proxy_key: str = "",
) -> dict[str, Any]:
    """이미지 없이 소량 토큰(512)으로 API 연결을 1회 시험합니다."""
    t0 = time.monotonic()
    provider = str(cfg.get("provider") or "openai_compat").strip()
    key = str(api_key or "").strip()
    secrets: list[str] = [s for s in (key, vertex_proxy_key) if s]
    if isinstance(vertex_sa, dict):
        for f in ("private_key", "client_email"):
            if vertex_sa.get(f):
                secrets.append(str(vertex_sa[f]))

    if provider == "vertex_sa":
        if not isinstance(vertex_sa, dict) or not vertex_sa.get("private_key"):
            return {"ok": False, "latency_ms": 0, "reply": "", "error": "Vertex AI 서비스 계정 JSON이 등록되어 있지 않습니다."}
    elif not key and not (provider == "openai_compat" and is_local_url(cfg.get("openai_base_url"))):
        return {"ok": False, "latency_ms": 0, "reply": "", "error": "API 키가 입력되어 있지 않습니다."}

    try:
        reply = call_llm(
            cfg=cfg,
            api_key=key,
            system_prompt="Reply strictly with OK.",
            history=[],
            user_text="Reply with OK",
            image_jpeg=None,
            max_tokens=512,
            timeout=45,
            vertex_sa=vertex_sa,
            vertex_proxy_key=vertex_proxy_key,
            json_mode=False,
            max_retries=1,
            _is_test=True,
        )
        ms = int((time.monotonic() - t0) * 1000)
        return {"ok": True, "latency_ms": ms, "reply": redact(reply.strip()[:80], secrets), "error": ""}
    except Exception as exc:
        ms = int((time.monotonic() - t0) * 1000)
        msg = redact(str(exc), secrets)
        if _THINKING_LIMIT_MSG in msg or "사고(추론) 토큰으로" in msg:
            msg = "연결은 되었지만 응답 토큰이 부족했습니다. 사고(추론) 모델은 설정에서 최대 출력 토큰을 늘려 주세요 (예: 4096~8192)."
        return {"ok": False, "latency_ms": ms, "reply": "", "error": msg, "status": getattr(exc, "status_code", None)}


def _parse_openai_models_payload(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, dict) and isinstance(data.get("data"), list):
        raw_items = data["data"]
    elif isinstance(data, list):
        raw_items = data
    else:
        return []
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for entry in raw_items:
        if isinstance(entry, dict):
            mid = str(entry.get("id") or "").strip()
        elif isinstance(entry, str):
            mid = entry.strip()
        else:
            continue
        if not mid or mid in seen or _is_excluded_openai_model(mid):
            continue
        seen.add(mid)
        items.append({"id": mid, "label": mid, "vision": _infer_vision(mid)})
    items.sort(key=_model_sort_key)
    return items


def _parse_gemini_models_payload(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        return []
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for entry in data["models"]:
        if not isinstance(entry, dict):
            continue
        methods = entry.get("supportedGenerationMethods")
        if isinstance(methods, list) and "generateContent" not in methods:
            continue
        raw_name = str(entry.get("name") or "").strip()
        if not raw_name:
            continue
        mid = raw_name[len("models/") :] if raw_name.startswith("models/") else raw_name
        mid = mid.strip()
        if not mid or mid in seen or _is_excluded_openai_model(mid):
            continue
        seen.add(mid)
        disp = str(entry.get("displayName") or "").strip()
        label = f"{disp} ({mid})" if (disp and disp != mid) else mid
        vision = True if "gemini-" in mid.lower() else _infer_vision(mid)
        items.append({"id": mid, "label": label, "vision": vision})
    items.sort(key=_model_sort_key)
    return items


def list_models(
    cfg: dict[str, Any] | None,
    api_key: str = "",
    base_url: str = "",
    provider: str = "",
    vertex_proxy_key: str = "",
    timeout: int = 15,
) -> dict[str, Any]:
    """공급자별 사용 가능한 모델 목록을 과금 없는 /models 메타데이터 API로 조회합니다."""
    cfg_d = cfg if isinstance(cfg, dict) else {}
    prov = (str(provider or "").strip() or str(cfg_d.get("provider") or "openai_compat").strip())
    key = str(api_key or "").strip()
    proxy_key = str(vertex_proxy_key or "").strip()
    secrets = [s for s in (key, proxy_key) if s]

    if prov == "vertex_sa":
        presets = models_table.gemini_suggestions()
        v_base = (str(base_url or "").strip() or str(cfg_d.get("vertex_base_url") or "").strip()).rstrip("/")
        if not v_base:
            return {"ok": True, "models": presets, "source": "preset", "warning": ""}
        if not (v_base.startswith("http://") or v_base.startswith("https://")) or "{" in v_base:
            return {
                "ok": True,
                "models": presets,
                "source": "preset",
                "warning": "중계서버 주소 형식으로 자동 조회가 어려워 기본 추천 목록을 표시했어요.",
            }
        m_url = v_base if v_base.endswith("/models") else f"{v_base}/models"
        hdrs = {"x-goog-api-key": proxy_key} if proxy_key else {}
        try:
            resp = _http_get(m_url, headers=hdrs, timeout=timeout, allow_redirects=False)
            if 200 <= resp.status_code < 300:
                data = response_json(resp)
                remote = _parse_gemini_models_payload(data) or _parse_openai_models_payload(data)
                if remote:
                    seen = {m["id"] for m in remote}
                    merged = list(remote) + [m for m in presets if m["id"] not in seen]
                    return {"ok": True, "models": merged, "source": "remote", "warning": ""}
        except Exception:
            pass
        return {
            "ok": True,
            "models": presets,
            "source": "preset",
            "warning": redact("중계서버에서 모델 목록을 가져오지 못해 기본 추천 목록을 표시했어요.", secrets),
        }

    local_openai = prov == "openai_compat" and is_local_url(str(base_url or "").strip() or cfg_d.get("openai_base_url"))
    if not key and not local_openai:
        return {"ok": False, "models": [], "source": "error", "error": "API 키를 먼저 입력하거나 저장해 주세요."}

    if prov == "gemini_native":
        base = (
            str(base_url or "").strip()
            or str(cfg_d.get("gemini_base_url") or "https://generativelanguage.googleapis.com/v1beta").strip()
        ).rstrip("/")
        if not (base.startswith("http://") or base.startswith("https://")):
            return {"ok": False, "models": [], "source": "error", "error": "기본 주소는 http:// 또는 https://로 시작해야 합니다."}
        url = base if base.endswith("/models") else f"{base}/models"
        headers = {"x-goog-api-key": key}
        collected: dict[str, dict[str, Any]] = {}
        page_token = ""
        warning = ""
        for page_idx in range(3):
            params: dict[str, Any] = {"pageSize": 200}
            if page_token:
                params["pageToken"] = page_token
            try:
                resp = _http_get(url, headers=headers, params=params, timeout=timeout, allow_redirects=False)
            except requests.Timeout as exc:
                if page_idx > 0 and collected:
                    warning = "일부 모델 페이지 조회 시간이 초과되어 앞선 결과만 표시했어요."
                    break
                return {"ok": False, "models": [], "source": "error", "error": redact(f"모델 목록 요청 시간이 초과되었습니다 ({timeout}초).", secrets)}
            except requests.RequestException as exc:
                if page_idx > 0 and collected:
                    warning = "일부 모델 페이지 조회에 실패해 앞선 결과만 표시했어요."
                    break
                return {"ok": False, "models": [], "source": "error", "error": redact(_network_error_message("모델 목록 네트워크 오류", exc), secrets)}
            if 300 <= resp.status_code < 400:
                if page_idx > 0 and collected:
                    warning = "일부 모델 페이지 리디렉션 응답이 차단되어 앞선 결과만 표시했어요."
                    break
                return {"ok": False, "models": [], "source": "error", "error": f"모델 목록 리디렉션 응답(HTTP {resp.status_code})은 보안상 차단되었습니다."}
            if resp.status_code >= 400:
                if page_idx > 0 and collected:
                    warning = "일부 모델 페이지 조회에 실패해 앞선 결과만 표시했어요."
                    break
                detail_msg = redact(_extract_error_detail(resp), secrets)
                return {"ok": False, "models": [], "source": "error", "error": _http_error_message(resp.status_code, detail_msg)}
            try:
                data = response_json(resp)
            except Exception:
                if page_idx > 0 and collected:
                    warning = "일부 모델 페이지 응답 해석에 실패해 앞선 결과만 표시했어요."
                    break
                return {"ok": False, "models": [], "source": "error", "error": "모델 목록 응답을 JSON으로 해석하지 못했습니다."}
            for item in _parse_gemini_models_payload(data):
                collected.setdefault(item["id"], item)
            nxt = str(data.get("nextPageToken") or "").strip() if isinstance(data, dict) else ""
            if not nxt or nxt == page_token:
                break
            page_token = nxt
        models = sorted(collected.values(), key=_model_sort_key)
        return {"ok": True, "models": models, "source": "remote", "warning": warning}

    base = (
        str(base_url or "").strip()
        or str(cfg_d.get("openai_base_url") or "https://api.openai.com/v1").strip()
    ).rstrip("/")
    if not (base.startswith("http://") or base.startswith("https://")):
        return {"ok": False, "models": [], "source": "error", "error": "기본 주소는 http:// 또는 https://로 시작해야 합니다."}
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")].rstrip("/")
    url = base if base.endswith("/models") else f"{base}/models"
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    try:
        resp = _http_get(url, headers=headers, timeout=timeout, allow_redirects=False)
    except requests.Timeout as exc:
        return {"ok": False, "models": [], "source": "error", "error": redact(f"모델 목록 요청 시간이 초과되었습니다 ({timeout}초).", secrets)}
    except requests.RequestException as exc:
        return {"ok": False, "models": [], "source": "error", "error": redact(_network_error_message("모델 목록 네트워크 오류", exc), secrets)}

    if 300 <= resp.status_code < 400:
        return {"ok": False, "models": [], "source": "error", "error": f"모델 목록 리디렉션 응답(HTTP {resp.status_code})은 보안상 차단되었습니다."}

    if resp.status_code >= 400:
        detail_msg = redact(_extract_error_detail(resp), secrets)
        return {"ok": False, "models": [], "source": "error", "error": _http_error_message(resp.status_code, detail_msg)}

    try:
        data = response_json(resp)
    except Exception:
        return {"ok": False, "models": [], "source": "error", "error": "모델 목록 응답을 JSON으로 해석하지 못했습니다."}

    models = _parse_openai_models_payload(data) or _parse_gemini_models_payload(data)
    return {"ok": True, "models": models, "source": "remote", "warning": ""}
