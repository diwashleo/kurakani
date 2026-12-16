"""Global push-to-talk key detection."""

import contextlib
import ctypes
import logging
import sys
import threading
import time
from collections.abc import Callable

from pynput import keyboard
from pynput.keyboard import Key, KeyCode

log = logging.getLogger(__name__)

IS_MAC = sys.platform == "darwin"
_MODIFIER_PREFIXES = ("alt", "cmd", "ctrl", "shift")


def parse_hotkey(name: str) -> Key | KeyCode:
    if len(name) == 1:
        return KeyCode.from_char(name.lower())
    try:
        return Key[name.lower()]
    except KeyError:
        names = ", ".join(sorted(Key.__members__))
        raise ValueError(
            f"Unknown hotkey {name!r}. Use a single character or one of: {names}"
        ) from None


class HotkeyListener:
    """Reports press, release and cancel of one key. Never swallows any key.

    The callbacks run on the OS keyboard hook thread. They must return quickly:
    while they run, keyboard input is held up for the whole system.
    """

    def __init__(
        self,
        hotkey: str,
        on_press: Callable[[], None],
        on_release: Callable[[float], None],  # receives seconds held
        on_cancel: Callable[[], None],
    ):
        self._set_hotkey(hotkey)
        self._on_press = on_press
        self._on_release = on_release
        self._on_cancel = on_cancel

        self._pressed_at = 0.0
        self._cancelled = False
        self._ignore_injected = False
        self._capture: Callable[[str | None], None] | None = None
        self._captured = None  # the key that was captured, until it is released
        self._up = threading.Event()
        self._up.set()

        self._listener = self._new_listener()

    def _set_hotkey(self, name: str) -> None:
        self._hotkey = parse_hotkey(name)
        # macOS modifiers never auto-repeat. See _handle_press.
        self._is_mac_modifier = IS_MAC and name.lower().startswith(_MODIFIER_PREFIXES)

    def change(self, hotkey: str) -> None:
        """Use another key. Not while the current one is held."""
        self._set_hotkey(hotkey)
        self._up.set()

    def capture(self, callback: Callable[[str | None], None] | None) -> None:
        """Report every pressed key by name, instead of acting on the hotkey.

        Letters and such are reported as None. Ends with capture(None).
        """
        self._capture = callback

    def _new_listener(self) -> keyboard.Listener:
        return keyboard.Listener(
            on_press=self._handle_press, on_release=self._handle_release
        )

    def start(self) -> None:
        self._listener.start()
        self._listener.wait()

    def restart(self) -> None:
        """Start again after the listener thread died."""
        self._listener = self._new_listener()
        self._up.set()
        self.start()

    def stop(self) -> None:
        self._listener.stop()

    def is_alive(self) -> bool:
        return self._listener.is_alive()

    def wait_until_up(self, timeout: float) -> bool:
        return self._up.wait(timeout)

    @contextlib.contextmanager
    def ignoring_injected_keys(self):
        """Ignore synthetic key events, i.e. our own paste shortcut.

        Only used around a paste, because key remapping tools also produce
        synthetic events and a remapped hotkey should still work.
        """
        self._ignore_injected = True
        try:
            yield
        finally:
            self._ignore_injected = False

    def _matches(self, key) -> bool:
        if isinstance(self._hotkey, KeyCode):
            char = getattr(key, "char", None)
            return char is not None and char.lower() == self._hotkey.char
        return key == self._hotkey

    def _handle_press(self, key, injected: bool) -> None:
        now = time.perf_counter()
        if injected and self._ignore_injected:
            return
        # An exception escaping from here would kill the listener thread.
        try:
            capture = self._capture
            if capture is not None:
                self._captured = key
                capture(key.name if isinstance(key, Key) else None)
            elif key == self._captured:
                pass  # still held since it was captured, so it repeats
            elif self._matches(key):
                if self._up.is_set():
                    self._up.clear()
                    self._cancelled = False
                    self._pressed_at = now
                    self._on_press()
                elif self._is_mac_modifier:
                    # With both Option keys down, pynput reports the release of
                    # one as another press. A real repeat is impossible here.
                    self._release(now)
                # Otherwise it is the OS repeating a held key: ignore it.
            elif not self._up.is_set() and not self._cancelled:
                self._cancelled = True
                self._on_cancel()
        except Exception:
            log.exception("Error while handling a key press")

    def _handle_release(self, key, injected: bool) -> None:
        now = time.perf_counter()
        if injected and self._ignore_injected:
            return
        try:
            if key == self._captured:
                self._captured = None
            if self._matches(key) and not self._up.is_set():
                self._release(now)
        except Exception:
            log.exception("Error while handling a key release")

    def _release(self, now: float) -> None:
        self._up.set()
        if not self._cancelled:
            self._on_release(now - self._pressed_at)


def missing_mac_permissions() -> list[str]:
    """Names of the System Settings panes that still need this app enabled."""
    if not IS_MAC:
        return []
    frameworks = "/System/Library/Frameworks"
    missing = []

    app_services = ctypes.CDLL(
        f"{frameworks}/ApplicationServices.framework/ApplicationServices"
    )
    app_services.AXIsProcessTrusted.restype = ctypes.c_bool
    if not app_services.AXIsProcessTrusted():
        missing.append("Accessibility")

    iokit = ctypes.CDLL(f"{frameworks}/IOKit.framework/IOKit")
    iokit.IOHIDCheckAccess.argtypes = [ctypes.c_uint32]
    iokit.IOHIDCheckAccess.restype = ctypes.c_uint32
    iokit.IOHIDRequestAccess.argtypes = [ctypes.c_uint32]
    iokit.IOHIDRequestAccess.restype = ctypes.c_bool
    listen_event = 1  # kIOHIDRequestTypeListenEvent
    if iokit.IOHIDCheckAccess(listen_event) != 0:  # 0 = granted
        # Makes macOS list the app in the pane, so the user can enable it.
        iokit.IOHIDRequestAccess(listen_event)
        missing.append("Input Monitoring")
    return missing
