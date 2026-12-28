import gzip
import json
import sqlite3
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import commands
from sunnah_api import server as sunnah_server
from sunnah_api.loader import COLUMNS, SCHEMA, build, parse_tuple


def make_row(**overrides):
    row = {
        "collection": "bukhari", "bookNumber": "1", "babID": 1.0,
        "englishBabNumber": "1", "arabicBabNumber": "١",
        "hadithNumber": "1", "ourHadithNumber": 1,
        "arabicURN": 100010, "arabicBabName": "الباب الأول",
        "arabicText": "[prematn]حَدَّثَنَا [narrator id=\"1\"]فلان[/narrator] قَالَ [/prematn][matn]إِنَّمَا الأَعْمَالُ بِالنِّيَّاتِ[/matn]",
        "arabicgrade1": "صحيح", "englishURN": 10,
        "englishBabName": "Chapter One",
        "englishText": "<p>Narrated Umar:<br> \"deeds are by intentions\"</p>",
        "englishgrade1": "Sahih", "last_updated": "2021-01-01 00:00:00", "xrefs": "",
    }
    row.update(overrides)
    return row


FIXTURE_ROWS = [
    make_row(),
    make_row(collection="bukhari", bookNumber="88", babID=88.0, hadithNumber="6924, 6925",
             ourHadithNumber=6924, arabicURN=165140, englishURN=65140,
             englishText="Combined text.", arabicText="نص مجمع",
             englishgrade1='[{"graded_by": "Al-Albani", "grade": "Sahih", "priority": 50}]',
             arabicgrade1=""),
    make_row(collection="muslim", bookNumber="introduction", hadithNumber="1",
             arabicURN=300000, englishURN=200000, englishText="Intro hadith.",
             arabicText="نص المقدمة", englishBabName="Introduction"),
    make_row(collection="muslim", bookNumber="1", hadithNumber="8 a",
             arabicURN=300010, englishURN=200010, englishText="Lettered a.",
             arabicText="نص أ"),
    make_row(collection="muslim", bookNumber="1", hadithNumber="8 b",
             arabicURN=300020, englishURN=200020, englishText="Lettered b.",
             arabicText="نص ب"),
    make_row(collection="forty", bookNumber="1", hadithNumber="1", babID=0.0,
             arabicURN=2400010, englishURN=1400010, englishText="Nawawi forty one.",
             arabicText="الأربعون", englishgrade1="", arabicgrade1=""),
    make_row(collection="forty", bookNumber="2", hadithNumber="1", babID=0.0,
             arabicURN=2410010, englishURN=1410010, englishText="Qudsi forty one.",
             arabicText="حديث قدسي", englishgrade1="", arabicgrade1=""),
]


def build_fixture_db(path):
    with sqlite3.connect(path) as conn:
        conn.execute(SCHEMA)
        sql = f"INSERT INTO HadithTable ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})"
        conn.executemany(sql, [[row[col] for col in COLUMNS] for row in FIXTURE_ROWS])
        conn.commit()


class LoaderTests(unittest.TestCase):
    def test_parse_tuple_handles_escapes_and_numbers(self):
        line = ("('bukhari','1',1.00,'1','1','1',1,100010,'باب','نص \\'منقول\\' و\\nسطر',"
                "'صحيح',10,'Bab','Text',NULL,'2021-01-01 00:00:00',''),")
        fields = parse_tuple(line)
        self.assertEqual(len(fields), 17)
        self.assertEqual(fields[0], "bukhari")
        self.assertEqual(fields[2], 1.0)
        self.assertEqual(fields[9], "نص 'منقول' و\nسطر")
        self.assertIsNone(fields[14])

    def test_build_from_gz_dump(self):
        with TemporaryDirectory() as tmp:
            dump = Path(tmp) / "HadithTable.sql.gz"
            rows_sql = []
            for row in FIXTURE_ROWS[:2]:
                vals = []
                for col in COLUMNS:
                    v = row[col]
                    if v is None:
                        vals.append("NULL")
                    elif isinstance(v, (int, float)):
                        vals.append(repr(v))
                    else:
                        vals.append("'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'")
                rows_sql.append("(" + ",".join(vals) + ")")
            payload = ("CREATE TABLE `HadithTable` (`collection` varchar(50));\n"
                       "INSERT INTO `HadithTable` VALUES\n" + ",\n".join(rows_sql) + ";\n")
            with gzip.open(dump, "wt", encoding="utf-8") as fh:
                fh.write(payload)
            out = Path(tmp) / "hadith.sqlite"
            self.assertEqual(build(dump, out), 2)
            with sqlite3.connect(out) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM HadithTable").fetchone()[0], 2)
                self.assertEqual(conn.execute(
                    "SELECT hadithNumber FROM HadithTable WHERE englishURN=65140").fetchone()[0],
                    "6924, 6925")


class SunnahAPIServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.db = Path(cls.tmp.name) / "hadith.sqlite"
        build_fixture_db(cls.db)
        cls.httpd = sunnah_server.create_server(
            cls.db, "127.0.0.1", 0,
            book_names={("bukhari", "1"): ("Revelation", "كتاب بدء الوحى"),
                        ("forty", "1"): ("Forty Hadith of an-Nawawi", "الأربعون النووية")})
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path, status=200):
        url = f"http://127.0.0.1:{self.port}{path}"
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            body = json.loads(err.read().decode("utf-8"))
            self.assertEqual(err.code, status, f"{path} -> {body}")
            return err.code, body

    def test_health(self):
        _, data = self.get("/health")
        self.assertEqual(data, {"status": "ok", "hadiths": 7, "collections": 3})

    def test_collections_include_forty_aliases(self):
        _, data = self.get("/v1/collections")
        self.assertEqual(data["total"], 5)  # bukhari, muslim, forty + nawawi40 + qudsi40
        names = [x["name"] for x in data["data"]]
        self.assertEqual(names, ["bukhari", "muslim", "forty", "nawawi40", "qudsi40"])
        bukhari = data["data"][0]
        self.assertEqual(bukhari["collection"][0]["title"], "Sahih al-Bukhari")
        self.assertEqual((bukhari["totalHadith"], bukhari["totalAvailableHadith"]), (2, 2))
        nawawi = data["data"][3]
        self.assertEqual(nawawi["collection"][0]["title"], "Forty Hadith of an-Nawawi")
        self.assertEqual(nawawi["totalHadith"], 1)

    def test_collection_case_insensitive_and_404(self):
        _, data = self.get("/v1/collections/Bukhari")
        self.assertEqual(data["name"], "bukhari")
        _, err = self.get("/v1/collections/nope", status=404)
        self.assertEqual(err["error"]["code"], 404)

    def test_single_hadith_cleans_markup(self):
        _, data = self.get("/v1/collections/bukhari/hadiths/1")
        self.assertEqual(data["hadithNumber"], "1")
        en, ar = data["hadith"]
        self.assertIn("deeds are by intentions", en["body"])
        self.assertNotIn("<p>", en["body"])
        self.assertIn("فلان", ar["body"])
        self.assertNotIn("[narrator", ar["body"])
        self.assertNotIn("[matn]", ar["body"])
        self.assertEqual(en["grades"], [{"graded_by": "Sahih al-Bukhari", "grade": "Sahih"}])
        self.assertEqual(ar["grades"], [{"graded_by": "صحيح البخاري", "grade": "صحيح"}])

    def test_lettered_numbers_with_and_without_space(self):
        _, plain = self.get("/v1/collections/muslim/hadiths/8a")
        _, spaced = self.get("/v1/collections/muslim/hadiths/8%20a")
        self.assertEqual(plain, spaced)
        self.assertEqual(plain["hadithNumber"], "8 a")
        _, data = self.get("/v1/hadiths?collection=muslim&hadithNumber=8b")
        self.assertEqual([x["hadithNumber"] for x in data["data"]], ["8 b"])

    def test_combined_number_and_json_grades(self):
        _, data = self.get("/v1/collections/bukhari/hadiths/6924")
        self.assertEqual(data["hadithNumber"], "6924, 6925")
        self.assertEqual(data["hadith"][0]["grades"],
                         [{"graded_by": "Al-Albani", "grade": "Sahih"}])

    def test_forty_aliases(self):
        _, nawawi = self.get("/v1/collections/nawawi40/hadiths/1")
        self.assertEqual((nawawi["collection"], nawawi["bookNumber"]), ("nawawi40", "1"))
        self.assertIn("Nawawi forty", nawawi["hadith"][0]["body"])
        _, qudsi = self.get("/v1/collections/Qudsi40/hadiths/1")
        self.assertEqual((qudsi["collection"], qudsi["bookNumber"]), ("qudsi40", "2"))
        self.get("/v1/collections/nawawi40/books/2", status=404)

    def test_books_and_chapters(self):
        _, data = self.get("/v1/collections/bukhari/books")
        book = data["data"][0]
        self.assertEqual(book["bookNumber"], "1")
        self.assertEqual(book["book"][0]["name"], "Revelation")
        self.assertEqual(book["book"][1]["name"], "كتاب بدء الوحى")
        self.assertEqual((book["hadithStartNumber"], book["hadithEndNumber"]), (1, 1))
        _, chapters = self.get("/v1/collections/bukhari/books/1/chapters")
        self.assertEqual(chapters["data"][0]["chapterId"], "1")
        self.assertEqual(chapters["data"][0]["chapter"][0]["chapterTitle"], "Chapter One")
        _, chapter = self.get("/v1/collections/bukhari/books/1/chapters/1")
        self.assertEqual(chapter, chapters["data"][0])
        _, intro = self.get("/v1/collections/muslim/books/introduction")
        self.assertEqual(intro["bookNumber"], "introduction")

    def test_book_hadiths_pagination(self):
        _, data = self.get("/v1/collections/muslim/books/1/hadiths")
        self.assertEqual(data["total"], 2)
        _, second = self.get("/v1/collections/muslim/books/1/hadiths?limit=1&page=2")
        self.assertEqual((second["previous"], second["next"]), (1, None))
        self.get("/v1/collections/muslim/books/1/hadiths?limit=1&page=3", status=404)

    def test_query_filters(self):
        _, data = self.get("/v1/hadiths?collection=bukhari&bookNumber=88")
        self.assertEqual(data["total"], 1)
        _, by_chapter = self.get("/v1/hadiths?chapterId=1")
        numbers = {x["hadithNumber"] for x in by_chapter["data"]}
        self.assertIn("1", numbers)
        self.get("/v1/hadiths?chapterId=abc", status=400)
        _, err = self.get("/v1/hadiths?limit=bad", status=400)
        self.assertIn("'limit'", err["error"]["details"])

    def test_urn_lookups(self):
        _, by_en = self.get("/v1/hadiths/10")
        _, by_ar = self.get("/v1/hadiths/100010")
        self.assertEqual(by_en, by_ar)
        _, batch = self.get("/v1/hadiths/urns?urns=10,999999")
        self.assertEqual((batch["count"], batch["missing"]), (1, [999999]))
        self.get("/v1/hadiths/urns", status=400)

    def test_refs_batch(self):
        _, batch = self.get("/v1/hadiths/refs?refs=Bukhari:1,muslim:8a,Qudsi40:1,Unknown:1")
        self.assertEqual(batch["missing"], ["Unknown:1"])
        self.assertEqual([x["hadithNumber"] for x in batch["data"]], ["1", "8 a", "1"])
        self.assertEqual(batch["data"][2]["collection"], "qudsi40")

    def test_random_within_collection(self):
        _, data = self.get("/v1/hadiths/random?collection=nawawi40")
        self.assertEqual(data["collection"], "nawawi40")

    def test_root_and_unknown_route(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/", timeout=10) as resp:
            self.assertIn(b"Welcome", resp.read())
        self.get("/v1/nope", status=404)


def sample_api_payload():
    return {
        "collection": "muslim", "bookNumber": "1", "chapterId": "1.1", "hadithNumber": "8 a",
        "hadith": [
            {"lang": "en", "urn": 200010, "body": "English body text.",
             "grades": [{"graded_by": "Sahih Muslim", "grade": "Sahih"}]},
            {"lang": "ar", "urn": 300010, "body": "نص عربي كامل.",
             "grades": [{"graded_by": "صحيح مسلم", "grade": "صحيح"}]},
        ],
    }


class SunnahClientTests(unittest.TestCase):
    def setUp(self):
        commands._EXPL_CACHE.clear()

    def test_number_token(self):
        self.assertEqual(commands._hadith_number_token("1"), 1)
        self.assertEqual(commands._hadith_number_token("8a"), "8a")
        self.assertEqual(commands._hadith_number_token("8 A"), "8a")
        self.assertIsNone(commands._hadith_number_token("x"))
        self.assertIsNone(commands._hadith_number_token("1a2"))
        self.assertIsNone(commands._hadith_number_token(""))

    def test_client_parses_english_and_arabic(self):
        seen = []

        def fake(url, raw=False):
            seen.append(url)
            return sample_api_payload()

        with patch.object(commands.m, "SUNNAH_API_URL", "http://api.test/"), \
                patch.object(commands.m, "http_get", fake):
            en = commands._sunnah_api_hadith("muslim", "8a", "en")
            ar = commands._sunnah_api_hadith("muslim", "8a", "ar")
        self.assertEqual(seen[0], "http://api.test/v1/collections/muslim/hadiths/8a")
        self.assertEqual(en["book"], "Sahih Muslim")
        self.assertEqual(en["num"], "8 a")
        self.assertEqual(en["text"], "English body text.")
        self.assertEqual(en["grades"], "Sahih Muslim: Sahih")
        self.assertEqual(ar["text"], "نص عربي كامل.")
        self.assertEqual(ar["grades"], "صحيح مسلم: صحيح")

    def test_client_disabled_without_base_url(self):
        with patch.object(commands.m, "SUNNAH_API_URL", ""):
            with patch.dict("os.environ", {"SUNNAH_API_URL": ""}, clear=False):
                with patch.object(commands.m, "http_get",
                                  side_effect=AssertionError("must not be called")):
                    self.assertIsNone(commands._sunnah_api_hadith("bukhari", 1))

    def test_client_error_response_is_none(self):
        with patch.object(commands.m, "SUNNAH_API_URL", "http://api.test"), \
                patch.object(commands.m, "http_get",
                             return_value={"error": {"code": 404, "details": "no"}}):
            self.assertIsNone(commands._sunnah_api_hadith("bukhari", 99999))

    def test_fetch_hadith_prefers_custom_and_falls_back(self):
        custom = {"book": "Sahih Muslim", "num": "8 a", "text": "Custom text.", "grades": "Sahih"}
        with patch.object(commands, "_sunnah_api_hadith", return_value=custom) as fetch:
            self.assertIs(commands.fetch_hadith("muslim", "8a"), custom)
            fetch.assert_called_once_with("muslim", "8a", "en")

        fawaz = {"hadiths": [{"hadithnumber": 1, "text": "Fawaz text.", "grades": []}],
                 "metadata": {"name": "Sahih Muslim"}}
        with patch.object(commands, "_sunnah_api_hadith", return_value=None), \
                patch.object(commands.m, "http_get", return_value=fawaz):
            data = commands.fetch_hadith("muslim", 1, "ara-muslim")
            self.assertEqual(data["text"], "Fawaz text.")

        calls = []

        def record(coll, num, lang="en"):
            calls.append((coll, num, lang))
            return None

        with patch.object(commands, "_sunnah_api_hadith", record), \
                patch.object(commands.m, "http_get", return_value=fawaz):
            commands.fetch_hadith("bukhari", 1, "ara-bukhari")
        self.assertEqual(calls, [("bukhari", 1, "ar")])

    def test_english_fallback_uses_custom_first(self):
        with patch.object(commands, "_sunnah_api_hadith",
                          return_value={"text": "Custom english."}) as fetch:
            self.assertEqual(commands._hadith_english_fallback("muslim", 1), "Custom english.")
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
        # The digit renders as the gold numeral emoji; the letter stays plain.
        self.assertIn("Hadith #", view.heading_display.content)
        self.assertTrue(view.heading_display.content.endswith("> a"))
        self.assertIn("> Lettered text.", view.body_display.content)
        self.assertIn("Explanation", [b.label for b in view.action_row.children])


if __name__ == "__main__":
    unittest.main()
