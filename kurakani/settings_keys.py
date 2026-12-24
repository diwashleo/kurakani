"""The part of the settings where an API key is added: is there one, what is it for, and
how to get it.

Without a key: what it changes, and the steps to get one, with the field in the last
step. With a key: only that it is there, and what can be done with it. A key is added
and removed at once, without the Save button of the window.
"""

import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from tkinter import ttk

from . import cleanup
from .ui import DIM, LINE, SIDEBAR, TEXT, WARNING

GOOD = "#1b7a3d"


@dataclass(frozen=True)
class Service:
    name: str
    field: str  # in the form: a new key
    remove: str  # in the form: whether to remove the saved one
    saved: str  # attribute of the form: whether there is a saved one
    why: str
    without: tuple[str, ...]
    with_key: tuple[str, ...]
    site: str
    page: str
    steps: tuple[str, str]  # at the site, and about copying the key
    after_removing: str
    test: Callable[[str | None], str]


class KeyPanel(ttk.Frame):
    """window is the SettingsWindow."""

    def __init__(self, parent, window, service: Service):
        super().__init__(parent)
        self._window, self._service = window, service
        self._changing = False
        self._test_number = 0
        self.columnconfigure(0, weight=1)
        px = window.px

        status = ttk.Frame(self)
        status.grid(row=0, column=0, sticky="we")
        self._mark = ttk.Label(status, font=window.bold, width=2)
        self._mark.pack(side="left", padx=(0, px(4)))
        self._title = ttk.Label(status, style="Bold.TLabel")
        self._title.pack(side="left")
        self._about = ttk.Label(self, style="Dim.TLabel", wraplength=px(490), justify="left")
        self._about.grid(row=1, column=0, sticky="w", pady=(px(3), px(12)))

        self._without = ttk.Frame(self)
        self._build_without(self._without)
        self._with = ttk.Frame(self)
        self._build_with(self._with)
        self._result = ttk.Label(self, wraplength=px(490), justify="left")

    # --- Layout

    def _build_without(self, parent: ttk.Frame) -> None:
        px, service = self._window.px, self._service
        card = tk.Frame(parent, bg=SIDEBAR, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", pady=(0, px(16)))
        for column, (heading, lines) in enumerate((
            ("Without a key", service.without), ("With a free key", service.with_key),
        )):
            card.columnconfigure(column, weight=1, uniform="half")
            tk.Label(
                card, text=heading, bg=SIDEBAR, fg=TEXT, font=self._window.bold
            ).grid(row=0, column=column, sticky="w", padx=px(14), pady=(px(10), px(2)))
            points = tk.Frame(card, bg=SIDEBAR)
            points.grid(row=1, column=column, sticky="nw", padx=px(14), pady=(0, px(10)))
            for row, line in enumerate(lines):
                for place, text in enumerate(("•", line)):
                    tk.Label(
                        points, text=text, bg=SIDEBAR, fg=TEXT, font=self._window.small,
                        justify="left", wraplength=px(200), borderwidth=0,
                    ).grid(row=row, column=place, sticky="nw", padx=(0, px(6)), pady=px(1))

        ttk.Label(parent, text="How to add your key", style="Bold.TLabel").pack(
            anchor="w", pady=(0, px(6))
        )
        steps = ttk.Frame(parent)
        steps.pack(fill="x")
        steps.columnconfigure(1, weight=1)
        for row, text in enumerate((*service.steps, "Paste it here and click Add key.")):
            ttk.Label(steps, text=f"{row + 1}.", style="Bold.TLabel").grid(
                row=2 * row, column=0, sticky="nw", padx=(0, px(10)), pady=px(5)
            )
            # Next to the first one is the button.
            ttk.Label(
                steps, text=text, wraplength=px(300 if row == 0 else 450), justify="left"
            ).grid(row=2 * row, column=1, columnspan=1 if row == 0 else 2, sticky="nw", pady=px(5))
        ttk.Button(
            steps, text=f"Open {service.site}",
            command=lambda: webbrowser.open(service.page),
        ).grid(row=0, column=2, sticky="ne", pady=px(2))
        self._field(steps, "Add key").grid(row=5, column=1, columnspan=2, sticky="w")

    def _build_with(self, parent: ttk.Frame) -> None:
        px = self._window.px
        self._buttons = ttk.Frame(parent)
        self._buttons.pack(anchor="w")
        self._test = ttk.Button(
            self._buttons, text="Test connection", command=self._start_test
        )
        self._test.pack(side="left")
        for text, command in (("Change key", self._change), ("Remove key", self._remove)):
            ttk.Button(self._buttons, text=text, command=command).pack(
                side="left", padx=(px(8), 0)
            )
        self._change_line = ttk.Frame(parent)
        ttk.Label(self._change_line, text="Paste the new key. It replaces the old one.").pack(
            anchor="w", pady=(0, px(5))
        )
        self._field(self._change_line, "Save key", self._stop_changing).pack(anchor="w")

    def _field(self, parent, text: str, cancel: Callable[[], None] | None = None) -> ttk.Frame:
        window, name, px = self._window, self._service.field, self._window.px
        line = ttk.Frame(parent)
        variable = window.key_variable(name)
        entry = ttk.Entry(line, textvariable=variable, width=30, font=window.body, show="•")
        entry.pack(side="left")
        entry.bind("<Return>", lambda _: self._add())
        add = ttk.Button(line, text=text, command=self._add)
        add.pack(side="left", padx=(px(8), 0))

        def refresh(*_) -> None:
            add.state(["!disabled" if variable.get().strip() else "disabled"])

        variable.trace_add("write", refresh)
        refresh()
        if cancel is not None:
            ttk.Button(line, text="Cancel", command=cancel).pack(side="left", padx=(px(8), 0))
            self._new_entry = entry
        return line

    # --- What it shows

    def refresh(self, about_with: str, warning: str = "") -> None:
        """about_with: what the key does now. warning: why it does nothing."""
        there = getattr(self._window.form, self._service.saved)
        if there:
            self._mark.configure(text="!" if warning else "✓", foreground=WARNING if warning else GOOD)
            self._title.configure(text=f"You have added {self._article} {self._service.name} key")
        else:
            self._mark.configure(text="○", foreground=DIM)
            self._title.configure(text=f"No {self._service.name} key added yet")
        self._about.configure(
            text=(warning or about_with) if there else self._service.why,
            style="Warning.TLabel" if there and warning else "Dim.TLabel",
        )
        shown, hidden = (self._with, self._without) if there else (self._without, self._with)
        hidden.grid_remove()
        shown.grid(row=2, column=0, sticky="we")
        if there and self._changing:
            self._change_line.pack(anchor="w", pady=(self._window.px(10), 0))
        else:
            self._change_line.pack_forget()

    @property
    def _article(self) -> str:
        return "an" if self._service.name[0] in "AEIOU" else "a"

    def _say(self, text: str, color: str = DIM) -> None:
        self._result.configure(text=text, foreground=color)
        if text:
            self._result.grid(row=3, column=0, sticky="w", pady=(self._window.px(10), 0))
        else:
            self._result.grid_remove()

    def saved_with_the_window(self) -> None:
        """The key was typed and saved with the Save button instead."""
        self._changing = False
        self._say("")

    # --- What the buttons do

    def _add(self) -> None:
        if not self._window.form[self._service.field]:
            return
        problem = self._window.save_key(self._service.field, self._service.remove)
        if problem:
            self._say(problem, WARNING)
            return
        self._changing = False
        self._window.refresh()
        self._start_test()

    def _change(self) -> None:
        self._changing = True
        self._say("")
        self._window.refresh()
        self._new_entry.focus_set()

    def _stop_changing(self) -> None:
        self._changing = False
        self._window.key_variable(self._service.field).set("")
        self._say("")
        self._window.refresh()

    def _remove(self) -> None:
        if not self._window.ask(
            f"Remove the {self._service.name} key?", self._service.after_removing, "Remove key"
        ):
            return
        form = self._window.form
        self._window.key_variable(self._service.field).set("")
        form[self._service.remove] = True
        problem = self._window.save_key(self._service.field, self._service.remove)
        form[self._service.remove] = False
        self._test_number += 1  # a test that is still running has nothing to say
        self._test.state(["!disabled"])
        self._changing = False
        self._say(problem or "", WARNING)
        self._window.refresh()

    def _start_test(self) -> None:
        self._test_number += 1
        number = self._test_number
        self._test.state(["disabled"])
        self._say("Checking the key...")

        def show(text: str) -> None:
            if number != self._test_number:
                return
            self._test.state(["!disabled"])
            good = all(line.endswith(cleanup.WORKING) for line in text.splitlines())
            self._say(("The key works.\n" if good else "") + text if "\n" in text or not good
                      else "The key works.", GOOD if good else WARNING)

        def work() -> None:
            text = self._service.test(None)  # the saved key
            self._window.post(lambda: show(text))

        threading.Thread(target=work, name="test connection", daemon=True).start()
