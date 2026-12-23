"""창 테마 색·파비콘 그리기·설치 글꼴 목록 (HTTP와 무관한 화면 꾸밈 재료)."""

from __future__ import annotations

import io
import os
import re
import threading
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter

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
    "caption": "--tw-strip",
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

_FAVICON_ALLOWED_SIZES: frozenset[int] = frozenset({16, 20, 24, 32, 36, 40, 48, 64, 96, 128, 192, 256})
_FAVICON_DEFAULT_PNG_SIZE = 256
_FAVICON_ICO_SIZES: tuple[tuple[int, int], ...] = (
    (16, 16),
    (24, 24),
    (32, 32),
    (48, 48),
    (64, 64),
    (128, 128),
    (256, 256),
)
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


def _render_favicon_svg(theme: str) -> bytes:
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    bg = pal["icon_bg"]
    fg = pal["icon_fg"]
    dot = pal["dot"]
    border = pal["border"]
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
        f'<path d="M 15.5 5.5 H 47 A 12 12 0 0 1 59 17.5 V 39 A 12 12 0 0 1 47 51 '
        f'H 24.5 L 12.2 59.6 Q 10.2 61 11.1 58.6 L 14.3 50.8 A 12 12 0 0 1 3.5 39 V 17.5 '
        f'A 12 12 0 0 1 15.5 5.5 Z" fill="{bg}" stroke="{border}" stroke-width="2.4" stroke-linejoin="round"/>'
        f'<polygon points="24,16.8 42.2,28.2 24,39.8" fill="{fg}" stroke="{fg}" stroke-width="2.4" stroke-linejoin="round"/>'
        f'<circle cx="53.2" cy="11" r="8.8" fill="{bg}"/>'
        f'<circle cx="53.2" cy="11" r="6" fill="{dot}"/>'
        "</svg>"
    )
    return svg.encode("utf-8")


def _render_favicon_master_image(theme: str) -> Image.Image:
    pal = THEME_CHROME_PALETTE[_normalize_theme_key(theme)]
    bg = str(pal["icon_bg"])
    fg = str(pal["icon_fg"])
    dot = str(pal["dot"])
    border = str(pal["border"])
    br, bg_c, bb = _hex_to_rgb(border)
    # 투명 배경의 RGB를 테두리 색과 맞춰 리사이즈·샤픈 시 어두운 헤일로 방지
    img = Image.new("RGBA", (512, 512), (br, bg_c, bb, 0))
    draw = ImageDraw.Draw(img)
    # 둥근 방송 말풍선 테두리 (512x512 슈퍼샘플링, 패딩 최소화)
    draw.rounded_rectangle((18, 36, 480, 416), radius=104, fill=border)
    tail_outer = [(208, 402), (96, 476), (122, 394)]
    draw.polygon(tail_outer, fill=border)
    draw.line(tail_outer, fill=border, width=16, joint="curve")
    # 말풍선 내부 채움
    draw.rounded_rectangle((36, 54, 462, 398), radius=86, fill=bg)
    draw.polygon([(190, 394), (112, 450), (132, 386)], fill=bg)
    # 중앙 약간 오른쪽 재생 삼각형 (둥근 꼭짓점)
    tri = [(192, 134), (338, 226), (192, 318)]
    draw.polygon(tri, fill=fg)
    draw.line(tri + [tri[0]], fill=fg, width=16, joint="curve")
    for px, py in tri:
        draw.ellipse((px - 8, py - 8, px + 8, py + 8), fill=fg)
    # 우측 상단 LIVE 점 (icon_bg 얇은 링으로 선명하게 분리)
    draw.ellipse((356, 18, 496, 158), fill=bg)
    draw.ellipse((378, 40, 474, 136), fill=dot)
    return img


def _resize_favicon_image(master: Image.Image, size: int) -> Image.Image:
    resized = master.resize((size, size), Image.Resampling.LANCZOS)
    if size <= 64:
        rgb = resized.convert("RGB").filter(ImageFilter.UnsharpMask(radius=0.6, percent=90, threshold=2))
        alpha = resized.getchannel("A")
        resized = Image.merge("RGBA", (*rgb.split(), alpha))
    return resized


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
        master = _render_favicon_master_image(norm)
        resized = _resize_favicon_image(master, sz)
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
            frames = [_resize_favicon_image(master, sz) for sz, _ in _FAVICON_ICO_SIZES]
            buf = io.BytesIO()
            frames[-1].save(buf, format="ICO", append_images=frames[:-1])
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
