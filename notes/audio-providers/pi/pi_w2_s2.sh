#!/usr/bin/env bash
# Runs on the Pi (fed by run_w2_s2_on_pi.sh).
# W2: build M1's SDL3 dependencies (SDL3_mixer 3.2.4, dr_flac) next to the
#     existing ones, build M1 against them, run the probe and the decoder list.
# S2: build the S1+S2 test branch against the existing dependencies (what
#     upstream builds) and run test_audio_behavior.py.
# Logs go to stderr; stdout carries only the results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-w2-run
OLD_DEPS=$HOME/kivy-src/kivy-dependencies
M1_DEPS=$HOME/kivy-m1-deps/kivy-dependencies
log() { echo "== $* ($(date +%T))"; }

build_kivy() {  # name tar deps
  local src=$HOME/kivy-$1 venv=$HOME/kivy-$1-venv
  rm -rf "$src"; mkdir -p "$src"; tar -xf "$2" -C "$src"
  [ -x "$venv/bin/python" ] || python3 -m venv "$venv"
  "$venv/bin/pip" install -q -U pip "setuptools~=82.0.0" \
    "cython>=0.29.1,<=3.2.0" wheel psutil pytest || return 1
  log "building kivy $1"
  (cd "$src" && KIVY_DEPS_ROOT="$3" USE_X11=1 "$venv/bin/pip" install \
    --no-build-isolation -e . > "$R/kivy-$1-build.log" 2>&1) \
    || { tail -40 "$R/kivy-$1-build.log"; return 1; }
  log "built $1"
}

export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
if [ -S "$XDG_RUNTIME_DIR/wayland-0" ]; then
  export WAYLAND_DISPLAY=wayland-0 SDL_VIDEO_DRIVER=wayland
else
  export DISPLAY=:0 SDL_VIDEO_DRIVER=x11
fi
export KIVY_NO_ARGS=1 PROBE_VOLUME=0

log "M1 deps"
rm -rf "$HOME/kivy-m1-tools"; mkdir -p "$HOME/kivy-m1-tools" "$HOME/kivy-m1-deps"
tar -xf "$R/kivy-m1.tar" -C "$HOME/kivy-m1-tools" tools
(cd "$HOME/kivy-m1-deps" && bash "$HOME/kivy-m1-tools/tools/build_linux_dependencies.sh" \
  > "$R/m1-deps.log" 2>&1) || { tail -40 "$R/m1-deps.log"; }
log "M1 SDL3 libraries: $(ls "$M1_DEPS/dist/lib" 2>/dev/null | grep -E '^libSDL3(_mixer)?\.so\.[0-9.]+$' | tr '\n' ' ')"

if build_kivy m1 "$R/kivy-m1.tar" "$M1_DEPS"; then
  cd "$R/audio/tools"
  LD_LIBRARY_PATH="$M1_DEPS/dist/lib:$M1_DEPS/dist/lib64" \
    "$HOME/kivy-m1-venv/bin/python" sdl3_decoders.py \
    --out ../results/pi5-w2/sdl3_decoders.json 2>&1 | grep SDL3DECODERS
  log "W2 format_probe on $SDL_VIDEO_DRIVER"
  LD_LIBRARY_PATH="$M1_DEPS/dist/lib:$M1_DEPS/dist/lib64" timeout 900 \
    "$HOME/kivy-m1-venv/bin/python" format_probe.py --label w2 \
    --out ../results/pi5-w2/probe.json > "$R/probe.log" 2>&1
  echo "W2 probe exit $?"
  grep -E 'Audio_output|Traceback' "$R/probe.log" | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-200
  log "W2 existing audio tests"
  (cd "$HOME/kivy-m1" && LD_LIBRARY_PATH="$M1_DEPS/dist/lib:$M1_DEPS/dist/lib64" \
    timeout 900 "$HOME/kivy-m1-venv/bin/python" -m pytest kivy/tests/test_audio.py \
    kivy/tests/test_audio_provider.py kivy/tests/test_audio_android.py \
    -q -p no:cacheprovider > "$R/audio/results/pi5-w2/tests.log" 2>&1)
  echo "W2 tests exit $?"; tail -3 "$R/audio/results/pi5-w2/tests.log"
fi

if build_kivy s2 "$R/kivy-s2.tar" "$OLD_DEPS"; then
  log "S2 behavior suite"
  mkdir -p "$R/audio/results/pi5-s2"
  cd "$HOME/kivy-s2"
  LD_LIBRARY_PATH="$OLD_DEPS/dist/lib:$OLD_DEPS/dist/lib64" timeout 1800 \
    "$HOME/kivy-s2-venv/bin/python" -m pytest kivy/tests/test_audio_behavior.py \
    -rs -q -p no:cacheprovider \
    --junitxml="$R/audio/results/pi5-s2/behavior.xml" \
    > "$R/audio/results/pi5-s2/behavior.log" 2>&1
  echo "S2 pytest exit $?"
  tail -5 "$R/audio/results/pi5-s2/behavior.log"
fi

log "done; logs in $R"
tar -cf - -C "$R/audio/results" . >&3
