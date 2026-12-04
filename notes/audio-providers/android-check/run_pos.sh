#!/usr/bin/env bash
# Build, install and run the get_pos() probe (src/posprobe.py) on one
# device; logcat and posprobe.json go to results/<SERIAL>-pos/.
# Needs src/s2/audio_fixtures (run_s2.sh copies it there).
#
#   ./run_pos.sh SERIAL
set -euo pipefail

SERIAL=$1
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
TIMEOUT=${TIMEOUT:-300}

cd "$(dirname "$0")"
echo pos > src/mode.txt

OUT=results/$SERIAL-pos
mkdir -p "$OUT"
rm -rf "${OUT:?}"/*
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

kivyforge build -p android --debug --abi arm64_v8a
adb install -r -g audio-check-android/app/build/outputs/apk/debug/app-debug.apk
adb shell am force-stop "$PKG"
adb logcat -c
"$ADB" -s "$SERIAL" logcat -v threadtime > "$OUT/logcat.txt" &
LOGCAT=$!
WINPID=$(cat /proc/$LOGCAT/winpid 2>/dev/null || true)
trap 'rm -f src/mode.txt; kill $LOGCAT 2>/dev/null; [ -n "$WINPID" ] && taskkill //F //PID "$WINPID" > /dev/null 2>&1 || true' EXIT
adb shell am start -n "$PKG/$ACTIVITY" > /dev/null
rm -f src/mode.txt

start=$(date +%s)
until grep -qE 'ACHECK (DONE|FAIL)' "$OUT/logcat.txt"; do
    if [ $(( $(date +%s) - start )) -gt "$TIMEOUT" ]; then
        echo "timed out after ${TIMEOUT}s"
        break
    fi
    sleep 3
done

grep -oE 'ACHECK .*' "$OUT/logcat.txt" | cut -c1-600 || true
DIR=$(grep -oE 'ACHECK DONE .*' "$OUT/logcat.txt" | awk '{print $3}' | tr -d '\r' || true)
if [ -n "$DIR" ]; then
    adb exec-out run-as "$PKG" cat "$DIR/posprobe.json" > "$OUT/posprobe.json"
    echo "results in $OUT"
fi
