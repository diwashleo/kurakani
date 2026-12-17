"""Uses the running Mac app like a person: clicks, holds the hotkey, and speaks.

Only for GitHub Actions, see try_mac_app.sh. Takes over the mouse, keyboard and sound.
"""

import os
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
RIGHT_OPTION, A, DOWN, RETURN = 61, 0, 125, 36


def receiver() -> None:
    """Another app with a text box, which the dictated text should end up in."""
    import tkinter as tk

    root = tk.Tk()
    root.title("Another app")
    root.geometry("500x200+30+60")
    text = tk.Text(root)
    text.pack(fill="both", expand=True)

    def save() -> None:
        TYPED.write_text(
            f"{text.get('1.0', 'end').strip()}\nfocus={root.focus_displayof()}", "utf-8"
        )
        root.after(200, save)

    root.lift()
    text.focus_force()
    save()
    root.mainloop()


def key(code: int, down: bool) -> None:
    event = Quartz.CGEventCreateKeyboardEvent(None, code, down)
    Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)


def press(code: int) -> None:
    key(code, True)
    time.sleep(0.05)
    key(code, False)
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


def typed() -> str:
    return TYPED.read_text("utf-8").splitlines()[0] if TYPED.exists() else ""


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


def settings_window() -> dict | None:
    return next((box for layer, box in windows()
                 if layer == 0 and box["Width"] == 720), None)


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
    # Make a change, and save it with the keyboard: turn the HUD off and on again.
    subprocess.run(["pkill", "-f", "--", "--run settings_process"], check=False)
    return True


def try_dictation() -> bool:
    command = [sys.executable, __file__, str(OUT), "--receiver"]
    other_app = subprocess.Popen(command)
    speech = OUT / "speech.aiff"
    subprocess.run(["say", "-o", str(speech), SENTENCE], check=True)
    good = wait_for("the other app is there", TYPED.exists)
    time.sleep(3)
    try:
        key(RIGHT_OPTION, True)
        time.sleep(0.4)
        sound = subprocess.Popen(["afplay", str(speech)])
        time.sleep(1.5)
        picture("6-recording")
        sound.wait()
        time.sleep(0.4)
        key(RIGHT_OPTION, False)
        time.sleep(0.3)
        picture("7-processing")
        time.sleep(6)
        picture("8-pasted")
        print("Typed:", typed())
        print("Focus:", TYPED.read_text("utf-8").splitlines()[-1])

        before = typed()
        key(RIGHT_OPTION, True)
        time.sleep(0.4)
        press(A)
        key(RIGHT_OPTION, False)
        good &= wait_for("another key cancels", lambda: "ancel" in log_text(), 5)
        good &= wait_for(
            "the other key was not swallowed", lambda: len(typed()) > len(before), 5
        )
    finally:
        other_app.terminate()
        speech.unlink()
    return good


def main() -> int:
    if not os.environ.get("GITHUB_ACTIONS"):
        print("Only for GitHub Actions")
        return 1
    if "--receiver" in sys.argv:
        receiver()
        return 0
    good = wait_for("the app is ready", lambda: "Ready. Hold" in log_text(), 60)
    for part in (try_settings, try_dictation):
        try:
            good &= part()
        except Exception:
            traceback.print_exc()
            good = False
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
