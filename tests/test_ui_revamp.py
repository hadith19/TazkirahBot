import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands as extcommands
import commands
import main
import ui_helpers
from ui_helpers import FEEDBACK_NOTE


class NewUITests(unittest.IsolatedAsyncioTestCase):
    async def test_quran_embed_translation_and_external_controls(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        self.assertIsInstance(view, discord.ui.View)
        self.assertEqual(len(view.to_components()), 3)
        embed = view.embed()
        expected_ref = commands._quran_reference(1, 1, 1, emoji=True)
        self.assertTrue(embed.description.startswith(f'# Al-Fatihah ({expected_ref})'))
        self.assertIn(f'> {commands._number_emoji(1)}. In the name', embed.description)
        self.assertFalse(embed.fields)
        self.assertIn(FEEDBACK_NOTE, embed.footer.text)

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

    async def test_quran_arabic_edits_same_embed_and_toggles_back(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran_arabic_fast', return_value=[(1, 'بِسْمِ اللَّهِ')]):
            await view.arabic(interaction)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_count, 0)
        arabic_embed = interaction.edit_original_response.await_args.kwargs['embed']
        self.assertIn('بِسْمِ اللَّهِ', arabic_embed.description)
        self.assertTrue(view.showing_arabic)
        self.assertEqual(view.arabic_btn.label, 'Translation')

        await view.arabic(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertIn('In the name', interaction.response.edit_message.await_args.kwargs['embed'].description)
        self.assertFalse(view.showing_arabic)

    async def test_quran_copy_uses_heading_and_verse_quotes(self):
        view = commands.QuranLayout(1, 1, 2, 'Saheeh International', [(1, 'First'), (2, 'Second')])
        interaction = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
        await view.copy(interaction)
        content = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Al-Fatihah (1:1–2)', content)
        self.assertIn('> 1. First', content)
        self.assertIn('> 2. Second', content)
        self.assertNotIn('```', content)
        self.assertTrue(interaction.response.send_message.await_args.kwargs['ephemeral'])

    async def test_hadith_embed_hides_sahih_grades_and_shows_other_grades(self):
        sahih = {'book': 'Sahih al-Bukhari', 'num': 1, 'text': 'A narration', 'grades': 'Sahih'}
        view = commands.HadithLayout('bukhari', 1, sahih)
        self.assertIsInstance(view, discord.ui.View)
        self.assertEqual(len(view.to_components()), 2)
        self.assertTrue(view.embed().description.startswith(
            f"# Sahih al-Bukhari — Hadith #{commands._number_emoji(1)}"))
        self.assertIn('> A narration', view.embed().description)
        self.assertFalse(view.embed().fields)
        self.assertTrue(view.collection_select.options[0].default)

        other = dict(sahih, book='Sunan Abu Dawud', grades='Al-Albani: Hasan Sahih')
        other_view = commands.HadithLayout('abudawud', 1, other)
        self.assertEqual(len(other_view.embed().fields), 1)
        self.assertIn('Al-Albani: Hasan Sahih', other_view.embed().fields[0].value)

        muslim = commands.HadithLayout('muslim', 1, dict(sahih, book='Sahih Muslim'))
        self.assertFalse(muslim.embed().fields)
        empty = commands.HadithLayout('muslim', 1, dict(sahih, book='Sahih Muslim', text=''))
        self.assertIn('> Text unavailable.', empty.embed().description)

    async def test_empty_arabic_hadith_stays_on_current_embed(self):
        hadith = {'book': 'Sahih Muslim', 'num': 1, 'text': 'English text', 'grades': ''}
        view = commands.HadithLayout('muslim', 1, hadith)
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_hadith', return_value=dict(hadith, text='')):
            await view.arabic(interaction)
        self.assertFalse(view.showing_arabic)
        interaction.edit_original_response.assert_not_awaited()
        interaction.followup.send.assert_awaited_once()

    async def test_hadith_collection_dropdown_edits_existing_message(self):
        initial = {'book': 'Sahih al-Bukhari', 'num': 1, 'text': 'Bukhari narration', 'grades': ''}
        selected = {'book': 'Sunan Abu Dawud', 'num': 1, 'text': 'Abu Dawud narration',
                    'grades': 'Al-Albani: Hasan Sahih'}
        view = commands.HadithLayout('bukhari', 1, initial)
        view.collection_select._values = ['abudawud']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_hadith', return_value=selected):
            await view.on_collection(interaction)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(view.coll, 'abudawud')
        self.assertEqual(view.collection_select.options[2].default, True)
        self.assertIn('Abu Dawud narration', interaction.edit_original_response.await_args.kwargs['embed'].description)
        self.assertIn('Al-Albani: Hasan Sahih', interaction.edit_original_response.await_args.kwargs['embed'].fields[0].value)
        self.assertEqual(interaction.followup.send.await_count, 0)

    async def test_hadith_arabic_edits_same_embed_and_copy_format(self):
        hadith = {'book': 'Sunan Abu Dawud', 'num': 1, 'text': 'English narration',
                  'grades': 'Al-Albani: Hasan Sahih'}
        view = commands.HadithLayout('abudawud', 1, hadith)
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock(),
                                                               send_message=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        arabic = dict(hadith, text='رِوَايَةٌ عَرَبِيَّةٌ')
        with patch.object(commands, 'fetch_hadith', return_value=arabic):
            await view.arabic(interaction)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_count, 0)
        self.assertIn('رِوَايَةٌ عَرَبِيَّةٌ', interaction.edit_original_response.await_args.kwargs['embed'].description)
        self.assertTrue(view.showing_arabic)

        await view.copy(interaction)
        copied = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Sunan Abu Dawud — Hadith #1', copied)
        self.assertIn('> 1. رِوَايَةٌ عَرَبِيَّةٌ', copied)
        self.assertNotIn('Grading:', copied)
        self.assertNotIn('```', copied)

    async def test_tafsir_has_edition_dropdown_and_external_pagination(self):
        self.assertEqual(commands._split_tafsir_text('Opening.\n\nExplanation.'),
                         ['Opening.\n\nExplanation.'])
        view = commands.TafsirView(2, 255, 'Al-Muyassar', 'ar', ['Meaning text'], 'ar.muyassar')
        embed = view.embed()
        tafsir_ref = commands._quran_reference(2, 255, 255, emoji=True)
        self.assertTrue(embed.description.startswith(f'# Tafsir — Al-Baqarah ({tafsir_ref})'))
        self.assertIn('> Meaning text', embed.description)
        self.assertEqual(view.edition_select.row, 0)
        self.assertEqual(view.prev_btn.row, 1)
        self.assertEqual(view.next_btn.row, 1)
        self.assertEqual(len(view.to_components()), 2)

        view.edition_select._values = ['en.ibnkathir']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_tafsir_edition',
                          return_value=('Ibn Kathir', 'en', 'English tafsir text')):
            await view.on_edition(interaction)
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(view.lang, 'en')
        self.assertIn('English tafsir text', interaction.edit_original_response.await_args.kwargs['embed'].description)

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
        for digit in range(10):
            number = main.pe(f'num{digit}')
            self.assertIsInstance(number, discord.PartialEmoji)
            self.assertEqual(number.name, f'tazgold_num{digit}')

    async def test_stale_emoji_ids_fall_back_instead_of_breaking_components(self):
        with patch.dict(ui_helpers._ICONS, {'previous': '<:tz2_previous:123>'}, clear=True):
            self.assertEqual(ui_helpers.icon('previous'), '‹')
            self.assertEqual(ui_helpers.button_icon('previous'), '‹')
            self.assertIsNone(ui_helpers.emoji_asset_url('previous'))
        with patch.dict(main._E, {'previous': '<:tz2_previous:123>'}, clear=True):
            self.assertEqual(main.e('previous'), '‹')
            self.assertIsNone(main.pe('previous'))


if __name__ == '__main__':
    unittest.main()
