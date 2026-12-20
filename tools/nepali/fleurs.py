"""--import-fleurs: extra Nepali voices from Google's FLEURS test set (CC-BY-4.0).

FLEURS is read speech: people reading sentences from Wikipedia-style articles. It
adds many voices for plain Nepali, but almost no English words, so it gets its own
group in the report and is not mixed into the scores of your own sentences.

Source: https://huggingface.co/datasets/google/fleurs (Conneau et al., 2022),
licensed CC-BY-4.0.
"""

import io
import shutil
import tarfile
from pathlib import Path
from typing import NamedTuple

from .models import licence_allows
from .storage import list_recordings, save_recording

REPO = "google/fleurs"
REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"  # checked on 2026-12-20
AUDIO = "data/ne_np/audio/test.tar.gz"
LIST = "data/ne_np/test.tsv"
SPEAKER = "FLEURS"
GROUP = "fleurs"
DEFAULT_COUNT = 150  # about two hours less per model than all 726 on a laptop


class Clip(NamedTuple):
    sentence: str  # FLEURS's sentence number; several people read each sentence
    file: str
    text: str
    samples: int


def read_list(text: str) -> list[Clip]:
    """The lines of test.tsv: number, file, text as written, text in lowercase, ..."""
    clips = []
    for line in text.splitlines():
        parts = line.split("\t")
        if len(parts) >= 6 and parts[1].endswith(".wav") and parts[2].strip():
            clips.append(Clip(parts[0], parts[1], parts[2].strip(), int(parts[5] or 0)))
    return clips


def choose(clips: list[Clip], count: int) -> list[Clip]:
    """Spread over the list: different sentences first, a second reader after that."""
    if count <= 0 or count >= len(clips):
        return list(clips)
    rounds: list[list[Clip]] = []
    seen: dict[str, int] = {}
    for clip in clips:
        turn = seen.get(clip.sentence, 0)
        seen[clip.sentence] = turn + 1
        while len(rounds) <= turn:
            rounds.append([])
        rounds[turn].append(clip)
    chosen = []
    for group in rounds:
        wanted = count - len(chosen)
        if wanted <= 0:
            break
        if len(group) <= wanted:
            chosen += group
        else:
            step = len(group) / wanted
            chosen += [group[int(i * step)] for i in range(wanted)]
    return chosen


def clip_id(clip: Clip) -> str:
    return f"fleurs-{clip.sentence}-{Path(clip.file).stem}"


def import_fleurs(folder: Path, count: int, yes: bool) -> int:
    from huggingface_hub import HfApi, hf_hub_download

    info = HfApi().dataset_info(REPO, revision=REVISION, files_metadata=True)
    licences = (info.card_data or {}).get("license") or []
    licence = licences[0] if isinstance(licences, list) and len(licences) == 1 else licences
    if not isinstance(licence, str) or not licence_allows(licence):
        print(f"FLEURS skipped: its licence ({licence or 'none given'}) does not allow commercial use.")
        return 1
    sizes = {s.rfilename: s.size or 0 for s in info.siblings}
    downloads = folder / "downloads" / "fleurs"
    missing = [name for name in (AUDIO, LIST) if not (downloads / name).exists()]
    size = sum(sizes.get(name, 0) for name in missing)

    print(f"FLEURS Nepali test set, licence {licence}, from {REPO}")
    if missing:
        print(f"Download: {size / 1e6:,.0f} MB, into {downloads}")
        free = shutil.disk_usage(folder.anchor or folder).free
        if free < size * 2:
            print(f"Only {free / 1e9:.1f} GB is free there. Choose another --folder.")
            return 1
        if not yes and input("Download it? [y/N] ").strip().lower() != "y":
            print("Nothing was downloaded.")
            return 0
        for name in missing:
            hf_hub_download(REPO, name, repo_type="dataset", revision=REVISION, local_dir=downloads)
    else:
        print("Already downloaded.")

    clips = read_list((downloads / LIST).read_text("utf-8"))
    chosen = choose(clips, count)
    done = {r.id for r in list_recordings(folder) if r.speaker == SPEAKER}
    wanted = {Path(c.file).name: c for c in chosen if clip_id(c) not in done}
    print(f"{len(chosen)} of {len(clips)} clips chosen, {len(chosen) - len(wanted)} imported before.")
    if not wanted:
        return 0

    imported = import_clips(folder, downloads / AUDIO, list(wanted.values()))
    print(f"{imported} FLEURS clips imported into {folder / 'recordings' / SPEAKER}.")
    if imported < len(wanted):
        print(f"{len(wanted) - imported} clips were not found in the archive.")
    return 0


def import_clips(folder: Path, archive_path: Path, clips: list[Clip]) -> int:
    """Read the chosen clips straight from the archive: nothing in it is written to
    disk except our own WAVs."""
    from faster_whisper.audio import decode_audio

    wanted = {Path(c.file).name: c for c in clips}
    imported = 0
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive:
            clip = wanted.get(Path(member.name).name) if member.isfile() else None
            if clip is None:
                continue
            data = archive.extractfile(member).read()
            audio = decode_audio(io.BytesIO(data), sampling_rate=16_000)
            save_recording(
                folder, SPEAKER, clip_id(clip), GROUP, "ne", clip.text, audio,
                f"FLEURS {clip.file}",
            )
            imported += 1
            if imported % 25 == 0:
                print(f"  {imported} of {len(wanted)}")
    return imported
