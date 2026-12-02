"""On-device audio checks for the audio provider plan (iOS).

kivyforge can't pass environment variables, so ``scenario.txt`` selects
the run:

- ``probe``: ``format_probe.run_probe`` over the fixtures.
- ``sp1``: ``sp1_badfiles`` (bad files in sdl3 and avplayer).
- ``sp3``: ``sp3_offmain`` (AVAudioPlayer off Kivy's thread).
- ``sp4 <base-url> [case,...]``: ``sp4_streams`` (AVPlayer streams from
  ``stream_server.py`` on the Mac), plus the audio session category
  before and after.
- ``behavior [-k expression]``: pytest on the wheel's
  ``kivy/tests/test_audio_behavior.py`` (S2), in the app; the summary and
  a ``BEHAVIOR exit <code>`` line go to the run log.
- ``session [category]``: the audio session category before and after an
  ``avplayer`` sound plays first, with ``KIVY_AUDIO_CATEGORY`` set to
  ``category`` (S3 step 4).
- ``sp8count``: SP8 item 2, looping ``tone10.wav`` sounds added one at a
  time until a load or play fails (cap 512), ``sdl3`` then ``avplayer``.
- ``sp8live <provider> [category]``: SP8 items 3 and 5, a looping
  ``tone10.wav`` through ``provider`` only, with on-screen steps (silent
  mode on and off, Home for 5 s); logs state, position, events and app
  lifecycle every 0.5 s.

``prepare.sh`` copies the scripts and fixtures into ``src/``. Results are
printed as the scripts' JSON lines (``APROBE``, ``SP1``, ``SP3``, ``SP4``); the app
exits when done so ``kivyforge run`` returns.
"""

import asyncio
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).parent
SCENARIO, _, ARG = (HERE / "scenario.txt").read_text().strip().partition(" ")
FIX = HERE / "fixtures"
OUT = Path(tempfile.gettempdir())
os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.uix.label import Label  # noqa: E402


def session():
    from rubicon.objc import ObjCClass
    s = ObjCClass("AVAudioSession").sharedInstance()

    def get(name):
        v = getattr(s, name)
        return v() if callable(v) else v
    return {"category": str(get("category")), "mode": str(get("mode")),
            "options": int(get("categoryOptions"))}


def run_behavior(arg):
    # Blocks Kivy's loop while it runs; the tests use their own Clock
    # (kivy_clock fixture) and pump the main CFRunLoop while waiting.
    import sys
    import pytest
    import kivy.tests
    sys.dont_write_bytecode = True  # the app bundle is read-only
    tests = Path(kivy.tests.__file__).parent
    args = [str(tests / "test_audio_behavior.py"), "-p", "no:cacheprovider",
            "-rsxX", "-v", "--color=no"]
    if arg:
        args += arg.split(" ", 1)
    print("BEHAVIOR exit", int(pytest.main(args)), flush=True)


async def run_session(category):
    # avplayer plays first (sdl3 hasn't opened its device): it should set
    # the category sdl3 would.
    from kivy.core.audio_output.audio_avplayer import SoundAvplayer
    if category:
        os.environ["KIVY_AUDIO_CATEGORY"] = category
    print("CHECK session before", session(), flush=True)
    sound = SoundAvplayer(source=str(FIX / "short1.m4a"), volume=0.1)
    sound.play()
    await asyncio.sleep(0.5)
    print("CHECK session after", category or "(unset)", session(),
          "state", sound.state, flush=True)
    sound.unload()


async def run_streamdiag():
    # M6: start latency of a stream from the behavior suite's server, and
    # test_random_operations' sequence (seed 9) followed by a play to the
    # end, logging state, position and pending seek every 0.1 s.
    import random
    import time
    from kivy.core.audio_output.audio_avplayer import SoundAvplayer
    from kivy.tests import test_audio_behavior as behavior

    url = behavior._server_url() + "short1.mp3"

    def tcs(sound):
        player = sound._stream._player
        v = player.timeControlStatus
        return int(v() if callable(v) else v)

    async def until_moving(sound, limit=3.0):
        t = time.monotonic()
        while sound.get_pos() <= 0.01 and time.monotonic() - t < limit:
            await asyncio.sleep(0.005)
        return round(time.monotonic() - t, 3)

    sound = SoundAvplayer(source=url, volume=0.1)
    t = time.monotonic()
    while not sound.length and time.monotonic() - t < 5:
        await asyncio.sleep(0.01)
    print("DIAG ready after", round(time.monotonic() - t, 3), flush=True)
    for attempt in range(5):
        sound.play()
        print("DIAG start latency", attempt, await until_moving(sound),
              flush=True)
        await asyncio.sleep(0.3)
        sound.stop()
        await asyncio.sleep(0.2)
    sound.unload()

    for run in range(3):
        sound = SoundAvplayer(source=url, volume=0.1)
        events = []
        for name in ("on_play", "on_stop", "on_eos", "on_error"):
            sound.bind(**{name: (lambda n: lambda *a: events.append(n))(name)})
        while not sound.length:
            await asyncio.sleep(0.01)
        rng = random.Random(9)
        for _ in range(200):
            rng.choice(behavior._OPERATIONS)(sound, rng)
            await asyncio.sleep(rng.uniform(0, 0.02))
        sound.pitch = 1.
        sound.stop()
        await asyncio.sleep(0.5)
        del events[:]
        sound.play()
        t0 = time.monotonic()
        while sound.state != "stop" and time.monotonic() - t0 < 5:
            print("DIAG run %d t=%.2f state=%s pos=%.3f seek_to=%s "
                  "tcs=%d ended=%s failed=%s" % (
                      run, time.monotonic() - t0, sound.state,
                      sound.get_pos(), sound._seek_to, tcs(sound),
                      sound._stream_ended, sound._stream_failed), flush=True)
            await asyncio.sleep(0.1)
        print("DIAG run", run, "ended after",
              round(time.monotonic() - t0, 2), events, flush=True)
        sound.unload()


def sound_class(provider):
    if provider == "sdl3":
        from kivy.core.audio_output.audio_sdl3 import SoundSDL3
        return SoundSDL3
    from kivy.core.audio_output.audio_avplayer import SoundAvplayer
    return SoundAvplayer


async def run_sp8count():
    import json
    import time
    for provider in ("sdl3", "avplayer"):
        cls = sound_class(provider)
        sounds, errors, failure = [], [], None
        t0 = time.monotonic()
        for n in range(1, 513):
            try:
                sound = cls(source=str(FIX / "tone10.wav"), volume=0.005)
            except Exception as e:
                failure = "load %d: %r" % (n, e)
                break
            sound.bind(on_error=lambda s, msg, n=n: errors.append((n, msg)))
            sound.loop = True
            sound.play()
            sounds.append(sound)
            if n % 16 == 0:
                await asyncio.sleep(0.2)
                playing = sum(s.state == "play" for s in sounds)
                print("SP8 count", provider, n, "playing", playing,
                      "t=%.1f" % (time.monotonic() - t0), flush=True)
                if errors or playing < n:
                    failure = "play: %d of %d playing, errors %r" % (
                        playing, n, errors[:3])
                    break
        await asyncio.sleep(1)
        playing = sum(s.state == "play" for s in sounds)
        print("SP8", json.dumps({
            "item": "count", "provider": provider, "loaded": len(sounds),
            "playing_after_1s": playing, "failure": failure,
            "errors": len(errors), "first_errors": errors[:3],
            "seconds": round(time.monotonic() - t0, 1),
            "session": session()}), flush=True)
        for sound in sounds:
            sound.unload()
        await asyncio.sleep(1)


LIFECYCLE = []

SP8_STEPS = [
    (0, "Listen: is the tone playing?\nIs the Music app's sound lowered, "
        "unchanged or stopped?"),
    (12, "Turn Silent Mode ON\n(Action button or Control Center).\n"
         "Is the tone still heard?"),
    (24, "Turn Silent Mode OFF.\nIs the tone heard again?"),
    (34, "Go to the Home Screen, wait 5 s,\nthen open the app again.\n"
         "Was the tone heard on the Home Screen?"),
]


async def run_sp8live(arg):
    import time
    from kivy.app import App
    provider, _, category = arg.partition(" ")
    if category:
        os.environ["KIVY_AUDIO_CATEGORY"] = category
    label = App.get_running_app().root
    print("SP8 live", provider, category or "(unset)", "session before",
          session(), flush=True)
    events = []
    sound = sound_class(provider)(source=str(FIX / "tone10.wav"), volume=0.3)
    for name in ("on_play", "on_stop", "on_eos", "on_error"):
        sound.bind(**{name: (lambda n: lambda *a: events.append(
            (round(time.monotonic() - t0, 1), n)))(name)})
    t0 = time.monotonic()
    sound.loop = True
    sound.play()
    step = -1
    last = t0
    while True:
        t = time.monotonic() - t0
        while step + 1 < len(SP8_STEPS) and t >= SP8_STEPS[step + 1][0]:
            step += 1
            label.text = SP8_STEPS[step][1]
            print("SP8 step %.1f %s" % (t, SP8_STEPS[step][1].split("\n")[0]),
                  flush=True)
        resumed = [x for x, n in LIFECYCLE if n == "on_resume"]
        if resumed and time.monotonic() - resumed[-1] >= 5 or t > 300:
            label.text = "Done"
            break
        gap = time.monotonic() - last
        last = time.monotonic()
        print("SP8 t=%.1f%s state=%s pos=%.2f" % (
            t, " (gap %.1f s)" % gap if gap > 1.5 else "", sound.state,
            sound.get_pos()), flush=True)
        await asyncio.sleep(0.5)
    print("SP8 live", provider, category or "(unset)", "session after",
          session(), "events", events, "lifecycle",
          [(round(x - t0, 1), n) for x, n in LIFECYCLE], flush=True)
    sound.unload()


async def run_scenario():
    if SCENARIO == "probe":
        import format_probe
        await format_probe.run_probe(FIX, OUT / "probe.json")
    elif SCENARIO == "sp1":
        import sp1_badfiles
        sp1_badfiles.FIX = FIX
        await sp1_badfiles.run(SimpleNamespace(timing=True,
                                               out=str(OUT / "sp1.json")))
    elif SCENARIO == "sp3":
        import sp3_offmain
        await sp3_offmain.run_sp3(FIX, OUT / "sp3.json")
    elif SCENARIO == "sp4":
        import sp4_streams
        print("CHECK session before", session(), flush=True)
        base, _, cases = ARG.partition(" ")
        await sp4_streams.run_sp4(base, OUT / "sp4.json",
                                  set(cases.split(",")) if cases else None)
        print("CHECK session after", session(), flush=True)
    elif SCENARIO == "behavior":
        run_behavior(ARG)
    elif SCENARIO == "session":
        await run_session(ARG)
    elif SCENARIO == "streamdiag":
        await run_streamdiag()
    elif SCENARIO == "sp8count":
        await run_sp8count()
    elif SCENARIO == "sp8live":
        await run_sp8live(ARG)
    else:
        print("CHECK unknown scenario", SCENARIO, flush=True)


class AudioCheckApp(App):
    def build(self):
        label = Label(text=f"audio check: {SCENARIO}", font_size="24sp",
                      halign="center", valign="middle")
        label.bind(size=lambda w, size: setattr(w, "text_size", size))
        return label

    def on_pause(self):
        import time
        LIFECYCLE.append((time.monotonic(), "on_pause"))
        print("SP8 lifecycle on_pause", flush=True)
        return True

    def on_resume(self):
        import time
        LIFECYCLE.append((time.monotonic(), "on_resume"))
        print("SP8 lifecycle on_resume", flush=True)

    def on_start(self):
        # A locked screen interrupts audio and stalls the run.
        from rubicon.objc import ObjCClass
        app = ObjCClass("UIApplication").sharedApplication
        app.idleTimerDisabled = True

        async def go():
            try:
                print("CHECK start", SCENARIO, flush=True)
                await run_scenario()
            except Exception as e:
                print("CHECK error", repr(e), flush=True)
                raise
            finally:
                print("CHECK done", flush=True)
                Clock.schedule_once(lambda dt: os._exit(0), 1.0)
        asyncio.get_event_loop().create_task(go())


if __name__ == "__main__":
    asyncio.run(AudioCheckApp().async_run(async_lib="asyncio"))
