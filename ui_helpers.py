"""Gold-brand Discord embed, emoji and feedback helpers."""
import json
import re
import unicodedata
from pathlib import Path

import discord

FEEDBACK_NOTE = 'Satisfied or Unsatisfied, tell us with !feedback'
_BASE = Path(__file__).parent

try:
    _ICONS = json.loads((_BASE / 'emojis.json').read_text(encoding='utf-8'))
except (OSError, ValueError):
    _ICONS = {}
try:
    _CONFIG = json.loads((_BASE / 'config.json').read_text(encoding='utf-8'))
except (OSError, ValueError):
    _CONFIG = {}
_BOT_NAME = str(_CONFIG.get('bot', {}).get('name', 'TazkirahBot'))[:80]
_COLOR_CONFIG = _CONFIG.get('colors', {})
try:
    _GOLD = int(_COLOR_CONFIG.get('gold', 'DAA520'), 16)
except (TypeError, ValueError):
    _GOLD = 0xDAA520
# Keep red/green status accents meaningful, while bringing older blue, teal,
# brown and purple feature cards into the bot's gold visual identity.
_ACCENT_COLORS = {_GOLD}
for _name in ('teal', 'blue', 'brown', 'purple'):
    try:
        _ACCENT_COLORS.add(int(_COLOR_CONFIG.get(_name, ''), 16))
    except (TypeError, ValueError):
        pass
_FALLBACKS = {
    'mosque': '⌂', 'book': '▤', 'quran': '▤', 'quiz': '?', 'video': '▶',
    'search': '⌕', 'previous': '‹', 'next': '›', 'pen': '✎', 'play': '▶',
    'bmsave': '◇', 'bmfill': '✓', 'language': '文', 'copy': '▣', 'shuffle': '↝',
    'check': '✓', 'cross': '×', 'heart': '♡', 'share': '↗', 'mic': '◉',
    'star': '✦', 'clock': '◷', 'shield': '⬡', 'chart': '▥', 'bell': '♢',
    'crown': '♔', 'sparkle': '✧', 'info': 'i', 'gear': '⚙', 'lock': '◇',
    'eye': '◉', 'lamp': '✧', 'warn': '!', 'prayer': '♡', 'bmsearch': '⌕',
    'bmtrash': '×', 'bmrename': '✎',
}
_EMOJI_TAG = re.compile(r'<a?:[A-Za-z0-9_]+:(\d+)>')


def _mapped_gold_emoji(name):
    """Ignore stale/non-gold emoji IDs so a deployment degrades to glyphs, not failed views."""
    value = _ICONS.get(name, '')
    match = re.fullmatch(r'<:tazgold_([A-Za-z0-9_]+):(\d+)>', value) if isinstance(value, str) else None
    return value if match and match.group(1) == name else None


def icon(name):
    """Return this app's current gold emoji, or a neutral glyph for stale mappings."""
    return _mapped_gold_emoji(name) or _FALLBACKS.get(name, '•')


def emoji_asset_url(name='mosque'):
    """Get the Discord CDN URL for a current gold emoji (used as the brand mark)."""
    value = _mapped_gold_emoji(name)
    match = _EMOJI_TAG.fullmatch(value) if value else None
    return f'https://cdn.discordapp.com/emojis/{match.group(1)}.png?size=32&quality=lossless' if match else None

def button_icon(name):
    value = icon(name)
    return discord.PartialEmoji.from_str(value) if value.startswith('<') else value

def divider():
    """Visible rule drawn between a card's text and its controls."""
    return discord.ui.Separator(visible=True, spacing=discord.SeparatorSpacing.small)

def _strip_leading_icon(title):
    value = str(title or '').strip()
    while value:
        custom = re.match(r'^<a?:[A-Za-z0-9_]+:\d+>\s*', value)
        if custom:
            value = value[custom.end():].lstrip()
            continue
        char = value[0]
        code = ord(char)
        category = unicodedata.category(char)
        if (category in {'So', 'Sk'} or char in '\ufe0e\ufe0f\u200d\u20e3'
                or 0x1F1E6 <= code <= 0x1F1FF or 0x1F3FB <= code <= 0x1F3FF):
            value = value[1:].lstrip()
            continue
        break
    return re.sub(r'\s+', ' ', value).strip()

def _polish_title(title):
    value = str(title or '').strip()
    icon_prefix = []
    # Keep app-owned gold emoji at the start of titles. Removing them here made
    # the bot silently hide the very icons the embeds were meant to showcase.
    while value:
        match = re.match(r'^<a?:[A-Za-z0-9_]+:\d+>\s*', value)
        if not match:
            break
        icon_prefix.append(match.group(0).strip())
        value = value[match.end():].lstrip()
    value = _strip_leading_icon(value)
    if not value:
        return ' '.join(icon_prefix) or None
    if re.fullmatch(r'[!/][\w-]+', value):
        value = 'Command details'
    if value.lower().startswith(('command:', 'command —', 'command -')):
        value = value.split(':', 1)[-1].strip() if ':' in value else value[8:].strip()
    match = re.fullmatch(r'bookmark\s+(\d+)\s*/\s*(\d+)', value, re.I)
    if match:
        value = f'Saved reminder · {match.group(1)} of {match.group(2)}'
    rewrites = {
        'islamic quiz': 'Build your quiz',
        'quran video maker': 'Create a Quran video',
        'community overview': 'Community at a glance',
        'rate the bot': 'Share your feedback',
        'pong!': 'Response time',
        'usage': 'Command guide',
        'not found': 'No matching result',
        'invalid': 'Check your input',
        'server only': 'Server required',
        'admins only': 'Administrator access required',
        'slow down!': 'Please wait a moment',
        'daily islamic reminder': 'Daily reminder',
        'islamic reminder': 'A reminder for you',
        'add tazkirahbot': 'Add TazkirahBot to your server',
        'new bot feedback': 'New feedback',
    }
    value = rewrites.get(value.casefold(), value)
    return ' '.join([*icon_prefix, value])

def _section_for(title):
    text = (title or '').casefold()
    rules = (
        (r'\b(quiz|question|score)\b', 'Quiz & Learning'),
        (r'\b(qur.?an|surah|mushaf|tafsir|translation|ayah)\b', 'Quran & Reading'),
        (r'\b(hadith|sunnah|dhikr|narration|bukhari|muslim|riyad)\b', 'Hadith & Dhikr'),
        (r'\b(bookmark|saved reminder)\b', 'Saved Reminders'),
        (r'\b(fatwa|search|result)\b', 'Search & References'),
        (r'\b(feedback|contact|reply|support|ticket|owner)\b', 'Community Support'),
        (r'\b(reminder|reflection|video)\b', 'Daily Reflections'),
        (r'\b(stats|community|ping|server|channel|invite|bot)\b', 'Bot & Community'),
    )
    for pattern, section in rules:
        if re.search(pattern, text):
            return section
    return 'Islamic Companion'

def add_note(text):
    if not isinstance(text, str) or FEEDBACK_NOTE in text:
        return text
    # Bare reminder URLs need their own unmodified message for Discord auto-embeds.
    if re.fullmatch(r'https?://\S+', text.strip(), re.I):
        return text
    result = f'{text}\n-# {FEEDBACK_NOTE}'
    return result if len(result) <= 2000 else text

class FeedbackEmbed(discord.Embed):
    """A clean gold-accented embed with a feedback footer."""
    def __init__(self, *args, **kwargs):
        brand = kwargs.pop('brand', False)
        positional = list(args)
        if positional and positional[0] is not None:
            positional[0] = _polish_title(positional[0])
        elif 'title' in kwargs:
            kwargs['title'] = _polish_title(kwargs['title'])
        if isinstance(kwargs.get('description'), str):
            kwargs['description'] = re.sub(r'\n{3,}', '\n\n', kwargs['description']).strip()

        for key in ('colour', 'color'):
            if key in kwargs and kwargs[key] is not None:
                try:
                    if int(kwargs[key]) in _ACCENT_COLORS:
                        kwargs[key] = discord.Colour(_GOLD)
                except (TypeError, ValueError):
                    pass
        if not any(kwargs.get(key) is not None for key in ('colour', 'color')):
            kwargs['colour'] = discord.Colour(_GOLD)
        super().__init__(*positional, **kwargs)

        if brand and not self.to_dict().get('author'):
            section = _section_for(self.title)
            mark = emoji_asset_url('mosque')
            discord.Embed.set_author(self, name=f'{_BOT_NAME} • {section}', icon_url=mark)
        discord.Embed.set_footer(self, text=FEEDBACK_NOTE)

    def set_footer(self, *, text=None, icon_url=None):
        original = str(text) if text is not None else ''
        if FEEDBACK_NOTE not in original:
            room = 2048 - len(FEEDBACK_NOTE) - 3
            original = (original[:room] + ' • ' if original else '') + FEEDBACK_NOTE
        return super().set_footer(text=original, icon_url=icon_url)
