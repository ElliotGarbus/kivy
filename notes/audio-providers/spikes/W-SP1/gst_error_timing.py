"""W-SP1 step 2: how long after load() gstplayer learns a file is bad.

Constructs SoundGstplayer for every fixture it claims and polls the
provider's bus (``_update``) every 2 ms without touching ``length`` (which
would block), recording when the first error or preroll (``async-done``)
arrives. No window: the provider builds an audio-only playbin3.

    python gst_error_timing.py [--out results/<platform>-wsp1/gst_timing.json]
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("KIVY_NO_ARGS", "1")

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "fixtures"
KINDS = ("short1", "notaudio", "damaged")
TIMEOUT = 10.0
# time.monotonic() ticks every ~15.6 ms on Windows
now = time.perf_counter


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--fixtures", default=str(FIXTURES))
    args = ap.parse_args()

    from kivy.utils import platform
    from kivy.lib.gstplayer import init_start, init_wait, get_runtime_info
    t0 = now()
    init_start()
    status = init_wait(30)
    init_ms = round((now() - t0) * 1e3, 1)
    from kivy.core.audio_output.audio_gstplayer import SoundGstplayer

    rows = [{"type": "info", "platform": platform,
             "gstreamer": ".".join(map(str, get_runtime_info()[0][:3])),
             "init": list(status), "init_ms": init_ms}]
    print(json.dumps(rows[0]), flush=True)
    exts = SoundGstplayer.extensions()
    for path in sorted(Path(args.fixtures).glob("*.*")):
        if path.stem not in KINDS or path.suffix[1:] not in exts:
            continue
        for run in ("cold", "warm"):
            t0 = now()
            sound = SoundGstplayer(source=str(path))
            load_ms = (now() - t0) * 1e3
            row = {"type": "file", "file": path.name, "run": run,
                   "load_ms": round(load_ms, 1)}
            while now() - t0 < TIMEOUT:
                sound._update(0)
                if sound._error is not None:
                    row["error_ms"] = round((now() - t0) * 1e3, 1)
                    row["error"] = sound._error.splitlines()[0][:160]
                    break
                if sound._prerolled and "preroll_ms" not in row:
                    row["preroll_ms"] = round(
                        (now() - t0) * 1e3, 1)
                    row["duration"] = round(sound._player.duration(), 3)
                    break
                time.sleep(0.002)
            else:
                row["timed_out"] = True
            sound.unload()
            rows.append(row)
            print(json.dumps(row), flush=True)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2) + "\n")
    print("DONE", out, flush=True)


if __name__ == "__main__":
    sys.exit(main())
