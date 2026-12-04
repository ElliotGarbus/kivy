"""Samples the android provider's get_pos() every 10 ms over the first
second of play, to see whether MediaPlayer's position goes backwards
(test_pause[android-wav] saw get_pos() above 0.2, then 0.124 at once).
Writes posprobe.json: for each file and trial, the (seconds since play(),
get_pos()) samples and each step back."""

import asyncio
import json
import time

TRIALS = 6
EXTS = ("wav", "mp3", "ogg")


async def trial(path):
    from kivy.core.audio_output.audio_android import SoundAndroidPlayer
    sound = SoundAndroidPlayer(source=str(path))
    sound.volume = 0.01
    await asyncio.sleep(0.3)
    sound.play()
    start = time.monotonic()
    samples = []
    while time.monotonic() - start < 1.0:
        samples.append((round(time.monotonic() - start, 3),
                        round(sound.get_pos(), 3)))
        await asyncio.sleep(0.01)
    sound.stop()
    sound.unload()
    backs = [(samples[i - 1], samples[i]) for i in range(1, len(samples))
             if samples[i][1] < samples[i - 1][1] - 0.001]
    return {"samples": samples, "backs": backs}


async def run(fixtures, out, log):
    results = {}
    for ext in EXTS:
        path = fixtures / ("short1." + ext)
        results[ext] = []
        for n in range(TRIALS):
            result = await trial(path)
            results[ext].append(result)
            log("POS", ext, n, "backs", result["backs"])
    (out / "posprobe.json").write_text(json.dumps(results))
