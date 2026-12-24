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
            b = urlsplit(base)
            want = (b.hostname or "").lower()
            if b.scheme != u.scheme or (b.port or default[b.scheme]) != (port or default[u.scheme]):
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


def _shapes(value):
    raw = [value]
    if value.startswith("{"):
        try:
            k = json.loads(value).get("private_key") or ""
            if k:
                raw += [k, json.dumps(k)[1:-1]] + [x for x in k.splitlines() if len(x) >= 20 and not x.startswith("-----")]
        except (ValueError, AttributeError):
            pass
    out = set()
    for v in raw:
        out |= {v, quote(v, safe=""), json.dumps(v)[1:-1], *_b64(v)}
    return {v for v in out if len(v) >= 8}


# 키를 못 받았을 때 한 번 기다리는 시간(밀리초). 제품은 이 값을 따로 적지 않고 여기서 가져가요
WAIT = 6000
# 멈춘 까닭: gone 지웠거나 이 제품 몫에서 뺌 · paused 이 기기에서 받기를 끔 · none 이 기기에 보관함 없음 · off 문지기 꺼짐 · locked 잠김 · unfit 이 주소로는 못 보냄 · refused 회사가 거절
STOPS = ("gone", "paused", "none", "off", "locked", "unfit", "refused")


def decide(view, ask, waited=False):
    """어느 키로 보낼지 정해요(기다리지 않아요). 콕 집은 키를 못 받으면 다른 키로 넘어가지 않고 멈춰요 — 다른 계정에서 돈이 나가요.

    view = {state, keys, removed, paused}
    ask = {pick: "auto" | "vault:<번호>" | "own" | "off"(보관함 안 씀), company(하나 또는 여럿), url, slot, kind, fits(키) 덧붙일 조건,
           own 직접 넣은 키, label 고를 때 적어 둔 이름표, refused 전부터 거절 표시된 번호들(또는 함수) · 자동에서 뒤로만 가요,
           tried 이번 요청에서 이미 거절된 번호들(직접 넣은 키는 "own")}
    → {key, from: "vault" | "own"} · {key: None, from: ""} 쓸 키가 없음 · {key: None, from: "", stop, label} 멈춤 · {wait: True} 한 번 기다린 뒤 waited 로 다시 불러요
    """
    pick = ask.get("pick") or "auto"
    pin = pick[6:] if isinstance(pick, str) and pick.startswith("vault:") else ""
    if not pin and pick not in ("auto", "own", "off"):
        raise ValueError("고름 글이 이상해요")  # 「자동」으로 넘기면 고르지 않은 키가 나가요
    state, keys, removed, paused = view["state"], view.get("keys") or [], view.get("removed") or [], view.get("paused")
    tried, own, company = list(ask.get("tried") or []), ask.get("own"), ask.get("company") or ()
    companies = (company,) if isinstance(company, str) else company

    def at(key_id):
        return next((k for k in keys if k["id"] == key_id), None)

    def stop(why, key=None):
        return {"key": None, "from": "", "stop": why, "label": (key and (key.get("label") or key.get("name"))) or ask.get("label") or ""}

    def fits(k):
        return (
            k["company"] in companies
            and (not ask.get("kind") or k.get("kind") == ask["kind"])
            and (not ask.get("url") or allowed(k, ask["url"]))
            and (not ask.get("fits") or bool(ask["fits"](k)))
        )

    if pin:
        key = at(pin)
        if tried:
            return stop("refused", key)
        if paused:
            return stop("paused", key)
        if key:  # 문지기가 꺼져도 쥔 키는 같은 키라 그대로 써요
            return {"key": dict(key), "from": "vault"} if fits(key) else stop("unfit", key)
        if state == "on" or pin in removed:
            return stop("gone")
        if state == "none":
            return stop("none")
        return stop("locked" if state == "locked" else "off") if waited else {"wait": True}
    if pick == "auto" and not paused:
        refused, slot = ask.get("refused") or (), ask.get("slot")
        bad = refused if callable(refused) else lambda k: k["id"] in refused
        rest = [] if "own" in tried else [k for k in keys if k["id"] not in tried and (slot is None or str(k.get("slot")) == str(slot)) and fits(k)]
        key = next((k for k in rest if not bad(k)), rest[0] if rest else None)
        if key:
            return {"key": dict(key), "from": "vault"}
        if not tried and state == "starting" and not waited:
            return {"wait": True}
    if tried:
        return stop("refused", at(tried[-1]))  # 보관함 키가 다 거절돼도 직접 넣은 키로는 안 넘어가요
    if pick == "own" and not own:
        return stop("gone")
    return {"key": own, "from": "own"} if own else {"key": None, "from": ""}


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
        self._kick = threading.Event()  # 키를 기다리는 요청이 있으면 다음 차례를 안 기다리고 붙어 봐요
        threading.Thread(target=self._run, name="key-vault", daemon=True).start()

    def _tell(self):
        for fn in list(self._subs):
            try:
                fn()
            except Exception:  # 제품 쪽 잘못은 제품이 봐요
                pass

    def _pull(self, line):
        m = line.call({"op": "get"})
        if not m.get("ok"):
            raise (_Locked if m.get("error") == "locked" else OSError)(m.get("error"))
        keys = [k for k in m.get("keys", []) if not self.companies or k["company"] in self.companies]
        with self._lock:
            if self._stop.is_set():
                return
            fresh = self.state != "on" or keys != self._keys or m.get("removed", []) != self._removed
            self._keys, self._removed, self.state = keys, m.get("removed", []), "on"
            for k in keys:
                self._known |= _shapes(k["value"])
        self._first.set()
        if fresh:
            self._tell()

    def _run(self):
        tries = 0
        while not self._stop.is_set():
            line, locked = None, False
            try:
                line = _Line(self.product, self.home, self._stop)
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
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            finally:
                if line:
                    line.f.close()
            if self._stop.is_set():
                return
            was, self.state = self.state, "locked" if locked else "off" if os.path.isdir(self.home) else "none"
            self._first.set()
            if was != self.state:
                self._tell()  # 받아 둔 키는 끌 때까지 메모리로 계속 써요
            if self._kick.wait(30 if self.state == "none" else (2, 5, 30)[min(tries, 2)]):
                self._kick.clear()
                tries = -1
            tries += 1

    def ready(self, ms):
        self._first.wait(ms / 1000)

    def keys(self, company, slot=None):
        with self._lock:
            return [dict(k) for k in self._keys if k["company"] == company and (slot is None or str(k.get("slot")) == str(slot))]

    def removed(self):
        with self._lock:
            return list(self._removed)

    def choose(self, paused=False, **ask):
        """이 요청을 보낼 키. ask 는 decide 와 같고 paused 는 이 기기에서 받기를 껐나(값 또는 함수)예요.

        요청이 나가기 전에만 불러요. 기다려야 하면 WAIT 만큼 한 번만 기다려요(부른 실이 멈춰요).
        """

        def look(waited=False):
            off = self._stop.is_set() or bool(paused() if callable(paused) else paused)
            with self._lock:
                view = {"state": self.state, "keys": list(self._keys), "removed": list(self._removed), "paused": off}
            return decide(view, ask, waited)

        got, until, poke = look(), time.monotonic() + WAIT / 1000, 0
        if got.get("wait"):
            while time.monotonic() < until and look().get("wait"):
                if time.monotonic() >= poke:
                    if self.state != "starting":
                        self._kick.set()
                    poke = time.monotonic() + 1
                self._stop.wait(0.05)
            got = look(True)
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
        self._stop.set()
        self._kick.set()
        with self._lock:
            self._keys, self.state = [], "off"
        self._first.set()


def connect(product, companies=None, home=None):
    """바로 돌아와요. 붙기는 뒤에서 해요."""
    return Vault(product, companies, home)
