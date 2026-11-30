"""What each audio provider does with each fixture (plan steps M0, W1, M1).

Runs inside a minimal Kivy App, so run loops that deliver framework
callbacks (AVAudioPlayer delegates, GStreamer bus, Android listeners) run as
in an application, then exits.

Records:

* platform, Kivy version, ``SoundLoader.available_providers()``, each
  provider's ``extensions()``, and every "Unrecognized audio decoder"
  warning (with ``SoundSDL3.extensions()`` these give the SDL3 decoder set);
* for each ``short1``, ``notaudio``, ``damaged`` and ``tone10`` file: the
  provider the default ``SoundLoader.load()`` picks; then, for each provider
  whose ``extensions()`` claims the extension, constructing that provider's
  class directly (``audio_output_provider=`` falls back to other providers
  on failure, which would hide the provider's own result): whether the
  constructor returned or raised, ``length``, and for ``short1`` and
  ``damaged`` what
  ``play()`` does: events (``on_play``, ``on_stop``, and ``on_eos`` /
  ``on_error`` where the class has them) with their times, the furthest
  ``get_pos()`` seen, and the final ``state``, with a timeout of
  ``length`` + 5 s (10 s if ``length`` is 0). Events the probe's own
  ``stop()`` and ``unload()`` cause afterwards go to ``cleanup_events``.

Prints one ``APROBE {json}`` line per result and writes all of them to
``out_path`` (default ``../results/<platform>-<label>/probe.json``).

Usage::

    python format_probe.py --label m0
    python format_probe.py --label m0 --providers sdl3,avplayer

From a check app (mobile), inside an App run with
``async_run(async_lib='asyncio')``::

    from format_probe import run_probe
    await run_probe(fixtures_dir, out_path, providers=None)
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
FIXTURES = HERE.parent / "fixtures"
RESULTS = HERE.parent / "results"
KINDS = ("short1", "notaudio", "damaged", "tone10")
PLAY_KINDS = ("short1", "damaged")
VOLUME = float(os.environ.get("PROBE_VOLUME", "0.1"))

now = time.monotonic


class _Capture(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.records = []

    def emit(self, record):
        self.records.append((record.levelname, record.getMessage()))


def _emit(results, row):
    results.append(row)
    print("APROBE " + json.dumps(row), flush=True)


async def _wait_for(pred, timeout, step=0.01):
    end = now() + timeout
    while now() < end:
        if pred():
            return True
        await asyncio.sleep(step)
    return pred()


async def _probe_play(sound):
    events = []
    t0 = now()
    names = ["on_play", "on_stop"] + [
        n for n in ("on_eos", "on_error") if n in sound.__events__]
    for name in names:
        sound.bind(**{name: (lambda n: lambda *a: events.append(
            (n, round(now() - t0, 3), [str(x) for x in a[1:]])))(name)})
    length = sound.length or 0
    timeout = (length + 5) if length > 0 else 10
    max_pos = 0.0
    t0 = now()
    try:
        sound.play()
    except Exception as e:
        return {"play_error": repr(e)}

    def finished():
        nonlocal max_pos
        try:
            max_pos = max(max_pos, sound.get_pos() or 0)
        except Exception:
            pass
        return any(n in ("on_stop", "on_eos", "on_error")
                   and t > 0.05 for n, t, _ in events) or (
            sound.state == "stop" and now() - t0 > 0.5)

    await _wait_for(finished, timeout)
    row = {
        "events": list(events),
        "max_pos": round(max_pos, 3),
        "state": sound.state,
        "timed_out": now() - t0 >= timeout,
    }
    del events[:]
    try:
        sound.stop()
        sound.unload()
    except Exception as e:
        row["cleanup_error"] = repr(e)
    # events dispatched by the probe's own stop() and unload()
    row["cleanup_events"] = [n for n, _, _ in events]
    return row


async def run_probe(fixtures_dir=FIXTURES, out_path=None, providers=None,
                    label="probe"):
    import kivy
    from kivy.logger import Logger
    from kivy.utils import platform

    capture = _Capture()
    Logger.addHandler(capture)
    from kivy.core.audio_output import SoundLoader

    fixtures_dir = Path(fixtures_dir)
    manifest = json.loads((fixtures_dir / "manifest.json").read_text())
    by_name = dict(SoundLoader._loaders_by_name)
    if providers:
        by_name = {k: v for k, v in by_name.items() if k in providers}

    results = []
    info = {
        "type": "info",
        "platform": platform,
        "python": sys.version.split()[0],
        "kivy": kivy.__version__,
        "available_providers": SoundLoader.available_providers(),
        "extensions": {},
    }
    for name, cls in by_name.items():
        try:
            info["extensions"][name] = sorted(cls.extensions())
        except Exception as e:
            info["extensions"][name] = repr(e)
    info["unrecognized_decoders"] = sorted({
        msg.split("decoder:")[1].split(",")[0].strip()
        for _, msg in capture.records
        if "Unrecognized audio decoder" in msg})
    _emit(results, info)

    for path in sorted(fixtures_dir.glob("*.*")):
        kind, ext = path.stem, path.suffix[1:]
        if kind not in KINDS:
            continue
        row = {"type": "default", "file": path.name}
        try:
            sound = SoundLoader.load(str(path))
            row["provider"] = (getattr(sound, "_provider_name", None)
                               if sound else None)
            if sound:
                sound.unload()
        except Exception as e:
            row["error"] = repr(e)
        _emit(results, row)

        for name, cls in by_name.items():
            try:
                claims = ext in cls.extensions()
            except Exception:
                claims = False
            if not claims:
                continue
            row = {"type": "provider", "file": path.name, "provider": name,
                   "nominal": manifest.get(path.name, {}).get("nominal")}
            t0 = now()
            try:
                sound = cls(source=str(path))
            except Exception as e:
                row.update(constructed=False,
                           load_ms=round((now() - t0) * 1e3, 1),
                           error=repr(e))
                _emit(results, row)
                continue
            row["load_ms"] = round((now() - t0) * 1e3, 1)
            # True when the constructor returned; on master some providers
            # return a Sound whose native load failed (length 0).
            row["constructed"] = True
            try:
                row["length"] = round(sound.length or 0, 3)
            except Exception as e:
                row["length_error"] = repr(e)
            sound.volume = VOLUME
            if kind in PLAY_KINDS:
                row.update(await _probe_play(sound))
            else:
                sound.unload()
            _emit(results, row)

    warnings = [m for lvl, m in capture.records
                if lvl in ("WARNING", "ERROR", "CRITICAL")]
    _emit(results, {"type": "warnings", "messages": warnings})
    Logger.removeHandler(capture)

    if out_path is None:
        out_path = RESULTS / f"{platform}-{label}" / "probe.json"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2) + "\n")
    print(f"APROBE-DONE {out_path}", flush=True)
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="probe")
    ap.add_argument("--fixtures", default=str(FIXTURES))
    ap.add_argument("--out", default=None)
    ap.add_argument("--providers", default=None,
                    help="comma-separated provider names (default: all)")
    args = ap.parse_args()
    providers = args.providers.split(",") if args.providers else None

    os.environ.setdefault("KIVY_NO_ARGS", "1")
    from kivy.app import App
    from kivy.uix.label import Label

    class ProbeApp(App):
        def build(self):
            return Label(text="format_probe")

        def on_start(self):
            async def go():
                try:
                    await run_probe(args.fixtures, args.out, providers,
                                    args.label)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(ProbeApp().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
