"""The clipboard and the paste shortcut on macOS."""

import objc
import Quartz
from AppKit import NSPasteboard, NSPasteboardTypeString

# Marks our own key events, so that the hotkey listener can tell them apart.
OWN_EVENT = 0x4B55524B
_V = 9  # the key code of V


class ClipboardError(Exception):
    """macOS did not accept the text."""


def copy(text: str, board=None) -> None:
    with objc.autorelease_pool():
        board = board or NSPasteboard.generalPasteboard()
        board.clearContents()
        if text and not board.setString_forType_(text, NSPasteboardTypeString):
            raise ClipboardError("macOS did not accept the text")


def paste(board=None) -> str:
    with objc.autorelease_pool():
        board = board or NSPasteboard.generalPasteboard()
        return str(board.stringForType_(NSPasteboardTypeString) or "")


def press_paste() -> None:
    """Command+V, with no other modifier even if one is still held."""
    for down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(None, _V, down)
        Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventSetIntegerValueField(
            event, Quartz.kCGEventSourceUserData, OWN_EVENT
        )
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
