"""The window for new users, shown while the speech model is being downloaded.

On macOS and Linux it also shows the permissions that Kurakani needs, and it runs in a
process of its own: see settings_process.py. On Windows it runs on the UI thread.
"""

import logging
import sys
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from . import permissions, ui
from .desktop import COMPUTER
from .settings import MODELS, describe_key
from .transcribe import is_downloaded
from .tray import Look

log = logging.getLogger(__name__)

IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform == "linux"
WIDTH, HEIGHT = 520, 590 if IS_MAC else 730 if IS_LINUX else 400
POLL_MS = 200

ABOUT = "Hold a key, speak, and what you said is typed where your cursor is."
PRIVACY = (
    f"Your voice stays on this {COMPUTER}, unless you add a free key for Groq (faster) "
    "or ElevenLabs (for Nepali). Both are optional online services."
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
    size = MODELS.get(app.model, ("",))[0]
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
    def __init__(
        self, root: tk.Tk, app, open_settings: Callable[[], None],
        on_close: Callable[[], None] = lambda: None,
    ):
        self._app = app
        self._on_close = on_close
        self._shown: tuple | None = None
        self.window = window = tk.Toplevel(root, bg=ui.BACKGROUND)
        try:
            window.withdraw()
            scale = ui.place(window, "Welcome to Kurakani", WIDTH, HEIGHT)
            ui.set_up_styles(window, scale)
            self._build(lambda length: round(length * scale), open_settings)
            self._poll()
            window.bind("<Escape>", lambda _: self.destroy())
            window.protocol("WM_DELETE_WINDOW", self.destroy)
            if IS_MAC:
                window.bind("<Command-w>", lambda _: self.destroy())
            window.deiconify()
            self.bring_to_front()
        except Exception:
            window.destroy()
            raise

    def bring_to_front(self) -> None:
        ui.bring_to_front(self.window)

    def destroy(self) -> None:
        self.window.destroy()
        self._on_close()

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
        self._permissions = (
            PermissionRows(body, self._app, px, wrap) if IS_MAC
            else LinuxRows(body, self._app, px, wrap, open_settings) if IS_LINUX
            else None
        )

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
        done = ttk.Button(buttons, text="Done", command=self.destroy)
        done.pack(side="right")
        settings.pack(side="right", padx=px(8))
        label(body, PRIVACY, "Dim.TLabel").pack(anchor="w", pady=(px(10), 0))

    def _poll(self) -> None:
        if not self.window.winfo_exists():
            return
        ready = self._app.startup is None
        if self._permissions is not None:
            ready = self._permissions.update() and ready
        shown = (ready, *describe(self._app))
        if shown != self._shown:
            self._shown = shown
            self._show(*shown)
        self.window.after(POLL_MS, self._poll)

    def _show(self, ready: bool, text: str, share: float | None, failed: bool) -> None:
        if ready:
            heading = "Kurakani is ready"
        elif self._app.startup is None:  # not on Windows
            heading = "Almost ready"
            text = "The speech model is ready. Turn on what is missing above."
            if IS_LINUX:
                text = "Allow what is missing above, then restart the computer."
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


class PermissionRows:
    """macOS only: each permission with its state, its reason and a button."""

    STATES = {
        permissions.ON: ("On", "On.TLabel"),
        permissions.OFF: ("Off", "Off.TLabel"),
        permissions.RESTART: ("On after a restart", "Off.TLabel"),
    }

    def __init__(self, parent, app, px: Callable[[float], int], wrap: int):
        self._app = app
        self._shown: dict[str, str] = {}
        style = ttk.Style(parent)
        style.configure("On.TLabel", foreground="#1b7f3b")
        style.configure("Off.TLabel", foreground=ui.WARNING)

        box = ttk.Frame(parent)
        box.pack(fill="x", pady=(0, px(16)))
        box.columnconfigure(1, weight=1)
        ttk.Label(
            box, text="Kurakani needs three permissions from macOS", style="Bold.TLabel"
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, px(4)))
        self._rows = {}
        for number, name in enumerate(permissions.NAMES):
            row = 1 + 2 * number
            ttk.Label(box, text=permissions.TITLES[name]).grid(
                row=row, column=0, sticky="w", pady=(px(6), 0)
            )
            state = ttk.Label(box)
            state.grid(row=row, column=1, sticky="w", padx=px(10), pady=(px(6), 0))
            button = ttk.Button(
                box, text="Open System Settings", command=lambda name=name: app.allow(name)
            )
            button.grid(row=row, column=2, rowspan=2, sticky="e")
            ttk.Label(box, text=permissions.REASONS[name], style="Dim.TLabel").grid(
                row=row + 1, column=0, columnspan=2, sticky="w"
            )
            self._rows[name] = state, button
        # Always there, so that nothing jumps.
        bottom = ttk.Frame(box)
        bottom.grid(row=9, column=0, columnspan=3, sticky="ew", pady=(px(10), 0))
        self._restart = ttk.Button(
            bottom, text="Restart Kurakani", command=app.restart
        )
        self._restart.pack(side="right")
        self._note = ttk.Label(
            bottom, style="Dim.TLabel", wraplength=wrap - px(150), justify="left"
        )
        self._note.pack(side="left")

    def update(self) -> bool:
        """Show the current states. Returns whether nothing is missing."""
        states = self._app.permissions()
        if states != self._shown:
            self._shown = states
            for name, (label, button) in self._rows.items():
                text, style = self.STATES[states[name]]
                label.configure(text=text, style=style)
                button.state(["disabled" if states[name] == permissions.ON else "!disabled"])
            needs_restart = permissions.RESTART in states.values()
            if needs_restart:
                note = "Restart Kurakani now, so that macOS lets it use the new permission."
            elif permissions.OFF in states.values():
                note = (
                    "Not in the list there? Add Kurakani with the + button. Turned on "
                    "but still Off here? Restart Kurakani."
                )
            else:
                note = "Everything is turned on. No restart is needed."
            self._note.configure(text=note)
            self._restart.state(
                ["disabled" if permissions.OFF not in states.values() and not needs_restart
                 else "!disabled"]
            )
        return all(state == permissions.ON for state in states.values())


class LinuxRows:
    """Linux only: the hotkey, and what the user has to allow in a terminal."""

    ROWS = (
        ("input_monitoring", "Notice the hotkey", "Reads your keyboard, in every app."),
        ("accessibility", "Paste the text", "Presses Shift+Insert for you."),
    )

    def __init__(
        self, parent, app, px: Callable[[float], int], wrap: int, open_settings
    ):
        self._app = app
        self._gap = px(12)
        self._shown: tuple | None = None
        style = ttk.Style(parent)
        style.configure("On.TLabel", foreground="#1b7f3b")
        style.configure("Off.TLabel", foreground=ui.WARNING)

        box = ttk.Frame(parent)
        box.pack(fill="x", pady=(0, px(16)))
        box.columnconfigure(1, weight=1)
        ttk.Label(box, text="Your hotkey", style="Bold.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self._hotkey = ttk.Label(box)
        self._hotkey.grid(row=0, column=1, sticky="w", padx=px(10))
        ttk.Button(box, text="Change", command=open_settings).grid(
            row=0, column=2, sticky="e", pady=(0, px(8))
        )
        self._labels = {}
        for number, (name, title, reason) in enumerate(self.ROWS):
            row = 1 + 2 * number
            ttk.Label(box, text=title).grid(row=row, column=0, sticky="w", pady=(px(4), 0))
            state = self._labels[name] = ttk.Label(box)
            state.grid(row=row, column=1, sticky="w", padx=px(10), pady=(px(4), 0))
            ttk.Label(box, text=reason, style="Dim.TLabel").grid(
                row=row + 1, column=0, columnspan=3, sticky="w"
            )

        self._help = ttk.Frame(box)
        ttk.Label(
            self._help, wraplength=wrap, justify="left",
            text="To allow what is off, run these commands in a terminal, then restart "
            "the computer:",
        ).pack(anchor="w")
        commands = tk.Text(
            self._help, height=4, wrap="char", font="TkFixedFont", relief="flat",
            bg=ui.SIDEBAR, fg=ui.TEXT, padx=px(8), pady=px(6),
        )
        commands.insert("1.0", permissions.LINUX_COMMANDS)
        commands.configure(state="disabled")
        commands.pack(fill="x", pady=px(6))
        self._copy = ttk.Button(self._help, text="Copy the commands", command=self._on_copy)
        self._copy.pack(anchor="w")
        ttk.Label(
            self._help, wraplength=wrap, justify="left", style="Warning.TLabel",
            text="Every program you start can then see what you type, and press keys.",
        ).pack(anchor="w", pady=(px(6), 0))

    def _on_copy(self) -> None:
        from .paste_linux import ClipboardError, copy

        try:
            copy(permissions.LINUX_COMMANDS)
        except ClipboardError as exc:
            self._copy.configure(text=str(exc))
        else:
            self._copy.configure(text="Copied")

    def update(self) -> bool:
        """Show the current states. Returns whether nothing is missing."""
        states = self._app.permissions()
        ready = all(states[name] == permissions.ON for name in self._labels)
        shown = (self._app.hotkey, dict(states))
        if shown != self._shown:
            self._shown = shown
            self._hotkey.configure(text=describe_key(self._app.hotkey))
            for name, label in self._labels.items():
                on = states[name] == permissions.ON
                label.configure(
                    text="Allowed" if on else "Not allowed yet",
                    style="On.TLabel" if on else "Off.TLabel",
                )
            if ready:
                self._help.grid_remove()
            else:
                self._help.grid(row=9, column=0, columnspan=3, sticky="we", pady=(self._gap, 0))
        return ready
