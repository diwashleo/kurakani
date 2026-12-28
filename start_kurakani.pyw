"""Double-click this to run Kurakani without a console window.

Windows may open this file with any Python that is installed, so it first starts
itself again with the one in .venv. It must therefore not import anything that
does not come with Python.
"""

import os
import subprocess
import sys

FOLDER = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(FOLDER, ".venv")
IN_VENV = "--started-in-venv"


def show(text):
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "Kurakani", 0x10 | 0x10000)
    else:
        print(text)


def start_in_venv():
    if sys.platform == "win32":
        python = os.path.join(VENV, "Scripts", "pythonw.exe")
    else:
        python = os.path.join(VENV, "bin", "python")
    if not os.path.exists(python):
        show(
            "Kurakani is not installed yet.\n\nNot found: %s\n\n"
            "Follow the install steps in README.md first." % python
        )
        return 1
    arguments = [python, os.path.abspath(__file__), IN_VENV] + sys.argv[1:]
    subprocess.Popen(arguments, cwd=FOLDER)
    return 0


def run():
    sys.argv.remove(IN_VENV)
    sys.path.insert(0, FOLDER)
    try:
        from kurakani.main import main
    except ImportError as error:
        show(
            "Kurakani could not start: %s\n\nIn the Kurakani folder, run:\n"
            "uv pip install -r requirements.txt" % error
        )
        return 1
    if sys.platform == "linux" and not (sys.stdout and sys.stdout.isatty()):
        # Started by the desktop, which keeps what is printed in the system log.
        # Dictated text must not end up there. Windows has no output here either.
        sys.stdout = sys.stderr = None
    return main()


if __name__ == "__main__":
    sys.exit(run() if IN_VENV in sys.argv else start_in_venv())
