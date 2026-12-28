# TazkirahBot Custom Sunnah.com API

Our own self-hosted version of the **official sunnah.com API**
([sunnah-com/api](https://github.com/sunnah-com/api) · live docs:
[sunnah.stoplight.io/docs/api](https://sunnah.stoplight.io/docs/api)),
serving the full sunnah.com hadith dataset from a local SQLite database.
**No API key is required** — this is your own instance, so the hosted
API's key/rate limits don't apply.

- **15 collections, 44,896 hadiths**: Bukhari, Muslim, Abu Dawud, Tirmidhi,
  An-Nasa'i, Ibn Majah, Musnad Ahmad, Riyad as-Salihin, Ash-Shama'il,
  Al-Adab Al-Mufrad, Bulugh al-Maram, Mishkat al-Masabih, Hisn al-Muslim,
  Special Virtues of the Qur'an, and the Forty Hadith collections
  (`nawawi40`, `qudsi40`, `shahwaliullah40` aliases included).
- Arabic + English text, chapters, narrator markup cleaned to plain text,
  and gradings (including multi-grader JSON grades).
- Lettered and combined hadith numbers work: `8a`, `8 b`, `596 b`,
  `6924` (for `"6924, 6925"`), etc.

## Quick start

```sh
# 1) download sunnah.com's official HadithTable dump, then build SQLite
python3 -m sunnah_api.fetch_dump
python3 -m sunnah_api.loader

# 2) run the API
python3 -m sunnah_api.server          # http://localhost:8000
# or: cd sunnah_api && python3 server.py
```

Or with Docker (builds the database on first run):

```sh
cd sunnah_api
docker compose up --build
```

The server is stdlib-only Python — no Flask, no MySQL/MariaDB server.
Configuration via environment: `SUNNAH_DB` (SQLite path, default
`sunnah_api/data/hadith.sqlite`), `SUNNAH_HOST` (`0.0.0.0`),
`SUNNAH_PORT` (`8000`). If the database is missing but
`data/HadithTable.sql.gz` exists, the server builds it automatically.
Refresh the data monthly (per sunnah.com's data terms) by re-running
`fetch_dump` + `loader --force`.

## Endpoints (same shapes as the official v1 API)

| Method · Path | Description |
| --- | --- |
| `GET /` | Welcome page |
| `GET /health` | `{status, hadiths, collections}` |
| `GET /v1/collections` | All collections (paginated) |
| `GET /v1/collections/{name}` | One collection by slug (e.g. `bukhari`, `nawawi40`) |
| `GET /v1/collections/{name}/books` | Books of a collection |
| `GET /v1/collections/{name}/books/{bookNumber}` | One book |
| `GET /v1/collections/{name}/books/{bookNumber}/hadiths` | Hadiths in a book |
| `GET /v1/collections/{name}/books/{bookNumber}/chapters` | Chapters (derived from the dump) |
| `GET /v1/collections/{name}/books/{bookNumber}/chapters/{chapterId}` | One chapter |
| `GET /v1/collections/{name}/hadiths/{hadithNumber}` | One hadith (letters/combined OK) |
| `GET /v1/hadiths?collection=&bookNumber=&chapterId=&hadithNumber=` | Filtered, paginated list |
| `GET /v1/hadiths/{urn}` | By English or Arabic URN |
| `GET /v1/hadiths/urns?urns=305,306` | Batch by URN |
| `GET /v1/hadiths/refs?refs=bukhari:1,muslim:8a` | Batch by `collection:number` |
| `GET /v1/hadiths/random` | Random hadith (optional `?collection=`) |

Pagination: `?limit=50&page=1` (limit max 100). Errors are
`{"error": {"details": "...", "code": 404}}` like the official API.

## Differences from the hosted official API

- No `x-aws-secret` header / API key (self-hosted instance).
- `body` fields are cleaned plain text instead of HTML paragraphs;
  chapter `intro`/`ending` are empty (not present in the public dump).
- Collection/book/chapter metadata is derived from `HadithTable`;
  per-book titles come from `book_names.json`
  (regenerate with `python3 -m sunnah_api.fetch_book_names`).
- Hadith numbers also match without the space (`8a` for `"8 a"`).

## Using it from TazkirahBot

Set `SUNNAH_API_URL` for the bot (e.g. `http://localhost:8000`, or
`http://sunnah-api:8000` in Docker Compose — see the optional
`sunnah-api` profile service in the root `docker-compose.yml`).
`/hadith` and `/rhadith` then fetch English **and** Arabic from this API
first — including Sahih Muslim hadiths the previous dataset was missing —
and automatically fall back to the existing sources if it is unset or
unreachable. Muwatta Malik is not part of sunnah.com's dump/API, so it
keeps using the previous source.

Data: sunnah.com (official `HadithTable` dump). Book titles:
AhmedBaset/hadith-json. Please keep the source credit and refresh the
snapshot monthly.
