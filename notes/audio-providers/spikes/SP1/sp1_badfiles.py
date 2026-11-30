"""SP1: when do sdl3 and avplayer notice a bad file? (macOS)

Run against a Kivy build with rubicon-objc avplayer (#9529, #9530) and an
sdl3 provider patched to read KIVY_SDL3_PREDECODE=1 (scratch only).

For every notaudio.* and damaged.* fixture each provider claims, and for
each provider: native load result (sdl3: track has audio; avplayer:
AVAudioPlayer created), length, then play(): warnings logged by play(),
events with times, how far get_pos() got, and a classification:

  load_fails   native load failed (master returns a Sound anyway)
  play_fails   play() logged a failure; nothing played
  stops_early  played, then stopped before 1 s of audio
  plays        played for >= 1 s (noise or silence from the bad data)

With --timing, also times loading tone10.* and short1.* (20 loads each).

Usage: python sp1_badfiles.py [--timing] [--out PATH]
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
now = time.monotonic


class Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.messages = []

    def emit(self, record):
        if record.levelno >= logging.WARNING:
            self.messages.append(record.getMessage())


def native_loaded(sound):
    if hasattr(sound, "_avplayer"):
        return sound._avplayer is not None
    return bool(sound._audiotrack.is_audio_set())


async def wait_for(pred, timeout):
    end = now() + timeout
    while now() < end:
        if pred():
            return True
        await asyncio.sleep(0.01)
    return pred()


async def probe_file(cls, path, capture):
    row = {"file": path.name, "provider": cls._provider_name}
    del capture.messages[:]
    t0 = now()
    sound = cls(source=str(path))
    row["load_ms"] = round((now() - t0) * 1e3, 2)
    row["native_loaded"] = native_loaded(sound)
    row["length"] = round(sound.length or 0, 3)
    row["load_warnings"] = [m.split(":", 1)[0] + ": ..." + m[-60:]
                            for m in capture.messages]
    if not row["native_loaded"]:
        row["outcome"] = "load_fails"
        sound.unload()
        return row
    sound.volume = 0.05
    events = []
    sound.bind(on_play=lambda *a: events.append(("on_play", now() - t0)),
               on_stop=lambda *a: events.append(("on_stop", now() - t0)))
    del capture.messages[:]
    t0 = now()
    sound.play()
    play_warnings = list(capture.messages)
    max_pos = 0.0

    def done():
        nonlocal max_pos
        max_pos = max(max_pos, sound.get_pos() or 0)
        return (any(n == "on_stop" and t > 0.05 for n, t in events)
                or (sound.state == "stop" and now() - t0 > 0.3))

    await wait_for(done, (row["length"] or 5) + 5)
    row["events"] = [(n, round(t, 3)) for n, t in events]
    row["max_pos"] = round(max_pos, 3)
    row["stopped_after_s"] = round(now() - t0, 3)
    row["play_warnings"] = [m[-80:] for m in play_warnings]
    if play_warnings and max_pos == 0:
        row["outcome"] = "play_fails"
    elif max_pos < 1.0 and row["stopped_after_s"] < 1.5:
        row["outcome"] = "stops_early"
    else:
        row["outcome"] = "plays"
    sound.stop()
    sound.unload()
    return row


async def timing(cls):
    rows = {}
    for kind in ("short1", "tone10"):
        for ext in sorted(cls.extensions()):
            path = FIX / f"{kind}.{ext}"
            if not path.exists():
                continue
            ms = []
            for _ in range(20):
                t0 = now()
                s = cls(source=str(path))
                ms.append((now() - t0) * 1e3)
                s.unload()
            rows[path.name] = round(statistics.median(ms), 2)
    return rows


async def run(args):
    from kivy.logger import Logger
    capture = Capture()
    Logger.addHandler(capture)
    from kivy.core.audio_output.audio_sdl3 import SoundSDL3
    from kivy.core.audio_output.audio_avplayer import SoundAvplayer
    predecode = os.environ.get("KIVY_SDL3_PREDECODE") == "1"
    out = {"sdl3_predecode": predecode, "rows": [], "timing_ms": {}}
    for cls in (SoundSDL3, SoundAvplayer):
        for kind in ("notaudio", "damaged"):
            for ext in sorted(cls.extensions()):
                path = FIX / f"{kind}.{ext}"
                if path.exists():
                    row = await probe_file(cls, path, capture)
                    out["rows"].append(row)
                    print("SP1", json.dumps(row), flush=True)
        if args.timing:
            out["timing_ms"][cls._provider_name] = await timing(cls)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, indent=2) + "\n")
    print("SP1-DONE", args.out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timing", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if args.out is None:
        pd = os.environ.get("KIVY_SDL3_PREDECODE") == "1"
        args.out = str(HERE.parent.parent / "results" / "spikes" /
                       ("SP1-macos-predecode.json" if pd
                        else "SP1-macos.json"))
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    from kivy.app import App
    from kivy.uix.label import Label

    class SP1App(App):
        def build(self):
            return Label(text="SP1")

        def on_start(self):
            async def go():
                try:
                    await run(args)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(SP1App().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
