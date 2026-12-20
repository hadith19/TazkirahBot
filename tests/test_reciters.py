import unittest

import commands
import main
import quran_video


class ReciterRegistryTests(unittest.TestCase):
    def test_muhammad_ayub_is_registered_in_audio_commands(self):
        self.assertEqual(main.RECITERS['Muhammad Ayub'], 'Muhammad_Ayyoub_128kbps')

    def test_muhammad_ayub_is_registered_for_videos(self):
        self.assertIn('ayub', quran_video.RECITER_IDS)
        self.assertEqual(
            quran_video._reciter('ayub'),
            ('ayub', 'Muhammad Ayub', 'Muhammad_Ayyoub_128kbps'),
        )

    def test_audio_url_uses_everyayah_folder(self):
        self.assertEqual(
            commands.make_audio_url('Muhammad Ayub', 2, 255),
            'https://everyayah.com/data/Muhammad_Ayyoub_128kbps/002255.mp3',
        )

    def test_reciter_counts_match_registries(self):
        self.assertEqual(len(main.RECITERS), 9)
        self.assertEqual(len(quran_video.RECITERS), 9)


if __name__ == '__main__':
    unittest.main()
