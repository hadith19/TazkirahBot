"""TazkirahBot — Reminder module: yt-dlp download, YouTube shorts scrapers, bookmark view"""
import os, gc, io, re, json, random, asyncio, logging, subprocess
from datetime import datetime, timezone
import discord
from ui_helpers import FeedbackEmbed, FEEDBACK_NOTE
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

def yt_dl_cobalt(vid):
    """Fallback: download via a (self-hosted) Cobalt instance. Disabled if COBALT_API_URL is empty."""
    if not m.COBALT_API:
        log.info("yt-dl COBALT: disabled (COBALT_API_URL not set)")
        return None
    url = f"https://www.youtube.com/shorts/{vid}"
    fp = f"/tmp/tzr_{vid}.mp4"
    try:
        import urllib.request
        headers = {"Content-Type": "application/json", "Accept": "application/json",
                   "User-Agent": "Mozilla/5.0 (TazkirahBot)"}
        if m.COBALT_JWT:
            headers["Authorization"] = f"Bearer {m.COBALT_JWT}"
        payload = json.dumps({"url": url, "downloadMode": "auto"}).encode()
        req = urllib.request.Request(m.COBALT_API.rstrip("/") + "/", data=payload, headers=headers)
        with urllib.request.urlopen(req, timeout=30, context=m.ssl_ctx()) as resp:
            result = json.loads(resp.read())
        log.info("yt-dl COBALT resp: status=%s", result.get("status", "?"))
        dl_url = result.get("url")
        if not dl_url:
            log.warning("yt-dl COBALT: no download url in response: %s", str(result)[:120])
            return None
        try:
            if os.path.exists(fp): os.remove(fp)
        except: pass
        req2 = urllib.request.Request(dl_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req2, timeout=60, context=m.ssl_ctx()) as r2:
            raw = r2.read()
        with open(fp, "wb") as f:
            f.write(raw)
        if os.path.exists(fp) and os.path.getsize(fp) > 500:
            log.info("yt-dl COBALT OK: %d bytes", os.path.getsize(fp))
            return fp
    except Exception as ex:
        log.warning("yt-dl COBALT fail: %s", str(ex)[:100])
    return None


def yt_dl(vid):
    """Download a YouTube short. Cookies first, then Cobalt API."""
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
    log.info("yt-dl COOKIES: %s", ("using " + m.COOKIES_PATH) if has_cookies else "not found")

    cookie_args = ["--cookies", m.COOKIES_PATH] if has_cookies else []

    for fmt in ["18", "160"]:
        try:
            if os.path.exists(fp): os.remove(fp)
        except Exception as ex:
            log.warning("yt-dl pre-remove fail (%s): %s", fmt, ex)
        try:
            cmd = [m.YTDLP, "-f", fmt,
                   "--js-runtimes", f"deno:{deno_bin}",
                   "--remote-components", "ejs:github",
                   *cookie_args,
                   "--no-playlist", "--no-cache-dir", "--rm-cache-dir",
                   "-o", fp, url]
            log.info("yt-dl RUN (%s): %s", fmt, " ".join(cmd))
            r = subprocess.run(cmd, capture_output=True, timeout=25, env=env)
            stderr_tail = (r.stderr.decode(errors="replace").strip()[-200:] if r.stderr else "(none)")
            log.info("yt-dl EXIT (%s): rc=%d | %s", fmt, r.returncode, stderr_tail[-100:])

            if os.path.exists(fp):
                sz = os.path.getsize(fp)
                log.info("yt-dl FILE (%s): %d bytes", fmt, sz)
                if sz > 500:
                    if sz < m.MAX_VIDEO_BYTES:
                        log.info("yt-dl ACCEPT (%s): %d bytes", fmt, sz)
                        return fp
                    else:
                        log.warning("yt-dl REJECT TOO BIG (%s): %d bytes (limit %d)", fmt, sz, m.MAX_VIDEO_BYTES)
                        try: os.remove(fp)
                        except: pass
                else:
                    log.warning("yt-dl REJECT TOO SMALL (%s): %d bytes", fmt, sz)
                    try: os.remove(fp)
                    except: pass
            else:
                log.warning("yt-dl NO FILE (%s): output not found", fmt)
        except subprocess.TimeoutExpired:
            log.error("yt-dl TIMEOUT (%s): 25s limit exceeded", fmt)
        except Exception as ex:
            log.error("yt-dl CRASH (%s): %s", fmt, ex)

    # Final fallback: Cobalt API
    log.info("yt-dl trying COBALT fallback for %s", vid)
    fp2 = yt_dl_cobalt(vid)
    if fp2 and os.path.exists(fp2) and os.path.getsize(fp2) > 500:
        log.info("yt-dl COBALT ACCEPT: %d bytes", os.path.getsize(fp2))
        return fp2

    log.error("yt-dl EXHAUSTED: all methods failed for %s", vid)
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
class ReminderView(discord.ui.LayoutView):
    """Reminder metadata and bookmark action presented together in a V2 card."""
    def __init__(self, v, saved=False, has_video=False):
        super().__init__(timeout=300)
        self.v = v
        self.saved = saved
        self.has_video = has_video
        self.heading_display = discord.ui.TextDisplay(f"# {m.e('mosque')} Islamic Reminder")
        self.title_display = discord.ui.TextDisplay('')
        self.source_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.bookmark_button = discord.ui.Button(
            label='Saved' if saved else 'Save',
            emoji=(m.pe('bmfill') or '✓') if saved else (m.pe('bmsave') or '◇'),
            style=discord.ButtonStyle.success if saved else discord.ButtonStyle.primary,
            disabled=saved)
        if not saved:
            self.bookmark_button.callback = self.on_bookmark
        self.action_row = discord.ui.ActionRow(self.bookmark_button)
        self._render()
        children = [self.heading_display]
        if has_video:
            children.append(discord.ui.File('attachment://reminder.mp4'))
        children.extend([
            self.title_display,
            self.source_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.action_row,
            self.footer_display,
        ])
        self.container = discord.ui.Container(*children, accent_colour=m.GOLD)
        self.add_item(self.container)

    def _render(self):
        title = discord.utils.escape_markdown(str(self.v.get('title') or 'Islamic Reminder'))[:1000]
        channel = discord.utils.escape_markdown(str(self.v.get('channel') or 'Source'))[:100]
        url = str(self.v.get('url') or '')
        self.title_display.content = title
        self.source_display.content = f"**Source:** [@{channel}]({url})" if url else f'**Source:** @{channel}'
        self.footer_display.content = f"-# TazkirahBot • Qur'an & Sunnah • {FEEDBACK_NOTE}"

    async def on_bookmark(self, i: discord.Interaction):
        await i.response.defer()
        if m.db_bm_has(i.user.id, self.v["vid"]):
            m.db_bm_remove(i.user.id, self.v["vid"])
            await i.edit_original_response(
                view=ReminderView(self.v, saved=False, has_video=self.has_video))
            await i.followup.send(f"{m.e('cross')} Removed from bookmarks.", ephemeral=True)
        else:
            m.db_bm_save(i.user.id, self.v["vid"], self.v["title"], self.v["url"], self.v["channel"])
            await i.edit_original_response(
                view=ReminderView(self.v, saved=True, has_video=self.has_video))
            await i.followup.send(f"{m.e('check')} Bookmarked! View with !bookmarks.", ephemeral=True)

# ─── DO REMINDER ─────────────────────────────────────────────
async def do_reminder(target, is_ctx):
    v = await fetch_video()
    log.info("do_reminder: starting for vid=%s title=%s channel=%s", v["vid"], v["title"][:80], v["channel"])
    fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, v["vid"])
    sent = False

    if fp and os.path.exists(fp):
        sz = os.path.getsize(fp)
        log.info("do_reminder: file exists %d bytes for %s", sz, v["vid"])
        if 500 < sz < 25_000_000:
            try:
                fl = discord.File(fp, "reminder.mp4")
                view = ReminderView(v, has_video=True)
                if is_ctx:
                    await target.reply(view=view, file=fl,
                                       allowed_mentions=discord.AllowedMentions.none())
                else:
                    await target.followup.send(view=view, file=fl,
                                               allowed_mentions=discord.AllowedMentions.none())
                sent = True
                m.db_video_sent()
                log.info("do_reminder: video sent %d bytes for %s", sz, v["vid"])
            except Exception as ex:
                log.error("do_reminder: discord send fail for %s: %s", v["vid"], str(ex)[:150])
        else:
            log.warning("do_reminder: size rejected %d bytes for %s", sz, v["vid"])
    else:
        log.warning("do_reminder: yt_dl returned None for %s", v["vid"])

    if not sent:
        kurl = m.koutube_url(v["url"])
        log.warning("do_reminder: FALLBACK koutube URL for %s -> %s", v["vid"], kurl)
        view = ReminderView(v)
        if is_ctx:
            await target.reply(content=kurl, allowed_mentions=discord.AllowedMentions.none())
            m.db_video_sent()
            await target.send(view=view, allowed_mentions=discord.AllowedMentions.none())
        else:
            await target.followup.send(content=kurl, allowed_mentions=discord.AllowedMentions.none())
            m.db_video_sent()
            await target.followup.send(view=view, allowed_mentions=discord.AllowedMentions.none())

    try:
        if fp and os.path.exists(fp): os.remove(fp)
    except: pass
    gc.collect()

async def ack_embed(ctx, label):
    emb = FeedbackEmbed(description=f"{m.e('clock')} **{label}** — please wait...", colour=m.TEAL)
    return await ctx.send(embed=emb)

# ─── COMMANDS ────────────────────────────────────────────────
def setup_reminder(bot):
    @bot.command(name="reminder", aliases=["remind", "r", "next"])
    async def p_rem(ctx):
        log.info("!reminder from %s in %s", ctx.author, ctx.guild.name if ctx.guild else "DM")
        if not m.rate_check(ctx.author.id, "reminder", m.REM_COOLDOWN):
            log.warning("rate limited: %s", ctx.author)
            return await ctx.send(embed=FeedbackEmbed(title=f"{m.e('clock')} Slow down!",
                description="Wait 10 seconds between reminders.", colour=m.RED), delete_after=5)
        ack = await ack_embed(ctx, "Finding a reminder for you...")
        await do_reminder(ctx, True)
        try: await ack.delete()
        except: pass

    @bot.tree.command(name="reminder", description="Get a random Islamic reminder video")
    @m.USER_APP
    @m.DM_CTX
    async def s_rem(i: discord.Interaction):
        log.info("/reminder from %s in %s", i.user, i.guild.name if i.guild else "DM")
        await i.response.defer(); await do_reminder(i, False)
