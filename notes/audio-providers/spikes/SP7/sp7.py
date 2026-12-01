"""SP7: Media3 load wait across threads (PLAN-WINDOWS.md, SP7).

Runs inside the Android check app (``android-check/run_sp7.sh`` copies it
to ``src/``). Each load builds an ExoPlayer on the UI thread with a
``Player.Listener`` that records the state and sets a ``threading.Event``;
Kivy's thread waits on the event with a 2 s timeout, as C2 has the
``android`` provider's Media3 backend do. The player is only touched on
the UI thread (ExoPlayer throws when used from another thread).

Cases:

- ``timing``: cold first load, warm loads per format, ``notaudio.mp3``,
  a missing file; from Kivy's thread at import, in ``build()``, in
  ``on_start()`` and in an asyncio task.
- ``play``: play ``short1.mp3`` and ``tone10.mp3`` with no ``Surface`` to
  the end (``SP7 PLAY-BEGIN``/``PLAY-END`` mark the logcat window to read
  for warnings).
- ``many``: 20 loads in a row, all kept; one of them plays; then 30 more
  (50 alive); then all released.
- ``repeat``: 5 loads with a busy-waiting Kivy thread (``task-spin``) and
  5 loads 3 s after the rest (``task-late``), for CPU frequency effects.
- ``mediaplayer``: today's backend for comparison: load times, and 50
  prepared players kept at once.

Logs ``SP7 {...}`` lines and writes the rows to ``sp7.json``.
"""

import json
import os
import threading
import time
import traceback

from jnius import PythonJavaClass, autoclass, java_method

PythonActivity = autoclass("org.kivy.android.PythonActivity")
ExoPlayerBuilder = autoclass("androidx.media3.exoplayer.ExoPlayer$Builder")
MediaItem = autoclass("androidx.media3.common.MediaItem")
AudioAttributesBuilder = autoclass("androidx.media3.common.AudioAttributes$Builder")
C = autoclass("androidx.media3.common.C")
Player = autoclass("androidx.media3.common.Player")
Uri = autoclass("android.net.Uri")
File = autoclass("java.io.File")
Thread = autoclass("java.lang.Thread")
MediaPlayer = autoclass("android.media.MediaPlayer")

STATES = {Player.STATE_IDLE: "idle", Player.STATE_BUFFERING: "buffering",
          Player.STATE_READY: "ready", Player.STATE_ENDED: "ended"}
TIMEOUT = 2.0
TIME_UNSET = C.TIME_UNSET
FIRST_EVENTS = ("onTimelineChanged", "onTracksChanged", "onIsLoadingChanged",
                "onAudioSessionIdChanged", "onPlayerError")
ROWS = []
_refs = set()


def now():
    return time.perf_counter()


def emit(row):
    ROWS.append(row)
    print("SP7 " + json.dumps(row), flush=True)


class _Runnable(PythonJavaClass):
    __javainterfaces__ = ["java/lang/Runnable"]
    __javacontext__ = "app"

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    @java_method("()V")
    def run(self):
        try:
            self.fn()
        except Exception:
            print("SP7-UI-EXC " + traceback.format_exc().replace("\n", " | "),
                  flush=True)
        finally:
            _refs.discard(self)


def on_ui(fn):
    r = _Runnable(fn)
    _refs.add(r)
    PythonActivity.mActivity.runOnUiThread(r)


def on_ui_wait(fn, timeout=5.0):
    done = threading.Event()
    box = {}

    def call():
        try:
            box["value"] = fn()
        finally:
            done.set()

    on_ui(call)
    return done.wait(timeout), box.get("value")


class _Listener(PythonJavaClass):
    """``Player.Listener`` has about 30 default methods and ExoPlayer calls
    many of them; ``invoke`` is overridden so the unhandled ones return
    quietly instead of pyjnius's "method missing" report."""

    __javainterfaces__ = ["androidx/media3/common/Player$Listener"]
    __javacontext__ = "app"

    def __init__(self, load):
        super().__init__()
        self.load = load
        self.calls = {}

    def invoke(self, method, *args):
        name = method.getName()
        try:
            self.calls[name] = self.calls.get(name, 0) + 1
            if name in FIRST_EVENTS:
                self.load.row.setdefault("first_ms", {}).setdefault(
                    name, self.load.ms())
            if name == "onTimelineChanged":
                self.load.on_timeline()
            elif name == "onPlaybackStateChanged":
                self.load.on_state(args[0])
            elif name == "onPlayerError":
                self.load.on_error(args[0])
            elif name == "hashCode":
                return id(self) & 0x7FFFFFFF
            elif name == "equals":
                other = args[0]
                return (other is not None and
                        other.hashCode() == id(self) & 0x7FFFFFFF)
            elif name == "toString":
                return "SP7Listener"
        except Exception:
            print("SP7-LISTENER-EXC " + traceback.format_exc().replace("\n", " | "),
                  flush=True)
        return None


class Load:
    def __init__(self, path):
        self.path = str(path)
        self.ready = threading.Event()
        self.ended = threading.Event()
        self.player = None
        self.listener = None
        self.row = {"file": os.path.basename(self.path)}
        self.t0 = now()

    def ms(self):
        return round((now() - self.t0) * 1e3, 1)

    def create(self):
        # UI thread
        self.row["ui_thread"] = Thread.currentThread().getName()
        self.row["ui_start_ms"] = self.ms()
        context = PythonActivity.mActivity.getApplicationContext()
        player = ExoPlayerBuilder(context).build()
        attrs = (AudioAttributesBuilder().setUsage(C.USAGE_MEDIA)
                 .setContentType(C.AUDIO_CONTENT_TYPE_MUSIC).build())
        player.setAudioAttributes(attrs, False)
        self.listener = _Listener(self)
        player.addListener(self.listener)
        player.setMediaItem(MediaItem.fromUri(Uri.fromFile(File(self.path))))
        player.prepare()
        self.player = player
        self.row["prepared_ms"] = self.ms()

    def on_timeline(self):
        # UI thread
        if self.player is None or "duration_known_ms" in self.row:
            return
        if self.player.getDuration() != TIME_UNSET:
            self.row["duration_known_ms"] = self.ms()

    def on_state(self, state):
        # UI thread
        name = STATES.get(state, state)
        self.row.setdefault("states", []).append([name, self.ms()])
        if name == "ready" and "ready_ms" not in self.row:
            self.row["ready_ms"] = self.ms()
            self.row["duration_ms"] = self.player.getDuration()
            self.ready.set()
        elif name == "ended":
            self.row["ended_ms"] = self.ms()
            self.ended.set()

    def on_error(self, error):
        # UI thread
        self.row["error_ms"] = self.ms()
        self.row["error"] = "{} {}".format(error.getErrorCodeName(),
                                           error.getMessage())
        self.ready.set()
        self.ended.set()

    def start(self, spin=False):
        """From Kivy's thread: post the creation, wait for ready or error.
        With ``spin``, busy-wait instead (keeps a CPU core loaded)."""
        self.t0 = now()
        on_ui(self.create)
        if spin:
            while not self.ready.is_set() and now() - self.t0 < TIMEOUT:
                pass
            got = self.ready.is_set()
        else:
            got = self.ready.wait(TIMEOUT)
        self.row["wait_ms"] = self.ms()
        self.row["result"] = ("error" if "error" in self.row else
                              "ready" if got else "timeout")
        return self

    def release(self):
        player, self.player = self.player, None
        if player is not None:
            def rel():
                player.removeListener(self.listener)
                player.release()
            on_ui(rel)


def fixture(fixtures, name):
    return os.path.join(str(fixtures), name)


def load_once(fixtures, name, context, spin=False, **extra):
    ld = Load(fixture(fixtures, name)).start(spin)
    ld.row["context"] = context
    ld.row.update(extra)
    ld.release()
    emit(ld.row)
    return ld


def run_context(fixtures, context):
    """One load from the calling context (import, build, on_start)."""
    load_once(fixtures, "short1.mp3", context)


def run_timing(fixtures):
    for i in range(5):
        load_once(fixtures, "short1.mp3", "task", repeat=i)
    for name in ("short1.m4a", "short1.aac", "short1.wav", "short1.ogg",
                 "short1.opus", "short1.flac", "tone10.mp3", "tone10.m4a",
                 "notaudio.mp3", "notaudio.m4a", "damaged.mp3",
                 "damaged.m4a"):
        load_once(fixtures, name, "task")
    load_once(fixtures, "missing.mp3", "task")


def run_repeat(fixtures, context, spin=False, count=5):
    for i in range(count):
        load_once(fixtures, "short1.mp3", context, spin=spin, repeat=i)


def mp_load(path):
    """Today's backend: MediaPlayer, prepared synchronously on Kivy's
    thread."""
    row = {"file": os.path.basename(path), "backend": "MediaPlayer"}
    t0 = now()
    mp = MediaPlayer()
    try:
        mp.setDataSource(path)
        mp.prepare()
        row["duration_ms"] = mp.getDuration()
        row["result"] = "ready"
    except Exception as e:
        row["result"] = "error"
        row["error"] = str(e)[:200]
        mp.release()
        mp = None
    row["wait_ms"] = round((now() - t0) * 1e3, 1)
    return mp, row


def run_mediaplayer(fixtures):
    for i in range(5):
        mp, row = mp_load(fixture(fixtures, "short1.mp3"))
        if mp is not None:
            mp.release()
        emit(dict(row, case="mp-timing", repeat=i))
    for name in ("short1.m4a", "short1.wav", "short1.ogg", "notaudio.mp3",
                 "missing.mp3"):
        mp, row = mp_load(fixture(fixtures, name))
        if mp is not None:
            mp.release()
        emit(dict(row, case="mp-timing"))

    names = ["short1.mp3", "short1.m4a", "short1.wav", "short1.ogg",
             "short1.aac"]
    alive = []
    t0 = now()
    results = {}
    for i in range(50):
        mp, row = mp_load(fixture(fixtures, names[i % len(names)]))
        results[row["result"]] = results.get(row["result"], 0) + 1
        if mp is None:
            emit(dict(row, case="mp-many-fail", index=i + 1))
        else:
            alive.append(mp)
    emit({"case": "mp-many", "count": 50, "alive": len(alive),
          "total_ms": round((now() - t0) * 1e3, 1), "results": results})
    for label, mp in (("first", alive[0]), ("last", alive[-1])):
        played = False
        try:
            mp.setVolume(0.2, 0.2)
            mp.start()
            t1 = now()
            while now() - t1 < 3:
                if mp.isPlaying():
                    played = True
                elif played:
                    break
                time.sleep(0.02)
            error = None
        except Exception as e:
            error = str(e)[:200]
        emit({"case": "mp-many-play", "which": label, "alive": len(alive),
              "played": played, "error": error})
    t0 = now()
    for mp in alive:
        mp.release()
    emit({"case": "mp-many-release", "count": len(alive),
          "ms": round((now() - t0) * 1e3, 1)})


def run_play(fixtures):
    for name in ("short1.mp3", "tone10.mp3"):
        ld = Load(fixture(fixtures, name)).start()
        print("SP7 PLAY-BEGIN " + name, flush=True)
        t0 = now()
        on_ui(lambda p=ld.player: (p.setVolume(0.2), p.play()))
        limit = (ld.row.get("duration_ms") or 1000) / 1e3 + 3
        ld.row["ended"] = ld.ended.wait(limit)
        ld.row["play_to_end_ms"] = round((now() - t0) * 1e3, 1)
        print("SP7 PLAY-END " + name, flush=True)
        ld.row["case"] = "play"
        ld.row["listener_calls"] = dict(ld.listener.calls)
        ld.release()
        emit(ld.row)


def run_many(fixtures):
    names = ["short1.mp3", "short1.m4a", "short1.wav", "short1.ogg",
             "short1.aac"]
    alive = []

    def batch(count, label):
        t0 = now()
        results = {}
        for i in range(count):
            ld = Load(fixture(fixtures, names[i % len(names)])).start()
            alive.append(ld)
            results[ld.row["result"]] = results.get(ld.row["result"], 0) + 1
            if ld.row["result"] != "ready":
                emit(dict(ld.row, case="many-fail", index=len(alive)))
        waits = sorted(ld.row["wait_ms"] for ld in alive[-count:])
        emit({"case": "many", "batch": label, "count": count,
              "alive": len(alive), "total_ms": round((now() - t0) * 1e3, 1),
              "wait_ms_median": waits[len(waits) // 2],
              "wait_ms_max": waits[-1], "results": results})

    batch(20, "first 20")
    ld = alive[0]
    on_ui(lambda p=ld.player: (p.setVolume(0.2), p.play()))
    ok = ld.ended.wait(4)
    emit({"case": "many-play", "alive": len(alive), "file": ld.row["file"],
          "ended": ok})
    batch(30, "next 30")
    ld = alive[-1]
    if ld.player is not None and ld.row["result"] == "ready":
        on_ui(lambda p=ld.player: (p.setVolume(0.2), p.play()))
        ok = ld.ended.wait(4)
        emit({"case": "many-play", "alive": len(alive),
              "file": ld.row["file"], "ended": ok})
    t0 = now()
    players = [ld.player for ld in alive if ld.player is not None]
    for ld in alive:
        ld.player = None

    def release_all():
        for p in players:
            p.release()
    ok, _ = on_ui_wait(release_all, 20)
    emit({"case": "many-release", "count": len(players), "done": ok,
          "ms": round((now() - t0) * 1e3, 1)})


def write(out_path):
    with open(out_path, "w") as f:
        json.dump(ROWS, f, indent=2)
        f.write("\n")
