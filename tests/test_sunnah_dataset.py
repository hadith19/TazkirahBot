import json
import unittest
from unittest.mock import patch

import commands


def entry(reference, english, arabic="", grade="", id="1"):
    return {"reference": reference, "english": english, "arabic": arabic,
            "grade": grade, "id": id, "collection": "muslim", "book": "1 Faith"}


MUSLIM_BOOK1 = [
    entry("Reference : Sahih Muslim 8a In-book reference : Book 1, Hadith 1",
          "English 8a", "عربي 8a", "Sahih Muslim 8 a", "1"),
    entry("Reference : Sahih Muslim 8 b In-book reference : Book 1, Hadith 2",
          "English 8b", "عربي 8b", "Sahih Muslim 8 b", "2"),
]
MUSLIM_INTRO = [
    entry("Reference : Sahih Muslim 1 In-book reference : Book 1, Hadith 1",
          "Intro one", "مقدمة واحد", "Sahih Muslim 1", "1"),
]
MALIK_BOOK1 = [entry("Arabic/English book reference : Book 1, Hadith 1",
                     "Malik one", "مالك واحد", "", "1")]
MALIK_BOOK2 = [entry("Arabic/English book reference : Book 2, Hadith 2",
                     "Malik thirty-three", "مالك ثلاثة وثلاثون", "", "2")]
RIYAD_BOOK = [entry("Reference : Riyad as-Salihin 680 In-book reference : Book 1, Hadith 1",
                    "Riyad english", "رياض عربي", "", "1")]
QUDSI_BOOK = [entry("Reference : Hadith 1, 40 Hadith Qudsi",
                    "Qudsi english", "حديث قدسي", "", "1")]

BOOK_FILES = {
    "a.json": MUSLIM_BOOK1,
    "intro.json": MUSLIM_INTRO,
    "m1.json": MALIK_BOOK1,
    "m2.json": MALIK_BOOK2,
    "riyad.json": RIYAD_BOOK,
    "qudsi.json": QUDSI_BOOK,
}

FIXTURE_INDEX = {
    "base": "http://data.test/Sunnah",
    "collections": {
        "muslim": [
            {"f": "a.json", "lo": 8, "hi": 222, "n": 2},
            {"f": "intro.json", "lo": 1, "hi": 92, "n": 1},
        ],
        "malik": [
            {"f": "m1.json", "lo": 1, "hi": 31, "n": 31, "offset": 0},
            {"f": "m2.json", "lo": 32, "hi": 40, "n": 9, "offset": 31},
        ],
        "riyad": [{"f": "riyad.json", "lo": 680, "hi": 700, "n": 1}],
        "qudsi": [{"f": "qudsi.json", "lo": 1, "hi": 40, "n": 1}],
    },
}


def fake_http_get(url, raw=False):
    for name, entries in BOOK_FILES.items():
        if url.endswith("/" + name):
            # include a BOM like some upstream files do
            return b"\xef\xbb\xbf" + json.dumps(entries, ensure_ascii=False).encode("utf-8")
    return None


class SunnahDatasetTests(unittest.TestCase):
    def setUp(self):
        commands._EXPL_CACHE.clear()
        commands._SUNNAH_BOOK_CACHE.clear()

    def test_number_token(self):
        self.assertEqual(commands._hadith_number_token("1"), 1)
        self.assertEqual(commands._hadith_number_token("8a"), "8a")
        self.assertEqual(commands._hadith_number_token("8 A"), "8a")
        self.assertIsNone(commands._hadith_number_token("x"))
        self.assertIsNone(commands._hadith_number_token("1a2"))
        self.assertIsNone(commands._hadith_number_token(""))

    def test_entry_number_parsing(self):
        e = entry("Reference : Sahih al-Bukhari 6924, 6925 In-book reference : Book 88, Hadith 1", "x")
        self.assertEqual(commands._sunnah_entry_number(e, "bukhari", {}), "6924, 6925")
        e = entry("Reference : Sahih Muslim 8a In-book reference : Book 1, Hadith 1", "x")
        self.assertEqual(commands._sunnah_entry_number(e, "muslim", {}), "8a")
        e = entry("", "x", id="2")
        self.assertEqual(commands._sunnah_entry_number(e, "malik", {"offset": 31}), "33")
        self.assertEqual(commands._sunnah_entry_number(e, "nawawi", {}), "2")
        self.assertEqual(commands._sunnah_entry_number(e, "qudsi", {}), "2")
        self.assertEqual(commands._sunnah_entry_number(e, "dehlawi", {}), "2")

    def test_entry_grade_parsing(self):
        grade = commands._sunnah_entry_grade
        self.assertEqual(grade({"grade": "Grade : Hasan Sahih (Al-Albani) حسن صحيح (الألباني) حكم :"}),
                         "Hasan Sahih (Al-Albani)")
        self.assertEqual(grade({"grade": "Grade : Sahih (Darussalam)"}), "Sahih (Darussalam)")
        self.assertTrue(grade({"grade": "Sahih al-Bukhari 1"}).startswith("No grading"))
        self.assertTrue(grade({"grade": ""}).startswith("No grading"))
        # Mishkat-style polluted grade fields (prose stuffed in) fall back too
        self.assertTrue(grade({"grade": "'Umar b. al-Khattab said: One day when we were with "
                                        "God's messenger, a man with very white clothing"}).startswith("No grading"))

    def test_dataset_lookup_english_arabic_and_letters(self):
        with patch.object(commands, "_load_sunnah_index", return_value=FIXTURE_INDEX), \
                patch.object(commands.m, "http_get", fake_http_get):
            en = commands._sunnah_dataset_hadith("muslim", "8a", "en")
            self.assertEqual(en["text"], "English 8a")
            self.assertEqual(en["num"], "8a")
            self.assertEqual(en["book"], "Sahih Muslim")
            ar = commands._sunnah_dataset_hadith("muslim", "8b", "ar")
            self.assertEqual(ar["text"], "عربي 8b")
            self.assertEqual(ar["num"], "8 b")
            intro = commands._sunnah_dataset_hadith("muslim", 1, "en")
            self.assertEqual(intro["text"], "Intro one")

    def test_dataset_lookup_malik_cumulative_numbering(self):
        with patch.object(commands, "_load_sunnah_index", return_value=FIXTURE_INDEX), \
                patch.object(commands.m, "http_get", fake_http_get):
            data = commands._sunnah_dataset_hadith("malik", 33, "en")
            self.assertEqual(data["text"], "Malik thirty-three")
            self.assertEqual(data["num"], "33")
            self.assertEqual(data["book"], "Muwatta Malik")

    def test_dataset_lookup_new_collections(self):
        with patch.object(commands, "_load_sunnah_index", return_value=FIXTURE_INDEX), \
                patch.object(commands.m, "http_get", fake_http_get):
            riyad = commands._sunnah_dataset_hadith("riyad", 680, "en")
            self.assertEqual(riyad["text"], "Riyad english")
            self.assertEqual(riyad["book"], "Riyad as-Salihin")
            qudsi = commands._sunnah_dataset_hadith("qudsi", 1, "ar")
            self.assertEqual(qudsi["text"], "حديث قدسي")
            self.assertEqual(qudsi["num"], "1")

    def test_new_collections_registered(self):
        for slug in ("ahmad", "shamail", "riyad", "adab", "bulugh", "mishkat", "qudsi", "dehlawi"):
            self.assertIn(slug, commands.HMAP)
            self.assertIn(slug, commands.SUNNAH_DIRS)
            self.assertIn(slug, commands.SUNNAH_TITLES)
        view = commands.HadithLayout("ahmad", 1, {"book": "Musnad Ahmad", "num": 1,
                                                  "text": "x", "grades": ""})
        values = [o.value for o in view.collection_select.options]
        self.assertEqual(values[:8], ["bukhari", "muslim", "abudawud", "tirmidhi",
                                      "nasai", "ibnmajah", "malik", "nawawi"])
        self.assertIn("riyad", values)
        self.assertTrue(view.collection_select.options[8].default)

    def test_dataset_lookup_miss_returns_none(self):
        with patch.object(commands, "_load_sunnah_index", return_value=FIXTURE_INDEX), \
                patch.object(commands.m, "http_get", fake_http_get):
            self.assertIsNone(commands._sunnah_dataset_hadith("muslim", 999, "en"))
            self.assertIsNone(commands._sunnah_dataset_hadith("nawawi", 1, "en"))  # not in fixture index
            self.assertIsNone(commands._sunnah_dataset_hadith("muslim", "x", "en"))

    def test_fetch_hadith_prefers_dataset_and_falls_back(self):
        custom = {"book": "Sahih Muslim", "num": "8 a", "text": "Dataset text.", "grades": "Sahih"}
        with patch.object(commands, "_sunnah_dataset_hadith", return_value=custom) as fetch:
            self.assertIs(commands.fetch_hadith("muslim", "8a"), custom)
            fetch.assert_called_once_with("muslim", "8a", "en")

        fawaz = {"hadiths": [{"hadithnumber": 1, "text": "Fawaz text.", "grades": []}],
                 "metadata": {"name": "Sahih Muslim"}}
        with patch.object(commands, "_sunnah_dataset_hadith", return_value=None), \
                patch.object(commands.m, "http_get", return_value=fawaz):
            data = commands.fetch_hadith("muslim", 1, "ara-muslim")
            self.assertEqual(data["text"], "Fawaz text.")

        calls = []

        def record(coll, num, lang="en"):
            calls.append((coll, num, lang))
            return None

        with patch.object(commands, "_sunnah_dataset_hadith", record), \
                patch.object(commands.m, "http_get", return_value=fawaz):
            commands.fetch_hadith("bukhari", 1, "ara-bukhari")
        self.assertEqual(calls, [("bukhari", 1, "ar")])

    def test_english_fallback_uses_dataset_first(self):
        with patch.object(commands, "_sunnah_dataset_hadith",
                          return_value={"text": "Dataset english."}) as fetch:
            self.assertEqual(commands._hadith_english_fallback("muslim", 1), "Dataset english.")
            fetch.assert_called_once_with("muslim", 1, "en")

    def test_explanation_accepts_lettered_token(self):
        sample = {"id": 1, "text": "Explanation.", "grade": "Authentic",
                  "attribution": "", "hints": []}
        with patch.object(commands, "_find_hadith_explanation", return_value=sample):
            self.assertIs(commands.fetch_hadith_explanation("muslim", "8a"), sample)
        self.assertIsNone(commands.fetch_hadith_explanation("muslim", "nope"))

    def test_hadith_layout_with_lettered_number(self):
        view = commands.HadithLayout("muslim", "8a",
                                     {"book": "Sahih Muslim", "num": "8 a",
                                      "text": "Lettered text.", "grades": ""})
        self.assertIn("Hadith #", view.heading_display.content)
        self.assertTrue(view.heading_display.content.endswith("> a"))
        self.assertIn("> Lettered text.", view.body_display.content)
        self.assertIn("Explanation", [b.label for b in view.action_row.children])


if __name__ == "__main__":
    unittest.main()
