"""--compare-nepali: every recording through every model, then the report."""

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .models import BASELINE, MODELS, folder_size, model_info, ready_models
from .report import FLEURS, score, write_report
from .storage import PROJECT, list_recordings


def _stamp(wav: Path) -> str:
    """Changes when the recording is replaced, so that it is heard again."""
    status = wav.stat()
    return f"{status.st_size}-{status.st_mtime_ns}"


def compare(
    folder: Path, only: list[str] | None, fresh: bool, convert: tuple[str, ...] = ("list",),
) -> int:
    if importlib.util.find_spec("psutil") is None:
        print("The developer packages are missing. Install requirements-nepali-dev.txt first.")
        return 1
    recordings = list_recordings(folder)
    if not recordings:
        print(f"No recordings in {folder / 'recordings'} yet. Use --record-nepali first.")
        return 1
    ready = ready_models(folder)
    wanted = [s.name for s in MODELS if not only or s.name in only]
    missing = [name for name in wanted if name not in ready]
    if missing:
        print(f"Not prepared yet, so left out: {', '.join(missing)}. Use --prepare-models.")
    models = [name for name in wanted if name in ready]
    if not models:
        return 1

    results_dir = folder / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    rows, memory, details, heard = [], {}, {}, {}
    for name in models:
        cache_path = results_dir / f"{name}.json"
        cache = (
            json.loads(cache_path.read_text("utf-8"))
            if cache_path.exists() and not fresh else {"results": {}}
        )
        jobs = [
            {"key": r.key, "wav": str(r.wav), "language": r.language, "stamp": _stamp(r.wav)}
            for r in recordings
            if cache["results"].get(r.key, {}).get("stamp") != _stamp(r.wav)
        ]
        if jobs:
            print(f"\n{name}: {len(jobs)} recordings to hear")
            run = _run_worker(ready[name], jobs)
            if run is None:
                print(f"{name} failed. See the messages above.")
                continue
            cache["results"].update(run.pop("results"))
            cache.update(run)
            cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
        else:
            print(f"{name}: all recordings were heard before")
        memory[name] = cache.get("peak_mb", 0)
        details[name] = {
            **model_info(folder, name),
            "load_seconds": cache.get("load_seconds", ""),
            "size_mb": round(folder_size(ready[name]) / 2**20),
        }
        rows += [score(r, name, cache["results"][r.key]) for r in recordings]
        heard[name] = cache["results"]

    order = [m for m in models if m in memory]
    changes = None
    if heard and convert:
        extra, variants, changes = _converted(folder, recordings, heard, convert, fresh)
        rows += extra
        for variant, (base, about) in variants.items():
            memory[variant] = memory[base]
            details[variant] = {**details[base], "about": about}
            order.insert(order.index(base) + 1 + sum(v.startswith(base + " +") for v in order), variant)
        if "list" in convert and BASELINE in heard:
            extra, autos = _auto_detected(recordings, heard)
            rows += extra
            for name, base in autos.items():
                memory[name] = memory[base] + memory[BASELINE]
                details[name] = {
                    **details[base], "about": (
                        f"auto-detect: {BASELINE} chooses English or Nepali, then {BASELINE} "
                        f"writes English, or {base} + the word list writes Nepali; seconds "
                        "include the detection"),
                }
                order.append(name)

    rows += _groq_rows(folder, recordings, order, memory, details)
    rows += _scribe_rows(folder, recordings, order, memory, details)
    if not rows:
        print("No model could hear the recordings, so there is no report.")
        return 1
    report, results, summary = write_report(
        folder, rows, order, BASELINE, memory, details, changes
    )
    print(f"\nReport:  {report}\nResults: {results}\nSummary: {summary}")
    return 0


def _groq_rows(folder: Path, recordings, order: list, memory: dict, details: dict) -> list:
    """Saved answers of Groq's cloud Whisper for the FLEURS clips (--groq-speech).
    Reads files only: nothing is sent from here."""
    from .groq_speech import saved_runs

    rows = []
    for run, saved in saved_runs(folder).items():
        heard = [score(r, run, saved["results"][r.key]) for r in recordings
                 if r.key in saved["results"]]
        if heard:
            rows += heard
            memory[run] = 0
            details[run] = {"repo": f"Groq {saved['model']}", "licence": "cloud",
                            "about": saved["about"], "load_seconds": 0, "size_mb": 0}
            order.append(run)
    return rows


def _scribe_rows(folder: Path, recordings, order: list, memory: dict, details: dict) -> list:
    """Saved answers of ElevenLabs Scribe (--scribe), as they came and with the word
    list after them. Reads files only: nothing is sent from here."""
    from .english_letters import read_words, to_english_letters
    from .scribe import _stamp, saved_runs

    table = read_words()
    rows = []
    for run, saved in saved_runs(folder).items():
        fresh = {r.key: saved["results"][r.key] for r in recordings
                 if saved["results"].get(r.key, {}).get("stamp") == _stamp(r)}
        if not fresh:
            continue
        for name, convert in ((run, False), (f"{run} + list", True)):
            for r in recordings:
                if r.key in fresh:
                    result = fresh[r.key]
                    if convert:
                        result = {**result, "text": to_english_letters(result["text"], table)}
                    rows.append(score(r, name, result))
            memory[name] = 0
            details[name] = {"repo": f"ElevenLabs {saved['model']}", "licence": "cloud",
                             "about": saved["about"] + (", then the word list" if convert else ""),
                             "load_seconds": 0, "size_mb": 0}
            order.append(name)
    return rows


# Seconds Whisper's language detection takes on this computer, for results saved
# before the worker measured it: the median of 10 recordings, on 2026-12-21.
DETECT_SECONDS = 15.0


def _auto_detected(recordings, heard: dict[str, dict]):
    """Rows for Kurakani with auto-detect: the baseline chooses the language of each
    dictation, then the baseline writes English or a Nepali model + the word list
    writes Nepali. A dictation sent to the wrong model counts as all wrong when that
    model's output in the wrong language was never made."""
    from .english_letters import read_words, to_english_letters
    from .scoring import auto_language

    table = read_words()
    base = heard[BASELINE]
    rows, autos = [], {}
    for name in [n for n in heard if n != BASELINE]:
        variant = f"auto: {name} + list"
        for r in recordings:
            if r.group == FLEURS:
                continue
            judged = base[r.key]
            language = auto_language(judged["english"])
            detect = judged.get("detect_seconds", DETECT_SECONDS)
            if language == "en":
                text = base[r.key]["text"] if r.language == "en" else ""
                seconds = base[r.key]["seconds"]
            else:  # the Nepali model always writes Nepali, so its output is the real one
                text = to_english_letters(heard[name][r.key]["text"], table)
                seconds = heard[name][r.key]["seconds"]
            rows.append(score(r, variant, {
                **judged, "text": text, "detected": language, "seconds": detect + seconds,
            }))
        autos[variant] = name
    return rows, autos


def _converted(folder: Path, recordings, heard: dict[str, dict], ways, fresh: bool):
    """Rows for each Nepali model's output with English words put back in English
    letters, by the word list and by Groq. Only your own recordings: FLEURS writes
    English words in Devanagari on purpose."""
    from .english_letters import KEY_VARIABLE, GroqLetters, read_words, to_english_letters

    own = [r for r in recordings if r.group != FLEURS]
    nepali_models = [name for name in heard if name != BASELINE]
    rows: list[dict] = []
    variants: dict[str, tuple[str, str]] = {}
    changes = None
    if "list" in ways:
        table = read_words()
        for name in nepali_models:
            variant = f"{name} + list"
            for r in own:
                result = heard[name][r.key]
                rows.append(score(r, variant, {**result, "text": to_english_letters(result["text"], table)}))
            variants[variant] = (name, "the output of " + name + ", then English words put back in "
                                 "English letters by the word list")
        # What it changes in plain Nepali, to find Nepali words that it should leave.
        changes = {}
        for r in recordings:
            if r.group == FLEURS:
                for word in r.text.split():
                    changed = to_english_letters(word, table)
                    if changed != word:
                        changes[(word, changed)] = changes.get((word, changed), 0) + 1
    if "groq" in ways:
        groq = GroqLetters.from_environment()
        if groq is None:
            print(f"\nGroq: no key in {KEY_VARIABLE}, so only answers saved before are used.")
        for name in nepali_models:
            variant = f"{name} + Groq"
            path = folder / "results" / f"{name}+groq.json"
            cache = json.loads(path.read_text("utf-8")) if path.exists() and not fresh else {}
            todo = [r for r in own if cache.get(r.key, {}).get("source") != heard[name][r.key]["text"]]
            if groq is None:
                todo = []
            if todo:
                print(f"\n{variant}: sending {len(todo)} texts to Groq ({groq.model})")
            try:
                for number, r in enumerate(todo, 1):
                    source = heard[name][r.key]["text"]
                    text, seconds = groq.convert(source)
                    cache[r.key] = {"source": source, "text": text, "seconds": round(seconds, 3),
                                    "model": groq.model}
                    print(f"  {number}/{len(todo)} {r.key}: {text}", flush=True)
            except Exception as exc:
                print(f"Groq stopped: {exc}")
            finally:
                path.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
            if any(cache.get(r.key, {}).get("source") != heard[name][r.key]["text"] for r in own):
                print(f"{variant} left out: not every text has an answer yet. Run it again.")
                continue
            for r in own:
                result = heard[name][r.key]
                rows.append(score(r, variant, {
                    **result, "text": cache[r.key]["text"],
                    "seconds": result["seconds"] + cache[r.key]["seconds"],
                }))
            model = next(iter(cache.values()))["model"] if cache else "?"
            variants[variant] = (name, f"the output of {name}, then English words put back in "
                                 f"English letters by Groq ({model}); seconds include Groq's answer")
    return rows, variants, changes


def _run_worker(model_path: Path, jobs: list[dict]) -> dict | None:
    with tempfile.TemporaryDirectory() as temporary:
        jobs_path = Path(temporary) / "jobs.json"
        out_path = Path(temporary) / "out.json"
        jobs_path.write_text(json.dumps(jobs, ensure_ascii=False), "utf-8")
        done = subprocess.run(
            [sys.executable, "-m", "tools.nepali.worker", str(model_path), str(jobs_path),
             str(out_path)],
            cwd=PROJECT,
        )
        if done.returncode != 0 or not out_path.exists():
            return None
        return json.loads(out_path.read_text("utf-8"))
