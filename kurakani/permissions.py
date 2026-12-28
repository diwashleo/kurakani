"""The permissions that macOS asks for. Windows needs none, so there all are given.
Linux has two of them: only some users may read the keyboards and press keys.

macOS tells a running app about some changes only after a restart. A new process
of the same app sees them at once, so that is how such a change is noticed.
"""

import functools
import logging
import subprocess
import sys
import threading
from collections.abc import Callable

log = logging.getLogger(__name__)

IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform == "linux"
NAMES = ("microphone", "input_monitoring", "accessibility")
# The title is what macOS calls it. The anchor names the page in System Settings.
TITLES = {
    "microphone": "Microphone",
    "input_monitoring": "Input Monitoring",
    "accessibility": "Accessibility",
}
REASONS = {
    "microphone": "To hear you while you hold the hotkey.",
    "input_monitoring": "To notice the hotkey in every app.",
    "accessibility": "To paste the text where your cursor is.",
}
_ANCHORS = {
    "microphone": "Privacy_Microphone",
    "input_monitoring": "Privacy_ListenEvent",
    "accessibility": "Privacy_Accessibility",
}
_PROBLEMS = {
    "microphone": "Kurakani may not use the microphone",
    "input_monitoring": "Kurakani may not notice the hotkey",
    "accessibility": "Kurakani may not paste text",
}
_LINUX_GROUP = "sudo usermod -aG input $USER"
_LINUX_RULE = (
    """echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' """
    "| sudo tee /etc/udev/rules.d/70-kurakani.rules"
)
LINUX_COMMANDS = f"{_LINUX_GROUP}\n{_LINUX_RULE}"  # for both permissions
_LINUX_SOLUTIONS = {
    "input_monitoring": (
        "To allow it, run this in a terminal, then restart the computer:\n"
        f"{_LINUX_GROUP}\nEvery program you start can then see what you type."
    ),
    "accessibility": (
        "To allow it, run these in a terminal, then restart the computer:\n"
        f"{LINUX_COMMANDS}\n"
        "Every program you start can then see what you type, and press keys."
    ),
}
CHECK_SECONDS = 1.5
CHECK_TIMEOUT = 20

ON, OFF, RESTART = "on", "off", "restart"

_seen_by_new_process: dict[str, bool] = {}


def allowed(name: str) -> bool:
    """Whether the system allows it to this process."""
    if IS_LINUX and name in _LINUX_SOLUTIONS:
        from . import keyboards_linux

        if name == "input_monitoring":
            return keyboards_linux.may_read_keyboards()
        return keyboards_linux.may_press_keys()
    if not IS_MAC:
        return True
    if name == "microphone":
        return _microphone_status() == 3  # authorized
    import Quartz

    if name == "input_monitoring":
        return bool(Quartz.CGPreflightListenEventAccess())
    # Not AXIsProcessTrusted(), because that already adds the app to the list for
    # Accessibility. After that, macOS no longer asks about Input Monitoring.
    return bool(Quartz.CGPreflightPostEventAccess())


def allowed_by_now(name: str) -> bool:
    """Like allowed(), but also counts what only a new process can see."""
    return allowed(name) or _seen_by_new_process.get(name, False)


def problem(name: str) -> str | None:
    """What to tell the user if it is missing."""
    if allowed(name):
        return None
    if IS_LINUX:
        return f"{_PROBLEMS[name]}. {_LINUX_SOLUTIONS[name]}"
    if _seen_by_new_process.get(name):
        return f"{_PROBLEMS[name]} until you restart it."
    return (
        f"{_PROBLEMS[name]}. Turn it on in System Settings > Privacy & Security > "
        f"{TITLES[name]}."
    )


def ask(name: str) -> None:
    """Have macOS list the app on the right page, and open that page."""
    if name == "microphone" and _microphone_status() == 0:  # not decided yet
        # macOS asks the user itself. Before that, the page does not list the app.
        request_microphone(lambda granted: None if granted else _open_page(name))
        return
    import Quartz

    if name == "input_monitoring" and not allowed(name):
        Quartz.CGRequestListenEventAccess()
    elif name == "accessibility" and not allowed(name):
        from ApplicationServices import (
            AXIsProcessTrustedWithOptions,
            kAXTrustedCheckOptionPrompt,
        )

        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
    _open_page(name)


def _open_page(name: str) -> None:
    subprocess.Popen([
        "open", f"x-apple.systempreferences:com.apple.preference.security?{_ANCHORS[name]}"
    ])


_AUDIO = "soun"  # AVMediaTypeAudio


@functools.cache
def _capture_device():
    """AVCaptureDevice. Just for this, the AVFoundation package would be too much."""
    import objc

    objc.loadBundle(
        "AVFoundation", {}, "/System/Library/Frameworks/AVFoundation.framework"
    )
    objc.registerMetaDataForSelector(
        b"AVCaptureDevice", b"requestAccessForMediaType:completionHandler:",
        {"arguments": {3: {"callable": {
            "retval": {"type": b"v"},
            "arguments": {0: {"type": b"^v"}, 1: {"type": b"Z"}},
        }}}},
    )
    return objc.lookUpClass("AVCaptureDevice")


def _microphone_status() -> int:
    return _capture_device().authorizationStatusForMediaType_(_AUDIO)


def request_microphone(callback: Callable[[bool], None]) -> None:
    """Calls back on another thread, at once if the user has decided before."""
    _capture_device().requestAccessForMediaType_completionHandler_(_AUDIO, callback)


def _ask_new_process() -> dict[str, bool]:
    from .desktop import helper_command

    answer = subprocess.run(
        helper_command("permissions"), capture_output=True, text=True,
        timeout=CHECK_TIMEOUT, check=True,
    ).stdout.split()
    return {name: f"{name}=1" in answer for name in NAMES}


class Watcher:
    """Follows the permissions while the app runs, on a thread of its own."""

    def __init__(
        self,
        hotkey_works: Callable[[], bool],
        on_change: Callable[[], None],
        on_missing: Callable[[], None],
        is_watched: Callable[[], bool],  # whether a window shows the state
    ):
        self._hotkey_works = hotkey_works
        self._on_change = on_change
        self._on_missing = on_missing
        self._is_watched = is_watched
        self._states = dict.fromkeys(NAMES, OFF)
        self._look()

    def states(self) -> dict[str, str]:
        return dict(self._states)

    def all_given(self) -> bool:
        return all(state == ON for state in self._states.values())

    def start(self) -> None:
        threading.Thread(target=self._work, name="permissions", daemon=True).start()

    def _look(self) -> None:
        states = {}
        for name in NAMES:
            if allowed(name) or (name == "input_monitoring" and self._hotkey_works()):
                states[name] = ON
            else:
                states[name] = RESTART if _seen_by_new_process.get(name) else OFF
        self._states = states

    def _work(self) -> None:
        pause = threading.Event()
        while not pause.wait(CHECK_SECONDS):
            try:
                self.check()
            except Exception:
                log.exception("Could not check the permissions")

    def check(self) -> None:
        before = self._states
        if OFF in before.values() and self._is_watched():
            _seen_by_new_process.update(_ask_new_process())
        self._look()
        now = self._states
        if now == before:
            return
        log.info("Permissions: %s", describe(now))
        self._on_change()
        if any(before[name] == ON != now[name] for name in NAMES):
            self._on_missing()


def describe(states: dict[str, str]) -> str:
    return ", ".join(f"{TITLES[name]} {state}" for name, state in states.items())


def main() -> None:
    """What _ask_new_process() starts."""
    print(*(f"{name}={int(allowed(name))}" for name in NAMES), flush=True)


if __name__ == "__main__":
    main()
