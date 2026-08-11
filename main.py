"""TazkirahBot — Main entry point | 512MB/1GB Optimised"""
import os, sys, gc, re, ssl, json, io, logging, sqlite3, time as _time, subprocess
from datetime import datetime, timezone
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

TOKEN = os.getenv("TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "0"))
YTDLP = os.getenv("YTDLP_PATH", "/usr/local/bin/yt-dlp")
DENO_PATH = os.getenv("DENO_PATH", "/home/user/.deno/bin/deno")
_BASE = os.path.dirname(__file__)
DB = os.path.join(_BASE, os.getenv("DB_PATH", "reminders.db"))
EMOJI_FILE = os.path.join(_BASE, "emojis.json")

import discord
from discord.ext import commands, tasks
from discord import app_commands
import urllib.request, random, asyncio, shutil

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s", datefmt="%H:%M:%S")
log = logging.getLogger("TazkirahBot")

# ─── EMOJIS ──────────────────────────────────────────────────
_E = json.load(open(EMOJI_FILE)) if os.path.exists(EMOJI_FILE) else {}
_UNICODE_FALLBACK = {
    "mosque": "🕌", "quran": "📖", "star": "⭐", "book": "📚", "play": "▶️",
    "chart": "📊", "clock": "⏳", "check": "✅", "cross": "❌", "crown": "👑",
    "sparkle": "✨", "shield": "🛡️", "info": "ℹ️", "mic": "🎙️", "bell": "🔔",
    "heart": "💚", "lock": "🔒", "eye": "👁️", "gear": "⚙️", "pen": "✏️",
    "lamp": "🏮", "warn": "⚠️", "share": "📤",
}
def e(n):
    return _E.get(n, _UNICODE_FALLBACK.get(n, ""))
def pe(n):
    s = _E.get(n, "")
    if s:
        m = re.match(r'<a?:(\w+):(\d+)>', s)
        if m: return discord.PartialEmoji(name=m.group(1), id=int(m.group(2)), animated=s.startswith('<a:'))
    return None

# ─── CONSTANTS ───────────────────────────────────────────────
GOLD = 0xDAA520; TEAL = 0x1ABC9C; GREEN = 0x2ECC71; RED = 0xE74C3C
PURPLE = 0x9B59B6; BROWN = 0x8B4513; BLUE = 0x3498DB
H = {"User-Agent": "Mozilla/5.0"}
_MAX_SENT = 500
_MAX_MERGE_BYTES = 25_000_000
ADMIN = commands.has_permissions(administrator=True)
ADMIN_S = app_commands.default_permissions(administrator=True)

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
    c.execute("CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, vid TEXT NOT NULL, title TEXT, custom_title TEXT, url TEXT, channel TEXT, saved TEXT, UNIQUE(user_id, vid))")
    if not c.execute("SELECT COUNT(*) FROM channels").fetchone()[0]:
        for ch in ["scholarly_subtitles", "gardenofilm", "abu.hashim_1"]:
            c.execute("INSERT OR IGNORE INTO channels VALUES(?)", (ch,))
    excess = max(0, c.execute("SELECT COUNT(*)-? FROM sent", (_MAX_SENT,)).fetchone()[0])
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
        excess = max(0, c.execute("SELECT COUNT(*)-? FROM sent", (_MAX_SENT,)).fetchone()[0])
        if excess > 0: c.execute("DELETE FROM sent WHERE vid IN (SELECT vid FROM sent ORDER BY sent ASC LIMIT ?)", (excess,))
        c.commit()
def db_cnt():
    with sqlite3.connect(DB) as c: return c.execute("SELECT COUNT(*) FROM sent").fetchone()[0]
def db_cfg_set(k, v):
    with sqlite3.connect(DB) as c: c.execute("INSERT OR REPLACE INTO config VALUES(?,?)", (k, str(v))); c.commit()
def db_cfg_get(k):
    with sqlite3.connect(DB) as c: r = c.execute("SELECT value FROM config WHERE key=?", (k,)).fetchone()
    return r[0] if r else None
def db_cfg_del(k):
    with sqlite3.connect(DB) as c: c.execute("DELETE FROM config WHERE key=?", (k,)); c.commit()
def db_bm_save(uid, vid, title, url, channel, custom_title=None):
    with sqlite3.connect(DB) as c:
        c.execute("INSERT OR REPLACE INTO bookmarks(user_id,vid,title,custom_title,url,channel,saved) VALUES(?,?,?,?,?,?,?)",
                  (uid, vid, title, custom_title or title, url, channel, datetime.now(timezone.utc).isoformat()))
        excess = max(0, c.execute("SELECT COUNT(*)-50 FROM bookmarks WHERE user_id=?", (uid,)).fetchone()[0])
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
    with sqlite3.connect(DB) as c:
        r = c.execute("SELECT msg_count FROM tickets WHERE user_id=?", (uid,)).fetchone()
        return r[0] if r else None
def db_ticket_inc(uid):
    with sqlite3.connect(DB) as c: c.execute("UPDATE tickets SET msg_count = msg_count + 1 WHERE user_id=?", (uid,)); c.commit()

# ─── SHARED DATA ─────────────────────────────────────────────
SNAMES = {1: "Al-Fatihah", 2: "Al-Baqarah", 3: "Aal-E-Imran", 4: "An-Nisa", 5: "Al-Maidah", 6: "Al-An'am", 7: "Al-A'raf", 8: "Al-Anfal", 9: "At-Tawbah", 10: "Yunus", 11: "Hud", 12: "Yusuf", 13: "Ar-Ra'd", 14: "Ibrahim", 15: "Al-Hijr", 16: "An-Nahl", 17: "Al-Isra", 18: "Al-Kahf", 19: "Maryam", 20: "Ta-Ha", 21: "Al-Anbiya", 22: "Al-Hajj", 23: "Al-Mu'minun", 24: "An-Nur", 25: "Al-Furqan", 26: "Ash-Shu'ara", 27: "An-Naml", 28: "Al-Qasas", 29: "Al-Ankabut", 30: "Ar-Rum", 31: "Luqman", 32: "As-Sajdah", 33: "Al-Ahzab", 34: "Saba", 35: "Fatir", 36: "Ya-Sin", 37: "As-Saffat", 38: "Sad", 39: "Az-Zumar", 40: "Ghafir", 41: "Fussilat", 42: "Ash-Shura", 43: "Az-Zukhruf", 44: "Ad-Dukhan", 45: "Al-Jathiyah", 46: "Al-Ahqaf", 47: "Muhammad", 48: "Al-Fath", 49: "Al-Hujurat", 50: "Qaf", 51: "Adh-Dhariyat", 52: "At-Tur", 53: "An-Najm", 54: "Al-Qamar", 55: "Ar-Rahman", 56: "Al-Waqi'ah", 57: "Al-Hadid", 58: "Al-Mujadilah", 59: "Al-Hashr", 60: "Al-Mumtahanah", 61: "As-Saff", 62: "Al-Jumu'ah", 63: "Al-Munafiqun", 64: "At-Taghabun", 65: "At-Talaq", 66: "At-Tahrim", 67: "Al-Mulk", 68: "Al-Qalam", 69: "Al-Haqqah", 70: "Al-Ma'arij", 71: "Nuh", 72: "Al-Jinn", 73: "Al-Muzzammil", 74: "Al-Muddaththir", 75: "Al-Qiyamah", 76: "Al-Insan", 77: "Al-Mursalat", 78: "An-Naba", 79: "An-Nazi'at", 80: "Abasa", 81: "At-Takwir", 82: "Al-Infitar", 83: "Al-Mutaffifin", 84: "Al-Inshiqaq", 85: "Al-Buruj", 86: "At-Tariq", 87: "Al-A'la", 88: "Al-Ghashiyah", 89: "Al-Fajr", 90: "Al-Balad", 91: "Ash-Shams", 92: "Al-Layl", 93: "Ad-Duha", 94: "Ash-Sharh", 95: "At-Tin", 96: "Al-'Alaq", 97: "Al-Qadr", 98: "Al-Bayyinah", 99: "Az-Zalzalah", 100: "Al-'Adiyat", 101: "Al-Qari'ah", 102: "At-Takathur", 103: "Al-'Asr", 104: "Al-Humazah", 105: "Al-Fil", 106: "Quraysh", 107: "Al-Ma'un", 108: "Al-Kawthar", 109: "Al-Kafirun", 110: "An-Nasr", 111: "Al-Masad", 112: "Al-Ikhlas", 113: "Al-Falaq", 114: "An-Nas"}

RECITERS = {"Yasser Al-Dossari": "Yasser_Ad-Dussary_128kbps", "Abdul Basit (Murattal)": "Abdul_Basit_Murattal_192kbps",
    "Mishary Al-Afasy": "Alafasy_128kbps", "Sudais": "Abdurrahmaan_As-Sudais_192kbps",
    "Abu Bakr Al-Shatri": "Abu_Bakr_Ash-Shaatree_128kbps", "Hani Ar-Rifai": "Hani_Rifai_192kbps",
    "Nasser Al-Qatami": "Nasser_Alqatami_128kbps", "Mahmoud Al-Husary": "Husary_128kbps"}

from collections import defaultdict
_RL = defaultdict(lambda: 0.0)
def rate_check(uid, cmd, cooldown=5):
    key = f"{uid}:{cmd}"
    now = _time.time()
    last = _RL[key]
    if now - last < cooldown: return False
    _RL[key] = now
    return True

# ═══════ BOT SETUP ═══════
class TazkirahBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default(); intents.message_content = True; intents.members = True
        super().__init__(command_prefix="!", intents=intents, help_command=None)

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
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="!reminder | 🕌 Tazkirah"))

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
        emb = discord.Embed(title=f"{e('mosque')}  Welcome to TazkirahBot!",
            description=f"*Alhamdulillah — authentic Islamic reminders from Quran & Sunnah, now in **{guild.name}**.*",
            colour=GOLD, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{e('quran')}  Quick Start", value=nl.join([
            f"{e('play')} `!reminder` — Islamic short video", f"{e('star')} `!hadith Bukhari 1` — Authentic Hadith",
            f"{e('quran')} `!quran 17:9` — Quran with audio", f"{e('book')} `!tafsir 2 255 en` — Tafsir",
            f"{e('sparkle')} `!dhikr` — Random dhikr", f"{e('chart')} `!stats` — Bot statistics",
        ]), inline=False)
        emb.add_field(name=f"{e('crown')}  Features", value=nl.join([
            f"{e('mic')} 8 reciters + audio", f"{e('book')} 10 tafsir editions", "📖 12 translations",
            "🔖 Bookmarks + titles", "📅 Auto daily reminders, Quran & Hadith",
        ]), inline=False)
        emb.set_image(url="attachment://welcome.gif")
        emb.set_footer(text="JazakAllah Khair for inviting me! • TazkirahBot")
        ping_text = f">>> Welcome {inviter.mention}! 🕌" if inviter else ""
        from commands import WelcomeSetupView
        if banner_file: await ch.send(content=ping_text, embed=emb, file=banner_file, view=WelcomeSetupView())
        else: await ch.send(content=ping_text, embed=emb, view=WelcomeSetupView())

    async def on_command_error(self, ctx, error):
        if isinstance(error, commands.MissingRequiredArgument):
            cmd = ctx.command.name
            if cmd == "chadd": msg = "`!chadd @channel_handle`"
            elif cmd == "chremove": msg = "`!chremove @channel_handle`"
            elif cmd == "dailychannel": msg = "`!dailychannel #channel` or `!dailychannel off`"
            elif cmd == "quranchannel": msg = "`!quranchannel #channel` or `!quranchannel off`"
            elif cmd == "hadithchannel": msg = "`!hadithchannel #channel` or `!hadithchannel off`"
            else: msg = f"Missing argument. Try `!help {cmd}`"
            await ctx.send(embed=discord.Embed(title=f"{e('cross')} Usage", description=msg, colour=RED))
        else:
            log.error("cmd error: %s", error)

if __name__ == "__main__":
    log.info("Starting TazkirahBot...")
    bot = TazkirahBot()
    try: bot.run(TOKEN, log_handler=None)
    except Exception as ex: log.critical("%s", ex)
