import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
from discord.ext import commands as extcommands
import commands
import main
import ui_helpers
import reminder as reminder_module
from feedback import FeedbackView
from reminder import ReminderView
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

    async def test_gold_quran_digits_are_adjacent_custom_emojis(self):
        gold_reference = (
            f"{main.e('num2')}{main.e('num2')}:{main.e('num3')}{main.e('num8')}")
        self.assertEqual(commands._quran_reference(22, 38, 38, emoji=True), gold_reference)
        self.assertNotIn(' ', gold_reference)
        view = commands.RandomQuranView(22, 38, 'Saheeh International', 'Allah defends the believers.')
        self.assertIn(gold_reference, view.heading_display.content)
        self.assertIn(f"> {main.e('num3')}{main.e('num8')}.", view.verse_display.content)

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
            interaction = SimpleNamespace(user=SimpleNamespace(id=42),
                                          response=SimpleNamespace(send_message=AsyncMock()))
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

    async def test_action_only_command_views_keep_buttons_below_the_card(self):
        bookmark_rows = [
            {'id': 1, 'custom_title': 'Saved item', 'title': 'Reminder',
             'channel': 'example', 'url': 'https://koutube.com/shorts/example'},
            {'id': 2, 'custom_title': '', 'title': 'Another reminder',
             'channel': 'example2', 'url': 'https://koutube.com/shorts/example2'},
        ]
        dhikr = {'name': 'Test dhikr', 'count': 1, 'arabic': 'عربي',
                 'transliteration': 'Arabic', 'translation': 'Test',
                 'virtue': 'Virtue', 'source': 'Quran 2:255'}
        with patch.object(commands.m, 'db_bm_all', return_value=bookmark_rows):
            views = [
                FeedbackView(42),
                ReminderView({'vid': 'example', 'title': 'Reminder',
                              'url': 'https://youtube.com/shorts/example', 'channel': 'channel'},
                             has_video=True),
                commands.DhikrView(dhikr),
                commands.BookmarksView(42, 42, attachment_name='bookmark.mp4'),
                commands.ContactView(42, 'A user', 'A private message', 'DM'),
                commands.OpenTicketView(),
                commands.WelcomeSetupView('Test Server', '<@42>', include_banner=True),
            ]
        for view in views:
            with self.subTest(view=type(view).__name__):
                self.assertIsInstance(view, discord.ui.LayoutView)
                payload = view.to_components()
                self.assertGreaterEqual(len(payload), 2, 'buttons should render below the card')
                self.assertEqual(payload[0]['type'], 17)
                children = payload[0]['components']
                # The card holds only text; a visible divider closes the text block.
                self.assertTrue(any(child.get('type') == 14 and child.get('divider')
                                    for child in children))
                self.assertFalse(any(component.get('type') == 2
                                     for row in children if row.get('type') == 1
                                     for component in row.get('components', [])))
                # Buttons live in top-level action rows below the card.
                top_rows = [item for item in payload[1:] if item.get('type') == 1]
                self.assertTrue(any(component.get('type') == 2
                                    for row in top_rows for component in row.get('components', [])))
        self.assertTrue(views[4].is_persistent())
        self.assertTrue(views[-2].is_persistent())
        self.assertTrue(views[-1].is_persistent())
        reminder_types = [child.get('type') for child in views[1].to_components()[0]['components']]
        bookmark_types = [child.get('type') for child in views[3].to_components()[0]['components']]
        self.assertIn(13, reminder_types)
        self.assertIn(13, bookmark_types)
        self.assertIn(12, [child.get('type') for child in views[-1].to_components()[0]['components']])

    async def test_quran_and_hadith_cards_keep_buttons_inside_with_visible_dividers(self):
        quran = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, 'In the name')])
        tafsir = commands.TafsirView(2, 255, 'Al-Muyassar', 'ar', ['Meaning text'], 'ar.muyassar')
        hadith = commands.HadithLayout('bukhari', 1, {'book': 'Sahih al-Bukhari', 'num': 1,
                                                      'text': 'A narration', 'grades': ''})
        rhadith = commands.RHadithView({'kind': 'bukhari', 'num': 1, 'source': 'Sahih al-Bukhari',
                                        'book': '', 'ref': 'Hadith #1', 'narrator': '',
                                        'text': 'Hadith text', 'grade': '', 'arabic': None})
        rquran = commands.RandomQuranView(1, 1, 'Saheeh International', 'In the name')
        for view in (quran, tafsir, hadith, rhadith, rquran):
            with self.subTest(view=type(view).__name__):
                payload = view.to_components()
                self.assertEqual(len(payload), 1, 'Quran/Hadith cards stay a single component')
                children = payload[0]['components']
                self.assertTrue(any(child.get('type') == 14 and child.get('divider')
                                    for child in children))
                self.assertTrue(any(component.get('type') == 2
                                    for row in children if row.get('type') == 1
                                    for component in row.get('components', [])))

    async def test_bookmark_navigation_updates_the_v2_card(self):
        rows = [
            {'id': 1, 'title': 'First', 'url': 'https://youtube.com/shorts/one', 'channel': 'one'},
            {'id': 2, 'title': 'Second', 'url': 'https://youtube.com/shorts/two', 'channel': 'two'},
        ]
        with patch.object(commands.m, 'db_bm_all', return_value=rows):
            view = commands.BookmarksView(42, 42)
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42), response=SimpleNamespace(edit_message=AsyncMock()))
        await view.on_next(interaction)
        self.assertEqual(view.idx, 1)
        self.assertIn('Bookmark 2/2', view.heading_display.content)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertIs(kwargs['view'], view)
        self.assertNotIn('embed', kwargs)

    async def test_contact_ticket_close_updates_v2_card_and_disables_actions(self):
        view = commands.ContactView(123, 'A user', 'Help, please.', 'Test server')
        interaction = SimpleNamespace(
            client=SimpleNamespace(get_user=lambda _: None, fetch_user=AsyncMock(return_value=None)),
            response=SimpleNamespace(edit_message=AsyncMock()))
        with patch.object(commands.m, 'db_ticket_close'):
            await view.on_done(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertIs(kwargs['view'], view)
        self.assertNotIn('content', kwargs)
        self.assertTrue(view.closed)
        self.assertTrue(view.reply_button.disabled)
        self.assertTrue(view.done_button.disabled)

    async def test_reminder_bookmark_toggle_keeps_the_uploaded_video_in_v2(self):
        data = {'vid': 'example', 'title': 'Reminder',
                'url': 'https://youtube.com/shorts/example', 'channel': 'channel'}
        view = ReminderView(data, has_video=True)
        interaction = SimpleNamespace(
            user=SimpleNamespace(id=42),
            response=SimpleNamespace(defer=AsyncMock()),
            edit_original_response=AsyncMock(),
            followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(reminder_module.m, 'db_bm_has', return_value=False), patch.object(reminder_module.m, 'db_bm_save'):
            await view.bookmark_button.callback(interaction)
        updated = interaction.edit_original_response.await_args.kwargs['view']
        self.assertTrue(updated.saved)
        self.assertTrue(updated.has_video)
        self.assertTrue(updated.bookmark_button.disabled)
        self.assertNotIn('embed', interaction.edit_original_response.await_args.kwargs)
        self.assertEqual(updated.to_components()[0]['components'][1]['type'], 13)

        interaction.edit_original_response.reset_mock()
        with patch.object(reminder_module.m, 'db_bm_has', return_value=True), patch.object(reminder_module.m, 'db_bm_remove'):
            await view.bookmark_button.callback(interaction)
        self.assertFalse(interaction.edit_original_response.await_args.kwargs['view'].saved)

    async def test_dhikr_shuffle_edits_the_same_v2_card(self):
        first = {'name': 'First', 'arabic': 'Arabic', 'transliteration': 'First',
                 'translation': 'First translation', 'source': 'Source 1'}
        second = {'name': 'Second', 'arabic': 'Arabic 2', 'transliteration': 'Second',
                  'translation': 'Second translation', 'source': 'Source 2'}
        view = commands.DhikrView(first)
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        with patch.object(commands.random, 'choice', return_value=second):
            await view.shuffle_button.callback(interaction)
        self.assertIn('Second', view.heading_display.content)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertIs(kwargs['view'], view)
        self.assertNotIn('embed', kwargs)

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
