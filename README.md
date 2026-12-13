# 🕌 TazkirahBot — Complete Documentation

> *Authentic Islamic reminders from Quran & Sunnah.*  
> **Prefix:** `!` | **Slash Commands:** `/`  
> **22 slash commands** | **3 daily automation loops** | **46 authentic dhikrs** | **12 Quran translations** | **8 reciters** | **10 tafsir editions**

---

## 📁 Project Structure

```
islamic_bot/
├── .env                 # Environment variables (TOKEN, OWNER_ID, paths)
├── requirements.txt     # discord.py, yt-dlp, Pillow, python-dotenv
├── main.py              # Bot class, DB, emojis, helpers, shared data (239 lines)
├── reminder.py          # YouTube scraper, yt-dlp downloader, ReminderView (130 lines)
├── commands.py          # All commands & views (830 lines)
├── dhikr.json           # 46 authentic adhkar with Arabic/transliteration/translation/source
├── emojis.json          # 35 custom animated emoji IDs
├── reminders.db         # SQLite database (WAL mode, auto-capped at 500 rows)
├── emoji_final/         # 30 animated emoji GIFs
├── bm_icons/            # 5 bookmark-related icons
├── banner.png           # Server banner (PNG)
├── banner.gif           # Server banner (GIF)
├── pfp.gif              # Profile picture
└── welcome_banner.gif   # Welcome embed GIF banner
```

---

## 📱 Slash Commands in DMs (User Apps)

All public slash commands work **everywhere** — servers, the bot's DMs, **and DMs/group chats with other people**:

| Command | Works in other DMs? |
|---------|--------------------|
| `/reminder` `/quran` `/hadith` `/tafsir` `/dhikr` `/rhadith` `/rquran` `/search` `/bookmarks` `/channels` `/stats` `/help` `/ping` `/add` | ✅ Yes (user-installable) |
| `/chadd` `/chremove` `/dailychannel` `/quranchannel` `/hadithchannel` | ❌ Server only |

**How to install as a personal app:**
1. Run `!add` or `/add`
2. Click **Install as App** (📱)
3. Authorize once — the commands now appear in your app launcher in **any DM, group chat, or server**

> Server admins should instead use **Add to Server** (🕌) for full features + daily automation.

---

## 🚀 Setup & Installation

### Requirements
```
discord.py>=2.4        # Discord API wrapper (user apps / DM slash commands)
yt-dlp>=2024.0         # YouTube video downloader
Pillow>=10.0           # Image processing
python-dotenv>=1.0     # Environment variable loader
```

### Quick Start
```bash
cd /home/user/islamic_bot
pip install -r requirements.txt
python3 main.py
```

### `.env` Configuration
```env
TOKEN=your_discord_bot_token
OWNER_ID=your_discord_user_id
YTDLP_PATH=/usr/local/bin/yt-dlp
DENO_PATH=/home/user/.deno/bin/deno
DB_PATH=reminders.db
```

---

## 📋 All Commands

### ✨ Reminder (Video Shorts)
| Command | Description |
|---------|-------------|
| `!reminder` / `!r` / `!next` | Fetch a random Islamic YouTube short as a playable video |
| `/reminder` | Same — slash command version |

> ⚠️ **Rate limited:** 10-second cooldown between reminders  
> 🎬 **Video delivery:** Downloads format 160 (144p MP4 ~2MB) then format 18 (360p + audio). Falls back to URL link if download fails.  
> 🔖 **Bookmark button:** Save any reminder to your personal collection.

---

### ⭐ Hadith
| Command | Description |
|---------|-------------|
| `!hadith Bukhari 1` | Get Hadith #1 from Sahih Bukhari |
| `/hadith` | Slash version with autocomplete |

**8 Available Collections:**
`Bukhari` `Muslim` `Abu Dawud` `Tirmidhi` `Nasai` `Ibn Majah` `Malik` `Nawawi`

**Buttons:** 🇸🇦 Arabic | 📋 Copy (ephemeral)

**API:** Fawaz Ahmed Hadith API (jsDelivr CDN)

---

### 📖 Quran
| Command | Description |
|---------|-------------|
| `!quran 2:255` | Ayat Al-Kursi (single verse) |
| `!quran 1:1-7` | Surah Al-Fatihah (range, max 10 verses) |
| `/quran surah:2 verse:255` | Slash version |

**12 Translations (Dropdown):**
| Translation | API |
|-------------|-----|
| Saheeh International *(default)* | alquran.cloud |
| Mustafa Khattab (Clear Quran) | Fawaz API |
| Hilali & Khan | Fawaz API |
| Abdel Haleem | Fawaz API |
| Pickthall | Fawaz API |
| Maududi | Fawaz API |
| Qarai | Fawaz API |
| Ahmed Ali | Fawaz API |
| Arberry | Fawaz API |
| Asad | Fawaz API |
| Dawood | Fawaz API |
| Sarwar | Fawaz API |

**8 Reciters (Dropdown — Merged MP3):**
`Yasser Al-Dossari` `Abdul Basit (Murattal)` `Mishary Al-Afasy` `Sudais`
`Abu Bakr Al-Shatri` `Hani Ar-Rifai` `Nasser Al-Qatami` `Mahmoud Al-Husary`

**Buttons:** 🇸🇦 Arabic | 📋 Copy | 📖 Translation | 🎙️ Listen

> 🎵 **Audio:** Multiple ayahs are merged into a **single MP3 file** using raw binary concatenation (no ffmpeg needed).

---

### 📚 Tafsir
| Command | Description |
|---------|-------------|
| `!tafsir 2 255` | Al-Muyassar (default Arabic) |
| `!tafsir 2 255 al-jalalayn` | Specific Arabic edition |
| `!tafsir 2 255 ibn-kathir` | Ibn Kathir Arabic (full) |
| `!tafsir 2 255 en` | Ibn Kathir English |
| `/tafsir` | Slash version with dropdown |

**7 Arabic Editions:**
| Edition | Source |
|---------|--------|
| Al-Muyassar | alquran.cloud |
| Al-Jalalayn | alquran.cloud |
| Al-Qurtubi | alquran.cloud (17,680 chars for 2:255!) |
| Ibn Abbas (Tanwir) | alquran.cloud |
| Al-Waseet | alquran.cloud |
| Al-Baghawi | alquran.cloud |
| **Ibn Kathir (Arabic)** | quran.com API — **21,392 chars** |

**3 English Editions:**
| Edition | Source |
|---------|--------|
| **Ibn Kathir (English)** | quranapi.pages.dev — **14,636 chars** |
| Maarif Ul Quran | quranapi.pages.dev |
| Tazkirul Quran | quranapi.pages.dev |

> 📄 **Pagination:** ◀ Prev | Page X/Y | Next ▶ navigation buttons for long tafsirs.

---

### 📖 Mushaf reader

Use `!mushaf` or `/mushaf` to pick a Mushaf edition from the dropdown. Choose **Go to page**, or use the previous/next buttons. The current page stays visible while the new image loads. The available Madani editions have 604 pages and IndoPak editions have 610 pages. Images are supplied by the [Noor Quran Page API](https://noor-quran-reader-2026.surge.sh/api/).

---

### 📖 Book reader

Use `!book` or `/book` to browse the Know Your Creed library. Each scan is fetched before the reader updates; the previous page remains visible if loading fails. Choose a book and its edition or explanation from the dropdowns, then use **Go to page** or the previous/next buttons to display a page scan. Page numbers are scan numbers and may differ from the printed book. Images are provided by [Know Your Creed](https://know-your-creed.surge.sh/).

---

### ⭐ Feedback

Run `!feedback`, choose 1–5 stars, press **Write a note**, and then **Send review**. Your note is sent privately to the bot owner. A user can submit one successful review every 7 days; the cooldown is stored in the bot's database. The owner receives your username, user ID, profile link, rating, note, timestamp and reply command.

The bot owner can reply with `!feedback owner <user_id> <message>`. Run the reply command in the bot's DMs to keep the message private. The recipient must allow DMs from the bot.

Discord provides red, green, blue and grey button styles, not yellow or pale red, so 1–2 are red, 3 is grey, and 4–5 are green.

---

### 📚 Fatwa search

Use `!fatwa <question>` or `/fatwa` to find related English fatwas from [al-fatawa.com](https://al-fatawa.com). The bot displays the site's text, scholar and source link. Use the dropdown to choose another result and the buttons to read long responses. Search matches may not answer your exact question; check the complete source.

Example: `!fatwa What are conditions of Islam`

---

### 🎲 Random Sahih Hadith
| Command | Description |
|---------|-------------|
| `!rhadith` / `!rh` | Random Sahih hadith from **Sahih al-Bukhari** or **Riyad as-Salihin** |
| `/rhadith` | Slash version |

**Source mix:** 50% Sahih al-Bukhari (all Sahih) • 50% Riyad as-Salihin — prefers hadiths **agreed upon** by Bukhari & Muslim.

**Buttons:** 🎲 New Random | 🇸🇦 Arabic | 📋 Copy

---

### 🎲 Random Quran Verse
| Command | Description |
|---------|-------------|
| `!rquran` / `!rq` | Random Quranic verse (Saheeh International) |
| `/rquran` | Slash version |

**Controls:** 🎙️ Listen (8 reciters, per-ayah audio) | ◀ Prev / Next ▶ (crosses surah boundaries) | 🎲 Random | 🇸🇦 Arabic

---

### 🔍 Search
| Command | Description |
|---------|-------------|
| `!search quran <text>` | Search the Quran (English or Arabic query) |
| `!search hadith <text>` | Search hadith via sunnah.com |
| `/search source query` | Slash version with Quran/Hadith picker |

**Examples:** `/search Quran Arsh` • `/search Hadith Arsh` • `/search Quran العرش`

**Quran results:** top 5 matches with verse text + quran.com links (searches Arabic text automatically when the query is Arabic).
**Hadith results:** top 5 matches with snippets + sunnah.com links, powered by the sunnah.com search index (shows total match count).

---

### ✨ Dhikr
| Command | Description |
|---------|-------------|
| `!dhikr` / `!dz` / `!azkar` | Random authentic dhikr |
| `/dhikr` | Slash version |

**Displays:** Arabic text • Transliteration • Translation • Virtue/Hadith • Source citation

**Database:** 46 authentic dhikrs sourced from Bukhari, Muslim, Tirmidhi, Abu Dawud with confirmed Sahih/Hasan gradings.

> 🔄 **New Dhikr button** — refresh for another random dhikr.

---

### 🔖 Bookmarks
| Command | Description |
|---------|-------------|
| `!bookmarks` / `!bm` | View saved reminders with playable video |
| `!bookmarks title My Name` | Rename the most recent bookmark |
| `!bookmarks remove` | Delete most recent bookmark |
| `/bookmarks` | Slash version |

**Buttons:** ◀ Prev | Page 1/5 | Next ▶ | 🔍 Jump | 🗑️ Remove

**Jump:** Opens an ephemeral dropdown listing all 25 most recent bookmarks by title — click to jump.

**Storage:** Up to 50 bookmarks per user. Auto-removes oldest when limit reached.

---

### 🔗 Invite / Add Bot
| Command | Description |
|---------|-------------|
| `!add` / `!invite` / `/add` | Sends links to add the bot to a server or install as a personal app |

---

### 📞 Contact / Support
| Command | Description |
|---------|-------------|
| `!contact` / `!support` / `!report` | Opens a DM panel to contact the bot owner |

**Flow:**
1. User types `!contact`
2. Bot sends a DM with an **Open Ticket** button
3. User clicks, types their message in a modal
4. Owner receives the message with **Reply** and **Done/Close** buttons
5. Owner can reply via button (opens modal) or via `!contact reply <user_id> <message>`
6. **Limit:** 3 messages per ticket. One ticket per user at a time.

**Owner Quick Reply:**
```
!contact reply 1472815760199127256 Your reply message here
```

---

### 📅 Daily Automation (Admins)

Daily reminder, Quran and Hadith channels and their times are **per server**. Times use 24-hour **UTC**.

| Command | Example |
|---------|---------|
| `!dailychannel` | `!dailychannel #reminders 08:30` |
| `!quranchannel` | `!quranchannel #quran 09:15` |
| `!hadithchannel` | `!hadithchannel #hadith 10:00` |

Use `!dailychannel time 13:30` to change only the time, `!dailychannel` to view it, or `!dailychannel off` to disable it. The Quran and Hadith commands work the same way. The slash versions accept `channel` and `time` options. Only server administrators may configure them.

If no custom time is set, the defaults in `config.json` are 08:00, 09:00 and 10:00 UTC respectively. For Lahore (UTC+05:00), 13:30 local is 08:30 UTC. If the bot restarts after a scheduled time and today's message has not been sent, it catches up once that UTC day. Failed sends retry on later checks.

**Persistence is required:** set `DB_PATH=/app/data/reminders.db` and mount persistent storage at `/app/data` in Coolify. Back up an existing database from the old container **before** redeploying; see SELF_HOSTING.md. A rebuild cannot recover a database already lost with an old container.
---

### 🛡️ Server list (Owner only)

`!servers` privately DMs the bot owner the server count, names, IDs and 24-hour invite links. A server is marked unavailable when the bot lacks permission to create an invite. The bot owner must have DMs enabled.

---

### 📺 YouTube Channels (Owner)
| Command | Description |
|---------|-------------|
| `!channels` | View tracked YouTube channels |
| `!chadd @channel` | Add a YouTube channel to scrape |
| `!chremove @channel` | Remove a channel |

**Default channels:** `scholarly_subtitles` `gardenofilm` `abu.hashim_1`

---

### 📊 Stats
| Command | Description |
|---------|-------------|
| `!stats` / `/stats` | Bot statistics dashboard |

**Shows:** Videos sent • Community rating and review count • Channels tracked • Servers • Ping latency • Daily channels status

The rating is the average of all successfully delivered reviews saved after this feature was added; repeated weekly reviews count individually. Feedback notes are not stored for stats. Ratings submitted before this feature were not recorded and cannot automatically be included.

The video counter increments after each successfully sent reminder video or fallback preview link, including daily reminders (once per destination). It is stored separately from the capped discovery history. On upgrade it starts from the old displayed discovery count as an **approximate** baseline; the old table did not track total sends and may already have been capped or lost. Bookmarks are not included. Both metrics require a persistent database (`DB_PATH` on a mounted volume) to survive container replacement.

---

### ℹ️ Help
| Command | Description |
|---------|-------------|
| `!help` / `!commands` | Prefix command list |
| `/help` | Slash command list |

**Owner-only section visible:** `!chadd` `!chremove` daily channel commands

---

### 🏓 Ping
| Command | Description |
|---------|-------------|
| `!ping` / `/ping` | Bot latency check |

---

## 🎨 Custom Emojis (35 Total)

All icons sourced from Flaticon (Freepik Lineal Color packs). 30 main icons + 5 bookmark-specific icons.

| Key | Emoji | Use |
|-----|-------|-----|
| mosque | 🕌 | Reminder, Help, Welcome, Stats |
| quran | 📖 | Quran, Help, Tafsir |
| star | ⭐ | Hadith, Channels, Stats |
| book | 📚 | Tafsir, Bookmarks, Help |
| play | ▶️ | Reminder, Stats, Help |
| sparkle | ✨ | Dhikr, Tafsir, Help |
| crown | 👑 | Owner commands, Help |
| chart | 📊 | Stats, Help |
| mic | 🎙️ | Audio, Quran, Help |
| shield | 🛡️ | Hadith, Stats |
| bell | 🔔 | Contact notifications |
| clock | ⏳ | Ping, Rate limits, Stats |
| check | ✅ | Success confirmations |
| cross | ❌ | Errors, removals |
| bmsearch | 🔍 | Bookmark jump search |
| bmtrash | 🗑️ | Bookmark remove |
| bmsave | 🔖 | Bookmark save |
| bmfill | ✅ | Bookmark saved state |

---

## 🗄️ Database Schema

### `sent` — Viewed video tracking
| Column | Type | Description |
|--------|------|-------------|
| vid | TEXT PK | YouTube video ID |
| title | TEXT | Video title |
| url | TEXT | Full URL |
| channel | TEXT | YouTube channel handle |
| sent | TEXT | Timestamp |

### `channels` — YouTube sources
| Column | Type | Description |
|--------|------|-------------|
| handle | TEXT PK | YouTube @handle |

### `config` — Key-value configuration
| Column | Type | Description |
|--------|------|-------------|
| key | TEXT PK | Config key (e.g. `daily_channel`) |
| value | TEXT | Config value (e.g. `1525035135693754423`) |

### `bookmarks` — User-saved reminders
| Column | Type | Description |
|--------|------|-------------|
| id | INTEGER PK | Auto-increment |
| user_id | INTEGER | Discord user ID |
| vid | TEXT | YouTube video ID |
| title | TEXT | Original video title |
| custom_title | TEXT | User-renamed title |
| url | TEXT | Video URL |
| channel | TEXT | YouTube channel |
| saved | TEXT | Timestamp |
| UNIQUE | (user_id, vid) | No duplicate bookmarks |

### `tickets` — Contact/support tickets
| Column | Type | Description |
|--------|------|-------------|
| user_id | INTEGER PK | Discord user ID |
| msg_count | INTEGER | Messages sent (max 3) |
| created | TEXT | Timestamp |

---

## ⚙️ Performance Optimizations

| Optimization | Detail |
|-------------|--------|
| **DB capped** | `sent` table auto-caps at 500 rows |
| **WAL mode** | SQLite WAL journal — concurrent reads, fewer writes |
| **Audio limit** | Merged MP3 capped at 25MB |
| **Video limit** | Downloads capped at 12MB (formats 160→18→worst) |
| **GC collection** | `gc.collect()` after video sends |
| **Temp cleanup** | `/tmp/tzr_*` files purged on startup + hourly |
| **Connection close** | HTTP `Connection: close` — no socket leaks |
| **Rate limiting** | Per-user cooldowns (10s on reminder) |
| **Bookmark cap** | 50 per user, auto-removes oldest |

---

## 🚪 Welcome System

When the bot joins a new server:
1. Finds the system announcement channel (or first writable text channel)
2. Identifies the inviter from audit logs and pings them
3. Sends a rich embed with:
   - 🕌 Welcome message
   - 📖 Quick Start commands
   - 👑 All features listed
   - 🖼️ `welcome_banner.gif` as the embed image
4. **5 persistent quick-setup buttons:**
   - **Quran** — `/quran` example
   - **Tafsir** — `/tafsir` example
   - **Reminder** — `!reminder` + bookmark tip
   - **Dhikr** — `/dhikr` info
   - **Admin Setup** — `/dailychannel` `/quranchannel` `/hadithchannel` guide

---

## 🔐 Permission Tiers

| Tier | Commands |
|------|----------|
| **@everyone** | `reminder` `hadith` `quran` `tafsir` `dhikr` `bookmarks` `contact` `channels` `stats` `help` `ping` |
| **Administrator** | Above + `dailychannel` `quranchannel` `hadithchannel` |
| **Bot Owner** | Above + `chadd` `chremove` `!contact reply` |

---

## 🌐 External APIs

| API | Used For |
|-----|----------|
| `api.alquran.cloud` | Quran translations (`en.sahih`), Arabic tafsirs, edition lists |
| `cdn.jsdelivr.net/gh/fawazahmed0/quran-api` | 11 Quran translations, hadith collections |
| `cdn.jsdelivr.net/gh/fawazahmed0/hadith-api` | 8 hadith collections |
| `api.quran.com/api/v4` | Ibn Kathir Arabic tafsir (resource ID 14) |
| `quranapi.pages.dev` | Ibn Kathir English, Maarif Ul Quran, Tazkirul Quran |
| `everyayah.com` | MP3 recitations (8 reciters) |
| `youtube.com/@handle/shorts` | Video scraping (regex-based) |
| `youtube.com/shorts/{vid}` | yt-dlp video download |

---

## 🔗 Invite & Support

- **Prefix:** `!` (also supports `/` slash commands)
- **Contact:** `!contact` in any server the bot is in
- **JazakAllah Khair!**
