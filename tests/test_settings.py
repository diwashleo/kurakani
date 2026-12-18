"""Tests for the settings: what gets saved, and how the app takes it over.

They need no microphone and show nothing on the screen. They do not use the real
config, the real keychain or the internet.
Run from the project folder: python -m unittest discover tests
"""

import datetime
import json
import logging
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import keyring

from kurakani import audio, cleanup, desktop, main, settings, stats, transcribe
from kurakani.config import Config, ConfigError, load_config
from kurakani.hud import HudLink
from kurakani.tray import Look

if sys.platform == "win32":
    from pynput.keyboard import Key, KeyCode

    from kurakani.hotkey import HotkeyListener

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_app  # noqa: E402
import test_cleanup  # noqa: E402
from test_app import SPOKEN, wait_for  # noqa: E402

NEW_KEY = "new-key-0123456789"


def patched(test: unittest.TestCase, target, name: str, new):
    patch = mock.patch.object(target, name, new)
    test.addCleanup(patch.stop)
    return patch.start()


def use_memory_keyring(test: unittest.TestCase) -> dict:
    """Replace the real keychain. Returns what is saved in the new one."""
    before = keyring.get_keyring()
    test.addCleanup(keyring.set_keyring, before)
    memory = test_cleanup.MemoryKeyring()
    keyring.set_keyring(memory)
    return memory.saved


class Hotkeys(unittest.TestCase):
    def test_modifiers_and_function_keys_are_accepted(self):
        for name in ("ctrl_l", "ctrl_r", "alt_l", "alt_gr", "shift", "shift_r", "cmd",
                     "f1", "f12", "f24"):
            self.assertIsNone(settings.hotkey_problem(name), name)

    def test_other_keys_are_refused_with_a_reason(self):
        for name in (None, "space", "enter", "esc", "tab", "caps_lock", "page_up"):
            self.assertIn(f"Press {settings.HOTKEYS}", settings.hotkey_problem(name))
        self.assertIn("Escape", settings.hotkey_problem("esc"))

    def test_names(self):
        for name, shown in {
            "ctrl_r": "Right Ctrl", "ctrl": "Ctrl", "Alt_Gr": "Right Alt",
            "shift": "Left Shift", "f9": "F9", "a": "A", "caps_lock": "Caps Lock",
        }.items():
            with mock.patch.dict(settings._KEY_NAMES, {"ctrl": "Ctrl", "alt": "Alt"}):
                self.assertEqual(settings.describe_key(name), shown)


@unittest.skipUnless(sys.platform == "win32", "see test_macos.py for the Mac")
class Listener(unittest.TestCase):
    """Feeds keys to the listener without starting it."""

    def setUp(self):
        self.events, self.captured = [], []
        self.hotkey = HotkeyListener(
            "ctrl_r", lambda: self.events.append("press"),
            lambda held: self.events.append("release"),
            lambda: self.events.append("cancel"),
        )

    def tap(self, key):
        self.hotkey._handle_press(key, False)
        self.hotkey._handle_release(key, False)

    def test_choosing_a_key_never_starts_a_dictation(self):
        self.hotkey.capture(self.captured.append)
        for key in (Key.ctrl_r, KeyCode.from_char("a"), Key.space, Key.f8):
            self.tap(key)
        self.assertEqual(self.captured, ["ctrl_r", None, "space", "f8"])
        self.assertEqual(self.events, [])
        self.hotkey.capture(None)
        self.tap(Key.ctrl_r)
        self.assertEqual(self.events, ["press", "release"])

    def test_the_chosen_key_does_nothing_until_it_is_released(self):
        self.hotkey.capture(lambda _: self.hotkey.capture(None))
        self.hotkey._handle_press(Key.ctrl_r, False)
        self.hotkey._handle_press(Key.ctrl_r, False)  # Windows repeats held keys
        self.hotkey._handle_release(Key.ctrl_r, False)
        self.assertEqual(self.events, [])
        self.tap(Key.ctrl_r)
        self.assertEqual(self.events, ["press", "release"])

    def test_change(self):
        self.hotkey.change("f8")
        self.tap(Key.ctrl_r)
        self.assertEqual(self.events, [])
        self.tap(Key.f8)
        self.assertEqual(self.events, ["press", "release"])


class DictionaryRows(unittest.TestCase):
    def test_blanks_and_duplicates_are_refused(self):
        others = [("cloud code", "Claude Code")]
        self.assertIsNone(settings.row_problem(("kura kani", "Kurakani"), others))
        for row in (("", "x"), ("x", "  "), ("...", "x"), ("Cloud  CODE", "x")):
            self.assertIsNotNone(settings.row_problem(row, others), row)

    def test_only_the_edits_are_made(self):
        entries = [
            {"wrong": "a1", "right": "A"},
            {"wrong": "b1", "right": "B", "note": "kept"},
            {"wrong": "c1", "right": "C"},
            "a mistake",
            {"wrong": "new", "right": "added elsewhere"},
        ]
        before = [("a1", "A"), ("b1", "B"), ("c1", "C")]
        after = [("a1", "A"), ("b1", "BB"), ("d1", "D")]
        self.assertEqual(settings.merge_rows(entries, before, after), [
            {"wrong": "a1", "right": "A"},
            {"wrong": "b1", "right": "BB", "note": "kept"},
            "a mistake",
            {"wrong": "new", "right": "added elsewhere"},
            {"wrong": "d1", "right": "D"},
        ])

    def test_a_word_added_in_both_places_is_there_once(self):
        entries = [{"wrong": "x1", "right": "theirs"}]
        self.assertEqual(
            settings.merge_rows(entries, [], [("X1", "mine")]),
            [{"wrong": "X1", "right": "mine"}],
        )


class Saving(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "config.json"
        load_config(self.path)
        self.keys = use_memory_keyring(self)
        self.login = patched(self, desktop, "starts_on_login", mock.Mock(return_value=False))
        self.set_login = patched(self, desktop, "set_start_on_login", mock.Mock())
        self.form = settings.read_form(self.path)

    def data(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def edit_file(self, **changes):
        self.path.write_text(json.dumps(self.data() | changes), encoding="utf-8")

    def save(self):
        return settings.save(self.form, self.path)

    def test_changes_and_going_back(self):
        self.assertEqual(self.form.changes(), {})
        self.form["preroll_ms"] = 10
        self.assertEqual(self.form.changes(), {"preroll_ms": 10})
        self.form["preroll_ms"] = self.form.saved_value("preroll_ms")
        self.assertEqual(self.form.changes(), {})

    def test_only_changed_settings_are_written(self):
        self.edit_file(model="base", my_note="नमस्ते", paste_delay_ms=77)
        self.form["hotkey"] = "f8"
        self.assertEqual(self.save(), ({"hotkey": "f8"}, []))
        data = self.data()
        self.assertEqual(
            (data["hotkey"], data["model"], data["my_note"], data["paste_delay_ms"]),
            ("f8", "base", "नमस्ते", 77),
        )
        self.assertEqual(self.form.changes(), {})
        self.set_login.assert_not_called()

    def test_dictionary_keeps_words_that_were_added_elsewhere(self):
        self.edit_file(
            dictionary=[*self.data()["dictionary"], {"wrong": "else", "right": "Else"}]
        )
        self.form["dictionary"] = [*self.form["dictionary"], ("mine", "Mine")]
        self.assertEqual(self.save()[1], [])
        words = [entry["wrong"] for entry in self.data()["dictionary"]]
        self.assertIn("else", words)
        self.assertIn("mine", words)

    def test_system_default_microphone(self):
        self.form["microphone"] = "USB"
        self.save()
        self.assertEqual(load_config(self.path).microphone, "USB")
        self.form["microphone"] = ""
        self.save()
        self.assertEqual(load_config(self.path).microphone, "")

    def test_damaged_file_is_left_alone(self):
        self.path.write_text("{ broken", encoding="utf-8")
        self.form["hotkey"] = "f8"
        done, errors = self.save()
        self.assertEqual(done, {})
        self.assertIn("not saved", errors[0])
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{ broken")
        self.assertEqual(self.form.changes(), {"hotkey": "f8"})
        with self.assertRaises(ConfigError):
            settings.read_form(self.path)

    def test_the_saved_key_never_reaches_the_form(self):
        self.keys[cleanup.KEYRING_SERVICE, cleanup.KEYRING_USER] = NEW_KEY
        form = settings.read_form(self.path)
        self.assertTrue(form.has_key)
        self.assertNotIn(NEW_KEY, repr(vars(form)))
        form["hotkey"] = "f8"
        settings.save(form, self.path)  # an empty field keeps the key
        self.assertEqual(list(self.keys.values()), [NEW_KEY])

    def test_new_key_is_only_stored_in_the_keychain(self):
        self.form["groq_key"] = NEW_KEY
        done, errors = self.save()
        self.assertEqual((done, errors), ({"groq_key": True}, []))
        self.assertEqual(list(self.keys.values()), [NEW_KEY])
        self.assertNotIn(NEW_KEY, self.path.read_text(encoding="utf-8"))
        self.assertNotIn(NEW_KEY, repr(vars(self.form)))
        self.assertTrue(self.form.has_key)

        self.form["remove_key"] = True
        self.assertEqual(self.save()[0], {"groq_key": True})
        self.assertEqual(self.keys, {})
        self.assertFalse(self.form.has_key)

    def test_keychain_error_does_not_show_the_key(self):
        self.form["groq_key"] = NEW_KEY
        error = RuntimeError(f"cannot store {NEW_KEY}")
        with mock.patch.object(keyring, "set_password", side_effect=error):
            done, errors = self.save()
        self.assertEqual(done, {})
        self.assertIn("not changed", errors[0])
        self.assertNotIn(NEW_KEY, errors[0])
        self.assertEqual(self.form["groq_key"], NEW_KEY)

    def test_problems_before_saving(self):
        self.assertIsNone(settings.problem_in(self.form))
        self.form["groq_model"] = " "
        self.assertIn("Groq", settings.problem_in(self.form))
        self.form["groq_model"] = "x"
        self.form["groq_key"] = "two words"
        self.assertIn("API key", settings.problem_in(self.form))

    def test_start_on_login(self):
        self.form["login_start"] = True
        self.set_login.side_effect = OSError("denied")
        self.assertIn("denied", self.save()[1][0])
        self.assertEqual(self.form.changes(), {"login_start": True})
        self.set_login.side_effect = None
        self.assertEqual(self.save(), ({}, []))
        self.set_login.assert_called_with(True)
        self.assertEqual(self.form.changes(), {})

    def test_value_that_the_app_set_back(self):
        self.form["model"] = "medium"
        self.save()
        self.assertTrue(self.form.changed_elsewhere("model", "small"))
        self.assertEqual((self.form["model"], self.form.changes()), ("small", {}))
        self.form["model"] = "base"
        self.assertFalse(self.form.changed_elsewhere("model", "tiny"))
        self.assertEqual(self.form.changes(), {"model": "base"})


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class LoginStart(unittest.TestCase):
    """Uses registry keys of its own, not the real ones."""

    def setUp(self):
        import winreg

        self.winreg = winreg
        for name in ("_RUN_KEY", "_APPROVED_KEY"):
            key = rf"Software\KurakaniTest{name}"
            patched(self, desktop, name, key)
            winreg.CreateKey(winreg.HKEY_CURRENT_USER, key).Close()
            self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, key)

    def open(self, name):
        return self.winreg.OpenKey(
            self.winreg.HKEY_CURRENT_USER, name, access=self.winreg.KEY_ALL_ACCESS
        )

    def test_on_and_off(self):
        self.assertFalse(desktop.starts_on_login())
        desktop.set_start_on_login(False)  # nothing to remove
        desktop.set_start_on_login(True)
        self.assertTrue(desktop.starts_on_login())
        with self.open(desktop._RUN_KEY) as key:
            command = self.winreg.QueryValueEx(key, desktop.APP_TITLE)[0]
        self.assertIn("pythonw.exe", command)
        self.assertTrue(command.rstrip('"').endswith("start_kurakani.pyw"))
        desktop.set_start_on_login(False)
        self.assertFalse(desktop.starts_on_login())

    def test_switched_off_in_task_manager(self):
        desktop.set_start_on_login(True)
        with self.open(desktop._APPROVED_KEY) as key:
            self.winreg.SetValueEx(
                key, desktop.APP_TITLE, 0, self.winreg.REG_BINARY, b"\x03" + bytes(11)
            )
        self.assertFalse(desktop.starts_on_login())
        desktop.set_start_on_login(True)
        self.assertTrue(desktop.starts_on_login())


class WordCounts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "stats.json"

    def test_only_numbers_are_stored(self):
        stats.WordCount(self.path).add(SPOKEN)
        words = stats.WordCount(self.path)
        words.add("one two")
        self.assertEqual(words.counts(), (8, 8))
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(saved.pop("day"), datetime.date.today().isoformat())
        self.assertEqual(saved, {"today": 8, "total": 8})

    def test_a_new_day(self):
        words = stats.WordCount(self.path)
        words.add("one two")
        with mock.patch.object(stats, "_today", lambda: "2999-01-01"):
            self.assertEqual(words.counts(), (0, 2))
            words.add("three")
            self.assertEqual(words.counts(), (1, 3))

    def test_damaged_file(self):
        self.path.write_text("[1", encoding="utf-8")
        with self.assertLogs("kurakani.stats", "WARNING"):
            words = stats.WordCount(self.path)
        self.assertEqual(words.counts(), (0, 0))


APIS = [{"name": "MME", "devices": [0, 1]}, {"name": "Windows WASAPI", "devices": [2, 3, 4]}]
DEVICES = [
    {"name": name, "max_input_channels": channels, "hostapi": api, "index": index}
    for index, (name, channels, api) in enumerate([
        ("Microsoft Sound Mapper", 2, 0), ("USB", 2, 0),
        ("USB", 1, 1), ("Speakers", 0, 1), ("Built-in", 2, 1),
    ])
]


class Microphones(unittest.TestCase):
    def setUp(self):
        patched(self, sys, "platform", "win32")
        patched(self, audio.sd, "query_hostapis",
                lambda index=None: APIS if index is None else APIS[index])
        patched(self, audio.sd, "query_devices", lambda *_, **__: DEVICES)

    def test_each_is_listed_once(self):
        self.assertEqual(audio.microphone_names(), ["USB", "Built-in"])

    def test_found_by_name(self):
        self.assertEqual(audio._named_input_device("USB")["index"], 2)
        self.assertIsNone(audio._named_input_device("Speakers"))
        self.assertIsNone(audio._named_input_device("Gone"))


class ConnectionTest(test_cleanup.Tiers):
    """With the fake server of the cleanup tests."""

    def groq_result(self, model="openai/gpt-oss-20b", key=NEW_KEY):
        return cleanup.test_groq(model, key)

    def test_groq_uses_the_typed_values(self):
        self.assertEqual(self.groq_result("typed-model"), cleanup.WORKING)
        _, headers, body = self.groq.requests[-1]
        self.assertEqual(headers["Authorization"], f"Bearer {NEW_KEY}")
        self.assertEqual(body["model"], "typed-model")
        self.assertEqual(self.groq_result(key=None), cleanup.WORKING)
        self.assertIn(test_cleanup.FAKE_KEY, self.groq.requests[-1][1]["Authorization"])

    def test_groq_results(self):
        for status, error, result in (
            (401, {}, cleanup.KEY_REJECTED), (404, {}, cleanup.NO_MODEL),
            (400, {"message": "x", "code": "model_decommissioned"}, cleanup.NO_MODEL),
            (429, {}, cleanup.LIMIT_REACHED),
            (500, {"message": "oops"}, "Not working: HTTP 500: oops"),
        ):
            self.groq.status, self.groq.error = status, {"error": error}
            self.assertEqual(self.groq_result(), result)
        self.groq.close()
        self.assertEqual(self.groq_result(), cleanup.CANNOT_CONNECT)

    def test_groq_without_a_usable_key_sends_nothing(self):
        self.no_key()
        self.assertEqual(self.groq_result(key=None), "No key saved")
        self.assertEqual(self.groq_result(key="two words"), cleanup.KEY_REJECTED)
        self.assertEqual(self.groq.requests, [])

    def test_ollama_results(self):
        self.assertEqual(cleanup.test_ollama("llama3.2:3b"), cleanup.WORKING)
        self.assertEqual(cleanup.test_ollama("other"), cleanup.NO_MODEL)
        self.no_ollama()
        self.assertEqual(cleanup.test_ollama("llama3.2:3b"), cleanup.CANNOT_CONNECT)


# Only the new tests, not the inherited ones again.
for name in dir(test_cleanup.Tiers):
    if name.startswith("test_"):
        setattr(ConnectionTest, name, None)


class FakePreview:
    def __init__(self, *_):
        self.closed = False

    def start(self, *_):
        pass

    def stop(self):
        return None

    def close(self):
        self.closed = True


class LiveChanges(test_app.RunningApp):
    def setUp(self):
        super().setUp()
        self.link = HudLink()
        self.config_path = self.path.with_name("config.json")
        load_config(self.config_path)
        self.app = self.new_app(Config(cleanup_tier="rules", live_preview=False, model="small"))
        self.load.side_effect = lambda name, *_: name
        self.preview = mock.Mock(side_effect=FakePreview)
        patch = mock.patch.dict(sys.modules, {"kurakani.preview": mock.Mock(Preview=self.preview)})
        patch.start()
        self.addCleanup(patch.stop)

    def change(self, **changes):
        self.config_path.write_text(
            json.dumps(json.loads(self.config_path.read_text("utf-8")) | changes), "utf-8"
        )
        self.app.change_settings(changes)

    def saved(self, name):
        return json.loads(self.config_path.read_text("utf-8"))[name]

    def in_use(self):
        return self.use.call_args.args[0]

    def test_simple_settings(self):
        self.start()
        self.change(hotkey="f8", preroll_ms=100, hud_enabled=False, microphone="USB",
                    cleanup_tier="off", dictionary=[("a", "b")])
        wait_for(lambda: self.app._cleaner._tier == "off")
        self.assertEqual(self.hotkey.key, "f8")
        self.assertIn("preroll 100", self.recorder.calls)
        self.assertEqual(self.recorder.microphone, "USB")
        self.assertIn("reopen", self.recorder.calls)
        self.assertIsNone(self.app._hud)
        self.assertIsNone(self.recorder.on_level)
        self.change(hud_enabled=True)
        wait_for(lambda: self.app._hud is self.link)
        self.assertIn("F8", self.app.status().text)

    def test_changes_wait_for_the_dictation(self):
        self.start()
        self.app._on_press()
        self.change(hotkey="f8")
        time.sleep(0.7)
        self.assertIsNone(self.hotkey.key)
        self.app._on_release(1.0)
        wait_for(lambda: self.hotkey.key == "f8")
        self.assertEqual(len(self.injector.pasted), 1)

    def test_old_model_works_until_the_new_one_is_ready(self):
        self.start()
        go = threading.Event()

        def load(name, language, compute_type, progress):
            progress(0.25)
            go.wait(5)
            return name

        self.load.side_effect = load
        self.change(model="large-v3-turbo")
        wait_for(lambda: self.app.loading and self.app.loading.share == 0.25)
        self.assertIn("large-v3-turbo", self.app.loading.text)
        self.assertIn("25%", self.app.status().text)
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)
        self.assertEqual(self.in_use(), "small")
        go.set()
        wait_for(lambda: self.app.notice)
        self.assertEqual(self.in_use(), "large-v3-turbo")
        self.assertIsNone(self.app.loading)

    def test_failed_model_goes_back(self):
        self.start()
        self.load.side_effect = OSError("offline")
        self.change(model="large-v3-turbo")
        wait_for(lambda: self.app.notice)
        self.assertEqual(self.app.notice.undone, {"model": "small"})
        self.assertEqual(self.saved("model"), "small")
        self.assertEqual(self.in_use(), "small")
        self.assertIn("offline", self.shown[-1])
        self.change(model="large-v3-turbo")  # asking again gets an answer again
        wait_for(lambda: len(self.shown) == 2)

    def test_last_chosen_model_wins(self):
        self.start()
        go = threading.Event()
        self.load.side_effect = lambda name, *_: (name == "medium" or go.wait(5)) and name
        self.change(model="large-v3-turbo")
        wait_for(lambda: self.app.loading)
        self.change(model="medium")
        wait_for(lambda: self.app.notice)
        go.set()
        time.sleep(0.7)
        self.assertEqual(self.in_use(), "medium")
        self.change(model="large-v3-turbo")
        wait_for(lambda: self.in_use() == "large-v3-turbo")

    def test_model_changed_while_the_first_one_loads(self):
        go = threading.Event()
        self.addCleanup(go.set)
        progress = []

        def load(name, language, compute_type, report):
            progress.append(report)
            return name if name == "medium" else go.wait(5) and name

        self.load.side_effect = load
        self.start(ready=False)
        wait_for(lambda: self.load.called)
        self.change(model="medium")
        wait_for(lambda: self.app.status().look is Look.IDLE)
        self.assertEqual(self.in_use(), "medium")
        progress[0](0.5)  # the abandoned download must not change anything
        self.assertIs(self.app.status().look, Look.IDLE)

    def test_live_preview_on_and_off(self):
        self.start()
        self.change(live_preview=True)
        wait_for(lambda: self.link.preview_on)
        preview = self.app._preview
        self.change(hud_enabled=False)  # it is shown in the HUD
        wait_for(lambda: preview.closed)
        self.assertFalse(self.link.preview_on)
        self.change(hud_enabled=True)
        wait_for(lambda: self.link.preview_on)
        self.assertEqual(self.preview.call_count, 2)

    def test_failed_live_preview_is_switched_off(self):
        self.start()
        self.preview.side_effect = OSError("offline")
        self.change(live_preview=True)
        wait_for(lambda: self.app.notice)
        self.assertIs(self.saved("live_preview"), False)
        self.assertFalse(self.app._config.live_preview)
        self.assertIn("offline", self.shown[0])
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)

    def test_preview_changed_while_it_loads_at_startup(self):
        self.app = self.new_app(Config(cleanup_tier="rules", live_preview=True, model="small"))
        go = threading.Event()
        self.preview.side_effect = lambda *_: go.wait(5) and FakePreview()
        self.start(ready=False)
        wait_for(lambda: self.preview.called)
        self.change(live_preview=False, model="large-v3-turbo")
        wait_for(lambda: not self.app._config.live_preview)
        go.set()
        wait_for(lambda: self.app.notice)
        self.assertIsNone(self.app._preview)
        self.assertEqual(self.in_use(), "large-v3-turbo")

    def test_missing_microphone_is_replaced_and_reported_once(self):
        self.app = self.new_app(Config(cleanup_tier="rules", microphone="USB"))
        self.recorder.microphone = "USB"
        self.recorder.microphone_missing = True
        self.start()
        names = []
        self.patch(main, "microphone_names", lambda: ["Built-in"])
        self.app.list_microphones(names.extend)
        wait_for(lambda: names)
        self.assertEqual(len(self.shown), 1)
        self.assertIn("USB is not available", self.shown[0])
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)

    def test_listing_microphones_while_muted_keeps_it_off(self):
        self.start()
        self.app.toggle_mute()
        wait_for(lambda: self.app._microphone_off)
        names = []
        self.patch(main, "microphone_names", lambda: ["Built-in"])
        self.app.list_microphones(names.extend)
        wait_for(lambda: names)
        self.assertNotIn("reopen", self.recorder.calls)

    def test_only_pasted_words_are_counted(self):
        self.start()
        self.dictate()
        self.assertEqual(self.app.words(), (6, 6))
        self.injector.error = RuntimeError("no")
        self.dictate()
        self.assertEqual(self.app.words(), (6, 6))
        self.assertNotIn("banana", self.words.read_text("utf-8"))

    def test_settings_do_not_put_text_or_keys_in_the_log(self):
        self.start()
        self.change(cleanup_tier="off", groq_model="m")
        self.app.change_settings({"groq_key": True})
        wait_for(lambda: self.app._cleaner._tier == "off")
        self.assertIn("Changed settings: cleanup_tier, groq_model", self.read())


for name in dir(test_app.RunningApp):
    if name.startswith("test_"):
        setattr(LiveChanges, name, None)


class ModelFolder(unittest.TestCase):
    def test_names_match_faster_whisper(self):
        from faster_whisper.utils import _MODELS

        for name in settings.MODELS:
            self.assertEqual(transcribe._repo(name), _MODELS[name])

    def test_is_downloaded(self):
        with tempfile.TemporaryDirectory() as folder:
            patched(self, transcribe, "MODEL_DIR", Path(folder))
            self.assertFalse(transcribe.is_downloaded("small"))
            marker = Path(folder) / "Systran--faster-whisper-small" / ".complete"
            marker.parent.mkdir()
            self.assertFalse(transcribe.is_downloaded("small"))
            marker.touch()
            self.assertTrue(transcribe.is_downloaded("small"))

    def test_window_side_does_not_load_the_model_library(self):
        code = (
            "import sys; from kurakani import settings, transcribe;"
            "[transcribe.is_downloaded(name) for name in (*settings.MODELS, 'base')];"
            "print('faster_whisper' in sys.modules, 'vosk' in sys.modules)"
        )
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=desktop.PROJECT,
            capture_output=True, text=True,
        )
        self.assertEqual(result.stdout.split(), ["False", "False"])


if __name__ == "__main__":
    logging.disable()
    unittest.main()
