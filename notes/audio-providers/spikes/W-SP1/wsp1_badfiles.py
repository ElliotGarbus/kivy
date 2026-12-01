"""W-SP1: when do sdl3, gstplayer and android notice a bad file?

The Windows machine's half of SP1 (``spikes/SP1/sp1_badfiles.py``), with the
same outcome categories, for the providers on Windows, Linux, the Pi and
Android. For every ``notaudio.*`` and ``damaged.*`` fixture each provider
claims: native load result, ``length``, then ``play()``: warnings logged,
events with times, how far ``get_pos()`` got, and a classification:

  load_fails   native load failed (master returns a Sound anyway, except
               android, whose constructor raises)
  play_fails   play() logged a failure; nothing played
  stops_early  played, then stopped before 1 s of audio
  plays        played for >= 1 s (noise or silence from the bad data)
  hangs        still 'play' at the timeout with nothing played

Native load per provider:

  sdl3       ``_audiotrack.is_audio_set()`` (MIX_LoadAudio succeeded)
  gstplayer  load() returns before GStreamer opens the file: poll the bus
             for up to 2 s (C2's timeout) until preroll or an error, and
             record when it arrived (``async_ms``)
  android    the constructor returned (``MediaPlayer.prepare()`` didn't
             raise)

With --timing, also the median of 20 loads of ``short1.*`` and
``tone10.*`` (gstplayer: construction and time to preroll).

Desktop::

    python wsp1_badfiles.py --label win [--timing]

From a check app (mobile), inside an App run with
``async_run(async_lib='asyncio')``::

    from wsp1_badfiles import run
    await run(fixtures_dir, out_path, timing=True)
"""
import argparse
import asyncio
import json
import logging
import os
import statistics
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE.parent.parent / "fixtures"
RESULTS = HERE.parent.parent / "results" / "spikes"
PROVIDERS = ("sdl3", "gstplayer", "android")
GST_LOAD_TIMEOUT = 2.0
VOLUME = float(os.environ.get("PROBE_VOLUME", "0.05"))
# time.monotonic() ticks every ~15.6 ms on Windows
now = time.perf_counter


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.messages = []

    def emit(self, record):
        if record.levelno >= logging.WARNING:
            self.messages.append(record.getMessage())


def short(msg, n=90):
    return msg if len(msg) <= n else "..." + msg[-n:]


async def wait_for(pred, timeout, step=0.002):
    end = now() + timeout
    while now() < end:
        if pred():
            return True
        await asyncio.sleep(step)
    return pred()


async def native_load(cls, path, row):
    """Construct; return the Sound, or None when the native load failed."""
    t0 = now()
    try:
        sound = cls(source=str(path))
    except Exception as e:
        row["load_ms"] = round((now() - t0) * 1e3, 2)
        row["load_error"] = short(repr(e), 160)
        return None
    row["load_ms"] = round((now() - t0) * 1e3, 2)
    name = cls._provider_name
    if name == "sdl3":
        ok = bool(sound._audiotrack.is_audio_set())
    elif name == "gstplayer":
        def settled():
            sound._update(0)
            return sound._error is not None or sound._prerolled
        await wait_for(settled, GST_LOAD_TIMEOUT)
        row["async_ms"] = round((now() - t0) * 1e3, 1)
        if sound._error is not None:
            row["async_error"] = sound._error.splitlines()[0][:120]
        elif not sound._prerolled:
            row["async_timeout"] = True
        ok = sound._error is None and sound._prerolled
    else:
        ok = True
    if not ok:
        sound.unload()
        return None
    return sound


async def probe_file(cls, path, capture):
    row = {"file": path.name, "provider": cls._provider_name}
    del capture.messages[:]
    sound = await native_load(cls, path, row)
    row["load_warnings"] = [short(m) for m in capture.messages]
    if sound is None:
        row["native_loaded"] = False
        row["outcome"] = "load_fails"
        return row
    row["native_loaded"] = True
    row["length"] = round(sound.length or 0, 3)
    sound.volume = VOLUME
    events = []
    t0 = now()
    sound.bind(on_play=lambda *a: events.append(("on_play", now() - t0)),
               on_stop=lambda *a: events.append(("on_stop", now() - t0)))
    del capture.messages[:]
    t0 = now()
    try:
        sound.play()
    except Exception as e:
        row["play_error"] = short(repr(e), 160)
    play_warnings = list(capture.messages)
    max_pos = 0.0

    def done():
        nonlocal max_pos
        try:
            max_pos = max(max_pos, sound.get_pos() or 0)
        except Exception:
            pass
        return (any(n == "on_stop" and t > 0.05 for n, t in events)
                or (sound.state == "stop" and now() - t0 > 0.3))

    timeout = (row["length"] or 5) + 5
    finished = await wait_for(done, timeout, 0.01)
    row["events"] = [(n, round(t, 3)) for n, t in events]
    row["max_pos"] = round(max_pos, 3)
    row["stopped_after_s"] = round(now() - t0, 3)
    row["final_state"] = sound.state
    row["play_warnings"] = [short(m) for m in play_warnings]
    row["later_warnings"] = [short(m) for m in capture.messages
                             if m not in play_warnings]
    if not finished and sound.state == "play" and max_pos == 0:
        row["outcome"] = "hangs"
    elif (play_warnings or "play_error" in row) and max_pos == 0:
        row["outcome"] = "play_fails"
    elif max_pos < 1.0 and row["stopped_after_s"] < 1.5:
        row["outcome"] = "stops_early"
    else:
        row["outcome"] = "plays"
    try:
        sound.stop()
        sound.unload()
    except Exception as e:
        row["cleanup_error"] = short(repr(e), 160)
    return row


async def timing(cls, fixtures):
    rows = {}
    for kind in ("short1", "tone10"):
        for ext in sorted(cls.extensions()):
            path = fixtures / f"{kind}.{ext}"
            if not path.exists():
                continue
            ms, ready = [], []
            for _ in range(20):
                t0 = now()
                try:
                    s = cls(source=str(path))
                except Exception:
                    break
                ms.append((now() - t0) * 1e3)
                if cls._provider_name == "gstplayer":
                    def settled():
                        s._update(0)
                        return s._error is not None or s._prerolled
                    await wait_for(settled, GST_LOAD_TIMEOUT)
                    ready.append((now() - t0) * 1e3)
                s.unload()
            if ms:
                rows[path.name] = round(statistics.median(ms), 2)
            if ready:
                rows[path.name + " preroll"] = round(
                    statistics.median(ready), 1)
    return rows


async def run(fixtures=FIX, out_path=None, timing_too=False, label="probe"):
    from kivy.logger import Logger
    from kivy.utils import platform
    capture = Capture()
    Logger.addHandler(capture)
    from kivy.core.audio_output import SoundLoader
    fixtures = Path(fixtures)
    classes = [SoundLoader._loaders_by_name[n] for n in PROVIDERS
               if n in SoundLoader._loaders_by_name]
    out = {"platform": platform, "label": label,
           "providers": [c._provider_name for c in classes],
           "rows": [], "timing_ms": {}}
    if any(c._provider_name == "gstplayer" for c in classes):
        from kivy.lib.gstplayer import get_runtime_info
        out["gstreamer"] = ".".join(map(str, get_runtime_info()[0][:3]))
    for cls in classes:
        for kind in ("notaudio", "damaged"):
            for ext in sorted(cls.extensions()):
                path = fixtures / f"{kind}.{ext}"
                if path.exists():
                    row = await probe_file(cls, path, capture)
                    out["rows"].append(row)
                    print("WSP1 " + json.dumps(row), flush=True)
        if timing_too:
            out["timing_ms"][cls._provider_name] = await timing(cls, fixtures)
            print("WSP1-TIMING " + json.dumps(
                {cls._provider_name: out["timing_ms"][cls._provider_name]}),
                flush=True)
    Logger.removeHandler(capture)
    if out_path is None:
        out_path = RESULTS / f"W-SP1-{label}.json"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")
    print("WSP1-DONE " + str(out_path), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--timing", action="store_true")
    ap.add_argument("--fixtures", default=str(FIX))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    from kivy.app import App
    from kivy.uix.label import Label

    class WSP1App(App):
        def build(self):
            return Label(text="W-SP1")

        def on_start(self):
            async def go():
                try:
                    await run(args.fixtures, args.out, args.timing,
                              args.label)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(WSP1App().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
