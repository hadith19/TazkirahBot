#!/bin/sh
set -e
cd /app
if [ ! -f data/hadith.sqlite ]; then
  echo "hadith.sqlite not found - downloading the official sunnah.com dump and building it..."
  python3 fetch_dump.py
  python3 loader.py --force
fi
exec python3 server.py
