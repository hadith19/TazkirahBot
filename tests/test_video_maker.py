import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import video_maker as vm


class RangeTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(vm.parse_range('6-10', 2), (6, 10))
        self.assertEqual(vm.parse_range(' 7 ', 1), (7, 7))
        self.assertEqual(vm.parse_range(' 1 - 5 ', 1), (1, 5))

    def test_invalid(self):
        for text, surah in [('0', 1), ('6-8', 1), ('1-6', 2), ('7-2', 2), ('x', 2), ('1;2', 2), ('1', 115)]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                vm.parse_range(text, surah)


class UpdatedRendererTests(unittest.TestCase):
    def test_portrait_preset_and_word_chunks(self):
        self.assertEqual((vm.noor.PRESETS['shorts']['width'], vm.noor.PRESETS['shorts']['height']), (1080, 1920))
        self.assertEqual(vm.noor._chunk_words(['x'] * 11), [(0, 5), (5, 11)])
        self.assertEqual(vm.noor._chunk_words(['x'] * 6), [(0, 6)])

    def test_quranic_pause_mark_kept_with_word(self):
        self.assertEqual(vm.noor._split_words('كلمة ۖ كلمة'), ['كلمةۖ', 'كلمة'])


class VideoViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_pages_and_default_selection(self):
        view = vm.VideoMaker(123)
        self.assertTrue(view.make.disabled)
        for page, expected in [(0, 25), (1, 25), (2, 25), (3, 25), (4, 14)]:
            view.page = page
            view.refresh()
            select = view.surah_select
            self.assertEqual(len(select.options), expected)
        view.verse_range = (1, 5)
        view.refresh()
        self.assertFalse(view.make.disabled)

    async def test_surah_and_reciter_callbacks_ack_and_rebuild(self):
        view = vm.VideoMaker(123)
        view.verse_range = (1, 2)
        interaction = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock())
        self.assertIsInstance(view, discord.ui.LayoutView)
        self.assertEqual(len(view.to_components()), 1)
        self.assertEqual(sum(item.get('type') == 14 for item in view.to_components()[0]['components']), 1)
        self.assertEqual(view.surah_select.placeholder, 'Select surah (1–25)')
        surah = view.surah_select
        surah._values = ['2']
        await surah.callback(interaction)
        self.assertIsNone(surah.view)  # refresh detached the old component
        self.assertEqual(view.surah, 2)
        self.assertIsNone(view.verse_range)
        interaction.response.defer.assert_awaited_once()
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)
        reciter = view.reciter_select
        reciter._values = ['husary']
        interaction.response.defer.reset_mock()
        await reciter.callback(interaction)
        self.assertIsNone(reciter.view)
        self.assertEqual(view.reciter, 'husary')
        interaction.response.defer.assert_awaited_once()
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)

    async def test_other_user_cannot_control(self):
        view = vm.VideoMaker(123)
        interaction = SimpleNamespace(user=SimpleNamespace(id=456), response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await view.interaction_check(interaction))
        interaction.response.send_message.assert_awaited_once()

    async def test_make_uses_five_verses_and_sends_mp4(self):
        view = vm.VideoMaker(123)
        view.surah = 2
        view.verse_range = (6, 10)
        view.refresh()
        interaction = SimpleNamespace(guild=SimpleNamespace(filesize_limit=10_000_000),
            response=SimpleNamespace(edit_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()), message=SimpleNamespace(edit=AsyncMock()))
        with patch.object(vm.noor, 'render', return_value=b'fake mp4') as render:
            await view.make.callback(interaction)
        self.assertEqual(render.call_args.kwargs['verses'], '2:6,2:7,2:8,2:9,2:10')
        self.assertEqual(render.call_args.kwargs['preset'], 'shorts')
        self.assertEqual((render.call_args.kwargs['width'], render.call_args.kwargs['height']), (720, 1280))
        self.assertEqual(interaction.followup.send.await_count, 2)
        self.assertFalse(vm._render_lock.locked())
        self.assertFalse(view.busy)

    async def test_failed_render_releases_lock(self):
        view = vm.VideoMaker(123)
        view.verse_range = (1, 1)
        view.refresh()
        interaction = SimpleNamespace(guild=None, response=SimpleNamespace(edit_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()), message=SimpleNamespace(edit=AsyncMock()))
        with patch.object(vm.noor, 'render', side_effect=RuntimeError('offline')):
            await view.make.callback(interaction)
        self.assertFalse(vm._render_lock.locked())
        self.assertFalse(view.busy)
        self.assertEqual(interaction.followup.send.await_count, 2)
