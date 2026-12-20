import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import commands


class RandomViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_random_quran_matches_reader_style_and_has_dropdowns(self):
        view = commands.RandomQuranView(1, 1, 'Saheeh International', 'In the name')
        embed = view.embed()
        reference = commands._quran_reference(1, 1, 1, emoji=True)
        self.assertTrue(embed.description.startswith(f'# Al-Fatihah ({reference})\n\n'))
        self.assertIn(f'> {commands._number_emoji(1)}. In the name', embed.description)
        self.assertFalse(embed.fields)
        self.assertEqual(len(view.to_components()), 3)
        self.assertEqual(view.trans.row, 0)
        self.assertEqual(view.listen.row, 1)
        self.assertEqual(view.prev_btn.row, 2)
        self.assertTrue(view.prev_btn.disabled)
        self.assertFalse(view.next_btn.disabled)

    async def test_random_quran_arabic_edits_existing_message_and_copy_is_markdown(self):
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
        self.assertIn('بِسْمِ اللَّهِ', interaction.edit_original_response.await_args.kwargs['embed'].description)

        await view.arabic(interaction)
        interaction.response.edit_message.assert_awaited_once()
        self.assertFalse(view.showing_arabic)

        await view.copy(interaction)
        content = interaction.response.send_message.await_args.args[0]
        self.assertIn('# Al-Fatihah (1:1)', content)
        self.assertIn('> 1. English translation', content)
        self.assertNotIn('```', content)

    async def test_random_hadith_matches_reader_style_and_source_selector(self):
        data = {'kind': 'bukhari', 'num': 123, 'source': 'Sahih al-Bukhari', 'book': '',
                'ref': 'Hadith #123', 'narrator': '', 'text': 'Hadith text',
                'grade': 'No grading supplied', 'arabic': None}
        view = commands.RHadithView(data)
        embed = view.embed()
        self.assertTrue(embed.description.startswith(
            f"# Sahih al-Bukhari — Hadith #{commands._number_emoji(123)}\n\n"))
        self.assertIn('> Hadith text', embed.description)
        self.assertFalse(embed.fields)
        self.assertEqual(len(view.to_components()), 2)
        self.assertEqual(view.source_select.row, 0)
        self.assertEqual(view.reroll_btn.row, 1)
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
        self.assertEqual(len(interaction.edit_original_response.await_args.kwargs['embed'].fields), 2)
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
        self.assertIn('نَصٌّ عَرَبِيٌّ', interaction.edit_original_response.await_args.kwargs['embed'].description)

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
