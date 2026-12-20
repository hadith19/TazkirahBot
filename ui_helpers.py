"""Consistent feedback note for command output."""
import re
import json
from pathlib import Path
import discord

FEEDBACK_NOTE = 'Satisfied or Unsatisfied, tell us with !feedback'

# Application emojis are deployment-specific. Invalid or absent configuration
# falls back to Unicode, so self-hosted instances remain usable.
try:
    _ICONS = json.loads((Path(__file__).parent / 'emojis.json').read_text(encoding='utf-8'))
except (OSError, ValueError):
    _ICONS = {}
_FALLBACKS = {'book': '📚', 'quran': '📖', 'quiz': '🧠', 'video': '🎬', 'search': '🔍',
              'previous': '◀️', 'next': '▶️', 'pen': '✏️', 'play': '▶️', 'bmsave': '🔖',
              'bmfill': '✅', 'language': '📖', 'copy': '📋', 'shuffle': '🔀',
              'check': '✅', 'cross': '❌', 'heart': '💚', 'share': '📤', 'mic': '🎙️',
              'star': '⭐', 'clock': '⏳', 'shield': '🛡️', 'chart': '📊'}

def icon(name):
    value = _ICONS.get(name, '')
    return value if isinstance(value, str) and re.fullmatch(r'<a?:\w+:\d+>', value) else _FALLBACKS.get(name, '•')

def button_icon(name):
    value = icon(name)
    return discord.PartialEmoji.from_str(value) if value.startswith('<') else value

def add_note(text):
    if not isinstance(text, str) or FEEDBACK_NOTE in text:
        return text
    # Bare reminder URLs need their own unmodified message for Discord auto-embeds.
    if re.fullmatch(r'https?://\S+', text.strip(), re.I):
        return text
    result = f'{text}\n-# {FEEDBACK_NOTE}'
    return result if len(result) <= 2000 else text

class FeedbackEmbed(discord.Embed):
    """Preserve existing footer information and append a short feedback prompt."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        super().set_footer(text=FEEDBACK_NOTE)

    def set_footer(self, *, text=None, icon_url=None):
        original = str(text) if text is not None else ''
        if FEEDBACK_NOTE not in original:
            room = 2048 - len(FEEDBACK_NOTE) - 3
            original = (original[:room] + ' • ' if original else '') + FEEDBACK_NOTE
        return super().set_footer(text=original, icon_url=icon_url)
