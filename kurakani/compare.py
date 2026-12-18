"""For developers: one recording, transcribed by every engine, side by side.

    python -m kurakani --compare

Press Enter to start a sentence, and Enter again to stop. Type q to quit. The
audio stays in memory. The text is shown as the engines wrote it, without cleanup.
"""

import time

from . import transcribe
from .cleanup import ProviderError
from .config import load_config
from .dictionary import Dictionary
from .groq_speech import GroqSpeech
from .vocabulary import build_hint

LOCAL_MODELS = ("small", "large-v3-turbo")


def run() -> int:
    from .audio import AudioError, Recorder

    config = load_config()
    models = {}
    for name in LOCAL_MODELS:
        print(f"Loading the {name} model...", flush=True)
        models[name] = transcribe.load(name, config.language, config.compute_type)
    transcribe.use(models["large-v3-turbo"])  # its tokenizer counts the hint
    groq = GroqSpeech(config.groq_speech_model, config.language)
    if groq.has_key():
        print("A Groq key is saved: each recording is also sent to Groq.")
    else:
        print("No Groq key is saved, so Groq is left out.")
    hint = build_hint(Dictionary().right_words(), transcribe.count_tokens)

    recorder = Recorder(config.preroll_ms, microphone=config.microphone)
    try:
        recorder.open()
    except AudioError as exc:
        print(exc)
        return 1
    try:
        while True:
            answer = input("\nPress Enter to record a sentence, or type q to quit: ")
            if answer.strip().lower() == "q":
                return 0
            recorder.start()
            input("Recording... press Enter to stop. ")
            try:
                audio = recorder.stop()
            except AudioError as exc:
                print(exc)
                continue
            print(f"\n{len(audio) / 16_000:.1f} s of audio")
            results = [
                (f"{name} here", *_timed(lambda m=model: transcribe.hear(audio, hint, m)))
                for name, model in models.items()
            ]
            if groq.has_key():
                results.append(
                    (f"Groq {config.groq_speech_model}",
                     *_timed(lambda: groq.hear(audio, hint)))
                )
            width = max(len(name) for name, _, _ in results)
            for name, seconds, text in results:
                print(f"{name:<{width}}  {seconds:5.1f} s  {text}")
    except (KeyboardInterrupt, EOFError):
        print()
        return 0
    finally:
        recorder.close()


def _timed(hear) -> tuple[float, str]:
    started = time.perf_counter()
    try:
        text = hear().text or "(nothing)"
    except ProviderError as exc:
        text = f"(failed: {exc})"
    return time.perf_counter() - started, text
