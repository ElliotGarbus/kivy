"""W4c: sdl3 audio provider checks on the S4 build.

    python w4c_measure.py --label LABEL --tests KIVY_CHECKOUT [--no-capture]

- the decoders ``sdl3`` claims;
- every ``damaged.*`` file of S2's fixtures (``KIVY_CHECKOUT/kivy/tests/
  audio_fixtures``) with ``loop`` off and on: ``SoundLoadError``, or the
  events (with times) and state up to 12 s after ``play()``;
- with capture (``soundcard`` + ``numpy``, see ``spikes/SP6/sp6_loop.py``):
  loop gaps for ``tone10.wav`` and the ``short1`` files, and the rate of a
  ``pitch = 1.5`` loop in its first and second pass.

Writes ``../results/W4c-<label>.json``.
"""
import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("KIVY_NO_ARGS", "1")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "spikes" / "SP6"))
import sp6_loop as sp6  # noqa: E402

FIX = HERE.parent / "fixtures"
EXTS = ("wav", "flac", "mp3", "ogg", "opus", "m4a", "aac", "aiff")
ROWS = []


def emit(row):
    ROWS.append(row)
    print("W4C " + json.dumps(row), flush=True)


def events_of(sound, t0):
    events = []
    for name in ("on_play", "on_stop", "on_eos", "on_error"):
        sound.fbind(name, lambda *a, name=name: events.append(
            (name, round(time.monotonic() - t0, 3))))
    return events


def damaged_row(cls, Clock, SoundLoadError, path, loop):
    t0 = time.monotonic()
    try:
        sound = cls(source=str(path))
    except SoundLoadError as e:
        emit({"type": "damaged", "file": path.name, "loop": loop,
              "load_error": str(e)})
        return
    sound.volume = 0.2
    sound.loop = loop
    events = events_of(sound, t0)
    sound.play()
    end = time.monotonic() + 12
    while time.monotonic() < end and sound.state != "stop":
        Clock.tick()
        time.sleep(0.01)
    for _ in range(30):
        Clock.tick()
        time.sleep(0.01)
    emit({"type": "damaged", "file": path.name, "loop": loop,
          "length": round(sound.length, 3), "state": sound.state,
          "events": events})
    sound.unload()


def loop_row(cls, Clock, name, seconds, pitch=1.0):
    sound = cls(source=str(FIX / name))
    length = sound.length
    sound.volume = 0.5
    sound.loop = True
    sound.pitch = pitch
    t0 = time.monotonic()
    events = events_of(sound, t0)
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
    # let the tail leave the loopback buffer before the next capture
    time.sleep(1.0)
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
    ap.add_argument("--tests", required=True,
                    help="Kivy checkout with S2's audio_fixtures")
    ap.add_argument("--no-capture", action="store_true")
    args = ap.parse_args()
    if not args.no_capture:
        # soundcard initializes COM (MTA) in the importing thread; doing it
        # here keeps it alive for every recorder thread.
        import soundcard  # noqa: F401

    from kivy.clock import Clock
    from kivy.core.audio_output import SoundLoadError
    from kivy.core.audio_output.audio_sdl3 import SoundSDL3
    emit({"type": "info", "label": args.label, "platform": sys.platform,
          "extensions": sorted(SoundSDL3.extensions())})

    damaged = Path(args.tests) / "kivy" / "tests" / "audio_fixtures"
    claimed = set(SoundSDL3.extensions())
    for ext in EXTS:
        path = damaged / ("damaged." + ext)
        if ext in claimed and path.exists():
            for loop in (False, True):
                damaged_row(SoundSDL3, Clock, SoundLoadError, path, loop)

    if not args.no_capture:
        loop_row(SoundSDL3, Clock, "tone10.wav", 22)
        for ext in ("wav", "ogg", "flac", "mp3", "opus"):
            try:
                loop_row(SoundSDL3, Clock, "short1." + ext, 5.5)
            except SoundLoadError as e:
                emit({"type": "loop", "file": "short1." + ext,
                      "claimed": ext in claimed, "load_error": str(e)})
        loop_row(SoundSDL3, Clock, "tone10.wav", 15, pitch=1.5)

    out = HERE.parent / "results" / ("W4c-%s.json" % args.label)
    out.write_text(json.dumps(ROWS, indent=2) + "\n")
    print("W4C-DONE", out)


if __name__ == "__main__":
    sys.exit(main())
