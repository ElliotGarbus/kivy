"""W4b: analyze the microphone recordings from android-check/run_w4b.sh.

    python w4b_analyze.py RESULTS_DIR

The fixtures are a 440 Hz sine, so each recording is band-passed to
380-500 Hz (room noise drops out), and its envelope (max per 0.5 ms) is
compared with the median envelope of the loud part:

- ``lat-*.wav``: when the tone is first and last heard, in ms after
  ``start()`` (``start_frame`` from w4b.json);
- ``loop-*.wav``: runs below ``REL`` of the loud level between the first
  and last loud window (``loop_gaps_ms``), and when they happen.

Prints one JSON row per recording and writes ``w4b_mic.json`` next to them.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
WIN = 24
REL = 0.25


def load(path):
    with wave.open(str(path)) as w:
        y = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return y.astype(np.float64)


def band(y, lo=380, hi=500):
    spec = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / RATE)
    spec[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(spec, len(y))


def envelope(y):
    n = len(y) // WIN
    return np.abs(y[:n * WIN]).reshape(n, WIN).max(axis=1)


def analyze(y):
    env = envelope(band(y))
    top = np.percentile(env, 99)
    loud = env > 0.3 * top
    idx = np.flatnonzero(loud)
    if not len(idx):
        return None
    first, last = idx[0], idx[-1]
    level = np.median(env[first:last + 1])
    quiet = env[first:last + 1] < REL * level
    ms = WIN * 1000 / RATE
    runs, cur, start = [], 0, 0
    for i, q in enumerate(quiet):
        if q:
            if not cur:
                start = i
            cur += 1
        elif cur:
            runs.append((round((first + start) * ms), round(cur * ms, 1)))
            cur = 0
    noise = np.median(env[:max(first - 20, 1)]) if first > 40 else None
    return {"first_ms": round(first * ms, 1), "last_ms": round(last * ms, 1),
            "level": round(float(level)),
            "noise": None if noise is None else round(float(noise)),
            "gaps": [(at, g) for at, g in runs if g >= 1.0]}


def main():
    res = Path(sys.argv[1])
    rows = {r.get("recording"): r
            for r in json.loads((res / "w4b.json").read_text())
            if r.get("recording")}
    out = []
    for path in sorted(res.glob("*.wav")):
        a = analyze(load(path))
        row = {"recording": path.name}
        src = rows.get(path.name, {})
        if a is None:
            row["error"] = "no tone"
        elif path.name.startswith("lat-") and src.get("start_frame"):
            start_ms = src["start_frame"] * 1000 / RATE
            row.update(heard_from_ms=round(a["first_ms"] - start_ms, 1),
                       heard_to_ms=round(a["last_ms"] - start_ms, 1),
                       first_pos=src.get("first_pos_ms_and_pos"),
                       completion_ms=src.get("completion_ms"),
                       level=a["level"], noise=a["noise"],
                       gaps=a["gaps"])
        else:
            row.update(a)
            row["length"] = src.get("length")
        out.append(row)
        print(json.dumps(row))
    (res / "w4b_mic.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
