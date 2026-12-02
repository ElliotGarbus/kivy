#!/usr/bin/env bash
# Build, install and run the W4b measurements (src/w4b.py) on one device,
# then save logcat, w4b.json and the device name under results/<SERIAL>-w4b/.
#
#   ./run_w4b.sh SERIAL [ABI]      (ABI: arm64_v8a, the default, or x86_64)
#
# PHASES picks parts of w4b.run() (default: all), e.g. PHASES="warm mic".
# The microphone recordings are saved next to w4b.json as *.wav.
# TESTS is the W4b checkout (its S2 audio_fixtures are bundled). Run
# `python make_wheels.py "$TESTS"` and `kivyforge lock -p android` first.
# The device's media volume is set to 60% during the run, then restored;
# the loop gaps are recorded through the microphone, so keep it quiet.
set -euo pipefail

SERIAL=$1
ABI=${2:-arm64_v8a}
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
TESTS=${TESTS:-/c/Users/ellio/PycharmProjects/KivyPRs-audio-android}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
TIMEOUT=${TIMEOUT:-600}

cd "$(dirname "$0")"
rm -rf src/fixtures
cp -r "$TESTS/kivy/tests/audio_fixtures" src/fixtures
echo w4b > src/mode.txt
rm -f src/w4b_phases.txt
[ -n "${PHASES:-}" ] && echo "$PHASES" > src/w4b_phases.txt

OUT=results/$SERIAL-w4b
mkdir -p "$OUT"
rm -rf "${OUT:?}"/*
# Git Bash rewrites arguments that look like POSIX paths (/data/...).
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

kivyforge build -p android --debug --abi "$ABI"
rm -f src/mode.txt src/w4b_phases.txt
adb install -r -g audio-check-android/app/build/outputs/apk/debug/app-debug.apk
adb shell am force-stop "$PKG"
adb logcat -c
"$ADB" -s "$SERIAL" logcat -v threadtime > "$OUT/logcat.txt" &
LOGCAT=$!
# In Git Bash, kill stops only the MSYS wrapper; adb.exe keeps running.
WINPID=$(cat /proc/$LOGCAT/winpid 2>/dev/null || true)
trap 'kill $LOGCAT 2>/dev/null; [ -n "$WINPID" ] && taskkill //F //PID "$WINPID" > /dev/null 2>&1 || true' EXIT
adb shell am start -n "$PKG/$ACTIVITY" > /dev/null

start=$(date +%s)
until grep -qE 'ACHECK (DONE|FAIL)' "$OUT/logcat.txt"; do
    if [ $(( $(date +%s) - start )) -gt "$TIMEOUT" ]; then
        echo "timed out after ${TIMEOUT}s"
        break
    fi
    sleep 3
done

echo "$(adb shell getprop ro.product.model | tr -d '\r'), API $(adb shell getprop ro.build.version.sdk | tr -d '\r')" > "$OUT/device.txt"
grep -oE 'ACHECK .*' "$OUT/logcat.txt" | cut -c1-600 || true
DIR=$(grep -oE 'ACHECK DONE .*' "$OUT/logcat.txt" | awk '{print $3}' | tr -d '\r' || true)
if [ -n "$DIR" ]; then
    adb exec-out run-as "$PKG" cat "$DIR/w4b.json" > "$OUT/w4b.json"
    for f in $(adb shell run-as "$PKG" ls "$DIR" | tr -d '\r' | grep '\.wav$'); do
        adb exec-out run-as "$PKG" cat "$DIR/$f" > "$OUT/$f"
        adb shell run-as "$PKG" rm "$DIR/$f"
    done
    echo "results in $OUT"
fi
