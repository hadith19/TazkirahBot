"""Interactive Quran video maker using Noor's in-process renderer."""
import asyncio
import io
import logging
import re

import discord
from ui_helpers import FeedbackEmbed, add_note, icon, button_icon
import quran_video as noor

log = logging.getLogger('TazkirahBot')
_render_lock = asyncio.Lock()


def parse_range(text, surah):
    match = re.fullmatch(r'\s*(\d{1,3})\s*(?:-\s*(\d{1,3}))?\s*', text)
    if not match or not 1 <= surah <= len(noor.AYAH_COUNTS):
        raise ValueError('Enter an ayah number or range such as 6-10.')
    start = int(match.group(1))
    end = int(match.group(2) or start)
    if start < 1 or end < start or end > noor.AYAH_COUNTS[surah - 1]:
        raise ValueError(f'Choose valid ayahs from 1 to {noor.AYAH_COUNTS[surah - 1]} for this surah.')
    if end - start + 1 > 5:
        raise ValueError('Choose no more than 5 ayahs per video.')
    return start, end


class SurahSelect(discord.ui.Select):
    def __init__(self, view):
        start = view.page * 25
        choices = [discord.SelectOption(label=f'{i + 1}. {name}', value=str(i + 1),
                   default=(i + 1 == view.surah))
                   for i, name in list(enumerate(noor.SURAH_NAMES))[start:start + 25]]
        super().__init__(placeholder=f'Select surah ({start + 1}–{min(start + 25, 114)})', options=choices, row=0)

    async def callback(self, interaction):
        # refresh() replaces this select, detaching it from the view; retain
        # the parent before rebuilding components. Acknowledge Discord first.
        view = self.view
        selected = int(self.values[0])
        await interaction.response.defer()
        view.surah = selected
        view.verse_range = None
        view.refresh()
        await interaction.edit_original_response(embed=view.embed(), view=view)


class ReciterSelect(discord.ui.Select):
    def __init__(self, view):
        choices = [discord.SelectOption(label=name, value=rid, default=rid == view.reciter)
                   for rid, name, _ in noor.RECITERS]
        super().__init__(placeholder='Select a reciter', options=choices, row=1)

    async def callback(self, interaction):
        view = self.view
        selected = self.values[0]
        await interaction.response.defer()
        view.reciter = selected
        view.refresh()
        await interaction.edit_original_response(embed=view.embed(), view=view)


class RangeModal(discord.ui.Modal, title='Choose ayah range'):
    verses = discord.ui.TextInput(label='Ayah number or range (up to 5)', placeholder='e.g. 6-10', max_length=7)

    def __init__(self, view):
        super().__init__()
        self.reader = view
        self.surah = view.surah

    async def on_submit(self, interaction):
        view = self.reader
        if interaction.user.id != view.owner_id:
            return await interaction.response.send_message(add_note('Run !video to open your own video maker.'), ephemeral=True)
        if view.surah != self.surah:
            return await interaction.response.send_message(add_note('The surah changed; please enter the range again.'), ephemeral=True)
        try:
            view.verse_range = parse_range(self.verses.value, view.surah)
        except ValueError as exc:
            return await interaction.response.send_message(add_note(str(exc)), ephemeral=True)
        view.refresh()
        await interaction.response.edit_message(embed=view.embed(), view=view)


class VideoMaker(discord.ui.View):
    def __init__(self, owner_id):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.surah = 1
        self.page = 0
        self.reciter = 'alafasy'
        self.verse_range = None
        self.busy = False
        self.refresh()

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(add_note('Run !video to open your own video maker.'), ephemeral=True)
            return False
        return True

    def refresh(self):
        # Retain the decorated buttons but replace selects to update defaults and page.
        for item in list(self.children):
            if isinstance(item, discord.ui.Select):
                self.remove_item(item)
        self.add_item(SurahSelect(self))
        self.add_item(ReciterSelect(self))
        self.prev.disabled = self.page == 0 or self.busy
        self.next.disabled = self.page >= 4 or self.busy
        self.make.disabled = self.verse_range is None or self.busy
        self.choose_range.disabled = self.busy
        for item in self.children:
            if isinstance(item, discord.ui.Select):
                item.disabled = self.busy

    def embed(self):
        verse = 'Choose an ayah range below' if self.verse_range is None else f'{self.verse_range[0]}–{self.verse_range[1]}'
        reciter = next(name for rid, name, _ in noor.RECITERS if rid == self.reciter)
        emb = FeedbackEmbed(title='Create a Quran video', color=0x1ABC9C,
            description='Choose a surah, reciter and up to five ayahs. The finished portrait video will be sent here.')
        emb.add_field(name='Surah', value=f'{self.surah}. {noor.SURAH_NAMES[self.surah - 1]}', inline=True)
        emb.add_field(name='Reciter', value=reciter, inline=True)
        emb.add_field(name='Ayah range', value=verse, inline=False)
        emb.set_footer(text='Use the arrows to browse all 114 surahs • Rendering may take several minutes')
        return emb

    @discord.ui.button(label='Previous surahs', emoji=button_icon('previous'), style=discord.ButtonStyle.secondary, row=2)
    async def prev(self, interaction, button):
        self.page = max(0, self.page - 1)
        self.refresh()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Next surahs', emoji=button_icon('next'), style=discord.ButtonStyle.secondary, row=2)
    async def next(self, interaction, button):
        self.page = min(4, self.page + 1)
        self.refresh()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Choose ayahs', emoji=button_icon('pen'), style=discord.ButtonStyle.primary, row=2)
    async def choose_range(self, interaction, button):
        await interaction.response.send_modal(RangeModal(self))

    @discord.ui.button(label='Make video', emoji=button_icon('video'), style=discord.ButtonStyle.success, row=3)
    async def make(self, interaction, button):
        if self.verse_range is None or self.busy:
            return await interaction.response.send_message(add_note('Choose an ayah range first.'), ephemeral=True)
        if _render_lock.locked():
            return await interaction.response.send_message(add_note('A video is already rendering. Please try again when it finishes.'), ephemeral=True)
        # Acquire before acknowledging, avoiding simultaneous jobs on a small host.
        await _render_lock.acquire()
        self.busy = True
        self.refresh()
        start, end = self.verse_range
        surah, reciter = self.surah, self.reciter
        limit = min(9_500_000, getattr(interaction.guild, 'filesize_limit', 10_000_000) - 100_000)
        try:
            await interaction.response.edit_message(embed=self.embed(), view=self)
            await interaction.followup.send(add_note(f'{icon("video")} Rendering your video; this may take several minutes.'))
            data = await asyncio.to_thread(noor.render, reciter=reciter,
                verses=','.join(f'{surah}:{n}' for n in range(start, end + 1)),
                preset='shorts', width=720, height=1280, fps=24, max_bytes=limit)
            if len(data) > limit:
                return await interaction.followup.send(add_note('The video is too large for Discord. Try fewer ayahs.'))
            await interaction.followup.send(content=add_note(f'{icon("quran")} Surah {surah}, ayahs {start}–{end}'),
                file=discord.File(io.BytesIO(data), filename=f'quran-{surah}-{start}-{end}.mp4'))
        except Exception:
            log.exception('Quran video render or upload failed')
            try:
                await interaction.followup.send(add_note('Could not create or send the video. Please try again later or choose fewer ayahs.'))
            except discord.HTTPException:
                log.exception('Could not send video error message')
        finally:
            self.busy = False
            self.refresh()
            _render_lock.release()
            try:
                await interaction.message.edit(embed=self.embed(), view=self)
            except discord.HTTPException:
                pass
