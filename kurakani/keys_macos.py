"""Key codes of a Mac keyboard. They name positions, so no layout is needed."""

# Modifiers: key code, name, the flag of that very key, the flag of its kind.
# From IOLLEvent.h. Both sides share the second flag.
MODIFIERS = {
    59: ("ctrl_l", 0x0001, 0x040000),
    62: ("ctrl_r", 0x2000, 0x040000),
    56: ("shift", 0x0002, 0x020000),
    60: ("shift_r", 0x0004, 0x020000),
    55: ("cmd", 0x0008, 0x100000),
    54: ("cmd_r", 0x0010, 0x100000),
    58: ("alt_l", 0x0020, 0x080000),
    61: ("alt_r", 0x0040, 0x080000),
}

SPECIAL = {
    122: "f1", 120: "f2", 99: "f3", 118: "f4", 96: "f5", 97: "f6", 98: "f7",
    100: "f8", 101: "f9", 109: "f10", 103: "f11", 111: "f12", 105: "f13", 107: "f14",
    113: "f15", 106: "f16", 64: "f17", 79: "f18", 80: "f19", 90: "f20",
    36: "enter", 48: "tab", 49: "space", 51: "backspace", 53: "esc", 57: "caps_lock",
    115: "home", 116: "page_up", 117: "delete", 119: "end", 121: "page_down",
    123: "left", 124: "right", 125: "down", 126: "up",
}

# Letters and digits, where they are on a US keyboard.
_CHARACTERS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
    "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "1": 18, "2": 19,
    "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26, "8": 28, "0": 29, "o": 31,
    "u": 32, "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46,
}

NAMES = SPECIAL | {code: name for code, (name, _, _) in MODIFIERS.items()}
_CODES = _CHARACTERS | {name: code for code, name in NAMES.items()} | {
    "ctrl": 59, "shift_l": 56, "cmd_l": 55, "alt": 58, "alt_gr": 61,
}


def code_of(name: str) -> int:
    try:
        return _CODES[name.lower()]
    except KeyError:
        raise ValueError(
            f"Unknown hotkey {name!r}. Use one of: {', '.join(sorted(_CODES))}"
        ) from None


def modifier_is_down(code: int, flags: int) -> bool:
    """Whether this modifier is held, according to the flags of an event."""
    _, own, kind = MODIFIERS[code]
    if flags & own:
        return True
    # Some remapping tools only set the shared flag.
    sides = sum(flag for _, flag, other in MODIFIERS.values() if other == kind)
    return bool(flags & kind) and not flags & sides
