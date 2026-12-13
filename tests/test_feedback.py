import asyncio
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock, MagicMock

import discord
import main
from feedback import FeedbackView, WEEK, claim_review, release_review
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
    async def test_panel_has_seven_buttons(self):
        v = FeedbackView(123)
        self.assertEqual(len(v.children), 7)
        self.assertEqual(len([b for b in v.children if b.row == 0]), 5)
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
        self.assertTrue(all(b.disabled for b in view.children))
    async def test_failed_owner_delivery_releases_cooldown(self):
        view = FeedbackView(123); view.rating = 2; view.note = 'Needs fixing'
        i = self.interaction()
        i.client.get_user.return_value.send.side_effect = RuntimeError('DM failed')
        with self.assertLogs('TazkirahBot', level='ERROR'):
            await view.send_review.callback(i)
        self.assertTrue(claim_review(123)[0])
        self.assertEqual(main.db_feedback_stats(), (0, None))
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
