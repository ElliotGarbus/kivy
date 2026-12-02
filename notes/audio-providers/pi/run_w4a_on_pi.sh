#!/usr/bin/env bash
# One SSH login (one password): send the W4a test tree (gstplayer contract
# with S2 merged), the fixtures and tools/w4a_measure.py to the Pi, build it
# and run the audio tests and the measurements there (pi_w4a.sh), and unpack
# the results into ../results/pi5-w4a/. Run from Git Bash:
#
#   ./run_w4a_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
REF=${REF:-audio-gstplayer-contract-test}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
# Otherwise text=auto files (the shell scripts) are archived with CRLF.
git -C "$KIVY" -c core.autocrlf=false -c core.eol=lf archive --format=tar \
  -o "$P/kivy-w4a.tar" "$REF"
mkdir -p "$P/audio/results" "$P/audio/spikes"
cp -r "$NOTES/fixtures" "$NOTES/tools" "$P/audio/"
cp -r "$NOTES/spikes/SP6" "$P/audio/spikes/"
tr -d '\r' < pi_w4a.sh > "$P/pi_w4a.sh"
echo "payload: $(du -sh "$P" | cut -f1), W4a test $(git -C "$KIVY" rev-parse --short "$REF")"

mkdir -p "$NOTES/results/pi5-w4a"
tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-w4a-run && mkdir -p ~/audio-w4a-run && tar -xf - -C ~/audio-w4a-run && bash ~/audio-w4a-run/pi_w4a.sh' \
  | tar -xvf - -C "$NOTES/results/pi5-w4a"
