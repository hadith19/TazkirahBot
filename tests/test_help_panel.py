import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
import commands
from help_panel import HelpPanel, SECTIONS
from ui_helpers import FEEDBACK_NOTE, button_icon, icon


class HelpPanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_sections_and_owner_visibility(self):
        public = HelpPanel(42, False)
        owner = HelpPanel(42, True)
        self.assertIsInstance(public, discord.ui.LayoutView)
        self.assertNotIn('owner', [option.value for option in public.selector.options])
        self.assertIn('owner', [option.value for option in owner.selector.options])
        self.assertIn(FEEDBACK_NOTE, public.footer_display.content)
        self.assertNotIn('QUICK GUIDE', public.heading_display.content)
        self.assertNotIn('TazkirahBot', public.heading_display.content)
        self.assertEqual(len(public.children), 1)
        payload = public.to_components()
        self.assertEqual(len(payload), 1)
        self.assertEqual(payload[0]['type'], 17)
        self.assertEqual(sum(item.get('type') == 14 for item in payload[0]['components']), 2)
        self.assertTrue(any(item.get('type') == 1 and item['components'][0].get('type') == 3
                            for item in payload[0]['components']))
        names = [cmd.split()[0] for _, _, entries in SECTIONS.values() for cmd, _ in entries]
        for key in ['quiz', 'video', 'mushaf', 'quran', 'fatwa', 'book', 'reminder', 'feedback', 'contact', 'stats']:
            self.assertIn(key, names)

    async def test_navigation_updates_card_with_selector_inside(self):
        view = HelpPanel(42)
        view.selector._values = ['quran']
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.selector.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertEqual(view.section, 'quran')
        self.assertIn('Quran & reading', view.heading_display.content)
        self.assertIn('mushaf', view.body_display.content.lower())
        self.assertIs(kwargs['view'], view)
        self.assertTrue(view.selector.options[1].default)

    async def test_access_control(self):
        view = HelpPanel(42)
        interaction = SimpleNamespace(user=SimpleNamespace(id=8), response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(interaction))
        interaction.response.send_message.assert_awaited_once()

    async def test_quran_pagination_keeps_entire_verse_in_v2_card(self):
        long = 'word ' * 900
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, long)])
        first = view.verse_display.content
        expected_ref = commands._quran_reference(1, 1, 1, emoji=True)
        verse_prefix = f'> {commands._number_emoji(1)}. '
        self.assertTrue(view.heading_display.content.startswith(f'# Al-Fatihah ({expected_ref})'))
        self.assertIn(verse_prefix, first)
        self.assertFalse(view.next_btn.disabled)
        pages = view.pages()
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_page(interaction)
        second = view.verse_display.content
        self.assertIs(interaction.response.edit_message.await_args.kwargs['view'], view)
        self.assertTrue(view.next_btn.disabled)
        self.assertIn(verse_prefix, second)
        rendered_pages = [first, second]
        self.assertEqual(rendered_pages, pages)
        parts = [line.removeprefix(verse_prefix) for page in rendered_pages for line in page.splitlines()]
        self.assertEqual(' '.join(' '.join(parts).split()), ' '.join(long.split()))
        self.assertIn('Page 2/2', view.footer_display.content)

    async def test_custom_icon_and_button(self):
        self.assertTrue(icon('book').startswith('<:'))
        self.assertIsInstance(button_icon('book'), discord.PartialEmoji)


if __name__ == '__main__':
    unittest.main()
