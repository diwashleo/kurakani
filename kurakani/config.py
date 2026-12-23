"""User configuration, stored as JSON in the OS config directory."""

import json
import logging
import os
import sys
import threading
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from platformdirs import user_cache_dir, user_config_dir, user_log_dir

log = logging.getLogger(__name__)

APP_NAME = "kurakani"


def _data_dir() -> Path | None:
    """The folder given with --data-dir.

    Looked up here, because the paths below are needed before main() reads the
    other arguments.
    """
    for argument, value in zip(sys.argv[1:], [*sys.argv[2:], ""]):
        if argument.startswith("--data-dir="):
            value = argument.partition("=")[2]
        elif argument != "--data-dir":
            continue
        return Path(value).resolve() if value else None
    return None


# Set to try Kurakani as a new user. Nothing of the normal setup is used then.
DATA_DIR = _data_dir()

if DATA_DIR is not None:
    CONFIG_PATH = DATA_DIR / "config.json"
    MODEL_DIR = DATA_DIR / "Cache" / "models"
    LOG_PATH = DATA_DIR / "Logs" / "kurakani.log"
else:
    CONFIG_PATH = Path(user_config_dir(APP_NAME, appauthor=False)) / "config.json"
    MODEL_DIR = Path(user_cache_dir(APP_NAME, appauthor=False)) / "models"
    LOG_PATH = Path(user_log_dir(APP_NAME, appauthor=False)) / "kurakani.log"


# What the app remembers for itself, such as messages already shown.
STATE_PATH = CONFIG_PATH.with_name("state.json")

_file_lock = threading.Lock()

# Automatic uses Groq if a key is saved, and the local model otherwise.
SPEECH_ENGINES = ("auto", "groq", "local")
# How Nepali is written: नमस्ते or namaste.
NEPALI_LETTERS = ("devanagari", "romanized")
DEFAULT_MODEL = "large-v3-turbo"
# Too inaccurate. A config that names one is moved to DEFAULT_MODEL.
OLD_MODELS = ("tiny", "base", "medium")


class ConfigError(Exception):
    """The config file is unreadable or holds an invalid value."""


@dataclass
class Config:
    # A pynput key name ("ctrl_r", "alt_r", "f9", ...) or a single character.
    hotkey: str = "alt_r" if sys.platform == "darwin" else "ctrl_r"
    preroll_ms: int = 500
    min_hold_ms: int = 300
    # The name of the microphone. Empty means the system default.
    microphone: str = ""
    model: str = DEFAULT_MODEL
    language: str = "en"
    compute_type: str = "int8"
    # Wait before pasting, so the target app has settled focus.
    paste_delay_ms: int = 50
    # Wait after pasting, before the old clipboard is put back.
    restore_delay_ms: int = 500
    # The small overlay shown while dictating.
    hud_enabled: bool = True
    # Show provisional English text in the overlay while speaking.
    live_preview: bool = False
    # Look for a newer version on GitHub at startup and once a day.
    check_updates: bool = True
    # Clean up the text before pasting: with Groq if a key is saved, else by rules.
    clean_up_text: bool = True
    # What turns speech into text: one of SPEECH_ENGINES.
    speech_engine: str = "auto"
    # How Nepali is written: one of NEPALI_LETTERS.
    write_nepali_as: str = "devanagari"
    groq_speech_model: str = "whisper-large-v3-turbo"
    groq_model: str = "openai/gpt-oss-20b"
    # Corrections made just before pasting. The examples show the format.
    dictionary: list[dict[str, str]] = field(
        default_factory=lambda: [
            {"wrong": "pie torch", "right": "PyTorch"},
            {"wrong": "cloud code", "right": "Claude Code"},
        ]
    )


def load_config(path: Path = CONFIG_PATH) -> Config:
    """Read the config. Settings missing from the file are added to it."""
    if not path.exists():
        config = Config()
        path.parent.mkdir(parents=True, exist_ok=True)
        write_data(path, asdict(config))
        return config

    data = read_data(path)
    _update_old_settings(data, path)
    known = {f.name: f.type for f in fields(Config)}
    for name in data.keys() - known.keys():
        log.warning("Ignoring unknown config setting %r in %s", name, path)
    values = {name: value for name, value in data.items() if name in known}

    for name, value in values.items():
        if name == "dictionary":
            continue  # a mistake in it must not stop the app: see dictionary.py
        if known[name] is int:
            # bool is a subclass of int, so compare the exact type.
            if type(value) is not int or not 0 <= value <= 10_000:
                raise ConfigError(
                    f"{name} in {path} must be a whole number from 0 to 10000"
                )
        elif known[name] is bool:
            if type(value) is not bool:
                raise ConfigError(f"{name} in {path} must be true or false")
        elif name == "microphone" and value == "":
            continue
        elif not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{name} in {path} must be a non-empty string")
    config = Config(**values)
    if config.speech_engine not in SPEECH_ENGINES:
        raise ConfigError(
            f"speech_engine in {path} must be one of: {', '.join(SPEECH_ENGINES)}"
        )

    if config.write_nepali_as not in NEPALI_LETTERS:
        raise ConfigError(
            f"write_nepali_as in {path} must be one of: {', '.join(NEPALI_LETTERS)}"
        )

    missing = {k: v for k, v in asdict(config).items() if k not in data}
    if missing:
        try:
            write_data(path, data | missing)
            log.info("Added new settings to the config: %s", ", ".join(missing))
        except OSError as exc:
            log.warning("Could not add new settings to %s: %s", path, exc)
    return config


def _update_old_settings(data: dict, path: Path) -> None:
    """Settings of earlier versions. Changes nothing else in the file.

    cleanup_tier became clean_up_text, in the same place. Only "off" turns it off.
    """
    if "cleanup_tier" not in data and "ollama_model" not in data:
        return
    new = {}
    for name, value in data.items():
        if name == "cleanup_tier":
            if "clean_up_text" not in data:
                new["clean_up_text"] = value != "off"
        elif name != "ollama_model":
            new[name] = value
    data.clear()
    data.update(new)
    try:
        write_data(path, data)
        log.info("Updated the cleanup setting in the config")
    except OSError as exc:
        log.warning("Could not update the cleanup setting in %s: %s", path, exc)


def read_data(path: Path) -> dict:
    """The settings as they are in the file, not checked."""
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc
    try:
        # utf-8-sig also accepts the BOM that some Windows editors add.
        data = json.loads(content.decode("utf-8-sig"))
    except UnicodeDecodeError as exc:
        line = exc.object.count(b"\n", 0, exc.start) + 1
        raise ConfigError(
            f"Mistake in {path}, line {line}: the file is not saved as UTF-8"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ConfigError(
            f"Mistake in {path}, line {exc.lineno} or just before it: {exc.msg}"
        ) from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a JSON object: {{ ... }}")
    return data


def read_state(path: Path | None = None) -> dict:
    """Empty if there is nothing yet, or if the file is damaged."""
    try:
        return read_data(path or STATE_PATH)
    except ConfigError:
        return {}


def update_state(edit: Callable[[dict], None], path: Path | None = None) -> None:
    path = path or STATE_PATH
    with _file_lock:
        data = read_state(path)
        edit(data)
        path.parent.mkdir(parents=True, exist_ok=True)
        write_data(path, data)


def update_config(edit: Callable[[dict], None], path: Path = CONFIG_PATH) -> None:
    """Change some settings in the file, keeping whatever else is in it."""
    with _file_lock:
        data = read_data(path)
        edit(data)
        write_data(path, data)


def write_data(path: Path, data: dict) -> None:
    # Through a temporary file, so a crash cannot leave half a config behind.
    temporary = path.with_suffix(".tmp")
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
