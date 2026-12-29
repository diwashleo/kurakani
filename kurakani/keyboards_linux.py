"""The keyboards of a Linux computer and the names of their keys.

Keys are the key codes of the kernel. They name positions, so no layout is needed,
and they are the same on every desktop, with Wayland and with X11.
"""

import os
import string
import struct
from pathlib import Path

from evdev import ecodes

OWN_KEYBOARD = "Kurakani paste"  # the virtual one of paste_linux.py
VIRTUAL_KEYBOARDS = Path("/dev/uinput")  # where they are made
_DEVICES = Path("/dev/input")
_DESCRIPTIONS = Path("/sys/class/input")  # everyone may read these

NAMES = {
    ecodes.KEY_LEFTCTRL: "ctrl_l", ecodes.KEY_RIGHTCTRL: "ctrl_r",
    ecodes.KEY_LEFTSHIFT: "shift", ecodes.KEY_RIGHTSHIFT: "shift_r",
    ecodes.KEY_LEFTALT: "alt_l", ecodes.KEY_RIGHTALT: "alt_r",
    ecodes.KEY_LEFTMETA: "cmd", ecodes.KEY_RIGHTMETA: "cmd_r",
    ecodes.KEY_ENTER: "enter", ecodes.KEY_TAB: "tab", ecodes.KEY_SPACE: "space",
    ecodes.KEY_BACKSPACE: "backspace", ecodes.KEY_ESC: "esc",
    ecodes.KEY_CAPSLOCK: "caps_lock", ecodes.KEY_INSERT: "insert",
    ecodes.KEY_DELETE: "delete", ecodes.KEY_HOME: "home", ecodes.KEY_END: "end",
    ecodes.KEY_PAGEUP: "page_up", ecodes.KEY_PAGEDOWN: "page_down",
    ecodes.KEY_LEFT: "left", ecodes.KEY_RIGHT: "right", ecodes.KEY_UP: "up",
    ecodes.KEY_DOWN: "down",
} | {ecodes.ecodes[f"KEY_F{number}"]: f"f{number}" for number in range(1, 25)}

# Letters and digits, where they are on a US keyboard.
_CHARACTERS = {
    character: ecodes.ecodes[f"KEY_{character.upper()}"]
    for character in string.ascii_lowercase + string.digits
}
_CODES = _CHARACTERS | {name: code for code, name in NAMES.items()} | {
    "ctrl": ecodes.KEY_LEFTCTRL, "shift_l": ecodes.KEY_LEFTSHIFT,
    "cmd_l": ecodes.KEY_LEFTMETA, "alt": ecodes.KEY_LEFTALT,
    "alt_gr": ecodes.KEY_RIGHTALT,
}


def code_of(name: str) -> int:
    try:
        return _CODES[name.lower()]
    except KeyError:
        raise ValueError(
            f"Unknown hotkey {name!r}. Use one of: {', '.join(sorted(_CODES))}"
        ) from None


def keyboards() -> list[Path]:
    """Every device with a key that could be the hotkey, readable or not.

    Goes by the descriptions, so that no mouse or power button is ever opened. Our own
    keyboard is left out, or pasting would cancel a dictation.
    """
    return [
        _DEVICES / entry.name for entry in _DESCRIPTIONS.glob("event*")
        if not _key_codes(entry).isdisjoint(_CODES.values())
        and _read(entry / "device/name").strip() != OWN_KEYBOARD
    ]


def may_read_keyboards() -> bool:
    """False only if there are keyboards and none of them can be read."""
    found = keyboards()
    return not found or any(os.access(path, os.R_OK) for path in found)


def may_press_keys() -> bool:
    return os.access(VIRTUAL_KEYBOARDS, os.W_OK)


def _read(description: Path) -> str:
    try:
        return description.read_text(errors="replace")
    except OSError:
        return ""  # unplugged just now


def _key_codes(entry: Path) -> set[int]:
    words = _read(entry / "device/capabilities/key").split()
    # One bit for each key code, in words of the size of a C long, the last one first.
    size = 8 * struct.calcsize("l")
    return {
        index * size + bit
        for index, word in enumerate(reversed(words))
        for bit in range(size) if int(word, 16) >> bit & 1
    }
