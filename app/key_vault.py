# 자동 복사 · 손으로 고치지 않아요 · 키 보관함 이음 부품
"""키 보관함 이음 부품 — 이 PC 의 보관함에서 이 제품 몫의 키를 받아 메모리에만 둬요.

보관함이 없거나 꺼져 있으면 조용히 빈 목록이에요. 받은 값을 설정 파일 · 기록에 쓰지 않아요.
복사본은 손으로 고치지 않아요(원본에서 다시 복사해요). 표준 라이브러리만 써요.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import time
import unicodedata
from urllib.parse import quote, urlsplit


def home_of():
    return os.environ.get("KEYVAULT_HOME") or os.path.join(os.path.expanduser("~"), ".keyvault")


def _proof(password, who, pipe, product, mine, theirs):
    text = "|".join([who, "1", pipe, product, mine, theirs])
    return base64.b64encode(hmac.new(password.encode(), text.encode(), hashlib.sha256).digest()).decode()


def allowed(key, url):
    """이 키를 그 주소로 보내도 되나. 공식 회사는 정해진 주소만, 직접 입력은 적어 둔 주소 아래만."""
    try:
        if re.search(r"[\x00-\x20\\]", url):
            return False
        u = urlsplit(url)
        host, port = (u.hostname or "").lower(), u.port
        local = host in ("127.0.0.1", "localhost", "::1")
        if "@" in u.netloc or not (u.scheme == "https" or (local and u.scheme == "http")):
            return False
        path = u.path or "/"
        if re.search(r"%2e|%2f|%5c", path, re.I) or any(p in (".", "..") for p in path.split("/")):
            return False
        default = {"https": 443, "http": 80}
        for base in (key or {}).get("bases") or []:
            if not isinstance(base, str):
                continue
            try:
                b = urlsplit(base)
                want = (b.hostname or "").lower()
                same_port = b.scheme == u.scheme and (b.port or default[b.scheme]) == (port or default[u.scheme])
            except (ValueError, KeyError, TypeError):
                continue
            if not same_port:
                continue
            if want.startswith("*-"):
                if not (host.endswith(want[1:]) and re.fullmatch(r"[a-z0-9-]+", host[: -len(want) + 1])):
                    continue
            elif host != want:
                continue
            folder = b.path.rstrip("/")
            if path == folder or path.startswith(folder + "/"):
                return True
    except (ValueError, KeyError, TypeError):
        pass
    return False


def _b64(value):
    """앞에 「이름:」 같은 글이 붙으면 base64 가 세 가지로 밀려요. 앞뒤 글에 안 물드는 가운데만 찾아요."""
    b = value.encode()
    out = [base64.b64encode(b).decode()]
    for o, skip in enumerate((0, 2, 3)):
        out.append(base64.b64encode(bytes(o) + b).decode()[skip:(o + len(b)) * 8 // 6])
    return out + [s.replace("+", "-").replace("/", "_") for s in out]


_BLANK = "\t\n\x0b\x0c\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"  # Node 부품의 trim() 과 같은 빈칸


def _shapes(value):
    """값 하나가 오류 글에 찍힐 수 있는 모양들. 제품이 빈칸을 떼고 보내기도 해서 앞뒤 빈칸을 뗀 값과 안 뗀 값을 둘 다 봐요."""
    bare = value.strip(_BLANK)
    raw = [value, bare]
    if bare.startswith("{"):
        try:
            k = json.loads(bare).get("private_key")
            if k and isinstance(k, str):
                raw += [k, k.strip(_BLANK), json.dumps(k, ensure_ascii=False)[1:-1]] + [x for x in re.split(r"\r?\n", k) if len(x) >= 20 and not x.startswith("-----")]
        except (ValueError, AttributeError):
            pass
    out = set()
    for v in raw:
        out |= {v, quote(v, safe="!'()*"), json.dumps(v, ensure_ascii=False)[1:-1], *_b64(v)}
    return {v for v in out if len(v) >= 8 and bare and v.strip(_BLANK)}


# <나눠 쓰는 값> 원본은 clients/shared.json 이에요. 거기를 고치고 node sync-clients.mjs 를 돌려요
_SHARED = json.loads("{\"wait\":6000,\"rest\":30000,\"pinnedFallbackOnServerError\":false,\"stops\":[\"gone\",\"paused\",\"none\",\"off\",\"slow\",\"locked\",\"unfit\",\"refused\",\"server\",\"needs_own\"],\"say\":{\"vault\":\"보관함의 「{label}」 키\",\"vaultPlain\":\"보관함 키\",\"own\":\"직접 넣은 키\",\"stop\":\"{name}를 쓸 수 없어서 멈췄어요. {why} 다른 키로는 넘기지 않았어요.\",\"serverStop\":\"{why} 잠시 뒤에 다시 해 주세요. 골라 둔 {name}는 그대로 두었고, 다른 키로는 넘기지 않았어요.\",\"needsOwn\":\"쓰던 {name}를 쓸 수 없고, 이어서 쓸 보관함 키도 없어서 멈췄어요. {why} 직접 넣은 키로 계속하면 요금이 그 키의 계정에 붙어요.\",\"why\":{\"gone\":\"보관함에서 지웠거나 이 앱에 주지 않게 바꿨어요.\",\"paused\":\"이 기기에서 키 보관함 받기를 꺼 뒀어요.\",\"none\":\"이 기기에는 키 보관함이 없어요.\",\"off\":\"키 보관함이 꺼져 있어요.\",\"slow\":\"키 보관함이 켜져 있는데 답이 늦어요. 잠시 뒤에 다시 해 주세요.\",\"locked\":\"키 보관함이 잠겨 있어요.\",\"unfit\":\"지금 연결의 주소로는 이 키를 보낼 수 없어요.\",\"refused\":\"AI 회사가 이 키를 거절했어요.\",\"server\":\"AI 회사 서버가 지금 답을 못 해요. 사람이 몰렸거나, 한도가 찼거나, 인터넷이 끊겼을 수 있어요.\",\"ownGone\":\"이 앱에 직접 넣은 키가 없어요.\"},\"keepOwn\":\"직접 넣은 키로 계속\",\"again\":\"키 다시 고르기\",\"turnOff\":\"받기를 끄면 멈출 연결 {n}개\",\"turnOffNone\":\"받기를 꺼도 멈출 연결은 없어요\"}}")
# </나눠 쓰는 값>
# WAIT 키를 못 받았을 때 한 번 기다리는 시간(밀리초) · REST 기다려도 못 받은 뒤 이만큼은 SHORT 만 기다려요. 제품은 이 값을 따로 적지 않고 여기서 가져가요
# STOPS 멈춘 까닭: gone 지웠거나 이 제품 몫에서 뺌 · paused 이 기기에서 받기를 끔 · none 이 기기에 보관함 없음 · off 문지기 꺼짐 · slow 문지기는 켜졌는데 답이 늦음 · locked 잠김
#   unfit 이 주소로는 못 보냄 · refused 회사가 거절 · server 회사 서버 장애나 한도 · needs_own 보관함 키가 다 떨어져 직접 넣은 키로 넘어가야 함(까닭은 why 에)
WAIT, REST, STOPS, SAY, SHORT = _SHARED["wait"], _SHARED["rest"], tuple(_SHARED["stops"]), _SHARED["say"], 500
_KEYLIKE = re.compile(
    r"(?<![A-Za-z0-9])(?:(?:sk|xai|gsk|hf|nvapi|pst|r8)[-_][A-Za-z0-9_-]{12,}|AIza[A-Za-z0-9_-]{10,}|AQ\.[A-Za-z0-9_-]{10,}"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f-]{8,}(?::fx)?"
    r"|(?=[A-Za-z0-9+/=_]*[0-9])(?=[A-Za-z0-9+/=_]*[A-Za-z])[A-Za-z0-9+/=_]{20,})"
)


def clean_label(label, values=()):
    """이름표에 섞인 키 값과 키처럼 생긴 글을 가려요."""
    text = str(label or "")
    if text:
        for v in values:
            if isinstance(v, str) and v:
                for x in sorted(_shapes(v), key=len, reverse=True):
                    text = text.replace(x, "[가림]")
    return _KEYLIKE.sub("[가림]", text)


def _way(pick):
    """고름 글 → (갈래, 콕 집은 번호)."""
    pick = pick or "auto"
    pin = pick[6:] if isinstance(pick, str) and pick.startswith("vault:") else ""
    if re.search(r"[\r\n\u2028\u2029]", pin) or (not pin and pick not in ("auto", "own", "off", "vault")):
        raise ValueError("고름 글이 이상해요")  # 모르는 글을 「자동」으로 넘기면 고르지 않은 키가 나가요
    return ("" if pin else pick), pin


def _account(label, values):
    """이름표로 본 계정. 보관함에는 계정 칸이 없어서 사람이 적은 이름표가 계정이에요. 비었거나 가려진 이름표로는 몰라요("")."""
    text = re.sub(f"[{_BLANK}]+", " ", unicodedata.normalize("NFC", clean_label(label, values))).strip(" ")
    return "" if "[가림]" in text else text


def decide(view, ask, waited=False, rules=None):
    """어느 키로 보낼지 정해요(기다리지 않아요). 다른 계정에서 돈이 나가지 않게, 콕 집은 키를 못 받으면 멈추고 「자동」은 보관함의 다음 키까지만 가요.
    못 쓰게 됐을 때 이어 가는 데까지: 자동 = 보관함의 다음 키 · 보관함 고정 = 쓰던 계정(같은 회사 · 같은 이름표)의 다른 키 · 콕 집음 = 그 키만

    view = {state, slow, keys, removed, paused} — vault.view(paused) 가 줘요
    ask = {pick: "auto" | "vault"(보관함으로 고정) | "vault:<번호>"(콕 집음) | "own" | "off"(보관함 안 씀), company(하나 또는 여럿), url, slot, kind, fits(키) 덧붙일 조건,
           own 직접 넣은 키, label 적어 둔 이름표(콕 집은 키 또는 used 의 것 · 보관함 고정은 이것으로 같은 계정을 알아봐요),
           used 이 연결이 이 기기에서 마지막으로 쓴 보관함 키 번호. from 이 "vault" 일 때마다 적고, 사람이 고름을 바꾸면 repick 이 준 대로 적어요. 다른 기기로 보내지 않아요 ·
           비었으면 보관함을 쓴 적 없는 연결이라 직접 넣은 키를 그대로 써요,
           refused 전부터 거절 표시된 번호들(또는 함수) · 자동에서 뒤로만 가요, tried 이번 요청에서 이미 거절된 번호들(직접 넣은 키는 "own"),
           failed 거절 말고 다른 까닭으로 못 받은 답(500 · 429 같은 번호나 "network") · 대체 연결로 가도 되는지 물을 때만 줘요}
    → {key, from: "vault" | "own"} · {key: None, from: ""} 쓸 키가 없음 · {key: None, from: "", stop, label} 멈춤(needs_own 이면 why 도)
      · {wait: True} 한 번 기다린 뒤 waited 로 다시 불러요 · failed 를 줬으면 {next: True} 제품의 대체 연결 차례로 가도 됨
    멈춤이면 대체 연결로도 안 가요. rules 는 시험에서만 바꿔 줘요
    """
    pick, pin = _way(ask.get("pick"))
    held = pick == "vault"
    state, keys, removed, paused = view["state"], view.get("keys") or [], view.get("removed") or [], view.get("paused")
    tried, own, company = list(ask.get("tried") or []), ask.get("own"), ask.get("company") or ()
    companies = (company,) if isinstance(company, str) else company
    used = (ask.get("used") or "") if pick == "auto" else (ask.get("used") or (tried[0] if tried else "")) if held else ""
    secret = [own, *(k.get("value") for k in keys)]
    away = state if state in ("none", "locked") else "slow" if view.get("slow") or state == "starting" else "off"

    def at(key_id):
        return next((k for k in keys if k["id"] == key_id), None)

    mine = at(used)
    # 거절한 번호만 알고 쓰던 번호를 모르면 다른 계정의 이름표를 쓰지 않아요.
    stored_label = "" if held and not ask.get("used") and tried else ask.get("label")
    named = held and not used and bool(stored_label)
    account = _account(mine.get("label") if mine else stored_label, secret) if held and (used or named) else ""

    def mate(k):
        if not held or (not used and not named) or (used and k["id"] == used):
            return True
        # 쓰던 키가 사라졌고 회사가 여럿이면 어느 회사 계정이었는지 몰라요
        return bool(account) and _account(k.get("label"), secret) == account and (k["company"] == mine["company"] if mine else len(companies) == 1)

    def stop(why, key=None):
        label = (key and (key.get("label") or key.get("name"))) or stored_label
        return {"key": None, "from": "", "stop": why, "label": clean_label(label, secret)}

    def fits(k):
        return (
            k["company"] in companies
            and (not ask.get("kind") or k.get("kind") == ask["kind"])
            and (not ask.get("url") or allowed(k, ask["url"]))
            and (not ask.get("fits") or bool(ask["fits"](k)))
        )

    if ask.get("failed"):
        if ask["failed"] == 401 or str(ask["failed"]).strip() == "401":
            raise ValueError("거절된 키는 tried 로 넘겨요")
        if (pin or held or pick == "own") and not (_SHARED if rules is None else rules)["pinnedFallbackOnServerError"]:
            return stop("server", at(pin or used))
        return {"next": True}
    if pin:
        key = at(pin)
        if pin in tried:
            return stop("refused", key)
        if paused:
            return stop("paused", key)
        # 콕 집은 번호가 자리보다 우선해요. 자리까지 고정하는 제품은 fits로 함께 확인해요.
        if key and fits(key):
            return {"key": dict(key), "from": "vault"}
        if key and state == "on":
            return stop("unfit", key)
        if state == "on" or pin in removed:
            return stop("gone")
        return stop(away) if waited or state == "none" else {"wait": True}
    if held or (pick == "auto" and "own" not in tried):
        refused, slot = ask.get("refused") or (), ask.get("slot")
        bad = refused if callable(refused) else lambda k: k["id"] in refused
        rest = [] if paused else [k for k in keys if k["id"] not in tried and (slot is None or str(k.get("slot")) == str(slot)) and fits(k) and mate(k)]
        key = next((k for k in rest if not bad(k)), rest[0] if rest else None)
        if key:
            return {"key": dict(key), "from": "vault"}
        if tried:
            lost = "refused"
        elif not used and not held:
            lost = ""
        elif paused:
            lost = "paused"
        elif used in removed:
            lost = "gone"
        elif state != "on":
            lost = away
        elif mine or (not used and any(k["company"] in companies and mate(k) for k in keys)):
            lost = "unfit"
        else:
            lost = "gone"
        if not paused and not waited and (lost in ("off", "slow", "locked") if lost else state == "starting" or (not own and state in ("off", "locked"))):
            return {"wait": True}
        if lost:  # 여기서 직접 넣은 키로 가면 다른 계정에서 돈이 나가요
            got = stop(lost, (at(tried[-1]) if tried else None) or mine)
            return {**got, "stop": "needs_own", "why": lost} if own and not held else got
    if tried and tried[-1] == "own":
        return {**stop("refused"), "own": True, "label": clean_label(ask.get("label"), secret) if pick == "own" else ""}
    if tried:
        return stop("refused", at(tried[-1]))
    if pick == "own" and not own:
        return stop("gone")
    return {"key": own, "from": "own"} if own else {"key": None, "from": ""}


def repick(now, to, seen=None):
    """사람이 고름을 바꿀 때 불러요 → 이 기기에 그대로 적을 {pick, used, label}.

    콕 집었거나 보관함으로 고정했던 연결을 「자동」으로 바꿔도 쓰던 키를 쓴 기록으로 넘겨서, 남은 보관함 키가 없으면 직접 넣은 키로 말없이 안 나가고 needs_own 으로 멈춰요.
    now = 지금 적어 둔 {pick, used, label} · to = 새 고름("auto" · "vault" · "vault:<번호>" · "own" · "off") ·
    seen = 바꾸기 전에 쓰던(화면에 보이던) 보관함 키, 키를 콕 집을 때는 그 키. 없으면 빼요
    직접 넣은 키(own)나 안 씀(off)으로 바꾸면 비워요. 다른 기기에서 고름이 바뀌어 와도 이 기기의 기록으로 불러요
    """
    side, pin = _way(to or "?")
    now, none = now or {}, {"pick": to, "used": "", "label": ""}
    if side in ("own", "off"):
        return none
    it = {"used": seen["id"], "label": seen.get("label") or ""} if seen and seen.get("id") else None
    if pin and it and it["used"] == pin:
        return {"pick": to, **it}
    try:
        was, old = _way(now.get("pick"))
    except ValueError:
        if pin:
            return {"pick": to, "used": pin, "label": ""}
        raise
    if pin:
        same = (old == pin and (not now.get("used") or now.get("used") == pin)) if old else (was in ("auto", "vault") and now.get("used") == pin)
        return {"pick": to, "used": pin, "label": (now.get("label") or "") if not it and same else ""}
    if was in ("own", "off"):
        return {"pick": to, **it} if side == "vault" and it else none
    used = old or now.get("used") or ""
    if was == "vault" and not used and now.get("label") and side == "vault":
        return {**none, "label": now["label"]}
    lock = old or (used if was == "vault" else "")
    if it and (it["used"] == lock if lock else side == "vault" or used == it["used"]):
        return {"pick": to, **it}
    mixed = (lock and it) or (old and now.get("used") and old != now["used"])
    return {"pick": to, "used": used, "label": (now.get("label") or "") if used and not mixed else ""}


def stop_say(got, where="", own=False):
    """멈춤을 화면 글로 → {text, keep}. where 는 「어디서 다시 고르는지」 한 문장(제품이 줘요), own 은 직접 넣은 키를 콕 집은 연결인지. server 는 키 탓이 아니라서 where 를 안 붙여요.

    keep 이 있으면 그 글로 단추 하나 — 누르면 고름이 own 이 돼요.
    """
    own = own or bool(got.get("own"))
    needs = got["stop"] == "needs_own"
    why = got["why"] if needs else got["stop"]
    name = SAY["own"] if own else SAY["vault"].replace("{label}", got["label"]) if got["label"] else SAY["vaultPlain"]
    parts = {"name": name, "why": SAY["why"]["ownGone" if own and why == "gone" else why]}
    text = re.sub(r"\{(\w+)\}", lambda m: parts[m[1]], SAY["needsOwn" if needs else "serverStop" if why == "server" else "stop"])
    return {"text": " ".join(x for x in (text, "" if why == "server" else where) if x), "keep": SAY["keepOwn"] if needs else ""}


def stopping(view, items):
    """받기를 끄면 멈출 연결만 골라요(끄기 전에 창에 보여 줄 것). items = [{name, ask}] → {title, names, list: [{…그것, stop, why, label}]}"""
    out = []
    for x in items:
        ask = {**x["ask"], "tried": [], "failed": None}
        before = decide({**view, "paused": False}, ask, True)
        # 직접 키로 넘어가려면 확인해야 하는 연결도 계속 알려요.
        if before.get("from") != "vault" and before.get("stop") != "needs_own":
            continue
        got = decide({**view, "paused": True}, ask, True)
        if not got.get("key"):
            key = before["key"]
            label = clean_label(key.get("label") or key.get("name"), [key.get("value")]) if key else before.get("label", "")
            out.append({**x, **got, "stop": got.get("stop") or "paused", "label": got.get("label") or label})
    title = SAY["turnOff"].replace("{n}", str(len(out))) if out else SAY["turnOffNone"]
    return {"title": title, "names": [x["name"] for x in out], "list": out}


class _Locked(OSError):
    """문지기는 켜져 있는데 보관함을 못 여는 것. 꺼진 것과 갈라 말해요."""


class _Pipe:
    """기다리는 시간을 정할 수 있는 윈도우 파이프. 보관함이 멎거나 제품이 닫으면 OSError 로 끝나요."""

    def __init__(self, name, stop):
        try:
            import _winapi
        except ImportError:
            raise OSError("windows only") from None
        self.api, self.stop = _winapi, stop
        self.h = _winapi.CreateFile(name, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0, _winapi.NULL, _winapi.OPEN_EXISTING, _winapi.FILE_FLAG_OVERLAPPED, _winapi.NULL)

    def _wait(self, ov, until):
        try:
            while self.api.WaitForMultipleObjects([ov.event], False, 250) != self.api.WAIT_OBJECT_0:
                if self.stop.is_set() or (until is not None and time.monotonic() > until):
                    raise OSError("timeout")
        except BaseException:
            ov.cancel()
            try:
                ov.GetOverlappedResult(True)
            except OSError:
                pass
            raise
        n, err = ov.GetOverlappedResult(True)
        if err and err != self.api.ERROR_MORE_DATA:
            raise OSError("closed")
        return n

    def write(self, data, until):
        while data:
            ov, _ = self.api.WriteFile(self.h, data, overlapped=True)
            data = data[self._wait(ov, until):]

    def read(self, until):
        ov, _ = self.api.ReadFile(self.h, 65536, overlapped=True)
        self._wait(ov, until)
        return bytes(ov.getbuffer())

    def close(self):
        h, self.h = self.h, None
        if h is not None:
            self.api.CloseHandle(h)


class _Line:
    """파이프 하나. 읽기와 쓰기를 한 실에서 차례로만 해요. 답은 정해 둔 시간까지만, 「바뀜」은 닫을 때까지 기다려요."""

    def __init__(self, product, home, stop):
        with open(os.path.join(home, "link.json"), encoding="utf-8") as f:
            link = json.load(f)
        pipe = link["pipe"]
        if link.get("v") != 1 or not re.fullmatch(r"\\\\\.\\pipe\\[\w.-]+", pipe):
            raise OSError("bad link")
        self.changed = False
        self.f = _Pipe(pipe, stop)
        self.until = time.monotonic() + 5
        try:
            mine = base64.b64encode(os.urandom(18)).decode()
            self.send({"v": 1, "op": "hello", "product": product, "pid": os.getpid(), "nonce": mine})
            m = self.read()
            theirs = m.get("nonce") or ""
            if not m.get("ok") or not hmac.compare_digest(str(m.get("proof")).encode(), _proof(link["pass"], "server", pipe, product, mine, theirs).encode()):
                raise OSError("bad proof")
            self.send({"op": "auth", "proof": _proof(link["pass"], "client", pipe, product, mine, theirs)})
            if not self.read().get("ok"):
                raise OSError("refused")
        except BaseException:
            self.f.close()
            raise

    def send(self, msg):
        self.f.write((json.dumps(msg) + "\n").encode(), self.until)

    def read(self):
        buf = getattr(self, "rest", b"")
        while b"\n" not in buf:
            part = self.f.read(self.until)
            if not part or len(buf) > 8_000_000:
                raise OSError("closed")
            buf += part
        line, self.rest = buf.split(b"\n", 1)
        return json.loads(line)

    def wait(self):
        self.until = None
        return self.read()

    def call(self, msg, seconds=30):
        self.until = time.monotonic() + seconds
        self.send(msg)
        while True:
            m = self.read()
            if m.get("op") != "changed":
                return m
            self.changed = True


class Vault:
    def __init__(self, product, companies=None, home=None):
        self.product, self.companies, self.home = product, companies, home or home_of()
        self.state = "starting"
        self._keys, self._removed, self._known, self._subs = [], [], set(), []
        self._first, self._stop, self._lock = threading.Event(), threading.Event(), threading.Lock()
        self._slow, self._missed, self._seen = False, None, ""
        self._kick = threading.Event()  # 키를 기다리는 요청이 있으면 다음 차례를 안 기다리고 붙어 봐요
        self._resting = threading.Event()
        threading.Thread(target=self._run, name="key-vault", daemon=True).start()

    def _tell(self):
        for fn in list(self._subs):
            if self._stop.is_set():
                break
            try:
                fn()
            except Exception:  # 제품 쪽 잘못은 제품이 봐요
                pass

    def _mark(self):
        """문지기가 켜질 때마다 새로 적는 파일의 표시."""
        try:
            s = os.stat(os.path.join(self.home, "link.json"))
            return f"{s.st_mtime_ns}:{s.st_size}"
        except OSError:
            return ""

    def _rest(self, seconds):
        """다음 차례까지 쉬어요. 기다리는 요청이 있거나 문지기가 다시 켜지면 바로 True."""
        until = time.monotonic() + seconds
        with self._lock:
            if self._stop.is_set():
                return False
            self._resting.set()
        try:
            while not self._stop.is_set() and (left := until - time.monotonic()) > 0:
                if self._kick.wait(min(1, left)):
                    return True
                now = self._mark()
                if now and now != self._seen:
                    return True
            return False
        finally:
            with self._lock:
                self._resting.clear()
                self._kick.clear()

    def _pull(self, line):
        m = line.call({"op": "get"})
        if not m.get("ok"):
            raise (_Locked if m.get("error") == "locked" else OSError)(m.get("error"))
        keys = [{**k, "label": clean_label(k.get("label"), [k["value"]])} for k in m.get("keys", []) if not self.companies or k["company"] in self.companies]
        with self._lock:
            if self._stop.is_set():
                return
            fresh = self.state != "on" or keys != self._keys or m.get("removed", []) != self._removed
            self._keys, self._removed, self.state = keys, m.get("removed", []), "on"
            self._slow, self._missed = False, None
            for k in keys:
                self._known |= _shapes(k["value"])
        self._first.set()
        if fresh:
            self._tell()

    def _run(self):
        tries = 0
        while not self._stop.is_set():
            line, locked, late, now = None, False, False, self._mark()
            with self._lock:
                if now != self._seen:
                    self._seen, self._missed = now, None
            try:
                line = _Line(self.product, self.home, self._stop)
                with self._lock:
                    if self._stop.is_set():
                        return
                    self._slow = True  # 키가 올 때까지는 느린 것이에요
                line.call({"op": "watch"})  # 지켜보기를 먼저 걸어야 받는 순간에 바뀐 키도 안 놓쳐요
                self._pull(line)
                tries = 0
                while not self._stop.is_set():
                    if not line.changed:
                        line.changed = line.wait().get("op") == "changed"
                    if line.changed:
                        line.changed = False
                        self._pull(line)
            except _Locked:
                locked = True
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                late = line is None and str(e) == "timeout"
            finally:
                if line:
                    line.f.close()
            next_state = "locked" if locked else "off" if os.path.isdir(self.home) else "none"
            with self._lock:
                if self._stop.is_set():
                    return
                self._slow = late
                was, self.state = self.state, next_state
            self._first.set()
            if was != self.state:
                self._tell()  # 받아 둔 키는 끌 때까지 메모리로 계속 써요
            if self._rest(30 if self.state == "none" else (2, 5, 30)[min(tries, 2)]):
                tries = -1
            tries += 1

    def ready(self, ms):
        self._first.wait(ms / 1000)

    def view(self, paused=False):
        """decide 에 그대로 넘길 보기. paused 는 이 기기에서 받기를 껐나(값 또는 함수)."""
        off = self._stop.is_set() or bool(paused() if callable(paused) else paused)
        with self._lock:
            return {"state": self.state, "slow": self._slow, "keys": [dict(k) for k in self._keys], "removed": list(self._removed), "paused": off}

    def keys(self, company, slot=None):
        """화면 목록과 가림에만 써요. 여기서 하나를 골라 보내지 않아요 — 콕 집은 고름도, 직접 넣은 키로 넘어가기 전에 멈추는 것도 안 먹어요.

        보낼 키는 choose 가, 기다리지 않을 때는 decide(vault.view(…), …) 가 정해요.
        """
        with self._lock:
            return [dict(k) for k in self._keys if k["company"] == company and (slot is None or str(k.get("slot")) == str(slot))]

    def removed(self):
        with self._lock:
            return list(self._removed)

    def choose(self, paused=False, **ask):
        """이 요청을 보낼 키. ask 는 decide 와 같고 paused 는 이 기기에서 받기를 껐나(값 또는 함수)예요.

        요청이 나가기 전에만 불러요. 기다려야 하면 WAIT 만큼 한 번만 기다리고(부른 실이 멈춰요), 못 받은 뒤 REST 동안은 SHORT 만 기다려요.
        """

        def look(waited=False):
            return decide(self.view(paused), ask, waited)

        got, poke, now = look(), 0, time.monotonic()
        with self._lock:
            missed = self._missed
        if got.get("wait"):
            until = now + (SHORT if missed is not None and now - missed < REST / 1000 else WAIT) / 1000
            while not self._stop.is_set() and time.monotonic() < until and look().get("wait"):
                with self._lock:
                    if not self._stop.is_set() and self._resting.is_set() and time.monotonic() >= poke:
                        self._kick.set()
                        poke = time.monotonic() + 1
                self._stop.wait(0.05)
            got = look(True)
            if time.monotonic() >= until and not got.get("key"):
                with self._lock:
                    if self.state not in ("on", "none") and not self._stop.is_set():
                        self._missed = time.monotonic()
        return {**got, "label": self.mask(got["label"])} if got.get("stop") else got

    allowed = staticmethod(allowed)

    def mask(self, text):
        text = str(text)
        with self._lock:
            known = sorted(self._known, key=len, reverse=True)
        for v in known:
            text = text.replace(v, "[가림]")
        return text

    def on_change(self, fn):
        self._subs.append(fn)
        return lambda: self._subs.remove(fn) if fn in self._subs else None

    def close(self):
        with self._lock:
            self._stop.set()
            self._kick.set()
            self._keys, self.state, self._slow = [], "off", False
        self._first.set()


def connect(product, companies=None, home=None):
    """바로 돌아와요. 붙기는 뒤에서 해요."""
    return Vault(product, companies, home)
