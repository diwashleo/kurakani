#!/bin/bash
# Starts the app from the disk image like a user would, on the build computer of GitHub.
# Do not run it on your own Mac: it puts the app into the Applications folder.
# The log and pictures of the screen end up in build/try.

set -euo pipefail
cd "$(dirname "$0")/.."
[ -n "${GITHUB_ACTIONS:-}" ] || { echo "Only for GitHub Actions"; exit 1; }

out="$PWD/build/try"
data="$out/data"
log="$data/Logs/kurakani.log"
mkdir -p "$out"

# A question to "Python", from the tests, would cover the pictures.
pkill UserNotificationCenter || true

picture() { screencapture -x "$out/$1.png" || echo "No picture: $1"; }
running() { pgrep -f "/Applications/Kurakani.app/Contents/MacOS/Kurakani --data-dir" >/dev/null; }
quit_app() {
    pkill -INT -f "/Applications/Kurakani.app/Contents/MacOS/Kurakani --data-dir" || true
    for _ in $(seq 15); do running || return 0; sleep 1; done
    echo "It did not quit"
    exit 1
}
check_log() {
    tail -2 "$log"
    if grep -E "ERROR|CRITICAL|Traceback" "$log"; then cat "$log"; exit 1; fi
}

# A window that the self-test left behind would be mistaken for one of the app.
end_leftovers() {
    if pgrep -fl "Kurakani.app/Contents/MacOS/Kurakani"; then
        echo "Ending what the self-test left behind"
        pkill -9 -f "Kurakani.app/Contents/MacOS/Kurakani" || true
        sleep 2
    fi
}
end_leftovers

volume=$(hdiutil attach -nobrowse -readonly dist/*.dmg | sed -n 's|.*\(/Volumes/.*\)|\1|p')
ls -l "$volume"
[ "$(readlink "$volume/Applications")" = /Applications ]

echo "--- From the disk image it must ask to be moved"
open "$volume/Kurakani.app"
sleep 12
picture 1-disk-image
pgrep -fl "display alert" | grep -q "Applications folder"
pkill -f "display alert" || true
sleep 3
if pgrep -f "$volume/Kurakani.app" >/dev/null; then echo "It is still running"; exit 1; fi

echo "--- From Applications it must start"
ditto "$volume/Kurakani.app" /Applications/Kurakani.app
hdiutil detach "$volume" -quiet || true
codesign --verify --deep --strict /Applications/Kurakani.app
open /Applications/Kurakani.app --args --data-dir "$data"
sleep 20
picture 2-started
running

echo "--- Wait for the speech model"
for _ in $(seq 150); do
    grep -q "Ready. Hold" "$log" && break
    sleep 3
done
# The speed check runs once after the model is ready. On a slow Mac it shows a message.
for _ in $(seq 20); do
    grep -q "Speed check" "$log" && break
    sleep 3
done
sleep 3
picture 3-model-ready
pkill -f "display alert" || true
cat "$log"
grep -q "Ready. Hold" "$log"
running

echo "--- It must have no Dock icon, and end without an error"
lsappinfo list | grep -A12 '"Kurakani"' | grep -E '"Kurakani"|type=' || true
if lsappinfo list | grep -A12 '"Kurakani"' | grep -q 'type="Foreground"'; then
    echo "It has a Dock icon"
    exit 1
fi
.venv-build/bin/python installer/try_dictation.py "$out" --permissions
if defaults read com.apple.dock recent-apps | grep -i kurakani; then
    echo "It was shown in the Dock"
    exit 1
fi
quit_app
check_log

echo "--- The self-test again, now with the speech model"
/Applications/Kurakani.app/Contents/MacOS/Kurakani --self-test "$out/self-test.txt" \
    --data-dir "$data" || { cat "$out/self-test.txt"; exit 1; }
cat "$out/self-test.txt"
end_leftovers

echo "--- Use it. Started from here it has all permissions, unlike above"
# The microphone of this computer is always silent. This driver plays back what it gets.
if brew install --quiet --cask blackhole-2ch >/dev/null 2>&1; then
    sudo killall coreaudiod || true
    sleep 5
    sed -i '' 's/"microphone": ""/"microphone": "BlackHole 2ch"/' "$data/config.json"
fi
sed -i '' 's/"live_preview": false/"live_preview": true/' "$data/config.json"
say -a '?'
rm "$log"
/Applications/Kurakani.app/Contents/MacOS/Kurakani --data-dir "$data" &
result=0
.venv-build/bin/python installer/try_dictation.py "$out" || result=$?
quit_app
cat "$log"
rm -rf "$data/Cache"
[ "$result" -eq 0 ]
check_log
