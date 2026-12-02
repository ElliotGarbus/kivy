#!/usr/bin/env bash
# One SSH login (one password): send M1's tree, the S1+S2 test tree, the
# fixtures and the probe scripts to the Pi, run W2 and S2 there
# (pi_w2_s2.sh), and unpack the results into ../results/. Run from Git Bash:
#
#   ./run_w2_s2_on_pi.sh
set -euo pipefail
cd "$(dirname "$0")"
NOTES=$(cd .. && pwd)
KIVY=${KIVY:-/c/Users/ellio/PycharmProjects/KivyPRs}
M1_REF=${M1_REF:-origin/audio-sdl3-first}
S2_REF=${S2_REF:-audio-mediafoundation-test}
HOST=${HOST:-edgarbus@10.168.168.202}

P=$(mktemp -d)
trap 'rm -rf "$P"' EXIT
# Otherwise text=auto files (the shell scripts) are archived with CRLF.
GIT_LF=(-c core.autocrlf=false -c core.eol=lf)
git -C "$KIVY" "${GIT_LF[@]}" archive --format=tar -o "$P/kivy-m1.tar" "$M1_REF"
git -C "$KIVY" "${GIT_LF[@]}" archive --format=tar -o "$P/kivy-s2.tar" "$S2_REF"
mkdir -p "$P/audio/results"
cp -r "$NOTES/fixtures" "$NOTES/tools" "$P/audio/"
tr -d '\r' < pi_w2_s2.sh > "$P/pi_w2_s2.sh"
echo "payload: $(du -sh "$P" | cut -f1)," \
  "M1 $(git -C "$KIVY" rev-parse --short "$M1_REF")," \
  "S2 test $(git -C "$KIVY" rev-parse --short "$S2_REF")"

tar -cf - -C "$P" . | /c/Windows/System32/OpenSSH/ssh.exe -o HostKeyAlias=raspberrypi.local "$HOST" \
  'rm -rf ~/audio-w2-run && mkdir -p ~/audio-w2-run && tar -xf - -C ~/audio-w2-run && bash ~/audio-w2-run/pi_w2_s2.sh' \
  | tar -xvf - -C "$NOTES/results"
