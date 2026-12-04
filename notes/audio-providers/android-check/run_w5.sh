#!/usr/bin/env bash
# Build, install and run the W5 stream checks (src/w5_streams.py) on one
# device, then save logcat, w5.json and the device name under
# results/<SERIAL>-w5/.
#
#   ./run_w5.sh SERIAL [ABI]      (ABI: arm64_v8a, the default, or x86_64)
#   RELEASE=1 ./run_w5.sh SERIAL  (the release variant, with R8; signed
#                                  with the debug keystore. Results come
#                                  from logcat only: w5.json can't be read)
#
# Start spikes/SP4/stream_server.py on this PC first (port 8765); the
# device reaches it through `adb reverse`. Run `python make_wheels.py` with
# the W5 checkout and `kivyforge lock -p android` first.
set -euo pipefail

SERIAL=$1
ABI=${2:-arm64_v8a}
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
TIMEOUT=${TIMEOUT:-900}

cd "$(dirname "$0")"
echo w5 > src/mode.txt

OUT=results/$SERIAL-w5
mkdir -p "$OUT"
rm -rf "${OUT:?}"/*
# Git Bash rewrites arguments that look like POSIX paths (/data/...).
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

if [ -z "${RELEASE:-}" ]; then
    kivyforge build -p android --debug --abi "$ABI"
    adb install -r -g audio-check-android/app/build/outputs/apk/debug/app-debug.apk
fi
adb reverse tcp:8765 tcp:8765
adb shell am force-stop "$PKG"
adb logcat -c
"$ADB" -s "$SERIAL" logcat -v threadtime > "$OUT/logcat.txt" &
LOGCAT=$!
# In Git Bash, kill stops only the MSYS wrapper; adb.exe keeps running.
WINPID=$(cat /proc/$LOGCAT/winpid 2>/dev/null || true)
trap 'rm -f src/mode.txt; kill $LOGCAT 2>/dev/null; [ -n "$WINPID" ] && taskkill //F //PID "$WINPID" > /dev/null 2>&1 || true; "$ADB" -s "$SERIAL" reverse --remove tcp:8765 > /dev/null 2>&1 || true' EXIT
if [ -n "${RELEASE:-}" ]; then
    # Builds, installs and launches.
    kivyforge run -p android --release --device --serial "$SERIAL" \
        --abi "$ABI" --no-follow > "$OUT/kivyforge-run.log" 2>&1
else
    adb shell am start -n "$PKG/$ACTIVITY" > /dev/null
fi
rm -f src/mode.txt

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
grep -oE 'W5S .*' "$OUT/logcat.txt" > "$OUT/w5-lines.txt" || true
DIR=$(grep -oE 'ACHECK DONE .*' "$OUT/logcat.txt" | awk '{print $3}' | tr -d '\r' || true)
if [ -n "$DIR" ] && [ -z "${RELEASE:-}" ]; then
    adb exec-out run-as "$PKG" cat "$DIR/w5.json" > "$OUT/w5.json"
    echo "results in $OUT"
fi
