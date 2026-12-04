"""W5/W6: http and https streams through the android provider (Media3).

The Android counterpart of SP4 (spikes/SP4/sp4_streams.py), through Kivy's
Sound API instead of the platform player. Needs spikes/SP4/stream_server.py
reachable at BASE (run_w5.sh forwards the device's localhost:8765 to the
PC with ``adb reverse``).

Each case loads a URL with SoundLoader, polls state, pos and length every
0.1 s (changes only), and records on_play, on_stop, on_eos and on_error
with their times. Cases: progressive MP3 and HLS on demand (time to
playing, length, pause/resume drift, seek near the end, on_eos), HLS live
(length, seek ignored, restart at the live edge, server drop: whether and
when on_error comes, play again after restore), MP3 server drop, refused
connection, 404, unknown hosts (http and https), and unload before the
stream opens (no event after unload).
"""

import asyncio
import json
import time
import urllib.request
from pathlib import Path

now = time.monotonic


def log(*parts):
    print(" ".join(["W5S"] + [str(part) for part in parts]), flush=True)


def control(base, what):
    try:
        urllib.request.urlopen(base + "/" + what, timeout=2).read()
    except Exception as e:
        log("control", what, "failed:", e)


# Set by a desktop runner to open URLs with one provider class directly
# (tools/w6_streams.py); None goes through SoundLoader.
FACTORY = None


class Watch:
    def __init__(self, url, **kwargs):
        from kivy.core.audio_output import SoundLoader, SoundLoadError
        self.url = url
        self.t0 = now()
        self.events = []
        self.transitions = []
        self.last = None
        self.load_error = None
        if FACTORY is None:
            self.sound = SoundLoader.load(url, **kwargs)
        else:
            try:
                self.sound = FACTORY(source=url)
            except SoundLoadError as e:
                self.sound = None
                self.load_error = str(e)
        self.load_ms = round((now() - self.t0) * 1e3)
        if self.sound is None:
            return
        self.sound.volume = 0.05
        for name in ("on_play", "on_stop", "on_eos", "on_error"):
            self.sound.bind(**{name: self._event(name)})

    def _event(self, name):
        def handler(sound, *args):
            self.events.append({"t": self.t(), "event": name,
                                "detail": " ".join(map(str, args)) or None})
        return handler

    def t(self):
        return round(now() - self.t0, 2)

    def pos(self):
        return round(self.sound.get_pos(), 3)

    def poll(self):
        s = self.sound
        row = {"state": s.state, "length": round(s.length, 3)}
        if row != self.last:
            self.transitions.append(dict(row, t=self.t(), pos=self.pos()))
            self.last = row
        return row

    def had(self, name, since=0):
        return any(e["event"] == name for e in self.events[since:])

    async def watch(self, seconds, until=None):
        end = now() + seconds
        while now() < end:
            self.poll()
            if until and until():
                return True
            await asyncio.sleep(0.1)
        return False

    async def moving(self, seconds=10):
        '''Waits until pos moves; returns the ms it took, or None.'''
        t = now()
        p0 = self.pos()
        n = len(self.events)
        ok = await self.watch(seconds, until=lambda: self.pos() > p0 + 0.05
                              or self.had("on_error", n))
        return (round((now() - t) * 1e3)
                if ok and not self.had("on_error", n) else None)

    async def trace(self, seconds, every=0.5):
        '''pos every ``every`` seconds.'''
        rows = []
        for _ in range(int(seconds / every)):
            rows.append([self.t(), self.pos()])
            await self.watch(every)
        return rows

    def report(self, **extra):
        return dict(url=self.url, load_ms=self.load_ms,
                    load_error=self.load_error,
                    transitions=self.transitions, events=self.events,
                    **extra)


async def case_vod(url, end_back=3.0):
    w = Watch(url)
    if w.sound is None:
        return w.report(loaded=False)
    s = w.sound
    s.play()
    out = {"ms_to_moving": await w.moving()}
    await w.watch(10, until=lambda: s.length > 0)
    out["length"] = s.length
    await w.watch(2)
    out["pos_after_2s"] = w.pos()
    s.pause()
    p0 = w.pos()
    await w.watch(1)
    out["pos_drift_while_paused"] = round(w.pos() - p0, 3)
    s.resume()
    await w.watch(1)
    out["pos_after_resume_1s"] = w.pos()
    target = max(0, s.length - end_back)
    s.seek(target)
    out["seek_to"] = target
    await w.watch(0.5)
    out["pos_0.5s_after_seek"] = w.pos()
    t = now()
    out["on_eos"] = await w.watch(end_back + 10,
                                  until=lambda: w.had("on_eos"))
    out["s_from_seek_to_eos"] = round(now() - t, 2)
    out["state_at_end"] = s.state
    s.unload()
    return w.report(**out)


async def case_live(base, url, drop_after=8, watch_after=60, drop="drop",
                    restore="restore"):
    w = Watch(url)
    if w.sound is None:
        return w.report(loaded=False)
    s = w.sound
    s.play()
    out = {"ms_to_moving": await w.moving()}
    await w.watch(2)
    out["length"] = s.length
    p0 = w.pos()
    out["pos_before_seek"] = p0
    s.seek(0)
    await w.watch(0.5)
    out["pos_0.5s_after_seek0"] = w.pos()
    s.stop()
    await w.watch(0.5)
    s.play()
    out["ms_to_moving_after_replay"] = await w.moving()
    out["pos_after_replay"] = w.pos()
    out["pos_trace"] = await w.trace(drop_after)
    out["pos_before_drop"] = w.pos()
    control(base, drop)
    t = now()
    n = len(w.events)
    out["on_error_after_drop"] = await w.watch(
        watch_after, until=lambda: w.had("on_error", n))
    out["s_from_drop"] = round(now() - t, 2)
    out["state_after_drop"] = s.state
    out["pos_after_drop"] = w.pos()
    control(base, restore)
    await w.watch(3)
    s.play()
    out["ms_to_moving_after_restore"] = await w.moving()
    out["state_after_restore"] = s.state
    out["pos_trace_after_restore"] = await w.trace(3)
    s.unload()
    return w.report(**out)


async def case_fail(url, seconds=40):
    w = Watch(url)
    if w.sound is None:
        return w.report(loaded=False)
    w.sound.play()
    t = now()
    out = {"on_error": await w.watch(seconds,
                                     until=lambda: w.had("on_error"))}
    out["s_to_error"] = round(now() - t, 2)
    out["state"] = w.sound.state
    w.sound.unload()
    return w.report(**out)


async def case_listen(url, seconds=10):
    '''A real internet radio station: plays, length, pos.'''
    w = Watch(url)
    if w.sound is None:
        return w.report(loaded=False)
    w.sound.play()
    out = {"ms_to_moving": await w.moving(20)}
    out["pos_trace"] = await w.trace(seconds, every=1)
    out["length"] = w.sound.length
    out["state"] = w.sound.state
    w.sound.unload()
    return w.report(**out)


async def case_unload_early(url):
    w = Watch(url)
    if w.sound is None:
        return w.report(loaded=False)
    w.sound.play()
    w.sound.unload()
    n = len(w.events)
    await w.watch(3)
    return w.report(events_after_unload=len(w.events) - n,
                    state=w.sound.state)


async def run(base, out, radio=None, internet=None, only=None, rtsp=None):
    '''``radio``: base URL of tools/radio_server.py (an endless MP3, as
    from Icecast), for the stall and close cases. ``internet``: a real
    radio station URL. ``rtsp``: host of tools/rtsp_server.py (RTSP on
    8554, control on 8555). ``only``: names of the cases to run.'''
    import kivy
    from kivy.core.audio_output import SoundLoader
    from kivy.utils import platform
    cases = [
        ("mp3_vod", case_vod(base + "/tone60.mp3")),
        ("hls_vod", case_vod(base + "/vod/index.m3u8")),
        ("hls_live_drop", case_live(base, base + "/live/index.m3u8")),
        ("mp3_drop", case_live(base, base + "/tone60.mp3",
                               watch_after=40)),
        ("refused", case_fail("http://127.0.0.1:9/x.mp3")),
        ("http_404", case_fail(base + "/missing.mp3")),
        ("http_unknown_host", case_fail("http://no-such-host.invalid/a.mp3")),
        ("https_unknown_host", case_fail(
            "https://no-such-host.invalid/a.mp3")),
        ("unload_early", case_unload_early(base + "/tone60.mp3")),
    ]
    if radio:
        cases += [
            ("radio_stall", case_live(radio, radio + "/radio.mp3",
                                      watch_after=90, drop="stall")),
            ("radio_close", case_live(radio, radio + "/radio.mp3",
                                      watch_after=90, drop="close")),
            ("silent_server", case_fail(radio + "/silent.mp3", seconds=90)),
        ]
    if internet:
        cases.append(("internet_radio", case_listen(internet)))
    if rtsp:
        rtsp_control = "http://{}:8555".format(rtsp)
        cases += [
            ("rtsp_stall", case_live(
                rtsp_control, "rtsp://{}:8554/radio".format(rtsp),
                watch_after=90, drop="stall")),
            ("rtspt_close", case_live(
                rtsp_control, "rtspt://{}:8554/radio".format(rtsp),
                watch_after=90, drop="close")),
            ("rtsp_404", case_fail("rtsp://{}:8554/missing".format(rtsp))),
            ("rtsp_refused", case_fail("rtsp://127.0.0.1:9/x")),
        ]
    result = {"platform": platform, "kivy": kivy.__version__, "base": base,
              "providers": SoundLoader.available_providers(),
              "cases": {}}
    for name, coro in cases:
        if only and name not in only:
            coro.close()
            continue
        row = await coro
        result["cases"][name] = row
        # Without the transitions, so the line fits in one logcat entry:
        # a release build can't be read with run-as.
        log(name, json.dumps({k: v for k, v in row.items()
                              if k != "transitions"}))
    Path(out).write_text(json.dumps(result, indent=2) + "\n")
    return result
