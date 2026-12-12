"""English al-fatawa.com search, with source attribution and result navigation."""
import asyncio
import json
import logging
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import discord

log = logging.getLogger('TazkirahBot')
BASE = 'https://al-fatawa.com'
STOP = frozenset('what are is the a an of in for to on and how does can do i my'.split())

class TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'p', 'div', 'li'):
            self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in ('p', 'div', 'li'):
            self.parts.append('\n')
    def handle_data(self, data):
        self.parts.append(data)
    def text(self):
        return re.sub(r'\n{3,}', '\n\n', ''.join(self.parts)).strip()

def clean_html(value):
    parser = TextExtractor()
    parser.feed(value or '')
    return parser.text()

def search_fatawa(query):
    params = urllib.parse.urlencode({'query': query, 'mode': 'advanced',
        'scholars': json.dumps(['baz', 'uthaymeen', 'albani', 'fawzan', 'lajna']),
        'page': 1, 'lang': 'en'})
    req = urllib.request.Request(BASE + '/api/search?' + params,
                                 headers={'Accept': 'application/json', 'User-Agent': 'TazkirahBot/1.0'})
    with urllib.request.urlopen(req, timeout=15) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get('results'), list):
        raise ValueError('Unexpected al-fatawa response')
    results = []
    for row in data['results']:
        if not isinstance(row, dict):
            continue
        path = row.get('path') or ''
        if not isinstance(path, str) or not path.startswith('/en/fatwa/') or path.startswith('//'):
            continue
        title = clean_html(row.get('title') or '')
        text = clean_html(row.get('fatwa') or '')
        if title and text:
            results.append({'title': title, 'text': text, 'scholar': clean_html(row.get('scholar') or '') or 'Not specified', 'url': BASE + path})
    # Prioritize title matches, but make no claim that any result answers the query.
    words = {w for w in re.findall(r'[^\W_]+', query.casefold()) if w not in STOP}
    def relevance(row):
        tokens = set(re.findall(r'[^\W_]+', row['title'].casefold()))
        return len(words & tokens)
    return sorted(results, key=relevance, reverse=True)[:10]

def split_text(text, size=3500):
    chunks = []
    while len(text) > size:
        pos = text.rfind('\n', 0, size + 1)
        if pos < size // 2:
            pos = text.rfind(' ', 0, size + 1)
        if pos < size // 2:
            pos = size
        chunks.append(text[:pos].strip())
        text = text[pos:].strip()
    if text:
        chunks.append(text)
    return chunks or ['Text unavailable.']

class FatwaView(discord.ui.View):
    def __init__(self, results, owner_id):
        super().__init__(timeout=600)
        self.results = results
        self.owner_id = owner_id
        self.index = 0
        self.page = 0
        self.selector = discord.ui.Select(placeholder='Choose a related fatwa', options=[
            discord.SelectOption(label=row['title'][:100], value=str(i),
                                 description=row['scholar'][:100])
            for i, row in enumerate(results)], row=0)
        self.selector.callback = self.select_result
        self.add_item(self.selector)
        self.update_buttons()

    def update_buttons(self):
        pages = split_text(self.results[self.index]['text'])
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page >= len(pages) - 1

    def embed(self):
        row = self.results[self.index]
        pages = split_text(row['text'])
        embed = discord.Embed(title=row['title'][:256], url=row['url'],
                              description=pages[self.page], colour=0xDAA520)
        embed.add_field(name='Scholar', value=row['scholar'][:1024], inline=False)
        embed.add_field(name='Source', value=f"[Read on al-fatawa.com]({row['url']})", inline=False)
        embed.set_footer(text=f"Search excerpt • Result {self.index + 1}/{len(self.results)} • Part {self.page + 1}/{len(pages)} • Check full source and relevance")
        return embed

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message('Run your own !fatwa or /fatwa search to browse.', ephemeral=True)
            return False
        return True

    async def select_result(self, interaction):
        self.index = int(self.selector.values[0]); self.page = 0
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Previous part', style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction, button):
        self.page -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Next part', style=discord.ButtonStyle.secondary, row=1)
    async def next_page(self, interaction, button):
        self.page += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

async def lookup(query):
    results = await asyncio.to_thread(search_fatawa, query)
    if not results:
        # Natural-language questions sometimes return no results; retry meaningful keywords.
        words = query.strip(' ?!.,').split()
        while len(words) > 1 and words[0].casefold().strip('.,?!') in STOP:
            words.pop(0)
        keywords = ' '.join(words).strip(' ?!.,')
        if keywords and keywords.casefold() != query.strip(' ?!.,').casefold():
            results = await asyncio.to_thread(search_fatawa, keywords)
    return results
