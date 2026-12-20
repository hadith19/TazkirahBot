import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import commands


def nested_select_placeholders(view):
    payload = view.to_components()
    if len(payload) != 1 or payload[0].get('type') != 17:
        return []
    return [component.get('placeholder')
            for row in payload[0].get('components', []) if row.get('type') == 1
            for component in row.get('components', []) if component.get('type') == 3]


class RandomViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_random_quran_matches_reader_style_and_has_in_card_dropdowns(self):
        view = commands.RandomQuranView(1, 1, 'Saheeh International', 'In the name')
        self.assertIsInstance(view, discord.ui.LayoutView)
        payload = view.to_components()
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]['type'], 17)
        self.assertEqual(nested_select_placeholders(view), ['Translation', 'Listen to a reciter'])
        reference = commands._quran_reference(1, 1, 1, emoji=True)
        self.assertTrue(view.heading_display.content.startswith(f'# Al-Fatihah ({reference})'))
        self.assertIn(f'> {commands._number_emoji(1)}. In the name', view.verse_display.content)
        self.assertIn('Random verse', view.footer_display.content)
        self.assertIn('Satisfied or Unsatisfied', view.footer_display.content)
        self.assertTrue(view.prev_btn.disabled)
        self.assertFalse(view.next_btn.disabled)
        self.assertIn('Arabic', [button.label for button in view.action_row.children])

    async def test_random_quran_arabic_edits_card_and_copy_is_markdown(self):
        view = commands.RandomQuranView(1, 1, 'Saheeh International', 'English translation')
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock(),
                                                               send_message=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_quran_arabic_fast', return_value=[(1, 'بِسْمِ اللَّهِ')]):
            await view.arabic(interaction)
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_count, 0)
        self.assertTrue(view.showing_arabic)
        self.assertIn('بِسْمِ اللَّهِ', view.verse_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)

        await view.arabic(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertFalse(view.showing_arabic)
        self.assertIn('English translation', view.verse_display.content)

        await view.copy(interaction)
        content = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Al-Fatihah (1:1)', content)
        self.assertIn('> 1. English translation', content)
        self.assertNotIn('```', content)

    async def test_random_hadith_matches_reader_style_and_source_dropdown_is_in_card(self):
        data = {'kind': 'bukhari', 'num': 123, 'source': 'Sahih al-Bukhari', 'book': '',
                'ref': 'Hadith #123', 'narrator': '', 'text': 'Hadith text',
                'grade': 'No grading supplied', 'arabic': None}
        view = commands.RHadithView(data)
        self.assertIsInstance(view, discord.ui.LayoutView)
        payload = view.to_components()
        self.assertEqual(len(payload), 1)
        self.assertEqual(nested_select_placeholders(view), ['Hadith source'])
        self.assertTrue(view.heading_display.content.startswith(
            f"# Sahih al-Bukhari — Hadith #{commands._number_emoji(123)}"))
        self.assertIn('> Hadith text', view.body_display.content)
        self.assertTrue(view.source_select.options[0].default)

        selected = {'kind': 'riyad', 'num': 5, 'source': 'Riyad as-Salihin', 'book': 'Book of Sincerity',
                    'ref': 'Riyad as-Salihin 5', 'narrator': 'Umar', 'text': 'Riyad text',
                    'grade': 'Sahih — Agreed upon', 'arabic': 'رِوَايَةٌ'}
        view.source_select._values = ['riyad']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_rhadith', return_value=selected):
            await view.on_source(interaction)
        self.assertEqual(view.source_mode, 'riyad')
        self.assertEqual(view.d['source'], 'Riyad as-Salihin')
        self.assertIn('Book of Sincerity', view.metadata_display.content)
        self.assertIn('Sahih — Agreed upon', view.metadata_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)
        self.assertTrue(view.source_select.options[2].default)

    async def test_random_hadith_arabic_toggle_and_copy(self):
        data = {'kind': 'bukhari', 'num': 123, 'source': 'Sahih al-Bukhari', 'book': '',
                'ref': 'Hadith #123', 'narrator': '', 'text': 'English narration',
                'grade': 'No grading supplied', 'arabic': None}
        view = commands.RHadithView(data)
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock(),
                                                               send_message=AsyncMock()),
                                      edit_original_response=AsyncMock(),
                                      followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_hadith', return_value=dict(data, text='نَصٌّ عَرَبِيٌّ')):
            await view.arabic(interaction)
        interaction.edit_original_response.assert_awaited_once()
        self.assertEqual(interaction.followup.send.await_count, 0)
        self.assertTrue(view.showing_arabic)
        self.assertIn('نَصٌّ عَرَبِيٌّ', view.body_display.content)

        await view.arabic(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertFalse(view.showing_arabic)

        await view.copy(interaction)
        copied = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Sahih al-Bukhari — Hadith #123', copied)
        self.assertIn('> 1. English narration', copied)
        self.assertNotIn('```', copied)


if __name__ == '__main__':
    unittest.main()
