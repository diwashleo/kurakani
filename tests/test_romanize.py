"""Tests for Nepali in Roman letters. No internet, no keys."""

import dataclasses
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_app
from test_scribe import KEY, FakeElevenLabs

from kurakani import romanize, scribe
from kurakani.config import Config, ConfigError, load_config
from kurakani.dictionary import Dictionary
from kurakani.english_letters import has_devanagari
from kurakani.names import is_ordinary
from kurakani.nepali_numbers import NUMBERS
from kurakani.romanize import CASUAL, Words, by_rules, convert, spell_word
from kurakani.shared import RULES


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
        self.check({"काठमाडौँ": "Kathmandu", "सुनिता": "Sunita", "प्रकाश": "prakash"})

    def test_a_space_after_english_words(self):
        self.check({
            "होस्टलको मेसमा चिकन": "hostel ko mess ma chicken",
            "पिरामिडहरूमा": "pyramid haruma", "चर्चको चर्चा": "church ko charcha",
            "जापानको": "Japan ko",
        })

    def test_postpositions_after_names_are_words_of_their_own(self):
        self.check({
            "काठमाडौंको": "Kathmandu ko", "काठमाडौँमा": "Kathmandu ma", "सुनिताले": "Sunita le",
            "सीतालाई": "Sita lai", "पोखराबाट": "Pokhara bata", "हरिसँग": "Hari sanga",
            "नेपालसम्म": "Nepal samma", "Kathmanduको": "Kathmandu ko",
        })

    def test_postpositions_after_english_words_are_words_of_their_own(self):
        self.check({
            "laptopको": "laptop ko", "officeमा": "office ma", "managerले": "manager le",
            "teamलाई": "team lai", "bankबाट": "bank bata", "clientसँग": "client sanga",
            "meetingसम्म": "meeting samma",
        })
        for heard, written in (("ल्यापटपको", "laptop ko"), ("अफिसमा", "office ma")):
            self.assertEqual(by_rules(scribe.in_english_letters(heard)), written)

    def test_postpositions_that_are_already_in_english_letters(self):
        self.check({
            "Kathmanduko": "Kathmandu ko", "Pokharama": "Pokhara ma", "Sitale": "Sita le",
            "Nepalsamma": "Nepal samma", "Laptopko": "Laptop ko", "officebata": "office bata",
        })
        for word in ("single", "Single", "comma", "handle", "Sample", "drama", "Tokyo", "Oscarko",
                     "Kathmanduko.com", "@Nepalko"):
            with self.subTest(word):
                self.assertEqual(by_rules(word), word)

    def test_postpositions_stay_on_nepali_words(self):
        self.check({
            "घरमा": "gharma", "हामीलाई": "hamilai", "मान्छेले": "manchele", "गाउँबाट": "gaubata",
            "साथीसँग": "sathisanga", "आजसम्म": "aajasamma", "आजको": "aajako",
        })

    def test_no_capital_letter_inside_a_sentence(self):
        self.check({
            "kasto cha Weather Kathmanduko?": "kasto cha weather Kathmandu ko?",
            "कस्तो छ Weather काठमाडौंको?": "kasto cha weather Kathmandu ko?",
            "भोलि Meeting छ, Report पठाऊ": "bholi meeting cha, report pathau",
            "मेरो Meetings Cancelled भयो": "mero meetings cancelled bhayo",
            "त्यो Don't भन्यो": "tyo don't bhanyo", "एउटा T-Shirt": "euta T-shirt",
        })

    def test_a_sentence_can_start_with_a_capital_letter(self):
        self.check({
            "Weather कस्तो छ? Meeting छ। Report छ\nOffice": "Weather kasto cha? Meeting cha. Report cha\nOffice",
            "उनले भने “Weather राम्रो छ”": "unle bhane “Weather ramro cha”",
        })

    def test_names_and_brands_keep_their_capital_letters(self):
        for text in ("म Sarah Google Samsung WhatsApp PDF Monday English I'm OK",
                     "म Nabil Bank Patan Hospital", "म Google Maps New York World Cup Bill Gates",
                     "म Doctor Sharma South Korea", "म Main.py @Weather #Meeting Weather.com",
                     "म Word Excel Teams"):
            with self.subTest(ascii(text)):
                self.assertEqual(by_rules(text), "ma" + text[1:])
        self.check({
            "Sita Hospital गइन्": "Sita hospital gain", "काठमाडौंको Bank": "Kathmandu ko bank",
            "त्यो Doctor South Bill": "tyo doctor south bill",
        })

    def test_words_of_the_dictionary_keep_their_capital_letters(self):
        text = "यो Daily Report हो, Report"
        self.assertEqual(by_rules(text), "yo daily report ho, report")
        self.assertEqual(by_rules(text, own_words=["Daily Report", " "]), "yo Daily Report ho, report")

    def test_ordinary_words(self):
        for word in ("weather", "Meetings", "planned", "Parties", "slowly", "doesn’t", "boxes"):
            self.assertTrue(is_ordinary(word), word)
        for word in ("James", "Sarah", "Samsung", "Ahmed", "Emily", "Word", "Friday", "Ram"):
            self.assertFalse(is_ordinary(word), word)
        for name in (name for names in RULES["expected_words"].values() for name in names):
            self.assertFalse(is_ordinary(name), name)

    def test_numbers_become_digits(self):
        self.check({
            "ticket पैँतिस सय रुपियाँ पर्‍यो।": "ticket 3500 rupiya paryo.",
            "एक हजार पाँच सयको": "1500 ko", "दुई हजार असी सालमा": "2080 salma",
            "दस बजे, पचासमा": "10 baje, 50 ma", "छ सय पचास": "650", "१५ हजार": "15000",
            "पाँच लाख पचास हजार": "5 lakh 50000", "बीस\nतीस": "20\n30",
        })

    def test_unclear_and_small_numbers_stay_words(self):
        self.check({
            "एक जना": "ek jana", "मसँग पाँच सय छ।": "masanga 500 cha.",
            "दुई तीन हजार": "dui tin hajar", "10-15 हजार": "10-15 hajar",
            "साढे दस बजे": "sadhe das baje", "साढे तीन हजार": "sadhe tin hajar",
            "सत्र": "satra", "दस पन्ध्र जना": "das pandhra jana",
            "2025 सय": "2025 saya",
        })

    def test_every_number_to_99_is_known(self):
        self.assertEqual(set(NUMBERS.values()), set(range(1, 100)))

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


class Converting(unittest.TestCase):
    def test_it_never_fails(self):
        with self.assertLogs(romanize.log):
            self.assertEqual(convert(TEXT), GOOD)
        with mock.patch.object(romanize, "by_rules", side_effect=OSError), \
                self.assertLogs(romanize.log, "ERROR"):
            self.assertEqual(convert(TEXT), TEXT)


class Setting(unittest.TestCase):
    def test_the_config(self):
        self.assertEqual(Config().write_nepali_as, "romanized")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text('{"write_nepali_as": "klingon"}', "utf-8")
            with self.assertRaisesRegex(ConfigError, "romanized, devanagari"):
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

    def test_devanagari_if_chosen(self):
        self.begin(write_nepali_as="devanagari")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["भोलि meeting छ।"])

    def test_romanized(self):
        self.begin(write_nepali_as="romanized")
        self.dictate()
        self.fake.answer = {"text": "See you tomorrow"}
        self.dictate()
        self.assertEqual(self.injector.pasted, ["bholi meeting cha.", "See you tomorrow."])
        saved = self.read()
        self.assertIn("Romanized in", saved)
        for word in ("bholi", "भोलि"):
            self.assertNotIn(word, saved)

    def test_the_text_is_never_sent_to_groq(self):
        groq = mock.Mock()
        self.begin(write_nepali_as="romanized")
        self.app._cleaner._providers = [groq]
        self.dictate()
        self.assertEqual(self.injector.pasted, ["bholi meeting cha."])
        groq.clean.assert_not_called()

    def test_the_dictionary_knows_both_kinds_of_letters(self):
        self.begin([("cha", "chha"), ("भोलि", "पर्सि")], write_nepali_as="romanized")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["parsi meeting chha."])

    def test_words_of_the_dictionary_keep_their_capital_letters(self):
        self.fake.answer = {"text": "मेरो Daily Report काठमाडौंको Office मा छ"}
        self.begin([("dayly", "Daily Report")], write_nepali_as="romanized")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["mero Daily Report Kathmandu ko office ma cha"])

    def test_changing_it_works_at_once(self):
        self.begin(write_nepali_as="devanagari")
        self.app.change_settings({"write_nepali_as": "romanized"})
        test_app.wait_for(lambda: self.app._config.write_nepali_as == "romanized")
        self.dictate()
        self.assertEqual(self.injector.pasted, ["bholi meeting cha."])


class Measuring(unittest.TestCase):
    def test_score(self):
        from tools.nepali.romanized import score

        rows = [{"id": "1", "nepali": TEXT, "expected": GOOD}]
        result = score(rows, ["Bholi Meeting xa, 10 बजे."])
        self.assertEqual((result["words"], result["right"]), (4, 2))
        self.assertEqual((result["english"], result["english_kept"]), (1, 0))
        self.assertEqual(result["devanagari"], 1)


if __name__ == "__main__":
    unittest.main()
