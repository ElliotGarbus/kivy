"""SP6: gapless loop and rate seek on gstplayer's core.

Needs the scratch branch ``scratch/sp6-gst-loop`` (``GstPlayer.segment_seek``,
``set_uri_loop``, ``segment-done`` and ``stream-start`` messages) built, and
``soundcard`` + ``numpy`` for a loopback capture of the default output
(WASAPI on Windows, the sink's PulseAudio/PipeWire monitor on Linux).

    python sp6_loop.py --label win [--only loop|rate]

Loop methods, each polled from the main thread every 1/30 s as Kivy's
Clock would:

- ``eos``: master's way, a flushing seek to 0 on EOS.
- ``segment``: a flushing segment seek at start, then a non-flushing
  segment seek to 0 on each SEGMENT_DONE.
- ``uri``: re-set the same URI from playbin3's ``about-to-finish``
  (C handler on the streaming thread).

Results: ``SP6 {...}`` lines and ``../../results/spikes/SP6-<label>.json``.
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
FIX = HERE.parents[1] / "fixtures"
RESULTS = HERE.parents[1] / "results" / "spikes"
POLL = 1 / 30.
RATE = 48000
OUT_ROWS = []


def emit(row):
    OUT_ROWS.append(row)
    print("SP6 " + json.dumps(row), flush=True)


def recorder(seconds, out):
    import numpy as np
    import soundcard as sc
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    with mic.recorder(samplerate=RATE, channels=2) as r:
        data = r.record(numframes=int(RATE * seconds))
    out["y"] = np.asarray(data.mean(axis=1), dtype=np.float32)


def gaps(y, rel=0.1, min_ms=0.5):
    """Silent runs between the first and last loud sample, in ms."""
    import numpy as np
    win = int(RATE * 0.0005)
    n = len(y) // win
    env = np.abs(y[:n * win]).reshape(n, win).max(axis=1)
    loud = env > rel * np.percentile(env, 95)
    idx = np.flatnonzero(loud)
    if not len(idx):
        return [], 0.0, None
    first, last = idx[0], idx[-1]
    runs, cur = [], 0
    for v in loud[first:last + 1]:
        if not v:
            cur += 1
        elif cur:
            runs.append(cur * 0.5)
            cur = 0
    return ([r for r in runs if r >= min_ms], round((last - first) * 0.5, 1),
            first * 0.5 / 1000)


def peak_hz(y, t0, t1):
    import numpy as np
    seg = y[int(RATE * t0):int(RATE * t1)]
    if len(seg) < RATE // 10:
        return None
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    return round(float(np.fft.rfftfreq(len(seg), 1 / RATE)[spec.argmax()]), 1)


def wait_async_done(p, pending, timeout=3.0):
    """Wait for preroll; other messages go to `pending` (SEGMENT_DONE can
    come first: a short file is read completely during preroll)."""
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        done = False
        for m in p.pop_messages():
            if m[0] == "async-done":
                done = True
            elif m[0] == "error":
                return m[4]
            else:
                pending.append(m)
        if done:
            return None
        time.sleep(0.005)
    return "timeout"


def run(g, name, method, seconds, rate=1.0):
    row = {"file": name, "method": method, "rate": rate, "seconds": seconds}
    p = g.GstPlayer(g.filename_to_uri(str(FIX / name)), sink=None)
    p.build()
    p.set_volume(0.5)
    if method == "uri":
        p.set_uri_loop(True)
    p.set_state(g.STATE_PAUSED)
    pending = []
    err = wait_async_done(p, pending)
    if err is None and (method == "segment" or rate != 1.0):
        pending.clear()
        p.segment_seek(0.0, rate, flush=True, segment=method == "segment")
        err = wait_async_done(p, pending)
    if err is not None:
        row["error"] = err
        p.teardown()
        emit(row)
        return
    row["duration"] = round(p.duration(), 3)

    cap = {}
    t = threading.Thread(target=recorder, args=(seconds, cap))
    t.start()
    time.sleep(0.3)
    p.set_state(g.STATE_PLAYING)
    events = {"segment-done": 0, "eos": 0, "stream-start": 0}
    seek_ok, errors, late = [], [], []
    while t.is_alive():
        time.sleep(POLL)
        msgs, pending = pending + p.pop_messages(), []
        for m in msgs:
            kind = m[0]
            if kind in events:
                events[kind] += 1
            if kind == "error":
                errors.append(m[4])
            elif kind == "segment-done" and method == "segment":
                t_seek = time.perf_counter()
                seek_ok.append(p.segment_seek(0.0, rate, flush=False))
                late.append(round((time.perf_counter() - t_seek) * 1000, 2))
            elif kind == "eos" and method == "eos":
                seek_ok.append(p.seek(0.0, True))
            elif kind == "stream-start" and method == "uri" and rate != 1.0:
                seek_ok.append(p.instant_rate(rate))
    row.update(events=events, uri_loop_count=p.uri_loop_count,
               seek_ok=seek_ok, seek_call_ms=late, errors=errors,
               pos_end=round(p.position(), 3))
    p.teardown()
    y = cap["y"]
    g_ms, span, start_s = gaps(y)
    row.update(loop_gaps_ms=g_ms, loud_span_ms=span)
    if rate != 1.0 and start_s is not None:
        dur = row["duration"] / rate
        row["peak_hz_first_pass"] = peak_hz(y, start_s + 0.5,
                                             start_s + dur - 0.5)
        row["peak_hz_second_pass"] = peak_hz(y, start_s + dur + 0.5,
                                             start_s + 2 * dur - 0.5)
        row["wrong_rate_ms_after_wrap"] = wrong_rate_ms(
            y, start_s + dur - 0.3, 440.0 * rate)
    emit(row)


def wrong_rate_ms(y, t0, want_hz, win_s=0.02):
    """Time (20 ms windows) from t0 over the next 1.3 s where the peak is
    not near `want_hz`: how long the old rate is heard around the wrap."""
    bad = 0
    t = t0
    while t < t0 + 1.3:
        hz = peak_hz_window(y, t, win_s)
        if hz is not None and abs(hz - want_hz) > 0.1 * want_hz:
            bad += 1
        t += win_s
    return round(bad * win_s * 1000, 1)


def peak_hz_window(y, t0, win_s):
    import numpy as np
    seg = y[int(RATE * t0):int(RATE * (t0 + win_s))]
    if len(seg) < 16 or np.abs(seg).max() < 1e-4:
        return None
    n = 1 << 15
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n))
    return float(np.fft.rfftfreq(n, 1 / RATE)[spec.argmax()])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--only", choices=("loop", "rate"))
    ap.add_argument("--methods", default="eos,segment,uri")
    args = ap.parse_args()
    methods = args.methods.split(",")
    from kivy.lib.gstplayer import _gstplayer as g
    state = g.init_wait(30)
    emit({"type": "info", "platform": sys.platform,
          "gstreamer": ".".join(map(str, g.get_gst_version()[:3])),
          "init": list(state)})
    if args.only != "rate":
        for method in methods:
            for name in ("short1.wav", "short1.ogg", "short1.flac",
                         "short1.mp3", "short1.m4a"):
                run(g, name, method, 5.5)
            for name in ("tone10.wav", "tone10.ogg"):
                run(g, name, method, 22)
    if args.only != "loop":
        for method in methods:
            if method == "eos":
                continue
            for name in ("tone10.wav", "tone10.ogg"):
                run(g, name, method, 15, rate=1.5)
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"SP6-{args.label}.json"
    rows = json.loads(out.read_text()) if out.exists() else []
    keep = [r for r in rows if r.get("type") != "info" and not any(
        (r["file"], r["method"], r["rate"]) == (n["file"], n["method"],
                                                n["rate"])
        for n in OUT_ROWS if n.get("type") != "info")]
    out.write_text(json.dumps(OUT_ROWS[:1] + keep + OUT_ROWS[1:], indent=2)
                   + "\n")
    print("SP6-DONE", out)


if __name__ == "__main__":
    sys.exit(main())
