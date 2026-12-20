import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import discord
from discord.ext import commands as extcommands
import main
import commands
from ui_helpers import FEEDBACK_NOTE

class NewUITests(unittest.IsolatedAsyncioTestCase):
    async def test_quran_uses_v2_and_translation_updates(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertIn(FEEDBACK_NOTE, view.footer.content)
        self.assertEqual(len(view.to_components()), 1)
        view.trans._values = ['Pickthall']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran', return_value=[(1, 'New translation')]):
            await view.on_trans(interaction)
        self.assertEqual(view.edition, 'Pickthall')
        self.assertIn('New translation', view.body.content)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()

    async def test_hadith_layout_and_copy(self):
        hd = {'book':'Bukhari', 'num':1, 'text':'A narration', 'grades':'Sahih'}
        view = commands.HadithLayout('bukhari', 1, hd)
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertEqual(len(view.to_components()), 1)
        interaction=SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
        await view.copy(interaction)
        self.assertIn('A narration', interaction.response.send_message.await_args.args[0])

    async def test_context_does_not_add_content_to_v2(self):
        ctx=main.FeedbackContext.__new__(main.FeedbackContext)
        view=commands.QuranLayout(1,1,1,'Saheeh International',[(1,'test')])
        with patch.object(extcommands.Context, 'send', new_callable=AsyncMock) as send:
            await ctx.send(view=view)
            self.assertIsNone(send.await_args.args[0])

    async def test_static_custom_emoji_parses(self):
        emoji=main.pe('quran')
        self.assertIsInstance(emoji, discord.PartialEmoji)
        self.assertFalse(emoji.animated)
