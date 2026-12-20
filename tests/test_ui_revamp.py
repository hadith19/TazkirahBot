import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands as extcommands
import commands
import main
from ui_helpers import FEEDBACK_NOTE


class NewUITests(unittest.IsolatedAsyncioTestCase):
    async def test_quran_embed_and_translation_updates_with_external_controls(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        self.assertIsInstance(view, discord.ui.View)
        self.assertEqual(len(view.to_components()), 3)
        self.assertIn(FEEDBACK_NOTE, view.embed().footer.text)
        view.trans._values = ['Pickthall']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran', return_value=[(1, 'New translation')]):
            await view.on_trans(interaction)
        self.assertEqual(view.edition, 'Pickthall')
        self.assertIn('New translation', interaction.edit_original_response.await_args.kwargs['embed'].description)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()

    async def test_hadith_embed_and_copy_with_controls_outside(self):
        hd = {'book': 'Bukhari', 'num': 1, 'text': 'A narration', 'grades': 'Sahih'}
        view = commands.HadithLayout('bukhari', 1, hd)
        self.assertIsInstance(view, discord.ui.View)
        self.assertEqual(len(view.to_components()), 1)
        self.assertIn('A narration', view.embed().description)
        self.assertIn('Sahih', ' '.join(field.value for field in view.embed().fields))
        interaction = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
        await view.copy(interaction)
        self.assertIn('A narration', interaction.response.send_message.await_args.args[0])

    async def test_context_sends_standard_embed_and_controls(self):
        ctx = main.FeedbackContext.__new__(main.FeedbackContext)
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'test')])
        with patch.object(extcommands.Context, 'send', new_callable=AsyncMock) as send:
            await ctx.send(embed=view.embed(), view=view)
            self.assertIs(send.await_args.kwargs['view'], view)
            self.assertIsNotNone(send.await_args.kwargs['embed'])

    async def test_application_custom_emoji_parses(self):
        emoji = main.pe('quran')
        self.assertIsInstance(emoji, discord.PartialEmoji)
        self.assertFalse(emoji.animated)
        self.assertTrue(emoji.name.startswith('tazgold_'))
