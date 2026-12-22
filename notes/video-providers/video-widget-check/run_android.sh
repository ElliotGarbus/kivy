#!/usr/bin/env bash
# Run the installed check with the old and the new video modules:
#   ./run_android.sh SERIAL
set -euo pipefail
cd "$(dirname "$0")"
ADB=${ADB:-/c/Android/Sdk/platform-tools/adb.exe}
PKG=org.kivyforge.videowidgetcheck
adb() { "$ADB" -s "$1" "${@:2}"; }
mkdir -p results
for which in old new; do
    out=results/$1-$which.txt
    adb "$1" shell setprop debug.videocheck $which
    adb "$1" shell am force-stop $PKG
    adb "$1" logcat -c
    adb "$1" shell am start -n $PKG/org.kivy.android.PythonActivity > /dev/null
    for _ in $(seq 100); do
        adb "$1" logcat -d -v raw > "$out.log"
        grep -q 'VCHECK DONE' "$out.log" && break
        sleep 1
    done
    echo "== $which"
    grep -aE 'VCHECK|Traceback|VideoAndroid.*(ERROR|WARN)' "$out.log" | tee "$out"
done
adb "$1" shell setprop debug.videocheck "''"
