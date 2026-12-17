"""Checks every library in Kurakani.app: processor, macOS version, links and signature.

A library that needs a newer macOS, or one from this computer, would only fail on the
Mac of a user.
"""

import subprocess
import sys
from pathlib import Path

from macholib.mach_o import (
    CPU_TYPE_NAMES, LC_BUILD_VERSION, LC_LOAD_DYLIB, LC_RPATH, LC_VERSION_MIN_MACOSX,
)
from macholib.MachO import MachO

NEWEST_ALLOWED = (13, 0)
MAGIC = {b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"}


def version_of(number) -> tuple[int, int]:
    number = int(number)
    return number >> 16, number >> 8 & 0xFF


def problems_of(file: Path, bundled: set[str]) -> list[str]:
    problems = []
    headers = {CPU_TYPE_NAMES.get(h.header.cputype): h for h in MachO(str(file)).headers}
    if "ARM64" not in headers:
        return [f"only for {', '.join(map(str, headers))}"]
    for load, command, data in headers["ARM64"].commands:
        if load.cmd in (LC_BUILD_VERSION, LC_VERSION_MIN_MACOSX):
            needed = version_of(
                command.minos if load.cmd == LC_BUILD_VERSION else command.version
            )
            if needed > NEWEST_ALLOWED:
                problems.append(f"needs macOS {needed[0]}.{needed[1]}")
        elif load.cmd in (LC_LOAD_DYLIB, LC_RPATH):
            path = data.rstrip(b"\0").decode()
            if path.startswith("/") and not path.startswith(("/usr/lib/", "/System/")):
                if load.cmd == LC_LOAD_DYLIB:  # an unused search path does no harm
                    problems.append(f"uses {path}")
            elif load.cmd == LC_LOAD_DYLIB and path.startswith("@"):
                if path.rpartition("/")[2] not in bundled:
                    problems.append(f"{path} is missing")
    signed = subprocess.run(
        ["codesign", "--verify", "--strict", str(file)], capture_output=True, text=True
    )
    if signed.returncode != 0:
        problems.append(signed.stderr.strip())
    return problems


def main() -> int:
    app = Path(sys.argv[1])
    files = []
    for file in sorted(app.rglob("*")):
        if file.is_file() and not file.is_symlink():
            with open(file, "rb") as opened:
                if opened.read(4) in MAGIC:
                    files.append(file)
    bundled = {file.name for file in app.rglob("*")}
    failed = False
    for file in files:
        for problem in problems_of(file, bundled):
            failed = True
            print(f"{file.relative_to(app)}: {problem}")
    print(f"Checked {len(files)} programs and libraries")
    return 1 if failed or not files else 0


if __name__ == "__main__":
    sys.exit(main())
