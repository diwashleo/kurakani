# Builds Kurakani.app. Run by build_mac.sh.

import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files, collect_dynamic_libs, copy_metadata, get_package_paths,
)

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from kurakani.desktop import BUNDLE_ID

# Apple only allows numbers here, so "-beta.1" is left out.
VERSION = re.search(
    r'^__version__ = "(\d+\.\d+\.\d+)(-beta\.\d+)?"',
    (ROOT / "kurakani/__init__.py").read_text("utf-8"), re.M,
).group(1)

analysis = Analysis(
    ["kurakani_exe.py"],
    pathex=[str(ROOT / "installer/stubs"), str(ROOT)],  # the first one replaces PyAV
    binaries=(
        # PyInstaller does not know the file ending of this library.
        [(os.path.join(get_package_paths("vosk")[1], "libvosk.dyld"), "vosk")]
        + collect_dynamic_libs("ctranslate2")
        + collect_dynamic_libs("soxr")
    ),
    datas=(
        collect_data_files("faster_whisper", includes=["assets/*.onnx"])
        + collect_data_files("_sounddevice_data", includes=["portaudio-binaries/*.dylib"])
        + collect_data_files("certifi")
        + [(str(ROOT / "shared/word_lists/*.txt"), "shared/word_lists")]
        + [(str(ROOT / "shared" / name), "shared") for name in ("rules.json", "cleanup-prompt.txt")]
        + copy_metadata("hf-xet")  # huggingface-hub only uses it if it finds this
        + [(str(ROOT / "build/THIRD_PARTY_LICENSES.txt"), ".")]
    ),
    hiddenimports=[
        "keyring.backends.macOS", "AppKit", "ApplicationServices", "Foundation",
        "PyObjCTools.AppHelper", "Quartz",
    ],
    excludes=[
        "PyInstaller", "pytest", "unittest", "pydoc", "setuptools", "IPython", "torch",
        "tensorflow", "pandas", "onnxruntime.transformers", "onnxruntime.quantization",
        "onnxruntime.tools", "tkinter.test",
        "kurakani.hotkey_windows", "kurakani.hud_windows", "kurakani.paste_windows",
    ],
)
exe = EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    exclude_binaries=True,
    name="Kurakani",
    console=False,
    upx=False,
    target_arch="arm64",
)
folder = COLLECT(exe, analysis.binaries, analysis.datas, upx=False, name="Kurakani")
BUNDLE(
    folder,
    name="Kurakani.app",
    icon=str(ROOT / "build/kurakani.icns"),
    # Never change this ID. macOS ties the permissions to it.
    bundle_identifier=BUNDLE_ID,
    version=VERSION,
    info_plist={
        "CFBundleVersion": VERSION,
        "LSMinimumSystemVersion": "13.0",
        "LSUIElement": True,  # no Dock icon
        "LSApplicationCategoryType": "public.app-category.productivity",
        "NSHighResolutionCapable": True,
        "NSMicrophoneUsageDescription": (
            # installer/try_dictation.py clicks below it: keep its length.
            "Kurakani turns your speech into text while you hold the hotkey. Sound is "
            "never saved, and only sent online if you add an API key."
        ),
    },
)
