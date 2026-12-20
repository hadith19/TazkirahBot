"""English al-fatawa.com search, with source attribution and result navigation."""
import asyncio
import concurrent.futures
import json
import logging
import math
import re
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import discord
from ui_helpers import add_note, FEEDBACK_NOTE, icon, button_icon

log = logging.getLogger('TazkirahBot')
BASE = 'https://al-fatawa.com'
STOP = frozenset('''
    a about after all am an and any are as at be because before been being between both but by can could did do does doing down during each for from had has have he her here hers him his how i if in into is it its itself just me might more most my of on once only or other our out over own same she should so some such than that the their them then there these they this those through to too under until up us very was we were what when where which while who whom why will with would you your yours
'''.split())

# Common spelling, morphology and Islamic terminology variants. Normalizing
# these makes query and document matches comparable without a heavyweight NLP
# dependency.
TERM_ALIASES = {
    'wudhu': 'wudu', 'wudoo': 'wudu', 'wudooʾ': 'wudu', 'ablution': 'wudu',
    'salah': 'prayer', 'salat': 'prayer', 'salaah': 'prayer', 'pray': 'prayer',
    'prayed': 'prayer', 'praying': 'prayer', 'prayers': 'prayer',
    'sawm': 'fasting', 'fast': 'fasting', 'fasts': 'fasting', 'fasted': 'fasting',
    'travelling': 'traveling', 'travel': 'traveling', 'travels': 'traveling',
    'mistakes': 'mistake', 'mistaken': 'mistake', 'errors': 'error',
    'left': 'leave', 'leaving': 'leave', 'leaves': 'leave',
    'omitting': 'omit', 'omitted': 'omit', 'omits': 'omit', 'forgot': 'forget',
    'incorrect': 'wrong', 'incorrectly': 'wrong', 'improper': 'wrong',
    'improperly': 'wrong', 'wrongly': 'wrong', 'wronged': 'wronged', 'invalidity': 'invalid',
    'validity': 'valid', 'invalidates': 'invalidate', 'invalidated': 'invalidate',
    'permissible': 'allowed', 'permissibility': 'allowed', 'permitted': 'allowed',
    'meaning': 'meaning', 'meanings': 'meaning',
    'halal': 'allowed', 'haram': 'forbidden', 'prohibited': 'forbidden',
    'prohibition': 'forbidden', 'rulings': 'ruling', 'fatwas': 'fatwa',
    'rakaat': 'rakaa', 'rakats': 'rakaa', 'rakat': 'rakaa', 'rakah': 'rakaa',
    'rakʿah': 'rakaa', 'rak‘ah': 'rakaa', 'menstruating': 'menstruation',
    'menses': 'menstruation', 'periods': 'menstruation',
}
INTENT_TERMS = frozenset({
    'wrong', 'valid', 'invalid', 'mistake', 'error', 'allowed', 'forbidden',
    'ruling', 'proper', 'correct', 'right', 'way', 'method', 'meaning',
    'definition', 'break', 'breaking', 'invalidate', 'permissible',
})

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
    parser.feed(value if isinstance(value, str) else str(value or ''))
    return parser.text()

def _normalize_token(word):
    word = TERM_ALIASES.get(word, word)
    if word in TERM_ALIASES.values():
        return word
    if len(word) > 5 and word.endswith('ies'):
        word = word[:-3] + 'y'
    elif len(word) > 5 and word.endswith('ing'):
        word = word[:-3]
        if len(word) > 3 and word[-1] == word[-2]:
            word = word[:-1]
    elif len(word) > 4 and word.endswith('ed'):
        word = word[:-2]
    elif len(word) > 4 and word.endswith('s') and not word.endswith(('ss', 'us', 'is')):
        word = word[:-1]
    return TERM_ALIASES.get(word, word)


def tokens(text):
    words = re.findall(r"[^\W_]+", str(text or '').casefold())
    result = []
    for word in words:
        if word in STOP:
            continue
        normalized = _normalize_token(word)
        if normalized and normalized not in STOP:
            result.append(normalized)
    return result

def query_variants(question):
    """Generate focused source queries from a full question and its intent."""
    question = re.sub(r'\s+', ' ', str(question or '')).strip(' ?!.,')
    if not question:
        return []

    terms = list(dict.fromkeys(tokens(question)))
    variants = [question]
    definition = re.match(r'^(?:what\s+(?:is|are)\s+|define\s+|explain\s+|meaning\s+of\s+)(.+)$',
                          question, re.I)
    if definition:
        topic = definition.group(1).strip(' ?!.,')
        topic = re.sub(r'^(?:the\s+)?(?:meaning|definition)\s+of\s+', '', topic, flags=re.I)
        topic_terms = list(dict.fromkeys(tokens(topic)))
        clean_topic = ' '.join(topic_terms) or topic
        variants.extend((f'meaning of {clean_topic}', clean_topic, f'definition of {clean_topic}'))
    else:
        keyword_query = ' '.join(terms[:7])
        if keyword_query and keyword_query.casefold() != question.casefold():
            variants.append(keyword_query)

        subjects = [term for term in terms if term not in INTENT_TERMS]
        if not subjects:
            subjects = terms
        topic = ' '.join(subjects[:4])
        intent = set(terms) & INTENT_TERMS
        if topic and intent & {'wrong', 'mistake', 'error', 'invalid', 'valid', 'correct', 'proper'}:
            variants.extend((f'mistake in {topic}', f'{topic} invalid'))
            if 'wudu' in subjects:
                variants.extend(('wudu limbs', 'missed washing wudu limb'))
            else:
                variants.append(f'{topic} validity')
                if 'prayer' in subjects:
                    variants.append('errors in prayer')
        elif topic and intent & {'allowed', 'forbidden', 'ruling'}:
            variants.extend((f'ruling on {topic}', f'is {topic} allowed', f'is {topic} forbidden'))
        elif topic and intent & {'break', 'invalidate'}:
            variants.extend((f'does {topic} invalidate', f'{topic} validity'))
        elif topic and len(subjects) > 1:
            variants.append(topic)

    return list(dict.fromkeys(v for v in variants if v))[:6]


def _query_terms(query):
    return list(dict.fromkeys(tokens(query)))


def _idf_weights(rows):
    documents = []
    for row in rows:
        question_text = re.split(r'(?i)(?:the\s+)?answer\s*:', row.get('text', ''), maxsplit=1)[0]
        documents.append(set(tokens(row.get('title', '') + ' ' + question_text[:1200])))
    count = max(1, len(documents))
    document_frequency = {}
    for terms in documents:
        for term in terms:
            document_frequency[term] = document_frequency.get(term, 0) + 1
    return {term: 1.0 + math.log(1.0 + (count - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()}


def score_result(row, query, idf=None):
    """Hybrid field-weighted BM25-style relevance score; titles/questions lead."""
    query_terms = _query_terms(query)
    if not query_terms:
        return 0.0
    title_terms = tokens(row.get('title', ''))
    title = set(title_terms)
    text = row.get('text', '')
    parts = re.split(r'(?i)(?:the\s+)?answer\s*:', text, maxsplit=1)
    question_terms = set(tokens(parts[0][:1400]))
    answer_terms = set(tokens(parts[1][:7000])) if len(parts) > 1 else set(tokens(text[:7000]))
    all_terms = title | question_terms | answer_terms
    core = [term for term in query_terms if term not in INTENT_TERMS]
    if not core:
        core = query_terms
    if not (set(core) & all_terms):
        return 0.0

    idf = idf or {}
    total_weight = sum(idf.get(term, 1.0) for term in core) or 1.0
    matched_weight = sum(idf.get(term, 1.0) for term in core if term in all_terms)
    title_weight = sum(idf.get(term, 1.0) for term in core if term in title)
    question_weight = sum(idf.get(term, 1.0) for term in core if term in question_terms)
    answer_weight = sum(idf.get(term, 1.0) for term in core if term in answer_terms)

    # Strongly favor a subject stated in the title, then the original question;
    # answer-body mentions count, but cannot outweigh a better focused result.
    score = (5.0 * title_weight + 2.8 * question_weight + 0.9 * answer_weight)
    score += 6.0 * matched_weight / total_weight
    score += 4.0 * title_weight / total_weight

    normalized_title = ' '.join(title_terms)
    core_phrase = ' '.join(core)
    if len(core) > 1 and core_phrase in normalized_title:
        score += 3.5

    intent = set(query_terms) & INTENT_TERMS
    title_or_question = title | question_terms
    if intent & {'wrong', 'mistake', 'error', 'invalid'}:
        if title_or_question & {'mistake', 'error', 'wrong', 'omit', 'forget', 'leave', 'incomplete', 'missed', 'miss'}:
            score += 3.0
        if title_or_question & {'valid', 'invalid', 'invalidate'}:
            score += 2.2
    if 'valid' in intent and title_or_question & {'valid', 'invalid', 'invalidate'}:
        score += 2.2
    if set(query_terms) & {'limb', 'limbs', 'wash', 'washing'}:
        if title_or_question & {'leave', 'leaving', 'miss', 'missed', 'wash', 'washing', 'limb', 'limbs'}:
            score += 4.5
    if intent & {'allowed', 'forbidden', 'ruling'}:
        if title_or_question & {'ruling', 'permissible', 'allowed', 'forbidden', 'prohibition'}:
            score += 1.8

    definition = re.match(r'^(?:what\s+(?:is|are)\s+|define\s+|explain\s+)(.+)$',
                          query.strip(' ?!.,'), re.I)
    meaning = re.match(r'^(?:the\s+)?(?:meaning|definition|concept)\s+of\s+(.+)$',
                       query.strip(' ?!.,'), re.I)
    topic_text = definition.group(1) if definition else (meaning.group(1) if meaning else None)
    if topic_text:
        topic = _query_terms(topic_text)
        if topic:
            for marker in ('meaning', 'definition', 'concept'):
                if any(title_terms[index + 1:index + 1 + len(topic)] == topic
                       for index, token in enumerate(title_terms) if token == marker):
                    score += 16.0
                    break
            if topic == title_terms:
                score += 4.0

    # Preserve a small consensus signal from the source search ordering while
    # ensuring our own relevance score remains dominant.
    score += min(float(row.get('_retrieval_score', 0.0)), 3.0) * 0.35
    return score


def _search_api(query, mode):
    params = urllib.parse.urlencode({'query': query, 'mode': mode, 'page': 1, 'lang': 'en'})
    request = urllib.request.Request(BASE + '/api/search?' + params,
                                     headers={'Accept': 'application/json', 'User-Agent': 'TazkirahBot/1.0'})
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.load(response)
    if not isinstance(data, dict) or not isinstance(data.get('results'), list):
        raise ValueError('Unexpected al-fatawa response')
    return data


def search_fatawa(query):
    """Retrieve broad + advanced source hits, then rerank and deduplicate them."""
    variants = query_variants(query)
    if not variants:
        return []
    jobs = [(index, variant, mode) for index, variant in enumerate(variants)
            for mode in ('advanced', 'basic')]
    candidates = {}
    errors = 0

    # The site returns an empty set for some natural-language advanced searches;
    # basic search is deliberately used as a recall fallback for every variant.
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {pool.submit(_search_api, variant, mode): (index, variant, mode)
                   for index, variant, mode in jobs}
        for future in concurrent.futures.as_completed(futures):
            variant_index, variant, mode = futures[future]
            try:
                data = future.result()
            except (OSError, ValueError, json.JSONDecodeError):
                errors += 1
                log.warning('al-fatawa %s search failed for a query variant', mode, exc_info=True)
                continue
            for rank, source_row in enumerate(data['results']):
                if not isinstance(source_row, dict):
                    continue
                path = source_row.get('path') or ''
                path_match = re.match(r'^/en/fatwa/(\d+)/', path) if isinstance(path, str) else None
                if not path_match:
                    continue
                title = clean_html(source_row.get('title') or '')
                text = clean_html(source_row.get('fatwa') or '')
                if not title or not text:
                    continue
                fatwa_id = path_match.group(1)
                retrieval = (1.0 if mode == 'advanced' else 0.65)
                retrieval *= 1.0 / (1.0 + 0.12 * variant_index)
                retrieval *= 1.0 / math.log2(rank + 2)
                candidate = candidates.get(fatwa_id)
                if candidate is None:
                    candidate = {
                        'title': title, 'text': text,
                        'scholar': clean_html(source_row.get('scholar') or '') or 'Not specified',
                        'url': urllib.parse.urljoin(BASE, path), 'id': fatwa_id,
                        '_retrieval_score': 0.0,
                    }
                    candidates[fatwa_id] = candidate
                candidate['_retrieval_score'] += retrieval

    if errors == len(jobs):
        raise RuntimeError('All al-fatawa search requests failed')

    # Collapse duplicate texts as well as duplicate IDs, retaining the stronger
    # source-order signal if a record appeared in several search variants.
    unique_by_text = {}
    for candidate in candidates.values():
        normalized = re.sub(r'\s+', ' ', candidate['text'].casefold()).strip()
        existing = unique_by_text.get(normalized)
        if existing is None or candidate['_retrieval_score'] > existing['_retrieval_score']:
            unique_by_text[normalized] = candidate
    unique = list(unique_by_text.values())
    idf = _idf_weights(unique)

    def combined_score(item):
        scores = [score_result(item, variant, idf) for variant in variants]
        # Keep intent-bearing rewrites strong; topic-only expansions (e.g. just
        # "wudu limbs") widen recall but must not outrank an actual answer.
        focused = []
        for score, variant in zip(scores, variants):
            if variant == query:
                weight = 1.0
            else:
                variant_terms = set(_query_terms(variant))
                if variant_terms & (INTENT_TERMS | {'meaning', 'definition', 'concept'}):
                    weight = 1.0
                elif len(variant_terms) >= 2:
                    weight = 0.62
                else:
                    weight = 0.45
            focused.append(score * weight)
        return max(focused)

    ranked = sorted(unique, key=combined_score, reverse=True)
    return [item for item in ranked if combined_score(item) > 0][:10]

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

class FatwaView(discord.ui.LayoutView):
    """Related-fatwa reader with its result selector inside the gold V2 card."""
    def __init__(self, results, owner_id):
        super().__init__(timeout=600)
        self.results = results
        self.owner_id = owner_id
        self.index = 0
        self.page = 0
        self.selector = discord.ui.Select(placeholder='Choose a related fatwa', options=[
            discord.SelectOption(label=row['title'][:100], value=str(i),
                                 description=row['scholar'][:100])
            for i, row in enumerate(results)])
        self.selector.callback = self.select_result
        self.selector_row = discord.ui.ActionRow(self.selector)
        self.previous = discord.ui.Button(label='Previous', emoji=button_icon('previous'),
                                           style=discord.ButtonStyle.secondary)
        self.next_page = discord.ui.Button(label='Next', emoji=button_icon('next'),
                                            style=discord.ButtonStyle.secondary)
        self.previous.callback = self.on_previous
        self.next_page.callback = self.on_next_page
        self.navigation_row = discord.ui.ActionRow(self.previous, self.next_page)
        self.heading_display = discord.ui.TextDisplay('')
        self.source_display = discord.ui.TextDisplay('')
        self.body_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.container = discord.ui.Container(
            self.heading_display,
            self.source_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.body_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.selector_row,
            self.navigation_row,
            self.footer_display,
            accent_colour=0xDAA520)
        self.add_item(self.container)
        self.update_buttons()
        self._render()

    def update_buttons(self):
        pages = split_text(self.results[self.index]['text'])
        self.previous.disabled = self.page == 0
        self.next_page.disabled = self.page >= len(pages) - 1

    def _render(self):
        row = self.results[self.index]
        pages = split_text(row['text'])
        title = str(row.get('title') or 'Related fatwa')[:250]
        scholar = str(row.get('scholar') or 'Not listed')[:200]
        url = str(row.get('url') or BASE)
        self.heading_display.content = f"# {icon('book')} {title}"
        self.source_display.content = (
            f"**Scholar:** {scholar}  •  **Source:** [Read on al-fatawa.com]({url})\n"
            '*Related excerpt only—not a personalised ruling.*')
        self.body_display.content = pages[self.page]
        self.footer_display.content = (
            f'-# Result {self.index + 1}/{len(self.results)} • Part {self.page + 1}/{len(pages)} • '
            f'Check the full source and relevance • {FEEDBACK_NOTE}')

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(
                add_note('Run your own !fatwa or /fatwa search to browse.'), ephemeral=True)
            return False
        return True

    async def select_result(self, interaction):
        self.index = int(self.selector.values[0])
        self.page = 0
        self.update_buttons()
        self._render()
        await interaction.response.edit_message(view=self)

    async def on_previous(self, interaction):
        self.page = max(0, self.page - 1)
        self.update_buttons()
        self._render()
        await interaction.response.edit_message(view=self)

    async def on_next_page(self, interaction):
        pages = split_text(self.results[self.index]['text'])
        self.page = min(len(pages) - 1, self.page + 1)
        self.update_buttons()
        self._render()
        await interaction.response.edit_message(view=self)

async def lookup(query):
    return await asyncio.to_thread(search_fatawa, query)
