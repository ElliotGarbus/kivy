# Audio plan: Windows machine (Windows, Linux, Raspberry Pi, Android)

Executed on the Windows machine by a Cursor agent, with the user steering.
Covers the `mediafoundation` (new), `gstplayer` and `android` providers, and
checks the shared `sdl3` work on Windows, Linux, the Pi and Android. The Mac
does the shared Python and `sdl3` changes and the Apple provider
(`PLAN-MAC.md`). Read `CONTRACTS.md` before any step; it fixes the API both
machines implement, so this plan doesn't wait for the Mac's PRs to merge.

## Rules

- Every PR branch starts from `upstream/master`, is pushed to `origin` (the
  fork, `ElliotGarbus/kivy`) and opened against `kivy/kivy`. Notes never go
  into an upstream PR; they live on `audio-provider-notes`.
- Code that needs the shared base class (`SoundLoadError`, `_do_eos`,
  `_do_error`, `pause`/`resume`, `schemes()`) is tested by merging
  `origin/audio-sound-contracts` (Mac step S1) into a local test branch.
  The PR branch itself stays on `upstream/master` and is rebased once S1
  merges. Don't open a provider PR for review before S1 merges; open it as
  a draft.
- Don't edit the shared files the Mac owns (`kivy/core/audio_output/__init__.py`,
  `audio_sdl3.pyx`, `test_audio_contracts.py`, `PROVIDER_CONFIGS` in
  `kivy/core/__init__.py`) except to register a new provider (W3's two
  edits) or remove your provider's `_KNOWN_FAILURES` entries
  (`test_audio_behavior.py`). If a shared change is needed, describe it in
  `README.md` under "Hand-offs" for the Mac.
- No AI attribution in commits, PR titles, descriptions or comments.
- When a step finishes, update its row in `README.md` ("Status") on
  `audio-provider-notes`, then `git pull --rebase` and push. Edit only rows
  this machine owns.

## Environment

The same machines and setups as the video provider work. Their notes are on
the `video-provider-notes` branch, `notes/video-providers/`:

- **Windows 11**: Kivy built from source in a worktree (as for #9525 and
  #9546). GStreamer from the official 1.28.9 wheels (`kivy[gstreamer]`;
  `gstreamer-pack/README.md`).
- **Linux**: WSL2 Ubuntu 26.04 with WSLg (audio through WSLg's PulseAudio),
  distro GStreamer (`GSTREAMER-CORE-SPIKES.md`). The XPS 9320 Linux laptop
  for anything WSL can't show.
- **Raspberry Pi 5**: Pi OS Trixie, labwc, reached over SSH
  (`GSTREAMER-SPIKE.md`). Use the HDMI or headphone output and check by
  ear where a step says so.
- **Android**: kivyforge from Git Bash, `adb` at
  `/c/Android/Sdk/platform-tools/adb.exe`, the Pixel 8a (and the device
  `56051JEKB16396` used in `stream-check`). The check-app pattern is
  `android-provider-check/`: `pyproject.toml`, `make_wheels.py` (overlays
  a branch's Python files on the published Kivy 3 Android wheels) and
  `run_check.sh`. `make_wheels.py` is only valid for branches that change
  no compiled code; for `.pyx` changes, build real wheels with kivyforge's
  `docs/guides/guides/cross-platform/kivy-dev-build.md`, as the Media3
  video plan did.
- Fixtures and the probe come from the Mac (step M0):
  `notes/audio-providers/fixtures/` and `tools/format_probe.py`. Pull
  `audio-provider-notes` first.

## Order

| Step | What | Branch | Needs | Unblocks |
|---|---|---|---|---|
| W1 | What SDL3 plays on each platform; O2 measurement | `audio-provider-notes` (results only) | M0 | M1 merge |
| W-SP1 | Spike: when each provider notices a bad file (Windows, Linux, Pi, Android) | `audio-provider-notes` (results only) | M0 | S1, S2 |
| W2 | Check the Mac's phase 1 branch on 4 platforms | none (results only) | M1 pushed | M1 merge |
| SP5 | Spike: Media Foundation audio-only engine | scratch only | nothing | W3 |
| W3 | Phase 3: `mediafoundation` audio provider | `audio-mediafoundation` | SP5, S1 (local merge) | W6 |
| SP6 | Spike: GStreamer gapless loop | scratch only | nothing | W4a |
| W4a | `gstplayer` meets the contracts | `audio-gstplayer-contract` | SP6, S1 (local merge), S2 | W6 |
| W4b | `android` (`MediaPlayer`) meets the contracts | `audio-android-contract` | S1 (local merge), S2 | W5 |
| W4c | Check the Mac's `sdl3` contract branch on 4 platforms | none (results only) | S4 pushed | S4 merge |
| W4d | Check the Mac's `ffpyplayer` contract branch on Windows, WSL2, the Pi (only if ffpyplayer is kept) | none (results only) | M2 pushed | M2 merge |
| SP7 | Spike: Media3 load wait across threads | scratch only | nothing | W5 |
| W5 | Phase 5: Media3 in the `android` provider | `audio-android-media3` | SP7, W4b | W6 |
| W6 | Phase 6: streaming through `mediafoundation`, `gstplayer`, `android` | one branch per provider | W3, W4a, W5 | none |

SP5, SP6 and SP7 can start right away. W1 and W-SP1 start as soon as M0 is
pushed; run them together, they use the same probe and fixtures. W3 starts
after SP5, against `CONTRACTS.md`; it needs S1 only to run.

## Spikes

A spike answers one question with throwaway code, inside a time box, and
writes its answer to `results/spikes/<name>.md`: the question, what was
run, the numbers, the answer, and what it changes in `CONTRACTS.md` or a
plan step. A contract change goes to `README.md` ("Hand-offs") for the
Mac, which owns `CONTRACTS.md`, before the dependent step starts. Spike
code lives under `notes/audio-providers/spikes/<name>/` if worth keeping.

### W-SP1. When does a provider notice a bad file? (Windows half of SP1)

Time box: one day, run with W1. Needs M0's fixtures (`notaudio.<ext>`:
random bytes; `damaged.<ext>`: a valid header, then random bytes).

C2 assumes `load()` raises for a file that can't be played, but `sdl3`
decodes during playback (`predecode=False`) and other frameworks may only
read the header when opening (O4).

1. With `format_probe.py`, for each extension and each provider that
   claims it, record: does `load()` fail; if not, what `length` says and
   what `play()` does (error, early stop, noise, silence for the full
   length). Providers: `sdl3` on Windows, WSL2, the Pi and Android;
   `gstplayer` on Windows and WSL2; `android` (`MediaPlayer`) on Android.
2. `gstplayer` returns before GStreamer opens the file today: record when
   the error arrives (milliseconds after `load()`) for both kinds.
3. Write `results/spikes/W-SP1.md` and add a hand-off for the Mac, which
   combines it with SP1 to settle O4.

### SP5. Media Foundation audio-only engine

Time box: two days. Answers what W3's design assumes.

In a scratch C++ console program (then a minimal Cython wrapper inside a
Kivy app, so SDL's window and COM setup are present):

1. Create `IMFMediaEngine` with `MF_MEDIA_ENGINE_AUDIOONLY`, no DXGI
   manager, no window. Does it play `short1.m4a`, `.aac`, `.wma`, `.mp3`?
2. COM: SDL may initialize COM on Kivy's thread before the provider does.
   Check `CoInitializeEx` results (`S_OK`, `S_FALSE`,
   `RPC_E_CHANGED_MODE`) inside a running Kivy app, and that the video
   provider's approach (around line 161 of
   `video_mediafoundation_implem.cpp`) works for audio as is.
3. Time from `SetSource` to `MF_MEDIA_ENGINE_EVENT_LOADEDMETADATA` for
   local files (cold and warm), and to `..._ERROR` for `notaudio.m4a` and a
   missing file. Is C2's 2 s timeout right?
4. `SetLoop(TRUE)`: the gap at the wrap with `tone10.wav` and
   `tone10.m4a` (record the output with a loopback capture, or by ear).
5. `SetPlaybackRate(1.5)`: does pitch stay the same?
6. No audio device (disable the output device in Sound settings, as on CI):
   does engine creation fail, or `Play`? What error?
7. Answer each question in `results/spikes/SP5.md`, and adjust W3's design
   (and C2's timeout via a hand-off) if needed.

### SP6. GStreamer gapless loop

Time box: two days.

1. In `kivy/lib/gstplayer/_gstplayer.pyx` (scratch branch), try both:
   a segment seek (`GST_SEEK_FLAG_SEGMENT`, then a non-flushing segment
   seek back to 0 on `SEGMENT_DONE`), and re-setting the URI on playbin3's
   `about-to-finish` signal.
2. For each: the new C or Cython needed (signal handlers run on a
   GStreamer thread; the core polls messages from the Clock today), and
   the gap at the wrap with `tone10.wav` and `tone10.ogg` on Windows, WSL2
   and the Pi. Target: under 10 ms.
3. Also check a rate seek for `pitch` (C7): does it change pitch with
   speed, and does it survive the loop?
4. Answer in `results/spikes/SP6.md`: the method W4a uses.

### SP7. Media3 load wait across threads

Time box: one day, in the Android check app with Media3 added.

C2 has the `android` provider's Media3 backend wait in `load()`, on Kivy's
thread, until the player (on the UI thread) reports `STATE_READY` or an
error, so it matches the `MediaPlayer` backend (`length` known, bad file
gives `None`).

1. Build an ExoPlayer for a local file on the UI thread
   (`run_on_ui_thread`), with a `Player.Listener` that sets a
   `threading.Event`; wait on it from Kivy's thread with a 2 s timeout.
   Confirm no deadlock (the pyjnius callback needs the GIL while Kivy's
   thread waits) and measure the time to `STATE_READY` (cold and warm)
   and to the error for `notaudio.mp3` and a missing file.
2. Audio-only playback with no `Surface`: no warnings or errors.
3. Load 20 sounds in a row (a game loading its effects at startup): total
   time, and whether players must be released before more are created.
4. Answer in `results/spikes/SP7.md`; adjust W5 (and C2's timeout via a
   hand-off) if needed.

---

## W1. What SDL3 plays on each platform

No Kivy changes; results go to `notes/audio-providers/results/`.

1. Run `tools/format_probe.py` with Kivy `upstream/master` on:
   - Windows 11 (source build), with and without the GStreamer wheels
     installed;
   - WSL2 Ubuntu 26.04 (source build, or the manylinux wheel from the
     latest `manylinux_wheels.yml` run);
   - the Pi 5 (source build, or the `rpi_wheels.yml` artifact);
   - Android: create `notes/audio-providers/android-check/` from
     `android-provider-check/` (package `org.kivyforge.audiocheck`; no
     Media3 dependency yet). `main.py` calls `run_probe()` on the bundled
     fixtures and logs `APROBE` lines; `run_check.sh` pulls them from
     logcat. Use the published dev wheels (master has no audio changes
     since).
2. Save each run as `results/<platform>-w1/probe.json` and write
   `results/W1.md`: per platform, the SDL3 decoder names, which fixtures
   SDL3 opens and plays to the end, `length` for each (O2: is
   `short1.aiff`'s length right?), and which provider plays each format by
   default.
3. Optional: if a small public-domain tracker file (`.mod` or `.xm`) is at
   hand, add it to the fixtures and probe it on Linux (the `XMP` decoder).
4. Add a "Hand-offs" entry in `README.md` for the Mac: the decoder sets
   and the O2 result (AIFF `length` per platform).

## W2. Check phase 1 (`audio-sdl3-first`) on 4 platforms

When the Mac pushes `origin/audio-sdl3-first`:

1. Build it on Windows, WSL2 and the Pi; run `format_probe.py` and the
   existing audio tests (`kivy/tests/test_audio*.py`).
2. Android: the branch changes `audio_sdl3.pyx`, so build real wheels
   (kivy-dev-build guide) and run the check app.
3. Expected on Windows, Linux and the Pi: wav/flac/mp3/ogg (and opus,
   tracker and game-music formats where W1 found the decoders) go to
   `SoundSDL3`, also with GStreamer installed (on master `gstplayer` took
   them, because `PROVIDER_CONFIGS` listed it first); m4a/aac go to
   `gstplayer` (on Windows only with GStreamer; nothing without it until
   W3). The log line `Audio_output: Providers:` lists `audio_sdl3` first.
   Expected on Android (C1, O1: `sdl3` first, as on master): wav, mp3, ogg,
   flac and whatever else the build's decoders cover go to `SoundSDL3`;
   m4a, aac, 3gp, MIDI and `content://` go to `SoundAndroidPlayer`.
   `opus`: `SoundAndroidPlayer` claims it on API 21+ (Android 5) since
   #9565 (merged 2026-11-30); it goes to `SoundSDL3` if W1 found an Opus
   decoder in the Android build, otherwise to `SoundAndroidPlayer`.
   Record which.
   AIFF (M1): `SoundSDL3` claims `aiff`/`aif` only when `MIX_Version()`
   is 3.2.2 or newer. Linux and the Pi build 3.2.4 (`aiff` to `sdl3`, with
   `length` 1.0); Windows on `kivy_deps.sdl3` 0.1.0 has 3.2.0, so `aiff`
   goes to `gstplayer` or nothing until Windows gets a 3.2.4 mixer (step
   5). Linux and the
   Pi: the decoder list shows `DRFLAC` and no `FLAC`, and `short1.flac`
   plays its last 85 ms.
4. Save to `results/<platform>-w2/` and report in `README.md`.
5. Official SDL3_mixer 3.2.4 on Windows (decided 2026-11-30, replaces
   the kivy-deps PR; the maintainer is considering supplying SDL3 from
   the official release binaries instead of `kivy_deps.sdl3`). The
   official `SDL3_mixer-3.2.4-win32-x64.zip` is already what M1 wants:
   3.2.4 (AIFF `length` right) with dr_flac and no libFLAC. Its
   `SDL3_mixer.dll` has WAV, STBVORBIS, DRFLAC, DRMP3, AIFF, AU, VOC,
   TIMIDITY; OPUS, WAVPACK, XMP and GME load from `optional/`
   (`libopus-0.dll`, `libopusfile-0.dll`, `libogg-0.dll`,
   `libwavpack-1.dll`, `libxmp.dll`, `libgme.dll`). Check on Windows:
   - Put `SDL3_mixer.dll` and the `optional/` DLLs where Kivy loads SDL3
     from (in place of `kivy_deps.sdl3` 0.1.0's mixer; keep a copy of
     the old one), against the official `SDL3-3.4.x` DLL if the mixer
     needs a newer SDL3.
   - Rerun W1: decoder list (do the optional decoders appear when their
     DLLs are present, and disappear when they aren't?), `short1.aiff`
     `length` 1.0 and `aiff` routed to `sdl3`, `short1.flac` plays its
     last 85 ms, `short1.mp3` `length` (dr_mp3: 1.032 instead of
     mpg123's 1.0), ogg through stb_vorbis, opus and a tracker file if
     at hand. Save to `results/win-w2-official/`.
   - Report in `README.md`, including which optional DLLs a wheel must
     ship to keep opus, wv, tracker and game-music formats. How the
     wheel gets them is part of the maintainer's SDL3 packaging change,
     not of this plan.

## W3. Phase 3: `mediafoundation` audio provider

Branch `audio-mediafoundation`. Plays what SDL3 can't on Windows (m4a, aac,
wma, mp4 audio) with no extra package, through `IMFMediaEngine` in
audio-only mode.

Design:

- **Files**: `kivy/core/audio_output/audio_mediafoundation.pyx`, plus
  `audio_mediafoundation_implem.h` and `audio_mediafoundation_implem.cpp`
  compiled as a separate translation unit, for the same reason the video
  provider does it (Windows COM headers' macros corrupt Cython output;
  see the header comment in `kivy/core/video/video_mediafoundation_implem.h`).
- **Build**: in `setup.py`, under `if c_options['use_mediafoundation']:`,
  add `sources['core/audio_output/audio_mediafoundation.pyx']` with
  `libraries: ['mfplat', 'mf', 'mfuuid', 'ole32', 'oleaut32']` and the
  two implem files in `depends` (the `.cpp` must keep its extension; see
  the comment there). No D3D11, DXGI or GL.
- **Reuse, don't refactor video**: copy from
  `video_mediafoundation_implem.cpp` the COM/`MFStartup` setup (around
  line 161), the `EngineNotify` callback (line 186) and the
  `IMFSourceResolver` extension (lines 244-370, so any installed MF source
  opens, not only the web formats). Create the engine with
  `MF_MEDIA_ENGINE_AUDIOONLY` and without `MF_MEDIA_ENGINE_DXGI_MANAGER`
  or `MF_MEDIA_ENGINE_VIDEO_OUTPUT_FORMAT`. Leave the video files
  untouched; factoring shared code into one place can be a follow-up.
- **C++ class** `AudioPlayer(const char *url)`: `load()`, `play()`,
  `pause()`, `stop()` (pause and `SetCurrentTime(0)`), `seek(double)`,
  `position()`, `duration()`, `setVolume(double)`, `setLoop(bool)`
  (`IMFMediaEngine::SetLoop`), `setRate(double)` (`SetPlaybackRate`),
  `isEOS()`, `hasError()`, `lastError()`,
  `waitReady(int timeout_ms)` that blocks until
  `MF_MEDIA_ENGINE_EVENT_LOADEDMETADATA` or `..._ERROR` (an event set by
  `EngineNotify`, which runs on an MF thread, so waiting on Kivy's thread
  can't deadlock), and `shutdown()`.
- **Native cleanup** (C9): `shutdown()` sets a `closed` flag under the
  same lock `EngineNotify` takes, signals the `waitReady` event (so a wait
  in progress returns as an error), calls `IMFMediaEngine::Shutdown()`,
  then releases the engine, the notify object and the source resolver
  extension. `EngineNotify::EventNotify` checks `closed` first and does
  nothing once it's set. The destructor calls `shutdown()` if it wasn't
  called; `shutdown()` twice is harmless. `MFShutdown` follows the video
  provider's reference counting (don't shut MF down while a video or
  another sound holds it).
- **Python provider** `SoundMediaFoundation(Sound)`, `_provider_name =
  'mediafoundation'`:
  - `extensions()`: `m4a, mp4, aac, adts, wma, 3gp, 3g2, mp3, wav, flac`
    (SDL3 takes the formats it claims first; the rest are here so
    `audio_output_provider='mediafoundation'` and fallback work).
  - `load()`: create the player. For a local file, `waitReady(2000)`;
    on error or timeout, `shutdown()` the player and raise
    `SoundLoadError` with `lastError()` (C2: required, `gstplayer` is
    behind it). For a URL (W6), `mediafoundation` is the owner and
    returns at once; errors arrive through `_do_error()`.
  - Poll `isEOS()`/`hasError()` from a Clock event while playing, as
    `video_mediafoundation.pyx` does (`_update`, around line 369): EOS
    with `loop` off calls `_do_eos()`; an error calls `_do_error()`.
    `damaged.flac`/`.m4a` end 6 ms after `Play()` (W-SP1); the base
    `_do_eos()` turns that into `on_error` (C3, "Damaged data"), as long
    as `seek()` calls `self._mark_start()`.
  - `play()` (C4): when playing or paused, `self.stop()` first; always
    `seek(0)` before `Play()`, since `IMFMediaEngine::Play` continues from
    the current position.
  - `pause()`/`resume()` (C5), `get_pos()`, `length`, `on_volume`,
    `on_pitch` (`setRate`; document whether pitch is kept, per SP5, C7),
    `loop` through `setLoop` (document the gap SP5 measured).
  - `unload()` (C9): unschedule the Clock poll, call `shutdown()`, drop
    the C++ object, then `super()`. `__dealloc__` does the same without
    events.
- **Register**: two edits, the only shared-file edits W3 makes:
  - `kivy/core/__init__.py`: insert `('mediafoundation',
    'audio_mediafoundation')` after `avplayer`, so the list is exactly
    `sdl3, avplayer, mediafoundation, android, gstplayer, ffpyplayer`
    (C1). This list
    is what sets the order.
  - `kivy/core/audio_output/__init__.py`: make the module importable on
    Windows only, with `kivy.utils.platform == 'win'` (the file already
    imports `platform` from `kivy.utils`; `'win32'` is `sys.platform` and
    never matches):
    ```python
    elif platform == 'win':
        audio_libs += [('mediafoundation', 'audio_mediafoundation')]
    ```
    Where the line sits among the appends doesn't change the order; put it
    after the `avplayer` branch to match `PROVIDER_CONFIGS`.
- **Docs**: module docstring (formats, pitch behavior, loop gap),
  `environment.rst` `KIVY_AUDIO_OUTPUT` values, `migration.rst` Audio
  section ("m4a and aac play on Windows without GStreamer").

Verify:

- Unit tests that don't need a device: extension list; the
  `PROVIDER_CONFIGS` list; the import condition (patch
  `kivy.utils.platform` to `'win'` and to `'linux'` and reload
  `kivy.core.audio_output`); `load()` raising for a missing file.
- Lifecycle: 50 cycles of load, play, `unload()`; and (after W6)
  `unload()` right after loading an `http` URL, before the engine reports
  ready: no crash, no event after `unload()`, and the process's handle
  count (`psutil.Process().num_handles()`) back near its starting value.
- `format_probe.py` on Windows without GStreamer: m4a/aac/wma go to
  `SoundMediaFoundation` and play to the end; `notaudio.m4a` falls back
  (with GStreamer installed, to `gstplayer`, which also rejects it at load
  after W4a; without it, `None` and the aggregated warning).
- The shared suite (`test_audio_behavior.py`) passes for
  `mediafoundation` with a local merge of S1 and S2.
- Windows CI (`test_windows_python.yml`) builds the module; tests skip
  without an audio device.

PR title: "Audio: Media Foundation provider (Windows)".

## W4a. `gstplayer` meets the contracts

Branch `audio-gstplayer-contract`. `kivy/core/audio_output/audio_gstplayer.py`
was rewritten on the runtime-loaded core in #9540; this finishes the
contract.

1. **Load failure** (C2, decided 2026-11-30): for a local file, `load()`
   confirms before returning. It waits for preroll (`async-done`) or a
   bus error, with a 2 s timeout, and raises `SoundLoadError` with the
   GStreamer error text on error or timeout, after tearing the pipeline
   down. W-SP1 measured every bad file except `damaged.wav` erroring
   within 186 ms, and preroll at 90-105 ms on Windows, 42-49 ms on the Pi
   and 20-30 ms on WSL2. This also removes master's stuck-`'play'` bug
   (W-SP1: an error seen before `play()` left `state` at `'play'` with no
   player). Runtime: missing (`init_status()[0] == 'error'`) raises at
   once; still initializing (`init_start()` running) is waited for first,
   and the 2 s starts once it's ready. Measure a cold init on Windows
   (first run, registry scan) and bound that wait (for example 10 s,
   raising with "GStreamer didn't finish initializing"). Errors after
   preroll, and every URL error (W6), go through `_do_error()` instead of
   `_fail()`'s log-only path.
2. **End of stream**: EOS with `loop` off calls `_do_eos()`.
3. **Gapless loop**: today EOS seeks back to 0, which leaves a gap. Use
   the method SP6 chose; add the needed message type to `pop_messages()`
   if missing. Confirm the gap with `tone10.wav` on Windows, WSL2 and the
   Pi; target under 10 ms.
4. **Pause** (C5): `set_state(STATE_PAUSED)` without the seek `stop()` does.
5. **`pitch`** (C7): a rate seek, as SP6 found; document whether pitch
   changes with speed.
6. **Restart** (C4): `play()` while playing or paused calls `self.stop()`
   and seeks to 0 before `PLAYING`.
7. **Load-failure tests** (C8 tests 7 and 11): `notaudio.<ext>` and
   `damaged.<ext>` (except wav) raise `SoundLoadError` from
   `cls(source=...)`; `length` is set when `load()` returns for every
   `short1` file. Record the `load()` time for `short1.*` on each
   platform in the PR.
8. **Lifecycle** (C9): `unload()` unschedules `_poll`, sets the pipeline to
   `NULL` and releases it, discards messages still queued for it, then
   calls `super()`. Messages delivered after that go through
   `self._post()` and are dropped. The runtime's background init
   (`init_start()`) may finish after `unload()`: `_build()` checks the
   generation before creating a pipeline. 50 cycles: the count of live
   pipelines (from the core, or `GST_DEBUG=GST_TRACER:7` with the
   `leaks` tracer) returns to zero.
   Also (SP2): on master, `load()` schedules a 1/30 s interval
   (`self._tick`, calling `_update`) that only `unload()` cancels, and a
   scheduled Kivy Clock event holds a strong reference to its callback.
   So a `SoundGstplayer` dropped without `unload()` is never collected and
   its pipeline keeps running. Run the interval only while loading or
   playing (C9), or schedule a function that holds a weak reference to
   `self` and tears down the pipeline from `__del__`. Test: construct,
   drop the reference, `gc.collect()`, a few `Clock.tick()`s: the `weakref`
   is dead and the live-pipeline count is back to zero.
9. Remove `gstplayer` from `_KNOWN_FAILURES`; run the shared suite on
   Windows (with GStreamer), WSL2 and the Pi.

PR title: "GStreamer audio: gapless loops, pause, on_eos and on_error".

## W4b. `android` (`MediaPlayer`) meets the contracts

Branch `audio-android-contract`. Python only, so `make_wheels.py` overlays
work for device checks.

`android` is last on Android (C1), so a `SoundLoadError` from it ends in
`None` and the aggregated warning; nothing falls back further.

1. `load()`: wrap `prepare()`'s `JavaException` (and the `content://`
   context error) in `SoundLoadError`; release the `MediaPlayer` created
   before the failure. Also raise when `getDuration()` is unknown (-1)
   after `prepare()` for a local file (`damaged.opus`, C2); check first
   that no good fixture gives -1. `length` is never negative (C7).
   `seek()` calls `self._mark_start()`, so the base `_do_eos()` turns
   W-SP1's "ends at once" files (aac, flac, m4a, ogg) into `on_error`
   (C3, "Damaged data").
2. `pause()`/`resume()`: `MediaPlayer.pause()`/`start()`.
3. `play()` and `stop()` (C4). Today `play()` calls `start()`, which
   continues from the current position, and `stop()` never calls
   `super().stop()`, so `on_stop` never fires and `state` stays `'play'`.
   - `play()`: when `state` is `'play'` or `'pause'`, `self.stop()` first;
     then `seekTo(0)`, `start()`, `super().play()`.
   - `stop()`: `MediaPlayer.stop()`, `prepare()` (as today, so the player
     can start again), then `super().stop()`.
4. End of sound: the existing `OnCompletionListener` calls `_do_eos()`
   when not looping, through `self._post()` (the listener runs on a Java
   thread). Exactly one terminal event per end: master dispatches
   `on_stop` three times for `damaged.ogg` and twice for `damaged.opus`
   (W-SP1); ignore completions and errors once `state` is `'stop'`.
5. Loop: `setLooping(True)` instead of restarting on completion; measure
   the gap at the loop point (loopback or `AudioRecord`, as SP6 did for
   GStreamer) for wav, mp3, m4a and ogg. The result decides which sources
   W5 sends to Media3. Also record what a `damaged.*` file that ends at
   once does with `loop` on: `setLooping` gives no completion per pass,
   so the base damaged-data rule can't see it (C3).
6. Errors after load: an `OnErrorListener` calls `_do_error()` through
   `self._post()`, with `what`/`extra` decoded to text.
7. `pitch`: `PlaybackParams().setSpeed()` on API 23+ (keeps pitch);
   document.
8. Lifecycle (C9): `unload()` removes the listeners
   (`setOnCompletionListener(None)`, `setOnErrorListener(None)`), calls
   `release()`, drops the Python listener objects, then calls `super()`.
   50 cycles: no `MediaPlayer` errors in logcat, and the listener objects
   are collected (`weakref` dead after `gc.collect()`).
9. Run the shared suite in the Android check app (a "behavior" scenario
   running the suite's checks in-app), and the probe.

PR title: "Android audio: pause, gapless loops, on_eos and on_error".

## W4d. Check the `ffpyplayer` contract branch (only if ffpyplayer is kept)

When the Mac pushes `origin/audio-ffpyplayer-contract` (M2): with
`ffpyplayer==4.5.4` installed, run the shared suite for `ffpyplayer` and
the probe on Windows, WSL2 and the Pi (Python only; no rebuild needed
beyond the S1 merge). Check by ear on the Pi that `loop`, `seek` and
`pitch` work, and record the loop gap and the gap when `pitch` changes.
Report in `README.md`.

## W4c. Check the `sdl3` contract branch on 4 platforms

When the Mac pushes `origin/audio-sdl3-contract` (S4): build it on Windows,
WSL2 and the Pi, run the shared suite for `sdl3`; on Android build real
wheels (it's a `.pyx` change) and run the behavior scenario. Report in
`README.md`.

## W5. Phase 5: Media3 in the `android` provider

Branch `audio-android-media3`, after W4b.

Design:

- One provider, `android`, two backends in `audio_android.py`:
  `_Media3Backend` and `_MediaPlayerBackend` (today's code). `load()` uses
  Media3 when its classes resolve (cache the probe, like
  `_get_media3()` in `kivy/core/video/video_android.py`) and the extension
  isn't a MIDI or ringtone format (`mid xmf mxmf rtttl rtx ota imy`), and
  `MediaPlayer` otherwise. No app needs a new dependency to keep today's
  audio; MIDI keeps working.
- **Open: which sources go to Media3 (decide after W4b step 5).** SP7
  measured, on a Pixel 8a: a Media3 load takes about 0.2 s (`MediaPlayer`
  about 0.05 s), and an app holds at most 40 loaded Media3 sounds (one
  `AudioTrack` each, shared with video players); the 41st fails with
  `ERROR_CODE_AUDIO_TRACK_INIT_FAILED` after 330-530 ms. Two options:
  1. Media3 for every source when present; on `AUDIO_TRACK_INIT_FAILED`
     at load, use the `MediaPlayer` backend for that sound (debug log).
     SP7's proposal.
  2. Media3 only for `http(s)` URLs (HLS, DASH; W6); `MediaPlayer` for
     local files and `content://`.
  Option 2 is simpler and avoids the limit and the load cost; it gives up
  Media3's gapless `REPEAT_MODE_ONE` for local files. Choose 2 if W4b
  step 5 finds `MediaPlayer.setLooping` gapless enough, otherwise 1.
  Record the choice and the W4b numbers in `README.md`.
- From SP7, either way: wait on Kivy's thread with
  `threading.Event.wait(2)` (it releases the GIL; a Python busy-wait made
  each load take 1.5 s); wait for `STATE_READY`, not only the duration,
  so decoder and `AudioTrack` failures come before `load()` returns; map
  `C.TIME_UNSET` to `length` 0 and update it on `onTimelineChanged`
  (ADTS `.aac`); put `getErrorCodeName()` in the `SoundLoadError`
  message; the `Player.Listener` overrides `invoke()` to dispatch by
  method name (about 30 methods, 14 called per load and play), and
  `equals`/`hashCode` must work for `removeListener`. Docs: Media3 1.11.1
  needs `compile_sdk = 36`; the `android` provider docstring and the
  packaging guide state the load time and the 40-sound limit (if option
  1), and that short effects belong on `sdl3`.
- Threading as in the Media3 video provider (its plan's D2): the player is
  created and called on the Android UI thread
  (`kivy.mobile._platform.android.run_on_ui_thread`), state is read back
  through a `Player.Listener` into a lock-protected snapshot, and Kivy
  polls it from the Clock.
- Mapping: `setRepeatMode(REPEAT_MODE_ONE)` for `loop` (gapless);
  `PlaybackParameters(speed)` for `pitch` (pitch kept, C7);
  `pause()`/`play()`; `STATE_ENDED` with repeat off calls `_do_eos()`;
  `onPlayerError` calls `_do_error()` with the error code name and message
  (reuse `_describe_error()` from the video provider).
- Load (C2): `android` is last on Android, so nothing falls back after it.
  For local files `load()` still waits up to 2 s for `STATE_READY` or an
  error and raises `SoundLoadError` on error or timeout, so the Media3
  backend behaves like the `MediaPlayer` one: `length` is known when
  `load()` returns and a bad file gives `None`. The wait runs on Kivy's
  thread while the player lives on the UI thread; that can't deadlock as
  long as nothing on the UI thread waits for Kivy's thread. URL sources
  (`content://`, and `http(s)` in W6) return early, since `android` owns
  them (C6), and report failures through `on_error`.
- `play()` (C4): when playing or paused, `self.stop()` first; then
  `seekTo(0)` and `play()` on the UI thread (ExoPlayer's `play()`
  continues from the current position).
- Lifecycle (C9):
  - Every task posted with `run_on_ui_thread` captures the generation
    and returns without touching the player if it changed.
  - `unload()` increments the generation (through `super()`, last), and
    posts one UI-thread task that calls `removeListener()`, `stop()` and
    `release()` on the player. The Python `Player.Listener` keeps no
    reference to the `Sound` after that (it holds a weak reference, so a
    late callback finds nothing).
  - Listener callbacks reach Kivy through `self._post()`, so one arriving
    after `unload()` is dropped.
  - A `load()` wait interrupted by `unload()` can't happen on Kivy's
    thread (the wait blocks it); a URL load that returned early and is
    unloaded before `STATE_READY` releases the player and drops the late
    state change.
  - Verify: 50 cycles of load, play, `unload()` with Media3, then `adb
    shell dumpsys media.player` (or `dumpsys media_session`) shows no
    leftover players, and no event after `unload()`.
- `content://` plays through Media3's default data source. Keep `schemes()
  == ('content',)` until W6.
- Audio attributes: `USAGE_MEDIA`, `AUDIO_CONTENT_TYPE_MUSIC`; audio focus
  handling off (today's `MediaPlayer` path doesn't request focus either);
  note it as a possible follow-up.
- **MIDI decision** (AUDIO-PLAN "Decisions"): with MIDI on the
  `MediaPlayer` backend, no `media3-exoplayer-midi` dependency is needed.
  Record that in AUDIO-PLAN.md as the decision unless the user decides
  otherwise.
- Docs: the Android packaging guide gets "Playing audio": which Media3
  modules add what (`media3-exoplayer` for gapless loops, `-hls`/`-dash`
  for streams in W6), the R8 keep rule (same as video), and what happens
  without them.

Verify in the Android check app, with Media3 in `[tool.kivy.android.gradle]`
dependencies (as `android-provider-check/pyproject.toml` declares it) and
without: probe, shared suite, `content://` (a MediaStore file), MIDI
(`short1.mid` if available, otherwise any `.mid`), debug and release
(R8) variants.

PR title: "Android audio: play through Media3 when the app includes it".

## W6. Phase 6: streaming

One branch per provider (`audio-gstplayer-streams`,
`audio-mediafoundation-streams`, `audio-android-streams`), after the
provider's contract step. Each provider declares `schemes()` (C6) and
reports stream failures through `on_error`.

A URL has one owner per platform: the first provider in C1 order that
declares its scheme (C6). Only the owner is tried, and it returns from
`load()` at once (C2).

| Provider | `schemes()` | Owner of | Notes |
|---|---|---|---|
| `mediafoundation` | `http`, `https` | `http`, `https` on Windows | the source resolver opens progressive HTTP; check HLS on Windows 11 and document what works |
| `gstplayer` | `http`, `https`, `rtsp` | all three on Linux and the Pi; `rtsp` on Windows | playbin3 opens them already; HLS/DASH through the same `http(s)` URLs. On Windows it plays `http(s)` only when the app asks for it (`audio_output_provider='gstplayer'`) or reorders `KIVY_AUDIO_OUTPUT` |
| `android` | `content`, `http`, `https` | all three on Android | `http(s)` on the Media3 backend only; HLS/DASH need the app's `media3-exoplayer-hls`/`-dash` modules. Without Media3, `schemes()` returns `('content',)` and `http(s)` has no owner (warning, `None`) |

`ffpyplayer` declares `http`, `https` and `rtsp` from S1 on, but comes
last, so it owns a scheme only where nothing else declares it, or when the
app selects it. If it's kept, M2 makes its URL loads return early and
report failures through `on_error`, like every owner.

- Windows tests: an `http` MP3 goes to `mediafoundation` with GStreamer
  installed; the same URL with `audio_output_provider='gstplayer'` goes to
  `gstplayer`; an `rtsp` URL goes to `gstplayer`, and without GStreamer
  (and without ffpyplayer) gives the "no provider opens 'rtsp' URLs"
  warning.

- `length` is 0 for live streams; `seek` is ignored on live streams (log at
  debug).
- Server gone mid-play (C3): a stall isn't an error; record per provider
  whether and when the platform gives up on a live stream, and report
  that through `on_error`. If a platform never gives up, add a timeout
  and say so in the provider's docstring. Also record the error text for
  a refused connection, a 404 and an unknown host. On the Mac, SP4 found
  AVFoundation fails about 25 s after the buffer runs out
  (`results/spikes/SP4.md`).
- Test with the streams in `notes/video-providers/stream-check/` (the Pi 5
  stream server, HTTP MP3/AAC, HLS audio-only) and
  `spikes/SP4/stream_server.py` (progressive MP3, HLS on demand and live,
  404, a `/drop` switch; needs numpy and soundfile, and uses the committed
  `spikes/SP4/work/tone60.aac` and `.mp3`, since only the Mac can encode
  the AAC), on Windows, WSL2, the Pi and Android.
  Results to `results/<platform>-w6/`.
- Docs: add rows to the schemes table in the `audio_output` module
  docstring (the Mac's M6 adds Apple's).

PR titles: "GStreamer audio: play network streams", "Media Foundation audio:
play http and https streams", "Android audio: play network streams through
Media3".
