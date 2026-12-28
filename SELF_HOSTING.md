# 🛠️ Self-hosting TazkirahBot

This guide covers Discord setup, Docker/Compose, Coolify, manual Python hosting and persistent storage. For commands and features, see the [README](README.md).

## Requirements

- A Discord application/bot, its token, and the owner's Discord user ID.
- Docker with Compose, **or Python 3.13** and the packages in `requirements.txt`. The provided Dockerfile uses Python 3.13.
- Deno and yt-dlp for YouTube downloads; ffmpeg with libx264 and Pillow with RAQM for the in-process Quran video renderer. The Docker image includes ffmpeg and installs Pillow from `requirements.txt`. YouTube can still block downloads, particularly from datacenter IPs.
- A persistent, writable location for the SQLite database. The example Compose file has a 512 MiB RAM limit. Quran video rendering adds significant temporary memory pressure (upstream estimates ~80 MB Python plus ffmpeg’s baseline); 512 MiB may not suffice alongside the bot. Increase the container limit if needed.

## 1. Set up the Discord application

1. Create an application at the [Discord Developer Portal](https://discord.com/developers/applications) and add a bot.
2. Under **Bot**, enable the **Message Content Intent** and **Server Members Intent**, which the current code requests. Copy the bot token securely.
3. Enable the installation contexts you need in the application settings: server install, and user install if people should use the personal app in DMs or other servers.
4. Generate a server-install link with `bot` and `applications.commands` scopes. Give the bot the permissions needed in its channels: View Channel, Send Messages, Embed Links and Attach Files. Read Message History may also be needed for some features. App-owned gold emojis are available to this application; they do not require the server's external-emoji permission. The owner-only `!servers` command can only create an invite in servers where the bot has **Create Invite** permission.
5. Set `OWNER_ID` to the bot owner's **numeric Discord user ID**. It controls owner-only commands and where feedback/support messages are sent; it is not the application ID.

Never commit or share the token, `.env`, YouTube cookies or database. If a token is exposed, revoke/reset it through its provider and update the deployment.

## 2. Docker Compose

```bash
git clone https://github.com/hadith19/TazkirahBot.git
cd TazkirahBot
cp .env.example .env
# Edit .env: set TOKEN and OWNER_ID before starting.
docker compose up -d --build
docker compose logs -f
```

Compose loads `TOKEN` and `OWNER_ID` from `.env` and passes them to the container. It sets `DB_PATH=/app/data/reminders.db` and mounts `./data` at `/app/data`.

The example Compose file does **not** pass the optional Cobalt or cookies settings into the container by default. If you need them, add the relevant `COBALT_API_URL`, `COBALT_JWT` and/or `COOKIES_PATH` entries under the service's `environment`, and mount your cookies file separately. `cookies.txt` and `.env` are excluded from the Docker build context; putting a file in the repo directory alone does not copy it into the image. Restrict access to cookie files like passwords.

## 3. Coolify and persistent storage

1. Create a service from the repository using its Dockerfile or Compose configuration.
2. Set `TOKEN`, `OWNER_ID` and `DB_PATH=/app/data/reminders.db` in the deployment environment.
3. Mount a **persistent, writable volume at `/app/data`**. For Compose, the supplied file maps `./data:/app/data`; for a Coolify Dockerfile deployment, add the volume in Coolify's storage settings.
4. Deploy and check logs. Use only one bot instance with the same token unless you have deliberately configured a multi-instance setup; duplicate instances can reply twice.

An environment variable configured in Coolify can override a Dockerfile default. Confirm it points inside the mounted directory. Merely setting `DB_PATH` without mounting persistent storage is **not** sufficient to survive container replacement.

### Back up an older database before redeploying

Older deployments may have stored the database at `/app/reminders.db`, outside the current persistent volume. Copy it **before removing the old container**. For example, on a Docker host, replace `OLD_CONTAINER` with the running old container's name or ID:

```bash
docker exec OLD_CONTAINER python3 -c 'import sqlite3; a=sqlite3.connect("file:/app/reminders.db?mode=ro", uri=True); b=sqlite3.connect("/tmp/tazkirah-backup.db"); a.backup(b); b.close(); a.close()'
docker cp OLD_CONTAINER:/tmp/tazkirah-backup.db ./tazkirah-backup.db
```

Stop the new bot before restoring; back up any existing destination first. Put the backup in the new persistent volume as `/app/data/reminders.db` before starting the new container. SQLite's backup API is used above so committed WAL data is included. An existing database in the new volume is not automatically overwritten.

If the old container and its database are already gone and no backup exists, lost settings and statistics cannot be reconstructed from this deployment. Set up persistence and configure the daily channels again. The code can copy a legacy database on startup **only if** the old file is still accessible inside the new container and the destination does not exist; do not rely on this across container replacements.

## 4. Manual Python setup

```bash
git clone https://github.com/hadith19/TazkirahBot.git
cd TazkirahBot
python3.13 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env: TOKEN, OWNER_ID, DB_PATH, YTDLP_PATH and DENO_PATH.
python main.py
```

The paths in `.env.example` are **container-oriented**. On a manual install, change `DB_PATH` to a persistent writable local path (for example `./reminders.db`) and set `YTDLP_PATH` and `DENO_PATH` to the actual executable paths on that machine. Install Deno and ffmpeg as appropriate for your system. If running the bot from a service manager, set its working directory, environment and restart policy deliberately.

## Configuration

- `config.json` contains bot and feature defaults, including prefix, reminder channels and the default daily UTC hours. Admin-set daily channel and time overrides live in SQLite per server.
- `.env.example` documents environment variables. `TOKEN`, `OWNER_ID`, `DB_PATH`, `YTDLP_PATH` and `DENO_PATH` are the important starting settings. Optional `COOKIES_PATH`, `COBALT_API_URL` and `COBALT_JWT` control download fallbacks. Optional `SUNNAH_API_URL` points `/hadith` at our self-hosted full sunnah.com API (see `sunnah_api/README.md`; in the root Compose file, start it with `docker compose --profile sunnah-api up -d` and set `SUNNAH_API_URL=http://sunnah-api:8000` — leave it blank to keep using the public datasets).
- `emojis.json` maps the single-tone solid-gold custom emojis for the original TazkirahBot application, including numeral emojis 0–9 for Quran verse labels. For your own application, upload the PNGs in `assets/emojis/` as application emojis and replace the IDs, or remove `emojis.json` to use neutral glyph fallbacks. `LUCIDE-LICENSE.txt` and `MATERIAL-ICONS-LICENSE.txt` record the icon licences. `dhikr.json` supplies dhikr data; image assets such as `welcome_banner.gif` support the welcome message.
- The code modules include `main.py`, `commands.py`, `reminder.py`, `daily_schedule.py`, `feedback.py`, `ui_helpers.py`, `book_reader.py`, `mushaf_reader.py`, `quran_video.py`, `video_maker.py`, `quiz.py`, `help_panel.py` and `fatwa.py`. Keep these together with `config.json`, `requirements.txt` and the data/assets used by your deployment.

### Daily schedules

Server administrators can use `!dailychannel #reminders 08:30`, `!quranchannel #quran 09:15` and `!hadithchannel #hadith 10:00`. Times are 24-hour **UTC**. Use `time HH:MM` to change just a time, or `off` to disable a feed. The corresponding slash commands accept channel and time options. See the [daily command table](README.md#server-administrators) for examples.

## Troubleshooting

| Problem | What to check |
|---|---|
| Daily settings, ratings or counts disappear after redeploy | Confirm `DB_PATH` points inside a **persistent mounted volume**, and that you restored the old database before removing its container. A lost database cannot be recovered automatically. |
| Help, Quran or hadith controls disappear after restarting | Interactive views are temporary. Run the command again after a deployment or restart; controls are attached below each standard embed. |
| Quiz cannot start | Confirm access to the Noor Quiz API, then try fewer questions, a broader difficulty or more categories. |
| Prefix commands don't respond | Check the Message Content intent in the Developer Portal and bot permissions. Slash-command availability depends on application installation and command sync. |
| Personal-app slash commands don't appear in another DM | Enable user installation in the Developer Portal, install the app to your account with `/add` or `!add`, and allow time for command sync. Server-only admin commands are not available in DMs. |
| YouTube asks you to sign in or blocks a VPS | A Netscape-format cookies file or a configured Cobalt instance **may** help; neither guarantees access. The bot falls back to a separate koutube.com link when downloads fail. Discord previews are not guaranteed. |
| Reminder video has no audio | The fallback yt-dlp format 160 can be video-only. Format 18 includes audio when available. |
| `yt-dlp` or Deno not found | Check `YTDLP_PATH` and `DENO_PATH` inside the running environment. The Dockerfile installs Deno and ffmpeg. |
| Feedback/support DM fails | Confirm `OWNER_ID` is correct and the owner allows DMs from the bot; reply recipients must also allow bot DMs. |
| Two bot replies | Check Coolify, Docker and any other host for duplicate running instances using the same token. |

### Optional cookies and Cobalt

For cookies, set `COOKIES_PATH` to the path of an exported **Netscape-format file** accessible inside the running environment. `COOKIES_PATH=chrome` is not a browser integration in this code. In Docker, mount the file and pass the matching path as an environment variable; do not bake cookies into an image. Cookies can expire and may not bypass YouTube's checks.

To use a Cobalt instance, set `COBALT_API_URL` to its reachable API base URL and, if required by that instance, set `COBALT_JWT`. The example Compose file must be extended to pass these variables. Functionality depends on the Cobalt instance, its configuration and the source service.

The `!video` and `/video` commands use the in-process [Noor renderer](https://noor-quran-reader-2026.surge.sh/api/); no Chromium or separate HTTP service is required. They require internet access to download the font, verse text and audio. Only one render can run at a time. Very long ayahs can take several minutes to render or exceed Discord upload limits.

## Development and tests

Install the runtime dependencies and pytest, then run the test suite without connecting a bot:

```bash
python -m pip install -r requirements.txt pytest
python -m pytest -q
```

Tests mock Discord interactions and external services where appropriate; a passing suite is not a substitute for checking the interface in a live Discord client.
