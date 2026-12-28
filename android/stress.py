#!/usr/bin/env python3
"""Uses Kurakani on an emulator until something breaks, from outside, so that Android treats it
like any app of a user. The voice and ElevenLabs are pretended, and nothing leaves the computer.

Fails if the app dies or freezes, if its accessibility service is disconnected, or if its
memory keeps growing. Used by .github/workflows/stress.yml.

    python3 android/stress.py NAME APP TEST_APP [part ...]
"""
import http.server
import json
import pathlib
import random
import re
import statistics
import subprocess
import sys
import threading
import time

APP = "io.github.diwashleo.kurakani"
HOST = f"{APP}.test/{APP}.HostActivity"
SERVICE = f"{APP}/{APP}.bubble.KurakaniService"
PORT = 8099
FIELDS = ["message", "middle", "selected", "bold"]
OUT = pathlib.Path("results")
KEYBOARD_TIMES, DICTATIONS = 300, 100

chance = random.Random(7)
report = []  # (part, passed, what happened)


def adb(*command, check=True, timeout=60):
    done = subprocess.run(["adb", *command], capture_output=True, text=True, errors="replace", timeout=timeout)
    if check and done.returncode:
        raise RuntimeError(f"adb {' '.join(command)}: {done.stdout}{done.stderr}")
    return done.stdout


def shell(command, **more):
    return adb("shell", command, **more)


class ElevenLabs(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    asked, fail, slow = 0, False, 0.0

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ElevenLabs.asked += 1
        time.sleep(ElevenLabs.slow)
        body = b"{}" if ElevenLabs.fail else json.dumps({"text": "नमस्ते मिटिङ"}).encode()
        self.send_response(500 if ElevenLabs.fail else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def wait(what, seconds, look):
    end = time.monotonic() + seconds
    while True:
        found = look()
        if found:
            return found
        if time.monotonic() > end:
            raise TimeoutError(what)
        time.sleep(0.08)


def pid():
    return shell(f"pidof {APP}", check=False).strip()


def connected():
    """Whether Android has the service bound now, whatever the switch says."""
    text = shell("dumpsys accessibility")
    bound = re.search(r"Bound services:\s*\{(.*?)\}\s*\n\s*(?:Enabled|Binding)", text, re.S)
    return bool(bound and "Kurakani" in bound[1])


def bubble():
    """(x, y, wide): the middle of the bubble, and whether it is busy. None if it is not there."""
    text = shell("dumpsys window windows")
    for window in re.split(r"\n\s*Window #\d+ ", text)[1:]:
        if not re.match(r"Window\{\S+ u0 Kurakani\}", window):
            continue
        if not re.search(r"isOnScreen=true|mHasSurface=true", window):
            continue
        frame = re.search(r"\bframe=\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]", window)
        if not frame:
            continue
        left, top, right, bottom = map(int, frame.groups())
        wide, high = right - left, bottom - top
        if high and (wide == high or 3 < wide / high < 3.4):
            return (left + right) // 2, (top + bottom) // 2, wide != high
    return None


def still():
    """The bubble, once it is drawn and has stopped moving."""
    def look():
        first = bubble()
        time.sleep(0.4)
        return first if first and first == bubble() else None

    return wait("the bubble", 15, look)


def host(extras):
    shell(f"am start -n {HOST} -f 0x30000000 {extras}")


def mark(tag):
    """How often the other app has written this to the log."""
    return shell(f"logcat -d -s Host:I | grep -c '{tag}'", check=False).strip() or "0"


def pretend(what, extras=""):
    ident = str(time.monotonic_ns())
    shell(f"am broadcast -n {APP}/.Pretend --es do {what} --es id {ident} {extras}")
    wait(f"the app to {what}", 20, lambda: ident in shell("logcat -d -s Pretend:I"))


def settle():
    """Waits until the new phone has done what it does after its first start."""
    end = time.monotonic() + 240
    while time.monotonic() < end:
        load = float(shell("cat /proc/loadavg").split()[0])
        if load < 3:
            break
        time.sleep(5)
    print(f"load {load}", flush=True)


def start():
    """The app as after the setup, with its service running."""
    shell(f"am force-stop {APP}")
    shell(f"am force-stop {APP}.test")
    shell("settings put secure enabled_accessibility_services none")
    shell(f"pm grant {APP} android.permission.RECORD_AUDIO")
    shell(f"pm grant {APP} android.permission.POST_NOTIFICATIONS", check=False)
    shell(f"appops set {APP} SYSTEM_ALERT_WINDOW allow")
    shell(f"am start -W -n {APP}/.ui.MainActivity")
    shell(f"settings put secure enabled_accessibility_services {SERVICE}")
    shell("settings put secure accessibility_enabled 1")
    wait("the service to connect", 30, connected)
    pretend("setup", f"--es url http://127.0.0.1:{PORT}/")
    shell("input keyevent KEYCODE_HOME")
    ElevenLabs.fail, ElevenLabs.slow = False, 0.0
    return pid()


def memory(of):
    pretend("gc")
    time.sleep(0.5)
    text = shell(f"dumpsys meminfo {of}")

    def number(name):
        found = re.search(rf"\b{name}:\s+(\d+)", text)
        return int(found[1]) if found else 0

    return {
        "java": number("Java Heap") / 1024, "native": number("Native Heap") / 1024, "total": number("TOTAL PSS") / 1024,
        "views": number("Views"), "windows": number("ViewRootImpl"),
        # Without those that Android itself adds to every app, up to 16, as it needs them.
        "threads": int(shell(f"cat /proc/{of}/task/*/comm | grep -vc binder:", check=False).strip() or 0),
    }


def alive(was):
    """Raises an error if the app has died or does not answer."""
    now = pid()
    if now != was:
        raise AssertionError(f"Kurakani died (process {was}, now {now or 'none'})")
    frozen = shell(f"logcat -d -b events | grep 'am_anr.*,{APP},'", check=False).strip()
    if frozen:
        raise AssertionError(f"Kurakani did not answer (ANR): {frozen.splitlines()[0].split(',', 4)[-1][:200]}")


def growth(samples):
    """What is wrong with the memory, or "". The first ones are left out: there it warms up."""
    late = samples[len(samples) // 5:]
    third = max(1, len(late) // 3)
    problems = []
    for name, allowed in [("java", 4), ("native", 6), ("total", 15), ("views", 6), ("windows", 1), ("threads", 4)]:
        first = statistics.median(one[name] for one in late[:third])
        last = statistics.median(one[name] for one in late[-third:])
        if last - first > allowed:
            problems.append(f"{name} grew from {first:.0f} to {last:.0f}")
    return ", ".join(problems)


def line(samples):
    return "; ".join(
        f"{name} {samples[0][name]:.0f} -> {samples[-1][name]:.0f}" for name in ("java", "native", "total", "views", "threads")
    )


# --- The parts

def keyboard():
    was = start()
    samples = [memory(was)]
    host("--ez clear true")
    for _ in range(6):
        before = int(mark("flicker 50"))
        host(f"--ei flicker {KEYBOARD_TIMES // 6}")

        def done():
            alive(was)
            return int(mark("flicker 50")) > before

        wait("the keyboard", 120, done)
        alive(was)
        assert connected(), "The service was disconnected"
        samples.append(memory(was))
    opened = re.findall(r"flicker 50 open (\d+)", shell("logcat -d -s Host:I"))
    assert opened and int(opened[-1]) >= KEYBOARD_TIMES // 3, f"The keyboard was hardly ever open: {opened}"
    host("--es focus message")
    wait("the bubble after all that", 15, bubble)
    host("--ez hide true")
    wait("the bubble to go", 15, lambda: not bubble())
    problem = growth(samples)
    assert not problem, f"Memory: {problem}"
    return f"{KEYBOARD_TIMES} times, and seen open {opened[-1]} times. MB: {line(samples)}"


def dictation(i, was):
    field = FIELDS[i % len(FIELDS)]
    ElevenLabs.fail = i % 10 == 9
    ElevenLabs.slow = chance.uniform(0, 0.7)
    host(f"--es focus {field}")
    time.sleep(0.5)  # until the keyboard has stopped moving

    def ready():
        alive(was)
        found = bubble()
        if not found or found[2]:
            return None
        time.sleep(0.3)  # it may just be coming, and is not drawn yet
        return found if found == bubble() else None

    typed, asked = int(mark("typed " + field)), ElevenLabs.asked
    x, y, _ = wait("the bubble", 15, ready)
    shell(f"input tap {x} {y}")

    def listening():
        alive(was)
        found = bubble()
        return found if found and found[2] else None

    x, y, _ = wait("Kurakani to listen", 10, listening)
    time.sleep(chance.uniform(0.1, 1.0))
    if i % 12 == 11:
        host("--ez hide true")  # also ends it
    else:
        shell(f"input tap {x} {y}")

    def answered():
        alive(was)
        return ElevenLabs.asked > asked

    wait("Kurakani to ask", 15, answered)
    if not ElevenLabs.fail and i % 12 != 11:
        wait("the text in " + field, 15, lambda: (alive(was), int(mark("typed " + field)) > typed)[1])


def dictations():
    was = start()
    samples = [memory(was)]
    missed = []
    for i in range(DICTATIONS):
        try:
            dictation(i, was)
        except TimeoutError as error:
            missed.append(f"{i + 1}: {error}")
            print("  missed", missed[-1], flush=True)
            shell(f"screencap -p /data/local/tmp/missed-{i + 1}.png")
            assert len(missed) <= 5, f"Too many did not work: {missed}"
        except AssertionError as error:
            raise AssertionError(f"After {i} dictations: {error}") from None
        if i % 10 == 9:
            assert connected(), f"The service was disconnected after {i + 1} dictations"
            samples.append(memory(was))
            print(f"  {i + 1} dictations, {samples[-1]}", flush=True)
    problem = growth(samples)
    assert not problem, f"Memory: {problem}"
    assert not missed, f"{len(missed)} of {DICTATIONS} did not work: {missed}"
    heard = shell("logcat -d -s Pretend:I")
    blocked = heard.count("blocked true")
    assert not blocked, f"Android kept the microphone away {blocked} times"
    return f"{DICTATIONS} in a row, with the real microphone {heard.count('blocked false')} times. MB: {line(samples)}"


def refuse(yes):
    """Takes the microphone away without ending the app, or gives it back."""
    if int(shell("getprop ro.build.version.sdk")) >= 35:
        shell(f"pm {'set' if yes else 'clear'}-permission-flags {APP} android.permission.RECORD_AUDIO revoked-compat")
    else:
        shell(f"appops set --uid {APP} RECORD_AUDIO {'ignore' if yes else 'foreground'}")


def refused():
    """Android refuses the microphone service, as it may since Android 14."""
    start()
    refuse(True)
    try:
        time.sleep(2)
        wait("the service", 20, lambda: pid() and connected())
        was = pid()
        host("--es focus message")
        for _ in range(3):
            x, y, _ = still()
            shell(f"input tap {x} {y}")
            time.sleep(4)
            alive(was)
        assert connected(), "The service was disconnected"
        allowed = shell(f"logcat -d -b events | grep 'am_foreground_service_start.*{APP}'", check=False).strip()
        assert not allowed, "THE TEST IS WRONG: Android did not refuse"
    finally:
        refuse(False)
    return "Android refused it 3 times, and the app went on"


def blocked(of):
    """The longest time in seconds that the app's main thread did not draw because it was busy."""
    text = shell(f"logcat -d -s Choreographer:I --pid={of}", check=False)
    return max([int(n) for n in re.findall(r"Skipped (\d+) frames", text)], default=0) / 60


def frozen():
    """The other app does not answer for a while, as on a slow phone, and the bubble is tapped."""
    was = start()
    host("--es focus message")
    x, y, _ = still()
    for _ in range(3):
        host("--ei freeze 12000 --es focus middle")
        time.sleep(1.2)
        for _ in range(4):
            shell(f"input tap {x} {y}")
            time.sleep(2)
        time.sleep(6)
        alive(was)
    assert connected(), "The service was disconnected"
    longest = blocked(was)
    assert longest < 2, f"Kurakani itself froze for {longest:.1f} s. After 5 s, Android may end an app"
    return f"Kurakani went on. Its longest pause was {longest:.1f} s"


def updated():
    """A new version is installed over the old one."""
    start()
    for i in range(3):
        adb("install", "-r", "-t", sys.argv[2], timeout=180)
        try:
            wait("the service to come back", 40, lambda: pid() and connected())
        except TimeoutError:
            raise AssertionError(f"Not connected again after update {i + 1}") from None
    return "Connected again after each of 3 updates"


def killed():
    """Android ends the app to get memory. It should come back by itself."""
    was = start()
    shell(f"run-as {APP} kill -9 {was}")
    try:
        wait("the service to come back", 60, lambda: pid() not in ("", was) and connected())
    except TimeoutError:
        raise AssertionError("The service did not come back") from None
    return "Android connected it again"


def crashed():
    """Kurakani crashes so often that Android gives up. Then the user has to be told."""
    start()
    shell("settings put global hide_error_dialogs 1")  # behind that window, the app still seems to run
    times = 0
    try:
        for _ in range(3):
            wait("the app", 15, lambda: pid() and connected())
            time.sleep(3)
            shell(f"am crash {APP}")
            times += 1
            time.sleep(3)
        wait("the app", 15, lambda: pid() and connected())
        back = True
    except TimeoutError:
        back = False
    told = "Kurakani stopped" in shell("dumpsys notification --noredact")
    note = shell(f"run-as {APP} cat files/diary.txt", check=False)
    shell("cmd statusbar expand-notifications")
    time.sleep(2)
    shell("screencap -p /data/local/tmp/notice.png")
    shell("cmd statusbar collapse")
    (OUT / "diary.txt").write_text(note, encoding="utf-8")
    if back:
        assert not told, "The user is told that it stopped, but it runs"
        return f"Android started it again after {times} crashes"
    assert told, f"After {times} crashes, Android does not start the service again, and the user is not told"
    assert "CRASH" in note, "There is no note about the crash"
    # What the notice asks for: off and on again.
    shell("settings put secure enabled_accessibility_services none")
    time.sleep(2)
    shell(f"settings put secure enabled_accessibility_services {SERVICE}")
    wait("the service after turning it off and on", 30, connected)
    time.sleep(2)
    assert "Kurakani stopped" not in shell("dumpsys notification --noredact"), "The notice did not go away"
    return f"After {times} crashes, Android gave up. The user was told, and off and on brought it back"


PARTS = {
    "keyboard": ("Keyboard opened and closed 300 times", keyboard),
    "dictations": ("100 dictations in a row", dictations),
    "refused": ("Android refuses the microphone service", refused),
    "frozen": ("Another app freezes", frozen),
    "updated": ("New version installed over the old one", updated),
    "crashed": ("Kurakani crashes 3 times", crashed),
    "killed": ("Android ends the app to free memory", killed),
}


def main():
    name, app, tests, *wanted = sys.argv[1:]
    OUT.mkdir(exist_ok=True)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), ElevenLabs)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    adb("root", check=False)  # to read why something did not answer
    adb("wait-for-device")
    time.sleep(2)
    adb("logcat", "-G", "16M", check=False)
    adb("install", "-r", "-t", app, timeout=300)
    adb("install", "-r", "-t", tests, timeout=300)
    adb("reverse", f"tcp:{PORT}", f"tcp:{PORT}")
    shell("settings put secure show_ime_with_hard_keyboard 1")
    settle()
    print(shell("grep MemTotal /proc/meminfo; getprop ro.build.version.release"), flush=True)
    for part in wanted or PARTS:
        title, run = PARTS[part]
        print(f"{title} ...", flush=True)
        shell("logcat -b all -c", check=False)
        begun = time.monotonic()
        try:
            result = (title, True, run())
        except (AssertionError, TimeoutError, RuntimeError, subprocess.TimeoutExpired) as error:
            result = (title, False, str(error).splitlines()[0])
            shell(f"screencap -p /data/local/tmp/failed-{part}.png", check=False)
        report.append(result)
        print(f"  {'OK' if result[1] else 'FAILED'}: {result[2]} ({time.monotonic() - begun:.0f} s)", flush=True)
        (OUT / f"{part}-log.txt").write_text(adb("logcat", "-d", "-b", "all", check=False, timeout=120), encoding="utf-8")
        crash = adb("logcat", "-d", "-b", "crash", check=False)
        exits = shell(f"dumpsys activity exit-info {APP}", check=False)
        (OUT / f"{part}-crash.txt").write_text(crash + "\n\n" + exits, encoding="utf-8")
        if not result[1]:
            shell(f"mkdir -p /data/local/tmp/anr; cp /data/anr/* /data/local/tmp/anr/; chmod -R 777 /data/local/tmp/anr", check=False)
            adb("pull", "/data/local/tmp/anr", str(OUT / f"{part}-anr"), check=False)
            mine = [one for one in re.split(r"(?=^.*FATAL EXCEPTION)", crash, flags=re.M) if f"Process: {APP}," in one]
            print("\n".join(mine[-1].splitlines()[:14]) if mine else "  (no crash of Kurakani in the log)", flush=True)
            print("\n".join(re.findall(r"^\s*(?:timestamp|reason|description|subreason).*", exits, re.M)[:4]), flush=True)
    for picture in shell("ls /data/local/tmp/", check=False).split():
        if picture.endswith(".png"):
            adb("pull", f"/data/local/tmp/{picture}", str(OUT / picture), check=False)
    table = [f"### {name}", "", "| Test | Result | |", "|---|---|---|"]
    table += [f"| {title} | {'passed' if good else '**FAILED**'} | {what} |" for title, good, what in report]
    (OUT / "summary.md").write_text("\n".join(table) + "\n", encoding="utf-8")
    print("\n".join(table))
    sys.exit(not all(good for _, good, _ in report))


if __name__ == "__main__":
    main()
