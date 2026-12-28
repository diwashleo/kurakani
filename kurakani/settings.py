"""What the settings window knows and does, without any of its looks."""

import re
import sys
from collections.abc import Iterable
from pathlib import Path

from . import cleanup, desktop, scribe
from .config import CONFIG_PATH, ConfigError, load_config, update_config
from .dictionary import key_of, problem_with

# Name, approximate download size, what it is for.
MODELS = {
    "large-v3-turbo": ("1.6 GB", "Recommended"),
    "small": ("480 MB", "Only for very slow computers"),
}
ENGINES = {
    "auto": "Automatic (recommended)",
    "groq": "Groq only",
    "local": f"On this {desktop.COMPUTER} only",
}
NEPALI_LETTERS = {
    "romanized": "Romanized (namaste)",
    "devanagari": "Devanagari (नमस्ते)",
}
ELEVENLABS_PAGE = "https://elevenlabs.io/app/developers/api-keys"
GROQ_PAGE = "https://console.groq.com/keys"
GROQ_AUDIO_NOTE = "Your audio is sent to Groq for better accuracy."

# Settings that live in the config file.
IN_CONFIG = (
    "hotkey", "preroll_ms", "hud_enabled", "live_preview", "check_updates", "microphone", "model",
    "speech_engine", "write_nepali_as", "groq_speech_model", "clean_up_text", "groq_model", "dictionary",
)


# --- The hotkey -----------------------------------------------------------------

_KEY_NAMES = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift"}
if sys.platform == "darwin":
    _KEY_NAMES |= {"ctrl": "Control", "alt": "Option", "cmd": "Command"}
    HOTKEYS = "Control, Option, Command, Shift or F1-F20"
else:
    _KEY_NAMES |= {"cmd": "Super" if sys.platform == "linux" else "Windows"}
    HOTKEYS = "Ctrl, Alt, Shift or F1-F24"


def describe_key(name: str) -> str:
    """ "ctrl_r" becomes "Right Ctrl". """
    name = name.lower().replace("alt_gr", "alt_r")
    base, _, side = name.partition("_")
    if base in _KEY_NAMES:
        if not side and base in ("shift", "cmd"):
            side = "l"  # pynput has no other name for the left ones
        prefix = {"l": "Left ", "r": "Right "}.get(side, "")
        return prefix + _KEY_NAMES[base]
    return name.replace("_", " ").title()


def hotkey_problem(name: str | None) -> str | None:
    """Why a key cannot be the hotkey. The name is None for letters and the like."""
    if name is not None:
        if name.partition("_")[0] in _KEY_NAMES or re.fullmatch(r"f\d+", name):
            return None
        if name in ("space", "enter", "esc"):
            shown = {"esc": "Escape"}.get(name, name.title())
            return f"{shown} is needed for other things. Press {HOTKEYS}."
        return f"That key is not supported. Press {HOTKEYS}."
    return f"You need letters, numbers and symbols for typing. Press {HOTKEYS}."


# --- The dictionary -------------------------------------------------------------

Row = tuple[str, str]  # wrong, right


def row_problem(row: Row, others: Iterable[Row]) -> str | None:
    """Why a row cannot be added to the others."""
    wrong, right = row
    if not wrong.strip() or not right.strip():
        return "Please fill in both fields."
    if problem_with({"wrong": wrong, "right": right}) is not None:
        return "The first field needs at least one letter or number."
    for other, _ in others:
        if key_of(other) == key_of(wrong):
            return f'"{other}" is already in the dictionary.'
    return None


def merge_rows(entries: list, before: Iterable[Row], after: Iterable[Row]) -> list:
    """Make the edits that lead from one table to the other in the entries.

    Entries that were added elsewhere in the meantime stay, and so does anything
    in them that the table does not show.
    """
    old = {key_of(row[0]): row for row in before}
    new = {key_of(row[0]): row for row in after}
    edited = {key: row for key, row in new.items() if old.get(key) != row}

    result, seen = [], set()
    for entry in entries:
        key = key_of(entry["wrong"]) if problem_with(entry) is None else None
        seen.add(key)
        if key in edited:
            result.append(entry | dict(zip(("wrong", "right"), edited[key])))
        elif key in new or key not in old:
            result.append(entry)
    result += [
        {"wrong": wrong, "right": right}
        for key, (wrong, right) in edited.items() if key not in seen
    ]
    return result


# --- The form -------------------------------------------------------------------


class Form:
    """The values in the window, next to the ones that are saved."""

    def __init__(self, saved: dict, has_key: bool, has_elevenlabs_key: bool = False):
        self._saved = dict(saved)
        self._values = dict(saved)
        # Whether a key is in the keychain.
        self.has_key = has_key  # for Groq
        self.has_elevenlabs_key = has_elevenlabs_key

    def __getitem__(self, name: str):
        return self._values[name]

    def __setitem__(self, name: str, value) -> None:
        self._values[name] = value

    def changes(self) -> dict:
        return {k: v for k, v in self._values.items() if v != self._saved[k]}

    def saved_value(self, name: str):
        return self._saved[name]

    def was_saved(self, name: str) -> None:
        self._saved[name] = self._values[name]

    def changed_elsewhere(self, name: str, value) -> bool:
        """Take over a new saved value. Returns whether the shown value changed."""
        untouched = self._values[name] == self._saved[name]
        self._saved[name] = value
        if untouched:
            self._values[name] = value
        return untouched


def read_form(path: Path = CONFIG_PATH) -> Form:
    """Raises ConfigError if the config file has a mistake."""
    config = load_config(path)
    values = {name: getattr(config, name) for name in IN_CONFIG}
    values["dictionary"] = [
        (entry["wrong"], entry["right"])
        for entry in (config.dictionary if isinstance(config.dictionary, list) else [])
        if problem_with(entry) is None
    ]
    values |= {
        "login_start": desktop.starts_on_login(),
        "groq_key": "",  # a new key. The saved one never gets in here
        "remove_key": False,
        "elevenlabs_key": "",  # the same
        "remove_elevenlabs_key": False,
    }
    return Form(values, cleanup.has_groq_key(), scribe.has_key())


def _chosen(form: Form, only: Iterable[str] | None) -> dict:
    return {k: v for k, v in form.changes().items() if only is None or k in only}


def problem_in(form: Form, only: Iterable[str] | None = None) -> str | None:
    """Why the form, or only some of it, cannot be saved."""
    changes = _chosen(form, only)
    if changes.get("groq_key") and not cleanup.looks_like_key(changes["groq_key"]):
        return (
            "That does not look like a Groq API key. Copy the whole key. It starts with gsk_."
        )
    if changes.get("elevenlabs_key") and not scribe.is_key(changes["elevenlabs_key"]):
        return (
            "That is not an ElevenLabs API key: they start with sk_. Copy the key that "
            "is shown when you create it, not its ID."
        )
    return None


def save(
    form: Form, path: Path = CONFIG_PATH, only: Iterable[str] | None = None
) -> tuple[dict, list[str]]:
    """Save what was changed, and only that. With only, just the settings in it.

    Returns the changes that the app has to apply, and what went wrong. The app
    is told that the API key changed, not what it is.
    """
    changes = _chosen(form, only)
    done, errors = {}, []

    in_config = {k: v for k, v in changes.items() if k in IN_CONFIG}
    if in_config:
        def edit(data: dict) -> None:
            for name, value in in_config.items():
                if name != "dictionary":
                    data[name] = value
                    continue
                entries = data.get("dictionary", [])
                if not isinstance(entries, list):
                    raise ConfigError('"dictionary" in the config file must be a list')
                data[name] = merge_rows(entries, form.saved_value(name), value)

        try:
            update_config(edit, path)
        except (ConfigError, OSError, ValueError) as exc:
            errors.append(f"The settings were not saved. {exc}")
        else:
            for name in in_config:
                form.was_saved(name)
            done |= in_config

    for name, remove_name, flag, store, delete in (
        ("groq_key", "remove_key", "has_key",
         cleanup.save_groq_key, cleanup.delete_groq_key),
        ("elevenlabs_key", "remove_elevenlabs_key", "has_elevenlabs_key",
         scribe.save_key, scribe.delete_key),
    ):
        key = changes.get(name)
        if not key and not changes.get(remove_name):
            continue
        try:
            store(key) if key else delete()
        except Exception as exc:
            detail = str(exc).replace(key, "[API key]") if key else str(exc)
            errors.append(f"The API key was not changed. {detail}")
        else:
            setattr(form, flag, bool(key))
            form[name], form[remove_name] = "", False
            done[name] = True

    if "login_start" in changes:
        try:
            desktop.set_start_on_login(changes["login_start"])
        except OSError as exc:
            errors.append(f"Start on login was not changed. {exc}")
        else:
            form.was_saved("login_start")
    return done, errors
