"""Windows HUD: a Tk window that never takes focus and ignores the mouse."""

import contextlib
import ctypes
import logging
import math
import time
import tkinter as tk
import tkinter.font
from collections.abc import Callable
from ctypes import wintypes

from PIL import Image, ImageDraw, ImageTk

from . import hud_geometry as geo
from .hud import Animation, Frame, HudLink

log = logging.getLogger(__name__)

# Pixels of exactly this colour are invisible. Nothing drawn may use it. It is
# dark, so that it could not show up as a bright fringe.
TRANSPARENT = "#010203"

IDLE_POLL_MS = 15
FONT = "Segoe UI"
SUPERSAMPLE = 4  # the picture is drawn this much larger, then scaled down

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_APPWINDOW = 0x00040000
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000
GA_ROOT = 2
HWND_TOPMOST = -1
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_SHOWWINDOW = 0x0040
SWP_HIDEWINDOW = 0x0080
MONITOR_DEFAULTTOPRIMARY = 1
LSFW_LOCK, LSFW_UNLOCK = 1, 2
DPI_AWARE_PER_MONITOR_V2 = -4


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def _load_user32() -> ctypes.WinDLL:
    # A private instance, so these signatures do not affect other libraries.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    hwnd, uint, c_int = wintypes.HWND, wintypes.UINT, ctypes.c_int
    signatures = {
        "GetForegroundWindow": (hwnd, []),
        "SetForegroundWindow": (wintypes.BOOL, [hwnd]),
        "LockSetForegroundWindow": (wintypes.BOOL, [uint]),
        "GetAncestor": (hwnd, [hwnd, uint]),
        "GetWindowLongPtrW": (ctypes.c_ssize_t, [hwnd, c_int]),
        "SetWindowLongPtrW": (ctypes.c_ssize_t, [hwnd, c_int, ctypes.c_ssize_t]),
        "SetWindowPos": (
            wintypes.BOOL, [hwnd, hwnd, c_int, c_int, c_int, c_int, uint],
        ),
        "MonitorFromWindow": (wintypes.HMONITOR, [hwnd, wintypes.DWORD]),
        "MonitorFromPoint": (wintypes.HMONITOR, [wintypes.POINT, wintypes.DWORD]),
        "GetMonitorInfoW": (
            wintypes.BOOL, [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)],
        ),
    }
    for name, (result, arguments) in signatures.items():
        function = getattr(user32, name)
        function.restype, function.argtypes = result, arguments
    return user32


user32 = _load_user32()


def _set_dpi_aware() -> None:
    try:
        # Windows 10 1703 and later.
        set_context = user32.SetProcessDpiAwarenessContext
        set_context.argtypes = [ctypes.c_void_p]
        if set_context(DPI_AWARE_PER_MONITOR_V2):
            return
    except AttributeError:
        pass
    user32.SetProcessDPIAware()


def monitor_scale(monitor) -> float:
    dpi_x, dpi_y = wintypes.UINT(), wintypes.UINT()
    get_dpi = ctypes.WinDLL("shcore").GetDpiForMonitor
    get_dpi.argtypes = [
        wintypes.HMONITOR, ctypes.c_int,
        ctypes.POINTER(wintypes.UINT), ctypes.POINTER(wintypes.UINT),
    ]
    if get_dpi(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) != 0:
        return 1.0
    return dpi_x.value / 96


def work_area(monitor) -> wintypes.RECT:
    """The part of a screen that the taskbar does not cover."""
    info = MONITORINFO(cbSize=ctypes.sizeof(MONITORINFO))
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    return info.rcWork


@contextlib.contextmanager
def _keeping_foreground():
    """Stop Tk from activating itself.

    Tk always activates the first window a program creates, even a hidden one.
    """
    before = user32.GetForegroundWindow()
    locked = user32.LockSetForegroundWindow(LSFW_LOCK)
    try:
        yield
    finally:
        if locked:
            user32.LockSetForegroundWindow(LSFW_UNLOCK)
        if before and user32.GetForegroundWindow() != before:
            user32.SetForegroundWindow(before)


class WindowsHud:
    def __init__(self, link: HudLink):
        self._animation = Animation(link)
        self._visible = False
        self._session = 0
        self._layout = geo.COMPACT
        self._scale = 0.0  # set by _place()
        self._text_item: int | None = None
        self._text = ""
        self._opacity = 0.0
        self._error: Exception | None = None
        self._should_stop: Callable[[], bool] = lambda: False
        self._next_tick = 0.0

        _set_dpi_aware()
        with _keeping_foreground():
            # The one Tk root of the app. It stays hidden; windows are Toplevels.
            self.root = tk.Tk()
            try:
                self._create_window()
            except Exception:
                self.root.destroy()
                raise

    def _create_window(self) -> None:
        self.root.withdraw()
        self._window = tk.Toplevel(self.root, bg=TRANSPARENT)
        self._window.withdraw()
        self._window.overrideredirect(True)
        self._window.attributes(
            "-topmost", True, "-alpha", 0.0, "-transparentcolor", TRANSPARENT
        )
        self._canvas = tk.Canvas(
            self._window, bg=TRANSPARENT, highlightthickness=0, borderwidth=0
        )
        self._canvas.pack(fill="both", expand=True)
        self._window.update_idletasks()

        # winfo_id() is Tk's inner widget. Its root ancestor is the real window.
        self._hwnd = user32.GetAncestor(self._window.winfo_id(), GA_ROOT)
        self._apply_styles()

        # Tk only draws into windows it believes are mapped, so map it once while
        # fully transparent. After this it is shown and hidden behind Tk's back:
        # Tk's own deiconify() may raise and activate.
        self._place(self._layout)
        self._window.deiconify()
        self._window.update_idletasks()
        self._hwnd = user32.GetAncestor(self._window.winfo_id(), GA_ROOT)
        self._apply_styles()
        self._hide()

    def _apply_styles(self) -> None:
        style = user32.GetWindowLongPtrW(self._hwnd, GWL_EXSTYLE)
        style |= (
            WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED | WS_EX_TRANSPARENT
        )
        style &= ~WS_EX_APPWINDOW  # this one would force a taskbar button
        ctypes.set_last_error(0)
        if not user32.SetWindowLongPtrW(self._hwnd, GWL_EXSTYLE, style):
            if ctypes.get_last_error():
                raise ctypes.WinError(ctypes.get_last_error())
        user32.SetWindowPos(
            self._hwnd, None, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )

    # Main loop.

    def run(self, should_stop: Callable[[], bool]) -> None:
        self._should_stop = should_stop
        self._next_tick = time.perf_counter()
        self.root.after(0, self._tick)
        self.root.mainloop()
        if self._error is not None:
            raise self._error

    def close(self) -> None:
        with contextlib.suppress(tk.TclError):
            self.root.destroy()

    def _tick(self) -> None:
        # Tk swallows exceptions in callbacks, so pass them on to run().
        try:
            if self._should_stop():
                self.root.quit()
                return
            self._update()
            if self._visible:
                # Aim at fixed times, because Tk's timer is coarse and the
                # rounding would otherwise add up to a lower frame rate.
                now = time.perf_counter()
                self._next_tick = max(self._next_tick + 1 / geo.FPS, now)
                delay = int((self._next_tick - now) * 1000)
            else:
                self._next_tick = time.perf_counter()
                delay = IDLE_POLL_MS
            self.root.after(max(1, delay), self._tick)
        except Exception as exc:
            self._error = exc
            self.root.quit()

    def _update(self) -> None:
        frame = self._animation.frame(time.perf_counter())
        if frame is None:
            if self._visible:
                self._hide()
        elif frame.session != self._session:
            self._session = frame.session
            self._show(frame)
        else:
            self._draw(frame)
            self._set_opacity(frame.opacity)

    # Window.

    def _place(self, layout: geo.Layout) -> None:
        """Bottom centre of the screen that holds the active window."""
        monitor = user32.MonitorFromWindow(
            user32.GetForegroundWindow(), MONITOR_DEFAULTTOPRIMARY
        )
        work = work_area(monitor)
        scale = monitor_scale(monitor)
        if (scale, layout) != (self._scale, self._layout):
            self._scale, self._layout = scale, layout
            self._prepare_canvas()
        width, height = self._size()
        x = (work.left + work.right - width) // 2
        y = work.bottom - height - round(geo.SCREEN_MARGIN * self._scale)
        user32.SetWindowPos(
            self._hwnd, None, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE
        )
        # Tell Tk as well, or it would go back to the size it remembers.
        self._window.geometry(f"{width}x{height}+{x}+{y}")

    def _size(self) -> tuple[int, int]:
        return (
            round(self._layout.width * self._scale),
            round(self._layout.height * self._scale),
        )

    def _show(self, frame: Frame) -> None:
        before = user32.GetForegroundWindow()
        self._place(frame.layout)
        if not self._visible:
            # Stay transparent until drawn, or the previous picture flashes up.
            self._set_opacity(0.0)
            user32.SetWindowPos(
                self._hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
            )
            self._visible = True
        self._draw(frame)
        self._window.update_idletasks()
        self._set_opacity(frame.opacity)
        after = user32.GetForegroundWindow()

        log.info(
            "HUD shown. Foreground window before %#x, after %#x",
            before or 0, after or 0,
        )
        if before != after:
            log.warning(
                "The foreground window CHANGED while the HUD was shown%s. "
                "The text may be pasted into the wrong place",
                " and the HUD took the focus" if after == self._hwnd else "",
            )

    def _hide(self) -> None:
        self._set_opacity(0.0)
        user32.SetWindowPos(
            self._hwnd, None, 0, 0, 0, 0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_HIDEWINDOW,
        )
        self._visible = False

    def _set_opacity(self, opacity: float) -> None:
        if opacity != self._opacity:
            self._opacity = opacity
            self._window.attributes("-alpha", opacity)

    # Drawing.

    def _prepare_canvas(self) -> None:
        """Create the panel, picture and text for the current size and scale."""
        self._canvas.delete("all")
        self._draw_panel()

        # The picture is an opaque rectangle, so it must stay inside the rounded
        # corners. With its sides here, this is how far down the corner starts.
        radius = self._layout.corner_radius
        side = geo.first_bar(self._layout) - geo.BAR_WIDTH / 2 - 1
        top = radius - math.sqrt(radius**2 - max(0, radius - side) ** 2)
        s = self._scale
        self._left, self._top = math.ceil(side * s), math.ceil(top * s) + 1
        width, height = self._size()
        size = (width - 2 * self._left, height - 2 * self._top)
        # Keep this reference: Tk does not, and the picture would vanish.
        self._photo = ImageTk.PhotoImage("RGB", size, master=self.root)
        self._canvas.create_image(
            self._left, self._top, image=self._photo, anchor="nw"
        )

        self._text_item = None
        if self._layout.shows_text:
            # A negative size means pixels.
            self._font = tkinter.font.Font(
                self.root, family=FONT, size=-round(geo.TEXT_SIZE * s)
            )
            self._text = ""
            self._text_item = self._canvas.create_text(
                geo.TEXT_MARGIN * s, geo.TEXT_MIDDLE * s,
                anchor="w", font=self._font, fill="#%02x%02x%02x" % geo.TEXT,
            )

    def _draw_panel(self) -> None:
        # Not antialiased, on purpose. That is what keeps the corners free of a
        # halo: every pixel is either panel or fully transparent. Drawn row by
        # row, because Tk's own curves are visibly off at this size.
        width, height = self._size()
        radius = min(self._layout.corner_radius * self._scale, height / 2)
        colour = "#%02x%02x%02x" % geo.BACKGROUND
        for y in range(height):
            into_corner = max(0.0, radius - (min(y, height - 1 - y) + 0.5))
            inset = round(radius - math.sqrt(radius**2 - into_corner**2))
            self._canvas.create_rectangle(
                inset, y, width - inset, y + 1, fill=colour, width=0
            )

    def _draw(self, frame: Frame) -> None:
        width, height = self._photo.width(), self._photo.height()
        large = Image.new(
            "RGB", (width * SUPERSAMPLE, height * SUPERSAMPLE), geo.BACKGROUND
        )
        draw = ImageDraw.Draw(large)
        for bar in frame.bars:
            # Round sizes, not edges, so that all bars come out equally wide.
            factor = self._scale * SUPERSAMPLE
            bar_width = round(bar.width * factor)
            bar_height = max(bar_width, round((bar.bottom - bar.top) * factor))
            x = round(bar.x * factor - self._left * SUPERSAMPLE - bar_width / 2)
            middle = (bar.top + bar.bottom) / 2
            y = round(middle * factor - self._top * SUPERSAMPLE - bar_height / 2)
            draw.rounded_rectangle(
                # Pillow includes the last pixel.
                (x, y, x + bar_width - 1, y + bar_height - 1),
                radius=bar_width / 2,
                fill=bar.colour,
            )
        # Not Lanczos: it darkens the background next to bright edges, which
        # could produce the transparent colour and punch holes in the panel.
        self._photo.paste(large.resize((width, height), Image.Resampling.HAMMING))

        if self._text_item is not None and frame.text != self._text:
            self._text = frame.text
            shown = geo.fit_text(
                frame.text, lambda s: self._font.measure(s) / self._scale, self._layout
            )
            self._canvas.itemconfigure(self._text_item, text=shown)
