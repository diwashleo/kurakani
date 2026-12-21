"""Runs one model over recordings, in a process of its own, so that its memory
can be measured and is given back afterwards.

    python -m tools.nepali.worker MODEL_FOLDER JOBS.json RESULTS.json
"""

import json
import sys
import time
from pathlib import Path

from .scoring import choose_language
from .storage import read_wav


def _memory_now() -> int:
    import psutil

    return psutil.Process().memory_info().rss


def _memory_peak() -> int:
    import psutil

    info = psutil.Process().memory_info()
    if hasattr(info, "peak_wset"):  # Windows
        return info.peak_wset
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024  # Linux gives KiB


def run(model_path: str, jobs: list[dict]) -> dict:
    import numpy as np
    from faster_whisper import WhisperModel

    from kurakani import transcribe

    before = _memory_now()
    started = time.perf_counter()
    model = WhisperModel(model_path, device="cpu", compute_type="int8")
    # The same warm-up as Kurakani, so that the first recording is not slower.
    segments, _ = model.transcribe(np.zeros(16_000, np.float32), language="en", beam_size=1)
    list(segments)
    load_seconds = time.perf_counter() - started
    loaded = _memory_now()

    results = {}
    for number, job in enumerate(jobs, 1):
        audio = read_wav(Path(job["wav"]))
        # Exactly what Kurakani does in a dictation, in the right language.
        started = time.perf_counter()
        heard = transcribe.hear(audio, "", transcribe.Loaded(model, "cpu", job["language"]))
        seconds = time.perf_counter() - started
        started = time.perf_counter()
        language, _, probabilities = model.detect_language(audio, vad_filter=True)
        detect_seconds = time.perf_counter() - started
        probabilities = dict(probabilities)
        results[job["key"]] = {
            "text": heard.text,
            "seconds": round(seconds, 3),
            "detected": choose_language(probabilities),
            "top_language": language,
            "english": round(probabilities.get("en", 0.0), 3),
            "detect_seconds": round(detect_seconds, 3),
            "languages": {k: round(v, 4) for k, v in sorted(
                probabilities.items(), key=lambda item: -item[1])[:8]},
            "stamp": job["stamp"],
        }
        print(f"  {number}/{len(jobs)} {job['key']}: {seconds:.1f} s  {heard.text}", flush=True)
    return {
        "results": results,
        "load_seconds": round(load_seconds, 1),
        "model_mb": round((loaded - before) / 2**20),
        "peak_mb": round(_memory_peak() / 2**20),
    }


def main(arguments: list[str]) -> int:
    model_path, jobs_path, out_path = arguments
    jobs = json.loads(Path(jobs_path).read_text("utf-8"))
    output = run(model_path, jobs)
    Path(out_path).write_text(json.dumps(output, ensure_ascii=False), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
