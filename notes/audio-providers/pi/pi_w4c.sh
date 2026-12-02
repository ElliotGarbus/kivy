#!/usr/bin/env bash
# Runs on the Pi (fed by run_w4c_on_pi.sh): build the S4 tree against the
# existing dependencies, run the sdl3 audio tests and w4c_measure.py.
# Logs go to stderr; stdout carries only the results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-w4c-run
DEPS=$HOME/kivy-src/kivy-dependencies
SRC=$HOME/kivy-w4c
VENV=$HOME/kivy-s2-venv
log() { echo "== $* ($(date +%T))"; }

export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
if [ -S "$XDG_RUNTIME_DIR/wayland-0" ]; then
  export WAYLAND_DISPLAY=wayland-0 SDL_VIDEO_DRIVER=wayland
else
  export DISPLAY=:0 SDL_VIDEO_DRIVER=x11
fi
export KIVY_NO_ARGS=1
export LD_LIBRARY_PATH="$DEPS/dist/lib:$DEPS/dist/lib64"

mkdir -p "$R/out"
rm -rf "$SRC"; mkdir -p "$SRC"; tar -xf "$R/kivy-w4c.tar" -C "$SRC"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q -U pip "setuptools~=82.0.0" \
  "cython>=0.29.1,<=3.2.0" wheel psutil pytest
log "SDL3_mixer: $(ls "$DEPS"/dist/lib*/libSDL3_mixer.so.* 2>/dev/null | xargs -n1 basename | tr '\n' ' ')"
log "building"
if (cd "$SRC" && KIVY_DEPS_ROOT="$DEPS" USE_X11=1 "$VENV/bin/pip" install \
    --no-build-isolation -e . > "$R/out/build.log" 2>&1); then
  log "tests"
  cd "$SRC"
  timeout 1800 "$VENV/bin/python" -m pytest \
    kivy/tests/test_audio_behavior.py -k sdl3 \
    -rfEXx -q -p no:cacheprovider --junitxml="$R/out/behavior.xml" \
    > "$R/out/behavior.log" 2>&1
  echo "behavior exit $?"
  tail -4 "$R/out/behavior.log"
  timeout 900 "$VENV/bin/python" -m pytest \
    kivy/tests/test_audio.py kivy/tests/test_audio_contracts.py \
    -rfEXx -q -p no:cacheprovider --junitxml="$R/out/other.xml" \
    > "$R/out/other.log" 2>&1
  echo "other exit $?"
  tail -4 "$R/out/other.log"
  log "measure (damaged files, loop gaps)"
  "$VENV/bin/pip" install -q soundcard numpy
  log "default sink: $(pactl get-default-sink 2>&1)"
  cd "$R/audio/tools"
  timeout 900 "$VENV/bin/python" w4c_measure.py --label pi5 --tests "$SRC" \
    > "$R/out/measure.log" 2>&1
  echo "measure exit $?"
  grep -E '^W4C|Traceback' "$R/out/measure.log" | cut -c1-220
  cp "$R/audio/results/W4c-pi5.json" "$R/out/" 2>/dev/null
else
  tail -40 "$R/out/build.log"
fi

log "done"
tar -cf - -C "$R/out" . >&3
