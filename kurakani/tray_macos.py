"""The icon in the menu bar of macOS.

It lives on the main thread, inside the event loop of the HUD. Like on Windows, menu
actions are handed to a function that carries them out on the UI thread.
"""

import io
import logging
import subprocess
import threading
from collections.abc import Callable

from AppKit import (
    NSApplication,
    NSControlStateValueOff,
    NSControlStateValueOn,
    NSImage,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSVariableStatusItemLength,
)
from Foundation import NSData, NSMakeSize, NSObject
from PyObjCTools import AppHelper

from .desktop import APP_TITLE
from .tray import Action, Look, Status, draw_icon

log = logging.getLogger(__name__)

POINTS = 18  # the height of the icon. The menu bar is at least 22 high


class KurakaniMenuTarget(NSObject):
    """Receives clicks in the menu and forwards them to Python functions."""

    def choose_(self, item):
        try:
            self.actions[item.tag()]()
        except Exception:
            log.exception("A menu action failed")

    # The app delegate. Called when the app is opened while it already runs.
    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        self.on_reopen()
        return False


class MacTray:
    """Create and start it on the main thread."""

    def __init__(
        self,
        get_status: Callable[[], Status],
        post: Callable[[Action], None],  # runs an action on the UI thread
        toggle_mute: Action,
        open_settings: Action,
        open_welcome: Action,
        show_log: Action,
        quit_app: Action,
    ):
        self._get_status = get_status
        self._shown: Status | None = None
        self._images: dict[Look, NSImage] = {}
        self._item = None

        self._target = KurakaniMenuTarget.alloc().init()
        self._target.actions = []
        self._target.on_reopen = lambda: post(open_welcome)
        self._menu = NSMenu.alloc().init()
        self._menu.setAutoenablesItems_(False)
        self._status_line = self._add("", None)
        self._update_action: Action | None = None
        self._update = self._add("", lambda: self._update_action and post(self._update_action))
        self._update.setHidden_(True)
        self._menu.addItem_(NSMenuItem.separatorItem())
        self._mute = self._add("Mute", lambda: post(toggle_mute))
        self._add("Open settings", lambda: post(open_settings))
        self._add("Permissions and help", lambda: post(open_welcome))
        self._add("Show log file", lambda: post(show_log))
        self._menu.addItem_(NSMenuItem.separatorItem())
        self._add(f"Quit {APP_TITLE}", lambda: post(quit_app))

    def _add(self, text: str, action: Action | None):
        item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            text, "choose:" if action else None, ""
        )
        if action is None:
            item.setEnabled_(False)
        else:
            item.setTarget_(self._target)
            item.setTag_(len(self._target.actions))
            self._target.actions.append(action)
        self._menu.addItem_(item)
        return item

    def start(self) -> None:
        NSApplication.sharedApplication().setDelegate_(self._target)
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(
            NSVariableStatusItemLength
        )
        self._item.setMenu_(self._menu)
        self._apply()

    def stop(self) -> None:
        item, self._item = self._item, None
        if item is not None:
            NSStatusBar.systemStatusBar().removeStatusItem_(item)

    # Any thread. These return at once.

    def refresh(self) -> None:
        AppHelper.callAfter(self._apply)

    def notify(self, message: str) -> None:
        def show() -> None:
            # As arguments, so that nothing in the text is read as a script.
            script = (
                "on run argv\n"
                "display notification (item 1 of argv) with title (item 2 of argv)\n"
                "end run"
            )
            subprocess.run(
                ["osascript", "-e", script, message, APP_TITLE], check=False,
                capture_output=True,
            )

        threading.Thread(target=show, name="notification", daemon=True).start()

    def show_update(self, text: str, action: Action) -> None:
        def show() -> None:
            self._update_action = action
            self._update.setTitle_(text)
            self._update.setHidden_(False)

        AppHelper.callAfter(show)

    # Main thread.

    def _apply(self) -> None:
        if self._item is None:
            return
        try:
            status = self._get_status()
            before, self._shown = self._shown, status
            if status == before:
                return
            button = self._item.button()
            if before is None or before.look is not status.look:
                button.setImage_(self._image(status.look))
            button.setToolTip_(f"{APP_TITLE}: {status.text}")
            button.setAccessibilityLabel_(f"{APP_TITLE}: {status.text}")
            self._status_line.setTitle_(status.text)
            self._mute.setState_(
                NSControlStateValueOn if status.muted else NSControlStateValueOff
            )
        except Exception:
            log.exception("The menu bar icon could not be updated")

    def _image(self, look: Look) -> NSImage:
        if look not in self._images:
            png = io.BytesIO()
            draw_icon(look, 2 * POINTS).save(png, "PNG")  # sharp on Retina screens
            data = png.getvalue()
            image = NSImage.alloc().initWithData_(
                NSData.dataWithBytes_length_(data, len(data))
            )
            image.setSize_(NSMakeSize(POINTS, POINTS))
            self._images[look] = image
        return self._images[look]
