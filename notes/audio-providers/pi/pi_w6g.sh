#!/usr/bin/env bash
# Runs on the Pi (fed by run_w6g_on_pi.sh): build the W6 gstplayer streams
# branch against the existing dependencies, run the gstplayer tests, then the
# stream cases through SoundLoader with the three test servers running here.
# Logs go to stderr; stdout carries only the results tar.
set -u
exec 3>&1 1>&2
R=$HOME/audio-w6g-run
DEPS=$HOME/kivy-src/kivy-dependencies
SRC=$HOME/kivy-w6g
VENV=$HOME/kivy-s2-venv
log() { echo "== $* ($(date +%T))"; }

export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
if [ -S "$XDG_RUNTIME_DIR/wayland-0" ]; then
  export WAYLAND_DISPLAY=wayland-0 SDL_VIDEO_DRIVER=wayland
else
  export DISPLAY=:0 SDL_VIDEO_DRIVER=x11
fi
export KIVY_NO_ARGS=1

mkdir -p "$R/out"
log "GStreamer $(gst-launch-1.0 --version | sed -n 2p)"
for e in souphttpsrc hlsdemux2 hlsdemux dashdemux2 rtspsrc; do
  gst-inspect-1.0 "$e" > /dev/null 2>&1 && echo "  $e: yes" || echo "  $e: no"
done | tee "$R/out/plugins.txt"

rm -rf "$SRC"; mkdir -p "$SRC"; tar -xf "$R/kivy-w6g.tar" -C "$SRC"
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q -U pip "setuptools~=82.0.0" \
  "cython>=0.29.1,<=3.2.0" wheel psutil pytest numpy soundfile
log "building"
if ! (cd "$SRC" && KIVY_DEPS_ROOT="$DEPS" USE_X11=1 "$VENV/bin/pip" install \
    --no-build-isolation -e . > "$R/out/build.log" 2>&1); then
  tail -40 "$R/out/build.log"
  tar -cf - -C "$R/out" . >&3
  exit 1
fi
export LD_LIBRARY_PATH="$DEPS/dist/lib:$DEPS/dist/lib64"

log "tests"
cd "$SRC"
timeout 1200 "$VENV/bin/python" -m pytest kivy/tests/test_audio_gstplayer.py \
  kivy/tests/test_audio_contracts.py kivy/tests/test_audio_provider.py \
  kivy/tests/test_audio.py -rfEXs -q -p no:cacheprovider \
  --junitxml="$R/out/tests.xml" > "$R/out/tests.log" 2>&1
echo "pytest exit $?"
tail -4 "$R/out/tests.log"

log "stream cases"
"$VENV/bin/python" "$R/audio/spikes/SP4/stream_server.py" > "$R/out/sp4.log" 2>&1 &
P1=$!
"$VENV/bin/python" "$R/audio/tools/radio_server.py" > "$R/out/radio.log" 2>&1 &
P2=$!
"$VENV/bin/python" "$R/audio/tools/rtsp_server.py" > "$R/out/rtsp.log" 2>&1 &
P3=$!
sleep 3
cd "$R/audio/tools"
KIVY_LOG_MODE=PYTHON timeout 900 "$VENV/bin/python" w6_streams.py \
  --provider loader --radio http://127.0.0.1:8766 \
  --internet https://ice1.somafm.com/groovesalad-128-mp3 \
  --rtsp 127.0.0.1 --out "$R/out/gst-streams.json" \
  > "$R/out/gst-streams.log" 2>&1
echo "streams exit $?"
kill $P1 $P2 $P3 2> /dev/null
grep -c '^W5S' "$R/out/gst-streams.log"

log "done"
tar -cf - -C "$R/out" . >&3
