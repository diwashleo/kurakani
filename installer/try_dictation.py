"""Uses the running Mac app like a person: clicks, holds the hotkey, and speaks.

Only for GitHub Actions, see try_mac_app.sh. Takes over the mouse, keyboard and sound.
"""

import os
import platform
import subprocess
import sys
import time
import traceback
from pathlib import Path

import Quartz

OUT = Path(sys.argv[1])
LOG = OUT / "data/Logs/kurakani.log"
TYPED = OUT / "typed.txt"
SENTENCE = "The quick brown fox jumps over the lazy dog."
RIGHT_OPTION, A, S, W, DOWN, RETURN = 61, 0, 1, 13, 125, 36
CABLE = "BlackHole 2ch"  # what is played there can be recorded from it


def receiver() -> None:
    """Another app with a text box, which the dictated text should end up in."""
    import tkinter as tk

    root = tk.Tk()
    root.title("Another app")
    root.geometry("500x200+30+60")
    text = tk.Text(root)
    text.pack(fill="both", expand=True)
    keys = []
    root.bind_all("<KeyPress>", lambda event: keys.append(event.keysym), add=True)

    def save() -> None:
        TYPED.write_text(
            f"{text.get('1.0', 'end').strip()}\n{keys}", "utf-8"
        )
        root.after(200, save)

    root.lift()
    text.focus_force()
    save()
    root.mainloop()


def key(code: int, down: bool, command: bool = False) -> None:
    event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
    if command:
        Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def press(code: int, command: bool = False) -> None:
    key(code, True, command)
    time.sleep(0.05)
    key(code, False, command)
    time.sleep(0.2)


def click(x: float, y: float) -> None:
    for kind in (
        Quartz.kCGEventMouseMoved, Quartz.kCGEventLeftMouseDown, Quartz.kCGEventLeftMouseUp
    ):
        event = Quartz.CGEventCreateMouseEvent(None, kind, (x, y), Quartz.kCGMouseButtonLeft)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(0.1)
    time.sleep(0.5)


def windows() -> list[tuple[int, dict]]:
    """Layer and position of every window of Kurakani."""
    found = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionOnScreenOnly, Quartz.kCGNullWindowID
    )
    return [
        (int(window["kCGWindowLayer"]), dict(window["kCGWindowBounds"]))
        for window in found if window.get("kCGWindowOwnerName") == "Kurakani"
    ]


def menu_bar_icon() -> tuple[float, float]:
    """Its middle. Found like a screen reader does it."""
    import ApplicationServices as ax

    pid = int(subprocess.check_output(
        ["pgrep", "-f", "MacOS/Kurakani --data-dir"], text=True
    ).split()[0])

    def read(element, name: str):
        return ax.AXUIElementCopyAttributeValue(element, name, None)[1]

    bar = read(ax.AXUIElementCreateApplication(pid), "AXExtrasMenuBar")
    icon = read(bar, "AXChildren")[0]
    print("Menu bar icon:", read(icon, "AXDescription") or read(icon, "AXTitle"))
    corner = ax.AXValueGetValue(read(icon, "AXPosition"), ax.kAXValueCGPointType, None)[1]
    size = ax.AXValueGetValue(read(icon, "AXSize"), ax.kAXValueCGSizeType, None)[1]
    return corner.x + size.width / 2, corner.y + size.height / 2


def picture(name: str) -> None:
    subprocess.run(["screencapture", "-x", str(OUT / f"{name}.png")], check=False)


def log_text() -> str:
    return LOG.read_text("utf-8") if LOG.exists() else ""


def received() -> list[str]:
    """The text in the other app, and the keys that it has noticed."""
    return TYPED.read_text("utf-8").split("\n") if TYPED.exists() else ["", ""]


def wait_for(what: str, condition, seconds: float = 20) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            print(f"OK: {what}", flush=True)
            return True
        time.sleep(0.2)
    print(f"FAILED: {what}", flush=True)
    picture(f"failed-{what.replace(' ', '-')[:40]}")
    return False


def open_menu_item(number: int) -> None:
    """Count only the items that can be chosen."""
    click(*menu_bar_icon())
    picture("4-menu")
    for _ in range(number):
        press(DOWN)
    press(RETURN)


def window_with_width(width: int) -> dict | None:
    return next((box for layer, box in windows()
                 if layer == 0 and box["Width"] == width), None)


def settings_window() -> dict | None:
    return window_with_width(720)


def welcome_window() -> dict | None:
    return window_with_width(520)


def try_permissions() -> bool:
    """Click what a new user clicks. Started from the Finder, it has no permission yet."""
    good = wait_for("the welcome window is there", welcome_window)
    box = welcome_window()
    # The last one, because the question of macOS would cover the others.
    for name, y in (("input-monitoring", 223), ("accessibility", 268), ("restart", 318)):
        click(box["X"] + 411, box["Y"] + y)
        if name == "restart":
            good &= wait_for(
                "it has restarted", lambda: log_text().count("[MainThread] Log: ") == 2
            )
            good &= wait_for("the welcome window is back", welcome_window)
            time.sleep(2)
            box = welcome_window()
            click(box["X"] + 411, box["Y"] + 178)
            name = "microphone"
        time.sleep(6)
        picture(f"3-{name}")
        # What macOS has noted: 0 is off, 2 is on.
        subprocess.run([
            "sudo", "sqlite3", "-readonly",
            "/Library/Application Support/com.apple.TCC/TCC.db",
            "select service, client, auth_value from access where client like '%kurakani%'",
        ], check=False)
        if name == "input-monitoring":  # TEMPORARY
            print([line for line in log_text().splitlines() if "Asked" in line])
            shown = subprocess.run([
                "sudo", "log", "show", "--last", "20s", "--info", "--debug", "--style",
                "compact", "--predicate", 'subsystem == "com.apple.TCC"',
            ], capture_output=True, text=True).stdout.splitlines()
            lines = [
                l[:80] + " ... " + l[-420:] for l in shown
                if ("ListenEvent" in l and "preflight=yes" not in l and "SEND" not in l)
                or ("Handling access" in l and "diwashleo" in l) or "rompt" in l
            ]
            print("TCCLOG", len(shown), len(lines))
            print("\n".join("TCCLOG " + l for l in lines[-70:]), flush=True)
        if name == "microphone":
            on_macos_15 = platform.mac_ver()[0].startswith("15.")
            click(571, 335 if on_macos_15 else 354)  # Allow
            good &= wait_for(
                "the app notices the permission at once",
                lambda: "Permissions: Microphone on" in log_text(),
            )
            good &= wait_for("the microphone works", lambda: "Microphone: " in log_text())
            picture("3-microphone-allowed")
        subprocess.run(["pkill", "-x", "System Settings"], check=False)
        subprocess.run(["pkill", "universalAccessAuthWarn"], check=False)
        time.sleep(2)
    return good


def try_settings() -> bool:
    open_menu_item(2)
    if not wait_for("the settings open", settings_window):
        return False
    time.sleep(1.5)
    box = settings_window()
    for number, name in enumerate(("general", "transcription", "cleanup", "dictionary")):
        # Below the title bar and the name of the app, in the list on the left.
        click(box["X"] + 60, box["Y"] + 28 + 80 + 33 * number)
        picture(f"5-settings-{name}")
    # Turn the HUD off and on again, saving it with Command+S each time.
    good = True
    click(box["X"] + 60, box["Y"] + 28 + 80)
    for times in (1, 2):
        click(box["X"] + 316, box["Y"] + 251)
        press(S, command=True)
        good &= wait_for(
            "a setting was changed without a restart",
            lambda: log_text().count("Changed settings: hud_enabled") == times,
        )
    press(W, command=True)
    good &= wait_for("the settings close", lambda: settings_window() is None)
    return good


def try_dictation() -> bool:
    subprocess.run(["pbcopy"], input="before", text=True, check=True)
    command = [sys.executable, __file__, str(OUT), "--receiver"]
    other_app = subprocess.Popen(command)
    has_cable = CABLE in subprocess.check_output(["say", "-a", "?"], text=True)
    good = wait_for("the other app is there", TYPED.exists)
    time.sleep(3)
    try:
        key(RIGHT_OPTION, True)
        time.sleep(0.4)
        sound = subprocess.Popen(
            ["say", *(["-a", CABLE] if has_cable else []), SENTENCE]
        )
        number = 0
        while sound.poll() is None:
            time.sleep(1)
            number += 1
            picture(f"6-recording-{number}")
        time.sleep(0.4)
        key(RIGHT_OPTION, False)
        time.sleep(0.3)
        picture("7-processing")
        if has_cable:
            good &= wait_for("the text was pasted", lambda: received()[0] != "")
            good &= wait_for(
                "the words are right", lambda: "brown fox jumps" in received()[0], 3
            )
            time.sleep(1)
            restored = subprocess.check_output(["pbpaste"], text=True)
            good &= wait_for("the clipboard is back", lambda: restored == "before", 1)
        else:
            print("SKIPPED: no virtual audio cable, so nothing could be heard")
            time.sleep(5)
        picture("8-pasted")
        print("Received:", received())
        key(RIGHT_OPTION, True)
        time.sleep(0.4)
        press(A)
        key(RIGHT_OPTION, False)
        good &= wait_for("another key cancels", lambda: "ancel" in log_text(), 5)
        good &= wait_for(
            "the other key was not swallowed", lambda: "'a'" in received()[-1].lower()
            or "'aring'" in received()[-1], 5,
        )
    finally:
        other_app.terminate()
    return good


def main() -> int:
    if not os.environ.get("GITHUB_ACTIONS"):
        print("Only for GitHub Actions")
        return 1
    if "--receiver" in sys.argv:
        receiver()
        return 0
    good = wait_for("the app is ready", lambda: "Ready. Hold" in log_text(), 60)
    parts = (
        (try_permissions,) if "--permissions" in sys.argv else (try_settings, try_dictation)
    )
    for part in parts:
        try:
            good &= part()
        except Exception:
            traceback.print_exc()
            good = False
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
