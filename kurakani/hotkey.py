"""Global push-to-talk key detection: picks the listener for this OS."""

import sys

if sys.platform == "darwin":
    from .hotkey_macos import HotkeyListener
else:
    from .hotkey_windows import HotkeyListener

__all__ = ["HotkeyListener"]
