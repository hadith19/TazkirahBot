"""Discord reader for Know Your Creed's public book-scan API."""
import asyncio
import json
import logging
import urllib.request
from urllib.parse import urlparse

import discord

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
        self.reader.page = page
        self.reader.update_buttons()
        await interaction.response.edit_message(embed=self.reader.embed(), view=self.reader)

class BookReader(discord.ui.View):
    def __init__(self, owner_id, books, selected_book):
        super().__init__(timeout=600)
        self.owner_id = owner_id
        self.books = books
        self.book = selected_book
        self.file_index = 0
        self.page = 1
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

    def embed(self):
        f = self.current_file
        e = discord.Embed(title=self.book['title'][:256],
            description=f"**{f['name'][:500]}**\nPage {self.page} of {f['pages']} (scan number)", colour=0x1ABC9C)
        e.set_image(url=scan_url(f, self.page))
        e.set_footer(text='Know Your Creed • Image scan; scan numbering may differ from printed page numbers')
        return e

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message('Run !book or /book to open your own reader.', ephemeral=True)
            return False
        return True

    async def choose_book(self, interaction):
        await interaction.response.defer()
        try:
            book = await asyncio.to_thread(load_book, int(self.book_select.values[0]))
        except Exception:
            log.exception('Unable to load book')
            return await interaction.followup.send('Could not load that book. Please try again.', ephemeral=True)
        self.book = book
        self.file_index = 0
        self.page = 1
        for option in self.book_select.options:
            option.default = option.value == str(book['n'])
        self.file_select.options = self.file_options()
        self.update_buttons()
        await interaction.edit_original_response(embed=self.embed(), view=self)

    async def choose_file(self, interaction):
        self.file_index = int(self.file_select.values[0])
        self.page = 1
        self.file_select.options = self.file_options()
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='◀ Previous', style=discord.ButtonStyle.secondary, row=2)
    async def prev_page(self, interaction, button):
        self.page -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Go to page', style=discord.ButtonStyle.primary, row=2)
    async def go_page(self, interaction, button):
        await interaction.response.send_modal(PageModal(self))

    @discord.ui.button(label='Next ▶', style=discord.ButtonStyle.secondary, row=2)
    async def next_page(self, interaction, button):
        self.page += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)
