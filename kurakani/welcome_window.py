"""The window for new users, shown while the speech model is being downloaded.

Runs on the UI thread. Windows only, like the settings window inside the app.
"""

import logging
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import ui
from .settings import MODELS, describe_key
from .transcribe import is_downloaded
from .tray import Look

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 520, 400
POLL_MS = 200

ABOUT = "Hold a key, speak, and what you said is typed where your cursor is."
PRIVACY = (
    "Your voice stays on this PC. The text goes to Groq, an online service that tidies "
    "it up, only if you add your own Groq key. Groq is optional."
)


def show_if_new(app, root: tk.Tk | None, open_settings: Callable[[], None]) -> None:
    """Open the window, unless the speech model is already there."""
    if root is None or is_downloaded(app.model):
        return

    def open_window() -> None:
        try:
            WelcomeWindow(root, app, open_settings)
        except Exception:
            log.exception("The welcome window could not open")

    root.after(0, open_window)


def describe(app) -> tuple[str, float | None, bool]:
    """The text on the state of the app, the downloaded share, whether it failed."""
    startup = app.startup
    size = MODELS.get(app.model)
    size = f" (about {size})" if size else ""
    if startup is None:
        status = app.status()
        if status.look is Look.MUTED:
            return f"{status.text}. Check it, then you can start.", None, False
        key = describe_key(app.hotkey)
        return f"Click in any text box, hold {key}, speak, then release.", None, False
    if startup.failed:
        if is_downloaded(app.model):
            return "The speech model could not be loaded.", None, True
        return (
            f"The speech model{size} could not be downloaded. Check your internet "
            "connection, then click Retry.", None, True,
        )
    if startup.share is not None:
        return f"Downloading the speech model{size}: {startup.share:.0%}", startup.share, False
    if is_downloaded(app.model):
        return "Getting ready...", None, False
    return f"Downloading the speech model{size}...", 0.0, False


class WelcomeWindow:
    def __init__(self, root: tk.Tk, app, open_settings: Callable[[], None]):
        self._app = app
        self._shown: tuple | None = None
        self.window = window = tk.Toplevel(root, bg=ui.BACKGROUND)
        try:
            window.withdraw()
            scale = ui.place(window, "Welcome to Kurakani", WIDTH, HEIGHT)
            ui.set_up_styles(window, scale)
            self._build(lambda length: round(length * scale), open_settings)
            self._poll()
            window.bind("<Escape>", lambda _: window.destroy())
            window.deiconify()
            ui.bring_to_front(window)
        except Exception:
            window.destroy()
            raise

    def _build(self, px: Callable[[float], int], open_settings) -> None:
        body = ttk.Frame(self.window, padding=px(28))
        body.pack(fill="both", expand=True)
        wrap = px(WIDTH - 2 * 28)

        def label(parent, text: str = "", style: str = "TLabel") -> ttk.Label:
            return ttk.Label(
                parent, text=text, style=style, wraplength=wrap, justify="left"
            )

        label(body, "Welcome to Kurakani", "Title.TLabel").pack(anchor="w")
        label(body, ABOUT).pack(anchor="w", pady=(px(6), px(20)))

        # Fixed height, so that nothing jumps when the state changes.
        state = ttk.Frame(body, height=px(126))
        state.pack(fill="x")
        state.pack_propagate(False)
        self._heading = label(state, style="Bold.TLabel")
        self._heading.pack(anchor="w")
        self._text = label(state)
        self._text.pack(anchor="w", pady=px(6))
        self._bar = ttk.Progressbar(state, length=wrap)
        self._retry = ttk.Button(state, text="Retry", command=self._app.retry_model)

        buttons = ttk.Frame(body)
        buttons.pack(side="bottom", fill="x")
        # Created from left to right, which is also the order for the Tab key.
        settings = ttk.Button(buttons, text="Open settings", command=open_settings)
        done = ttk.Button(buttons, text="Done", command=self.window.destroy)
        done.pack(side="right")
        settings.pack(side="right", padx=px(8))
        label(body, PRIVACY, "Dim.TLabel").pack(anchor="w", pady=(px(10), 0))

    def _poll(self) -> None:
        if not self.window.winfo_exists():
            return
        ready = self._app.startup is None
        shown = (ready, *describe(self._app))
        if shown != self._shown:
            self._shown = shown
            self._show(*shown)
        self.window.after(POLL_MS, self._poll)

    def _show(self, ready: bool, text: str, share: float | None, failed: bool) -> None:
        if ready:
            heading = "Kurakani is ready"
        else:
            heading = "Something went wrong" if failed else "Just a moment"
        self._heading.configure(text=heading)
        self._text.configure(text=text)
        if share is None:
            self._bar.pack_forget()
        else:
            self._bar.configure(value=share * 100)
            self._bar.pack(anchor="w")
        if failed:
            self._retry.pack(anchor="w")
        else:
            self._retry.pack_forget()
