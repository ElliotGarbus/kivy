#!/usr/bin/env bash
# One SSH login (one password): send the W6 gstplayer streams branch, the
# test servers (SP4, radio, RTSP) and tools/w6_streams.py to the Pi, build
# it, run the gstplayer tests and the stream cases there (pi_w6g.sh), and
# unpack the results into ../results/pi5-w6/. Run from Git Bash:
#
#   ./run_w6g_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
REF=${REF:-audio-gstplayer-streams}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
# Otherwise text=auto files (the shell scripts) are archived with CRLF.
git -C "$KIVY" -c core.autocrlf=false -c core.eol=lf archive --format=tar \
  -o "$P/kivy-w6g.tar" "$REF"
mkdir -p "$P/audio/spikes" "$P/audio/android-check/src"
cp -r "$NOTES/tools" "$P/audio/"
cp "$NOTES/android-check/src/w5_streams.py" "$P/audio/android-check/src/"
cp -r "$NOTES/spikes/SP4" "$P/audio/spikes/"
tr -d '\r' < pi_w6g.sh > "$P/pi_w6g.sh"
echo "payload: $(du -sh "$P" | cut -f1), W6 $(git -C "$KIVY" rev-parse --short "$REF")"

mkdir -p "$NOTES/results/pi5-w6"
tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-w6g-run && mkdir -p ~/audio-w6g-run && tar -xf - -C ~/audio-w6g-run && bash ~/audio-w6g-run/pi_w6g.sh' \
  | tar -xvf - -C "$NOTES/results/pi5-w6"
