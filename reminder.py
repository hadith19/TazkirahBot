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
    except Exception as ex:
        log.warning("yt_get fail: %s", str(ex)[:80])
        return None

def yt_shorts(ch):
    h = yt_get(f"https://www.youtube.com/@{ch}/shorts")
    if not h:
        log.warning("yt_shorts fail: no HTML for @%s", ch)
        return []
    ids = list(set(re.findall(r"\/shorts\/([A-Za-z0-9_-]{11})", h)))
    log.info("yt_shorts: %d videos from @%s", len(ids), ch)
    return ids

def yt_title(vid):
    h = yt_get(f"https://www.youtube.com/shorts/{vid}")
    if not h:
        log.warning("yt_title fail: no HTML for %s", vid)
        return "Islamic Reminder"
    m2 = re.search(r"<title>([^<]+)</title>", h)
    title = m2.group(1).replace(" - YouTube", "").strip()[:200] if m2 else "Islamic Reminder"
    log.info("yt_title: %s -> %s", vid, title[:80])
    return title

def yt_dl(vid):
    """Download a YouTube short with layered fallback strategies to dodge datacenter-IP blocks."""
    fp = f"/tmp/tzr_{vid}.mp4"
    try:
        if os.path.exists(fp): os.remove(fp)
    except Exception as ex:
        log.warning("yt-dl pre-cleanup fail: %s", ex)

    url = f"https://www.youtube.com/shorts/{vid}"
    deno_bin = m.DENO_PATH
    deno_dir = os.path.dirname(deno_bin)
    env = {"PATH": deno_dir + ":" + os.environ.get("PATH", ""),
           "HOME": os.environ.get("HOME", os.path.expanduser("~")),
           "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", os.path.join(os.path.expanduser("~"), ".cache"))}

    log.info("yt-dl START: vid=%s deno_bin=%s exists=%s HOME=%s YTDLP=%s MAX=%d",
             vid, deno_bin, os.path.exists(deno_bin), env["HOME"], m.YTDLP, m.MAX_VIDEO_BYTES)

    has_cookies = os.path.exists(m.COOKIES_PATH)

    # Layered strategies: cookies first, then alternate player clients, then mweb, then IPv6
    strategies = []
    if has_cookies:
        strategies.append(("cookies", ["--cookies", m.COOKIES_PATH], []))
    strategies += [
        ("android,ios,tv", [], ["--extractor-args", "youtube:player_client=android,ios,tv"]),
        ("mweb", [], ["--extractor-args", "youtube:player_client=mweb"]),
        ("force-ipv6", [], ["--force-ipv6"]),
    ]

    for strat_name, cookie_args, strat_args in strategies:
        log.info("yt-dl STRATEGY: %s", strat_name)
        for fmt in ["18", "160"]:
            try:
                if os.path.exists(fp): os.remove(fp)
            except Exception as ex:
                log.warning("yt-dl pre-remove fail (%s/%s): %s", strat_name, fmt, ex)
            try:
                cmd = [m.YTDLP, "-f", fmt,
                       "--js-runtimes", f"deno:{deno_bin}",
                       "--remote-components", "ejs:github",
                       *cookie_args,
                       *strat_args,
                       "--no-playlist", "--no-cache-dir", "--rm-cache-dir",
                       "-o", fp, url]
                log.info("yt-dl RUN (%s/%s): %s", strat_name, fmt, " ".join(cmd))
                r = subprocess.run(cmd, capture_output=True, timeout=25, env=env)
                stderr_tail = (r.stderr.decode(errors="replace").strip()[-200:] if r.stderr else "(none)")
                log.info("yt-dl EXIT (%s/%s): rc=%d | %s", strat_name, fmt, r.returncode, stderr_tail[-100:])

                if os.path.exists(fp):
                    sz = os.path.getsize(fp)
                    log.info("yt-dl FILE (%s/%s): %d bytes", strat_name, fmt, sz)
                    if sz > 500:
                        if sz < m.MAX_VIDEO_BYTES:
                            log.info("yt-dl ACCEPT (%s/%s): %d bytes", strat_name, fmt, sz)
                            return fp
                        else:
                            log.warning("yt-dl REJECT TOO BIG (%s/%s): %d bytes (limit %d)", strat_name, fmt, sz, m.MAX_VIDEO_BYTES)
                            try: os.remove(fp)
                            except: pass
                    else:
                        log.warning("yt-dl REJECT TOO SMALL (%s/%s): %d bytes", strat_name, fmt, sz)
                        try: os.remove(fp)
                        except: pass
                else:
                    log.warning("yt-dl NO FILE (%s/%s): output not found", strat_name, fmt)
            except subprocess.TimeoutExpired:
                log.error("yt-dl TIMEOUT (%s/%s): 25s limit exceeded", strat_name, fmt)
            except Exception as ex:
                log.error("yt-dl CRASH (%s/%s): %s", strat_name, fmt, ex)

    log.error("yt-dl EXHAUSTED: all strategies+formats failed for %s", vid)
    return None

def yt_discover():
    chs = m.db_chs()
    log.info("yt_discover: scanning %d channels", len(chs))
    for ch in random.sample(chs, len(chs)):
        vids = yt_shorts(ch)
        for vid in vids:
            if m.db_seen(vid):
                log.info("yt_discover: skipping seen %s", vid)
                continue
            t = yt_title(vid); u = f"https://youtube.com/shorts/{vid}"
            m.db_save(vid, t, u, ch)
            log.info("yt_discover: new %s from @%s", vid, ch)
            return {"vid": vid, "title": t, "url": u, "channel": ch}
    log.warning("yt_discover: no new videos, recycling oldest")
    import sqlite3
    with sqlite3.connect(m.DB) as c:
        r = c.execute("SELECT vid, title, url, channel FROM sent ORDER BY sent ASC LIMIT 1").fetchone()
    if r: return {"vid": r[0], "title": r[1], "url": r[2], "channel": r[3]}
    return None

async def fetch_video():
    v = await asyncio.get_event_loop().run_in_executor(None, yt_discover)
    fallback = v or {"vid": "dQw4w9WgXcQ", "title": "Islamic Reminder",
                     "url": "https://youtube.com/shorts/dQw4w9WgXcQ", "channel": "fallback"}
    log.info("fetch_video: %s | %s", fallback["vid"], fallback["title"][:60])
    return fallback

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
            await i.followup.send(f"{m.e('check')} Bookmarked! View with !bookmarks.", ephemeral=True)

# ─── DO REMINDER ─────────────────────────────────────────────
async def do_reminder(target, is_ctx):
    v = await fetch_video()
    log.info("do_reminder: starting for vid=%s title=%s channel=%s", v["vid"], v["title"][:80], v["channel"])
    emb = discord.Embed(title=f"{m.e('mosque')} Islamic Reminder", description=v["title"],
                        colour=m.GOLD, timestamp=datetime.now(timezone.utc))
    emb.add_field(name=f"{m.e('play')} Source", value=f"[@{v['channel']}]({v['url']})")
    emb.set_footer(text="TazkirahBot • Qur'an & Sunnah")

    fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, v["vid"])
    sent = False

    if fp and os.path.exists(fp):
        sz = os.path.getsize(fp)
        log.info("do_reminder: file exists %d bytes for %s", sz, v["vid"])
        if 500 < sz < 25_000_000:
            try:
                fl = discord.File(fp, "reminder.mp4")
                if is_ctx: await target.reply(embed=emb, file=fl, view=ReminderView(v))
                else: await target.followup.send(embed=emb, file=fl, view=ReminderView(v))
                sent = True
                log.info("do_reminder: video sent %d bytes for %s", sz, v["vid"])
            except Exception as ex:
                log.error("do_reminder: discord send fail for %s: %s", v["vid"], str(ex)[:150])
        else:
            log.warning("do_reminder: size rejected %d bytes for %s", sz, v["vid"])
    else:
        log.warning("do_reminder: yt_dl returned None for %s", v["vid"])

    if not sent:
        log.warning("do_reminder: FALLBACK URL for %s", v["vid"])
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
        log.info("!reminder from %s in %s", ctx.author, ctx.guild.name if ctx.guild else "DM")
        if not m.rate_check(ctx.author.id, "reminder", m.REM_COOLDOWN):
            log.warning("rate limited: %s", ctx.author)
            return await ctx.send(embed=discord.Embed(title=f"{m.e('clock')} Slow down!",
                description="Wait 10 seconds between reminders.", colour=m.RED), delete_after=5)
        ack = await ack_embed(ctx, "Finding a reminder for you...")
        await do_reminder(ctx, True)
        try: await ack.delete()
        except: pass

    @bot.tree.command(name="reminder", description="Get a random Islamic reminder video")
    async def s_rem(i: discord.Interaction):
        log.info("/reminder from %s in %s", i.user, i.guild.name if i.guild else "DM")
        await i.response.defer(); await do_reminder(i, False)
