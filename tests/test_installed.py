"""Tests for what the Windows installer needs: --data-dir, login start, first run.

They need no microphone and show nothing on the screen. The registry tests use a key of
their own and delete it again.
Run from the project folder: python -m unittest discover tests
"""

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from kurakani import desktop, main, user_data, welcome_window
from kurakani.config import Config
from kurakani.main import App, Startup
from kurakani.tray import Look, Status

PROJECT = Path(__file__).resolve().parent.parent


def run_python(code: str, *arguments: str) -> str:
    """Run code in a new Python, as if these were the arguments of Kurakani."""
    return subprocess.run(
        [sys.executable, "-c", code, *arguments], cwd=PROJECT, check=True, text=True,
        capture_output=True, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    ).stdout.strip()


class DataDir(unittest.TestCase):
    CODE = (
        "from kurakani import config, cleanup, stats; print(config.CONFIG_PATH, "
        "config.MODEL_DIR, config.LOG_PATH, stats.STATS_PATH, "
        "cleanup.KEYRING_SERVICE, sep='\\n')"
    )

    def test_everything_is_in_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = str(Path(folder, "new user").resolve())
            for arguments in (["--data-dir", folder], [f"--data-dir={folder}"]):
                *paths, service = run_python(self.CODE, *arguments).splitlines()
                self.assertEqual(len(paths), 4)
                for path in paths:
                    self.assertTrue(path.startswith(folder), path)
                self.assertNotEqual(service, "kurakani")

    def test_normal_folders_without_it(self):
        self.assertEqual(run_python(self.CODE).splitlines()[-1], "kurakani")

    def test_empty_folder_is_refused(self):
        with (
            mock.patch.object(sys, "argv", ["kurakani", "--data-dir", ""]),
            mock.patch("sys.stderr"), self.assertRaises(SystemExit),
        ):
            main._parse_arguments()

    def test_login_start_is_left_alone(self):
        with mock.patch.object(desktop, "DATA_DIR", Path("x")):
            self.assertFalse(desktop.starts_on_login())
            with self.assertRaises(OSError):
                desktop.set_start_on_login(True)


@unittest.skipUnless(sys.platform == "win32", "Windows only")
class LoginStart(unittest.TestCase):
    KEY = r"Software\KurakaniTest\Run"

    def setUp(self):
        import winreg

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.exe = Path(folder.name) / "Kurakani.exe"
        for target, name, value in (
            (desktop, "_RUN_KEY", self.KEY),
            (desktop, "_APPROVED_KEY", self.KEY + "Approved"),
            (sys, "executable", str(self.exe)),
        ):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(sys, "frozen", True, create=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, self.KEY)
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, r"Software\KurakaniTest")
        self.addCleanup(winreg.DeleteKey, winreg.HKEY_CURRENT_USER, self.KEY)
        self.addCleanup(self.key.Close)

    def write(self, command: str) -> None:
        import winreg

        winreg.SetValueEx(self.key, desktop.APP_TITLE, 0, winreg.REG_SZ, command)

    def read(self):
        return desktop._read_login_value(self.KEY)

    def test_starts_the_exe(self):
        self.assertEqual(desktop._login_command(), [str(self.exe)])

    def test_old_entry_is_replaced_once_installed(self):
        old = r'"C:\my kurakani\.venv\Scripts\pythonw.exe" "C:\my kurakani\start_kurakani.pyw"'
        self.write(old)
        desktop.update_login_start()
        self.assertEqual(self.read(), old)  # built, but not installed

        (self.exe.parent / "unins000.exe").touch()
        desktop.update_login_start()
        self.assertEqual(self.read(), subprocess.list2cmdline([str(self.exe)]))
        self.assertTrue(desktop.starts_on_login())

    def test_nothing_is_added(self):
        (self.exe.parent / "unins000.exe").touch()
        desktop.update_login_start()
        self.assertIsNone(self.read())
        self.write("other.exe")
        desktop.update_login_start()
        self.assertEqual(self.read(), "other.exe")

    def test_not_from_source(self):
        (self.exe.parent / "unins000.exe").touch()
        self.write("pythonw start_kurakani.pyw")
        with mock.patch.object(sys, "frozen", False):
            desktop.update_login_start()
        self.assertEqual(self.read(), "pythonw start_kurakani.pyw")


class Welcome(unittest.TestCase):
    def describe(self, startup, downloaded=False, look=Look.IDLE, text="Ready"):
        app = SimpleNamespace(
            startup=startup, model="large-v3-turbo", hotkey="ctrl_r",
            status=lambda: Status(look, text, False),
        )
        with mock.patch.object(welcome_window, "is_downloaded", return_value=downloaded):
            return welcome_window.describe(app)

    def test_download(self):
        text, share, failed = self.describe(Startup("Downloading", 0.42))
        self.assertIn("1.6 GB", text)
        self.assertIn("42%", text)
        self.assertEqual((share, failed), (0.42, False))

    def test_no_internet(self):
        text, share, failed = self.describe(Startup("x", failed=True))
        self.assertIn("internet", text)
        self.assertEqual((share, failed), (None, True))

    def test_ready_shows_the_real_hotkey(self):
        text, share, failed = self.describe(None, downloaded=True)
        key = "Right Control" if sys.platform == "darwin" else "Right Ctrl"
        self.assertEqual(
            text, f"Click in any text box, hold {key}, speak, then release."
        )
        self.assertEqual((share, failed), (None, False))

    def test_ready_but_no_microphone(self):
        text, _, _ = self.describe(None, True, Look.MUTED, "No microphone")
        self.assertIn("No microphone", text)

    def test_only_for_new_users(self):
        root = mock.Mock()
        app = SimpleNamespace(model="large-v3-turbo")
        with mock.patch.object(welcome_window, "is_downloaded", return_value=True):
            welcome_window.show_if_new(app, root, mock.Mock())
        root.after.assert_not_called()
        with mock.patch.object(welcome_window, "is_downloaded", return_value=False):
            welcome_window.show_if_new(app, root, mock.Mock())
        root.after.assert_called_once()

    def test_retry_does_not_wait(self):
        loads = []

        def load(*_):
            loads.append(1)
            if len(loads) == 1:
                raise OSError("no internet")
            return mock.Mock()

        app = App(Config(), mock.Mock(), mock.Mock(), keep_running=True)
        failed = []

        def on_status():
            if app.startup is not None and app.startup.failed:
                failed.append(app.startup)
                app.retry_model()

        app.on_status = on_status
        with (
            mock.patch.object(main.transcribe, "load", load),
            mock.patch.object(main.transcribe, "use"),
            mock.patch.object(main.App, "_check_speed"),
            mock.patch.object(main, "RETRY_FIRST", 1000),
            self.assertLogs("kurakani", "ERROR"),
        ):
            self.assertTrue(app._load_model())
        self.assertEqual((len(loads), len(failed)), (2, 1))


class DeleteUserData(unittest.TestCase):
    def test_only_its_own_files(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            models, log_file = folder / "Cache/models", folder / "Logs/kurakani.log"
            for file in (
                folder / "config.json", folder / "stats.json", folder / "state.json",
                models / "x/model.bin",
                log_file, folder / "Logs/kurakani.log.1", folder / "mine.txt",
            ):
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("x")
            with (
                mock.patch.object(user_data, "CONFIG_PATH", folder / "config.json"),
                mock.patch.object(user_data, "STATS_PATH", folder / "stats.json"),
                mock.patch.object(user_data, "STATE_PATH", folder / "state.json"),
                mock.patch.object(user_data, "MODEL_DIR", models),
                mock.patch.object(user_data, "LOG_PATH", log_file),
                mock.patch.object(user_data.cleanup, "delete_groq_key") as delete_key,
                mock.patch.object(user_data.scribe, "delete_key") as delete_other_key,
            ):
                self.assertEqual(user_data.delete_user_data(), 0)
            delete_key.assert_called_once()
            delete_other_key.assert_called_once()
            self.assertEqual([file.name for file in folder.iterdir()], ["mine.txt"])


class Version(unittest.TestCase):
    def test_is_only_in_one_place(self):
        from kurakani import __version__

        self.assertRegex(__version__, r"^\d+\.\d+\.\d+(-beta\.\d+)?$")
        for name in ("build.ps1", "build_mac.sh", "installer/kurakani.iss",
                     "installer/kurakani.spec", "installer/kurakani_mac.spec", "build_linux.sh",
                     "installer/kurakani_linux.spec", "installer/linux/control"):
            text = (PROJECT / name).read_text("utf-8")
            self.assertIsNone(re.search(rf"(?<![\d.]){re.escape(__version__)}", text), name)

    def test_installer_uses_the_same_names(self):
        text = (PROJECT / "installer/kurakani.iss").read_text("utf-8")
        for name in (desktop._MUTEX_NAME, desktop._QUIT_EVENT_NAME):
            self.assertIn(f"'{name.removesuffix(desktop._COPY)}'", text)


if __name__ == "__main__":
    unittest.main()
