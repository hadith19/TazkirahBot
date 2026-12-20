import asyncio
import unittest
from unittest.mock import patch, AsyncMock, MagicMock
import discord
from book_reader import BookReader, load_book, scan_url

class BookTests(unittest.TestCase):
    def setUp(self):
        self.file = {'name': 'Edition', 'pages': 12, 'pageBase': 'https://kuc-books-1.surge.sh/example'}
        self.book = {'n': 1, 'title': 'Test', 'files': [self.file]}

    def test_page_url_and_bounds(self):
        self.assertEqual(scan_url(self.file, 4), 'https://kuc-books-1.surge.sh/example/004.jpg')
        for n in (0, 13):
            with self.assertRaises(ValueError): scan_url(self.file, n)

    def test_reject_untrusted_image_hosts(self):
        data = {'files': [dict(self.file, pageBase='https://example.com/test')]}
        with patch('book_reader.get_json', return_value=data):
            with self.assertRaises(ValueError): load_book(1)

    def test_page_loads_before_message_changes(self):
        async def run():
            view = BookReader(1, [{'n': 1, 'title': 'Test'}], self.book)
            interaction = MagicMock()
            interaction.response.defer = AsyncMock()
            interaction.edit_original_response = AsyncMock()
            interaction.followup.send = AsyncMock()
            with patch('book_reader.fetch_scan', return_value=b'\xff\xd8\xfftest'):
                await view.change_page(interaction, page=4)
            self.assertEqual(view.page, 4)
            interaction.response.defer.assert_awaited_once()
            kwargs = interaction.edit_original_response.await_args.kwargs
            self.assertIs(kwargs['view'], view)
            self.assertEqual(view.media_gallery.items[0].media.url, 'attachment://page.jpg')
            self.assertEqual(len(kwargs['attachments']), 1)
        asyncio.run(run())

    def test_failed_load_keeps_original_page(self):
        async def run():
            view = BookReader(1, [{'n': 1, 'title': 'Test'}], self.book)
            interaction = MagicMock()
            interaction.response.defer = AsyncMock()
            interaction.edit_original_response = AsyncMock()
            interaction.followup.send = AsyncMock()
            with patch('book_reader.fetch_scan', side_effect=OSError('offline')):
                await view.change_page(interaction, page=4)
            self.assertEqual(view.page, 1)
            interaction.edit_original_response.assert_not_awaited()
            interaction.followup.send.assert_awaited_once()
        asyncio.run(run())

    def test_view_initializes(self):
        async def run():
            view = BookReader(1, [{'n': 1, 'title': 'Test'}], self.book)
            self.assertIsInstance(view, discord.ui.LayoutView)
            self.assertTrue(view.prev_page_button.disabled)
            self.assertFalse(view.next_page_button.disabled)
            self.assertEqual(view.media_gallery.items[0].media.url, 'attachment://page.jpg')
            payload = view.to_components()
            self.assertEqual(len(payload), 2)
            self.assertEqual(payload[0]['type'], 17)
            children = payload[0]['components']
            nested_selects = [child for row in children if row.get('type') == 1
                              for child in row.get('components', []) if child.get('type') == 3]
            self.assertEqual([item['placeholder'] for item in nested_selects],
                             ['Choose a book', 'Choose an edition or explanation'])
            self.assertEqual(sum(item.get('type') == 14 for item in children), 2)
            self.assertTrue(any(item.get('type') == 14 and item.get('divider') for item in children))
            self.assertFalse(any(component.get('type') == 2
                                 for row in children if row.get('type') == 1
                                 for component in row.get('components', [])))
            self.assertTrue(any(component.get('type') == 2
                                for component in payload[1].get('components', [])))
        asyncio.run(run())

if __name__ == '__main__': unittest.main()
