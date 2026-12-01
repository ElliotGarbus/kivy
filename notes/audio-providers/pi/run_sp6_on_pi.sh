#!/usr/bin/env bash
# One SSH login (one password): send the SP6 scratch Kivy tree, the fixtures
# and spikes/SP6 to the Pi, build and run sp6_loop.py there (pi_sp6.sh), and
# unpack results/spikes/SP6-pi5.json into ../results/. Run from Git Bash:
#
#   ./run_sp6_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
REF=${REF:-scratch/sp6-gst-loop}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
git -C "$KIVY" archive --format=tar -o "$P/kivy.tar" "$REF"
mkdir -p "$P/audio/spikes"
cp -r "$NOTES/fixtures" "$P/audio/"
cp -r "$NOTES/spikes/SP6" "$P/audio/spikes/"
tr -d '\r' < pi_sp6.sh > "$P/pi_sp6.sh"
echo "payload: $(du -sh "$P" | cut -f1), Kivy $REF $(git -C "$KIVY" rev-parse --short "$REF")"

tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-sp6-run && mkdir -p ~/audio-sp6-run && tar -xf - -C ~/audio-sp6-run && bash ~/audio-sp6-run/pi_sp6.sh' \
  | tar -xvf - -C "$NOTES/results"
