"""SP2: raising from on_source during Sound.__init__ (Kivy master)."""
import gc
import os
import sys
import traceback
import weakref

os.environ.setdefault("KIVY_NO_ARGS", "1")
from kivy.clock import Clock  # noqa: E402
from kivy.core.audio_output import Sound, SoundLoader  # noqa: E402

REFS = []
results = {}


class SoundLoadError(Exception):
    pass


class Failing(Sound):
    _provider_name = "sp2fail"
    ticks = 0

    @staticmethod
    def extensions():
        return ("sp2",)

    def load(self):
        REFS.append(weakref.ref(self))
        raise SoundLoadError("cannot open %s" % self.source)


class FailingAfterClock(Failing):
    _provider_name = "sp2clock"

    def _tick(self, dt):
        FailingAfterClock.ticks += 1

    def load(self):
        self._ev = Clock.schedule_interval(self._tick, 0)
        super().load()


class FailingAfterLambdaClock(Failing):
    _provider_name = "sp2lambda"

    def load(self):
        Clock.schedule_interval(lambda dt: self.volume, 0)
        super().load()


class Works(Sound):
    _provider_name = "sp2ok"

    @staticmethod
    def extensions():
        return ("sp2",)


def alive():
    gc.collect()
    return sum(1 for r in REFS if r() is not None)


def check(name, ok, detail=""):
    results[name] = (ok, detail)
    print(("PASS " if ok else "FAIL ") + name + (" - " + detail if detail else ""))


# 1. The exception leaves the constructor unchanged
REFS.clear()
try:
    Failing(source="a.sp2")
    check("1 propagates", False, "no exception")
except SoundLoadError as e:
    tb = traceback.extract_tb(e.__traceback__)
    frames = [f.name for f in tb]
    check("1 propagates", type(e) is SoundLoadError and e.__context__ is None,
          "type=%s context=%r frames=%s" % (type(e).__name__, e.__context__,
                                            frames))
check("1 half-built object collected", alive() == 0, "alive=%d" % alive())

# 2. Keeping the exception keeps the object (traceback -> frames -> self)
REFS.clear()
kept = []
try:
    Failing(source="b.sp2")
except SoundLoadError as e:
    kept.append(e)
n_kept = alive()
kept.clear()
check("2 stored exception keeps object alive", n_kept == 1,
      "alive while stored=%d, after clear=%d" % (n_kept, alive()))

# 2b. Storing str(e) (the aggregated warning) does not
REFS.clear()
msgs = []
try:
    Failing(source="c.sp2")
except SoundLoadError as e:
    msgs.append(str(e))
check("2b storing str(e) frees object", alive() == 0, "alive=%d" % alive())

# 2c. e.with_traceback(None) also frees
REFS.clear()
kept = []
try:
    Failing(source="d.sp2")
except SoundLoadError as e:
    kept.append(e.with_traceback(None))
check("2c exception without traceback frees object", alive() == 0,
      "alive=%d" % alive())
kept.clear()

# 3. A Clock interval scheduled with a bound method before the raise
REFS.clear()
FailingAfterClock.ticks = 0
try:
    FailingAfterClock(source="e.sp2")
except SoundLoadError:
    pass
n = alive()
for _ in range(5):
    Clock.tick()
check("3 bound-method Clock interval keeps object alive and ticking (leak)",
      n == 1 and FailingAfterClock.ticks == 5,
      "alive=%d ticks=%d" % (n, FailingAfterClock.ticks))

# 3b. A lambda closing over self keeps it alive until cancelled
REFS.clear()
try:
    FailingAfterLambdaClock(source="f.sp2")
except SoundLoadError:
    pass
for _ in range(3):
    Clock.tick()
check("3b lambda Clock event keeps object alive (leak)", alive() == 1,
      "alive=%d" % alive())

# 4. SoundLoader on master already falls back when a constructor raises
SoundLoader._classes[:0] = [Failing, Works]
SoundLoader._loaders_by_name.update(sp2fail=Failing, sp2ok=Works)
REFS.clear()
s = SoundLoader.load("g.sp2")
check("4 SoundLoader falls back to next provider",
      type(s) is Works, "got %s" % type(s).__name__)
check("4 failed instance collected after SoundLoader.load", alive() == 0,
      "alive=%d" % alive())
s = SoundLoader.load("h.sp2", audio_output_provider="sp2fail")
check("4b explicit failing provider falls back", type(s) is Works,
      "got %s" % type(s).__name__)
del SoundLoader._classes[:2]


# 5. S1's on_source rule: re-raise during construction, report after
class S1Sound(Failing):
    _provider_name = "sp2s1"
    _constructed = False
    errors = []

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._constructed = True

    def load(self):
        if self.source.endswith("bad.sp2"):
            super().load()

    def on_source(self, instance, filename):
        self.unload()
        if filename is None:
            return
        try:
            self.load()
        except SoundLoadError as e:
            if not self._constructed:
                raise
            S1Sound.errors.append(str(e))


REFS.clear()
try:
    S1Sound(source="bad.sp2")
    check("5 raises during construction", False)
except SoundLoadError:
    check("5 raises during construction", True)
snd = S1Sound(source="good.sp2")
snd.source = "later-bad.sp2"
check("5 after construction: no raise, error reported",
      S1Sound.errors == ["cannot open later-bad.sp2"],
      "errors=%r" % S1Sound.errors)


# 6. Real SoundSDL3: native track freed when construction fails
try:
    from kivy.core.audio_output.audio_sdl3 import SoundSDL3, _SDL3AudioTrack

    class SDL3Failing(SoundSDL3):
        def load(self):
            super().load()  # MIX_LoadAudio succeeds for a real file
            REFS.append(weakref.ref(self))
            raise SoundLoadError("after native load")

    # _SDL3AudioTrack isn't tracked by gc (no Python fields), so it can't
    # be counted; the Sound holds its only reference, so the track is
    # deallocated (MIX_DestroyAudio, MIX_DestroyTrack) when the Sound is.
    fixture = os.path.join(os.path.dirname(__file__), "..", "..",
                           "kivy-audio-notes", "notes", "audio-providers",
                           "fixtures", "short1.wav")
    REFS.clear()
    for _ in range(50):
        try:
            SDL3Failing(source=fixture)
        except SoundLoadError:
            pass
    check("6 sdl3: 50 failed constructions, every Sound collected",
          len(REFS) == 50 and alive() == 0,
          "constructed=%d alive=%d" % (len(REFS), alive()))
except ImportError as e:
    check("6 sdl3", False, "import failed: %s" % e)

failed = [k for k, (ok, _) in results.items() if not ok]
print("SUMMARY", "all passed" if not failed else "failed: %s" % failed)
sys.exit(1 if failed else 0)
