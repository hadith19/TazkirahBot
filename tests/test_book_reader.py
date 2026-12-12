import asyncio
import unittest
from unittest.mock import patch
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

    def test_view_initializes(self):
        async def run():
            view = BookReader(1, [{'n': 1, 'title': 'Test'}], self.book)
            self.assertTrue(view.prev_page.disabled)
            self.assertFalse(view.next_page.disabled)
            self.assertEqual(str(view.embed().image.url), scan_url(self.file, 1))
        asyncio.run(run())

if __name__ == '__main__': unittest.main()
