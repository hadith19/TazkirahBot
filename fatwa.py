"""English al-fatawa.com search, with source attribution and result navigation."""
import asyncio
import json
import logging
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import discord
from ui_helpers import FeedbackEmbed, icon, button_icon

log = logging.getLogger('TazkirahBot')
BASE = 'https://al-fatawa.com'
STOP = frozenset('what are is the a an of in for to on and how does can do i my if did doing it me we you when that this with'.split())

# The source often uses different spellings and terminology than a user's question.
TERM_ALIASES = {'wudhu': 'wudu', 'wudoo': 'wudu', 'wudooʾ': 'wudu', 'ablution': 'wudu',
                'salah': 'prayer', 'salat': 'prayer', 'salaah': 'prayer',
                'sawm': 'fasting', 'fast': 'fasting', 'fasts': 'fasting',
                'travelling': 'traveling', 'travel': 'traveling',
                'mistakes': 'mistake', 'mistaken': 'mistake', 'incorrect': 'wrong',
                'incorrectly': 'wrong', 'improper': 'wrong', 'mistake': 'wrong'}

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

def tokens(text):
    words = re.findall(r"[^\W_]+", text.casefold())
    return [TERM_ALIASES.get(w, w) for w in words if w not in STOP]

def query_variants(question):
    """Try the actual question, natural rewrites, then bounded topic searches."""
    question = re.sub(r'\s+', ' ', question).strip(' ?!.,')
    variants = [question]
    match = re.match(r'^(?:what\s+(?:is|are)|define|explain)\s+(.+)$', question, re.I)
    terms = list(dict.fromkeys(tokens(question)))
    if match:
        topic = match.group(1).strip(' ?!.,')
        if topic:
            variants.append('meaning of ' + topic)
            if len(topic.split()) > 1:
                variants.append(topic)
    else:
        words = question.split()
        while len(words) > 1 and words[0].casefold().strip('.,?!') in STOP:
            words.pop(0)
        keywords = ' '.join(words)
        if keywords and keywords.casefold() != question.casefold():
            variants.append(keywords)
        subjects = [t for t in terms if t not in {'wrong', 'invalid', 'valid', 'validity'}]
        if 'wrong' in terms and subjects:
            topic = ' '.join(subjects[:3])
            variants.extend([topic + ' validity', topic + ' invalid'])
            if 'wudu' in subjects:
                variants.append('wudu limbs')
        elif len(terms) > 1:
            variants.append(' '.join(terms[:3]))
    return list(dict.fromkeys(v for v in variants if v))[:5]

def score_result(row, query):
    """Lexical ranking, not a guarantee that a result answers the question."""
    terms = set(tokens(query))
    title_tokens = tokens(row['title'])
    title_set = set(title_tokens)
    if not terms:
        return 0
    subject_terms = terms - {'wrong', 'valid', 'validity', 'invalid'}
    if subject_terms and not (subject_terms & title_set):
        return 0
    overlap = len(terms & title_set)
    if not overlap:
        return 0
    score = 8 * overlap / len(terms)
    # Prefer titles focused on the subject, not incidental mentions in long titles.
    score += 5 * overlap / max(1, len(title_tokens))
    title = row['title'].casefold()
    # Common phrasing for mistakes in worship, without treating a search hit as a ruling.
    if 'wrong' in terms and subject_terms & title_set:
        if re.search(r'\b(?:mistake|error|omits?|omitted|omitting|leaves? out|left|forgot|forgets?|insufficient|incomplete|unwashed|incorrect)\b', title):
            score += 7
        elif re.search(r'\b(?:valid|validity|invalid|invalidate[sd]?)\b', title):
            score += 3
    definition = re.match(r'^(?:what\s+(?:is|are)|define|explain)\s+(.+)$', query.strip(' ?!.,'), re.I)
    if definition:
        topic = definition.group(1).casefold().strip(' ?!.,')
        escaped = re.escape(topic)
        if re.search(r'\b(?:the\s+)?(?:meaning|definition|concept)\s+of\s+' + escaped + r'\b', title):
            score += 12
        if re.search(r'^what\s+(?:is|are)\s+(?:the\s+)?' + escaped + r'\s*[?.!]*$', title):
            score += 12
        elif re.search(r'\bwhat\s+(?:is|are)\s+' + escaped + r'\s*[?.!]', title):
            score += 6
    question_part = re.split(r'(?i)(?:the\s+)?answer\s*:', row['text'], maxsplit=1)[0]
    qwords = set(tokens(question_part[:700]))
    score += 2 * len(terms & qwords) / len(terms)
    return score

def search_fatawa(query):
    all_rows = []
    errors = 0
    variants = query_variants(query)
    for variant in variants:
        params = urllib.parse.urlencode({'query': variant, 'mode': 'advanced',
            'scholars': json.dumps(['baz', 'uthaymeen', 'albani', 'fawzan', 'lajna']),
            'page': 1, 'lang': 'en'})
        req = urllib.request.Request(BASE + '/api/search?' + params,
                                     headers={'Accept': 'application/json', 'User-Agent': 'TazkirahBot/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                data = json.load(response)
            if not isinstance(data, dict) or not isinstance(data.get('results'), list):
                raise ValueError('Unexpected al-fatawa response')
        except (OSError, ValueError):
            errors += 1
            log.warning('al-fatawa search request failed', exc_info=True)
            continue
        for row in data['results']:
            if not isinstance(row, dict):
                continue
            path = row.get('path') or ''
            if not isinstance(path, str) or not re.match(r'^/en/fatwa/\d+/', path):
                continue
            title = clean_html(row.get('title') or '')
            text = clean_html(row.get('fatwa') or '')
            if title and text:
                all_rows.append({'title': title, 'text': text,
                    'scholar': clean_html(row.get('scholar') or '') or 'Not specified',
                    'url': BASE + path, 'id': re.match(r'^/en/fatwa/(\d+)/', path).group(1)})
    if errors == len(variants):
        raise RuntimeError('All al-fatawa search requests failed')
    # Deduplicate same fatwa ID and exact text across search variants.
    seen_ids, seen_text = set(), set()
    unique = []
    for row in all_rows:
        normalized = re.sub(r'\s+', ' ', row['text'].casefold()).strip()
        if row['id'] in seen_ids or normalized in seen_text:
            continue
        seen_ids.add(row['id']); seen_text.add(normalized)
        unique.append(row)
    ranked = sorted(unique, key=lambda row: score_result(row, query), reverse=True)
    return [row for row in ranked if score_result(row, query) > 0][:10]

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
        embed = FeedbackEmbed(title=f"{icon('book')}  {row['title']}"[:256], url=row['url'],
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

    @discord.ui.button(label='Previous', emoji=button_icon('previous'), style=discord.ButtonStyle.secondary, row=1)
    async def previous(self, interaction, button):
        self.page -= 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label='Next', emoji=button_icon('next'), style=discord.ButtonStyle.secondary, row=1)
    async def next_page(self, interaction, button):
        self.page += 1
        self.update_buttons()
        await interaction.response.edit_message(embed=self.embed(), view=self)

async def lookup(query):
    return await asyncio.to_thread(search_fatawa, query)
