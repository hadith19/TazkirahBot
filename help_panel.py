"""A compact, searchable-by-section command guide using Discord Components V2."""
import discord
import main as m
from ui_helpers import FEEDBACK_NOTE

SECTIONS = {
    'start': ('Getting started', 'mosque', [
        ('reminder', 'Watch a short reminder and save it for later.'),
        ('quiz', 'Choose topics and difficulty, then play a quiz.'),
        ('help', 'Open this guide.'), ('add', 'Install the bot or personal app.')]),
    'quran': ('Quran & reading', 'quran', [
        ('quran 2:255', 'Read a verse or range; select translation or recitation.'),
        ('rquran', 'Explore a random verse.'), ('mushaf', 'Browse scanned Mushaf pages.'),
        ('tafsir 2 255', 'Read tafsir in Arabic or English.'),
        ('book', 'Read book scans by page.'), ('video', 'Create a Quran recitation video.')]),
    'learn': ('Hadith & learning', 'book', [
        ('hadith bukhari 1', 'Look up a hadith by collection and number.'),
        ('rhadith', 'Discover a random hadith; check its source and grading.'),
        ('dhikr', 'Read a random dhikr.'), ('search quran mercy', 'Search Quran or hadith.'),
        ('fatwa your question', 'Find related scholarly fatwa excerpts.')]),
    'you': ('Your tools & support', 'heart', [
        ('bookmarks', 'Browse saved reminders.'), ('feedback', 'Rate the bot and write a private note.'),
        ('contact', 'Contact the bot owner for support.'), ('stats', 'Community stats and ratings.'),
        ('ping', 'Check the bot’s latency.'), ('channels', 'View reminder sources.')]),
    'admin': ('Server administration', 'shield', [
        ('dailychannel #channel 08:30', 'Set the daily reminder channel and UTC time.'),
        ('quranchannel #channel 09:00', 'Set the daily Quran channel and UTC time.'),
        ('hadithchannel #channel 10:00', 'Set the daily hadith channel and UTC time.'),
        ('dailychannel off', 'Disable the daily reminder; each feed can be disabled separately.')]),
    'owner': ('Bot owner', 'crown', [
        ('servers', 'Receive a private server list.'), ('chadd @handle', 'Add a reminder source.'),
        ('chremove @handle', 'Remove a reminder source.'),
        ('feedback owner <id> <message>', 'Privately reply to feedback.'),
        ('contact reply <id> <message>', 'Privately reply to a support ticket.')]),
}

class HelpSelect(discord.ui.Select):
    def __init__(self, panel):
        super().__init__(placeholder='Browse command categories', options=[
            discord.SelectOption(label=title, value=key, emoji=m.pe(icon), default=key == panel.section)
            for key, (title, icon, _) in SECTIONS.items() if key != 'owner' or panel.is_owner])
    async def callback(self, interaction):
        panel = self.view
        selected = self.values[0]
        await interaction.response.defer()
        panel.section = selected
        panel.update_content()
        await interaction.edit_original_response(view=panel)

class HelpPanel(discord.ui.LayoutView):
    def __init__(self, user_id, is_owner=False):
        super().__init__(timeout=600)
        self.user_id, self.is_owner = user_id, is_owner
        self.section = 'start'
        self.title = discord.ui.TextDisplay('')
        self.body = discord.ui.TextDisplay('')
        self.foot = discord.ui.TextDisplay('')
        self.selector = HelpSelect(self)
        self.add_item(discord.ui.Container(self.title, discord.ui.Separator(), self.body,
                      discord.ui.Separator(), self.foot, discord.ui.ActionRow(self.selector), accent_colour=m.TEAL))
        self.update_content()

    def update_content(self):
        title, icon, lines = SECTIONS[self.section]
        self.title.content = f"{m.e(icon)}  **TAZKIRAHBOT**\n## {title}"
        self.body.content = '\n\n'.join(f'`{m.PREFIX}{name}`\n-# {description}' for name, description in lines)
        self.foot.content = f'-# Most commands also have a / version. Daily times are UTC.\n-# {FEEDBACK_NOTE}'
        for option in self.selector.options:
            option.default = option.value == self.section

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message('Run `!help` to open your own guide.', ephemeral=True)
            return False
        return True
