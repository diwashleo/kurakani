"""The Nepali test tool, for developers. Not part of the app.

    python -m tools.nepali --record-nepali [--set new] [--redo holdout-03]
    python -m tools.nepali --import-nepali FOLDER --speaker NAME
    python -m tools.nepali --import-fleurs [--count 150]
    python -m tools.nepali --prepare-models
    python -m tools.nepali --compare-nepali
    python -m tools.nepali --status

See tools/nepali/README.md.
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

from .storage import data_folder, list_recordings, safe_name


def main() -> int:
    for stream in (sys.stdout, sys.stderr):  # Devanagari in any console
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m tools.nepali", description=__doc__.split("\n")[0])
    task = parser.add_mutually_exclusive_group(required=True)
    task.add_argument("--record-nepali", action="store_true", help="record the test sentences")
    task.add_argument("--import-nepali", metavar="FOLDER", help="import recordings friends sent")
    task.add_argument("--import-fleurs", action="store_true", help="add voices from the FLEURS Nepali test set")
    task.add_argument("--prepare-models", action="store_true", help="download and convert the models")
    task.add_argument("--compare-nepali", action="store_true", help="hear all recordings and write the report")
    task.add_argument("--status", action="store_true", help="show the recordings and models so far")
    task.add_argument("--save-elevenlabs-key", action="store_true",
                      help="keep an ElevenLabs API key in the OS keychain (typing hidden)")
    task.add_argument("--scribe", action="store_true",
                      help="send every recording to ElevenLabs Scribe, in two settings")
    task.add_argument("--groq-speech", action="store_true",
                      help="send the FLEURS clips (only those) to Groq's cloud Whisper")
    parser.add_argument("--speaker", help="the speaker's name")
    parser.add_argument("--again", action="store_true", help="record sentences that were recorded before")
    parser.add_argument("--set", choices=["first", "new"], default="first",
                        help="which sentences to record: the first 50 or the new 25")
    parser.add_argument("--redo", help="record only these sentences again, separated by commas")
    parser.add_argument("--models", help="only these models, separated by commas")
    parser.add_argument(
        "--convert", default="list",
        help="put English words back in English letters: list, groq, list,groq or none",
    )
    parser.add_argument("--fresh", action="store_true", help="hear every recording again")
    parser.add_argument(
        "--count", type=int, default=None, help="how many FLEURS clips (default 150, 0 for all 726)"
    )
    parser.add_argument("--yes", action="store_true", help="download without asking")
    parser.add_argument("--folder", help="where recordings, models and reports are kept")
    arguments = parser.parse_args()

    try:
        folder = data_folder(arguments.folder)
    except ValueError as exc:
        parser.error(str(exc))
    only = [m.strip() for m in arguments.models.split(",")] if arguments.models else None
    try:
        if arguments.record_nepali:
            from .recording import record

            redo = [i.strip() for i in arguments.redo.split(",")] if arguments.redo else None
            return record(folder, arguments.speaker, arguments.again, arguments.set, redo)
        if arguments.import_nepali:
            from .importing import import_folder
            from .sentences import read_sentences

            source = Path(arguments.import_nepali)
            if not source.is_dir():
                parser.error(f"{source} is not a folder")
            speaker = safe_name(arguments.speaker or source.name)
            return import_folder(source, folder, speaker, read_sentences())
        if arguments.import_fleurs:
            from .fleurs import DEFAULT_COUNT, import_fleurs

            count = DEFAULT_COUNT if arguments.count is None else arguments.count
            return import_fleurs(folder, count, arguments.yes)
        if arguments.prepare_models:
            from .models import prepare

            return prepare(folder, arguments.yes, only)
        if arguments.compare_nepali:
            from .compare import compare

            ways = tuple(w.strip().lower() for w in arguments.convert.split(",") if w.strip())
            unknown = [w for w in ways if w not in ("list", "groq", "none")]
            if unknown:
                parser.error(f"--convert: unknown {', '.join(unknown)}. Use list, groq or none.")
            return compare(folder, only, arguments.fresh, tuple(w for w in ways if w != "none"))
        if arguments.save_elevenlabs_key:
            from .scribe import save_key

            return save_key()
        if arguments.scribe:
            from .scribe import scribe

            return scribe(folder, arguments.fresh)
        if arguments.groq_speech:
            from .groq_speech import groq_speech

            return groq_speech(folder, arguments.fresh)
        return status(folder)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 1


def status(folder: Path) -> int:
    from .models import MODELS, ready_models

    recordings = list_recordings(folder)
    print(f"Folder: {folder}\n")
    by_speaker = Counter(r.speaker for r in recordings)
    for speaker, count in sorted(by_speaker.items()):
        groups = Counter(r.group for r in recordings if r.speaker == speaker)
        print(f"{speaker}: {count} recordings ({', '.join(f'{g} {n}' for g, n in sorted(groups.items()))})")
    if not recordings:
        print("No recordings yet.")
    ready = ready_models(folder)
    print("\nModels: " + ", ".join(f"{s.name} {'ready' if s.name in ready else 'not prepared'}" for s in MODELS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
