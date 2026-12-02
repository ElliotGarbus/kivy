"""W4a: gstplayer audio provider measurements on the W4a test build.

    python w4a_measure.py --label win [--no-capture]

- the first load in the process (GStreamer's initialization included) and
  ``init_seconds()``; the registry file in use is printed, so a cold run
  can delete it first;
- ``load()`` time for every ``short1`` file (median and max of 5);
- with capture (``soundcard`` + ``numpy``, see ``spikes/SP6/sp6_loop.py``):
  loop gaps for ``tone10.wav`` and the ``short1`` files, and the rate of a
  ``pitch = 1.5`` loop in its first and second pass.

Writes ``../results/W4a-<label>.json``.
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("KIVY_NO_ARGS", "1")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "spikes" / "SP6"))
import sp6_loop as sp6  # noqa: E402

FIX = HERE.parent / "fixtures"
EXTS = ("wav", "flac", "mp3", "ogg", "opus", "m4a", "aac")
ROWS = []


def emit(row):
    ROWS.append(row)
    print("W4A " + json.dumps(row), flush=True)


def loop_row(cls, Clock, name, seconds, pitch=1.0):
    sound = cls(source=str(FIX / name))
    length = sound.length
    sound.volume = 0.5
    sound.loop = True
    sound.pitch = pitch
    events = []
    sound.bind(on_eos=lambda *a: events.append("on_eos"),
               on_stop=lambda *a: events.append("on_stop"),
               on_error=lambda *a: events.append("on_error"))
    cap = {}
    t = threading.Thread(target=sp6.recorder, args=(seconds, cap))
    t.start()
    time.sleep(0.3)
    sound.play()
    while t.is_alive():
        Clock.tick()
        time.sleep(0.01)
    state = sound.state
    sound.unload()
    gaps, span, start = sp6.gaps(cap["y"])
    row = {"type": "loop", "file": name, "pitch": pitch, "seconds": seconds,
           "length": round(length, 3), "state_at_end": state,
           "events": events, "loop_gaps_ms": gaps, "loud_span_ms": span}
    if pitch != 1.0 and start is not None:
        dur = length / pitch
        row["peak_hz_first_pass"] = sp6.peak_hz(
            cap["y"], start + 0.5, start + dur - 0.5)
        row["peak_hz_second_pass"] = sp6.peak_hz(
            cap["y"], start + dur + 0.5, start + 2 * dur - 0.5)
    emit(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--no-capture", action="store_true")
    args = ap.parse_args()

    t0 = time.perf_counter()
    from kivy.core.audio_output.audio_gstplayer import SoundGstplayer
    from kivy.lib.gstplayer import _gstplayer as g
    from kivy.clock import Clock
    imported = time.perf_counter() - t0
    t0 = time.perf_counter()
    first = SoundGstplayer(source=str(FIX / "short1.wav"))
    first_load = time.perf_counter() - t0
    first.unload()
    emit({"type": "info", "label": args.label, "platform": sys.platform,
          "gstreamer": ".".join(map(str, g.get_gst_version()[:3])),
          "registry": os.environ.get("GST_REGISTRY_1_0")
          or os.environ.get("GST_REGISTRY"),
          "import_s": round(imported, 3), "first_load_s": round(first_load, 3),
          "init_s": round(g.init_seconds() or 0, 3)})

    from kivy.core.audio_output import SoundLoadError
    for ext in EXTS:
        path = FIX / ("short1." + ext)
        if not path.exists():
            continue
        times, length, error = [], None, None
        for _ in range(5):
            t0 = time.perf_counter()
            try:
                sound = SoundGstplayer(source=str(path))
            except SoundLoadError as e:
                error = str(e)
                break
            times.append((time.perf_counter() - t0) * 1000)
            length = sound.length
            sound.unload()
        row = {"type": "load", "file": path.name}
        if error:
            row["error"] = error
        else:
            row.update(median_ms=round(statistics.median(times), 1),
                       max_ms=round(max(times), 1), length=round(length, 3))
        emit(row)

    if not args.no_capture:
        loop_row(SoundGstplayer, Clock, "tone10.wav", 22)
        for ext in ("wav", "ogg", "flac", "mp3", "m4a", "opus"):
            if (FIX / ("short1." + ext)).exists():
                loop_row(SoundGstplayer, Clock, "short1." + ext, 5.5)
        loop_row(SoundGstplayer, Clock, "tone10.wav", 15, pitch=1.5)

    out = HERE.parent / "results" / ("W4a-%s.json" % args.label)
    out.write_text(json.dumps(ROWS, indent=2) + "\n")
    print("W4A-DONE", out)


if __name__ == "__main__":
    sys.exit(main())
