"""Page-image reader for the public Noor Quran Mushaf API."""
import asyncio
import io
import json
import logging
import re
import urllib.request
from urllib.parse import urlparse

import discord
from ui_helpers import icon, button_icon, FEEDBACK_NOTE

log = logging.getLogger('TazkirahBot')
API = 'https://noor-quran-reader-2026.surge.sh/api/v1'
HOSTS = {'noor-quran-reader-2026.surge.sh', 'noor-quran-p2.surge.sh', 'noor-quran-p3.surge.sh'}
MAX_IMAGE_BYTES = 7_000_000

def allowed_url(url):
    parsed = urlparse(url)
    return (parsed.scheme == 'https' and parsed.hostname in HOSTS and
            parsed.username is None and parsed.password is None and parsed.port in (None, 443))

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not allowed_url(newurl):
            raise ValueError('Unexpected redirect host')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

_OPENER = urllib.request.build_opener(SafeRedirect())

def get_json(path):
    req = urllib.request.Request(API + path, headers={'User-Agent': 'TazkirahBot/1.0', 'Accept': 'application/json'})
    with _OPENER.open(req, timeout=15) as response:
        raw = response.read(1_000_001)
    if len(raw) > 1_000_000:
        raise ValueError('API response too large')
    return json.loads(raw)

def load_editions():
    data = get_json('/mushaf.json')
    editions = []
    for item in data.get('editions', []):
        if (isinstance(item, dict) and isinstance(item.get('id'), str)
                and re.fullmatch(r'[a-z0-9-]{1,80}', item['id'])
                and isinstance(item.get('name'), str) and item['name']
                and isinstance(item.get('pages'), int) and 1 <= item['pages'] <= 2000):
            editions.append({'id': item['id'], 'name': item['name'], 'pages': item['pages']})
    if not editions:
        raise ValueError('No Mushaf editions available')
    return editions[:25]

def fetch_page(edition, page):
    """Resolve page via API and fetch its image; bound size and validate hosts."""
    eid = edition['id']
    if not re.fullmatch(r'[a-z0-9-]{1,80}', eid) or not isinstance(page, int) or not 1 <= page <= edition['pages']:
        raise ValueError('Invalid edition or page')
    result = get_json(f'/mushaf/{eid}/{page}.json')
    image_url = result.get('image', '')
    if (result.get('edition') != eid or result.get('page') != page or not isinstance(image_url, str)
            or not allowed_url(image_url)):
        raise ValueError('Unexpected page API response')
    req = urllib.request.Request(image_url, headers={'User-Agent': 'TazkirahBot/1.0', 'Accept': 'image/webp'})
    with _OPENER.open(req, timeout=20) as response:
        if not allowed_url(response.geturl()) or response.headers.get_content_type() != 'image/webp':
            raise ValueError('Unexpected image response')
        data = response.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES or len(data) < 12 or data[:4] != b'RIFF' or data[8:12] != b'WEBP':
        raise ValueError('Invalid or oversized page image')
    return data

def page_file(data):
    return discord.File(io.BytesIO(data), filename='mushaf.webp')

class MushafPageModal(discord.ui.Modal, title='Go to Mushaf page'):
    page_input = discord.ui.TextInput(label='Page number', placeholder='e.g. 12', max_length=4)
    def __init__(self, reader):
        super().__init__()
        self.reader = reader
    async def on_submit(self, interaction):
        if interaction.user.id != self.reader.owner_id:
            return await interaction.response.send_message('Open your own Mushaf reader with !mushaf.', ephemeral=True)
        try:
            page = int(self.page_input.value.strip())
            if not 1 <= page <= self.reader.edition['pages']:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message(f"Enter a page from 1 to {self.reader.edition['pages']}.", ephemeral=True)
        await self.reader.change_page(interaction, page=page)

class MushafReader(discord.ui.LayoutView):
    """Mushaf scan reader with edition selection embedded in its gold V2 card."""
    def __init__(self, owner_id, editions):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.editions = editions
        self.edition = editions[0]
        self.page = 1
        self.lock = asyncio.Lock()
        self.edition_select = discord.ui.Select(placeholder='Choose a Mushaf edition', options=[
            discord.SelectOption(label=e['name'][:100], value=e['id'],
                                 description=f"{e['pages']} pages", default=e['id'] == self.edition['id'])
            for e in editions])
        self.edition_select.callback = self.choose_edition
        self.edition_row = discord.ui.ActionRow(self.edition_select)
        self.prev_page_button = discord.ui.Button(label='Previous', emoji=button_icon('previous'),
                                                   style=discord.ButtonStyle.secondary)
        self.go_page_button = discord.ui.Button(label='Go to page', emoji=button_icon('pen'),
                                                 style=discord.ButtonStyle.primary)
        self.next_page_button = discord.ui.Button(label='Next', emoji=button_icon('next'),
                                                   style=discord.ButtonStyle.secondary)
        self.prev_page_button.callback = self.on_prev_page
        self.go_page_button.callback = self.on_go_page
        self.next_page_button.callback = self.on_next_page
        self.navigation_row = discord.ui.ActionRow(
            self.prev_page_button, self.go_page_button, self.next_page_button)
        self.heading_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.media_gallery = discord.ui.MediaGallery(
            discord.MediaGalleryItem('attachment://mushaf.webp', description='Mushaf page 1'))
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.media_gallery,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.edition_row,
            self.navigation_row,
            self.footer_display,
            accent_colour=0xDAA520)
        self.add_item(self.container)
        self.update_buttons()
        self._render()

    def update_buttons(self):
        self.prev_page_button.disabled = self.page <= 1
        self.next_page_button.disabled = self.page >= self.edition['pages']

    def _render(self):
        edition_name = discord.utils.escape_markdown(str(self.edition.get('name') or 'Mushaf'))[:350]
        self.heading_display.content = (
            f"# {icon('quran')} Mushaf reader\n**{edition_name}** · Page {self.page} of {self.edition['pages']}")
        self.media_gallery.items = [discord.MediaGalleryItem(
            'attachment://mushaf.webp',
            description=f'{edition_name}, page {self.page} of {self.edition["pages"]}'[:256])]
        self.footer_display.content = f'-# Noor Quran • Printed page numbering • {FEEDBACK_NOTE}'

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message('Run !mushaf or /mushaf to open your own reader.', ephemeral=True)
            return False
        return True

    async def change_page(self, interaction, *, page=None, delta=None, edition_id=None):
        await interaction.response.defer()
        async with self.lock:
            old_edition, old_page = self.edition, self.page
            try:
                edition = next(e for e in self.editions if e['id'] == edition_id) if edition_id is not None else self.edition
                target = 1 if edition_id is not None else (self.page + delta if delta is not None else page)
                data = await asyncio.to_thread(fetch_page, edition, target)
                self.edition, self.page = edition, target
                for option in self.edition_select.options:
                    option.default = option.value == edition['id']
                self.update_buttons()
                self._render()
                await interaction.edit_original_response(view=self, attachments=[page_file(data)])
            except Exception:
                self.edition, self.page = old_edition, old_page
                for option in self.edition_select.options:
                    option.default = option.value == old_edition['id']
                self.update_buttons()
                self._render()
                log.exception('Unable to load Mushaf page')
                await interaction.followup.send(
                    'Could not load that page. The current page has not changed; please try again.', ephemeral=True)

    async def choose_edition(self, interaction):
        await self.change_page(interaction, edition_id=self.edition_select.values[0])

    async def on_prev_page(self, interaction):
        await self.change_page(interaction, delta=-1)

    async def on_go_page(self, interaction):
        await interaction.response.send_modal(MushafPageModal(self))

    async def on_next_page(self, interaction):
        await self.change_page(interaction, delta=1)
