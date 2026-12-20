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
        self.assertIsInstance(public, discord.ui.View)
        self.assertNotIn('owner', [option.value for option in public.selector.options])
        self.assertIn('owner', [option.value for option in owner.selector.options])
        self.assertIn(FEEDBACK_NOTE, public.embed().footer.text)
        self.assertIsNone(public.embed().author.name if public.embed().author else None)
        self.assertNotIn('QUICK GUIDE', public.embed().title)
        self.assertNotIn('TazkirahBot', public.embed().title)
        self.assertEqual(len(public.children), 1)
        names = [cmd.split()[0] for _, _, entries in SECTIONS.values() for cmd, _ in entries]
        for key in ['quiz', 'video', 'mushaf', 'quran', 'fatwa', 'book', 'reminder', 'feedback', 'contact', 'stats']:
            self.assertIn(key, names)

    async def test_navigation_edits_the_embed_and_keeps_dropdown_below(self):
        view = HelpPanel(42)
        view.selector._values = ['quran']
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.selector.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertEqual(view.section, 'quran')
        self.assertIn('Quran & reading', kwargs['embed'].title)
        self.assertIn('mushaf', kwargs['embed'].fields[2].name.lower())
        self.assertIs(kwargs['view'], view)
        self.assertTrue(view.selector.options[1].default)

    async def test_access_control(self):
        view = HelpPanel(42)
        interaction = SimpleNamespace(user=SimpleNamespace(id=8), response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(interaction))
        interaction.response.send_message.assert_awaited_once()

    async def test_quran_pagination_keeps_entire_verse_in_embed(self):
        long = 'word ' * 900
        view = commands.QuranLayout(1, 1, 1, 'Saheeh International', [(1, long)])
        first = view.embed().description
        expected_ref = commands._quran_reference(1, 1, 1, emoji=True)
        verse_prefix = f'> {commands._number_emoji(1)}. '
        self.assertTrue(first.startswith(f'# Al-Fatihah ({expected_ref})'))
        self.assertIn(verse_prefix, first)
        self.assertFalse(view.next_btn.disabled)
        pages = view.pages()
        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_page(interaction)
        second = interaction.response.edit_message.await_args.kwargs['embed'].description
        self.assertTrue(view.next_btn.disabled)
        self.assertIn(verse_prefix, second)
        rendered_pages = [first.split('\n\n', 1)[1], second.split('\n\n', 1)[1]]
        self.assertEqual(rendered_pages, pages)
        parts = [line.removeprefix(verse_prefix) for page in rendered_pages for line in page.splitlines()]
        self.assertEqual(' '.join(' '.join(parts).split()), ' '.join(long.split()))
        self.assertIn('Page 2/2', interaction.response.edit_message.await_args.kwargs['embed'].footer.text)

    async def test_custom_icon_and_button(self):
        self.assertTrue(icon('book').startswith('<:'))
        self.assertIsInstance(button_icon('book'), discord.PartialEmoji)


if __name__ == '__main__':
    unittest.main()
