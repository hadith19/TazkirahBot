import unittest
from unittest.mock import AsyncMock, MagicMock
import main
from reminder import setup_reminder
from commands import setup_commands

class ServerCommandTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = main.TazkirahBot()
        await self.bot.__aenter__()
        setup_reminder(self.bot)
        setup_commands(self.bot)
        self.old_owner = main.OWNER_ID
        main.OWNER_ID = 42

    async def asyncTearDown(self):
        main.OWNER_ID = self.old_owner
        await self.bot.__aexit__(None, None, None)

    async def test_non_owner_denied(self):
        ctx = MagicMock()
        ctx.author.id = 99
        ctx.send = AsyncMock()
        ctx.author.create_dm = AsyncMock()
        await self.bot.get_command('servers').callback(ctx)
        ctx.author.create_dm.assert_not_awaited()
        self.assertIn('owner only', ctx.send.await_args.args[0])

    async def test_owner_receives_private_list_and_invite(self):
        channel = MagicMock()
        channel.permissions_for.return_value.view_channel = True
        channel.permissions_for.return_value.create_instant_invite = True
        channel.create_invite = AsyncMock(return_value=MagicMock(url='https://discord.gg/example'))
        guild = MagicMock()
        guild.name = 'Test Server'; guild.id = 123
        guild.text_channels = [channel]
        ctx = MagicMock()
        ctx.guild = guild
        ctx.author.id = 42
        ctx.send = AsyncMock()
        dm = MagicMock(); dm.send = AsyncMock()
        ctx.author.create_dm = AsyncMock(return_value=dm)
        self.bot._connection._guilds[123] = guild
        await self.bot.get_command('servers').callback(ctx)
        channel.create_invite.assert_awaited_once()
        self.assertEqual(channel.create_invite.await_args.kwargs['max_age'], 86400)
        result = dm.send.await_args.args[0]
        self.assertIn('Test Server', result)
        self.assertIn('https://discord.gg/example', result)
        self.assertNotIn('discord.gg', ctx.send.await_args.args[0])
