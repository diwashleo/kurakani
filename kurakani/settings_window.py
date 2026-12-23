"""The settings window. What saving and checking mean is in settings.py.

Everything here runs on the UI thread. Results from other threads arrive through
app.post().
"""

import logging
import sys
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from tkinter import ttk

from . import __version__, cleanup, romanize, scribe, settings, transcribe, ui
from .config import CONFIG_PATH, ConfigError
from .desktop import COMPUTER, open_in_editor, show_message
from .settings import Form, describe_key, hotkey_problem, row_problem
from .settings_process import state_of
from .ui import BACKGROUND, DIM, LINE, SIDEBAR, TEXT, WARNING

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 720, 580
SECTIONS = ("General", "Transcription", "Nepali", "Groq", "Dictionary")
CHOSEN = "#dfe5f3"

SAVED_MS = 2000
POLL_MS = 250
PREROLL_STEP = 10
MAX_PREROLL = 1000
DEFAULT_MICROPHONE = "System default"
CLEANUP_NOTE = (
    "Removes um and uh, fixes punctuation, and keeps only what you meant when you "
    "correct yourself. Uses Groq if you added a key, otherwise simple built-in rules."
)


class LocalApp:
    """The running app, as the window sees it."""

    def __init__(self, app, link):
        self._app = app
        self.post = link.post_action

    def state(self) -> dict:
        return state_of(self._app)

    def apply(self, changes: dict) -> None:
        self._app.change_settings(changes)

    def capture_key(self, callback) -> None:
        self._app.capture_key(callback)

    def list_microphones(self, callback) -> None:
        self._app.list_microphones(callback)


class WindowOpener:
    """Opens the one settings window. Called on the UI thread."""

    def __init__(self, app, link, root: tk.Tk | None):
        self._app = LocalApp(app, link)
        self._root = root
        self._window: SettingsWindow | None = None
        if root is not None:
            # Tk would only print errors, and there may be no console.
            root.report_callback_exception = lambda *error: log.error(
                "Error in the settings window", exc_info=error
            )

    # These start from inside the HUD's update. A dialog opened there would stop
    # the HUD until it is closed, so they continue when that update is done.

    def open(self, section: str | None = None) -> None:
        if self._root is None:
            open_in_editor(CONFIG_PATH)
        else:
            self._root.after(0, lambda: self._open(section))

    def before_quit(self, quit_app: Callable[[], None]) -> None:
        """Quit, unless the user wants to go back to unsaved changes."""
        if self._root is None or self._window is None:
            quit_app()
            return

        def ask() -> None:
            if self._window is None or self._window.request_close():
                quit_app()

        self._root.after(0, ask)

    def close(self) -> None:
        """Close at once, without asking."""
        if self._window is not None:
            self._window.destroy()

    def lost_ui(self) -> None:
        """The Tk root is about to go, because the HUD crashed."""
        self.close()
        self._root = None

    def _open(self, section: str | None = None) -> None:
        if self._window is not None:
            if section is not None:
                self._window.show_section(section)
            self._window.bring_to_front()
            return
        try:
            form = settings.read_form()
        except (ConfigError, OSError) as exc:
            log.error("Cannot open the settings: %s", exc)
            open_in_editor(CONFIG_PATH)
            # In a thread, because it waits until the message is closed.
            threading.Thread(target=show_message, args=(str(exc),), daemon=True).start()
            return
        try:
            self._window = SettingsWindow(
                self._root, self._app, form, on_close=self._closed, section=section
            )
        except Exception:
            log.exception("The settings window could not open")
            open_in_editor(CONFIG_PATH)

    def _closed(self) -> None:
        self._window = None


class SettingsWindow:
    version_text = f"Version {__version__}"

    def __init__(
        self, root: tk.Tk, app, form: Form, on_close: Callable[[], None],
        section: str | None = None,
    ):
        self._app = app
        self._form = form
        self._on_close = on_close
        self._open = True
        self._asking = False
        self._capturing = False
        self._saved_timer: str | None = None
        self._notice_number = (app.state()["notice"] or [0])[0]
        self._downloaded: dict[str, bool] = {}
        self._first_section = section if section in SECTIONS else SECTIONS[0]

        self.window = tk.Toplevel(root, bg=BACKGROUND)
        try:
            self.window.withdraw()
            self._scale = ui.place(self.window, "Kurakani settings", WIDTH, HEIGHT)
            self.body, self.small, self.bold, self.title = ui.set_up_styles(
                self.window, self._scale
            )
            self._build()
            self._refresh()
            self._poll()
            self.window.protocol("WM_DELETE_WINDOW", self.request_close)
            self.window.bind("<Escape>", lambda _: self.request_close())
            if sys.platform == "darwin":
                self.window.bind("<Command-s>", lambda _: self._save())
                self.window.bind("<Command-w>", lambda _: self.request_close())
            else:
                self.window.bind("<Control-KeyPress>", self._on_control_key)
            app.list_microphones(
                lambda names: app.post(lambda: self._show_microphones(names))
            )
            self.window.deiconify()
            self.bring_to_front()
        except Exception:
            self.window.destroy()
            raise

    # --- The window itself

    def bring_to_front(self) -> None:
        if not self._open:
            return
        ui.bring_to_front(self.window)

    def destroy(self) -> None:
        if not self._open:
            return
        self._open = False
        self._stop_capture()
        self.window.destroy()
        self._on_close()

    def request_close(self) -> bool:
        """Close, after asking about unsaved changes. Returns whether it closed."""
        if not self._open:
            return True
        if self._asking:
            self.bring_to_front()
            return False
        self._stop_capture()
        if self._form.changes():
            self._asking = True
            self.bring_to_front()
            answer = _ask_to_save(self)
            self._asking = False
            if not self._open:
                return True
            if answer == "cancel" or (answer == "save" and not self._save()):
                return False
        self.destroy()
        return True

    def px(self, length: float) -> int:
        return round(length * self._scale)

    # --- Layout

    def _build(self) -> None:
        px = self.px
        self._build_footer()
        sidebar = tk.Frame(self.window, bg=SIDEBAR, width=px(168))
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)
        tk.Label(
            sidebar, text="Kurakani", bg=SIDEBAR, fg=TEXT, font=self.title, anchor="w"
        ).pack(fill="x", padx=px(18), pady=(px(20), px(16)))

        self._section = tk.StringVar(self.window, self._first_section)
        self._sections: dict[str, ttk.Frame] = {}
        self._texts: dict[str, tk.StringVar] = {}
        self._section_buttons: dict[str, tk.Radiobutton] = {}
        area = ttk.Frame(self.window)
        area.pack(side="left", fill="both", expand=True)
        builders = {
            "General": self._build_general,
            "Transcription": self._build_transcription,
            "Nepali": self._build_nepali,
            "Groq": self._build_groq,
            "Dictionary": self._build_dictionary,
        }
        for name in SECTIONS:
            build = builders[name]
            button = self._section_buttons[name] = tk.Radiobutton(
                sidebar, text=name, value=name, variable=self._section,
                command=self._show_section, indicatoron=False, anchor="w", relief="flat",
                offrelief="flat", overrelief="flat", borderwidth=0, font=self.body,
                bg=SIDEBAR, fg=TEXT, selectcolor=CHOSEN, activebackground=LINE,
                padx=px(12), pady=px(7), cursor="hand2", takefocus=True,
                highlightthickness=1, highlightbackground=SIDEBAR, highlightcolor=DIM,
            )
            button.pack(fill="x", padx=px(10), pady=px(1))
            frame = ttk.Frame(area, padding=(px(28), px(20), px(28), px(10)))
            frame.columnconfigure(1, weight=1)
            ttk.Label(frame, text=name, style="Title.TLabel").grid(
                row=0, column=0, columnspan=3, sticky="w", pady=(0, px(14))
            )
            self._sections[name] = frame
            build(frame)
        self._show_section()

    def show_section(self, name: str) -> None:
        if self._open and name in SECTIONS:
            self._section.set(name)
            self._show_section()

    def _show_section(self) -> None:
        self._stop_capture()
        if sys.platform == "darwin":  # Tk ignores selectcolor there
            for name, button in self._section_buttons.items():
                chosen = name == self._section.get()
                button.configure(bg=CHOSEN if chosen else SIDEBAR)
        for name, frame in self._sections.items():
            if name == self._section.get():
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    def _label(self, parent, row: int, text: str, pady: float = 9) -> None:
        ttk.Label(parent, text=text, style="Bold.TLabel").grid(
            row=row, column=0, sticky="nw", padx=(0, self.px(20)),
            pady=(self.px(pady + 3), self.px(pady)),
        )

    def _note(self, parent, row: int, text: str = "", gap: float = 4) -> ttk.Label:
        note = ttk.Label(
            parent, text=text, style="Dim.TLabel", wraplength=self.px(350), justify="left"
        )
        note.grid(row=row, column=1, columnspan=2, sticky="w", pady=(0, self.px(gap)))
        return note

    def _build_footer(self) -> None:
        px = self.px
        footer = ttk.Frame(self.window, padding=(px(18), px(10)))
        footer.pack(side="bottom", fill="x")
        tk.Frame(self.window, bg=LINE, height=1).pack(side="bottom", fill="x")
        self._words = ttk.Label(footer, style="Dim.TLabel")
        self._words.pack(side="left")
        self._save_button = ttk.Button(footer, text="Save", command=self._save)
        self._save_button.pack(side="right")
        self._cancel_button = ttk.Button(footer, text="Cancel", command=self._cancel)
        self._cancel_button.pack(side="right", padx=px(8))
        self._state = ttk.Label(footer, style="Dim.TLabel")
        self._state.pack(side="right", padx=px(8))

        self._news = ttk.Frame(self.window, padding=(px(18), px(8)))
        self._news_text = ttk.Label(self._news, wraplength=px(660), justify="left")
        self._news_text.pack(side="left")
        self._news_bar = ttk.Progressbar(self._news, length=px(220))
        self._news_kind: str | None = None

    # --- General

    def _build_general(self, parent: ttk.Frame) -> None:
        px, form = self.px, self._form
        self._label(parent, 1, "Hotkey")
        self._key_button = ttk.Button(parent, width=22, command=self._toggle_capture)
        self._key_button.grid(row=1, column=1, sticky="w", pady=px(8))
        self._key_button.bind("<FocusOut>", lambda _: self._stop_capture())
        self._key_note = self._note(parent, 2)

        self._label(parent, 3, "Pre-roll")
        line = ttk.Frame(parent)
        line.grid(row=3, column=1, sticky="we", pady=px(9))
        self._preroll = ttk.Scale(
            line, from_=0, to=MAX_PREROLL, length=px(260), value=form["preroll_ms"]
        )
        self._preroll.pack(side="left")
        self._preroll.configure(command=self._on_preroll)
        for key, step in (("Left", -1), ("Down", -1), ("Right", 1), ("Up", 1)):
            self._preroll.bind(
                f"<{key}>", lambda _, s=step: self._step_preroll(s * PREROLL_STEP)
            )
        self._preroll_text = ttk.Label(line)
        self._preroll_text.pack(side="left", padx=px(12))
        self._note(parent, 4, "Sound from just before you press the key is included too.")

        self._hud = self._checkbox(
            parent, 5, "hud_enabled", "HUD", "Show the small overlay while dictating"
        )
        self._preview = self._checkbox(
            parent, 6, "live_preview", "Live preview",
            "Show words while you speak (English only)",
        )
        self._preview_note = self._note(parent, 7, "Needs the HUD to be on.")
        self._login = self._checkbox(
            parent, 8, "login_start", "Start on login", "Start Kurakani when you sign in"
        )
        self._checkbox(
            parent, 9, "check_updates", "Updates", "Tell me when there is a new version"
        )

    def _checkbox(self, parent, row: int, name: str, label: str, text: str):
        self._label(parent, row, label)
        variable = tk.BooleanVar(self.window, self._form[name])
        ttk.Checkbutton(
            parent, text=f" {text}", variable=variable,
            command=lambda: self._set(name, variable.get()),
        ).grid(row=row, column=1, sticky="w", pady=self.px(9))
        return variable

    def _on_preroll(self, value: str) -> None:
        self._set("preroll_ms", round(float(value) / PREROLL_STEP) * PREROLL_STEP)

    def _step_preroll(self, step: int) -> str:
        value = min(MAX_PREROLL, max(0, self._form["preroll_ms"] + step))
        self._preroll.configure(value=value)
        self._set("preroll_ms", value)
        return "break"

    def _toggle_capture(self) -> None:
        if self._capturing:
            self._stop_capture()
            return
        self._capturing = True
        button = self._key_button
        button.focus_set()
        button.configure(text="Press a key...")
        self._key_note.configure(
            text=f"{settings.HOTKEYS}. Click again to keep the current key.",
            style="Dim.TLabel",
        )
        # The keys must not press this button, close the window or open a menu.
        for event in ("<KeyPress>", "<KeyRelease>"):
            self.window.bind_class("KurakaniCapture", event, lambda _: "break")
        button.bindtags(("KurakaniCapture", *button.bindtags()))
        self._app.capture_key(
            lambda name: self._app.post(lambda: self._on_captured_key(name))
        )

    def _on_captured_key(self, name: str | None) -> None:
        if not self._open or not self._capturing:
            return
        problem = hotkey_problem(name)
        if problem is not None:
            self._key_note.configure(text=problem, style="Warning.TLabel")
            return
        self._set("hotkey", name)
        self._stop_capture()

    def _stop_capture(self) -> None:
        if not self._capturing:
            return
        self._capturing = False
        self._app.capture_key(None)
        if not self._open:
            return
        # A little later, so that the release of the key is still held back.
        self.window.after(400, self._end_key_block)
        self._refresh()

    def _end_key_block(self) -> None:
        if self._open and not self._capturing:
            tags = [t for t in self._key_button.bindtags() if t != "KurakaniCapture"]
            self._key_button.bindtags(tags)

    # --- Transcription

    def _build_transcription(self, parent: ttk.Frame) -> None:
        px, form = self.px, self._form
        self._label(parent, 1, "Microphone")
        self._microphones: list[str] = []
        self._microphone = ttk.Combobox(parent, state="readonly", width=42)
        self._microphone.grid(row=1, column=1, sticky="w", pady=px(9))
        self._microphone.bind("<<ComboboxSelected>>", self._on_microphone)
        self._show_microphones(None)

        self._label(parent, 2, "Speech engine")
        self._engines = list(settings.ENGINES)
        self._engine = ttk.Combobox(
            parent, state="readonly", values=list(settings.ENGINES.values()), width=28
        )
        self._engine.current(self._engines.index(form["speech_engine"]))
        self._engine.grid(row=2, column=1, sticky="w", pady=px(9))
        self._engine.bind("<<ComboboxSelected>>", self._on_engine)
        self._engine_note = self._note(parent, 3, gap=10)

        self._label(parent, 4, f"Model on this {COMPUTER}")
        choices = ttk.Frame(parent)
        choices.grid(row=4, column=1, sticky="w", pady=px(9))
        self._model = tk.StringVar(self.window, form["model"])
        self._model_notes: dict[str, ttk.Label] = {}
        models = dict(settings.MODELS)
        models.setdefault(form["model"], ("", ""))  # one that was set by hand
        for row, (name, (size, use)) in enumerate(models.items()):
            ttk.Radiobutton(
                choices, text=f" {name}", value=name, variable=self._model,
                command=lambda: self._set("model", self._model.get()),
            ).grid(row=row, column=0, sticky="w", pady=px(4))
            about = f"about {size}, {use.lower()}" if size else ""
            ttk.Label(choices, text=about, style="Dim.TLabel").grid(
                row=row, column=1, sticky="w", padx=px(14)
            )
            self._model_notes[name] = ttk.Label(choices, style="Dim.TLabel")
            self._model_notes[name].grid(row=row, column=2, sticky="w")
        self._note(
            parent, 5,
            "Used when no online service is. A new model is downloaded when you save. You can "
            "go on dictating with the old one meanwhile.", gap=8,
        )
        self._label(parent, 6, "Device")
        self._device = ttk.Label(parent)
        self._device.grid(row=6, column=1, sticky="w", pady=px(12))

    def _on_engine(self, _event) -> None:
        self._engine.selection_clear()
        self._set("speech_engine", self._engines[self._engine.current()])

    def _show_microphones(self, names: list[str] | None) -> None:
        if not self._open:
            return
        chosen = self._form["microphone"]
        self._microphones = ["", *(names or [])]
        shown = [DEFAULT_MICROPHONE, *(names or [])]
        if chosen not in self._microphones:
            self._microphones.append(chosen)
            # None: the list has not arrived yet.
            shown.append(chosen if names is None else f"{chosen} (not connected)")
        self._microphone.configure(values=shown)
        self._microphone.current(self._microphones.index(chosen))

    def _on_microphone(self, _event) -> None:
        self._microphone.selection_clear()
        self._set("microphone", self._microphones[self._microphone.current()])

    # --- Nepali

    def _build_nepali(self, parent: ttk.Frame) -> None:
        px = self.px

        def text(row: int, content: str, style: str = "Dim.TLabel") -> None:
            ttk.Label(
                parent, text=content, style=style, wraplength=px(470), justify="left"
            ).grid(row=row, column=0, columnspan=3, sticky="w", pady=(0, px(12)))

        text(1, "Nepali: needs a free ElevenLabs key", "Bold.TLabel")
        text(
            2, "With a key, you can speak Nepali, English or both in one sentence. "
            "Kurakani notices the language by itself, and writes common English words in "
            "English letters.",
        )
        self._label(parent, 3, "API key", 6)
        self._entry(parent, 3, "elevenlabs_key", show="•")
        self._remove_elevenlabs = ttk.Button(
            parent, text="Remove key", command=lambda: self._toggle_remove_key(
                "elevenlabs_key", "remove_elevenlabs_key"
            ),
        )
        self._remove_elevenlabs.grid(row=3, column=2, sticky="w", padx=(px(8), 0))
        self._elevenlabs_state = self._note(parent, 4)
        self._test_button(
            parent, 5, "remove_elevenlabs_key",
            lambda key: scribe.test_key(key or None),
            lambda: (self._form["elevenlabs_key"],),
        )
        self._note(parent, 6, "The test sends one second of silence.", gap=6)
        self._label(parent, 7, "Write Nepali as", 6)
        self._letters = ttk.Combobox(
            parent, state="readonly", values=list(settings.NEPALI_LETTERS.values()), width=28
        )
        self._letters.current(
            list(settings.NEPALI_LETTERS).index(self._form["write_nepali_as"])
        )
        self._letters.grid(row=7, column=1, sticky="w", pady=px(6))
        self._letters.bind("<<ComboboxSelected>>", self._on_letters)
        self._letters_note = self._note(parent, 8, gap=5)
        self._label(parent, 9, "Get a key", 6)
        link = ttk.Button(
            parent, text="Open elevenlabs.io",
            command=lambda: webbrowser.open(settings.ELEVENLABS_PAGE),
        )
        link.grid(row=9, column=1, sticky="w", pady=px(6))
        self._note(
            parent, 10, "Create a free account, then an API key with access to Speech to "
            "Text. It starts with sk_ and is shown only once.", gap=5,
        )
        self._label(parent, 11, "Good to know", 6)
        self._nepali_note = ttk.Label(parent, wraplength=px(350), justify="left")
        self._nepali_note.grid(row=11, column=1, columnspan=2, sticky="w", pady=px(6))
        self._note(
            parent, 12, "The free plan has a limit and is for non-commercial use only. "
            "Without it or offline, Kurakani uses English only.",
        )

    def _on_letters(self, _event) -> None:
        self._letters.selection_clear()
        self._set("write_nepali_as", list(settings.NEPALI_LETTERS)[self._letters.current()])

    # --- Groq

    def _build_groq(self, parent: ttk.Frame) -> None:
        ttk.Label(
            parent, style="Dim.TLabel", wraplength=self.px(470), justify="left",
            text="Groq is an online service that is more accurate and faster than the "
            f"model on this {COMPUTER}. It is optional. Get a free key at console.groq.com.",
        ).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, self.px(12)))
        self._label(parent, 2, "API key", 6)
        self._entry(parent, 2, "groq_key", show="•")
        self._remove_button = ttk.Button(
            parent, text="Remove key",
            command=lambda: self._toggle_remove_key("groq_key", "remove_key"),
        )
        self._remove_button.grid(row=2, column=2, sticky="w", padx=(self.px(8), 0))
        self._key_state = self._note(parent, 3)
        # Only in the config file. Kurakani replaces a model that Groq retires.
        self._label(parent, 4, "Models", 6)
        ttk.Label(
            parent, justify="left",
            text=f"Speech model: {self._form['groq_speech_model']}\n"
            f"Cleanup model: {self._form['groq_model']}",
        ).grid(row=4, column=1, columnspan=2, sticky="w", pady=self.px(6))
        self._test_button(
            parent, 5, "remove_key",
            lambda speech, clean, key: cleanup.test_groq(speech, clean, key or None),
            lambda: (
                self._form["groq_speech_model"], self._form["groq_model"],
                self._form["groq_key"],
            ),
        )
        self._checkbox(parent, 6, "clean_up_text", "Cleanup", "Clean up my text")
        self._note(parent, 7, CLEANUP_NOTE, gap=10)
        self._groq_note = self._note(parent, 8, gap=14)

    def _entry(self, parent, row: int, name: str, **options) -> None:
        variable = tk.StringVar(self.window, self._form[name])
        self._texts[name] = variable
        ttk.Entry(parent, textvariable=variable, width=32, font=self.body, **options).grid(
            row=row, column=1, sticky="w", pady=self.px(5)
        )
        variable.trace_add("write", lambda *_: self._on_text(name))

    def _on_text(self, name: str) -> None:
        value = self._texts[name].get().strip()
        remove_name = {
            "groq_key": "remove_key", "elevenlabs_key": "remove_elevenlabs_key"
        }.get(name)
        if remove_name and value:
            self._form[remove_name] = False
        self._set(name, value)

    def _toggle_remove_key(self, name: str, remove_name: str) -> None:
        remove = not self._form[remove_name]
        self._form[remove_name] = remove
        if remove:
            self._texts[name].set("")
        self._refresh()

    def _test_button(
        self, parent, row: int, remove_name: str,
        test: Callable[..., str], get_arguments: Callable[[], tuple],
    ) -> None:
        line = ttk.Frame(parent)
        line.grid(row=row, column=1, columnspan=2, sticky="w", pady=self.px(4))
        button = ttk.Button(line, text="Test connection")
        button.pack(side="left")
        result = ttk.Label(line, wraplength=self.px(230))
        result.pack(side="left", padx=self.px(12))

        def start() -> None:
            arguments = get_arguments()
            if self._form[remove_name]:
                show("No key saved")
                return
            button.state(["disabled"])
            result.configure(text="Testing...", foreground=DIM)

            def work() -> None:
                text = test(*arguments)
                self._app.post(lambda: self._open and show(text))

            threading.Thread(target=work, name="test connection", daemon=True).start()

        def show(text: str) -> None:
            button.state(["!disabled"])
            good = all(
                line.endswith(cleanup.WORKING) for line in text.splitlines()
            )
            result.configure(text=text, foreground="#1b7a3d" if good else WARNING)

        button.configure(command=start)

    # --- Dictionary

    def _build_dictionary(self, parent: ttk.Frame) -> None:
        px = self.px
        parent.columnconfigure(0, weight=1)
        parent.columnconfigure(1, weight=0)
        parent.rowconfigure(2, weight=1)
        ttk.Label(
            parent, style="Dim.TLabel", wraplength=px(460), justify="left",
            text="Corrects names and terms that Kurakani keeps getting wrong.",
        ).grid(row=1, column=0, sticky="w", pady=(0, px(10)))

        table = ttk.Frame(parent)
        table.grid(row=2, column=0, columnspan=3, sticky="nsew")
        self._table = ttk.Treeview(
            table, columns=("wrong", "right"), show="headings", selectmode="extended", height=5
        )
        for column, text in (("wrong", "Kurakani writes"), ("right", "Should be")):
            self._table.heading(column, text=text, anchor="w")
            self._table.column(column, width=px(220), anchor="w")
        bar = ttk.Scrollbar(table, command=self._table.yview)
        self._table.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self._table.pack(side="left", fill="both", expand=True)
        self._table.bind("<<TreeviewSelect>>", lambda _: self._refresh_row_buttons())
        self._table.bind("<Double-1>", self._on_row_double_click)
        self._table.bind("<Return>", lambda _: self._edit_row())
        self._table.bind("<Delete>", lambda _: self._delete_rows())
        if sys.platform == "darwin":  # the key that Macs call Delete
            self._table.bind("<BackSpace>", lambda _: self._delete_rows())

        buttons = ttk.Frame(parent)
        buttons.grid(row=3, column=0, sticky="w", pady=(px(10), 0))
        ttk.Button(buttons, text="Add", command=self._add_row).pack(side="left")
        self._edit_button = ttk.Button(buttons, text="Edit", command=self._edit_row)
        self._edit_button.pack(side="left", padx=px(8))
        self._delete_button = ttk.Button(buttons, text="Delete", command=self._delete_rows)
        self._delete_button.pack(side="left")
        self._show_rows()

    def _show_rows(self, select: int | None = None) -> None:
        self._table.delete(*self._table.get_children())
        for index, row in enumerate(self._form["dictionary"]):
            self._table.insert("", "end", iid=str(index), values=row)
        if select is not None:
            self._table.selection_set(str(select))
            self._table.see(str(select))
        self._refresh_row_buttons()

    def _refresh_row_buttons(self) -> None:
        count = len(self._table.selection())
        self._edit_button.state(["!disabled" if count == 1 else "disabled"])
        self._delete_button.state(["!disabled" if count else "disabled"])

    def _on_row_double_click(self, event) -> None:
        if self._table.identify_row(event.y):
            self._edit_row()

    def _add_row(self) -> None:
        rows = self._form["dictionary"]
        row = _ask_for_row(self, "Add a word", ("", ""), rows)
        if row is not None and self._open:
            self._set("dictionary", [*rows, row])
            self._show_rows(len(rows))

    def _edit_row(self) -> None:
        if len(self._table.selection()) != 1:
            return
        index = int(self._table.selection()[0])
        rows = list(self._form["dictionary"])
        others = rows[:index] + rows[index + 1 :]
        row = _ask_for_row(self, "Edit the word", rows[index], others)
        if row is not None and self._open:
            rows[index] = row
            self._set("dictionary", rows)
            self._show_rows(index)

    def _delete_rows(self) -> None:
        chosen = {int(item) for item in self._table.selection()}
        rows = self._form["dictionary"]
        self._set("dictionary", [r for i, r in enumerate(rows) if i not in chosen])
        self._show_rows()

    # --- Keeping the window up to date

    def _set(self, name: str, value) -> None:
        self._form[name] = value
        self._refresh()

    def _refresh(self) -> None:
        form = self._form
        if not self._capturing:
            self._key_button.configure(text=describe_key(form["hotkey"]))
            self._key_note.configure(
                text="Hold it to dictate. Click to choose another key.", style="Dim.TLabel"
            )
        self._preroll_text.configure(text=f"{form['preroll_ms']} ms")
        needs_hud = form["live_preview"] and not form["hud_enabled"]
        if needs_hud:
            self._preview_note.grid()
        else:
            self._preview_note.grid_remove()
        sends_audio = form["speech_engine"] != "local"
        nepali = bool(form["elevenlabs_key"]) or (
            form.has_elevenlabs_key and not form["remove_elevenlabs_key"]
        )
        if not sends_audio:
            engine_note = f"Your audio never leaves this {COMPUTER}." + (
                " Nepali is off, because it needs ElevenLabs." if nepali else ""
            )
        elif nepali:
            engine_note = (
                f"{scribe.AUDIO_NOTE} It handles Nepali and English. This setting is "
                "for when ElevenLabs cannot be used."
            )
        else:
            engine_note = settings.GROQ_AUDIO_NOTE + (
                f" Without a key, the model on this {COMPUTER} is used."
                if form["speech_engine"] == "auto" else ""
            )
        self._engine_note.configure(text=engine_note)
        if sends_audio:
            self._nepali_note.configure(text=scribe.AUDIO_NOTE, style="TLabel")
        else:
            self._nepali_note.configure(
                text=f'Nepali is off, because the speech engine is "On this {COMPUTER} '
                'only". Change it under Transcription.', style="Warning.TLabel",
            )
        romanized = form["write_nepali_as"] == "romanized"
        uses_groq = bool(form["groq_key"]) or (form.has_key and not form["remove_key"])
        if not romanized:
            letters_note = "Only for Nepali. English stays the same."
        elif uses_groq:
            letters_note = f"भोलि meeting छ becomes bholi meeting cha. {romanize.SENT_NOTE}"
        else:
            letters_note = (
                "भोलि meeting छ becomes bholi meeting cha. This happens on this "
                f"{COMPUTER}, and with Groq if you add a Groq key."
            )
        self._letters_note.configure(text=letters_note)
        self._groq_note.configure(
            text=" ".join(
                ([settings.GROQ_AUDIO_NOTE] if sends_audio else [])
                + ([cleanup.PRIVACY_NOTE] if form["clean_up_text"] else [])
                + ([romanize.SENT_NOTE] if romanized and sends_audio else [])
            )
        )

        for note, button, new, remove, saved, without in (
            (self._key_state, self._remove_button, form["groq_key"],
             form["remove_key"], form.has_key, "Groq is not used."),
            (self._elevenlabs_state, self._remove_elevenlabs, form["elevenlabs_key"],
             form["remove_elevenlabs_key"], form.has_elevenlabs_key,
             "Kurakani understands English only."),
        ):
            if remove:
                key_state = "The key will be removed when you save."
            elif new:
                key_state = "The new key is stored when you save."
            elif saved:
                key_state = "Key saved. Leave this empty to keep it."
            else:
                key_state = f"No key saved. {without}"
            note.configure(text=key_state)
            button.configure(text="Keep key" if remove else "Remove key")
            button.state(["!disabled" if saved else "disabled"])

        changed = bool(form.changes())
        for button in (self._save_button, self._cancel_button):
            button.state(["!disabled" if changed else "disabled"])
        if changed:
            self._cancel_saved_timer()
            self._state.configure(text="Unsaved changes")
        elif self._saved_timer is None:
            self._state.configure(text="")

    def _cancel_saved_timer(self) -> None:
        if self._saved_timer is not None:
            self.window.after_cancel(self._saved_timer)
            self._saved_timer = None

    def _poll(self) -> None:
        if not self._open:
            return
        state = self._app.state()
        today, total = state["words"]
        self._words.configure(
            text=f"Words dictated: {today:,} today, {total:,} in total"
            f"  \u00b7  {self.version_text}"
        )
        device = {"cpu": "CPU", "cuda": "CUDA (NVIDIA graphics card)"}
        self._device.configure(text=device.get(state["device"], "No model is loaded yet"))
        for name, note in self._model_notes.items():
            downloaded = transcribe.is_downloaded(name)
            if self._downloaded.get(name) != downloaded:
                self._downloaded[name] = downloaded
                note.configure(text="Downloaded" if downloaded else "Not downloaded")

        notice, loading = state["notice"], state["loading"]
        if notice is not None and notice[0] != self._notice_number:
            self._notice_number, text, undone = notice
            for name, value in undone.items():
                self._set_back(name, value)
            self._show_news("notice", text, warning=bool(undone))
        elif loading is not None:
            self._show_news("loading", *loading)
        elif self._news_kind == "loading":
            self._show_news(None)
        self.window.after(POLL_MS, self._poll)

    def _set_back(self, name: str, value) -> None:
        """A setting did not work, so the app went back to the old value."""
        if self._form.changed_elsewhere(name, value):
            {"model": self._model, "live_preview": self._preview}[name].set(value)
        self._refresh()

    def _show_news(
        self, kind: str | None, text: str = "", share: float | None = None,
        warning: bool = False,
    ) -> None:
        """The line above the footer. It is there in every section."""
        if kind is None:
            self._news.pack_forget()
        elif self._news_kind is None:
            self._news.pack(side="bottom", fill="x", before=self._sections["General"].master)
        self._news_kind = kind
        if share is not None:
            text = f"{text}: {share:.0%}"
            self._news_bar.configure(value=share * 100)
        if kind == "loading" and share is not None:
            self._news_bar.pack(side="right")
        else:
            self._news_bar.pack_forget()
        self._news_text.configure(
            text=text + ("..." if kind == "loading" and share is None else ""),
            foreground=WARNING if warning else TEXT,
        )

    # --- Saving

    def _on_control_key(self, event) -> str | None:
        # By position too, because S has another name on a Nepali keyboard.
        is_s = event.keysym.lower() == "s" or (
            sys.platform == "win32" and event.keycode == 0x53
        )
        if not is_s:
            return None
        self._save()
        return "break"

    def _save(self) -> bool:
        """Returns whether everything was saved."""
        self._stop_capture()
        if not self._form.changes():
            return True
        problem = settings.problem_in(self._form)
        if problem is not None:
            self._show_news("notice", problem, warning=True)
            return False
        done, errors = settings.save(self._form)
        if done:
            self._app.apply(done)
        for name in ("groq_key", "elevenlabs_key"):
            if name in done:
                self._texts[name].set("")  # it must not stay in the window
        if errors:
            self._show_news("notice", "\n".join(errors), warning=True)
        else:
            if self._news_kind == "notice":
                self._show_news(None)
            self._cancel_saved_timer()
            self._saved_timer = self.window.after(SAVED_MS, self._hide_saved)
            self._state.configure(text="Saved")
        self._refresh()
        return not errors

    def _hide_saved(self) -> None:
        self._saved_timer = None
        self._refresh()

    def _cancel(self) -> None:
        # Nothing is applied before it is saved, so closing restores everything.
        self.destroy()


# --- Dialogs --------------------------------------------------------------------


class _Dialog:
    """A small window that has to be answered before its parent can be used."""

    def __init__(self, parent: SettingsWindow, title: str):
        self._parent = parent
        self.result = None
        self.window = tk.Toplevel(parent.window, bg=BACKGROUND)
        self.window.withdraw()
        self.window.title(title)
        if parent.window.icon is not None:
            self.window.iconphoto(False, parent.window.icon)
        self.window.transient(parent.window)
        self.window.resizable(False, False)
        self.window.bind("<Escape>", lambda _: self.window.destroy())
        self.body = ttk.Frame(self.window, padding=parent.px(20))
        self.body.pack(fill="both", expand=True)

    def ask(self, focus: tk.Widget):
        window, parent = self.window, self._parent.window
        window.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - window.winfo_reqheight()) // 3
        window.geometry(f"+{x}+{y}")
        window.deiconify()
        window.grab_set()
        focus.focus_force()
        parent.wait_window(window)
        return self.result

    def close_with(self, result) -> None:
        self.result = result
        self.window.destroy()


def _ask_to_save(parent: SettingsWindow) -> str:
    """Returns "save", "discard" or "cancel"."""
    dialog, px = _Dialog(parent, "Unsaved changes"), parent.px
    ttk.Label(dialog.body, text="Do you want to save your changes?").pack(
        anchor="w", pady=(0, px(18))
    )
    buttons = ttk.Frame(dialog.body)
    buttons.pack(anchor="e")
    first = None
    for text in ("Save", "Discard", "Cancel"):
        button = ttk.Button(
            buttons, text=text, command=lambda t=text: dialog.close_with(t.lower())
        )
        button.bind("<Return>", lambda event: event.widget.invoke())
        button.pack(side="left", padx=(px(8), 0))
        first = first or button
    return dialog.ask(first) or "cancel"


def _ask_for_row(
    parent: SettingsWindow, title: str, row: settings.Row, others: list[settings.Row]
) -> settings.Row | None:
    dialog, px = _Dialog(parent, title), parent.px
    variables = []
    entries = []
    for text, value in zip(("Kurakani writes", "Should be"), row):
        ttk.Label(dialog.body, text=text, style="Bold.TLabel").pack(anchor="w")
        variables.append(tk.StringVar(dialog.window, value))
        entries.append(
            ttk.Entry(
                dialog.body, textvariable=variables[-1], width=42, font=parent.body
            )
        )
        entries[-1].pack(anchor="w", pady=(px(4), px(12)))
    problem = ttk.Label(
        dialog.body, style="Warning.TLabel", wraplength=px(330), justify="left"
    )
    problem.pack(anchor="w", pady=(0, px(10)))

    def accept(_event=None) -> None:
        answer = (variables[0].get().strip(), variables[1].get().strip())
        reason = row_problem(answer, others)
        if reason is None:
            dialog.close_with(answer)
        else:
            problem.configure(text=reason)

    buttons = ttk.Frame(dialog.body)
    buttons.pack(anchor="e")
    ttk.Button(buttons, text="OK", command=accept).pack(side="left")
    ttk.Button(buttons, text="Cancel", command=dialog.window.destroy).pack(
        side="left", padx=(px(8), 0)
    )
    for entry in entries:
        entry.bind("<Return>", accept)
    return dialog.ask(entries[0])
