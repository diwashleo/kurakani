"""The hotkey on macOS: a listen-only event tap on the main run loop.

Not pynput, because its listener reads the keyboard layout on a background thread,
which crashes on recent versions of macOS. Only key codes are used here.
"""

import logging

import Quartz

from . import permissions
from .hotkey_rules import HotkeyRules
from .keys_macos import MODIFIERS, NAMES, code_of, modifier_is_down
from .paste_macos import OWN_EVENT

log = logging.getLogger(__name__)

_DISABLED = (
    Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput
)


class HotkeyListener(HotkeyRules):
    """The callbacks run on the main thread. A key is its key code."""

    _tap = None
    _source = None

    def _set_hotkey(self, name: str) -> None:
        self._code = code_of(name)

    def _matches(self, key: int) -> bool:
        return key == self._code

    def _name(self, key: int) -> str | None:
        return NAMES.get(key)

    # Any thread. The run loop functions allow that.

    def start(self) -> None:
        """Does nothing while the permission is missing: see is_alive()."""
        self.stop()
        if not permissions.allowed_by_now("input_monitoring"):
            return
        kinds = (
            Quartz.kCGEventKeyDown, Quartz.kCGEventKeyUp, Quartz.kCGEventFlagsChanged
        )
        mask = 0
        for kind in kinds:
            mask |= Quartz.CGEventMaskBit(kind)
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGTailAppendEventTap,
            Quartz.kCGEventTapOptionListenOnly,  # so no key can ever be swallowed
            mask,
            self._on_event,
            None,
        )
        if tap is None:
            log.warning("macOS does not allow Kurakani to see the hotkey")
            return
        self._source = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
        self._tap = tap
        main = Quartz.CFRunLoopGetMain()
        Quartz.CFRunLoopAddSource(main, self._source, Quartz.kCFRunLoopCommonModes)
        Quartz.CGEventTapEnable(tap, True)
        Quartz.CFRunLoopWakeUp(main)
        log.info("Listening for the hotkey")

    def restart(self) -> None:
        self._up.set()
        self.start()

    def stop(self) -> None:
        tap, self._tap = self._tap, None
        source, self._source = self._source, None
        if tap is not None:
            Quartz.CGEventTapEnable(tap, False)
            Quartz.CFRunLoopRemoveSource(
                Quartz.CFRunLoopGetMain(), source, Quartz.kCFRunLoopCommonModes
            )
            Quartz.CFMachPortInvalidate(tap)

    def is_alive(self) -> bool:
        tap = self._tap
        return tap is not None and bool(Quartz.CGEventTapIsEnabled(tap))

    # Main thread.

    def _on_event(self, _proxy, kind, event, _info):
        try:
            if kind in _DISABLED:
                self._enable_again()
            else:
                self._handle(kind, event)
        except Exception:
            log.exception("Error while handling a key event")
        return event

    def _enable_again(self) -> None:
        tap = self._tap
        if tap is None:
            return
        log.warning("macOS turned the hotkey listener off. Turning it on again")
        Quartz.CGEventTapEnable(tap, True)
        # The release may have been missed in the meantime.
        if not self._up.is_set() and not Quartz.CGEventSourceKeyState(
            Quartz.kCGEventSourceStateCombinedSessionState, self._code
        ):
            self._handle_release(self._code, False)

    def _handle(self, kind: int, event) -> None:
        def field(number: int) -> int:
            return Quartz.CGEventGetIntegerValueField(event, number)

        code = field(Quartz.kCGKeyboardEventKeycode)
        if field(Quartz.kCGEventSourceUserData) == OWN_EVENT:
            return  # our own paste shortcut
        repeated = False
        if kind == Quartz.kCGEventFlagsChanged:
            # Caps Lock and fn have no entry. They count as a press each time.
            down = code not in MODIFIERS or modifier_is_down(
                code, Quartz.CGEventGetFlags(event)
            )
        else:
            down = kind == Quartz.kCGEventKeyDown
            repeated = bool(field(Quartz.kCGKeyboardEventAutorepeat))
        self.handle_key(code, down, repeated)

    def handle_key(self, code: int, down: bool, repeated: bool = False) -> None:
        if not down:
            self._handle_release(code, False)
            return
        if repeated and code != self._code and code != self._captured:
            return  # has been held since before the hotkey, or cancelled it already
        if self._matches(code) and not repeated and not self._up.is_set():
            # A real second press, so a release got lost, for example while a
            # password field had the keyboard for itself.
            self._up.set()
            if not self._cancelled:
                self._on_cancel()
        self._handle_press(code, False)
