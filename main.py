"""TazkirahBot — Main entry point | 512MB/1GB Optimised"""
import os, sys, gc, re, ssl, json, io, logging, sqlite3, time as _time, subprocess
from datetime import datetime, timezone
from contextlib import closing
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

TOKEN = os.getenv("TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
YTDLP = os.getenv("YTDLP_PATH", "/usr/local/bin/yt-dlp")
DENO_PATH = os.getenv("DENO_PATH", "/root/.deno/bin/deno")
COOKIES_PATH = os.getenv("COOKIES_PATH", os.path.join(os.path.dirname(__file__), "cookies.txt"))
COBALT_API = os.getenv("COBALT_API_URL", "")
COBALT_JWT = os.getenv("COBALT_JWT", "")
_BASE = os.path.dirname(__file__)
DB = os.path.join(_BASE, os.getenv("DB_PATH", "reminders.db"))
# If Docker now uses a persistent volume, preserve the previous in-container DB
# when it still exists. SQLite's backup API includes any committed WAL changes.
os.makedirs(os.path.dirname(os.path.abspath(DB)), exist_ok=True)
_LEGACY_DB = os.path.join(_BASE, "reminders.db")
if os.path.abspath(DB) == "/app/data/reminders.db" and not os.path.exists(DB) and os.path.isfile(_LEGACY_DB):
    with sqlite3.connect(f"file:{_LEGACY_DB}?mode=ro", uri=True) as source:
        with sqlite3.connect(DB) as dest:
            source.backup(dest)
EMOJI_FILE = os.path.join(_BASE, "emojis.json")
CONFIG_FILE = os.path.join(_BASE, "config.json")

# ─── CONFIG ──────────────────────────────────────────────────
_CFG = json.load(open(CONFIG_FILE)) if os.path.exists(CONFIG_FILE) else {}
BOT_NAME = _CFG.get("bot", {}).get("name", "TazkirahBot")
PREFIX = _CFG.get("bot", {}).get("prefix", "!")
ACTIVITY = _CFG.get("bot", {}).get("activity", "!reminder | Tazkirah ✦")

_c = _CFG.get("colors", {})
GOLD = int(_c.get("gold", "DAA520"), 16)
TEAL = int(_c.get("teal", "1ABC9C"), 16)
GREEN = int(_c.get("green", "2ECC71"), 16)
RED = int(_c.get("red", "E74C3C"), 16)
PURPLE = int(_c.get("purple", "9B59B6"), 16)
BROWN = int(_c.get("brown", "8B4513"), 16)
BLUE = int(_c.get("blue", "3498DB"), 16)

REM_COOLDOWN = _CFG.get("reminder", {}).get("cooldown_seconds", 10)
MAX_VIDEO_MB = _CFG.get("reminder", {}).get("max_video_size_mb", 25)
MAX_VIDEO_BYTES = MAX_VIDEO_MB * 1_000_000
DEFAULT_CHANNELS = _CFG.get("reminder", {}).get("channels", ["scholarly_subtitles", "gardenofilm", "abu.hashim_1"])

REM_HOUR = _CFG.get("daily", {}).get("reminder_time_utc", 8)
QURAN_HOUR = _CFG.get("daily", {}).get("quran_time_utc", 9)
HADITH_HOUR = _CFG.get("daily", {}).get("hadith_time_utc", 10)
DEFAULT_TRANSLATION = _CFG.get("quran", {}).get("default_translation", "Saheeh International")
HADITH_MAX_CHARS = _CFG.get("hadith", {}).get("max_characters", 2000)
HADITH_RANGE = _CFG.get("hadith", {}).get("daily_range", [1, 5000])
TAFSIR_CHUNK = _CFG.get("tafsir", {}).get("chunk_size", 1900)
_MAX_MERGE_BYTES = _CFG.get("audio", {}).get("max_merge_bytes", 25_000_000)
TICKET_MAX_MSGS = _CFG.get("tickets", {}).get("max_messages", 3)
BM_MAX = _CFG.get("bookmarks", {}).get("max_per_user", 50)
_MAX_SENT = _CFG.get("database", {}).get("sent_table_max_rows", 500)

H = {"User-Agent": "Mozilla/5.0"}

import discord
from discord.ext import commands, tasks
from discord import app_commands
from ui_helpers import FeedbackEmbed, add_note
import urllib.request, random, asyncio, shutil

ADMIN = commands.has_permissions(administrator=True)
ADMIN_S = app_commands.default_permissions(administrator=True)

# ─── APP COMMAND CONTEXTS / INSTALLS (discord.py 2.4+) ───────
# DM_CTX + USER_APP  -> slash command works in servers, bot DMs AND other DMs (user-installed app)
# GUILD_CTX          -> slash command only usable inside servers (bot DMs excluded)
DM_CTX = app_commands.allowed_contexts(guilds=True, dms=True, private_channels=True)
USER_APP = app_commands.allowed_installs(guilds=True, users=True)
GUILD_CTX = app_commands.allowed_contexts(guilds=True, dms=False, private_channels=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger(BOT_NAME)

# ─── EMOJIS ──────────────────────────────────────────────────
_E = json.load(open(EMOJI_FILE)) if os.path.exists(EMOJI_FILE) else {}
_UNICODE_FALLBACK = {
    "mosque": "⌂", "quran": "▤", "star": "✦", "book": "▤", "play": "▶",
    "chart": "▥", "clock": "◷", "check": "✓", "cross": "×", "crown": "♔",
    "sparkle": "✧", "shield": "⬡", "info": "i", "mic": "◉", "bell": "♢",
    "heart": "♡", "lock": "◇", "eye": "◉", "gear": "⚙", "pen": "✎",
    "lamp": "✧", "warn": "!", "share": "↗", "language": "文", "copy": "▣",
    "search": "⌕", "quiz": "?", "video": "▶", "previous": "‹", "next": "›",
    "bmsave": "◇", "bmfill": "✓", "bmsearch": "⌕", "bmtrash": "×",
    "bmrename": "✎", "shuffle": "↝", "prayer": "♡",
}
def e(n):
    # Only use the current application-emoji names. Stale IDs can make Discord
    # reject a whole message containing a button, so old maps fall back safely.
    value = _E.get(n, "")
    expected = rf'<:tazgold_{re.escape(str(n))}:\d+>'
    return value if isinstance(value, str) and re.fullmatch(expected, value) else _UNICODE_FALLBACK.get(n, "")
def pe(n):
    s = e(n)
    if s:
        match = re.fullmatch(r'<:(\w+):(\d+)>', s)
        if match:
            return discord.PartialEmoji(name=match.group(1), id=int(match.group(2)))
    return None

# ─── SSL ─────────────────────────────────────────────────────
_SSL = None
def ssl_ctx():
    global _SSL
    if _SSL is None: _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
    return _SSL

def http_get(url, raw=False):
    try:
        r = urllib.request.Request(url, headers={**H, "Connection": "close"})
        with urllib.request.urlopen(r, timeout=15, context=ssl_ctx()) as resp:
            if raw: return resp.read()
            return json.loads(resp.read()) if resp.status == 200 else None
    except: return None

# ─── DATABASE ────────────────────────────────────────────────
with sqlite3.connect(DB) as c:
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    c.execute("PRAGMA cache_size=-8000")
    c.execute("CREATE TABLE IF NOT EXISTS sent(vid TEXT PRIMARY KEY, title TEXT, url TEXT, channel TEXT, sent TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS channels(handle TEXT PRIMARY KEY)")
    c.execute("CREATE TABLE IF NOT EXISTS config(key TEXT PRIMARY KEY, value TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS tickets(user_id INTEGER PRIMARY KEY, msg_count INTEGER DEFAULT 0, created TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS feedback_cooldowns(user_id INTEGER PRIMARY KEY, sent_at INTEGER NOT NULL)")
    c.execute("CREATE TABLE IF NOT EXISTS feedback_reviews(user_id INTEGER NOT NULL, submitted_at INTEGER NOT NULL, stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5), PRIMARY KEY(user_id, submitted_at))")
    c.execute("CREATE TABLE IF NOT EXISTS metrics(key TEXT PRIMARY KEY, value INTEGER NOT NULL)")
    # Preserve the previously displayed counter as an approximate starting value;
    # the legacy table tracked unique discoveries and was capped, not actual sends.
    c.execute("INSERT OR IGNORE INTO metrics(key, value) SELECT 'videos_sent', COUNT(*) FROM sent")
    c.execute("CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, vid TEXT NOT NULL, title TEXT, custom_title TEXT, url TEXT, channel TEXT, saved TEXT, UNIQUE(user_id, vid))")
    if not c.execute("SELECT COUNT(*) FROM channels").fetchone()[0]:
        for ch in DEFAULT_CHANNELS:
            c.execute("INSERT OR IGNORE INTO channels VALUES(?)", (ch,))
    excess = max(0, c.execute(f"SELECT COUNT(*)-? FROM sent", (_MAX_SENT,)).fetchone()[0])
    if excess > 0: c.execute("DELETE FROM sent WHERE vid IN (SELECT vid FROM sent ORDER BY sent ASC LIMIT ?)", (excess,))
    c.commit()

# DB helpers
def db_chs():
    with sqlite3.connect(DB) as c: return [r[0] for r in c.execute("SELECT handle FROM channels").fetchall()]
def db_add(h):
    with sqlite3.connect(DB) as c: c.execute("INSERT OR IGNORE INTO channels VALUES(?)", (h.strip().lstrip("@"),)); c.commit()
def db_rm(h):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM channels WHERE handle=?", (h.strip().lstrip("@"),)); c.commit()
def db_seen(vid):
    with sqlite3.connect(DB) as c: return c.execute("SELECT 1 FROM sent WHERE vid=?", (vid,)).fetchone() is not None
def db_save(vid, title, url, ch):
    with sqlite3.connect(DB) as c:
        c.execute("INSERT OR IGNORE INTO sent VALUES(?,?,?,?,?)", (vid, title, url, ch, datetime.now(timezone.utc).isoformat()))
        excess = max(0, c.execute(f"SELECT COUNT(*)-? FROM sent", (_MAX_SENT,)).fetchone()[0])
        if excess > 0: c.execute("DELETE FROM sent WHERE vid IN (SELECT vid FROM sent ORDER BY sent ASC LIMIT ?)", (excess,))
        c.commit()
def db_cnt():
    with closing(sqlite3.connect(DB)) as c:
        row = c.execute("SELECT value FROM metrics WHERE key='videos_sent'").fetchone()
        return row[0] if row else 0

def db_video_sent():
    """Count a successful reminder video or fallback link; atomic across writers."""
    try:
        with closing(sqlite3.connect(DB, timeout=10)) as c:
            c.execute("INSERT INTO metrics(key, value) VALUES('videos_sent', 1) ON CONFLICT(key) DO UPDATE SET value=value+1")
            c.commit()
    except sqlite3.Error:
        # Never retry the Discord message merely because counting failed.
        log.exception("Could not persist video-sent metric")

def db_feedback_stats():
    with closing(sqlite3.connect(DB)) as c:
        count, average = c.execute("SELECT COUNT(*), AVG(stars) FROM feedback_reviews").fetchone()
        return count, average
def db_cfg_set(k, v):
    with sqlite3.connect(DB) as c: c.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (k, str(v))); c.commit()
def db_cfg_get(k):
    with sqlite3.connect(DB) as c: r = c.execute("SELECT value FROM config WHERE key=?", (k,)).fetchone()
    return r[0] if r else None
def db_cfg_del(k):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM config WHERE key=?", (k,)); c.commit()
def db_cfg_all(prefix):
    """Return {key: value} for all config keys starting with prefix (e.g. 'daily_channel:')."""
    with sqlite3.connect(DB) as c:
        return {k: v for k, v in c.execute("SELECT key, value FROM config WHERE key LIKE ?", (prefix + "%",)).fetchall()}
def db_bm_save(uid, vid, title, url, channel, custom_title=None):
    with sqlite3.connect(DB) as c:
        c.execute("INSERT OR REPLACE INTO bookmarks(user_id,vid,title,custom_title,url,channel,saved) VALUES(?,?,?,?,?,?,?)",
                  (uid, vid, title, custom_title or title, url, channel, datetime.now(timezone.utc).isoformat()))
        excess = max(0, c.execute(f"SELECT COUNT(*)-? FROM bookmarks WHERE user_id=?", (uid, BM_MAX - 1)).fetchone()[0])
        if excess > 0: c.execute("DELETE FROM bookmarks WHERE id IN (SELECT id FROM bookmarks WHERE user_id=? ORDER BY saved ASC LIMIT ?)", (uid, excess))
        c.commit()
def db_bm_has(uid, vid):
    with sqlite3.connect(DB) as c: return c.execute("SELECT 1 FROM bookmarks WHERE user_id=? AND vid=?", (uid, vid)).fetchone() is not None
def db_bm_remove(uid, vid):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM bookmarks WHERE user_id=? AND vid=?", (uid, vid)); c.commit()
def db_bm_remove_by_id(uid, bmid):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM bookmarks WHERE user_id=? AND id=?", (uid, bmid)); c.commit()
def db_bm_all(uid):
    with sqlite3.connect(DB) as c:
        return [{"id": r[0], "vid": r[1], "title": r[2], "custom_title": r[3], "url": r[4], "channel": r[5], "saved": r[6]}
                for r in c.execute("SELECT id, vid, title, custom_title, url, channel, saved FROM bookmarks WHERE user_id=? ORDER BY saved ASC", (uid,)).fetchall()]
def db_bm_rename(uid, bmid, new_title):
    with sqlite3.connect(DB) as c: c.execute("UPDATE bookmarks SET custom_title=? WHERE user_id=? AND id=?", (new_title, uid, bmid)); c.commit()
def db_ticket_open(uid):
    with sqlite3.connect(DB) as c:
        if c.execute("SELECT 1 FROM tickets WHERE user_id=?", (uid,)).fetchone(): return False
        c.execute("INSERT INTO tickets VALUES(?, 0, ?)", (uid, datetime.now(timezone.utc).isoformat())); c.commit()
        return True
def db_ticket_close(uid):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM tickets WHERE user_id=?", (uid,)); c.commit()
def db_ticket_count(uid):
    with sqlite3.connect(DB) as c: r = c.execute("SELECT msg_count FROM tickets WHERE user_id=?", (uid,)).fetchone()
    return r[0] if r else None
def db_ticket_inc(uid):
    with sqlite3.connect(DB) as c: c.execute("UPDATE tickets SET msg_count = msg_count + 1 WHERE user_id=?", (uid,)); c.commit()

# ─── SHARED DATA ─────────────────────────────────────────────
SNAMES = {1: "Al-Fatihah", 2: "Al-Baqarah", 3: "Aal-E-Imran", 4: "An-Nisa", 5: "Al-Maidah", 6: "Al-An'am", 7: "Al-A'raf", 8: "Al-Anfal", 9: "At-Tawbah", 10: "Yunus", 11: "Hud", 12: "Yusuf", 13: "Ar-Ra'd", 14: "Ibrahim", 15: "Al-Hijr", 16: "An-Nahl", 17: "Al-Isra", 18: "Al-Kahf", 19: "Maryam", 20: "Ta-Ha", 21: "Al-Anbiya", 22: "Al-Hajj", 23: "Al-Mu'minun", 24: "An-Nur", 25: "Al-Furqan", 26: "Ash-Shu'ara", 27: "An-Naml", 28: "Al-Qasas", 29: "Al-Ankabut", 30: "Ar-Rum", 31: "Luqman", 32: "As-Sajdah", 33: "Al-Ahzab", 34: "Saba", 35: "Fatir", 36: "Ya-Sin", 37: "As-Saffat", 38: "Sad", 39: "Az-Zumar", 40: "Ghafir", 41: "Fussilat", 42: "Ash-Shura", 43: "Az-Zukhruf", 44: "Ad-Dukhan", 45: "Al-Jathiyah", 46: "Al-Ahqaf", 47: "Muhammad", 48: "Al-Fath", 49: "Al-Hujurat", 50: "Qaf", 51: "Adh-Dhariyat", 52: "At-Tur", 53: "An-Najm", 54: "Al-Qamar", 55: "Ar-Rahman", 56: "Al-Waqi'ah", 57: "Al-Hadid", 58: "Al-Mujadilah", 59: "Al-Hashr", 60: "Al-Mumtahanah", 61: "As-Saff", 62: "Al-Jumu'ah", 63: "Al-Munafiqun", 64: "At-Taghabun", 65: "At-Talaq", 66: "At-Tahrim", 67: "Al-Mulk", 68: "Al-Qalam", 69: "Al-Haqqah", 70: "Al-Ma'arij", 71: "Nuh", 72: "Al-Jinn", 73: "Al-Muzzammil", 74: "Al-Muddaththir", 75: "Al-Qiyamah", 76: "Al-Insan", 77: "Al-Mursalat", 78: "An-Naba", 79: "An-Nazi'at", 80: "Abasa", 81: "At-Takwir", 82: "Al-Infitar", 83: "Al-Mutaffifin", 84: "Al-Inshiqaq", 85: "Al-Buruj", 86: "At-Tariq", 87: "Al-A'la", 88: "Al-Ghashiyah", 89: "Al-Fajr", 90: "Al-Balad", 91: "Ash-Shams", 92: "Al-Layl", 93: "Ad-Duha", 94: "Ash-Sharh", 95: "At-Tin", 96: "Al-'Alaq", 97: "Al-Qadr", 98: "Al-Bayyinah", 99: "Az-Zalzalah", 100: "Al-'Adiyat", 101: "Al-Qari'ah", 102: "At-Takathur", 103: "Al-'Asr", 104: "Al-Humazah", 105: "Al-Fil", 106: "Quraysh", 107: "Al-Ma'un", 108: "Al-Kawthar", 109: "Al-Kafirun", 110: "An-Nasr", 111: "Al-Masad", 112: "Al-Ikhlas", 113: "Al-Falaq", 114: "An-Nas"}

RECITERS = {"Yasser Al-Dossari": "Yasser_Ad-Dussary_128kbps", "Abdul Basit (Murattal)": "Abdul_Basit_Murattal_192kbps",
    "Mishary Al-Afasy": "Alafasy_128kbps", "Sudais": "Abdurrahmaan_As-Sudais_192kbps",
    "Abu Bakr Al-Shatri": "Abu_Bakr_Ash-Shaatree_128kbps", "Hani Ar-Rifai": "Hani_Rifai_192kbps",
    "Nasser Al-Qatami": "Nasser_Alqatami_128kbps", "Mahmoud Al-Husary": "Husary_128kbps"}

# Verse count per surah (index 0 = Surah 1 Al-Fatihah)
AYAH_COUNTS = [7, 286, 200, 176, 120, 165, 206, 75, 129, 109, 123, 111, 43, 52, 99, 128, 111, 110, 98, 135,
    112, 78, 118, 64, 77, 227, 93, 88, 69, 60, 34, 30, 73, 54, 45, 83, 182, 88, 75, 85, 54, 53, 89, 59, 37, 35,
    38, 29, 18, 45, 60, 49, 62, 55, 78, 96, 29, 22, 24, 13, 14, 11, 11, 18, 12, 12, 30, 52, 52, 44, 28, 28, 20,
    56, 40, 31, 50, 40, 46, 42, 29, 19, 36, 25, 22, 17, 19, 26, 30, 20, 15, 21, 11, 8, 8, 19, 5, 8, 8, 11, 11,
    8, 3, 9, 5, 4, 7, 3, 6, 3, 5, 4, 5, 6]

def ayah_max(surah):
    return AYAH_COUNTS[surah - 1] if 1 <= surah <= 114 else 0

def ref_next(surah, ayah):
    """Next verse ref, crossing surah boundaries. None at 114:6."""
    if ayah < ayah_max(surah): return surah, ayah + 1
    return (surah + 1, 1) if surah < 114 else None

def ref_prev(surah, ayah):
    """Previous verse ref, crossing surah boundaries. None at 1:1."""
    if ayah > 1: return surah, ayah - 1
    return (surah - 1, ayah_max(surah - 1)) if surah > 1 else None

from collections import defaultdict
_RL = defaultdict(lambda: 0.0)
def rate_check(uid, cmd, cooldown=REM_COOLDOWN):
    key = f"{uid}:{cmd}"
    now = _time.time()
    last = _RL[key]
    if now - last < cooldown: return False
    _RL[key] = now
    return True

def koutube_url(url):
    """Replace youtube.com with koutube.com so the link auto-embeds as a playable video."""
    return url.replace("youtube.com", "koutube.com", 1) if url else url

# ═══════ BOT SETUP ═══════
class FeedbackContext(commands.Context):
    async def send(self, content=None, **kwargs):
        # Embeds and Components V2 cards carry the prompt in their footer. For
        # plain text, append it; preserve bare video URLs for Discord previews.
        if (not kwargs.get('embed') and not kwargs.get('embeds')
                and not isinstance(kwargs.get('view'), discord.ui.LayoutView)):
            content = add_note(content)
        return await super().send(content, **kwargs)

class TazkirahBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default(); intents.message_content = True; intents.members = True
        super().__init__(command_prefix=PREFIX, intents=intents, help_command=None, case_insensitive=True)
        # Report slash-command failures to the user as well as logging them.
        self.tree.on_error = self.on_app_command_error

    async def get_context(self, origin, /, *, cls=FeedbackContext):
        return await super().get_context(origin, cls=cls)

    async def setup_hook(self):
        from reminder import setup_reminder
        from commands import setup_commands
        setup_reminder(self)
        setup_commands(self)
        try: log.info("%d slash cmds", len(await self.tree.sync()))
        except Exception as ex: log.error("sync: %s", ex)

    async def on_message(self, msg):
        if msg.author.bot: return
        await self.process_commands(msg)

    async def on_ready(self):
        log.info("%s - %d servers", self.user, len(self.guilds))
        try:
            for f in os.listdir("/tmp"):
                if f.startswith("tzr_"): os.remove(os.path.join("/tmp", f))
        except: pass
        try:
            pycache = os.path.join(_BASE, "__pycache__")
            if os.path.exists(pycache): shutil.rmtree(pycache)
        except: pass
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name=ACTIVITY))

    async def on_guild_join(self, guild: discord.Guild):
        log.info("Joined guild: %s (%d members)", guild.name, guild.member_count)
        ch = guild.system_channel
        if not ch:
            for c in guild.text_channels:
                if c.permissions_for(guild.me).send_messages: ch = c; break
        if not ch: return
        inviter = None
        try:
            async for entry in guild.audit_logs(limit=5, action=discord.AuditLogAction.bot_add):
                if entry.target == self.user: inviter = entry.user; break
        except: pass
        banner_path = os.path.join(_BASE, "welcome_banner.gif")
        banner_file = discord.File(banner_path, "welcome.gif") if os.path.exists(banner_path) else None
        nl = chr(10)
        emb = FeedbackEmbed(title=f"{e('mosque')}  Welcome to {BOT_NAME}!",
            description=f"*Alhamdulillah — authentic Islamic reminders from Quran & Sunnah, now in **{guild.name}**.*",
            colour=GOLD, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{e('quran')}  Quick Start", value=nl.join([
            f"{e('play')} `{PREFIX}reminder` — Islamic short video", f"{e('star')} `{PREFIX}hadith Bukhari 1` — Authentic Hadith",
            f"{e('quran')} `{PREFIX}quran 17:9` — Quran with audio", f"{e('book')} `{PREFIX}tafsir 2 255 en` — Tafsir",
            f"{e('sparkle')} `{PREFIX}dhikr` — Random dhikr", f"{e('chart')} `{PREFIX}stats` — Bot statistics",
        ]), inline=False)
        emb.add_field(name=f"{e('crown')}  Features", value=nl.join([
            f"{e('mic')} 8 reciters + audio", f"{e('book')} 10 tafsir editions", f"{e('language')} 12 translations",
            f"{e('bmsave')} Bookmarks + titles", f"{e('clock')} Auto daily reminders, Quran & Hadith",
        ]), inline=False)
        emb.set_image(url="attachment://welcome.gif")
        emb.set_footer(text=f"JazakAllah Khair for inviting me! • {BOT_NAME}")
        ping_text = f">>> Welcome {inviter.mention}!" if inviter else ""
        from commands import WelcomeSetupView
        if banner_file: await ch.send(content=ping_text, embed=emb, file=banner_file, view=WelcomeSetupView())
        else: await ch.send(content=ping_text, embed=emb, view=WelcomeSetupView())

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.MissingRequiredArgument):
            cmd = ctx.command.name if ctx.command else "command"
            if cmd == "chadd": msg = f"`{PREFIX}chadd @channel_handle`"
            elif cmd == "chremove": msg = f"`{PREFIX}chremove @channel_handle`"
            elif cmd == "dailychannel": msg = f"`{PREFIX}dailychannel #channel` or `{PREFIX}dailychannel off`"
            elif cmd == "quranchannel": msg = f"`{PREFIX}quranchannel #channel` or `{PREFIX}quranchannel off`"
            elif cmd == "hadithchannel": msg = f"`{PREFIX}hadithchannel #channel` or `{PREFIX}hadithchannel off`"
            else: msg = f"Missing argument. Try `{PREFIX}help {cmd}`"
            await ctx.send(embed=FeedbackEmbed(title=f"{e('cross')} Usage", description=msg, colour=RED))
            return

        name = ctx.command.qualified_name if ctx.command else "unknown"
        original = getattr(error, "original", error)
        if isinstance(error, commands.CommandOnCooldown):
            message = f"Please wait {error.retry_after:.1f} seconds before trying that command again."
        elif isinstance(error, (commands.MissingPermissions, commands.BotMissingPermissions)):
            message = "You or the bot do not have the permissions required for that command."
        elif isinstance(error, commands.CheckFailure):
            message = "You do not have access to that command."
        elif isinstance(error, commands.UserInputError):
            message = f"Please check the command format. Try `{PREFIX}help {name}`."
        else:
            log.error("Prefix command %s failed: %s", name, original,
                      exc_info=(type(original), original, original.__traceback__))
            message = "Sorry, that command failed unexpectedly. Please try again shortly."
        try:
            await ctx.send(add_note(message))
        except Exception:
            log.exception("Could not send the error notice for prefix command %s", name)

    async def on_app_command_error(self, interaction, error):
        command = getattr(interaction, "command", None)
        name = getattr(command, "qualified_name", "unknown")
        original = getattr(error, "original", error)
        if isinstance(error, app_commands.CommandOnCooldown):
            message = f"Please wait {error.retry_after:.1f} seconds before trying that command again."
        elif isinstance(error, app_commands.CheckFailure):
            message = "You do not have access to that command."
        else:
            log.error("Slash command %s failed: %s", name, original,
                      exc_info=(type(original), original, original.__traceback__))
            message = "Sorry, that command failed unexpectedly. Please try again shortly."
        content = add_note(message)
        try:
            if interaction.response.is_done():
                await interaction.followup.send(content, ephemeral=True,
                    allowed_mentions=discord.AllowedMentions.none())
            else:
                await interaction.response.send_message(content, ephemeral=True,
                    allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            log.exception("Could not send the error notice for slash command %s", name)

if __name__ == "__main__":
    log.info("Starting %s...", BOT_NAME)
    bot = TazkirahBot()
    try: bot.run(TOKEN, log_handler=None)
    except Exception as ex: log.critical("%s", ex)
