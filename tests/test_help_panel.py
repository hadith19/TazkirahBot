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
        self.assertNotIn('owner', [o.value for o in public.selector.options])
        self.assertIn('owner', [o.value for o in owner.selector.options])
        self.assertIn(FEEDBACK_NOTE, public.foot.content)
        self.assertEqual(len(public.to_components()), 1)
        names = [cmd.split()[0] for _, _, entries in SECTIONS.values() for cmd, _ in entries]
        for key in ['quiz','video','mushaf','quran','fatwa','book','reminder','feedback','contact','stats']:
            self.assertIn(key, names)

    async def test_navigation_acknowledges_and_updates(self):
        view = HelpPanel(42)
        view.selector._values = ['quran']
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock())
        await view.selector.callback(interaction)
        interaction.response.defer.assert_awaited_once()
        self.assertIn('mushaf', view.body.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)

    async def test_access_control(self):
        view = HelpPanel(42)
        interaction=SimpleNamespace(user=SimpleNamespace(id=8),response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(interaction))
        interaction.response.send_message.assert_awaited_once()

    async def test_quran_pagination_keeps_entire_verse(self):
        long = 'word ' * 900
        view=commands.QuranLayout(1,1,1,'Saheeh International',[(1,long)])
        first=view.body.content
        self.assertFalse(view.next_btn.disabled)
        interaction=SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_page(interaction)
        second=view.body.content
        self.assertTrue(view.next_btn.disabled)
        self.assertEqual(' '.join((first+' '+second).split()), ' '.join(('**1**  '+long).split()))
        self.assertIn('Page 2/2', view.footer.content)

    async def test_custom_icon_and_button(self):
        self.assertTrue(icon('book').startswith('<:'))
        self.assertIsInstance(button_icon('book'), discord.PartialEmoji)
