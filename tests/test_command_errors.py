import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import main
from ui_helpers import FEEDBACK_NOTE


class CommandErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_prefix_command_failures_are_logged_and_reported(self):
        bot = main.TazkirahBot()
        ctx = SimpleNamespace(
            command=SimpleNamespace(qualified_name='fatwa', name='fatwa'),
            send=AsyncMock(),
        )
        with patch.object(main.log, 'error'):
            await bot.on_command_error(ctx, RuntimeError('private traceback detail'))

        ctx.send.assert_awaited_once()
        message = ctx.send.await_args.args[0]
        self.assertIn('failed unexpectedly', message)
        self.assertIn(FEEDBACK_NOTE, message)
        self.assertNotIn('private traceback detail', message)

    async def test_slash_command_failures_are_reported_ephemerally(self):
        bot = main.TazkirahBot()
        response = SimpleNamespace(is_done=Mock(return_value=False), send_message=AsyncMock())
        interaction = SimpleNamespace(
            command=SimpleNamespace(qualified_name='fatwa'),
            response=response,
            followup=SimpleNamespace(send=AsyncMock()),
        )
        with patch.object(main.log, 'error'):
            await bot.on_app_command_error(interaction, RuntimeError('internal detail'))

        response.send_message.assert_awaited_once()
        message = response.send_message.await_args.args[0]
        self.assertIn('failed unexpectedly', message)
        self.assertIn(FEEDBACK_NOTE, message)
        self.assertNotIn('internal detail', message)
        self.assertTrue(response.send_message.await_args.kwargs['ephemeral'])
        self.assertIs(bot.tree.on_error.__self__, bot)

    async def test_slash_failure_after_defer_uses_followup(self):
        bot = main.TazkirahBot()
        response = SimpleNamespace(is_done=Mock(return_value=True), send_message=AsyncMock())
        followup = SimpleNamespace(send=AsyncMock())
        interaction = SimpleNamespace(command=None, response=response, followup=followup)
        with patch.object(main.log, 'error'):
            await bot.on_app_command_error(interaction, RuntimeError('internal detail'))
        response.send_message.assert_not_awaited()
        followup.send.assert_awaited_once()
        self.assertTrue(followup.send.await_args.kwargs['ephemeral'])


if __name__ == '__main__':
    unittest.main()
