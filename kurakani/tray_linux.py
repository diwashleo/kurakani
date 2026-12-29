"""The icon in the system tray of Linux, and notifications.

Both are messages on the session bus (D-Bus). The desktop draws the icon and the menu, and
asks for what they show: the protocols are StatusNotifierItem and com.canonical.dbusmenu.
KDE, COSMIC and the GNOME of Ubuntu show such icons. On a plain GNOME nothing shows them,
so Kurakani must be usable without.

One thread does all of it. Like on Windows, menu actions are handed to a function that
carries them out on the UI thread.
"""

import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

from jeepney import (
    DBusAddress, HeaderFields, MatchRule, Message, MessageType, message_bus,
    new_error, new_method_call, new_method_return, new_signal,
)
from jeepney.io import blocking
from jeepney.io.threading import DBusConnection, ReceiveStopped, open_dbus_connection

from .desktop import APP_TITLE
from .tray import Action, Look, Status, draw_icon

log = logging.getLogger(__name__)

ITEM = DBusAddress("/StatusNotifierItem", interface="org.kde.StatusNotifierItem")
MENU = DBusAddress("/StatusNotifierItem/menu", interface="com.canonical.dbusmenu")
WATCHER = DBusAddress(
    "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher", "org.kde.StatusNotifierWatcher"
)
NOTIFICATIONS = DBusAddress(
    "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
    "org.freedesktop.Notifications",
)
PROPERTIES = "org.freedesktop.DBus.Properties"

ICON_SIZES = (22, 32, 48)
STATUS_LINE, UPDATE, SEPARATOR, MUTE, SETTINGS, QUIT = range(1, 7)  # 0 is the menu

_STOP = object()


class _Unknown(Exception):
    """Somebody asked for something that is not there."""


class LinuxTray:
    def __init__(
        self,
        get_status: Callable[[], Status],
        post: Callable[[Action], None],  # runs an action on the UI thread
        toggle_mute: Action,
        open_settings: Action,
        quit_app: Action,
    ):
        self._get_status = get_status
        self._post = post
        self._open_settings = open_settings
        self._actions = {MUTE: toggle_mute, SETTINGS: open_settings, QUIT: quit_app}
        self._update_text = ""
        self._shown: Status | None = None
        self._shown_menu: dict[int, dict] | None = None
        self._revision = 1
        self._pictures: dict[Look, list[tuple[int, int, bytes]]] = {}
        self._connection: DBusConnection | None = None
        self._ended = False
        # What to do if a call of ours fails, by its serial number.
        self._calls: dict[int, Callable[[str], None]] = {}
        # None asks for a refresh, a string is a message to show.
        self._updates: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="tray", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout=3)

    # Any thread. These return at once.

    def refresh(self) -> None:
        self._put(None)

    def notify(self, message: str) -> None:
        self._put(message)

    def show_update(self, text: str, action: Action) -> None:
        self._actions[UPDATE] = action
        self._update_text = text
        self.refresh()

    def _put(self, update) -> None:
        self._updates.put(update)
        if self._ended:
            self._log_messages()
        elif (connection := self._connection) is not None:
            connection.interrupt()  # _run() is waiting for a message

    def _log_messages(self) -> None:
        """Without a session bus, the log is all there is."""
        while True:
            try:
                update = self._updates.get_nowait()
            except queue.Empty:
                return
            if isinstance(update, str):
                log.warning("%s", update)

    # The thread of the icon.

    def _run(self) -> None:
        try:
            with open_dbus_connection() as connection:
                self._connection = connection
                self._serve(connection)
        except Exception as exc:
            log.warning(
                "The tray icon and notifications do not work. Dictation does: %s",
                exc or type(exc).__name__,
            )
        finally:
            self._connection = None
            self._ended = True
            self._log_messages()

    def _serve(self, connection: DBusConnection) -> None:
        # The panel may start after Kurakani, or start again.
        appeared = MatchRule(
            type="signal", sender=message_bus.bus_name, interface=message_bus.interface,
            member="NameOwnerChanged", path=message_bus.object_path,
        )
        appeared.add_arg_condition(0, WATCHER.bus_name)
        self._call(message_bus.AddMatch(appeared), log.debug)
        self._register()
        while self._carry_out_updates():
            try:
                message = connection.receive()
            except ReceiveStopped:
                connection.reset_interrupt()  # before looking at the updates again
                continue
            try:
                self._on_message(message)
            except Exception:
                log.exception("A message to the tray icon failed")

    def _carry_out_updates(self) -> bool:
        """Returns whether to go on."""
        refresh = self._shown is None
        while True:
            try:
                update = self._updates.get_nowait()
            except queue.Empty:
                break
            if update is _STOP:
                return False
            if update is None:
                refresh = True
            else:
                self._show_message(update)
        if refresh:
            self._refresh()
        return True

    def _call(self, message: Message, on_error: Callable[[str], Any]) -> None:
        """Without waiting for the answer, which _on_message() gets."""
        serial = next(self._connection.outgoing_serial)
        self._calls[serial] = on_error
        self._connection.send(message, serial=serial)

    def _register(self) -> None:
        self._call(
            new_method_call(
                WATCHER, "RegisterStatusNotifierItem", "s", (self._connection.unique_name,)
            ),
            lambda _: log.info(
                "This desktop shows no tray icons. To open the settings, start Kurakani "
                "once more"
            ),
        )

    def _show_message(self, text: str) -> None:
        self._call(
            _notification(text),
            lambda error: log.warning("%s (No notification: %s)", text, error),
        )

    def _refresh(self) -> None:
        """Tell the desktop what changed. It then asks for the new values."""
        status = self._get_status()
        before, self._shown = self._shown, status
        menu = self._menu_items(status)
        menu_before, self._shown_menu = self._shown_menu, menu
        if before is None:
            return
        if before.look is not status.look:
            self._signal(ITEM, "NewIcon")
        if before.text != status.text:
            self._signal(ITEM, "NewToolTip")
        changed = [(i, menu[i]) for i in menu if menu[i] != menu_before[i]]
        if changed:
            self._revision += 1
            self._signal(MENU, "ItemsPropertiesUpdated", "a(ia{sv})a(ias)", (changed, []))
            # Some desktops only listen to this one.
            self._signal(MENU, "LayoutUpdated", "ui", (self._revision, 0))

    def _signal(self, sender: DBusAddress, name: str, signature=None, body=()) -> None:
        self._connection.send(new_signal(sender, name, signature, body))

    # What the desktop asks for.

    def _on_message(self, message: Message) -> None:
        fields = message.header.fields
        kind = message.header.message_type
        if kind in (MessageType.method_return, MessageType.error):
            on_error = self._calls.pop(fields.get(HeaderFields.reply_serial), None)
            if kind is MessageType.error and on_error is not None:
                on_error(str(message.body[0] if message.body else fields[HeaderFields.error_name]))
        elif kind is MessageType.signal:
            if fields.get(HeaderFields.member) == "NameOwnerChanged":
                name, _, new_owner = message.body
                if name == WATCHER.bus_name and new_owner:
                    self._register()
        elif kind is MessageType.method_call:
            try:
                signature, body = self._answer(
                    fields.get(HeaderFields.path), fields.get(HeaderFields.interface),
                    fields[HeaderFields.member], message.body,
                )
                reply = new_method_return(message, signature, body)
            except (_Unknown, ValueError, TypeError, IndexError) as exc:
                error = "org.freedesktop.DBus.Error.InvalidArgs"
                if isinstance(exc, _Unknown):
                    error = "org.freedesktop.DBus.Error.UnknownMethod"
                reply = new_error(message, error, "s", (str(exc),))
            self._connection.send(reply)

    def _answer(self, path: str, interface: str | None, method: str, body: tuple) -> tuple:
        """The signature and the values of the answer."""
        if interface == PROPERTIES and path in (ITEM.object_path, MENU.object_path):
            values = self._item_values() if path == ITEM.object_path else self._menu_values()
            if method == "GetAll":
                return "a{sv}", (values,)
            if method == "Get" and body[1] in values:
                return "v", (values[body[1]],)
        elif path == ITEM.object_path:
            if method == "Activate":
                self._post(self._open_settings)
                return None, ()
            if method in ("ContextMenu", "SecondaryActivate", "Scroll"):
                return None, ()
        elif path == MENU.object_path:
            return self._answer_menu(method, body)
        raise _Unknown(f"There is no {method} at {path}")

    def _item_values(self) -> dict[str, tuple[str, Any]]:
        status = self._shown
        no_picture = ("a(iiay)", [])
        return {
            "Category": ("s", "ApplicationStatus"),
            "Id": ("s", "kurakani"),
            "Title": ("s", APP_TITLE),
            "Status": ("s", "Active"),
            "WindowId": ("i", 0),
            "IconThemePath": ("s", ""),
            "IconName": ("s", ""),
            "IconPixmap": ("a(iiay)", self._picture(status.look)),
            "OverlayIconName": ("s", ""),
            "OverlayIconPixmap": no_picture,
            "AttentionIconName": ("s", ""),
            "AttentionIconPixmap": no_picture,
            "AttentionMovieName": ("s", ""),
            "ToolTip": ("(sa(iiay)ss)", ("", [], APP_TITLE, status.text)),
            "ItemIsMenu": ("b", True),  # a click opens the menu
            "Menu": ("o", MENU.object_path),
        }

    def _picture(self, look: Look) -> list[tuple[int, int, bytes]]:
        if look not in self._pictures:
            self._pictures[look] = [(n, n, _argb(draw_icon(look, n))) for n in ICON_SIZES]
        return self._pictures[look]

    @staticmethod
    def _menu_values() -> dict[str, tuple[str, Any]]:
        return {
            "Version": ("u", 3),
            "TextDirection": ("s", "ltr"),
            "Status": ("s", "normal"),
            "IconThemePath": ("as", []),
        }

    def _menu_items(self, status: Status) -> dict[int, dict[str, tuple[str, Any]]]:
        def item(text: str, enabled: bool = True, visible: bool = True) -> dict:
            return {
                "label": ("s", text.replace("_", "__")),  # one would mark a shortcut
                "enabled": ("b", enabled), "visible": ("b", visible),
            }

        return {
            STATUS_LINE: item(status.text, enabled=False),
            UPDATE: item(self._update_text, visible=bool(self._update_text)),
            SEPARATOR: {"type": ("s", "separator"), "visible": ("b", True)},
            MUTE: item("Mute") | {
                "toggle-type": ("s", "checkmark"), "toggle-state": ("i", int(status.muted)),
            },
            SETTINGS: item("Open settings"),
            QUIT: item("Quit"),
        }

    def _answer_menu(self, method: str, body: tuple) -> tuple:
        items = {0: {"children-display": ("s", "submenu")}, **self._shown_menu}

        def chosen(number: int, names: list[str]) -> dict:
            return {k: v for k, v in items[number].items() if not names or k in names}

        if method == "GetLayout":
            parent, depth, names = body
            if parent not in items:
                raise ValueError(f"There is no menu item {parent}")
            children = [
                ("(ia{sv}av)", (number, chosen(number, names), []))
                for number in items if number != 0 and parent == 0 and depth != 0
            ]
            return "u(ia{sv}av)", (self._revision, (parent, chosen(parent, names), children))
        if method == "GetGroupProperties":
            numbers, names = body
            found = [(n, chosen(n, names)) for n in numbers or items if n in items]
            return "a(ia{sv})", (found,)
        if method == "GetProperty":
            number, name = body
            if name not in items.get(number, {}):
                raise ValueError(f"There is no {name} of menu item {number}")
            return "v", (items[number][name],)
        if method == "Event":
            self._on_event(*body[:2])
            return None, ()
        if method == "EventGroup":
            for number, event, *_ in body[0]:
                self._on_event(number, event)
            return "ai", ([n for n, *_ in body[0] if n not in items],)
        if method == "AboutToShow":
            return "b", (False,)
        if method == "AboutToShowGroup":
            return "aiai", ([], [n for n in body[0] if n not in items])
        raise _Unknown(f"There is no {method} in the menu")

    def _on_event(self, number: int, event: str) -> None:
        action = self._actions.get(number)
        if event == "clicked" and action is not None:
            self._post(action)


def _notification(text: str) -> Message:
    size = 64
    picture = draw_icon(Look.IDLE, size)
    image = (size, size, 4 * size, True, 8, 4, picture.tobytes())
    return new_method_call(
        NOTIFICATIONS, "Notify", "susssasa{sv}i",
        # Not escaped: COSMIC says that it knows markup, but shows it as it is.
        (APP_TITLE, 0, "", APP_TITLE, text, [], {"image-data": ("(iiibiiay)", image)}, -1),
    )


def show_notification(text: str, seconds: float = 10) -> bool:
    """Without a LinuxTray, for when the app cannot start. Returns whether it worked.

    Right after signing in, the notifications of the desktop may not be there yet.
    """
    end = time.monotonic() + seconds
    while True:
        try:
            with blocking.open_dbus_connection() as connection:
                reply = connection.send_and_get_reply(_notification(text), timeout=5)
            if reply.header.message_type is not MessageType.error:
                return True
        except Exception as exc:
            log.debug("No notification: %s", exc)
        if time.monotonic() >= end:
            return False
        time.sleep(0.5)


def _argb(picture) -> bytes:
    """The order of colours that the protocol wants. Pillow has the alpha last."""
    red, green, blue, alpha = picture.split()
    return b"".join(
        bytes(pixel) for pixel in zip(*(c.tobytes() for c in (alpha, red, green, blue)))
    )
