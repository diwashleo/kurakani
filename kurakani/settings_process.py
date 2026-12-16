"""macOS: the settings window in a process of its own. Untested.

The menu bar icon and a Tk window both want the main thread there, so they
cannot share a process. The two talk in lines of JSON, over stdin and stdout.
"""

import json
import logging
import queue
import subprocess
import sys
import threading
from collections.abc import Callable

from .config import DATA_DIR
from .desktop import PROJECT

log = logging.getLogger(__name__)

STATE_SECONDS = 0.3  # how often the window gets news


class ProcessOpener:
    """The app's side. Its methods are called on the UI thread."""

    def __init__(self, app, link):
        self._app = app
        self._process: subprocess.Popen | None = None
        self._writing = threading.Lock()

    def open(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._send({"raise": True})
            return
        data_dir = [] if DATA_DIR is None else ["--data-dir", str(DATA_DIR)]
        self._process = subprocess.Popen(
            [sys.executable, "-m", "kurakani.settings_process", *data_dir], cwd=PROJECT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        for work in (self._receive, self._send_state):
            threading.Thread(target=work, args=(self._process,), daemon=True).start()

    def before_quit(self, quit_app: Callable[[], None]) -> None:
        self.close()
        quit_app()

    def close(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()

    lost_ui = close

    def _send(self, message: dict) -> None:
        try:
            with self._writing:
                self._process.stdin.write(json.dumps(message) + "\n")
                self._process.stdin.flush()
        except (OSError, ValueError):
            pass  # the window was just closed

    def _receive(self, process: subprocess.Popen) -> None:
        for line in process.stdout:
            message = json.loads(line)
            if "changes" in message:
                changes = message["changes"]
                changes.pop("dictionary", None)  # read from the file when needed
                self._app.change_settings(changes)
            elif "capture" in message:
                self._app.capture_key(
                    (lambda name: self._send({"key": name}))
                    if message["capture"] else None
                )
        self._app.capture_key(None)

    def _send_state(self, process: subprocess.Popen) -> None:
        before = None
        while True:
            state = state_of(self._app)
            if state != before:
                self._send({"state": state})
                before = state
            try:
                process.wait(timeout=STATE_SECONDS)
                return
            except subprocess.TimeoutExpired:
                pass


def state_of(app) -> dict:
    """What the window shows about the running app."""
    from . import transcribe

    return {
        "device": transcribe.device(),
        "words": list(app.words()),
        "loading": list(app.loading) if app.loading else None,
        "notice": list(app.notice) if app.notice else None,
    }


class _RemoteApp:
    """The window's side: stands in for the app."""

    def __init__(self):
        self.post_queue: queue.SimpleQueue = queue.SimpleQueue()
        self.on_raise: Callable[[], None] = lambda: None
        self.on_app_gone: Callable[[], None] = lambda: None
        # Only messages may go there, so anything else that is printed must not.
        self._output, sys.stdout = sys.stdout, sys.stderr
        self._state = {"device": None, "words": [0, 0], "loading": None, "notice": None}
        self._on_key: Callable[[str | None], None] | None = None

    def post(self, action: Callable[[], None]) -> None:
        self.post_queue.put(action)

    def state(self) -> dict:
        return self._state

    def apply(self, changes: dict) -> None:
        self._send({"changes": changes})

    def capture_key(self, callback: Callable[[str | None], None] | None) -> None:
        self._on_key = callback
        self._send({"capture": callback is not None})

    def list_microphones(self, callback: Callable[[list[str]], None]) -> None:
        from .audio import microphone_names

        callback(microphone_names())

    def _send(self, message: dict) -> None:
        print(json.dumps(message), file=self._output, flush=True)

    def receive(self) -> None:
        for line in sys.stdin:
            message = json.loads(line)
            if "state" in message:
                self._state = message["state"]
            elif "key" in message and self._on_key is not None:
                self._on_key(message["key"])
            elif "raise" in message:
                self.post(self.on_raise)
        self.post(self.on_app_gone)


def main() -> None:
    import tkinter as tk
    from tkinter import messagebox

    from .config import ConfigError
    from .settings import read_form
    from .settings_window import SettingsWindow

    root = tk.Tk()
    root.withdraw()
    app = _RemoteApp()
    try:
        form = read_form()
    except ConfigError as exc:
        messagebox.showerror("Kurakani", str(exc))
        return
    window = SettingsWindow(root, app, form, on_close=root.quit)
    app.on_raise = window.bring_to_front
    app.on_app_gone = window.destroy
    threading.Thread(target=app.receive, daemon=True).start()

    def run_posted() -> None:
        while not app.post_queue.empty():
            app.post_queue.get()()
        root.after(50, run_posted)

    run_posted()
    root.mainloop()


if __name__ == "__main__":
    main()
