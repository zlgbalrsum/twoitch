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
        out |= {v, quote(v, safe=""), json.dumps(v)[1:-1], base64.b64encode(v.encode()).decode()}
    return {v for v in out if len(v) >= 8}


class _Line:
    """파이프 하나. 읽기와 쓰기를 한 실에서 차례로만 해요(윈도우 파이프는 동시에 하면 멈춰요)."""

    def __init__(self, product, home):
        with open(os.path.join(home, "link.json"), encoding="utf-8") as f:
            link = json.load(f)
        pipe = link["pipe"]
        if link.get("v") != 1 or not re.fullmatch(r"\\\\\.\\pipe\\[\w.-]+", pipe):
            raise OSError("bad link")
        self.changed = False
        self.f = open(pipe, "r+b", buffering=0)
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
        self.f.write((json.dumps(msg) + "\n").encode())

    def read(self):
        buf = getattr(self, "rest", b"")
        while b"\n" not in buf:
            part = self.f.read(65536)
            if not part or len(buf) > 8_000_000:
                raise OSError("closed")
            buf += part
        line, self.rest = buf.split(b"\n", 1)
        return json.loads(line)

    def call(self, msg):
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
            raise OSError(m.get("error"))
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
            line = None
            try:
                line = _Line(self.product, self.home)
                line.call({"op": "watch"})  # 지켜보기를 먼저 걸어야 받는 순간에 바뀐 키도 안 놓쳐요
                self._pull(line)
                tries = 0
                while not self._stop.is_set():
                    if not line.changed:
                        line.changed = line.read().get("op") == "changed"
                    if line.changed:
                        line.changed = False
                        self._pull(line)
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
            finally:
                if line:
                    line.f.close()
            if self._stop.is_set():
                return
            was, self.state = self.state, "off" if os.path.isdir(self.home) else "none"
            self._first.set()
            if was == "on":
                self._tell()  # 받아 둔 키는 끌 때까지 메모리로 계속 써요
            self._stop.wait(30 if self.state == "none" else (2, 5, 30)[min(tries, 2)])
            tries += 1

    def ready(self, ms):
        self._first.wait(ms / 1000)

    def keys(self, company, slot=None):
        with self._lock:
            return [dict(k) for k in self._keys if k["company"] == company and (slot is None or str(k.get("slot")) == str(slot))]

    def removed(self):
        with self._lock:
            return list(self._removed)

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
        with self._lock:
            self._keys, self.state = [], "off"
        self._first.set()


def connect(product, companies=None, home=None):
    """바로 돌아와요. 붙기는 뒤에서 해요."""
    return Vault(product, companies, home)
