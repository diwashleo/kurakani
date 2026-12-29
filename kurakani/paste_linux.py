"""The clipboard and the paste shortcut on Linux.

The clipboard belongs to the desktop, so it is used through wl-clipboard with Wayland
and through xsel with X11. The shortcut comes from a virtual keyboard of the kernel,
which works with both. That needs permission: see permissions.py.

The shortcut is Shift+Insert. Ctrl+V would need to know where the V is: with Dvorak,
the V key of the kernel writes a K. Many terminals paste the selection with it, which
is what the middle mouse button pastes, so that gets the text too.
"""

import contextlib
import logging
import os
import subprocess
import time

from evdev import UInput, ecodes

from .keyboards_linux import OWN_KEYBOARD
from .session_linux import session_in_use

log = logging.getLogger(__name__)

_SHORTCUT = (ecodes.KEY_LEFTSHIFT, ecodes.KEY_INSERT)
SETTLE_SECONDS = 0.5  # until the desktop listens to a new keyboard
TIMEOUT = 1  # seconds. The app that the text was copied from may be stuck

_keyboard: UInput | None = None


class ClipboardError(Exception):
    """The desktop did not hand over or accept the text, or it cannot be pasted now."""


def copy(text: str, selection: bool = False) -> None:
    if _uses_wayland():
        command = ["wl-copy", *(["--primary"] if selection else [])]
        command += ["--type", "text/plain;charset=utf-8"] if text else ["--clear"]
    else:
        command = ["xsel", "--primary" if selection else "--clipboard"]
        command += ["--input"] if text else ["--clear"]
    # These go on running to hand out the text, so nothing may wait for their output.
    done = _run(command, input=text.encode(), stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL)
    if done.returncode != 0:
        raise ClipboardError(f"{command[0]} did not accept the text")


def paste(selection: bool = False) -> str:
    """The copied text. Empty if there is none, or something else, such as a picture."""
    if _uses_wayland():
        command = ["wl-paste", *(["--primary"] if selection else [])]
        command += ["--no-newline", "--type", "text"]
    else:
        command = ["xsel", "--primary" if selection else "--clipboard", "--output"]
    done = _run(command, stdin=subprocess.DEVNULL, capture_output=True)
    if done.returncode != 0:
        problem = done.stderr.decode(errors="replace").strip()
        if "Nothing is copied" in problem or "not available as requested" in problem:
            return ""
        raise ClipboardError(problem.partition("\n")[0] or f"{command[0]} failed")
    return done.stdout.decode(errors="replace")


@contextlib.contextmanager
def selected(text: str):
    """Make the text the selection for a while. Only some terminals need it."""
    before = None
    try:
        before = paste(selection=True)
        copy(text, selection=True)
    except ClipboardError as exc:
        log.warning("Could not change the selection: %s", exc)
    try:
        yield
    finally:
        try:
            # If something else was selected in the meantime, leave that alone.
            if before is not None and paste(selection=True) == text:
                copy(before, selection=True)
        except ClipboardError as exc:
            log.warning("Could not restore the selection: %s", exc)


def press_paste() -> None:
    global _keyboard
    if _keyboard is None:
        # Kept until the app ends, so only the first paste has to wait.
        _keyboard = UInput({ecodes.EV_KEY: _SHORTCUT}, name=OWN_KEYBOARD)
        time.sleep(SETTLE_SECONDS)
    # As late as possible: the text would land in the password box of the lock screen.
    if not session_in_use():
        raise ClipboardError("The screen is locked.")
    for value, keys in ((1, _SHORTCUT), (0, reversed(_SHORTCUT))):
        for key in keys:
            _keyboard.write(ecodes.EV_KEY, key, value)
            _keyboard.syn()


def _uses_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY"))


def _run(command: list[str], **options) -> subprocess.CompletedProcess:
    # wl-copy keeps the text in a temporary file. This folder is private and in memory.
    folder = os.environ.get("XDG_RUNTIME_DIR")
    environment = os.environ | ({"TMPDIR": folder} if folder else {})
    try:
        return subprocess.run(command, env=environment, timeout=TIMEOUT, **options)
    except FileNotFoundError:
        package = "xsel" if command[0] == "xsel" else "wl-clipboard"
        raise ClipboardError(
            f"{command[0]} is missing. Install it with: sudo apt install {package}"
        ) from None
    except subprocess.TimeoutExpired:
        raise ClipboardError(f"{command[0]} did not answer") from None
