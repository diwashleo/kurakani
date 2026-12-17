"""The hotkey on Windows, with pynput."""

from pynput import keyboard
from pynput.keyboard import Key, KeyCode

from .hotkey_rules import HotkeyRules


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


class HotkeyListener(HotkeyRules):
    def __init__(self, *arguments):
        super().__init__(*arguments)
        self._listener = self._new_listener()

    def _set_hotkey(self, name: str) -> None:
        self._hotkey = parse_hotkey(name)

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

    def _matches(self, key) -> bool:
        if isinstance(self._hotkey, KeyCode):
            char = getattr(key, "char", None)
            return char is not None and char.lower() == self._hotkey.char
        return key == self._hotkey

    def _name(self, key) -> str | None:
        return key.name if isinstance(key, Key) else None
