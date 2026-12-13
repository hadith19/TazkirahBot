"""Consistent feedback note for command output."""
import re
import discord

FEEDBACK_NOTE = 'Satisfied or Unsatisfied, tell us with !feedback'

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
