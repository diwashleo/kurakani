"""Checks that every DLL the built app needs is in it, or is a part of Windows.

This finds files that only exist on the PC that built the app.
"""

import sys
from pathlib import Path

import pefile

# Parts of every Windows 10 and 11. Deliberately without the Microsoft C++ runtime.
WINDOWS = set("""
advapi32 bcrypt bcryptprimitives cfgmgr32 combase comctl32 comdlg32 crypt32 cryptbase d3d12 dbgeng
dbghelp dwmapi dxgi gdi32 gdiplus imagehlp imm32 iphlpapi kernel32 mf mfplat mfreadwrite
msvcrt ncrypt netapi32 normaliz ntdll ole32 oleaut32 pdh powrprof propsys psapi rpcrt4 secur32
setupapi shell32 shlwapi ucrtbase user32 userenv usp10 uxtheme version wininet winmm
winspool.drv wintrust ws2_32
""".split())


def needs(file: Path) -> set[str]:
    with pefile.PE(str(file), fast_load=True) as pe:
        pe.parse_data_directories([1, 13])  # normal and delayed imports
        return {
            entry.dll.decode().lower()
            for kind in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
            for entry in getattr(pe, kind, [])
        }


def main() -> int:
    folder = Path(sys.argv[1])
    files = [f for f in folder.rglob("*") if f.suffix.lower() in (".dll", ".pyd", ".exe")]
    there = {file.name.lower() for file in files}
    missing = {}
    for file in files:
        for name in needs(file) - there:
            if not name.startswith(("api-ms-win-", "ext-ms-")) and (
                name.removesuffix(".dll") not in WINDOWS
            ):
                missing.setdefault(name, []).append(file.name)
    for name, users in sorted(missing.items()):
        print(f"MISSING {name}, needed by {', '.join(users)}")
    for name in ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        if name not in there:
            print(f"MISSING {name}, from the Microsoft C++ runtime")
            missing[name] = []
    print(f"Checked {len(files)} files, {len(missing)} missing DLL(s)")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
