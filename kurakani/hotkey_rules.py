"""What the hotkey does, whatever the operating system reports keys with."""

import contextlib
import logging
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)


class HotkeyRules:
    """Reports press, release and cancel of one key. Never swallows any key.

    The callbacks run where the operating system delivers the keys. They must return
    quickly: while they run, keyboard input may be held up for the whole system.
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

    # For each operating system.

    def _set_hotkey(self, name: str) -> None:
        """Raises ValueError if there is no such key."""
        raise NotImplementedError

    def _matches(self, key) -> bool:
        raise NotImplementedError

    def _name(self, key) -> str | None:
        """The name for the settings. None for letters and such."""
        raise NotImplementedError

    def change(self, hotkey: str) -> None:
        """Use another key. Not while the current one is held."""
        self._set_hotkey(hotkey)
        self._up.set()

    def capture(self, callback: Callable[[str | None], None] | None) -> None:
        """Report every pressed key by name, instead of acting on the hotkey.

        Letters and such are reported as None. Ends with capture(None).
        """
        self._capture = callback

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

    def _handle_press(self, key, injected: bool) -> None:
        now = time.perf_counter()
        if injected and self._ignore_injected:
            return
        # An exception escaping from here would kill the listener thread.
        try:
            capture = self._capture
            if capture is not None:
                self._captured = key
                capture(self._name(key))
            elif key == self._captured:
                pass  # still held since it was captured, so it repeats
            elif self._matches(key):
                if self._up.is_set():
                    self._up.clear()
                    self._cancelled = False
                    self._pressed_at = now
                    self._on_press()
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
