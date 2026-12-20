"""Private feedback delivery with a durable one-review-per-week limit."""
import logging
import math
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone

import discord
from ui_helpers import FeedbackEmbed, button_icon, FEEDBACK_NOTE
import main as m

log = logging.getLogger('TazkirahBot')
WEEK = 7 * 24 * 60 * 60

def claim_review(user_id, now=None):
    """Atomically reserve a review slot across concurrent bot instances sharing the DB."""
    now = int(time.time() if now is None else now)
    with closing(sqlite3.connect(m.DB, timeout=10)) as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT sent_at FROM feedback_cooldowns WHERE user_id=?', (user_id,)).fetchone()
        if row and row[0] + WEEK > now:
            c.rollback()
            return False, row[0] + WEEK
        c.execute('INSERT OR REPLACE INTO feedback_cooldowns(user_id, sent_at) VALUES (?, ?)', (user_id, now))
        c.commit()
        return True, now

def release_review(user_id, claim):
    # Only release our own reservation; don't remove a newer successful review.
    with closing(sqlite3.connect(m.DB, timeout=10)) as c:
        c.execute('DELETE FROM feedback_cooldowns WHERE user_id=? AND sent_at=?', (user_id, claim))
        c.commit()

def record_rating(user_id, submitted_at, stars):
    """Record each successful review exactly once; do not store private note text."""
    if stars not in (1, 2, 3, 4, 5):
        raise ValueError('Rating must be 1–5')
    with closing(sqlite3.connect(m.DB, timeout=10)) as c:
        c.execute('INSERT OR IGNORE INTO feedback_reviews(user_id, submitted_at, stars) VALUES (?, ?, ?)',
                  (user_id, submitted_at, stars))
        c.commit()

def review_available_at(user_id, now=None):
    """Return the next allowed review timestamp, or None when a review is available."""
    now = int(time.time() if now is None else now)
    with closing(sqlite3.connect(m.DB, timeout=10)) as c:
        row = c.execute('SELECT sent_at FROM feedback_cooldowns WHERE user_id=?', (user_id,)).fetchone()
    if not row:
        return None
    next_time = int(row[0]) + WEEK
    return next_time if next_time > now else None

def cooldown_message(next_time, now=None):
    """Explain the precise remaining cooldown and show Discord-relative and local times."""
    now = int(time.time() if now is None else now)
    next_time = int(next_time)
    remaining = max(0, next_time - now)
    if remaining < 60:
        duration = 'less than a minute'
    else:
        minutes = math.ceil(remaining / 60)
        days, minutes = divmod(minutes, 24 * 60)
        hours, minutes = divmod(minutes, 60)
        parts = []
        for value, label in ((days, 'day'), (hours, 'hour'), (minutes, 'minute')):
            if value and len(parts) < 2:
                parts.append(f"{value} {label}{'' if value == 1 else 's'}")
        duration = ', '.join(parts) or 'less than a minute'
    return (f"Thanks for already sharing a review! You can submit another in **{duration}** "
            f"(<t:{next_time}:R>; at <t:{next_time}:F>).")

class NoteModal(discord.ui.Modal, title='Write a note to the developer'):
    note = discord.ui.TextInput(label='Your feedback', style=discord.TextStyle.paragraph,
        placeholder='Tell us what you liked or what we can improve…', required=True, max_length=1000)
    def __init__(self, view):
        super().__init__(timeout=300)
        self.review_view = view
        if view.note:
            self.note.default = view.note
    async def on_submit(self, interaction):
        if interaction.user.id != self.review_view.user_id:
            return await interaction.response.send_message('This review belongs to someone else.', ephemeral=True)
        note = self.note.value.strip()
        if not note:
            return await interaction.response.send_message('Please write a note before sending.', ephemeral=True)
        self.review_view.note = note
        self.review_view._render()
        await interaction.response.edit_message(view=self.review_view)

class FeedbackView(discord.ui.LayoutView):
    """Private feedback flow with rating actions contained in a V2 card."""
    def __init__(self, user_id):
        super().__init__(timeout=600)
        self.user_id = user_id
        self.rating = None
        self.note = ''
        self.busy = False
        self.submitted = False
        self.heading_display = discord.ui.TextDisplay('# Share your feedback')
        self.intro_display = discord.ui.TextDisplay(
            'Help improve TazkirahBot. Your note is delivered privately to the developer.')
        self.status_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self.rating_buttons = []
        # Discord supports red/green/blurple/grey; it has no pale-red or yellow button styles.
        for rating in range(1, 6):
            button = discord.ui.Button(
                label=str(rating), emoji=button_icon('star'),
                style=(discord.ButtonStyle.danger if rating <= 2 else
                       discord.ButtonStyle.secondary if rating == 3 else
                       discord.ButtonStyle.success))
            async def choose(interaction, rating=rating):
                self.rating = rating
                self.refresh_buttons()
                await interaction.response.edit_message(view=self)
            button.callback = choose
            self.rating_buttons.append(button)
        self.rating_row = discord.ui.ActionRow(*self.rating_buttons)
        self.write_note = discord.ui.Button(
            label='Write a note', style=discord.ButtonStyle.secondary,
            emoji=m.pe('pen') or '✎')
        self.send_review = discord.ui.Button(
            label='Send review', style=discord.ButtonStyle.primary,
            emoji=m.pe('share') or '↗')
        self.write_note.callback = self.on_write_note
        self.send_review.callback = self.on_send_review
        self.action_row = discord.ui.ActionRow(self.write_note, self.send_review)
        self.container = discord.ui.Container(
            self.heading_display,
            self.intro_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.status_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.rating_row,
            self.action_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self._render()

    def _render(self):
        rating = f'{self.rating} / 5' if self.rating else 'Choose a rating below'
        note = f'{m.e("check")} Added' if self.note else 'Not added yet'
        self.status_display.content = f'**Rating:** {rating}  •  **Private note:** {note}'
        status = ('Review sent — thank you.' if self.submitted
                  else 'One submitted review per user every 7 days')
        self.footer_display.content = f'-# {status} • {FEEDBACK_NOTE}'

    def refresh_buttons(self):
        for rating, button in enumerate(self.rating_buttons, start=1):
            button.label = f'{rating} · selected' if rating == self.rating else str(rating)
        self._render()

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message('Run `!feedback` to open your own review.', ephemeral=True)
            return False
        return True

    async def on_write_note(self, interaction):
        await interaction.response.send_modal(NoteModal(self))

    async def on_send_review(self, interaction):
        if not self.rating or not self.note:
            return await interaction.response.send_message('Choose a rating and write a note before sending.', ephemeral=True)
        if self.busy:
            return await interaction.response.send_message('Your review is already being sent.', ephemeral=True)
        self.busy = True
        # Keep the delivered and recorded review identical even if another click
        # changes the panel while the owner DM is being sent.
        rating, note = self.rating, self.note
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            ok, value = claim_review(interaction.user.id)
        except sqlite3.Error:
            self.busy = False
            log.exception('Could not reserve feedback cooldown')
            return await interaction.followup.send('Feedback is temporarily unavailable. Please try again later.', ephemeral=True)
        if not ok:
            self.busy = False
            return await interaction.followup.send(cooldown_message(value), ephemeral=True)
        try:
            if not m.OWNER_ID:
                raise ValueError('OWNER_ID is not configured')
            owner = interaction.client.get_user(m.OWNER_ID) or await interaction.client.fetch_user(m.OWNER_ID)
            user = interaction.user
            emb = FeedbackEmbed(title='New feedback', description=note[:1000], colour=m.GOLD,
                                timestamp=datetime.fromtimestamp(value, tz=timezone.utc))
            emb.add_field(name='Rating', value=f'{rating} / 5 ' + (m.e('star') * rating), inline=False)
            emb.add_field(name='User', value=f'{discord.utils.escape_markdown(str(user))[:200]}\nID: `{user.id}`\n[View profile](https://discord.com/users/{user.id})', inline=False)
            emb.add_field(name='Reply command (use in bot DM)', value=f'`!feedback owner {user.id} <your message>`', inline=False)
            emb.set_footer(text='Feedback submitted • UTC')
            await owner.send(embed=emb, allowed_mentions=discord.AllowedMentions.none())
        except Exception:
            log.exception('Could not deliver feedback to owner')
            try:
                release_review(interaction.user.id, value)
            except sqlite3.Error:
                log.exception('Could not release feedback cooldown')
            self.busy = False
            return await interaction.followup.send('Could not deliver your review to the developer. Please try again later.', ephemeral=True)
        # Record only after the owner receives the review. If SQLite fails here,
        # don't pretend the DM failed and risk sending the same review twice.
        stats_saved = True
        try:
            record_rating(interaction.user.id, value, rating)
        except sqlite3.Error:
            stats_saved = False
            log.exception('Feedback was delivered but its rating could not be saved')
        # Only successful owner DMs consume the cooldown.
        self.submitted = True
        for button in self.rating_buttons + [self.write_note, self.send_review]:
            button.disabled = True
        self._render()
        self.stop()
        try:
            await interaction.message.edit(view=self)
        except discord.HTTPException:
            log.warning('Could not disable submitted feedback panel')
        await interaction.followup.send('Thank you! Your review was sent to the developer.' if stats_saved else 'Your review was sent, but the rating could not be added to stats. Please let the developer know.', ephemeral=True)
