import asyncio
import unittest
from unittest.mock import AsyncMock, patch
from discord.ext import commands
from main import FeedbackContext
import discord
from feedback import FeedbackView
from ui_helpers import FEEDBACK_NOTE, FeedbackEmbed, add_note, icon

class FooterTests(unittest.TestCase):
    def test_embed_retains_footer(self):
        embed = FeedbackEmbed(description='test')
        self.assertIn(FEEDBACK_NOTE, embed.footer.text)
        embed.set_footer(text='Source: Example')
        self.assertEqual(embed.footer.text, 'Source: Example • ' + FEEDBACK_NOTE)
        embed.set_footer(text=embed.footer.text)
        self.assertEqual(embed.footer.text.count(FEEDBACK_NOTE), 1)
    def test_footer_limit(self):
        embed = FeedbackEmbed().set_footer(text='x' * 2500)
        self.assertLessEqual(len(embed.footer.text), 2048)
        self.assertTrue(embed.footer.text.endswith(FEEDBACK_NOTE))

    def test_brand_header_polishes_command_like_titles_and_uses_gold(self):
        embed = FeedbackEmbed(title=f'{icon("mosque")} Islamic quiz', color=0x1ABC9C)
        self.assertEqual(embed.title, 'Build your quiz')
        self.assertIn('TazkirahBot', embed.author.name)
        self.assertIn('Quiz & Learning', embed.author.name)
        self.assertIn('/emojis/', embed.author.icon_url)
        self.assertEqual(embed.colour.value, 0xDAA520)

    def test_error_colour_keeps_its_status_meaning(self):
        embed = FeedbackEmbed(title='Invalid', colour=0xE74C3C)
        self.assertEqual(embed.title, 'Check your input')
        self.assertEqual(embed.colour.value, 0xE74C3C)
    def test_plain_text_and_video_link(self):
        self.assertIn(FEEDBACK_NOTE, add_note('Command done'))
        link = 'https://koutube.com/shorts/example'
        self.assertEqual(add_note(link), link)
        self.assertEqual(add_note(add_note('test')).count(FEEDBACK_NOTE), 1)
    def test_prefix_context_adds_note_to_plain_message(self):
        async def check():
            ctx = FeedbackContext.__new__(FeedbackContext)
            with patch.object(commands.Context, 'send', new_callable=AsyncMock) as send:
                await ctx.send('Done')
                self.assertIn(FEEDBACK_NOTE, send.await_args.args[0])
                await ctx.send('https://koutube.com/shorts/123')
                self.assertEqual(send.await_args.args[0], 'https://koutube.com/shorts/123')
        asyncio.run(check())

    def test_rating_three_is_grey(self):
        async def check():
            view = FeedbackView(1)
            buttons = {b.label: b.style for b in view.children if b.row == 0}
            self.assertEqual(buttons['3'], discord.ButtonStyle.secondary)
            self.assertEqual(buttons['1'], discord.ButtonStyle.danger)
            self.assertEqual(buttons['5'], discord.ButtonStyle.success)
            self.assertTrue(all(button.emoji.name == 'tz2_star' for button in view.children if button.row == 0))
        asyncio.run(check())
