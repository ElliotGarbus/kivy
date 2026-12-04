"""Plays each URL given with one provider (PROBE_PROVIDER: mediafoundation,
the default, or gstplayer) for PROBE_SECONDS (8) and prints pos and length
every 0.5 s: why a live stream does or doesn't start. PROBE_DELAY seconds
(0) pass between load() and play().

    python w6_radio_probe.py URL [URL ...]
"""
import os
import sys
import time

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.clock import Clock  # noqa: E402

if os.environ.get("PROBE_PROVIDER") == "gstplayer":
    from kivy.core.audio_output.audio_gstplayer import (  # noqa: E402
        SoundGstplayer as Provider)
else:
    from kivy.core.audio_output.audio_mediafoundation import (  # noqa: E402
        SoundMediaFoundation as Provider)


def probe(url, seconds=8):
    events = []
    t0 = time.monotonic()
    s = Provider(source=url)
    for name in ("on_eos", "on_error", "on_stop"):
        s.bind(**{name: lambda snd, *a, n=name: events.append(
            (round(time.monotonic() - t0, 2), n) + a)})
    s.volume = 0.05
    delay = float(os.environ.get("PROBE_DELAY", 0))
    while time.monotonic() - t0 < delay:
        Clock.tick()
        time.sleep(0.02)
    s.play()
    rows = []
    while time.monotonic() - t0 < seconds:
        Clock.tick()
        time.sleep(0.02)
        if not rows or time.monotonic() - t0 >= rows[-1][0] + 0.5:
            rows.append((round(time.monotonic() - t0, 2),
                         round(s.get_pos(), 2), round(s.length, 2)))
    s.unload()
    print(url)
    print("  pos:", " ".join("%s:%s" % (t, p) for t, p, _ in rows))
    print("  length:", rows[-1][2], "events:", events, flush=True)


seconds = float(os.environ.get("PROBE_SECONDS", 8))
for url in sys.argv[1:]:
    probe(url, seconds)
