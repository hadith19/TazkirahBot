"""Interactive Quran video maker using Noor's in-process renderer."""
import asyncio
import io
import logging
import re

import discord
from ui_helpers import add_note, icon, button_icon, FEEDBACK_NOTE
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
        self.maker = view
        start = view.page * 25
        choices = [discord.SelectOption(label=f'{i + 1}. {name}', value=str(i + 1),
                   default=(i + 1 == view.surah))
                   for i, name in list(enumerate(noor.SURAH_NAMES))[start:start + 25]]
        super().__init__(placeholder=f'Select surah ({start + 1}–{min(start + 25, 114)})', options=choices)

    async def callback(self, interaction):
        view = self.maker
        selected = int(self.values[0])
        await interaction.response.defer()
        view.surah = selected
        view.verse_range = None
        view.refresh()
        await interaction.edit_original_response(view=view)


class ReciterSelect(discord.ui.Select):
    def __init__(self, view):
        self.maker = view
        choices = [discord.SelectOption(label=name, value=rid, default=rid == view.reciter)
                   for rid, name, _ in noor.RECITERS]
        super().__init__(placeholder='Select a reciter', options=choices)

    async def callback(self, interaction):
        view = self.maker
        selected = self.values[0]
        await interaction.response.defer()
        view.reciter = selected
        view.refresh()
        await interaction.edit_original_response(view=view)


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
        await interaction.response.edit_message(view=view)


class VideoMaker(discord.ui.LayoutView):
    """Quran video builder with surah and reciter menus inside its gold V2 card."""
    def __init__(self, owner_id):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.surah = 1
        self.page = 0
        self.reciter = 'alafasy'
        self.verse_range = None
        self.busy = False
        self.header_display = discord.ui.TextDisplay('')
        self.summary_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.refresh()

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(add_note('Run !video to open your own video maker.'), ephemeral=True)
            return False
        return True

    def _render(self):
        verse = 'Choose an ayah range below' if self.verse_range is None else f'{self.verse_range[0]}–{self.verse_range[1]}'
        reciter = next(name for rid, name, _ in noor.RECITERS if rid == self.reciter)
        status = ('Rendering a video…' if self.busy else
                  'Choose a surah, reciter and up to five ayahs. The portrait video will be sent here.')
        self.header_display.content = '# Create a Quran video'
        self.summary_display.content = (
            f'**Surah:** {self.surah}. {noor.SURAH_NAMES[self.surah - 1]}  •  **Reciter:** {reciter}\n'
            f'**Ayah range:** {verse}\n\n{status}')
        self.footer_display.content = (
            f'-# Use arrows to browse all 114 surahs • Rendering may take several minutes • {FEEDBACK_NOTE}')

    def refresh(self):
        self.clear_items()
        self.surah_select = SurahSelect(self)
        self.reciter_select = ReciterSelect(self)
        self.surah_select.disabled = self.busy
        self.reciter_select.disabled = self.busy
        self.surah_row = discord.ui.ActionRow(self.surah_select)
        self.reciter_row = discord.ui.ActionRow(self.reciter_select)

        self.prev_button = discord.ui.Button(label='Previous surahs', emoji=button_icon('previous'),
                                              style=discord.ButtonStyle.secondary,
                                              disabled=self.page == 0 or self.busy)
        self.next_button = discord.ui.Button(label='Next surahs', emoji=button_icon('next'),
                                              style=discord.ButtonStyle.secondary,
                                              disabled=self.page >= 4 or self.busy)
        self.choose_range_button = discord.ui.Button(label='Choose ayahs', emoji=button_icon('pen'),
                                                      style=discord.ButtonStyle.primary, disabled=self.busy)
        self.make = discord.ui.Button(label='Make video', emoji=button_icon('video'),
                                      style=discord.ButtonStyle.success,
                                      disabled=self.verse_range is None or self.busy)
        self.prev_button.callback = self.on_prev
        self.next_button.callback = self.on_next
        self.choose_range_button.callback = self.on_choose_range
        self.make.callback = self.on_make
        self.navigation_row = discord.ui.ActionRow(
            self.prev_button, self.next_button, self.choose_range_button)
        self.make_row = discord.ui.ActionRow(self.make)
        self._render()
        self.container = discord.ui.Container(
            self.header_display,
            self.summary_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.surah_row,
            self.reciter_row,
            self.navigation_row,
            self.make_row,
            self.footer_display,
            accent_colour=0xDAA520)
        self.add_item(self.container)

    async def on_prev(self, interaction):
        self.page = max(0, self.page - 1)
        self.refresh()
        await interaction.response.edit_message(view=self)

    async def on_next(self, interaction):
        self.page = min(4, self.page + 1)
        self.refresh()
        await interaction.response.edit_message(view=self)

    async def on_choose_range(self, interaction):
        await interaction.response.send_modal(RangeModal(self))

    async def on_make(self, interaction):
        if self.verse_range is None or self.busy:
            return await interaction.response.send_message(add_note('Choose an ayah range first.'), ephemeral=True)
        if _render_lock.locked():
            return await interaction.response.send_message(
                add_note('A video is already rendering. Please try again when it finishes.'), ephemeral=True)
        # Acquire before acknowledging, avoiding simultaneous jobs on a small host.
        await _render_lock.acquire()
        self.busy = True
        self.refresh()
        start, end = self.verse_range
        surah, reciter = self.surah, self.reciter
        limit = min(9_500_000, getattr(interaction.guild, 'filesize_limit', 10_000_000) - 100_000)
        try:
            await interaction.response.edit_message(view=self)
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
                await interaction.message.edit(view=self)
            except discord.HTTPException:
                pass
