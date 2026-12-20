import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands as extcommands
import commands
import main
import ui_helpers
from ui_helpers import FEEDBACK_NOTE


def nested_select_placeholders(view):
    payload = view.to_components()
    if len(payload) != 1 or payload[0].get('type') != 17:
        return []
    return [component.get('placeholder')
            for row in payload[0].get('components', []) if row.get('type') == 1
            for component in row.get('components', []) if component.get('type') == 3]


class NewUITests(unittest.IsolatedAsyncioTestCase):
    async def test_quran_controls_are_inside_gold_card_and_translation_updates_it(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        self.assertIsInstance(view, discord.ui.LayoutView)
        payload = view.to_components()
        self.assertEqual(len(payload), 1, 'the card should be the only top-level component')
        self.assertEqual(payload[0]['type'], 17)
        self.assertEqual(nested_select_placeholders(view), ['Translation', 'Listen to a reciter'])
        children = payload[0]['components']
        self.assertEqual(sum(component.get('type') == 14 for component in children), 2)
        self.assertTrue(view.heading_display.content.startswith(
            f'# Al-Fatihah ({commands._quran_reference(1, 1, 1, emoji=True)})'))
        self.assertIn(f'> {commands._number_emoji(1)}. In the name', view.verse_display.content)
        self.assertIn(FEEDBACK_NOTE, view.footer_display.content)
        self.assertTrue(view.prev_btn.disabled)
        self.assertTrue(view.next_btn.disabled)

        view.trans._values = ['Pickthall']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran', return_value=[(1, 'New translation')]):
            await view.on_trans(interaction)
        self.assertEqual(view.edition, 'Pickthall')
        self.assertIn('New translation', view.verse_display.content)
        interaction.response.defer.assert_awaited_once()
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)

    async def test_quran_arabic_edits_same_card_and_toggles_back(self):
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran_arabic_fast', return_value=[(1, 'بِسْمِ اللَّهِ')]):
            await view.arabic(interaction)
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_count, 0)
        self.assertIn('بِسْمِ اللَّهِ', view.verse_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)
        self.assertTrue(view.showing_arabic)
        self.assertEqual(view.arabic_btn.label, 'Translation')

        await view.arabic(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertIn('In the name', view.verse_display.content)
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

    async def test_hadith_collection_selector_and_actions_are_inside_gold_card(self):
        sahih = {'book': 'Sahih al-Bukhari', 'num': 1, 'text': 'A narration', 'grades': 'Sahih'}
        view = commands.HadithLayout('bukhari', 1, sahih)
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertEqual(len(view.to_components()), 1)
        self.assertEqual(nested_select_placeholders(view), ['Hadith collection'])
        self.assertTrue(view.heading_display.content.startswith(
            f"# Sahih al-Bukhari — Hadith #{commands._number_emoji(1)}"))
        self.assertIn('> A narration', view.body_display.content)
        self.assertIn(FEEDBACK_NOTE, view.footer_display.content)
        self.assertTrue(view.collection_select.options[0].default)

        other = dict(sahih, book='Sunan Abu Dawud', grades='Al-Albani: Hasan Sahih')
        other_view = commands.HadithLayout('abudawud', 1, other)
        self.assertIn('Al-Albani: Hasan Sahih', other_view.details_display.content)

        muslim = commands.HadithLayout('muslim', 1, dict(sahih, book='Sahih Muslim'))
        self.assertNotIn('Grading', muslim.details_display.content)
        empty = commands.HadithLayout('muslim', 1, dict(sahih, book='Sahih Muslim', text=''))
        self.assertIn('> Text unavailable.', empty.body_display.content)

    async def test_empty_arabic_hadith_stays_on_current_card(self):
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

    async def test_hadith_collection_dropdown_edits_existing_card(self):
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
        self.assertTrue(view.collection_select.options[2].default)
        self.assertIn('Abu Dawud narration', view.body_display.content)
        self.assertIn('Al-Albani: Hasan Sahih', view.details_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)
        self.assertEqual(interaction.followup.send.await_count, 0)

    async def test_hadith_arabic_edits_same_card_and_copy_format(self):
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
        self.assertIn('رِوَايَةٌ عَرَبِيَّةٌ', view.body_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)
        self.assertTrue(view.showing_arabic)

        await view.copy(interaction)
        copied = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Sunan Abu Dawud — Hadith #1', copied)
        self.assertIn('> 1. رِوَايَةٌ عَرَبِيَّةٌ', copied)
        self.assertNotIn('Grading:', copied)
        self.assertNotIn('```', copied)

    async def test_tafsir_dropdown_and_pagination_are_inside_card(self):
        self.assertEqual(commands._split_tafsir_text('Opening.\n\nExplanation.'),
                         ['Opening.\n\nExplanation.'])
        view = commands.TafsirView(2, 255, 'Al-Muyassar', 'ar', ['Meaning text'], 'ar.muyassar')
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertEqual(len(view.to_components()), 1)
        self.assertEqual(nested_select_placeholders(view), ['Choose a tafsir edition'])
        tafsir_ref = commands._quran_reference(2, 255, 255, emoji=True)
        self.assertTrue(view.heading_display.content.startswith(f'# Tafsir — Al-Baqarah ({tafsir_ref})'))
        self.assertIn('> Meaning text', view.body_display.content)
        self.assertIn(FEEDBACK_NOTE, view.footer_display.content)

        view.edition_select._values = ['en.ibnkathir']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_tafsir_edition',
                          return_value=('Ibn Kathir', 'en', 'English tafsir text')):
            await view.on_edition(interaction)
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(view.lang, 'en')
        self.assertIn('English tafsir text', view.body_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)

    async def test_tafsir_pagination_updates_inside_card(self):
        view = commands.TafsirView(2, 255, 'Al-Muyassar', 'ar', ['Part one', 'Part two'], 'ar.muyassar')
        self.assertEqual(view.page_btn.label, '1/2')
        self.assertFalse(view.next_btn.disabled)
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.on_next(interaction)
        self.assertIn('> Part two', view.body_display.content)
        self.assertIn('Part 2/2', view.footer_display.content)
        self.assertTrue(view.next_btn.disabled)
        self.assertIs(interaction.response.edit_message.await_args.kwargs['view'], view)

    async def test_context_sends_components_v2_without_embedding_dropdowns_below(self):
        ctx = main.FeedbackContext.__new__(main.FeedbackContext)
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'test')])
        with patch.object(extcommands.Context, 'send', new_callable=AsyncMock) as send:
            await ctx.send(view=view)
            self.assertIs(send.await_args.kwargs['view'], view)
            self.assertIsNone(send.await_args.kwargs.get('embed'))
            self.assertIn(FEEDBACK_NOTE, view.footer_display.content)

    async def test_bookmark_jump_dropdown_is_inside_spaced_card(self):
        bookmark = {'id': 1, 'custom_title': 'Saved item', 'title': 'Reminder',
                    'channel': 'example', 'url': 'https://koutube.com/shorts/example'}
        with patch.object(commands.m, 'db_bm_all', return_value=[bookmark]):
            bookmarks = commands.BookmarksView(42, 42)
            interaction = SimpleNamespace(response=SimpleNamespace(send_message=AsyncMock()))
            await bookmarks.on_search(interaction)
        view = interaction.response.send_message.await_args.kwargs['view']
        self.assertIsInstance(view, discord.ui.LayoutView)
        payload = view.to_components()
        self.assertEqual(len(payload), 1)
        children = payload[0]['components']
        self.assertEqual(sum(item.get('type') == 14 for item in children), 1)
        self.assertTrue(any(row.get('type') == 1 and row['components'][0].get('type') == 3
                            and row['components'][0].get('placeholder', '').startswith('Jump to bookmark')
                            for row in children))
        self.assertTrue(interaction.response.send_message.await_args.kwargs['ephemeral'])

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
