#!/bin/bash
# Runs a command with what a desktop offers: a screen, a message bus and a key storage.
# For the tests in containers, which have none of them.

set -euo pipefail

export XDG_RUNTIME_DIR=$(mktemp -d)
exec xvfb-run --auto-servernum --server-args="-screen 0 1280x800x24" \
    dbus-run-session -- bash -c '
        echo test | gnome-keyring-daemon --unlock --components=secrets > /dev/null
        "$@"' bash "$@"
