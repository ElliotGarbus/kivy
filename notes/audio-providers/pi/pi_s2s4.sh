#!/usr/bin/env bash
# Runs on the Pi (fed by run_s2s4_on_pi.sh): build S2 and S4 against the
# existing dependencies and run the behavior, contract and provider tests.
# Logs go to stderr; stdout carries only the results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-s2s4-run
DEPS=$HOME/kivy-src/kivy-dependencies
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
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q -U pip "setuptools~=82.0.0" \
  "cython>=0.29.1,<=3.2.0" wheel psutil pytest
log "SDL3_mixer: $(ls "$DEPS"/dist/lib*/libSDL3_mixer.so.* 2>/dev/null | xargs -n1 basename | tr '\n' ' ')" \
  2>&1 | tee "$R/out/mixer.txt"
for n in s2 s4; do
  SRC=$HOME/kivy-${n}r
  rm -rf "$SRC"; mkdir -p "$SRC"; tar -xf "$R/kivy-${n}r.tar" -C "$SRC"
  log "building $n"
  if ! (cd "$SRC" && KIVY_DEPS_ROOT="$DEPS" USE_X11=1 "$VENV/bin/pip" install \
      --no-build-isolation -e . > "$R/out/$n-build.log" 2>&1); then
    tail -40 "$R/out/$n-build.log"
    continue
  fi
  cd "$SRC"
  "$VENV/bin/python" -c "from kivy.core.audio_output.audio_sdl3 import SoundSDL3; print('sdl3 claims aiff:', 'aiff' in SoundSDL3.extensions())" \
    2>&1 | grep claims > "$R/out/$n-aiff.txt"
  log "tests $n"
  timeout 2400 "$VENV/bin/python" -m pytest kivy/tests/test_audio_behavior.py \
    kivy/tests/test_audio_contracts.py kivy/tests/test_audio_provider.py \
    -rfEXx -q -p no:cacheprovider --junitxml="$R/out/$n.xml" \
    > "$R/out/$n.log" 2>&1
  echo "$n pytest exit $? :: $(tail -1 "$R/out/$n.log") :: $(cat "$R/out/$n-aiff.txt")"
done

log "done"
tar -cf - -C "$R/out" . >&3
