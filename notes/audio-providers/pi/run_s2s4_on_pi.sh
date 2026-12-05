#!/usr/bin/env bash
# One SSH login (one password): send S2 and S4 after the restack onto M1
# and S1 to the Pi, build and test both there (pi_s2s4.sh), and unpack the
# results into ../results/pi5-s2s4/. Run from Git Bash:
#
#   ./run_s2s4_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
S2=${S2:-9662acea5}
S4=${S4:-2c7ce0450}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
# Otherwise text=auto files (the shell scripts) are archived with CRLF.
git -C "$KIVY" -c core.autocrlf=false -c core.eol=lf archive --format=tar \
  -o "$P/kivy-s2r.tar" "$S2"
git -C "$KIVY" -c core.autocrlf=false -c core.eol=lf archive --format=tar \
  -o "$P/kivy-s4r.tar" "$S4"
tr -d '\r' < pi_s2s4.sh > "$P/pi_s2s4.sh"
echo "payload: $(du -sh "$P" | cut -f1), S2 $S2, S4 $S4"

mkdir -p "$NOTES/results/pi5-s2s4"
tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-s2s4-run && mkdir -p ~/audio-s2s4-run && tar -xf - -C ~/audio-s2s4-run && bash ~/audio-s2s4-run/pi_s2s4.sh' \
  | tar -xvf - -C "$NOTES/results/pi5-s2s4"
