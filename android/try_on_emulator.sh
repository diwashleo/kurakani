#!/usr/bin/env bash
# Runs the tests on the emulator that is running, and then tries the signed app itself.
# Used by .github/workflows/android.yml. Expects the downloads in apk/ and release/.
set -euo pipefail
app=io.github.diwashleo.kurakani
mkdir -p results

finish() {
  timeout 60 adb logcat -d > results/logcat.txt || true
  for picture in $(adb shell ls /data/local/tmp/ | tr -d '\r' | grep '^kurakani-.*png$' || true); do
    adb pull -q "/data/local/tmp/$picture" results/ || true
  done
}
trap finish EXIT

adb logcat -G 8M || true
adb install -r -g "$(find apk -name 'app-debug.apk')"
adb install -r -g "$(find apk -name 'app-debug-androidTest.apk')"
# A new emulator is still starting its own apps, for up to a few minutes. Meanwhile nothing opens in time.
for _ in $(seq 48); do
  load=$(adb shell cat /proc/loadavg | cut -d. -f1)
  if [ "$load" -lt 3 ]; then break; fi
  sleep 5
done
echo "The emulator is ready (load $load)"
# They take about 5 minutes. If they freeze, this ends them, so that there is still a log to read.
timeout 900 adb shell am instrument -w "$app.test/androidx.test.runner.AndroidJUnitRunner" | tee results/tests.txt
# am always says that all went well, so look at what it wrote.
grep -q '^OK (' results/tests.txt

echo "The signed app"
adb uninstall "$app.test"
adb uninstall "$app"
adb logcat -c
adb install -g release/*.apk
adb shell am start -W -n "$app/.ui.MainActivity"
adb shell appops set "$app" SYSTEM_ALERT_WINDOW allow
adb shell settings put secure show_ime_with_hard_keyboard 1
adb shell settings put secure enabled_accessibility_services "$app/$app.bubble.KurakaniService"
adb shell settings put secure accessibility_enabled 1
sleep 5

look() { # writes what is on the screen, retrying while something still moves
  for _ in 1 2 3 4 5; do
    if adb shell uiautomator dump /data/local/tmp/window.xml > /dev/null 2>&1; then
      adb shell cat /data/local/tmp/window.xml && return
    fi
    sleep 2
  done
}
tap() { # the middle of the element with this text
  local bounds
  bounds=$(look | tr '>' '\n' | grep "text=\"$1\"" | head -1 | sed -E 's/.*bounds="\[([0-9]+),([0-9]+)\]\[([0-9]+),([0-9]+)\]".*/\1 \2 \3 \4/')
  read -r left top right bottom <<< "$bounds"
  adb shell input tap $(((left + right) / 2)) $(((top + bottom) / 2))
}

look | grep -q "Set up Kurakani"
tap "Try it"
sleep 2
tap "Your words appear here"
sleep 4
adb shell screencap -p /data/local/tmp/kurakani-z-signed-app.png
adb shell dumpsys window windows | grep -E "Window #.* Kurakani[} ]" # the bubble

echo "Closing it"
on() { adb shell settings get secure enabled_accessibility_services | grep -q "$app/"; }
adb shell input keyevent KEYCODE_APP_SWITCH
sleep 4
adb shell screencap -p /data/local/tmp/kurakani-z-recent-apps.png
adb shell input swipe 540 1200 540 100 200
sleep 4
on # Android itself leaves it on when the app is swiped away
# Some makers of phones do this when an app is swiped away, and then it is off.
adb shell am force-stop "$app"
sleep 3
if on; then echo "It is still on after a forced stop"; exit 1; fi
adb shell am start -W -n "$app/.ui.MainActivity"
sleep 4
adb shell screencap -p /data/local/tmp/kurakani-z-turned-off.png
look | grep -q "Turn it on again"
echo "The diagnostic report"
tap "Settings"
sleep 2
for _ in 1 2 3; do adb shell input swipe 540 1600 540 500 200; sleep 1; done
tap "Send diagnostic report"
sleep 5
adb shell screencap -p /data/local/tmp/kurakani-z-report.png
adb shell dumpsys activity activities | grep -iE "ResumedActivity.*(chooser|resolver)" # where to send it
adb root || true
sleep 3
adb wait-for-device
adb shell cat "/data/data/$app/cache/report/kurakani-report.txt" | tee results/report.txt
grep -q "Service connected" results/report.txt
grep -q "BEFORE THIS" results/report.txt || [ "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" -lt 30 ] # Android 10 does not say why
if adb logcat -d | grep -A 20 "FATAL EXCEPTION" | grep -A 18 "Process: $app"; then exit 1; fi
echo "The signed app works."
