#!/usr/bin/env python3
"""
Noor Quran Video — in-process video renderer for Discord bots.

Renders recitation videos (MP4, H.264 + AAC) entirely inside your bot process:
frames drawn with Pillow (HarfBuzz/raqm Arabic shaping, Digital Khatt typeface),
encoded with ffmpeg. No server, no headless Chromium, no daemon — memory is
bounded (~80 MB Python; ffmpeg at its binary baseline, ~180 MB bundled or
much less with a system ffmpeg) and the feed is paced so long videos cannot OOM.

    from quran_video import render
    mp4 = render(reciter="alafasy", verses="1:1,1:2", preset="discord")   # -> bytes

Output is capped at 10 MB by default (auto-sized bitrate from the audio
timeline; pass max_bytes=... to change or None to disable).

Same content as the website's Video Maker: Arabic verse + Saheeh International
English translation, reciter/verse chrome, progress bar, crossfades. Max 10 verses.

Deps: Pillow (must include raqm) + any ffmpeg with libx264
(system ffmpeg or `pip install imageio-ffmpeg`).
"""
from __future__ import annotations

import argparse
import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

__all__ = ["render", "render_to_file", "parse_verses", "MAX_VERSES"]

MAX_VERSES = 10
Fps = 30

# ------------------------------------------------------------------ data ---
RECITERS = [
    ("yasser",  "Yasser Al-Dossari",     "Yasser_Ad-Dussary_128kbps"),
    ("basit",   "Abdul Basit (Murattal)", "Abdul_Basit_Murattal_192kbps"),
    ("alafasy", "Mishary Al-Afasy",      "Alafasy_128kbps"),
    ("sudais",  "Abdurrahman As-Sudais", "Abdurrahmaan_As-Sudais_192kbps"),
    ("shatri",  "Abu Bakr Ash-Shatri",   "Abu_Bakr_Ash-Shaatree_128kbps"),
    ("rifai",   "Hani Ar-Rifai",         "Hani_Rifai_192kbps"),
    ("qatami",  "Nasser Al-Qatami",      "Nasser_Alqatami_128kbps"),
    ("husary",  "Mahmoud Al-Husary",     "Husary_128kbps"),
    ("ayub",    "Muhammad Ayub",        "Muhammad_Ayyoub_128kbps"),
]
RECITER_IDS = [r[0] for r in RECITERS]

AYAH_COUNTS = [7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111, 43, 52, 99, 128, 111, 110, 98, 135,
               112, 78, 118, 64, 77, 227, 93, 88, 69, 60, 34, 30, 73, 54, 45, 83, 182, 88, 75, 85, 54, 53, 89,
               59, 37, 35, 38, 29, 18, 45, 60, 49, 62, 55, 78, 96, 29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30,
               52, 52, 44, 28, 28, 20, 56, 40, 31, 50, 40, 46, 42, 29, 19, 36, 25, 22, 17, 19, 26, 30, 20, 15,
               21, 11, 8, 8, 19, 5, 8, 8, 11, 11, 8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4, 5, 6]

SURAH_NAMES = [ 'Al-Faatiha', 'Al-Baqara', 'Aal-i-Imraan', 'An-Nisaa', 'Al-Maaida', "Al-An'aam",
               "Al-A'raaf", 'Al-Anfaal', 'At-Tawba', 'Yunus', 'Hud', 'Yusuf', "Ar-Ra'd", 'Ibrahim',
               'Al-Hijr', 'An-Nahl', 'Al-Israa', 'Al-Kahf', 'Maryam', 'Taa-Haa', 'Al-Anbiyaa',
               'Al-Hajj', 'Al-Muminoon', 'An-Noor', 'Al-Furqaan', "Ash-Shu'araa", 'An-Naml',
               'Al-Qasas', 'Al-Ankaboot', 'Ar-Room', 'Luqman', 'As-Sajda', 'Al-Ahzaab', 'Saba',
               'Faatir', 'Yaseen', 'As-Saaffaat', 'Saad', 'Az-Zumar', 'Ghafir', 'Fussilat',
               'Ash-Shura', 'Az-Zukhruf', 'Ad-Dukhaan', 'Al-Jaathiya', 'Al-Ahqaf', 'Muhammad',
               'Al-Fath', 'Al-Hujuraat', 'Qaaf', 'Adh-Dhaariyat', 'At-Tur', 'An-Najm', 'Al-Qamar',
               'Ar-Rahmaan', 'Al-Waaqia', 'Al-Hadid', 'Al-Mujaadila', 'Al-Hashr', 'Al-Mumtahana',
               'As-Saff', "Al-Jumu'a", 'Al-Munaafiqoon', 'At-Taghaabun', 'At-Talaaq', 'At-Tahrim',
               'Al-Mulk', 'Al-Qalam', 'Al-Haaqqa', "Al-Ma'aarij", 'Nooh', 'Al-Jinn', 'Al-Muzzammil',
               'Al-Muddaththir', 'Al-Qiyaama', 'Al-Insaan', 'Al-Mursalaat', 'An-Naba',
               "An-Naazi'aat", 'Abasa', 'At-Takwir', 'Al-Infitaar', 'Al-Mutaffifin', 'Al-Inshiqaaq',
               'Al-Burooj', 'At-Taariq', "Al-A'laa", 'Al-Ghaashiya', 'Al-Fajr', 'Al-Balad',
               'Ash-Shams', 'Al-Lail', 'Ad-Dhuhaa', 'Ash-Sharh', 'At-Tin', 'Al-Alaq', 'Al-Qadr',
               'Al-Bayyina', 'Az-Zalzala', 'Al-Aadiyaat', "Al-Qaari'a", 'At-Takaathur', 'Al-Asr',
               'Al-Humaza', 'Al-Fil', 'Quraish', "Al-Maa'un", 'Al-Kawthar', 'Al-Kaafiroon',
               'An-Nasr', 'Al-Masad', 'Al-Ikhlaas', 'Al-Falaq', 'An-Naas']

SITE = "https://noor-quran-reader-2026.surge.sh"
FONT_REMOTE = SITE + "/quran-video-maker/fonts/digital-khatt-v1.otf"
LATIN_FONT_REMOTE = SITE + "/quran-video-maker/fonts/inter-regular.ttf"
AUDIO_BASE = "https://everyayah.com/data"
QURAN_API = "https://api.alquran.cloud/v1"

PRESETS = {
    "shorts": dict(width=1080, height=1920, fps=30, video_bitrate=2_000_000, audio_bitrate=128_000),
    "discord": dict(width=1920, height=1080, fps=30, video_bitrate=1_500_000, audio_bitrate=96_000),
}

# design tokens (match the website)
COL_BLACK = (0, 0, 0)
COL_WHITE = (255, 255, 255)
COL_GRAY = (134, 134, 139)        # #86868B chrome
COL_TRANS = (152, 152, 157)       # #98989D translation
COL_BLUE = (10, 132, 255)         # #0A84FF
BAR_BG = (41, 41, 41)             # 16% white over black

_cache_dir = Path(os.environ.get("NOOR_QURAN_CACHE",
                Path.home() / ".cache" / "noor-quran")).expanduser()
_texts: dict[int, dict[int, str]] = {}
_trans: dict[int, dict[int, str]] = {}
_font_cache: dict[int, "object"] = {}
_latin_font_cache: dict[int, "object"] = {}


# ------------------------------------------------------------------ http ---
def _get(url: str, timeout=30) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (quran-video-py)"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _get_json(url: str, timeout=30):
    import json
    return json.loads(_get(url, timeout).decode("utf-8"))


def fetch_surah_text(s: int) -> dict[int, str]:
    if s not in _texts:
        j = _get_json(f"{QURAN_API}/surah/{s}/quran-uthmani")
        _texts[s] = {a["numberInSurah"]: a["text"] for a in j["data"]["ayahs"]}
    return _texts[s]


def fetch_translation(s: int) -> dict[int, str]:
    """Saheeh International English (alquran.cloud en.sahih)."""
    if s not in _trans:
        j = _get_json(f"{QURAN_API}/surah/{s}/en.sahih")
        _trans[s] = {a["numberInSurah"]: a["text"] for a in j["data"]["ayahs"]}
    return _trans[s]


# ------------------------------------------------------------------ font ---
def ensure_font() -> Path:
    """Digital Khatt V1: ship it in fonts/ beside this file, else cached, else download."""
    name = "digital-khatt-v1.otf"
    local = Path(__file__).resolve().parent / "fonts" / name
    if local.is_file():
        return local
    cached = _cache_dir / name
    if cached.is_file():
        return cached
    cached.parent.mkdir(parents=True, exist_ok=True)
    data = _get(FONT_REMOTE)
    cached.write_bytes(data)
    return cached


def _font(size: int):
    from PIL import ImageFont
    if size not in _font_cache:
        _font_cache[size] = ImageFont.truetype(str(ensure_font()), size)
    return _font_cache[size]


def ensure_latin_font() -> Path:
    """Inter Regular for Latin text (reciter/ref/translation/counter).
    Digital Khatt has no Latin glyphs (its .notdef is a '?'), so every
    non-Arabic string must use this font. Same chain: fonts/ -> cache -> web."""
    name = "inter-regular.ttf"
    local = Path(__file__).resolve().parent / "fonts" / name
    if local.is_file():
        return local
    cached = _cache_dir / name
    if cached.is_file():
        return cached
    cached.parent.mkdir(parents=True, exist_ok=True)
    data = _get(LATIN_FONT_REMOTE)
    cached.write_bytes(data)
    return cached


def _latin_font(size: int):
    from PIL import ImageFont
    if size not in _latin_font_cache:
        try:
            _latin_font_cache[size] = ImageFont.truetype(str(ensure_latin_font()), size)
        except Exception:
            return _font(size)          # worst case: old behavior
    return _latin_font_cache[size]


# ---------------------------------------------------------------- verses ---
def parse_verses(v):
    """Accepts '1:1,1:2' or [[1,1],[1,2]] or [{'s':1,'a':1}, ...] -> [(s,a), ...]"""
    if isinstance(v, str):
        items = []
        for part in v.split(","):
            part = part.strip()
            if not part:
                continue
            m = re.match(r"^(\d{1,3})\s*:\s*(\d{1,3})$", part)
            if not m:
                raise ValueError(f'Invalid verse "{part}". Use "s:a" like "2:255".')
            items.append((int(m.group(1)), int(m.group(2))))
    elif isinstance(v, (list, tuple)):
        items = []
        for it in v:
            if isinstance(it, (list, tuple)) and len(it) == 2:
                items.append((int(it[0]), int(it[1])))
            elif isinstance(it, dict):
                items.append((int(it["s"]), int(it["a"])))
            else:
                raise ValueError(f"Invalid verse {it!r}. Use \"s:a\".")
    else:
        raise ValueError('Missing "verses". Use "1:1,1:2" or [[1,1],[1,2]].')
    if not items:
        raise ValueError('Missing "verses". Use "1:1,1:2" or [[1,1],[1,2]].')
    out, seen = [], set()
    for s, a in items:
        if not (1 <= s <= 114):
            raise ValueError(f"Bad surah: {s}")
        if not (1 <= a <= AYAH_COUNTS[s - 1]):
            raise ValueError(f"Bad ayah: {s}:{a}")
        if (s, a) not in seen:
            seen.add((s, a))
            out.append((s, a))
    out.sort()
    if len(out) > MAX_VERSES:
        raise ValueError(f"You can pick at most {MAX_VERSES} verses.")
    return out


def _reciter(rid: str):
    for r in RECITERS:
        if r[0] == rid:
            return r
    raise ValueError(f'Unknown reciter "{rid}". Valid: {", ".join(RECITER_IDS)}')


def audio_url(rid: str, s: int, a: int) -> str:
    folder = _reciter(rid)[2]
    return f"{AUDIO_BASE}/{folder}/{s:03d}{a:03d}.mp3"


def _range_label(verses) -> str:
    runs = []
    for s, a in verses:
        if runs and runs[-1][0] == s and runs[-1][2] == a - 1:
            runs[-1][2] = a
        else:
            runs.append([s, a, a])
    parts = []
    for s, lo, hi in runs:
        nm = SURAH_NAMES[s - 1]
        parts.append(f"{nm} {lo}" if lo == hi else f"{nm} {lo}–{hi}")
    return " · ".join(parts)


# --------------------------------------------------------------- ffmpeg ---
def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        raise RuntimeError(
            "ffmpeg not found. Install it (apt install ffmpeg) or: pip install imageio-ffmpeg")


def _probe_duration(ffmpeg: str, path: str) -> float:
    p = subprocess.run([ffmpeg, "-i", path], capture_output=True, text=True, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):(\d+\.\d+)", p.stderr)
    if not m:
        raise RuntimeError(f"Could not read duration of {path}")
    h, mnt, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return h * 3600 + mnt * 60 + sec


def _has_x264(ffmpeg: str) -> bool:
    p = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=60)
    return "libx264" in p.stdout


# ----------------------------------------------------------------- text ---
def _wrap(get_len, text: str, max_w: float) -> list[str]:
    words = str(text).split()
    lines, line = [], ""
    for w in words:
        t = f"{line} {w}" if line else w
        if get_len(t) > max_w and line:
            lines.append(line)
            line = w
        else:
            line = t
    if line:
        lines.append(line)
    return lines or [""]


# ------------------------------------------------------------- pixel i/o ---
# LUTs mapping full-range PIL YCbCr to the limited-range (16-235 / 16-240)
# BT.601 yuv420p that ffmpeg's swscale produced from rgb24 — feeding yuv420p
# halves every raw frame in flight (6.2 MB -> 3.1 MB), the single biggest
# memory term in the pipeline.
_Y_LUT = [round(16 + v * 219 / 255) for v in range(256)]
_C_LUT = [round(128 + (v - 128) * 224 / 255) for v in range(256)]


def _rgb_to_yuv420(img) -> bytes:
    from PIL import Image
    W, H = img.size
    y, cb, cr = img.convert("YCbCr").split()
    y = y.point(_Y_LUT)
    cb = cb.point(_C_LUT).resize((W // 2, H // 2), Image.BILINEAR)
    cr = cr.point(_C_LUT).resize((W // 2, H // 2), Image.BILINEAR)
    return y.tobytes() + cb.tobytes() + cr.tobytes()


# ------------------------------------------------------------ word chunks ---
# TikTok-style word-by-word reveal: at most 5 words at a time (a 6-word verse
# stays whole; a trailing 1-word remainder merges into the previous group),
# advanced in step with the reciter's pace, with the translation sliced to
# match the visible words. Inter-word gaps are 1.1x the font space width.
WORD_GAP = 1.1


def _is_annotation(tok: str) -> bool:
    """Quranic pause marks / lone diacritics (e.g. U+06D6 ۖ) are not words."""
    return bool(tok) and all(
        0x06D6 <= ord(c) <= 0x06ED or c in "\u0670\u0640\u06E9" for c in tok)


def _split_words(text: str) -> list[str]:
    words: list[str] = []
    for tok in str(text or "").split():
        if words and _is_annotation(tok):
            words[-1] += tok          # waqf mark belongs to the word before it
        else:
            words.append(tok)
    return words


def _timing_weight(word: str) -> int:
    """Approx spoken length: letters without tashkeel / pause marks."""
    n = sum(1 for c in word
            if not (0x0610 <= ord(c) <= 0x061A or 0x064B <= ord(c) <= 0x065F
                    or 0x06D6 <= ord(c) <= 0x06ED or c in "\u0670\u0640"))
    return max(1, n)


def _chunk_words(words: list[str], size: int = 5) -> list[tuple[int, int]]:
    n = len(words)
    if n <= 6:
        return [(0, n)]
    groups = [(i, min(i + size, n)) for i in range(0, n, size)]
    if groups[-1][1] - groups[-1][0] == 1 and len(groups) > 1:
        groups[-2] = (groups[-2][0], groups[-1][1])
        groups.pop()
    return groups


def _wrap_words(words, get_w, get_sp, max_w: float) -> list[list]:
    """Wrap [(word, width)] into lines with WORD_GAP inter-word spacing."""
    lines, cur, curw = [], [], 0.0
    for w in words:
        wl = get_w(w)
        sp = get_sp() * WORD_GAP if cur else 0.0
        if cur and curw + sp + wl > max_w:
            lines.append(cur)
            cur, curw = [], 0.0
            sp = 0.0
        cur.append((w, wl))
        curw += sp + wl
    if cur:
        lines.append(cur)
    return lines or [[]]


def _draw_words(d, line, x_c, y, font, fill, get_sp, rtl: bool):
    sp = get_sp() * WORD_GAP
    total = sum(wl for _, wl in line) + sp * (len(line) - 1)
    x = x_c + total / 2 if rtl else x_c - total / 2
    for w, wl in line:
        if rtl:
            d.text((x, y), w, font=font, fill=fill, anchor="rm", direction="rtl")
            x -= wl + sp
        else:
            d.text((x, y), w, font=font, fill=fill, anchor="lm", direction="ltr")
            x += wl + sp


# ---------------------------------------------------------------- frames ---
class _FramePainter:
    """Port of the website's drawVerseFrame. Landscape uses the 720-tall
    design space; portrait (TikTok/Shorts) uses a 1080-wide design space."""

    def __init__(self, W: int, H: int, reciter_name: str, range_label: str):
        from PIL import Image, ImageDraw
        self.W, self.H = W, H
        portrait = H > W
        if portrait:
            # TikTok/Shorts: 1080-wide design space
            self.scale = W / 1080
            self.Wb = 1080.0
            self.hdr_y, self.hdr_font = 150.0, 36
            self.tick_x, self.tick_y, self.tick_w, self.tick_h = 72.0, 212.0, 96.0, 5.0
            self.ref_y, self.ref_font = 430.0, 54
            self.margin = 160.0
            self.mid_top, self.TOTAL, self.tr_base = 540.0, 1120.0, 1660.0
            self.ar_size0, self.ar_min = 88, 30
            self.tr_size0, self.tr_line0, self.tr_min = 44, 60, 26
            self.ar_gap = 28.0
            self.counter_x, self.counter_y_off, self.counter_font = 72.0, 170.0, 36
            self.bar_h = 12.0
        else:
            # landscape: the original 720-tall design space (unchanged)
            self.scale = H / 720
            self.Wb = W / self.scale
            self.hdr_y, self.hdr_font = 74.0, 24
            self.tick_x, self.tick_y, self.tick_w, self.tick_h = 56.0, 96.0, 64.0, 3.0
            self.ref_y, self.ref_font = 190.0, 30
            self.margin = 220.0
            self.mid_top, self.TOTAL, self.tr_base = 236.0, 410.0, 646.0
            self.ar_size0, self.ar_min = 56, 18
            self.tr_size0, self.tr_line0, self.tr_min = 27, 37, 15
            self.ar_gap = 16.0
            self.counter_x, self.counter_y_off, self.counter_font = 56.0, 46.0, 24
            self.bar_h = 8.0
        self.reciter_name, self.range_label = reciter_name, range_label

        # static base: black + header + accent tick + progress track
        base = Image.new("RGB", (W, H), COL_BLACK)
        d = ImageDraw.Draw(base)
        px = lambda v: max(1, round(v * self.scale))
        self.px = px
        d.text((px(self.tick_x), px(self.hdr_y)), reciter_name, font=_latin_font(px(self.hdr_font)), fill=COL_GRAY, anchor="ls")
        d.text((W - px(self.tick_x), px(self.hdr_y)), range_label, font=_latin_font(px(self.hdr_font)), fill=COL_GRAY, anchor="rs")
        d.rectangle([px(self.tick_x), px(self.tick_y), px(self.tick_x) + px(self.tick_w),
                     px(self.tick_y) + max(2, px(self.tick_h))], fill=COL_BLUE)
        d.rectangle([0, H - px(self.bar_h), W, H], fill=BAR_BG)
        self.base = base
        self._bar_bg_bottom = H - px(self.bar_h)

    def content(self, ref: str, arabic: str, translation: str):
        """RGBA layer: blue reference + Arabic + translation (fades together)."""
        from PIL import Image, ImageDraw
        W, H, px = self.W, self.H, self.px
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.text((W // 2, px(self.ref_y)), ref, font=_latin_font(px(self.ref_font)), fill=COL_BLUE + (255,), anchor="ms")

        max_w = px(self.Wb - self.margin)
        mid_top, TOTAL = self.mid_top, self.TOTAL

        # translation block (Saheeh International), 1.1x word gaps
        tr_size, tr_line = self.tr_size0, self.tr_line0
        tr_words = _split_words(translation) if translation else []
        tr_lines = []
        if tr_words:
            def tr_measure(sz):
                get_w = lambda t: _latin_font(px(sz)).getlength(t)
                get_sp = lambda: _latin_font(px(sz)).getlength(" ")
                return _wrap_words(tr_words, get_w, get_sp, max_w)
            tr_lines = tr_measure(tr_size)
            while len(tr_lines) * px(tr_line) > px(TOTAL * 0.47) and tr_size > self.tr_min:
                tr_size -= 1
                tr_line = round(tr_size * 1.36)
                tr_lines = tr_measure(tr_size)
        tr_block = (len(tr_lines) * px(tr_line)) / self.scale if tr_lines else 0

        # arabic block, auto-fit (1.1x word gaps)
        ar_region = TOTAL - tr_block - (self.ar_gap if tr_block else 0)
        ar_size, ar_line = self.ar_size0, round(self.ar_size0 * 1.5)
        ar_words = _split_words(arabic) if arabic else []

        def ar_measure(sz):
            get_w = lambda t: _font(px(sz)).getlength(t, direction="rtl")
            get_sp = lambda: _font(px(sz)).getlength(" ")
            return _wrap_words(ar_words, get_w, get_sp, max_w)
        ar_lines = ar_measure(ar_size) if ar_words else []
        while ar_lines and len(ar_lines) * px(ar_line) > px(ar_region) and ar_size > self.ar_min:
            ar_size -= 2
            ar_line = round(ar_size * 1.5)
            ar_lines = ar_measure(ar_size)
        ar_block = (len(ar_lines) * px(ar_line)) / self.scale if ar_lines else 0

        ar_top = mid_top + max(0, (ar_region - ar_block) / 2)
        y = px(ar_top + ar_line / 2)
        for ln in ar_lines:
            _draw_words(d, ln, W // 2, y, _font(px(ar_size)), COL_WHITE + (255,),
                        lambda: _font(px(ar_size)).getlength(" "), rtl=True)
            y += px(ar_line)

        if tr_lines:
            tr_top = self.tr_base - tr_block
            y = px(tr_top + tr_line / 2)
            for ln in tr_lines:
                _draw_words(d, ln, W // 2, y, _latin_font(px(tr_size)), COL_TRANS + (255,),
                            lambda: _latin_font(px(tr_size)).getlength(" "), rtl=False)
                y += px(tr_line)
        return layer

    def frame(self, content_rgb, content_a, counter: str, alpha: float, progress: float):
        """Compose one frame: base (header+track) + verse layer + counter + bar."""
        from PIL import ImageDraw
        img = self.base.copy()
        if content_rgb is not None and alpha > 0:
            mask = content_a if alpha >= 1.0 else content_a.point(lambda v: int(v * alpha))
            img.paste(content_rgb, (0, 0), mask)
        d = ImageDraw.Draw(img)
        px = self.px
        d.text((self.W - px(self.counter_x), self.H - px(self.counter_y_off)),
               counter, font=_latin_font(px(self.counter_font)), fill=COL_GRAY, anchor="rs")
        w = int(self.W * max(0.0, min(1.0, progress)))
        if w > 0:
            d.rectangle([0, self._bar_bg_bottom, w, self.H], fill=COL_BLUE)
        return img


# ---------------------------------------------------------------- render ---
def render(reciter: str = "alafasy", verses="1:1", *, preset: str | None = None,
           width: int | None = None, height: int | None = None, fps: int | None = None,
           video_bitrate: int | None = None, audio_bitrate: int | None = None,
           max_bytes: int | None = 10 * 1024 * 1024,
           progress=None, keep_audio_dir: str | None = None) -> bytes:
    """Render a recitation video and return MP4 bytes (H.264 + AAC).

    max_bytes (default 10 MB) caps the output file size by auto-sizing the
    video bitrate from the audio duration; None disables the cap.
    progress(pct: float, label: str) is optional and called during the render.
    """
    _reciter(reciter)
    verse_list = parse_verses(verses)

    cfg = dict(width=1080, height=1920, fps=Fps, video_bitrate=2_000_000, audio_bitrate=128_000)
    if preset:
        if preset not in PRESETS:
            raise ValueError(f'Unknown preset "{preset}". Valid: {", ".join(PRESETS)}')
        cfg.update(PRESETS[preset])
    for k, v in (("width", width), ("height", height), ("fps", fps),
                 ("video_bitrate", video_bitrate), ("audio_bitrate", audio_bitrate)):
        if v is not None:
            cfg[k] = int(v)
    W, H = int(cfg["width"]), int(cfg["height"])
    W, H = W - W % 2, H - H % 2
    fps = int(cfg["fps"])

    def note(pct, label):
        if progress:
            progress(float(pct), label)

    note(0.02, "Fetching verse text & translation…")
    texts, trans = {}, {}
    for s, _a in verse_list:
        texts[s] = fetch_surah_text(s)
        try:
            trans[s] = fetch_translation(s)
        except Exception:
            trans[s] = {}

    note(0.06, "Loading typeface…")
    ensure_font()
    ensure_latin_font()

    ffmpeg = find_ffmpeg()
    if not _has_x264(ffmpeg):
        raise RuntimeError("ffmpeg lacks libx264 — install a full ffmpeg build")

    tmp = Path(keep_audio_dir) if keep_audio_dir else Path(tempfile.mkdtemp(prefix="nqvid-"))
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        # --- audio: download + durations ---
        mp3s, durations = [], []
        for i, (s, a) in enumerate(verse_list):
            note(0.08 + 0.22 * (i + 1) / len(verse_list), f"Downloading verse {i + 1} of {len(verse_list)}…")
            p = tmp / f"{s:03d}{a:03d}.mp3"
            if not p.is_file() or p.stat().st_size == 0:
                p.write_bytes(_get(audio_url(reciter, s, a), timeout=60))
            mp3s.append(str(p))
            durations.append(_probe_duration(ffmpeg, str(p)))
        total = sum(durations)

        note(0.34, "Assembling audio…")
        audio = tmp / "audio.m4a"
        lst = tmp / "concat.txt"
        lst.write_text("".join(f"file '{m}'\n" for m in mp3s), encoding="utf-8")
        subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c:a", "aac", "-b:a", str(cfg["audio_bitrate"]), str(audio)],
                       check=True, capture_output=True, timeout=300)

        # --- size budget: keep the file within max_bytes (default 10 MB) ---
        if max_bytes:
            audio_bytes = total * cfg["audio_bitrate"] / 8.0
            overhead = max_bytes * 0.02 + 8192
            budget = max(max_bytes - audio_bytes - overhead, max_bytes * 0.4)
            auto = budget * 8.0 / max(total, 1e-6) * 0.95
            cfg["video_bitrate"] = max(200_000, min(cfg["video_bitrate"], int(auto)))
            if auto < 450_000 and max(W, H) > 1280:
                W, H = (720, 1280) if H > W else (1280, 720)
        vb, ab = cfg["video_bitrate"], cfg["audio_bitrate"]

        # --- word-chunk visuals: PNG-compressed layers, one per chunk ---
        from PIL import Image
        rname = _reciter(reciter)[1]
        rlabel = _range_label(verse_list)
        painter = _FramePainter(W, H, rname, rlabel)
        starts, t = [], 0.0
        for dur in durations:
            starts.append(t)
            t += dur
        chunks = []        # per visible word group: texts + timing + chrome
        for i, (s, a) in enumerate(verse_list):
            ref = f"{SURAH_NAMES[s - 1]} · {a}"
            counter = f"{i + 1} / {len(verse_list)}"
            words = _split_words(texts[s].get(a, ""))
            tr_words = _split_words(trans[s].get(a, ""))
            groups = _chunk_words(words)
            wts = [_timing_weight(w) for w in words]
            tot = sum(wts) or 1
            dur = durations[i]
            for gi, (i0, i1) in enumerate(groups):
                f0, f1 = sum(wts[:i0]) / tot, sum(wts[:i1]) / tot
                k0 = round(len(tr_words) * f0)
                k1 = (len(tr_words) if gi == len(groups) - 1
                      else min(len(tr_words), max(k0 + 1, round(len(tr_words) * f1))))
                chunks.append(dict(vi=i, ref=ref, counter=counter,
                                   ar=" ".join(words[i0:i1]),
                                   tr=" ".join(tr_words[k0:k1]),
                                   t0=starts[i] + f0 * dur,
                                   t1=starts[i] + f1 * dur,
                                   first=(gi == 0)))

        layers = []
        for ci, ch in enumerate(chunks):
            c = painter.content(ch["ref"], ch["ar"], ch["tr"])
            rgb_png, alpha_png = io.BytesIO(), io.BytesIO()
            c.convert("RGB").save(rgb_png, format="PNG")
            c.getchannel("A").save(alpha_png, format="PNG")
            layers.append((rgb_png.getvalue(), alpha_png.getvalue()))
            note(0.35 + 0.04 * (ci + 1) / len(chunks),
                 f"Drawing verse {ch['vi'] + 1} of {len(verse_list)}…")
            del c
        del texts, trans, rgb_png, alpha_png
        import gc as _gc
        _gc.collect()

        def encode(vbr: int) -> bytes:
            note(0.40, "Encoding video…")
            out = tmp / "out.mp4"
            # Feed rawvideo at a pace matched to the encoder's measured rate.
            # Holding the feed (throttle) deadlocks x264 below its lookahead
            # threshold; feeding unthrottled OOM-kills the decoder queue.
            # Continuous adaptive pacing avoids both.
            # thread_queue_size bounds the demux->decode packet queue (rawvideo
            # packets are whole 6 MB frames); rc-lookahead bounds x264's frame
            # cache and keeps its warmup tiny (~5 frames) so a feed pause can
            # never starve it below its emit threshold.
            cmd = [ffmpeg, "-y",
                   "-thread_queue_size", "2",
                   "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                   "-thread_queue_size", "2",
                   "-i", str(audio),
                   "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                   "-threads", "2", "-b:v", str(vbr), "-maxrate", str(vbr), "-bufsize", str(vbr * 2),
                   # bf=0: no B-frame reorder buffers (~-47 MB heap);
                   # sync-lookahead=0: no threaded lookahead copies
                   "-x264-params", "rc-lookahead=4:sync-lookahead=0", "-bf", "0",
                   "-pix_fmt", "yuv420p",
                   "-c:a", "aac", "-b:a", str(ab),
                   "-progress", "pipe:2",
                   "-movflags", "+faststart", str(out)]
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            encoded, err_chunks = [0], []

            def drain():
                buf = b""
                try:
                    while True:
                        chunk = proc.stderr.read1(4096)
                        if not chunk:
                            break
                        err_chunks.append(chunk)
                        if len(err_chunks) > 64:
                            del err_chunks[:32]
                        buf += chunk
                        for m in re.finditer(rb"frame=\s*(\d+)", buf):
                            encoded[0] = max(encoded[0], int(m.group(1)))
                        buf = buf[-64:]
                except Exception:
                    pass
            threading.Thread(target=drain, daemon=True).start()

            n_frames = max(1, math.ceil(total * fps))
            cur = {"i": -1, "rgb": None, "alpha": None}
            written, last_tick, last_seen = 0, time.time(), time.time()
            pace = 15.0                  # fps feed target
            # -progress reports frame= in ~0.5 s batches; extrapolate between
            # ticks so the pause logic never chases a stale counter
            enc_rate, tick_t, tick_enc = 25.0, time.time(), 0

            def enc_est():
                e = min(written, tick_enc + enc_rate * (time.time() - tick_t))
                return max(e, float(encoded[0]))
            try:
                for i in range(n_frames):
                    ti = i / fps
                    ci = 0
                    while ci < len(chunks) - 1 and chunks[ci + 1]["t0"] <= ti:
                        ci += 1
                    if ci != cur["i"]:
                        cur["i"] = ci
                        cur["rgb"] = Image.open(io.BytesIO(layers[ci][0])); cur["rgb"].load()
                        cur["alpha"] = Image.open(io.BytesIO(layers[ci][1])); cur["alpha"].load()
                    fade = 0.25 if chunks[ci]["first"] else 0.12
                    alpha = min(1.0, max(0.0, (ti - chunks[ci]["t0"]) / fade))
                    img = painter.frame(cur["rgb"], cur["alpha"], chunks[ci]["counter"],
                                        alpha, ti / max(total, 1e-6))
                    t_frame = time.time()
                    # hysteresis pause at >=20 in-flight (resume at <=12):
                    # bounds every pipeline buffer (~65 MB of raw frames) while
                    # long gaps between pauses keep the encoder saturated
                    pausing = False
                    while True:
                        if proc.poll() is not None:
                            raise BrokenPipeError("ffmpeg exited")
                        e = enc_est()
                        if written - e >= 20 and not pausing:
                            pausing = True
                        if pausing and written - e <= 12:
                            break
                        if not pausing:
                            break
                        if encoded[0] != last_seen:
                            enc_rate = max(1.0, (encoded[0] - tick_enc) / max(time.time() - tick_t, 1e-3))                                 if encoded[0] >= tick_enc else enc_rate
                            tick_t, tick_enc = time.time(), encoded[0]
                            last_seen, last_tick = encoded[0], time.time()
                        elif time.time() - last_tick > 45:
                            err = b"".join(err_chunks).decode(errors="replace")[-400:]
                            raise RuntimeError(f"ffmpeg made no progress for 45s: {err}")
                        time.sleep(0.01)
                    proc.stdin.write(_rgb_to_yuv420(img))
                    written += 1

                    enc_now = encoded[0]
                    if enc_now != last_seen:
                        if enc_now >= tick_enc:
                            enc_rate = max(1.0, (enc_now - tick_enc) / max(time.time() - tick_t, 1e-3))
                        tick_t, tick_enc = time.time(), enc_now
                        last_seen, last_tick = enc_now, time.time()
                    elif time.time() - last_tick > 45:
                        err = b"".join(err_chunks).decode(errors="replace")[-400:]
                        raise RuntimeError(f"ffmpeg made no progress for 45s: {err}")
                    if proc.poll() is not None:
                        raise BrokenPipeError("ffmpeg exited")

                    # offer feed at 40 fps (probe phase 15); the hysteresis
                    # pause above absorbs any slower encoder
                    pace = 15.0 if enc_now == 0 else 40.0
                    sleep_for = (1.0 / pace) - (time.time() - t_frame)
                    if sleep_for > 0:
                        time.sleep(sleep_for)
                    if i % 30 == 0:
                        note(0.40 + 0.55 * i / n_frames, f"Encoding video · {i * 100 // n_frames}%")
                proc.stdin.close()
                rc = proc.wait(timeout=600)
                if rc != 0:
                    err = b"".join(err_chunks).decode(errors="replace")[-800:]
                    raise RuntimeError(f"ffmpeg failed: {err}")
            except (BrokenPipeError, OSError) as e:
                err = b"".join(err_chunks).decode(errors="replace")
                lines = [l for l in err.replace("\r", "\n").split("\n")
                         if l.strip() and "frame=" not in l and "fps=" not in l
                         and not l.strip().startswith(("s=", "size=", "bitrate=", "out_time",
                                                       "dup_frames", "drop_frames", "speed=",
                                                       "progress=", "q=", "stream_"))]
                raise RuntimeError(f"ffmpeg died while encoding: {' | '.join(lines[-12:])}") from e
            finally:
                if proc.poll() is None:
                    proc.kill()
            return out.read_bytes()

        data = encode(vb)
        if max_bytes and len(data) > max_bytes:
            # safety net: one re-encode at a lower rate to honor the cap
            data = encode(max(200_000, int(vb * max_bytes / len(data) * 0.97)))
        note(1.0, "Done")
        return data
    finally:
        if not keep_audio_dir:
            shutil.rmtree(tmp, ignore_errors=True)


def render_to_file(path: str, **kw) -> str:
    data = render(**kw)
    Path(path).write_bytes(data)
    return path


# ------------------------------------------------------------------ cli ---
def main():
    ap = argparse.ArgumentParser(description="Render a Quran recitation video (MP4)")
    ap.add_argument("reciter", nargs="?", default="alafasy", choices=RECITER_IDS)
    ap.add_argument("verses", nargs="?", default="1:1,1:2")
    ap.add_argument("out", nargs="?", default="out.mp4")
    ap.add_argument("--preset", default=None, choices=list(PRESETS))
    ap.add_argument("--width", type=int, default=None)
    ap.add_argument("--height", type=int, default=None)
    ap.add_argument("--max-mb", type=float, default=10.0,
                    help="output size cap in MB (0 = unlimited, default 10)")
    args = ap.parse_args()

    def prog(p, label):
        print(f"{int(p * 100):3d}%  {label}", flush=True)

    data = render(reciter=args.reciter, verses=args.verses, preset=args.preset,
                  width=args.width, height=args.height,
                  max_bytes=None if args.max_mb <= 0 else int(args.max_mb * 1024 * 1024),
                  progress=prog)
    Path(args.out).write_bytes(data)
    print(f"wrote {args.out} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
