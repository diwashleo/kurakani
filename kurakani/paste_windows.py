"""The clipboard and the paste shortcut on Windows."""

import pyperclip
from pynput.keyboard import Controller, Key, KeyCode

ClipboardError = pyperclip.PyperclipException

_keyboard = Controller()
# The virtual key code for V also works on non-Latin layouts.
_V = KeyCode.from_vk(0x56)


def copy(text: str) -> None:
    pyperclip.copy(text)


def paste() -> str:
    return pyperclip.paste()


def press_paste() -> None:
    with _keyboard.pressed(Key.ctrl):
        _keyboard.tap(_V)
