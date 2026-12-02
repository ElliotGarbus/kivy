#!/usr/bin/env bash
# One SSH login (one password): send the S4 tree (sdl3 contract with S1 and
# S2), the fixtures and tools/w4c_measure.py to the Pi, build it and run the
# sdl3 audio tests and the measurements there (pi_w4c.sh), and unpack the
# results into ../results/pi5-w4c/. Run from Git Bash:
#
#   ./run_w4c_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
REF=${REF:-audio-sdl3-contract-test}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
# Otherwise text=auto files (the shell scripts) are archived with CRLF.
git -C "$KIVY" -c core.autocrlf=false -c core.eol=lf archive --format=tar \
  -o "$P/kivy-w4c.tar" "$REF"
mkdir -p "$P/audio/results" "$P/audio/spikes"
cp -r "$NOTES/fixtures" "$NOTES/tools" "$P/audio/"
cp -r "$NOTES/spikes/SP6" "$P/audio/spikes/"
tr -d '\r' < pi_w4c.sh > "$P/pi_w4c.sh"
echo "payload: $(du -sh "$P" | cut -f1), S4 $(git -C "$KIVY" rev-parse --short "$REF")"

mkdir -p "$NOTES/results/pi5-w4c"
tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-w4c-run && mkdir -p ~/audio-w4c-run && tar -xf - -C ~/audio-w4c-run && bash ~/audio-w4c-run/pi_w4c.sh' \
  | tar -xvf - -C "$NOTES/results/pi5-w4c"
