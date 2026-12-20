import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import discord
import quiz

BANKS = {'en': {'name': 'English', 'categories': [('fiqh', 'Fiqh'), ('history', 'History')]},
         'ar': {'name': 'Arabic', 'categories': [('fiqh', 'Fiqh')]}}

def questions(n, label='Q'):
    return [{'q': f'{label}{i}', 'choices': ['right', 'wrong', 'other'], 'answer': 0,
             'source': 'Quran 1:1', 'level': 1} for i in range(n)]


def response(path):
    bank, category, level = path.strip('/').removesuffix('.json').split('/')
    return {'bank': bank, 'category': category, 'level': level, 'questions': questions(20, category)}


class DataTests(unittest.TestCase):
    def test_multicategory_uses_selected_filters_and_deduplicates(self):
        with patch.object(quiz, '_get_json', side_effect=response) as get:
            result = quiz.fetch_questions('en', ['fiqh', 'history'], '2', ['fiqh', 'history', 'hadith'], 25)
        self.assertEqual(len(result), 25)
        self.assertEqual({x.args[0] for x in get.call_args_list}, {'/en/fiqh/2.json', '/en/history/2.json'})
        self.assertTrue(all(q['q'].startswith(('fiqh', 'history')) for q in result))
        self.assertEqual(len({q['q'] for q in result}), 25)

    def test_all_categories_fetches_once_and_shuffle(self):
        with patch.object(quiz, '_get_json', side_effect=response) as get, patch.object(quiz.random, 'shuffle') as shuffle:
            self.assertEqual(len(quiz.fetch_questions('ar', ['fiqh'], 'all', ['fiqh'], 10)), 10)
        get.assert_called_once_with('/ar/all/all.json')
        shuffle.assert_called_once()

    def test_invalid_and_insufficient(self):
        with self.assertRaises(ValueError):
            quiz.fetch_questions('en', ['../x'], 'all', ['fiqh'], 10)
        with patch.object(quiz, '_get_json', side_effect=response):
            with self.assertRaisesRegex(ValueError, 'Only 20'):
                quiz.fetch_questions('en', ['fiqh'], '1', ['fiqh'], 25)
        self.assertFalse(quiz.valid_question({'q': 'X', 'choices': ['a', 'b'], 'answer': True}))


class ViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_setup_categories_multiselect_and_language_reset(self):
        setup = quiz.QuizSetup(42, BANKS)
        self.assertIsInstance(setup, discord.ui.LayoutView)
        payload = setup.to_components()
        self.assertEqual(len(payload), 2)
        self.assertEqual(payload[0]['type'], 17)
        selects = [child for row in payload[0]['components'] if row.get('type') == 1
                   for child in row.get('components', []) if child.get('type') == 3]
        self.assertEqual([item['placeholder'] for item in selects],
                         ['Language', 'Categories', 'Difficulty', 'Number of questions'])
        self.assertEqual(sum(item.get('type') == 14 for item in payload[0]['components']), 1)
        self.assertTrue(any(item.get('type') == 14 and item.get('divider')
                            for item in payload[0]['components']))
        self.assertTrue(any(component.get('type') == 2
                            for component in payload[1].get('components', [])))
        select = setup.selects['categories']
        self.assertEqual((select.min_values, select.max_values), (1, 3))
        self.assertEqual(select.options[0].label, 'All categories')
        self.assertEqual(select.options[0].value, '__all__')
        self.assertTrue(select.options[0].default)
        self.assertTrue(all(not option.default for option in select.options[1:]))
        select._values = ['history']
        i = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock()), edit_original_response=AsyncMock())
        await select.callback(i)
        self.assertEqual(setup.categories, ['history'])
        self.assertIsNone(select.view)
        i.response.defer.assert_awaited_once()

        all_select = setup.selects['categories']
        all_select._values = ['__all__']
        await all_select.callback(i)
        self.assertEqual(setup.categories, ['fiqh', 'history'])
        self.assertIn('**Topics:** All categories', setup.summary_display.content)
        language = setup.selects['language']
        language._values = ['ar']
        await language.callback(i)
        self.assertEqual(setup.categories, ['fiqh'])

    async def test_wrong_answer_source_and_completion(self):
        game = quiz.QuizGame(42, questions(1))
        i = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock(), send_message=AsyncMock()))
        self.assertIsInstance(game, discord.ui.LayoutView)
        self.assertEqual(len(game.to_components()), 2)
        button = next(c for c in game.answer_buttons if c.index == 1)
        await button.callback(i)
        self.assertTrue(game.answered)
        self.assertEqual(game.score, 0)
        self.assertIn('Quran 1:1', game.body_display.content)
        self.assertIn('answer is **A**', game.body_display.content)
        self.assertFalse(game.next_question.disabled)
        await game.next_question.callback(i)
        self.assertTrue(game.finished)
        self.assertIn('0 / 1', game.body_display.content)

    async def test_owner_check_and_full_score(self):
        game = quiz.QuizGame(42, questions(1))
        i = SimpleNamespace(user=SimpleNamespace(id=10), response=SimpleNamespace(send_message=AsyncMock()))
        self.assertFalse(await game.interaction_check(i))
        i.response.send_message.assert_awaited_once()
        i.response.edit_message = AsyncMock()
        button = next(c for c in game.answer_buttons if c.index == 0)
        await button.callback(i)
        self.assertEqual(game.score, 1)
        self.assertIn('Correct!', game.body_display.content)

    async def test_start_loads_and_replaces_setup(self):
        setup = quiz.QuizSetup(42, BANKS)
        i = SimpleNamespace(response=SimpleNamespace(defer=AsyncMock(), send_message=AsyncMock()),
                            edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(quiz, 'fetch_questions', return_value=questions(10)) as fetch:
            await setup.start.callback(i)
        self.assertEqual(fetch.call_args.args, ('en', ('fiqh', 'history'), 'all', ('fiqh', 'history'), 10))
        self.assertIsInstance(i.edit_original_response.await_args.kwargs['view'], quiz.QuizGame)
        self.assertTrue(setup.is_finished())
