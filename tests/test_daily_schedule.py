import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from daily_schedule import parse_time, parse_input, due

class ScheduleTests(unittest.TestCase):
    def test_time_validation(self):
        self.assertEqual(parse_time('8:05'), '08:05')
        for text in ('24:00', '12:60', '8', '12:3', 'abc', '-1:00'):
            with self.assertRaises(ValueError): parse_time(text)

    def test_input(self):
        self.assertEqual(parse_input('<#123> 13:30'), (123, '13:30', False))
        self.assertEqual(parse_input('time 09:05'), (None, '09:05', False))
        self.assertEqual(parse_input('off'), (None, None, True))
        with self.assertRaises(ValueError): parse_input('off 13:30')

    def test_due_and_restart_catchup(self):
        now = datetime(2026, 1, 3, 13, 45, tzinfo=timezone.utc)
        self.assertTrue(due(now, '13:30', None))
        self.assertTrue(due(now, '13:30', '2026-01-02'))
        self.assertFalse(due(now, '13:30', '2026-01-03'))
        self.assertFalse(due(now, '14:00', None))

    def test_db_persists_across_processes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'data', 'reminders.db')
            env = dict(os.environ, DB_PATH=path)
            subprocess.run([sys.executable, '-c', 'import main; main.db_cfg_set("daily_channel:1", "987"); main.db_cfg_set("daily_channel_time:1", "07:45")'], env=env, check=True)
            output = subprocess.check_output([sys.executable, '-c', 'import main; print(main.db_cfg_get("daily_channel:1"), main.db_cfg_get("daily_channel_time:1"))'], env=env, text=True)
            self.assertEqual(output.strip(), '987 07:45')

class DailyCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import main
        from commands import setup_commands
        from reminder import setup_reminder
        self.main = main
        self.dir = tempfile.TemporaryDirectory()
        self.old_db = main.DB
        main.DB = os.path.join(self.dir.name, 'test.db')
        with sqlite3.connect(main.DB) as c: c.execute('CREATE TABLE config(key TEXT PRIMARY KEY, value TEXT)')
        self.bot = main.TazkirahBot()
        await self.bot.__aenter__()
        setup_reminder(self.bot); setup_commands(self.bot)

    async def asyncTearDown(self):
        await self.bot.__aexit__(None, None, None)
        self.main.DB = self.old_db
        self.dir.cleanup()

    async def test_server_isolation_and_admin(self):
        import discord
        channel = MagicMock(spec=discord.TextChannel)
        ctx = MagicMock(); ctx.guild.id = 1
        ctx.author.guild_permissions.administrator = True
        ctx.guild.get_channel.return_value = channel
        ctx.send = AsyncMock()
        command = self.bot.get_command('dailychannel')
        await command.callback(ctx, q='<#123> 14:30')
        self.assertEqual(self.main.db_cfg_get('daily_channel:1'), '123')
        self.assertEqual(self.main.db_cfg_get('daily_channel_time:1'), '14:30')
        ctx.guild.id = 2
        await command.callback(ctx, q='<#456> 09:10')
        self.assertEqual(self.main.db_cfg_get('daily_channel:1'), '123')
        self.assertEqual(self.main.db_cfg_get('daily_channel_time:2'), '09:10')
        ctx.author.guild_permissions.administrator = False
        await command.callback(ctx, q='off')
        self.assertEqual(self.main.db_cfg_get('daily_channel:2'), '456')

    async def test_invalid_channel_does_not_change_time(self):
        ctx = MagicMock(); ctx.guild.id = 10
        ctx.author.guild_permissions.administrator = True
        ctx.guild.get_channel.return_value = None
        ctx.send = AsyncMock()
        await self.bot.get_command('dailychannel').callback(ctx, q='<#321> 12:30')
        self.assertIsNone(self.main.db_cfg_get('daily_channel_time:10'))

    async def test_slash_admin_checked_at_runtime(self):
        i = MagicMock(); i.guild = MagicMock()
        i.user.guild_permissions.administrator = False
        i.response.send_message = AsyncMock()
        command = self.bot.tree.get_command('quranchannel')
        await command.callback(i, channel='off', time=None)
        self.assertTrue(i.response.send_message.await_args.kwargs['ephemeral'])
