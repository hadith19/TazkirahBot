"""Fetch per-book titles (English/Arabic) for the custom API.

sunnah.com's HadithTable dump has no book-name table, so this script pulls
the chapter/book lists from the AhmedBaset/hadith-json by_book files
(pinned v1.2.0) and writes ``book_names.json`` next to this script:
``{"bukhari": {"1": ["Revelation", "كتاب بدء الوحى"]}, ...}``.
Book titles are factual labels; regenerate any time with:

    python -m sunnah_api.fetch_book_names
"""
import json
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "https://cdn.jsdelivr.net/gh/AhmedBaset/hadith-json@v1.2.0/db/by_book"
# dump slug -> (category, file stem)
SOURCES = {
    "bukhari": ("the_9_books", "bukhari"),
    "muslim": ("the_9_books", "muslim"),
    "abudawud": ("the_9_books", "abudawud"),
    "tirmidhi": ("the_9_books", "tirmidhi"),
    "nasai": ("the_9_books", "nasai"),
    "ibnmajah": ("the_9_books", "ibnmajah"),
    "malik": ("the_9_books", "malik"),
    "ahmad": ("the_9_books", "ahmed"),
    "darimi": ("the_9_books", "darimi"),
    "riyadussalihin": ("other_books", "riyad_assalihin"),
    "shamail": ("other_books", "shamail_muhammadiyah"),
    "bulugh": ("other_books", "bulugh_almaram"),
    "adab": ("other_books", "aladab_almufrad"),
    "mishkat": ("other_books", "mishkat_almasabih"),
}
# The three `forty` books come from their own single-book files.
FORTY_SOURCES = {"1": "nawawi40", "2": "qudsi40", "3": "shahwaliullah40"}


def _fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _entries(data):
    chapters = data.get("chapters") if isinstance(data, dict) else None
    if not isinstance(chapters, list):
        return []
    out = []
    for entry in chapters:
        if isinstance(entry, dict) and entry.get("id") is not None:
            out.append((str(entry["id"]), str(entry.get("english") or ""),
                        str(entry.get("arabic") or "")))
    return out


def fetch_book_names(out=None):
    out = Path(out) if out else HERE / "book_names.json"
    names = {}
    for slug, (category, stem) in SOURCES.items():
        url = f"{BASE}/{category}/{stem}.json"
        try:
            entries = _entries(_fetch_json(url))
        except Exception as err:
            print(f"  skip {slug}: {err}")
            continue
        if entries:
            # The dump calls the opening book "introduction" where the source
            # numbers it 0 (e.g. Sahih Muslim, Sunan Ibn Majah, Mishkat).
            names[slug] = {("introduction" if num == "0" else num): [en, ar]
                           for num, en, ar in entries}
            print(f"  {slug}: {len(entries)} book titles")
    forty = {}
    for book_number, stem in FORTY_SOURCES.items():
        try:
            entries = _entries(_fetch_json(f"{BASE}/forties/{stem}.json"))
        except Exception as err:
            print(f"  skip forty book {book_number}: {err}")
            continue
        if entries:
            forty[book_number] = [entries[0][1], entries[0][2]]
            print(f"  forty book {book_number}: {entries[0][1]}")
    if forty:
        names["forty"] = forty
    out.write_text(json.dumps(names, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
    print(f"Wrote {out} ({sum(len(v) for v in names.values())} titles)")
    return names


def main():
    if not fetch_book_names():
        print("No book names were fetched.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
