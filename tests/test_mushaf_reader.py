import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from mushaf_reader import MushafReader, allowed_url, fetch_page, load_editions

class MushafTests(unittest.TestCase):
    def setUp(self):
        self.editions = [{'id': 'madani-classic', 'name': 'Madani Classic', 'pages': 604},
                         {'id': 'indopak', 'name': 'IndoPak', 'pages': 610}]
    def test_url_validation(self):
        self.assertTrue(allowed_url('https://noor-quran-p3.surge.sh/pages/indopak/001.webp'))
        for url in ['http://noor-quran-p3.surge.sh/test', 'https://noor-quran-p3.surge.sh.evil.test/x',
                    'https://attacker@noor-quran-p3.surge.sh/x', 'https://127.0.0.1/x']:
            self.assertFalse(allowed_url(url))
    def test_page_bounds(self):
        for page in (0, 605):
            with self.assertRaises(ValueError): fetch_page(self.editions[0], page)
    def test_list_validation(self):
        with patch('mushaf_reader.get_json', return_value={'editions': self.editions + [{'id':'../../x', 'name':'bad', 'pages':1}]}):
            self.assertEqual(load_editions(), self.editions)
    def test_load_before_edit_and_failure_preserves_page(self):
        async def run():
            reader = MushafReader(10, self.editions)
            i = MagicMock(); i.response.defer = AsyncMock(); i.edit_original_response = AsyncMock(); i.followup.send = AsyncMock()
            with patch('mushaf_reader.fetch_page', return_value=b'RIFF1234WEBP'):
                await reader.change_page(i, page=35)
            self.assertEqual(reader.page, 35)
            self.assertIs(i.edit_original_response.await_args.kwargs['view'], reader)
            self.assertEqual(reader.media_gallery.items[0].media.url, 'attachment://mushaf.webp')
            j = MagicMock(); j.response.defer = AsyncMock(); j.edit_original_response = AsyncMock(); j.followup.send = AsyncMock()
            with patch('mushaf_reader.fetch_page', side_effect=OSError('offline')), self.assertLogs('TazkirahBot', level='ERROR'):
                await reader.change_page(j, page=36)
            self.assertEqual(reader.page, 35)
            j.edit_original_response.assert_not_awaited()
            j.followup.send.assert_awaited_once()
        asyncio.run(run())
    def test_edition_select_resets_page(self):
        async def run():
            reader = MushafReader(10, self.editions); reader.page = 99
            i = MagicMock(); i.response.defer = AsyncMock(); i.edit_original_response = AsyncMock(); i.followup.send = AsyncMock()
            with patch('mushaf_reader.fetch_page', return_value=b'RIFF1234WEBP') as fetch:
                await reader.change_page(i, edition_id='indopak')
            self.assertEqual((reader.edition['id'],reader.page),('indopak',1))
            fetch.assert_called_once_with(self.editions[1], 1)
            self.assertTrue(reader.prev_page_button.disabled)
            payload = reader.to_components()
            self.assertEqual(len(payload), 1)
            self.assertEqual(payload[0]['type'], 17)
            self.assertTrue(any(row.get('type') == 1 and row['components'][0].get('type') == 3
                                and row['components'][0].get('placeholder') == 'Choose a Mushaf edition'
                                for row in payload[0]['components']))
            self.assertEqual(sum(item.get('type') == 14 for item in payload[0]['components']), 2)
        asyncio.run(run())

if __name__ == '__main__': unittest.main()
