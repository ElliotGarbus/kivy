"""SP5: drive sp5_engine.dll (IMFMediaEngine, audio only) from Python.

    python sp5.py wma        make short1.wma, tone10.wma (Windows' encoder)
    python sp5.py formats    which fixtures open and play to the end
    python sp5.py timing     SetSource -> LOADEDMETADATA / ERROR (run alone:
                             the first open in the process is the cold one)
    python sp5.py loop       SetLoop(TRUE) gap at the wrap, from a loopback
                             capture of the default output
    python sp5.py rate       SetPlaybackRate(1.5): does pitch stay 440 Hz?
    python sp5.py kivy       COM state and playback inside a running Kivy app,
                             plus 50 open/play/close cycles (handle count)
    python sp5.py nodevice   engine creation and Play() (disable the output
                             device in Sound settings first)

Results are printed as JSON lines (``SP5 {...}``) and written to
``../../results/spikes/SP5-<mode>.json``.
"""
import ctypes
import json
import os
import statistics
import sys
import threading
import time
from ctypes import POINTER, c_double, c_int, c_void_p, c_wchar_p
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE.parents[1] / "fixtures"
WMA = HERE / "wma"
RESULTS = HERE.parents[1] / "results" / "spikes"
EV = {"loadstart": 0, "metadata": 1, "canplay": 2, "playing": 3, "ended": 4,
      "error": 5, "seeked": 6}
ERR = {1: "ABORTED", 2: "NETWORK", 3: "DECODE", 4: "SRC_NOT_SUPPORTED",
       5: "ENCRYPTED"}
now = time.perf_counter

dll = ctypes.CDLL(str(HERE / "sp5_engine.dll"))
dll.sp5_open.restype = c_void_p
dll.sp5_open.argtypes = [c_wchar_p, c_int]
for name in ("sp5_wait_ready", "sp5_play", "sp5_pause", "sp5_ended",
             "sp5_ended_count", "sp5_set_loop", "sp5_has_audio",
             "sp5_ready_state", "sp5_paused"):
    getattr(dll, name).argtypes = [c_void_p] + (
        [c_int] if name in ("sp5_wait_ready", "sp5_set_loop") else [])
for name in ("sp5_position", "sp5_duration", "sp5_create_ms", "sp5_get_rate"):
    getattr(dll, name).restype = c_double
    getattr(dll, name).argtypes = [c_void_p]
dll.sp5_event_ms.restype = c_double
dll.sp5_event_ms.argtypes = [c_void_p, c_int]
for name in ("sp5_seek", "sp5_set_volume", "sp5_set_rate"):
    getattr(dll, name).argtypes = [c_void_p, c_double]
dll.sp5_error.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
dll.sp5_close.argtypes = [c_void_p]
dll.sp5_com_probe.argtypes = [POINTER(c_int), POINTER(c_int)]
dll.sp5_make_wma.argtypes = [c_wchar_p, c_wchar_p]

OUT_ROWS = []


def emit(row):
    OUT_ROWS.append(row)
    print("SP5 " + json.dumps(row), flush=True)


def hx(hr):
    return "0x%08X" % (hr & 0xFFFFFFFF)


def fixture(name):
    return (WMA if name.endswith(".wma") else FIX) / name


class Player:
    def __init__(self, path, ext=True):
        self.path = str(path)
        self.h = dll.sp5_open(self.path, 1 if ext else 0)
        self.open_hr = dll.sp5_last_hr()

    def error(self):
        code, hr = c_int(), c_int()
        if not dll.sp5_error(self.h, ctypes.byref(code), ctypes.byref(hr)):
            return None
        return "{} {}".format(ERR.get(code.value, code.value), hx(hr.value))

    def ev(self, name):
        v = dll.sp5_event_ms(self.h, EV[name])
        return round(v, 1) if v >= 0 else None

    def close(self):
        if self.h:
            dll.sp5_close(self.h)
            self.h = None


def open_ready(path, ext=True, timeout=2000):
    p = Player(path, ext)
    row = {"file": Path(path).name, "extension": ext}
    if not p.h:
        row["create_failed"] = hx(p.open_hr)
        return p, row
    row["create_ms"] = round(dll.sp5_create_ms(p.h), 1)
    t0 = now()
    r = dll.sp5_wait_ready(p.h, timeout)
    row["ready"] = {1: "metadata", -1: "error", 0: "timeout"}[r]
    row["wait_ms"] = round((now() - t0) * 1e3, 1)
    row["metadata_ms"] = p.ev("metadata")
    row["error_ms"] = p.ev("error")
    row["error"] = p.error()
    if r == 1:
        row["duration"] = round(dll.sp5_duration(p.h), 3)
        row["has_audio"] = bool(dll.sp5_has_audio(p.h))
    return p, row


def play_to_end(p, row, timeout):
    dll.sp5_set_volume(p.h, float(os.environ.get("PROBE_VOLUME", "0.1")))
    t0 = now()
    row["play_hr"] = hx(dll.sp5_play(p.h))
    max_pos = 0.0
    while now() - t0 < timeout:
        max_pos = max(max_pos, dll.sp5_position(p.h))
        if dll.sp5_ended(p.h) or p.error():
            break
        time.sleep(0.005)
    row["ended_after_s"] = round(now() - t0, 3) if dll.sp5_ended(p.h) else None
    row["playing_ms"] = p.ev("playing")
    row["max_pos"] = round(max_pos, 3)
    row["play_error"] = p.error()


# ---------- modes

def mode_wma():
    WMA.mkdir(exist_ok=True)
    for kind in ("short1", "tone10"):
        hr = dll.sp5_make_wma(str(FIX / f"{kind}.wav"), str(WMA / f"{kind}.wma"))
        emit({"make": f"{kind}.wma", "hr": hx(hr),
              "size": (WMA / f"{kind}.wma").stat().st_size if hr == 0 else 0})


def mode_formats():
    exts = ["m4a", "aac", "mp3", "wav", "flac", "ogg", "opus", "aiff", "caf",
            "wma"]
    for ext in exts:
        for ext_on in (True, False):
            p, row = open_ready(fixture(f"short1.{ext}"), ext_on)
            if row.get("ready") == "metadata":
                play_to_end(p, row, (row["duration"] or 1) + 3)
            p.close()
            emit(row)


def mode_timing():
    first = True
    for name in ["short1.m4a"] * 21 + ["tone10.m4a"] * 20 + \
            ["short1.mp3"] * 20 + ["short1.wav"] * 20 + ["short1.wma"] * 20:
        p, row = open_ready(fixture(name))
        row["cold"] = first
        first = False
        p.close()
        emit(row)
    for name in ("notaudio.m4a", "notaudio.mp3", "notaudio.wav",
                 "damaged.m4a", "damaged.aac", "damaged.mp3", "damaged.wav",
                 "damaged.flac", "damaged.ogg", "missing.m4a"):
        for _ in range(5):
            p, row = open_ready(FIX / name)
            if row.get("ready") == "metadata":
                play_to_end(p, row, (row["duration"] or 1) + 3)
            p.close()
            emit(row)


def capture(seconds, start_cb):
    """Loopback-capture the default output for `seconds`; start_cb() runs
    0.3 s in. Returns (mono float32 samples, rate)."""
    import numpy as np
    import soundcard as sc
    rate = 48000
    spk = sc.default_speaker()
    mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
    out = {}

    def rec():
        with mic.recorder(samplerate=rate, channels=2) as r:
            out["data"] = r.record(numframes=int(rate * seconds))

    t = threading.Thread(target=rec)
    t.start()
    time.sleep(0.3)
    start_cb()
    t.join()
    data = out["data"]
    return np.asarray(data.mean(axis=1), dtype=np.float32), rate


def gaps(y, rate, rel=0.1, min_ms=0.5):
    """Silent runs between the first and last loud sample, in ms."""
    import numpy as np
    win = int(rate * 0.0005)  # 0.5 ms windows
    n = len(y) // win
    env = np.abs(y[:n * win]).reshape(n, win).max(axis=1)
    loud = env > rel * np.percentile(env, 95)
    idx = np.flatnonzero(loud)
    if not len(idx):
        return [], 0.0
    first, last = idx[0], idx[-1]
    runs, cur = [], 0
    for v in loud[first:last + 1]:
        if not v:
            cur += 1
        elif cur:
            runs.append(cur * 0.5)
            cur = 0
    return [r for r in runs if r >= min_ms], round((last - first) * 0.5, 1)


def mode_loop():
    for name, seconds in (("short1.wav", 5.5), ("short1.m4a", 5.5),
                          ("short1.mp3", 5.5), ("short1.ogg", 5.5),
                          ("short1.flac", 5.5), ("tone10.wav", 22),
                          ("tone10.m4a", 22)):
        p, row = open_ready(fixture(name))
        if row.get("ready") != "metadata":
            p.close()
            emit(row)
            continue
        dll.sp5_set_loop(p.h, 1)
        dll.sp5_set_volume(p.h, 0.5)
        y, rate = capture(seconds, lambda: dll.sp5_play(p.h))
        row["ended_events"] = dll.sp5_ended_count(p.h)
        p.close()
        g, span = gaps(y, rate)
        row.update(loop_gaps_ms=g, loud_span_ms=span,
                   expected_wraps=int((seconds - 0.4) // row["duration"]))
        emit(row)


def peak_hz(y, rate):
    import numpy as np
    seg = y[int(rate * 0.5):int(rate * 2.5)]
    spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg))))
    return round(float(np.fft.rfftfreq(len(seg), 1 / rate)[spec.argmax()]), 1)


def mode_rate():
    for name in ("tone10.wav", "tone10.m4a", "tone10.mp3"):
        for rate_v in (1.0, 1.5, 0.75):
            p, row = open_ready(fixture(name))
            dll.sp5_set_volume(p.h, 0.5)
            row["set_rate_hr"] = hx(dll.sp5_set_rate(p.h, rate_v))
            y, sr = capture(3.5, lambda: dll.sp5_play(p.h))
            row.update(rate=rate_v, rate_read=dll.sp5_get_rate(p.h),
                       pos_after=round(dll.sp5_position(p.h), 2),
                       peak_hz=peak_hz(y, sr))
            p.close()
            emit(row)


def mode_nodevice():
    for name in ("short1.m4a", "short1.wav", "notaudio.m4a"):
        p, row = open_ready(fixture(name), timeout=10000)
        if p.h:
            row["ready_state"] = dll.sp5_ready_state(p.h)
            row["events_ms"] = {k: p.ev(k) for k in EV}
            play_to_end(p, row, 3)
            row["ready_state_after_play"] = dll.sp5_ready_state(p.h)
            row["events_after_play_ms"] = {k: p.ev(k) for k in EV}
            t0 = now()
            p.close()
            row["close_ms"] = round((now() - t0) * 1e3, 1)
        emit(row)


def mode_kivy():
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    import asyncio
    from kivy.app import App
    from kivy.uix.label import Label

    def com_state(where):
        t, q = c_int(), c_int()
        hr = dll.sp5_com_probe(ctypes.byref(t), ctypes.byref(q))
        # APTTYPE: 0 STA, 1 MTA, 2 NA, 3 MAINSTA; -1: COM not initialized
        emit({"com": where, "coinit_sta": hx(hr), "apt_type": t.value,
              "apt_qualifier": q.value,
              "thread": threading.current_thread().name})

    com_state("before kivy window")

    class SP5App(App):
        def build(self):
            return Label(text="SP5")

        def on_start(self):
            async def go():
                try:
                    com_state("in running app")
                    for name in ("short1.m4a", "short1.aac", "short1.wma",
                                 "notaudio.m4a"):
                        p, row = open_ready(fixture(name))
                        row["coinit_by_engine"] = hx(dll.sp5_last_coinit())
                        if row.get("ready") == "metadata":
                            dll.sp5_play(p.h)
                            t0 = now()
                            while now() - t0 < row["duration"] + 3 and \
                                    not dll.sp5_ended(p.h):
                                await asyncio.sleep(0.01)
                            row["ended_after_s"] = round(now() - t0, 3)
                        p.close()
                        row["context"] = "kivy"
                        emit(row)
                    import psutil
                    proc = psutil.Process()
                    handles = [proc.num_handles()]
                    for i in range(50):
                        p, row = open_ready(fixture("short1.m4a"))
                        dll.sp5_set_volume(p.h, 0.0)
                        dll.sp5_play(p.h)
                        await asyncio.sleep(0.02)
                        p.close()
                        if i in (0, 9, 24, 49):
                            handles.append(proc.num_handles())
                    await asyncio.sleep(1.0)
                    handles.append(proc.num_handles())
                    emit({"cycles": 50, "handles_start_1_10_25_50_after1s":
                          handles})
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(SP5App().async_run(async_lib="asyncio"))
    com_state("after app stopped")


def main():
    mode = sys.argv[1]
    globals()["mode_" + mode]()
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"SP5-{mode}.json"
    out.write_text(json.dumps(OUT_ROWS, indent=2) + "\n")
    print("SP5-DONE", out)


if __name__ == "__main__":
    main()
