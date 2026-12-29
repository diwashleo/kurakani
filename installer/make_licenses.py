"""Collects the licences of everything in the built app into one file.

Run with the Python of the build, because it reads the licences that the installed
packages bring along. Texts that they leave out are in installer/licenses. On Linux, the
folder of the built app is the second argument: it contains libraries of the system too.
"""

import importlib.metadata
import re
import subprocess
import sys
from pathlib import Path

TEXTS = Path(__file__).resolve().parent / "licenses"
# Used for building, but not part of the app.
BUILD_ONLY = {"altgraph", "pefile", "pyinstaller-hooks-contrib", "setuptools"}
# Files in installer/licenses for packages without a licence text of their own.
MISSING_TEXT = {"ctranslate2": "CTranslate2", "tokenizers": "tokenizers", "vosk": "Vosk"}
# Parts of the packages, or of Python, that are not packages themselves.
PARTS = {
    "Silero VAD": ("the voice detection model in faster-whisper", ["Silero VAD"]),
    "PortAudio": ("in sounddevice", ["PortAudio"]),
    "Kaldi and OpenFst": ("in Vosk", ["Kaldi"]),
    "GCC runtime libraries": (
        "in Vosk: libgcc, libstdc++ and winpthread",
        ["GCC runtime exception", "GPL 3"],
    ),
    "oneDNN": ("in CTranslate2", ["oneDNN"]),
    "LLVM / Intel OpenMP runtime": ("libiomp5md.dll, in CTranslate2", ["LLVM OpenMP"]),
    "OpenSSL": ("in Python", ["OpenSSL"]),
    "Tcl and Tk": ("in Python", ["Tcl and Tk"]),
}
MAC = sys.platform == "darwin"
if MAC:
    BUILD_ONLY |= {"macholib"}
    for part in ("GCC runtime libraries", "oneDNN", "LLVM / Intel OpenMP runtime"):
        del PARTS[part]
    PARTS["Ruy and cpu_features"] = ("in CTranslate2", ["Vosk"])  # the same licence text
LINUX = sys.platform == "linux"
if LINUX:
    for part in ("PortAudio", "Kaldi and OpenFst", "GCC runtime libraries", "OpenSSL", "Tcl and Tk"):
        del PARTS[part]  # not there, or among the system libraries
    PARTS["LLVM / Intel OpenMP runtime"] = ("libiomp5, in CTranslate2", ["LLVM OpenMP"])
NOTES = """\
Kurakani for Windows contains the software listed below. Its authors do not endorse
Kurakani.

pynput, pystray and soxr are licensed under the GNU Lesser General Public License. They
are used unchanged. Their source code is at https://pypi.org/project/pynput,
https://pypi.org/project/pystray and https://pypi.org/project/soxr, in the versions below.
You may replace them: build Kurakani yourself from its source code with your own version,
as described in the README at https://github.com/diwashleo/kurakani.

CTranslate2 contains the Intel oneAPI Math Kernel Library, under the Intel Simplified
Software License: https://www.intel.com/content/www/us/en/developer/articles/license/end-user-license-agreement.html

The Microsoft Visual C++ runtime files are distributed under the terms of Microsoft
Visual Studio.

Speech models are not included. Kurakani downloads them from Hugging Face
(Whisper, MIT) and alphacephei.com (Vosk, Apache 2.0).
"""
MAC_NOTES = """\
Kurakani for Mac contains the software listed below. Its authors do not endorse Kurakani.

soxr is licensed under the GNU Lesser General Public License. It is used unchanged. Its
source code is at https://pypi.org/project/soxr, in the version below. You may replace it:
build Kurakani yourself from its source code at https://github.com/diwashleo/kurakani with
your own version.

Speech models are not included. Kurakani downloads them from Hugging Face
(Whisper, MIT) and alphacephei.com (Vosk, Apache 2.0).
"""
LINUX_NOTES = """\
Kurakani for Linux contains the software listed below. Its authors do not endorse
Kurakani.

soxr is licensed under the GNU Lesser General Public License. It is used unchanged. Its
source code is at https://pypi.org/project/soxr, in the version below. You may replace it:
build Kurakani yourself from its source code at https://github.com/diwashleo/kurakani with
your own version.

CTranslate2 contains the Intel oneAPI Math Kernel Library, under the Intel Simplified
Software License: https://www.intel.com/content/www/us/en/developer/articles/license/end-user-license-agreement.html

The entries "from Ubuntu" are unchanged libraries of Ubuntu 22.04. Their source code is at
https://launchpad.net/ubuntu, in the versions below.

Speech models are not included. Kurakani downloads them from Hugging Face (Whisper, MIT).
"""
LINE = "=" * 88


def read(path: Path) -> str:
    return path.read_text("utf-8", errors="replace").strip()


def licence_files(dist: importlib.metadata.Distribution) -> list[Path]:
    pattern = re.compile(r"(licen[cs]e|copying|notice|thirdpartynotices)", re.I)
    return sorted(
        Path(dist.locate_file(file)) for file in dist.files or []
        if pattern.match(file.name) and file.suffix.lower() not in (".py", ".pyc")
    )


def system_libraries(app: Path) -> list[tuple[str, str, list[str]]]:
    """Linux: what PyInstaller took from the system it runs on."""
    folders = [Path("/usr/lib/x86_64-linux-gnu"), Path("/lib/x86_64-linux-gnu")]
    packages = set()
    for file in app.rglob("*.so*"):
        for folder in folders:
            original = folder / file.name
            if original.exists():
                # Either name of it, as /lib is a link to /usr/lib.
                for name in (original, original.resolve(), Path(str(original.resolve())[4:])):
                    found = subprocess.run(
                        ["dpkg", "--search", str(name)], capture_output=True, text=True, check=False
                    ).stdout
                    if found:
                        packages.add(found.split(":")[0])
                        break
                else:
                    raise LookupError(f"No package has {original}")
                break
    version = ["dpkg-query", "--show", "--showformat=${Version}"]
    return [
        (
            f"{package} {subprocess.check_output([*version, package], text=True)}",
            "from Ubuntu", [read(Path(f"/usr/share/doc/{package}/copyright"))],
        )
        for package in sorted(packages)
    ]


def main() -> int:
    sections, problems = [], []
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if LINUX:
        python = Path("/opt/python/LICENSE.txt")  # see installer/linux/Dockerfile
    if MAC:
        python = Path(sys.base_prefix) / "lib/python{}.{}/LICENSE.txt".format(*sys.version_info)
    sections.append((f"Python {sys.version.split()[0]}", "", [read(python)]))

    for dist in sorted(
        importlib.metadata.distributions(), key=lambda d: d.metadata["Name"].lower()
    ):
        name = dist.metadata["Name"]
        if name.lower() in BUILD_ONLY:
            continue
        texts = [read(file) for file in licence_files(dist)]
        if not texts and name.lower().startswith("pyobjc-"):
            texts.append(read(TEXTS / "PyObjC.txt"))
        if name.lower() in MISSING_TEXT:
            texts.append(read(TEXTS / f"{MISSING_TEXT[name.lower()]}.txt"))
        if not any(texts):
            problems.append(name)
        about = dist.metadata["Home-page"] or next(
            (url.split(",", 1)[1].strip() for url in dist.metadata.get_all("Project-URL", [])),
            "",
        )
        if name.lower() == "pyinstaller":
            about = "only its start program is part of the app"
        sections.append((f"{name} {dist.version}", about, list(dict.fromkeys(texts))))
    for name, (about, files) in PARTS.items():
        sections.append((name, about, [read(TEXTS / f"{file}.txt") for file in files]))

    if LINUX:
        sections += system_libraries(Path(sys.argv[2]))

    if problems:
        print("No licence text for:", ", ".join(problems))
        return 1
    notes = MAC_NOTES if MAC else LINUX_NOTES if LINUX else NOTES
    out = [notes, "CONTENTS", "", *(title for title, _, _ in sections)]
    for title, about, texts in sections:
        out += ["", LINE, f"{title}" + (f"  ({about})" if about else ""), LINE, ""]
        out.append(f"\n\n{'-' * 40}\n\n".join(texts))
    Path(sys.argv[1]).parent.mkdir(parents=True, exist_ok=True)
    Path(sys.argv[1]).write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"Wrote the licences of {len(sections)} components")
    return 0


if __name__ == "__main__":
    sys.exit(main())
