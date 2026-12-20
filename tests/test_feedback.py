import asyncio
import os
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, MagicMock

import discord
import main
from feedback import (FeedbackView, WEEK, claim_review, cooldown_message,
                      release_review, review_available_at)
from commands import setup_commands
from reminder import setup_reminder

class FeedbackDatabaseTests(unittest.TestCase):
    def setUp(self):
        self.old_db = main.DB
        self.tmp = tempfile.TemporaryDirectory()
        main.DB = os.path.join(self.tmp.name, 'bot.db')
        with sqlite3.connect(main.DB) as c:
            c.execute('CREATE TABLE feedback_cooldowns(user_id INTEGER PRIMARY KEY, sent_at INTEGER NOT NULL)')
            c.execute('CREATE TABLE feedback_reviews(user_id INTEGER NOT NULL, submitted_at INTEGER NOT NULL, stars INTEGER NOT NULL, PRIMARY KEY(user_id, submitted_at))')
    def tearDown(self):
        main.DB = self.old_db
        self.tmp.cleanup()
    def test_weekly_limit_and_restart(self):
        self.assertEqual(claim_review(1, 1000), (True, 1000))
        self.assertEqual(claim_review(1, 1001), (False, 1000 + WEEK))
        self.assertEqual(claim_review(2, 1001), (True, 1001))
        self.assertEqual(claim_review(1, 1000 + WEEK), (True, 1000 + WEEK))
    def test_release_only_matching_claim(self):
        claim_review(1, 1000)
        release_review(1, 999)
        self.assertFalse(claim_review(1, 1001)[0])
        release_review(1, 1000)
        self.assertTrue(claim_review(1, 1001)[0])
    def test_atomic_duplicate_submission(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: claim_review(1, 1000), range(2)))
        self.assertEqual(sum(1 for ok, _ in results if ok), 1)
    def test_review_available_at(self):
        self.assertIsNone(review_available_at(1, now=1000))
        claim_review(1, 1000)
        self.assertEqual(review_available_at(1, now=1001), 1000 + WEEK)
        self.assertIsNone(review_available_at(1, now=1000 + WEEK))
    def test_cooldown_message_has_human_duration_and_exact_times(self):
        now = 1000
        next_time = now + 2 * 86400 + 3 * 3600 + 5 * 60
        message = cooldown_message(next_time, now=now)
        self.assertIn('2 days, 3 hours', message)
        self.assertIn(f'<t:{next_time}:R>', message)
        self.assertIn(f'<t:{next_time}:F>', message)

class FeedbackUITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.old_db = main.DB
        self.old_owner = main.OWNER_ID
        self.tmp = tempfile.TemporaryDirectory()
        main.DB = os.path.join(self.tmp.name, 'bot.db'); main.OWNER_ID = 42
        with sqlite3.connect(main.DB) as c:
            c.execute('CREATE TABLE feedback_cooldowns(user_id INTEGER PRIMARY KEY, sent_at INTEGER NOT NULL)')
            c.execute('CREATE TABLE feedback_reviews(user_id INTEGER NOT NULL, submitted_at INTEGER NOT NULL, stars INTEGER NOT NULL, PRIMARY KEY(user_id, submitted_at))')
        self.bot = main.TazkirahBot()
        await self.bot.__aenter__()
        setup_reminder(self.bot); setup_commands(self.bot)
    async def asyncTearDown(self):
        await self.bot.__aexit__(None, None, None)
        main.DB = self.old_db; main.OWNER_ID = self.old_owner
        self.tmp.cleanup()
    def interaction(self):
        i = MagicMock()
        i.user.id = 123
        i.response.defer = AsyncMock()
        i.response.send_message = AsyncMock()
        i.followup.send = AsyncMock()
        i.message.edit = AsyncMock()
        i.client.get_user.return_value.send = AsyncMock()
        return i
    async def test_panel_keeps_rating_buttons_below_the_card(self):
        v = FeedbackView(123)
        self.assertIsInstance(v, discord.ui.LayoutView)
        payload = v.to_components()
        self.assertEqual(len(payload), 3)
        self.assertEqual(payload[0]['type'], 17)
        children = payload[0]['components']
        self.assertEqual(sum(item.get('type') == 14 for item in children), 2)
        self.assertTrue(any(item.get('type') == 14 and item.get('divider') for item in children))
        self.assertFalse(any(component.get('type') == 2
                             for row in children if row.get('type') == 1
                             for component in row.get('components', [])))
        rows = [item for item in payload[1:] if item.get('type') == 1]
        self.assertEqual([len(row['components']) for row in rows], [5, 2])
        self.assertEqual(len(v.rating_buttons) + 2, 7)
    async def test_submit_delivers_and_cooldown(self):
        view = FeedbackView(123); view.rating = 5; view.note = 'Very helpful'
        i = self.interaction()
        await view.send_review.callback(i)
        owner_send = i.client.get_user.return_value.send
        owner_send.assert_awaited_once()
        emb = owner_send.await_args.kwargs['embed']
        self.assertEqual(emb.description, 'Very helpful')
        self.assertTrue(any('123' in f.value for f in emb.fields))
        self.assertFalse(claim_review(123)[0])
        self.assertEqual(main.db_feedback_stats(), (1, 5.0))
        self.assertTrue(all(b.disabled for b in view.rating_buttons + [view.write_note, view.send_review]))
    async def test_failed_owner_delivery_releases_cooldown(self):
        view = FeedbackView(123); view.rating = 2; view.note = 'Needs fixing'
        i = self.interaction()
        i.client.get_user.return_value.send.side_effect = RuntimeError('DM failed')
        with self.assertLogs('TazkirahBot', level='ERROR'):
            await view.send_review.callback(i)
        self.assertTrue(claim_review(123)[0])
        self.assertEqual(main.db_feedback_stats(), (0, None))
    async def test_feedback_command_sends_v2_review_card_without_embed(self):
        ctx = MagicMock(); ctx.author.id = 123; ctx.send = AsyncMock()
        await self.bot.get_command('feedback').callback(ctx, text='')
        kwargs = ctx.send.await_args.kwargs
        self.assertIsInstance(kwargs['view'], discord.ui.LayoutView)
        self.assertNotIn('embed', kwargs)
        self.assertEqual(kwargs['view'].to_components()[0]['type'], 17)

    async def test_feedback_command_shows_review_cooldown_and_next_time(self):
        now = int(time.time())
        remaining = 2 * 86400 + 3 * 3600 + 5 * 60
        claim_review(123, now - (WEEK - remaining))
        ctx = MagicMock(); ctx.author.id = 123; ctx.send = AsyncMock()
        await self.bot.get_command('feedback').callback(ctx, text='')
        kwargs = ctx.send.await_args.kwargs
        embed = kwargs['embed']
        self.assertEqual(embed.title, 'Review cooldown')
        self.assertIn('2 days, 3 hours', embed.description)
        self.assertIn(f'<t:{now + remaining}:R>', embed.description)
        self.assertIn(f'<t:{now + remaining}:F>', embed.description)
        self.assertNotIn('view', kwargs)

    async def test_non_owner_cannot_reply(self):
        ctx = MagicMock(); ctx.author.id = 99; ctx.send = AsyncMock()
        await self.bot.get_command('feedback').callback(ctx, text='owner 123 Hello')
        self.assertIn('Only the bot owner', ctx.send.await_args.args[0])
    async def test_owner_reply(self):
        ctx = MagicMock(); ctx.author.id = 42; ctx.send = AsyncMock()
        user = MagicMock(); user.send = AsyncMock()
        with unittest.mock.patch.object(self.bot, 'get_user', return_value=user):
            await self.bot.get_command('feedback').callback(ctx, text='owner 123 Thank you')
        user.send.assert_awaited_once()
        self.assertEqual(user.send.await_args.kwargs['embed'].description, 'Thank you')
