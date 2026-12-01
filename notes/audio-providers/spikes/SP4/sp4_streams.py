"""SP4: AVPlayer streams through rubicon-objc (input to M6).

Needs ``stream_server.py`` running (default base http://localhost:8765).
Inside a Kivy App, opens each stream with AVPlayer through rubicon-objc,
polls status/error/rate/timeControlStatus/duration/currentTime every
0.1 s from Kivy's thread, and subscribes to the item notifications with
``addObserverForName:object:queue:usingBlock:`` (queue nil, block posts to
Kivy with Clock.schedule_once; one observer also uses the main queue).

Cases: progressive MP3 and HLS on demand (ready time, duration,
pause/resume, seek near the end, end notification), HLS live (duration,
start position, server drop mid-play), MP3 server drop mid-play, refused
connection, 404, unknown host, and an observer removed before the end
fires.

Usage (macOS): python sp4_streams.py [--base URL] [--out PATH]
From a check app: await run_sp4(base, out)
"""
import argparse
import asyncio
import json
import math
import os
import platform as _platform
import threading
import time
import urllib.request
from ctypes import Structure, c_double, c_int32, c_int64, c_uint32
from pathlib import Path

HERE = Path(__file__).resolve().parent
now = time.monotonic
TCS = {0: "paused", 1: "waiting", 2: "playing"}
STATUS = {0: "unknown", 1: "ready", 2: "failed"}


def value(obj, name):
    """Read an ObjC property; rubicon returns some as bound methods."""
    v = getattr(obj, name)
    return v() if callable(v) else v


class CMTime(Structure):
    _fields_ = [("value", c_int64), ("timescale", c_int32),
                ("flags", c_uint32), ("epoch", c_int64)]


class ObjC:
    def __init__(self):
        from rubicon.objc import ObjCClass, objc_const
        from rubicon.objc import types as rtypes
        from rubicon.objc.runtime import load_library
        avf = load_library("AVFoundation")
        cm = load_library("CoreMedia")
        try:
            rtypes.register_encoding(b"{?=qiIq}", CMTime)
        except Exception:
            pass
        cm.CMTimeGetSeconds.restype = c_double
        cm.CMTimeGetSeconds.argtypes = [CMTime]
        self.seconds = cm.CMTimeGetSeconds
        self.AVPlayer = ObjCClass("AVPlayer")
        self.NSURL = ObjCClass("NSURL")
        self.center = value(ObjCClass("NSNotificationCenter"),
                            "defaultCenter")
        self.main_queue = value(ObjCClass("NSOperationQueue"), "mainQueue")
        self.names = {k: objc_const(avf, "AVPlayerItem%sNotification" % k)
                      for k in ("DidPlayToEndTime", "FailedToPlayToEndTime",
                                "PlaybackStalled", "NewErrorLogEntry")}
        self.failed_key = objc_const(
            avf, "AVPlayerItemFailedToPlayToEndTimeErrorKey")


def describe_error(err):
    if err is None:
        return None
    d = {"domain": str(value(err, "domain")), "code": int(value(err, "code")),
         "description": str(value(err, "localizedDescription"))}
    reason = value(err, "localizedFailureReason")
    if reason is not None:
        d["reason"] = str(reason)
    under = value(err, "userInfo").objectForKey("NSUnderlyingError")
    if under is not None:
        d["underlying"] = "%s %d: %s" % (
            value(under, "domain"), value(under, "code"),
            value(under, "localizedDescription"))
    return d


def secs(objc, t):
    s = objc.seconds(t)
    return None if math.isnan(s) else round(s, 3)


class Stream:
    def __init__(self, objc, url, main_queue_observer=False):
        from kivy.clock import Clock
        self.objc, self.Clock, self.url = objc, Clock, url
        self.t0 = now()
        self.events = []        # notifications, as seen on Kivy's thread
        self.transitions = []   # polled changes
        self.block_threads = set()
        self.player = objc.AVPlayer.playerWithURL(
            objc.NSURL.URLWithString(url))
        self.player.volume = 0.05
        self.item = value(self.player, "currentItem")
        self.tokens = []
        for key, name in objc.names.items():
            queue = objc.main_queue if (
                main_queue_observer and key == "DidPlayToEndTime") else None
            self.tokens.append(objc.center.addObserverForName(
                name, object=self.item, queue=queue,
                usingBlock=self._block(key)))
        self.last = None

    def _block(self, key):
        from rubicon.objc import ObjCInstance
        objc = self.objc

        def block(note: ObjCInstance) -> None:
            note = ObjCInstance(note)  # arrives as a raw objc_id
            on_main = threading.current_thread() is threading.main_thread()
            self.block_threads.add("main" if on_main else "other")
            detail = None
            if key == "FailedToPlayToEndTime":
                info = value(note, "userInfo")
                detail = describe_error(info.objectForKey(objc.failed_key))
            elif key == "NewErrorLogEntry":
                log = value(self.item, "errorLog")
                evs = value(log, "events") if log is not None else None
                if evs is not None and len(evs):
                    e = evs[len(evs) - 1]
                    detail = "%s %s" % (value(e, "errorStatusCode"),
                                        value(e, "errorComment"))
            t = round(now() - self.t0, 2)
            self.Clock.schedule_once(
                lambda dt: self.events.append(
                    {"t": t, "event": key, "detail": detail,
                     "thread": "main" if on_main else "other"}))
        return block

    def snapshot(self):
        p, it = self.player, self.item
        reason = value(p, "reasonForWaitingToPlay")
        return {
            "status": STATUS.get(int(value(it, "status"))),
            "tcs": TCS.get(int(value(p, "timeControlStatus"))),
            "waiting": str(reason).replace(
                "AVPlayerWaiting", "") if reason is not None else None,
            "rate": round(float(value(p, "rate")), 2),
            "duration": secs(self.objc, value(it, "duration")),
            "error": describe_error(value(it, "error")),
            "player_error": describe_error(value(p, "error")),
        }

    def pos(self):
        return secs(self.objc, value(self.player, "currentTime"))

    def poll(self):
        s = self.snapshot()
        if s != self.last:
            row = dict(s, t=round(now() - self.t0, 2), pos=self.pos())
            self.transitions.append(row)
            self.last = s
        return s

    async def watch(self, seconds, until=None):
        end = now() + seconds
        while now() < end:
            s = self.poll()
            if until and until(s):
                return True
            await asyncio.sleep(0.1)
        return False

    def seek(self, s):
        self.player.seekToTime(CMTime(int(s * 1000), 1000, 1, 0))

    def close(self):
        for tok in self.tokens:
            self.objc.center.removeObserver(tok)
        self.tokens = []
        self.player.pause()
        self.player.replaceCurrentItemWithPlayerItem(None)
        self.player = self.item = None

    def report(self, **extra):
        return dict(url=self.url, transitions=self.transitions,
                    events=self.events,
                    block_threads=sorted(self.block_threads), **extra)


def control(base, what):
    try:
        urllib.request.urlopen(base + "/" + what, timeout=2).read()
    except Exception as e:
        print("SP4 control", what, "failed:", e, flush=True)


def ready(s):
    return s["status"] != "unknown"


async def case_vod(objc, url, end_seek, main_queue_observer=False):
    s = Stream(objc, url, main_queue_observer)
    s.player.play()
    t = now()
    await s.watch(10, until=lambda x: x["tcs"] == "playing")
    out = {"ms_to_playing": round((now() - t) * 1e3)}
    await s.watch(2)
    out["pos_after_2s"] = s.pos()
    s.player.pause()
    p0 = s.pos()
    await s.watch(1)
    out["pos_drift_while_paused"] = round((s.pos() or 0) - (p0 or 0), 3)
    s.player.play()
    await s.watch(1)
    out["pos_after_resume_1s"] = s.pos()
    s.seek(end_seek)
    t = now()
    ended = await s.watch(
        15, until=lambda x: any(e["event"] == "DidPlayToEndTime"
                                for e in s.events))
    out["end_notification"] = ended
    out["s_from_seek_to_end"] = round(now() - t, 2)
    out["pos_at_end"] = s.pos()
    s.close()
    return s.report(**out)


async def case_live(objc, base, url, drop_after=4, watch_after=40):
    s = Stream(objc, url)
    s.player.play()
    t = now()
    await s.watch(10, until=lambda x: x["tcs"] == "playing")
    out = {"ms_to_playing": round((now() - t) * 1e3),
           "pos_at_start": s.pos(), "duration": s.last["duration"]}
    ranges = value(s.item, "seekableTimeRanges")
    out["seekable_ranges"] = len(ranges) if ranges is not None else None
    await s.watch(drop_after)
    out["pos_before_drop"] = s.pos()
    control(base, "drop")
    t = now()
    await s.watch(watch_after, until=lambda x: x["status"] == "failed")
    out["s_from_drop_to_last_poll"] = round(now() - t, 2)
    control(base, "restore")
    await s.watch(8)
    out["after_restore"] = s.last
    s.player.play()
    out["play_after_restore"] = await s.watch(
        10, until=lambda x: x["tcs"] == "playing")
    out["pos_after_replay"] = s.pos()
    s.close()
    return s.report(**out)


async def case_fail(objc, url, seconds=20):
    s = Stream(objc, url)
    s.player.play()
    t = now()
    failed = await s.watch(seconds, until=lambda x: x["status"] == "failed")
    out = {"failed": failed, "s_to_failed": round(now() - t, 2)}
    s.close()
    return s.report(**out)


async def case_removed_observer(objc, url):
    s = Stream(objc, url)
    for tok in s.tokens:
        objc.center.removeObserver(tok)
    s.tokens = []
    s.player.play()
    await s.watch(10, until=lambda x: x["tcs"] == "playing")
    s.seek(57)
    await s.watch(6)
    out = {"events_after_removal": len(s.events), "pos": s.pos()}
    s.close()
    return s.report(**out)


async def run_sp4(base="http://localhost:8765", out=None, only=None):
    import kivy
    from kivy.utils import platform
    objc = ObjC()
    cases = [
        ("mp3_vod", case_vod(objc, base + "/tone60.mp3", 57.0)),
        ("hls_vod", case_vod(objc, base + "/vod/index.m3u8", 56.0,
                             main_queue_observer=True)),
        ("hls_live_drop", case_live(objc, base, base + "/live/index.m3u8")),
        ("mp3_drop", case_live(objc, base, base + "/tone60.mp3",
                               watch_after=20)),
        ("refused", case_fail(objc, "http://127.0.0.1:9/x.mp3")),
        ("http_404", case_fail(objc, base + "/missing.mp3")),
        ("http_named_host", case_fail(objc, "http://no-such-host.invalid/a.mp3")),
        ("http_real_host", case_fail(objc, "http://example.com/a.mp3")),
        ("https_unknown_host", case_fail(
            objc, "https://no-such-host.invalid/a.mp3")),
        ("removed_observer", case_removed_observer(
            objc, base + "/tone60.mp3")),
    ]
    result = {"platform": platform, "machine": _platform.machine(),
              "kivy": kivy.__version__, "base": base, "cases": {}}
    for name, coro in cases:
        if only and name not in only:
            coro.close()
            continue
        row = await coro
        result["cases"][name] = row
        print("SP4", name, json.dumps(row), flush=True)
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(result, indent=2) + "\n")
    print("SP4-DONE", out, flush=True)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8765")
    ap.add_argument("--out", default=str(
        HERE.parent.parent / "results" / "spikes" / "SP4-macos.json"))
    ap.add_argument("--cases", help="comma-separated case names")
    args = ap.parse_args()
    only = set(args.cases.split(",")) if args.cases else None
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    from kivy.app import App
    from kivy.uix.label import Label

    class SP4App(App):
        def build(self):
            return Label(text="SP4")

        def on_start(self):
            async def go():
                try:
                    await run_sp4(args.base, args.out, only)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(SP4App().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
