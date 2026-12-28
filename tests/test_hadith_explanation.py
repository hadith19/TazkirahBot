import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import commands


ARABIC_1 = ('حَدَّثَنَا الْحُمَيْدِيُّ عَبْدُ اللَّهِ بْنُ الزُّبَيْرِ، قَالَ: حَدَّثَنَا سُفْيَانُ، '
            'قَالَ: حَدَّثَنَا يَحْيَى بْنُ سَعِيدٍ الْأَنْصَارِيُّ، قَالَ: أَخْبَرَنِي مُحَمَّدُ بْنُ إِبْرَاهِيمَ التَّيْمِيُّ، '
            'أَنَّهُ سَمِعَ عَلْقَمَةَ بْنَ وَقَّاصٍ اللَّيْثِيَّ يَقُولُ: سَمِعْتُ عُمَرَ بْنَ الْخَطَّابِ رَضِيَ اللَّهُ عَنْهُ '
            'عَلَى الْمِنْبَرِ قَالَ: سَمِعْتُ رَسُولَ اللَّهِ صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ يَقُولُ: '
            '«إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ، وَإِنَّمَا لِكُلِّ امْرِئٍ مَا نَوَى»')
MATN_1 = 'إنما الأعمال بالنيات، وإنما لكل امرئ ما نوى'


def make_fake_http(search_ids, ref, hadeeth):
    def fake(url, raw=False):
        if 'hadeeths/search' in url:
            return [{'id': i, 'title': 't', 'hadith_text': 'x'} for i in search_ids]
        if 'hadeeths/one' in url and 'language=ar' in url:
            return {'id': search_ids[0] if search_ids else 0, 'title': 't',
                    'hadeeth': hadeeth, 'reference': ref, 'explanation': ''}
        if 'hadeeths/one' in url and 'language=en' in url:
            return {'id': search_ids[0] if search_ids else 0, 'title': 't',
                    'explanation': 'English explanation text.', 'grade': 'Authentic',
                    'attribution': 'Agreed upon', 'hints': ['Point one']}
        if 'editions/ara-bukhari/1.json' in url:
            return {'hadiths': [{'text': ARABIC_1}], 'metadata': {'name': 'Sahih al-Bukhari'}}
        if 'hadithapi' in url:
            return {}
        return None
    return fake


class ExplanationMatcherTests(unittest.TestCase):
    def setUp(self):
        commands._EXPL_CACHE.clear()

    def test_ref_number_parses_each_collection(self):
        ref = 'صحيح البخاري (9/ 22) (6953)، (1/ 6) (1).\nصحيح مسلم (3/ 1515) (1907).'
        self.assertEqual(commands._he_ref_number(ref, 'bukhari'), 1)
        self.assertEqual(commands._he_ref_number(ref, 'muslim'), 1907)
        self.assertEqual(commands._he_ref_number('سنن ابن ماجه (1/ 185) (5)', 'ibnmajah'), 5)
        self.assertEqual(commands._he_ref_number('سنن أبي داود (1/ 4) (1)', 'abudawud'), 1)
        self.assertEqual(commands._he_ref_number('سنن الترمذي (1/ 3) (2)', 'tirmidhi'), 2)
        self.assertEqual(commands._he_ref_number('سنن النسائي (1/ 7) (1)', 'nasai'), 1)
        self.assertEqual(commands._he_ref_number('موطأ مالك (1/ 5) (2)', 'malik'), 2)
        self.assertIsNone(commands._he_ref_number('متفق عليه', 'bukhari'))

    def test_ar_matn_strips_isnad_and_attribution_tail(self):
        matn = commands._ar_matn(ARABIC_1)
        self.assertTrue(matn.endswith(commands._norm_ar(MATN_1)))
        self.assertNotIn('حدثنا', matn)
        self.assertEqual(commands._ar_matn(MATN_1 + ' رواه مسلم'), commands._norm_ar(MATN_1))

    def test_fetch_explanation_matches_by_reference_and_caches(self):
        fake = make_fake_http([66511], 'صحيح البخاري (1/ 6) (1).', MATN_1)
        with patch.object(commands.m, 'http_get', fake):
            result = commands.fetch_hadith_explanation('bukhari', 1)
        self.assertIsNotNone(result)
        self.assertEqual(result['id'], 66511)
        self.assertEqual(result['text'], 'English explanation text.')
        self.assertEqual(result['grade'], 'Authentic')
        self.assertEqual(result['hints'], ['Point one'])
        with patch.object(commands.m, 'http_get', side_effect=AssertionError('should be cached')):
            self.assertIs(commands.fetch_hadith_explanation('bukhari', 1), result)

    def test_fetch_explanation_returns_none_without_match(self):
        def fake(url, raw=False):
            if 'hadeeths/search' in url:
                return []
            if 'editions/ara-bukhari/1.json' in url:
                return {'hadiths': [{'text': ARABIC_1}], 'metadata': {'name': 'Sahih al-Bukhari'}}
            return {}
        with patch.object(commands.m, 'http_get', fake):
            self.assertIsNone(commands.fetch_hadith_explanation('bukhari', 1))

    def test_format_explanation_credits_source(self):
        text = commands._format_explanation(
            {'text': 'Some explanation.', 'grade': 'Authentic', 'attribution': 'Agreed upon',
             'hints': ['Point one']})
        self.assertIn('Explanation', text)
        self.assertIn('Some explanation.', text)
        self.assertIn('Point one', text)
        self.assertIn('Authentic', text)
        self.assertIn('HadeethEnc.com', text)


class ExplanationToggleTests(unittest.IsolatedAsyncioTestCase):
    async def test_hadith_layout_explanation_toggles_in_card(self):
        hadith = {'book': 'Sahih al-Bukhari', 'num': 1, 'text': 'English narration', 'grades': ''}
        view = commands.HadithLayout('bukhari', 1, hadith)
        self.assertNotIn('Explanation', view.body_display.content)
        self.assertEqual(view.explanation_display.content, '\u200b')
        interaction = SimpleNamespace(
            response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock()),
            edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
        sample = {'id': 66511, 'text': 'Intentions matter.', 'grade': 'Authentic',
                  'attribution': 'Agreed upon', 'hints': []}
        with patch.object(commands, 'fetch_hadith_explanation', return_value=sample) as fetch:
            await view.toggle_explanation(interaction)
        fetch.assert_called_once_with('bukhari', 1, None, 'English narration')
        interaction.response.defer.assert_awaited_once()
        interaction.edit_original_response.assert_awaited_once()
        self.assertTrue(view.showing_explanation)
        self.assertEqual(view.expl_btn.label, 'Hide explanation')
        self.assertIn('Intentions matter.', view.explanation_display.content)
        self.assertIn('HadeethEnc.com', view.explanation_display.content)
        self.assertIn('Explanation shown', view.footer_display.content)
        self.assertIn(view.expl_btn, view.action_row.children)

        await view.toggle_explanation(interaction)
        self.assertFalse(view.showing_explanation)
        self.assertEqual(view.expl_btn.label, 'Explanation')
        self.assertEqual(view.explanation_display.content, '\u200b')

    async def test_hadith_layout_explanation_unavailable_keeps_card(self):
        hadith = {'book': 'Sahih al-Bukhari', 'num': 9999, 'text': 'English narration', 'grades': ''}
        view = commands.HadithLayout('bukhari', 9999, hadith)
        interaction = SimpleNamespace(
            response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock()),
            edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
        with patch.object(commands, 'fetch_hadith_explanation', return_value=None):
            await view.toggle_explanation(interaction)
        self.assertFalse(view.showing_explanation)
        interaction.edit_original_response.assert_not_awaited()
        interaction.followup.send.assert_awaited_once()

    async def test_random_hadith_explanation_uses_riyad_arabic(self):
        data = {'kind': 'riyad', 'num': 5, 'source': 'Riyad as-Salihin', 'book': 'Book of Sincerity',
                'ref': 'Riyad as-Salihin 5', 'narrator': 'Umar', 'text': 'Riyad text',
                'grade': 'Sahih — Agreed upon', 'arabic': 'نَصٌّ عَرَبِيٌّ طَوِيلٌ'}
        view = commands.RHadithView(data)
        interaction = SimpleNamespace(
            response=SimpleNamespace(defer=AsyncMock(), edit_message=AsyncMock()),
            edit_original_response=AsyncMock(), followup=SimpleNamespace(send=AsyncMock()))
        sample = {'id': 123, 'text': 'Riyad explanation.', 'grade': 'Authentic',
                  'attribution': 'Agreed upon', 'hints': []}
        with patch.object(commands, 'fetch_hadith_explanation', return_value=sample) as fetch:
            await view.toggle_explanation(interaction)
        fetch.assert_called_once_with('riyad', 5, 'نَصٌّ عَرَبِيٌّ طَوِيلٌ', 'Riyad text')
        self.assertTrue(view.showing_explanation)
        self.assertEqual(view.expl_btn.label, 'Hide explanation')
        self.assertIn('Riyad explanation.', view.explanation_display.content)
        self.assertIs(interaction.edit_original_response.await_args.kwargs['view'], view)


if __name__ == '__main__':
    unittest.main()
