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
    else:
        print("CHECK unknown scenario", SCENARIO, flush=True)


class AudioCheckApp(App):
    def build(self):
        return Label(text=f"audio check: {SCENARIO}")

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
