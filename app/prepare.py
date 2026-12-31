"""검은 창 없이 설치하고 켭니다. 진행과 오류는 투위치 모양 준비 화면(web/prepare.html)에 보여 줘요.

bat 이 `pythonw -m app.prepare run|install|report` 로 불러요. 부품을 깔기 전에도 돌아야 해서 파이썬에 든 것만 써요.
"""

from __future__ import annotations

from collections import deque
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from typing import Any
import urllib.parse
import webbrowser

from . import brand, deps

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
_FILES = {
    "/": ("prepare.html", "text/html"),
    "/prepare.css": ("prepare.css", "text/css"),
    "/prepare.js": ("prepare.js", "application/javascript"),
    **{f"/{name}": (name, "text/css") for name in ("design-shared.css", "theme.css", "parts.css", "style.css", "controls.css")},
}
_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
_SLOW_START_SEC = 3.0
_GONE_SEC = 150.0  # 뒤로 간 탭은 1분에 한 번만 물어볼 수 있어요.
# 고르는 음성 부품. 번호는 deps.OPTIONAL 과 같아요.
VOICES = (
    ("1", "안 깔아요", "나중에 설치 파일을 다시 눌러 깔 수 있어요."),
    ("2", "AI 열쇠로 받아쓰기", "약 2MB"),
    ("3", "PC 안에서 받아쓰기까지", "약 300MB. 모델 490MB는 앱에서 따로 받아요."),
)


def data_dir() -> Path:
    """config.get_data_dir 과 같은 자리. 그 파일은 부품이 있어야 읽혀서 여기서 따로 찾아요(시험이 견줘요)."""
    override = os.environ.get("GAME_BUDDY_DATA_DIR", "").strip()
    return Path(override) if override else Path(os.environ.get("LOCALAPPDATA", "").strip() or ".") / "game-buddy"


def saved_theme() -> str:
    """화면 색만 읽어요. 못 읽으면 앱의 처음 색(밤)이에요."""
    try:
        theme = json.loads((data_dir() / "config.json").read_text(encoding="utf-8-sig")).get("theme")
    except (OSError, ValueError, AttributeError):
        return "default"
    return "light" if str(theme or "").strip().lower() in {"light", "halo_light"} else "default"


def hide_private(text: str) -> str:
    """기록을 남에게 보여 줘도 윈도우 계정 이름이 안 보이게 해요."""
    home = str(Path.home())
    for form in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        text = re.sub(re.escape(form), "~", text, flags=re.I)
    return re.sub(r"(https?://)[^/\s@]+@", r"\1", text)


def explain_pip(log: str) -> tuple[str, str]:
    """pip 기록에서 (까닭, 할 일)을 쉬운 말로 골라요."""
    low = log.lower()
    if "no module named pip" in low:
        return "파이썬에 설치 도구(pip)가 없어요", "파이썬 설치 파일을 다시 열어 Modify를 누르고 pip에 체크해 주세요."
    if "no space left" in low or "errno 28" in low or "winerror 112" in low:
        return "디스크에 빈자리가 없어요", "자리를 비운 뒤 다시 해 주세요."
    if "certificate_verify_failed" in low or "sslerror" in low:
        return "안전한 연결을 확인하지 못했어요", "PC의 날짜와 시간을 맞추고, 회사나 학교 인터넷이면 다른 인터넷으로 바꿔 주세요."
    if any(s in low for s in ("getaddrinfo", "failed to establish a new connection", "newconnectionerror", "read timed out",
                              "connecttimeout", "connection aborted", "connectionreseterror", "proxyerror", "cannot connect to proxy")):
        return "인터넷에 연결하지 못했어요", "인터넷 연결을 확인한 뒤 다시 해 주세요."
    if "winerror 5" in low or "access is denied" in low or "errno 13" in low or "winerror 32" in low:
        return "파일을 바꾸지 못했어요", "켜 둔 투위치를 끄고, 백신이 막고 있는지 확인한 뒤 다시 해 주세요."
    if "requires-python" in low or "no matching distribution" in low or "failed to build" in low or "failed building wheel" in low:
        return "이 파이썬에 맞는 부품을 찾지 못했어요", "Python 3.12나 3.13(64비트)을 설치한 뒤 다시 해 주세요."
    return "부품을 깔지 못했어요", "다시 해도 같으면 아래 기록을 도와줄 사람에게 보여 주세요."


def _python() -> str:
    """창 없는 pythonw 로 돌고 있어도 설치는 같은 자리의 python 이 해요."""
    exe = Path(sys.executable)
    plain = exe.with_name(re.sub("pythonw", "python", exe.name, flags=re.I))
    return str(plain if plain.is_file() else exe)


def _quiet_python() -> str:
    exe = Path(sys.executable)
    quiet = exe.with_name(re.sub(r"^python(?!w)", "pythonw", exe.name, flags=re.I))
    return str(quiet if quiet.is_file() else exe)


class _Tail(io.TextIOBase):
    """검은 창에 찍던 글을 마지막 몇 줄만 들고 있어요."""

    def __init__(self) -> None:
        self._parts: deque[str] = deque(maxlen=400)

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        self._parts.append(text)
        return len(text)

    def text(self) -> str:
        return "".join(self._parts).strip()


class Prepare:
    """준비 화면의 상태와 할 일. 화면은 view() 를 물어보고 do() 로 단추를 눌러요."""

    def __init__(self, mode: str = "install") -> None:
        self.mode = mode
        self.lock = threading.Lock()
        self.log: deque[str] = deque(maxlen=600)
        self.closed = threading.Event()
        self.last_seen = time.monotonic()
        self.seen = False
        self.voice = "1"
        self.state: dict[str, Any] = {}
        self.set("wait", "준비하고 있어요")

    def set(self, phase: str, title: str, text: str = "", *, step: int = 0, progress: float | None = None,
            actions: tuple[tuple[str, str], ...] = (), now: str = "") -> None:
        # actions 의 첫 단추가 가장 많이 누르는 것이에요.
        self.state = {"phase": phase, "title": title, "text": hide_private(text), "step": step,
                      "progress": progress, "actions": actions, "now": now}

    def view(self) -> dict[str, Any]:
        self.last_seen, self.seen = time.monotonic(), True
        return {**self.state, "mode": self.mode, "log": hide_private("\n".join(self.log)),
                "bye": self.closed.is_set(), "voices": VOICES if self.state["phase"] == "choose" else ()}

    def do(self, what: str, voice: str = "") -> bool:
        """지금 화면에 있는 단추만 먹어요. 두 번 눌러도 처음 것만 해요."""
        with self.lock:
            if what not in {name for name, _ in self.state["actions"]}:
                return False
            self.state = {**self.state, "actions": ()}
        if what == "voice" and voice:  # 실패한 뒤 「다시 하기」에는 고르는 칸이 없어서 앞에 고른 것을 다시 깔아요.
            self.voice = voice if voice in deps.OPTIONAL else "1"
        jobs = {"install": self.install, "voice": self.install_voice, "start": self.start, "folder": self.open_folder, "stop": self.stop_stuck}
        page = {"stuck": self.show_stuck, "ask": self.ask_stop}.get(what)
        if page:  # 글만 바꾸는 단추예요.
            page()
            return True
        job = jobs.get(what)
        if job is None:  # close
            self.closed.set()
        else:
            threading.Thread(target=self._guard, args=(job,), daemon=True).start()
        return True

    def _guard(self, job: Any) -> None:
        try:
            job()
        except Exception as exc:
            self.log.append(traceback.format_exc())
            self.set("failed", "준비하지 못했어요", f"{type(exc).__name__}: {exc}", actions=(("install", "다시 하기"), ("close", "닫기")))

    # ---------- 설치 ----------
    def _run(self, *args: str, names: tuple[str, ...] = ()) -> bool:
        cmd = [_python(), "-B", *args]
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_INPUT": "1"}
        proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
        assert proc.stdout is not None
        found: set[str] = set()
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            self.log.append(line)
            if not names:
                continue
            match = re.match(r"\s*(Collecting|Requirement already satisfied:)\s+([A-Za-z0-9_.-]+)", line)
            if match:
                name = next((n for n in names if n.lower() == match[2].lower()), "")
                if name:
                    found.add(name)
                now = f"{match[2]} 받는 중"
            elif "Installing collected packages" in line:
                now = "받은 부품을 넣는 중"
                found = set(names)
            else:
                continue
            self.state = {**self.state, "now": now, "progress": min(.95, (len(found) + .3) / (len(names) + 1))}
        return proc.wait() == 0

    def _pip(self, *args: str, names: tuple[str, ...]) -> bool:
        return self._run("-m", "pip", "install", "--progress-bar", "off", "--retries", "2", *args, names=names)

    def install(self) -> None:
        self.log.clear()
        names = tuple(name for name, _ in deps.required())
        self.set("work", "부품을 깔고 있어요", f"꼭 필요한 {len(names)}개를 받아요. 인터넷이 느리면 몇 분 걸려요.", step=1, progress=0, now="받을 것을 찾는 중")
        # 깐 뒤에는 새 파이썬으로 다시 세어 봐요. 지금 파이썬은 처음 본 목록을 기억하고 있어요.
        if not (self._pip("-r", str(ROOT / "requirements.txt"), names=names) and self._run(str(ROOT / "app" / "deps.py"))):
            why, todo = explain_pip("\n".join(self.log))
            self.set("failed", why, todo, step=1, actions=(("install", "다시 하기"), ("close", "닫기")))
            return
        if self.mode != "install":
            self.start()
            return
        self.set("choose", "「누르고 말하기」도 쓸까요?", "키를 누른 채 말하면 글로 바꿔 보내는 기능이에요. 안 깔아도 나머지는 다 돼요.",
                 step=2, actions=(("voice", "다음"),))

    def install_voice(self) -> None:
        parts = deps.OPTIONAL.get(self.voice)
        if parts:
            names = tuple(re.split(r"[<>=!~]", part)[0] for part in parts)
            self.set("work", "말하기 부품을 깔고 있어요", dict((k, t) for k, _n, t in VOICES)[self.voice], step=2, progress=0, now="받을 것을 찾는 중")
            self.log.clear()
            if not self._pip(*parts, names=names):
                why, todo = explain_pip("\n".join(self.log))
                self.set("failed", why, f"{todo} 말하기 부품만 빠졌고 투위치는 바로 켤 수 있어요.", step=2,
                         actions=(("voice", "다시 하기"), ("start", "그냥 켜기"), ("close", "닫기")))
                return
        self.set("done", "다 됐어요", "다음부터는 run.bat만 누르면 켜져요.", step=3, progress=1, actions=(("start", "투위치 켜기"), ("close", "닫기")))

    # ---------- 켜기 ----------
    def start(self) -> None:
        """새 파이썬으로 켜요. 방금 깐 부품을 처음부터 읽어야 하고, 이 창은 곧 닫혀요."""
        self.set("work", "투위치를 켜고 있어요", "잠시 뒤 앱 창이 열려요.", step=3, progress=None)
        before = _running_stamp()
        mode = "report" if self.mode == "report" else "run"
        child = subprocess.Popen([_quiet_python(), "-B", "-m", "app.prepare", mode], cwd=str(ROOT), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        end = time.monotonic() + 20
        while time.monotonic() < end and child.poll() is None and _running_stamp() == before:
            time.sleep(.15)
        time.sleep(1.2)  # 앱 창이 뜰 때까지 빈 바탕이 보이지 않게 해요.
        self.closed.set()

    # ---------- 멈춘 투위치 ----------
    def show_stuck(self) -> None:
        self.set("failed", "먼저 켠 투위치가 답하지 않아요", "잠깐 바쁜 것일 수 있어요. 조금 뒤 「다시 켜기」를 누르고, 또 이 화면이 나오면 멈춘 투위치를 꺼 주세요.",
                 step=3, actions=(("start", "다시 켜기"), ("ask", "멈춘 투위치 끄기"), ("close", "닫기")))

    def ask_stop(self) -> None:
        self.set("ask", "멈춘 투위치를 끌까요?", "끄고 바로 새로 켜요. 마지막 대화 몇 마디는 저장되지 않았을 수 있어요.",
                 step=3, actions=(("stuck", "취소"), ("stop", "끄고 다시 켜기")))

    def stop_stuck(self) -> None:
        from .instance import InstanceLock, end_stuck  # 켜 볼 때만 필요해요.

        self.set("work", "멈춘 투위치를 끄고 있어요", "잠시만 기다려 주세요.", step=3)
        # 그사이 깨어났으면 끄지 않아요. 다시 켜면 창만 새로 열려요.
        if InstanceLock(data_dir()).find_running(2)[0] or end_stuck(data_dir()):
            self.start()
            return
        self.set("failed", "멈춘 투위치를 끄지 못했어요", "PC를 다시 켠 뒤 run.bat을 눌러 주세요.", step=3, actions=(("start", "다시 켜기"), ("close", "닫기")))

    def open_folder(self) -> None:
        if os.name == "nt":
            os.startfile(ROOT)  # type: ignore[attr-defined]
        self.closed.set()


def _running_stamp() -> int:
    try:
        return (data_dir() / "running.json").stat().st_mtime_ns
    except OSError:
        return 0


def _handler(work: Prepare, key: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_args: Any) -> None:
            pass

        def _send(self, body: bytes, kind: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, body: Any, status: int = 200) -> None:
            self._send(json.dumps(body, ensure_ascii=False).encode(), "application/json", status)

        def _allowed(self, given: str) -> bool:
            # 다른 웹 페이지가 이 PC 에 설치를 시키지 못하게, 창을 열 때 만든 열쇠와 주소를 함께 봐요.
            host = f"127.0.0.1:{self.server.server_address[1]}"
            return self.headers.get("Host") == host and secrets.compare_digest(given.encode(), key.encode())

        def do_GET(self) -> None:
            url = urllib.parse.urlsplit(self.path)
            if url.path == "/state":
                return self._json(work.view()) if self._allowed(self.headers.get("X-Key", "")) else self._json({}, 403)
            file = _FILES.get(url.path)
            if file is None:
                return self._json({}, 404)
            if url.path == "/" and not self._allowed(urllib.parse.parse_qs(url.query).get("k", [""])[0]):
                return self._json({}, 403)
            body = (WEB / file[0]).read_bytes()
            if url.path == "/":
                body = body.replace(b'data-theme="default"', f'data-theme="{saved_theme()}"'.encode())
            self._send(body, file[1])

        def do_POST(self) -> None:
            size = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(size) if 0 <= size <= 4096 else b""
            if self.path != "/do" or not self._allowed(self.headers.get("X-Key", "")):
                return self._json({}, 403)
            try:
                asked = json.loads(body)
                done = work.do(str(asked["do"]), str(asked.get("voice") or ""))
            except (ValueError, KeyError, TypeError, AttributeError):
                return self._json({}, 400)
            return self._json({"ok": done})

    return Handler


def _find_browser() -> str:
    """start.find_app_browser 와 같은 차례. 그 파일은 부품이 있어야 읽혀요."""
    for name, *place in (("msedge", "Microsoft", "Edge"), ("chrome", "Google", "Chrome"), ("brave", "BraveSoftware", "Brave-Browser")):
        found = shutil.which(name)
        if found:
            return found
        for base in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            path = Path(os.environ.get(base, "").strip() or "?", *place, "Application", f"{name}.exe")
            if path.is_file():
                return str(path)
    return ""


def _open_window(url: str, profile: Path) -> subprocess.Popen[bytes] | None:
    browser = _find_browser() if os.name == "nt" else ""
    if not browser:
        webbrowser.open(url)
        return None
    wide, tall = 540, 640
    user = ctypes.windll.user32
    x, y = (max(0, (user.GetSystemMetrics(i) - size) // 2) for i, size in ((0, wide), (1, tall)))
    # 앱 창과 같은 색의 제목 줄. 앱의 프로필은 건드리지 않고, 쓰고 지우는 폴더를 따로 써요.
    look = profile / "window-theme"
    look.mkdir(parents=True)
    css = (WEB / "theme.css").read_text(encoding="utf-8").partition(':root[data-theme="light"]')[2 if saved_theme() == "light" else 0]
    head, text = ([int(re.search(name + r":\s*#(\w{6})", css)[1][i:i + 2], 16) for i in (0, 2, 4)] for name in ("--tw-strip", "--tw-strip-text"))  # type: ignore[index]
    colors = {**{n: head for n in ("frame", "frame_inactive", "toolbar")}, **{n: text for n in ("tab_text", "tab_background_text", "toolbar_text")}}
    (look / "manifest.json").write_text(json.dumps({"manifest_version": 3, "name": brand.NAME, "version": "1.0", "theme": {"colors": colors}}), encoding="utf-8")
    try:
        return subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}", f"--window-size={wide},{tall}", f"--window-position={x},{y}",
                                 "--no-first-run", "--no-default-browser-check", "--disable-features=msImplicitSignin", "--disable-sync",
                                 "--mute-audio", f"--load-extension={look}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        webbrowser.open(url)
        return None


def _end_browser(profile: Path) -> None:
    """화면이 스스로 못 닫았을 때만, 이 준비용 폴더를 쓰는 브라우저 하나를 끝내요. 다른 엣지 창은 안 건드려요."""
    if os.name != "nt":
        return
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    user.FindWindowExW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p]
    user.FindWindowExW.restype = ctypes.c_void_p
    user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    pid = ctypes.c_ulong()
    window = user.FindWindowExW(-3, None, "Chrome_MessageWindow", str(profile))
    if not window or not user.GetWindowThreadProcessId(window, ctypes.byref(pid)) or not pid.value:
        return
    process = kernel.OpenProcess(1, False, pid.value)
    if process:
        kernel.TerminateProcess(process, 0)
        kernel.CloseHandle(process)


def show(work: Prepare, opener: Any = _open_window) -> None:
    """준비 화면을 열고, 닫힐 때까지 기다려요. 설치하는 중에 창을 닫으면 받던 것은 끝내고 꺼져요."""
    key = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(work, key))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for old in Path(tempfile.gettempdir()).glob("twoitch-prepare-*"):  # 지난번에 바로 못 지운 준비용 폴더예요.
        try:
            if not old.is_symlink() and time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass
    profile = Path(tempfile.mkdtemp(prefix="twoitch-prepare-"))
    window = None
    try:
        window = opener(f"http://127.0.0.1:{server.server_address[1]}/?k={key}", profile)
        work.last_seen = time.monotonic()
        while not work.closed.wait(.2):
            quiet = time.monotonic() - work.last_seen
            # 브라우저가 창을 다른 프로세스에 넘기고 먼저 끝나기도 해서, 화면이 더 묻지 않을 때만 닫힌 것으로 봐요.
            gone = quiet > (_GONE_SEC if window is None or window.poll() is None else 5 if work.seen else 60)
            if gone and work.state["phase"] != "work":
                break
        time.sleep(.9)  # 화면이 닫으라는 답(bye)을 받아 스스로 닫을 틈이에요.
    finally:
        if window is not None:
            _end_browser(profile)
            if window.poll() is None:
                window.terminate()
        server.shutdown()
        server.server_close()
        for _ in range(60):  # 브라우저가 파일을 놓을 때까지 창 없이 기다려요.
            shutil.rmtree(profile, ignore_errors=True)
            if not profile.exists():
                break
            time.sleep(.25)


def _close_when_started(work: Prepare, before: int) -> None:
    while not work.closed.wait(.15):
        if _running_stamp() != before:
            work.closed.wait(1.2)
            work.closed.set()


def run_app(mode: str) -> int:
    """부품이 다 있을 때 켜요. 바로 켜지면 준비 화면은 안 떠요."""
    out = _Tail()
    old = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = out  # type: ignore[assignment]
    waiting = Prepare(mode)
    waiting.set("work", "투위치를 켜고 있어요", "평소보다 오래 걸리고 있어요. 잠시만 기다려 주세요.", step=3)
    screen = threading.Thread(target=show, args=(waiting,), daemon=True)
    before = _running_stamp()
    slow = threading.Timer(_SLOW_START_SEC, lambda: _running_stamp() == before and (screen.start(), _close_when_started(waiting, before)))
    slow.daemon = True
    trace, code = "", 0
    if mode == "run":
        slow.start()
    try:
        code = int(importlib.import_module("start").main(["--report"] if mode == "report" else []))
    except (Exception, SystemExit) as exc:
        code, trace = 1, "".join(traceback.format_exception(exc))
    finally:
        slow.cancel()
        waiting.closed.set()
        if screen.is_alive():
            screen.join(8)
        sys.stdout, sys.stderr = old
    said = out.text()
    if mode == "run" and code == 0:
        return 0
    work = Prepare(mode)
    work.log.extend(line for line in (said, trace) if line)
    if mode == "report" and code == 0:
        work.set("done", "문제 기록을 만들었어요", said, progress=1, actions=(("folder", "폴더 열기"), ("close", "닫기")))
    elif mode == "run" and code == importlib.import_module("app.instance").STUCK:
        work.show_stuck()
    elif trace:
        broken = "ImportError" in trace or "ModuleNotFoundError" in trace
        work.set("failed", "투위치가 갑자기 꺼졌어요" if not broken else "부품을 읽지 못했어요",
                 "다시 켜 보고, 또 그러면 아래 기록을 도와줄 사람에게 보여 주세요." if not broken else "부품을 다시 깔면 대부분 고쳐져요.", step=3,
                 actions=(("install", "부품 다시 깔기"), ("start", "다시 켜기"), ("close", "닫기")) if broken
                 else (("start", "다시 켜기"), ("close", "닫기")))
    else:
        text = re.sub(r"^\[켜지 못했어요\]\s*", "", said) or "까닭을 적지 못했어요."
        work.set("failed", "켜지 못했어요", text, step=3, actions=(("start", "다시 켜기"), ("close", "닫기")))
    show(work)
    return code


def main(argv: list[str] | None = None) -> int:
    given = sys.argv[1:] if argv is None else argv
    mode = given[0] if given and given[0] in ("run", "install", "report") else "run"
    os.chdir(ROOT)
    work = Prepare(mode)
    if mode == "install":
        work.set("wait", "준비하고 있어요", actions=(("install", ""),))
        work.do("install")
        show(work)
        return 0
    try:
        missing = deps.problems()
    except (OSError, ValueError):
        missing = ["필요한 부품 목록을 읽지 못했어요. 받은 파일을 다시 풀어 주세요."]
    if not missing:
        return run_app(mode)
    work.set("need", "켜기 전에 부품이 필요해요", "\n".join(missing), step=1, actions=(("install", "깔고 켜기"), ("close", "닫기")))
    show(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
