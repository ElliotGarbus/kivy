"""W4b: MediaPlayer and ``android`` provider measurements on a device.

run_w4b.sh copies S2's ``audio_fixtures`` to ``fixtures/`` and the W4b
checkout's provider is in the app's Kivy wheel (make_wheels.py). Each row is
logged as ``W4B <json>`` and ``run()`` writes them all to ``w4b.json``.

- ``latency``: a raw ``MediaPlayer`` per format and audio attributes: when
  ``getCurrentPosition()`` first moves after ``start()``, the position 0.3 s
  after ``start()``, and when completion arrives. With ``mic``, the
  microphone's first and last loud sample too (when the sound is heard).
- ``loop``: the provider with ``loop = True`` for 5.5 s, recorded through
  the microphone; silent runs between passes (``loop_gaps_ms``).
- ``chain``: the same with two raw MediaPlayers chained through
  ``setNextMediaPlayer()`` instead of ``setLooping()``.
- ``damaged_loop``: the provider with ``loop = True`` on ``damaged.*``.
- ``lifecycle``: 50 load/play/stop/unload cycles, and 20 sounds dropped
  while playing; how many ``_Listener`` objects survive ``gc.collect()``.
"""

import gc
import json
import threading
import time
import weakref
from array import array

from jnius import autoclass, java_method, PythonJavaClass

EXTS = ("wav", "flac", "mp3", "ogg", "opus", "m4a", "aac")
RATE = 48000
ROWS = []
# The app's data directory; recordings are saved there as <name>.wav.
OUT = None

MediaPlayer = autoclass("android.media.MediaPlayer")
AudioAttributesBuilder = autoclass("android.media.AudioAttributes$Builder")
AudioManager = autoclass("android.media.AudioManager")
AudioRecord = autoclass("android.media.AudioRecord")
AudioTimestamp = autoclass("android.media.AudioTimestamp")
Context = autoclass("android.content.Context")
SDK = autoclass("android.os.Build$VERSION").SDK_INT

# AudioAttributes constants.
USAGE_MEDIA, USAGE_GAME = 1, 14
CONTENT_MUSIC, CONTENT_SONIFICATION = 2, 4
FLAG_LOW_LATENCY = 256


def emit(row):
    ROWS.append(row)
    print("W4B " + json.dumps(row), flush=True)


def attributes(config):
    b = AudioAttributesBuilder()
    if config == "legacy_music":
        b.setLegacyStreamType(AudioManager.STREAM_MUSIC)
    elif config == "media":
        b.setUsage(USAGE_MEDIA).setContentType(CONTENT_MUSIC)
    elif config == "game":
        b.setUsage(USAGE_GAME).setContentType(CONTENT_SONIFICATION)
    elif config == "game_low_latency":
        b.setUsage(USAGE_GAME).setContentType(CONTENT_SONIFICATION)
        b.setFlags(FLAG_LOW_LATENCY)
    return b.build()


class _Done(PythonJavaClass):
    __javainterfaces__ = ["android/media/MediaPlayer$OnCompletionListener"]
    __javacontext__ = "app"

    def __init__(self, times):
        super().__init__()
        self.times = times

    @java_method("(Landroid/media/MediaPlayer;)V")
    def onCompletion(self, mp):
        self.times.append(time.monotonic())


class Recorder(threading.Thread):
    """Microphone samples for ``seconds``, with a monotonic time per
    frame (``AudioRecord.getTimestamp``)."""

    def __init__(self, seconds):
        super().__init__(daemon=True)
        self.seconds = seconds
        self.samples = array("h")
        self.anchor = None
        self.source = None
        self.error = None

    def run(self):
        try:
            self._run()
        except Exception as e:
            self.error = repr(e)

    def _run(self):
        size = max(AudioRecord.getMinBufferSize(RATE, 16, 2), RATE * 2)
        rec = None
        # UNPROCESSED, then VOICE_RECOGNITION: no AGC or noise suppression.
        for source in (9, 6):
            rec = AudioRecord(source, RATE, 16, 2, size)
            if rec.getState() == 1:
                self.source = source
                break
            rec.release()
            rec = None
        if rec is None:
            self.error = "no AudioRecord"
            return
        rec.startRecording()
        buf = bytearray(RATE // 50 * 2)
        total = int(self.seconds * RATE)
        try:
            while len(self.samples) < total:
                n = rec.read(buf, 0, len(buf))
                if n <= 0:
                    self.error = "read %d" % n
                    break
                self.samples.frombytes(bytes(buf[:n - n % 2]))
            ts = AudioTimestamp()
            if rec.getTimestamp(ts, 0) == 0:
                self.anchor = (ts.framePosition, ts.nanoTime / 1e9)
        finally:
            rec.stop()
            rec.release()

    def save(self, name):
        if OUT is None or not self.samples:
            return None
        import wave
        path = OUT / (name + ".wav")
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(self.samples.tobytes())
        return path.name

    def envelope(self, win=24):
        y = self.samples
        n = len(y) // win
        return [max(abs(v) for v in y[i * win:(i + 1) * win])
                for i in range(n)]

    def frame_time(self, frame):
        if self.anchor is None:
            return None
        return self.anchor[1] + (frame - self.anchor[0]) / RATE


def loud_windows(env, rel=0.1):
    if not env:
        return [], 0
    ranked = sorted(env)
    ref = ranked[int(len(ranked) * 0.95)]
    return [v > rel * ref for v in env], ref


def gaps(env, win=24):
    loud, ref = loud_windows(env)
    idx = [i for i, v in enumerate(loud) if v]
    if not idx:
        return [], 0.0, None, None, ref
    first, last = idx[0], idx[-1]
    ms = win * 1000 / RATE
    runs, cur = [], 0
    for v in loud[first:last + 1]:
        if not v:
            cur += 1
        elif cur:
            runs.append(round(cur * ms, 1))
            cur = 0
    return ([r for r in runs if r >= 0.5], round((last - first) * ms, 1),
            first, last, ref)


def set_volume(fraction):
    from kivy.mobile._platform.android import get_app_context
    am = get_app_context().getSystemService(Context.AUDIO_SERVICE)
    old = am.getStreamVolume(AudioManager.STREAM_MUSIC)
    top = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
    am.setStreamVolume(AudioManager.STREAM_MUSIC, int(top * fraction), 0)
    return am, old, top


def latency_row(path, config, seek0=False, mic=False, warm=None):
    """``warm``: seconds of idle time after a silent start(), 0.3 s of
    play, pause() and seekTo(0), before the measured start()."""
    mp = MediaPlayer()
    mp.setAudioAttributes(attributes(config))
    mp.setDataSource(str(path))
    t = time.monotonic()
    mp.prepare()
    prepare_ms = (time.monotonic() - t) * 1000
    done = []
    listener = _Done(done)
    mp.setOnCompletionListener(listener)
    if warm is not None:
        mp.setVolume(0., 0.)
        mp.start()
        time.sleep(0.3)
        mp.pause()
        mp.seekTo(0)
        time.sleep(warm)
    mp.setVolume(0.5, 0.5)
    rec = None
    if mic:
        rec = Recorder(2.2)
        rec.start()
        time.sleep(0.4)
    if seek0:
        mp.seekTo(0)
    t0 = time.monotonic()
    mp.start()
    start_ms = (time.monotonic() - t0) * 1000
    first = pos300 = None
    while time.monotonic() - t0 < 3 and not done:
        now = time.monotonic()
        pos = mp.getCurrentPosition()
        if first is None and pos > 0:
            first = (round((now - t0) * 1000, 1), pos)
        if pos300 is None and now - t0 >= 0.3:
            pos300 = pos
        time.sleep(0.002)
    end_ms = round((done[0] - t0) * 1000, 1) if done else None
    row = {"type": "latency", "file": path.name, "config": config,
           "seek0": seek0, "warm": warm, "prepare_ms": round(prepare_ms, 1),
           "start_call_ms": round(start_ms, 1),
           "first_pos_ms_and_pos": first, "pos_at_300ms": pos300,
           "completion_ms": end_ms, "duration_ms": mp.getDuration()}
    if rec is not None:
        rec.join()
        env = rec.envelope()
        _, span, first_w, last_w, ref = gaps(env)
        row["mic_source"] = rec.source
        row["mic_error"] = rec.error
        row["mic_ref"] = ref
        row["recording"] = rec.save("lat-%s-%s-%s" % (
            path.name.replace(".", "_"), config,
            "cold" if warm is None else "warm"))
        row["start_frame"] = None
        if rec.anchor is not None:
            row["start_frame"] = round(
                rec.anchor[0] + (t0 - rec.anchor[1]) * RATE)
        if first_w is not None and rec.anchor is not None:
            row["heard_from_ms"] = round(
                (rec.frame_time(first_w * 24) - t0) * 1000, 1)
            row["heard_to_ms"] = round(
                (rec.frame_time((last_w + 1) * 24) - t0) * 1000, 1)
    mp.setOnCompletionListener(None)
    mp.release()
    emit(row)


def pump(Clock, seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        Clock.tick()
        if until is not None and until():
            return True
        time.sleep(0.01)
    return False


def provider_events(sound, t0):
    events = []
    for name in ("on_play", "on_stop", "on_eos", "on_error"):
        sound.fbind(name, lambda *a, name=name: events.append(
            (name, round(time.monotonic() - t0, 3))))
    return events


def loop_row(fixtures, ext, seconds=5.5):
    from kivy.clock import Clock
    from kivy.core.audio_output.audio_android import SoundAndroidPlayer
    sound = SoundAndroidPlayer(source=str(fixtures / ("short1." + ext)))
    length = sound.length
    sound.volume = 1.0
    sound.loop = True
    t0 = time.monotonic()
    events = provider_events(sound, t0)
    rec = Recorder(seconds)
    rec.start()
    pump(Clock, 0.4)
    sound.play()
    trace = []
    while rec.is_alive():
        Clock.tick()
        trace.append((round(time.monotonic() - t0, 2),
                      round(sound.get_pos(), 2), sound._cur,
                      sound._arming, sound._next))
        time.sleep(0.01)
    rec.join()
    state = sound.state
    sound.unload()
    emit({"type": "loop", "file": "short1." + ext,
          "length": round(length, 3), "state_at_end": state,
          "events": events, "trace": trace if ext in ("wav", "m4a")
          else trace[::5],
          "mic_source": rec.source,
          "mic_error": rec.error,
          "recording": rec.save("loop-" + ext)})


class _Chain(PythonJavaClass):
    """Two MediaPlayers of one file, each the other's next player: the
    finished one is prepared again and queued behind the playing one."""
    __javainterfaces__ = ["android/media/MediaPlayer$OnCompletionListener"]
    __javacontext__ = "app"

    def __init__(self, path, rearm="prepare"):
        super().__init__()
        self.path = path
        self.rearm = rearm
        self.wraps = []
        self.next_playing = []
        self.errors = []
        self.players = [self.prepared(), self.prepared()]
        self.players[0].setNextMediaPlayer(self.players[1])

    def prepared(self):
        mp = MediaPlayer()
        mp.setAudioAttributes(attributes("legacy_music"))
        mp.setDataSource(self.path)
        mp.prepare()
        mp.setVolume(1., 1.)
        mp.setOnCompletionListener(self)
        return mp

    @java_method("(Landroid/media/MediaPlayer;)V")
    def onCompletion(self, mp):
        self.wraps.append(time.monotonic())
        try:
            a, b = self.players
            done, playing = (a, b) if mp.equals(a) else (b, a)
            self.next_playing.append(playing.isPlaying())
            if self.rearm == "seek":
                done.seekTo(0)
            else:
                done.reset()
                done.setAudioAttributes(attributes("legacy_music"))
                done.setDataSource(self.path)
                done.prepare()
                done.setVolume(1., 1.)
            playing.setNextMediaPlayer(done)
        except Exception as e:
            self.errors.append(repr(e))

    def release(self):
        for mp in self.players:
            mp.setOnCompletionListener(None)
            mp.release()


def chain_row(fixtures, ext, seconds=5.5, rearm="prepare"):
    chain = _Chain(str(fixtures / ("short1." + ext)), rearm)
    rec = Recorder(seconds)
    rec.start()
    time.sleep(0.4)
    t0 = time.monotonic()
    chain.players[0].start()
    rec.join()
    chain.release()
    emit({"type": "chain", "file": "short1." + ext, "rearm": rearm,
          "wraps_s": [round(t - t0, 3) for t in chain.wraps],
          "next_playing": chain.next_playing,
          "errors": chain.errors, "mic_source": rec.source,
          "mic_error": rec.error,
          "recording": rec.save("loop-chain-%s-%s" % (rearm, ext))})


def damaged_loop_row(fixtures, ext):
    from kivy.clock import Clock
    from kivy.core.audio_output import SoundLoadError
    from kivy.core.audio_output.audio_android import SoundAndroidPlayer
    path = fixtures / ("damaged." + ext)
    t0 = time.monotonic()
    try:
        sound = SoundAndroidPlayer(source=str(path))
    except SoundLoadError as e:
        emit({"type": "damaged_loop", "file": path.name,
              "load_error": str(e)})
        return
    sound.volume = 0.3
    sound.loop = True
    events = provider_events(sound, t0)
    sound.play()
    positions = []
    end = time.monotonic() + 6
    while time.monotonic() < end and sound.state == "play":
        Clock.tick()
        positions.append(round(sound.get_pos(), 2))
        time.sleep(0.05)
    pump(Clock, 0.3)
    emit({"type": "damaged_loop", "file": path.name,
          "length": round(sound.length, 3), "state": sound.state,
          "events": events, "max_pos": max(positions or [0]),
          "pos_samples": positions[::10]})
    sound.unload()


def lifecycle_rows(fixtures):
    from kivy.clock import Clock
    from kivy.core.audio_output.audio_android import SoundAndroidPlayer
    path = str(fixtures / "short1.ogg")
    print("W4B-MARK lifecycle-start", flush=True)
    listeners = []
    t0 = time.monotonic()
    for _ in range(50):
        sound = SoundAndroidPlayer(source=path)
        listeners.extend(weakref.ref(x) for x in sound._listeners)
        sound.volume = 0.1
        sound.play()
        pump(Clock, 0.05)
        sound.stop()
        sound.unload()
    gc.collect()
    alive = sum(1 for r in listeners if r() is not None)
    seconds = round(time.monotonic() - t0, 2)
    # unload() releases the players on the players' thread, which holds
    # the listeners until then.
    pump(Clock, 0.3)
    del sound
    gc.collect()
    emit({"type": "lifecycle", "cycles": 50, "seconds": seconds,
          "listeners_alive": alive,
          "listeners_alive_after_0.3s":
              sum(1 for r in listeners if r() is not None)})
    dropped, sounds = [], []
    for _ in range(20):
        sound = SoundAndroidPlayer(source=path)
        dropped.extend(weakref.ref(x) for x in sound._listeners)
        sound.volume = 0.1
        sound.play()
        sounds.append(weakref.ref(sound))
    del sound
    pump(Clock, 0.2)
    gc.collect()
    pump(Clock, 1.5)
    gc.collect()
    emit({"type": "dropped", "sounds": 20,
          "sounds_alive": sum(1 for r in sounds if r() is not None),
          "listeners_alive": sum(1 for r in dropped if r() is not None)})
    print("W4B-MARK lifecycle-end", flush=True)


PHASES = ("attributes", "warm", "mic", "loop", "chain", "damaged",
          "lifecycle")


def run(fixtures, out, phases=PHASES):
    global OUT
    OUT = out.parent
    emit({"type": "info", "sdk": SDK, "phases": list(phases)})
    am, old, top = set_volume(0.6)
    emit({"type": "volume", "was": old, "max": top})
    try:
        if "attributes" in phases:
            for config in ("legacy_music", "media", "game",
                           "game_low_latency"):
                for ext in EXTS:
                    latency_row(fixtures / ("short1." + ext), config)
            for ext in EXTS:
                latency_row(fixtures / ("short1." + ext), "legacy_music",
                            seek0=True)
        if "warm" in phases:
            for ext in EXTS:
                latency_row(fixtures / ("short1." + ext), "legacy_music")
                latency_row(fixtures / ("short1." + ext), "legacy_music",
                            warm=0.5)
            for ext in ("wav", "ogg", "m4a"):
                latency_row(fixtures / ("short1." + ext), "legacy_music",
                            warm=5)
        if "mic" in phases:
            for warm in (None, 0.5):
                for ext in ("wav", "m4a"):
                    latency_row(fixtures / ("short1." + ext),
                                "legacy_music", mic=True, warm=warm)
        if "loop" in phases:
            for ext in EXTS:
                loop_row(fixtures, ext)
        if "chain" in phases:
            for ext in EXTS:
                chain_row(fixtures, ext)
        if "chain_seek" in phases:
            for ext in EXTS:
                chain_row(fixtures, ext, rearm="seek")
        if "damaged" in phases:
            for ext in EXTS:
                damaged_loop_row(fixtures, ext)
        if "lifecycle" in phases:
            lifecycle_rows(fixtures)
    finally:
        am.setStreamVolume(AudioManager.STREAM_MUSIC, old, 0)
    out.write_text(json.dumps(ROWS, indent=2) + "\n")
