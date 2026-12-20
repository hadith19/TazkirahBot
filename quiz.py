"""Interactive quiz using Noor's public static quiz API."""
import asyncio
import json
import logging
import random
import re
import urllib.request
from urllib.parse import urlparse

import discord
from ui_helpers import FeedbackEmbed, add_note, icon, button_icon

log = logging.getLogger('TazkirahBot')
BASE = 'https://noor-quran-reader-2026.surge.sh/api/v1/quiz'
CATEGORIES = {'aqeedah', 'arabic', 'fiqh', 'hadith', 'history', 'quran-chapters', 'quran-verses', 'tafsir'}
LEVELS = {'all': 'Any difficulty', '1': 'Easy', '2': 'Medium', '3': 'Hard'}
AMOUNTS = (10, 25, 50, 100)
MAX_BYTES = 8_000_000


def _allowed_url(url):
    parsed = urlparse(url)
    try:
        return (parsed.scheme == 'https' and parsed.hostname == 'noor-quran-reader-2026.surge.sh'
                and parsed.username is None and parsed.password is None and parsed.port in (None, 443))
    except ValueError:
        return False


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed_url(newurl):
            raise ValueError('Unexpected quiz API redirect')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = urllib.request.build_opener(_SafeRedirect())


def _get_json(path):
    url = BASE + path
    request = urllib.request.Request(url, headers={'User-Agent': 'TazkirahBot/1.0', 'Accept': 'application/json'})
    with _OPENER.open(request, timeout=25) as response:
        if not _allowed_url(response.geturl()):
            raise ValueError('Unexpected quiz API host')
        raw = response.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('Quiz API response too large')
    return json.loads(raw)


def load_banks():
    data = _get_json('.json')
    banks = {}
    for bank in data.get('banks', []):
        if bank.get('id') not in ('en', 'ar'):
            continue
        categories = []
        for c in bank.get('categories', []):
            if c.get('id') in CATEGORIES and isinstance(c.get('name'), str):
                categories.append((c['id'], c['name'][:80]))
        if categories:
            banks[bank['id']] = {'name': 'English' if bank['id'] == 'en' else 'Arabic', 'categories': categories}
    if not banks:
        raise ValueError('No usable quiz banks')
    return banks


def valid_question(q):
    if not isinstance(q, dict):
        return False
    choices = q.get('choices')
    answer = q.get('answer')
    return (isinstance(q.get('q'), str) and 0 < len(q['q'].strip()) <= 800
            and isinstance(choices, list) and 2 <= len(choices) <= 4
            and all(isinstance(c, str) and 0 < len(c.strip()) <= 600 for c in choices)
            and type(answer) is int and 0 <= answer < len(choices))


def fetch_questions(bank, categories, level, available_categories, amount):
    if bank not in ('en', 'ar') or level not in LEVELS or amount not in AMOUNTS:
        raise ValueError('Invalid quiz settings')
    if not categories or not set(categories) <= set(available_categories) <= CATEGORIES:
        raise ValueError('Invalid quiz categories')
    # The all endpoint avoids eight downloads when every category is selected.
    filters = ['all'] if set(categories) == set(available_categories) else list(dict.fromkeys(categories))
    pool, seen = [], set()
    for category in filters:
        data = _get_json(f'/{bank}/{category}/{level}.json')
        if data.get('bank') != bank or data.get('category') != category or str(data.get('level')) != level:
            raise ValueError('Unexpected quiz response')
        for question in data.get('questions', []):
            if not valid_question(question):
                continue
            key = (question['q'].strip().casefold(), tuple(c.strip().casefold() for c in question['choices']), question['answer'])
            if key not in seen:
                seen.add(key)
                pool.append(question)
    random.shuffle(pool)
    if len(pool) < amount:
        raise ValueError(f'Only {len(pool)} usable questions are available with these settings. Choose fewer questions or more categories.')
    return pool[:amount]


class ConfigSelect(discord.ui.Select):
    def __init__(self, config, kind):
        self.kind = kind
        if kind == 'language':
            opts = [discord.SelectOption(label=b['name'], value=k, default=k == config.bank) for k, b in config.banks.items()]
            kwargs = dict(placeholder='Language', row=0)
        elif kind == 'categories':
            categories = config.banks[config.bank]['categories']
            all_selected = {key for key, _ in categories} == set(config.categories)
            opts = [discord.SelectOption(label='All categories', value='__all__', default=all_selected)]
            opts.extend(discord.SelectOption(label=name, value=key,
                                             default=not all_selected and key in config.categories)
                        for key, name in categories)
            kwargs = dict(placeholder='Categories', min_values=1, max_values=len(opts), row=1)
        elif kind == 'difficulty':
            opts = [discord.SelectOption(label=name, value=key, default=key == config.level) for key, name in LEVELS.items()]
            kwargs = dict(placeholder='Difficulty', row=2)
        else:
            opts = [discord.SelectOption(label=f'{n} questions', value=str(n), default=n == config.amount) for n in AMOUNTS]
            kwargs = dict(placeholder='Number of questions', row=3)
        super().__init__(options=opts, **kwargs)

    async def callback(self, interaction):
        config = self.view  # refresh removes the old select
        if config.loading:
            return await interaction.response.send_message(add_note('Your quiz is loading.'), ephemeral=True)
        values = list(self.values)
        await interaction.response.defer()
        if self.kind == 'language':
            config.bank = values[0]
            config.categories = [key for key, _ in config.banks[config.bank]['categories']]
        elif self.kind == 'categories':
            available = [key for key, _ in config.banks[config.bank]['categories']]
            config.categories = available if '__all__' in values else values
        elif self.kind == 'difficulty':
            config.level = values[0]
        else:
            config.amount = int(values[0])
        config.refresh()
        await interaction.edit_original_response(embed=config.embed(), view=config)


class QuizSetup(discord.ui.View):
    def __init__(self, owner_id, banks):
        super().__init__(timeout=600)
        self.owner_id, self.banks = owner_id, banks
        self.bank = 'en' if 'en' in banks else next(iter(banks))
        self.categories = [key for key, _ in banks[self.bank]['categories']]
        self.level, self.amount = 'all', 10
        self.loading = False
        self.refresh()

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(add_note('Run !quiz to start your own quiz.'), ephemeral=True)
            return False
        return True

    def refresh(self):
        for item in list(self.children):
            if isinstance(item, discord.ui.Select):
                self.remove_item(item)
        for kind in ('language', 'categories', 'difficulty', 'amount'):
            select = ConfigSelect(self, kind)
            select.disabled = self.loading
            self.add_item(select)
        self.start.disabled = self.loading

    def embed(self):
        names = dict(self.banks[self.bank]['categories'])
        all_categories = set(names) == set(self.categories)
        selected = 'All categories' if all_categories else ', '.join(names[x] for x in self.categories)
        selected = selected or 'Choose one or more topics below'
        status = f"{icon('clock')} Loading questions…" if self.loading else 'Select your options, then start when you’re ready.'
        emb = FeedbackEmbed(title='Build your quiz', color=0x1ABC9C,
            description='A quick knowledge check across Quran, hadith and Islamic studies.')
        emb.add_field(name='Language', value=self.banks[self.bank]['name'], inline=True)
        emb.add_field(name='Difficulty', value=LEVELS[self.level], inline=True)
        emb.add_field(name='Length', value=f'{self.amount} questions', inline=True)
        emb.add_field(name='Topics', value=selected[:1024], inline=False)
        emb.add_field(name='Next step', value=status, inline=False)
        return emb

    @discord.ui.button(label='Start quiz', emoji=button_icon('play'), style=discord.ButtonStyle.success, row=4)
    async def start(self, interaction, button):
        if self.loading:
            return await interaction.response.send_message(add_note('Your quiz is loading.'), ephemeral=True)
        self.loading = True
        self.refresh()
        await interaction.response.defer()
        try:
            await interaction.edit_original_response(embed=self.embed(), view=self)
            questions = await asyncio.to_thread(fetch_questions, self.bank, tuple(self.categories), self.level,
                                                tuple(k for k, _ in self.banks[self.bank]['categories']), self.amount)
            game = QuizGame(self.owner_id, questions)
            # Stop the old view before registering its replacement. Otherwise
            # its stop callback can remove the new view's message tracking.
            self.stop()
            await interaction.edit_original_response(embed=game.embed(), view=game)
        except Exception as exc:
            log.exception('Could not start quiz')
            self.loading = False
            self.refresh()
            message = str(exc) if isinstance(exc, ValueError) and str(exc).startswith('Only ') else 'The quiz service is unavailable right now. Please try again.'
            try:
                await interaction.edit_original_response(embed=self.embed(), view=self)
                await interaction.followup.send(add_note(message), ephemeral=True)
            except discord.HTTPException:
                log.exception('Could not report quiz loading error')


class AnswerButton(discord.ui.Button):
    def __init__(self, index):
        super().__init__(label=chr(65 + index), style=discord.ButtonStyle.secondary, row=0)
        self.index = index

    async def callback(self, interaction):
        game = self.view
        if game.answered:
            return await interaction.response.send_message(add_note('This question was already answered.'), ephemeral=True)
        game.answered = True
        game.selected = self.index
        if self.index == game.current['answer']:
            game.score += 1
        game.refresh()
        await interaction.response.edit_message(embed=game.embed(), view=game)


class QuizGame(discord.ui.View):
    def __init__(self, owner_id, questions):
        super().__init__(timeout=600)
        self.owner_id, self.questions = owner_id, questions
        self.index, self.score = 0, 0
        self.answered, self.selected, self.finished = False, None, False
        self.refresh()

    @property
    def current(self):
        return self.questions[self.index]

    async def interaction_check(self, interaction):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message(add_note('Run !quiz to play your own round.'), ephemeral=True)
            return False
        return True

    def refresh(self):
        for child in list(self.children):
            if isinstance(child, AnswerButton):
                self.remove_item(child)
        if not self.finished:
            for index in range(len(self.current['choices'])):
                button = AnswerButton(index)
                if self.answered:
                    button.disabled = True
                    if index == self.current['answer']:
                        button.style = discord.ButtonStyle.success
                    elif index == self.selected:
                        button.style = discord.ButtonStyle.danger
                self.add_item(button)
        self.next_question.disabled = not self.answered or self.finished
        self.next_question.label = 'Finish' if self.index == len(self.questions) - 1 else 'Next question'

    def embed(self):
        total = len(self.questions)
        if self.finished:
            return FeedbackEmbed(title='Quiz complete',
                description=f'## {self.score} / {total}\n\nThat’s your final score. Run `!quiz` to build another round.',
                color=0x1ABC9C)
        q = self.current
        options = '\n'.join(f'**{chr(65 + i)}.** {choice}' for i, choice in enumerate(q['choices']))
        text = f"{q['q']}\n\n{options}"
        if self.answered:
            correct = q['answer']
            result = f"{icon('check')} Correct!" if self.selected == correct else f"{icon('cross')} Not quite — the answer is **{chr(65 + correct)}**."
            source = q.get('source')
            if not isinstance(source, str):
                source = ''
            source = re.sub(r'[\r\n]+', ' ', source).strip()[:300]
            text += f'\n\n{result}' + (f'\n**Source:** {source}' if source else '')
        emb = FeedbackEmbed(title=f'Question {self.index + 1} of {total}', description=text, color=0x1ABC9C)
        emb.set_footer(text=f'Score: {self.score} correct • {"Answer submitted" if self.answered else "Choose an answer below"}')
        return emb

    @discord.ui.button(label='Next question', emoji=button_icon('next'), style=discord.ButtonStyle.primary, row=1)
    async def next_question(self, interaction, button):
        if not self.answered or self.finished:
            return await interaction.response.send_message(add_note('Answer the current question first.'), ephemeral=True)
        if self.index + 1 == len(self.questions):
            self.finished = True
        else:
            self.index += 1
            self.answered, self.selected = False, None
        self.refresh()
        await interaction.response.edit_message(embed=self.embed(), view=self)
        if self.finished:
            self.stop()
