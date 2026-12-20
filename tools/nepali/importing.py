"""--import-nepali: recordings that friends sent, such as WhatsApp voice messages.

Each audio file needs its text, in one of these ways:
1. A text file with the same name: 05.ogg and 05.txt.
2. The sentence id as the file name: mixed-05.m4a.
3. One text file with one sentence per line, in the order of the audio files
   sorted by name. Lines that start with # or [ are left out.
"""

import re
from pathlib import Path
from typing import NamedTuple

from .sentences import GROUPS, Sentence, find_sentence, guess_group
from .storage import safe_name, save_recording

AUDIO_TYPES = {".wav", ".m4a", ".mp3", ".ogg", ".opus", ".aac"}


class Planned(NamedTuple):
    audio: Path
    sentence: Sentence
    how: str  # how its text was found


def plan_import(source: Path, sentences: list[Sentence]) -> tuple[list[Planned], list[str]]:
    """Which text belongs to which audio file, and the files without one."""
    audio_files = sorted(
        (p for p in source.iterdir() if p.suffix.lower() in AUDIO_TYPES), key=_natural
    )
    texts = {p.stem.lower(): p for p in source.iterdir() if p.suffix.lower() == ".txt"}
    ids = {s.id: s for s in sentences}
    planned, left = [], []
    used_texts = set()
    for audio in audio_files:
        stem = audio.stem.lower()
        if stem in texts:
            used_texts.add(stem)
            text = texts[stem].read_text("utf-8-sig").strip()
            planned.append(Planned(audio, _sentence_for(text, audio, sentences), "same name"))
        elif stem in ids:
            planned.append(Planned(audio, ids[stem], "sentence id"))
        else:
            left.append(audio)

    problems = []
    lists = [p for stem, p in texts.items() if stem not in used_texts]
    if left and len(lists) == 1:
        lines = [
            line.strip() for line in lists[0].read_text("utf-8-sig").splitlines()
            if line.strip() and not line.strip().startswith(("#", "["))
        ]
        if len(lines) == len(left):
            for audio, text in zip(left, lines):
                planned.append(
                    Planned(audio, _sentence_for(text, audio, sentences), f"line in {lists[0].name}")
                )
            left = []
        else:
            problems.append(
                f"{lists[0].name} has {len(lines)} sentences, but {len(left)} audio files "
                "have no text of their own"
            )
    elif left and len(lists) > 1:
        problems.append(
            "more than one text file could be the list: "
            + ", ".join(p.name for p in lists)
        )
    problems += [f"no text for {audio.name}" for audio in left]
    return planned, problems


def _sentence_for(text: str, audio: Path, sentences: list[Sentence]) -> Sentence:
    known = find_sentence(text, sentences)
    if known is not None:
        return known
    group = guess_group(text)
    return Sentence(f"imported-{safe_name(audio.stem).lower()}", group, GROUPS[group], text)


def _natural(path: Path):
    """2.ogg before 10.ogg."""
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.name.lower())]


def import_folder(source: Path, folder: Path, speaker: str, sentences: list[Sentence]) -> int:
    from faster_whisper.audio import decode_audio

    planned, problems = plan_import(source, sentences)
    for problem in problems:
        print(f"Skipped: {problem}")
    if not planned:
        print("Nothing to import.")
        return 1
    seen = set()
    for item in planned:
        sentence = item.sentence
        if sentence.id in seen:
            print(f"Skipped {item.audio.name}: {sentence.id} came already from another file")
            continue
        seen.add(sentence.id)
        audio = decode_audio(str(item.audio), sampling_rate=16_000)
        save_recording(
            folder, speaker, sentence.id, sentence.group, sentence.language, sentence.text,
            audio, item.audio.name,
        )
        shown = sentence.text if len(sentence.text) < 60 else sentence.text[:57] + "..."
        print(f"{item.audio.name} -> {sentence.id} ({item.how}): {shown}")
    print(f"\n{len(seen)} recordings imported for {speaker}. Check the list above.")
    return 0

