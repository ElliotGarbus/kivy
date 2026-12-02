#!/usr/bin/env bash
# Build, install and run the audio check on one device, then save logcat,
# the probe and W-SP1 results and the device name under results/<SERIAL>/
# (results/<SERIAL>-<LABEL>/ when LABEL, the probe label, is not w1).
#
#   [LABEL=w2] ./run_check.sh SERIAL [ABI]   (ABI: arm64_v8a or x86_64)
#
# Run `python make_wheels.py PATH_TO_KIVY_CHECKOUT` and
# `kivyforge lock -p android` first.
set -euo pipefail

SERIAL=$1
ABI=${2:-arm64_v8a}
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
TIMEOUT=${TIMEOUT:-900}
LABEL=${LABEL:-w1}

cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
rm -rf src/fixtures src/mode.txt src/s2
cp -r "$NOTES/fixtures" src/fixtures
cp "$NOTES/tools/format_probe.py" "$NOTES/tools/sdl3_decoders.py" "$NOTES/spikes/W-SP1/wsp1_badfiles.py" src/
echo "$LABEL" > src/label.txt

OUT=results/$SERIAL
[ "$LABEL" = w1 ] || OUT=$OUT-$LABEL
rm -rf "$OUT"
mkdir -p "$OUT"
# Git Bash rewrites arguments that look like POSIX paths (/data/...).
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

kivyforge build -p android --debug --abi "$ABI"
rm -f src/label.txt
adb install -r -g audio-check-android/app/build/outputs/apk/debug/app-debug.apk
adb shell am force-stop "$PKG"
adb logcat -c
"$ADB" -s "$SERIAL" logcat -v time > "$OUT/logcat.txt" &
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
    sleep 2
done

echo "$(adb shell getprop ro.product.model | tr -d '\r'), API $(adb shell getprop ro.build.version.sdk | tr -d '\r')" > "$OUT/device.txt"
grep -oE 'ACHECK .*' "$OUT/logcat.txt" | cut -c1-400 || true
DIR=$(grep -oE 'ACHECK DONE .*' "$OUT/logcat.txt" | awk '{print $3}' | tr -d '\r' || true)
if [ -n "$DIR" ]; then
    adb exec-out run-as "$PKG" cat "$DIR/probe.json" > "$OUT/probe.json"
    adb exec-out run-as "$PKG" cat "$DIR/wsp1.json" > "$OUT/wsp1.json"
    adb exec-out run-as "$PKG" cat "$DIR/sdl3_decoders.json" > "$OUT/sdl3_decoders.json"
    echo "results in $OUT"
fi
