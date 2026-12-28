"""Download sunnah.com's official HadithTable.sql.gz dump.

Tries sunnah.com first, then the snapshot bundled on GitHub by the
sunnah-toolkit project (the dump sunnah.com publishes for API consumers).
Refresh monthly so upstream text/grading corrections propagate.

Usage: python -m sunnah_api.fetch_dump [--out data/HadithTable.sql.gz]
"""
import argparse
import hashlib
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT = HERE / "data" / "HadithTable.sql.gz"
SOURCES = (
    "https://sunnah.com/HadithTable.sql.gz",
    "https://raw.githubusercontent.com/flaviomartil/sunnah-toolkit/main/data/HadithTable.sql.gz",
)


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as fh:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)


def fetch_dump(out=DEFAULT_OUT):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".sql.gz.tmp")
    errors = []
    for url in SOURCES:
        try:
            print(f"Downloading {url} ...")
            download(url, tmp)
            magic = tmp.read_bytes()[:2]
            if magic != b"\x1f\x8b" or tmp.stat().st_size < 1_000_000:
                raise ValueError("response is not a valid gzip dump")
            tmp.replace(out)
            digest = hashlib.md5(out.read_bytes()).hexdigest()
            print(f"Saved {out} ({out.stat().st_size} bytes, md5 {digest})")
            return out
        except Exception as err:
            errors.append(f"{url}: {err}")
            if tmp.exists():
                tmp.unlink()
    raise RuntimeError("could not download the dump from any source:\n" + "\n".join(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    try:
        fetch_dump(args.out)
    except RuntimeError as err:
        print(err, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
