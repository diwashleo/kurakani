"""Entry point and state machine: idle -> recording -> processing -> idle."""

import argparse
import dataclasses
import enum
import faulthandler
import functools
import logging
import os
import queue
import signal
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any, NamedTuple

from . import __version__, permissions, romanize, transcribe, updates, vocabulary
from .audio import AudioError, Recorder, init_thread, microphone_names
from .cleanup import (
    Cleaner, ProviderError, Skipped, notice, remove_groq_key, set_groq_key,
)
from .config import (
    CONFIG_PATH,
    DATA_DIR,
    DEFAULT_MODEL,
    LOG_PATH,
    OLD_MODELS,
    Config,
    ConfigError,
    load_config,
    read_state,
    update_config,
    update_state,
)
from .desktop import (
    COMPUTER,
    Notifier,
    ask,
    claim_single_copy,
    is_misplaced,
    on_open_settings_request,
    on_quit_request,
    open_settings_of_running_copy,
    quit_running_copy,
    show_in_finder,
    show_message,
    update_login_start,
)
from .dictionary import Dictionary, add_word, list_words, remove_word
from .english_letters import has_devanagari
from .groq_speech import GroqSpeech
from .hotkey import HotkeyListener
from .hud import HudLink, HudState, NoHudError, create_hud
from .inject import Injector, PasteError
from .logs import CONSOLE_ONLY, ensure_streams, hide_in_file, start_logging
from .repeats import cut_runaway
from .scribe import AUDIO_NOTE as SCRIBE_AUDIO_NOTE
from .scribe import MODEL as SCRIBE_MODEL
from .scribe import Scribe, failure_message
from .settings import GROQ_AUDIO_NOTE, describe_key
from .stats import WordCount
from .tray import Look, Status

log = logging.getLogger("kurakani")

# Seconds between attempts to bring something back.
RETRY_FIRST, RETRY_LONGEST = 5, 60
MICROPHONE_PAGE = (
    "System Settings > Privacy & Security > Microphone" if sys.platform == "darwin"
    else "the sound settings" if sys.platform == "linux"
    else "Settings > Privacy & security > Microphone"
)
EXIT_SECONDS = 10  # after Quit, how long the process may take to end
SWITCHED = "Kurakani switched to a more accurate speech model."
# Seconds for a clip of transcribe.SPEED_CLIP_SECONDS, above which a PC is slow.
SLOW_SECONDS = 6
SLOW = (
    f"This {COMPUTER} is slow for the accurate model. Adding a free Groq key in "
    "Settings makes Kurakani much faster."
)


class State(enum.Enum):
    IDLE = "idle"
    RECORDING = "recording"
    PROCESSING = "processing"


def _ms(seconds: float) -> str:
    return f"{seconds * 1000:.0f} ms"


class Loading(NamedTuple):
    text: str
    share: float | None  # 0 to 1 while downloading


class Startup(NamedTuple):
    """What the app is doing until it is ready."""

    text: str
    share: float | None = None  # 0 to 1 while downloading
    failed: bool = False


class Notice(NamedTuple):
    """The outcome of loading something, for the settings window."""

    number: int
    text: str
    undone: dict  # settings that were set back, with the value they have now


class _Retry:
    """When to try something again: after a few seconds, then less and less often."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._delay = 0
        self._at = 0.0

    def due(self) -> bool:
        return time.monotonic() >= self._at

    def postpone(self) -> None:
        self._delay = min(max(RETRY_FIRST, self._delay * 2), RETRY_LONGEST)
        self._at = time.monotonic() + self._delay


class App:
    """Key events arrive on the hook thread; processing runs in run().

    With the HUD on, run() is on a background thread, because the UI needs the
    main thread. Otherwise it is on the main thread.
    """

    def __init__(
        self,
        config: Config,
        hud: HudLink | None = None,
        notifier: Notifier | None = None,
        keep_running: bool = False,
    ):
        """With keep_running, a missing microphone or speech model is reported and
        tried again. Otherwise run() raises an error if one is missing at startup.
        """
        self._config = config
        self._link = hud
        self._hud = hud if config.hud_enabled else None
        self._notifier = notifier or Notifier()
        self._keep_running = keep_running
        self.on_status: Callable[[], None] = lambda: None  # must return quickly
        self._stop = threading.Event()
        self._cleaner = Cleaner(
            config.clean_up_text, config.groq_model, self._notifier,
            self._save_groq_model,
        )
        self._speech = GroqSpeech(
            config.groq_speech_model, config.language,
            on_replaced=self._save_groq_model,
        )
        self._scribe = Scribe()
        self._dictionary = Dictionary(CONFIG_PATH)
        self._hint: tuple[tuple, str] | None = None  # for which words, the hint
        # Called once, on another thread, if this PC is slow for the local model.
        self.on_slow: Callable[[], None] = lambda: None
        # Called when the update check is turned on or off.
        self.on_updates_setting: Callable[[], None] | None = None
        self._words = WordCount()
        self._preview = None  # a preview.Preview while live_preview works
        self._lock = threading.Lock()
        self._state = State.IDLE
        self._state_since = time.perf_counter()
        # Work for the thread that called run().
        self._jobs: queue.SimpleQueue[Callable[[], None]] = queue.SimpleQueue()

        # Work that must wait until no dictation is going on.
        self._when_idle: deque[Callable[[], None]] = deque()
        self._changing = False  # it is being done, so the hotkey has to wait

        self._startup: Startup | None = Startup("Starting")  # None once it is ready
        self._retry_now = threading.Event()  # the user does not want to wait
        self._model: str | None = None  # the one in use
        self._loading: dict[str, Loading] = {}  # in the background
        self._latest: dict[str, object] = {}  # marks the newest load of each kind
        self._notice: Notice | None = None
        self._microphone_ok = True
        self._muted = False  # what the user wants
        self._microphone_off = False  # what is the case
        self._microphone_retry = _Retry()
        self._hotkey_retry = _Retry()

        self._recorder = Recorder(
            config.preroll_ms,
            on_level=self._hud.add_level if self._hud else None,
            microphone=config.microphone,
        )
        self._hotkey = HotkeyListener(
            config.hotkey, self._on_press, self._on_release, self._on_cancel
        )
        self._injector = Injector(
            config.paste_delay_ms,
            config.restore_delay_ms,
            self._hotkey.ignoring_injected_keys,
        )

    def run(self) -> None:
        try:
            if self._keep_running:
                self._connect_microphone(self._recorder.open)
            else:
                self._recorder.open()
                self._check_chosen_microphone()
            self._hotkey.start()  # ignored until ready, except in the settings
            self._leave_old_model()
            if self._needs_local_model():
                if not self._load_model():
                    return
            else:
                log.info("Groq only: the model on this %s is loaded only if Groq fails",
                         COMPUTER)
            self._announce_engine()
            before = self._config
            if before.live_preview:
                self._in_background(self._load_preview)
            log.info("Ready. Hold %s and speak. Ctrl+C quits", self._config.hotkey)
            self._set_startup(None)
            self._cleaner.check_in_background()
            # What was changed while the preview was loading.
            if (self._config.live_preview, self._config.hud_enabled) != (
                before.live_preview, before.hud_enabled
            ):
                self._change_preview()
            if self._model in OLD_MODELS:
                self._change_model(DEFAULT_MODEL)
            elif self._model is not None and self._config.model != self._model:
                self._change_model()
            self._work_until(self._stop.is_set)
        finally:
            self._hotkey.stop()
            self.close_preview()
            self._recorder.close()

    def _work_until(self, done: Callable[[], bool]) -> None:
        while not done() and not self._stop.is_set():
            self._do_idle_work()
            try:
                # The timeout lets Ctrl+C through on Windows.
                job = self._jobs.get(timeout=0.5)
            except queue.Empty:
                job = self._repair
            try:
                job()
            except Exception:
                log.exception("Unexpected error")

    def _in_background(
        self,
        function: Callable[[], Any],
        abandoned: Callable[[], bool] = lambda: False,
    ) -> Any:
        """Wait for something slow, while the mute button keeps working.

        Returns None if the app is stopped first, or if it is abandoned.
        """
        results: list[Any] = []
        errors: list[Exception] = []

        def work() -> None:
            try:
                results.append(function())
            except Exception as exc:
                errors.append(exc)
            self._jobs.put(lambda: None)  # wakes up _work_until()

        thread = threading.Thread(target=work, name="loading", daemon=True)
        thread.start()
        self._work_until(lambda: not thread.is_alive() or abandoned())
        if abandoned():
            return None
        if errors:
            raise errors[0]
        return results[0] if results else None

    def _load_model(self) -> bool:
        """Returns False if the app was stopped before the model was loaded."""
        retry = _Retry()
        while not self._stop.is_set():
            config = self._config
            name = config.model

            def other_chosen() -> bool:
                return self._config.model != name

            self._set_startup(f"Loading the {name} model")
            self._retry_now.clear()
            hopeless = False
            try:
                loaded = self._in_background(
                    functools.partial(self._load_for_startup, config), other_chosen
                )
            except Exception as exc:
                if not self._keep_running:
                    raise
                log.exception("The speech model could not be loaded")
                self._notifier.report(
                    "model", f"The {name} model could not be loaded: {exc}"
                )
                self._set_startup(f"The {name} model could not be loaded", failed=True)
                # A wrong model name does not get better by trying again.
                hopeless = isinstance(exc, ValueError)
            else:
                if self._stop.is_set():
                    return False
                if other_chosen():
                    continue
                transcribe.use(loaded)
                self._model = name
                self._notifier.solved("model")
                self._check_speed(loaded)
                return True
            retry.postpone()
            self._work_until(
                lambda: other_chosen() or self._retry_now.is_set()
                or (not hopeless and retry.due())
            )
        return False

    def _load_for_startup(self, config: Config) -> transcribe.Loaded:
        name = config.model

        def progress(share: float) -> None:
            if self._startup is not None and self._config.model == name:
                self._set_startup(f"Downloading the {name} model: {share:.0%}", share)

        return transcribe.load(name, config.language, config.compute_type, progress)

    # Keeping things alive. The thread that called run().

    def _connect_microphone(self, connect: Callable[[], None]) -> bool:
        try:
            connect()
        except Exception as exc:
            if self._microphone_ok and permissions.problem("microphone"):
                log.warning("%s", exc)
            elif self._microphone_ok:
                log.exception("No microphone")
            self._microphone_ok = False
            self._microphone_retry.postpone()
            self._notifier.report(
                "microphone",
                permissions.problem("microphone")
                or f"No microphone found. Connect one, or check {MICROPHONE_PAGE}.",
            )
        else:
            self._microphone_ok = True
            self._microphone_retry.reset()
            self._notifier.solved("microphone")
            self._check_chosen_microphone()
        self.on_status()
        return self._microphone_ok

    def _check_chosen_microphone(self) -> None:
        if not self._recorder.microphone_missing:
            self._notifier.solved("chosen microphone")
            return
        name = self._recorder.microphone
        log.warning("%s is not available. Using the default microphone", name)
        self._notifier.report(
            "chosen microphone",
            f"{name} is not available. Using the default microphone instead.",
        )

    def _repair(self) -> None:
        """Called about twice a second while there is nothing else to do."""
        if self._hotkey.is_alive():
            self._hotkey_retry.reset()
            self._notifier.solved("hotkey")
        elif self._hotkey_retry.due():
            self._hotkey_retry.postpone()
            self._restart_hotkey()
        if (
            self._keep_running and not self._microphone_ok and not self._muted
            and self._state is State.IDLE and self._microphone_retry.due()
        ):
            self._connect_microphone(self._recorder.reopen)

    def _restart_hotkey(self) -> None:
        problem = permissions.problem("input_monitoring")
        if problem is not None:
            self._notifier.report("hotkey", problem)
        else:
            log.error("The keyboard listener stopped. Starting it again")
            self._notifier.report("hotkey", "The hotkey stopped working. Restarting it.")
        with self._lock:
            if self._state is State.RECORDING:
                self._cancel_recording("the keyboard listener stopped")
        self._hotkey.restart()

    # Mute.

    def toggle_mute(self) -> None:
        """Called on the UI thread. The microphone belongs to the other one."""
        with self._lock:
            self._muted = not self._muted
            if self._muted and self._state is State.RECORDING:
                self._cancel_recording("muted")
        self._jobs.put(self._apply_mute)
        self.on_status()

    def _apply_mute(self) -> None:
        if self._muted and not self._microphone_off:
            self._microphone_off = True
            self._recorder.close()
            log.info("Muted. The microphone is off")
        elif not self._muted and self._microphone_off:
            # Also forgets the sound from before.
            self._connect_microphone(self._recorder.reopen)
            self._microphone_off = False
            log.info("No longer muted")

    # For the welcome window. Any thread.

    @property
    def startup(self) -> Startup | None:
        return self._startup

    @property
    def model(self) -> str:
        return self._config.model

    @property
    def hotkey(self) -> str:
        return self._config.hotkey

    @property
    def checks_updates(self) -> bool:
        return self._config.check_updates

    def retry_model(self) -> None:
        """Try again to load the model, if that has failed."""
        self._retry_now.set()
        self._jobs.put(lambda: None)  # wakes up _work_until()

    # For the permissions of macOS. Any thread.

    def hotkey_works(self) -> bool:
        return self._hotkey.is_alive()

    def _missing_permissions(self) -> list[str]:
        return [
            permissions.TITLES[name] for name in permissions.NAMES
            if not permissions.allowed(name)
            and not (name == "input_monitoring" and self.hotkey_works())
        ]

    def permissions_changed(self) -> None:
        """Try again at once what did not work without them."""
        self.on_status()
        self._hotkey_retry.reset()
        self._microphone_retry.reset()
        self._jobs.put(lambda: None)  # wakes up _work_until()

    # For the settings window. Any thread.

    def change_settings(self, changes: dict) -> None:
        """Apply settings that were saved, once no dictation is going on.

        A changed Groq key is announced as "groq_key", without its value.
        """
        self._do_when_idle(lambda: self._apply(changes))

    def list_microphones(self, callback: Callable[[list[str]], None]) -> None:
        """Look for microphones. The callback runs on the thread of run()."""

        def find() -> None:
            # Windows only tells about new ones after a restart of the audio system.
            if self._microphone_off:
                self._recorder.find_devices()
            else:
                self._connect_microphone(self._recorder.reopen)
            callback(microphone_names())

        self._do_when_idle(find)

    def capture_key(self, callback: Callable[[str | None], None] | None) -> None:
        """See HotkeyListener.capture()."""
        self._hotkey.capture(callback)

    def words(self) -> tuple[int, int]:
        return self._words.counts()

    @property
    def loading(self) -> Loading | None:
        return next(iter(list(self._loading.values())), None)

    @property
    def notice(self) -> Notice | None:
        return self._notice

    # Applying changes. The thread that called run().

    def _do_when_idle(self, work: Callable[[], None]) -> None:
        self._when_idle.append(work)
        self._jobs.put(lambda: None)  # wakes up _work_until()

    def _do_idle_work(self) -> None:
        while self._when_idle:
            with self._lock:
                if self._state is not State.IDLE:
                    return
                self._changing = True
            try:
                self._when_idle.popleft()()
            except Exception:
                log.exception("Unexpected error")
            finally:
                self._changing = False

    def _apply(self, changes: dict) -> None:
        # The dictionary is read from the file when it is needed.
        fields = {f.name for f in dataclasses.fields(Config)} - {"dictionary"}
        config = self._config = dataclasses.replace(
            self._config, **{k: v for k, v in changes.items() if k in fields}
        )
        log.info("Changed settings: %s", ", ".join(changes))
        if "hotkey" in changes:
            self._hotkey.change(config.hotkey)
        if "preroll_ms" in changes:
            self._recorder.set_preroll(config.preroll_ms)
        if "check_updates" in changes and self.on_updates_setting is not None:
            self.on_updates_setting()
        if "hud_enabled" in changes:
            self._hud = self._link if config.hud_enabled else None
            self._recorder.on_level = self._hud.add_level if self._hud else None
        if "microphone" in changes:
            self._recorder.microphone = config.microphone
            self._notifier.solved("chosen microphone")
            if not self._microphone_off:
                self._connect_microphone(self._recorder.reopen)
        if changes.keys() & {"speech_engine", "groq_speech_model", "groq_key"}:
            self._notifier.solved("Groq speech")
            self._notifier.solved("Groq model retired")
            self._speech = GroqSpeech(
                config.groq_speech_model, config.language,
                on_replaced=self._save_groq_model,
            )
        if changes.keys() & {"speech_engine", "elevenlabs_key"}:
            self._notifier.solved("ElevenLabs")
            self._scribe = Scribe()
        if changes.keys() & {
            "speech_engine", "groq_speech_model", "groq_key", "elevenlabs_key",
            "write_nepali_as",
        }:
            self._announce_engine()
        if changes.keys() & {"clean_up_text", "groq_model", "groq_key"}:
            self._notifier.solved("Groq")
            self._notifier.solved("Groq model retired")
            self._cleaner = Cleaner(
                config.clean_up_text, config.groq_model, self._notifier,
                self._save_groq_model,
            )
            if self._startup is None:
                self._cleaner.check_in_background()
        # During startup, run() is about to load these anyway.
        if self._startup is None:
            if changes.keys() & {"hud_enabled", "live_preview"}:
                self._change_preview()
            if "model" in changes or (
                self._model is None and self._needs_local_model()
            ):
                self._change_model()
        self.on_status()

    def _change_model(self, upgrade_to: str | None = None) -> None:
        """Load the chosen model, or with upgrade_to, move from an old one to it."""
        config, old = self._config, self._model
        name = upgrade_to or config.model
        if name == old:
            self._forget_load("model")
            return

        def use(loaded: transcribe.Loaded) -> None:
            transcribe.use(loaded)
            self._model = name
            if upgrade_to is not None:
                self._finish_upgrade(old)
            else:
                self._tell(f"Now using the {name} model.")
                if old in OLD_MODELS:
                    self._delete_model(old)
            self._check_speed(loaded)

        def failed(error: Exception) -> None:
            if upgrade_to is not None:
                log.warning("Still using the %s model, will try again next time", old)
            elif old is None:
                self._tell(f"The {name} model could not be loaded. {error}")
            else:
                self._undo(
                    "model", name, old,
                    f"The {name} model could not be loaded, so {old} is still used. "
                    f"{error}",
                )

        self._load_later(
            "model", f"the {name} model",
            lambda progress: transcribe.load(
                name, config.language, config.compute_type, progress
            ),
            use, failed,
        )

    def _leave_old_model(self) -> None:
        """An old model that is not even there is not loaded just to be replaced."""
        old = self._config.model
        if old in OLD_MODELS and (
            not transcribe.is_downloaded(old) or not self._needs_local_model()
        ):
            self._finish_upgrade(old)

    def _finish_upgrade(self, old: str) -> None:
        """Save the new model in the config, and delete the old one."""
        self._config = dataclasses.replace(self._config, model=DEFAULT_MODEL)

        def edit(data: dict) -> None:
            if data.get("model") in OLD_MODELS:
                data["model"] = DEFAULT_MODEL

        try:
            update_config(edit, CONFIG_PATH)
        except (ConfigError, OSError, ValueError) as exc:
            log.warning("Could not save the new model in the config: %s", exc)
        self._delete_model(old)
        self._tell(SWITCHED)
        self._notifier.report("switched model", SWITCHED)

    def _save_groq_model(self, setting: str, model: str) -> None:
        """Groq retired a model, and model replaces it: from now on, also after a
        restart. Any thread."""
        self._config = dataclasses.replace(self._config, **{setting: model})
        try:
            update_config(lambda data: data.update({setting: model}), CONFIG_PATH)
            log.info("Saved %s = %s in the config", setting, model)
        except (ConfigError, OSError, ValueError) as exc:
            log.warning("Could not save the new Groq model in the config: %s", exc)

    def _delete_model(self, name: str) -> None:
        try:
            transcribe.delete(name)
        except OSError as exc:
            log.warning("Could not delete the %s model: %s", name, exc)

    def _needs_local_model(self) -> bool:
        """Groq only needs no model here, unless it cannot be used."""
        return self._config.speech_engine != "groq" or not self._speech.has_key()

    def _uses_scribe(self) -> bool:
        return self._config.speech_engine != "local" and self._scribe.has_key()

    def _announce_engine(self) -> None:
        config = self._config
        if self._uses_scribe():
            log.info(
                "Speech: ElevenLabs (%s), for Nepali and English. %s If it fails:",
                SCRIBE_MODEL, SCRIBE_AUDIO_NOTE,
            )
            if config.write_nepali_as == "romanized":
                log.info("Nepali is written in Roman letters")
        if config.speech_engine != "local" and self._speech.has_key():
            log.info("Speech: Groq (%s). %s", config.groq_speech_model, GROQ_AUDIO_NOTE)
        elif config.speech_engine == "local":
            log.info("Speech: on this %s only. Audio is not sent anywhere", COMPUTER)
        else:
            log.info(
                "Speech: on this %s. No Groq key saved, so no audio is sent anywhere",
                COMPUTER,
            )

    def _check_speed(self, loaded: transcribe.Loaded) -> None:
        """Measure once how fast a model is here, and say so if it is too slow."""
        name = getattr(loaded, "name", "")
        if not name or name in OLD_MODELS or name in read_state(_state_path()).get("speed_seconds", {}):
            return
        measure = transcribe.speed_check

        def work() -> None:
            try:
                seconds = measure(loaded)
            except Exception:
                log.exception("The speed check failed")
                return
            log.info(
                "Speed check: %.1f s for %d s of audio with the %s model",
                seconds, transcribe.SPEED_CLIP_SECONDS, name,
            )
            slow = seconds > SLOW_SECONDS and not read_state(_state_path()).get("told_slow")
            uses_online = self._uses_scribe() or (
                self._config.speech_engine != "local" and self._speech.has_key()
            )

            def edit(data: dict) -> None:
                data.setdefault("speed_seconds", {})[name] = round(seconds, 1)
                if slow and not uses_online:
                    data["told_slow"] = True

            try:
                update_state(edit, _state_path())
            except (ConfigError, OSError, ValueError) as exc:
                log.warning("Could not remember the speed check: %s", exc)
                return  # or the message would come every time
            if slow and not uses_online:
                log.warning("%s", SLOW)
                self.on_slow()

        threading.Thread(target=work, name="speed check", daemon=True).start()

    def _change_preview(self) -> None:
        if not self._config.live_preview or self._hud is None:
            self._forget_load("preview")
            self.close_preview()
            return
        if self._preview is not None or "preview" in self._loading:
            return

        def load(progress: Callable[[float], None]):
            if self._config.language.lower() != "en":
                raise ValueError("It only supports English.")
            from .preview import Preview

            return Preview(self._link.post_text, self._preview_failed, progress)

        def use(preview) -> None:
            self._preview = preview
            self._link.preview_on = True
            self._tell("The live preview is ready.")

        def failed(error: Exception) -> None:
            self._undo(
                "live_preview", True, False,
                f"The live preview could not be started, so it is off. {error}",
            )

        self._load_later("preview", "the live preview", load, use, failed)

    def _load_later(
        self,
        kind: str,
        name: str,
        load: Callable[[Callable[[float], None]], Any],
        use: Callable[[Any], None],
        failed: Callable[[Exception], None],
    ) -> None:
        """Load something while dictation goes on with what there is."""
        mark = self._latest[kind] = object()

        def is_latest() -> bool:
            return self._latest.get(kind) is mark

        def progress(share: float) -> None:
            if is_latest():
                self._loading[kind] = Loading(f"Downloading {name}", share)
                self.on_status()

        def work() -> None:
            result = error = None
            try:
                result = load(progress)
            except Exception as exc:
                log.exception("Could not load %s", name)
                error = exc
            self._jobs.put(lambda: finish(result, error))

        def finish(result: Any, error: Exception | None) -> None:
            if not is_latest():  # something else was chosen in the meantime
                if hasattr(result, "close"):
                    result.close()
                return
            self._forget_load(kind)
            use(result) if error is None else failed(error)

        self._loading[kind] = Loading(f"Loading {name}", None)
        self.on_status()
        threading.Thread(target=work, name=f"load {kind}", daemon=True).start()

    def _forget_load(self, kind: str) -> None:
        self._latest.pop(kind, None)
        self._loading.pop(kind, None)
        self.on_status()

    def _undo(self, setting: str, failed_value, old_value, message: str) -> None:
        self._config = dataclasses.replace(self._config, **{setting: old_value})

        def edit(data: dict) -> None:
            if data.get(setting) == failed_value:
                data[setting] = old_value

        try:
            update_config(edit, CONFIG_PATH)
        except (ConfigError, OSError, ValueError) as exc:
            log.warning("Could not set %s back in the config: %s", setting, exc)
        self._tell(message, {setting: old_value})
        self._notifier.solved(setting)  # each attempt deserves an answer
        self._notifier.report(setting, message)

    def _tell(self, text: str, undone: dict | None = None) -> None:
        log.info("%s", text)
        number = self._notice.number + 1 if self._notice else 1
        self._notice = Notice(number, text, undone or {})

    # For the tray. Any thread.

    def status(self) -> Status:
        muted, state = self._muted, self._state
        if state is State.RECORDING:
            return Status(Look.RECORDING, "Recording", muted)
        if state is State.PROCESSING:
            return Status(Look.PROCESSING, "Processing", muted)
        if muted:
            return Status(Look.MUTED, "Muted, the microphone is off", muted)
        missing = self._missing_permissions()
        if missing:
            return Status(Look.MUTED, f"Needs permission: {', '.join(missing)}", muted)
        if not self._microphone_ok:
            return Status(Look.MUTED, "No microphone", muted)
        startup = self._startup
        if startup is not None:
            return Status(Look.PROCESSING, startup.text, muted)
        text = f"Ready. Hold {describe_key(self._config.hotkey)} and speak"
        loading = self.loading
        if loading is not None:
            share = "" if loading.share is None else f": {loading.share:.0%}"
            text += f" ({loading.text.lower()}{share})"
        return Status(Look.IDLE, text, muted)

    def _set_startup(
        self, step: str | None, share: float | None = None, failed: bool = False
    ) -> None:
        self._startup = Startup(step, share, failed) if step is not None else None
        self.on_status()

    def stop(self) -> None:
        """Make run() return once the current dictation is finished."""
        self._stop.set()

    @property
    def stopping(self) -> bool:
        return self._stop.is_set()

    # Live preview. Nothing in here may disturb the dictation itself.

    def _load_preview(self) -> None:
        if self._hud is None:
            log.warning("live_preview needs the HUD, so it is off")
            return
        if self._config.language.lower() != "en":
            log.warning(
                "live_preview only supports English, so it is off (language is %r)",
                self._config.language,
            )
            return
        try:
            from .preview import Preview

            def progress(share: float) -> None:
                self._set_startup(f"Downloading the live preview: {share:.0%}")

            self._set_startup("Loading the live preview")
            self._preview = Preview(
                self._link.post_text, self._preview_failed, progress
            )
            self._link.preview_on = True
        except Exception:
            log.exception("The live preview could not start. Dictation works without it")

    def _preview_failed(self) -> None:
        self._link.preview_on = False
        self._preview = None

    def close_preview(self) -> None:
        preview = self._preview
        if preview is not None:
            self._preview_failed()
            preview.close()

    def _start_preview(self) -> None:
        preview = self._preview
        if preview is not None:
            try:
                preview.start(self._link.recording, self._recorder)
            except Exception:
                log.exception("The live preview failed. Dictation works without it")
                self.close_preview()

    def _stop_preview(self) -> str | None:
        preview = self._preview
        return preview.stop() if preview is not None else None

    # Hook thread: these must stay fast.

    def _on_press(self) -> None:
        with self._lock:
            if self._muted or self._microphone_off or self._changing:
                return
            if self._startup is not None:
                return  # not ready yet
            if self._state is not State.IDLE:
                log.warning("Still busy with the last dictation, key press ignored")
                return
            self._recorder.start()
            self._set_state(State.RECORDING)
            self._start_preview()

    def _on_release(self, held: float) -> None:
        with self._lock:
            if self._state is not State.RECORDING:
                return
            preview_text = self._stop_preview()
            if held * 1000 < self._config.min_hold_ms:
                self._recorder.cancel()
                self._set_state(State.IDLE, f"tap of {_ms(held)} ignored")
                return
            self._set_state(State.PROCESSING, f"key held {_ms(held)}")
            if preview_text is not None:
                log.info("preview: %s", preview_text or "(nothing)", extra=CONSOLE_ONLY)
        self._jobs.put(functools.partial(self._process, time.perf_counter()))

    def _on_cancel(self) -> None:
        with self._lock:
            if self._state is State.RECORDING:
                self._cancel_recording("cancelled by another key or a locked screen")

    def _cancel_recording(self, note: str) -> None:
        """The caller holds the lock."""
        self._stop_preview()
        self._recorder.cancel()
        self._set_state(State.IDLE, note)

    # The thread that called run().

    def _process(self, released_at: float) -> None:
        note, pasted = "failed", False
        try:
            note, pasted = self._dictate(released_at)
        except AudioError as exc:
            log.error("Dictation failed: %s. Reopening the microphone", exc)
            if not self._connect_microphone(self._recorder.reopen):
                log.error("No microphone. Will retry on the next dictation")
        except PasteError as exc:
            log.exception("Dictation failed")
            self._notifier.report("dictation", f"The text was not pasted. {exc}")
        except Exception:
            log.exception("Dictation failed")
            self._notifier.report(
                "dictation", "A dictation failed. The log file has the details."
            )
        else:
            self._notifier.solved("dictation")
        finally:
            with self._lock:
                self._set_state(State.IDLE, note, pasted)

    def _dictate(self, released_at: float) -> tuple[str, bool]:
        """Returns a note for the log, and whether text was pasted."""
        started = time.perf_counter()
        audio = self._recorder.stop()
        if audio.any():
            self._notifier.solved("silence")
        else:
            self._notifier.report(
                "silence",
                "The microphone only delivers silence. Is it muted, or blocked in "
                f"{MICROPHONE_PAGE}?",
            )
        if transcribe.speech_seconds(audio) == 0:
            # Nothing to send to Groq, and Whisper would only invent something.
            log.info("Audio %.1f s, nobody spoke", len(audio) / 16_000)
            return "no speech found", False
        captured = time.perf_counter()
        hint = ""  # Scribe gets none
        heard = self._hear_with_scribe(audio)
        if heard is None:
            hint = self._current_hint()
            heard = self._hear(audio, hint)
        transcribed = time.perf_counter()
        log.info(
            "Audio %.1f s, capture %s, transcription %s",
            len(audio) / 16_000, _ms(captured - started), _ms(transcribed - captured),
        )
        text = cut_runaway(heard.text)
        if text != heard.text:
            log.info("Cut off a word that was repeated without end")
        if not text:
            return "no speech found", False
        hide_in_file(text)
        log.info("Text: %s", text, extra=CONSOLE_ONLY)
        if vocabulary.is_echo(text, hint, heard.no_speech):
            return "only words of the hint, which nobody said", False
        text, _ = self._cleaner.clean(text)
        if not text:
            return "only filler sounds", False
        hide_in_file(text)
        if self._config.write_nepali_as == "romanized" and has_devanagari(text):
            text = self._dictionary.correct(text, only_devanagari=True)
            text = romanize.convert(text, self._dictionary.right_words())
            hide_in_file(text)
        text = self._dictionary.correct(text)
        hide_in_file(text)

        # If the hotkey is down again, it would combine with the paste shortcut.
        if not self._hotkey.wait_until_up(timeout=10):
            log.warning("The hotkey is still held, pasting anyway")
        sent_at = self._injector.paste(text)
        self._words.add(text)
        return f"pasted {_ms(sent_at - released_at)} after release", True

    def _current_hint(self) -> str:
        words = tuple(self._dictionary.right_words())
        exact = transcribe.in_use() is not None  # counts with the real tokenizer
        if self._hint is None or self._hint[0] != (words, exact):
            hint = vocabulary.build_hint(words, transcribe.count_tokens)
            self._hint = ((words, exact), hint)
        return self._hint[1]

    def _hear_with_scribe(self, audio) -> transcribe.Heard | None:
        """None if there is no ElevenLabs key, or if it fails. Then English is left."""
        if self._config.speech_engine == "local":
            return None
        started = time.perf_counter()
        try:
            heard = self._scribe.hear(audio)
        except Skipped as exc:
            if self._scribe.has_key():
                log.info("ElevenLabs skipped: %s", exc)
            return None
        except ProviderError as exc:
            log.warning("ElevenLabs failed: %s", exc)
            self._notifier.report("ElevenLabs", failure_message(exc))
            return None
        except Exception as exc:
            log.warning("ElevenLabs failed: %s", type(exc).__name__)
            self._notifier.report(
                "ElevenLabs", failure_message(ProviderError("unexpected error"))
            )
            return None
        self._notifier.solved("ElevenLabs")
        log.info(
            "Speech: ElevenLabs %s, %s", SCRIBE_MODEL, _ms(time.perf_counter() - started)
        )
        return heard

    def _hear(self, audio, hint: str) -> transcribe.Heard:
        """English only. With Groq if it can, else here. Logs which one it was, and how long it took."""
        config = self._config
        why_not_groq = None
        if config.speech_engine != "local":
            started = time.perf_counter()
            try:
                heard = self._speech.hear(audio, hint)
            except Skipped as exc:
                if config.speech_engine == "groq" or self._speech.has_key():
                    why_not_groq = str(exc)
            except ProviderError as exc:
                why_not_groq = f"Groq failed: {exc}"
                if exc.needs_user:
                    self._notifier.report(*notice("Groq speech", exc))
            except Exception as exc:
                why_not_groq = f"Groq failed: {type(exc).__name__}: {exc}"
            else:
                self._notifier.solved("Groq speech")
                log.info(
                    "Speech: Groq %s, %s", self._speech.model,
                    _ms(time.perf_counter() - started),
                )
                return heard
        started = time.perf_counter()
        loaded = self._local_model()
        heard = transcribe.hear(audio, hint, loaded)
        log.info(
            "Speech: %s on this %s, %s%s", self._model, COMPUTER,
            _ms(time.perf_counter() - started),
            f" (instead of Groq: {why_not_groq})" if why_not_groq else "",
        )
        return heard

    def _local_model(self) -> transcribe.Loaded:
        """The model here. With Groq only, it is loaded when Groq fails the first time."""
        loaded = transcribe.in_use()
        if loaded is None:
            config = self._config
            log.warning("Loading the %s model, because Groq could not be used", config.model)
            self._notifier.report(
                "model", f"Groq could not be used, so the speech model on this {COMPUTER} "
                "is being loaded. This dictation takes longer.",
            )
            loaded = transcribe.load(config.model, config.language, config.compute_type)
            transcribe.use(loaded)
            self._model = config.model
            self._notifier.solved("model")
        return loaded

    def _set_state(self, new: State, note: str = "", pasted: bool = False) -> None:
        """Change state and log it. The caller holds the lock."""
        now = time.perf_counter()
        log.info(
            "%s -> %s after %s%s",
            self._state.value, new.value, _ms(now - self._state_since),
            f" ({note})" if note else "",
        )
        self._state = new
        self._state_since = now
        if self._hud is not None:
            if new is State.RECORDING:
                self._hud.post(HudState.LISTENING)
            elif new is State.PROCESSING:
                self._hud.post(HudState.PROCESSING)
            else:
                self._hud.post(HudState.DONE if pasted else HudState.HIDDEN)
        self.on_status()


def _state_path():
    """Next to the config file, wherever that is."""
    return CONFIG_PATH.with_name("state.json")


def _run_with_ui(
    config: Config, with_tray: bool, has_console: bool, show_settings: bool = False
) -> None:
    """Run the UI on this thread, the main one, and dictation on another."""
    link = HudLink()
    notifier = Notifier()
    app = App(config, link, notifier, keep_running=with_tray)
    on_quit_request(app.stop)
    hud = tray = None
    try:
        # With a tray this is also the event loop, even if the HUD is never shown.
        hud = create_hud(link)
    except NoHudError as exc:
        log.info("%s. Dictation works without it", exc)
    except Exception:
        log.exception("The HUD could not start. Dictation works without it")
    settings = None
    if sys.platform == "linux":
        settings = _create_settings(app, link, hud)
        on_open_settings_request(lambda: link.post_action(settings.open))
        log.info("To open the settings, start Kurakani once more while it runs")
        settings.start(app._needs_local_model(), show_settings)
        if with_tray:
            tray = _start_tray(app, link, notifier, settings, has_console)
            app.on_slow = lambda: tray and tray.notify(SLOW)
    elif with_tray:
        settings = _create_settings(app, link, hud)
        tray = _start_tray(app, link, notifier, settings, has_console)

        def offer_groq() -> None:
            if ask(SLOW, "Open the Groq settings"):
                link.post_action(lambda: settings.open("Groq"))

        app.on_slow = lambda: threading.Thread(
            target=offer_groq, name="slow message", daemon=True
        ).start()
        if sys.platform == "win32" and hud is not None:
            from .welcome_window import show_if_new

            show_if_new(app, hud.root, settings.open)
        elif sys.platform == "darwin":
            settings.start()

    checker = _start_update_check(app, tray)
    errors: list[BaseException] = []

    def work() -> None:
        try:
            init_thread()
            app.run()
        except BaseException as exc:
            errors.append(exc)

    def interrupt(*_) -> None:
        app.stop()
        # A second Ctrl+C does not wait for the current dictation.
        signal.signal(signal.SIGINT, signal.default_int_handler)

    def should_stop() -> bool:
        if not app.stopping and worker.is_alive():
            return False
        if settings is not None:
            settings.close()  # an open question in it would hold up the event loop
        return True

    # An exception raised by Ctrl+C would get lost inside the UI toolkit.
    signal.signal(signal.SIGINT, interrupt)
    worker = threading.Thread(target=work, name="dictation", daemon=True)
    worker.start()
    try:
        if hud is not None:
            hud.run(should_stop)
    except Exception:
        log.exception("The HUD crashed. Dictation keeps working without it")
        app.close_preview()  # nobody would see it
        if settings is not None:
            settings.lost_ui()
    finally:
        if hud is not None:
            hud.close()

    while worker.is_alive():
        if app.stopping:
            # Let a running paste restore the clipboard, but do not wait for a
            # model download.
            worker.join(timeout=3)
            break
        link.run_actions()
        worker.join(timeout=0.1)
    if hud is None and settings is not None:
        settings.close()  # otherwise should_stop() did
    checker.stop()
    if tray is not None:
        tray.stop()
    if errors:
        raise errors[0]
    log.info("Bye")


def _start_update_check(app: App, tray) -> updates.Checker:
    def found(release: updates.Release, first: bool) -> None:
        if tray is None:
            return  # logged, which is all there is without an icon
        tray.show_update(
            f"Update available: version {release.version}",
            lambda: updates.open_page(release),
        )
        if first:
            tray.notify(updates.message(release))

    checker = updates.Checker(lambda: app.checks_updates, found, _state_path())
    app.on_updates_setting = checker.setting_changed
    checker.start()
    return checker


def _create_settings(app: App, link: HudLink, hud):
    if sys.platform == "win32":
        from .settings_window import WindowOpener

        return WindowOpener(app, link, hud.root if hud is not None else None)
    from .settings_process import ProcessOpener

    return ProcessOpener(app, link)


def _start_tray(
    app: App, link: HudLink, notifier: Notifier, settings, has_console: bool
) -> Any:
    def crashed() -> None:
        if not has_console:
            # There would be no way left to see or quit the app.
            link.post_action(app.stop)

    def quit_app() -> None:
        settings.before_quit(app.stop)

    try:
        if sys.platform == "darwin":
            from .tray_macos import MacTray

            tray = MacTray(
                app.status, link.post_action, app.toggle_mute, settings.open,
                settings.open_welcome, lambda: show_in_finder(LOG_PATH), quit_app,
            )
        elif sys.platform == "linux":
            from .tray_linux import LinuxTray

            tray = LinuxTray(
                app.status, link.post_action, app.toggle_mute, settings.open, quit_app
            )
        else:
            from .tray import Tray

            tray = Tray(
                app.status, link.post_action, app.toggle_mute, settings.open,
                quit_app, on_crash=crashed,
            )
        tray.start()
    except Exception:
        if not has_console:
            raise
        log.exception("The tray icon could not start. Ctrl+C quits")
        return None
    app.on_status = tray.refresh
    if sys.platform == "darwin":
        # macOS may hide notifications, so a missing permission also gets a window.
        def show(message: str) -> None:
            tray.notify(message)
            link.post_action(settings.open_if_not_allowed)

        notifier.show_with(show)
    else:
        notifier.show_with(tray.notify)
    tray.refresh()
    return tray


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="kurakani", allow_abbrev=False)
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--set-groq-key", action="store_true",
        help="ask for a Groq API key and save it in the system keychain",
    )
    group.add_argument(
        "--remove-groq-key", action="store_true", help="delete the saved key"
    )
    group.add_argument(
        "--add-word", nargs=2, metavar=("WRONG", "RIGHT"),
        help="add a correction to the dictionary, or update it",
    )
    group.add_argument(
        "--remove-word", metavar="WRONG", help="remove a correction"
    )
    group.add_argument(
        "--list-words", action="store_true", help="show all corrections"
    )
    group.add_argument("--version", action="version", version=__version__)
    group.add_argument(
        "--compare", action="store_true", help=argparse.SUPPRESS,  # for developers
    )
    group.add_argument(
        "--self-test", metavar="FILE",
        help="check that all parts are there, and write the result to a file",
    )
    group.add_argument(
        "--delete-user-data", action="store_true",
        help="delete the settings, the saved key, the logs and the models",
    )
    if sys.platform == "linux":
        group.add_argument("--quit", action="store_true", help="quit the running Kurakani")
        parser.add_argument(
            "--settings", action="store_true",
            help="open the settings too, as the app menu does",
        )
    parser.add_argument(
        "--data-dir", metavar="FOLDER",
        help="keep settings, models and logs in this folder, to try the app as a new user",
    )
    parser.add_argument(
        "--no-tray", action="store_true", help="run without the tray icon"
    )
    arguments, extra = parser.parse_known_args()
    if extra:
        # Do not repeat them: one might be the key.
        parser.error(
            "unknown extra arguments. Put quotes around words that belong together. "
            "--set-groq-key asks for the key"
        )
    if arguments.data_dir is not None and DATA_DIR is None:
        parser.error("--data-dir needs a folder")  # and not the normal setup instead
    return arguments


def _end_soon() -> None:
    """Make sure that nothing stuck in a library keeps the process alive."""
    nowhere = os.open(os.devnull, os.O_WRONLY)
    faulthandler.dump_traceback_later(EXIT_SECONDS, exit=True, file=nowhere)


def main() -> int:
    has_console = ensure_streams()
    arguments = _parse_arguments()
    if arguments.self_test:
        from . import selftest

        return selftest.run(arguments.self_test)
    if arguments.delete_user_data:
        from .user_data import delete_user_data

        return delete_user_data()
    if not has_console and (
        arguments.set_groq_key or arguments.list_words or arguments.compare
    ):
        show_message("This needs a console. You can do it in the settings instead.")
        return 1
    try:
        if arguments.set_groq_key:
            return set_groq_key()
        if arguments.remove_groq_key:
            return remove_groq_key()
        if arguments.add_word is not None:
            return add_word(*arguments.add_word)
        if arguments.remove_word is not None:
            return remove_word(arguments.remove_word)
        if arguments.list_words:
            return list_words()
        if arguments.compare:
            from .compare import run

            return run()
    except KeyboardInterrupt:
        print("\nCancelled")
        return 1

    if is_misplaced():
        show_message(
            "Please move Kurakani to your Applications folder first, then open it "
            "from there.\n\nIn the window of the disk image, drag the Kurakani icon "
            "onto the Applications folder."
        )
        return 1
    lock_file = LOG_PATH.with_name("running.lock")
    if sys.platform == "linux" and arguments.quit:
        running = not claim_single_copy(lock_file) and quit_running_copy(lock_file)
        print("Kurakani quits." if running else "Kurakani is not running.")
        return 0 if running else 1
    if not arguments.no_tray:
        update_login_start()
    on_open_settings_request(None)  # until there are windows to open
    if not claim_single_copy(lock_file):
        if open_settings_of_running_copy(lock_file):
            print("Kurakani is already running. Its settings are opening.")
            return 0
        place = "menu bar" if sys.platform == "darwin" else "system tray"
        message = f"Kurakani is already running. Look for its icon in the {place}."
        print(message) if has_console else show_message(message)
        return 1

    failure = None
    log_listener = start_logging(LOG_PATH, has_console)
    try:
        log.info("Log: %s", LOG_PATH)
        config = load_config()
        log.info("Config: %s", CONFIG_PATH)
        # On macOS the hotkey needs the event loop of the UI in any case. On Linux it
        # opens the settings.
        if config.hud_enabled or not arguments.no_tray or sys.platform != "win32":
            show_settings = sys.platform == "linux" and arguments.settings
            _run_with_ui(config, not arguments.no_tray, has_console, show_settings)
        else:
            App(config).run()
    except KeyboardInterrupt:
        log.info("Bye")
    except (ConfigError, AudioError, ValueError) as exc:
        log.error("%s", exc)
        failure = str(exc)
    except Exception as exc:
        log.exception("Kurakani could not continue")
        failure = f"{type(exc).__name__}: {exc}"
    finally:
        log_listener.stop()

    if failure is not None and not has_console:
        show_message(f"Kurakani could not start or had to stop.\n\n{failure}\n\nLog: {LOG_PATH}")
    _end_soon()
    return 0 if failure is None else 1


if __name__ == "__main__":
    sys.exit(main())
