"""창 테마 색·파비콘 그리기·설치 글꼴 목록 (HTTP와 무관한 화면 꾸밈 재료)."""

from __future__ import annotations

import base64
import hashlib
import html
import io
import json
import os
import re
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import brand
from .storage import atomic_write_text

try:
    import winreg
except ImportError:  # pragma: no cover
    winreg = None  # type: ignore[assignment]

THEME_CHROME_PALETTE: dict[str, dict[str, Any]] = {
    "folklore": {
        "dark": True,
        "caption": "#1c0709",
        "text": "#f5e9ea",
        "icon_bg": "#5c141c",
        "icon_fg": "#f7e8ea",
        "dot": "#ff4d5a",
        "border": "#8a2430",
    },
    "halo_dark": {
        "dark": True,
        "caption": "#0f172a",
        "text": "#e2e8f0",
        "icon_bg": "#1e3a5f",
        "icon_fg": "#e0f2fe",
        "dot": "#38bdf8",
        "border": "#335c8a",
    },
    "halo_light": {
        "dark": False,
        "caption": "#f2efe8",
        "text": "#1f2430",
        "icon_bg": "#233044",
        "icon_fg": "#f8f6f1",
        "dot": "#c2410c",
        "border": "#3b4c66",
    },
}


# default · light 의 창 제목줄 · 로고 색은 따로 적지 않고 화면 색 원본(web/theme.css)에서 읽어요.
_WEB_DIR = Path(__file__).resolve().parent.parent / "web"
_THEME_CHROME_SOURCE: dict[str, tuple[str, dict[str, str]]] = {
    "default": (":root", {"border": "--tw-main"}),
    "light": (':root[data-theme="light"]', {"border": "--tw-strip"}),
}
_THEME_CHROME_VARS: dict[str, str] = {
    "caption": "--head",  # 앱 머리와 한 색으로 이어져요
    "text": "--tw-strip-text",
    "icon_bg": "--tw-main",
    "icon_fg": "--tw-on-main",
    "dot": "--tw-strip-live",
}


def read_web_theme_vars(web_dir: Path, selector: str) -> dict[str, str]:
    """web 의 색 원본에서 한 판의 CSS 변수를 읽습니다. 처음 판(:root) 위에 그 판의 값을 덮어요."""
    found: dict[str, str] = {}
    css = "\n".join((web_dir / name).read_text(encoding="utf-8") for name in ("design-shared.css", "theme.css"))
    blocks = re.findall(r"^(:root[^\s{]*)\s*\{([^{}]*)\}", re.sub(r"/\*.*?\*/", "", css, flags=re.S), flags=re.M)
    for want in dict.fromkeys((":root", selector)):
        for head, body in blocks:
            if head == want:
                found.update((k, v.strip()) for k, v in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", body))
    return found


def _load_web_chrome(theme: str) -> dict[str, Any] | None:
    selector, extra = _THEME_CHROME_SOURCE[theme]
    try:
        values = read_web_theme_vars(_WEB_DIR, selector)
    except (OSError, UnicodeDecodeError):
        return None
    pal: dict[str, Any] = {"dark": True}  # 방송 띠는 낮에도 짙어서 창 단추 그림은 밝아야 보여요
    for key, name in {**_THEME_CHROME_VARS, **extra}.items():
        value = values.get(name, "")
        for _ in range(4):
            ref = re.fullmatch(r"var\((--[\w-]+)\)", value)
            if not ref:
                break
            value = values.get(ref.group(1), "")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            return None
        pal[key] = value.lower()
    return pal


# 화면 파일을 못 읽으면 가장 가까운 옛 판 색으로 켜요.
THEME_CHROME_PALETTE["default"] = _load_web_chrome("default") or dict(THEME_CHROME_PALETTE["halo_dark"])
THEME_CHROME_PALETTE["light"] = _load_web_chrome("light") or dict(THEME_CHROME_PALETTE["halo_light"])

# 창과 작업 표시줄에 필요한 100~400% 배율별 크기, 큰 아이콘과 기존 요청 크기를 함께 보존해요.
WINDOW_ICON_SIZES = {step: (6 * step, 4 * step) for step in range(4, 17)}
_FAVICON_ALLOWED_SIZES = frozenset(
    {n for pair in WINDOW_ICON_SIZES.values() for n in pair} | {80, 128, 144, 192, 256}
)
_FAVICON_DEFAULT_PNG_SIZE = 256
_FAVICON_ICO_SIZES = tuple((n, n) for n in sorted(_FAVICON_ALLOWED_SIZES))
_FAVICON_CACHE_LOCK = threading.Lock()
_FAVICON_CACHE: dict[tuple[str, str], bytes] = {}
_FAVICON_PNG_CACHE: dict[tuple[str, int], bytes] = {}


def _normalize_theme_key(raw: Any) -> str:
    key = str(raw or "").strip().lower()
    if key == "office":
        return "halo_dark"
    if key in THEME_CHROME_PALETTE:
        return key
    return "folklore"


def _hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    s = str(hex_str or "").strip().lstrip("#")
    val = int(s, 16)
    return (val >> 16) & 0xFF, (val >> 8) & 0xFF, val & 0xFF


def build_chromium_theme_prefs(theme: Any) -> dict[str, Any]:
    """THEME_CHROME_PALETTE 단일 원본에서 Chromium browser.theme 딕셔너리를 생성합니다."""
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    caption = str(pal["caption"]).strip().lstrip("#")
    r, g, b = _hex_to_rgb(caption)
    return {
        "color_scheme2": 2 if bool(pal["dark"]) else 1,
        "user_color2": (0xFF000000 | int(caption, 16)) - 0x100000000,
        "color_variant2": 1,
        "is_grayscale2": (max(r, g, b) - min(r, g, b)) <= 6,
        "follows_system_colors": False,
    }


def shown_theme(raw: Any) -> str:
    """저장된 테마 값이 화면에서 실제로 보이는 판입니다. 옛 이름은 web/app.js 의 LEGACY_THEME_MAP 과 같게 옮겨요."""
    return "light" if str(raw or "").strip().lower() in {"light", "halo_light"} else "default"


_NOTICE_FILES = ("design-shared.css", "theme.css", "style.css")
_NOTICE_CSS = """
body{display:grid;place-items:center;min-height:100vh;height:auto;padding:var(--tw-page);overflow:auto;word-break:keep-all;overflow-wrap:anywhere}
main{max-width:34em;border:1px solid var(--line2);border-top:3px solid var(--accent);background:var(--panel);padding:clamp(18px,4vw,36px);border-radius:6px;letter-spacing:.05em}
h1{display:flex;align-items:center;gap:12px;margin-bottom:var(--ds-space-md);font:700 var(--ds-text-heading)/1.5 var(--air-headline);color:var(--title)}
h1::before{content:"";flex:none;width:16px;height:16px;border-left:5px solid var(--accent-icon);border-right:5px solid var(--green)}
main.is-bad{border-top-color:var(--red)}
.is-bad h1{color:var(--red)}
.is-bad h1::before{border-color:var(--red)}
p{margin:0;line-height:1.7;white-space:pre-line}
"""


def notice_page(theme: Any, title: str, text: str, *, bad: bool = False, alone: bool = False) -> bytes:
    """글만 있는 안내 화면. 파일을 내줄 서버가 곧 닫히는 자리에서는(alone) 색과 글꼴까지 한 파일에 담아요."""
    if alone:
        css = ""
        for name in _NOTICE_FILES:
            try:
                css += (_WEB_DIR / name).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                pass  # 파일이 없어도 글은 보여요.
        look = f"<style>{css}</style>"
    else:
        look = "".join(f'<link rel="stylesheet" href="/{name}">' for name in _NOTICE_FILES)
    shown = shown_theme(theme)
    icon = base64.b64encode(_render_favicon_svg(shown)).decode()
    return f"""<!doctype html>
<html lang="ko" data-theme="{shown}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{brand.SHORT}</title>
<link rel="icon" type="image/svg+xml" href="data:image/svg+xml;base64,{icon}">
{look}<style>{_NOTICE_CSS}</style>
</head><body><main{' class="is-bad"' if bad else ""}><h1>{html.escape(title)}</h1><p>{html.escape(text)}</p></main></body></html>
""".encode()


def _window_color_rules(css: str) -> Iterator[tuple[str, str]]:
    """창을 켜기 전에도 적용을 확정할 수 있는 화면 규칙만 읽어요."""
    # 따옴표 안의 문장부호와 주석은 규칙의 시작이나 끝이 아니에요.
    def mask(m: re.Match[str]) -> str:
        token = m.group()
        if token.startswith("/*"):
            return ""
        return re.sub(r"[{};]", " ", token)

    css = re.sub(r"""/\*.*?(?:\*/|\Z)|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\\.""", mask, css, flags=re.S)
    parts = re.split(r"([{}])", css)
    active = [True]
    for i in range(1, len(parts), 2):
        if parts[i] == "}":
            if len(active) > 1:
                active.pop()
            continue
        # @charset · @import 같은 앞선 선언은 건너뛰고 바깥 파일은 읽지 않아요.
        head = parts[i - 1].rsplit(";", 1)[-1].strip()
        parent = active[-1]
        media = re.fullmatch(r"@media\s+(.+)", head, flags=re.I | re.S)
        enabled = bool(media and any(
            " ".join(branch.lower().split()) in ("all", "screen", "only screen", "not print")
            for branch in media.group(1).split(",")
        ))
        active.append(parent and enabled)
        if parent and head and not head.startswith("@") and i + 2 < len(parts) and parts[i + 2] == "}":
            yield head, parts[i + 1]


def _custom_theme_vars(data_dir: Path, theme: str) -> dict[str, str]:
    """현재 테마와 루트에 직접 지정한 색만 써요. 파일 순서는 /custom-theme.css 와 같아요."""
    for path in (data_dir / "custom-theme.css", _WEB_DIR.parent / "themes" / "custom.css"):
        try:
            if path.is_symlink() or not path.is_file():
                continue
            css = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            continue
        # 기본 색의 선택자는 :root, 밝은 띠와 글씨는 :root[data-theme="light"]예요.
        # --head는 루트에서 먼저 계산돼요. body에서 직접 바꾼 --head는 그 뒤에 적용돼요.
        base = {"--head": 10, "--tw-strip": 20 if theme == "light" else 10,
                "--tw-strip-text": 20 if theme == "light" else 10}
        colors: dict[str, tuple[bool, bool, int, str]] = {}
        for selectors, body in _window_color_rules(css):
            ranks = []
            for selector in selectors.split(","):
                s = re.sub(r"\s*=\s*", "=", selector.strip().replace('"', "").replace("'", ""))
                if s == "body":
                    ranks.append((True, 1))
                    continue
                suffix = next((tag for tag in ("[data-theme]", f"[data-theme={theme}]") if s.endswith(tag)), "")
                prefix = s.removesuffix(suffix)
                if prefix in ("html", ":root") or (not prefix and suffix):
                    ranks.append((False, {"": 0, "html": 1, ":root": 10}[prefix] + (10 if suffix else 0)))
            if not ranks:
                continue
            for prop in body.split(";"):
                match = re.fullmatch(r"\s*(--head|--tw-strip|--tw-strip-text)\s*:\s*#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})\s*(!important)?\s*", prop)
                if match:
                    name, digits, important = match.groups()
                    for on_body, weight in ranks:
                        if on_body and name == "--tw-strip":
                            continue
                        rank = (on_body, bool(important), weight)
                        if rank >= colors.get(name, (False, False, base[name], ""))[:3]:
                            value = digits if len(digits) == 6 else "".join(c * 2 for c in digits)
                            colors[name] = (*rank, "#" + value)
        return {key: ranked[-1] for key, ranked in colors.items()}
    return {}


def write_window_theme(profile_dir: Path, theme: Any) -> Path | None:
    """앱 창 제목 줄을 앱 머리와 똑같은 색으로 칠하는 브라우저 테마(색만 있고 코드는 없음)를 프로필 안에 만듭니다.

    Preferences 의 user_color2 는 브라우저가 밝기를 제 마음대로 바꿔 칠하고, 제목 줄을 브라우저가 직접 그려서
    DWM 색과 theme-color 는 앱 창에 닿지 않아요. 색을 그대로 쓰는 길은 테마뿐이에요.
    """
    key = shown_theme(theme)
    pal = THEME_CHROME_PALETTE[key]
    custom = _custom_theme_vars(profile_dir.parent, key)
    head = list(_hex_to_rgb(custom.get("--head") or custom.get("--tw-strip") or pal["caption"]))
    text = list(_hex_to_rgb(custom.get("--tw-strip-text") or pal["text"]))
    colors = {name: head for name in ("frame", "frame_inactive", "toolbar")}
    colors.update({name: text for name in ("tab_text", "tab_background_text", "tab_background_text_inactive", "toolbar_text")})
    body = json.dumps({"manifest_version": 3, "name": brand.NAME, "version": "1.0", "theme": {"colors": colors}})
    # 브라우저가 폴더 주소로 테마를 기억해요. 색이 바뀌면 폴더 이름도 바뀌어야 새 색을 읽어요.
    folder = profile_dir / "window-theme" / f"{key}-{hashlib.sha256(body.encode()).hexdigest()[:8]}"
    try:
        # 브라우저에는 이 프로필 안에서 만든 색 전용 폴더만 넘겨요.
        if "," in str(folder) or folder.resolve() != profile_dir.parent.resolve() / profile_dir.name / "window-theme" / folder.name:
            return None
        atomic_write_text(folder / "manifest.json", body)
    except (OSError, RuntimeError):
        return None
    return folder


# 수신탑의 파형과 말풍선을 함께 그려요. 창과 웹은 같은 64칸 좌표를 써요.
_RECEIVER = (
    ("line", "rim", (8, 22, 5, 16, 9, 20, 14)),
    ("line", "rim", (8, 41, 5, 47, 9, 43, 14)),
    ("line", "case", (4, 22, 5, 16, 9, 20, 14)),
    ("line", "wave", (4, 41, 5, 47, 9, 43, 14)),
    ("dot", "rim", (31.5, 9, 8)),
    ("dot", "lamp", (31.5, 9, 5)),
    ("tail", "rim", (1, 13, 54, 13, 63, 22, 63, 43, 53, 53, 40, 53, 24, 63, 20, 63, 20, 53, 10, 53, 1, 44)),
    ("tail", "trail", (4, 16, 53, 16, 60, 23, 60, 42, 52, 50, 39, 50, 23, 60, 23, 50, 11, 50, 4, 43)),
    ("tail", "case", (4, 16, 57, 16, 57, 39, 49, 47, 35, 47, 23, 55, 23, 47, 11, 47, 4, 40)),
    ("tail", "screen", (9, 21, 52, 21, 52, 37, 46, 43, 15, 43, 9, 37)),
    ("line", "scan", (5.2, 12, 32, 19, 32, 23, 25, 29, 39)),
    ("line", "wave", (5.2, 29, 39, 37, 24, 41, 32, 50, 32)),
)


def _receiver_colors(theme: str) -> dict[str, str]:
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    return {
        "rim": pal["border"] if pal["border"] != pal["icon_bg"] else "#21103d",
        "screen": "#1f143b", "aerial": "#c6fff1",
        "case": pal["icon_bg"], "scan": pal["icon_fg"],
        "wave": pal["dot"], "lamp": pal["dot"], "trail": pal["dot"],
    }


def _render_favicon_svg(theme: str) -> bytes:
    colors = _receiver_colors(theme)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">']
    for shape, role, coords in _RECEIVER:
        color = colors[role]
        if shape == "box":
            x, y, right, bottom, radius = coords
            parts.append(f'<rect x="{x}" y="{y}" width="{right-x}" height="{bottom-y}" rx="{radius}" fill="{color}"/>')
        elif shape == "dot":
            x, y, radius = coords
            parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{color}"/>')
        elif shape == "tail":
            points = " ".join(map(str, coords))
            parts.append(f'<polygon points="{points}" fill="{color}"/>')
        else:
            points = " ".join(map(str, coords[1:]))
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="{coords[0]}" stroke-linejoin="round" stroke-linecap="round"/>')
    parts.append("</svg>")
    return "".join(parts).encode("utf-8")


def _draw_receiver(theme: str, size: int, *, grid: int = 1) -> Image.Image:
    colors = _receiver_colors(theme)
    image = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(image)
    k = size / 64

    def dot(x: float, y: float, r: float, color: str) -> None:
        draw.ellipse((round(x-r), round(y-r), round(x+r)-1, round(y+r)-1), fill=color)

    for shape, role, coords in _RECEIVER:
        color = colors[role]
        pts = [v*k for v in coords]
        if shape == "box":
            x, y, r, b, radius = map(round, pts)
            draw.rounded_rectangle((x, y, r-1, b-1), radius=radius, fill=color)
        elif shape == "dot":
            dot(pts[0], pts[1], pts[2], color)
        elif shape == "tail":
            draw.polygon(pts, fill=color)
        else:
            width = round(pts[0])
            points = list(zip(pts[1::2], pts[2::2]))
            # 작은 칸에서는 주사선의 수평 부분이 반투명한 두 줄로 갈라지지 않게 해요.
            if grid > 1 and size <= 20 * grid and role in ("scan", "wave") and len(points) >= 4:
                width = max(width, round(1.4 * grid))
                line_y = points[0 if role == "scan" else -1][1]
                mid = (int(line_y / grid) + .5) * grid
                points = [(x, mid if y == line_y else y) for x, y in points]
            draw.line(points, fill=color, width=width, joint="curve")
            for x, y in points:
                dot(x, y, width/2, color)
    return image


def _render_favicon_master_image(theme: str) -> Image.Image:
    return _draw_receiver(theme, 1024).convert("RGBa")


def _draw_small_favicon(theme: str, size: int) -> Image.Image:
    return _draw_receiver(theme, size*16, grid=16).reduce(16)


def _favicon_frame(theme: str, size: int, master: Image.Image | None = None) -> Image.Image:
    if size <= 48:
        return _draw_small_favicon(theme, size)
    if master is None:
        master = _render_favicon_master_image(theme)
    return master.resize((size, size), Image.Resampling.LANCZOS, reducing_gap=3).convert("RGBA")


def render_favicon_png(theme: str, size: int = _FAVICON_DEFAULT_PNG_SIZE) -> bytes | None:
    """테마와 허용 크기에 맞는 RGBA PNG 파비콘 바이트를 생성·캐시합니다."""
    norm = _normalize_theme_key(theme)
    sz = size if size in _FAVICON_ALLOWED_SIZES else _FAVICON_DEFAULT_PNG_SIZE
    cache_key = (norm, sz)
    with _FAVICON_CACHE_LOCK:
        cached = _FAVICON_PNG_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        resized = _favicon_frame(norm, sz)
        buf = io.BytesIO()
        resized.save(buf, format="PNG", optimize=True)
        data = buf.getvalue()
    except Exception:
        return None
    with _FAVICON_CACHE_LOCK:
        _FAVICON_PNG_CACHE[cache_key] = data
    return data


def _parse_favicon_size(raw: Any) -> int:
    if raw is None or isinstance(raw, bool):
        return _FAVICON_DEFAULT_PNG_SIZE
    try:
        sz = int(str(raw).strip())
    except ValueError:
        return _FAVICON_DEFAULT_PNG_SIZE
    return sz if sz in _FAVICON_ALLOWED_SIZES else _FAVICON_DEFAULT_PNG_SIZE


def _get_favicon_bytes(kind: str, theme: str, size: int = _FAVICON_DEFAULT_PNG_SIZE) -> bytes | None:
    norm = _normalize_theme_key(theme)
    if kind == "png":
        return render_favicon_png(norm, size)
    cache_key = (kind, norm)
    with _FAVICON_CACHE_LOCK:
        cached = _FAVICON_CACHE.get(cache_key)
    if cached is not None:
        return cached
    try:
        if kind == "svg":
            data = _render_favicon_svg(norm)
        elif kind == "ico":
            master = _render_favicon_master_image(norm)
            frames = [_favicon_frame(norm, sz, master) for sz, _ in _FAVICON_ICO_SIZES]
            buf = io.BytesIO()
            frames[-1].save(buf, format="ICO", sizes=_FAVICON_ICO_SIZES, append_images=frames[:-1])
            data = buf.getvalue()
        else:
            return None
    except Exception:
        return None
    with _FAVICON_CACHE_LOCK:
        _FAVICON_CACHE[cache_key] = data
    return data


_FONT_TYPE_SUFFIX_RE = re.compile(r"\s*\((?:TrueType|OpenType|All\s*res|Type\s*1|Bitmap)\)\s*$", re.IGNORECASE)
_FONT_STYLE_SUFFIX_RE = re.compile(
    r"[\s\-]+(?:Regular|Bold|Italic|Oblique|Medium|Semi\s*Bold|Demi\s*Bold|Extra\s*Bold|Ultra\s*Bold|"
    r"Light|Extra\s*Light|Ultra\s*Light|Thin|Black|Heavy|Condensed|Narrow|Extended|Book|Roman|Normal|"
    r"Variable|VF)\s*$",
    re.IGNORECASE,
)
_FONT_UNSAFE_RE = re.compile(r'[;{}()<>\\/"\'`\r\n:]')
_HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")
_PRIORITY_FONTS = (
    "pretendard",
    "wanted",
    "suit",
    "noto",
    "nanum",
    "malgun",
    "batang",
    "gungsuh",
    "gulim",
    "dotum",
    "ridi",
    "kopub",
    "gmarket",
    "d2coding",
    "maruburi",
    "paperlogy",
    "ibm plex",
)
_MAX_FONTS = 300


def _clean_font_display_names(val_name: str, blocked_token: str) -> list[str]:
    base = _FONT_TYPE_SUFFIX_RE.sub("", str(val_name or "").strip())
    if not base:
        return []
    out: list[str] = []
    for part in base.split("&"):
        name = part.strip()
        while True:
            nxt = _FONT_STYLE_SUFFIX_RE.sub("", name).strip()
            if not nxt or nxt == name:
                break
            name = nxt
        if not name or name.startswith("@") or len(name) > 80:
            continue
        if _FONT_UNSAFE_RE.search(name):
            continue
        if blocked_token and blocked_token in name.lower():
            continue
        out.append(name)
    return out


def _list_installed_fonts() -> list[str]:
    """Windows 레지스트리에서 설치된 폰트 표시명만 수집합니다 (경로·계정명 비노출)."""
    if os.name != "nt" or winreg is None:
        return []
    blocked = (os.environ.get("USERNAME") or "").strip().lower()
    if len(blocked) < 3:
        blocked = ""
    subkey = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    seen: dict[str, str] = {}
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                idx = 0
                while True:
                    try:
                        val_name, _val_data, _val_type = winreg.EnumValue(key, idx)
                    except OSError:
                        break
                    idx += 1
                    for fname in _clean_font_display_names(val_name, blocked):
                        lk = fname.lower()
                        if lk not in seen:
                            seen[lk] = fname
        except OSError:
            continue

    def _sort_key(item: tuple[str, str]) -> tuple[int, str]:
        lk, orig = item
        if _HANGUL_RE.search(orig) or any(lk.startswith(p) for p in _PRIORITY_FONTS):
            return (0, lk)
        return (1, lk)

    ordered = [orig for _lk, orig in sorted(seen.items(), key=_sort_key)]
    return ordered[:_MAX_FONTS]
