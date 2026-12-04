# Audio provider contracts

The API and behavior every audio provider implements in Kivy 3.0. Both
machines code against this file, so provider work on the Windows machine
doesn't wait for the shared PRs on the Mac to merge. Change a contract only
here, in its own commit, and say so in `README.md` under "Contract changes".

The base-class part (C2-C6, C9) is implemented once, in the Mac PR
`audio-sound-contracts` (`PLAN-MAC.md`, step S1). Until it merges, a
provider branch tests against it by merging `origin/audio-sound-contracts`
locally; the provider PR itself stays based on `upstream/master` and is
rebased when S1 merges.

Names used below:

- **Provider**: a `Sound` subclass registered with `SoundLoader`
  (`sdl3`, `avplayer`, `mediafoundation`, `android`, `gstplayer`, and
  `ffpyplayer`). Whether `ffpyplayer` is kept (#9546 removes it) is
  undecided. If it's kept, it meets these contracts like every other
  provider (step M2); see "`ffpyplayer`" at the end.
- **Candidate**: a provider whose `extensions()` contains the file's
  extension. URLs have a single owner instead (C6).
- **Constructed**: `Sound.__init__` has returned.
- **Platform**: `kivy.utils.platform` (`'win'`, `'linux'`, `'macosx'`,
  `'ios'`, `'android'`). Never `sys.platform` (`'win32'`).

---

## C1. Provider order

`sdl3` first on every platform, then the platform's native provider, then
`gstplayer` where its runtime is importable, then `ffpyplayer` where the app
installed it (pip package on desktop; on mobile, see below):

| Platform | Order |
|---|---|
| macOS | `sdl3`, `avplayer`, `ffpyplayer` |
| iOS | `sdl3`, `avplayer` |
| Windows | `sdl3`, `mediafoundation` (after phase 3), `gstplayer`, `ffpyplayer` |
| Linux, Raspberry Pi | `sdl3`, `gstplayer`, `ffpyplayer` |
| Android | `sdl3`, `android` |

- `ffpyplayer` last: a last resort for what nothing else claims. It stays
  after `gstplayer`, as today.
- On iOS and Android, ffpyplayer is used only if the app's build tool
  (buildozer/python-for-android, kivyforge, kivy-ios) provides an
  ffpyplayer recipe that builds against Kivy 3.0's SDL3, and the app
  selects it explicitly (`audio_output_provider='ffpyplayer'` or
  `KIVY_AUDIO_OUTPUT`). The kivy-ios (ffpyplayer 4.3.5) and
  python-for-android (4.5.1) recipes currently build against SDL2, and
  ffpyplayer's `setup.py` requires SDL2. M2 and W4d cover desktop only.

- How the order is set: `core_register_libs()` imports providers in the
  order of `kivy.kivy_options['audio_output']`, which is
  `PROVIDER_CONFIGS['audio_output']` in `kivy/core/__init__.py` unless
  `KIVY_AUDIO_OUTPUT` replaces it. The appends in
  `kivy/core/audio_output/__init__.py` only decide which modules a
  platform can import; their order has no effect. Each provider registers
  with `SoundLoader` when its module is imported, so `SoundLoader._classes`
  follows `PROVIDER_CONFIGS`.
- One global list gives every row of the table, because each platform only
  has its own subset of modules:
  - after M1 (phase 1): `sdl3, avplayer, android, gstplayer, ffpyplayer`;
  - after W3 (phase 3): `sdl3, avplayer, mediafoundation, android,
    gstplayer, ffpyplayer`.
- Android (decided 2026-11-25, O1): `sdl3` first. Sounds pause with the app
  and resume with it, start with lower latency, have no per-sound player
  limit, and `pitch` and `loop` behave as elsewhere. `android` plays what
  SDL3 doesn't claim (m4a, aac, 3gp, MIDI and ringtone formats) and
  `content://`. Background playback needs a foreground service and media
  session whatever the order; see `MOBILE-AUDIO.md`.
- `KIVY_AUDIO_OUTPUT` replaces the list; `audio_output_provider=` puts one
  provider first for one load (C2).
- `sdl3` only claims the extensions of decoders its build registered
  (`MIX_GetAudioDecoder`), never `TIMIDITY` or `FLUIDSYNTH` (no MIDI).
- Secondaries keep their full extension lists. They get what SDL3 doesn't
  claim, plus whatever SDL3 claims but fails to open (C2).

## C2. Load failures fall back; only the last failure reaches the app

Defined in `kivy/core/audio_output/__init__.py`:

```python
class SoundLoadError(Exception):
    '''Raised by a provider's load() when it can't open the source.'''
```

Provider side:

- `load()` raises `SoundLoadError(message)` when the source can't be
  opened or decoded. The message names the cause (missing file, no decoder,
  the framework's error text); `SoundLoader` adds the provider name and the
  source.
- What "can't be opened" covers (O4, SP1 and W-SP1): the framework's open
  or load fails, which catches every file that isn't audio at all (on
  every provider, `avplayer` with `.mp3` excepted). `load()` isn't
  required to decode the audio data, so some files with a valid header
  and damaged data load and fail later (C3, "Damaged data") and some play
  as noise. A provider whose decoder always knows the length of a good
  file also raises when a local file loads with no audio frames: `sdl3`
  when the frame count is exactly 0 (`damaged.ogg`, S4), `android` when
  `getDuration()` is unknown after `prepare()` (`damaged.opus`, W4b).
- Local files: every provider confirms before returning. One that only
  learns about a failure asynchronously (GStreamer, Media Foundation,
  Media3, ffpyplayer) waits in `load()` for "metadata loaded" (GStreamer:
  preroll, `async-done`) or "error", with a timeout of 2 s, and raises on
  error or timeout. So for a local file `length` is known when `load()`
  returns, and a bad file falls back or gives `None`, on every provider.
  Decided 2026-11-30 for `gstplayer` (W-SP1): every bad file except
  `damaged.wav` errors within 186 ms, and a good file costs the preroll
  wait, about 90-105 ms on Windows, 42-49 ms on the Pi and 20-30 ms on
  WSL2 (comparable to `mediafoundation`'s 36-60 ms and `android`'s
  45-57 ms). The 2 s doesn't include a framework's one-time start in the
  process: `gstplayer`'s first `load()` waits up to 30 s for GStreamer to
  initialize, since a cold first initialization on Windows can pass 10 s
  (W4a); after that it costs 0.01-0.06 s.
- URLs: the owner (C6) returns at once and reports a later failure through
  `on_error` (C3); a URL has exactly one owner, so there's nothing to fall
  back to.
- Providers never log a load failure at warning or error level themselves.
  Use `Logger.debug`; `SoundLoader` does the user-facing warning.

`SoundLoader.load()` side:

- Try the candidates in C1 order. On `SoundLoadError` (or any other
  exception, as today), record `(provider name, message)` and try the next.
- If one succeeds, return it. Earlier failures are logged at debug level.
- If all fail, log one warning and return `None`:
  `Audio: Unable to load <source>: sdl3: <msg>; gstplayer: <msg>`.
  If no provider is a candidate, the warning says so:
  `Audio: No provider plays '<ext>' files (<source>)`.
- Strict mode (`KIVY_PROVIDER_STRICT=1`): raise `SoundLoadError` with the
  same text instead of returning `None`.

`audio_output_provider=name` is a preference, as it is today in
`load_with_provider_selection()`, not an exclusive choice:

- `name` is tried first. If it's unknown, isn't a candidate for the file,
  or fails to load, `SoundLoader` logs a warning naming the reason and
  continues with the default order, skipping `name` (today's fallback may
  try it a second time; S1 fixes that). The aggregated warning, if every
  candidate fails, includes `name`'s failure.
- Strict mode: an unknown or incompatible `name` raises `ValueError`, and a
  failure raises `SoundLoadError`, with no fallback (as today).
- For a URL, a `name` whose `schemes()` contains the scheme becomes the
  URL's owner for that load (C6); otherwise the platform's owner is used.
- Tests that need one specific provider construct its class directly
  (C8), not through `audio_output_provider=`, because the preference falls
  back.

`Sound` side, for `source` changed after construction:

- `Sound.on_source` calls `load()`. During construction, if `load()`
  raises (`SoundLoadError` or any other exception), `on_source` calls
  `self.unload()` (logging and suppressing anything it raises), then
  re-raises, so `SoundLoader` can fall back and whatever `load()` created
  before failing is released now rather than at garbage collection (SP2).
  After construction there's nothing to fall back to: catch it and call
  `self._do_error(str(e))` (C3), logging the traceback for exceptions
  other than `SoundLoadError`. Track this with a `_constructed` flag set
  at the end of `Sound.__init__`.
- `SoundLoader` keeps each failure as a message (`str(e)`), never the
  exception object: its traceback holds the failed `Sound` and its native
  objects alive (SP2).

## C3. `on_error`

```python
__events__ = ('on_play', 'on_stop', 'on_eos', 'on_error')

def on_error(self, error):
    '''Fired when a loaded sound can't be played, for example because
    decoding fails partway through, the audio device is lost, a stream
    drops, or a new source set on an existing Sound can't be opened.
    `error` is a message. By then the sound is stopped (state is 'stop')
    and on_stop is not dispatched. .. versionadded:: 3.0.0'''

def _do_error(self, error):
    '''For providers: stop native playback first, then call this.
    Logs `error` once at error level, sets state to 'stop' without
    dispatching on_stop, then dispatches on_error.'''
```

- `on_error` is never dispatched for a local file that fails to load: that
  path falls back or returns `None` (C2). A URL's owner reports a failure
  to open through `on_error` (C2).
- A provider calls `_do_error` at most once per failure, and never after
  `unload()` (C9).
- No handler bound: the failure is only logged, nothing is raised.
- A stream that stalls (buffer empty, the platform still retrying) hasn't
  failed: `state` stays 'play'. The drop is reported when the platform
  gives up (AVFoundation: about 25 s after the buffer ran out, SP4;
  GStreamer: 15 s on `http`, about 27 s on RTSP). A provider adds its own
  timeout only if its platform never gives up: 30 s in `'play'` without
  progress gives `on_error` "no audio received for 30 s" (`mediafoundation`
  for any stream, #9583; `gstplayer` for an RTSP stream whose audio never
  arrives, #9584). The provider's docstring says so.
- A live stream has no end: when it stops (the server closes it, or it
  drops), the provider dispatches `on_error`, never `on_eos` (every
  provider with streams: `avplayer`, `android`, `mediafoundation`,
  `gstplayer`).
- `play()` after `on_error`: for a URL that never opened, or a source that
  couldn't be loaded, it does nothing (C8 test 8, over `http` too). For a
  stream that had played and then dropped, it may open the URL again (a
  live stream rejoins at the live edge); a new failure dispatches
  `on_error` again.

### Damaged data (O4)

A file that loads can still fail in three ways (SP1, W-SP1):

1. **`play()` fails natively** (`sdl3` flac with libFLAC and ogg with
   stb_vorbis, `avplayer` flac): the provider calls `_do_error` with the
   framework's message instead of `super().play()`, so `on_play` isn't
   dispatched and `state` stays 'stop'.
2. **Playback ends at once, having played nothing** (`sdl3` flac with
   dr_flac, `android` aac/flac/m4a/ogg, `mediafoundation` flac and m4a).
   The base `_do_eos()` (S1) detects it, so every provider gets the same
   rule: if `length > 0` and the time spent playing since the last start
   mark is under 10 % of `(length - position at the mark) / pitch`, it
   calls `_do_error('Playback ended after <t> s of <expected> s; the
   audio data may be damaged')` instead of dispatching
   `on_eos`/`on_stop` (the log line adds the provider and the source:
   `Audio: <provider>: <message> (<source>)`), and doesn't loop. The base
   `play()` and `resume()` set the mark (time and `get_pos()`); providers
   call `self._mark_start()` after a seek. A provider that restarts a
   looping sound itself checks `self._ended_early()` at the end of each
   pass: it restarts (and calls `_mark_start()`) only when that returns
   `None`, otherwise it calls `_do_eos()`, which reports the error. A
   framework that loops natively (`MIX_PlayTrack` loops, `MediaPlayer.
   setLooping`, `AVAudioPlayer.numberOfLoops`) reports no end per pass;
   each provider step checks what such a file does with `loop` on and
   records it. Wall time is the measure, not
   `get_pos()` (`mediafoundation` jumps it to the end on such an end).
   It counts start and restart time as play time (C4: unbounded), so it
   never reports a good sound, but a provider whose restart is slow
   compared with the length may miss a damaged looping sound; the
   docstring says so (S1 `ef82ec4a8`). `sdl3` doesn't depend on it for
   loops: it repeats a pass only if the pass produced samples.
   With `length` unknown (0) the rule doesn't apply: a real sound
   shorter than any threshold would be reported as an error. Those files
   are caught at load where the provider can (C2).
3. **The framework plays the damaged data as audio** (`damaged.wav` on
   every provider that opens it; `avplayer` aiff, caf, m4a and
   `notaudio.mp3`): noise, then a normal end. Indistinguishable from a
   real file; nothing to detect.

A provider dispatches exactly one terminal event per end (`on_error`, or
`on_eos` then `on_stop`); `android` on master dispatches `on_stop` two or
three times for some damaged files (W4b).

## C4. State transitions, end of stream

```python
def on_eos(self):
    '''Fired when the sound reaches its end and isn't looping, just
    before on_stop. .. versionadded:: 3.0.0'''

def _do_eos(self):
    '''For providers: call when playback reached the end with loop False.
    Sets state to 'stop', dispatches on_eos, then on_stop.'''
```

Every transition, with the events it dispatches:

| From | Call or event | To | Events, in order | Native action |
|---|---|---|---|---|
| stop | `play()` | play | `on_play` | start from position 0 |
| play | `play()` | play | `on_stop`, `on_play` | rewind to 0 and start; never continue from the current position |
| pause | `play()` | play | `on_stop`, `on_play` | rewind to 0 and start; `resume()` is the call that continues |
| play | `pause()` | pause | none | pause, keep position (C5) |
| pause | `resume()` | play | none | continue from the paused position (C5) |
| play, pause | `stop()` | stop | `on_stop` | stop and rewind |
| stop | `stop()` | stop | none | nothing |
| play | end, `loop` False | stop | `on_eos`, `on_stop` | `_do_eos()` |
| play | end, `loop` True | play | none | wrap to 0 with no gap where the framework allows it |
| play, pause | failure | stop | `on_error` | `_do_error()` (C3) |
| any | `unload()` | stop | `on_stop` if it was play or pause | C9 |

- Base class (S1): `Sound.stop()` returns without dispatching when `state`
  is already `'stop'`; otherwise it sets `'stop'` and dispatches
  `on_stop`. `Sound.play()` sets `'play'` and dispatches `on_play`.
- Providers: `play()` calls `self.stop()` first when `state` is `'play'`
  or `'pause'` (which dispatches `on_stop` through the base), then starts
  natively from position 0, then calls `super().play()`. `stop()` stops
  natively, then calls `super().stop()`. A provider whose framework
  resumes on "start" (`MediaPlayer.start()`, `AVAudioPlayer.play`,
  GStreamer `PLAYING`, ExoPlayer `play()`) seeks to 0 first.
- Turning `loop` off while playing lets the current pass finish, then
  `on_eos` and `on_stop`.
- Loop gaps depend on the provider and the format. A provider that loops
  by seeking (`gstplayer`, W4a) replays MP3 and AAC encoder padding at
  each wrap; the measurements are in `results/`.
- `on_stop` semantics match #9533 for `sdl3` and Kivy 2.x.
- Timing: `on_play` and `state` change when `play()` is called. How long
  the sound then takes to be heard, and how long after its end `on_eos`
  comes, depend on the provider and the platform; the contract doesn't
  bound them, and the docs (the `Sound` module docstring, S1) say only
  that, with no measured figures in provider docstrings. (2026-12-02,
  replacing S2's per-provider start latency.)

## C5. Pause

```python
state = OptionProperty('stop', options=('stop', 'play', 'pause'))

def pause(self):
    '''Pause a playing sound, keeping its position. Does nothing unless
    state is 'play'. .. versionadded:: 3.0.0'''

def resume(self):
    '''Continue a paused sound from where it was paused. Does nothing
    unless state is 'pause'. .. versionadded:: 3.0.0'''
```

- The base methods only change `state`. Providers override them, act on
  the framework (`MIX_PauseTrack`/`MIX_ResumeTrack`, `AVAudioPlayer.pause`/
  `play`, `IMFMediaEngine::Pause`/`Play`, GStreamer `PAUSED`/`PLAYING`,
  `MediaPlayer.pause`/`start`, ExoPlayer `pause`/`play`), then call
  `super()`.
- A provider that doesn't override `pause()` (every provider on master,
  until its contract step) can't pause: the base `pause()` logs once per
  provider at warning level (`Audio: the <name> provider does not support
  pause() yet`) and leaves `state` at `'play'`, so `state` never says
  `'pause'` while the sound plays on. `resume()` then has nothing to do.
  (S1; this replaces the `ffpyplayer`-only interim override.)
- No new events. Apps bind `state`.
- While paused: `get_pos()` returns the paused position, `seek()` moves it,
  `volume` and `pitch` changes apply on resume at the latest.
- A provider that can't pause natively doesn't exist after phase 4. The
  shared test suite fails such a provider.

## C6. Sources: local paths, `file://` URLs, other URLs

```python
@staticmethod
def schemes():
    '''URL schemes this provider opens, besides local files.
    Default: (). .. versionadded:: 3.0.0'''
    return ()
```

`SoundLoader.load()` classifies the source before anything else, including
`resource_find()`:

1. **`file://` URLs** become local paths, then are treated exactly like a
   path the app passed (`resource_find()`, extension, candidates):
   - Split with `urllib.parse.urlsplit`; percent-decode the path
     (`urllib.parse.unquote`).
   - Host empty or `localhost`: the path is local. `file:///home/a/b.wav`
     becomes `/home/a/b.wav`; `file://localhost/home/a%20b.wav` becomes
     `/home/a b.wav`.
   - On Windows (platform `'win'`): `file:///C:/Music/a.wav` becomes
     `C:\Music\a.wav` (drop the slash before the drive letter, use
     backslashes); `file://server/share/a.wav` becomes
     `\\server\share\a.wav` (UNC).
   - Any other host on other platforms: warning
     (`Audio: Unsupported file URL host '<host>' (<source>)`) and `None`.
   - The extension comes from the converted path.
   - `urllib.request.url2pathname` does most of this; the tests (S1) pin
     each case above on every platform by patching `platform`, so the
     result doesn't depend on the OS running the test.
2. **Other URLs**: a source matching `^([A-Za-z][A-Za-z0-9+.-]*)://`. The
   scheme (lower-cased) selects the **owner**: the first provider in C1
   order whose `schemes()` contains it, or the `audio_output_provider=`
   provider when it declares the scheme (C2). Only the owner is tried; there
   is no fallback among providers for URLs. The extension is not checked,
   and `resource_find()` is skipped.
3. **Everything else** is a local path, as today.

- No owner for the scheme: one warning
  (`Audio: No provider opens '<scheme>' URLs (<source>)`) and `None`.
- Owners per platform after phase 6:

  | Scheme | macOS, iOS | Windows | Linux, Pi | Android |
  |---|---|---|---|---|
  | `content` | | | | `android` |
  | `http`, `https` | `avplayer` | `mediafoundation` | `gstplayer` | `android` (Media3 backend) |
  | `rtsp` | | `gstplayer` | `gstplayer` | |

  A provider that declares a scheme but comes later isn't its owner: on
  Windows, `gstplayer` declares `http`/`https`, and `mediafoundation` owns
  them. `ffpyplayer` declares `http`, `https` and `rtsp` but is last, so it
  owns one only where no other provider declares it (for example `rtsp` on
  Windows without GStreamer). Apps that want another provider for a stream
  pass `audio_output_provider=` or reorder with `KIVY_AUDIO_OUTPUT`.
- Today's `content://` special case becomes `android`'s
  `schemes() == ('content',)`. `sdl3` never declares a scheme.

## C7. Properties every provider honors

| Property | Rule |
|---|---|
| `volume` | 0 to 1, applied while playing and before play |
| `pitch` | Speed factor. Document per provider what happens to pitch: `sdl3` and `gstplayer` change speed and pitch together; `avplayer`, `mediafoundation` and Media3 change speed and keep pitch; `MediaPlayer` changes speed and keeps pitch (`PlaybackParams.setSpeed`, API 23+); `ffpyplayer` (if kept) changes speed and keeps pitch (`atempo`, M2). Values outside a framework's range are clamped (for example `AVAudioPlayer` 0.5 to 2), logged at debug |
| `length` | Seconds, exact to 50 ms for the fixtures (C8), as soon as `load()` returns for a local file (C2). For a URL, 0 until known. Never negative: unknown is 0 (SDL3_mixer 3.2.0's AIFF decoder and `android` on `damaged.opus` give -0.001 on master). 0 for live streams, and if the format has no duration (raw ADTS `.aac` is about 1 s off on Apple; record such cases in the provider's docstring) |
| `get_pos()` | Seconds while playing or paused, 0 when stopped |
| `seek(s)` | Works while playing and while paused. While stopped, providers may ignore it (unchanged from today; documented). Ignored for live streams (debug log) |
| `loop` | C4 |

## C8. Tests

Two files, so contract tests run on every CI job and only playback needs a
device.

### Contract tests (no audio device): `kivy/tests/test_audio_contracts.py` (S1)

Fake providers (subclasses of `Sound` whose `load()` raises, succeeds, or
reports later through `_do_error`/`_do_eos`) registered on a saved and
restored `SoundLoader._classes`. Never skipped. Covers:

- C1: `PROVIDER_CONFIGS['audio_output']` order, and that
  `core_register_libs()` registers in `kivy_options` order whatever the
  append order (patch `kivy_options` and the module list).
- C2: fallback order; one aggregated warning naming every candidate;
  `None` versus strict-mode raise; "no provider plays" warning; the
  `audio_output_provider=` preference (tried first, then fallback without
  retrying it; unknown and incompatible names; strict mode); a fake
  asynchronous provider that confirms before returning: an error or the
  2 s timeout raises and falls back; a URL owner returns a `Sound` and its
  later failure dispatches `on_error`, not a warning from `SoundLoader`; `on_source`
  after construction dispatches `on_error`. A provider whose `load()`
  schedules a Clock interval and then raises during construction: its
  `unload()` runs once, the interval is cancelled, the exception reaches
  `SoundLoader`, and the failed instance is collected (a `weakref` is dead
  after `gc.collect()`). A non-`SoundLoadError` exception falls back the
  same way.
- C3, C4: every row of the C4 table with a fake provider: events, their
  order, and `state`.
- C3, "Damaged data", with a fake provider and a patched clock: a natural
  end 0.05 s after `play()` with `length` 10 gives `on_error` (no
  `on_eos`, no `on_stop`, no loop restart with `loop = True`); the same
  end after `seek(9.95)` and `_mark_start()` gives `on_eos`, then
  `on_stop`; with `length` 0 it gives `on_eos`; `pitch` 2 halves the
  expected time; `pause()` then `resume()` re-marks from the current
  position.
- C6: each `file://` case from C6 under patched platforms; URL owner
  selection, including Windows `http` going to the first declaring
  provider and the preference overriding it; no fallback among URL
  providers; unknown scheme warning; `content://` goes to `android`
  (extend `TestContentUriRouting`).
- C9: callbacks posted after `unload()` are dropped; `unload()` twice is
  harmless; `unload()` during an asynchronous load drops the late result.
- Real providers, where no device is needed: each provider's `load()`
  raises `SoundLoadError` for a missing file (`sdl3` only if its mixer
  opens; S2 checks whether `SDL_AUDIO_DRIVER=dummy` makes it open on CI).
  Providers that don't raise it yet are in `_NOT_RAISING_YET` in the test
  file (`xfail(strict=True)`); each provider's step removes its entry.

### Behavior tests (audio device): `kivy/tests/test_audio_behavior.py` (S2)

- Fixtures in `kivy/tests/audio_fixtures/` (generated by
  `notes/audio-providers/tools/make_fixtures.py`, step M0): `short1.<ext>`
  (1.0 s, 440 Hz, 48 kHz mono), `notaudio.<ext>` (random bytes from the
  first byte) and `damaged.<ext>` (a valid header, then random bytes), for
  `wav flac mp3 ogg opus aiff m4a aac caf`. `wma` is added on Windows if a
  generator is at hand.
- Parametrized over `SoundLoader._classes` and the fixtures each provider
  claims. Each test constructs the provider class directly
  (`cls(source=path)`), so a failing provider can't fall back to another.
  `ffpyplayer` is included wherever it's installed (CI installs it through
  the `full` extra on Linux with Python below 3.14). Until M2 it's one
  `_KNOWN_CRASHES` entry (below): master's provider segfaults the test
  process after a few dozen tests (S2).
- Skipped per provider when `KIVY_TEST_AUDIO=0` or when the provider can't
  play: detected once per provider by playing each `short1` it claims
  until one advances `get_pos()` within 1 s; if none does, every test of
  that provider is skipped with the reasons. A provider that plays some
  formats and not others isn't skipped; the tests report those formats.
  CI must still run the contract tests above; S2 checks the skip count on
  each CI job so a whole provider doesn't silently disappear.
- Tests. Start and end timing depend on the provider (C4), so the end
  may come up to 0.3 s before `length` after `play()` and up to 1 s after
  it (`EARLY_END`, `LATE_END`); no per-provider or CI-only tolerances. A
  provider or device that needs more than 1 s gets a `_KNOWN_FAILURES`
  entry saying so:
  1. Load returns a `Sound`; `length` is within 50 ms of 1.0 (`aac` within
     1.1 s, see C7).
  2. `play()`: `state == 'play'`, one `on_play`. Reaching the end: one
     `on_eos`, then one `on_stop`, `state == 'stop'`.
  3. `loop = True` for `LENGTH + LATE_END + 0.5` (2.5 s): no events per
     pass, `get_pos()` wraps;
     `stop()`: one `on_stop`, no `on_eos`.
  4. `pause()` once `get_pos()` passes 0.2 s (however long playback took
     to start): `state == 'pause'`, `get_pos()` stays within
     50 ms for 0.3 s; `resume()`: position advances; reaches the end
     with one `on_eos`.
  5. `seek(0.5)` while playing and while paused: `get_pos()` within 0.1 s,
     allowing up to 0.15 s (playing) or 0.3 s (paused) for providers that
     seek asynchronously.
  6. `volume` and `pitch` set before and during play: no error.
  7. `notaudio.<ext>`: `cls(source=...)` raises `SoundLoadError`, on every
     provider (C2: all confirm before returning for local files).
     - `AVAudioPlayer` accepts random bytes with a false MP3 frame sync
       (26 ms of noise, SP1): a permanent `_KNOWN_FAILURES` entry
       `('avplayer', '*', 'mp3', 'test_notaudio')`, with that reason.
  8. Setting `source` of a loaded, stopped sound to `notaudio.<ext>`: one
     `on_error`, `state == 'stop'`, no `on_stop`, and `play()` afterwards
     does nothing. (On a playing sound, `on_source` unloads first, which
     dispatches `on_stop` before `on_error`.)
  9. Restart (C4): at 0.5 s into play, `play()` again: one `on_stop`, then
     one `on_play`, and `get_pos()` below 0.2 s. The same from `'pause'`.
     `stop()` while stopped: no event.
  10. Lifecycle (C9): `unload()` while playing, then wait 1.5 s: exactly
      one `on_stop`, no other event, `state == 'stop'`. `unload()`
      immediately after construction, then wait 1.5 s: no event. Setting
      `source` to another fixture on a stopped sound: no event; on a
      playing sound: exactly one `on_stop`, then `state == 'stop'`. 50
      cycles of construct, `play()`, `unload()`: no exception, and no
      event after each `unload()`.
  11. `damaged.<ext>` (O4): construct; if `SoundLoadError`, pass. Otherwise
      `play()` and wait up to `length + 2` s (12 s if `length` is 0):
      `state == 'stop'` at the end (no hang) and exactly one terminal
      event, either `on_error` alone or `on_eos` then `on_stop`. For the
      files C3 lists under "Damaged data" cases 1 and 2 on that provider
      and platform, `on_error` is required (a table of
      `(provider, platform, ext)` in the test, from SP1 and W-SP1). Files
      played as noise (case 3) only need the single terminal event.
- Test functions (the `test` key below): 1 `test_load`; 2
  `test_play_to_end`; 3 `test_loop`; 4 `test_pause`; 5
  `test_seek_playing`, `test_seek_paused`; 6 `test_volume_pitch`; 7
  `test_notaudio`; 8 `test_source_notaudio`; 9 `test_restart`,
  `test_restart_from_pause`, `test_stop_when_stopped`; 10
  `test_unload_playing`, `test_unload_loaded`,
  `test_source_change_stopped`, `test_source_change_playing`,
  `test_unload_cycles`; 11 `test_damaged`; 12 `test_random_operations`
  (200 random playback commands 0-20 ms apart, then events pair up and a
  final `play()` reaches the end with `on_play`, `on_eos`, `on_stop`).
  Test ids are `<test>[<provider>-<ext>]`.
- Streams (M6): a provider whose `schemes()` contains `http` also runs
  every test with ext `http-mp3`: the MP3 fixtures served over HTTP (with
  range requests) by the test process on 127.0.0.1. The harness waits for
  `length` or an event after `load()`, test 7 expects `on_error` instead of
  `SoundLoadError` (C2), and the source-change tests use the same URL with
  a query string.
- Known failures: `_KNOWN_FAILURES` at the top of the file is a set of
  `(provider, platform, ext, test)` tuples, where `platform`, `ext` and
  `test` may be `'*'`; for example `('gstplayer', 'win', '*',
  'test_loop')`. A match is marked `xfail(strict=True)`, so a fix that
  makes it pass fails the run until the entry is removed. Each provider PR
  removes its own entries. `_KNOWN_CRASHES`, in the same format, lists
  cases that crash the process; they're marked `xfail(run=False)`
  (reported, never run), so remove an entry by running the case by hand
  with the fix. These two sets are the only lines both machines edit;
  rebase conflicts there are expected and trivial.
- The suite uses the `kivy_clock` fixture (`kivy/tests/fixtures.py`) and
  polls with a deadline rather than fixed sleeps. On macOS and iOS each
  poll also runs the main CFRunLoop briefly, since AVFoundation delivers
  delegate callbacks there and a test has no window to run it.

## C9. Lifecycle and native cleanup

- `unload()` (also called by `on_source` before loading a new source; a
  provider holding native objects also releases them from `__dealloc__` or
  `__del__`, without dispatching events) does, in order:
  1. If `state` is `'play'` or `'pause'`, stops natively and calls
     `Sound.stop()` (one `on_stop`).
  2. Cancels every Clock event the provider scheduled (polls, deferred
     callbacks).
  3. Detaches native callbacks: listeners, delegates, notification
     observers, stopped-callbacks.
  4. Releases native objects (players, engines, pipelines, tracks), on the
     thread the framework requires.
  5. Increments `self._generation`.
- After `unload()`, no event is dispatched for the old source, whatever
  arrives late from a native thread. Base helper (S1):
  `self._post(callback, *args)` schedules `callback` on Kivy's thread and
  drops it if `_generation` changed in between. Providers deliver every
  native callback through it.
- `unload()` is idempotent, and safe during an asynchronous load (the
  late "ready" or "error" is dropped). It's also safe on a half-built
  object (C2 calls it when `load()` fails during construction): set every
  attribute it touches before `super().__init__()`, as every provider on
  master does.
- No Clock interval runs while a sound is idle (stopped or paused, not
  loading): a scheduled Kivy Clock event holds a strong reference to its
  callback, so a `Sound` dropped without `unload()` would never be
  collected (SP2; `gstplayer`'s 1/30 s tick on master). Poll only while
  playing or loading, or schedule a function that holds a weak reference
  to `self`.
- Repeated construct/`unload()` must not grow native resources: the
  provider's step checks a count it can observe (open tracks, live
  players, pipeline objects) after 50 cycles.
- Users see this change: `migration.rst` documents the C4 and C9 rules and
  the differences from each 2.3.1 provider (S1 step 4). On master today,
  `unload()` differs per provider: `sdl3` and `avplayer` stop first and
  dispatch `on_stop` even when already stopped; `android` and `gstplayer`
  release without `on_stop` and leave `state` unchanged; `ffpyplayer`
  sets `state` to `'stop'` silently and leaves its player running until
  garbage collection.

## `ffpyplayer`: held to the contracts if it's kept

Whether to keep `ffpyplayer` is undecided (the hope is it becomes
obsolete; #9546 removes it). If it's kept, it's updated to meet C2-C9 like
every other provider: step M2 (Mac), checked by W4d (Windows machine). If
it's removed, #9546 applies and M2 and W4d are dropped. Either way it's
last in the order (C1), and nothing else waits on the decision.

Until M2 lands (or if the decision is still open when S1 merges), S1 makes
two interim changes so the new base class doesn't make it misbehave, and
M2 replaces both:

- `pause()` and `resume()`: log once at warning level and leave `state`
  unchanged. Without this, the base methods would report `'pause'` while
  the audio keeps playing. S1 does this in the base for every provider
  that doesn't override `pause()` (C5), so `ffpyplayer` needs no override.
- `stop()` no longer sets `state` before `super().stop()`; with the base
  rule (silent when already `'stop'`) it would never dispatch `on_stop`.
- `schemes()` returns `('http', 'https', 'rtsp')`, so URLs it plays today
  can still reach it when the app selects it (C6 routes URLs by owner, not
  extension).

Two contract items may need changes in the ffpyplayer library itself, not
only in Kivy's provider (M2 says how to proceed if they don't come):

- `pitch` (C7): `MediaPlayer` has no runtime rate control; an audio filter
  (`af`, for example `atempo`) can only be set when the player opens.
- Gapless `loop` (C4): ffplay's `loop` option is also read only when the
  player opens.

ffpyplayer installs on Python up to 3.14 (4.5.4: macOS, Windows, Linux
x86_64 and aarch64; no iOS or Android). Python 3.15 needs more work in
ffpyplayer; where it doesn't install, it's simply absent.

## Open questions

Decide these before the PR named next to each merges.

- **O1. Android order. Decided (2026-11-25): `sdl3` first** (C1). The
  first decision (2026-11-24, `android` first) assumed `android` was first
  on Android in Kivy 2.x and on master. It wasn't: in 2.x it was never
  loaded by default, and on master `sdl3` is ahead of it. The comparison
  that settled it is `MOBILE-AUDIO.md`.
- **O2. AIFF through SDL3. Decided (2026-11-24): the rule below; W1
  supplies the measurement.** SDL3_mixer 3.2.0's AIFF decoder reported no
  duration in the rubicon spike. The Apple builds don't include it; the
  Linux build does. W1 checks `length` for `short1.aiff` on each platform.
  If `length` is wrong, don't map `AIFF` in `sdl3` (the secondary plays
  it), and note the upstream bug in the M1 PR.
- **O4. Files with a valid header and damaged data. Decided 2026-11-30
  (SP1, W-SP1, all six platforms):** `notaudio` fails at load and falls
  back everywhere (`avplayer` `.mp3` excepted). `damaged` files are
  handled after load: `on_error` when `play()` fails natively or playback
  ends at once (C3, "Damaged data", measured by wall time in the base
  `_do_eos()`), a normal end when the framework plays them as noise.
  Load-time checks only where they're free: `sdl3` raises on a frame
  count of 0, `android` on an unknown duration (C2). No `predecode=True`:
  it would only move the dr_flac case to load time, and keeps whole
  decoded files in memory. C8 test 11 is defined.
- **O3. `AVAudioPlayer.play()` off the main thread. Decided 2026-11-30
  (SP3):** ship it. `prepareToPlay`, `play`, `pause` and `resume` run on
  one serial `NSOperationQueue`; Kivy's thread blocks about 0.3 ms instead
  of 11-86 ms, start latency is unchanged, and 1,000 random operations ran
  without a crash or stale delegate callback on macOS and the iPhone.
  Commands are coalesced (one desired state and at most one queued block
  per player) and `state` and the pending seek position are kept on the
  Kivy side (S3 step 5).
