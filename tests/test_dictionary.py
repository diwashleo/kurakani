"""Tests for the personal dictionary.

Run from the project folder: python -m unittest discover tests
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kurakani import dictionary, main
from kurakani.config import Config, load_config
from kurakani.dictionary import (
    Dictionary,
    add_word,
    apply_dictionary,
    list_words,
    remove_word,
)

PIE = ("pie torch", "PyTorch")
CLOUD = ("cloud code", "Claude Code")


def entries(*pairs: tuple[str, str]) -> list[dict]:
    return [{"wrong": wrong, "right": right} for wrong, right in pairs]


class Matching(unittest.TestCase):
    def check(self, pairs: list[tuple[str, str]], cases: dict[str, str]) -> None:
        for text, expected in cases.items():
            with self.subTest(text):
                self.assertEqual(apply_dictionary(text, entries(*pairs))[0], expected)

    def test_case_of_the_wrong_form_is_ignored(self):
        self.check([PIE], {
            "I use pie torch.": "I use PyTorch.",
            "I use Pie Torch.": "I use PyTorch.",
            "I use PIE TORCH.": "I use PyTorch.",
        })
        self.check([("PIE Torch", "PyTorch")], {"pie torch": "PyTorch"})
        self.check([("élan", "Elan")], {"ÉLAN": "Elan"})

    def test_right_form_is_written_exactly(self):
        self.check([("i phone", "iPhone"), ("num pie", "numpy")], {
            "I phone sales are up. Num pie is fast.": "iPhone sales are up. numpy is fast.",
            "I PHONE": "iPhone",
        })

    def test_symbols_are_plain_text(self):
        self.check([("see plus plus", r"C++ \1 \g<0> $1 .*")], {
            "see plus plus now": r"C++ \1 \g<0> $1 .* now",
        })
        self.check([("c++", "C++"), ("a.b", "X"), ("node.js", "Node.js")], {
            "c++ and node.js, axb, a.b": "C++ and Node.js, axb, X",
            "ccc": "ccc",
        })

    def test_whole_words_only(self):
        self.check([("flow", "Flo")], {
            "flower workflow flows flow2 2flow": "flower workflow flows flow2 2flow",
            "flow": "Flo",
            "the flow, the workflow": "the Flo, the workflow",
        })
        self.check([CLOUD], {"cloud codes": "cloud codes", "icloud code": "icloud code"})

    def test_contractions_are_whole_words(self):
        self.check([("don", "Don"), ("t", "Tea"), ("won", "KRW")], {
            "I don't, don’t, won't": "I don't, don’t, won't",
            "ask don": "ask Don",
        })
        self.check([("open ai", "OpenAI")], {"l'open ai": "l'OpenAI"})

    def test_space_or_one_hyphen_between_words(self):
        self.check([PIE], {
            "pie-torch": "PyTorch",
            "pie    torch": "PyTorch",
            "pie\ttorch": "PyTorch",
            "pie\ntorch": "PyTorch",
            "pie torch": "PyTorch",
            "pie‑torch": "PyTorch",  # the hyphen that some models write
            "pie--torch": "pie--torch",
            "pietorch": "pietorch",
            "pie, torch": "pie, torch",
            "pie. Torch": "pie. Torch",
        })
        self.check([("e-mail", "email")], {"e mail, E-mail": "email, email"})

    def test_what_follows_is_kept(self):
        self.check([CLOUD], {
            "cloud code's": "Claude Code's",
            "cloud code’s": "Claude Code’s",
            "cloud code.": "Claude Code.",
            "(cloud code)": "(Claude Code)",
            "\"cloud code\", 'cloud code'!": "\"Claude Code\", 'Claude Code'!",
            "cloud code-based": "Claude Code-based",
            "cloud code...": "Claude Code...",
        })

    def test_longest_match_first(self):
        pairs = [("cloud", "Claude"), CLOUD, ("code", "Kode"), ("cloud code max", "CCM")]
        for order in (pairs, pairs[::-1]):
            self.check(order, {
                "cloud code": "Claude Code",
                "cloud code max": "CCM",
                "cloud and code": "Claude and Kode",
            })
        # Also when the longer one starts later.
        self.check([("big pie", "X"), ("pie torch lightning", "PL")], {
            "big pie torch lightning": "big PL",
        })

    def test_single_pass(self):
        self.check([("a", "b"), ("b", "c"), ("c", "a")], {"a b c": "b c a"})
        self.check([("torch", "pie torch"), PIE], {"torch": "pie torch"})

    def test_nepali(self):
        self.check([("राम", "RAM")], {
            "राम्रो": "राम्रो",
            "रामो रामी": "रामो रामी",  # a vowel sign follows
            "राम आयो। राम।": "RAM आयो। RAM।",
            "सीताराम": "सीताराम",
        })
        self.check([("काठमाडौ", "काठमाडौं")], {
            "काठमाडौ राम्रो छ": "काठमाडौं राम्रो छ",
            "काठमाडौं राम्रो छ": "काठमाडौं राम्रो छ",
        })

    def test_combining_marks_and_joiners_belong_to_words(self):
        self.check([("cafe", "CAFE")], {"café": "café"})
        self.check([("می", "X")], {"می‌خواهم": "می‌خواهم", "می": "X"})

    def test_replacements_are_returned_in_order(self):
        text = "Cloud code runs pie-torch. PyTorch, cloud code."
        self.assertEqual(
            apply_dictionary(text, entries(PIE, CLOUD, ("pytorch", "PyTorch"))),
            (
                "Claude Code runs PyTorch. PyTorch, Claude Code.",
                [
                    ("Cloud code", "Claude Code"),
                    ("pie-torch", "PyTorch"),
                    # PyTorch was already right, so it is not reported.
                    ("cloud code", "Claude Code"),
                ],
            ),
        )

    def test_nothing_to_do(self):
        self.assertEqual(apply_dictionary("hello", []), ("hello", []))
        self.assertEqual(apply_dictionary("", entries(PIE)), ("", []))

    def test_invalid_entries_are_ignored(self):
        bad = [
            None, "pie", {}, {"wrong": "x"}, {"right": "x"}, {"wrong": "", "right": "x"},
            {"wrong": "x", "right": "  "}, {"wrong": 5, "right": "x"},
            {"wrong": "...", "right": "x"},
        ]
        self.assertEqual(
            apply_dictionary("x 5 ... pie torch", bad + entries(PIE))[0],
            "x 5 ... PyTorch",
        )

    def test_later_duplicate_wins(self):
        self.check([("pie torch", "Old"), ("Pie-Torch", "New")], {"pie torch": "New"})


class WithConfigFile(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        self.clock = 1_000_000_000

    def write(self, text: str) -> None:
        self.path.write_text(text, encoding="utf-8")
        # Two writes within one tick of the file clock would look the same.
        self.clock += 1
        os.utime(self.path, (self.clock, self.clock))

    def save(self, words: object, **settings) -> None:
        self.write(json.dumps({"dictionary": words, **settings}))

    def saved(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def quiet(self, function, *arguments) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = function(*arguments, self.path)
        return code, output.getvalue()


class Storage(WithConfigFile):
    def test_examples_are_added_if_the_setting_is_missing(self):
        self.write('{"model": "small", "live_preview": true}')
        load_config(self.path)
        self.assertEqual(self.saved()["dictionary"], entries(PIE, CLOUD))
        self.assertEqual(self.saved()["model"], "small")
        self.assertIs(self.saved()["live_preview"], True)

    def test_deleted_examples_stay_deleted(self):
        for words in ([], entries(("a", "b"))):
            self.save(words)
            load_config(self.path)
            load_config(self.path)
            self.assertEqual(self.saved()["dictionary"], words)

    def test_a_bad_dictionary_does_not_stop_the_start(self):
        for words in ("oops", [1, {"wrong": ""}], None):
            with self.subTest(words):
                self.save(words)
                self.assertIsInstance(load_config(self.path), Config)
                self.assertEqual(self.saved()["dictionary"], words)


class Commands(WithConfigFile):
    def test_add_update_remove(self):
        self.save([], model="small")
        self.assertEqual(self.quiet(add_word, "cube control", "kubectl")[0], 0)
        self.assertEqual(self.saved()["dictionary"], entries(("cube control", "kubectl")))
        code, output = self.quiet(add_word, "Cube-Control", "KubeCtl")
        self.assertEqual((code, output), (0, 'Updated: "Cube-Control" -> "KubeCtl"\n'))
        self.assertEqual(self.saved()["dictionary"], entries(("cube control", "KubeCtl")))
        self.assertEqual(self.quiet(remove_word, "CUBE CONTROL")[0], 0)
        self.assertEqual(self.saved()["dictionary"], [])
        self.assertEqual(self.quiet(remove_word, "cube control")[0], 1)
        self.assertEqual(self.saved()["model"], "small")
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["config.json"])

    def test_other_entries_and_settings_are_kept(self):
        words = [{"wrong": "a", "right": "b", "note": "mine"}, "broken"]
        self.save(words, my_note="x", hotkey="f9")
        self.quiet(add_word, "c", "d")
        self.assertEqual(self.saved()["dictionary"], words + entries(("c", "d")))
        self.assertEqual(list(self.saved())[:3], ["dictionary", "my_note", "hotkey"])

    def test_non_english_text_stays_readable(self):
        self.save([])
        self.quiet(add_word, "काठमाडौ", "काठमाडौं")
        self.assertIn('"काठमाडौं"', self.path.read_text(encoding="utf-8"))
        self.assertIn('"काठमाडौ" -> "काठमाडौं"', self.quiet(list_words)[1])

    def test_blank_words_are_refused(self):
        self.save([])
        for wrong, right in (("", "x"), ("x", " "), ("...", "x")):
            self.assertEqual(self.quiet(add_word, wrong, right)[0], 1)
        self.assertEqual(self.saved()["dictionary"], [])

    def test_first_use_creates_the_file(self):
        self.assertIn('"pie torch" -> "PyTorch"', self.quiet(list_words)[1])
        self.quiet(add_word, "a", "b")
        self.assertEqual(self.saved()["dictionary"], entries(PIE, CLOUD, ("a", "b")))

    def test_file_with_a_mistake_is_not_overwritten(self):
        for text in ('{\n  "model": "small",\n  oops\n}', '{"dictionary": "x"}'):
            self.write(text)
            for command in ((add_word, "a", "b"), (remove_word, "a"), (list_words,)):
                code, output = self.quiet(*command)
                self.assertEqual(code, 1)
                self.assertIn("line 3" if "oops" in text else "must be a list", output)
            # The setting that is missing may be added, but this stays as it was.
            self.assertIn('"x"' if "oops" not in text else "oops",
                          self.path.read_text(encoding="utf-8"))

    def test_failed_save_keeps_the_original(self):
        self.save([])
        load_config(self.path)
        before = self.path.read_bytes()
        with mock.patch("os.replace", side_effect=PermissionError("in use")):
            code, output = self.quiet(add_word, "a", "b")
        self.assertEqual(code, 1)
        self.assertIn("in use", output)
        self.assertEqual(self.path.read_bytes(), before)

    def test_command_line(self):
        self.save([])
        for arguments, expected in (
            (["--add-word", "pie torch", "PyTorch"], 'Added: "pie torch" -> "PyTorch"'),
            (["--list-words"], '"pie torch" -> "PyTorch"'),
            (["--remove-word", "pie torch"], 'Removed: "pie torch"'),
            (["--list-words"], "The dictionary is empty."),
        ):
            output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
            with (
                mock.patch("sys.argv", ["kurakani", *arguments]),
                mock.patch.object(
                    main, arguments[0][2:].replace("-", "_"),
                    lambda *a, f=getattr(
                        dictionary, arguments[0][2:].replace("-", "_")
                    ): f(*a, self.path),
                ),
                contextlib.redirect_stdout(output),
            ):
                self.assertEqual(main.main(), 0)
            output.seek(0)
            self.assertEqual(output.read().strip(), expected)


class LiveReload(WithConfigFile):
    def correct(self, words: Dictionary, text: str) -> tuple[str, str]:
        """Returns the corrected text and everything that was logged."""
        with self.assertLogs("kurakani.dictionary", "INFO") as logs:
            dictionary.log.info("start")
            result = words.correct(text)
        return result, "\n".join(logs.output[1:])

    def test_replacements_are_logged(self):
        self.save(entries(CLOUD))
        result, output = self.correct(Dictionary(self.path), "use cloud code")
        self.assertEqual(result, "use Claude Code")
        self.assertIn('Dictionary: "cloud code" -> "Claude Code"', output)

    def test_new_words_work_at_once(self):
        self.save([])
        words = Dictionary(self.path)
        self.assertEqual(self.correct(words, "pie torch"), ("pie torch", ""))
        self.quiet(add_word, "pie torch", "PyTorch")
        self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")
        self.quiet(remove_word, "pie torch")
        self.assertEqual(self.correct(words, "pie torch")[0], "pie torch")

    def test_unchanged_file_is_not_read_again(self):
        self.save(entries(PIE))
        words = Dictionary(self.path)
        with mock.patch.object(dictionary, "read_data", side_effect=AssertionError):
            self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")

    def test_mistake_keeps_the_last_good_dictionary(self):
        self.save(entries(PIE))
        words = Dictionary(self.path)
        broken = '{\n  "model": "base",\n  "dictionary": [\n    {"wrong" "x"}\n  ]\n}'
        self.write(broken)
        result, output = self.correct(words, "pie torch")
        self.assertEqual(result, "PyTorch")
        self.assertIn("line 4", output)
        self.assertEqual(self.path.read_text(encoding="utf-8"), broken)
        self.save(entries(CLOUD))
        self.assertEqual(self.correct(words, "cloud code")[0], "Claude Code")

    def test_other_problems_keep_the_last_good_dictionary(self):
        self.save(entries(PIE))
        words = Dictionary(self.path)
        self.save("oops")
        self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")
        self.path.write_bytes(b'{\n"model": "caf\xe9"}')
        result, output = self.correct(words, "pie torch")
        self.assertEqual(result, "PyTorch")
        self.assertIn("line 2", output)
        self.path.unlink()
        self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")
        self.assertFalse(self.path.exists())

    def test_locked_file_is_tried_again(self):
        self.save([])
        words = Dictionary(self.path)
        self.save(entries(PIE))
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            self.assertIn("locked", self.correct(words, "pie torch")[1])
        self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")

    def test_bad_entries_are_reported_and_skipped(self):
        self.save([{"wrong": "", "right": "x"}, 5, *entries(PIE)])
        with self.assertLogs("kurakani.dictionary", "WARNING") as logs:
            words = Dictionary(self.path)
        self.assertEqual(len(logs.output), 2)
        self.assertIn('entry 1 skipped: "wrong" is blank', logs.output[0])
        self.assertEqual(self.correct(words, "pie torch")[0], "PyTorch")

    def test_any_error_leaves_the_text_alone(self):
        self.save(entries(PIE))
        words = Dictionary(self.path)
        with mock.patch.object(dictionary, "apply_dictionary", side_effect=RuntimeError):
            self.assertEqual(self.correct(words, "pie torch")[0], "pie torch")


if __name__ == "__main__":
    unittest.main()
