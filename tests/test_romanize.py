"""Tests for Nepali in Roman letters. No internet, no keys: Groq is a fake."""

import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_app
from test_scribe import KEY, FakeElevenLabs

from kurakani import cleanup, romanize, scribe
from kurakani.cleanup import CANNOT_CONNECT, ProviderError, Skipped
from kurakani.config import Config, ConfigError, load_config
from kurakani.dictionary import Dictionary
from kurakani.english_letters import has_devanagari
from kurakani.romanize import CASUAL, Romanizer, Words, assemble, by_rules, spell_word


class Rules(unittest.TestCase):
    def check(self, cases: dict[str, str]) -> None:
        for nepali, roman in cases.items():
            with self.subTest(ascii(nepali)):
                self.assertEqual(by_rules(nepali), roman)

    def test_common_words(self):
        self.check({
            "हामी": "hami", "हाम्रो": "hamro", "राम्रो": "ramro", "सस्तो": "sasto", "छ": "cha",
            "हुन्छ": "huncha", "गर्छु": "garchu", "अच्छा": "achha", "आज": "aaja",
            "गएको": "gayeko", "तपाईंलाई": "tapailai", "भन्नुहोस्": "bhannuhos",
        })

    def test_words_that_are_not_on_the_list(self):
        self.check({
            "फटाङ्ग्रो": "fatangro", "उपत्यका": "upatyaka", "धातुहरू": "dhatuharu",
            "निचोड्नुहोस्": "nichodnuhos", "अभिव्यक्ति": "abhibyakti", "मिश्रित": "mishrit",
            "उपग्रहले": "upagrahle", "पुर्‍याउँछ": "puryaucha", "राष्ट्रसङ्घीय": "rashtrasanghiya",
            "नपठाएको": "napathayeko",
        })

    def test_sentences_keep_english_numbers_and_punctuation(self):
        self.check({
            "भोलि meeting छ।": "bholi meeting cha.",
            "मेरो laptop, फेरि hang भयो!": "mero laptop, feri hang bhayo!",
            "Boss's report १०:३० बजे चाहिन्छ, OK?": "Boss's report 10:30 baje chahincha, OK?",
            "यो 802.11n को मूल्य 2,500 हो ।": "yo 802.11n ko mulya 2,500 ho.",
            "“नमस्ते” भन्यो।": "“namaste” bhanyo.",
            "eSewa बाट पैसा पठाऊ\nधन्यवाद॥": "eSewa bata paisa pathau\ndhanyabad.",
        })

    def test_names_get_a_capital_letter(self):
        self.check({"काठमाडौँमा": "Kathmanduma", "सुनिताले": "Sunitale", "प्रकाश": "prakash"})

    def test_one_spelling_for_each_word(self):
        for ways in (("हरू", "हरु"), ("शहर", "सहर"), ("काठमाडौं", "काठमाडौँ"),
                     ("सङ्केत", "संकेत"), ("गर्‍यो", "गर्यो")):
            with self.subTest(ascii(ways)):
                self.assertEqual(len({by_rules(way) for way in ways}), 1)
        self.assertNotEqual(by_rules("खायो"), by_rules("खायौ"))

    def test_nothing_in_devanagari_is_ever_left(self):
        for code in range(0x900, 0x980):
            for text in (chr(code), "क" + chr(code), "क" + chr(code) + "त"):
                self.assertFalse(has_devanagari(by_rules(text)), ascii(text))

    def test_the_style_can_be_changed_in_one_place(self):
        for chha, expected in (("chh", "chha hunchha pachhi"), ("x", "xa hunxa paxi")):
            style = dataclasses.replace(CASUAL, chha=chha)
            words = " ".join(spell_word(word, style) for word in ("छ", "हुन्छ", "पछि"))
            self.assertEqual(words, expected)
        self.assertEqual(spell_word("चिया", dataclasses.replace(CASUAL, chha="x")), "chiya")


class WordList(unittest.TestCase):
    def test_every_word_comes_out_in_plain_letters(self):
        words = Words()
        self.assertGreater(len(words.exact), 3000)
        for word in words.exact:
            self.assertRegex(spell_word(word), r"\A[A-Za-z]+\Z", ascii(word))

    def test_mistakes_in_the_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "words.txt"
            for content in ("छ", "छ = चha", "छ = xa\nछ = cha"):
                path.write_text(content, "utf-8")
                with self.assertRaises(ValueError):
                    Words(path)


TEXT = "भोलि meeting छ, 10 बजे।"
GOOD = "bholi meeting cha, 10 baje."


class CheckingGroq(unittest.TestCase):
    def test_a_good_answer(self):
        self.assertEqual(assemble(TEXT, GOOD), (GOOD, ""))
        # Its own spelling is fine. The punctuation is always that of the text.
        self.assertEqual(assemble(TEXT, "Bholi meeting chha 10 baje")[0],
                         "Bholi meeting chha, 10 baje.")

    def test_bad_answers(self):
        for answer in (
            "bholi meeting cha",  # a word is missing
            "bholi ko meeting cha, 10 baje.",
            "bholi Meeting cha, 10 baje.",
            "bholi meeting cha, 11 baje.",
            "भोलि meeting cha, 10 baje.",
            "bholī meeting cha, 10 baje.",
            "tomorrow meeting cha, 10 baje.",  # translated
            "",
        ):
            with self.subTest(ascii(answer)):
                result, problem = assemble(TEXT, answer)
                self.assertIsNone(result)
                self.assertTrue(problem)
                self.assertNotIn("bholi", problem)  # goes to the log file

    def romanizer(self, answer=None, error=None) -> Romanizer:
        romanizer = Romanizer("openai/gpt-oss-20b", "test-key-0123456789")
        self.asked = mock.Mock(return_value=answer, side_effect=error)
        romanizer.complete = self.asked
        return romanizer

    def test_groq_is_used_if_its_answer_is_good(self):
        self.assertEqual(
            self.romanizer("Bholi meeting cha, 10 bajay.").convert(TEXT),
            ("Bholi meeting cha, 10 bajay.", "groq"),
        )
        self.assertEqual(self.asked.call_args.args[1], "भोलि meeting छ, 10 बजे.")

    def test_otherwise_the_built_in_way(self):
        for options in (
            {"answer": "Tomorrow there is a meeting at 10."},
            {"error": ProviderError("no answer", result=CANNOT_CONNECT)},
            {"error": Skipped("free limit reached")},
            {"error": RuntimeError("anything")},
        ):
            with self.subTest(options), self.assertLogs(romanize.log):
                self.assertEqual(self.romanizer(**options).convert(TEXT), (GOOD, "built-in"))

    def test_without_a_key_nothing_is_sent(self):
        with mock.patch.object(cleanup, "load_groq_key", lambda: None):
            romanizer = Romanizer("openai/gpt-oss-20b")
            romanizer._session = mock.Mock()
            self.assertEqual(romanizer.convert(TEXT), (GOOD, "built-in"))
            romanizer._session.request.assert_not_called()

    def test_the_answer_has_a_limit(self):
        romanizer = Romanizer("openai/gpt-oss-20b", "test-key-0123456789")
        reply = {"choices": [{"message": {"content": "bholi"}, "finish_reason": "length"}]}
        romanizer._request = mock.Mock()
        romanizer._request.return_value.json.return_value = reply
        with self.assertLogs(romanize.log):
            self.assertEqual(romanizer.convert(TEXT), (GOOD, "built-in"))
        romanizer._request.assert_called_once()
        body = romanizer._request.call_args.args[2]
        self.assertEqual(body["max_completion_tokens"], 800 + len(TEXT))

    def test_english_is_never_sent(self):
        romanizer = self.romanizer("x")
        self.assertEqual(romanizer.convert("Hello there.")[0], "Hello there.")
        self.asked.assert_not_called()


class Setting(unittest.TestCase):
    def test_the_config(self):
        self.assertEqual(Config().write_nepali_as, "devanagari")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text('{"write_nepali_as": "klingon"}', "utf-8")
            with self.assertRaisesRegex(ConfigError, "devanagari, romanized"):
                load_config(path)


class Dictating(test_app.AppHarness):
    def setUp(self):
        super().setUp()
        self.fake = FakeElevenLabs(self)
        self.fake.answer = {"text": "भोलि मिटिङ छ।"}
        self.patch(scribe, "URL", self.fake.url)
        self.patch(scribe, "load_key", lambda: KEY)

    def begin(self, entries=(), **settings):
        self.app = self.new_app(Config(**settings))
        self.app._dictionary = Dictionary(Path("does-not-exist"))
        self.app._dictionary._entries = [{"wrong": a, "right": b} for a, b in entries]
        self.start()

    def test_devanagari_unless_chosen(self):
        self.begin()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["भोलि meeting छ।"])

    def test_romanized(self):
        self.begin(write_nepali_as="romanized")
        self.dictate()
        self.fake.answer = {"text": "See you tomorrow"}
        self.dictate()
        self.assertEqual(self.injector.pasted, ["bholi meeting cha.", "See you tomorrow."])
        saved = self.read()
        self.assertIn("Romanized: built-in", saved)
        for word in ("bholi", "भोलि"):
            self.assertNotIn(word, saved)

    def test_the_dictionary_knows_both_kinds_of_letters(self):
        self.begin([("cha", "chha"), ("भोलि", "पर्सि")], write_nepali_as="romanized")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["parsi meeting chha."])

    def test_changing_it_works_at_once(self):
        self.begin()
        self.app.change_settings({"write_nepali_as": "romanized"})
        test_app.wait_for(lambda: self.app._config.write_nepali_as == "romanized")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["bholi meeting cha."])


class Measuring(unittest.TestCase):
    def test_score(self):
        from tools.nepali.romanized import review_page, score

        rows = [{"id": "1", "nepali": TEXT, "expected": GOOD}]
        result = score(rows, ["Bholi Meeting xa, 10 बजे."])
        self.assertEqual((result["words"], result["right"]), (3, 1))
        self.assertEqual((result["english"], result["english_kept"]), (1, 0))
        self.assertEqual(result["devanagari"], 1)
        page = review_page([rows[0] | {"nepali": "<b>"}], {"Groq": [GOOD]}, "v1")
        self.assertIn("&lt;b&gt;", page)
        self.assertEqual(page.count('class="w"'), 5)


if __name__ == "__main__":
    unittest.main()
