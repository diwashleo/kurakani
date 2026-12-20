"""--compare-nepali: every recording through every model, then the report."""

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from .models import BASELINE, MODELS, folder_size, model_info, ready_models
from .report import score, write_report
from .storage import PROJECT, list_recordings


def _stamp(wav: Path) -> str:
    """Changes when the recording is replaced, so that it is heard again."""
    status = wav.stat()
    return f"{status.st_size}-{status.st_mtime_ns}"


def compare(folder: Path, only: list[str] | None, fresh: bool) -> int:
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
    rows, memory, details = [], {}, {}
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

    if not rows:
        print("No model could hear the recordings, so there is no report.")
        return 1
    report, results, summary = write_report(
        folder, rows, [m for m in models if m in memory], BASELINE, memory, details
    )
    print(f"\nReport:  {report}\nResults: {results}\nSummary: {summary}")
    return 0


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
