"""Tests for the tray icon and the notifications of Linux.

They use a message bus of their own, so nothing shows up on the desktop. The test plays
the part of the panel.
"""

import os
import shutil
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

if sys.platform != "linux":
    raise unittest.SkipTest("Linux only")

from jeepney import (
    DBusAddress, HeaderFields, MessageType, message_bus, new_error, new_method_call,
    new_method_return,
)
from jeepney.io.blocking import open_dbus_connection

from kurakani import tray_linux
from kurakani.tray import Look, Status, draw_icon
from kurakani.tray_linux import ITEM, MENU, NOTIFICATIONS, PROPERTIES, WATCHER, LinuxTray

IDLE = Status(Look.IDLE, "Ready", False)


def wait_for(condition, seconds=3) -> bool:
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return bool(condition())


class Desktop:
    """Owns the names of a panel and of a notification service, and answers."""

    def __init__(self, *names: str, refuse: bool = False):
        self.calls: list[tuple[str, tuple]] = []
        self._refuse = refuse
        self._connection = open_dbus_connection()
        for name in names:
            self._connection.send_and_get_reply(message_bus.RequestName(name), timeout=3)
        self._leaving = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._leaving:
            try:
                message = self._connection.receive(timeout=0.05)
            except TimeoutError:
                continue
            except ConnectionError:
                return  # the bus went away
            if message.header.message_type is not MessageType.method_call:
                continue
            self.calls.append((message.header.fields[HeaderFields.member], message.body))
            if self._refuse:
                reply = new_error(message, "org.example.Error", "s", ("Not today",))
            else:
                reply = new_method_return(message)
            self._connection.send(reply)

    def bodies(self, method: str) -> list[tuple]:
        return [body for name, body in self.calls if name == method]

    def leave(self) -> None:
        self._leaving = True
        self._thread.join()
        self._connection.close()


@unittest.skipUnless(shutil.which("dbus-daemon"), "needs dbus-daemon")
class TrayIcon(unittest.TestCase):
    def setUp(self):
        self.bus = subprocess.Popen(
            ["dbus-daemon", "--session", "--nofork", "--print-address"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        self.addCleanup(self.bus.stdout.close)
        self.addCleanup(self.bus.wait)
        self.addCleanup(self.bus.terminate)
        address = self.bus.stdout.readline().strip()
        patcher = mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.status = IDLE
        self.posted = []

    def desktop(self, *names, **options) -> Desktop:
        desktop = Desktop(*names, **options)
        self.addCleanup(desktop.leave)
        return desktop

    def tray(self) -> LinuxTray:
        tray = LinuxTray(lambda: self.status, self.posted.append, "mute", "settings", "quit")
        tray.start()
        self.addCleanup(tray.stop)
        return tray

    def connected(self) -> LinuxTray:
        """With a panel, and ready to be asked."""
        panel = self.desktop(WATCHER.bus_name)
        tray = self.tray()
        self.assertTrue(wait_for(lambda: panel.bodies("RegisterStatusNotifierItem")))
        (self.name,) = panel.bodies("RegisterStatusNotifierItem")[0]
        self.client = open_dbus_connection()
        self.addCleanup(self.client.close)
        for sender in (ITEM, MENU):
            rule = f"type='signal',interface='{sender.interface}'"
            self.client.send_and_get_reply(message_bus.AddMatch(rule), timeout=3)
        return tray

    def ask(self, target: DBusAddress, method: str, signature=None, body=()):
        address = DBusAddress(target.object_path, self.name, target.interface)
        reply = self.client.send_and_get_reply(
            new_method_call(address, method, signature, body), timeout=3
        )
        if reply.header.message_type is MessageType.error:
            raise LookupError(reply.body[0])
        return reply.body

    def values(self, target: DBusAddress) -> dict:
        address = DBusAddress(target.object_path, interface=PROPERTIES)
        (values,) = self.ask(address, "GetAll", "s", (target.interface,))
        return {name: value for name, (_, value) in values.items()}

    def menu(self) -> dict[int, dict]:
        _, (_, _, children) = self.ask(MENU, "GetLayout", "iias", (0, -1, []))
        return {
            number: {name: value for name, (_, value) in shown.items()}
            for _, (number, shown, _) in children
        }

    def signals(self, *expected: str) -> dict[str, tuple]:
        found = {}
        while set(expected) - set(found):
            message = self.client.receive(timeout=3)
            if message.header.message_type is MessageType.signal:
                found[message.header.fields[HeaderFields.member]] = message.body
        return found

    def test_the_icon_follows_the_status(self):
        tray = self.connected()
        for look in (Look.RECORDING, Look.PROCESSING, Look.MUTED, Look.IDLE):
            with self.subTest(look):
                self.status = Status(look, look.value, False)
                tray.refresh()
                self.signals("NewIcon", "NewToolTip")
                values = self.values(ITEM)
                self.assertEqual(values["ToolTip"][3], look.value)
                for width, height, data in values["IconPixmap"]:
                    picture = draw_icon(look, width)
                    self.assertEqual(len(data), 4 * width * height)
                    middle = (width * (height // 2) + width // 2)
                    red, green, blue, alpha = picture.getpixel((width // 2, height // 2))
                    self.assertEqual(
                        tuple(data[4 * middle:4 * middle + 4]), (alpha, red, green, blue)
                    )

    def test_the_menu(self):
        self.connected()
        self.assertEqual(self.values(ITEM)["Menu"], MENU.object_path)
        menu = self.menu()
        shown = [item.get("label", "-") for item in menu.values() if item["visible"]]
        self.assertEqual(shown, ["Ready", "-", "Mute", "Open settings", "Quit"])
        self.assertFalse(menu[tray_linux.STATUS_LINE]["enabled"])
        for number in menu:
            self.ask(MENU, "Event", "isvu", (number, "hovered", ("s", ""), 0))
            self.ask(MENU, "Event", "isvu", (number, "clicked", ("s", ""), 0))
        self.assertEqual(self.posted, ["mute", "settings", "quit"])
        self.ask(ITEM, "Activate", "ii", (0, 0))
        self.assertEqual(self.posted[-1], "settings")

    def test_the_menu_changes(self):
        tray = self.connected()
        revision, _ = self.ask(MENU, "GetLayout", "iias", (0, 0, []))
        self.status = Status(Look.MUTED, "Muted", True)
        tray.refresh()
        found = self.signals("ItemsPropertiesUpdated", "LayoutUpdated")
        self.assertGreater(found["LayoutUpdated"][0], revision)
        changed = {number for number, _ in found["ItemsPropertiesUpdated"][0]}
        self.assertEqual(changed, {tray_linux.STATUS_LINE, tray_linux.MUTE})
        self.assertEqual(self.menu()[tray_linux.MUTE]["toggle-state"], 1)

        tray.show_update("Update available: version 9_1", "open page")
        self.signals("LayoutUpdated")
        item = self.menu()[tray_linux.UPDATE]
        self.assertEqual((item["visible"], item["label"]), (True, "Update available: version 9__1"))
        self.ask(MENU, "EventGroup", "a(isvu)", ([(tray_linux.UPDATE, "clicked", ("s", ""), 0)],))
        self.assertEqual(self.posted, ["open page"])

    def test_strange_questions(self):
        self.connected()
        for question in (
            (ITEM, "Nonsense"), (MENU, "Nonsense"), (MENU, "GetLayout"),
            (MENU, "GetLayout", "iias", (77, -1, [])), (MENU, "GetProperty", "is", (77, "label")),
            (DBusAddress("/elsewhere", interface="org.example.X"), "Hello"),
            (DBusAddress(ITEM.object_path, interface=PROPERTIES), "Get", "ss", ("x", "Nonsense")),
        ):
            with self.subTest(question[1:]), self.assertRaises(LookupError):
                self.ask(*question)
        self.assertEqual(self.values(ITEM)["Id"], "kurakani")  # still there

    def test_a_restarted_panel_gets_the_icon_again(self):
        first = Desktop(WATCHER.bus_name)
        self.tray()
        self.assertTrue(wait_for(lambda: first.calls))
        first.leave()
        second = self.desktop(WATCHER.bus_name)
        self.assertTrue(wait_for(lambda: second.bodies("RegisterStatusNotifierItem")))

    def test_no_panel(self):
        with self.assertLogs(tray_linux.log, "INFO") as logs:
            self.tray()
            self.assertTrue(wait_for(lambda: logs.output))
        self.assertIn("shows no tray icons", logs.output[0])

    def test_notifications(self):
        service = self.desktop(NOTIFICATIONS.bus_name)
        self.tray().notify("Fish & <chips>")
        self.assertTrue(wait_for(lambda: service.bodies("Notify")))
        app, _, _, title, text, _, hints, _ = service.bodies("Notify")[0]
        self.assertEqual((app, title, text), ("Kurakani", "Kurakani", "Fish & <chips>"))
        width, height, stride, _, _, _, data = hints["image-data"][1]
        self.assertEqual(len(data), stride * height)

    def test_a_message_without_the_tray(self):
        self.assertFalse(tray_linux.show_notification("Too early", seconds=0))
        with mock.patch.object(tray_linux.time, "sleep") as sleep:
            sleep.side_effect = lambda _: services or services.append(
                self.desktop(NOTIFICATIONS.bus_name)
            )
            services = []
            self.assertTrue(tray_linux.show_notification("It could not start"))
        self.assertEqual(services[0].bodies("Notify")[0][4], "It could not start")

    def test_messages_are_logged_if_nothing_shows_them(self):
        self.desktop(NOTIFICATIONS.bus_name, refuse=True)
        tray = self.tray()
        with self.assertLogs(tray_linux.log, "WARNING") as logs:
            tray.notify("No microphone")
            self.assertTrue(wait_for(lambda: logs.output))
        self.assertIn("No microphone", logs.output[0])

    def test_the_bus_goes_away(self):
        tray = self.connected()
        with self.assertLogs(tray_linux.log, "WARNING") as logs:
            self.bus.terminate()
            self.assertTrue(wait_for(lambda: not tray._thread.is_alive()))
            tray.notify("No microphone")
            tray.refresh()
        self.assertIn("No microphone", logs.output[-1])

    def test_no_bus(self):
        with (
            mock.patch.dict(os.environ, DBUS_SESSION_BUS_ADDRESS="unix:path=/nowhere"),
            self.assertLogs(tray_linux.log, "WARNING") as logs,
        ):
            tray = self.tray()
            tray.notify("No microphone")
            self.assertTrue(wait_for(lambda: any("No microphone" in x for x in logs.output)))

    def test_many_changes_at_once(self):
        tray = self.connected()

        def change() -> None:
            for number in range(300):
                self.status = Status(Look.RECORDING, str(number), False)
                tray.refresh()

        threads = [threading.Thread(target=change) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
            self.assertFalse(thread.is_alive())
        self.status = Status(Look.IDLE, "The last", False)
        tray.refresh()
        self.assertTrue(wait_for(lambda: self.values(ITEM)["ToolTip"][3] == "The last"))
        tray.stop()
        self.assertFalse(tray._thread.is_alive())


if __name__ == "__main__":
    unittest.main()
