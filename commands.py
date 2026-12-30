"""TazkirahBot — All commands: Hadith, Quran, Tafsir, Dhikr, Bookmarks, Contact, Channels, Daily, Stats, Help, Ping"""
import os, io, re, json, random, asyncio, logging, sqlite3, urllib.parse, pathlib
from datetime import datetime, timezone
import discord
from ui_helpers import FeedbackEmbed, add_note, FEEDBACK_NOTE, divider
from discord.ext import commands, tasks
from discord import app_commands

import main as m

log = logging.getLogger("TazkirahBot")

# ─── SHARED VIEWS ────────────────────────────────────────────
def fetch_quran(s, st, en, ed=None):
    verses = []
    for v in range(st, en + 1):
        if ed and ed.startswith("en."):
            d = m.http_get(f"https://api.alquran.cloud/v1/ayah/{s}:{v}/{ed}")
            if d and d.get("code") == 200: verses.append((v, d["data"]["text"]))
        else:
            d = m.http_get(f"https://cdn.jsdelivr.net/gh/fawazahmed0/quran-api@1/editions/{ed or 'eng-mustafakhattaba'}/{s}/{v}.json")
            if d: verses.append((v, d.get("text", "")))
    return verses

def fetch_quran_arabic_fast(s, st, en):
    """Fetch Arabic Quran text in ONE request (whole surah) then slice — much faster."""
    d = m.http_get(f"https://api.alquran.cloud/v1/surah/{s}/quran-simple")
    if d and d.get("code") == 200:
        ayahs = d.get("data", {}).get("ayahs", [])
        return [(a["numberInSurah"], a["text"]) for a in ayahs if st <= a["numberInSurah"] <= en]
    # Fallback: per-ayah
    return fetch_quran(s, st, en, ARABIC_ED)

def make_audio_url(rec, surah, ayah):
    return f"https://everyayah.com/data/{m.RECITERS[rec]}/{surah:03d}{ayah:03d}.mp3"

HMAP = {"bukhari": "eng-bukhari", "muslim": "eng-muslim", "abudawud": "eng-abudawud",
        "tirmidhi": "eng-tirmidhi", "nasai": "eng-nasai", "ibnmajah": "eng-ibnmajah",
        "malik": "eng-malik", "nawawi": "eng-nawawi", "ahmad": "eng-ahmed",
        "shamail": "eng-shamail", "riyad": "eng-riyad", "adab": "eng-adab",
        "bulugh": "eng-bulugh", "mishkat": "eng-mishkat", "qudsi": "eng-qudsi",
        "dehlawi": "eng-dehlawi"}
TRANSLATIONS = {"Saheeh International": "en.sahih", "Mustafa Khattab": "eng-mustafakhattaba",
    "Hilali & Khan": "eng-muhammadtaqiudd", "Abdel Haleem": "eng-abdelhaleem",
    "Pickthall": "eng-mohammedmarmadu",
    "Qarai": "eng-aliquliqarai", "Ahmed Ali": "eng-ahmedali", "Arberry": "eng-ajarberry",
    "Asad": "eng-muhammadasad", "Dawood": "eng-njdawood", "Sarwar": "eng-muhammadsarwar"}
ARABIC_ED = "ara-quransimple"
TAFSIR_AR_CLOUD = {"Al-Muyassar": "ar.muyassar", "Al-Jalalayn": "ar.jalalayn", "Al-Qurtubi": "ar.qurtubi",
    "Ibn Abbas (Tanwir)": "ar.miqbas", "Al-Waseet": "ar.waseet", "Al-Baghawi": "ar.baghawi"}
TAFSIR_AR_IBNKATHIR_ID = 14
TAFSIR_EN_NAMES = ["Ibn Kathir", "Maarif Ul Quran", "Tazkirul Quran"]
TAFSIR_EN_VALUES = {
    "en.ibnkathir": "Ibn Kathir",
    "en.maarif": "Maarif Ul Quran",
    "en.tazkirul": "Tazkirul Quran",
}
TAFSIR_OPTIONS = [
    ("Al-Muyassar (Arabic)", "ar.muyassar"), ("Al-Jalalayn (Arabic)", "ar.jalalayn"),
    ("Al-Qurtubi (Arabic)", "ar.qurtubi"), ("Ibn Abbas / Tanwir (Arabic)", "ar.miqbas"),
    ("Al-Waseet (Arabic)", "ar.waseet"), ("Al-Baghawi (Arabic)", "ar.baghawi"),
    ("Ibn Kathir (Arabic)", "ar.ibnkathir"),
    ("Ibn Kathir (English)", "en.ibnkathir"),
    ("Maarif Ul Quran (English)", "en.maarif"),
    ("Tazkirul Quran (English)", "en.tazkirul"),
]

SUNNAH_TITLES = {"bukhari": "Sahih al-Bukhari", "muslim": "Sahih Muslim",
                 "abudawud": "Sunan Abi Dawud", "tirmidhi": "Jami` at-Tirmidhi",
                 "nasai": "Sunan an-Nasa'i", "ibnmajah": "Sunan Ibn Majah",
                 "malik": "Muwatta Malik", "nawawi": "An-Nawawi's 40 Hadith",
                 "ahmad": "Musnad Ahmad", "shamail": "Ash-Shama'il Al-Muhammadiyah",
                 "riyad": "Riyad as-Salihin", "adab": "Al-Adab Al-Mufrad",
                 "bulugh": "Bulugh al-Maram", "mishkat": "Mishkat al-Masabih",
                 "qudsi": "Al-Arba'un al-Qudsiyyah", "dehlawi": "Forty Hadith of Shah Waliullah"}
SUNNAH_DIRS = {"bukhari": "bukhari", "muslim": "muslim", "abudawud": "abudawud",
               "tirmidhi": "tirmidhi", "nasai": "nasai", "ibnmajah": "ibnmajah",
               "malik": "malik", "nawawi": "forty", "ahmad": "ahmad",
               "shamail": "shamail", "riyad": "riyadussalihin", "adab": "adab",
               "bulugh": "bulugh", "mishkat": "mishkat", "qudsi": "forty",
               "dehlawi": "forty"}
_SUNNAH_INDEX = None
_SUNNAH_BOOK_CACHE = {}
_SUNNAH_TRAILING_NUMBER = re.compile(r"(\d[\d\s,\-a-zA-Z]*)$")
_SUNNAH_REF_LIKE = re.compile(r"(Sahih al-Bukhari|Sahih Muslim|Sunan Abi Dawud|Jami` at-Tirmidhi|Sunan an-Nasa'i|Sunan Ibn Majah|Musnad Ahmad|Ash-Shama'il Al-Muhammadiyah|Riyad as-Salihin|Al-Adab Al-Mufrad|Bulugh al-Maram|Mishkat al-Masabih) [\d]")


def _hadith_number_token(value):
    """Normalize a hadith number ('1', '8a', '8 a') or return None if invalid."""
    token = re.sub(r"\s+", "", str(value or "")).lower()
    if not re.fullmatch(r"\d{1,7}[a-z]?", token):
        return None
    return int(token) if token.isdigit() else token


def _load_sunnah_index():
    global _SUNNAH_INDEX
    if _SUNNAH_INDEX is None:
        try:
            _SUNNAH_INDEX = json.loads(
                (pathlib.Path(__file__).parent / "sunnah_index.json").read_text(encoding="utf-8-sig"))
        except Exception:
            _SUNNAH_INDEX = {}
    return _SUNNAH_INDEX


def _sunnah_book_entries(slug, meta):
    """Book file entries from the sunnah.com GitHub dataset (jsDelivr), cached."""
    key = (slug, meta["f"])
    if key not in _SUNNAH_BOOK_CACHE:
        base = str(_load_sunnah_index().get("base")
                   or "https://cdn.jsdelivr.net/gh/CheeseWithSauce/HadithsJSONFormat@main/Sunnah").rstrip("/")
        raw = m.http_get(f"{base}/{SUNNAH_DIRS[slug]}/{meta['f']}", raw=True)
        entries = None
        if raw:
            try:  # some upstream files carry UTF-8 BOM(s)
                entries = json.loads(raw.decode("utf-8-sig").lstrip("﻿"))
            except Exception:
                entries = None
        _SUNNAH_BOOK_CACHE[key] = entries if isinstance(entries, list) else []
    return _SUNNAH_BOOK_CACHE[key]


def _sunnah_entry_number(entry, coll, meta):
    if coll == "malik":
        try:
            return str(int(meta.get("offset", 0)) + int(entry.get("id")))
        except (TypeError, ValueError):
            return ""
    if coll in {"nawawi", "qudsi", "dehlawi"}:
        return str(entry.get("id") or "")
    m = re.search(r"Reference\s*:\s*(.+?)\s+In-book reference", str(entry.get("reference") or ""))
    head = m.group(1) if m else str(entry.get("reference") or "")
    m2 = _SUNNAH_TRAILING_NUMBER.search(head.strip())
    return m2.group(1).strip() if m2 else str(entry.get("id") or "")


def _sunnah_entry_grade(entry):
    g = str(entry.get("grade") or "").strip()
    m = re.match(r"Grade\s*:\s*(.*)", g, re.S)
    if m:
        text = re.split(r"[\u0600-\u06FF]", m.group(1))[0].strip(" :")
        return text or "No grading supplied — check the source"
    if _SUNNAH_REF_LIKE.match(g) or len(g) > 60:  # some datasets stuff prose in here
        return "No grading supplied — check the source"
    return g or "No grading supplied — check the source"


def _sunnah_dataset_hadith(coll, num, lang="en"):
    """Hadith from the public sunnah.com dataset on GitHub (via jsDelivr).

    The dataset is the complete sunnah.com corpus (Arabic + English +
    gradings, lettered Muslim numbers included), stored one JSON file per
    book; sunnah_index.json maps hadith numbers to book files.
    """
    coll = str(coll or "").lower()
    token = _hadith_number_token(num)
    if token is None or coll not in SUNNAH_DIRS:
        return None
    files = (_load_sunnah_index().get("collections") or {}).get(coll) or []
    if not files:
        return None
    leading_match = re.match(r"\d+", str(token))
    leading = int(leading_match.group()) if leading_match else 0
    cand = [i for i, meta in enumerate(files) if meta["lo"] <= leading <= meta["hi"]]
    order = list(cand)
    for i in cand:
        order += [i - 1, i + 1, i - 2, i + 2]
    if not cand:
        prev = max([i for i, m in enumerate(files) if m["hi"] < leading], default=None)
        nxt = min([i for i, m in enumerate(files) if m["lo"] > leading], default=None)
        order = [x for x in (prev, nxt,
                             prev - 1 if prev is not None else None,
                             nxt + 1 if nxt is not None else None) if x is not None]
    wanted = re.sub(r"\s+", "", str(token)).lower()
    for i in dict.fromkeys(order):
        if not 0 <= i < len(files):
            continue
        meta = files[i]
        for entry in _sunnah_book_entries(coll, meta):
            if not isinstance(entry, dict):
                continue
            display = _sunnah_entry_number(entry, coll, meta)
            parts = {re.sub(r"\s+", "", p).lower() for p in re.split(r"[,\-]", display)}
            if re.sub(r"\s+", "", display).lower() == wanted or wanted in parts:
                body = entry.get("arabic") if lang == "ar" else entry.get("english")
                return {"book": SUNNAH_TITLES.get(coll, "Hadith"), "num": display or token,
                        "text": str(body or "").strip(), "grades": _sunnah_entry_grade(entry)}
    return None


def fetch_hadith(coll, num, edition=None):
    key = HMAP.get(coll.lower())
    if not key: return None
    # Prefer the complete sunnah.com dataset on GitHub (lettered numbers
    # and the Sahih Muslim Arabic the fawaz edition lacks); fall back below.
    lang = "ar" if edition and edition.startswith("ara-") else "en"
    custom = _sunnah_dataset_hadith(coll, num, lang)
    if custom and str(custom.get("text") or "").strip(): return custom
    d = m.http_get(f"https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{edition or key}/{num}.json")
    if not d or not d.get("hadiths"): return None
    h = d["hadiths"][0]
    grades = h.get("grades", [])
    gs = chr(10).join(g["name"] + ": " + g["grade"] for g in grades) if grades else "No grading supplied — check the source"
    return {"book": d["metadata"]["name"], "num": h["hadithnumber"], "text": h.get("text", "")[:2000], "grades": gs}

# ─── HADITH EXPLANATION (HadeethEnc English sharh) ───
HE_BASE = "https://hadeethenc.com/api/v1"
_EXPL_CACHE = {}
# Normalized Arabic collection-name fragments used to verify a HadeethEnc
# candidate's reference, e.g. "صحيح البخاري (1/ 6) (1)" -> number 1.
_HE_REF_NAMES = {
    "bukhari": ("صحيح البخاري",),
    "muslim": ("صحيح مسلم",),
    "abudawud": ("ابو داود", "داود"),
    "tirmidhi": ("الترمذي",),
    "nasai": ("النسائي",),
    "ibnmajah": ("ابن ماجه",),
    "malik": ("موطا مالك", "الموطا", "موطا"),
    "nawawi": ("الاربعين", "النوويه"),
    "ahmad": ("مسند احمد",),
    "shamail": ("الشمائل",),
    "riyad": ("رياض الصالحين",),
    "adab": ("الادب المفرد",),
    "bulugh": ("بلوغ المرام",),
    "mishkat": ("مشكاه المصابيح",),
    "qudsi": ("الاربعين القدسيه",),
    "dehlawi": ("شاه ولي الله",),
}


def _norm_ar(text):
    """Normalize Arabic for matching: drop tashkeel/tatweel, unify letterforms."""
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", str(text or ""))
    t = re.sub(r"[^\u0600-\u06FF\s]", " ", t)
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", t).strip()


def _norm_ref(text):
    """Normalize a HadeethEnc reference string, keeping digits and parentheses."""
    t = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", str(text or ""))
    t = t.translate({0x660 + i: ord("0") + i for i in range(10)} |
                    {0x6F0 + i: ord("0") + i for i in range(10)})
    t = re.sub(r"[أإآٱ]", "ا", t)
    t = t.replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", t).strip()


def _ar_matn(text):
    """Reduce Arabic hadith text to its matn (drop isnad, attribution tails)."""
    t = _norm_ar(text)
    cut = max(t.rfind("صلي الله عليه وسلم"), t.rfind("عليه وسلم"))
    if cut < 0:
        for marker in ("قال رسول الله", "رسول الله قال", "قال النبي", "النبي قال"):
            cut = max(cut, t.rfind(marker))
    if cut >= 0:
        # skip past the marker phrase itself
        for key in ("صلي الله عليه وسلم", "عليه وسلم", "قال رسول الله",
                    "رسول الله قال", "قال النبي", "النبي قال"):
            i = t.find(key, cut)
            if i >= 0:
                t = t[i + len(key):]
                break
    i = t.rfind(" رواه ")
    if i > len(t) // 2:
        t = t[:i]
    return t.strip(' ,،؛:"\'')


def _word_jaccard(a, b):
    A, B = set(str(a).split()), set(str(b).split())
    return len(A & B) / max(1, len(A | B))


def _he_ref_number(ref, coll):
    """Hadith number cited for `coll` in a HadeethEnc reference, or None."""
    names = _HE_REF_NAMES.get(coll)
    if not names:
        return None
    r = _norm_ref(ref)
    for name in names:
        m = re.search(re.escape(name) + r"((?:\s*[،,؛:]?\s*\([^()]*\))+)", r)
        if m:
            nums = re.findall(r"\((\d+)\)", m.group(1))
            if nums:
                return int(nums[-1])
    return None


def _slice_phrases(words, sizes=(12, 8, 6, 5)):
    out = []
    starts = {0, len(words) // 4, len(words) // 3, len(words) // 2}
    for size in sizes:
        for st in sorted(starts | {max(0, len(words) - size)}):
            chunk = words[st:st + size]
            if len(chunk) == size:
                ph = " ".join(chunk)
                if ph not in out:
                    out.append(ph)
    return out


def _he_search_ids(phrases, language, limit=14):
    ids = []
    for ph in phrases:
        if not (3 <= len(ph) <= 120):
            continue
        url = HE_BASE + "/hadeeths/search?" + urllib.parse.urlencode(
            {"phrase": ph, "language": language})
        res = m.http_get(url)
        if isinstance(res, list):
            for row in res[:5]:
                hid = row.get("id") if isinstance(row, dict) else None
                if hid and hid not in ids:
                    ids.append(hid)
        if len(ids) >= limit:
            break
    return ids[:limit]


def _he_one(hid, language):
    url = HE_BASE + "/hadeeths/one?" + urllib.parse.urlencode(
        {"id": hid, "language": language})
    d = m.http_get(url)
    return d if isinstance(d, dict) else None


def _hadith_english_fallback(coll, num):
    """Complete English text for collections where the fawaz edition has gaps."""
    custom = _sunnah_dataset_hadith(coll, num, "en")
    if custom and str(custom.get("text") or "").strip():
        return custom["text"]
    if coll not in {"bukhari", "muslim", "abudawud", "tirmidhi", "ibnmajah"}:
        return ""
    d = m.http_get(f"https://hadithapi.pages.dev/api/{coll}/{num}")
    if isinstance(d, dict):
        return f"{d.get('header') or ''} {d.get('hadith_english') or ''}".strip()
    return ""


def _find_hadith_explanation(coll, num, arabic_text=None, english_text=None):
    matn = _ar_matn(arabic_text) if arabic_text else ""
    if len(matn.split()) < 4 and coll in HMAP:
        custom = _sunnah_dataset_hadith(coll, num, "ar")
        if custom:
            matn = _ar_matn(custom.get("text"))
    if len(matn.split()) < 4 and coll in HMAP:
        edition = HMAP[coll].replace("eng-", "ara-")
        d = m.http_get(f"https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{edition}/{num}.json")
        if d and d.get("hadiths"):
            matn = _ar_matn(d["hadiths"][0].get("text"))
    matched_id, best, best_cont = None, None, None
    matn_words = set(matn.split())
    if len(matn.split()) >= 4:
        for hid in _he_search_ids(_slice_phrases(matn.split()), "ar"):
            one = _he_one(hid, "ar")
            if not one:
                continue
            if coll in _HE_REF_NAMES and _he_ref_number(one.get("reference"), coll) == num:
                matched_id = hid
                break
            cand_matn = _ar_matn(one.get("hadeeth"))
            j = _word_jaccard(matn, cand_matn)
            if best is None or j > best[0]:
                best = (j, hid)
            cand_words = set(cand_matn.split())
            cont = len(matn_words & cand_words) / max(1, len(cand_words))
            if best_cont is None or cont > best_cont[0]:
                best_cont = (cont, hid)
    if matched_id is None and best and best[0] >= 0.45:
        matched_id = best[1]
    if matched_id is None and best_cont and best_cont[0] >= 0.75:
        matched_id = best_cont[1]
    if matched_id is None and coll in _HE_REF_NAMES:
        # Arabic unavailable (e.g. Sahih Muslim gaps): search in English but
        # only accept a candidate whose reference number verifies exactly.
        english_text = english_text or _hadith_english_fallback(coll, num)
        words = re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", " ", str(english_text or "")).lower()).strip().split()
        if len(words) >= 5:
            for hid in _he_search_ids(_slice_phrases(words), "en", limit=10):
                one = _he_one(hid, "ar")
                if one and _he_ref_number(one.get("reference"), coll) == num:
                    matched_id = hid
                    break
    if matched_id is None:
        return None
    en = _he_one(matched_id, "en")
    if not en or not str(en.get("explanation") or "").strip():
        return None
    hints = en.get("hints")
    hints = [str(h).strip() for h in hints if str(h).strip()] if isinstance(hints, list) else []
    return {"id": matched_id, "text": str(en["explanation"]).strip(),
            "grade": str(en.get("grade") or "").strip(),
            "attribution": str(en.get("attribution") or "").strip(),
            "hints": hints}


def fetch_hadith_explanation(coll, num, arabic_text=None, english_text=None):
    """English explanation of a hadith from HadeethEnc, matched by Arabic text.

    `coll` is an HMAP key ("bukhari", ...) or "riyad" for Riyad as-Salihin
    (reference verification is then skipped). Returns a dict with text/grade/
    attribution/hints, or None when no confident match is found.
    """
    coll = str(coll or "").lower()
    try:
        num = int(num)
    except (TypeError, ValueError):
        num = _hadith_number_token(num)
        if num is None:
            return None
    key = (coll, num)
    if key in _EXPL_CACHE:
        return _EXPL_CACHE[key]
    result = _find_hadith_explanation(coll, num, arabic_text, english_text)
    if result:
        _EXPL_CACHE[key] = result
    return result


def _format_explanation(data):
    text = str(data.get("text") or "").strip()
    if len(text) > 2600:
        text = text[:2600].rsplit(" ", 1)[0].rstrip() + "…"
    lines = [f"**{m.e('book')} Explanation**", text]
    hints = [h for h in (data.get("hints") or []) if str(h).strip()][:5]
    if hints:
        lines.append("**Key points**\n" + "\n".join(f"- {h}" for h in hints))
    meta = " • ".join(x for x in (data.get("grade"), data.get("attribution")) if x)
    lines.append(f"-# {meta + ' • ' if meta else ''}Explanation: HadeethEnc.com")
    return "\n\n".join(lines)


def parse_qref(q):
    mt = re.match(r"(\d+)[:\s](\d+)(?:-(\d+))?", q.strip())
    if not mt: return 0, 0, 0
    s, st, en = int(mt.group(1)), int(mt.group(2)), mt.group(3)
    en = int(en) if en else st
    if s < 1 or s > 114: return 0, 0, 0
    return s, st, min(en, st + 9)


def _number_emoji(number):
    """Render digits as the bot's gold numeral emojis, with a plain-text fallback."""
    return ''.join(m.e(f'num{digit}') or digit for digit in str(number))


def _blockquote(text):
    lines = str(text or '').splitlines() or ['Text unavailable.']
    return '\n'.join(f'> {line}' if line else '>' for line in lines)


def _quote_verses(verses):
    lines = []
    for number, text in verses:
        parts = str(text or '').splitlines() or ['Text unavailable.']
        lines.append(f'> {number}. {parts[0]}')
        lines.extend(f'> {part}' for part in parts[1:])
    return '\n'.join(lines)


def _quran_reference(surah, start, end, emoji=False):
    if emoji:
        surah, start, end = _number_emoji(surah), _number_emoji(start), _number_emoji(end)
    verses = str(start) if start == end else f'{start}–{end}'
    return f'{surah}:{verses}'


def _copy_payload(heading, body, limit=1820):
    payload = f'# {heading}\n\n{body}'
    if len(payload) > limit:
        prefix = payload[:limit - 8].rsplit(' ', 1)[0].rstrip()
        payload = prefix + '\n> …'
    return add_note(payload)


def _quran_pages(verses, limit=3400):
    """Format verses as blockquotes and paginate without dropping verse text."""
    lines = []
    for number, text in verses:
        remaining = re.sub(r'\s+', ' ', str(text or '')).strip()
        prefix = f'> {_number_emoji(number)}. '
        if not remaining:
            lines.append(prefix + 'Text unavailable.')
            continue
        while remaining:
            room = max(1, limit - len(prefix))
            if len(remaining) <= room:
                chunk, remaining = remaining, ''
            else:
                cut = remaining.rfind(' ', 0, room + 1)
                if cut < room // 2:
                    cut = room
                chunk, remaining = remaining[:cut].rstrip(), remaining[cut:].lstrip()
            lines.append(prefix + chunk)

    if not lines:
        lines = ['> Translation unavailable.']
    pages, current = [], ''
    for line in lines:
        if current and len(current) + len(line) + 1 > limit:
            pages.append(current)
            current = line
        else:
            current = f'{current}\n{line}' if current else line
    if current:
        pages.append(current)
    return pages


def _split_tafsir_text(text, size=1750):
    text = str(text or '').replace('\r\n', '\n').replace('\r', '\n')
    text = re.sub(r'[ \t]+\n', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    chunks = []
    while len(text) > size:
        cut = text.rfind('\n\n', 0, size + 1)
        if cut < size // 2:
            cut = text.rfind('\n', 0, size + 1)
        if cut < size // 2:
            cut = text.rfind(' ', 0, size + 1)
        if cut < size // 2:
            cut = size
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        chunks.append(text)
    return chunks or ['Tafsir unavailable.']

# ═══════ TAFSIR ═══════
def fetch_tafsir_ar_cloud(surah, ayah, edition_key):
    d = m.http_get(f"https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/{edition_key}")
    return d.get("data", {}).get("text", "") if d and d.get("code") == 200 else None

def fetch_tafsir_ar_ibnkathir(surah, ayah):
    d = m.http_get(f"https://api.quran.com/api/v4/tafsirs/{TAFSIR_AR_IBNKATHIR_ID}/by_ayah/{surah}:{ayah}?fields=text")
    if d:
        text = d.get("tafsir", {}).get("text", "")
        if text:
            clean = re.sub(r'<[^>]+>', ' ', text)
            return re.sub(r'\s+', ' ', clean).strip()
    return None

def fetch_tafsir_en(surah, ayah):
    d = m.http_get(f"https://quranapi.pages.dev/api/tafsir/{surah}_{ayah}.json")
    if d:
        result = {}
        for t in d.get("tafsirs", []):
            author = t.get("author", "Unknown"); content = t.get("content", "")
            if content:
                content = re.sub(r'(?m)^#{1,6}\s+(.+?)\s*$', r'**\1**', content)
                result[author] = content
        return result
    return {}


def fetch_tafsir_edition(surah, ayah, edition_value):
    """Load a selected tafsir edition and return (display name, language, text)."""
    if edition_value in TAFSIR_EN_VALUES:
        name = TAFSIR_EN_VALUES[edition_value]
        data = fetch_tafsir_en(surah, ayah) or {}
        text = data.get(name)
        return (name, 'en', text) if text else None
    if edition_value == 'ar.ibnkathir':
        text = fetch_tafsir_ar_ibnkathir(surah, ayah)
        return ('Ibn Kathir', 'ar', text) if text else None
    name = next((name for name, key in TAFSIR_AR_CLOUD.items() if key == edition_value), None)
    if not name:
        return None
    text = fetch_tafsir_ar_cloud(surah, ayah, edition_value)
    return (name, 'ar', text) if text else None


class TafsirView(discord.ui.LayoutView):
    """Tafsir reader with its edition dropdown and pagination inside one V2 card."""
    def __init__(self, surah, ayah, edition_name, lang, pages, edition_value):
        super().__init__(timeout=600)
        self.surah, self.ayah = surah, ayah
        self.edition_name, self.lang = edition_name, lang
        self.edition_value = edition_value
        self.pages, self.page = pages, 0
        self.edition_select = discord.ui.Select(
            placeholder='Choose a tafsir edition',
            options=[discord.SelectOption(label=label, value=value, default=value == edition_value)
                     for label, value in TAFSIR_OPTIONS])
        self.edition_select.callback = self.on_edition
        self.edition_row = discord.ui.ActionRow(self.edition_select)
        self.prev_btn = discord.ui.Button(label='Previous', emoji=m.pe('previous') or '‹',
                                           style=discord.ButtonStyle.secondary)
        self.page_btn = discord.ui.Button(label='1/1', style=discord.ButtonStyle.primary, disabled=True)
        self.next_btn = discord.ui.Button(label='Next', emoji=m.pe('next') or '›',
                                           style=discord.ButtonStyle.secondary)
        self.prev_btn.callback, self.next_btn.callback = self.on_prev, self.on_next
        self.page_row = discord.ui.ActionRow(self.prev_btn, self.page_btn, self.next_btn)
        self.heading_display = discord.ui.TextDisplay('')
        self.edition_display = discord.ui.TextDisplay('')
        self.body_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.edition_display,
            self.body_display,
            divider(),
            self.edition_row,
            self.page_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self._update_buttons()
        self._render()

    def _update_buttons(self):
        total = len(self.pages)
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page >= total - 1
        self.page_btn.label = f'{self.page + 1}/{total}'
        self.page_btn.disabled = total <= 1

    def _render(self):
        surah_name = m.SNAMES.get(self.surah, str(self.surah))
        reference = _quran_reference(self.surah, self.ayah, self.ayah, emoji=True)
        language = 'Arabic' if self.lang == 'ar' else 'English'
        self.heading_display.content = f'# Tafsir — {surah_name} ({reference})'
        self.edition_display.content = f'**{self.edition_name} · {language}**'
        self.body_display.content = _blockquote(self.pages[self.page])
        self.footer_display.content = f'-# Part {self.page + 1}/{len(self.pages)} • {FEEDBACK_NOTE}'

    async def on_edition(self, interaction):
        edition_value = self.edition_select.values[0]
        await interaction.response.defer()
        result = await asyncio.to_thread(fetch_tafsir_edition, self.surah, self.ayah, edition_value)
        if not result:
            for option in self.edition_select.options:
                option.default = option.value == self.edition_value
            await interaction.edit_original_response(view=self)
            return await interaction.followup.send(add_note('That tafsir edition is unavailable for this ayah.'),
                                                   ephemeral=True)
        self.edition_name, self.lang, text = result
        self.edition_value = edition_value
        self.pages, self.page = _split_tafsir_text(text), 0
        for option in self.edition_select.options:
            option.default = option.value == edition_value
        self._update_buttons()
        self._render()
        await interaction.edit_original_response(view=self)

    async def update_message(self, interaction):
        self._update_buttons()
        self._render()
        await interaction.response.edit_message(view=self)

    async def on_prev(self, interaction):
        self.page = max(0, self.page - 1)
        await self.update_message(interaction)

    async def on_next(self, interaction):
        self.page = min(len(self.pages) - 1, self.page + 1)
        await self.update_message(interaction)

# ═══════ QURAN ═══════
class QuranLayout(discord.ui.LayoutView):
    """Quran reader with translation and reciter dropdowns inside its gold V2 card."""
    def __init__(self, surah, start_ayah, end_ayah, current_ed, verses_data):
        super().__init__(timeout=600)
        self.surah, self.start, self.end = surah, start_ayah, end_ayah
        self.edition = current_ed
        self.translation_verses = list(verses_data)
        self.verses = self.translation_verses
        self.arabic_verses = None
        self.showing_arabic = False
        self.page = 0
        self.trans = discord.ui.Select(placeholder='Translation', options=[
            discord.SelectOption(label=name, value=name, default=name == current_ed)
            for name in list(TRANSLATIONS)[:25]])
        self.listen = discord.ui.Select(placeholder='Listen to a reciter', options=[
            discord.SelectOption(label=name, value=name) for name in list(m.RECITERS)[:25]])
        self.trans.callback = self.on_trans
        self.listen.callback = self.on_listen
        self.trans_row = discord.ui.ActionRow(self.trans)
        self.listen_row = discord.ui.ActionRow(self.listen)
        self.arabic_btn = discord.ui.Button(label='Arabic', emoji=m.pe('language') or '文',
                                             style=discord.ButtonStyle.secondary)
        self.copy_btn = discord.ui.Button(label='Copy', emoji=m.pe('copy') or '▣',
                                           style=discord.ButtonStyle.secondary)
        self.prev_btn = discord.ui.Button(label='Previous', emoji=m.pe('previous') or '‹',
                                           style=discord.ButtonStyle.secondary)
        self.next_btn = discord.ui.Button(label='Next', emoji=m.pe('next') or '›',
                                           style=discord.ButtonStyle.secondary)
        self.arabic_btn.callback, self.copy_btn.callback = self.arabic, self.copy
        self.prev_btn.callback, self.next_btn.callback = self.previous_page, self.next_page
        self.action_row = discord.ui.ActionRow(self.prev_btn, self.next_btn,
                                               self.arabic_btn, self.copy_btn)
        self.heading_display = discord.ui.TextDisplay('')
        self.verse_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.verse_display,
            divider(),
            self.trans_row,
            self.listen_row,
            self.action_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self.update_page_state()
        self._render()

    def pages(self):
        return _quran_pages(self.verses)

    def update_page_state(self):
        pages = self.pages()
        self.page = max(0, min(self.page, len(pages) - 1))
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page >= len(pages) - 1
        return pages

    def _render(self):
        pages = self.update_page_state()
        name = m.SNAMES.get(self.surah, str(self.surah))
        reference = _quran_reference(self.surah, self.start, self.end, emoji=True)
        self.heading_display.content = f'# {name} ({reference})'
        self.verse_display.content = pages[self.page]
        language = 'Arabic' if self.showing_arabic else f'Translation: {self.edition}'
        self.footer_display.content = f'-# {language} • Page {self.page + 1}/{len(pages)} • {FEEDBACK_NOTE}'

    async def previous_page(self, interaction):
        self.page = max(0, self.page - 1)
        self._render()
        await interaction.response.edit_message(view=self)

    async def next_page(self, interaction):
        self.page = min(len(self.pages()) - 1, self.page + 1)
        self._render()
        await interaction.response.edit_message(view=self)

    async def arabic(self, interaction):
        if self.showing_arabic:
            self.showing_arabic = False
            self.verses = self.translation_verses
            self.arabic_btn.label = 'Arabic'
            self.page = 0
            self._render()
            return await interaction.response.edit_message(view=self)

        await interaction.response.defer()
        verses = await asyncio.to_thread(fetch_quran_arabic_fast, self.surah, self.start, self.end)
        if not verses:
            return await interaction.followup.send(add_note('Arabic is unavailable right now.'), ephemeral=True)
        self.arabic_verses = list(verses)
        self.verses = self.arabic_verses
        self.showing_arabic = True
        self.arabic_btn.label = 'Translation'
        self.page = 0
        self._render()
        await interaction.edit_original_response(view=self)

    async def copy(self, interaction):
        name = m.SNAMES.get(self.surah, str(self.surah))
        reference = _quran_reference(self.surah, self.start, self.end)
        payload = _copy_payload(f'{name} ({reference})', _quote_verses(self.verses))
        await interaction.response.send_message(payload, ephemeral=True)

    async def on_trans(self, interaction):
        name = self.trans.values[0]
        await interaction.response.defer()
        verses = await asyncio.to_thread(fetch_quran, self.surah, self.start, self.end, TRANSLATIONS[name])
        if not verses:
            for option in self.trans.options:
                option.default = option.value == self.edition
            await interaction.edit_original_response(view=self)
            return await interaction.followup.send(add_note('Translation is unavailable. Please try again.'),
                                                   ephemeral=True)
        self.edition = name
        self.translation_verses = list(verses)
        self.verses = self.translation_verses
        self.showing_arabic = False
        self.arabic_btn.label = 'Arabic'
        self.page = 0
        for option in self.trans.options:
            option.default = option.value == name
        self._render()
        await interaction.edit_original_response(view=self)

    async def on_listen(self, interaction):
        name = self.listen.values[0]
        await interaction.response.defer()
        merged = io.BytesIO()
        count = 0
        for verse in range(self.start, self.end + 1):
            url = make_audio_url(name, self.surah, verse)
            try:
                data = await asyncio.to_thread(m.http_get, url, raw=True)
                if data and len(data) > 100:
                    if merged.tell() + len(data) > m._MAX_MERGE_BYTES:
                        break
                    merged.write(data.rstrip(b'\x00\x55\x00\x00'))
                    count += 1
            except Exception:
                log.exception('Could not download Quran audio segment')
        if not count:
            return await interaction.followup.send(add_note('Audio is unavailable right now.'), ephemeral=True)
        merged.seek(0)
        filename = (f'{self.surah:03d}{self.start:03d}-{self.end:03d}.mp3'
                    if self.start != self.end else f'{self.surah:03d}{self.start:03d}.mp3')
        file = discord.File(merged, filename)
        surah_name = m.SNAMES.get(self.surah, str(self.surah))
        embed = FeedbackEmbed(title=f'{m.e("mic")} {name}',
                              description=f'Surah {surah_name} ({_quran_reference(self.surah, self.start, self.end, emoji=True)})',
                              colour=m.GOLD)
        embed.set_footer(text=f'EveryAyah.com • {count} ayah(s) merged')
        await interaction.followup.send(embed=embed, file=file)
        merged.close()


class HadithLayout(discord.ui.LayoutView):
    """Hadith reader with collection selector and actions inside its gold V2 card."""
    def __init__(self, coll, num, hd):
        super().__init__(timeout=300)
        self.coll, self.num, self.hd = coll.lower(), num, hd
        self.arabic_hd = None
        self.showing_arabic = False
        self.explanation_data = None
        self.showing_explanation = False
        self.collection_select = discord.ui.Select(
            placeholder='Hadith collection',
            options=[discord.SelectOption(label=name, value=value, default=value == self.coll)
                     for name, value in (("Bukhari", "bukhari"), ("Muslim", "muslim"),
                                         ("Abu Dawud", "abudawud"), ("Tirmidhi", "tirmidhi"),
                                         ("An-Nasa'i", "nasai"), ("Ibn Majah", "ibnmajah"),
                                         ("Malik", "malik"), ("An-Nawawi", "nawawi"),
                                         ("Musnad Ahmad", "ahmad"), ("Ash-Shama'il", "shamail"),
                                         ("Riyad as-Salihin", "riyad"), ("Al-Adab Al-Mufrad", "adab"),
                                         ("Bulugh al-Maram", "bulugh"), ("Mishkat al-Masabih", "mishkat"),
                                         ("Forty Qudsi", "qudsi"), ("Forty Dehlawi", "dehlawi"))])
        self.collection_select.callback = self.on_collection
        self.collection_row = discord.ui.ActionRow(self.collection_select)
        self.arabic_btn = discord.ui.Button(label='Arabic', emoji=m.pe('language') or '文',
                                             style=discord.ButtonStyle.secondary)
        self.expl_btn = discord.ui.Button(label='Explanation', emoji=m.pe('book') or '📖',
                                          style=discord.ButtonStyle.secondary)
        self.copy_btn = discord.ui.Button(label='Copy', emoji=m.pe('copy') or '▣',
                                           style=discord.ButtonStyle.secondary)
        self.arabic_btn.callback, self.expl_btn.callback, self.copy_btn.callback = self.arabic, self.toggle_explanation, self.copy
        self.action_row = discord.ui.ActionRow(self.arabic_btn, self.expl_btn, self.copy_btn)
        self.heading_display = discord.ui.TextDisplay('')
        self.body_display = discord.ui.TextDisplay('')
        self.explanation_display = discord.ui.TextDisplay('')
        self.details_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.body_display,
            self.explanation_display,
            self.details_display,
            divider(),
            self.collection_row,
            self.action_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self._render()

    def _render(self):
        current = self.arabic_hd if self.showing_arabic and self.arabic_hd else self.hd
        book = current.get('book') or 'Hadith'
        self.heading_display.content = f"# {book} — Hadith #{_number_emoji(current['num'])}"
        self.body_display.content = _blockquote(current.get('text', '')[:3600])
        if self.showing_explanation and self.explanation_data:
            self.explanation_display.content = _format_explanation(self.explanation_data)[:3900]
        else:
            self.explanation_display.content = '\u200b'
        details = []
        if self.coll not in {'bukhari', 'muslim'}:
            grading = str(self.hd.get('grades') or '').strip() or 'No grading supplied by the source.'
            details.append(f"**{m.e('shield')} Grading**\n{grading[:1024]}")
        self.details_display.content = '\n\n'.join(details) or '\u200b'
        language = 'Arabic' if self.showing_arabic else 'English'
        expl_note = ' • Explanation shown' if self.showing_explanation else ''
        self.footer_display.content = f'-# {language}{expl_note} • Choose a collection or action below • {FEEDBACK_NOTE}'

    async def on_collection(self, interaction):
        selected = self.collection_select.values[0]
        await interaction.response.defer()
        data = await asyncio.to_thread(fetch_hadith, selected, self.num)
        if not data or not str(data.get('text') or '').strip():
            for option in self.collection_select.options:
                option.default = option.value == self.coll
            await interaction.edit_original_response(view=self)
            return await interaction.followup.send(
                add_note(f"Hadith #{self.num} is unavailable in that collection."), ephemeral=True)
        self.coll, self.hd = selected, data
        self.num = _hadith_number_token(data['num']) or data['num']
        self.arabic_hd = None
        self.showing_arabic = False
        self.arabic_btn.label = 'Arabic'
        self.explanation_data = None
        self.showing_explanation = False
        self.expl_btn.label = 'Explanation'
        for option in self.collection_select.options:
            option.default = option.value == selected
        self._render()
        await interaction.edit_original_response(view=self)

    async def arabic(self, interaction):
        if self.showing_arabic:
            self.showing_arabic = False
            self.arabic_btn.label = 'Arabic'
            self._render()
            return await interaction.response.edit_message(view=self)

        await interaction.response.defer()
        edition = HMAP.get(self.coll, '').replace('eng-', 'ara-')
        data = await asyncio.to_thread(fetch_hadith, self.coll, self.num, edition)
        if not data or not str(data.get('text') or '').strip():
            return await interaction.followup.send(add_note('Arabic is unavailable right now.'), ephemeral=True)
        self.arabic_hd = data
        self.showing_arabic = True
        self.arabic_btn.label = 'English'
        self._render()
        await interaction.edit_original_response(view=self)

    async def copy(self, interaction):
        current = self.arabic_hd if self.showing_arabic and self.arabic_hd else self.hd
        heading = f"{current.get('book') or 'Hadith'} — Hadith #{current['num']}"
        payload = _copy_payload(heading, _quote_verses([(1, current.get('text', ''))]))
        await interaction.response.send_message(payload, ephemeral=True)

    async def toggle_explanation(self, interaction):
        if self.showing_explanation:
            self.showing_explanation = False
            self.expl_btn.label = 'Explanation'
            self._render()
            return await interaction.response.edit_message(view=self)
        await interaction.response.defer()
        if self.explanation_data is None:
            arabic_text = (self.arabic_hd or {}).get('text') if self.showing_arabic else None
            data = await asyncio.to_thread(fetch_hadith_explanation, self.coll, self.num,
                                           arabic_text, self.hd.get('text', ''))
            if not data:
                return await interaction.followup.send(
                    add_note('No English explanation was found for this hadith right now.'), ephemeral=True)
            self.explanation_data = data
        self.showing_explanation = True
        self.expl_btn.label = 'Hide explanation'
        self._render()
        await interaction.edit_original_response(view=self)


# ═══════ RANDOM HADITH ═══════
BUKH_MAX = 7563  # Sahih al-Bukhari total hadiths (all Sahih)
RIYAD_REPO = "https://cdn.jsdelivr.net/gh/AhmedBaset/hadith-json@main/db/by_chapter/other_books/riyad_assalihin"
RIYAD_RAW = "https://raw.githubusercontent.com/AhmedBaset/hadith-json/main/db/by_chapter/other_books/riyad_assalihin"

def _fetch_bukhari_random():
    for _ in range(3):
        num = random.randint(1, BUKH_MAX)
        data = fetch_hadith('bukhari', num)
        if data and str(data.get('text') or '').strip():
            return {'kind': 'bukhari', 'num': data['num'], 'source': 'Sahih al-Bukhari',
                    'book': '', 'ref': f"Hadith #{data['num']}", 'narrator': '',
                    'text': data['text'], 'grade': data.get('grades', ''), 'arabic': None}
    return None


def _riyad_grade(arabic):
    if 'متفق عليه' in arabic:
        return f"{m.e('check')} Sahih — Agreed upon (Al-Bukhari & Muslim)"
    if 'رواه مسلم' in arabic:
        return f"{m.e('check')} Sahih — Muslim"
    if 'رواه البخاري' in arabic:
        return f"{m.e('check')} Sahih — Al-Bukhari"
    return 'Riyad as-Salihin (Imam An-Nawawi)'


def fetch_rhadith(source=None):
    """Fetch a random hadith, optionally restricted to Bukhari or Riyad."""
    if source not in (None, 'bukhari', 'riyad'):
        return None
    if source == 'bukhari' or (source is None and random.random() < 0.5):
        return _fetch_bukhari_random()

    chapter = random.randint(1, 19)
    data = m.http_get(f'{RIYAD_REPO}/{chapter}.json') or m.http_get(f'{RIYAD_RAW}/{chapter}.json')
    hadiths = data.get('hadiths') if data else None
    if hadiths:
        usable = [item for item in hadiths
                  if isinstance(item.get('english'), dict) and str(item['english'].get('text') or '').strip()]
        if usable:
            shuffled = random.sample(usable, len(usable))
            selected = shuffled[0]
            for candidate in shuffled[:10]:
                if 'متفق عليه' in str(candidate.get('arabic') or ''):
                    selected = candidate
                    break
            english = selected.get('english') or {}
            number = selected.get('idInBook')
            arabic = selected.get('arabic') or ''
            return {'kind': 'riyad', 'num': number, 'source': 'Riyad as-Salihin',
                    'book': (data.get('chapter') or {}).get('english', ''),
                    'ref': f'Riyad as-Salihin {number}',
                    'narrator': str(english.get('narrator') or '').strip(),
                    'text': str(english.get('text') or '').strip(),
                    'grade': _riyad_grade(arabic), 'arabic': arabic}
    return _fetch_bukhari_random() if source is None else None


class RHadithView(discord.ui.LayoutView):
    """Random-hadith reader with source selection nested inside its gold V2 card."""
    def __init__(self, data):
        super().__init__(timeout=300)
        self.d = data
        self.source_mode = 'random'
        self.showing_arabic = False
        self.arabic_text = None
        self.explanation_data = None
        self.showing_explanation = False
        self.source_select = discord.ui.Select(
            placeholder='Hadith source',
            options=[
                discord.SelectOption(label='Random collection', value='random', default=True),
                discord.SelectOption(label='Sahih al-Bukhari', value='bukhari'),
                discord.SelectOption(label='Riyad as-Salihin', value='riyad'),
            ])
        self.source_select.callback = self.on_source
        self.source_row = discord.ui.ActionRow(self.source_select)
        self.reroll_btn = discord.ui.Button(label='Another hadith', emoji=m.pe('shuffle') or '↝',
                                             style=discord.ButtonStyle.primary)
        self.arabic_btn = discord.ui.Button(label='Arabic', emoji=m.pe('language') or '文',
                                             style=discord.ButtonStyle.secondary)
        self.copy_btn = discord.ui.Button(label='Copy', emoji=m.pe('copy') or '▣',
                                           style=discord.ButtonStyle.secondary)
        self.expl_btn = discord.ui.Button(label='Explanation', emoji=m.pe('book') or '📖',
                                          style=discord.ButtonStyle.secondary)
        self.reroll_btn.callback = self.reroll
        self.arabic_btn.callback = self.arabic
        self.expl_btn.callback = self.toggle_explanation
        self.copy_btn.callback = self.copy
        self.action_row = discord.ui.ActionRow(self.reroll_btn, self.arabic_btn, self.expl_btn, self.copy_btn)
        self.heading_display = discord.ui.TextDisplay('')
        self.body_display = discord.ui.TextDisplay('')
        self.explanation_display = discord.ui.TextDisplay('')
        self.metadata_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.body_display,
            self.explanation_display,
            self.metadata_display,
            divider(),
            self.source_row,
            self.action_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self._render()

    def _render(self):
        text = self.arabic_text if self.showing_arabic else self.d.get('text', '')
        source = self.d.get('source') or 'Hadith'
        number = _number_emoji(self.d.get('num') or '?')
        self.heading_display.content = f'# {source} — Hadith #{number}'
        quote = _blockquote(text)
        if self.d.get('narrator') and not self.showing_arabic:
            quote = f"> *{self.d['narrator']}*\n{quote}"
        self.body_display.content = quote[:3900]
        if self.showing_explanation and self.explanation_data:
            self.explanation_display.content = _format_explanation(self.explanation_data)[:3900]
        else:
            self.explanation_display.content = '\u200b'
        details = []
        if self.d.get('book'):
            details.append(f"**Book / chapter**\n{str(self.d['book'])[:1024]}")
        if self.d.get('kind') != 'bukhari' and self.d.get('grade'):
            details.append(f"**{m.e('shield')} Grading**\n{str(self.d['grade'])[:1024]}")
        self.metadata_display.content = '\n\n'.join(details) or '\u200b'
        language = 'Arabic' if self.showing_arabic else 'English'
        self.footer_display.content = f'-# {language} • Random hadith • {FEEDBACK_NOTE}'

    def _set_source_default(self, source):
        for option in self.source_select.options:
            option.default = option.value == source

    async def _load(self, interaction, source):
        await interaction.response.defer()
        data = await asyncio.to_thread(fetch_rhadith, None if source == 'random' else source)
        if not data:
            self._set_source_default(self.source_mode)
            await interaction.edit_original_response(view=self)
            return await interaction.followup.send(add_note('Could not fetch a hadith from that source.'),
                                                   ephemeral=True)
        self.source_mode = source
        self.d = data
        self.showing_arabic = False
        self.arabic_text = None
        self.arabic_btn.label = 'Arabic'
        self.explanation_data = None
        self.showing_explanation = False
        self.expl_btn.label = 'Explanation'
        self._set_source_default(source)
        self._render()
        await interaction.edit_original_response(view=self)

    async def on_source(self, interaction):
        await self._load(interaction, self.source_select.values[0])

    async def reroll(self, interaction):
        await self._load(interaction, self.source_mode)

    async def arabic(self, interaction):
        if self.showing_arabic:
            self.showing_arabic = False
            self.arabic_text = None
            self.arabic_btn.label = 'Arabic'
            self._render()
            return await interaction.response.edit_message(view=self)

        if self.d.get('kind') == 'riyad':
            arabic = str(self.d.get('arabic') or '').strip()
            if not arabic:
                return await interaction.response.send_message(add_note('Arabic is unavailable right now.'),
                                                               ephemeral=True)
            self.arabic_text = arabic
            self.showing_arabic = True
            self.arabic_btn.label = 'English'
            self._render()
            return await interaction.response.edit_message(view=self)

        await interaction.response.defer()
        data = await asyncio.to_thread(fetch_hadith, 'bukhari', self.d['num'], 'ara-bukhari')
        arabic = str(data.get('text') or '').strip() if data else ''
        if not arabic:
            return await interaction.followup.send(add_note('Arabic is unavailable right now.'), ephemeral=True)
        self.arabic_text = arabic
        self.showing_arabic = True
        self.arabic_btn.label = 'English'
        self._render()
        await interaction.edit_original_response(view=self)

    async def copy(self, interaction):
        text = self.arabic_text if self.showing_arabic else self.d.get('text', '')
        heading = f"{self.d.get('source') or 'Hadith'} — Hadith #{self.d.get('num') or '?'}"
        body = _quote_verses([(1, text)])
        if self.d.get('narrator') and not self.showing_arabic:
            body = f"> *{self.d['narrator']}*\n{body}"
        await interaction.response.send_message(_copy_payload(heading, body), ephemeral=True)

    async def toggle_explanation(self, interaction):
        if self.showing_explanation:
            self.showing_explanation = False
            self.expl_btn.label = 'Explanation'
            self._render()
            return await interaction.response.edit_message(view=self)
        await interaction.response.defer()
        if self.explanation_data is None:
            coll = 'bukhari' if self.d.get('kind') == 'bukhari' else 'riyad'
            arabic_text = self.arabic_text or self.d.get('arabic') or ''
            data = await asyncio.to_thread(fetch_hadith_explanation, coll, self.d.get('num'),
                                           arabic_text, self.d.get('text', ''))
            if not data:
                return await interaction.followup.send(
                    add_note('No English explanation was found for this hadith right now.'), ephemeral=True)
            self.explanation_data = data
        self.showing_explanation = True
        self.expl_btn.label = 'Hide explanation'
        self._render()
        await interaction.edit_original_response(view=self)


# ═══════ RANDOM QURAN ═══════
def _rq_fetch(s, a, edition=None):
    """Fetch one translated verse; return (surah name, text)."""
    edition = edition or m.DEFAULT_TRANSLATION
    edition_id = TRANSLATIONS.get(edition, TRANSLATIONS[m.DEFAULT_TRANSLATION])
    verses = fetch_quran(s, a, a, edition_id)
    return m.SNAMES.get(s, str(s)), (verses[0][1] if verses else None)


class RandomQuranView(discord.ui.LayoutView):
    """Random ayah with translation, reciter, navigation and copy controls in-card."""
    def __init__(self, s, a, edition=None, text=None):
        super().__init__(timeout=600)
        self.s, self.a = s, a
        self.edition = edition or m.DEFAULT_TRANSLATION
        if text is None:
            _, text = _rq_fetch(s, a, self.edition)
        self.translation_text = text or ''
        self.arabic_text = None
        self.showing_arabic = False
        self.trans = discord.ui.Select(placeholder='Translation', options=[
            discord.SelectOption(label=name, value=name, default=name == self.edition)
            for name in list(TRANSLATIONS)[:25]])
        self.listen = discord.ui.Select(placeholder='Listen to a reciter', options=[
            discord.SelectOption(label=name, value=name) for name in list(m.RECITERS)[:25]])
        self.trans.callback = self.on_trans
        self.listen.callback = self.on_listen
        self.trans_row = discord.ui.ActionRow(self.trans)
        self.listen_row = discord.ui.ActionRow(self.listen)
        self.prev_btn = discord.ui.Button(label='Previous', emoji=m.pe('previous') or '‹',
                                           style=discord.ButtonStyle.secondary)
        self.random_btn = discord.ui.Button(label='Random', emoji=m.pe('shuffle') or '↝',
                                             style=discord.ButtonStyle.primary)
        self.next_btn = discord.ui.Button(label='Next', emoji=m.pe('next') or '›',
                                           style=discord.ButtonStyle.secondary)
        self.arabic_btn = discord.ui.Button(label='Arabic', emoji=m.pe('language') or '文',
                                             style=discord.ButtonStyle.secondary)
        self.copy_btn = discord.ui.Button(label='Copy', emoji=m.pe('copy') or '▣',
                                           style=discord.ButtonStyle.secondary)
        self.prev_btn.callback = self.prev
        self.random_btn.callback = self.reroll
        self.next_btn.callback = self.next
        self.arabic_btn.callback = self.arabic
        self.copy_btn.callback = self.copy
        self.action_row = discord.ui.ActionRow(self.prev_btn, self.random_btn, self.next_btn,
                                               self.arabic_btn, self.copy_btn)
        self.heading_display = discord.ui.TextDisplay('')
        self.verse_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.verse_display,
            divider(),
            self.trans_row,
            self.listen_row,
            self.action_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self._update_controls()
        self._render()

    def _update_controls(self):
        self.prev_btn.disabled = m.ref_prev(self.s, self.a) is None
        self.next_btn.disabled = m.ref_next(self.s, self.a) is None
        for option in self.trans.options:
            option.default = option.value == self.edition

    def _render(self):
        name = m.SNAMES.get(self.s, str(self.s))
        text = self.arabic_text if self.showing_arabic else self.translation_text
        reference = _quran_reference(self.s, self.a, self.a, emoji=True)
        self.heading_display.content = f'# {name} ({reference})'
        self.verse_display.content = _quran_pages([(self.a, text or '')])[0]
        language = 'Arabic' if self.showing_arabic else f'Translation: {self.edition}'
        self.footer_display.content = (
            f'-# {language} • Random verse • Ayah {_number_emoji(self.a)} of {m.ayah_max(self.s)} • {FEEDBACK_NOTE}')

    async def _load_reference(self, interaction, reference):
        await interaction.response.defer()
        surah, ayah = reference
        _, text = await asyncio.to_thread(_rq_fetch, surah, ayah, self.edition)
        if not text:
            return await interaction.followup.send(add_note('That verse is unavailable right now.'), ephemeral=True)
        self.s, self.a = surah, ayah
        self.translation_text = text
        self.arabic_text = None
        self.showing_arabic = False
        self.arabic_btn.label = 'Arabic'
        self._update_controls()
        self._render()
        await interaction.edit_original_response(view=self)

    async def prev(self, interaction):
        reference = m.ref_prev(self.s, self.a)
        if not reference:
            return await interaction.response.send_message(add_note('Already at the first verse (Al-Fatihah 1:1).'),
                                                           ephemeral=True)
        await self._load_reference(interaction, reference)

    async def reroll(self, interaction):
        surah = random.randint(1, 114)
        reference = (surah, random.randint(1, m.ayah_max(surah)))
        await self._load_reference(interaction, reference)

    async def next(self, interaction):
        reference = m.ref_next(self.s, self.a)
        if not reference:
            return await interaction.response.send_message(add_note('Already at the last verse (An-Nas 114:6).'),
                                                           ephemeral=True)
        await self._load_reference(interaction, reference)

    async def arabic(self, interaction):
        if self.showing_arabic:
            self.showing_arabic = False
            self.arabic_text = None
            self.arabic_btn.label = 'Arabic'
            self._render()
            return await interaction.response.edit_message(view=self)
        await interaction.response.defer()
        verses = await asyncio.to_thread(fetch_quran_arabic_fast, self.s, self.a, self.a)
        if not verses:
            return await interaction.followup.send(add_note('Arabic is unavailable right now.'), ephemeral=True)
        self.arabic_text = verses[0][1]
        self.showing_arabic = True
        self.arabic_btn.label = 'Translation'
        self._render()
        await interaction.edit_original_response(view=self)

    async def copy(self, interaction):
        name = m.SNAMES.get(self.s, str(self.s))
        ref = _quran_reference(self.s, self.a, self.a)
        text = self.arabic_text if self.showing_arabic else self.translation_text
        payload = _copy_payload(f'{name} ({ref})', _quote_verses([(self.a, text)]))
        await interaction.response.send_message(payload, ephemeral=True)

    async def on_trans(self, interaction):
        edition = self.trans.values[0]
        await interaction.response.defer()
        _, text = await asyncio.to_thread(_rq_fetch, self.s, self.a, edition)
        if not text:
            for option in self.trans.options:
                option.default = option.value == self.edition
            await interaction.edit_original_response(view=self)
            return await interaction.followup.send(add_note('Translation is unavailable. Please try again.'),
                                                   ephemeral=True)
        self.edition = edition
        self.translation_text = text
        self.arabic_text = None
        self.showing_arabic = False
        self.arabic_btn.label = 'Arabic'
        self._update_controls()
        self._render()
        await interaction.edit_original_response(view=self)

    async def on_listen(self, interaction):
        name = self.listen.values[0]
        await interaction.response.defer()
        url = make_audio_url(name, self.s, self.a)
        data = await asyncio.to_thread(m.http_get, url, raw=True)
        surah_name = m.SNAMES.get(self.s, str(self.s))
        if data and len(data) > 100:
            embed = FeedbackEmbed(title=f'{m.e("mic")} {name}',
                                  description=f'Surah {surah_name} ({_quran_reference(self.s, self.a, self.a, emoji=True)})',
                                  colour=m.GOLD)
            embed.set_footer(text='EveryAyah.com')
            await interaction.followup.send(embed=embed,
                                            file=discord.File(io.BytesIO(data), f'{self.s:03d}{self.a:03d}.mp3'))
        else:
            await interaction.followup.send(add_note('Audio is unavailable right now.'), ephemeral=True)


# ═══════ SEARCH ═══════
_AR_RE = re.compile(r"[؀-ۿ]")
def search_quran_api(q):
    """Search the Quran via alquran.cloud. Arabic queries search the Arabic text, else English (Saheeh Intl)."""
    from urllib.parse import quote
    ed = "quran-simple" if _AR_RE.search(q) else "en.sahih"
    d = m.http_get(f"https://api.alquran.cloud/v1/search/{quote(q)}/all/{ed}")
    if not d or d.get("code") != 200: return None, 0
    items = []
    for mch in d.get("data", {}).get("matches", [])[:5]:
        sn, an = mch["surah"]["number"], mch["numberInSurah"]
        items.append((f"{mch['surah']['englishName']} ({sn}:{an}) — quran.com",
                      f"{mch['text'][:300]}\n[Open verse](https://quran.com/{sn}:{an})"))
    return items, d.get("data", {}).get("count", 0)

def search_hadith_api(q):
    """Search hadith via sunnah.com (through the jina.ai markdown reader). Returns (items, total)."""
    link_re = re.compile(r"\[([^\]]*)\]\((https://sunnah\.com/[^)]+)\)")
    def _clean(s):
        s = link_re.sub(r"\1", s)
        s = s.replace("\\_", "").replace("**", "").strip()
        while "__" in s: s = s.replace("__", "_")
        return s.strip("*_ \n")
    def _walk_up(seg):
        """English snippet = lines directly above the Arabic block."""
        lines = seg.split("\n"); idx = len(lines) - 1
        while idx >= 0 and (not lines[idx].strip() or _AR_RE.search(lines[idx])): idx -= 1
        chunk = []
        while idx >= 0:
            ln = lines[idx].strip()
            if _AR_RE.search(ln): break
            if not ln and chunk: break
            if ln: chunk.append(_clean(ln))
            if sum(len(c) for c in chunk) > 350: break
            idx -= 1
        return " ".join(reversed(chunk))[:350]
    try:
        from urllib.parse import quote
        req_url = "https://r.jina.ai/https://sunnah.com/search?q=" + quote(q)
        raw = m.http_get(req_url, raw=True)
        if not raw: return None, 0
        txt = raw.decode("utf-8", "replace")
    except Exception:
        return None, 0
    total = 0
    mt = re.search(r"Showing [\d,]+\s*-\s*[\d,]+\s*of\s*([\d,]+)", txt)
    if mt: total = int(mt.group(1).replace(",", ""))
    marker_re = re.compile(r"\*\*Reference\*\*:\[(?P<ref>[^\]]+)\]\((?P<url>https://sunnah\.com/[^)]+)\)|(?P<alt>Sunnah\.com reference:)")

    items = []
    for mk in marker_re.finditer(txt):
        if len(items) >= 5: break
        ref, url = mk.group("ref"), mk.group("url")
        if not ref:  # Bulugh-style result: take the nearest named collection link above instead
            up = txt[max(0, mk.start() - 4000):mk.start()]
            links = [ln for ln in link_re.findall(up) if ln[0].strip()]
            if not links: continue
            ref, url = links[-1]
            ref = ref.split(" - ")[0]  # drop Arabic book name from breadcrumb
        snippet = _walk_up(txt[:mk.start()])
        if snippet: items.append((ref.strip(), f"{snippet}\n[Read hadith]({url})"))
    return items, total

def search_embed(kind, q, items, total, note):
    emb = FeedbackEmbed(title=f"{kind} search results", colour=m.GOLD, timestamp=datetime.now(timezone.utc))
    emb.description = f"**Search query**\n`{q[:180]}`\n\n**Matches:** {total}"
    if items:
        for head, snip in items:
            emb.add_field(name=head[:256], value=snip[:600] or "—", inline=False)
    else:
        emb.add_field(name="No matches", value=f"Try different keywords for *{q[:180]}*.", inline=False)
    emb.set_footer(text=note)
    return emb

# ═══════ DHIKR ═══════
DHIKR_FILE = os.path.join(os.path.dirname(__file__), "dhikr.json")
_DHIKR = json.load(open(DHIKR_FILE)) if os.path.exists(DHIKR_FILE) else []

class DhikrView(discord.ui.LayoutView):
    """Sourced dhikr with its shuffle control contained in the V2 card."""
    def __init__(self, dhikr):
        super().__init__(timeout=120)
        self.dhikr = dhikr
        self.heading_display = discord.ui.TextDisplay('')
        self.arabic_display = discord.ui.TextDisplay('')
        self.transliteration_display = discord.ui.TextDisplay('')
        self.translation_display = discord.ui.TextDisplay('')
        self.virtue_display = discord.ui.TextDisplay('')
        self.source_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay(f'-# {FEEDBACK_NOTE}')
        self.shuffle_button = discord.ui.Button(
            label='Another dhikr', emoji=m.pe('shuffle') or '↝', style=discord.ButtonStyle.primary)
        self.shuffle_button.callback = self.on_next
        self.action_row = discord.ui.ActionRow(self.shuffle_button)
        self._render()
        self.container = discord.ui.Container(
            self.heading_display,
            self.arabic_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.transliteration_display,
            self.translation_display,
            self.virtue_display,
            self.source_display,
            divider(),
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self.add_item(self.action_row)

    def _render(self):
        count = f" (x{self.dhikr['count']})" if self.dhikr.get('count', 1) > 1 else ''
        name = discord.utils.escape_markdown(str(self.dhikr.get('name') or 'Dhikr'))[:180]
        self.heading_display.content = f"# {m.e('mosque')} {name}{count}"
        self.arabic_display.content = f"**Arabic**\n{str(self.dhikr.get('arabic') or '—')[:1024]}"
        self.transliteration_display.content = (
            f"**Transliteration**\n{str(self.dhikr.get('transliteration') or '—')[:1024]}")
        self.translation_display.content = f"**Translation**\n{str(self.dhikr.get('translation') or '—')[:1024]}"
        self.virtue_display.content = (
            f"**{m.e('sparkle')} Virtue**\n{str(self.dhikr.get('virtue') or 'No virtue listed.')[:1024]}")
        source = str(self.dhikr.get('source') or 'Source not listed')[:400]
        self.source_display.content = f'**Source:** {source}'

    async def on_next(self, interaction: discord.Interaction):
        if not _DHIKR:
            return await interaction.response.send_message('No dhikr available.', ephemeral=True)
        self.dhikr = random.choice(_DHIKR)
        self._render()
        await interaction.response.edit_message(view=self)

# ═══════ BOOKMARKS ═══════
class BookmarksView(discord.ui.LayoutView):
    """Bookmark navigator with its actions and optional video in one V2 card."""
    def __init__(self, user_id, author_id, current_idx=0, url_msg=None, attachment_name=None):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.author_id = author_id
        self.url_msg = url_msg  # separate plain-URL message used when a video file is unavailable
        self.attachment_name = attachment_name
        self.bms = m.db_bm_all(user_id)
        self.idx = current_idx
        self.total = len(self.bms)

        self.heading_display = discord.ui.TextDisplay('')
        self.title_display = discord.ui.TextDisplay('')
        self.source_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.prev_btn = discord.ui.Button(
            label='Previous', emoji=m.pe('previous') or '‹', style=discord.ButtonStyle.secondary)
        self.page_btn = discord.ui.Button(label='1/1', style=discord.ButtonStyle.primary, disabled=True)
        self.next_btn = discord.ui.Button(
            label='Next', emoji=m.pe('next') or '›', style=discord.ButtonStyle.secondary)
        self.search_btn = discord.ui.Button(
            label='Jump', emoji=m.pe('bmsearch'), style=discord.ButtonStyle.secondary)
        self.rm_btn = discord.ui.Button(
            label='Remove', emoji=m.pe('bmtrash'), style=discord.ButtonStyle.danger)
        self.prev_btn.callback = self.on_prev
        self.next_btn.callback = self.on_next
        self.search_btn.callback = self.on_search
        self.rm_btn.callback = self.on_remove
        self.navigation_row = discord.ui.ActionRow(
            self.prev_btn, self.page_btn, self.next_btn, self.search_btn, self.rm_btn)
        self._render()
        children = [self.heading_display]
        if attachment_name:
            children.append(discord.ui.File(f'attachment://{attachment_name}'))
        children.extend([
            self.title_display,
            self.source_display,
            divider(),
            self.footer_display,
        ])
        self.container = discord.ui.Container(*children, accent_colour=m.BLUE)
        self.add_item(self.container)
        self.add_item(self.navigation_row)

    def _current(self):
        return self.bms[self.idx] if self.bms and 0 <= self.idx < self.total else None

    def _render(self):
        b = self._current()
        self.page_btn.label = f'{self.idx + 1}/{self.total}' if b else '0/0'
        self.page_btn.disabled = True
        self.prev_btn.disabled = not b or self.idx == 0
        self.next_btn.disabled = not b or self.idx >= self.total - 1
        self.search_btn.disabled = not b
        self.rm_btn.disabled = not b
        if not b:
            self.heading_display.content = f"# {m.e('book')} Bookmarks"
            self.title_display.content = 'All saved reminders have been removed.'
            self.source_display.content = 'No source available.'
            self.footer_display.content = f'-# You can save another reminder with !reminder • {FEEDBACK_NOTE}'
            return
        title = discord.utils.escape_markdown(
            str(b.get('custom_title') or b.get('title') or 'Saved reminder'))[:500]
        channel = discord.utils.escape_markdown(str(b.get('channel') or 'Source'))[:100]
        self.heading_display.content = f"# {m.e('book')} Bookmark {self.idx + 1}/{self.total}"
        self.title_display.content = f'**{title}**'
        self.source_display.content = f"{m.e('play')} **Source:** [@{channel}]({b['url']})"
        self.footer_display.content = f'-# !bookmarks title Name | !bookmarks remove • {FEEDBACK_NOTE}'

    async def _update_url_msg(self, b):
        """Update the separate video-URL message so Discord re-embeds the new bookmark."""
        if self.url_msg:
            try:
                await self.url_msg.edit(content=m.koutube_url(b['url']))
            except Exception as ex:
                log.warning('bookmark url_msg edit fail: %s', str(ex)[:60])

    async def _show_current(self, interaction):
        self._render()
        b = self._current()
        await interaction.response.edit_message(view=self)
        if b:
            await self._update_url_msg(b)

    async def on_prev(self, i: discord.Interaction):
        if i.user.id != self.author_id:
            return await i.response.send_message('Not yours.', ephemeral=True)
        if self.idx > 0:
            self.idx -= 1
        await self._show_current(i)

    async def on_next(self, i: discord.Interaction):
        if i.user.id != self.author_id:
            return await i.response.send_message('Not yours.', ephemeral=True)
        if self.idx < self.total - 1:
            self.idx += 1
        await self._show_current(i)

    async def on_search(self, i: discord.Interaction):
        if i.user.id != self.author_id:
            return await i.response.send_message('Not yours.', ephemeral=True)
        self.bms = m.db_bm_all(self.user_id)
        self.total = len(self.bms)
        self.idx = min(self.idx, max(0, self.total - 1))
        self._render()
        if not self.bms:
            await i.response.edit_message(view=self)
            return
        opts = [discord.SelectOption(
            label=(b.get('custom_title') or b['title'])[:100], value=str(idx),
            description=f"@{b['channel']}"[:50]) for idx, b in enumerate(self.bms[:25])]

        class JumpSelect(discord.ui.Select):
            def __init__(s):
                super().__init__(placeholder=f'Jump to bookmark... ({len(opts)} total)', options=opts)
            async def callback(s, si: discord.Interaction):
                await si.response.defer()
                self.idx = int(s.values[0])
                self._render()
                b = self._current()
                await i.message.edit(view=self)
                if b:
                    await self._update_url_msg(b)
        v = discord.ui.LayoutView(timeout=120)
        jump_select = JumpSelect()
        container = discord.ui.Container(
            discord.ui.TextDisplay(f"# {m.e('search')} Jump to bookmark"),
            divider(),
            discord.ui.ActionRow(jump_select),
            discord.ui.TextDisplay(f'-# Choose a saved reminder • {FEEDBACK_NOTE}'),
            accent_colour=m.GOLD)
        v.add_item(container)
        await i.response.send_message(view=v, ephemeral=True)

    async def on_remove(self, i: discord.Interaction):
        if i.user.id != self.author_id:
            return await i.response.send_message('Not yours.', ephemeral=True)
        b = self._current()
        if not b:
            return await i.response.send_message('Nothing to remove.', ephemeral=True)
        m.db_bm_remove_by_id(self.user_id, b['id'])
        self.bms = m.db_bm_all(self.user_id)
        self.total = len(self.bms)
        if self.total == 0:
            self.idx = 0
            self._render()
            if self.url_msg:
                try:
                    await self.url_msg.edit(content='All bookmarks removed.')
                except Exception:
                    pass
            self.stop()
            return await i.response.edit_message(view=self)
        if self.idx >= self.total:
            self.idx = self.total - 1
        self._render()
        b = self._current()
        await i.response.edit_message(view=self)
        await self._update_url_msg(b)

from reminder import yt_dl

# ═══════ CONTACT ═══════
class ContactView(discord.ui.LayoutView):
    """Owner-side contact ticket with reply and close actions in a V2 card."""
    def __init__(self, user_id, user_name, message='', server='DM'):
        super().__init__(timeout=None)
        self.user_id = user_id
        self.user_name = user_name
        self.message = message
        self.server = server
        self.closed = False
        self.heading_display = discord.ui.TextDisplay('')
        self.details_display = discord.ui.TextDisplay('')
        self.message_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.reply_button = discord.ui.Button(
            label='Reply', emoji=m.pe('share') or '↗', style=discord.ButtonStyle.primary,
            custom_id='contact_reply')
        self.done_button = discord.ui.Button(
            label='Done / Close', emoji=m.e('check'), style=discord.ButtonStyle.secondary,
            custom_id='contact_done')
        self.reply_button.callback = self.on_reply
        self.done_button.callback = self.on_done
        self.action_row = discord.ui.ActionRow(self.reply_button, self.done_button)
        self._render()
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.details_display,
            self.message_display,
            divider(),
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self.add_item(self.action_row)

    def _render(self):
        name = discord.utils.escape_markdown(str(self.user_name))[:200]
        server = discord.utils.escape_markdown(str(self.server or 'DM'))[:150]
        body = discord.utils.escape_markdown(str(self.message or 'No message provided'))[:1900]
        quoted = '\n'.join(f'> {line}' if line else '>' for line in body.splitlines())
        self.heading_display.content = f"# {m.e('bell')} Contact ticket"
        self.details_display.content = f'**From:** {name}  •  **User ID:** `{self.user_id}`\n**Server:** {server}'
        self.message_display.content = f'**Message**\n{quoted}'
        self.footer_display.content = (
            f'-# Ticket open • Reply with the button or `!contact reply {self.user_id} <message>` • {FEEDBACK_NOTE}'
            if not self.closed else f'-# Ticket closed • {FEEDBACK_NOTE}')

    async def on_reply(self, i: discord.Interaction):
        bot = i.client
        uid = self.user_id

        class ReplyModal(discord.ui.Modal, title=f'Reply to {self.user_name}'):
            text = discord.ui.TextInput(label='Your reply', style=discord.TextStyle.paragraph, max_length=1900)
            async def on_submit(s, si: discord.Interaction):
                try:
                    user = bot.get_user(uid) or await bot.fetch_user(uid)
                    if user:
                        emb = FeedbackEmbed(
                            title=f"{m.e('mosque')} Reply from TazkirahBot Owner",
                            description=s.text.value, colour=m.GREEN)
                        await user.send(embed=emb, allowed_mentions=discord.AllowedMentions.none())
                        await si.response.send_message(f"{m.e('check')} Reply sent.", ephemeral=True)
                    else:
                        await si.response.send_message(f"{m.e('cross')} Cannot reach user.", ephemeral=True)
                except Exception as ex:
                    await si.response.send_message(f"{m.e('cross')} Failed: {ex}", ephemeral=True)
        await i.response.send_modal(ReplyModal())

    async def on_done(self, i: discord.Interaction):
        uid = self.user_id
        bot = i.client
        try:
            user = bot.get_user(uid) or await bot.fetch_user(uid)
            if user:
                await user.send(embed=FeedbackEmbed(
                    title=f"{m.e('check')} TazkirahBot Support",
                    description='Your message has been reviewed. Use !contact again if needed.\n\nJazakAllah Khair!',
                    colour=m.GREEN), allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            pass
        m.db_ticket_close(uid)
        self.closed = True
        self.reply_button.disabled = True
        self.done_button.disabled = True
        self._render()
        self.stop()
        await i.response.edit_message(view=self)


class ContactModal(discord.ui.Modal, title="Contact TazkirahBot Owner"):
    message = discord.ui.TextInput(label="Your Message", style=discord.TextStyle.paragraph, max_length=1900)

    async def on_submit(self, i: discord.Interaction):
        uid = i.user.id; cnt = m.db_ticket_count(uid)
        if cnt is not None and cnt >= 3:
            return await i.response.send_message(f"{m.e('cross')} Limit reached (3 messages). Wait for the owner to reply.", ephemeral=True)
        owner = i.client.get_user(m.OWNER_ID) or await i.client.fetch_user(m.OWNER_ID)
        if not owner: return await i.response.send_message(f"{m.e('cross')} Cannot reach owner.", ephemeral=True)
        try:
            view = ContactView(
                uid, str(i.user), self.message.value, i.guild.name if i.guild else 'DM')
            await owner.send(view=view, allowed_mentions=discord.AllowedMentions.none())
            m.db_ticket_inc(uid)
            remaining = max(0, 3 - (cnt or 0) - 1)
            await i.response.send_message(f"{m.e('check')} Message #{(cnt or 0) + 1}/3 sent! {remaining} remaining.", ephemeral=True)
        except Exception as ex:
            await i.response.send_message(f"{m.e('cross')} Failed: {ex}", ephemeral=True)

class OpenTicketView(discord.ui.LayoutView):
    """User-side support instructions with the ticket button inside the card."""
    def __init__(self):
        super().__init__(timeout=None)
        self.heading_display = discord.ui.TextDisplay(f"# {m.e('mosque')} Contact TazkirahBot Owner")
        self.intro_display = discord.ui.TextDisplay(
            '*Have a question, suggestion, or issue? Send a message directly to the bot owner.*')
        self.steps_display = discord.ui.TextDisplay(
            '**How it works**\n1. Click **Open Ticket** below\n2. Type your message\n3. The owner will reply to you in DMs')
        self.footer_display = discord.ui.TextDisplay(
            f'-# Your message is private • TazkirahBot Support • {FEEDBACK_NOTE}')
        self.open_button = discord.ui.Button(
            label='Open Ticket', emoji=m.pe('share') or '↗', style=discord.ButtonStyle.primary,
            custom_id='contact_open')
        self.open_button.callback = self.on_open
        self.action_row = discord.ui.ActionRow(self.open_button)
        self.container = discord.ui.Container(
            self.heading_display,
            self.intro_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.steps_display,
            divider(),
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self.add_item(self.action_row)

    async def on_open(self, interaction):
        await interaction.response.send_modal(ContactModal())


# ═══════ WELCOME ═══════
class WelcomeSetupView(discord.ui.LayoutView):
    """Persistent welcome guide with quick-start buttons inside its V2 card."""
    def __init__(self, guild_name='your server', inviter_mention=None, include_banner=False):
        super().__init__(timeout=None)
        self.guild_name = guild_name
        self.inviter_mention = inviter_mention
        self.heading_display = discord.ui.TextDisplay('')
        self.intro_display = discord.ui.TextDisplay('')
        self.quickstart_display = discord.ui.TextDisplay('')
        self.features_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.quran_button = discord.ui.Button(
            label='Quran', emoji=m.pe('quran'), style=discord.ButtonStyle.primary,
            custom_id='welcome_quran')
        self.tafsir_button = discord.ui.Button(
            label='Tafsir', emoji=m.pe('book'), style=discord.ButtonStyle.primary,
            custom_id='welcome_tafsir')
        self.reminder_button = discord.ui.Button(
            label='Reminder', emoji=m.pe('play'), style=discord.ButtonStyle.success,
            custom_id='welcome_reminder')
        self.dhikr_button = discord.ui.Button(
            label='Dhikr', emoji=m.pe('sparkle'), style=discord.ButtonStyle.success,
            custom_id='welcome_dhikr')
        self.admin_button = discord.ui.Button(
            label='Admin Setup', emoji=m.pe('crown'), style=discord.ButtonStyle.secondary,
            custom_id='welcome_admin')
        self.quran_button.callback = self.on_quran
        self.tafsir_button.callback = self.on_tafsir
        self.reminder_button.callback = self.on_reminder
        self.dhikr_button.callback = self.on_dhikr
        self.admin_button.callback = self.on_admin
        self.quickstart_row = discord.ui.ActionRow(
            self.quran_button, self.tafsir_button, self.reminder_button, self.dhikr_button)
        self.admin_row = discord.ui.ActionRow(self.admin_button)
        self._render()
        children = [
            self.heading_display,
            self.intro_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.quickstart_display,
            self.features_display,
        ]
        if include_banner:
            children.append(discord.ui.MediaGallery(
                discord.MediaGalleryItem('attachment://welcome.gif', description='TazkirahBot welcome banner')))
        children.extend([
            divider(),
            self.footer_display,
        ])
        self.container = discord.ui.Container(*children, accent_colour=m.GOLD)
        self.add_item(self.container)
        self.add_item(self.quickstart_row)
        self.add_item(self.admin_row)

    def _render(self):
        guild = discord.utils.escape_markdown(str(self.guild_name or 'your server'))[:150]
        self.heading_display.content = f'# {m.e("mosque")} Welcome to {m.BOT_NAME}!'
        greeting = f'\n> Welcome {self.inviter_mention}!' if self.inviter_mention else ''
        self.intro_display.content = (
            f'*Alhamdulillah — authentic Islamic reminders from Quran & Sunnah, now in **{guild}**.*'
            f'{greeting}')
        prefix = m.PREFIX
        self.quickstart_display.content = '\n'.join([
            '**Quick start**',
            f"{m.e('play')} `{prefix}reminder` — Islamic short video",
            f"{m.e('star')} `{prefix}hadith Bukhari 1` — authentic hadith",
            f"{m.e('quran')} `{prefix}quran 17:9` — Quran with audio",
            f"{m.e('book')} `{prefix}tafsir 2 255 en` — tafsir",
            f"{m.e('sparkle')} `{prefix}dhikr` — random dhikr",
            f"{m.e('chart')} `{prefix}stats` — bot statistics",
        ])
        self.features_display.content = '\n'.join([
            '**Features**',
            f"{m.e('mic')} 9 reciters + audio  •  {m.e('book')} 10 tafsir editions",
            f"{m.e('language')} 12 translations  •  {m.e('bmsave')} Bookmarks + titles",
            f"{m.e('clock')} Automated daily reminders, Quran & Hadith",
        ])
        self.footer_display.content = f'-# JazakAllah Khair for inviting me • {m.BOT_NAME} • {FEEDBACK_NOTE}'

    async def on_quran(self, interaction):
        await interaction.response.send_message(
            f"{m.e('quran')} `/quran 17 9` — Saheeh International.", ephemeral=True)

    async def on_tafsir(self, interaction):
        await interaction.response.send_message(
            f"{m.e('book')} `/tafsir 2 255 en` — Ibn Kathir English, with 10 editions.", ephemeral=True)

    async def on_reminder(self, interaction):
        await interaction.response.send_message(
            f"{m.e('mosque')} `!reminder` — watch a short reminder; use {m.e('bmsave')} to save it.",
            ephemeral=True)

    async def on_dhikr(self, interaction):
        await interaction.response.send_message(
            f"{m.e('sparkle')} `/dhikr` — read a sourced daily dhikr.", ephemeral=True)

    async def on_admin(self, interaction):
        if not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message(f"{m.e('cross')} Admins only.", ephemeral=True)
        await interaction.response.send_message(
            f"{m.e('crown')} **Admin:** `/dailychannel` `/quranchannel` `/hadithchannel`",
            ephemeral=True)


# ═══════ SETUP ALL COMMANDS ═══════
async def ack(ctx, label):
    return await ctx.send(embed=FeedbackEmbed(description=f"{m.e('clock')} **{label}** — please wait...", colour=m.TEAL))

def setup_commands(bot):
    OWN = commands.check(lambda c: c.author.id == m.OWNER_ID)
    OWN_S = app_commands.check(lambda i: i.user.id == m.OWNER_ID)

    # ─── FEEDBACK ───
    from feedback import FeedbackView, cooldown_message, review_available_at

    @bot.command(name="feedback")
    async def p_feedback(ctx, *, text=""):
        parts = text.strip().split(maxsplit=2)
        if parts and parts[0].lower() == 'owner':
            if not m.OWNER_ID or ctx.author.id != m.OWNER_ID:
                return await ctx.send("Only the bot owner can reply to feedback.", delete_after=10)
            if len(parts) < 3 or not parts[1].isdigit() or not parts[2].strip():
                return await ctx.send("Usage: `!feedback owner <user_id> <your message>` (preferably in the bot's DMs).")
            message = parts[2].strip()
            if len(message) > 1800:
                return await ctx.send("Your reply must be at most 1,800 characters.")
            try:
                user_id = int(parts[1])
                if not 1 <= user_id <= 2**63 - 1:
                    raise ValueError('Invalid user ID')
                user = bot.get_user(user_id) or await bot.fetch_user(user_id)
                emb = FeedbackEmbed(title="Reply from the bot developer", description=message, colour=m.GREEN,
                                    timestamp=datetime.now(timezone.utc))
                await user.send(embed=emb, allowed_mentions=discord.AllowedMentions.none())
            except (ValueError, discord.HTTPException):
                return await ctx.send("Could not DM that user. Check the user ID and their DM settings.")
            return await ctx.send(f"{m.e('check')} Your reply was sent in DM.")
        if text.strip():
            return await ctx.send("Use `!feedback` to open a review panel.")
        try:
            next_review = review_available_at(ctx.author.id)
        except sqlite3.Error:
            log.exception('Could not check feedback review cooldown')
            return await ctx.send(embed=FeedbackEmbed(title='Feedback temporarily unavailable',
                description='I could not check your review status right now. Please try again shortly.', colour=m.RED))
        if next_review is not None:
            return await ctx.send(embed=FeedbackEmbed(title='Review cooldown',
                description=cooldown_message(next_review), colour=m.GOLD),
                allowed_mentions=discord.AllowedMentions.none())
        view = FeedbackView(ctx.author.id)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── OWNER-ONLY SERVER INVENTORY ───
    @bot.command(name="servers")
    async def p_servers(ctx):
        if not m.OWNER_ID or ctx.author.id != m.OWNER_ID:
            return await ctx.send("This command is for the bot owner only.", delete_after=10)
        # Never publish server names or invite links in a shared channel.
        try:
            dm = await ctx.author.create_dm()
            await dm.send("Preparing your private server list and invite links…")
        except discord.HTTPException:
            return await ctx.send("I could not DM you. Please enable DMs and try again.", delete_after=15)
        if ctx.guild:
            await ctx.send("I'll send the server list to your DMs.", delete_after=15)
        lines = []
        for guild in sorted(bot.guilds, key=lambda g: g.name.casefold()):
            invite_url = None
            me = guild.me
            if me:
                for channel in guild.text_channels:
                    perms = channel.permissions_for(me)
                    if not (perms.view_channel and perms.create_instant_invite):
                        continue
                    try:
                        invite = await channel.create_invite(max_age=86400, max_uses=0, unique=True,
                                                             reason="Owner requested a server inventory")
                        invite_url = str(invite.url)
                        break
                    except (discord.Forbidden, discord.HTTPException):
                        continue
            name = discord.utils.escape_markdown(guild.name).replace("\n", " ")[:120]
            lines.append(f"• **{name}** (`{guild.id}`) — {invite_url or 'No invite permission'}")
        header = f"**Servers: {len(bot.guilds)}**\nInvites expire in 24 hours; unavailable if I lack permission.\n\n"
        chunks = []
        current = header
        for line in lines:
            if len(current) + len(line) + 1 > 1900:
                chunks.append(current)
                current = ""
            current += line + "\n"
        if current:
            chunks.append(current)
        try:
            if chunks:
                chunks[-1] = add_note(chunks[-1])
            for chunk in chunks:
                await dm.send(chunk, allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            log.exception("Could not DM server inventory to owner")

    # ─── ISLAMIC QUIZ ───
    from quiz import QuizSetup, load_banks as load_quiz_banks

    async def show_quiz(user_id, send):
        try:
            banks = await asyncio.to_thread(load_quiz_banks)
        except Exception:
            log.exception('Could not load quiz settings')
            return await send(add_note('The quiz service is unavailable right now. Please try again later.'))
        view = QuizSetup(user_id, banks)
        await send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="quiz")
    async def p_quiz(ctx):
        async with ctx.typing():
            await show_quiz(ctx.author.id, ctx.send)

    @bot.tree.command(name="quiz", description="Play an Islamic quiz")
    @m.USER_APP
    @m.DM_CTX
    async def s_quiz(i: discord.Interaction):
        await i.response.defer()
        await show_quiz(i.user.id, i.followup.send)

    # ─── QURAN VIDEO MAKER ───
    from video_maker import VideoMaker

    @bot.command(name="video")
    async def p_video(ctx):
        view = VideoMaker(ctx.author.id)
        await ctx.send(view=view)

    @bot.tree.command(name="video", description="Create a Quran recitation video")
    @m.USER_APP
    @m.DM_CTX
    async def s_video(i: discord.Interaction):
        view = VideoMaker(i.user.id)
        await i.response.send_message(view=view)

    # ─── MUSHAF PAGE SCANS ───
    from mushaf_reader import MushafReader, load_editions, fetch_page as fetch_mushaf_page, page_file as mushaf_page_file

    async def show_mushaf(user_id, send):
        try:
            editions = await asyncio.to_thread(load_editions)
            view = MushafReader(user_id, editions)
            data = await asyncio.to_thread(fetch_mushaf_page, view.edition, 1)
        except Exception:
            log.exception('Unable to open Mushaf reader')
            return await send(add_note('The Mushaf library is unavailable right now. Please try again later.'))
        await send(view=view, file=mushaf_page_file(data),
                   allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="mushaf")
    async def p_mushaf(ctx):
        async with ctx.typing():
            await show_mushaf(ctx.author.id, ctx.send)

    @bot.tree.command(name="mushaf", description="Read a Mushaf page by edition and page number")
    @m.USER_APP
    @m.DM_CTX
    async def s_mushaf(i: discord.Interaction):
        await i.response.defer()
        await show_mushaf(i.user.id, i.followup.send)

    # ─── BOOK SCANS ───
    from book_reader import BookReader, load_library, load_book, fetch_scan, scan_file

    async def show_book_reader(user_id, send):
        try:
            books = await asyncio.to_thread(load_library)
            if not books:
                return await send(add_note("The book library is empty or unavailable. Please try again later."))
            book = await asyncio.to_thread(load_book, books[0]['n'])
            view = BookReader(user_id, books, book)
            data = await asyncio.to_thread(fetch_scan, view.current_file, 1)
            await send(view=view, file=scan_file(data),
                       allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            log.exception('Unable to open Know Your Creed reader')
            await send(add_note("The book library is unavailable right now. Please try again later."))

    @bot.command(name="book")
    async def p_book(ctx):
        async with ctx.typing():
            await show_book_reader(ctx.author.id, ctx.send)

    @bot.tree.command(name="book", description="Browse book scans and open a page")
    @m.USER_APP
    @m.DM_CTX
    async def s_book(i: discord.Interaction):
        await i.response.defer()
        await show_book_reader(i.user.id, i.followup.send)

    # ─── FATWA: search existing English fatwas, not generated advice ───
    from fatwa import FatwaView, lookup as lookup_fatwa

    async def fatwa_result(query, user_id, send):
        query = query.strip()
        if not query or len(query) > 300:
            return await send(add_note("Please provide a question of 1–300 characters. Example: `!fatwa conditions of Islam`."))
        try:
            results = await lookup_fatwa(query)
        except Exception:
            log.exception("al-fatawa search failed")
            return await send(add_note("The al-fatawa search service is unavailable right now. Please try again later."))
        if not results:
            return await send(add_note("No related English fatwas found. Try different keywords."))
        view = FatwaView(results, user_id)
        await send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.command(name="fatwa")
    async def p_fatwa(ctx, *, question=""):
        if not question.strip():
            return await ctx.send("Usage: `!fatwa <your question>`")
        async with ctx.typing():
            await fatwa_result(question, ctx.author.id, ctx.send)

    @bot.tree.command(name="fatwa", description="Search English fatwas from al-fatawa.com")
    @app_commands.describe(question="Your question or keywords")
    @m.USER_APP
    @m.DM_CTX
    async def s_fatwa(i: discord.Interaction, question: str):
        await i.response.defer()
        await fatwa_result(question, i.user.id, i.followup.send)

    # ─── HADITH ───
    @bot.command(name="hadith", aliases=["hd"])
    async def p_had(ctx, *, q=""):
        p = q.strip().split()
        number = _hadith_number_token(p[1]) if len(p) > 1 else None
        if len(p) < 2 or number is None or p[0].lower() not in HMAP:
            return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('star')} Hadith", description="`!hadith Bukhari 1` or `!hadith Muslim 8a`", colour=m.GOLD)
                .add_field(name=f"{m.e('book')} Collections", value=", ".join(k.title() for k in HMAP)))
        a = await ack(ctx, f"Fetching Hadith {p[0].title()} #{p[1]}...")
        d = await asyncio.to_thread(fetch_hadith, p[0], number)
        try: await a.delete()
        except: pass
        if not d: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        view = HadithLayout(p[0].lower(), number, d)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="hadith", description="Get a hadith by collection and number")
    @m.USER_APP
    @m.DM_CTX
    @app_commands.describe(collection="Hadith collection", number="Hadith number, e.g. 1 or 8a")
    @app_commands.choices(collection=[app_commands.Choice(name=SUNNAH_TITLES.get(k, k.title()), value=k) for k in HMAP])
    async def s_had(i: discord.Interaction, collection: app_commands.Choice[str], number: str):
        token = _hadith_number_token(number)
        if token is None:
            return await i.response.send_message(embed=FeedbackEmbed(title=f"{m.e('cross')} Invalid", description="Use a hadith number like `1` or `8a`.", colour=m.RED), ephemeral=True)
        await i.response.defer()
        d = await asyncio.to_thread(fetch_hadith, collection.value, token)
        if not d: return await i.followup.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        view = HadithLayout(collection.value, token, d)
        await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── QURAN ───
    @bot.command(name="quran", aliases=["q"])
    async def p_qr(ctx, *, q=""):
        s, st, en = parse_qref(q)
        if not s: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('quran')} Quran", description="`!quran 17:9` or `17:9-12`", colour=m.TEAL))
        a = await ack(ctx, f"Loading Surah {m.SNAMES.get(s, str(s))}...")
        ed = "Saheeh International"; verses = await asyncio.to_thread(fetch_quran, s, st, en, TRANSLATIONS[ed])
        try: await a.delete()
        except: pass
        if not verses: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        view = QuranLayout(s, st, en, ed, verses)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="quran", description="Read Quran verses with translation, audio and copy")
    @m.USER_APP
    @m.DM_CTX
    @app_commands.describe(surah="Surah number (1-114)", verse="Verse e.g. 9 or range 9-12")
    async def s_qr(i: discord.Interaction, surah: int, verse: str):
        await i.response.defer()
        s, st, en = parse_qref(f"{surah}:{verse}")
        if not s: return await i.followup.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Invalid", description="Use `17:9` or `17:9-12`", colour=m.RED))
        ed = "Saheeh International"; verses = await asyncio.to_thread(fetch_quran, s, st, en, TRANSLATIONS[ed])
        if not verses: return await i.followup.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        view = QuranLayout(s, st, en, ed, verses)
        await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── TAFSIR ───
    def prefix_tafsir_value(value):
        normalized = re.sub(r'[_-]+', ' ', value.casefold()).strip()
        if normalized in {'en', 'eng', 'english', 'ibn kathir', 'ibn kathir english'}:
            return 'en.ibnkathir'
        if 'ibn kathir' in normalized and 'arabic' in normalized:
            return 'ar.ibnkathir'
        for key, edition_value in TAFSIR_AR_CLOUD.items():
            if key.casefold() in normalized or edition_value.casefold() in value.casefold():
                return edition_value
        for edition_value, name in TAFSIR_EN_VALUES.items():
            if name.casefold() in normalized:
                return edition_value
        if 'ibn' in normalized or 'kathir' in normalized:
            return 'en.ibnkathir'
        return 'ar.muyassar'

    @bot.command(name="tafsir")
    async def p_taf(ctx, *, q=""):
        parts = q.strip().split()
        if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
            options = ', '.join(label for label, _ in TAFSIR_OPTIONS)
            return await ctx.send(embed=FeedbackEmbed(
                description=f"# Tafsir reader\n\nUse `!tafsir 2 255` or add an edition name.\n\nAvailable editions: {options}",
                colour=m.GOLD))
        surah, ayah = int(parts[0]), int(parts[1])
        if not (1 <= surah <= 114 and 1 <= ayah <= m.ayah_max(surah)):
            return await ctx.send(add_note('Please use a valid surah and ayah number.'))
        edition_value = prefix_tafsir_value(' '.join(parts[2:])) if len(parts) > 2 else 'ar.muyassar'
        selected_label = next(label for label, value in TAFSIR_OPTIONS if value == edition_value)
        status = await ack(ctx, f"Fetching {selected_label} for {m.SNAMES.get(surah, surah)} {surah}:{ayah}...")
        result = await asyncio.to_thread(fetch_tafsir_edition, surah, ayah, edition_value)
        try:
            await status.delete()
        except Exception:
            pass
        if not result:
            return await ctx.send(add_note('That tafsir edition is unavailable for this ayah.'))
        name, lang, text = result
        view = TafsirView(surah, ayah, name, lang, _split_tafsir_text(text), edition_value)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="tafsir", description="Read and compare tafsir for a Quran verse")
    @m.USER_APP
    @m.DM_CTX
    @app_commands.describe(surah="Surah number (1-114)", ayah="Ayah number", edition="Tafsir edition")
    @app_commands.choices(edition=[app_commands.Choice(name=label, value=value)
                                  for label, value in TAFSIR_OPTIONS])
    async def s_taf(i: discord.Interaction, surah: int, ayah: int,
                    edition: app_commands.Choice[str] = None):
        await i.response.defer()
        if not (1 <= surah <= 114 and 1 <= ayah <= m.ayah_max(surah)):
            return await i.followup.send(add_note('Please use a valid surah and ayah number.'), ephemeral=True)
        edition_value = edition.value if edition else 'ar.muyassar'
        result = await asyncio.to_thread(fetch_tafsir_edition, surah, ayah, edition_value)
        if not result:
            return await i.followup.send(add_note('That tafsir edition is unavailable for this ayah.'), ephemeral=True)
        name, lang, text = result
        view = TafsirView(surah, ayah, name, lang, _split_tafsir_text(text), edition_value)
        await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── DHIKR ───
    @bot.command(name="dhikr", aliases=["dz", "azkar", "dhikir"])
    async def p_dkr(ctx):
        if not _DHIKR: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Error", description="Dhikr database not found.", colour=m.RED))
        d = random.choice(_DHIKR)
        await ctx.send(view=DhikrView(d), allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="dhikr", description="Read a sourced random dhikr")
    @m.USER_APP
    @m.DM_CTX
    async def s_dkr(i: discord.Interaction):
        await i.response.defer()
        if not _DHIKR: return await i.followup.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Error", description="Dhikr database not found.", colour=m.RED))
        d = random.choice(_DHIKR)
        await i.followup.send(view=DhikrView(d), allowed_mentions=discord.AllowedMentions.none())

    # ─── RANDOM HADITH ───
    @bot.command(name="rhadith", aliases=["rh"])
    async def p_rhad(ctx):
        status = await ack(ctx, 'Finding a hadith...')
        data = await asyncio.to_thread(fetch_rhadith)
        try:
            await status.delete()
        except Exception:
            pass
        if not data:
            return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Error",
                                                        description='Could not fetch a hadith. Try again.',
                                                        colour=m.RED))
        view = RHadithView(data)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="rhadith", description="Random hadith from Bukhari or Riyad as-Salihin")
    @m.USER_APP
    @m.DM_CTX
    async def s_rhad(i: discord.Interaction):
        await i.response.defer()
        data = await asyncio.to_thread(fetch_rhadith)
        if not data:
            return await i.followup.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Error",
                                                              description='Could not fetch a hadith. Try again.',
                                                              colour=m.RED))
        view = RHadithView(data)
        await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── RANDOM QURAN ───
    @bot.command(name="rquran", aliases=["rq"])
    async def p_rq(ctx):
        status = await ack(ctx, 'Finding a verse...')
        surah = random.randint(1, 114)
        ayah = random.randint(1, m.ayah_max(surah))
        edition = m.DEFAULT_TRANSLATION
        _, text = await asyncio.to_thread(_rq_fetch, surah, ayah, edition)
        try:
            await status.delete()
        except Exception:
            pass
        view = RandomQuranView(surah, ayah, edition, text)
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="rquran", description="Explore a random Quranic verse with audio and navigation")
    @m.USER_APP
    @m.DM_CTX
    async def s_rq(i: discord.Interaction):
        await i.response.defer()
        surah = random.randint(1, 114)
        ayah = random.randint(1, m.ayah_max(surah))
        edition = m.DEFAULT_TRANSLATION
        _, text = await asyncio.to_thread(_rq_fetch, surah, ayah, edition)
        view = RandomQuranView(surah, ayah, edition, text)
        await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    # ─── SEARCH ───
    @bot.command(name="search", aliases=["find", "se"])
    async def p_search(ctx, *, q=""):
        p = q.strip().split(None, 1)
        if not p: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Usage",
            description="`!search quran <text>` or `!search hadith <text>`\nExample: `!search hadith Arsh`", colour=m.RED))
        kind = "quran"
        if p[0].lower() in ("hadith", "h", "hadis"):
            kind = "hadith"; query = p[1].strip() if len(p) > 1 else ""
        else:
            if p[0].lower() in ("quran", "q"): query = p[1].strip() if len(p) > 1 else ""
            else: query = q.strip()
        if not query: return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Usage",
            description=f"Missing search text. Example: `!search {kind} Arsh`", colour=m.RED))
        a = await ack(ctx, f"Searching {kind} for “{query}”...")
        if kind == "quran":
            items, total = await asyncio.get_event_loop().run_in_executor(None, search_quran_api, query)
            emb = search_embed("Quran", query, items, total, "alquran.cloud")
        else:
            items, total = await asyncio.get_event_loop().run_in_executor(None, search_hadith_api, query)
            emb = search_embed("Hadith", query, items, total, "sunnah.com")
        try: await a.delete()
        except: pass
        await ctx.send(embed=emb)

    @bot.tree.command(name="search", description="Search Quran or hadith (e.g. /search Quran Arsh)")
    @app_commands.describe(source="What to search", query="Search text, e.g. Arsh")
    @app_commands.choices(source=[app_commands.Choice(name="Quran", value="quran"),
                                  app_commands.Choice(name="Hadith", value="hadith")])
    @m.USER_APP
    @m.DM_CTX
    async def s_search(i: discord.Interaction, source: app_commands.Choice[str], query: str):
        await i.response.defer()
        if source.value == "quran":
            items, total = await asyncio.get_event_loop().run_in_executor(None, search_quran_api, query)
            emb = search_embed("Quran", query, items, total, "alquran.cloud")
        else:
            items, total = await asyncio.get_event_loop().run_in_executor(None, search_hadith_api, query)
            emb = search_embed("Hadith", query, items, total, "sunnah.com")
        await i.followup.send(embed=emb)

    # ─── BOOKMARKS ───
    @bot.command(name="bookmarks", aliases=["bm", "saved"])
    async def p_bm(ctx, *, q=""):
        bms = m.db_bm_all(ctx.author.id)
        if not bms: return await ctx.send(embed=FeedbackEmbed(title="Your bookmarks", description=f"No reminders saved yet.\nUse `!reminder` and click {m.e('bmsave')} to save one.", colour=m.BLUE))
        q = q.strip()
        if q:
            last = bms[-1]
            if q.lower() in ["remove", "delete", "del", "rm"]:
                m.db_bm_remove_by_id(ctx.author.id, last["id"])
                return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Removed", description=f"**{(last.get('custom_title') or last['title'])[:100]}**", colour=m.RED))
            if q.lower().startswith(("title ", "name ", "rename ")):
                new_title = q.split(" ", 1)[1].strip()[:100]
                m.db_bm_rename(ctx.author.id, last["id"], new_title)
                return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('check')} Renamed", description=f"**{new_title}**", colour=m.GREEN))
        a = await ack(ctx, "Loading bookmarks...")
        b = bms[0]; fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, b["vid"])
        try: await a.delete()
        except: pass
        if fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000:
            filename = f"bm_{b['vid']}.mp4"
            view = BookmarksView(ctx.author.id, ctx.author.id, 0, attachment_name=filename)
            await ctx.send(view=view, file=discord.File(fp, filename),
                           allowed_mentions=discord.AllowedMentions.none())
        else:
            # Keep the raw URL on its own message so Discord can auto-embed the video.
            url_msg = await ctx.send(content=m.koutube_url(b["url"]))
            view = BookmarksView(ctx.author.id, ctx.author.id, 0, url_msg=url_msg)
            await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())
        try:
            if fp and os.path.exists(fp): os.remove(fp)
        except: pass
    

    @bot.tree.command(name="bookmarks", description="Browse your saved reminders")
    @m.USER_APP
    @m.DM_CTX
    async def s_bm(i: discord.Interaction):
        await i.response.defer()
        bms = m.db_bm_all(i.user.id)
        if not bms: return await i.followup.send(embed=FeedbackEmbed(title="Your bookmarks", description=f"No reminders saved yet.\nUse `/reminder` and click {m.e('bmsave')} to save one.", colour=m.BLUE))
        b = bms[0]; fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, b["vid"])
        if fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000:
            filename = f"bm_{b['vid']}.mp4"
            view = BookmarksView(i.user.id, i.user.id, 0, attachment_name=filename)
            await i.followup.send(view=view, file=discord.File(fp, filename),
                                  allowed_mentions=discord.AllowedMentions.none())
        else:
            url_msg = await i.followup.send(content=m.koutube_url(b["url"]))
            view = BookmarksView(i.user.id, i.user.id, 0, url_msg=url_msg)
            await i.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())
        try:
            if fp and os.path.exists(fp): os.remove(fp)
        except: pass
    

    # ─── CONTACT ───
    @bot.command(name="contact", aliases=["support", "report"])
    async def p_contact(ctx, *, q=""):
        if ctx.author.id == m.OWNER_ID and q.lower().startswith("reply "):
            parts = q.split(" ", 2)
            if len(parts) >= 3:
                try:
                    uid = int(parts[1]); msg_text = parts[2]
                    user = bot.get_user(uid) or await bot.fetch_user(uid)
                    if user:
                        emb = FeedbackEmbed(title=f"{m.e('mosque')} Reply from TazkirahBot Owner", description=msg_text, colour=m.GREEN)
                        await user.send(embed=emb)
                        await ctx.send(embed=FeedbackEmbed(title=f"{m.e('check')} Reply Sent", description=f"To: {user}\n```{msg_text[:500]}```", colour=m.GREEN))
                    else: await ctx.send(f"{m.e('cross')} User not found.")
                except Exception as ex: await ctx.send(f"{m.e('cross')} Failed: {ex}")
            else: await ctx.send(embed=FeedbackEmbed(title="Owner Reply", description="`!contact reply <user_id> <message>`", colour=m.BLUE))
            return
        if not m.db_ticket_open(ctx.author.id):
            return await ctx.reply(f"{m.e('cross')} You already have an open ticket. Wait for the owner to reply.", delete_after=10)
        try:
            await ctx.author.send(
                view=OpenTicketView(), allowed_mentions=discord.AllowedMentions.none())
            await ctx.reply(f"{m.e('check')} Check your DMs! I have sent you the contact panel.", delete_after=10)
        except discord.Forbidden:
            m.db_ticket_close(ctx.author.id)
            await ctx.reply(f"{m.e('cross')} I cannot DM you. Enable DMs and try again.", delete_after=15)

    # ─── CHANNELS ───
    @bot.command(name="channels")
    async def p_ch(ctx):
        chs = m.db_chs()
        emb = FeedbackEmbed(title=f"{m.e('star')} YouTube Channels", colour=m.GOLD)
        half = (len(chs) + 1) // 2
        emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[:half]), inline=True)
        if half < len(chs): emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[half:]), inline=True)
        emb.set_footer(text=f"{len(chs)} channels"); await ctx.send(embed=emb)

    @bot.command(name="chadd")
    @OWN
    async def p_ca(ctx, *, h=""):
        if not h or not h.strip(): return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Usage", description="`!chadd @channel_handle`", colour=m.RED))
        h2 = h.strip().lstrip("@"); m.db_add(h2)
        await ctx.send(embed=FeedbackEmbed(title=f"{m.e('check')} Added", description=f"**@{h2}**", colour=m.GREEN))

    @bot.command(name="chremove")
    @OWN
    async def p_cr(ctx, *, h=""):
        if not h or not h.strip(): return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Usage", description="`!chremove @channel_handle`", colour=m.RED))
        h2 = h.strip().lstrip("@"); m.db_rm(h2)
        await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Removed", description=f"**@{h2}**", colour=m.RED))

    @bot.tree.command(name="channels", description="View tracked reminder channels")
    @m.USER_APP
    @m.DM_CTX
    async def s_ch(i: discord.Interaction):
        chs = m.db_chs()
        emb = FeedbackEmbed(title=f"{m.e('star')} YouTube Channels", colour=m.GOLD)
        half = (len(chs) + 1) // 2
        emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[:half]), inline=True)
        if half < len(chs): emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[half:]), inline=True)
        emb.set_footer(text=f"{len(chs)} channels"); await i.response.send_message(embed=emb)

    @bot.tree.command(name="chadd", description="Add a YouTube channel (owner only)")
    @m.GUILD_CTX
    @app_commands.describe(handle="YouTube @handle")
    @app_commands.default_permissions(administrator=True)
    @OWN_S
    async def s_ca(i: discord.Interaction, handle: str): h = handle.strip().lstrip("@"); m.db_add(h); await i.response.send_message(embed=FeedbackEmbed(title=f"{m.e('check')} Added", description=f"**@{h}**", colour=m.GREEN))

    @bot.tree.command(name="chremove", description="Remove a YouTube channel (owner only)")
    @m.GUILD_CTX
    @app_commands.describe(handle="YouTube @handle")
    @app_commands.default_permissions(administrator=True)
    @OWN_S
    async def s_cr(i: discord.Interaction, handle: str): h = handle.strip().lstrip("@"); m.db_rm(h); await i.response.send_message(embed=FeedbackEmbed(title=f"{m.e('cross')} Removed", description=f"**@{h}**", colour=m.RED))

    # ─── DAILY CHANNELS (per-server config) ───
    # Keys are stored as "<kind>_channel:<guild_id>" so every server has its own daily settings.
    _DAILY_KINDS = [
        # cmd_name, alias, title, config key prefix, hour (UTC), emoji key
        ("dailychannel", ["daily"], "Daily Reminder", "daily_channel", m.REM_HOUR, "clock"),
        ("quranchannel", None, "Daily Quran", "quran_channel", m.QURAN_HOUR, "quran"),
        ("hadithchannel", None, "Daily Hadith", "hadith_channel", m.HADITH_HOUR, "book"),
    ]

    from daily_schedule import parse_input, parse_time, due, default_time

    def _daily_embed(guild, title, hour, ek, q, kind):
        channel_key = f"{kind}:{guild.id}"
        time_key = f"{kind}_time:{guild.id}"
        try:
            channel_id, selected_time, off = parse_input(q)
        except ValueError as ex:
            return FeedbackEmbed(title=f"{m.e('cross')} Usage", description=f"{ex}\nUse `#channel 13:30`, `time 13:30`, or `off` (UTC).", colour=m.RED)
        if off:
            m.db_cfg_del(channel_key)
            return FeedbackEmbed(title=f"{m.e('cross')} {title} Disabled", description="The time is kept for next time you enable it.", colour=m.RED)
        if channel_id is not None:
            ch = guild.get_channel(channel_id)
            if not isinstance(ch, discord.TextChannel):
                return FeedbackEmbed(title=f"{m.e('cross')} Invalid channel", description="Choose a text channel in this server.", colour=m.RED)
            m.db_cfg_set(channel_key, channel_id)
        if selected_time is not None:
            m.db_cfg_set(time_key, selected_time)
        ch_id = m.db_cfg_get(channel_key)
        ts = m.db_cfg_get(time_key) or default_time(hour)
        channel_text = f"<#{ch_id}>" if ch_id else "Not set — provide a channel mention."
        marker = m.e(ek) if ek else ''
        return FeedbackEmbed(title=f"{marker} {title}", description=f"**Channel**  {channel_text}\n**Daily time**  {ts} UTC\n\nChange with `#channel 13:30` or `time 13:30`.", colour=m.GREEN if channel_id or selected_time else m.BLUE)

    def _mk_daily_prefix(name, aliases, title, kind, hour, ek):
        @bot.command(name=name, aliases=aliases or [])
        async def _dc(ctx, *, q=""):
            if not ctx.guild:
                return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Server Only", description="Daily channels are per-server. Run this in a server.", colour=m.RED))
            if not ctx.author.guild_permissions.administrator:
                return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('cross')} Admins Only", description="You need the **Administrator** permission for this command.", colour=m.RED))
            await ctx.send(embed=_daily_embed(ctx.guild, title, hour, ek, q, kind))

    def _mk_daily_slash(name, aliases, title, kind, hour, ek):
        @bot.tree.command(name=name, description=f"Set the {title.lower()} channel and UTC time (Admin)")
        @app_commands.describe(channel="Channel mention, or off; leave empty to keep current", time="24-hour UTC time, for example 13:30")
        @m.GUILD_CTX
        @m.ADMIN_S
        async def _sdc(i: discord.Interaction, channel: str = None, time: str = None):
            if not i.guild or not i.user.guild_permissions.administrator:
                return await i.response.send_message(add_note("This command is for server administrators only."), ephemeral=True)
            if channel and channel.strip().lower() in ('off', 'none', 'disable', 'stop') and time:
                return await i.response.send_message(add_note("Use `off` without a time."), ephemeral=True)
            query = ' '.join(x for x in (channel, time) if x)
            await i.response.send_message(embed=_daily_embed(i.guild, title, hour, ek, query, kind))

    for _name, _al, _title, _kind, _hour, _ekey in _DAILY_KINDS:
        _ek = m.e("quran") if _ekey is None else _ekey
        _mk_daily_prefix(_name, _al, _title, _kind, _hour, _ek)
        _mk_daily_slash(_name, _al, _title, _kind, _hour, _ek)

    # ─── DAILY TASKS (per-server) ───
    async def _migrate_daily_cfg():
        """One-time migration: move legacy global daily_channel keys to per-guild keys."""
        await bot.wait_until_ready()
        for ck, lk in [("daily_channel", "daily_last"), ("quran_channel", "quran_last"), ("hadith_channel", "hadith_last")]:
            ch_id = m.db_cfg_get(ck)
            if not ch_id: continue
            try:
                ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
                gid = ch.guild.id if ch and getattr(ch, "guild", None) else None
                if gid:
                    if not m.db_cfg_get(f"{ck}:{gid}"):
                        m.db_cfg_set(f"{ck}:{gid}", ch_id)
                        last = m.db_cfg_get(lk)
                        if last: m.db_cfg_set(f"{lk}:{gid}", last)
                    m.db_cfg_del(ck); m.db_cfg_del(lk)
                    log.info("migrated %s -> guild %s (channel %s)", ck, gid, ch_id)
            except Exception as ex:
                log.warning("migrate %s failed: %s", ck, ex)

    @tasks.loop(minutes=1)
    async def daily_loop():
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")
        cfgs = m.db_cfg_all("daily_channel:")
        if not cfgs: return
        targets = []
        for key, ch_id in cfgs.items():
            gid = key.split(":", 1)[1]
            ts = m.db_cfg_get(f"daily_channel_time:{gid}") or default_time(m.REM_HOUR)
            try:
                if not due(now, ts, m.db_cfg_get(f"daily_last:{gid}")): continue
            except ValueError:
                log.error("Invalid daily reminder time for guild %s: %s", gid, ts); continue
            try:
                ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
                if not ch:
                    m.db_cfg_del(f"daily_channel:{gid}"); continue
                targets.append((gid, ch))
            except Exception as ex:
                log.error("daily resolve %s: %s", ch_id, ex)
        if not targets: return
        from reminder import fetch_video, yt_dl
        try:
            v = await fetch_video()
        except Exception:
            log.exception("daily reminder fetch failed; will retry next minute")
            return
        emb = FeedbackEmbed(title="Daily Islamic Reminder", description=v["title"], colour=m.GOLD, timestamp=now)
        emb.add_field(name=f"{m.e('play')} Source", value=f"[@{v['channel']}]({v['url']})")
        try:
            fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, v["vid"])
        except Exception:
            log.exception("daily reminder download failed; using link fallback")
            fp = None
        ok_file = fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000
        for gid, ch in targets:
            try:
                if ok_file:
                    await ch.send(embed=emb, file=discord.File(fp, "daily_reminder.mp4"))
                    m.db_video_sent()
                else:
                    # Separate URL (auto video embed) from the info embed
                    await ch.send(content=m.koutube_url(v["url"]))
                    m.db_video_sent()
                    await ch.send(embed=emb)
                m.db_cfg_set(f"daily_last:{gid}", today)
                log.info("daily reminder sent to %s (guild %s)", ch.id, gid)
            except Exception as ex: log.error("daily task guild %s: %s", gid, ex)
        try:
            if fp and os.path.exists(fp): os.remove(fp)
        except: pass

    @tasks.loop(minutes=1)
    async def quran_loop():
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")
        for key, ch_id in m.db_cfg_all("quran_channel:").items():
            gid = key.split(":", 1)[1]
            ts = m.db_cfg_get(f"quran_channel_time:{gid}") or default_time(m.QURAN_HOUR)
            try:
                if not due(now, ts, m.db_cfg_get(f"quran_last:{gid}")): continue
            except ValueError:
                log.error("Invalid daily Quran time for guild %s: %s", gid, ts); continue
            try:
                ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
                if not ch:
                    m.db_cfg_del(f"quran_channel:{gid}"); continue
                s = random.randint(1, 114); a = random.randint(1, m.ayah_max(s))
                verses = await asyncio.to_thread(fetch_quran, s, a, a, "en.sahih")
                if not verses: continue
                sn = m.SNAMES.get(s, str(s))
                emb = FeedbackEmbed(title=f"{m.e('quran')} Daily Quran — {sn} ({s}:{a})", description=f"**{a}.** {verses[0][1]}"[:4096], colour=m.TEAL, timestamp=now)
                emb.set_footer(text="TazkirahBot • Daily Quran • Saheeh International")
                await ch.send(embed=emb)
                m.db_cfg_set(f"quran_last:{gid}", today)
            except Exception as ex: log.error("quran task guild %s: %s", gid, ex)

    @tasks.loop(minutes=1)
    async def hadith_loop():
        now = datetime.now(timezone.utc)
        today = now.strftime("%Y-%m-%d")
        for key, ch_id in m.db_cfg_all("hadith_channel:").items():
            gid = key.split(":", 1)[1]
            ts = m.db_cfg_get(f"hadith_channel_time:{gid}") or default_time(m.HADITH_HOUR)
            try:
                if not due(now, ts, m.db_cfg_get(f"hadith_last:{gid}")): continue
            except ValueError:
                log.error("Invalid daily Hadith time for guild %s: %s", gid, ts); continue
            try:
                ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
                if not ch:
                    m.db_cfg_del(f"hadith_channel:{gid}"); continue
                lo, hi = (m.HADITH_RANGE + [1, 5000])[:2]
                num = random.randint(lo, hi); d = await asyncio.to_thread(fetch_hadith, "bukhari", num)
                if not d: continue
                emb = FeedbackEmbed(title=f"{m.e('star')} Daily Hadith — {d['book']}", colour=m.GOLD, timestamp=now)
                emb.add_field(name=f"Hadith #{d['num']}", value=d["text"][:2000], inline=False)
                emb.add_field(name=f"{m.e('shield')} Grading", value=d["grades"], inline=False)
                emb.set_footer(text="TazkirahBot • Daily Hadith")
                await ch.send(embed=emb)
                m.db_cfg_set(f"hadith_last:{gid}", today)
            except Exception as ex: log.error("hadith task guild %s: %s", gid, ex)

    @daily_loop.before_loop
    async def _b1(): await bot.wait_until_ready()
    @quran_loop.before_loop
    async def _b2(): await bot.wait_until_ready()
    @hadith_loop.before_loop
    async def _b3(): await bot.wait_until_ready()

    daily_loop.start(); quran_loop.start(); hadith_loop.start()
    asyncio.get_event_loop().create_task(_migrate_daily_cfg())


    # ─── STATS ───
    def _stats_embed(guild):
        n, c = m.db_cnt(), len(m.db_chs())
        emb = FeedbackEmbed(title=f"{m.e('chart')}  Community overview", colour=m.TEAL, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{m.e('play')} Videos Sent", value=f"**{n}**", inline=True)
        review_count, average = m.db_feedback_stats()
        rating = f"**{average:.1f}/5** {m.e('star') * round(average)} ({review_count} {'review' if review_count == 1 else 'reviews'})" if review_count else "No reviews yet"
        emb.add_field(name=f"{m.e('star')} Community rating", value=rating, inline=True)
        emb.add_field(name=f"{m.e('star')} Channels", value=f"**{c}**", inline=True)
        emb.add_field(name=f"{m.e('shield')} Servers", value=f"**{len(bot.guilds)}**", inline=True)
        emb.add_field(name=f"{m.e('clock')} Ping", value=f"**{round(bot.latency * 1000)}ms**", inline=True)
        if guild:
            gid = guild.id
            d1, d2, d3 = (m.db_cfg_get(f"daily_channel:{gid}"), m.db_cfg_get(f"quran_channel:{gid}"), m.db_cfg_get(f"hadith_channel:{gid}"))
        else:
            d1, d2, d3 = (f"{len(m.db_cfg_all('daily_channel:'))} servers" if m.db_cfg_all("daily_channel:") else None,
                          f"{len(m.db_cfg_all('quran_channel:'))} servers" if m.db_cfg_all("quran_channel:") else None,
                          f"{len(m.db_cfg_all('hadith_channel:'))} servers" if m.db_cfg_all("hadith_channel:") else None)
        emb.add_field(name=f"{m.e('clock')} Daily reminder", value=f"<#{d1}>" if d1 and str(d1).isdigit() else (str(d1) if d1 else "Off"), inline=True)
        emb.add_field(name=f"{m.e('quran')} Quran", value=f"<#{d2}>" if d2 and str(d2).isdigit() else (str(d2) if d2 else "Off"), inline=True)
        emb.add_field(name=f"{m.e('star')} Hadith", value=f"<#{d3}>" if d3 and str(d3).isdigit() else (str(d3) if d3 else "Off"), inline=True)
        emb.set_footer(text="Discover all commands with !help or /help")
        return emb

    @bot.command(name="stats")
    async def p_st(ctx):
        await ctx.send(embed=_stats_embed(ctx.guild))

    @bot.tree.command(name="stats", description="View community and bot statistics")
    @m.USER_APP
    @m.DM_CTX
    async def s_st(i: discord.Interaction):
        await i.response.send_message(embed=_stats_embed(i.guild))


    # ─── HELP ───
    from help_panel import HelpPanel

    @bot.command(name="help", aliases=["commands"])
    async def p_hlp(ctx):
        panel = HelpPanel(ctx.author.id, ctx.author.id == m.OWNER_ID)
        await ctx.send(view=panel, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="help", description="Browse TazkirahBot commands by category")
    @m.USER_APP
    @m.DM_CTX
    async def s_hlp(i: discord.Interaction):
        panel = HelpPanel(i.user.id, i.user.id == m.OWNER_ID)
        await i.response.send_message(view=panel, allowed_mentions=discord.AllowedMentions.none())

    # ─── PING ───
    @bot.command(name="ping")
    async def p_ping(ctx): await ctx.send(embed=FeedbackEmbed(title=f"{m.e('check')} Pong!", description=f"**{round(bot.latency * 1000)}ms**", colour=m.GREEN))

    @bot.tree.command(name="ping", description="Check bot latency")
    @m.USER_APP
    @m.DM_CTX
    async def s_ping(i: discord.Interaction): await i.response.send_message(embed=FeedbackEmbed(title=f"{m.e('check')} Pong!", description=f"**{round(bot.latency * 1000)}ms**", colour=m.GREEN))

    # ─── ADD / INVITE ───
    def _add_view():
        perms = discord.Permissions(view_channel=True, send_messages=True, embed_links=True,
                                    attach_files=True, read_message_history=True,
                                    add_reactions=True, use_external_emojis=True)
        cid = bot.user.id
        server_url = (f"https://discord.com/oauth2/authorize?client_id={cid}&permissions={perms.value}"
                      "&integration_type=0&scope=bot+applications.commands")
        user_url = (f"https://discord.com/oauth2/authorize?client_id={cid}"
                    "&integration_type=1&scope=applications.commands")
        view = discord.ui.LayoutView(timeout=None)
        actions = discord.ui.ActionRow(
            discord.ui.Button(label='Add to Server', emoji=m.pe('mosque') or '⌂',
                              style=discord.ButtonStyle.link, url=server_url),
            discord.ui.Button(label='Install as App', emoji=m.pe('info') or 'i',
                              style=discord.ButtonStyle.link, url=user_url))
        container = discord.ui.Container(
            discord.ui.TextDisplay(f"# {m.e('mosque')} Add TazkirahBot"),
            discord.ui.TextDisplay(
                '*Authentic Islamic reminders, Quran, Hadith & Tafsir — anywhere on Discord.*'),
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            discord.ui.TextDisplay(
                f"**{m.e('shield')} Add to a Server**\nFull features + daily automated reminders, Quran and Hadith channels."),
            discord.ui.TextDisplay(
                f"**{m.e('sparkle')} Install as Personal App**\nUse `/reminder` `/quran` `/hadith` `/tafsir` `/dhikr` in DMs, group chats, or any server."),
            actions,
            discord.ui.TextDisplay(f'-# JazakAllah Khair • TazkirahBot • {FEEDBACK_NOTE}'),
            accent_colour=m.GOLD)
        view.add_item(container)
        return view

    @bot.command(name="add", aliases=["invite"])
    async def p_add(ctx):
        view = _add_view()
        await ctx.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    @bot.tree.command(name="add", description="Add TazkirahBot to a server or install the personal app")
    @m.USER_APP
    @m.DM_CTX
    async def s_add(i: discord.Interaction):
        view = _add_view()
        await i.response.send_message(view=view, allowed_mentions=discord.AllowedMentions.none())
