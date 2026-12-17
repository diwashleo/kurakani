"""macOS HUD: a non-activating NSPanel.

Its run() is the only event loop of the app. The hotkey and the menu bar icon need it
too, so it keeps running even if the HUD itself cannot be drawn.
"""

import logging
import time
from collections.abc import Callable

import objc
import Quartz
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSColor,
    NSEvent,
    NSEventTypeApplicationDefined,
    NSFont,
    NSFontAttributeName,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSPanel,
    NSScreen,
    NSStatusWindowLevel,
    NSView,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowStyleMaskBorderless,
    NSWindowStyleMaskNonactivatingPanel,
    NSWorkspace,
)
from Foundation import (
    NSMakePoint,
    NSMakeRect,
    NSObject,
    NSPointInRect,
    NSRunLoop,
    NSRunLoopCommonModes,
    NSString,
    NSTimer,
)

from . import hud_geometry as geo
from .hud import Animation, Frame, HudLink

log = logging.getLogger(__name__)


def _colour(rgb: tuple[int, int, int]):
    red, green, blue = (c / 255 for c in rgb)
    return NSColor.colorWithSRGBRed_green_blue_alpha_(red, green, blue, 1.0)


def _active_screen():
    """The screen with the front window of the app that is in use."""
    screens = NSScreen.screens()
    app = NSWorkspace.sharedWorkspace().frontmostApplication()
    if len(screens) > 1 and app is not None:
        windows = Quartz.CGWindowListCopyWindowInfo(
            Quartz.kCGWindowListOptionOnScreenOnly
            | Quartz.kCGWindowListExcludeDesktopElements,
            Quartz.kCGNullWindowID,
        )
        for window in windows or ():  # from front to back
            if (
                window[Quartz.kCGWindowOwnerPID] == app.processIdentifier()
                and window[Quartz.kCGWindowLayer] == 0
            ):
                box = window[Quartz.kCGWindowBounds]
                # Windows count from the top of the first screen, screens from its bottom.
                middle = NSMakePoint(
                    box["X"] + box["Width"] / 2,
                    screens[0].frame().size.height - box["Y"] - box["Height"] / 2,
                )
                for screen in screens:
                    if NSPointInRect(middle, screen.frame()):
                        return screen
                break
    return NSScreen.mainScreen() or screens[0]


class KurakaniPanel(NSPanel):
    def canBecomeKeyWindow(self):
        return False

    def canBecomeMainWindow(self):
        return False


class KurakaniView(NSView):
    def initWithFrame_(self, rect):
        self = objc.super(KurakaniView, self).initWithFrame_(rect)
        if self is not None:
            self.picture = None
            self.on_error = None
        return self

    def isFlipped(self):
        return True  # y points down, as in hud_geometry

    def isOpaque(self):
        return False

    def drawRect_(self, _dirty):
        if self.picture is None:
            return
        try:
            self._draw(self.picture)
        except Exception as exc:
            self.on_error(exc)

    @objc.python_method
    def _draw(self, frame: Frame) -> None:
        NSGraphicsContext.currentContext().setShouldAntialias_(True)

        _colour(geo.BACKGROUND).setFill()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
            NSMakeRect(0, 0, frame.layout.width, frame.layout.height),
            frame.layout.corner_radius, frame.layout.corner_radius,
        ).fill()

        for bar in frame.bars:
            _colour(bar.colour).setFill()
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(
                    bar.x - bar.width / 2, bar.top, bar.width, bar.bottom - bar.top
                ),
                bar.width / 2, bar.width / 2,
            ).fill()

        if frame.layout.shows_text and frame.text:
            self._draw_text(frame)

    @objc.python_method
    def _draw_text(self, frame: Frame) -> None:
        attributes = {
            NSFontAttributeName: NSFont.systemFontOfSize_(geo.TEXT_SIZE),
            NSForegroundColorAttributeName: _colour(geo.TEXT),
        }

        def size(text: str):
            return NSString.stringWithString_(text).sizeWithAttributes_(attributes)

        shown = geo.fit_text(frame.text, lambda text: size(text).width, frame.layout)
        NSString.stringWithString_(shown).drawAtPoint_withAttributes_(
            NSMakePoint(geo.TEXT_MARGIN, geo.TEXT_MIDDLE - size(shown).height / 2),
            attributes,
        )


class KurakaniTicker(NSObject):
    """Receives the NSTimer and forwards it to a Python function."""

    def tick_(self, _timer):
        self.on_tick()


class MacHud:
    def __init__(self, link: HudLink):
        self._animation = Animation(link)
        self._visible = False
        self._session = 0
        self._link = link
        self._broken = False
        self._should_stop: Callable[[], bool] = lambda: False
        self._timer = None

        self._app = NSApplication.sharedApplication()
        # No Dock icon, and never the active app.
        self._app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)

        size = NSMakeRect(0, 0, geo.COMPACT.width, geo.COMPACT.height)
        self._panel = (
            KurakaniPanel.alloc().initWithContentRect_styleMask_backing_defer_(
                size,
                NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
                NSBackingStoreBuffered,
                False,
            )
        )
        self._panel.setLevel_(NSStatusWindowLevel)
        self._panel.setIgnoresMouseEvents_(True)
        self._panel.setOpaque_(False)
        self._panel.setBackgroundColor_(NSColor.clearColor())
        self._panel.setHasShadow_(False)
        self._panel.setHidesOnDeactivate_(False)  # a panel would hide by default
        self._panel.setReleasedWhenClosed_(False)
        self._panel.setCollectionBehavior_(
            NSWindowCollectionBehaviorCanJoinAllSpaces
            | NSWindowCollectionBehaviorFullScreenAuxiliary
        )
        self._view = KurakaniView.alloc().initWithFrame_(size)
        self._view.on_error = self._fail
        self._panel.setContentView_(self._view)

    # Main loop.

    def run(self, should_stop: Callable[[], bool]) -> None:
        self._should_stop = should_stop
        ticker = KurakaniTicker.alloc().init()
        ticker.on_tick = self._tick
        self._timer = (
            NSTimer.timerWithTimeInterval_target_selector_userInfo_repeats_(
                1 / geo.FPS, ticker, "tick:", None, True
            )
        )
        NSRunLoop.mainRunLoop().addTimer_forMode_(self._timer, NSRunLoopCommonModes)
        self._app.run()

    def close(self) -> None:
        if self._timer is not None:
            self._timer.invalidate()
            self._timer = None
        self._panel.orderOut_(None)

    def _fail(self, error: Exception) -> None:
        if not self._broken:
            log.error("The HUD failed. Dictation works without it", exc_info=error)
        self._broken = True
        self._panel.orderOut_(None)

    def _quit(self) -> None:
        self._app.stop_(None)
        # stop_() only takes effect after an event, and a timer is not one.
        event = NSEvent.otherEventWithType_location_modifierFlags_timestamp_windowNumber_context_subtype_data1_data2_(  # noqa: E501
            NSEventTypeApplicationDefined, NSMakePoint(0, 0), 0, 0, 0, None, 0, 0, 0
        )
        self._app.postEvent_atStart_(event, True)

    def _tick(self) -> None:
        try:
            if self._should_stop():
                self._quit()
            elif self._broken:
                self._link.run_actions()
            else:
                self._update()
        except Exception as exc:
            self._fail(exc)

    def _update(self) -> None:
        frame = self._animation.frame(time.perf_counter())
        if frame is None:
            if self._visible:
                self._panel.orderOut_(None)
                self._visible = False
            return

        self._view.picture = frame
        self._view.setNeedsDisplay_(True)
        self._panel.setAlphaValue_(frame.opacity)
        if frame.session != self._session:
            self._session = frame.session
            self._place(frame.layout)
            # Shows the panel without activating the app.
            self._panel.orderFrontRegardless()
            self._visible = True

    def _place(self, layout: geo.Layout) -> None:
        """Bottom centre of the screen that holds the active window."""
        area = _active_screen().visibleFrame()  # excludes the Dock
        # Resizes the content view too. Does not activate anything.
        self._panel.setFrame_display_(
            NSMakeRect(
                area.origin.x + (area.size.width - layout.width) / 2,
                area.origin.y + geo.SCREEN_MARGIN,
                layout.width,
                layout.height,
            ),
            True,
        )
