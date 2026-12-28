"""The check for a new version. Nothing here reaches the network."""

import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from kurakani import config, updates
from kurakani.config import read_state

INSTALLER = {"darwin": "Kurakani-1.2.0.dmg", "linux": "kurakani_1.2.0_amd64.deb"}.get(
    sys.platform, "KurakaniSetup-1.2.0.exe"
)


def release(tag="v1.2.0", **changes):
    data = {
        "tag_name": tag,
        "draft": False,
        "prerelease": False,
        "html_url": f"https://github.com/diwashleo/kurakani/releases/tag/{tag}",
        "assets": [{"name": INSTALLER}, {"name": "SHA256SUMS.txt"}],
    }
    return data | changes


class Versions(unittest.TestCase):
    def test_order(self):
        ordered = ["1.0.0", "1.1.0-beta.1", "1.1.0-beta.2", "1.1.0", "v1.1.1", "1.10.0"]
        keys = [updates.version_key(v) for v in ordered]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(len(set(keys)), len(keys))

    def test_not_a_version(self):
        for text in ("", "latest", "1.2", "1.2.3-rc.1", "1.2.3.4"):
            self.assertIsNone(updates.version_key(text), text)


class NewerRelease(unittest.TestCase):
    def test_newer(self):
        found = updates.newer_release(release(), current="1.1.0")
        self.assertEqual(found.version, "1.2.0")
        self.assertEqual(
            found.page, "https://github.com/diwashleo/kurakani/releases/tag/v1.2.0"
        )

    def test_same_or_older(self):
        self.assertIsNone(updates.newer_release(release("v1.1.0"), current="1.1.0"))
        self.assertIsNone(updates.newer_release(release("v1.0.0"), current="1.1.0"))

    def test_final_after_beta(self):
        found = updates.newer_release(release("v1.1.0"), current="1.1.0-beta.2")
        self.assertEqual(found.version, "1.1.0")

    def test_pre_release_and_draft_are_ignored(self):
        for changes in ({"prerelease": True}, {"draft": True}):
            self.assertIsNone(updates.newer_release(release(**changes), current="1.1.0"))

    def test_needs_an_installer_for_this_system(self):
        other = "Kurakani-1.2.0.dmg" if sys.platform != "darwin" else "KurakaniSetup.exe"
        self.assertIsNone(
            updates.newer_release(release(assets=[{"name": other}]), current="1.1.0")
        )
        self.assertIsNone(updates.newer_release(release(assets=[]), current="1.1.0"))

    def test_one_release_for_both_systems(self):
        both = release(assets=[
            {"name": "KurakaniSetup-1.2.0.exe"}, {"name": "Kurakani-1.2.0-mac.dmg"},
        ])
        for installer in (".exe", ".dmg"):
            with self.subTest(installer), mock.patch.object(updates, "INSTALLER", installer):
                self.assertEqual(
                    updates.newer_release(both, current="1.1.3").version, "1.2.0"
                )
                self.assertEqual(
                    updates.newer_release(both, current="1.1.3-beta.1").version, "1.2.0"
                )

    def test_only_opens_kurakani_pages(self):
        found = updates.newer_release(
            release(html_url="https://example.com/download"), current="1.1.0"
        )
        self.assertEqual(found.page, "https://github.com/diwashleo/kurakani/releases/latest")

    def test_strange_answers(self):
        for data in (None, [], "text", {}, {"tag_name": 5}, release(assets="x"),
                     release(assets=[None, 3])):
            self.assertIsNone(updates.newer_release(data, current="1.1.0"))


class Request(unittest.TestCase):
    def test_sends_nothing_about_the_user(self):
        import requests

        answer = mock.Mock()
        answer.json.return_value = release()
        with mock.patch.object(requests, "get", return_value=answer) as get:
            self.assertEqual(updates.fetch(), release())
        (url,), options = get.call_args
        self.assertEqual(url, "https://api.github.com/repos/diwashleo/kurakani/releases/latest")
        self.assertEqual(
            options["headers"],
            {"Accept": "application/vnd.github+json", "User-Agent": "Kurakani"},
        )
        self.assertEqual(set(options), {"headers", "auth", "timeout", "allow_redirects"})
        self.assertEqual(options["timeout"], 10)
        # The authentication given changes nothing, and keeps ~/.netrc out.
        request = requests.Request("GET", url).prepare()
        self.assertIs(options["auth"](request), request)
        self.assertNotIn("Authorization", request.headers)

    def test_a_netrc_password_is_not_sent(self):
        import requests

        with tempfile.TemporaryDirectory() as folder:
            netrc = Path(folder, ".netrc")
            netrc.write_text("machine api.github.com login someone password secret\n")
            sent = []

            def send(session, request, **_):
                sent.append(request)
                raise requests.ConnectionError("no network in tests")

            with mock.patch.dict("os.environ", {"NETRC": str(netrc)}), \
                    mock.patch.object(requests.Session, "send", send):
                with self.assertRaises(requests.ConnectionError):
                    updates.fetch()
        self.assertNotIn("Authorization", sent[0].headers)


class Checking(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name, "state.json")
        self.found = []
        self.on = True
        self.answer = release()

    def checker(self, **options):
        def get():
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer

        return updates.Checker(
            lambda: self.on, lambda r, first: self.found.append((r.version, first)),
            self.state, get=get, **options,
        )

    def test_notified_once_for_each_version(self):
        with mock.patch.object(updates, "__version__", "1.1.0"):
            self.checker().check()
            self.checker().check()  # as after a restart
            self.answer = release("v1.3.0")
            self.checker().check()
        self.assertEqual(self.found, [("1.2.0", True), ("1.2.0", False), ("1.3.0", True)])
        self.assertEqual(read_state(self.state)["update_told"], "1.3.0")

    def test_up_to_date(self):
        with mock.patch.object(updates, "__version__", "1.2.0"):
            with self.assertLogs("kurakani.updates", "INFO") as logs:
                self.assertIsNone(self.checker().check())
        self.assertEqual(self.found, [])
        self.assertIn("is the latest version", logs.output[0])
        self.assertFalse(self.state.exists())

    def test_failure_is_only_logged(self):
        import requests

        for problem in (requests.ConnectionError("no internet"),
                        requests.Timeout("slow"), ValueError("not JSON")):
            self.answer = problem
            with self.assertLogs("kurakani.updates", "INFO") as logs:
                self.assertIsNone(self.checker().check())
            self.assertIn("Could not check for a new version", logs.output[0])
        self.assertEqual(self.found, [])

    def test_a_failing_menu_does_not_stop_it(self):
        checker = updates.Checker(
            lambda: True, mock.Mock(side_effect=RuntimeError("no icon")), self.state,
            get=lambda: self.answer,
        )
        with mock.patch.object(updates, "__version__", "1.1.0"), \
                self.assertLogs("kurakani.updates", "ERROR"):
            self.assertEqual(checker.check().version, "1.2.0")

    def test_at_startup_and_after_turning_on(self):
        checked = threading.Event()
        calls = []

        def get():
            calls.append(1)
            checked.set()
            return self.answer

        self.on = False
        checker = updates.Checker(
            lambda: self.on, lambda *_: None, self.state, get=get, first_wait=0
        )
        checker.start()
        self.addCleanup(lambda: (checker.stop(), checker._thread.join(2)))
        self.assertFalse(checked.wait(0.3))  # off: nothing is sent
        self.on = True
        checker.setting_changed()
        self.assertTrue(checked.wait(2))
        self.assertEqual(len(calls), 1)

    def test_stops_before_the_first_check(self):
        get = mock.Mock()
        checker = updates.Checker(lambda: True, lambda *_: None, self.state, get=get)
        checker.start()
        checker.stop()
        checker._thread.join(2)
        self.assertFalse(checker._thread.is_alive())
        get.assert_not_called()


class Setting(unittest.TestCase):
    def test_on_by_default_and_added_to_old_configs(self):
        self.assertTrue(config.Config().check_updates)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "config.json")
            path.write_text('{"model": "large-v3-turbo"}')
            self.assertTrue(config.load_config(path).check_updates)
            self.assertIn('"check_updates": true', path.read_text())
            path.write_text('{"check_updates": "yes"}')
            with self.assertRaises(config.ConfigError):
                config.load_config(path)

    def test_message(self):
        text = updates.message(updates.Release("1.2.0", "page"))
        self.assertIn("Kurakani 1.2.0 is out", text)
        self.assertIn('"Update available"', text)
        self.assertNotIn("page", text)


@unittest.skipUnless(sys.platform == "win32", "the tray of Windows")
class WindowsMenu(unittest.TestCase):
    def test_update_item(self):
        from kurakani.tray import Look, Status, Tray

        posted = []
        status = Status(Look.IDLE, "Ready", False)
        tray = Tray(lambda: status, posted.append, *[mock.Mock()] * 4)
        items = list(tray._menu.items)
        self.assertFalse(items[1].visible)
        action = mock.Mock()
        tray.show_update("Update available: version 1.2.0", action)
        self.assertTrue(items[1].visible)
        self.assertEqual(items[1].text, "Update available: version 1.2.0")
        items[1](tray._icon)
        self.assertEqual(posted, [action])  # carried out on the UI thread


if __name__ == "__main__":
    unittest.main()
