#!/usr/bin/env bash
# Runs each stall scenario against the checked-out tests. $1 = label.
# Usage, from the Kivy checkout: bash run_stalls.sh <label> [CI]
label=$1
ci=$2
S="$(cd "$(dirname "$0")" && pwd)"
out="stalls_$label.txt"
: > "$out"
B=kivy/tests/test_audio_behavior.py
G=kivy/tests/test_audio_gstplayer.py

run() {
    id=$1; test=$2; shift 2
    res=$(env PYTHONPATH="$S" ${ci:+CI=true} "$@" \
        .venv/Scripts/python -m pytest "$test" -q -s -p no:cacheprovider \
        -p stall_plugin -rsf --timeout=400 2>&1)
    summary=$(echo "$res" | grep -E "^[0-9]+ (passed|failed|skipped|error)|^(FAILED|ERROR|SKIPPED) " | tr '\n' ' ' | cut -c1-220)
    stalls=$(echo "$res" | grep -o "stalls=[0-9]*" | tr '\n' ' ')
    echo "$id | $summary | $stalls" | tee -a "$out"
}

run A-load-unload_cycles "$B::test_unload_cycles[gstplayer-wav]" STALL_KIND=load STALL_AT=10 STALL_SECONDS=3
run B-load-restart_from_pause "$B::test_restart_from_pause[gstplayer-mp3]" STALL_KIND=load STALL_AT=1 STALL_SECONDS=3
run C-load-gst_unload_pipeline "$G::test_unload_releases_the_pipeline" STALL_KIND=load STALL_AT=5 STALL_SECONDS=3
run E-wait-loop "$B::test_loop[gstplayer-wav]" STALL_KIND=wait STALL_SCOPE=all STALL_AT=10 STALL_SECONDS=2
run F-control-play_to_end "$B::test_play_to_end[gstplayer-wav]" STALL_KIND=wait STALL_AT=5 STALL_SECONDS=3.5
run H-probe-once "$B::test_load[gstplayer-wav]" STALL_KIND=probe
run I-probe-twice-required "$B::test_load[gstplayer-wav]" STALL_KIND=probe2 KIVY_TEST_AUDIO_REQUIRE=gstplayer
run J-required-unregistered "$B::test_required_providers_are_registered" KIVY_TEST_AUDIO_REQUIRE=sdl3,nosuchprovider
