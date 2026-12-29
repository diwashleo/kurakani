# Builds the folder that goes into the Linux package. Run by build_linux.sh.

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = Path(SPECPATH).parent

analysis = Analysis(
    ["kurakani_exe.py"],
    pathex=[str(ROOT / "installer/stubs"), str(ROOT)],  # the first one replaces PyAV
    binaries=collect_dynamic_libs("ctranslate2") + collect_dynamic_libs("soxr"),
    datas=(
        collect_data_files("faster_whisper", includes=["assets/*.onnx"])
        + collect_data_files("certifi")
        + [(str(ROOT / "shared/word_lists/*.txt"), "shared/word_lists")]
        + [(str(ROOT / "shared" / name), "shared") for name in ("rules.json", "cleanup-prompt.txt")]
        + copy_metadata("hf-xet")  # huggingface-hub only uses it if it finds this
    ),
    hiddenimports=["keyring.backends.SecretService", "PIL._tkinter_finder"],
    excludes=[
        "PyInstaller", "pytest", "unittest", "pydoc", "setuptools", "IPython", "torch",
        "tensorflow", "pandas", "onnxruntime.transformers", "onnxruntime.quantization",
        "onnxruntime.tools", "tkinter.test",
        "kurakani.hotkey_windows", "kurakani.hud_windows", "kurakani.paste_windows",
    ],
)
# These load, or are loaded by, sound libraries of the system, which may be newer than the
# ones here. The package depends on them instead.
SYSTEM = ("libportaudio.", "libasound.", "libjack.", "libdb-", "libstdc++.", "libgcc_s.")
analysis.binaries = [
    entry for entry in analysis.binaries if not Path(entry[0]).name.startswith(SYSTEM)
]
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="kurakani",
    console=True,  # without a terminal, logs.ensure_streams() keeps it quiet
    upx=False,
)
COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name="kurakani")
