"""SP8, Android half (MOBILE-AUDIO.md items 2 and 3), run by run_sp8.sh.

``count``: load and play looping ``tone10.wav`` sounds, 16 at a time, until
a load raises, a sound dispatches ``on_error`` or isn't playing 1 s after
``play()``, or 512 play; for ``sdl3``, ``android`` with ``loop`` (two
``MediaPlayer`` objects per sound) and ``android`` without.

``bg``: for ``sdl3`` then ``android``, play a looping ``tone10.wav``, log
``SP8 READY <n>`` and sample ``state`` and ``get_pos()`` from the Clock
every 0.25 s; run_sp8.sh presses Home, reads ``dumpsys audio`` and brings
the app back. A thread notes the time every 0.25 s, to tell a blocked main
loop from a stopped process. ``bg block0`` is the same with
``SDL_HINT_ANDROID_BLOCK_ON_PAUSE`` set to 0 before the window opens
(main.py); ``bg 60s`` keeps the app in the background for 60 s.

Rows are logged as ``SP8 <json>``; ``run()`` writes them to ``sp8.json``.
"""

import asyncio
import json
import threading
import time

ROWS = []
LIFECYCLE = []
T0 = time.monotonic()


def now():
    return round(time.monotonic() - T0, 3)


def emit(row):
    ROWS.append(row)
    print("SP8 " + json.dumps(row), flush=True)


def lifecycle(name):
    LIFECYCLE.append((name, now()))
    print("SP8 LIFECYCLE {} {}".format(name, now()), flush=True)


def bind_events(sound, events):
    for name in ("on_play", "on_stop", "on_eos", "on_error"):
        sound.fbind(name, lambda *a, name=name: events.append(
            (name, now(), str(a[1]) if len(a) > 1 else None)))


async def count(fixtures, provider, loop, cap=512, batch=16):
    from kivy.core.audio_output import SoundLoader
    path = str(fixtures / "tone10.wav")
    sounds, errors = [], []
    failure = None
    t_start = time.monotonic()
    while len(sounds) < cap and failure is None:
        for _ in range(batch):
            try:
                sound = SoundLoader.load(path, audio_output_provider=provider)
            except Exception as e:
                failure = ("load raised", len(sounds) + 1,
                           "{}: {}".format(type(e).__name__, e))
                break
            if sound is None:
                failure = ("load returned None", len(sounds) + 1, None)
                break
            n = len(sounds) + 1
            sound.fbind("on_error", lambda s, msg, n=n: errors.append(
                (n, str(msg))))
            sound.volume = 0.01
            sound.loop = loop
            sound.play()
            sounds.append(sound)
        await asyncio.sleep(1)
        if failure is None and errors:
            failure = ("on_error",) + errors[0]
        if failure is None:
            idle = [i + 1 for i, s in enumerate(sounds) if s.state != "play"]
            if idle:
                failure = ("not playing 1 s after play()", idle[0],
                           "{} of {}".format(len(idle), len(sounds)))
    playing = sum(1 for s in sounds if s.state == "play")
    row = {
        "item": "count", "provider": provider, "loop": loop,
        "loaded": len(sounds), "playing": playing,
        "failure": failure, "errors": errors[:5],
        "n_errors": len(errors),
        "seconds": round(time.monotonic() - t_start, 1),
    }
    for sound in sounds:
        sound.stop()
        sound.unload()
    sounds.clear()
    await asyncio.sleep(2)
    emit(row)


async def background(fixtures, provider, n, block_hint):
    from kivy.clock import Clock
    from kivy.core.audio_output import SoundLoader
    sound = SoundLoader.load(str(fixtures / "tone10.wav"),
                             audio_output_provider=provider)
    events, trace, beats = [], [], []
    bind_events(sound, events)
    sound.loop = True
    sound.volume = 0.3
    first = len(LIFECYCLE)

    def sample(dt):
        trace.append((now(), sound.state, round(sound.get_pos(), 3)))

    stop = threading.Event()

    def beat():
        while not stop.wait(0.25):
            beats.append(now())

    thread = threading.Thread(target=beat, daemon=True)
    thread.start()
    ev = Clock.schedule_interval(sample, 0.25)
    sound.play()
    await asyncio.sleep(1.5)
    print("SP8 READY {} {} {}".format(n, provider, now()), flush=True)
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline and not any(
            name == "on_resume" for name, _ in LIFECYCLE[first:]):
        await asyncio.sleep(0.1)
    await asyncio.sleep(3)
    ev.cancel()
    stop.set()
    thread.join()
    sound.stop()
    sound.unload()
    await asyncio.sleep(1)
    emit({
        "item": "background", "provider": provider, "block_hint": block_hint,
        "lifecycle": LIFECYCLE[first:], "events": events,
        "trace": trace, "beats": beats,
    })


async def run(fixtures, out, opts, block_hint):
    if "count" in opts:
        await count(fixtures, "sdl3", True)
        await count(fixtures, "android", True)
        await count(fixtures, "android", False)
    if "bg" in opts:
        for n, provider in enumerate(("sdl3", "android"), 1):
            await background(fixtures, provider, n, block_hint)
    name = "sp8-{}.json".format("-".join(opts))
    (out / name).write_text(json.dumps(ROWS, indent=2) + "\n")
    return name
