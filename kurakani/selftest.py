"""Checks that everything Kurakani needs is there. Made for the built app.

    Kurakani.exe --self-test result.txt

The result goes to that file, because the app has no console. Nothing is recorded,
pasted or downloaded. If a speech model is already there, it is tried as well.

The imports are inside the checks, so that a missing library is reported instead of
ending the test.
"""

import faulthandler
import platform
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path
from types import SimpleNamespace

TIME_LIMIT = 180  # seconds
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform == "linux"


def check_version():
    from . import __version__

    app = "Kurakani.app" if IS_MAC else "Linux package" if IS_LINUX else "Kurakani.exe"
    frozen = app if getattr(sys, "frozen", False) else "source"
    system = f", macOS {platform.mac_ver()[0]} {platform.machine()}" if IS_MAC else ""
    if IS_LINUX:
        system = f", {platform.freedesktop_os_release()['PRETTY_NAME']} {platform.machine()}"
    return f"{__version__}, {frozen}, Python {platform.python_version()}{system}"


def check_numbers():
    import numpy as np
    import soxr

    noise = np.random.default_rng(0).normal(size=48_000).astype(np.float32)
    assert len(soxr.resample(noise, 48_000, 16_000)) == 16_000
    return f"numpy {np.__version__}, soxr {soxr.__version__}"


def check_audio():
    import sounddevice as sd

    from .audio import microphone_names

    return f"{sd.get_portaudio_version()[1]}, {len(microphone_names())} microphone(s)"


def check_speech_library():
    import ctranslate2
    import faster_whisper
    import tokenizers

    types = ctranslate2.get_supported_compute_types("cpu")
    assert "int8" in types, types
    tokenizers.Tokenizer(tokenizers.models.BPE())
    return f"faster-whisper {faster_whisper.__version__}, CTranslate2 {ctranslate2.__version__}"


def check_voice_detection():
    import numpy as np
    from faster_whisper.vad import get_speech_timestamps

    assert get_speech_timestamps(np.zeros(16_000, np.float32)) == []
    return "ran on silence"


def check_hint_and_groq_audio():
    """Builds what goes to the speech engines, without sending anything."""
    import io
    import wave

    import numpy as np

    from .groq_speech import to_wav
    from .vocabulary import build_hint, estimate_tokens, is_echo

    hint = build_hint([], estimate_tokens)
    assert hint.startswith("Kathmandu"), hint
    assert is_echo("Kathmandu, Pokhara, Lalitpur.", hint, 0.0)
    with wave.open(io.BytesIO(to_wav(np.zeros(16_000, np.float32)))) as file:
        assert (file.getframerate(), file.getnframes()) == (16_000, 16_000)
    return f"hint of {len(hint.split(', '))} words, WAV built in memory"


def check_english_letters():
    from .english_letters import read_all_words, to_english_letters

    words = read_all_words()
    text = to_english_letters("त्यो फाइल इमेलमा पठाउ", words)
    assert text == "त्यो file email मा पठाउ", ascii(text)
    return f"{len(words)} spellings of English words"


def check_roman_letters():
    from .romanize import Words, by_rules

    text = by_rules("भोलि काठमाडौंमा Meeting छ।")
    assert text == "bholi Kathmandu ma meeting cha.", ascii(text)
    return f"{len(Words().exact)} Nepali words"


def check_downloads():
    import ssl

    import certifi
    import huggingface_hub
    import requests
    from huggingface_hub.file_download import is_xet_available

    ssl.create_default_context(cafile=certifi.where())
    huggingface_hub.HfApi()
    assert is_xet_available(), "hf-xet, for fast downloads"
    return f"huggingface-hub {huggingface_hub.__version__}, requests {requests.__version__}"


def check_live_preview_library():
    if IS_LINUX:
        return "skipped, there is no live preview on Linux yet"
    import vosk

    vosk.SetLogLevel(-1)
    return "loaded"


def check_hotkey():
    from . import permissions
    from .hotkey import HotkeyListener

    if IS_MAC and not permissions.allowed("input_monitoring"):
        HotkeyListener("alt_r", lambda: None, lambda held: None, lambda: None)
        return "code loaded, but not started: there is no Input Monitoring permission"
    if IS_LINUX:
        from . import hotkey_linux  # noqa: F401
        from .keyboards_linux import keyboards

        if not permissions.allowed("input_monitoring") or not list(keyboards()):
            return "code loaded, but not started: there is no keyboard it may read"
    listener = HotkeyListener("f20" if IS_MAC else "f24", lambda: None, lambda held: None, lambda: None)
    listener.start()
    alive = listener.is_alive()
    listener.stop()
    assert alive
    return "listener started and stopped"


def check_permissions():
    from . import permissions

    if IS_LINUX:
        return ", ".join(f"{name}: {permissions.allowed(name)}" for name in permissions.NAMES)
    if not IS_MAC:
        return "none needed"

    here = {name: permissions.allowed(name) for name in permissions.NAMES}
    assert permissions._ask_new_process() == here, here
    return ", ".join(f"{name} {'on' if on else 'off'}" for name, on in here.items())


def check_clipboard():
    if IS_MAC:
        from AppKit import NSPasteboard

        from . import paste_macos

        # A clipboard of its own, so that the real one is left alone.
        board = NSPasteboard.pasteboardWithUniqueName()
        for text in ("Hello", "\u0928\u092e\u0938\u094d\u0924\u0947", ""):
            paste_macos.copy(text, board)
            assert paste_macos.paste(board) == text
        board.releaseGlobally()
        return "English and Nepali text copied"
    if IS_LINUX:
        import shutil

        from . import inject, paste_linux  # noqa: F401

        missing = [tool for tool in ("wl-copy", "wl-paste", "xsel") if not shutil.which(tool)]
        assert not missing, missing
        return "Wayland and X11 tools found"
    import pyperclip

    from .inject import Injector

    copy, paste = pyperclip.determine_clipboard()  # does not touch what is in it
    assert copy and paste and Injector
    return "available"


def check_tray():
    if sys.platform != "win32":
        return "tested together with the windows"
    from .tray import Look, Status, Tray

    def nothing():
        pass

    Tray(lambda: Status(Look.IDLE, "Ready", False), nothing, nothing, nothing,
         nothing, nothing)
    return "icon and menu created"


def check_key_storage():
    import keyring

    backend = keyring.get_keyring()
    if sys.platform == "win32":
        assert type(backend).__name__ == "WinVaultKeyring", backend
    elif IS_MAC:
        assert type(backend).__module__ == "keyring.backends.macOS", backend
    service = f"kurakani-self-test-{uuid.uuid4()}"
    keyring.set_password(service, "test", "value")
    try:
        assert keyring.get_password(service, "test") == "value"
    finally:
        keyring.delete_password(service, "test")
    return type(backend).__name__


def check_windows():
    if sys.platform != "win32":
        return _check_real_windows()
    from . import __version__, settings, ui
    from .hud import HudLink, create_hud
    from .settings_window import SettingsWindow
    from .tray import Look, Status
    from .welcome_window import WelcomeWindow

    ui.bring_to_front = lambda window: None
    link = HudLink()
    hud = create_hud(link)
    status = {"device": None, "words": [0, 0], "loading": None, "notice": None}
    app = SimpleNamespace(
        state=lambda: status, post=link.post_action,
        list_microphones=lambda callback: None, capture_key=lambda callback: None,
        startup=SimpleNamespace(share=0.5, failed=False), model="large-v3-turbo",
        hotkey="ctrl_r",
        status=lambda: Status(Look.PROCESSING, "Loading", False),
        retry_model=lambda: None,
    )
    try:
        with tempfile.TemporaryDirectory() as folder:
            form = settings.read_form(Path(folder) / "config.json")
        window = SettingsWindow(hud.root, app, form, on_close=lambda: None, section="Groq")
        window.window.update()
        footer = window.version_text
        window.destroy()
        welcome = WelcomeWindow(hud.root, app, lambda: None)
        welcome.window.update()
        welcome.window.destroy()
    finally:
        hud.close()
    assert __version__ in footer, footer
    return "HUD, settings and welcome window created"


def _check_real_windows():
    """Runs the real event loop for a moment, with everything that is on the screen."""
    from .hud import HudLink, HudState, create_hud
    from .settings_process import SETTINGS, WELCOME, ProcessOpener
    from .tray import Look, Status

    link = HudLink()
    hud = create_hud(link)
    app = SimpleNamespace(
        startup=SimpleNamespace(text="Loading", share=0.5, failed=False),
        model="large-v3-turbo",
        hotkey="alt_r", status=lambda: Status(Look.PROCESSING, "Loading", False),
        words=lambda: (0, 0), loading=None, notice=None, hotkey_works=lambda: False,
        permissions_changed=lambda: None, capture_key=lambda callback: None,
    )
    opener = ProcessOpener(app, link)

    def nothing():
        pass

    if IS_MAC:
        from .tray_macos import MacTray

        tray = MacTray(app.status, link.post_action, nothing, opener.open,
                       opener.open_welcome, nothing, nothing)
    else:
        from .tray_linux import LinuxTray

        tray = LinuxTray(app.status, link.post_action, nothing, opener.open, nothing)
    tray.start()
    link.post(HudState.LISTENING)
    opener.open_welcome()
    opener.open("Groq")
    end = time.monotonic() + 60
    try:
        hud.run(lambda: len(opener.shown) == 2 or time.monotonic() > end)
        drawn = hud._visible and not getattr(hud, "_broken", False)
        tray_works = IS_MAC or not tray._ended
    finally:
        opener.close()
        tray.stop()
        hud.close()
    assert sorted(opener.shown) == [SETTINGS, WELCOME], opener.shown
    assert drawn, "the HUD was not drawn"
    assert tray_works, "there is no connection for the tray icon"
    return "HUD, tray icon, settings and welcome window shown"


def check_data_files():
    """What only the built app has to bring along."""
    if not getattr(sys, "frozen", False):
        return "skipped, only for the built app"
    folder = Path(sys.executable).parent
    licences = folder / "THIRD_PARTY_LICENSES.txt"
    if IS_MAC:
        folder = folder.parent  # Kurakani.app/Contents
        licences = folder / "Resources/THIRD_PARTY_LICENSES.txt"
    assert licences.is_file(), "no licence file"
    unwanted = [
        file.name for pattern in (
            "config.json", "stats.json", "*.log", "model.bin", "cudnn*", "cublas*",
            "vosk-model*", "*x264*", "*x265*",
        ) for file in folder.rglob(pattern)
    ]
    assert not unwanted, f"should not be here: {unwanted}"
    return "licences there, no models, settings, logs or CUDA libraries"


def check_whisper_model():
    import numpy as np

    from . import transcribe
    from .settings import MODELS

    name = next((name for name in MODELS if transcribe.is_downloaded(name)), None)
    if name is None:
        return "skipped, no model downloaded"
    transcribe.use(transcribe.load(name, "en", "int8"))
    transcribe.transcribe(np.zeros(16_000, np.float32))
    return f"{name} ran on {transcribe.device()}"


def check_vosk_model():
    from .preview import MODEL_DIR, MODEL_NAME, Preview

    if not (MODEL_DIR / MODEL_NAME).is_dir():
        return "skipped, no model downloaded"
    Preview(lambda number, text: None, lambda: None).close()
    return f"{MODEL_NAME} loaded"


CHECKS = (
    check_version, check_numbers, check_audio, check_speech_library,
    check_voice_detection, check_hint_and_groq_audio, check_english_letters, check_roman_letters, check_downloads, check_live_preview_library, check_permissions,
    check_hotkey, check_clipboard, check_tray, check_key_storage, check_windows, check_data_files,
    check_whisper_model, check_vosk_model,
)


def run(result_file: str) -> int:
    """Returns an exit code: 0 if everything works."""
    failures = 0
    with open(result_file, "w", encoding="utf-8") as file:
        # If something hangs or crashes, this leaves a trace in the file.
        faulthandler.enable(file)
        faulthandler.dump_traceback_later(TIME_LIMIT, exit=True, file=file)
        for check in CHECKS:
            name = check.__name__.removeprefix("check_").replace("_", " ")
            file.write(f"{name}: ")
            file.flush()
            started = time.perf_counter()
            try:
                result = f"OK, {check()}"
            except BaseException:
                failures += 1
                result = f"FAILED\n{traceback.format_exc()}"
            file.write(f"{result} [{time.perf_counter() - started:.1f} s]\n")
            file.flush()
        file.write("ALL OK\n" if not failures else f"{failures} CHECK(S) FAILED\n")
        faulthandler.cancel_dump_traceback_later()
        faulthandler.disable()
    return 1 if failures else 0
