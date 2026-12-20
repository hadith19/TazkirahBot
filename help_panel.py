"""Compact Components V2 command guide with its section selector inside the card."""
import discord
import main as m
from ui_helpers import FEEDBACK_NOTE

SECTIONS = {
    'start': ('Getting started', 'mosque', [
        ('reminder', 'Watch a short reminder and save it for later.'),
        ('quiz', 'Choose topics and difficulty, then play a quiz.'),
        ('help', 'Open this command guide.'),
        ('add', 'Install TazkirahBot in a server or as a personal app.')]),
    'quran': ('Quran & reading', 'quran', [
        ('quran 2:255', 'Read a verse or range; choose a translation or reciter.'),
        ('rquran', 'Explore a random verse and move between ayahs.'),
        ('mushaf', 'Browse scanned Mushaf pages by edition.'),
        ('tafsir 2 255', 'Read tafsir in Arabic or English.'),
        ('book', 'Choose a scanned book and page.'),
        ('video', 'Create a Quran recitation video.')]),
    'learn': ('Hadith & learning', 'book', [
        ('hadith bukhari 1', 'Look up a hadith by collection and number.'),
        ('rhadith', 'Discover a hadith with its source and grading.'),
        ('dhikr', 'Read a sourced dhikr.'),
        ('search quran mercy', 'Search Quran or hadith text.'),
        ('fatwa your question', 'Find related scholarly fatwa excerpts.')]),
    'you': ('Your tools & support', 'heart', [
        ('bookmarks', 'Browse and manage saved reminders.'),
        ('feedback', 'Rate the bot and write a private note.'),
        ('contact', 'Contact the bot owner for support.'),
        ('stats', 'View community statistics and ratings.'),
        ('ping', 'Check the bot’s response time.'),
        ('channels', 'View tracked reminder sources.')]),
    'admin': ('Server administration', 'shield', [
        ('dailychannel #channel 08:30', 'Set the daily reminder channel and UTC time.'),
        ('quranchannel #channel 09:00', 'Set the daily Quran channel and UTC time.'),
        ('hadithchannel #channel 10:00', 'Set the daily hadith channel and UTC time.'),
        ('dailychannel off', 'Disable a feed; its saved time is kept.')]),
    'owner': ('Bot owner', 'crown', [
        ('servers', 'DM yourself a private server list.'),
        ('chadd @handle', 'Add a reminder source.'),
        ('chremove @handle', 'Remove a reminder source.'),
        ('feedback owner <id> <message>', 'Privately reply to feedback.'),
        ('contact reply <id> <message>', 'Privately reply to a support ticket.')]),
}

_COMMAND_ICONS = {
    'reminder': 'mosque', 'quiz': 'quiz', 'help': 'info', 'add': 'mosque',
    'quran': 'quran', 'rquran': 'quran', 'mushaf': 'book', 'tafsir': 'book',
    'book': 'book', 'video': 'video', 'hadith': 'book', 'rhadith': 'star',
    'dhikr': 'sparkle', 'search': 'search', 'fatwa': 'search',
    'bookmarks': 'bmsave', 'feedback': 'star', 'contact': 'bell', 'stats': 'chart',
    'ping': 'clock', 'channels': 'play', 'dailychannel': 'clock',
    'quranchannel': 'quran', 'hadithchannel': 'book', 'servers': 'shield',
    'chadd': 'check', 'chremove': 'cross',
}


class HelpSelect(discord.ui.Select):
    def __init__(self, panel):
        self.panel = panel
        super().__init__(placeholder='Choose a command section', options=[
            discord.SelectOption(label=title, value=key, emoji=m.pe(icon), default=key == panel.section)
            for key, (title, icon, _) in SECTIONS.items()
            if key != 'owner' or panel.is_owner
        ])

    async def callback(self, interaction):
        panel = self.panel
        panel.section = self.values[0]
        panel.update_options()
        panel._render()
        await interaction.response.edit_message(view=panel)


class HelpPanel(discord.ui.LayoutView):
    """One tidy command guide card with its category menu inside the card."""
    def __init__(self, user_id, is_owner=False):
        super().__init__(timeout=600)
        self.user_id, self.is_owner = user_id, is_owner
        self.section = 'start'
        self.selector = HelpSelect(self)
        self.selector_row = discord.ui.ActionRow(self.selector)
        self.heading_display = discord.ui.TextDisplay('')
        self.body_display = discord.ui.TextDisplay('')
        self.footer_display = discord.ui.TextDisplay('')
        self._render()
        self.container = discord.ui.Container(
            self.heading_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.body_display,
            discord.ui.Separator(visible=False, spacing=discord.SeparatorSpacing.large),
            self.selector_row,
            self.footer_display,
            accent_colour=m.GOLD)
        self.add_item(self.container)
        self.update_options()

    def update_options(self):
        for option in self.selector.options:
            option.default = option.value == self.section

    def _render(self):
        title, section_icon, lines = SECTIONS[self.section]
        section_number = list(SECTIONS).index(self.section) + 1
        fields = []
        for command, description in lines:
            key = command.split(maxsplit=1)[0]
            marker = m.e(_COMMAND_ICONS.get(key, section_icon))
            fields.append(f'{marker} **`{m.PREFIX}{command}`**\n{description}')
        self.heading_display.content = f'# {m.e(section_icon)} {title}'
        self.body_display.content = (
            'Pick a command below. Replace example arguments with the values you need.\n\n'
            + '\n\n'.join(fields))
        self.footer_display.content = (
            f'-# Section {section_number} of {len(SECTIONS)} • Most commands have slash versions • '
            f'Daily times are UTC • {FEEDBACK_NOTE}')

    async def interaction_check(self, interaction):
        if interaction.user.id != self.user_id:
            await interaction.response.send_message('Run `!help` to open your own command guide.', ephemeral=True)
            return False
        return True
