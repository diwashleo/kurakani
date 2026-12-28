"""macOS and Linux: the settings and the welcome window in a process of their own.

On macOS, the menu bar icon and a Tk window both want the main thread, so they cannot
share a process. On Linux, dictation works even if Tk is missing or fails. The two
processes talk in lines of JSON, over stdin and stdout.
"""

import importlib.util
import json
import logging
import os
import queue
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from types import SimpleNamespace

from . import desktop, permissions
from .config import DATA_DIR
from .transcribe import is_downloaded

log = logging.getLogger(__name__)

STATE_SECONDS = 0.3  # how often the windows get news
SETTINGS, WELCOME = "settings", "welcome"


class ProcessOpener:
    """The app's side. Its public methods are called on the UI thread."""

    def __init__(self, app, link):
        self._app = app
        self._link = link
        self._process: subprocess.Popen | None = None
        self._writing = threading.Lock()
        self._closing = False
        self._quit_app: Callable[[], None] | None = None  # once the windows are closed
        self.shown: list[str] = []  # windows that have reported to be on the screen
        self._watcher = permissions.Watcher(
            app.hotkey_works, app.permissions_changed,
            lambda: link.post_action(self.open_welcome), self._is_open,
        )

    def start(self, needs_model: bool = True, show_settings: bool = False) -> None:
        """Show the welcome window if something is needed, and watch from then on.

        With show_settings, show the settings if nothing is needed.
        """
        log.info("Permissions: %s", permissions.describe(self._watcher.states()))
        no_model = needs_model and not is_downloaded(self._app.model)
        if not self._watcher.all_given() or no_model:
            self.open_welcome()
        elif show_settings:
            self.open()
        self._watcher.start()

    def open(self, section: str | None = None) -> None:
        self._show(SETTINGS, section)

    def open_welcome(self) -> None:
        self._show(WELCOME)

    def open_if_not_allowed(self) -> None:
        if not self._watcher.all_given():
            self.open_welcome()

    def _is_open(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _show(self, window: str, section: str | None = None) -> None:
        if not self._is_open():
            self._closing = False
            data_dir = [] if DATA_DIR is None else ["--data-dir", str(DATA_DIR)]
            self._process = subprocess.Popen(
                [*desktop.helper_command("settings_process"), *data_dir],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                encoding="utf-8",
            )
            # The windows need the state before they can be built.
            self._send({"state": self._state()})
            for work in (self._receive, self._send_state):
                threading.Thread(target=work, args=(self._process,), daemon=True).start()
        self._send({"show": window, "section": section})

    def before_quit(self, quit_app: Callable[[], None]) -> None:
        """Quit, unless the user wants to go back to unsaved changes."""
        if not self._is_open():
            quit_app()
            return
        self._quit_app = quit_app
        self._send({"close": True})

    def close(self) -> None:
        """Close at once, without asking."""
        if self._is_open():
            self._closing = True
            self._process.terminate()

    lost_ui = close

    def _state(self) -> dict:
        startup, status = self._app.startup, self._app.status()
        return state_of(self._app) | {
            "startup": [startup.text, startup.share, startup.failed] if startup else None,
            "status": [status.look.value, status.text, status.muted],
            "model": self._app.model,
            "hotkey": self._app.hotkey,
            "permissions": self._watcher.states(),
        }

    def _send(self, message: dict) -> None:
        try:
            with self._writing:
                self._process.stdin.write(json.dumps(message) + "\n")
                self._process.stdin.flush()
        except (OSError, ValueError):
            pass  # the window was just closed

    def _receive(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            try:
                self._handle(json.loads(line))
            except Exception:
                log.exception("A message from the settings could not be handled")
        self._app.capture_key(None)
        code = process.wait()
        if code != 0 and not self._closing:
            log.error("The settings window ended with error code %d", code)
        quit_app, self._quit_app = self._quit_app, None
        if quit_app is not None:
            self._link.post_action(quit_app)

    def _handle(self, message: dict) -> None:
        if "changes" in message:
            changes = message["changes"]
            changes.pop("dictionary", None)  # read from the file when needed
            self._app.change_settings(changes)
        elif "capture" in message:
            self._app.capture_key(
                (lambda name: self._send({"key": name})) if message["capture"] else None
            )
        elif "retry" in message:
            self._app.retry_model()
        elif "allow" in message:
            if message["allow"] in permissions.NAMES:
                permissions.ask(message["allow"])
        elif "restart" in message:
            desktop.start_again_after_exit()
            self._link.post_action(self._app.stop)
        elif "kept" in message:
            self._quit_app = None  # the user went back to the window
        elif "shown" in message:
            self.shown.append(message["shown"])
        elif "log" in message:
            log.error("In the settings window: %s", message["log"])

    def _send_state(self, process: subprocess.Popen) -> None:
        before = None
        while True:
            state = self._state()
            if state != before:
                self._send({"state": state})
                before = state
            try:
                process.wait(timeout=STATE_SECONDS)
                return
            except subprocess.TimeoutExpired:
                pass


def state_of(app) -> dict:
    """What the settings window shows about the running app."""
    from . import transcribe

    return {
        "device": transcribe.device(),
        "words": list(app.words()),
        "loading": list(app.loading) if app.loading else None,
        "notice": list(app.notice) if app.notice else None,
    }


class _RemoteApp:
    """The side of the windows: stands in for the app."""

    def __init__(self, output):
        self._output = output
        self._writing = threading.Lock()
        self.post_queue: queue.SimpleQueue = queue.SimpleQueue()
        self.on_show: Callable[[str, str | None], None] = lambda window, section: None
        self.on_close: Callable[[], None] = lambda: None
        self.on_app_gone: Callable[[], None] = lambda: None
        self._state: dict = {}
        self._on_key: Callable[[str | None], None] | None = None

    def post(self, action: Callable[[], None]) -> None:
        self.post_queue.put(action)

    # For the settings window.

    def state(self) -> dict:
        return self._state

    def apply(self, changes: dict) -> None:
        self.send({"changes": changes})

    def capture_key(self, callback: Callable[[str | None], None] | None) -> None:
        self._on_key = callback
        self.send({"capture": callback is not None})

    def list_microphones(self, callback: Callable[[list[str]], None]) -> None:
        from .audio import microphone_names

        callback(microphone_names())

    # For the welcome window.

    @property
    def startup(self):
        startup = self._state["startup"]
        if startup is None:
            return None
        return SimpleNamespace(text=startup[0], share=startup[1], failed=startup[2])

    @property
    def model(self) -> str:
        return self._state["model"]

    @property
    def hotkey(self) -> str:
        return self._state["hotkey"]

    def status(self):
        from .tray import Look, Status

        look, text, muted = self._state["status"]
        return Status(Look(look), text, muted)

    def retry_model(self) -> None:
        self.send({"retry": True})

    def permissions(self) -> dict[str, str]:
        return self._state["permissions"]

    def allow(self, name: str) -> None:
        self.send({"allow": name})

    def restart(self) -> None:
        self.send({"restart": True})

    def send(self, message: dict) -> None:
        with self._writing:
            print(json.dumps(message), file=self._output, flush=True)

    def receive(self) -> None:
        for line in sys.stdin:
            message = json.loads(line)
            if "state" in message:
                self._state = message["state"]
            elif "key" in message and self._on_key is not None:
                self._on_key(message["key"])
            elif "show" in message:
                self.post(
                    lambda window=message["show"], section=message.get("section"):
                    self.on_show(window, section)
                )
            elif "close" in message:
                self.post(self.on_close)
        self.post(self.on_app_gone)


class _LogSender(logging.Handler):
    """Passes errors on to the log file of the app."""

    def __init__(self, app: _RemoteApp):
        super().__init__(logging.WARNING)
        self._app = app

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._app.send({"log": self.format(record)})
        except (OSError, ValueError):
            pass  # the app is gone


class _Windows:
    """Opens each window once, and ends the process after the last one."""

    def __init__(self, root, app: _RemoteApp):
        self._root = root
        self._app = app
        self._open: dict[str, object] = {}

    def show(self, name: str, section: str | None = None) -> None:
        if name in self._open:
            if section is not None and hasattr(self._open[name], "show_section"):
                self._open[name].show_section(section)
            self._open[name].bring_to_front()
            return
        try:
            window = self._create(name, section)
        except Exception:
            log.exception("The %s window could not open", name)
            window = None
        if window is not None:
            self._open[name] = window
            window.window.update()
            self._app.send({"shown": name})
        self._end_if_empty()

    def _create(self, name: str, section: str | None = None):
        if name == WELCOME:
            from .welcome_window import WelcomeWindow

            return WelcomeWindow(
                self._root, self._app, lambda: self.show(SETTINGS),
                on_close=lambda: self._closed(WELCOME),
            )
        from tkinter import messagebox

        from .config import ConfigError
        from .settings import read_form
        from .settings_window import SettingsWindow

        try:
            form = read_form()
        except (ConfigError, OSError) as exc:
            messagebox.showerror(desktop.APP_TITLE, str(exc))
            return None
        return SettingsWindow(
            self._root, self._app, form, on_close=lambda: self._closed(SETTINGS),
            section=section,
        )

    def _closed(self, name: str) -> None:
        self._open.pop(name, None)
        self._end_if_empty()

    def _end_if_empty(self) -> None:
        if not self._open:
            self._root.quit()

    def ask_to_close(self) -> None:
        """The user wants to quit the app."""
        settings = self._open.get(SETTINGS)
        if settings is not None and not settings.request_close():
            self._app.send({"kept": True})
            return
        self.close()

    def close(self) -> None:
        for window in list(self._open.values()):
            window.destroy()
        self._root.quit()


def main() -> None:
    # Only messages may go there, so anything else that is printed must not.
    output = sys.stdout
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    app = _RemoteApp(output)
    logging.getLogger().addHandler(_LogSender(app))
    if sys.platform == "linux":
        # Ctrl+C in the terminal reaches this process too. The app then closes it.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if importlib.util.find_spec("_tkinter") is None:
            log.error("Tk is missing. Install it with: sudo apt install python3-tk")
            return
    import tkinter as tk

    if sys.platform == "darwin":
        _stay_out_of_the_dock()
    root = tk.Tk()
    root.withdraw()
    root.report_callback_exception = lambda *error: log.error(
        "Error in a window", exc_info=error
    )
    windows = _Windows(root, app)
    app.on_show = windows.show
    app.on_close = windows.ask_to_close
    app.on_app_gone = windows.close
    if sys.platform == "darwin":
        _use_light_look()
        root.createcommand("::tk::mac::Quit", windows.ask_to_close)  # Command+Q
    threading.Thread(target=app.receive, daemon=True).start()

    def run_posted() -> None:
        while not app.post_queue.empty():
            app.post_queue.get()()
        root.after(50, run_posted)

    run_posted()
    root.mainloop()


def _stay_out_of_the_dock() -> None:
    """Tk always turns its process into a normal app with a Dock icon. Prevent that."""
    import objc
    from AppKit import NSApplication, NSApplicationActivationPolicyAccessory

    original = NSApplication.instanceMethodForSelector_(b"setActivationPolicy:")

    def setActivationPolicy_(self, _policy):
        return original(self, NSApplicationActivationPolicyAccessory)

    objc.classAddMethods(NSApplication, [setActivationPolicy_])


def _use_light_look() -> None:
    """The colours of the windows are made for it."""
    from AppKit import NSAppearance, NSAppearanceNameAqua, NSApplication

    NSApplication.sharedApplication().setAppearance_(
        NSAppearance.appearanceNamed_(NSAppearanceNameAqua)
    )


if __name__ == "__main__":
    main()
