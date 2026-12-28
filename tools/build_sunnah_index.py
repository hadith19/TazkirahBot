"""Build sunnah_index.json for the bot's direct-from-GitHub hadith fetching.

The CheeseWithSauce/HadithsJSONFormat dataset stores one JSON file per book
(served to the bot via jsDelivr/GitHub CDN). This script clones that repo
once and records, per book file, the range of (global) hadith numbers it
contains, so commands.py can find the right file for a hadith number
without downloading a whole collection.

Regenerate only when the upstream dataset changes:
    python3 tools/build_sunnah_index.py [--src PATH]
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_URL = "https://github.com/CheeseWithSauce/HadithsJSONFormat.git"
OUT = Path(__file__).resolve().parent.parent / "sunnah_index.json"

# bot collection slug -> (dataset directory, kind)
#   kind "ref":   global number parsed from the entry's reference string
#   kind "cumul": global number is cumulative across files (entry id is per-book)
#   kind "id":    global number is the entry id itself (single-file collections)
COLLECTIONS = {
    "bukhari": ("bukhari", "ref"),
    "muslim": ("muslim", "ref"),
    "abudawud": ("abudawud", "ref"),
    "tirmidhi": ("tirmidhi", "ref"),
    "nasai": ("nasai", "ref"),
    "ibnmajah": ("ibnmajah", "ref"),
    "malik": ("malik", "cumul"),
    "nawawi": ("forty", "id"),
}
NAWAWI_FILE = "forty_hadith_of_an-nawawi.json"

_TRAILING_NUMBER = re.compile(r"(\d[\d\s,\-a-zA-Z]*)$")
_LEADING_INT = re.compile(r"\d+")


def load_json(path):
    # Some upstream files carry one or more UTF-8 BOMs.
    return json.loads(path.read_text(encoding="utf-8-sig").lstrip("﻿"))


def entry_number(entry, kind, offset):
    """Global hadith number (string) for one dataset entry."""
    if kind == "cumul":
        return str(offset + int(entry["id"]))
    if kind == "id":
        return str(entry["id"])
    m = re.search(r"Reference\s*:\s*(.+?)\s+In-book reference", str(entry.get("reference") or ""))
    head = m.group(1) if m else str(entry.get("reference") or "")
    m2 = _TRAILING_NUMBER.search(head.strip())
    if m2:
        return m2.group(1).strip()
    return str(entry.get("id") or "")


def leading_int(number):
    m = _LEADING_INT.match(str(number).replace(" ", ""))
    return int(m.group()) if m else None


def clone_repo(dest):
    subprocess.run(["git", "clone", "--depth", "1", REPO_URL, str(dest)],
                   check=True, capture_output=True, text=True)
    sha = subprocess.run(["git", "-C", str(dest), "rev-parse", "HEAD"],
                         check=True, capture_output=True, text=True).stdout.strip()
    return dest, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", help="existing clone of the dataset repo (skip cloning)")
    args = parser.parse_args()
    tmp = None
    if args.src:
        src = Path(args.src)
        sha = subprocess.run(["git", "-C", str(src), "rev-parse", "HEAD"],
                             capture_output=True, text=True).stdout.strip() or "main"
    else:
        tmp = tempfile.TemporaryDirectory()
        src, sha = clone_repo(Path(tmp.name) / "repo")
    base = f"https://cdn.jsdelivr.net/gh/CheeseWithSauce/HadithsJSONFormat@{sha}/Sunnah"
    index = {"base": base, "collections": {}}
    try:
        for slug, (dirname, kind) in COLLECTIONS.items():
            files = sorted(p.name for p in (src / "Sunnah" / dirname).glob("*.json"))
            if slug == "nawawi":
                files = [f for f in files if f == NAWAWI_FILE]
            entries_meta, offset, total = [], 0, 0
            for filename in files:
                data = load_json(src / "Sunnah" / dirname / filename)
                if not isinstance(data, list) or not data:
                    print(f"  ! {slug}/{filename}: empty or not a list, skipped")
                    continue
                leads = [leading_int(entry_number(e, kind, offset)) for e in data]
                leads = [n for n in leads if n is not None]
                if not leads:
                    print(f"  ! {slug}/{filename}: no parseable numbers, skipped")
                    continue
                meta = {"f": filename, "lo": min(leads), "hi": max(leads), "n": len(data)}
                if kind == "cumul":
                    meta["offset"] = offset
                entries_meta.append(meta)
                total += len(data)
                if kind == "cumul":
                    offset += len(data)
            index["collections"][slug] = entries_meta
            print(f"{slug}: {len(entries_meta)} files, {total} hadiths")
    finally:
        if tmp:
            tmp.cleanup()
    OUT.write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {OUT} ({OUT.stat().st_size} bytes, upstream {sha[:12]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
