#!/usr/bin/env bash
# Build, install and run S2's test_audio_behavior.py inside the check app on
# one device, then save logcat, behavior.xml, behavior.log and the device
# name under results/<SERIAL>-s2/.
#
#   ./run_s2.sh SERIAL [ABI]      (ABI: arm64_v8a, the default, or x86_64)
#   K=random_operations ./run_s2.sh SERIAL    (only the tests pytest -k
#                                              selects)
#
# TESTS is a Kivy checkout with S1 and S2 (default: the W3 test worktree).
# Run `python make_wheels.py "$TESTS"` and `kivyforge lock -p android`
# first.
set -euo pipefail

SERIAL=$1
ABI=${2:-arm64_v8a}
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
TESTS=${TESTS:-/c/Users/ellio/PycharmProjects/KivyPRs-audio-mf}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
TIMEOUT=${TIMEOUT:-1500}

cd "$(dirname "$0")"
rm -rf src/s2 src/fixtures
mkdir -p src/s2
cp "$TESTS/kivy/tests/test_audio_behavior.py" src/s2/
cp -r "$TESTS/kivy/tests/audio_fixtures" src/s2/
cp s2_conftest.py src/s2/conftest.py
# K="random_operations" runs only the matching tests (pytest -k).
if [ -n "${K:-}" ]; then echo "$K" > src/s2/k.txt; fi
echo s2 > src/mode.txt

OUT=results/$SERIAL-s2
rm -rf "$OUT"
mkdir -p "$OUT"
# Git Bash rewrites arguments that look like POSIX paths (/data/...).
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

kivyforge build -p android --debug --abi "$ABI"
rm -f src/mode.txt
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
    sleep 5
done

echo "$(adb shell getprop ro.product.model | tr -d '\r'), API $(adb shell getprop ro.build.version.sdk | tr -d '\r')" > "$OUT/device.txt"
grep -oE 'ACHECK .*' "$OUT/logcat.txt" | cut -c1-400 || true
DIR=$(grep -oE 'ACHECK DONE .*' "$OUT/logcat.txt" | awk '{print $3}' | tr -d '\r' || true)
if [ -n "$DIR" ]; then
    adb exec-out run-as "$PKG" cat "$DIR/behavior.xml" > "$OUT/behavior.xml"
    adb exec-out run-as "$PKG" cat "$DIR/behavior.log" > "$OUT/behavior.log"
    tail -3 "$OUT/behavior.log"
    echo "results in $OUT"
fi
