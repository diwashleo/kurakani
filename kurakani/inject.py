"""Insert text at the cursor by pasting it, preserving the clipboard."""

import contextlib
import logging
import sys
import time
from collections.abc import Callable

from . import permissions

selected = contextlib.nullcontext  # only Linux has a second clipboard
if sys.platform == "darwin":
    from .paste_macos import ClipboardError, copy, paste, press_paste
elif sys.platform == "linux":
    from .paste_linux import ClipboardError, copy, paste, press_paste, selected
else:
    from .paste_windows import ClipboardError, copy, paste, press_paste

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

    def paste(self, text: str) -> float:
        """Paste text. Returns the time.perf_counter() when it was sent."""
        problem = permissions.problem("accessibility")
        if problem is not None:
            raise PasteError(problem)
        original = self._read_clipboard()
        try:
            self._write_clipboard(text)
            time.sleep(self._paste_delay)
            # The synthetic keys reach the listener a little later, so keep
            # ignoring them during the restore delay too.
            with self._ignoring_own_keys(), selected(text):
                try:
                    press_paste()
                except ClipboardError as exc:
                    raise PasteError(str(exc)) from exc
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
                return paste()
            except ClipboardError as exc:
                error = exc
                time.sleep(_RETRY_SECONDS)
        raise PasteError(f"Cannot read the clipboard: {error}")

    def _write_clipboard(self, text: str) -> None:
        """Write text and confirm that it landed."""
        error = "another app keeps changing it"
        for attempt in range(_ATTEMPTS):
            try:
                copy(text)
                if paste() == text:
                    return
            except ClipboardError as exc:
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
                    copy("")
        except (PasteError, ClipboardError) as exc:
            log.warning("Could not restore the previous clipboard: %s", exc)
