"""Tests for cutting off words that a speech model repeats without end."""

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import test_app  # noqa: E402

from kurakani.config import Config  # noqa: E402
from kurakani.repeats import cut_runaway  # noqa: E402
from kurakani.transcribe import Heard  # noqa: E402


class Repeats(unittest.TestCase):
    def test_runaway(self):
        for text, expected in (
            ("हजुर" + "PCR" * 708, "हजुरPCR"),
            ("हजुर" + "PCR" * 708 + "PC", "हजुरPCR"),
            ("हजुर " + "PCR " * 300, "हजुर PCR "),
            ("मा अलि नर्वस छु" + "ु" * 30, "मा अलि नर्वस छु"),
            ("Well, " + "no, " * 40 + "no. Fine.", "Well, no. Fine."),
            ("Well " + "no " * 40 + "nothing", "Well no nothing"),
            ("So " + "no " * 40 + "nothing", "So no nothing"),
            ("Yes " * 40 + "I will", "Yes I will"),
            ("I said " + "go " * 40 + "and left", "I said go and left"),
            ("Hi. " + "Thank you for watching. " * 9, "Hi. Thank you for watching. "),
            ("Thank you all " * 9 + "thank you", "Thank you all"),
            ("no," * 40 + "no", "no"),
            ("a " * 50 + "b " * 50 + "end", "a b end"),
        ):
            self.assertEqual(cut_runaway(text), expected)

    def test_what_people_say_stays(self):
        for text in (
            "", "No, no, no, no, no!", "ha" * 12, "very " * 10 + "good", "बिस्तारै बिस्तारै जाऊ",
            "ठिकै छ, म-म-म 5 मिनेटमा तल झर्छु।", "1" + "0" * 40, "0 " * 30 + "1", "." * 60,
            "- " * 40, "one two three " * 5 + "go",
        ):
            self.assertEqual(cut_runaway(text), text)

    def test_long_texts_are_quick(self):
        text = " ".join(f"word{n} and then some more" for n in range(400))
        started = time.perf_counter()
        self.assertEqual(cut_runaway(text), text)
        self.assertLess(time.perf_counter() - started, 1)


class Dictating(test_app.AppHarness):
    def test_with_every_speech_engine(self):
        app = self.new_app(Config(clean_up_text=False))
        app._hear_with_scribe = lambda audio: None
        app._hear = lambda audio, hint: Heard("See you" + " soon" * 200, 0.0)
        self.app = app
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["See you soon"])


if __name__ == "__main__":
    unittest.main()
