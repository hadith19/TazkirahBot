# 🕌 TazkirahBot

A self-hostable Discord bot for Islamic reminders, Quran, hadith, tafsir and reading. Use it in a server or install the public slash commands as a personal Discord app.

> **Repository:** [github.com/hadith19/TazkirahBot](https://github.com/hadith19/TazkirahBot) · **Prefix:** `!` by default · **Hosting:** Docker, Coolify or Python
>
> **Explore:** [Commands](#-commands) · [Quiz](#islamic-quiz) · [Quran video maker](#quran-video-maker) · [Hosting](SELF_HOSTING.md)
>
> Religious search results are retrieved from external sources. Check the linked source and the relevance of a result; a search result is not a personalised ruling or a substitute for a qualified scholar.

## ✨ Features

- **Video reminders** from tracked YouTube Shorts channels, with a save/bookmark button. If downloading fails, the bot sends a separate koutube.com link so Discord may generate a playable preview.
- **Quran and tafsir:** verse ranges, translations, Arabic text, recitation audio, and paginated Arabic/English tafsir.
- **Random content:** a Quran verse with previous/next navigation and recitation, a hadith, or dhikr.
- **Islamic quiz:** choose English or Arabic, multiple categories, difficulty and round length.
- **Quran videos:** choose any surah, one of nine reciters and up to five consecutive ayahs to render an MP4.
- **Mushaf reader:** seven scanned Madani and IndoPak editions; pick an edition, enter a page, or use Previous/Next.
- **Book reader:** browse the Know Your Creed library by book and edition/explanation, then view page images.
- **Search:** search Quran or hadith, or find related English fatwas with scholar attribution and source links.
- **Daily posts:** each server can configure separate reminder, Quran and hadith channels and UTC times.
- **Feedback and support:** rate the bot, write a private note to its developer, or open a support ticket.
- **Stats and bookmarks:** save and rename videos; see reminder count and average feedback rating.
- **Personal-app support:** eligible slash commands can be used in DMs, group DMs and servers after personal installation.
- **Refreshed interface:** browse a categorized interactive help menu, Quran and hadith cards, and coordinated buttons and custom icons.
- **Welcome and setup:** on joining a server, the bot can send a welcome embed with quick-start and admin-setup buttons. Custom emoji mappings and the welcome banner are configurable assets.

## 🚀 Quick start

1. Create a Discord application and bot in the [Developer Portal](https://discord.com/developers/applications). Enable **Message Content Intent** and **Server Members Intent** under Bot.
2. Enable the application installation contexts you want (server install and, for personal use, user install). Invite the bot with `bot` and `applications.commands` scopes. Configure appropriate channel permissions, including View Channel, Send Messages, Embed Links and Attach Files.
3. Clone the repo, copy `.env.example` to `.env`, and set `TOKEN` and `OWNER_ID` to your bot token and Discord user ID. Never commit tokens or cookies.
4. Start with Docker Compose, or follow the full [self-hosting guide](SELF_HOSTING.md).

```bash
git clone https://github.com/hadith19/TazkirahBot.git
cd TazkirahBot
cp .env.example .env
# Edit .env and set TOKEN and OWNER_ID
docker compose up -d --build
```

**Persistence matters:** Compose mounts `./data` at `/app/data` and uses `/app/data/reminders.db`. In Coolify, configure a **persistent, writable volume** at `/app/data` and set `DB_PATH=/app/data/reminders.db`. Otherwise settings, bookmarks, feedback ratings and statistics may disappear when a container is replaced. If upgrading from an older deployment, back up its database **before** removing the old container; see [SELF_HOSTING.md](SELF_HOSTING.md#3-coolify-and-persistent-storage).

For a personal installation, run `!add` or `/add` and choose **Install as App**. Choose **Add to Server** for server features and daily automation. Prefix commands are case-insensitive; slash commands are lowercase.

## 📋 Commands

`!` is the default configurable prefix. A `/` in the table means a slash version also exists. Options for slash commands are selected in Discord's command interface.

### Everyone

| Prefix command | Slash | What it does |
|---|---|---|
| `!reminder` (`!remind`, `!r`, `!next`) | `/reminder` | Find a short reminder; use the save button to bookmark it. |
| `!quran 2:255` or `!quran 1:1-7` (`!q`) | `/quran` | Quran verses, translation selection, Arabic, copy and recitation. |
| `!rquran` (`!rq`) | `/rquran` | Random verse with previous/next, random, Arabic and reciter controls. |
| `!mushaf` | `/mushaf` | Choose a Mushaf edition and view a scanned page. |
| `!video` | `/video` | Choose a surah, reciter and up to five consecutive ayahs, then create an MP4. |
| `!quiz` | `/quiz` | Configure and play an Islamic multiple-choice quiz. |
| `!hadith bukhari 1` (`!hd`) | `/hadith` | Look up a hadith by collection and number (lettered numbers like `Muslim 8a` supported); Arabic, explanation and copy buttons. |
| `!rhadith` (`!rh`) | `/rhadith` | Random result from Sahih al-Bukhari or Riyad as-Salihin, with Arabic, explanation and copy buttons. |
| `!tafsir 2 255` | `/tafsir` | Arabic or English tafsir, with pagination for long text. |
| `!dhikr` (`!dz`, `!azkar`, `!dhikir`) | `/dhikr` | Random dhikr with Arabic, transliteration, meaning and source. |
| `!fatwa conditions of Islam` | `/fatwa` | Search related English fatwas; choose a result and read its source. |
| `!search quran mercy` / `!search hadith Arsh` (`!find`, `!se`) | `/search` | Search the Quran or hadith by text. |
| `!book` | `/book` | Choose a book and edition/explanation, then view a scanned page. |
| `!bookmarks` (`!bm`, `!saved`) | `/bookmarks` | Browse saved reminders. Prefix commands also support `!bookmarks title My title` and `!bookmarks remove`. |
| `!feedback` | — | Rate the bot from 1–5 and send a note. One successful review per 7 days; if you’re on cooldown, the bot shows the remaining time and exact next-review date. |
| `!contact` (`!support`, `!report`) | — | Open the bot-owner support panel in DM. |
| `!channels` | `/channels` | List the tracked YouTube channels. |
| `!stats` | `/stats` | Show reminder count, feedback rating, server count, ping and daily-channel status. |
| `!help` (`!commands`) | `/help` | Browse the interactive, categorized command guide. |
| `!ping` | `/ping` | Check latency. |
| `!add` (`!invite`) | `/add` | Get server-invite and personal-app installation links. |

### Server administrators

Daily settings are **per server**, not global. Times are **UTC** in 24-hour `HH:MM` format. Administrators can use the corresponding slash commands too.

| Command | Example |
|---|---|
| `!dailychannel` (`!daily`) / `/dailychannel` | `!dailychannel #reminders 08:30` |
| `!quranchannel` / `/quranchannel` | `!quranchannel #quran 09:15` |
| `!hadithchannel` / `/hadithchannel` | `!hadithchannel #hadith 10:00` |

Run a command without arguments to view its setting. Use, for example, `!dailychannel time 13:30` to change only the time, or `!dailychannel off` to disable the feed. The slash versions accept `channel` and `time` options; `off` disables a feed. Without a custom time, the configured defaults are 08:00, 09:00 and 10:00 UTC. For Lahore (UTC+05:00), 08:30 UTC is 13:30 local.

After a restart, an unsent feed whose scheduled time has passed can catch up once during that UTC day. A persistent database and appropriate channel permissions are required.

### Bot owner

Set `OWNER_ID` to the owner's Discord user ID. The owner is separate from a server administrator.

| Command | What it does |
|---|---|
| `!servers` | Privately DM the owner the server count, names, IDs and available 24-hour invite links. The bot needs permission to create an invite in each server. |
| `!chadd @handle` / `/chadd` | Add a tracked YouTube channel. |
| `!chremove @handle` / `/chremove` | Remove a tracked YouTube channel. |
| `!feedback owner <user_id> <message>` | DM a reply to a feedback sender. Use this command in the bot's DM to keep the reply private. |
| `!contact reply <user_id> <message>` | DM a manual support reply. |

## 📖 Readers and sources

### Quran, hadith and tafsir

`!quran` accepts a single verse or a range of up to 10 verses. The translation dropdown currently includes Saheeh International, Mustafa Khattab, Hilali & Khan, Abdel Haleem, Pickthall, Qarai, Ahmed Ali, Arberry, Asad, Dawood and Sarwar. The reciter selector offers nine reciters.

The tafsir selector includes seven Arabic options (Al-Muyassar, Al-Jalalayn, Al-Qurtubi, Ibn Abbas/Tanwir, Al-Waseet, Al-Baghawi and Ibn Kathir) and three English options (Ibn Kathir, Maarif Ul Quran and Tazkirul Quran).

Hadith lookups use the complete public sunnah.com dataset hosted on GitHub (`sunnah_index.json` maps hadith numbers to its per-book JSON files, fetched via jsDelivr at runtime — nothing to build or host), falling back to the Fawaz Ahmed dataset if a hadith is missing there. Collections: Sahih al-Bukhari, Sahih Muslim, Sunan Abi Dawud, Jami` at-Tirmidhi, Sunan an-Nasa'i, Sunan Ibn Majah, Muwatta Malik, the Nawawi, Qudsi and Shah Waliullah forties, Musnad Ahmad, Ash-Shama'il, Riyad as-Salihin, Al-Adab Al-Mufrad, Bulugh al-Maram and Mishkat al-Masabih.

`!rhadith` chooses between Bukhari and Riyad as-Salihin and prefers entries marked as agreed upon when selecting from Riyad. **Not every Riyad result is independently verified as Sahih by the bot**: check the displayed reference and grading. More generally, verify religious content and translations with their sources.

### Islamic quiz

Use `!quiz` or `/quiz`, select a language, one or more categories, a difficulty (any, easy, medium or hard), and a round length (10, 25, 50 or 100). Press **Start quiz**, then use A–D buttons to answer. The bot shows the correct answer and source after each question, and a final score at the end. Each quiz belongs to the person who started it; other users can start their own.

Questions come from the [Noor Quiz API](https://noor-quran-reader-2026.surge.sh/api/). The English bank has Aqeedah, Arabic Language, Fiqh, Hadith, Islamic History, Quran Chapters, Quran Verses and Tafsir; the Arabic bank has the same categories except Quran Chapters and Quran Verses. Changing language resets the selected categories. The bot randomly selects questions from the chosen filters; if there are too few, choose a shorter round or more categories. The API includes translated and sourced material, but answers and translations can contain errors or reflect a particular scholarly view, so check the cited source. Sessions are temporary and reset on restart.

### Quran video maker

Use `!video` or `/video`, browse the surah dropdown with the arrow buttons, select a reciter, and press **Choose ayahs**. Enter a single number or a range such as `6-10` (five ayahs), then press **Make video**. The selected surah must contain those ayahs. The video includes recitation, Arabic and, when available, Saheeh International English translation.

The bot uses the [Noor in-process Python renderer](https://noor-quran-reader-2026.surge.sh/api/) with Pillow and ffmpeg; it does **not** need Chromium or a separate server. It needs internet for text, audio and the font. Only one render runs at a time; rendering can take minutes, and long verses may still exceed Discord upload limits. Rendering is resource-intensive: the upstream estimates roughly 80 MB Python plus ffmpeg’s baseline, in addition to the rest of the bot. A 512 MiB container may be insufficient; increase the limit if it runs out of memory. Output is portrait 720×1280 at 24 fps to reduce resource use. Arabic text appears in short groups; timing and English chunk alignment are approximate, not word-level transcription. See [self-hosting](SELF_HOSTING.md) for dependencies.

### Mushaf and books

`!mushaf` offers the Noor Quran Page API's Madani and IndoPak editions. Pick an edition, click **Go to page**, or use Previous/Next. Madani editions have 604 pages and IndoPak editions 610. `!book` uses the Know Your Creed library, with a second dropdown for the edition or explanation. Book scan numbers can differ from printed page numbers.

Both readers fetch a new image before replacing the current page; a failed load leaves the current page visible. Their images and availability depend on the respective providers.

### Fatwa and text search

`!fatwa` searches al-fatawa.com, tries alternate wording for some questions and shows related results with scholar names and source links. A result can concern a **specific situation different from yours**; select another result or add detail and verify the full source. `!search` uses Quran and hadith search sources; queries and results depend on those services.

## 🎬 Reminder delivery and bookmarks

The default tracked channels in `config.json` are `scholarly_subtitles`, `gardenofilm` and `abu.hashim_1`. Owners can change the stored list with `!chadd` and `!chremove`.

The bot attempts a yt-dlp download (format 18, then 160), using a cookies file if configured. Format 160 may be **video-only and have no audio**. If configured, a Cobalt instance is another fallback. If downloads fail, the bot sends a separate koutube.com URL so Discord can attempt an automatic video preview; preview availability is not guaranteed. YouTube may block datacenter IPs, and cookies or Cobalt may not resolve every failure. See the [hosting guide](SELF_HOSTING.md#troubleshooting) for configuration.

Use the reminder's save button, then `!bookmarks` or `/bookmarks` to browse saved items. The prefix command can rename or remove the most recent item. Bookmarks are stored per user in the database.

## ⭐ Feedback, support and stats

`!feedback` opens a 1–5 rating panel. Write a note, then submit it. The bot sends the review privately to the owner, including the user's ID, username/profile link, rating, note, timestamp and reply command. One successful review per user is permitted every **7 days**. Discord does not offer yellow button styles, so 1–2 are red, 3 grey and 4–5 green. The owner can reply with `!feedback owner <user_id> <message>`; the recipient must allow the bot to DM them.

`!contact` opens a support panel in DM. It allows one active ticket per user; a ticket has a message limit. The owner may reply using its controls or the manual contact command.

`!stats` and `/stats` show a **community rating**: the average of successfully delivered reviews recorded since rating statistics were introduced. Every submitted review counts, including a later weekly review by the same person. Earlier ratings were not saved for stats and cannot be included automatically. Feedback notes are delivered to the owner, not stored in the rating table.

The video counter counts successful reminder uploads or fallback-link sends, including daily posts, once per destination. It does not count bookmark views. On upgrade, the old discovery count is used as an **approximate baseline**; that old value was capped and was not an exact lifetime send count. Counts and ratings require persistent SQLite storage.

## ⚙️ Configuration and hosting

- **`config.json`** contains defaults for bot name/prefix, colours, reminder sources, daily UTC hours and other limits. Server-specific channel/time settings are stored in SQLite.
- **`.env` or environment variables** supply `TOKEN`, `OWNER_ID`, `DB_PATH`, `YTDLP_PATH`, `DENO_PATH`, and optional `COOKIES_PATH`, `COBALT_API_URL` and `COBALT_JWT`.
- **SQLite** stores channel/schedule config, tracked videos and sources, bookmarks, support-ticket state, feedback cooldowns and ratings, and persistent metrics. Do not commit the database, tokens or cookies.
- **Coolify/Docker:** mount persistent storage at `/app/data`, set `DB_PATH=/app/data/reminders.db`, and use one running bot instance to avoid duplicate responses. The supplied Compose file mounts `./data` there.

See [SELF_HOSTING.md](SELF_HOSTING.md) for installation, migrating an old database, environment variables and troubleshooting. See [LICENSE](LICENSE) for the project licence.

## 🌐 External services

Depending on the feature, the bot uses Discord, YouTube/yt-dlp, alquran.cloud, the Fawaz Ahmed Quran and hadith datasets, Quran.com, quranapi.pages.dev, EveryAyah, al-fatawa.com, Sunnah.com search through the Jina reader, the sunnah.com dataset on GitHub (CheeseWithSauce/HadithsJSONFormat), HadeethEnc (English hadith explanations), [Know Your Creed](https://know-your-creed.surge.sh/) and [Noor Quran APIs](https://noor-quran-reader-2026.surge.sh/api/) (Mushaf pages, quiz questions and video rendering). These are third-party services and may change or be unavailable.

### UI and custom emoji

The command guide, Quran reader and hadith reader use standard Discord embeds with dropdowns and buttons attached beneath the embed in tidy rows. The Quran reader paginates longer passages and provides translation, Arabic, copy and reciter controls. Command responses use clean titles, useful fields, and a restrained gold accent; the Help screen has no repeated bot-name banner. The custom icons in `assets/emojis` are a single-tone solid-gold set, including numeral emojis 0–9 for Quran verse labels; the masjid glyph is a real mosque symbol. Lucide line icons carry the included ISC licence, and the Google Material mosque icon carries the included Apache 2.0 licence. `emojis.json` maps the current TazkirahBot application emoji IDs; the old emoji set has been removed. Self-hosters should upload the PNGs to their own application and update the IDs, or remove the file to use neutral fallback glyphs. Application-owned emojis work only in messages from that application.

---

**JazakAllah khair.** Use `!feedback` for suggestions or `!contact` for support.
