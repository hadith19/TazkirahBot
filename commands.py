"""TazkirahBot — All commands: Hadith, Quran, Tafsir, Dhikr, Bookmarks, Contact, Channels, Daily, Stats, Help, Ping"""
import os, io, re, json, random, asyncio, logging
from datetime import datetime, timezone
import discord
from discord.ext import commands, tasks
from discord import app_commands

import main as m

log = logging.getLogger("TazkirahBot")

# ─── SHARED VIEWS ────────────────────────────────────────────
def fetch_quran(s, st, en, ed=None):
    verses = []
    for v in range(st, en + 1):
        if ed and ed.startswith("en."):
            d = m.http_get(f"https://api.alquran.cloud/v1/ayah/{s}:{v}/{ed}")
            if d and d.get("code") == 200: verses.append((v, d["data"]["text"]))
        else:
            d = m.http_get(f"https://cdn.jsdelivr.net/gh/fawazahmed0/quran-api@1/editions/{ed or 'eng-mustafakhattaba'}/{s}/{v}.json")
            if d: verses.append((v, d.get("text", "")))
    return verses

def fetch_quran_arabic_fast(s, st, en):
    """Fetch Arabic Quran text in ONE request (whole surah) then slice — much faster."""
    d = m.http_get(f"https://api.alquran.cloud/v1/surah/{s}/quran-simple")
    if d and d.get("code") == 200:
        ayahs = d.get("data", {}).get("ayahs", [])
        return [(a["numberInSurah"], a["text"]) for a in ayahs if st <= a["numberInSurah"] <= en]
    # Fallback: per-ayah
    return fetch_quran(s, st, en, ARABIC_ED)

def make_audio_url(rec, surah, ayah):
    return f"https://everyayah.com/data/{m.RECITERS[rec]}/{surah:03d}{ayah:03d}.mp3"

HMAP = {"bukhari": "eng-bukhari", "muslim": "eng-muslim", "abudawud": "eng-abudawud",
        "tirmidhi": "eng-tirmidhi", "nasai": "eng-nasai", "ibnmajah": "eng-ibnmajah",
        "malik": "eng-malik", "nawawi": "eng-nawawi"}
TRANSLATIONS = {"Saheeh International": "en.sahih", "Mustafa Khattab": "eng-mustafakhattaba",
    "Hilali & Khan": "eng-muhammadtaqiudd", "Abdel Haleem": "eng-abdelhaleem",
    "Pickthall": "eng-mohammedmarmadu",
    "Qarai": "eng-aliquliqarai", "Ahmed Ali": "eng-ahmedali", "Arberry": "eng-ajarberry",
    "Asad": "eng-muhammadasad", "Dawood": "eng-njdawood", "Sarwar": "eng-muhammadsarwar"}
ARABIC_ED = "ara-quransimple"
TAFSIR_AR_CLOUD = {"Al-Muyassar": "ar.muyassar", "Al-Jalalayn": "ar.jalalayn", "Al-Qurtubi": "ar.qurtubi",
    "Ibn Abbas (Tanwir)": "ar.miqbas", "Al-Waseet": "ar.waseet", "Al-Baghawi": "ar.baghawi"}
TAFSIR_AR_IBNKATHIR_ID = 14
TAFSIR_EN_NAMES = ["Ibn Kathir", "Maarif Ul Quran", "Tazkirul Quran"]

def fetch_hadith(coll, num, edition=None):
    key = HMAP.get(coll.lower())
    if not key: return None
    d = m.http_get(f"https://cdn.jsdelivr.net/gh/fawazahmed0/hadith-api@1/editions/{edition or key}/{num}.json")
    if not d or not d.get("hadiths"): return None
    h = d["hadiths"][0]
    grades = h.get("grades", [])
    gs = chr(10).join(g["name"] + ": " + g["grade"] for g in grades) if grades else "Sahih (Authentic)"
    return {"book": d["metadata"]["name"], "num": h["hadithnumber"], "text": h.get("text", "")[:2000], "grades": gs}

def parse_qref(q):
    mt = re.match(r"(\d+)[:\s](\d+)(?:-(\d+))?", q.strip())
    if not mt: return 0, 0, 0
    s, st, en = int(mt.group(1)), int(mt.group(2)), mt.group(3)
    en = int(en) if en else st
    if s < 1 or s > 114: return 0, 0, 0
    return s, st, min(en, st + 9)

# ═══════ TAFSIR ═══════
def fetch_tafsir_ar_cloud(surah, ayah, edition_key):
    d = m.http_get(f"https://api.alquran.cloud/v1/ayah/{surah}:{ayah}/{edition_key}")
    return d.get("data", {}).get("text", "") if d and d.get("code") == 200 else None

def fetch_tafsir_ar_ibnkathir(surah, ayah):
    d = m.http_get(f"https://api.quran.com/api/v4/tafsirs/{TAFSIR_AR_IBNKATHIR_ID}/by_ayah/{surah}:{ayah}?fields=text")
    if d:
        text = d.get("tafsir", {}).get("text", "")
        if text:
            clean = re.sub(r'<[^>]+>', ' ', text)
            return re.sub(r'\s+', ' ', clean).strip()
    return None

def fetch_tafsir_en(surah, ayah):
    d = m.http_get(f"https://quranapi.pages.dev/api/tafsir/{surah}_{ayah}.json")
    if d:
        result = {}
        for t in d.get("tafsirs", []):
            author = t.get("author", "Unknown"); content = t.get("content", "")
            if content:
                content = re.sub(r'^#{1,6}\s+', '**', content)
                content = re.sub(r'\n#{1,6}\s+', '\n**', content)
                result[author] = content
        return result
    return {}

class TafsirView(discord.ui.View):
    def __init__(self, surah, ayah, edition_name, lang, pages):
        super().__init__(timeout=600)
        self.surah = surah; self.ayah = ayah; self.edition_name = edition_name; self.lang = lang
        self.pages = pages; self.page = 0; self.total = len(pages)
        self.prev_btn = discord.ui.Button(label="◀", style=discord.ButtonStyle.secondary, row=0, disabled=True)
        self.page_btn = discord.ui.Button(label=f"1/{self.total}", style=discord.ButtonStyle.primary, row=0, disabled=self.total <= 1)
        self.next_btn = discord.ui.Button(label="▶", style=discord.ButtonStyle.secondary, row=0, disabled=self.total <= 1)
        self.prev_btn.callback = self.on_prev; self.next_btn.callback = self.on_next
        self.add_item(self.prev_btn); self.add_item(self.page_btn); self.add_item(self.next_btn)

    async def update_message(self, i):
        sn = m.SNAMES.get(self.surah, str(self.surah))
        lang_flag = "🇸🇦" if self.lang == "ar" else "🇬🇧"
        emb = discord.Embed(title=f"{m.e('book')} {self.edition_name} {lang_flag}", description=self.pages[self.page],
            colour=m.BROWN if self.lang == "ar" else m.BLUE)
        emb.set_footer(text=f"Surah {sn} ({self.surah}:{self.ayah}) • Page {self.page + 1}/{self.total}")
        self.page_btn.label = f"{self.page + 1}/{self.total}"
        self.prev_btn.disabled = (self.page == 0); self.next_btn.disabled = (self.page >= self.total - 1)
        await i.response.edit_message(embed=emb, view=self)

    async def on_prev(self, i: discord.Interaction):
        if self.page > 0: self.page -= 1
        await self.update_message(i)

    async def on_next(self, i: discord.Interaction):
        if self.page < self.total - 1: self.page += 1
        await self.update_message(i)

# ═══════ QURAN ═══════
class QuranView(discord.ui.View):
    def __init__(self, surah, start_ayah, end_ayah, current_ed, verses_data):
        super().__init__(timeout=600)
        self.surah = surah; self.start = start_ayah; self.end = end_ayah
        self.edition = current_ed; self.verses = verses_data
        opts = [discord.SelectOption(label=name, value=name, default=(name == current_ed)) for name in TRANSLATIONS]
        self.trans = discord.ui.Select(placeholder="📖 Translation...", options=opts[:25], row=0)
        self.trans.callback = self.on_trans; self.add_item(self.trans)
        rec_opts = [discord.SelectOption(label=name, value=name) for name in m.RECITERS]
        self.listen = discord.ui.Select(placeholder="🎙️ Listen...", options=rec_opts[:25], row=1)
        self.listen.callback = self.on_listen; self.add_item(self.listen)

    @discord.ui.button(label="🇸🇦 Arabic", style=discord.ButtonStyle.secondary, row=2)
    async def arabic(self, i: discord.Interaction, btn):
        await i.response.defer(ephemeral=True)
        verses = await asyncio.get_event_loop().run_in_executor(None, fetch_quran_arabic_fast, self.surah, self.start, self.end)
        sn = m.SNAMES.get(self.surah, str(self.surah))
        txt = chr(10).join(f"**{v}.** {t}" for v, t in verses)[:4096] if verses else "Arabic unavailable"
        emb = discord.Embed(title=f"🇸🇦 {sn} ({self.surah}:{self.start}-{self.end})", description=txt, colour=m.GOLD)
        await i.followup.send(embed=emb, ephemeral=True)

    @discord.ui.button(label="📋 Copy", style=discord.ButtonStyle.secondary, row=2)
    async def copy(self, i: discord.Interaction, btn):
        sn = m.SNAMES.get(self.surah, str(self.surah))
        lines = [f"Surah {sn} ({self.surah}:{self.start}-{self.end}) — {self.edition}"]
        for v, t in self.verses: lines.append(f"{v}. {t}")
        await i.response.send_message(f"```{chr(10).join(lines)[:1900]}```", ephemeral=True)

    async def on_trans(self, i: discord.Interaction):
        await i.response.defer()
        name = self.trans.values[0]; ed = TRANSLATIONS[name]; self.edition = name
        verses = fetch_quran(self.surah, self.start, self.end, ed); self.verses = verses
        sn = m.SNAMES.get(self.surah, str(self.surah))
        txt = chr(10).join(f"**{v}.** {t}" for v, t in verses)[:4096]
        emb = discord.Embed(title=f"{m.e('quran')} Surah {sn} ({self.surah}:{self.start}-{self.end})", description=txt, colour=m.TEAL)
        emb.set_footer(text=f"Translation: {name}")
        for o in self.trans.options: o.default = (o.value == name)
        await i.message.edit(embed=emb, view=self)

    async def on_listen(self, i: discord.Interaction):
        name = self.listen.values[0]; await i.response.defer()
        sn = m.SNAMES.get(self.surah, str(self.surah))
        merged = io.BytesIO(); count = 0
        for v in range(self.start, self.end + 1):
            url = make_audio_url(name, self.surah, v)
            try:
                data = m.http_get(url, raw=True)
                if data and len(data) > 100:
                    if merged.tell() + len(data) > m._MAX_MERGE_BYTES: break
                    merged.write(data.rstrip(b'\x00\x55\x00\x00')); count += 1
                    del data
            except: pass
        if count > 0:
            merged.seek(0)
            fname = f"{self.surah:03d}{self.start:03d}-{self.end:03d}.mp3" if self.start != self.end else f"{self.surah:03d}{self.start:03d}.mp3"
            fl = discord.File(merged, fname)
            emb = discord.Embed(title=f"{m.e('mic')} {name}", description=f"Surah {sn} ({self.surah}:{self.start}-{self.end})", colour=m.PURPLE)
            emb.set_footer(text=f"EveryAyah.com • {count} ayah(s) merged")
            await i.followup.send(embed=emb, file=fl)
        else:
            await i.followup.send(embed=discord.Embed(title=f"{m.e('mic')} {name}", description="Audio unavailable.", colour=m.RED))
        merged.close()

class HadithView(discord.ui.View):
    def __init__(self, coll, num, hd):
        super().__init__(timeout=300)
        self.coll = coll; self.num = num; self.hd = hd

    @discord.ui.button(label="🇸🇦 Arabic", style=discord.ButtonStyle.secondary)
    async def arabic(self, i: discord.Interaction, btn):
        await i.response.defer(ephemeral=True)
        key = HMAP.get(self.coll, ""); ar_ed = key.replace("eng-", "ara-")
        d = await asyncio.get_event_loop().run_in_executor(None, fetch_hadith, self.coll, self.num, ar_ed)
        if not d: return await i.followup.send(f"{m.e('cross')} Arabic not available.", ephemeral=True)
        emb = discord.Embed(title=f"🇸🇦 {d['book']}", description=d["text"][:4096], colour=m.GOLD)
        emb.set_footer(text=f"Hadith #{d['num']}")
        await i.followup.send(embed=emb, ephemeral=True)

    @discord.ui.button(label="📋 Copy", style=discord.ButtonStyle.secondary)
    async def copy(self, i: discord.Interaction, btn):
        txt = f"**{self.hd['book']}** — Hadith #{self.hd['num']}\n\n{self.hd['text']}\n\nGrading: {self.hd['grades']}"
        await i.response.send_message(f"```{txt[:1900]}```", ephemeral=True)

# ═══════ DHIKR ═══════
DHIKR_FILE = os.path.join(os.path.dirname(__file__), "dhikr.json")
_DHIKR = json.load(open(DHIKR_FILE)) if os.path.exists(DHIKR_FILE) else []

class DhikrView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)

    @discord.ui.button(label="🔄 New Dhikr", style=discord.ButtonStyle.primary)
    async def refresh(self, i: discord.Interaction, btn):
        if not _DHIKR: return await i.response.send_message("No dhikr available.", ephemeral=True)
        d = random.choice(_DHIKR)
        await i.response.edit_message(embed=_dhikr_embed(d), view=self)

def _dhikr_embed(d):
    emb = discord.Embed(title=f"{m.e('mosque')} {d['name']}{f' (x{d["count"]})' if d.get('count', 1) > 1 else ''}", colour=m.GOLD)
    emb.add_field(name="Arabic", value=d.get("arabic", "")[:1024] or "—", inline=False)
    emb.add_field(name="Transliteration", value=d.get("transliteration", "")[:1024] or "—", inline=False)
    emb.add_field(name="Translation", value=d.get("translation", "")[:1024] or "—", inline=False)
    if d.get("virtue"): emb.add_field(name=f"{m.e('sparkle')} Virtue", value=d["virtue"][:1024], inline=False)
    emb.set_footer(text=f"Source: {d.get('source', '')} • TazkirahBot Dhikr")
    return emb

# ═══════ BOOKMARKS ═══════
class BookmarksView(discord.ui.View):
    def __init__(self, user_id, author_id, current_idx=0, url_msg=None):
        super().__init__(timeout=600)
        self.user_id = user_id; self.author_id = author_id
        self.url_msg = url_msg  # the separate plain-URL message that Discord auto-embeds as video
        self.bms = m.db_bm_all(user_id); self.idx = current_idx; self.total = len(self.bms)

        self.prev_btn = discord.ui.Button(label="◀ Prev", style=discord.ButtonStyle.secondary, disabled=True)
        self.page_btn = discord.ui.Button(label=f"{self.idx + 1}/{self.total}", style=discord.ButtonStyle.primary, disabled=self.total <= 1)
        self.next_btn = discord.ui.Button(label="Next ▶", style=discord.ButtonStyle.secondary, disabled=self.total <= 1 or self.idx >= self.total - 1)
        self.search_btn = discord.ui.Button(label=" Jump", emoji=m.pe("bmsearch"), style=discord.ButtonStyle.secondary)
        self.rm_btn = discord.ui.Button(label=" Remove", emoji=m.pe("bmtrash"), style=discord.ButtonStyle.danger)
        if self.idx > 0: self.prev_btn.disabled = False

        self.prev_btn.callback = self.on_prev; self.next_btn.callback = self.on_next
        self.search_btn.callback = self.on_search; self.rm_btn.callback = self.on_remove
        self.add_item(self.prev_btn); self.add_item(self.page_btn); self.add_item(self.next_btn)
        self.add_item(self.search_btn); self.add_item(self.rm_btn)

    def _current(self): return self.bms[self.idx] if self.bms else None

    def _embed(self, b):
        return discord.Embed(title=f"{m.e('book')} Bookmark {self.idx + 1}/{self.total}",
            description=(b.get("custom_title") or b["title"])[:200], colour=m.BLUE, timestamp=datetime.now(timezone.utc))

    async def _update_url_msg(self, b):
        """Update the separate video-URL message so Discord re-embeds the new bookmark."""
        if self.url_msg:
            try:
                await self.url_msg.edit(content=m.koutube_url(b["url"]))
            except Exception as ex:
                log.warning("bookmark url_msg edit fail: %s", str(ex)[:60])

    async def on_prev(self, i: discord.Interaction):
        if i.user.id != self.author_id: return await i.response.send_message("Not yours.", ephemeral=True)
        if self.idx > 0: self.idx -= 1
        self._update_btns()
        b = self._current()
        emb = self._embed(b); emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
        emb.set_footer(text=f"!bookmarks title Name | !bookmarks remove")
        await i.response.edit_message(embed=emb, view=self)
        await self._update_url_msg(b)

    async def on_next(self, i: discord.Interaction):
        if i.user.id != self.author_id: return await i.response.send_message("Not yours.", ephemeral=True)
        if self.idx < self.total - 1: self.idx += 1
        self._update_btns()
        b = self._current()
        emb = self._embed(b); emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
        emb.set_footer(text=f"!bookmarks title Name | !bookmarks remove")
        await i.response.edit_message(embed=emb, view=self)
        await self._update_url_msg(b)

    def _update_btns(self):
        self.page_btn.label = f"{self.idx + 1}/{self.total}"
        self.prev_btn.disabled = (self.idx == 0)
        self.next_btn.disabled = (self.idx >= self.total - 1)

    async def on_search(self, i: discord.Interaction):
        self.bms = m.db_bm_all(self.user_id); self.total = len(self.bms)
        if not self.bms: return await i.response.send_message("No bookmarks.", ephemeral=True)
        opts = [discord.SelectOption(label=((b.get("custom_title") or b["title"])[:100]), value=str(idx),
            description=f"@{b['channel']}"[:50]) for idx, b in enumerate(self.bms[:25])]

        class JumpSelect(discord.ui.Select):
            def __init__(s): super().__init__(placeholder=f"Jump to bookmark... ({len(opts)} total)", options=opts)
            async def callback(s, si: discord.Interaction):
                await si.response.defer()
                self.idx = int(s.values[0]); self._update_btns()
                b = self._current()
                emb = self._embed(b); emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
                emb.set_footer(text=f"!bookmarks title Name | !bookmarks remove")
                await i.message.edit(embed=emb, view=self)
                await self._update_url_msg(b)
        v = discord.ui.View(timeout=120); v.add_item(JumpSelect())
        await i.response.send_message("🔍 **Jump to bookmark:**", view=v, ephemeral=True)

    async def on_remove(self, i: discord.Interaction):
        if i.user.id != self.author_id: return await i.response.send_message("Not yours.", ephemeral=True)
        b = self._current()
        if not b: return await i.response.send_message("Nothing to remove.", ephemeral=True)
        m.db_bm_remove_by_id(self.user_id, b["id"])
        self.bms = m.db_bm_all(self.user_id); self.total = len(self.bms)
        if self.total == 0:
            if self.url_msg:
                try: await self.url_msg.edit(content="All bookmarks removed.")
                except: pass
            return await i.response.edit_message(content=None, embed=discord.Embed(title=f"{m.e('book')} Bookmarks",
                description="All removed.", colour=m.BLUE), view=None)
        if self.idx >= self.total: self.idx = self.total - 1
        self._update_btns()
        b = self._current()
        emb = self._embed(b); emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
        emb.set_footer(text=f"!bookmarks title Name | !bookmarks remove")
        await i.response.edit_message(embed=emb, view=self)
        await self._update_url_msg(b)

from reminder import yt_dl

def _bm_send_embed(user_id, b, idx, total):
    return discord.Embed(title=f"{m.e('book')} Bookmark {idx + 1}/{total}",
        description=(b.get("custom_title") or b["title"])[:200], colour=m.BLUE, timestamp=datetime.now(timezone.utc))

# ═══════ CONTACT ═══════
class ContactView(discord.ui.View):
    def __init__(self, user_id, user_name):
        super().__init__(timeout=None)
        self.user_id = user_id; self.user_name = user_name

    @discord.ui.button(label="Reply", emoji="✉️", style=discord.ButtonStyle.primary, custom_id="contact_reply")
    async def reply_btn(self, i: discord.Interaction, btn):
        bot = i.client; uid = self.user_id

        class ReplyModal(discord.ui.Modal, title=f"Reply to {self.user_name}"):
            text = discord.ui.TextInput(label="Your reply", style=discord.TextStyle.paragraph, max_length=1900)
            async def on_submit(s, si: discord.Interaction):
                try:
                    user = bot.get_user(uid) or await bot.fetch_user(uid)
                    if user:
                        emb = discord.Embed(title=f"{m.e('mosque')} Reply from TazkirahBot Owner", description=s.text.value, colour=m.GREEN)
                        await user.send(embed=emb)
                        await si.response.send_message("✅ Reply sent.", ephemeral=True)
                    else:
                        await si.response.send_message(f"{m.e('cross')} Cannot reach user.", ephemeral=True)
                except Exception as ex:
                    await si.response.send_message(f"{m.e('cross')} Failed: {ex}", ephemeral=True)
        await i.response.send_modal(ReplyModal())

    @discord.ui.button(label="Done / Close", emoji=m.e("check"), style=discord.ButtonStyle.secondary, custom_id="contact_done")
    async def done_btn(self, i: discord.Interaction, btn):
        uid = self.user_id; bot = i.client
        try:
            user = bot.get_user(uid) or await bot.fetch_user(uid)
            if user:
                await user.send(embed=discord.Embed(title=f"{m.e('check')} TazkirahBot Support",
                    description="Your message has been reviewed. Use !contact again if needed.\n\nJazakAllah Khair!", colour=m.GREEN))
        except: pass
        m.db_ticket_close(uid)
        for item in self.children: item.disabled = True
        self.stop()
        await i.response.edit_message(content=f"✅ Ticket with **{self.user_name}** closed.", view=None)

class ContactModal(discord.ui.Modal, title="Contact TazkirahBot Owner"):
    message = discord.ui.TextInput(label="Your Message", style=discord.TextStyle.paragraph, max_length=1900)

    async def on_submit(self, i: discord.Interaction):
        uid = i.user.id; cnt = m.db_ticket_count(uid)
        if cnt is not None and cnt >= 3:
            return await i.response.send_message(f"{m.e('cross')} Limit reached (3 messages). Wait for the owner to reply.", ephemeral=True)
        owner = i.client.get_user(m.OWNER_ID) or await i.client.fetch_user(m.OWNER_ID)
        if not owner: return await i.response.send_message(f"{m.e('cross')} Cannot reach owner.", ephemeral=True)
        emb = discord.Embed(title=f"{m.e('bell')} New Contact from {i.user}", description=self.message.value,
            colour=m.GOLD, timestamp=datetime.now(timezone.utc))
        emb.add_field(name="User ID", value=str(uid), inline=True)
        emb.add_field(name="Server", value=i.guild.name if i.guild else "DM", inline=True)
        emb.set_footer(text=f"Use Reply button or !contact reply {uid}")
        try:
            await owner.send(embed=emb, view=ContactView(uid, str(i.user)))
            m.db_ticket_inc(uid)
            remaining = max(0, 3 - (cnt or 0) - 1)
            await i.response.send_message(f"{m.e('check')} Message #{(cnt or 0) + 1}/3 sent! {remaining} remaining.", ephemeral=True)
        except Exception as ex:
            await i.response.send_message(f"{m.e('cross')} Failed: {ex}", ephemeral=True)

# ═══════ WELCOME ═══════
class WelcomeSetupView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Quran", emoji=m.pe("quran"), style=discord.ButtonStyle.primary, custom_id="welcome_quran")
    async def quran_btn(self, i, btn): await i.response.send_message("📖 `/quran 17 9` — Saheeh International!", ephemeral=True)

    @discord.ui.button(label="Tafsir", emoji=m.pe("book"), style=discord.ButtonStyle.primary, custom_id="welcome_tafsir")
    async def tafsir_btn(self, i, btn): await i.response.send_message("📚 `/tafsir 2 255 en` — Ibn Kathir English. 10 editions!", ephemeral=True)

    @discord.ui.button(label="Reminder", emoji=m.pe("play"), style=discord.ButtonStyle.success, custom_id="welcome_reminder")
    async def reminder_btn(self, i, btn): await i.response.send_message("▶️ `!reminder` — random Islamic short. 🔖 to save!", ephemeral=True)

    @discord.ui.button(label="Dhikr", emoji=m.pe("sparkle"), style=discord.ButtonStyle.success, custom_id="welcome_dhikr")
    async def dhikr_btn(self, i, btn): await i.response.send_message("🕌 `/dhikr` — random authentic dhikr!", ephemeral=True)

    @discord.ui.button(label="Admin Setup", emoji=m.pe("crown"), style=discord.ButtonStyle.secondary, custom_id="welcome_admin", row=1)
    async def admin_btn(self, i, btn):
        if not i.user.guild_permissions.administrator: return await i.response.send_message(f"{m.e('cross')} Admins only.", ephemeral=True)
        await i.response.send_message(f"{m.e('crown')} **Admin:** `/dailychannel` `/quranchannel` `/hadithchannel`", ephemeral=True)


# ═══════ SETUP ALL COMMANDS ═══════
async def ack(ctx, label):
    return await ctx.send(embed=discord.Embed(description=f"⏳ **{label}** — please wait...", colour=m.TEAL))

def setup_commands(bot):
    OWN = commands.check(lambda c: c.author.id == m.OWNER_ID)
    OWN_S = app_commands.check(lambda i: i.user.id == m.OWNER_ID)

    # ─── HADITH ───
    @bot.command(name="hadith", aliases=["hd"])
    async def p_had(ctx, *, q=""):
        p = q.strip().split()
        if len(p) < 2 or not p[1].isdigit() or p[0].lower() not in HMAP:
            return await ctx.send(embed=discord.Embed(title=f"{m.e('star')} Hadith", description="`!hadith Bukhari 1`", colour=m.GOLD)
                .add_field(name=f"{m.e('book')} Collections", value=", ".join(k.title() for k in HMAP)))
        a = await ack(ctx, f"Fetching Hadith {p[0].title()} #{p[1]}...")
        d = fetch_hadith(p[0], p[1])
        try: await a.delete()
        except: pass
        if not d: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        desc = f"**Hadith #{d['num']}**\n{d['text']}"
        emb = discord.Embed(title=f"{m.e('star')} {d['book']}", description=desc, colour=m.GOLD)
        emb.add_field(name=f"{m.e('shield')} Grading", value=d["grades"], inline=False)
        emb.set_footer(text="Fawaz Ahmed Hadith API")
        await ctx.send(embed=emb, view=HadithView(p[0].lower(), int(p[1]), d))

    @bot.tree.command(name="hadith", description="⭐ Get a hadith by collection and number")
    @app_commands.describe(collection="Hadith collection", number="Hadith number")
    @app_commands.choices(collection=[app_commands.Choice(name=k.title(), value=k) for k in HMAP])
    async def s_had(i: discord.Interaction, collection: app_commands.Choice[str], number: int):
        await i.response.defer()
        d = fetch_hadith(collection.value, number)
        if not d: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        desc = f"**Hadith #{d['num']}**\n{d['text']}"
        emb = discord.Embed(title=f"{m.e('star')} {d['book']}", description=desc, colour=m.GOLD)
        emb.add_field(name=f"{m.e('shield')} Grading", value=d["grades"], inline=False)
        emb.set_footer(text="Fawaz Ahmed Hadith API")
        await i.followup.send(embed=emb, view=HadithView(collection.value, number, d))

    # ─── QURAN ───
    @bot.command(name="quran", aliases=["q"])
    async def p_qr(ctx, *, q=""):
        s, st, en = parse_qref(q)
        if not s: return await ctx.send(embed=discord.Embed(title=f"{m.e('quran')} Quran", description="`!quran 17:9` or `17:9-12`", colour=m.TEAL))
        a = await ack(ctx, f"Loading Surah {m.SNAMES.get(s, str(s))}...")
        ed = "Saheeh International"; verses = fetch_quran(s, st, en, TRANSLATIONS[ed])
        try: await a.delete()
        except: pass
        if not verses: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        sn = m.SNAMES.get(s, str(s))
        txt = chr(10).join(f"**{v}.** {t}" for v, t in verses)[:4096]
        emb = discord.Embed(title=f"{m.e('quran')} Surah {sn} ({s}:{st}-{en})", description=txt, colour=m.TEAL)
        emb.set_footer(text=f"Translation: {ed}")
        await ctx.send(embed=emb, view=QuranView(s, st, en, ed, verses))

    @bot.tree.command(name="quran", description="📖 Get Quran verses with translations, audio & copy")
    @app_commands.describe(surah="Surah number (1-114)", verse="Verse e.g. 9 or range 9-12")
    async def s_qr(i: discord.Interaction, surah: int, verse: str):
        await i.response.defer()
        s, st, en = parse_qref(f"{surah}:{verse}")
        if not s: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Invalid", description="Use `17:9` or `17:9-12`", colour=m.RED))
        ed = "Saheeh International"; verses = fetch_quran(s, st, en, TRANSLATIONS[ed])
        if not verses: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Not Found", colour=m.RED))
        sn = m.SNAMES.get(s, str(s))
        txt = chr(10).join(f"**{v}.** {t}" for v, t in verses)[:4096]
        emb = discord.Embed(title=f"{m.e('quran')} Surah {sn} ({s}:{st}-{en})", description=txt, colour=m.TEAL)
        emb.set_footer(text=f"Translation: {ed}")
        await i.followup.send(embed=emb, view=QuranView(s, st, en, ed, verses))

    # ─── TAFSIR ───
    @bot.command(name="tafsir")
    async def p_taf(ctx, *, q=""):
        p = q.strip().split()
        if len(p) < 2 or not p[1].isdigit():
            return await ctx.send(embed=discord.Embed(title=f"{m.e('book')} Tafsir",
                description="`!tafsir 2 255`\n`!tafsir 2 255 al-jalalayn`\n`!tafsir 2 255 ibn-kathir`\n`!tafsir 2 255 en`", colour=m.BROWN)
                .add_field(name=f"{m.e('sparkle')} Arabic", value=", ".join(TAFSIR_AR_CLOUD.keys()) + ", Ibn Kathir (Arabic)", inline=False)
                .add_field(name=f"{m.e('star')} English", value="Ibn Kathir, Maarif Ul Quran, Tazkirul Quran", inline=False))
        s, a = int(p[0]), int(p[1]); sn = m.SNAMES.get(s, str(s))
        edition_input = " ".join(p[2:]).lower() if len(p) > 2 else "al-muyassar"
        if edition_input in ["en", "eng", "english", "ibn kathir", "ibn-kathir", "ibn_kathir"]:
            ak = await ack(ctx, f"Fetching English tafsir for {sn} {s}:{a}...")
            en_data = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_en, s, a)
            try: await ak.delete()
            except: pass
            if not en_data: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not available", colour=m.RED))
            chosen = next((n for n in TAFSIR_EN_NAMES if edition_input in n.lower().replace(" ", "")), "Ibn Kathir")
            text = en_data.get(chosen, "")
            if not text: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not found", colour=m.RED))
            pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
            emb = discord.Embed(title=f"{m.e('book')} {chosen} 🇬🇧", description=pages[0], colour=m.BLUE)
            emb.set_footer(text=f"Surah {sn} ({s}:{a}) • Page 1/{len(pages)}")
            return await ctx.send(embed=emb, view=TafsirView(s, a, chosen, "en", pages) if len(pages) > 1 else None)
        if "kathir" in edition_input or "ibn" in edition_input:
            ak = await ack(ctx, f"Fetching Ibn Kathir (Arabic) for {sn} {s}:{a}...")
            text = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_ar_ibnkathir, s, a)
            try: await ak.delete()
            except: pass
            if not text: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not available", colour=m.RED))
            pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
            emb = discord.Embed(title=f"{m.e('book')} Ibn Kathir (Arabic) 🇸🇦", description=pages[0], colour=m.BROWN)
            emb.set_footer(text=f"Surah {sn} ({s}:{a}) • Page 1/{len(pages)}")
            return await ctx.send(embed=emb, view=TafsirView(s, a, "Ibn Kathir (Arabic)", "ar", pages) if len(pages) > 1 else None)
        ed_name, ed_key = next(((name, key) for name, key in TAFSIR_AR_CLOUD.items() if edition_input in name.lower() or edition_input in key.lower()), ("Al-Muyassar", "ar.muyassar"))
        ak = await ack(ctx, f"Fetching {ed_name} for {sn} {s}:{a}...")
        text = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_ar_cloud, s, a, ed_key)
        try: await ak.delete()
        except: pass
        if not text: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Not found", colour=m.RED))
        pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
        emb = discord.Embed(title=f"{m.e('book')} {ed_name} 🇸🇦", description=pages[0], colour=m.BROWN)
        emb.set_footer(text=f"Surah {sn} ({s}:{a}) • Page 1/{len(pages)}")
        await ctx.send(embed=emb, view=TafsirView(s, a, ed_name, "ar", pages) if len(pages) > 1 else None)

    @bot.tree.command(name="tafsir", description="📚 Get Tafsir for a verse")
    @app_commands.describe(surah="Surah number (1-114)", ayah="Ayah number", edition="Tafsir edition")
    @app_commands.choices(edition=[
        app_commands.Choice(name="🇸🇦 Al-Muyassar", value="ar.muyassar"), app_commands.Choice(name="🇸🇦 Al-Jalalayn", value="ar.jalalayn"),
        app_commands.Choice(name="🇸🇦 Al-Qurtubi", value="ar.qurtubi"), app_commands.Choice(name="🇸🇦 Ibn Abbas (Tanwir)", value="ar.miqbas"),
        app_commands.Choice(name="🇸🇦 Al-Waseet", value="ar.waseet"), app_commands.Choice(name="🇸🇦 Al-Baghawi", value="ar.baghawi"),
        app_commands.Choice(name="🇸🇦 Ibn Kathir (Arabic)", value="ar.ibnkathir"),
        app_commands.Choice(name="🇬🇧 Ibn Kathir (English)", value="en.ibnkathir"),
        app_commands.Choice(name="🇬🇧 Maarif Ul Quran", value="en.maarif"),
        app_commands.Choice(name="🇬🇧 Tazkirul Quran", value="en.tazkirul"),
    ])
    async def s_taf(i: discord.Interaction, surah: int, ayah: int, edition: app_commands.Choice[str] = None):
        await i.response.defer(); sn = m.SNAMES.get(surah, str(surah))
        ed_val = edition.value if edition else "ar.muyassar"
        if ed_val.startswith("en."):
            en_data = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_en, surah, ayah)
            if not en_data: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Unavailable", colour=m.RED))
            chosen = {"ibnkathir": "Ibn Kathir", "maarif": "Maarif Ul Quran", "tazkirul": "Tazkirul Quran"}.get(
                next(k for k in ["ibnkathir", "maarif", "tazkirul"] if k in ed_val), "Ibn Kathir")
            text = en_data.get(chosen, "")
            if not text: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Not found", colour=m.RED))
            pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
            emb = discord.Embed(title=f"{m.e('book')} {chosen} 🇬🇧", description=pages[0], colour=m.BLUE)
            emb.set_footer(text=f"Surah {sn} ({surah}:{ayah}) • Page 1/{len(pages)}")
            return await i.followup.send(embed=emb, view=TafsirView(surah, ayah, chosen, "en", pages) if len(pages) > 1 else None)
        if ed_val == "ar.ibnkathir":
            text = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_ar_ibnkathir, surah, ayah)
            if not text: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Unavailable", colour=m.RED))
            pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
            emb = discord.Embed(title=f"{m.e('book')} Ibn Kathir (Arabic) 🇸🇦", description=pages[0], colour=m.BROWN)
            emb.set_footer(text=f"Surah {sn} ({surah}:{ayah}) • Page 1/{len(pages)}")
            return await i.followup.send(embed=emb, view=TafsirView(surah, ayah, "Ibn Kathir (Arabic)", "ar", pages) if len(pages) > 1 else None)
        ed_name = next((name for name, key in TAFSIR_AR_CLOUD.items() if key == ed_val), "Al-Muyassar")
        text = await asyncio.get_event_loop().run_in_executor(None, fetch_tafsir_ar_cloud, surah, ayah, ed_val)
        if not text: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Not found", colour=m.RED))
        pages = [text[i:i + 1900] for i in range(0, len(text), 1900)]
        emb = discord.Embed(title=f"{m.e('book')} {ed_name} 🇸🇦", description=pages[0], colour=m.BROWN)
        emb.set_footer(text=f"Surah {sn} ({surah}:{ayah}) • Page 1/{len(pages)}")
        await i.followup.send(embed=emb, view=TafsirView(surah, ayah, ed_name, "ar", pages) if len(pages) > 1 else None)

    # ─── DHIKR ───
    @bot.command(name="dhikr", aliases=["dz", "azkar", "dhikir"])
    async def p_dkr(ctx):
        if not _DHIKR: return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Error", description="Dhikr database not found.", colour=m.RED))
        d = random.choice(_DHIKR)
        await ctx.send(embed=_dhikr_embed(d), view=DhikrView())

    @bot.tree.command(name="dhikr", description="🕌 Get a random authentic dhikr")
    async def s_dkr(i: discord.Interaction):
        await i.response.defer()
        if not _DHIKR: return await i.followup.send(embed=discord.Embed(title=f"{m.e('cross')} Error", description="Dhikr database not found.", colour=m.RED))
        d = random.choice(_DHIKR)
        await i.followup.send(embed=_dhikr_embed(d), view=DhikrView())

    # ─── BOOKMARKS ───
    @bot.command(name="bookmarks", aliases=["bm", "saved"])
    async def p_bm(ctx, *, q=""):
        bms = m.db_bm_all(ctx.author.id)
        if not bms: return await ctx.send(embed=discord.Embed(title=f"{m.e('book')} Bookmarks", description="No bookmarks yet.\nUse `!reminder` and click 🔖!", colour=m.BLUE))
        q = q.strip()
        if q:
            last = bms[-1]
            if q.lower() in ["remove", "delete", "del", "rm"]:
                m.db_bm_remove_by_id(ctx.author.id, last["id"])
                return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Removed", description=f"**{(last.get('custom_title') or last['title'])[:100]}**", colour=m.RED))
            if q.lower().startswith(("title ", "name ", "rename ")):
                new_title = q.split(" ", 1)[1].strip()[:100]
                m.db_bm_rename(ctx.author.id, last["id"], new_title)
                return await ctx.send(embed=discord.Embed(title=f"{m.e('check')} Renamed", description=f"**{new_title}**", colour=m.GREEN))
        a = await ack(ctx, "Loading bookmarks...")
        b = bms[0]; fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, b["vid"])
        emb = _bm_send_embed(ctx.author.id, b, 0, len(bms))
        emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
        try: await a.delete()
        except: pass
        if fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000:
            view = BookmarksView(ctx.author.id, ctx.author.id, 0)
            await ctx.send(embed=emb, file=discord.File(fp, f"bm_{b['vid']}.mp4"), view=view)
        else:
            # Separate the plain URL (auto-embeds video) from the embed (info + buttons)
            url_msg = await ctx.send(content=m.koutube_url(b["url"]))
            view = BookmarksView(ctx.author.id, ctx.author.id, 0, url_msg=url_msg)
            await ctx.send(embed=emb, view=view)
        try:
            if fp and os.path.exists(fp): os.remove(fp)
        except: pass
    

    @bot.tree.command(name="bookmarks", description="🔖 View your bookmarked reminders")
    async def s_bm(i: discord.Interaction):
        await i.response.defer()
        bms = m.db_bm_all(i.user.id)
        if not bms: return await i.followup.send(embed=discord.Embed(title=f"{m.e('book')} Bookmarks", description="No bookmarks yet.\nUse `/reminder` and click 🔖!", colour=m.BLUE))
        b = bms[0]; fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, b["vid"])
        emb = _bm_send_embed(i.user.id, b, 0, len(bms))
        emb.add_field(name="📺 Source", value=f"[@{b['channel']}]({b['url']})")
        if fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000:
            view = BookmarksView(i.user.id, i.user.id, 0)
            await i.followup.send(embed=emb, file=discord.File(fp, f"bm_{b['vid']}.mp4"), view=view)
        else:
            url_msg = await i.followup.send(content=m.koutube_url(b["url"]))
            view = BookmarksView(i.user.id, i.user.id, 0, url_msg=url_msg)
            await i.followup.send(embed=emb, view=view)
        try:
            if fp and os.path.exists(fp): os.remove(fp)
        except: pass
    

    # ─── CONTACT ───
    @bot.command(name="contact", aliases=["support", "report"])
    async def p_contact(ctx, *, q=""):
        if ctx.author.id == m.OWNER_ID and q.lower().startswith("reply "):
            parts = q.split(" ", 2)
            if len(parts) >= 3:
                try:
                    uid = int(parts[1]); msg_text = parts[2]
                    user = bot.get_user(uid) or await bot.fetch_user(uid)
                    if user:
                        emb = discord.Embed(title=f"{m.e('mosque')} Reply from TazkirahBot Owner", description=msg_text, colour=m.GREEN)
                        await user.send(embed=emb)
                        await ctx.send(embed=discord.Embed(title=f"{m.e('check')} Reply Sent", description=f"To: {user}\n```{msg_text[:500]}```", colour=m.GREEN))
                    else: await ctx.send(f"{m.e('cross')} User not found.")
                except Exception as ex: await ctx.send(f"{m.e('cross')} Failed: {ex}")
            else: await ctx.send(embed=discord.Embed(title="Owner Reply", description="`!contact reply <user_id> <message>`", colour=m.BLUE))
            return
        if not m.db_ticket_open(ctx.author.id):
            return await ctx.reply(f"{m.e('cross')} You already have an open ticket. Wait for the owner to reply.", delete_after=10)
        try:
            emb = discord.Embed(title=f"{m.e('mosque')} Contact TazkirahBot Owner",
                description="*Have a question, suggestion, or issue? Send a message directly to the bot owner.*", colour=m.GOLD)
            emb.add_field(name="📋 How it works", value="1. Click **Open Ticket** below\n2. Type your message\n3. The owner will reply to you in DMs", inline=False)
            emb.set_footer(text="Your message is private • TazkirahBot Support")

            class OpenTicketView(discord.ui.View):
                def __init__(self):
                    super().__init__(timeout=None)
                @discord.ui.button(label="Open Ticket", emoji="✉️", style=discord.ButtonStyle.primary, custom_id="contact_open")
                async def open_ticket(self2, si: discord.Interaction, btn):
                    await si.response.send_modal(ContactModal())

            await ctx.author.send(embed=emb, view=OpenTicketView())
            await ctx.reply(f"{m.e('check')} Check your DMs! I have sent you the contact panel.", delete_after=10)
        except discord.Forbidden:
            m.db_ticket_close(ctx.author.id)
            await ctx.reply(f"{m.e('cross')} I cannot DM you. Enable DMs and try again.", delete_after=15)

    # ─── CHANNELS ───
    @bot.command(name="channels")
    async def p_ch(ctx):
        chs = m.db_chs()
        emb = discord.Embed(title=f"{m.e('star')} YouTube Channels", colour=m.GOLD)
        half = (len(chs) + 1) // 2
        emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[:half]), inline=True)
        if half < len(chs): emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[half:]), inline=True)
        emb.set_footer(text=f"{len(chs)} channels"); await ctx.send(embed=emb)

    @bot.command(name="chadd")
    @OWN
    async def p_ca(ctx, *, h=""):
        if not h or not h.strip(): return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`!chadd @channel_handle`", colour=m.RED))
        h2 = h.strip().lstrip("@"); m.db_add(h2)
        await ctx.send(embed=discord.Embed(title=f"{m.e('check')} Added", description=f"**@{h2}**", colour=m.GREEN))

    @bot.command(name="chremove")
    @OWN
    async def p_cr(ctx, *, h=""):
        if not h or not h.strip(): return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`!chremove @channel_handle`", colour=m.RED))
        h2 = h.strip().lstrip("@"); m.db_rm(h2)
        await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Removed", description=f"**@{h2}**", colour=m.RED))

    @bot.tree.command(name="channels", description="⭐ View tracked YouTube channels")
    async def s_ch(i: discord.Interaction):
        chs = m.db_chs()
        emb = discord.Embed(title=f"{m.e('star')} YouTube Channels", colour=m.GOLD)
        half = (len(chs) + 1) // 2
        emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[:half]), inline=True)
        if half < len(chs): emb.add_field(name="▸", value=chr(10).join(f"• [@{c}](https://youtube.com/@{c})" for c in chs[half:]), inline=True)
        emb.set_footer(text=f"{len(chs)} channels"); await i.response.send_message(embed=emb)

    @bot.tree.command(name="chadd", description="✅ Add a YouTube channel (Owner)")
    @app_commands.describe(handle="YouTube @handle")
    @app_commands.default_permissions(administrator=True)
    @OWN_S
    async def s_ca(i: discord.Interaction, handle: str): h = handle.strip().lstrip("@"); m.db_add(h); await i.response.send_message(embed=discord.Embed(title=f"{m.e('check')} Added", description=f"**@{h}**", colour=m.GREEN))

    @bot.tree.command(name="chremove", description="❌ Remove a YouTube channel (Owner)")
    @app_commands.describe(handle="YouTube @handle")
    @app_commands.default_permissions(administrator=True)
    @OWN_S
    async def s_cr(i: discord.Interaction, handle: str): h = handle.strip().lstrip("@"); m.db_rm(h); await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} Removed", description=f"**@{h}**", colour=m.RED))

    # ─── DAILY CHANNELS ───
    # dailychannel
    @bot.command(name="dailychannel", aliases=["daily"])
    @m.ADMIN
    async def _p_dc(ctx, *, q=""):
        k = "daily_channel"; t = "Daily Reminder"; ts = "8:00 UTC"; ek = "📅"
        if q.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not q.strip():
            ch_id = m.db_cfg_get(k)
            if ch_id:
                ch = bot.get_channel(int(ch_id)); ch_name = f"<#{ch_id}>" if ch else f"ID:{ch_id}"
                return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: {ch_name}\nSends at: **{ts} daily**", colour=m.BLUE))
            return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description=f"Not set. Use `!dailychannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', q)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await ctx.send(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`!dailychannel #channel` or `!dailychannel off`", colour=m.RED))

    @bot.tree.command(name="dailychannel", description="📅 Set the daily reminder channel (Admin)")
    @app_commands.describe(channel="Target channel")
    @m.ADMIN_S
    async def _s_dc(i: discord.Interaction, channel: str = None):
        k = "daily_channel"; t = "Daily Reminder"; ts = "8:00 UTC"; ek = "📅"
        if channel and channel.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not channel:
            ch_id = m.db_cfg_get(k)
            if ch_id: return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.BLUE))
            return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description="Not set. Use `/dailychannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', channel)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`/dailychannel #channel` or `/dailychannel off`", colour=m.RED))

    # quranchannel
    @bot.command(name="quranchannel")
    @m.ADMIN
    async def _p_qc(ctx, *, q=""):
        k = "quran_channel"; t = "Daily Quran"; ts = "9:00 UTC"; ek = m.e("quran")
        if q.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not q.strip():
            ch_id = m.db_cfg_get(k)
            if ch_id:
                ch = bot.get_channel(int(ch_id)); ch_name = f"<#{ch_id}>" if ch else f"ID:{ch_id}"
                return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: {ch_name}\nSends at: **{ts} daily**", colour=m.BLUE))
            return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description="Not set. Use `!quranchannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', q)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await ctx.send(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`!quranchannel #channel` or `!quranchannel off`", colour=m.RED))

    @bot.tree.command(name="quranchannel", description="📖 Set the daily Quran channel (Admin)")
    @app_commands.describe(channel="Target channel")
    @m.ADMIN_S
    async def _s_qc(i: discord.Interaction, channel: str = None):
        k = "quran_channel"; t = "Daily Quran"; ts = "9:00 UTC"; ek = m.e("quran")
        if channel and channel.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not channel:
            ch_id = m.db_cfg_get(k)
            if ch_id: return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.BLUE))
            return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description="Not set. Use `/quranchannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', channel)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`/quranchannel #channel` or `/quranchannel off`", colour=m.RED))

    # hadithchannel
    @bot.command(name="hadithchannel")
    @m.ADMIN
    async def _p_hc(ctx, *, q=""):
        k = "hadith_channel"; t = "Daily Hadith"; ts = "10:00 UTC"; ek = m.e("star")
        if q.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not q.strip():
            ch_id = m.db_cfg_get(k)
            if ch_id:
                ch = bot.get_channel(int(ch_id)); ch_name = f"<#{ch_id}>" if ch else f"ID:{ch_id}"
                return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: {ch_name}\nSends at: **{ts} daily**", colour=m.BLUE))
            return await ctx.send(embed=discord.Embed(title=f"{ek} {t}", description="Not set. Use `!hadithchannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', q)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await ctx.send(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await ctx.send(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`!hadithchannel #channel` or `!hadithchannel off`", colour=m.RED))

    @bot.tree.command(name="hadithchannel", description="⭐ Set the daily Hadith channel (Admin)")
    @app_commands.describe(channel="Target channel")
    @m.ADMIN_S
    async def _s_hc(i: discord.Interaction, channel: str = None):
        k = "hadith_channel"; t = "Daily Hadith"; ts = "10:00 UTC"; ek = m.e("star")
        if channel and channel.strip().lower() in ["off", "none", "disable", "stop"]:
            m.db_cfg_del(k); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} {t} Disabled", colour=m.RED))
        if not channel:
            ch_id = m.db_cfg_get(k)
            if ch_id: return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.BLUE))
            return await i.response.send_message(embed=discord.Embed(title=f"{ek} {t}", description="Not set. Use `/hadithchannel #channel`.", colour=m.BLUE))
        m2 = re.search(r'<#(\d+)>', channel)
        if m2: ch_id = m2.group(1); m.db_cfg_set(k, ch_id); return await i.response.send_message(embed=discord.Embed(title=f"{m.e('check')} {t} Set", description=f"Channel: <#{ch_id}>\nSends at: **{ts} daily**", colour=m.GREEN))
        await i.response.send_message(embed=discord.Embed(title=f"{m.e('cross')} Usage", description="`/hadithchannel #channel` or `/hadithchannel off`", colour=m.RED))

    # ─── DAILY TASKS ───    # ─── DAILY TASKS ───
    @tasks.loop(minutes=1)
    async def daily_loop():
        now = datetime.now(timezone.utc); ch_id = m.db_cfg_get("daily_channel")
        if not ch_id or now.hour != 8 or now.minute != 0: return
        today = now.strftime("%Y-%m-%d")
        if m.db_cfg_get("daily_last") == today: return
        try:
            ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
            if not ch: return m.db_cfg_del("daily_channel")
            from reminder import fetch_video, yt_dl, ReminderView
            v = await fetch_video()
            emb = discord.Embed(title="🕌 Daily Islamic Reminder", description=v["title"], colour=m.GOLD, timestamp=now)
            emb.add_field(name="▶️ Source", value=f"[@{v['channel']}]({v['url']})")
            fp = await asyncio.get_event_loop().run_in_executor(None, yt_dl, v["vid"])
            if fp and os.path.exists(fp) and 500 < os.path.getsize(fp) < 25000000:
                await ch.send(embed=emb, file=discord.File(fp, "daily_reminder.mp4"))
            else:
                # Separate URL (auto video embed) from the info embed
                await ch.send(content=m.koutube_url(v["url"]))
                await ch.send(embed=emb)
            try:
                if fp and os.path.exists(fp): os.remove(fp)
            except: pass
            m.db_cfg_set("daily_last", today)
            log.info("daily reminder sent to %s", ch_id)
        except Exception as ex: log.error("daily task: %s", ex)

    @tasks.loop(minutes=1)
    async def quran_loop():
        now = datetime.now(timezone.utc); ch_id = m.db_cfg_get("quran_channel")
        if not ch_id or now.hour != 9 or now.minute != 0: return
        today = now.strftime("%Y-%m-%d")
        if m.db_cfg_get("quran_last") == today: return
        try:
            ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
            if not ch: return m.db_cfg_del("quran_channel")
            s = random.randint(1, 114); a = random.randint(1, 7)
            verses = fetch_quran(s, a, a, "en.sahih")
            if not verses: return
            sn = m.SNAMES.get(s, str(s))
            emb = discord.Embed(title=f"{m.e('quran')} Daily Quran — {sn} ({s}:{a})", description=f"**{a}.** {verses[0][1]}"[:4096], colour=m.TEAL, timestamp=now)
            emb.set_footer(text="TazkirahBot • Daily Quran • Saheeh International")
            await ch.send(embed=emb); m.db_cfg_set("quran_last", today)
        except Exception as ex: log.error("quran task: %s", ex)

    @tasks.loop(minutes=1)
    async def hadith_loop():
        now = datetime.now(timezone.utc); ch_id = m.db_cfg_get("hadith_channel")
        if not ch_id or now.hour != 10 or now.minute != 0: return
        today = now.strftime("%Y-%m-%d")
        if m.db_cfg_get("hadith_last") == today: return
        try:
            ch = bot.get_channel(int(ch_id)) or await bot.fetch_channel(int(ch_id))
            if not ch: return m.db_cfg_del("hadith_channel")
            num = random.randint(1, 5000); d = fetch_hadith("bukhari", num)
            if not d: return
            emb = discord.Embed(title=f"{m.e('star')} Daily Hadith — {d['book']}", colour=m.GOLD, timestamp=now)
            emb.add_field(name=f"Hadith #{d['num']}", value=d["text"][:2000], inline=False)
            emb.add_field(name=f"{m.e('shield')} Grading", value=d["grades"], inline=False)
            emb.set_footer(text="TazkirahBot • Daily Hadith")
            await ch.send(embed=emb); m.db_cfg_set("hadith_last", today)
        except Exception as ex: log.error("hadith task: %s", ex)

    @daily_loop.before_loop
    async def _b1(): await bot.wait_until_ready()
    @quran_loop.before_loop
    async def _b2(): await bot.wait_until_ready()
    @hadith_loop.before_loop
    async def _b3(): await bot.wait_until_ready()

    daily_loop.start(); quran_loop.start(); hadith_loop.start()

    # ─── STATS ───
    @bot.command(name="stats")
    async def p_st(ctx):
        n, c = m.db_cnt(), len(m.db_chs())
        d1, d2, d3 = m.db_cfg_get("daily_channel"), m.db_cfg_get("quran_channel"), m.db_cfg_get("hadith_channel")
        emb = discord.Embed(title=f"{m.e('chart')} TazkirahBot", colour=m.TEAL, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{m.e('play')} Videos Sent", value=f"**{n}**", inline=True)
        emb.add_field(name=f"{m.e('star')} Channels", value=f"**{c}**", inline=True)
        emb.add_field(name=f"{m.e('shield')} Servers", value=f"**{len(bot.guilds)}**", inline=True)
        emb.add_field(name=f"{m.e('clock')} Ping", value=f"**{round(bot.latency * 1000)}ms**", inline=True)
        emb.add_field(name="📅 Daily", value=f"<#{d1}>" if d1 else "Off", inline=True)
        emb.add_field(name=f"{m.e('quran')} Quran", value=f"<#{d2}>" if d2 else "Off", inline=True)
        emb.add_field(name=f"{m.e('star')} Hadith", value=f"<#{d3}>" if d3 else "Off", inline=True)
        emb.add_field(name="Commands", value="/reminder /hadith /quran /tafsir /dhikr /bookmarks /channels /stats /help", inline=False)
        await ctx.send(embed=emb)

    @bot.tree.command(name="stats", description="📊 View bot statistics")
    async def s_st(i: discord.Interaction):
        n, c = m.db_cnt(), len(m.db_chs())
        d1, d2, d3 = m.db_cfg_get("daily_channel"), m.db_cfg_get("quran_channel"), m.db_cfg_get("hadith_channel")
        emb = discord.Embed(title=f"{m.e('chart')} TazkirahBot", colour=m.TEAL, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{m.e('play')} Videos Sent", value=f"**{n}**", inline=True)
        emb.add_field(name=f"{m.e('star')} Channels", value=f"**{c}**", inline=True)
        emb.add_field(name=f"{m.e('shield')} Servers", value=f"**{len(bot.guilds)}**", inline=True)
        emb.add_field(name=f"{m.e('clock')} Ping", value=f"**{round(bot.latency * 1000)}ms**", inline=True)
        emb.add_field(name="📅 Daily", value=f"<#{d1}>" if d1 else "Off", inline=True)
        emb.add_field(name=f"{m.e('quran')} Quran", value=f"<#{d2}>" if d2 else "Off", inline=True)
        emb.add_field(name=f"{m.e('star')} Hadith", value=f"<#{d3}>" if d3 else "Off", inline=True)
        emb.add_field(name="Commands", value="/reminder /hadith /quran /tafsir /dhikr /bookmarks /channels /stats /help", inline=False)
        await i.response.send_message(embed=emb)

    # ─── HELP ───
    @bot.command(name="help", aliases=["commands"])
    async def p_hlp(ctx):
        nl = chr(10)
        emb = discord.Embed(title=f"{m.e('mosque')} TazkirahBot", description="*Authentic Islamic reminders from Quran & Sunnah.*", colour=m.GOLD, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{m.e('quran')} Commands", value=nl.join([
            f"{m.e('play')} `!reminder` — Video", f"{m.e('star')} `!hadith Bukhari 1` — Hadith",
            f"{m.e('quran')} `!quran 17:9-12` — Quran", f"{m.e('book')} `!tafsir 2 255` — Tafsir",
            f"{m.e('chart')} `!stats` — Stats", f"{m.e('sparkle')} `!dhikr` — Dhikr",
            f"{m.e('info')} `!help` — Menu"]), inline=False)
        emb.add_field(name=f"{m.e('crown')} Hadith", value=", ".join(k.title() for k in HMAP), inline=False)
        emb.add_field(name=f"{m.e('quran')} Quran", value=nl.join([f"{m.e('check')} 12 Translations", f"{m.e('mic')} 8 Reciters", f"{m.e('sparkle')} Copy & Arabic"]), inline=True)
        emb.add_field(name=f"{m.e('book')} Tafsir", value=nl.join(["7 Arabic + 3 English editions", "Ibn Kathir full tafsir"]), inline=True)
        if ctx.author.id == m.OWNER_ID:
            emb.add_field(name=f"{m.e('crown')} Owner", value=nl.join([f"{m.e('check')} `!chadd` / `!chremove`", "📅 `!dailychannel` / `!quranchannel` / `!hadithchannel`"]), inline=False)
        emb.set_footer(text="JazakAllah Khair • TazkirahBot"); await ctx.send(embed=emb)

    @bot.tree.command(name="help", description="ℹ️ Show help menu")
    async def s_hlp(i: discord.Interaction):
        await i.response.defer()
        nl = chr(10)
        emb = discord.Embed(title=f"{m.e('mosque')} TazkirahBot", description="*Authentic Islamic reminders from Quran & Sunnah.*", colour=m.GOLD, timestamp=datetime.now(timezone.utc))
        emb.add_field(name=f"{m.e('quran')} Commands", value=nl.join([
            f"{m.e('play')} `/reminder` — Video", f"{m.e('star')} `/hadith` — Hadith",
            f"{m.e('quran')} `/quran` — Quran", f"{m.e('book')} `/tafsir` — Tafsir",
            f"{m.e('chart')} `/stats` — Stats", f"{m.e('sparkle')} `/dhikr` — Dhikr",
            f"{m.e('info')} `/help` — Menu"]), inline=False)
        emb.add_field(name=f"{m.e('crown')} Hadith", value=", ".join(k.title() for k in HMAP), inline=False)
        emb.add_field(name=f"{m.e('quran')} Quran", value=nl.join([f"{m.e('check')} 12 Translations", f"{m.e('mic')} 8 Reciters"]), inline=True)
        emb.add_field(name=f"{m.e('book')} Tafsir", value=nl.join(["7 Arabic + 3 English editions"]), inline=True)
        if i.user.id == m.OWNER_ID:
            emb.add_field(name=f"{m.e('crown')} Owner", value=f"{m.e('check')} `/chadd` `/chremove` `/dailychannel` `/quranchannel` `/hadithchannel`", inline=False)
        emb.set_footer(text="JazakAllah Khair • TazkirahBot"); await i.followup.send(embed=emb)

    # ─── PING ───
    @bot.command(name="ping")
    async def p_ping(ctx): await ctx.send(embed=discord.Embed(title=f"{m.e('check')} Pong!", description=f"**{round(bot.latency * 1000)}ms**", colour=m.GREEN))

    @bot.tree.command(name="ping", description="⏳ Check bot latency")
    async def s_ping(i: discord.Interaction): await i.response.send_message(embed=discord.Embed(title=f"{m.e('check')} Pong!", description=f"**{round(bot.latency * 1000)}ms**", colour=m.GREEN))
