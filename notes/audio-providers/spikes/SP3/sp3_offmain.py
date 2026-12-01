"""SP3: AVAudioPlayer prepareToPlay/play off Kivy's thread (O3).

Uses AVAudioPlayer through rubicon-objc directly (not SoundAvplayer), in
three modes:

  main      prepareToPlay and play on Kivy's thread when play() is called
            (what SoundAvplayer does today: init at load, play at play())
  prepared  prepareToPlay at load on Kivy's thread, play on Kivy's thread
  queue     prepareToPlay and play on a serial NSOperationQueue; Kivy's
            thread only enqueues. Delegate callbacks are posted back to
            Kivy's thread with Clock.schedule_once.

Measures, per mode and file: time Kivy's thread spends in load and in
play(), and start latency (play() call to currentTime > 0). Then a stress
run (queue mode): 1,000 random play/pause/stop/seek operations from Kivy's
thread with volume and rate changes interleaved, on short1.wav (so natural
ends happen); checks no crash, the player isn't playing after a final
stop once the queue drains, and counts delegate callbacks that arrive for
a player Kivy considers stopped.

Usage (macOS): python sp3_offmain.py
From a check app: await run_sp3(fixtures_dir, out_path)
"""
import asyncio
import json
import os
import platform as _platform
import random
import statistics
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIX = HERE.parent.parent / "fixtures"
now = time.monotonic
FILES = ("short1.wav", "short1.m4a", "short1.mp3", "tone10.m4a",
         "tone10.caf")


def value(obj, name):
    """Read an ObjC property; rubicon returns some as bound methods."""
    v = getattr(obj, name)
    return v() if callable(v) else v


def _objc():
    from rubicon.objc import (NSObject, ObjCClass, ObjCProtocol,
                              objc_method)
    from rubicon.objc.runtime import load_library
    load_library("AVFoundation")

    class SP3Delegate(NSObject,
                      protocols=[ObjCProtocol("AVAudioPlayerDelegate")],
                      auto_rename=True):
        @objc_method
        def audioPlayerDidFinishPlaying_successfully_(
                self, player, flag: bool) -> None:
            cb = SP3Delegate.callbacks.get(int(player.ptr.value or 0))
            if cb:
                cb(bool(flag))

    SP3Delegate.callbacks = {}
    return (ObjCClass("AVAudioPlayer"), ObjCClass("NSURL"),
            ObjCClass("NSOperationQueue"), SP3Delegate)


class Player:
    """Minimal AVAudioPlayer wrapper; mode decides where calls run."""

    def __init__(self, path, mode, classes, queue=None):
        from kivy.clock import Clock
        AVAudioPlayer, NSURL, _, Delegate = classes
        self.mode, self.queue, self.Clock = mode, queue, Clock
        self.finished_callbacks = 0
        self.stale_callbacks = 0
        self.kivy_state = "stop"
        t0 = now()
        url = NSURL.fileURLWithPath(str(path))
        self.player = AVAudioPlayer.alloc().initWithContentsOfURL(
            url, error=None)
        self.player.enableRate = True
        self.delegate = Delegate.alloc().init()
        self.player.delegate = self.delegate
        Delegate.callbacks[int(self.player.ptr.value)] = self._finished
        if mode == "prepared":
            self.player.prepareToPlay()
        self.load_ms = (now() - t0) * 1e3

    def _finished(self, flag):
        def on_kivy(dt):
            self.finished_callbacks += 1
            if self.kivy_state != "play":
                self.stale_callbacks += 1
            self.kivy_state = "stop"
        self.Clock.schedule_once(on_kivy)

    op_times = None  # {name: [ms, ...]} when stress-testing

    def _run(self, fn, name):
        if self.mode == "queue":
            times = self.op_times

            def block() -> None:
                t0 = now()
                fn()
                if times is not None:
                    times.setdefault(name, []).append((now() - t0) * 1e3)
            self.queue.addOperationWithBlock(block)
        else:
            fn()

    def play(self):
        p = self.player
        self.kivy_state = "play"

        def do():
            p.currentTime = 0
            p.prepareToPlay()
            p.play()
        self._run(do, "play")

    def pause(self):
        if self.kivy_state == "play":
            self.kivy_state = "pause"
            self._run(self.player.pause, "pause")

    def resume(self):
        if self.kivy_state == "pause":
            self.kivy_state = "play"
            self._run(self.player.play, "resume")

    def stop(self):
        self.kivy_state = "stop"
        p = self.player

        def do():
            p.stop()
            p.currentTime = 0
        self._run(do, "stop")

    def seek(self, pos):
        p = self.player

        def do():
            p.currentTime = pos
        self._run(do, "seek")

    def set_volume(self, v):
        p = self.player

        def do():
            p.volume = v
        self._run(do, "set_volume")

    def set_rate(self, r):
        p = self.player

        def do():
            p.rate = r
        self._run(do, "set_rate")

    def close(self, classes):
        self.player.delegate = None
        classes[3].callbacks.pop(int(self.player.ptr.value), None)
        self.player = None


async def wait_for(pred, timeout):
    end = now() + timeout
    while now() < end:
        if pred():
            return True
        await asyncio.sleep(0.001)
    return pred()


async def measure(classes, queue, fixtures, runs=5):
    rows = []
    for mode in ("main", "prepared", "queue"):
        for name in FILES:
            loads, plays, starts = [], [], []
            for i in range(runs):
                p = Player(fixtures / name, mode, classes, queue)
                p.set_volume(0.05)
                loads.append(p.load_ms)
                await asyncio.sleep(0.05)
                t0 = now()
                p.play()
                plays.append((now() - t0) * 1e3)
                ok = await wait_for(
                    lambda: p.player.currentTime > 0, 2.0)
                starts.append((now() - t0) * 1e3 if ok else None)
                p.stop()
                if mode == "queue":
                    await wait_for(lambda: value(queue, "operationCount") == 0, 2.0)
                p.close(classes)
            good = [s for s in starts if s is not None]
            rows.append({
                "mode": mode, "file": name,
                "load_ms_median": round(statistics.median(loads), 2),
                "play_call_ms_first": round(plays[0], 2),
                "play_call_ms_median": round(statistics.median(plays), 2),
                "play_call_ms_max": round(max(plays), 2),
                "start_ms_median": round(statistics.median(good), 1)
                if good else None,
                "started": len(good), "runs": runs,
            })
            print("SP3", json.dumps(rows[-1]), flush=True)
    return rows


async def stress(classes, queue, fixtures, n=1000, seed=3):
    rng = random.Random(seed)
    p = Player(fixtures / "short1.wav", "queue", classes, queue)
    p.op_times = {}
    p.set_volume(0.03)
    ops = {"play": 0, "pause": 0, "resume": 0, "stop": 0, "seek": 0,
           "volume": 0, "rate": 0}
    max_enqueue_ms = 0.0
    t_start = now()
    for i in range(n):
        op = rng.choice(list(ops))
        ops[op] += 1
        t0 = now()
        if op == "play":
            p.play()
        elif op == "pause":
            p.pause()
        elif op == "resume":
            p.resume()
        elif op == "stop":
            p.stop()
        elif op == "seek":
            p.seek(rng.uniform(0, 0.9))
        elif op == "volume":
            p.set_volume(rng.uniform(0, 0.05))
        else:
            p.set_rate(rng.uniform(0.5, 2.0))
        max_enqueue_ms = max(max_enqueue_ms, (now() - t0) * 1e3)
        await asyncio.sleep(rng.choice((0, 0, 0.001, 0.005, 0.02)))
    backlog = value(queue, "operationCount")
    p.stop()
    t_stop = now()
    drained = await wait_for(lambda: value(queue, "operationCount") == 0, 120.0)
    drain_s = now() - t_stop
    await asyncio.sleep(1.5)  # let late delegate callbacks arrive
    # one natural end through the queue: exactly one delegate callback
    p.set_rate(1.0)
    before = p.finished_callbacks
    p.play()
    await wait_for(lambda: p.finished_callbacks > before, 3.0)
    natural_end_callbacks = p.finished_callbacks - before
    row = {
        "natural_end_callbacks": natural_end_callbacks,
        "ops": ops, "seconds": round(now() - t_start, 2),
        "backlog_at_final_stop": backlog,
        "queue_drained": drained, "drain_s": round(drain_s, 2),
        "op_ms": {k: {"n": len(v), "median": round(statistics.median(v), 2),
                      "max": round(max(v), 2)}
                  for k, v in p.op_times.items()},
        "playing_after_final_stop": bool(value(p.player, "isPlaying")),
        "kivy_state": p.kivy_state,
        "finished_callbacks": p.finished_callbacks,
        "stale_callbacks": p.stale_callbacks,
        "max_enqueue_ms": round(max_enqueue_ms, 3),
    }
    p.close(classes)
    print("SP3-STRESS", json.dumps(row), flush=True)
    return row


async def run_sp3(fixtures=FIX, out=None):
    import kivy
    from kivy.utils import platform
    classes = _objc()
    queue = classes[2].alloc().init()
    queue.maxConcurrentOperationCount = 1
    fixtures = Path(fixtures)
    result = {
        "platform": platform, "machine": _platform.machine(),
        "kivy": kivy.__version__,
        "measure": await measure(classes, queue, fixtures),
        "stress": await stress(classes, queue, fixtures),
    }
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(result, indent=2) + "\n")
    print("SP3-DONE", out, flush=True)
    return result


def main():
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    from kivy.app import App
    from kivy.uix.label import Label
    out = HERE.parent.parent / "results" / "spikes" / "SP3-macos.json"

    class SP3App(App):
        def build(self):
            return Label(text="SP3")

        def on_start(self):
            async def go():
                try:
                    await run_sp3(FIX, out)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(SP3App().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
