"""Convert sunnah.com's official HadithTable.sql.gz dump into SQLite.

The dump is the same MariaDB snapshot sunnah.com publishes for its API
(single ``HadithTable`` table). This stdlib-only converter parses the
``INSERT INTO `HadithTable` VALUES ...`` row tuples (single-quoted strings
with MySQL backslash escapes) and writes a compact ``hadith.sqlite`` that
``server.py`` can query without a MySQL/MariaDB server.

Usage:
    python -m sunnah_api.loader [--dump data/HadithTable.sql.gz]
                                [--out data/hadith.sqlite] [--force]
"""
import argparse
import gzip
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_DUMP = HERE / "data" / "HadithTable.sql.gz"
DEFAULT_OUT = HERE / "data" / "hadith.sqlite"

# Column order from the dump's CREATE TABLE for HadithTable.
COLUMNS = (
    "collection", "bookNumber", "babID", "englishBabNumber", "arabicBabNumber",
    "hadithNumber", "ourHadithNumber", "arabicURN", "arabicBabName", "arabicText",
    "arabicgrade1", "englishURN", "englishBabName", "englishText", "englishgrade1",
    "last_updated", "xrefs",
)

SCHEMA = """
CREATE TABLE HadithTable (
  collection       TEXT    NOT NULL,
  bookNumber       TEXT    NOT NULL,
  babID            REAL    NOT NULL,
  englishBabNumber TEXT,
  arabicBabNumber  TEXT,
  hadithNumber     TEXT    NOT NULL,
  ourHadithNumber  INTEGER NOT NULL,
  arabicURN        INTEGER NOT NULL PRIMARY KEY,
  arabicBabName    TEXT,
  arabicText       TEXT,
  arabicgrade1     TEXT    NOT NULL DEFAULT '',
  englishURN       INTEGER NOT NULL UNIQUE,
  englishBabName   TEXT,
  englishText      TEXT,
  englishgrade1    TEXT    NOT NULL DEFAULT '',
  last_updated     TEXT,
  xrefs            TEXT    NOT NULL DEFAULT ''
);
"""

INDEXES = (
    "CREATE INDEX col_book_idx ON HadithTable(collection, bookNumber)",
    "CREATE INDEX col_number_idx ON HadithTable(collection, hadithNumber)",
    "CREATE INDEX col_bab_idx ON HadithTable(collection, bookNumber, babID)",
)

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "0": "\x00", "b": "\b",
            "Z": "\x1a", "\\": "\\", "'": "'", '"': '"'}


def parse_tuple(line):
    """Parse one MySQL VALUES tuple like ``('bukhari','1',1.00,'...','')``."""
    s = line.strip()
    if s.endswith(",") or s.endswith(";"):
        s = s[:-1].strip()
    if not (s.startswith("(") and s.endswith(")")):
        raise ValueError(f"not a row tuple: {s[:80]!r}")
    inner = s[1:-1]
    fields, i, n = [], 0, len(inner)
    while i < n:
        while i < n and inner[i] in " \t":
            i += 1
        if i >= n:
            break
        if inner[i] == ",":
            i += 1
            continue
        if inner[i] == "'":
            i += 1
            buf = []
            while i < n:
                ch = inner[i]
                if ch == "\\" and i + 1 < n:
                    nxt = inner[i + 1]
                    buf.append(_ESCAPES.get(nxt, nxt))
                    i += 2
                elif ch == "'":
                    if i + 1 < n and inner[i + 1] == "'":
                        buf.append("'")
                        i += 2
                    else:
                        i += 1
                        break
                else:
                    buf.append(ch)
                    i += 1
            fields.append("".join(buf))
        else:
            start = i
            while i < n and inner[i] != ",":
                i += 1
            raw = inner[start:i].strip()
            if raw.upper() == "NULL":
                fields.append(None)
            elif "." in raw:
                fields.append(float(raw))
            else:
                fields.append(int(raw))
    return fields


def _open_dump(path):
    with open(path, "rb") as fh:
        magic = fh.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")


def iter_rows(dump_path):
    """Yield field lists from the dump's HadithTable INSERT statements."""
    in_values = False
    with _open_dump(dump_path) as fh:
        for line in fh:
            stripped = line.lstrip()
            if not in_values:
                if stripped.startswith("INSERT INTO `HadithTable`"):
                    in_values = True
                    tail = stripped.split("VALUES", 1)[-1].strip()
                    if tail.startswith("("):
                        yield parse_tuple(tail)
                        if tail.rstrip().endswith(");"):
                            in_values = False
                continue
            if stripped.startswith("("):
                yield parse_tuple(stripped)
            if stripped.rstrip().endswith(");"):
                in_values = False


def build(dump_path, out_path, force=False):
    dump_path, out_path = Path(dump_path), Path(out_path)
    if out_path.exists():
        if not force:
            raise FileExistsError(f"{out_path} already exists (use --force to rebuild)")
        out_path.unlink()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(".sqlite.tmp")
    if tmp.exists():
        tmp.unlink()
    placeholders = ", ".join("?" * len(COLUMNS))
    sql = f"INSERT INTO HadithTable ({', '.join(COLUMNS)}) VALUES ({placeholders})"
    count = 0
    with sqlite3.connect(tmp) as conn:
        conn.execute(SCHEMA)
        batch = []
        for fields in iter_rows(dump_path):
            if len(fields) != len(COLUMNS):
                raise ValueError(f"expected {len(COLUMNS)} fields, got {len(fields)}: {fields[:3]!r} ...")
            batch.append(fields)
            if len(batch) >= 1000:
                conn.executemany(sql, batch)
                count += len(batch)
                batch = []
                if count % 10000 == 0:
                    print(f"  {count} rows...")
        if batch:
            conn.executemany(sql, batch)
            count += len(batch)
        for stmt in INDEXES:
            conn.execute(stmt)
        conn.commit()
    tmp.replace(out_path)
    print(f"Wrote {count} hadiths to {out_path}")
    with sqlite3.connect(out_path) as conn:
        for name, n in conn.execute(
                "SELECT collection, COUNT(*) FROM HadithTable GROUP BY collection ORDER BY COUNT(*) DESC"):
            print(f"  {name}: {n}")
    return count


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dump", default=str(DEFAULT_DUMP), help="HadithTable.sql(.gz) path")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="SQLite output path")
    parser.add_argument("--force", action="store_true", help="overwrite existing output")
    args = parser.parse_args(argv)
    if not Path(args.dump).exists():
        print(f"Dump not found: {args.dump}\nRun fetch_dump.py first.", file=sys.stderr)
        return 2
    build(args.dump, args.out, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
