# 🛠️ Self-Hosting Guide — TazkirahBot

Follow these 4 steps to host your own instance on any server (VPS, home server, Coolify, Railway, etc).

---

## 📋 Minimum Requirements

| Resource | Minimum |
|----------|---------|
| RAM | 512 MB |
| Disk | 1 GB |
| CPU | 1 vCPU |
| Python | 3.11+ |
| Deno | latest (for yt-dlp JS challenges) |
| ffmpeg | optional (for some video formats) |

---

## 📁 Only These Files Are Needed

You only need these **8 core files** (plus 4 asset folders). Everything else is optional:

```
tazkirahbot/
├── .env              ← Your token + owner ID (create from .env.example)
├── .env.example      ← Template
├── config.json        ← Customise bot name, colors, schedule, limits
├── requirements.txt   ← Python dependencies
├── Dockerfile         ← Docker deployment
├── docker-compose.yml ← Docker Compose deployment
├── main.py            ← Bot entry point
├── reminder.py        ← YouTube + reminder logic
├── commands.py        ← All commands (Hadith, Quran, Tafsir, etc.)
├── daily_schedule.py  ← Daily UTC scheduling helpers
├── feedback.py        ← Feedback panel and weekly cooldown
├── ui_helpers.py      ← Shared command feedback footer
├── book_reader.py     ← Book scan reader
├── mushaf_reader.py   ← Mushaf image reader
├── fatwa.py           ← Fatwa search
├── emojis.json        ← Custom emoji IDs (delete if not using custom emojis)
├── dhikr.json         ← 46 authentic adhkar
├── emoji_final/       ← Animated emoji GIFs (optional)
├── bm_icons/          ← Bookmark icon GIFs (optional)
├── welcome_banner.gif ← Welcome embed image (optional)
├── banner.gif         ← Server banner (optional)
├── banner.png         ← Server banner PNG (optional)
└── pfp.gif            ← Profile picture (optional)
```

**If you delete `emojis.json`:** All custom emoji references fall back to Unicode (🕌, 📖, ⭐, etc.) — the bot still works perfectly.


## 🐳 Step 1: Deploy with Docker (Recommended)

```bash
git clone https://github.com/hadith19/TazkirahBot.git
cd TazkirahBot
cp .env.example .env
# Edit .env with your bot TOKEN and OWNER_ID
nano .env
docker compose up -d
```

---

### Persist the database (essential for Coolify and Docker)

Daily channels, schedules, bookmarks and ticket state are stored in SQLite. Mount a **persistent volume** at `/app/data` and set `DB_PATH=/app/data/reminders.db` in Coolify. The provided Compose file already does this with `./data:/app/data`. If Coolify has its own `DB_PATH` environment variable, update it: environment variables override the Dockerfile default. Ensure the volume is writable by the bot.

**Before redeploying an older container:** the old Compose file wrote to `/app/reminders.db` outside its volume. A new container cannot see that old file automatically. Back it up from the *running old container* with SQLite's backup API (which handles a live WAL database), then copy it into the persistent volume as `/app/data/reminders.db`. For example, using Docker on the host (replace `OLD_CONTAINER`):

```bash
docker exec OLD_CONTAINER python3 -c 'import sqlite3; a=sqlite3.connect("/app/reminders.db"); b=sqlite3.connect("/tmp/tazkirah-backup.db"); a.backup(b); b.close(); a.close()'
docker cp OLD_CONTAINER:/tmp/tazkirah-backup.db ./tazkirah-backup.db
```

Move `tazkirah-backup.db` into the persistent volume as `reminders.db` **before** starting the new container. Do not overwrite an existing database without first backing it up. If the old container and database have already been deleted, previously lost settings cannot be recovered; configure the channels again after setting up persistence. For manual non-Docker hosting, set `DB_PATH` to a persistent writable path; its default remains `reminders.db` beside `main.py`.

## 🐍 Step 2: Deploy without Docker

```bash
git clone https://github.com/hadith19/TazkirahBot.git
cd TazkirahBot
pip install -r requirements.txt

# Install deno (required by yt-dlp)
curl -fsSL https://deno.land/install.sh | sh
export PATH="$HOME/.deno/bin:$PATH"

cp .env.example .env
# Edit .env with your TOKEN and OWNER_ID
nano .env

python3 main.py
```

---

## ⚙️ Step 3: Configuration (`config.json`)

Edit `config.json` to customize the bot:

| Section | Key | Default | Description |
|---------|-----|---------|-------------|
| `bot` | `name` | `"TazkirahBot"` | Bot display name |
| `bot` | `prefix` | `"!"` | Command prefix |
| `bot` | `activity` | `"!reminder | 🕌 Tazkirah"` | Bot status message |
| `colors` | `gold`, `teal`, etc. | `"DAA520"` etc. | Embed colors in hex (no `#`) |
| `reminder` | `cooldown_seconds` | `10` | Seconds between reminders |
| `reminder` | `max_video_size_mb` | `25` | Max downloaded video size |
| `reminder` | `channels` | `["scholarly_subtitles",...]` | YouTube channels to scrape |
| `daily` | `reminder_time_utc` | `8` | UTC hour for daily reminder |
| `daily` | `quran_time_utc` | `9` | UTC hour for daily Quran |
| `daily` | `hadith_time_utc` | `10` | UTC hour for daily hadith |
| `quran` | `default_translation` | `"Saheeh International"` | Default translation |
| `tickets` | `max_messages` | `3` | Max messages per support ticket |
| `bookmarks` | `max_per_user` | `50` | Max bookmarks per user |
| `database` | `sent_table_max_rows` | `500` | Max rows in video tracking table |

---

## 🔐 Step 4: Discord Setup

1. Go to https://discord.com/developers/applications
2. Create a **New Application** → name it `TazkirahBot`
3. Go to **Bot** → enable **Message Content Intent**, **Server Members Intent**
4. Copy the bot **Token** → paste into `.env` as `TOKEN`
5. Go to **OAuth2 → URL Generator** → select `bot` + `applications.commands`
   - Permissions: `Send Messages`, `Embed Links`, `Attach Files`, `Read Message History`, `Use External Emojis`, `Add Reactions`
6. Use the generated URL to invite the bot

---

## ☁️ Deploy on Coolify

1. Add new **Service → Docker Compose** (or Dockerfile)
2. Point at your GitHub repo
3. Set environment variables:
   - `TOKEN=your_discord_token`
   - `OWNER_ID=your_discord_user_id`
4. Deploy — the Dockerfile handles Deno + ffmpeg automatically

---

## ✅ Verification

After starting, check the logs — you should see:

```
TazkirahBot - 1 servers
15 slash cmds
yt-dl OK: 4401626 bytes (18)
video sent: 4401626 bytes for XXXXXXX
```

Try `!reminder` in your server. If video plays with sound, everything works.

---

## ❓ Troubleshooting

| Problem | Fix |
|---------|-----|
| `ModuleNotFoundError: No module named 'discord'` | `pip install -r requirements.txt` |
| `ModuleNotFoundError: No module named 'dotenv'` | `pip install python-dotenv` |
| **YouTube blocks your server IP** ("Sign in to confirm you're not a bot") | Add a `cookies.txt` file (see below). YouTube blocks datacenter/VPS IPs — cookies fix this. If download still fails, the bot auto-falls-back to sending a plain YouTube URL which Discord renders as a rich video embed. You can also set `COBALT_API_URL` to a self-hosted Cobalt instance. |
| Videos show as URL links, not embedded | Format 18 (audio+video) may be > `max_video_size_mb`. Adjust in config.json. |
| No audio in videos | Make sure format 18 is accessible. yt-dlp needs Deno for YouTube JS challenges. |
| `yt-dlp: command not found` | `pip install yt-dlp` |
| Custom emojis show as `<a:...>` | Edit `emojis.json` with your server's emoji IDs, or delete the file for Unicode fallbacks. |

---

## 🍪 Adding YouTube Cookies (fixes "Sign in to confirm you're not a bot")

YouTube blocks datacenter/VPS IPs. Adding browser cookies fixes this:

### Option A: Export cookies manually
1. Install the "Get cookies.txt LOCALLY" browser extension
2. Log into YouTube in your browser
3. Export `cookies.txt`
4. Place it in the bot directory as `cookies.txt`
5. Set `COOKIES_PATH=/app/cookies.txt` in `.env`
6. Restart the bot

### Option B: Let yt-dlp read from browser (local only)
Add `COOKIES_PATH=chrome` (or `firefox`, `edge`) in `.env` — yt-dlp reads cookies directly from the browser on the same machine.

> **Note:** The bot works WITHOUT cookies if your server has a residential IP. Only datacenter/VPS IPs need cookies.

### Video delivery fallback order
1. **Cookies** (`cookies.txt` if present) → downloads `.mp4` and sends as a playable file
2. **Cobalt** (if `COBALT_API_URL` set) → downloads via a self-hosted Cobalt instance
3. **Plain URL** → sends the YouTube link as plain text so Discord auto-generates a rich video embed preview

---

## 🎬 Optional: Self-host Cobalt (extra download fallback)

[Cobalt](https://github.com/imputnet/cobalt) is a free, self-hostable media downloader. Add it as a fallback:

```bash
# Run Cobalt in Docker
docker run -d -p 9000:9000 ghcr.io/imputnet/cobalt:latest
```

Then in `.env`:
```env
COBALT_API_URL=http://your-server-ip:9000
COBALT_JWT=          # leave empty unless your Cobalt requires auth
```

---

**JazakAllah Khair!** Made with ❤️ by @hadith19
