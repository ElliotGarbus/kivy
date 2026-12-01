#!/usr/bin/env bash
# Runs on the Pi (fed by run_w1_on_pi.sh): build the sent Kivy tree into its
# own venv against ~/kivy-src's SDL3 dependency build, then run W1's probe
# and W-SP1's two scripts. Logs go to stderr; stdout carries only the
# results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-w1-run
SRC=$HOME/kivy-audio-src
VENV=$HOME/kivy-audio-venv
DEPS=$HOME/kivy-src/kivy-dependencies
log() { echo "== $* ($(date +%T))"; }

log "SDL3 libraries: $(ls "$DEPS/dist/lib" | grep -E '^libSDL3(_mixer)?\.so\.[0-9.]+$' | tr '\n' ' ')"
rm -rf "$SRC"; mkdir -p "$SRC"; tar -xf "$R/kivy.tar" -C "$SRC"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q -U pip "setuptools~=82.0.0" "cython>=0.29.1,<=3.2.0" wheel || exit 1
log "building kivy"
KIVY_DEPS_ROOT="$DEPS" USE_X11=1 KIVY_SPLIT_EXAMPLES=1 \
  "$VENV/bin/pip" install --no-build-isolation --force-reinstall "$SRC" \
  > "$R/kivy-build.log" 2>&1 || { tail -40 "$R/kivy-build.log"; exit 1; }
log "kivy built"

export LD_LIBRARY_PATH="$DEPS/dist/lib:$DEPS/dist/lib64"
export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
if [ -S "$XDG_RUNTIME_DIR/wayland-0" ]; then
  export WAYLAND_DISPLAY=wayland-0 SDL_VIDEO_DRIVER=wayland
else
  export DISPLAY=:0 SDL_VIDEO_DRIVER=x11
fi
export KIVY_NO_ARGS=1 PROBE_VOLUME=${PROBE_VOLUME:-0.1}

cd "$R/audio/tools"
"$VENV/bin/python" sdl3_decoders.py --out ../results/pi5-w1/sdl3_decoders.json 2>&1 | grep SDL3DECODERS
log "format_probe on $SDL_VIDEO_DRIVER"
timeout 900 "$VENV/bin/python" format_probe.py --label w1 \
  --out ../results/pi5-w1/probe.json > "$R/probe.log" 2>&1
echo "exit $?"
grep -E 'Audio_output|Installed at|Traceback' "$R/probe.log" | sed 's/\x1b\[[0-9;]*m//g' | cut -c1-200

cd "$R/audio/spikes/W-SP1"
log "wsp1_badfiles"
timeout 900 "$VENV/bin/python" wsp1_badfiles.py --label pi5 --timing > "$R/wsp1.log" 2>&1
echo "exit $?"
log "gst_error_timing"
timeout 300 "$VENV/bin/python" gst_error_timing.py \
  --out ../../results/pi5-wsp1/gst_timing.json > "$R/gst_timing.log" 2>&1
echo "exit $?"
grep -h Traceback -A 15 "$R/wsp1.log" "$R/gst_timing.log" | head -40

log "done; logs in $R"
tar -cf - -C "$R/audio/results" . >&3
