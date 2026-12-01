#!/usr/bin/env bash
# Runs on the Pi (fed by run_sp6_on_pi.sh): build the SP6 scratch Kivy tree
# into ~/kivy-audio-venv, then run sp6_loop.py with a capture of the default
# sink's monitor. Logs go to stderr; stdout carries only the results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-sp6-run
SRC=$HOME/kivy-audio-src
VENV=$HOME/kivy-audio-venv
DEPS=$HOME/kivy-src/kivy-dependencies
log() { echo "== $* ($(date +%T))"; }

rm -rf "$SRC"; mkdir -p "$SRC"; tar -xf "$R/kivy.tar" -C "$SRC"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q -U pip "setuptools~=82.0.0" "cython>=0.29.1,<=3.2.0" wheel soundcard numpy || exit 1
log "building kivy"
KIVY_DEPS_ROOT="$DEPS" USE_X11=1 KIVY_SPLIT_EXAMPLES=1 \
  "$VENV/bin/pip" install --no-build-isolation --force-reinstall "$SRC" \
  > "$R/kivy-build.log" 2>&1 || { tail -40 "$R/kivy-build.log"; exit 1; }
log "kivy built"

export LD_LIBRARY_PATH="$DEPS/dist/lib:$DEPS/dist/lib64"
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
export KIVY_NO_ARGS=1
log "default sink: $(pactl get-default-sink 2>&1)"

mkdir -p "$R/audio/results/spikes"
cd "$R/audio/spikes/SP6"
log "sp6_loop"
timeout 1200 "$VENV/bin/python" sp6_loop.py --label pi5 > "$R/sp6.log" 2>&1
echo "exit $?"
grep -E '^SP6 ' "$R/sp6.log" | cut -c1-160
grep -A 15 Traceback "$R/sp6.log" | head -30

log "done; logs in $R"
tar -cf - -C "$R/audio/results" . >&3
