"""Tests for the log, notifications, mute, the tray and the launcher.

They need no microphone and show nothing on the screen.
Run from the project folder: python -m unittest discover tests
"""

import contextlib
import importlib.util
import io
import logging
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

import numpy as np

from kurakani import cleanup, logs, main, permissions, scribe, transcribe, tray
from kurakani.audio import AudioError
from kurakani.config import Config
from kurakani.desktop import Notifier
from kurakani.hud import Animation, HudLink, HudState
from kurakani.inject import PasteError
from kurakani.stats import WordCount
from kurakani.tray import Look, Status, Tray, draw_icon

PROJECT = Path(__file__).resolve().parent.parent
SPOKEN = "the secret launch code is banana"


def heard(text: str, no_speech: float = 0.0):
    """Stands in for transcribe.hear()."""
    return lambda audio, hint="", loaded=None: transcribe.Heard(text, no_speech)


def wait_for(condition) -> None:
    end = time.monotonic() + 5
    while not condition():
        if time.monotonic() > end:
            raise AssertionError("It did not happen within 5 seconds")
        time.sleep(0.01)


class WithLog(unittest.TestCase):
    """Runs the real logging setup on a temporary file."""

    has_console = False

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "Logs" / "kurakani.log"
        self.console = io.StringIO()
        self.log = logging.getLogger("kurakani")
        root = logging.getLogger()
        for logger in (self.log, root):
            for name in ("handlers", "level", "propagate"):
                value = getattr(logger, name)
                self.addCleanup(setattr, logger, name, value)
            logger.handlers = []
        for module in (sys, threading):
            self.addCleanup(setattr, module, "excepthook", module.excepthook)
        with mock.patch.object(sys, "stdout", self.console):
            self.listener = logs.start_logging(self.path, self.has_console)
        self.addCleanup(self.read)
        logs._recent_texts.clear()

    def read(self) -> str:
        """Finish writing, and return the contents of the file."""
        if self.listener is not None:
            listener, self.listener = self.listener, None
            listener.stop()
            for handler in listener.handlers:
                handler.close()
        return self.path.read_text(encoding="utf-8")


class LogFile(WithLog):
    has_console = True

    def test_dictated_text_only_reaches_the_console(self):
        self.log.info("Text: %s", SPOKEN, extra=logs.CONSOLE_ONLY)
        self.log.warning("Bad: %s", SPOKEN, extra={"file_text": "Bad (hidden)"})
        self.log.info("नमस्ते")
        saved = self.read()
        self.assertNotIn("banana", saved)
        self.assertNotIn("Text:", saved)
        self.assertIn("Bad (hidden)", saved)
        self.assertIn("नमस्ते", saved)
        self.assertEqual(self.console.getvalue().count(SPOKEN), 2)

    def test_text_inside_an_error_is_hidden(self):
        logs.hide_in_file(SPOKEN)
        logs.hide_in_file(f"{SPOKEN} now")
        try:
            raise ValueError(f"cannot handle {SPOKEN} now")
        except ValueError:
            self.log.exception("Dictation failed")
        saved = self.read()
        self.assertNotIn("banana", saved)
        self.assertIn("ValueError: cannot handle [dictated text]", saved)

    def test_errors_have_full_details(self):
        def broken():
            raise RuntimeError("the cause")

        thread = threading.Thread(target=broken)
        thread.start()
        thread.join()
        logging.getLogger("pynput").error("library problem")
        saved = self.read()
        self.assertIn("Traceback", saved)
        self.assertIn("in broken", saved)
        self.assertIn("RuntimeError: the cause", saved)
        self.assertIn("library problem", saved)

    def test_old_files_are_replaced(self):
        for _ in range(6):
            self.log.info("x" * (logs.MAX_BYTES // 2))
        self.read()
        files = list(self.path.parent.iterdir())
        self.assertLessEqual(len(files), logs.OLD_FILES + 1)
        self.assertGreater(len(files), 1)
        self.assertTrue(all(f.stat().st_size <= logs.MAX_BYTES for f in files))


class NoConsole(WithLog):
    def test_log_works_without_a_console(self):
        self.log.info("hello")
        self.assertIn("hello", self.read())
        self.assertEqual(self.console.getvalue(), "")

    def test_streams_become_usable(self):
        with mock.patch.multiple(sys, stdout=None, stderr=None):
            self.assertFalse(logs.ensure_streams())
            print("नमस्ते")
            sys.stderr.write("x")
            sys.stdout.close()
            sys.stderr.close()

    def test_unwritable_folder_does_not_stop_the_app(self):
        blocker = self.path.parent / "file"
        blocker.touch()
        with mock.patch.object(sys, "stdout", self.console):
            listener = logs.start_logging(blocker / "x.log", True)
        logging.getLogger("kurakani").info("still here")
        listener.stop()
        self.assertIn("There will be no log file", self.console.getvalue())
        self.assertIn("still here", self.console.getvalue())


class Notifications(unittest.TestCase):
    def test_each_problem_is_shown_once_until_solved(self):
        shown = []
        notifier = Notifier()
        notifier.show_with(shown.append)
        for _ in range(3):
            notifier.report("microphone", "No microphone")
        notifier.report("Groq", "API key rejected")
        self.assertEqual(shown, ["No microphone", "API key rejected"])
        notifier.solved("microphone")
        notifier.report("microphone", "No microphone")
        self.assertEqual(len(shown), 3)


class FakeRecorder:
    def __init__(self):
        self.calls = []
        self.error = None
        self.audio = np.ones(16_000, np.float32)
        self.microphone = ""
        self.microphone_missing = False

    def set_preroll(self, milliseconds):
        self.calls.append(f"preroll {milliseconds}")

    def _do(self, name):
        self.calls.append(name)
        if self.error is not None and name in ("open", "reopen", "stop"):
            raise self.error

    def __getattr__(self, name):
        return lambda: self._do(name)

    def stop(self):
        self._do("stop")
        return self.audio


class FakeHotkey:
    def __init__(self):
        self.alive = False
        self.restarts = 0
        self.key = None

    def start(self):
        self.alive = True

    def change(self, key):
        self.key = key

    def restart(self):
        self.restarts += 1
        self.alive = True

    def stop(self):
        self.alive = False

    def is_alive(self):
        return self.alive

    def wait_until_up(self, timeout):
        return True


class FakeInjector:
    def __init__(self):
        self.pasted = []
        self.error = None

    def paste(self, text):
        if self.error is not None:
            raise self.error
        self.pasted.append(text)
        return time.perf_counter()


class AppHarness(WithLog):
    """A running app with fakes for everything outside. It has no tests itself."""

    def setUp(self):
        if sys.platform == "linux":  # whether or not this computer was set up for Kurakani
            patcher = mock.patch.object(permissions, "allowed", lambda name: True)
            patcher.start()
            self.addCleanup(patcher.stop)
        super().setUp()
        for name in ("RETRY_FIRST", "RETRY_LONGEST"):
            self.patch(main, name, 0.05)
        # Never the user's own key: nothing may be sent to Groq.
        self.patch(cleanup, "load_groq_key", lambda: None)
        # Nothing here may reach the real Groq: a closed port on this computer.
        self.patch(cleanup, "GROQ_URL", "http://127.0.0.1:9")
        # The same for ElevenLabs.
        self.patch(scribe, "load_key", lambda: None)
        self.patch(scribe, "URL", "http://127.0.0.1:9")
        self.load = self.patch(transcribe, "load", mock.Mock())
        self.loaded = None
        self.use = self.patch(
            transcribe, "use", mock.Mock(side_effect=lambda l: setattr(self, "loaded", l))
        )
        self.patch(transcribe, "in_use", lambda: self.loaded)
        self.patch(transcribe, "speech_seconds", lambda audio: 1.0)
        self.speed = self.patch(transcribe, "speed_check", mock.Mock(return_value=0.5))
        # Its thread could outlive the test. SpeedCheck tests it.
        self.check_speed = self.patch(main.App, "_check_speed", mock.Mock())
        self.words = self.path.with_name("stats.json")
        self.patch(main, "WordCount", lambda: WordCount(self.words))
        self.transcribe = self.patch(transcribe, "hear", heard(SPOKEN))
        self.patch(main, "CONFIG_PATH", self.path.with_name("config.json"))
        self.shown = []
        self.notifier = Notifier()
        self.notifier.show_with(self.shown.append)
        self.link = None
        self.app = self.new_app(Config())
        self.thread = None

    def patch(self, target, name, new):
        patch = mock.patch.object(target, name, new)
        self.addCleanup(patch.stop)
        return patch.start()

    def new_app(self, config: Config) -> main.App:
        app = main.App(config, self.link, self.notifier, keep_running=True)
        self.recorder = app._recorder = FakeRecorder()
        self.hotkey = app._hotkey = FakeHotkey()
        self.injector = app._injector = FakeInjector()
        return app

    def start(self, ready=True):
        self.thread = threading.Thread(target=self.app.run, daemon=True)
        self.thread.start()
        self.addCleanup(self.finish)
        if ready:
            wait_for(lambda: self.app.status().look is Look.IDLE)

    def finish(self):
        self.assertTrue(self.thread.is_alive(), "the app has closed itself")
        self.app.stop()
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())

    def dictate(self):
        self.app._on_press()
        self.app._on_release(1.0)
        wait_for(lambda: self.app._state is main.State.IDLE)


class RunningApp(AppHarness):
    def test_dictation_and_status(self):
        looks = []
        self.app.on_status = lambda: looks.append(self.app.status().look)
        self.start()
        self.dictate()
        self.assertEqual(self.injector.pasted, ["The secret launch code is banana."])
        wait_for(lambda: looks[-1] is Look.IDLE)  # announced just after the change
        self.assertEqual(looks[-3:], [Look.RECORDING, Look.PROCESSING, Look.IDLE])
        self.assertEqual(self.shown, [])
        self.assertNotIn("banana", self.read())

    def test_every_failing_step_is_logged_and_survived(self):
        self.start()
        failures = {
            "transcription": (transcribe, "hear"),
            "cleanup": (self.app._cleaner, "clean"),
            "paste": (self.injector, "paste"),
            "audio": (self.recorder, "stop"),
        }
        for name, (target, function) in failures.items():
            # Until the transcription is done, no error can contain the text.
            detail = "the model" if name == "transcription" else SPOKEN
            error = RuntimeError(f"{name} broke on {detail}")
            with mock.patch.object(target, function, side_effect=error):
                self.dictate()
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)
        self.assertEqual(len(self.shown), 1)  # not once for each
        saved = self.read()
        for name in failures:
            self.assertIn(f"RuntimeError: {name} broke", saved)
        self.assertNotIn("banana", saved)

    def test_paste_error_is_shown(self):
        self.start()
        self.injector.error = PasteError("Cannot write to the clipboard")
        self.dictate()
        self.dictate()
        self.assertEqual(
            self.shown, ["The text was not pasted. Cannot write to the clipboard"]
        )

    def test_mute_closes_the_microphone_and_ignores_the_hotkey(self):
        self.start()
        self.app.toggle_mute()
        wait_for(lambda: "close" in self.recorder.calls)
        self.assertEqual(self.app.status().look, Look.MUTED)
        self.assertTrue(self.app.status().muted)
        self.dictate()
        self.assertNotIn("start", self.recorder.calls)

        self.app.toggle_mute()
        wait_for(lambda: self.recorder.calls[-1] == "reopen")
        wait_for(lambda: not self.app._microphone_off)
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)

    def test_mute_while_recording_cancels(self):
        self.start()
        self.app._on_press()
        self.app.toggle_mute()
        self.app._on_release(1.0)
        wait_for(lambda: self.recorder.calls[-1] == "close")
        self.assertIn("cancel", self.recorder.calls)
        self.assertNotIn("stop", self.recorder.calls)
        self.assertEqual(self.app.status().look, Look.MUTED)

    def test_mute_while_processing_lets_it_finish(self):
        go = threading.Event()
        self.patch(transcribe, "hear", lambda *_: go.wait(5) and transcribe.Heard(SPOKEN))
        self.start()
        self.app._on_press()
        self.app._on_release(1.0)
        self.app.toggle_mute()
        self.assertEqual(self.app.status().look, Look.PROCESSING)
        go.set()
        wait_for(lambda: self.recorder.calls[-1] == "close")
        self.assertEqual(len(self.injector.pasted), 1)

    def test_mute_works_while_the_model_loads(self):
        go = threading.Event()
        self.load.side_effect = lambda *_: go.wait(5)
        self.start(ready=False)
        wait_for(lambda: self.load.called)
        self.app.toggle_mute()
        wait_for(lambda: "close" in self.recorder.calls)
        go.set()

    def test_missing_microphone_is_tried_again(self):
        self.recorder.error = AudioError("none")
        self.start(ready=False)
        wait_for(lambda: self.recorder.calls.count("reopen") >= 2)
        self.assertEqual(self.app.status().text, "No microphone")
        self.assertEqual(len(self.shown), 1)
        self.assertIn("No microphone", self.shown[0])
        self.recorder.error = None
        wait_for(lambda: self.app.status().look is Look.IDLE)
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)
        self.assertEqual(self.read().count("No microphone"), 1)

    def test_muted_microphone_is_not_tried_again(self):
        self.recorder.error = AudioError("none")
        self.start(ready=False)
        wait_for(lambda: "reopen" in self.recorder.calls)
        self.app.toggle_mute()
        wait_for(lambda: "close" in self.recorder.calls)
        count = len(self.recorder.calls)
        time.sleep(1.2)
        self.assertEqual(len(self.recorder.calls), count)

    def test_silence_is_reported_once(self):
        self.recorder.audio = np.zeros(16_000, np.float32)
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(len(self.shown), 1)
        self.assertIn("silence", self.shown[0])

    def test_failed_model_download_is_tried_again(self):
        self.load.side_effect = [OSError("offline"), OSError("offline"), None]
        self.start()
        self.assertEqual(self.load.call_count, 3)
        self.assertEqual(len(self.shown), 1)

    def test_unknown_model_is_reported_but_the_app_stays(self):
        self.load.side_effect = ValueError("Unknown model 'x'")
        self.start(ready=False)
        wait_for(lambda: self.shown)
        time.sleep(0.3)
        self.assertEqual(self.load.call_count, 1)
        self.assertIn("could not be loaded", self.app.status().text)

    def test_dead_hotkey_listener_is_restarted(self):
        self.start()
        self.app._on_press()
        self.hotkey.alive = False
        wait_for(lambda: self.hotkey.restarts == 1)
        self.assertEqual(self.app._state, main.State.IDLE)
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 1)

    def test_rejected_key_is_shown_once_and_details_stay_out_of_the_file(self):
        self.app = self.new_app(Config(speech_engine="local"))
        self.patch(self.app._cleaner, "check_in_background", lambda: None)
        answer = mock.Mock(status_code=401, headers={})
        self.patch(cleanup, "load_groq_key", lambda: "test-key-0123456789")
        self.patch(cleanup, "_within", lambda *_: answer)
        self.start()
        self.dictate()
        self.dictate()
        self.assertEqual(self.shown, ["Groq: API key rejected"])
        answer.status_code = 400
        answer.json = lambda: {"error": {"message": f"cannot do: {SPOKEN[4:]}"}}
        self.dictate()
        answer.status_code = 200
        answer.json = lambda: {"choices": [{"message": {"content": "Banana pancakes"}}]}
        self.dictate()
        self.assertEqual(len(self.injector.pasted), 4)
        saved = self.read()
        self.assertIn("HTTP 400", saved)
        self.assertIn("rejected, using rules instead", saved)
        self.assertNotRegex(saved, "(?i)banana|pancakes|test-key")

    def test_without_keep_running_a_missing_microphone_ends_it(self):
        self.app._keep_running = False
        self.recorder.error = AudioError("none")
        with self.assertRaises(AudioError):
            self.app.run()


class UiQueue(unittest.TestCase):
    def test_actions_run_on_the_ui_thread_in_order(self):
        link, done = HudLink(), []
        animation = Animation(link)
        thread = threading.Thread(
            target=lambda: link.post_action(
                lambda: done.append(threading.current_thread())
            )
        )
        thread.start()
        thread.join()
        self.assertEqual(done, [])
        link.post(HudState.LISTENING)
        self.assertIsNotNone(animation.frame(0.0))
        self.assertEqual(done, [threading.current_thread()])

    def test_a_failing_action_does_no_harm(self):
        link, done = HudLink(), []
        link.post_action(lambda: 1 / 0)
        link.post(HudState.LISTENING)
        link.post_action(lambda: done.append(1))
        with self.assertLogs("kurakani.hud", "ERROR"):
            link.run_actions()
        self.assertEqual(done, [1])


class FakeIcon:
    def __init__(self, name, icon, title, menu, **_):
        self.icon, self.title, self.menu = icon, title, menu
        self.messages = []
        self.notify = lambda message, title: self.messages.append(message)


@unittest.skipUnless(sys.platform == "win32", "see test_macos.py for the Mac")
class TrayIcon(unittest.TestCase):
    def setUp(self):
        self.status = Status(Look.IDLE, "Ready", False)
        self.posted = []
        with mock.patch.object(
            tray, "_windows_icon_class", lambda double: FakeIcon
        ), mock.patch.object(sys, "platform", "win32"):
            self.tray = Tray(
                lambda: self.status, self.posted.append,
                "mute", "settings", "quit", "crash",
            )
        self.icon = self.tray._icon

    def test_menu(self):
        status, _, mute, settings, leave = self.icon.menu
        self.assertEqual(status.text, "Ready")
        self.assertFalse(status.enabled)
        self.assertEqual([i.text for i in (mute, settings, leave)],
                         ["Mute", "Open settings", "Quit"])
        self.assertTrue(settings.default)
        self.assertFalse(mute.checked)
        self.status = Status(Look.MUTED, "Muted", True)
        self.assertTrue(mute.checked)
        self.assertEqual(status.text, "Muted")

    def test_menu_only_posts_actions(self):
        for item in list(self.icon.menu)[2:]:
            item(self.icon)
        self.assertEqual(self.posted, ["mute", "settings", "quit"])

    def test_updates(self):
        before = self.icon.icon
        self.status = Status(Look.RECORDING, "Recording", False)
        self.tray._apply(None)
        self.assertNotEqual(self.icon.icon.tobytes(), before.tobytes())
        self.assertEqual(self.icon.title, "Kurakani: Recording")
        self.tray._apply("x" * 999)
        self.assertLess(len(self.icon.messages[0]), 256)  # the limit of Windows

    def test_pictures(self):
        for size in (16, 20, 24, 32, 48):
            images = {look: draw_icon(look, size) for look in Look}
            self.assertEqual(len({i.tobytes() for i in images.values()}), len(Look))
            for look, image in images.items():
                with self.subTest(size=size, look=look):
                    self.assertEqual(image.size, (size, size))
                    grey = image.convert("L").getdata()
                    # Contrast between the bars and the tile behind them.
                    self.assertGreater(max(grey) - min(grey), 100)


class Launcher(unittest.TestCase):
    def setUp(self):
        loader = SourceFileLoader("launcher", str(PROJECT / "start_kurakani.pyw"))
        spec = importlib.util.spec_from_loader("launcher", loader)
        self.launcher = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(self.launcher)
        self.messages = []
        self.launcher.show = self.messages.append

    def test_uses_the_venv_from_any_folder(self):
        with (
            mock.patch("os.path.exists", return_value=True),
            mock.patch("subprocess.Popen") as popen,
            mock.patch.object(sys, "argv", ["x.pyw", "--no-tray"]),
            contextlib.chdir(tempfile.gettempdir()),
        ):
            self.assertEqual(self.launcher.start_in_venv(), 0)
        arguments = popen.call_args.args[0]
        self.assertIn(str(PROJECT / ".venv"), arguments[0])
        self.assertEqual(arguments[1], str(PROJECT / "start_kurakani.pyw"))
        self.assertEqual(arguments[2:], ["--started-in-venv", "--no-tray"])
        self.assertEqual(popen.call_args.kwargs["cwd"], str(PROJECT))

    def test_missing_venv_is_explained(self):
        with mock.patch("os.path.exists", return_value=False):
            self.assertEqual(self.launcher.start_in_venv(), 1)
        self.assertIn("not installed", self.messages[0])

    def test_missing_package_is_explained(self):
        with (
            mock.patch.object(sys, "argv", ["x.pyw", "--started-in-venv"]),
            mock.patch.object(sys, "path", list(sys.path)),
            mock.patch.dict(sys.modules, {"kurakani.main": None}),
        ):
            self.assertEqual(self.launcher.run(), 1)
        self.assertIn("requirements.txt", self.messages[0])


class SingleCopy(unittest.TestCase):
    def test_second_copy_is_refused(self):
        code = (
            "import sys, pathlib; from kurakani import desktop;"
            "desktop._MUTEX_NAME += 'Test';"
            "print(desktop.claim_single_copy(pathlib.Path(sys.argv[1])), flush=True);"
            "sys.stdin.read()"
        )
        with tempfile.TemporaryDirectory() as folder:
            def start():
                return subprocess.Popen(
                    [sys.executable, "-c", code, str(Path(folder) / "lock")],
                    cwd=PROJECT, text=True,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                )

            first = start()
            self.assertEqual(first.stdout.readline().strip(), "True")
            self.assertEqual(start().communicate("")[0].strip(), "False")
            first.communicate("")
            self.assertEqual(start().communicate("")[0].strip(), "True")


if __name__ == "__main__":
    unittest.main()
