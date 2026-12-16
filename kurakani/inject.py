"""Insert text at the cursor by pasting it, preserving the clipboard."""

import contextlib
import logging
import sys
import time
from collections.abc import Callable

import pyperclip
from pynput.keyboard import Controller, Key, KeyCode

log = logging.getLogger(__name__)

_ATTEMPTS = 5
_RETRY_SECONDS = 0.03


class PasteError(Exception):
    """The clipboard could not be used, so nothing was pasted."""


class Injector:
    def __init__(
        self,
        paste_delay_ms: int,
        restore_delay_ms: int,
        ignoring_own_keys: Callable[[], contextlib.AbstractContextManager],
    ):
        self._paste_delay = paste_delay_ms / 1000
        self._restore_delay = restore_delay_ms / 1000
        self._ignoring_own_keys = ignoring_own_keys
        self._keyboard = Controller()
        if sys.platform == "darwin":
            self._modifier, self._v = Key.cmd, KeyCode.from_char("v")
        else:
            # The virtual key code for V also works on non-Latin layouts.
            self._modifier, self._v = Key.ctrl, KeyCode.from_vk(0x56)

    def paste(self, text: str) -> float:
        """Paste text. Returns the time.perf_counter() when it was sent."""
        original = self._read_clipboard()
        try:
            self._write_clipboard(text)
            time.sleep(self._paste_delay)
            # The synthetic keys reach the listener a little later, so keep
            # ignoring them during the restore delay too.
            with self._ignoring_own_keys():
                with self._keyboard.pressed(self._modifier):
                    self._keyboard.tap(self._v)
                sent_at = time.perf_counter()
                # The target app reads the clipboard when it handles the
                # shortcut. No OS reports when that is done, so wait.
                time.sleep(self._restore_delay)
        finally:
            self._restore_clipboard(original, text)
        return sent_at

    def _read_clipboard(self) -> str:
        for attempt in range(_ATTEMPTS):
            try:
                return pyperclip.paste()
            except pyperclip.PyperclipException as exc:
                error = exc
                time.sleep(_RETRY_SECONDS)
        raise PasteError(f"Cannot read the clipboard: {error}")

    def _write_clipboard(self, text: str) -> None:
        """Write text and confirm that it landed."""
        error = "another app keeps changing it"
        for attempt in range(_ATTEMPTS):
            try:
                pyperclip.copy(text)
                if pyperclip.paste() == text:
                    return
            except pyperclip.PyperclipException as exc:
                error = exc
            time.sleep(_RETRY_SECONDS)
        raise PasteError(f"Cannot write to the clipboard: {error}")

    def _restore_clipboard(self, original: str, ours: str) -> None:
        try:
            # If something else was copied in the meantime, leave that alone.
            # Empty means one of our own writes failed halfway.
            if self._read_clipboard() in (ours, ""):
                if original:
                    self._write_clipboard(original)
                else:
                    pyperclip.copy("")
        except (PasteError, pyperclip.PyperclipException) as exc:
            log.warning("Could not restore the previous clipboard: %s", exc)
