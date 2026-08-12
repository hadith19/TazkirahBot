"""TazkirahBot — Reminder module: yt-dlp download, YouTube shorts scrapers, bookmark view"""
import os, gc, io, re, random, asyncio, logging, subprocess
from datetime import datetime, timezone
import discord
from discord.ext import commands, tasks

import main as m

log = logging.getLogger(m.BOT_NAME)

# ─── YOUTUBE SCRAPING ────────────────────────────────────────
def yt_get(url):
    try:
        import urllib.request
        req = urllib.request.Request(url, headers=m.H)
        with urllib.request.urlopen(req, timeout=10, context=m.ssl_ctx()) as resp:
            return resp.read().decode() if resp.status == 200 else None
    except: return None

def yt_shorts(ch):
    h = yt_get(f"https://www.youtube.com/@{ch}/shorts")
    if not h: return []
    return list(set(re.findall(r"\/shorts\/([A-Za-z0-9_-]{11})", h)))

def yt_title(vid):
    h = yt_get(f"https://www.youtube.com/shorts/{vid}")
    if not h: return "Islamic Reminder"
    m = re.search(r"<title>([^<]+)</title>", h)
    return m.group(1).replace(" - YouTube", "").strip()[:200] if m else "Islamic Reminder"

def yt_dl(vid):
    """Download a YouTube short with audio+video. Format 18 (360p+audio) first, then 160 (144p video-only) fallback."""
    fp = f"/tmp/tzr_{vid}.mp4"
    try:
        if os.path.exists(fp): os.remove(fp)
    except: pass
    url = f"https://www.youtube.com/shorts/{vid}"
    deno_bin = m.DENO_PATH
    deno_dir = os.path.dirname(deno_bin)
    env = {"PATH": deno_dir + ":" + os.environ.get("PATH", ""),
           "HOME": os.environ.get("HOME", os.path.expanduser("~")),
           "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", os.path.join(os.path.expanduser("~"), ".cache"))}

    # Format 18 = 360p H.264 + AAC audio (plays with sound, ~5-12MB)
    # Format 160 = 144p video-only (no audio, ~1-2MB, fallback)
    for fmt in ["18", "160"]:
        try:
            if os.path.exists(fp): os.remove(fp)
        except: pass
        try:
            r = subprocess.run([m.YTDLP, "-f", fmt,
                "--js-runtimes", f"deno:{deno_bin}",
                "--remote-components", "ejs:github",
                "--no-playlist", "--no-cache-dir", "--rm-cache-dir",
                "-o", fp, url], capture_output=True, timeout=30, env=env)
            if os.path.exists(fp) and os.path.getsize(fp) > 500:
                sz = os.path.getsize(fp)
                if sz < m.MAX_VIDEO_BYTES:
                    log.info("yt-dl OK: %d bytes (%s)", sz, fmt)
                    return fp
                else:
                    log.info("yt-dl TOO BIG: %d bytes (%s)", sz, fmt)
                    try: os.remove(fp)
                    except: pass
        except Exception as ex:
            log.info("yt-dl try fail (%s): %s", fmt, str(ex)[:60])
    return None

def yt_discover():
    for ch in random.sample(m.db_chs(), len(m.db_chs())):
        vids = yt_shorts(ch)
        for vid in vids:
            if m.db_seen(vid): continue
            t = yt_title(vid); u = f"https://youtube.com/shorts/{vid}"
            m.db_save(vid, t, u, ch)
            return {"vid": vid, "title": t, "url": u, "channel": ch}
    import sqlite3
    with sqlite3.connect(m.DB) as c:
        r = c.execute("SELECT vid, title, url, channel FROM sent ORDER BY sent ASC LIMIT 1").fetchone()
    if r: return {"vid": r[0], "title": r[1], "url": r[2], "channel": r[3]}
    return None

async def fetch_video():
    v = await asyncio.get_event_loop().run_in_executor(None, yt_discover)
    return v or {"vid": "dQw4w9WgXcQ", "title": "Islamic Reminder", "url": "https://youtube.com/shorts/dQw4w9WgXcQ", "channel": "fallback"}

# ─── REMINDER VIEW ───────────────────────────────────────────
class ReminderView(discord.ui.View):
    def __init__(self, v, saved=False):
        super().__init__(timeout=300)
        self.v = v
        if saved:
            self.add_item(discord.ui.Button(label="✅ Saved", style=discord.ButtonStyle.success, disabled=True))
        else:
            btn = discord.ui.Button(label="🔖 Save", style=discord.ButtonStyle.primary)
            btn.callback = self.on_bookmark
            self.add_item(btn)

    async def on_bookmark(self, i: discord.Interaction):
        await i.response.defer()
        if m.db_bm_has(i.user.id, self.v["vid"]):
            m.db_bm_remove(i.user.id, self.v["vid"])
            await i.edit_original_response(view=ReminderView(self.v, saved=False))
            await i.followup.send(f"{m.e('cross')} Removed from bookmarks.", ephemeral=True)
        else:
            m.db_bm_save(i.user.id, self.v["vid"], self.v["title"], self.v["url"], self.v["channel"])
            await i.edit_original_response(view=ReminderView(self.v, saved=True))
            await i.followup.send(f"{m.e('check')} Bookmarked! View with `!bookmarks`.", ephemeral=True)

# ─── DO REMINDER ─────────────────────────────────────────────
async def do_reminder(target, is_ctx):
    v = await fetch_video()
    emb = discord.Embed(title=f"{m.e('mosque')} Islamic Reminder", description=v["title"], colour=m.GOLD, timestamp=datetime.now(timezone.utc))
    emb.add_field(name=f"{m.e('play')} Source", value=f"[@{v['channel']}]({v['url']})")
    emb.set_footer(text="TazkirahBot • Qur'an & Sunnah")

    fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, v["vid"])
    sent = False
    if fp and os.path.exists(fp):
        sz = os.path.getsize(fp)
        if 500 < sz < 25_000_000:
            try:
                fl = discord.File(fp, "reminder.mp4")
                if is_ctx: await target.reply(embed=emb, file=fl, view=ReminderView(v))
                else: await target.followup.send(embed=emb, file=fl, view=ReminderView(v))
                sent = True
                log.info("video sent: %d bytes for %s", sz, v["vid"])
            except Exception as ex:
                log.error("video send fail: %s", str(ex)[:100])
        else:
            log.warning("video size out of range: %d bytes", sz)

    if not sent:
        log.info("video fallback URL for %s (%d bytes)", v["vid"], os.path.getsize(fp) if fp else 0)
        if is_ctx: await target.reply(embed=emb, content=v["url"], view=ReminderView(v))
        else: await target.followup.send(embed=emb, content=v["url"], view=ReminderView(v))

    try:
        if fp and os.path.exists(fp): os.remove(fp)
    except: pass
    gc.collect()

async def ack_embed(ctx, label):
    emb = discord.Embed(description=f"⏳ **{label}** — please wait...", colour=m.TEAL)
    return await ctx.send(embed=emb)

# ─── COMMANDS ────────────────────────────────────────────────
def setup_reminder(bot):
    @bot.command(name="reminder", aliases=["remind", "r", "next"])
    async def p_rem(ctx):
        if not m.rate_check(ctx.author.id, "reminder", m.REM_COOLDOWN):
            return await ctx.send(embed=discord.Embed(title=f"{m.e('clock')} Slow down!",
                description="Wait 10 seconds between reminders.", colour=m.RED), delete_after=5)
        ack = await ack_embed(ctx, "Finding a reminder for you...")
        await do_reminder(ctx, True)
        try: await ack.delete()
        except: pass

    @bot.tree.command(name="reminder", description="▶️ Get a random Islamic reminder video")
    async def s_rem(i: discord.Interaction):
        await i.response.defer(); await do_reminder(i, False)
