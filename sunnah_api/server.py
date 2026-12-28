"""TazkirahBot's custom sunnah.com API (self-hosted, no API key).

A stdlib-only reimplementation of the official sunnah.com v1 API surface
(github.com/sunnah-com/api, docs at sunnah.stoplight.io/docs/api), backed by
a SQLite conversion of sunnah.com's official HadithTable dump. Differences
from the official service: no ``x-aws-secret``/API key (it is your own
instance), hadith bodies are plain text instead of HTML, collection/book/
chapter metadata is derived from the dump, and hadith numbers match with or
without the space used by lettered numbers (``8a`` == ``"8 a"``).

Run:
    python -m sunnah_api.server            # from the repo root, or
    python sunnah_api/server.py            # from this folder
Env: SUNNAH_DB (sqlite path), SUNNAH_HOST (0.0.0.0), SUNNAH_PORT (8000).
"""
import json
import math
import os
import re
import sqlite3
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    from .meta import COLLECTION_ALIASES, collection_title, graded_by, load_book_names
    from .text_clean import cleanup_text, cleanup_title
except ImportError:  # running as a plain script inside this folder
    from meta import COLLECTION_ALIASES, collection_title, graded_by, load_book_names
    from text_clean import cleanup_text, cleanup_title

HERE = Path(__file__).resolve().parent
DEFAULT_DB = HERE / "data" / "hadith.sqlite"
MAX_OFFSET = 2**63 - 1


class ApiError(Exception):
    def __init__(self, status, details):
        super().__init__(details)
        self.status, self.details = status, details


def _norm_number(value):
    return re.sub(r"\s+", "", str(value or "")).casefold()


def matches_hadith_number(stored, number):
    """True when `number` is one part of a combined number like "596 b-c"."""
    if "-" in number:
        parts = str(stored).split(",")
    elif "," in number:
        parts = str(stored).split("-")
    else:
        parts = re.split(r"[,-]", str(stored))
    wanted = _norm_number(number)
    return any(_norm_number(part) == wanted for part in parts)


def _format_chapter_id(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    if f == int(f):
        return str(int(f))
    return ("%.2f" % f).rstrip("0")


def _num_or_str(value):
    text = str(value)
    return int(text) if text.isdecimal() else text


def _grades_for(row, lang, collection):
    raw = (row["englishgrade1"] if lang == "en" else row["arabicgrade1"]) or ""
    raw = str(raw).strip()
    if not raw:
        return []
    try:
        vals = json.loads(raw)
        if isinstance(vals, list):
            return [{"graded_by": str(x.get("graded_by") or ""), "grade": str(x.get("grade") or "")}
                    for x in vals if isinstance(x, dict) and x.get("grade")]
    except ValueError:
        pass
    return [{"graded_by": graded_by(collection, lang), "grade": raw}]


def resolve_collection(name):
    """Return (stored slug, bookNumber or None) for a public collection name."""
    name = str(name or "").lower()
    if name in COLLECTION_ALIASES:
        return COLLECTION_ALIASES[name]
    return name, None


def serialize_as(name):
    name = str(name or "").lower()
    return {"collection": name} if name in COLLECTION_ALIASES else {}


def parse_pagination(query):
    def positive_int(param, default):
        values = query.get(param)
        if not values:
            return default
        raw = values[0]
        try:
            value = int(raw)
        except (TypeError, ValueError):
            shown = raw[:50] + "..." if len(str(raw)) > 50 else raw
            raise ApiError(400, f"Invalid '{param}' query parameter: '{shown}' is not an integer.")
        if value < 1:
            raise ApiError(400, f"Invalid '{param}' query parameter: must be >= 1.")
        return value

    limit = min(positive_int("limit", 50), 100)
    page = positive_int("page", 1)
    if (page - 1) * limit > MAX_OFFSET:
        raise ApiError(400, "Invalid 'page' query parameter: offset exceeds the database limit.")
    return limit, page


def paginate_items(items, limit, page):
    start = (page - 1) * limit
    window = items[start:start + limit]
    if not window and page != 1:
        raise ApiError(404, "The requested page does not exist.")
    return {
        "data": window,
        "total": len(items),
        "limit": limit,
        "previous": page - 1 if page > 1 else None,
        "next": page + 1 if start + limit < len(items) else None,
    }


def _first_param(query, name):
    values = query.get(name)
    return values[0] if values else None


class SunnahAPI:
    """Query logic over the SQLite HadithTable (HTTP-independent)."""

    def __init__(self, db_path, book_names=None):
        self.db_path = str(db_path)
        self.book_names = book_names if book_names is not None else load_book_names()

    def _connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    # -- serialization -----------------------------------------------------
    def serialize_hadith(self, row, collection=None):
        slug = row["collection"]
        return {
            "collection": collection or slug,
            "bookNumber": row["bookNumber"],
            "chapterId": _format_chapter_id(row["babID"]),
            "hadithNumber": row["hadithNumber"],
            "hadith": [
                {
                    "lang": "en",
                    "chapterNumber": row["englishBabNumber"] or "",
                    "chapterTitle": cleanup_title(row["englishBabName"], english=True),
                    "urn": row["englishURN"],
                    "body": cleanup_text(row["englishText"], english=True),
                    "grades": _grades_for(row, "en", slug),
                },
                {
                    "lang": "ar",
                    "chapterNumber": row["arabicBabNumber"] or "",
                    "chapterTitle": cleanup_title(row["arabicBabName"]),
                    "urn": row["arabicURN"],
                    "body": cleanup_text(row["arabicText"]),
                    "grades": _grades_for(row, "ar", slug),
                },
            ],
        }

    def _serialize_collection(self, slug, total, available, n_books, n_chapters):
        en, ar = collection_title(slug)
        return {
            "name": slug,
            "hasBooks": "yes" if n_books > 1 else "no",
            "hasChapters": "yes" if n_chapters > 1 else "no",
            "collection": [
                {"lang": "en", "title": en, "shortIntro": ""},
                {"lang": "ar", "title": ar, "shortIntro": ""},
            ],
            "totalHadith": int(total),
            "totalAvailableHadith": int(available),
        }

    def _alias_collection(self, conn, name):
        slug, book_number = COLLECTION_ALIASES[name]
        row = conn.execute(
            "SELECT COUNT(*) n FROM HadithTable WHERE collection=? AND bookNumber=?",
            (slug, book_number)).fetchone()
        if not row or not row["n"]:
            return None
        en_name, ar_name = self.book_names.get((slug, book_number), ("", ""))
        en_title, ar_title = collection_title(name)
        return {
            "name": name,
            "hasBooks": "no",
            "hasChapters": "no",
            "collection": [
                {"lang": "en", "title": en_name or en_title, "shortIntro": ""},
                {"lang": "ar", "title": ar_name or ar_title, "shortIntro": ""},
            ],
            "totalHadith": int(row["n"]),
            "totalAvailableHadith": int(row["n"]),
        }

    def _collection_stats(self, conn):
        return conn.execute(
            """SELECT collection,
                      COUNT(*) total,
                      COALESCE(SUM(CASE WHEN TRIM(COALESCE(englishText,'')) <> '' THEN 1 ELSE 0 END), 0) available,
                      COUNT(DISTINCT bookNumber) n_books,
                      COUNT(DISTINCT babID) n_chapters
               FROM HadithTable GROUP BY collection ORDER BY MIN(englishURN)"""
        ).fetchall()

    # -- collections ---------------------------------------------------------
    def collections(self, query):
        limit, page = parse_pagination(query)
        with self._connect() as conn:
            items = [self._serialize_collection(r["collection"], r["total"], r["available"],
                                                r["n_books"], r["n_chapters"])
                     for r in self._collection_stats(conn)]
            stored = {x["name"] for x in items}
            for name in COLLECTION_ALIASES:
                if name not in stored:
                    alias = self._alias_collection(conn, name)
                    if alias:
                        items.append(alias)
        return paginate_items(items, limit, page)

    def collection(self, name):
        name = str(name).lower()
        with self._connect() as conn:
            for r in self._collection_stats(conn):
                if r["collection"] == name:
                    return self._serialize_collection(name, r["total"], r["available"],
                                                      r["n_books"], r["n_chapters"])
            if name in COLLECTION_ALIASES:
                alias = self._alias_collection(conn, name)
                if alias:
                    return alias
        raise ApiError(404, f"Collection '{name}' was not found.")

    # -- books ---------------------------------------------------------------
    def _book_rows(self, conn, slug):
        return conn.execute(
            """SELECT bookNumber, COUNT(*) n,
                      (SELECT hadithNumber FROM HadithTable h2
                        WHERE h2.collection = h.collection AND h2.bookNumber = h.bookNumber
                        ORDER BY englishURN LIMIT 1) first_num,
                      (SELECT hadithNumber FROM HadithTable h2
                        WHERE h2.collection = h.collection AND h2.bookNumber = h.bookNumber
                        ORDER BY englishURN DESC LIMIT 1) last_num
               FROM HadithTable h WHERE collection = ?
               GROUP BY bookNumber ORDER BY MIN(englishURN)""",
            (slug,)).fetchall()

    def _serialize_book(self, slug, row):
        en_name, ar_name = self.book_names.get((slug, str(row["bookNumber"])), ("", ""))
        return {
            "bookNumber": row["bookNumber"],
            "book": [{"lang": "en", "name": en_name}, {"lang": "ar", "name": ar_name}],
            "hadithStartNumber": _num_or_str(row["first_num"]),
            "hadithEndNumber": _num_or_str(row["last_num"]),
            "numberOfHadith": int(row["n"]),
        }

    def _resolve_book(self, conn, name, book_number):
        slug, alias_book = resolve_collection(name)
        if alias_book is not None and str(book_number) != alias_book:
            raise ApiError(404, "Book was not found.")
        return slug

    def books(self, name, query):
        limit, page = parse_pagination(query)
        slug, alias_book = resolve_collection(name)
        with self._connect() as conn:
            rows = self._book_rows(conn, slug)
            if alias_book is not None:
                rows = [r for r in rows if str(r["bookNumber"]) == alias_book]
            items = [self._serialize_book(slug, r) for r in rows]
        return paginate_items(items, limit, page)

    def book(self, name, book_number):
        slug = self._resolve_book(None, name, book_number)
        with self._connect() as conn:
            for r in self._book_rows(conn, slug):
                if _norm_number(r["bookNumber"]) == _norm_number(book_number):
                    return self._serialize_book(slug, r)
        raise ApiError(404, "Book was not found.")

    # -- chapters (derived from hadith rows) ---------------------------------
    def _chapter_items(self, conn, slug, book_number):
        rows = conn.execute(
            """SELECT * FROM HadithTable
               WHERE collection = ? AND bookNumber = ? COLLATE NOCASE
               ORDER BY englishURN""",
            (slug, str(book_number))).fetchall()
        items, seen = [], {}
        for r in rows:
            key = _format_chapter_id(r["babID"])
            if key in seen:
                continue
            seen[key] = True
            items.append({
                "bookNumber": r["bookNumber"],
                "chapterId": key,
                "chapter": [
                    {"lang": "en", "chapterNumber": r["englishBabNumber"] or "",
                     "chapterTitle": cleanup_title(r["englishBabName"], english=True),
                     "intro": "", "ending": ""},
                    {"lang": "ar", "chapterNumber": r["arabicBabNumber"] or "",
                     "chapterTitle": cleanup_title(r["arabicBabName"]),
                     "intro": "", "ending": ""},
                ],
            })
        return items

    def chapters(self, name, book_number, query):
        limit, page = parse_pagination(query)
        slug = self._resolve_book(None, name, book_number)
        with self._connect() as conn:
            items = self._chapter_items(conn, slug, book_number)
        return paginate_items(items, limit, page)

    def chapter(self, name, book_number, chapter_id):
        slug = self._resolve_book(None, name, book_number)
        try:
            wanted = float(chapter_id)
        except (TypeError, ValueError):
            raise ApiError(404, "Chapter was not found.")
        with self._connect() as conn:
            for item in self._chapter_items(conn, slug, book_number):
                if float(item["chapterId"]) == wanted:
                    return item
        raise ApiError(404, "Chapter was not found.")

    # -- hadith lookups --------------------------------------------------------
    def _exact_query(self, slug, book_number, number):
        sql = ("SELECT * FROM HadithTable WHERE collection = ? "
               "AND REPLACE(hadithNumber, ' ', '') = ? COLLATE NOCASE")
        params = [slug, _norm_number(number)]
        if book_number is not None:
            sql += " AND bookNumber = ? COLLATE NOCASE"
            params.append(str(book_number))
        return sql + " ORDER BY englishURN", params

    def _combined_rows(self, conn, slug, book_number, number):
        if not any(ch.isdigit() for ch in str(number)):
            return []
        sql = ("SELECT * FROM HadithTable WHERE collection = ? "
               "AND (hadithNumber LIKE '%,%' OR hadithNumber LIKE '%-%')")
        params = [slug]
        if book_number is not None:
            sql += " AND bookNumber = ? COLLATE NOCASE"
            params.append(str(book_number))
        return [r for r in conn.execute(sql + " ORDER BY englishURN", params)
                if matches_hadith_number(r["hadithNumber"], number)]

    def _find_one(self, conn, slug, book_number, number):
        sql, params = self._exact_query(slug, book_number, number)
        row = conn.execute(sql + " LIMIT 1", params).fetchone()
        if row is not None:
            return row
        rows = self._combined_rows(conn, slug, book_number, number)
        return rows[0] if rows else None

    def _paginate_sql(self, conn, sql, params, limit, page, serialize):
        total = conn.execute(f"SELECT COUNT(*) FROM ({sql})", params).fetchone()[0]
        rows = conn.execute(sql + " LIMIT ? OFFSET ?", params + [limit, (page - 1) * limit]).fetchall()
        if not rows and page != 1:
            raise ApiError(404, "The requested page does not exist.")
        return {
            "data": [serialize(r) for r in rows],
            "total": int(total),
            "limit": limit,
            "previous": page - 1 if page > 1 else None,
            "next": page + 1 if (page - 1) * limit + limit < total else None,
        }

    def hadith(self, name, number):
        slug, book_number = resolve_collection(name)
        with self._connect() as conn:
            row = self._find_one(conn, slug, book_number, number)
        if row is None:
            raise ApiError(404, "Hadith was not found.")
        return self.serialize_hadith(row, **serialize_as(name))

    def book_hadiths(self, name, book_number, query):
        limit, page = parse_pagination(query)
        slug = self._resolve_book(None, name, book_number)
        sql = ("SELECT * FROM HadithTable WHERE collection = ? AND bookNumber = ? COLLATE NOCASE "
               "ORDER BY englishURN")
        with self._connect() as conn:
            return self._paginate_sql(conn, sql, [slug, str(book_number)], limit, page,
                                      lambda r: self.serialize_hadith(r, **serialize_as(name)))

    def hadiths(self, query):
        limit, page = parse_pagination(query)
        clauses, params = [], []
        public_name = _first_param(query, "collection")
        slug, alias_book = resolve_collection(public_name) if public_name else (None, None)
        if slug:
            clauses.append("collection = ?")
            params.append(slug)
        if alias_book is not None:
            clauses.append("bookNumber = ? COLLATE NOCASE")
            params.append(alias_book)
        book_number = _first_param(query, "bookNumber")
        if book_number:
            clauses.append("bookNumber = ? COLLATE NOCASE")
            params.append(book_number)
        chapter_id = _first_param(query, "chapterId")
        if chapter_id is not None:
            try:
                chapter_value = float(chapter_id)
            except ValueError:
                shown = chapter_id[:50] + "..." if len(chapter_id) > 50 else chapter_id
                raise ApiError(400, f"Invalid 'chapterId' query parameter: '{shown}' is not a number.")
            if not math.isfinite(chapter_value):
                raise ApiError(400, f"Invalid 'chapterId' query parameter: '{chapter_id}' is not a number.")
            clauses.append("babID = ?")
            params.append(chapter_value)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        sql = f"SELECT * FROM HadithTable{where} ORDER BY englishURN"
        number = _first_param(query, "hadithNumber")
        with self._connect() as conn:
            if number:
                exact_sql, exact_params = self._exact_query(slug or "", None, number)
                # Rebuild exact SQL with the collected filters instead of the slug-only one.
                exact_sql = ("SELECT * FROM HadithTable WHERE REPLACE(hadithNumber, ' ', '') = ? COLLATE NOCASE"
                             + ((" AND " + " AND ".join(clauses)) if clauses else "") + " ORDER BY englishURN")
                exact_params = [_norm_number(number)] + params
                total = conn.execute(f"SELECT COUNT(*) FROM ({exact_sql})", exact_params).fetchone()[0]
                if total or page != 1:
                    return self._paginate_sql(conn, exact_sql, exact_params, limit, page,
                                              lambda r: self.serialize_hadith(r, **serialize_as(public_name)))
                combined = self._combined_rows(conn, slug or "", alias_book, number) if slug else \
                    [r for r in conn.execute(
                        "SELECT * FROM HadithTable WHERE hadithNumber LIKE '%,%' OR hadithNumber LIKE '%-%' "
                        "ORDER BY englishURN").fetchall()
                     if matches_hadith_number(r["hadithNumber"], number)
                     and (not book_number or _norm_number(r["bookNumber"]) == _norm_number(book_number))]
                items = [self.serialize_hadith(r, **serialize_as(public_name)) for r in combined]
                return paginate_items(items, limit, page)
            return self._paginate_sql(conn, sql, params, limit, page,
                                      lambda r: self.serialize_hadith(r, **serialize_as(public_name)))

    def hadith_by_urn(self, urn):
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM HadithTable WHERE englishURN = ? OR arabicURN = ? ORDER BY englishURN LIMIT 1",
                (urn, urn)).fetchone()
        if row is None:
            raise ApiError(404, "Hadith was not found.")
        return self.serialize_hadith(row)

    def _parse_batch(self, query, param, example, label, parse):
        values = query.get(param) or []
        if len(values) != 1:
            raise ApiError(400, f"Query parameter '{param}' must be provided exactly once. Example: ?{param}={example}")
        items, invalid = {}, []
        for part in values[0].split(","):
            part = part.strip()
            if not part:
                continue
            try:
                items[parse(part)] = None
            except (TypeError, ValueError):
                invalid.append(part)
        if invalid:
            raise ApiError(400, f"Invalid {label}(s): {', '.join(invalid)}")
        if not items:
            raise ApiError(400, f"Query parameter '{param}' is required. Example: ?{param}={example}")
        if len(items) > 100:
            raise ApiError(400, f"Too many {label}s (max 100).")
        return list(items)

    def hadiths_by_urns(self, query):
        urns = self._parse_batch(query, "urns", "305,306", "URN", int)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM HadithTable WHERE englishURN IN (%s) OR arabicURN IN (%s)"
                % (",".join("?" * len(urns)), ",".join("?" * len(urns))),
                urns + urns).fetchall()
        by_eng = {r["englishURN"]: r for r in rows}
        by_ar = {r["arabicURN"]: r for r in rows}
        data, missing = [], []
        for urn in urns:
            row = by_eng.get(urn) or by_ar.get(urn)
            if row is None:
                missing.append(urn)
            else:
                data.append(self.serialize_hadith(row))
        return {"count": len(data), "missing": missing, "data": data}

    def hadiths_by_refs(self, query):
        def parse_ref(value):
            collection, number = (p.strip() for p in value.split(":", 1))
            if not collection or not number:
                raise ValueError(value)
            return collection, number

        refs = self._parse_batch(query, "refs", "bukhari:1,bukhari:2", "ref", parse_ref)
        data, missing = [], []
        with self._connect() as conn:
            for collection, number in refs:
                slug, book_number = resolve_collection(collection)
                row = self._find_one(conn, slug, book_number, number)
                if row is None:
                    missing.append(f"{collection}:{number}")
                else:
                    data.append(self.serialize_hadith(row, **serialize_as(collection)))
        return {"count": len(data), "missing": missing, "data": data}

    def random_hadith(self, query):
        public_name = _first_param(query, "collection")
        with self._connect() as conn:
            if public_name:
                slug, book_number = resolve_collection(public_name)
                sql = "SELECT * FROM HadithTable WHERE collection = ?"
                params = [slug]
                if book_number is not None:
                    sql += " AND bookNumber = ? COLLATE NOCASE"
                    params.append(book_number)
            else:
                sql = ("SELECT * FROM HadithTable WHERE collection IN ('shamail', 'riyadussalihin', 'adab') "
                       "OR (collection = 'forty' AND bookNumber = '1' COLLATE NOCASE)")
                params = []
            row = conn.execute(sql + " ORDER BY RANDOM() LIMIT 1", params).fetchone()
        if row is None:
            raise ApiError(404, "Hadith was not found.")
        override = "nawawi40" if row["collection"] == "forty" and str(row["bookNumber"]) == "1" else None
        return self.serialize_hadith(row, collection=override)

    def health(self):
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM HadithTable").fetchone()[0]
            collections = conn.execute("SELECT COUNT(DISTINCT collection) FROM HadithTable").fetchone()[0]
        return {"status": "ok", "hadiths": int(total), "collections": int(collections)}


def _parse_query(raw):
    return urllib.parse.parse_qs(raw, keep_blank_values=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "TazkirahSunnahAPI/1.0"

    def log_message(self, fmt, *args):
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        api = self.server.api
        parsed = urllib.parse.urlparse(self.path)
        query = _parse_query(parsed.query)
        parts = [urllib.parse.unquote(p) for p in parsed.path.split("/") if p != ""]
        try:
            payload = self._route(api, parts, query)
        except ApiError as err:
            return self._send_json({"error": {"details": err.details, "code": err.status}}, err.status)
        except BrokenPipeError:
            return
        except Exception as err:  # defensive: keep the API shape on unexpected errors
            return self._send_json({"error": {"details": str(err), "code": 500}}, 500)
        self._send_json(payload)

    def _route(self, api, parts, query):
        if not parts:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            body = b"<h1>Welcome to the TazkirahBot custom sunnah.com API.</h1>"
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            raise _SentRaw
        if parts == ["health"]:
            return api.health()
        if len(parts) < 2 or parts[0] != "v1":
            raise ApiError(404, "The requested URL was not found.")
        rest = parts[1:]
        if rest == ["collections"]:
            return api.collections(query)
        if len(rest) == 2 and rest[0] == "collections":
            return api.collection(rest[1])
        if len(rest) == 3 and rest[0] == "collections" and rest[2] == "books":
            return api.books(rest[1], query)
        if len(rest) == 4 and rest[0] == "collections" and rest[2] == "books":
            return api.book(rest[1], rest[3])
        if len(rest) == 5 and rest[0] == "collections" and rest[2] == "books" and rest[4] == "hadiths":
            return api.book_hadiths(rest[1], rest[3], query)
        if len(rest) == 5 and rest[0] == "collections" and rest[2] == "books" and rest[4] == "chapters":
            return api.chapters(rest[1], rest[3], query)
        if len(rest) == 6 and rest[0] == "collections" and rest[2] == "books" and rest[4] == "chapters":
            return api.chapter(rest[1], rest[3], rest[5])
        if len(rest) == 4 and rest[0] == "collections" and rest[2] == "hadiths":
            return api.hadith(rest[1], rest[3])
        if rest == ["hadiths"]:
            return api.hadiths(query)
        if rest == ["hadiths", "urns"]:
            return api.hadiths_by_urns(query)
        if rest == ["hadiths", "refs"]:
            return api.hadiths_by_refs(query)
        if rest == ["hadiths", "random"]:
            return api.random_hadith(query)
        if len(rest) == 2 and rest[0] == "hadiths" and rest[1].isdigit():
            return api.hadith_by_urn(int(rest[1]))
        raise ApiError(404, "The requested URL was not found.")


class _SentRaw(Exception):
    pass


def create_server(db_path=None, host="127.0.0.1", port=8000, book_names=None):
    api = SunnahAPI(db_path or os.environ.get("SUNNAH_DB") or DEFAULT_DB, book_names)
    server = ThreadingHTTPServer((host, port), Handler)
    server.api = api
    return server


def main():
    db_path = Path(os.environ.get("SUNNAH_DB") or DEFAULT_DB)
    if not db_path.exists():
        dump = HERE / "data" / "HadithTable.sql.gz"
        if dump.exists():
            print(f"Database {db_path} not found — building it from {dump} ...")
            try:
                from .loader import build as build_db
            except ImportError:
                from loader import build as build_db
            build_db(dump, db_path)
        else:
            sys.exit(f"Database not found: {db_path}\n"
                     "Run: python -m sunnah_api.fetch_dump && python -m sunnah_api.loader")
    host = os.environ.get("SUNNAH_HOST", "0.0.0.0")
    port = int(os.environ.get("SUNNAH_PORT", "8000"))
    server = create_server(db_path, host, port)
    print(f"TazkirahBot custom sunnah.com API listening on http://{host}:{port} (db: {db_path})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
