import json
import unittest
from types import SimpleNamespace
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
        self.assertIn('wudu validity', variants)
        self.assertIn('wudu invalid', variants)
        self.assertIn('wudu limbs', variants)
        self.assertIn('wudu validity', query_variants('what if I do ablution incorrectly'))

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
        first = view.embed()
        self.assertIn('The Conditions of Islam', first.title)
        self.assertEqual(first.url, result['url'])
        self.assertIn('Scholar', first.fields[0].value)
        self.assertIn(FEEDBACK_NOTE, first.footer.text)
        self.assertFalse(view.next_page.disabled)

        interaction = SimpleNamespace(response=SimpleNamespace(edit_message=AsyncMock()))
        await view.next_page.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertFalse(view.next_page.disabled)
        self.assertIn('Part 2/3', kwargs['embed'].footer.text)
        self.assertIs(kwargs['view'], view)

        await view.next_page.callback(interaction)
        kwargs = interaction.response.edit_message.await_args.kwargs
        self.assertTrue(view.next_page.disabled)
        self.assertIn('Part 3/3', kwargs['embed'].footer.text)


if __name__ == '__main__':
    unittest.main()
