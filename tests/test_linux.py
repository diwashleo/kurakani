"""Tests for the Linux version. They only run on Linux.

They need no permission and no keyboard, and never read the real ones. The clipboard
is not the real one either.
Run from the project folder: python -m unittest discover tests
"""

import contextlib
import io
import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

if sys.platform != "linux":
    raise unittest.SkipTest("Linux only")

from evdev import ecodes

from kurakani import (
    audio, desktop, hotkey_linux, hud, inject, keyboards_linux, main, paste_linux,
    permissions, session_linux, settings, settings_process,
)
from kurakani.config import Config
from kurakani.hotkey import HotkeyListener

RIGHT_CTRL, LEFT_CTRL, A = ecodes.KEY_RIGHTCTRL, ecodes.KEY_LEFTCTRL, ecodes.KEY_A
SPACE, F8 = ecodes.KEY_SPACE, ecodes.KEY_F8
UP, DOWN, REPEAT = 0, 1, 2

# As Linux describes them on a 64-bit laptop.
LAPTOP_KEYBOARD = (
    "10000 c020000000000 0 0 700f02000007 ff802078f870f401 febfffdfffcfffff fffffffffffffffe"
)
TOUCHPAD, POWER_BUTTON, LID = "e520 10000 0 0 0 0", "8000 10000000000000 0", "0"


def wait_for(condition) -> bool:
    end = time.monotonic() + 5
    while not condition():
        if time.monotonic() > end:
            return False
        time.sleep(0.005)
    return True


class FakeKeyboard:
    """Stands in for evdev's InputDevice, with a pipe to wake up select()."""

    def __init__(self, name: str = "Fake"):
        self.name = name
        self.held: set[int] = set()
        self.unplugged = self.closed = False
        self._events = []
        self._reader, self._writer = os.pipe()

    def fileno(self) -> int:
        return self._reader

    def send(self, *events: tuple[int, int, int]) -> None:
        self._events += events
        os.write(self._writer, b"x")

    def key(self, code: int, value: int) -> None:
        (self.held.discard if value == UP else self.held.add)(code)
        self.send((ecodes.EV_KEY, code, value))

    def unplug(self) -> None:
        self.unplugged = True
        os.write(self._writer, b"x")

    def read(self):
        os.read(self._reader, 100)
        if self.unplugged:
            raise OSError(19, "No such device")
        events, self._events = self._events, []
        for kind, code, value in events:
            yield SimpleNamespace(type=kind, code=code, value=value)

    def active_keys(self) -> list[int]:
        return list(self.held)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            os.close(self._reader)
            os.close(self._writer)


def patched(test: unittest.TestCase, target, name: str, new) -> None:
    patch = mock.patch.object(target, name, new)
    patch.start()
    test.addCleanup(patch.stop)


class Keys(unittest.TestCase):
    def test_every_name_for_the_settings_can_be_the_hotkey(self):
        for code, name in keyboards_linux.NAMES.items():
            self.assertEqual(keyboards_linux.code_of(name), code)
        self.assertEqual(keyboards_linux.code_of("F24"), ecodes.KEY_F24)
        self.assertEqual(keyboards_linux.code_of("alt_gr"), ecodes.KEY_RIGHTALT)
        self.assertEqual(keyboards_linux.code_of("a"), A)

    def test_unknown(self):
        with self.assertRaisesRegex(ValueError, "Unknown hotkey 'fn'"):
            keyboards_linux.code_of("fn")

    def test_the_key_with_the_logo(self):
        self.assertEqual(settings.describe_key("cmd_r"), "Right Super")


class Keyboards(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.devices, self.descriptions = Path(folder.name, "dev"), Path(folder.name, "sys")
        self.devices.mkdir()
        patched(self, keyboards_linux, "_DEVICES", self.devices)
        patched(self, keyboards_linux, "_DESCRIPTIONS", self.descriptions)
        # A 32-bit system describes them in shorter words.
        patched(self, keyboards_linux.struct, "calcsize", lambda _: 8)

    def add(self, name: str, keys: str, title: str = "A device") -> Path:
        folder = self.descriptions / name / "device/capabilities"
        folder.mkdir(parents=True)
        (folder / "key").write_text(keys + "\n")
        (folder.parent / "name").write_text(title + "\n")
        (self.devices / name).touch()
        return self.devices / name

    def test_only_keyboards_are_found(self):
        self.add("event0", POWER_BUTTON)
        self.add("event1", TOUCHPAD)
        self.add("event2", LID)
        (self.descriptions / "event3").mkdir()  # unplugged at this moment
        keyboard = self.add("event4", LAPTOP_KEYBOARD)
        self.add("event5", LAPTOP_KEYBOARD, keyboards_linux.OWN_KEYBOARD)
        self.assertEqual(keyboards_linux.keyboards(), [keyboard])

    def test_permission(self):
        self.assertTrue(permissions.allowed("input_monitoring"), "no keyboard at all")
        keyboard = self.add("event4", LAPTOP_KEYBOARD)
        self.add("event0", POWER_BUTTON)
        self.assertIsNone(permissions.problem("input_monitoring"))
        # Not with chmod, which does not stop root.
        patched(self, keyboards_linux.os, "access", lambda path, _: path != keyboard)
        self.assertFalse(permissions.allowed("input_monitoring"))
        self.assertIn("usermod", permissions.problem("input_monitoring"))
        self.assertIsNone(permissions.problem("microphone"))

    def test_permission_to_paste(self):
        device = self.devices / "uinput"
        patched(self, keyboards_linux, "VIRTUAL_KEYBOARDS", device)
        self.assertIn("udev", permissions.problem("accessibility"))
        device.touch()
        self.assertIsNone(permissions.problem("accessibility"))


class Hotkey(unittest.TestCase):
    """The real listener and its thread, with keyboards that are not real."""

    def setUp(self):
        self.events, self.captured = [], []
        self.plugged_in = {Path("event4"): FakeKeyboard()}
        self.keyboard = self.plugged_in[Path("event4")]
        self.allowed = True
        patched(self, hotkey_linux, "keyboards", lambda: list(self.plugged_in))
        patched(self, hotkey_linux, "InputDevice", self.open)
        patched(self, hotkey_linux, "FIND_SECONDS", 0.02)
        self.in_use = True
        patched(self, hotkey_linux, "session_in_use", lambda: self.in_use)
        patched(self, permissions, "allowed", lambda _: self.allowed)
        self.hotkey = HotkeyListener(
            "ctrl_r", lambda: self.events.append("press"),
            lambda held: self.events.append("release"),
            lambda: self.events.append("cancel"),
        )
        self.addCleanup(self.hotkey.stop)

    def open(self, path: Path, readonly: bool):
        self.assertTrue(readonly)
        device = self.plugged_in[path]
        if isinstance(device, OSError):
            raise device
        return device

    def assert_events(self, *expected: str) -> None:
        wait_for(lambda: len(self.events) >= len(expected))
        time.sleep(0.03)  # for one too many
        self.assertEqual(self.events, list(expected))

    def test_hold_and_release(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        self.assertFalse(self.hotkey.wait_until_up(0))
        self.keyboard.key(RIGHT_CTRL, UP)
        self.keyboard.key(LEFT_CTRL, DOWN)
        self.assert_events("press", "release")
        self.assertTrue(self.hotkey.wait_until_up(0))

    def test_repeats_and_mouse_buttons_are_ignored(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.keyboard.key(RIGHT_CTRL, REPEAT)
        self.keyboard.key(A, REPEAT)  # held since before the hotkey
        self.keyboard.key(ecodes.BTN_LEFT, DOWN)
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events("press", "release")

    def test_another_key_cancels_also_from_another_keyboard(self):
        other = self.plugged_in[Path("event5")] = FakeKeyboard()
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        other.key(A, DOWN)
        self.assert_events("press", "cancel")
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events("press", "cancel")

    def test_capture_and_change(self):
        self.hotkey.capture(self.captured.append)
        self.hotkey.start()
        for key in (RIGHT_CTRL, A, SPACE, F8):
            self.keyboard.key(key, DOWN)
            self.keyboard.key(key, UP)
        self.assertTrue(wait_for(lambda: len(self.captured) == 4))
        self.assertEqual(self.captured, ["ctrl_r", None, "space", "f8"])
        self.assert_events()
        self.hotkey.capture(None)
        self.hotkey.change("f8")
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.keyboard.key(RIGHT_CTRL, UP)
        self.keyboard.key(F8, DOWN)
        self.keyboard.key(F8, UP)
        self.assert_events("press", "release")

    def test_unplugged_while_held(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        del self.plugged_in[Path("event4")]
        self.keyboard.unplug()
        self.assert_events("press", "release")
        self.assertTrue(self.keyboard.closed)
        self.assertTrue(self.hotkey.is_alive())

    def test_plugged_in_later(self):
        # Linux creates the device a moment before it allows reading it.
        self.plugged_in[Path("event5")] = PermissionError()
        self.hotkey.start()
        time.sleep(0.05)
        later = self.plugged_in[Path("event5")] = FakeKeyboard()
        later.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")

    def test_lost_events(self):
        self.hotkey.start()
        lost = (ecodes.EV_SYN, ecodes.SYN_DROPPED, 0)
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        self.keyboard.send(lost)
        self.assert_events("press")  # still held
        self.keyboard.held.clear()
        self.keyboard.send(lost)
        self.assert_events("press", "release")

    def test_stop_and_restart(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        self.hotkey.stop()
        self.assertFalse(self.hotkey.is_alive())
        self.assertTrue(self.keyboard.closed)
        again = self.plugged_in[Path("event4")] = FakeKeyboard()
        self.hotkey.restart()
        self.assertTrue(self.hotkey.is_alive())
        again.key(RIGHT_CTRL, DOWN)
        self.assert_events("press", "press")

    def test_nothing_happens_while_the_screen_is_locked(self):
        self.hotkey.start()
        self.in_use = False
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.keyboard.key(A, DOWN)
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events()
        self.assertTrue(self.hotkey.wait_until_up(0))
        self.in_use = True
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events("press", "release")

    def test_the_screen_locks_while_the_hotkey_is_held(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        self.in_use = False
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events("press", "cancel")
        self.assertTrue(self.hotkey.wait_until_up(0))
        self.in_use = True
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.keyboard.key(RIGHT_CTRL, UP)
        self.assert_events("press", "cancel", "press", "release")

    def test_locked_while_held_and_unplugged(self):
        self.hotkey.start()
        self.keyboard.key(RIGHT_CTRL, DOWN)
        self.assert_events("press")
        self.in_use = False
        del self.plugged_in[Path("event4")]
        self.keyboard.unplug()
        self.assert_events("press", "cancel")

    def test_not_allowed(self):
        self.allowed = False
        self.hotkey.start()
        self.assertFalse(self.hotkey.is_alive())
        self.allowed = True
        self.hotkey.restart()
        self.assertTrue(self.hotkey.is_alive())


class Session(unittest.TestCase):
    def answer(self, text: str) -> bool:
        run = mock.Mock(return_value=SimpleNamespace(stdout=text))
        with mock.patch.object(session_linux.subprocess, "run", run):
            return session_linux.session_in_use()

    def test_locked_or_another_user(self):
        self.assertTrue(self.answer("Active=yes\nLockedHint=no\n"))
        self.assertFalse(self.answer("Active=yes\nLockedHint=yes\n"))
        self.assertFalse(self.answer("Active=no\nLockedHint=no\n"))

    def test_locked_by_cosmic(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, XDG_RUNTIME_DIR=folder):
            answer = "Id=3\nActive=yes\nLockedHint=no\n"
            self.assertTrue(self.answer(answer))
            other = Path(folder, "cosmic-greeter-33.lock")
            other.touch()  # left behind by another session
            self.assertTrue(self.answer(answer))
            lock = Path(folder, "cosmic-greeter-3.lock")
            lock.touch()
            self.assertFalse(self.answer(answer))
            lock.unlink()
            self.assertTrue(self.answer(answer))

    def test_nobody_knows(self):
        self.assertTrue(self.answer(""))
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("loginctl", 1)):
            with mock.patch.object(session_linux.subprocess, "run", side_effect=error):
                self.assertTrue(session_linux.session_in_use())


class Microphone(unittest.TestCase):
    def open(self, channels: int) -> int:
        """Returns with how many channels a microphone is opened."""
        device = {"index": 0, "name": "default", "default_samplerate": 44100.0,
                  "max_input_channels": channels}
        sound = mock.Mock(PortAudioError=OSError)
        sound.query_devices.return_value = device
        with mock.patch.object(audio, "sd", sound):
            audio.Recorder(500).open()
        return sound.InputStream.call_args.kwargs["channels"]

    def test_silent_channels_are_left_out(self):
        self.assertEqual([self.open(128), self.open(2), self.open(1)], [2, 2, 1])

    def test_missing_library(self):
        with mock.patch.object(audio, "sd", None):
            with self.assertRaisesRegex(audio.AudioError, "apt install libportaudio2"):
                audio.Recorder(500).open()


class Terminal(unittest.TestCase):
    """Without the tray icon, the terminal is all there is to tell something."""

    def test_problems_are_logged_once(self):
        notifier = desktop.Notifier()
        with self.assertLogs("kurakani", "WARNING") as logged:
            notifier.report("hotkey", "Not allowed")
            notifier.report("hotkey", "Not allowed")
        self.assertEqual(len(logged.records), 1)

    def test_a_missing_hud_is_no_error(self):
        patched(self, os, "environ", {k: v for k, v in os.environ.items() if k != "DISPLAY"})
        with self.assertRaises(hud.NoHudError):
            hud.create_hud(hud.HudLink())
        app = mock.Mock(stopping=True)
        patched(self, main, "App", lambda *_, **__: app)
        patched(self, main, "_start_update_check", mock.Mock())
        opener = mock.Mock()
        patched(self, main, "_create_settings", lambda *_: opener)
        patched(self, main, "on_open_settings_request", mock.Mock())
        before = main.signal.getsignal(main.signal.SIGINT)
        self.addCleanup(main.signal.signal, main.signal.SIGINT, before)
        with self.assertLogs("kurakani", "INFO") as logged:
            main._run_with_ui(Config(), with_tray=False, has_console=True)
        self.assertIn("needs X11", logged.output[0])
        self.assertFalse([r for r in logged.records if r.levelname != "INFO"])
        app.run.assert_called_once_with()
        opener.start.assert_called_once()
        opener.close.assert_called_once_with()


class SecondStart(unittest.TestCase):
    """Starting Kurakani while it runs opens the settings of the running copy."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.lock = Path(folder.name) / "running.lock"
        before = signal.getsignal(signal.SIGUSR1)
        self.addCleanup(signal.signal, signal.SIGUSR1, before)

    def claim(self) -> list[str]:
        """In a process of its own, like a second start."""
        code = (
            "import pathlib, sys; from kurakani import desktop; "
            "path = pathlib.Path(sys.argv[1]); free = desktop.claim_single_copy(path); "
            "print(free, not free and desktop.open_settings_of_running_copy(path))"
        )
        return subprocess.run(
            [sys.executable, "-c", code, str(self.lock)], capture_output=True, text=True,
            cwd=Path(__file__).resolve().parent.parent, check=True,
        ).stdout.split()

    def test_the_running_copy_is_told_every_time(self):
        asked = []
        patched(self, desktop, "_held", None)
        desktop.on_open_settings_request(lambda: asked.append(1))
        self.assertTrue(desktop.claim_single_copy(self.lock))
        self.addCleanup(lambda: desktop._held.close())
        for count in (1, 2):
            self.assertEqual(self.claim(), ["False", "True"])
            self.assertTrue(wait_for(lambda: len(asked) == count))

    def test_quitting_the_running_copy(self):
        before = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, before)
        asked = []
        desktop.on_quit_request(lambda: asked.append(1))
        patched(self, desktop, "_held", None)
        self.assertTrue(desktop.claim_single_copy(self.lock))
        self.addCleanup(lambda: desktop._held.close())
        self.assertTrue(desktop.quit_running_copy(self.lock))
        self.assertTrue(wait_for(lambda: asked))

    def test_quit_when_nothing_runs(self):
        # A number left behind may belong to another program by now.
        self.lock.write_text(str(os.getpid()))
        before = signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal, signal.SIGTERM, before)
        signal.signal(signal.SIGTERM, lambda *_: self.fail("was told to quit"))
        patched(self, main, "LOG_PATH", self.lock.with_name("x.log"))
        patched(self, desktop, "_held", None)
        self.addCleanup(lambda: desktop._held.close())
        with mock.patch.object(sys, "argv", ["kurakani", "--quit"]), \
                contextlib.redirect_stdout(io.StringIO()) as printed, \
                mock.patch.object(main, "ensure_streams", lambda: True):
            self.assertEqual(main.main(), 1)
        self.assertIn("not running", printed.getvalue())

    def test_too_early(self):
        desktop.on_open_settings_request(None)
        os.kill(os.getpid(), signal.SIGUSR1)  # would end this process otherwise

    def test_no_other_copy(self):
        self.assertFalse(desktop.open_settings_of_running_copy(self.lock))
        self.lock.write_text("")
        self.assertFalse(desktop.open_settings_of_running_copy(self.lock))
        self.assertEqual(self.claim(), ["True", "False"])


class Windows(unittest.TestCase):
    def opener(self, allowed: bool, downloaded: bool):
        patched(self, permissions, "allowed", lambda _: allowed)
        patched(self, settings_process, "is_downloaded", lambda _: downloaded)
        opener = settings_process.ProcessOpener(
            mock.Mock(hotkey_works=lambda: allowed), mock.Mock()
        )
        opener.open_welcome, opener._watcher.start = mock.Mock(), mock.Mock()
        return opener

    def test_the_setup_opens_only_if_something_is_needed(self):
        # The app menu asks for the settings. Start on login does not.
        for allowed, show_settings, opens in (
            (True, True, "settings"), (True, False, None), (False, True, "welcome"),
        ):
            with self.subTest(allowed=allowed, show_settings=show_settings):
                opener = self.opener(allowed, True)
                opener.open = mock.Mock()
                opener.start(True, show_settings)
                self.assertEqual(opener.open.called, opens == "settings")
                self.assertEqual(opener.open_welcome.called, opens == "welcome")
        for allowed, downloaded, needs_model, opens in (
            (True, True, True, False), (False, True, True, True),
            (True, False, True, True), (True, False, False, False),  # Groq only
        ):
            with self.subTest(allowed=allowed, downloaded=downloaded, needs_model=needs_model):
                opener = self.opener(allowed, downloaded)
                opener.start(needs_model)
                self.assertEqual(opener.open_welcome.called, opens)

    def test_missing_tk_is_explained(self):
        output = io.StringIO()
        before = signal.getsignal(signal.SIGINT)
        self.addCleanup(signal.signal, signal.SIGINT, before)
        root = logging.getLogger()
        handlers = list(root.handlers)
        self.addCleanup(lambda: setattr(root, "handlers", handlers))
        with (
            mock.patch.object(sys, "stdout", output), mock.patch.object(sys, "stderr", output),
            mock.patch.object(settings_process.importlib.util, "find_spec", lambda _: None),
        ):
            settings_process.main()
        self.assertIn("apt install python3-tk", json.loads(output.getvalue())["log"])


class LoginStart(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.entry = self.folder / "autostart/kurakani.desktop"
        patched(self, desktop, "_AUTOSTART", self.entry)
        patched(self, desktop, "DATA_DIR", None)

    def test_on_and_off(self):
        self.assertFalse(desktop.starts_on_login())
        desktop.set_start_on_login(False)  # nothing to remove
        desktop.set_start_on_login(True)
        self.assertTrue(desktop.starts_on_login())
        desktop.set_start_on_login(False)
        self.assertFalse(desktop.starts_on_login())
        self.assertFalse(self.entry.exists())

    def test_switched_off_by_another_tool(self):
        for line in ("Hidden=true", "X-GNOME-Autostart-enabled=false"):
            with self.subTest(line):
                desktop.set_start_on_login(True)
                with self.entry.open("a") as file:
                    file.write(line + "\n")
                self.assertFalse(desktop.starts_on_login())
                desktop.set_start_on_login(True)
                self.assertTrue(desktop.starts_on_login())

    def test_an_entry_that_starts_something_else(self):
        self.entry.parent.mkdir()
        for text in ("", "nonsense", "[Desktop Entry]\nExec=/old/place/python x\n", "[x]\n"):
            with self.subTest(text):
                self.entry.write_text(text)
                self.assertFalse(desktop.starts_on_login())
        self.entry.write_bytes(b"\xff\xfe")
        self.assertFalse(desktop.starts_on_login())

    def test_the_command_starts_only_one_process(self):
        self.assertEqual(
            desktop._login_command()[1:], [str(desktop.LAUNCHER), "--started-in-venv"]
        )

    def test_strange_folder_names(self):
        for exec_line, command in (
            ('"/a b/python" "x"', ["/a b/python", "x"]),
            (r'"/50%%/\\$HOME"', ["/50%/$HOME"]),
            (r'"a\\"b\\`c\\\\d"', ['a"b`c\\d']),
        ):
            with self.subTest(command):
                self.assertEqual(desktop._desktop_exec(command), exec_line)
        patched(self, desktop, "_login_command", lambda: ['/a "b" $c/python', "x"])
        desktop.set_start_on_login(True)
        self.assertTrue(desktop.starts_on_login())

    def test_the_installed_app_replaces_the_source(self):
        desktop.set_start_on_login(True)
        source = self.entry.read_text()
        desktop.update_login_start()  # the source does not
        self.assertEqual(self.entry.read_text(), source)

        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", "/usr/lib/kurakani/kurakani"):
            desktop.update_login_start()
            self.assertIn('Exec="/usr/lib/kurakani/kurakani"\n', self.entry.read_text())
            self.assertTrue(desktop.starts_on_login())
            for text in (source + "Hidden=true\n", None):  # switched off, or not there
                with self.subTest(text):
                    self.entry.write_text(text) if text else self.entry.unlink()
                    desktop.update_login_start()
                    self.assertFalse(desktop.starts_on_login())

    def test_folders_that_desktops_cannot_start_from(self):
        for name in ("/50%", "/a\\b"):
            with self.subTest(name), mock.patch.object(desktop, "PROJECT", Path(name)):
                self.assertRaises(OSError, desktop.set_start_on_login, True)
                self.assertFalse(self.entry.exists())
                desktop.set_start_on_login(False)

    def test_nothing_is_printed_without_a_terminal(self):
        """The desktop would keep it, with the dictated text, in the system log."""
        (self.folder / "kurakani").mkdir()
        launcher = self.folder / "start_kurakani.pyw"
        launcher.write_text(desktop.LAUNCHER.read_text())
        (self.folder / "kurakani/__init__.py").write_text("")
        (self.folder / "kurakani/main.py").write_text(
            "import os, sys\n"
            "def main():\n"
            "    os.write(1, repr((sys.stdout, sys.stderr, sys.argv[1:])).encode())\n"
        )
        command = [sys.executable, str(launcher), "--started-in-venv", "--no-tray"]
        done = subprocess.run(command, capture_output=True, text=True, check=True)
        self.assertEqual(done.stdout, "(None, None, ['--no-tray'])")


# Stand in for the real programs. Each clipboard is a file.
WL_COPY = """#!/bin/sh
file=clipboard; [ "$1" = --primary ] && { file=primary; shift; }
case "$1" in --clear) rm -f "$STORE/$file";; *) cat > "$STORE/$file";; esac
"""
WL_PASTE = """#!/bin/sh
file=clipboard; [ "$1" = --primary ] && file=primary
[ -e "$STORE/picture" ] && {
    echo 'Clipboard content is not available as requested type "text"' >&2; exit 1; }
[ -e "$STORE/$file" ] || { echo "Nothing is copied" >&2; exit 1; }
cat "$STORE/$file"
"""
XSEL = """#!/bin/sh
file=${1#--}
case "$2" in --clear) rm -f "$STORE/$file";; --input) cat > "$STORE/$file";;
*) [ -e "$STORE/$file" ] && cat "$STORE/$file"; exit 0;; esac
"""
NEPALI = "नमस्ते, ठीक छ?\nsecond line\n"


class Clipboard(unittest.TestCase):
    """The whole way of a paste, except for the desktop and its programs."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store, self.programs = Path(folder.name, "store"), Path(folder.name, "bin")
        self.store.mkdir()
        self.programs.mkdir()
        self.install("wl-copy", WL_COPY)
        self.install("wl-paste", WL_PASTE)
        self.install("xsel", XSEL)
        patch = mock.patch.dict(os.environ, {
            "PATH": f"{self.programs}:/usr/bin:/bin", "STORE": str(self.store),
            "WAYLAND_DISPLAY": "wayland-9",
        })
        patch.start()
        self.addCleanup(patch.stop)
        patched(self, permissions, "allowed", lambda _: True)
        patched(self, paste_linux, "session_in_use", lambda: True)
        patched(self, paste_linux, "SETTLE_SECONDS", 0)
        patched(self, paste_linux, "_keyboard", None)
        patched(self, paste_linux, "UInput", self.new_keyboard)
        self.keyboards, self.keys, self.at_paste = [], [], {}
        self.injector = inject.Injector(0, 0, contextlib.nullcontext)

    def install(self, name: str, script: str) -> None:
        file = self.programs / name
        file.write_text(script)
        file.chmod(0o755)

    def new_keyboard(self, events, name):
        self.keyboards.append(name)

        def write(_, key, value):
            self.keys.append((key, value))
            self.at_paste = self.stored()

        return SimpleNamespace(write=write, syn=lambda: None)

    def stored(self) -> dict[str, str]:
        return {file.name: file.read_text() for file in self.store.iterdir()}

    def test_paste_and_restore(self):
        for desktop in ("wayland-9", ""):
            with self.subTest(desktop or "X11"):
                os.environ["WAYLAND_DISPLAY"] = desktop
                before = {"clipboard": "copied\n", "primary": "selected"}
                for name, text in before.items():
                    (self.store / name).write_text(text)
                self.injector.paste(NEPALI)
                self.assertEqual(self.at_paste, {"clipboard": NEPALI, "primary": NEPALI})
                self.assertEqual(self.stored(), before)

    def test_nothing_was_copied(self):
        for desktop in ("wayland-9", ""):
            with self.subTest(desktop or "X11"):
                os.environ["WAYLAND_DISPLAY"] = desktop
                self.injector.paste("Hello")
                self.assertEqual(self.at_paste["clipboard"], "Hello")
                self.assertEqual(self.stored(), {})

    def test_a_picture_counts_as_nothing(self):
        (self.store / "picture").touch()
        self.assertEqual(paste_linux.paste(), "")

    def test_the_shortcut_is_layout_independent_and_uses_one_keyboard(self):
        self.injector.paste("one")
        shift, insert = ecodes.KEY_LEFTSHIFT, ecodes.KEY_INSERT
        self.assertEqual(self.keys, [(shift, 1), (insert, 1), (insert, 0), (shift, 0)])
        self.injector.paste("two")
        self.assertEqual(self.keyboards, [keyboards_linux.OWN_KEYBOARD])

    def test_no_key_is_pressed_while_the_screen_is_locked(self):
        before = {"clipboard": "copied", "primary": "selected"}
        for name, text in before.items():
            (self.store / name).write_text(text)
        patched(self, paste_linux, "session_in_use", lambda: False)
        with self.assertRaisesRegex(inject.PasteError, "The screen is locked"):
            self.injector.paste("secret")
        self.assertEqual((self.keys, self.stored()), ([], before))
        patched(self, paste_linux, "session_in_use", lambda: True)
        self.injector.paste("Hello")  # and after unlocking it works again
        self.assertEqual(self.at_paste["clipboard"], "Hello")

    def test_what_was_selected_in_the_meantime_stays(self):
        with paste_linux.selected("ours"):
            paste_linux.copy("theirs", selection=True)
        self.assertEqual(self.stored(), {"primary": "theirs"})

    def test_a_missing_program_is_named_and_nothing_is_pasted(self):
        os.environ["PATH"] = str(self.programs)
        for desktop, program, package in (
            ("wayland-9", "wl-paste", "wl-clipboard"), ("", "xsel", "xsel")
        ):
            os.environ["WAYLAND_DISPLAY"] = desktop
            (self.programs / program).unlink()
            with self.assertRaisesRegex(inject.PasteError, f"apt install {package}"):
                self.injector.paste("Hello")
        self.assertEqual(self.keys, [])

    def test_a_broken_desktop(self):
        self.install("wl-paste", "#!/bin/sh\necho 'Failed to connect' >&2; exit 1\n")
        with self.assertRaisesRegex(inject.PasteError, "Failed to connect"):
            self.injector.paste("Hello")
        self.assertEqual(self.keys, [])

    def test_a_stuck_app(self):
        patched(self, paste_linux, "TIMEOUT", 0.05)
        self.install("wl-paste", "#!/bin/sh\nexec sleep 5\n")
        with self.assertRaisesRegex(inject.PasteError, "did not answer"):
            self.injector.paste("Hello")

    def test_not_allowed(self):
        patched(self, permissions, "allowed", lambda _: False)
        with self.assertRaisesRegex(inject.PasteError, "may not paste"):
            self.injector.paste("Hello")
        self.assertEqual((self.keys, self.stored()), ([], {}))


if __name__ == "__main__":
    unittest.main()
