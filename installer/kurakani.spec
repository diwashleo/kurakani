# Builds Kurakani.exe and its folder. Run by build.ps1.

import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent
VERSION = re.search(
    r'^__version__ = "(\d+\.\d+\.\d+)(-beta\.\d+)?"', (ROOT / "kurakani/__init__.py").read_text("utf-8"), re.M
).group(1)
NUMBERS = (*map(int, VERSION.split(".")), 0)

analysis = Analysis(
    ["kurakani_exe.py"],
    pathex=[str(ROOT / "installer/stubs"), str(ROOT)],  # the first one replaces PyAV
    binaries=(
        collect_dynamic_libs("vosk")
        + [
            (source, target) for source, target in collect_dynamic_libs("ctranslate2")
            if not os.path.basename(source).startswith("cudnn")
        ]
        + collect_dynamic_libs("soxr")
    ),
    datas=(
        collect_data_files("faster_whisper", includes=["assets/*.onnx"])
        + collect_data_files(
            "_sounddevice_data", includes=["portaudio-binaries/libportaudio64bit.dll"]
        )
        + collect_data_files("certifi")
        + [(str(ROOT / "shared/word_lists/*.txt"), "shared/word_lists")]
        + [(str(ROOT / "shared" / name), "shared") for name in ("rules.json", "cleanup-prompt.txt")]
        + copy_metadata("hf-xet")  # huggingface-hub only uses it if it finds this
    ),
    hiddenimports=[
        "keyring.backends.Windows",
        "pynput.keyboard._win32",
        "pynput.mouse._win32",
        "pystray._win32",
    ],
    excludes=[
        "PyInstaller", "pytest", "unittest", "pydoc", "setuptools", "IPython", "torch",
        "tensorflow", "pandas", "onnxruntime.transformers", "onnxruntime.quantization",
        "onnxruntime.tools", "tkinter.test",
    ],
)


def is_wanted(target: str) -> bool:
    name = os.path.basename(target).lower()
    if name.startswith(("cudnn", "cublas", "cudart", "cufft")):
        return False  # CUDA is used if the user has installed it
    return not (name.startswith("libportaudio") and name != "libportaudio64bit.dll")


analysis.binaries = [entry for entry in analysis.binaries if is_wanted(entry[0])]
analysis.datas = [entry for entry in analysis.datas if is_wanted(entry[0])]

exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="Kurakani",
    console=False,
    upx=False,  # it triggers antivirus warnings
    icon=str(ROOT / "build/kurakani.ico"),
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=NUMBERS, prodvers=NUMBERS),
        kids=[
            StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "diwashleo"),
                StringStruct("FileDescription", "Kurakani"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "Kurakani"),
                StringStruct("OriginalFilename", "Kurakani.exe"),
                StringStruct("ProductName", "Kurakani"),
                StringStruct("ProductVersion", VERSION),
            ])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    ),
)
COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name="Kurakani")
