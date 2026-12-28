"""Tests for the Linux version. They only run on Linux.

They need no permission and no keyboard, and never read the real ones.
Run from the project folder: python -m unittest discover tests
"""

import os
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

from kurakani import hotkey_linux, keyboards_linux, permissions, settings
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

    def add(self, name: str, keys: str) -> Path:
        folder = self.descriptions / name / "device/capabilities"
        folder.mkdir(parents=True)
        (folder / "key").write_text(keys + "\n")
        (self.devices / name).touch()
        return self.devices / name

    def test_only_keyboards_are_found(self):
        self.add("event0", POWER_BUTTON)
        self.add("event1", TOUCHPAD)
        self.add("event2", LID)
        (self.descriptions / "event3").mkdir()  # unplugged at this moment
        keyboard = self.add("event4", LAPTOP_KEYBOARD)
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

    def test_not_allowed(self):
        self.allowed = False
        self.hotkey.start()
        self.assertFalse(self.hotkey.is_alive())
        self.allowed = True
        self.hotkey.restart()
        self.assertTrue(self.hotkey.is_alive())


if __name__ == "__main__":
    unittest.main()
