"""Tests for the Mac version. Most of them only run on a Mac.

They need no permission, do not touch the real clipboard or login start, and show nothing.
Run from the project folder: python -m unittest discover tests
"""

import queue
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kurakani import desktop, keys_macos, permissions, settings
from kurakani.config import Config
from kurakani.main import App
from kurakani.tray import Look, Status

IS_MAC = sys.platform == "darwin"
RIGHT_OPTION, LEFT_OPTION, A, SPACE, F8, SHIFT = 61, 58, 0, 49, 100, 56


class Keys(unittest.TestCase):
    def test_every_name_has_a_code(self):
        self.assertEqual(keys_macos.code_of("alt_r"), RIGHT_OPTION)
        self.assertEqual(keys_macos.code_of("Alt_Gr"), RIGHT_OPTION)
        for code, name in keys_macos.NAMES.items():
            self.assertEqual(keys_macos.code_of(name), code)
        with self.assertRaises(ValueError):
            keys_macos.code_of("f24")

    def test_left_and_right_modifiers_are_told_apart(self):
        option, left, right = 0x080000, 0x20, 0x40
        down = keys_macos.modifier_is_down
        self.assertTrue(down(RIGHT_OPTION, option | right))
        self.assertTrue(down(RIGHT_OPTION, option))  # a tool that names no side
        self.assertTrue(down(RIGHT_OPTION, option | left | right))
        self.assertFalse(down(RIGHT_OPTION, option | left))
        self.assertFalse(down(RIGHT_OPTION, 0x100))


class Permissions(unittest.TestCase):
    def setUp(self):
        self.allowed = {name: True for name in permissions.NAMES}
        self.new_process = {name: False for name in permissions.NAMES}
        self.hotkey_works = False
        self.events = []
        for target, name, new in (
            (permissions, "allowed", lambda name: self.allowed[name]),
            (permissions, "_ask_new_process", lambda: self.new_process),
            (permissions, "_seen_by_new_process", {}),
            (permissions, "IS_LINUX", False),
        ):
            patch = mock.patch.object(target, name, new)
            patch.start()
            self.addCleanup(patch.stop)

    def watcher(self):
        return permissions.Watcher(
            lambda: self.hotkey_works, lambda: self.events.append("change"),
            lambda: self.events.append("missing"), lambda: True,
        )

    def test_turned_on_while_running(self):
        self.allowed["accessibility"] = False
        watcher = self.watcher()
        self.assertEqual(watcher.states()["accessibility"], permissions.OFF)
        self.allowed["accessibility"] = True
        watcher.check()
        self.assertTrue(watcher.all_given())
        self.assertEqual(self.events, ["change"])
        self.assertIsNone(permissions.problem("accessibility"))

    def test_needs_a_restart(self):
        self.allowed["input_monitoring"] = False
        watcher = self.watcher()
        self.assertIn("System Settings", permissions.problem("input_monitoring"))
        self.new_process["input_monitoring"] = True
        watcher.check()
        self.assertEqual(watcher.states()["input_monitoring"], permissions.RESTART)
        self.assertIn("restart", permissions.problem("input_monitoring"))
        self.hotkey_works = True  # it worked without a restart after all
        watcher.check()
        self.assertTrue(watcher.all_given())

    def test_taken_away_later(self):
        watcher = self.watcher()
        self.allowed["microphone"] = False
        watcher.check()
        self.assertEqual(self.events, ["change", "missing"])

    def test_the_menu_names_what_is_missing(self):
        app = App(Config(), mock.Mock(), mock.Mock(), keep_running=True)
        self.allowed["accessibility"] = False
        status = app.status()
        self.assertEqual(status.look, Look.MUTED)
        self.assertEqual(status.text, "Needs permission: Accessibility")


@unittest.skipUnless(
    IS_MAC and permissions.allowed("microphone"), "needs the microphone permission"
)
class MicrophoneQuestion(unittest.TestCase):
    def test_answer(self):
        """macOS does not ask again, so nothing is shown."""
        answers = queue.SimpleQueue()
        permissions.request_microphone(lambda granted: answers.put(granted))
        self.assertTrue(answers.get(timeout=10))


@unittest.skipUnless(IS_MAC, "macOS only")
class Hotkey(unittest.TestCase):
    """Feeds key codes to the listener without starting it."""

    def setUp(self):
        from kurakani.hotkey import HotkeyListener

        self.events, self.captured = [], []
        self.hotkey = HotkeyListener(
            "alt_r", lambda: self.events.append("press"),
            lambda held: self.events.append("release"),
            lambda: self.events.append("cancel"),
        )
        self.key = self.hotkey.handle_key

    def test_hold_and_release(self):
        self.key(RIGHT_OPTION, True)
        self.key(RIGHT_OPTION, False)
        self.key(LEFT_OPTION, True)
        self.assertEqual(self.events, ["press", "release"])

    def test_repeats_are_ignored(self):
        self.hotkey.change("f8")
        self.key(F8, True)
        for _ in range(3):
            self.key(F8, True, repeated=True)
        self.key(F8, False)
        self.assertEqual(self.events, ["press", "release"])

    def test_another_key_cancels(self):
        self.key(RIGHT_OPTION, True)
        self.key(A, True)
        self.key(A, True, repeated=True)
        self.key(A, False)
        self.key(RIGHT_OPTION, False)
        self.assertEqual(self.events, ["press", "cancel"])
        self.assertTrue(self.hotkey.wait_until_up(0))

    def test_lost_release(self):
        self.key(RIGHT_OPTION, True)
        self.key(RIGHT_OPTION, True)
        self.key(RIGHT_OPTION, False)
        self.assertEqual(self.events, ["press", "cancel", "press", "release"])

    def test_capture(self):
        self.hotkey.capture(self.captured.append)
        for key in (RIGHT_OPTION, A, SPACE, F8, SHIFT):
            self.key(key, True)
            self.key(key, False)
        self.assertEqual(self.captured, ["alt_r", None, "space", "f8", "shift"])
        self.assertEqual(self.events, [])
        self.assertEqual(settings.describe_key("alt_r"), "Right Option")

    def test_real_events(self):
        """The way from a Quartz event to the key, without posting it."""
        import Quartz

        def flags_changed(flags: int) -> None:
            event = Quartz.CGEventCreateKeyboardEvent(None, RIGHT_OPTION, True)
            Quartz.CGEventSetType(event, Quartz.kCGEventFlagsChanged)
            Quartz.CGEventSetFlags(event, flags)
            passed_on = self.hotkey._on_event(
                None, Quartz.CGEventGetType(event), event, None
            )
            self.assertIs(passed_on, event)

        flags_changed(0x080040)
        flags_changed(0x100)
        self.assertEqual(self.events, ["press", "release"])

    def test_our_own_paste_does_not_cancel(self):
        import Quartz

        from kurakani import paste_macos

        posted = []
        with mock.patch.object(
            Quartz, "CGEventPost", lambda tap, event: posted.append(event)
        ):
            paste_macos.press_paste()
        self.key(RIGHT_OPTION, True)
        for event in posted:
            self.assertEqual(
                Quartz.CGEventGetFlags(event) & 0x1F0000, Quartz.kCGEventFlagMaskCommand
            )
            self.hotkey._on_event(None, Quartz.CGEventGetType(event), event, None)
        self.assertEqual(len(posted), 2)
        self.assertEqual(self.events, ["press"])


@unittest.skipUnless(IS_MAC, "macOS only")
class LoginStart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.agent = self.folder / "LaunchAgents/x.plist"
        self.use_app("Applications")
        for target, name, value in (
            (desktop, "_MAC_AGENT", self.agent), (desktop, "_COPY", ""),
            (Path, "home", lambda: self.folder),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def use_app(self, place: str) -> None:
        program = self.folder / place / "Kurakani.app/Contents/MacOS/Kurakani"
        for name, value in (("executable", str(program)), ("frozen", True)):
            patch = mock.patch.object(sys, name, value, create=True)
            patch.start()
            self.addCleanup(patch.stop)

    def test_on_and_off(self):
        self.assertFalse(desktop.starts_on_login())
        desktop.set_start_on_login(False)
        desktop.set_start_on_login(True)
        self.assertTrue(desktop.starts_on_login())
        self.assertEqual(desktop._read_mac_agent(), [sys.executable])
        desktop.set_start_on_login(False)
        self.assertFalse(self.agent.exists())

    def test_old_entry_is_replaced(self):
        desktop.set_start_on_login(True)
        self.use_app("Applications/Tools")
        desktop.update_login_start()
        self.assertEqual(desktop._read_mac_agent(), [sys.executable])
        desktop.set_start_on_login(False)
        desktop.update_login_start()
        self.assertFalse(self.agent.exists())

    def test_place_of_the_app(self):
        self.assertFalse(desktop.is_misplaced())
        self.use_app("Downloads")
        self.assertTrue(desktop.is_misplaced())


@unittest.skipUnless(IS_MAC, "macOS only")
class MenuBar(unittest.TestCase):
    def test_menu_only_posts_actions(self):
        from kurakani.tray_macos import MacTray

        posted = []
        status = Status(Look.IDLE, "Ready", False)
        actions = ["mute", "settings", "welcome", "log", "quit"]
        tray = MacTray(lambda: status, posted.append, *actions)
        items = [tray._menu.itemAtIndex_(i) for i in range(tray._menu.numberOfItems())]
        for item in items:
            if item.action():
                tray._target.choose_(item)
        self.assertEqual(posted, actions)
        self.assertFalse(items[0].isEnabled())

    def test_update_item(self):
        from kurakani import tray_macos
        from kurakani.tray_macos import MacTray

        posted = []
        status = Status(Look.IDLE, "Ready", False)
        tray = MacTray(lambda: status, posted.append, *["x"] * 5)
        self.assertTrue(tray._update.isHidden())
        with mock.patch.object(tray_macos.AppHelper, "callAfter", lambda f: f()):
            tray.show_update("Update available: version 1.2.0", "open page")
        self.assertFalse(tray._update.isHidden())
        self.assertEqual(tray._update.title(), "Update available: version 1.2.0")
        tray._target.choose_(tray._update)
        self.assertEqual(posted, ["open page"])  # carried out on the UI thread


class Programs(unittest.TestCase):
    def test_helper_command(self):
        with mock.patch.object(sys, "frozen", True, create=True):
            self.assertEqual(
                desktop.helper_command("permissions"),
                [sys.executable, "--run", "permissions"],
            )

    def test_messages_of_the_windows(self):
        """The settings process and the app understand each other."""
        import io
        import json

        from kurakani import settings_process

        output = io.StringIO()
        remote = settings_process._RemoteApp(output)
        link = SimpleNamespace(post_action=lambda action: action())
        app = mock.Mock()
        with mock.patch.object(permissions, "allowed", return_value=True):
            opener = settings_process.ProcessOpener(app, link)
        remote.apply({"model": "small"})
        remote.retry_model()
        remote.allow("microphone")
        remote.allow("../something")
        remote.send({"shown": "welcome"})
        with mock.patch.object(permissions, "ask") as ask:
            for line in output.getvalue().splitlines():
                opener._handle(json.loads(line))
        app.change_settings.assert_called_once_with({"model": "small"})
        app.retry_model.assert_called_once()
        ask.assert_called_once_with("microphone")
        self.assertEqual(opener.shown, ["welcome"])


if __name__ == "__main__":
    unittest.main()
