"""Discord reader for Know Your Creed's public book-scan API."""
import asyncio
import json
import io
import logging
import urllib.request
from urllib.parse import urlparse

import discord
from ui_helpers import FeedbackEmbed, icon, button_icon

log = logging.getLogger('TazkirahBot')
API = 'https://know-your-creed.surge.sh/api/v1'

def get_json(path):
    request = urllib.request.Request(API + path, headers={'User-Agent': 'TazkirahBot/1.0', 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.load(response)

def load_library():
    data = get_json('/books.json')
    books = data.get('books', [])
    return [b for b in books if isinstance(b.get('n'), int) and b.get('title')][:25]

def load_book(number):
    if not isinstance(number, int) or not 1 <= number <= 1000:
        raise ValueError('Invalid book number')
    data = get_json(f'/books/{number}.json')
    files = []
    for item in data.get('files', []):
        base = item.get('pageBase', '')
        parsed = urlparse(base)
        # Only allow the documented public book-scan hosts in embeds.
        if (parsed.scheme == 'https' and parsed.hostname in {'kuc-books-1.surge.sh', 'kuc-books-2.surge.sh', 'kuc-books-3.surge.sh'}
                and isinstance(item.get('pages'), int) and item['pages'] > 0 and item.get('name')):
            files.append(item)
    if not files:
        raise ValueError('No readable scans available for this book')
    data['files'] = files[:25]
    return data

def scan_url(file, page):
    if not 1 <= page <= file['pages']:
        raise ValueError('Page out of range')
    return f"{file['pageBase'].rstrip('/')}/{page:03d}.jpg"

MAX_SCAN_BYTES = 7_000_000

def fetch_scan(file, page):
    """Fetch a bounded JPEG before changing the displayed Discord message."""
    req = urllib.request.Request(scan_url(file, page), headers={'User-Agent': 'TazkirahBot/1.0', 'Accept': 'image/jpeg'})
    with urllib.request.urlopen(req, timeout=20) as response:
        final = urlparse(response.geturl())
        if final.scheme != 'https' or final.hostname not in {'kuc-books-1.surge.sh', 'kuc-books-2.surge.sh', 'kuc-books-3.surge.sh'}:
            raise ValueError('Unexpected image host')
        if response.headers.get_content_type() != 'image/jpeg':
            raise ValueError('Scan is not a JPEG')
        raw = response.read(MAX_SCAN_BYTES + 1)
    if len(raw) > MAX_SCAN_BYTES or not raw.startswith(b'\xff\xd8\xff'):
        raise ValueError('Invalid or oversized JPEG scan')
    return raw

def scan_file(data):
    return discord.File(io.BytesIO(data), filename='page.jpg')

class PageModal(discord.ui.Modal, title='Go to page'):
    page_input = discord.ui.TextInput(label='Page number (scan number)', placeholder='e.g. 12', max_length=6)
    def __init__(self, reader):
        super().__init__()
        self.reader = reader
    async def on_submit(self, interaction):
        try:
            page = int(self.page_input.value.strip())
            if not 1 <= page <= self.reader.current_file['pages']:
                raise ValueError
        except ValueError:
            return await interaction.response.send_message(f"Enter a page number from 1 to {self.reader.current_file['pages']}.", ephemeral=True)
        await self.reader.change_page(interaction, page=page)

class BookReader(discord.ui.View):
    def __init__(self, owner_id, books, selected_book):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.books = books
        self.book = selected_book
        self.file_index = 0
        self.page = 1
        self.lock = asyncio.Lock()
        self.book_select = discord.ui.Select(placeholder='Choose a book', row=0, options=[
            discord.SelectOption(label=b['title'][:100], value=str(b['n']),
                                 description=(b.get('author') or 'Know Your Creed')[:100],
                                 default=b['n'] == self.book['n']) for b in books])
        self.book_select.callback = self.choose_book
        self.add_item(self.book_select)
        self.file_select = discord.ui.Select(placeholder='Choose an edition or explanation', row=1,
                                             options=self.file_options())
        self.file_select.callback = self.choose_file
        self.add_item(self.file_select)
        self.update_buttons()

    @property
    def current_file(self):
        return self.book['files'][self.file_index]

    def file_options(self):
        return [discord.SelectOption(label=f['name'][:100], value=str(i),
                   description=f"{f.get('type', 'Text')} • {f['pages']} pages"[:100], default=i == self.file_index)
                for i, f in enumerate(self.book['files'])]

    def update_buttons(self):
        self.prev_page.disabled = self.page <= 1
        self.next_page.disabled = self.page >= self.current_file['pages']

    def embed(self, attached=False):
        f = self.current_file
        e = FeedbackEmbed(title=f"{icon('book')}  {self.book['title']}"[:256],
            description=f"**{f['name'][:500]}**\n-# Scan {self.page} of {f['pages']}", colour=0x1ABC9C)
        e.set_image(url='attachment://page.jpg' if attached else scan_url(f, self.page))
        e.set_footer(text='Know Your Creed • Image scan; scan numbering may differ from printed page numbers')
        return e

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message('Run !book or /book to open your own reader.', ephemeral=True)
            return False
        return True

    async def change_page(self, interaction, *, page=None, delta=None, book_id=None, file_index=None):
        # Acknowledge immediately, then leave the old page visible until the new image is ready.
        await interaction.response.defer()
        async with self.lock:
            previous_state = (self.book, self.file_index, self.page)
            try:
                book = await asyncio.to_thread(load_book, book_id) if book_id is not None else self.book
                index = 0 if book_id is not None else (file_index if file_index is not None else self.file_index)
                target = book['files'][index]
                new_page = 1 if book_id is not None or file_index is not None else (self.page + delta if delta is not None else page)
                data = await asyncio.to_thread(fetch_scan, target, new_page)
                self.book, self.file_index, self.page = book, index, new_page
                for option in self.book_select.options:
                    option.default = option.value == str(book['n'])
                self.file_select.options = self.file_options()
                self.update_buttons()
                await interaction.edit_original_response(embed=self.embed(attached=True), view=self,
                                                         attachments=[scan_file(data)])
            except Exception:
                self.book, self.file_index, self.page = previous_state
                self.file_select.options = self.file_options()
                for option in self.book_select.options:
                    option.default = option.value == str(self.book['n'])
                self.update_buttons()
                log.exception('Unable to load book page')
                await interaction.followup.send('Could not load that page. The current page has not changed; please try again.', ephemeral=True)

    async def choose_book(self, interaction):
        await self.change_page(interaction, book_id=int(self.book_select.values[0]))

    async def choose_file(self, interaction):
        await self.change_page(interaction, file_index=int(self.file_select.values[0]))

    @discord.ui.button(label='Previous', emoji=button_icon('previous'), style=discord.ButtonStyle.secondary, row=2)
    async def prev_page(self, interaction, button):
        await self.change_page(interaction, delta=-1)

    @discord.ui.button(label='Go to page', emoji=button_icon('pen'), style=discord.ButtonStyle.primary, row=2)
    async def go_page(self, interaction, button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label='Next', emoji=button_icon('next'), style=discord.ButtonStyle.secondary, row=2)
    async def next_page(self, interaction, button):
        await self.change_page(interaction, delta=1)
