"""--record-nepali: read the sentences aloud, one by one."""

from pathlib import Path

import numpy as np

from .sentences import read_sentences
from .storage import RATE, recordings_folder, safe_name, save_recording

SHORTEST_SECONDS = 0.5


def record(folder: Path, speaker: str | None, again: bool) -> int:
    from kurakani.audio import AudioError, Recorder
    from kurakani.config import load_config

    sentences = read_sentences()
    while True:
        try:
            speaker = safe_name(speaker or input("Your name (saved with the recordings): "))
            break
        except ValueError as exc:
            print(exc)
            speaker = None
    place = recordings_folder(folder, speaker)
    todo = [s for s in sentences if again or not (place / f"{s.id}.wav").exists()]
    if not todo:
        print(f"{speaker} has recorded all {len(sentences)} sentences. Use --again to redo them.")
        return 0
    print(
        f"\n{len(todo)} of {len(sentences)} sentences to record, saved in {place}\n"
        "For each one: press Enter, read the sentence the way you would normally say it,\n"
        "and press Enter again. Type s to skip one, r to redo the last one, q to stop.\n"
    )

    config = load_config()  # only read: the microphone chosen in Kurakani
    recorder = Recorder(config.preroll_ms, microphone=config.microphone)
    try:
        recorder.open()
    except AudioError as exc:
        print(exc)
        return 1
    done = 0
    last = None
    position = 0
    try:
        while position < len(todo):
            sentence = todo[position]
            print(f"[{position + 1}/{len(todo)}] {sentence.id}\n\n    {sentence.text}\n")
            answer = input("Enter = record, s = skip, r = redo the last, q = stop: ").strip().lower()
            if answer == "q":
                break
            if answer == "s":
                position += 1
                continue
            if answer == "r" and last is not None:
                position = last
                continue
            recorder.start()
            input("Recording... press Enter when you have finished. ")
            try:
                audio = recorder.stop()
            except AudioError as exc:
                print(f"{exc}\n")
                continue
            if len(audio) < SHORTEST_SECONDS * RATE or not np.abs(audio).max() > 0.01:
                print("That was too short or silent. Please try again.\n")
                continue
            save_recording(
                folder, speaker, sentence.id, sentence.group, sentence.language,
                sentence.text, audio, "recorded",
            )
            print(f"Saved, {len(audio) / RATE:.1f} s.\n")
            done += 1
            last = position
            position += 1
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        recorder.close()
    print(f"{done} recordings saved for {speaker}.")
    return 0
