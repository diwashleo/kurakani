"""--prepare-models: check each model's licence, download it and convert it to
CTranslate2 int8, the format Kurakani runs its own model in.

Needs the developer packages in requirements-nepali-dev.txt.
"""

import json
import re
import shutil
from pathlib import Path
from typing import NamedTuple


class ModelSpec(NamedTuple):
    name: str
    repo: str
    about: str
    converted: bool  # already in CTranslate2's format


MODELS = (
    ModelSpec(
        "baseline", "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
        "OpenAI large-v3-turbo, the model Kurakani uses now", True,
    ),
    ModelSpec(
        "himalaya", "himalaya-ai/whisper-large-v3-turbo",
        "large-v3-turbo fine-tuned for Nepali", False,
    ),
    ModelSpec(
        "ngo-v2", "nepalgetonline/ngo-nepali-asr-v2",
        "large-v3-turbo fine-tuned for Nepali", False,
    ),
    ModelSpec(
        "ngo-v3", "nepalgetonline/ngo-nepali-asr-v3",
        "large-v3 (not turbo) fine-tuned for Nepali, so slower", False,
    ),
)
BASELINE = MODELS[0].name

# Licences that allow commercial use.
COMMERCIAL_LICENCES = frozenset(
    {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "cc-by-4.0", "cc0-1.0"}
)
_SMALL_FILES = (
    "config.json", "generation_config.json", "preprocessor_config.json", "tokenizer.json",
    "tokenizer_config.json", "vocab.json", "merges.txt", "added_tokens.json",
    "special_tokens_map.json", "normalizer.json",
)
_WEIGHTS = re.compile(r"model(-\d+-of-\d+)?\.safetensors(\.index\.json)?")
_CONVERTED_FILES = re.compile(
    r"config\.json|preprocessor_config\.json|model\.bin|tokenizer\.json|vocabulary\.\w+"
)
INFO = "kurakani-model.json"


def licence_allows(licence: str | None) -> bool:
    return (licence or "").strip().lower() in COMMERCIAL_LICENCES


def files_to_fetch(spec: ModelSpec, repo_files: list[str]) -> list[str]:
    """Only what conversion needs: not the GGML and MLX copies some repos have."""
    if spec.converted:
        return [f for f in repo_files if _CONVERTED_FILES.fullmatch(f)]
    return [f for f in repo_files if f in _SMALL_FILES or _WEIGHTS.fullmatch(f)]


def model_folder(folder: Path, name: str) -> Path:
    return folder / "models" / name


def ready_models(folder: Path) -> dict[str, Path]:
    """The models that can be compared, and the folder of each."""
    ready = {}
    for spec in MODELS:
        info_path = model_folder(folder, spec.name) / INFO
        if info_path.exists():
            info = json.loads(info_path.read_text("utf-8"))
            ready[spec.name] = Path(info.get("path") or info_path.parent)
    return ready


def _app_copy(spec: ModelSpec) -> Path | None:
    """Kurakani's own copy of the baseline model, if this computer has it. Only read."""
    from kurakani.config import MODEL_DIR

    copy = MODEL_DIR / spec.repo.replace("/", "--")
    return copy if (copy / ".complete").exists() else None


class Plan(NamedTuple):
    spec: ModelSpec
    revision: str
    licence: str
    files: list[str]
    size: int  # bytes to download


def prepare(folder: Path, yes: bool, only: list[str] | None = None) -> int:
    from huggingface_hub import HfApi

    api = HfApi()
    plans = []
    for spec in MODELS:
        if only and spec.name not in only:
            continue
        if (model_folder(folder, spec.name) / INFO).exists():
            print(f"{spec.name}: ready")
            continue
        info = api.model_info(spec.repo, files_metadata=True)
        licence = str((info.card_data or {}).get("license") or "none given")
        if not licence_allows(licence):
            print(f"{spec.name}: skipped, its licence ({licence}) does not allow commercial use")
            continue
        if spec.converted and _app_copy(spec) is not None:
            _write_info(folder, spec, info.sha, licence, path=_app_copy(spec))
            print(f"{spec.name}: Kurakani's own copy on this computer is used ({licence})")
            continue
        sizes = {s.rfilename: s.size or 0 for s in info.siblings}
        files = files_to_fetch(spec, list(sizes))
        plans.append(Plan(spec, info.sha, licence, files, sum(sizes[f] for f in files)))

    if not plans:
        print("Nothing to download.")
        return 0
    print()
    for plan in plans:
        print(f"{plan.spec.name:<9} {plan.size / 1e9:5.2f} GB  {plan.licence:<11} {plan.spec.repo}")
    total = sum(plan.size for plan in plans)
    print(f"{'total':<9} {total / 1e9:5.2f} GB, into {folder / 'downloads'}")
    free = shutil.disk_usage(folder.anchor or folder).free
    if free < total * 1.6:  # the converted copies need room too
        print(f"Only {free / 1e9:.1f} GB is free there. Choose another --folder.")
        return 1
    if not yes and input("Download and convert these? [y/N] ").strip().lower() != "y":
        print("Nothing was downloaded.")
        return 0

    for plan in plans:
        _download_and_convert(folder, plan)
    print("\nAll models are ready. Now run --compare-nepali.")
    return 0


def _download_and_convert(folder: Path, plan: Plan) -> None:
    from huggingface_hub import hf_hub_download

    spec = plan.spec
    downloads = folder / "downloads" / spec.repo.replace("/", "--")
    print(f"\n{spec.name}: downloading {plan.size / 1e9:.2f} GB")
    for name in plan.files:
        hf_hub_download(spec.repo, name, revision=plan.revision, local_dir=downloads)
    target = model_folder(folder, spec.name)
    if spec.converted:
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(downloads, target, ignore=shutil.ignore_patterns(".cache"))
    else:
        _convert(downloads, target)
    _write_info(folder, spec, plan.revision, plan.licence)
    print(f"{spec.name}: ready in {target}")


def _convert(source: Path, target: Path) -> None:
    """To CTranslate2 int8, with the files faster-whisper reads beside the model."""
    from ctranslate2.converters import TransformersConverter

    if not (source / "tokenizer.json").exists():
        from transformers import WhisperTokenizerFast

        WhisperTokenizerFast.from_pretrained(str(source)).save_pretrained(str(source))
    print("Converting to int8. This takes a few minutes and a lot of memory.")
    temporary = target.with_name(target.name + ".converting")
    shutil.rmtree(temporary, ignore_errors=True)
    converter = TransformersConverter(
        str(source),
        copy_files=["tokenizer.json", "preprocessor_config.json"],
        load_as_float16=True,  # half the memory while converting
        low_cpu_mem_usage=True,
    )
    converter.convert(str(temporary), quantization="int8", force=True)
    shutil.rmtree(target, ignore_errors=True)
    temporary.rename(target)


def _write_info(
    folder: Path, spec: ModelSpec, revision: str, licence: str, path: Path | None = None
) -> None:
    target = model_folder(folder, spec.name)
    target.mkdir(parents=True, exist_ok=True)
    info = {"repo": spec.repo, "revision": revision, "licence": licence, "about": spec.about}
    if path is not None:
        info["path"] = str(path)
    (target / INFO).write_text(json.dumps(info, indent=1), "utf-8")


def model_info(folder: Path, name: str) -> dict:
    path = model_folder(folder, name) / INFO
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def folder_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and ".cache" not in f.parts)
