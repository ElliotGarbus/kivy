#!/bin/sh
# Copy the scripts and fixtures into src/ and the wheels into wheels/.
# Usage: ./prepare.sh <wheelhouse-prefix> <scenario> [args]
#   e.g. ./prepare.sh ../../../../ios-build/wheelhouse-sp1 sp1
#        ./prepare.sh ../../../../ios-build/wheelhouse-sp1 sp4 http://<mac-ip>:8765
set -e
cd "$(dirname "$0")"
prefix=$1
scenario=$2
shift 2
arg="$*"
rm -rf src/fixtures wheels/*.whl
cp -R ../fixtures src/fixtures
cp ../tools/format_probe.py ../spikes/SP1/sp1_badfiles.py \
    ../spikes/SP3/sp3_offmain.py ../spikes/SP4/sp4_streams.py src/
cp "$prefix"-*/kivy-*.whl wheels/
printf '%s\n' "$scenario${arg:+ $arg}" > src/scenario.txt
ls wheels/
