"""Tests for the pages with the API keys, in a real window. No internet, no real keys."""

import os
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import keyring

import test_settings

from kurakani import cleanup, scribe, settings, settings_window, ui
from kurakani.settings_window import SettingsWindow

SCRIBE_KEY = "sk_" + "0123456789abcdef" * 3
GROQ_KEY = "gsk_test0123456789"


def buttons(widget) -> dict:
    """The buttons that can be seen, by their text."""
    found = {}
    for child in widget.winfo_children():
        if child.winfo_manager():
            if child.winfo_class() == "TButton":
                found[child.cget("text")] = child
            found |= buttons(child)
    return found


@unittest.skipUnless(
    sys.platform == "win32" or sys.platform == "linux" and os.environ.get("DISPLAY"),
    "needs a display",
)
class Keys(unittest.TestCase):
    def setUp(self):
        test_settings.use_memory_keyring(self)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        save = settings.save
        test_settings.patched(
            self, settings, "save", lambda form, only=None: save(form, self.path, only)
        )
        test_settings.patched(self, ui, "bring_to_front", lambda window: None)
        self.tested = []
        test_settings.patched(
            self, settings_window, "ELEVENLABS",
            settings_window.dataclasses.replace(
                settings_window.ELEVENLABS, test=self.fake_test
            ),
        )
        test_settings.patched(
            self, cleanup, "test_groq", lambda speech, clean, key: self.fake_test(key)
        )
        self.answer = cleanup.WORKING
        self.applied = []
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.posted = []

    def fake_test(self, key):
        self.tested.append(key)
        return self.answer

    def open(self, section: str) -> SettingsWindow:
        app = SimpleNamespace(
            state=lambda: {"device": "cpu", "words": [0, 0], "loading": None, "notice": None},
            post=self.posted.append, apply=self.applied.append,
            list_microphones=lambda callback: None, capture_key=lambda callback: None,
        )
        self.window = SettingsWindow(
            self.root, app, settings.read_form(self.path), on_close=lambda: None,
            section=section,
        )
        self.addCleanup(self.window.destroy)
        return self.window

    def seen(self) -> set[str]:
        page = self.window._sections[self.window._section.get()]
        return set(buttons(page))

    def click(self, text: str) -> None:
        buttons(self.window._sections[self.window._section.get()])[text].invoke()

    def wait_for_test(self) -> str:
        test_settings.wait_for(lambda: self.posted)
        self.posted.pop()()
        panel = {"Nepali": "_nepali_key", "Groq": "_groq_key"}[self.window._section.get()]
        return getattr(self.window, panel)._result.cget("text")

    def test_add_change_and_remove(self):
        window = self.open("Nepali")
        self.assertEqual(self.seen(), {"Open elevenlabs.io", "Add key"})
        self.assertFalse(window._nepali_more.winfo_manager())
        self.assertIn("No ElevenLabs key", window._nepali_key._title.cget("text"))

        window._texts["elevenlabs_key"].set(f" {SCRIBE_KEY}\n")
        self.click("Add key")
        self.assertEqual(self.wait_for_test(), "The key works.")
        self.assertEqual(scribe.load_key(), SCRIBE_KEY)
        self.assertEqual((self.applied, self.tested), ([{"elevenlabs_key": True}], [None]))
        self.assertEqual(window._texts["elevenlabs_key"].get(), "")
        self.assertFalse(window.form.changes())
        self.assertEqual(self.seen(), {"Test connection", "Change key", "Remove key"})
        self.assertTrue(window._nepali_more.winfo_manager())
        self.assertEqual(
            window._nepali_key._title.cget("text"), "You have added an ElevenLabs key"
        )

        self.click("Change key")
        self.assertIn("Save key", self.seen())
        window._texts["elevenlabs_key"].set("sk_half")
        self.click("Cancel")
        self.assertNotIn("Save key", self.seen())
        self.assertFalse(window.form.changes())
        self.click("Change key")
        window._texts["elevenlabs_key"].set("sk_" + "f" * 48)
        self.click("Save key")
        self.wait_for_test()
        self.assertEqual(scribe.load_key(), "sk_" + "f" * 48)

        with mock.patch.object(settings_window, "_ask_to_confirm", return_value=False):
            self.click("Remove key")
        self.assertIsNotNone(scribe.load_key())
        with mock.patch.object(settings_window, "_ask_to_confirm", return_value=True):
            self.click("Remove key")
        self.assertIsNone(scribe.load_key())
        self.assertEqual(self.seen(), {"Open elevenlabs.io", "Add key"})
        self.assertFalse(window.form.changes())

    def test_a_wrong_key_is_not_stored(self):
        window = self.open("Nepali")
        window._texts["elevenlabs_key"].set("not a key")
        self.click("Add key")
        self.assertIn("sk_", window._nepali_key._result.cget("text"))
        self.assertIsNone(scribe.load_key())
        self.assertEqual((self.applied, self.tested), ([], []))

    def test_other_changes_wait_for_save(self):
        window = self.open("Groq")
        window._set("preroll_ms", 300)
        window._texts["groq_key"].set(GROQ_KEY)
        self.answer = "Speech: Working\nCleanup: Working"
        self.click("Add key")
        self.assertIn("Speech: Working", self.wait_for_test())
        self.assertEqual(cleanup.load_groq_key(), GROQ_KEY)
        self.assertEqual(self.applied, [{"groq_key": True}])
        self.assertEqual(window.form.changes(), {"preroll_ms": 300})
        self.assertNotEqual(settings.read_form(self.path)["preroll_ms"], 300)

    def test_the_save_button_stores_a_typed_key_too(self):
        window = self.open("Groq")
        window._texts["groq_key"].set(GROQ_KEY)
        self.assertTrue(window._save())
        self.assertEqual(cleanup.load_groq_key(), GROQ_KEY)
        self.assertEqual(self.seen(), {"Test connection", "Change key", "Remove key"})

    def test_a_rejected_key_is_said(self):
        window = self.open("Nepali")
        self.answer = cleanup.KEY_REJECTED
        window._texts["elevenlabs_key"].set(SCRIBE_KEY)
        self.click("Add key")
        self.assertEqual(self.wait_for_test(), cleanup.KEY_REJECTED)

    def test_a_key_that_is_not_used_now(self):
        keyring.set_password(cleanup.KEYRING_SERVICE, scribe.KEYRING_USER, SCRIBE_KEY)
        window = self.open("Nepali")
        window._set("speech_engine", "local")
        self.assertIn("Nepali is off", window._nepali_key._about.cget("text"))


if __name__ == "__main__":
    unittest.main()
