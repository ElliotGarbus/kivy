#!/usr/bin/env bash
# One SSH login (one password): send a Kivy tree, the fixtures and the probe
# scripts to the Pi, build and run W1 and W-SP1 there (pi_w1.sh), and unpack
# the results into ../results/. Run from Git Bash:
#
#   ./run_w1_on_pi.sh                 (Kivy upstream/master)
#   REF=origin/some-branch ./run_w1_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
REF=${REF:-upstream/master}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
git -C "$KIVY" archive --format=tar -o "$P/kivy.tar" "$REF"
mkdir -p "$P/audio/spikes"
cp -r "$NOTES/fixtures" "$NOTES/tools" "$P/audio/"
cp -r "$NOTES/spikes/W-SP1" "$P/audio/spikes/"
tr -d '\r' < pi_w1.sh > "$P/pi_w1.sh"
echo "payload: $(du -sh "$P" | cut -f1), Kivy $REF $(git -C "$KIVY" rev-parse --short "$REF")"

tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-w1-run && mkdir -p ~/audio-w1-run && tar -xf - -C ~/audio-w1-run && bash ~/audio-w1-run/pi_w1.sh' \
  | tar -xvf - -C "$NOTES/results"
