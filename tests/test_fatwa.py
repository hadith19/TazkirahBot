import json
import unittest
from types import SimpleNamespace

import discord
from unittest.mock import AsyncMock, patch

from fatwa import FatwaView, query_variants, score_result, search_fatawa
from ui_helpers import FEEDBACK_NOTE


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def read(self, *args):
        return json.dumps(self.payload).encode()


def row(id, title, text):
    return {
        'id': id,
        'path': f'/en/fatwa/{id}/example',
        'title': title,
        'fatwa': text,
        'scholar': 'Scholar',
    }


class FatwaTests(unittest.TestCase):
    def test_query_reformulation(self):
        self.assertIn('meaning of islam', query_variants('what is islam?'))

    def test_natural_question_rewrites_and_synonyms(self):
        variants = query_variants('if I do wudu wrong')
        self.assertIn('wudu invalid', variants)
        self.assertIn('wudu limbs', variants)
        self.assertIn('missed washing wudu limb', variants)
        self.assertIn('wudu invalid', query_variants('what if I do ablution incorrectly'))
        self.assertIn('mistake in prayer', query_variants('wrong way to pray'))
        self.assertIn('errors in prayer', query_variants('wrong way to pray'))

    def test_mistake_related_titles_rank_above_unrelated_wudu(self):
        query = 'if I do wudu wrong'
        relevant = {'title': 'Does omitting the basmalah in wudu invalidate it?', 'text': 'Question: wudu'}
        incidental = {'title': 'Renewing wudu after trimming nails', 'text': 'Question: wudu'}
        unrelated = {'title': 'A mistake while fasting', 'text': 'Question: fasting'}
        self.assertGreater(score_result(relevant, query), score_result(incidental, query))
        self.assertEqual(score_result(unrelated, query), 0)

    def test_definition_preferred(self):
        relevant = {'title': 'The Meaning of Islam', 'text': 'Question: What is Islam?'}
        tangential = {'title': 'What is your response to those who have entered Islam?', 'text': 'Question: groups'}
        self.assertGreater(score_result(relevant, 'what is islam'), score_result(tangential, 'what is islam'))

    def test_deduplicate_across_variants(self):
        data = {'results': [row(1, 'The Meaning of Islam', 'The answer is Islam.'),
                            row(1, 'The Meaning of Islam', 'The answer is Islam.'),
                            row(2, 'Another meaning of Islam', 'The answer is Islam.'),
                            row(3, 'Islam explained', 'Different answer.')]}
        with patch('fatwa.urllib.request.urlopen', side_effect=lambda *a, **k: Response(data)):
            result = search_fatawa('what is islam')
        self.assertEqual([r['id'] for r in result], ['1', '3'])

    def test_definition_search_prefers_a_direct_meaning_over_incidental_topic_match(self):
        direct = row(20, 'The Meaning of Islam',
                     'Question: What is the meaning of Islam? The answer: Islam is submission to Allah.')
        incidental = row(21, 'Islam.',
                         'The answer: A discussion of whether a disbeliever is obligated to fast.')
        payload = {'results': [incidental, direct]}
        with patch('fatwa.urllib.request.urlopen', side_effect=lambda *a, **k: Response(payload)):
            results = search_fatawa('what is islam')
        self.assertEqual(results[0]['id'], '20')

    def test_broad_fallback_retrieves_and_reranks_relevant_results(self):
        relevant = row(10, 'A mistake during prayer invalidates it',
                      'Question: A mistake during prayer. The answer: Details about the ruling.')
        incidental = row(11, 'A talk about prayer and other matters',
                         'Question: A general reminder. The answer: Prayer is important.')
        modes = []

        def fake_search(request, timeout=8):
            params = dict(item.split('=', 1) for item in request.full_url.split('?', 1)[1].split('&'))
            mode = params['mode']
            modes.append(mode)
            payload = {'results': [] if mode == 'advanced' else [incidental, relevant]}
            return Response(payload)

        with patch('fatwa.urllib.request.urlopen', side_effect=fake_search):
            result = search_fatawa('wrong way to pray')
        self.assertIn('advanced', modes)
        self.assertIn('basic', modes)
        self.assertTrue(result)
        self.assertEqual(result[0]['id'], '10')


class FatwaViewTests(unittest.IsolatedAsyncioTestCase):
    async def test_result_card_and_pagination(self):
        result = {
            'id': '1',
            'path': '/en/fatwa/1/conditions-islam',
            'title': 'The Conditions of Islam',
            'text': 'Answer text. ' * 600,
            'scholar': 'Scholar',
            'url': 'https://al-fatawa.com/en/fatwa/1/conditions-islam',
        }
        view = FatwaView([result], owner_id=42)
        self.assertIsInstance(view, discord.ui.LayoutView)
        payload = view.to_components()
        self.assertEqual(len(payload), 2)
        self.assertEqual(payload[0]['type'], 17)
        children = payload[0]['components']
        select_row = next(item for item in children if item.get('type') == 1
                          and item['components'][0].get('type') == 3)
        self.assertEqual(select_row['components'][0]['placeholder'], 'Choose a related fatwa')
        self.assertGreater(children.index(select_row), next(i for i, item in enumerate(children)
                                                            if item.get('type') == 14))
        self.assertTrue(any(item.get('type') == 14 and item.get('divider') for item in children))
        self.assertTrue(any(component.get('type') == 2
                            for component in payload[1].get('components', [])))
        self.assertIn('The Conditions of Islam', view.heading_display.content)
        self.assertIn(result['url'], view.source_display.content)
        self.assertIn('Scholar', view.source_display.content)
        self.assertIn(FEEDBACK_NOTE, view.footer_display.content)
        self.assertFalse(view.next_page.disabled)

        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_page.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertFalse(view.next_page.disabled)
        self.assertIn('Part 2/3', view.footer_display.content)
        self.assertIs(kwargs['view'], view)

        await view.next_page.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertTrue(view.next_page.disabled)
        self.assertIn('Part 3/3', view.footer_display.content)


if __name__ == '__main__':
    unittest.main()
