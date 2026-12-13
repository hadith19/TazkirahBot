import asyncio
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import main
import reminder
from feedback import record_rating

class StatsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = main.DB
        main.DB = os.path.join(self.tmp.name, 'bot.db')
        with sqlite3.connect(main.DB) as c:
            c.execute('CREATE TABLE metrics(key TEXT PRIMARY KEY, value INTEGER NOT NULL)')
            c.execute('CREATE TABLE feedback_reviews(user_id INTEGER NOT NULL, submitted_at INTEGER NOT NULL, stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5), PRIMARY KEY(user_id, submitted_at))')
    def tearDown(self):
        main.DB = self.old_db
        self.tmp.cleanup()
    def test_average_and_review_counts(self):
        self.assertEqual(main.db_feedback_stats(), (0, None))
        record_rating(1, 100, 5)
        record_rating(2, 101, 4)
        record_rating(1, 100, 5)  # duplicate is ignored
        self.assertEqual(main.db_feedback_stats(), (2, 4.5))
        record_rating(1, 100 + 604800, 3)  # a later weekly review counts as a review
        self.assertEqual(main.db_feedback_stats(), (3, 4.0))
    def test_video_counter_atomic_and_not_capped(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: main.db_video_sent(), range(80)))
        self.assertEqual(main.db_cnt(), 80)
    def test_restart_and_legacy_baseline(self):
        path = os.path.join(self.tmp.name, 'existing.db')
        with sqlite3.connect(path) as c:
            c.execute('CREATE TABLE sent(vid TEXT PRIMARY KEY, title TEXT, url TEXT, channel TEXT, sent TEXT)')
            c.executemany('INSERT INTO sent VALUES(?, ?, ?, ?, ?)', [(str(n), '', '', '', '') for n in range(3)])
        env = dict(os.environ, DB_PATH=path)
        program = 'import main; from feedback import record_rating; main.db_video_sent(); record_rating(1,100,5); record_rating(2,100,4); print(main.db_cnt(),main.db_feedback_stats())'
        out = subprocess.check_output([sys.executable, '-c', program], env=env, text=True)
        self.assertEqual(out.strip(), '4 (2, 4.5)')
        out2 = subprocess.check_output([sys.executable, '-c', 'import main; print(main.db_cnt(), main.db_feedback_stats())'], env=env, text=True)
        self.assertEqual(out2.strip(), '4 (2, 4.5)')

class ReminderCountTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_db = main.DB
        main.DB = os.path.join(self.tmp.name, 'db')
        with sqlite3.connect(main.DB) as c:
            c.execute('CREATE TABLE metrics(key TEXT PRIMARY KEY, value INTEGER NOT NULL)')
        self.video = {'vid':'abc123', 'title':'Test', 'channel':'test', 'url':'https://youtube.com/shorts/abc123'}
        self.target = MagicMock(); self.target.reply = AsyncMock(); self.target.send = AsyncMock()
    async def asyncTearDown(self):
        main.DB = self.old_db; self.tmp.cleanup()
    async def test_fallback_counted_after_successful_url(self):
        with patch.object(reminder, 'fetch_video', new=AsyncMock(return_value=self.video)), patch.object(reminder, 'yt_dl', return_value=None):
            await reminder.do_reminder(self.target, True)
        self.assertEqual(main.db_cnt(), 1)
        self.assertIn('koutube.com', self.target.reply.await_args.kwargs['content'])
    async def test_failed_fallback_not_counted(self):
        self.target.reply.side_effect = RuntimeError('failed send')
        with patch.object(reminder, 'fetch_video', new=AsyncMock(return_value=self.video)), patch.object(reminder, 'yt_dl', return_value=None):
            with self.assertRaises(RuntimeError): await reminder.do_reminder(self.target, True)
        self.assertEqual(main.db_cnt(), 0)
    async def test_uploaded_video_counted_once(self):
        path = os.path.join(self.tmp.name, 'video.mp4')
        with open(path, 'wb') as f: f.write(b'x' * 1000)
        with patch.object(reminder, 'fetch_video', new=AsyncMock(return_value=self.video)), patch.object(reminder, 'yt_dl', return_value=path):
            await reminder.do_reminder(self.target, True)
        self.assertEqual(main.db_cnt(), 1)
        self.assertEqual(self.target.reply.await_count, 1)
        self.target.send.assert_not_awaited()
