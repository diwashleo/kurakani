"""What the settings and the welcome window have in common: looks and placement."""

import sys
import tkinter as tk
import tkinter.font
from tkinter import ttk
from typing import NamedTuple

from PIL import ImageTk

from .tray import Look, draw_icon

# None: what the desktop uses.
FONT = {"win32": "Segoe UI", "darwin": ".AppleSystemUIFont"}.get(sys.platform)
BACKGROUND, SIDEBAR, LINE = "#ffffff", "#f3f3f5", "#e2e2e6"
TEXT, DIM, WARNING = "#1b1b1f", "#6b6b73", "#b3261e"


class Fonts(NamedTuple):
    body: tkinter.font.Font
    small: tkinter.font.Font
    bold: tkinter.font.Font
    title: tkinter.font.Font


# Tk forgets a font when its last reference goes, even if a style still uses it.
_fonts: dict[tuple[tk.Misc, float], Fonts] = {}


def place(window: tk.Toplevel, title: str, width: int, height: int) -> float:
    """Centre it on the screen with the mouse. Returns the scale of that screen."""
    x, y = window.winfo_pointerxy()
    if sys.platform == "win32":
        from ctypes import wintypes

        from . import hud_windows as win

        monitor = win.user32.MonitorFromPoint(
            wintypes.POINT(x, y), win.MONITOR_DEFAULTTOPRIMARY
        )
        area, scale = win.work_area(monitor), win.monitor_scale(monitor)
        left, top, right, bottom = area.left, area.top, area.right, area.bottom
    else:
        scale, left, top = 1.0, 0, 0
        if sys.platform == "linux":
            scale = min(max(window.winfo_fpixels("1i") / 96, 1.0), 3.0)
            window.attributes("-type", "dialog")  # or tiling desktops would stretch it
        right, bottom = window.winfo_screenwidth(), window.winfo_screenheight()
    width = min(round(width * scale), right - left)
    height = min(round(height * scale), bottom - top - round(40 * scale))
    x, y = (left + right - width) // 2, max(top, (top + bottom - height) // 2)
    window.geometry(f"{width}x{height}+{x}+{y}")
    window.minsize(width, height)
    window.title(title)
    if sys.platform == "darwin":
        window.icon = None  # windows have none there
        return scale
    # Keep this reference: Tk does not, and the icon would vanish.
    window.icon = ImageTk.PhotoImage(
        draw_icon(Look.IDLE, round(32 * scale)), master=window
    )
    window.iconphoto(False, window.icon)
    return scale


def set_up_styles(window: tk.Toplevel, scale: float) -> Fonts:
    def px(length: float) -> int:
        return round(length * scale)

    root = window.master
    fonts = _fonts.get((root, scale))
    if fonts is None:
        family = FONT or tkinter.font.nametofont("TkDefaultFont", root).actual("family")
        # A negative size means pixels.
        fonts = _fonts[root, scale] = Fonts(*(
            tkinter.font.Font(root, family=family, size=-px(size), weight=weight)
            for size, weight in (
                (13, "normal"), (12, "normal"), (13, "bold"), (21, "bold")
            )
        ))
    window.option_add("*TCombobox*Listbox.font", fonts.body)

    style = ttk.Style(window)
    if sys.platform == "linux":
        style.theme_use("clam")  # the others look decades old
        style.map("TCheckbutton", background=[("disabled", BACKGROUND)])
        style.map(
            "TCombobox", fieldbackground=[("readonly", BACKGROUND)],
            selectbackground=[("readonly", BACKGROUND)],
            selectforeground=[("readonly", TEXT)],
        )
    style.configure(".", font=fonts.body, background=BACKGROUND, foreground=TEXT)
    style.configure("Dim.TLabel", font=fonts.small, foreground=DIM)
    style.configure("Warning.TLabel", font=fonts.small, foreground=WARNING)
    style.configure("Title.TLabel", font=fonts.title)
    style.configure("Bold.TLabel", font=fonts.bold)
    style.configure("TButton", padding=(px(10), px(4)))
    style.configure("TCombobox", padding=px(3))
    style.configure("TEntry", padding=px(3))
    style.configure(
        "Treeview", font=fonts.body, rowheight=px(28), fieldbackground=BACKGROUND
    )
    style.configure("Treeview.Heading", font=fonts.bold, padding=px(5))
    return fonts


def bring_to_front(window: tk.Toplevel) -> None:
    if window.state() == "iconic":
        window.deiconify()
    window.lift()
    if sys.platform == "darwin":
        from AppKit import NSApplication

        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    # Windows may refuse to raise it otherwise.
    window.attributes("-topmost", True)
    window.after(
        50, lambda: window.winfo_exists() and window.attributes("-topmost", False)
    )
    target = window.grab_current()
    (target or window).focus_force()
