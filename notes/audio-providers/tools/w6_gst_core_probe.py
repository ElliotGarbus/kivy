"""Plays each URL with kivy.lib.gstplayer's GstPlayer directly (no Sound
provider) for PROBE_SECONDS (6): bus messages and the position every 0.5 s.
Tells a GStreamer problem from a provider one.

    python w6_gst_core_probe.py URL [URL ...]
"""
import os
import sys
import time

from kivy.lib.gstplayer import (
    GstPlayer, init_wait, STATE_PAUSED, STATE_PLAYING)


def probe(url, seconds):
    t0 = time.monotonic()
    player = GstPlayer(url, sink=None)
    player.build()
    player.set_volume(0.05)
    print(url)
    print("  PAUSED ->", player.set_state(STATE_PAUSED))
    print("  PLAYING ->", player.set_state(STATE_PLAYING))
    rows, seen = [], []
    while time.monotonic() - t0 < seconds:
        for m in player.pop_messages():
            if m[0] not in ("state", "duration-changed"):
                seen.append((round(time.monotonic() - t0, 2),) + tuple(
                    str(x)[:80] for x in m))
        if not rows or time.monotonic() - t0 >= rows[-1][0] + 0.5:
            rows.append((round(time.monotonic() - t0, 2),
                         round(player.position(), 2)))
        time.sleep(0.02)
    player.teardown()
    print("  pos:", " ".join("%s:%s" % r for r in rows))
    for m in seen:
        print("  ", m)
    sys.stdout.flush()


init_wait(30)
seconds = float(os.environ.get("PROBE_SECONDS", 6))
for url in sys.argv[1:]:
    probe(url, seconds)
