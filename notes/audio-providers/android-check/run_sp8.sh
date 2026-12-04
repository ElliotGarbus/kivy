#!/usr/bin/env bash
# Build, install and run SP8 (src/sp8.py) on one device: sounds at once
# (launch "count"), then the background check with SDL's default lifecycle
# (launch "bg") and with SDL_HINT_ANDROID_BLOCK_ON_PAUSE=0 ("bg block0").
# For each background run this script presses Home, keeps the app out for
# 5 s and brings it back, saving the app's players from `dumpsys audio`
# before, 1 s and 4 s into the background, and after. Results under
# results/<SERIAL>-sp8/.
#
#   ./run_sp8.sh SERIAL [ABI]      (ABI: arm64_v8a, the default, or x86_64)
#   RUNS="bg" ./run_sp8.sh SERIAL  (some launches only; NOBUILD=1 skips the
#                                   build and install)
#
# Run `python make_wheels.py` with the checkout to test and
# `kivyforge lock -p android` first. The phone plays tones.
set -euo pipefail

SERIAL=$1
ABI=${2:-arm64_v8a}
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
PKG=org.kivyforge.audiocheck
ACTIVITY=org.kivy.android.PythonActivity
RUNS=${RUNS:-"count bg bg-block0"}

cd "$(dirname "$0")"
mkdir -p src/fixtures
cp ../fixtures/tone10.wav src/fixtures/
echo sp8 > src/mode.txt

OUT=results/$SERIAL-sp8
mkdir -p "$OUT"
# Git Bash rewrites arguments that look like POSIX paths (/data/...).
adb() { MSYS_NO_PATHCONV=1 "$ADB" -s "$SERIAL" "$@"; }

if [ -z "${NOBUILD:-}" ]; then
    kivyforge build -p android --debug --abi "$ABI"
    adb install -r -g audio-check-android/app/build/outputs/apk/debug/app-debug.apk
fi
rm -f src/mode.txt
echo "$(adb shell getprop ro.product.model | tr -d '\r'), API $(adb shell getprop ro.build.version.sdk | tr -d '\r')" > "$OUT/device.txt"

LOGCAT=
WINPID=
stop_logcat() {
    [ -n "$LOGCAT" ] && kill "$LOGCAT" 2>/dev/null || true
    # In Git Bash, kill stops only the MSYS wrapper; adb.exe keeps running.
    [ -n "$WINPID" ] && taskkill //F //PID "$WINPID" > /dev/null 2>&1 || true
    LOGCAT=
    WINPID=
}
trap 'stop_logcat; rm -f src/mode.txt' EXIT

# wait_for PATTERN FILE SECONDS
wait_for() {
    local start
    start=$(date +%s)
    until grep -qE "$1" "$2"; do
        if [ $(( $(date +%s) - start )) -gt "$3" ]; then
            echo "timed out waiting for '$1'"
            return 1
        fi
        sleep 0.5
    done
}

# players NAME: the app's players in `dumpsys audio`, one line each.
players() {
    local pid
    pid=$(adb shell pidof "$PKG" | tr -d '\r')
    {
        echo "== $1 $(date +%T.%N | cut -c1-12) pid $pid"
        adb shell dumpsys audio | tr -d '\r' \
            | grep -E "AudioPlaybackConfiguration .*u/pid:[0-9]+/$pid " \
            | sed -E 's/ attr:.*(mutedState:[^ ]*).*/ \1/' || echo "(no players)"
    } >> "$LOG.players.txt"
}

for run in $RUNS; do
    opts=${run//-/ }
    LOG=$OUT/$run
    rm -f "$LOG".*
    adb shell am force-stop "$PKG"
    adb logcat -c
    "$ADB" -s "$SERIAL" logcat -v threadtime > "$LOG.logcat.txt" &
    LOGCAT=$!
    WINPID=$(cat /proc/$LOGCAT/winpid 2>/dev/null || true)
    adb shell am start -n "$PKG/$ACTIVITY" --es sp8 "'$opts'" > /dev/null
    echo "== $run"
    if [[ " $opts " == *" bg "* ]]; then
        # "bg-60s": 60 s in the background instead of 5.
        BG=$(echo "$opts" | grep -oE '\b[0-9]+s\b' | tr -d s || true)
        BG=${BG:-5}
        for n in 1 2; do
            wait_for "SP8 READY $n " "$LOG.logcat.txt" 300 || break
            sleep 1
            players "$n before"
            adb shell input keyevent KEYCODE_HOME
            sleep 1
            players "$n background 1s"
            sleep $(( BG - 2 ))
            players "$n background $(( BG - 1 ))s"
            sleep 1
            adb shell am start -n "$PKG/$ACTIVITY" > /dev/null 2>&1
            sleep 2
            players "$n after"
        done
    fi
    wait_for 'ACHECK (DONE|FAIL)' "$LOG.logcat.txt" 900 || true
    stop_logcat
    grep -oE 'ACHECK .*' "$LOG.logcat.txt" | cut -c1-600 || true
    DONE=$(grep -oE 'ACHECK DONE .*' "$LOG.logcat.txt" | tr -d '\r' || true)
    if [ -n "$DONE" ]; then
        DIR=$(echo "$DONE" | awk '{print $3}')
        NAME=$(echo "$DONE" | awk '{print $4}')
        adb exec-out run-as "$PKG" cat "$DIR/$NAME" > "$LOG.json"
    fi
done
adb shell am force-stop "$PKG"
echo "results in $OUT"
