# Audio plan: Mac (shared work, macOS, iOS)

Executed on the Mac by a Cursor agent, with the user steering. Covers the
work every platform shares (Python in `kivy/core/audio_output/`, the `sdl3`
provider, the shared test suite, docs) and the Apple provider (`avplayer`).
The Windows machine covers Windows, Linux, the Pi and Android
(`PLAN-WINDOWS.md`). Read `CONTRACTS.md` before any step; it fixes the API
both machines implement.

## Rules

- Every PR branch starts from `upstream/master` in its own worktree, is
  pushed to `origin` (the fork, `ElliotGarbus/kivy`) and opened against
  `kivy/kivy`. Notes never go into an upstream PR; they live on
  `audio-provider-notes`.
- No AI attribution in commits, PR titles, descriptions or comments.
- When a step finishes, update its row in `README.md` ("Status") on
  `audio-provider-notes`, then `git pull --rebase` and push. Edit only rows
  this machine owns.
- PR descriptions follow the existing ones (#9530, #9533): what changed,
  why, what was tested and on what hardware.

## Environment

- Checkouts live in `~/Developer/kivyPRs/`. `kivy/` is the user's main
  checkout; don't switch its branch. `kivy-ios/` holds the iOS dependency
  build; don't touch it. `kivy-audio-notes/` is this branch.
- New worktree for a PR:
  ```sh
  cd ~/Developer/kivyPRs/kivy && git fetch upstream
  git worktree add --no-track -b <branch> ../kivy-<short-name> upstream/master
  ```
- Build in place and test from the worktree root (don't use `env.sh`'s
  `kivy-rebuild` alias; it installs the main checkout):
  ```sh
  cd ~/Developer/kivyPRs/kivy-<short-name>
  source ../env.sh            # venv (Python 3.14) and KIVY_DEPS_ROOT
  python setup.py build_ext --inplace -j 10 > /tmp/<short-name>-build.log 2>&1
  python -c "import kivy; print(kivy.__file__)"   # must be this worktree
  python -m pytest -q -p no:cacheprovider kivy/tests/test_audio.py \
      kivy/tests/test_audio_provider.py kivy/tests/test_audio_android.py
  ruff check kivy/core/audio_output kivy/tests
  ```
- iOS wheels (device and Simulator; `kivyforge lock` needs both). From the
  worktree, with `ios-kivy-dependencies` symlinked to
  `../kivy-ios/ios-kivy-dependencies`:
  ```sh
  export KIVY_DEPS_ROOT=$PWD/ios-kivy-dependencies
  for arch in arm64_iphoneos arm64_iphonesimulator; do
    CIBW_PLATFORM=ios CIBW_ARCHS=$arch CIBW_BUILD='cp315-*' \
    CIBW_ENABLE=cpython-prerelease IPHONEOS_DEPLOYMENT_TARGET=16.0 \
    KIVY_SPLIT_EXAMPLES=1 ../ios-build/venv/bin/cibuildwheel \
      --output-dir ../ios-build/wheelhouse-<short-name>-$arch
    python3 tools/add-ios-frameworks.py ../ios-build/wheelhouse-<short-name>-$arch
  done
  git checkout kivy/_version.py   # the build rewrites it
  ```
- iOS device runs use the iPhone 18 Pro Max, UDID
  `00008160-0001192601A0000A`. kivyforge can't pass environment variables to
  the app, so a test app reads its scenario from a file in `src/`. The
  check app is `notes/audio-providers/ios-check/` (created for SP1;
  `src/scenario.txt` picks `probe`, `sp1` or `sp3`; the scripts print JSON
  lines, which the run log captures, since the app can only write to its
  own container):
  ```sh
  cd ~/Developer/kivyPRs/kivy-audio-notes/notes/audio-providers/ios-check
  ./prepare.sh ../../../../ios-build/wheelhouse-<short-name> probe
  # set the kivy== pin in pyproject.toml to the wheels' version
  KF=~/Developer/kivyforge/.venv/bin/kivyforge   # not on PATH
  $KF lock -p ios
  $KF run -p ios --device --destination 00008160-0001192601A0000A
  ```

## Order

| Step | What | Branch | Needs | Unblocks |
|---|---|---|---|---|
| M0 | Fixtures and probe for both machines | `audio-provider-notes` | nothing | W1, SP1, S2 |
| SP1 | Spike: when `sdl3` and `avplayer` notice a bad file | `audio-provider-notes` (results only) | M0 | S1, S2 |
| SP2 | Spike: raising from `on_source` during construction | scratch only | nothing | S1 |
| M1 | Phase 1: `sdl3` first | `audio-sdl3-first` (worktree `kivy-audio-phase1` exists) | #9533 merged before it merges; W1 report before it merges | phase 1 checks on Windows |
| S1 | Contracts in `Sound`/`SoundLoader` | `audio-sound-contracts` | SP1 (both machines), SP2 | every provider step on both machines |
| S2 | Shared behavior test suite | `audio-behavior-tests` | S1 (stack locally), M0, SP1 | W4, W5 runs |
| S4 | `sdl3` meets the contracts | `audio-sdl3-contract` | S1, #9533 | W4 checks on 4 platforms |
| SP3 | Spike: `AVAudioPlayer.play()` off the main thread (O3) | scratch only | nothing | S3 |
| S3 | `avplayer` meets the contracts | `audio-avplayer-contract` | S1, #9530, SP3 | none |
| M2 | `ffpyplayer` meets the contracts (only if it's kept) | `audio-ffpyplayer-contract` | the keep decision, S1 (stack locally), S2 | W4d |
| SP4 | Spike: `AVPlayer` streams through rubicon-objc | scratch only | nothing | M6 |
| M6 | Phase 6: Apple streaming | `audio-avplayer-streaming` | S1, S3, SP4 | none |

Do M0 first (it's short and the Windows machine waits on it), then SP1 and
SP2 (both small; S1 waits on them), then S1, since both machines' provider
work needs it. M1 can be prepared alongside S1 but merges after #9533.
SP3 and SP4 can run any time before their steps.

#9546 (removing ffpyplayer) stays open while that's discussed; nothing in
this plan waits for it or assumes it. If ffpyplayer is kept, M2 brings it
to the contracts (CONTRACTS, "`ffpyplayer`"); S1's two interim changes keep
it sane until then. If removal is decided, M1's list loses `ffpyplayer`,
S1 drops the interim changes, and M2 is dropped.

## Spikes

A spike answers one question with throwaway code, inside a time box, and
writes its answer to `results/spikes/SP<n>.md`: the question, what was
run, the numbers, the answer, and what it changes in `CONTRACTS.md` or a
plan step. If the answer changes a contract, update `CONTRACTS.md` and log
it in `README.md` ("Contract changes") before the dependent step starts.
Spike code lives under `notes/audio-providers/spikes/SP<n>/` if worth
keeping, otherwise in `~/Developer/kivyPRs/scratch/`.

### SP1. When does a provider notice a bad file? (Mac half; W-SP1 is the other)

Time box: half a day. Needs M0's fixtures.

C2 assumes `load()` raises for a file that can't be played. But `sdl3`
loads with `predecode=False`, which `SDL_mixer.h` describes as decoding "on
the fly during playback", so a file with a valid header and damaged data
may load fine and fail (or play noise) only while playing. `AVAudioPlayer`
may also read only the header at init.

1. Use M0's two kinds of bad file: `notaudio.<ext>` (random bytes from the
   first byte) and `damaged.<ext>` (a valid header, then random bytes).
2. For `sdl3` and `avplayer` on macOS (and `sdl3`/`avplayer` on the iPhone
   through `ios-check`), record for each extension: does `load()` fail;
   if not, what `length` says, and what `play()` does (error at play,
   stops early, plays noise, plays silence for the full length).
3. Also try `MIX_LoadAudio(..., predecode=True)` for `damaged.*` in a
   scratch build, and time it for `tone10.*`: if predecoding catches
   damaged files and costs little for short sounds, note it as an option.
4. Answer: which failures `load()` catches per provider, and what C2 and
   C8 should say. Expected outcome: `notaudio` falls back (C2), `damaged`
   ends in `on_error` or plays to a short end, and C8 test 7 uses
   `notaudio`, test 8 uses `damaged`. Combine with W-SP1's results before
   changing `CONTRACTS.md`.

### SP2. Raising from `on_source` during `Sound.__init__`

Time box: two hours. No device needed.

C2 has `Sound.on_source` re-raise `SoundLoadError` during construction so
`SoundLoader` can try the next provider.

1. In a scratch copy of `kivy/core/audio_output/__init__.py`, raise from a
   fake provider's `load()` and check that the exception leaves
   `EventDispatcher.__init__` unchanged (no wrapping, no swallowing), and
   that the half-built object is garbage-collected (a `weakref` is dead
   after `gc.collect()`).
2. Check the real providers' `load()` for anything created before the
   failure point that would outlive the object: `gstplayer` schedules a
   Clock interval in `load()`; `sdl3` creates its track in `__init__`
   before `load()`; `android` creates a `MediaPlayer` before `prepare()`.
3. Answer: whether `Sound` needs a cleanup hook (for example, calling
   `unload()` before re-raising) and which providers must reorder `load()`.
   Feed it into S1's design and the provider steps (S3, S4, W3, W4).

### SP3. `AVAudioPlayer.play()` off the main thread (O3)

Time box: one day. Moved out of S3, step 5.

1. In a scratch app (macOS, then `ios-check` on the iPhone), call
   `prepareToPlay` and `play` on a serial dispatch queue through
   rubicon-objc, and the delegate callbacks back on the main thread.
2. Measure how long the Kivy thread is blocked (expected near zero, against
   13-107 ms today) and the start latency.
3. Stress: 1,000 rapid `play`/`pause`/`stop`/`seek` cycles from Kivy, with
   `volume` and `pitch` changes interleaved; no crash, no stuck `state`, no
   delegate callback for a stopped player.
4. Answer: ship it in S3 or keep `play()` on the main thread and document
   "use wav/ogg/mp3 for sound effects". Close O3 in `CONTRACTS.md`.

### SP4. `AVPlayer` streams through rubicon-objc

Time box: one day.

Done 2026-11-30: `results/spikes/SP4.md`. The streams came from
`spikes/SP4/stream_server.py` on the Mac (the Pi server wasn't running).

1. In a scratch script with a Kivy `App`, open an HTTP MP3 and an
   audio-only HLS stream (from `notes/video-providers/stream-check/` on
   `video-provider-notes`) with `AVPlayer` through rubicon-objc.
2. Poll `currentItem.status`, `currentItem.error`, `currentTime`,
   `duration` and `rate` from the Clock; subscribe to
   `AVPlayerItemDidPlayToEndTimeNotification` and
   `AVPlayerItemFailedToPlayToEndTimeNotification` with
   `NSNotificationCenter.addObserverForName:object:queue:usingBlock:`
   through a rubicon block, and confirm the block runs and can be removed.
3. Check: a bad URL, a 404, a stream cut mid-play (stop the Pi server),
   live versus on-demand `duration`, pause/resume, and that the iOS
   audio session category from S3 applies to `AVPlayer` too.
4. Answer: polling versus notifications, the error texts, and whether
   anything needs Objective-C beyond rubicon. Adjust M6's design.

---

## M0. Fixtures

Goal: one set of audio files both machines test with, including the AAC
formats only the Mac can encode (`afconvert`).

1. In `notes/audio-providers/tools/make_fixtures.py` (copied from the
   rubicon spike), change the output to `notes/audio-providers/fixtures/`
   and the signals to:
   - `short1`: 1.0 s, 440 Hz sine, 48 kHz mono, in
     `wav flac mp3 ogg opus aiff m4a aac caf`.
   - `tone10`: 10.0 s, 440 Hz with a click every second, same formats
     (for loop, seek and drift checks by ear).
   - Two kinds of bad file for the same extensions, seeded so reruns
     produce identical files (SP1 uses both):
     - `notaudio.<ext>`: 4 KiB of random bytes from the first byte.
     - `damaged.<ext>`: the matching `tone10` file's header (the first
       64 bytes, or the whole header for formats with longer ones, such
       as the `moov` box in m4a) followed by 64 KiB of random bytes.
   - `manifest.json`: true durations (from `afinfo`, or `soundfile` where
     CoreAudio can't read the format), sizes and SHA-256.
2. `pip install numpy soundfile` in the venv if missing; run it.
3. Write `notes/audio-providers/tools/format_probe.py`, the one script both
   machines use to see what each provider does with each file (W1, M1,
   phase checks):
   - A minimal Kivy `App` (so run loops that deliver framework callbacks
     run, as in `bench_audio.py`) that exits when done. Also importable as
     `run_probe(fixtures_dir, out_path, providers=None)` for the mobile
     check apps.
   - Records the platform, Kivy version, `SoundLoader.available_providers()`,
     `SoundSDL3.extensions()`, and every "Unrecognized audio decoder"
     warning (capture `Logger` output), which together give the SDL3
     decoder set.
   - For each `short1.*`, `notaudio.*`, `damaged.*` and `tone10.*`: which provider the
     default `SoundLoader.load()` picks; then for each provider that claims
     the extension, with `audio_output_provider=name`: load result or
     exception text, `length`, and for `short1` and `damaged` the time from
     `play()` to `on_stop` (and `on_eos` or `on_error` once S1 exists),
     with a timeout of `length` + 5 s.
   - Prints one `APROBE {json}` line per result and writes all of them to
     `out_path` (default `results/<platform>-<label>/probe.json`).
   - Test it on macOS against the fixtures.
4. Commit the fixtures (they are small: check `du -sh`; keep under 5 MB) and
   the probe, and push. Mark M0 done in `README.md`.

Done when: `fixtures/`, `manifest.json` and `tools/format_probe.py` are on
`origin/audio-provider-notes`.

## M1. Phase 1: `sdl3` first

Branch `audio-sdl3-first`, worktree `~/Developer/kivyPRs/kivy-audio-phase1`
(already created from `upstream/master`).

Code:

1. **Order (C1).** The order comes from `PROVIDER_CONFIGS`, not from the
   appends (`core_register_libs()` imports in `kivy_options` order). On
   master the list is `gstplayer, ffpyplayer, sdl3, avplayer, android`, so
   `gstplayer` is effectively first on Windows and Linux whenever
   GStreamer is installed, despite #9540's "after sdl3" comment, and
   `ffpyplayer` comes before `sdl3` (and before `avplayer` on macOS)
   wherever it's installed.
   - In `kivy/core/__init__.py`, set `PROVIDER_CONFIGS['audio_output']` to
     exactly:
     ```python
     'audio_output': [
         ('sdl3', 'audio_sdl3'),
         ('avplayer', 'audio_avplayer'),
         ('android', 'audio_android'),
         ('gstplayer', 'audio_gstplayer'),
         ('ffpyplayer', 'audio_ffpyplayer'),
     ],
     ```
     No `mediafoundation` (W3 inserts it after `avplayer`). `ffpyplayer`
     stays (its removal in #9546 is undecided), last (C1).
   - In `kivy/core/audio_output/__init__.py`, keep the platform
     conditions as they are (`android` on Android, `avplayer` on macOS and
     iOS, `sdl3` when `USE_SDL3`, `ffpyplayer` unconditionally (its import
     fails where the package isn't installed), `gstplayer` in its `try`),
     and list them
     in the same order as `PROVIDER_CONFIGS` so the file reads the way it
     behaves. Add one comment above them: the order is
     `PROVIDER_CONFIGS['audio_output']`; these lines only decide what each
     platform can import. Delete the orphaned "Little trick here, don't
     activate gstreamer on window" comment and the comment above
     `gstplayer` that says it was put after `sdl3`.
2. **Decoder names.** In `SoundSDL3.extensions()`
   (`kivy/core/audio_output/audio_sdl3.pyx`), replace the `if/elif` chain
   with a module-level dict from SDL3_mixer 3.2.0's decoder names
   (`src/decoder_*.c`) to extensions:

   | Decoder | Extensions |
   |---|---|
   | `WAV` | wav |
   | `VORBIS`, `STBVORBIS` | ogg, oga |
   | `OPUS` | opus |
   | `FLAC`, `DRFLAC` | flac |
   | `MPG123`, `DRMP3` | mp3 |
   | `AIFF` | aiff, aif (only if W1 finds `length` correct; O2) |
   | `AU` | au |
   | `VOC` | voc |
   | `WAVPACK` | wv |
   | `XMP` | mod, xm, it, s3m, mtm, stm, 669, far, med, okt, ult, umx |
   | `GME` | spc, nsf, nsfe, gbs, gym, hes, kss, sap, vgm, vgz, ay |

   Skip `SINEWAVE`, `RAW`, `TIMIDITY` and `FLUIDSYNTH` silently (the last
   two are MIDI; see AUDIO-PLAN "Decisions"). Keep the warning for names
   not in the dict. Check the `XMP` and `GME` lists against the libxmp and
   game-music-emu versions SDL3_mixer 3.2.0 vendors (the Linux build runs
   `external/download.sh`; the Mac's copy in
   `~/Developer/kivyPRs/kivy-deps-build/kivy-dependencies/build/SDL3_mixer-3.2.0/`
   has the script but not the sources) and drop any extension they don't
   read.
3. **Docs.**
   - `audio_output/__init__.py` module docstring: a short "Provider order"
     paragraph (SDL3 first on every platform; the platform's provider
     plays what SDL3 can't; how to change it). On Android and iOS, a
     sentence on background audio from `MOBILE-AUDIO.md`: SDL3 pauses with
     the app on Android; background playback on Android needs a foreground
     service, and on iOS the session category and the `audio` background
     mode.
   - `doc/sources/guide/environment.rst`, `KIVY_AUDIO_OUTPUT`: the
     default order per platform (C1's table).
   - `doc/sources/migration.rst`, Audio section: "`sdl3` is tried first on
     every platform". What changes against 3.0 master is small: with
     GStreamer or ffpyplayer installed (desktop), wav/mp3/ogg/flac move
     from them to `sdl3`, and the native provider comes before both.
     Against Kivy 2.x: macOS mp3/wav already played
     through SDL2 ahead of AVFoundation; iOS played everything through
     SDL2 (kivy-ios's `main.m` sets `KIVY_AUDIO=sdl2`), and so did Android
     apps without ffpyplayer; now m4a/aac play through the native provider.
     Android apps that bundled ffpyplayer (often for video) had all their
     audio played by it, since 2.x listed it ahead of `sdl2` and it claims
     every FFmpeg format; in 3.0 they get `sdl3` unless they select
     ffpyplayer (CONTRACTS C1, mobile note). Also
     correct #9533's sentence that tracker formats aren't supported (they
     play on builds whose SDL3_mixer has `XMP`, per the W1 report).
4. **SDL3_mixer version and FLAC decoder** (W1; decided 2026-11-30), as
   a separate commit in this PR:
   - Pin SDL3_mixer 3.2.4 (Android's version; AIFF `length` is right from
     3.2.2) in `tools/build_{linux,macos,ios}_dependencies.sh`
     (`*__SDL3_MIXER__VERSION`, 3.2.0 today).
   - Linux and Pi (`build_linux_dependencies.sh`, CMake): add
     `-DSDLMIXER_FLAC_LIBFLAC="OFF"` and `-DSDLMIXER_FLAC_DRFLAC="ON"`,
     since libFLAC drops the last ~85 ms of a FLAC file (W1; dr_flac
     doesn't). The Apple builds use SDL_mixer's Xcode project, which
     already builds dr_flac (`DECODER_FLAC_DRFLAC`) and no AIFF decoder;
     no flag needed there.
   - Windows gets SDL3_mixer from `kivy_deps.sdl3` 0.1.0 (3.2.0,
     libFLAC) today. Revised 2026-11-30: no kivy-deps PR; the official
     3.2.4 Windows binaries already have dr_flac and the AIFF fix, and
     the maintainer is considering supplying SDL3 from official binaries
     (W2 step 5 checks them). Until that lands, AIFF stays unmapped on
     Windows by the version check (no code change needed when it does),
     and the FLAC truncation is noted in the PR.
   - Rebuild `KIVY_DEPS_ROOT` on the Mac, rerun the probe; on Linux the
     decoder list must show `DRFLAC`, not `FLAC`.
5. **Tests** (`kivy/tests/test_audio_provider.py`):
   - `PROVIDER_CONFIGS['audio_output']` equals the list in step 1.
   - Registration follows that list: call `core_register_libs()` with a
     patched `kivy.kivy_options['audio_output']` and fake modules listed
     in reverse order, and check the import order.
   - The decoder dict maps every name above and none of the MIDI ones.

Verify:

- macOS: build, run the tests, and `tools/format_probe.py` against the
  branch; save to `results/macos-m1/probe.json`. Expected default picks
  (the same as master on macOS, where `sdl3` was already ahead of
  `avplayer`): wav/flac/mp3/ogg on `SoundSDL3`, m4a/aac/caf/aiff on
  `SoundAvplayer`. Log line to check: `Audio_output: Providers:
  audio_sdl3, audio_avplayer`.
- iOS: run `ios-check` with the `probe` scenario on the branch's wheels
  (Environment) and save the `APROBE` lines from the run log to
  `results/ios-m1/`.
- Before merging: the W1 report (Windows, Linux, Pi, Android decoder sets
  and the O2 AIFF measurement) is in `README.md`; apply O2's rule and
  update the migration note with the results.

Done 2026-11-30:

- iOS probe (`results/ios-m1/`, iPhone, Python 3.15, SDL3_mixer 3.2.4):
  `Audio_output: Providers: audio_sdl3 (audio_avplayer, audio_ffpyplayer
  ignored)`; wav/flac/mp3/ogg on `SoundSDL3`, the same decoders as
  macOS. `avplayer` doesn't load: master's provider imports pyobjus,
  PyPI's iOS pyobjus wheels stop at cp314, and kivyforge builds iOS apps
  only on Python 3.15+ (python.org's iOS frameworks). So on master an
  iOS app built with kivyforge plays no m4a/aac/caf/aiff. Not caused by
  M1; #9530 (rubicon-objc) fixes it, and S3 builds on it. Mention in the
  #9530 thread.

- O2 applied in code, not per platform: `SoundSDL3` claims `aiff` only
  when `MIX_Version()` is at least 3.2.2 (`AIFF_MIN_MIXER_VERSION`), so
  Windows keeps it unmapped until `kivy_deps.sdl3` ships 3.2.4, with no
  further change here. The Apple builds have no AIFF decoder at all.
- XMP and GME lists checked against libxmp 4.7.0 and game-music-emu
  0.6.4 (SDL3_mixer 3.2.4's submodules): every listed extension has a
  loader; `vgz` dropped, since SDL3_mixer builds GME without zlib.
- macOS probe (`results/macosx-m1/`): log line `audio_sdl3,
  audio_avplayer`; default picks as expected. Apple's SDL3_mixer 3.2.4
  decoders: `WAV STBVORBIS DRFLAC DRMP3 SINEWAVE RAW`.
- Local builds: master's dependency scripts fail with this Mac's Xcode
  (macOS target 10.15 and SDL_mixer's iOS target 11.0 are below its
  minimums, 12.0 and 15.0). The M1 builds used a copy of the existing
  dependencies with only SDL3_mixer 3.2.4 rebuilt (macOS target 12.0,
  iOS 15.0): `kivy-deps-m1/` and `ios-build/deps-m1/`. CI's Xcode
  accepts the scripts' targets; not an M1 change.
- Rebased 2026-12-01 onto master with #9533 (`dd485a3bf`, `e084ac90e`,
  force-pushed). Conflict in `audio_sdl3.pyx`: #9533's `_AUDIO_CATEGORIES`
  and `mix_init_library()` kept, M1's decoder table on top. In
  `migration.rst`, M1's subsection moved into #9533's Audio section (one
  Audio heading), and #9533's sentence corrected: `sdl3` doesn't play
  MIDI (Android's `android` provider does); tracker formats play through
  `sdl3` on Windows and Linux (libxmp), not on macOS, iOS or Android.
  Rebuilt; 40 tests pass; macOS probe (`results/macosx-m1-rebased/`)
  routes every fixture as before, and `sdl3` no longer dispatches the
  spurious `on_stop` before `on_play` (#9533).
- If SDL3 moves to official binaries or an in-repo build: nothing in M1's
  code depends on it (decoder names and the AIFF version are read at
  runtime). Linux has no official binaries, so its build keeps M1's
  dr_flac flags wherever it moves. The macOS `.dmg` xcframework is
  presumably the same Xcode-project build as ours; check its decoders,
  and whether its iOS slices would avoid the local deployment-target
  failures above.

PR title: "Audio: try the sdl3 provider first on every platform".

## S1. Contracts in `Sound` and `SoundLoader`

Branch `audio-sound-contracts`. Implements the base-class parts of C2-C6
and C9. Python only, so it runs on every platform's CI and on Android by
overlay.

1. `kivy/core/audio_output/__init__.py`:
   - `SoundLoadError` (C2), exported in `__all__`.
   - `Sound`: `__events__` gains `on_eos` and `on_error`; `state` gains
     `'pause'`; `pause()`, `resume()`, `on_eos()`, `on_error()`,
     `_do_eos()`, `_do_error()`, `schemes()` with the docstrings in
     `CONTRACTS.md`; `_constructed` set at the end of `__init__`;
     `on_source` calls `unload()` and re-raises (any exception) during
     construction, and calls `_do_error` after (C2, SP2). `SoundLoader`
     collects failures as `str(e)`, never exception objects.
   - Damaged data (C3, O4): base `play()` and `resume()` set the start
     mark (`time.monotonic()` and `get_pos()`), `_mark_start()` lets
     providers re-mark after a seek, and `_do_eos()` applies the
     "ended at once" rule, calling `_do_error` instead of dispatching
     `on_eos`/`on_stop` (and not looping) when it matches.
   - C4 transitions in the base: `stop()` returns without dispatching when
     `state` is `'stop'`; `play()` sets `'play'` and dispatches `on_play`.
     Check every provider on master against the C4 rule (`play()` calls
     `self.stop()` first when playing or paused, and starts from 0);
     `sdl3` does after #9533. Don't fix other providers here (S3, S4, W3,
     W4a, W4b do); record each gap in `_KNOWN_FAILURES` (S2).
   - C9 helpers: `self._generation` (incremented at the end of the base
     `unload()`, which providers call through `super()`), and
     `self._post(callback, *args)`, which schedules `callback` on the Clock
     and drops it if `_generation` changed. Base `unload()` calls
     `Sound.stop()` when `state` is `'play'` or `'pause'`.
   - `SoundLoader.load()`:
     - classify the source first (C6): convert `file://` to a local path
       (every case in C6), then URLs by owner, then local paths;
     - collect failures, one aggregated warning, strict mode raises
       `SoundLoadError` (C2);
     - URL owner by `schemes()` in C1 order, only the owner tried, the
       `audio_output_provider=` provider as owner when it declares the
       scheme; replaces the `content://` special case; `resource_find`
       skipped for URLs.
   - `SoundAndroidPlayer.schemes()` returns `('content',)`
     (`audio_android.py`).
   - `ffpyplayer`, interim changes until M2 (CONTRACTS, "`ffpyplayer`"):
     `pause()`/`resume()` log once at warning level and leave `state`
     unchanged; `schemes()` returns `('http', 'https', 'rtsp')`.
   - `pitch` docstring: drop "only implemented for SDL3"; describe C7's
     per-provider behavior.
2. `kivy/core/__init__.py`, `load_with_provider_selection()` (shared with
   image and text; keep their behavior unchanged):
   - audio needs the preference semantics of C2: after the requested
     provider fails or is incompatible, `fallback_load()` must skip it, and
     its failure must reach the aggregated warning. Add an optional
     parameter (for example `fallback_load(skip=name, failures=[...])`)
     that only audio passes, rather than changing image and text.
   - Strict mode stays as it is.
3. Tests in a new `kivy/tests/test_audio_contracts.py`: every item in C8's
   "Contract tests" list. No audio device; never skipped.
4. Docs: the module docstring gets "Errors", "End of stream", "Pausing"
   and "Stopping and unloading" sections; `migration.rst` Audio section:
   new events and states, that `SoundLoader.load()` now tries the next
   provider when one fails, and a "Stopping, unloading and changing
   `source`" entry stating the 3.0 rules (C4, C9) and what changes from
   2.3.1:
   - The rules, for every provider: `play()` while playing or paused
     restarts from 0 (`on_stop`, then `on_play`); `stop()` on a stopped
     sound does nothing; `unload()`, and setting `source`, stops a
     playing or paused sound with exactly one `on_stop` and leaves `state`
     at `'stop'`, and does nothing visible to a stopped one; after
     `unload()` no event arrives for the old source, and native players
     are released then rather than at garbage collection.
   - From SDL2 (most 2.x apps, and all iOS and Android apps without
     ffpyplayer): no change. SDL2's `stop()` returned early when not
     playing and its `play()` stopped first, as the rules say.
   - From GStreamer: `unload()` and `source` changes on a playing sound
     now dispatch `on_stop` and set `state` to `'stop'` (2.3.1 did
     neither); `stop()` on a stopped sound no longer dispatches `on_stop`.
   - From AVFoundation (`avplayer`): `unload()` and `source` changes no
     longer dispatch `on_stop` when the sound was already stopped.
   - From ffpyplayer: `unload()` now dispatches `on_stop` when it was
     playing (2.3.1 set `state` silently) and closes the player;
     `play()` while playing restarts instead of only dispatching
     `on_play`.
   - Apps that relied on `on_stop` from `unload()` or a `source` change
     on a stopped sound, or that reset UI on `on_stop` when swapping
     sources, should check `state` or bind `on_eos` instead.

   Each provider PR that brings a provider to C4/C9 (S3, S4, W3, W4a,
   W4b, W5, M2) checks this entry against what it ships and corrects it in
   the same PR. 3.0 master's `sdl3` dispatches `on_stop` on every load and
   `source` change (its `load()` calls `unload()`, which calls `stop()`
   unconditionally). #9533 fixes it (`stop()` dispatches only when `state`
   is `'play'`), and S1's base `stop()` makes the rule general; it never
   shipped in a release, so it isn't a migration item. C8's behavior test
   10 covers it (setting `source` on a stopped sound dispatches nothing).
5. Push the branch as soon as the API compiles and the unit tests pass,
   before polishing docs: the Windows machine merges it locally for W3-W5.
   Note the push in `README.md`.

PR title: "Audio: pause, on_eos, on_error and provider fallback on load
failure". Mention that it supersedes #8609 and answers #2156.

## S2. Shared behavior test suite

Branch `audio-behavior-tests`, stacked locally on S1 until S1 merges.

1. Copy `fixtures/short1.*`, `fixtures/notaudio.*` and
   `fixtures/damaged.*` (test 11) into
   `kivy/tests/audio_fixtures/` (check `MANIFEST.in`/`pyproject.toml` so
   they ship with the tests like other test data).
2. Write `kivy/tests/test_audio_behavior.py` as specified in C8
   ("Behavior tests"), with `_KNOWN_FAILURES` (`(provider, platform, ext,
   test)` tuples) filled in for every provider by running it on macOS
   (sdl3, avplayer) and from the W-machine's first run (the Windows
   machine posts its list in `README.md`, "Hand-offs").
3. CI:
   - `test_audio_contracts.py` runs on every job, never skipped.
   - Try `SDL_AUDIO_DRIVER=dummy` on the GitHub macOS, Windows and Ubuntu
     jobs: if SDL3's mixer opens with it and the `sdl3` behavior tests
     pass (the dummy driver consumes audio in real time), set it in those
     jobs so `sdl3` playback is tested on CI. Record the result in the PR.
   - Print the per-provider skip reasons in the test summary
     (`-rs`), and check each job's count: a provider skipped on a job
     where it ran before is a regression to explain in the PR.

PR title: "Audio: one behavior test suite for every audio provider".

Pushed 2026-11-30, rebased 2026-12-01 with S1 onto master after #9533
(`ec3ac529b`, worktree `kivy-audio-behavior`, stacked on S1; PR not
opened):

- After the rebase, `sdl3` `test_loop` XPASSed on all four formats
  (#9533's gapless loop, one `on_play`); its entry is removed. macOS:
  98 passed, 82 xfailed; `sdl3` on the dummy driver 44 passed, 28
  xfailed.
- 18 test functions (C8 lists them) over each provider's claimed
  fixtures. macOS: `sdl3` (wav, flac, mp3, ogg) and `avplayer` (wav, mp3,
  aiff, m4a, aac, caf): 94 passed, 86 xfailed, twice, no XPASS; 3.3 min.
  With ffpyplayer 4.5.4 on `PYTHONPATH`, the same plus its 144 cases
  reported as `_KNOWN_CRASHES` without running.
- `_KNOWN_FAILURES` on master: `sdl3` and `avplayer` fail
  `test_play_to_end` (no `on_eos`), `test_pause`, `test_seek_paused`,
  `test_restart_from_pause` (no pause), `test_notaudio`,
  `test_source_notaudio`, `test_damaged` (no `SoundLoadError` or
  `on_error`), `test_loop` (`sdl3` dispatches `on_stop`/`on_play` per
  pass; `avplayer` ignores `loop`), and `avplayer` `test_restart` (no
  `on_stop`, no rewind). Entries use `'*'` for platform and ext, since
  the causes are in the code; the Windows machine's first run confirms
  that for `sdl3` on its four platforms. `avplayer` mp3 `test_notaudio`
  is the permanent entry.
- `ffpyplayer`: one `_KNOWN_CRASHES` entry for the whole provider (M2 has
  the measured baseline). New: `_KNOWN_CRASHES` (xfail `run=False`) next
  to `_KNOWN_FAILURES`, since a strict xfail can't contain a segfault.
- The device check plays each claimed `short1` until one moves
  `get_pos()`; a single format isn't enough (ffpyplayer can't play mono
  PCM, M2 item 9, which first looked like "no device").
- `SDL_AUDIO_DRIVER=dummy` on macOS: `sdl3` gives the same results as
  the real device (40 passed, 32 xfailed). Set in the three CI test
  workflows; not run on GitHub yet, since Actions are disabled on the
  fork. The PR's first CI run checks it, and the skip counts (`-rs`).
- On macOS and iOS each wait also runs the main CFRunLoop
  (`CFRunLoopRunInMode`), or `AVAudioPlayer`'s delegate never fires.
- `MANIFEST.in` ships `kivy/tests/audio_fixtures` (`setup.py`'s
  `tests/**/*.*` already covers wheels).

## S4. `sdl3` meets the contracts

Branch `audio-sdl3-contract`, after #9533 merges (it reworks the same
file). Shared code: the Windows machine verifies it on Windows, Linux, the
Pi and Android (W4).

1. `load()`: raise `SoundLoadError` with `SDL_GetError()` when
   `MIX_LoadAudio` returns NULL; log at debug, not warning. Also raise
   when the audio's frame count is exactly 0 (`damaged.ogg` with
   libvorbis and stb_vorbis, C2); an unknown count (negative, such as
   SDL3_mixer 3.2.0's AIFF) isn't an error, and `length` reports 0 for it
   (C7). Streaming load stays (`predecode=False`, O4).
2. `pause()`/`resume()`: `MIX_PauseTrack`/`MIX_ResumeTrack`; `get_pos()`
   while paused; `_check_play` must not treat a paused track as finished
   (`MIX_TrackPaused`).
3. End of sound: where `_check_play` currently calls `stop()` for a
   finished, non-looping sound, call `_do_eos()`.
4. `play()` failure (`MIX_PlayTrack` false, libFLAC's "Seeking of FLAC
   stream failed"): `_do_error` instead of `super().play()` (C3 case 1).
   `seek()` calls `self._mark_start()`; the dr_flac case (track ends at
   once) then reaches `on_error` through the base `_do_eos()`.
5. Restart (C4): `play()` from `'pause'` stops the paused track and plays
   from 0 (not `MIX_ResumeTrack`), dispatching `on_stop`, then `on_play`.
6. Lifecycle (C9): `unload()` unschedules `_check_play`, clears the track's
   stopped-callback if #9533 set one (`MIX_SetTrackStoppedCallback(track,
   NULL, NULL)`), destroys the track and audio, then calls `super()`.
   Count live `_SDL3AudioTrack` objects (a module-level counter in debug
   builds of the test, or `gc.get_objects()`) after 50 cycles.
7. Remove `sdl3` from `_KNOWN_FAILURES`; run S2's suite on macOS and on the
   iPhone (extend `ios-check` with a "behavior" scenario that runs the same
   checks in-app).

PR title: "SDL3 audio: pause, on_eos and errors through on_error".

Pushed 2026-12-01 (`ffd888dab`, worktree `kivy-audio-s4`). Branched from
S2 (`audio-behavior-tests`), not master: it needs S1's API and removes
`sdl3` from S2's `_KNOWN_FAILURES`, so its PR stacks on #9572: draft PR
[#9573](https://github.com/kivy/kivy/pull/9573), opened 2026-12-01. Rebased the same day onto S2's CI entries (`74ecc4ad9`); it keeps
S2's `sdl3` aiff `test_load` entries for `linux` and `win`, since S4
doesn't change AIFF's length.

- Steps 1-6 as planned. Also: `load()` raises `SoundLoadError` when the
  audio device can't be opened (the device now opens at the first load,
  not in `__init__`), so `SoundLoader` falls back: with
  `SDL_AUDIO_DRIVER=nonexistent`, `short1.wav` loads through `avplayer`.
  `unload()` destroys the track as well as the audio (the track is
  created per load), so there's no stopped-callback to clear.
- **Loop freeze, found here, present on master since #9533:** with
  `loop` on, `damaged.flac` (dr_flac: opens, no frame decodes) locks up
  the app. SDL_mixer's mixer callback retries an endless loop forever
  when the decoder returns nothing (`SDL_mixer.c`, end-of-audio path),
  holding the track's stream lock, so Kivy's next `MIX_TrackPlaying`
  blocks for good. Reproduced with ctypes on SDL3_mixer 3.2.0 and 3.2.4
  (`/tmp/mix_loop_hang.py`, not kept); the other damaged fixtures don't
  load. Same mechanism as SDL_mixer #917 (TiMidity MIDI, open, unfixed).
  Repro (C program, `sample` stacks) posted to SDL_mixer #917 on
  2026-12-01 by the user:
  https://github.com/libsdl-org/SDL_mixer/issues/917#issuecomment-7329343677.
  Fix: no `MIX_PROP_PLAY_LOOPS_NUMBER`; a raw callback (audio thread,
  only when frames decode) sets a "produced" flag, and the stopped
  callback restarts the track (allowed there, no gap) only when the
  pass produced audio. A first attempt that enabled loops from the
  Clock poll broke #9533's no-Clock loop test; the raw callback can't
  change the track itself (undefined behavior per the header). New
  regression test in `test_audio.py`. C3's "what a damaged file does
  with loop on" for `sdl3`: `on_error` after 0.1 s.
- Loop gap, `short1` wav/flac/mp3/ogg, 5 passes, mean period between
  wraps: 1.000 s within 0.1 ms, the same as #9533's native loops (same
  script on S2's build).
- 50 construct/play/unload cycles: 0 live `_SDL3AudioTrack` after `gc`.
- macOS: `test_audio_behavior.py` 126 passed, 54 xfailed (all
  `avplayer`); `sdl3` on `SDL_AUDIO_DRIVER=dummy` 76 passed (behavior
  plus `test_audio.py`); contract, provider and `test_audio.py` 106
  passed, 1 xfailed (`avplayer` missing file).
- Not testable on the Mac: libFLAC's "play fails natively" (C3 case 1)
  needs Windows' `kivy_deps.sdl3` 0.1.0 (W4c).
- iPhone: `ios-check` has a `behavior` scenario (pytest on the wheel's
  suite, in the app; `prepare.sh <wheelhouse> behavior -k sdl3`). Wheels
  built (`ios-build/wheelhouse-s4-*`, M1's iOS deps, SDL3_mixer 3.2.4)
  from `ffd888dab`; the rebase onto `74ecc4ad9` changed only Linux,
  Windows and `gstplayer` entries. iPhone (iOS 27.2.1), 2026-12-01: 72
  passed, all 18 tests in wav, flac, mp3 and ogg, no skips
  (`results/ios-s4/behavior.log`).

## S3. `avplayer` meets the contracts

Branch `audio-avplayer-contract`, from `upstream/master` after #9530 merges
(until then, from `origin/avplayer-rubicon-objc`, rebased later).

1. `load()`: `AVAudioPlayer.alloc().initWithContentsOfURL_error_()`
   returning nil raises `SoundLoadError` with the `NSError`'s
   `localizedDescription` (pass an `ObjCInstance` error pointer).
2. `pause()`/`resume()`: `pause` and `play` on the player.
3. End of sound: the delegate's `audioPlayerDidFinishPlaying:successfully:`
   calls `_do_eos()` when not looping; `successfully == NO` and
   `audioPlayerDecodeErrorDidOccur:error:` call `_do_error`. `play`
   returning NO (`damaged.flac`, SP1) calls `_do_error` (C3 case 1); with
   the queue (step 5) the block posts it through `self._post()`. `seek()`
   calls `self._mark_start()`.
4. iOS session category: when `avplayer` plays before SDL3 has opened its
   device, set the same category SDL would (Playback with mixing and
   ducking, or `KIVY_AUDIO_CATEGORY`), through `AVAudioSession`, so an app
   that only plays m4a/aac isn't left in SoloAmbient. Reuse #9533's
   category table rather than a second copy.
5. Off the main thread (SP3, `results/spikes/SP3.md`): `prepareToPlay`,
   `play`, `pause` and `resume` run on one serial `NSOperationQueue`
   (`maxConcurrentOperationCount = 1`) through rubicon's
   `addOperationWithBlock:`. Rules:
   - Coalesce: each `Sound` keeps one desired state (play from 0, pause,
     resume, stop, seek target, volume, rate) and at most one queued block,
     which applies the latest desired state when it runs. A new command
     updates the desired state; it doesn't enqueue another block.
   - Kivy-side truth: `state` (C4) changes at once on Kivy's thread;
     `get_pos()` returns a pending seek target until the block has applied
     it.
   - `unload()` (C9) enqueues the final stop and release; the block checks
     the generation it captured.
   - Read `isPlaying` as a call (`player.isPlaying()`): rubicon returns it
     as a bound method.
   Test: S2's suite, plus SP3's stress (1,000 random operations) as a
   behavior test with a smaller count (200), on macOS and in `ios-check`.
6. `pitch` (C7): set `enableRate = True` on the player before
   `prepareToPlay` (`AVAudioPlayer` ignores `rate` otherwise), set `rate`
   from `pitch` at load, and update it in `on_pitch`. Clamp to 0.5-2.0
   (`AVAudioPlayer`'s range), log at debug when clamped. Speed changes,
   pitch is kept (document in the provider docstring).
7. Restart (C4): `play()` while playing or paused sets `currentTime = 0`
   before `play` (`AVAudioPlayer.play` continues from the current
   position), with `on_stop` then `on_play` through `self.stop()`.
8. Lifecycle (C9): `unload()` stops the player, sets its `delegate` to
   `None` (and releases the delegate object), drops the player, then calls
   `super()`. Delegate callbacks go through `self._post()`, so one arriving
   after `unload()` is dropped. Check after 50 cycles that delegate objects
   are released (a `weakref` to each is dead after `gc.collect()`).
9. Remove `avplayer` from `_KNOWN_FAILURES`; run the suite on macOS and in
   `ios-check`.

PR title: "avplayer audio: pause, pitch, on_eos, errors, and the iOS
session category".

Pushed 2026-12-01 (`c64df0ee2`, worktree `kivy-audio-s3`), draft PR
[#9574](https://github.com/kivy/kivy/pull/9574). Branched from S2 with
#9529 and #9530 cherry-picked (`28f3a9dec`, `888e75b68`; the `pitch`
docstring conflict keeps S1's text); rebase as they merge.

- Steps 1-9 as planned. `load()` also raises "No such file" first;
  AVAudioPlayer's `NSError` is a bare OSStatus, so the message decodes the
  four-character code (`typ?` unsupported file type, `fmt?`, `dta?`,
  `wht?`, `perm`).
- Queue (step 5): `_apply()` reads the desired state under a lock: target
  (`play`/`pause`/`stop`), pending seek (with an id, so a seek arriving
  mid-apply isn't lost), settings (volume, clamped rate, loops), and
  `prepareToPlay` once per load. `play()` and `stop()` request a seek to
  0; `pause()` requests a seek to the current position, so the reported
  position holds (the native pause lands 30-50 ms later). An end from the
  delegate is ignored while a transport command is pending (that command
  decides). A failed `play` posts `on_error` only if no newer command
  came.
- Two rubicon-objc findings: (1) `addOperationWithBlock:` autoreleases
  its operation on the calling thread; without an `autoreleasepool()`
  around it, a thread that never drains a pool (tests, possibly Kivy's
  loop) keeps every block, its closure and the `Sound` alive (20/20
  leaked in a script, 0/20 with the pool; `alloc().init()` plus
  `addExecutionBlock:` still leaked). (2) A weak `objc_property` can't be
  set to `None` (0.6.0 calls `weakref.ref(None)`), so `unload()` doesn't
  clear `delegate.sound`; a per-load token on the delegate drops stale
  callbacks instead.
- Step 4: the `KIVY_AUDIO_CATEGORY` table moved to
  `kivy.core.audio_output._audio_category()` (category names; `sdl3`
  encodes it for the hint). `avplayer` applies SDL's options per category
  (`UpdateAudioSession()` in SDL 3.4.20) once per process, on the queue,
  only while the session is still SoloAmbient.
- New C8 test 12 `test_random_operations` in the shared suite (step 5's
  stress), with `'*'` entries for `sdl3` (S2's provider) and `gstplayer`.
- macOS: behavior suite 175 passed, 34 xfailed; `avplayer` 131 passed, 2
  xfailed (`notaudio.mp3`, now also `test_source_notaudio`) on three
  runs. Unit, contract, provider and `test_audio.py`: 136 passed, 1
  xfailed. 50 cycles: every delegate freed.
- iPhone (wheels `ios-build/wheelhouse-s3-*`, kivy-ios deps): `avplayer`
  behavior 131 passed, 2 xfailed. Session after `avplayer` plays first
  (`ios-check` `session` scenario): unset gives Playback, options 3;
  `ambient` gives Ambient, 1; `playback` gives Playback, 3 (iOS adds mix
  to duck). Results in `results/ios-s3/`.

## M2. `ffpyplayer` meets the contracts (only if it's kept)

Runs only if the decision is to keep ffpyplayer; if it's removed, #9546
applies instead. Branch `audio-ffpyplayer-contract`, stacked locally on S1
until S1 merges. Kivy's side is Python only
(`kivy/core/audio_output/audio_ffpyplayer.py`); `pitch` and gapless loops
may also need ffpyplayer library changes (CONTRACTS, "`ffpyplayer`"). The
Windows machine checks it on Windows, WSL2 and the Pi (W4d).

ffpyplayer 4.5.4 (2026-10-30) has Python 3.14 wheels for macOS, Windows and
Linux x86_64/aarch64 (no iOS or Android). Install it in the venv:
`pip install ffpyplayer==4.5.4`. Checked against 4.5.4 in a scratch venv:
`MediaPlayer` has `set_pause`, `get_pause`, `close_player`; a missing file
and a random-bytes file both report `('read:error', '')` through the
callback within about 12 ms, with `duration` still `None`.

S2 baseline (macOS, master's provider, ffpyplayer 4.5.4, Python 3.14;
measured before `ffpyplayer` became one `_KNOWN_CRASHES` entry):

- Pass for all 8 claimed formats (wav, flac, mp3, ogg, aiff, m4a, aac,
  caf; not opus): `test_load`, `test_seek_playing`, `test_volume_pitch`,
  `test_stop_when_stopped`, `test_unload_loaded`,
  `test_source_change_stopped`. `test_loop` passes for flac, mp3, ogg,
  m4a and aac.
- Fail for all: `test_play_to_end` (no `on_eos`), `test_pause`,
  `test_seek_paused`, `test_restart_from_pause`, `test_restart` (no
  `on_stop`, no rewind), `test_notaudio`, `test_source_notaudio`,
  `test_unload_playing`, `test_source_change_playing` and
  `test_unload_cycles` (`unload()` sets `state` without `on_stop`).
- Crashes: `damaged.ogg` every time (`load()` waits 10 s for a duration
  that never arrives, then `play()` segfaults in `get_pts()`); and after a
  few dozen tests in one process, segfaults in `load()` or `get_pts()` on
  good files too (likely the unclosed players, item 8).

1. **Load failure** (C2; `ffpyplayer` confirms before returning). Today
   `load()` busy-waits up to 10 s for `duration`, and only a `'quit'`
   callback, delivered through the Clock that the wait itself blocks, can
   end it early; it never raises.
   - The callback sets a `threading.Event` directly (it runs on
     ffpyplayer's thread) for `'read:error'`, `'quit'` and any other
     `*:error` selector, storing the selector and value.
   - `load()` waits on that event or for `duration`, up to 2 s (C2's
     timeout), with short sleeps; on error or timeout it calls
     `close_player()` and raises `SoundLoadError` with the selector and the
     last error line from the log callback.
   - URLs (`schemes()`) return without waiting; errors go through
     `_do_error()`.
2. **Name clash.** The provider defines `_do_eos(self, *args)` for its own
   end-of-file handling, which overrides S1's base `_do_eos()`. Rename it
   to `_on_eof`, and have it call the base `_do_eos()` when not looping.
3. **Restart** (C4). Today `play()` while playing dispatches `on_play`
   without restarting or `on_stop`. Follow C4: `self.stop()` when playing
   or paused, then `seek(0)` and `set_pause(False)`, then `super().play()`.
   `stop()`: `set_pause(True)`, `seek(0)`, then `super().stop()`.
4. **Pause** (C5): `set_pause(True)` / `set_pause(False)`, replacing S1's
   interim warning. Replace `toggle_pause()` and the private `_state`
   string with `get_pause()`.
5. **`pitch`** (C7: speed changes, pitch kept, as the native providers).
   Preferred: a runtime rate or audio-filter call in ffpyplayer (a library
   change, proposed upstream first). Until it exists: when `pitch` changes,
   reopen the player with `ff_opts={'af': 'atempo=<pitch>'}` (chain two
   `atempo` filters below 0.5), seek to the current position and restore
   the play/pause state; document the short gap. With `pitch == 1`, open
   without the filter.
6. **Loop** (C4). Today `'eof'` seeks to 0 (a gap, plus the asynchronous
   seek). Measure the gap with `tone10.wav`. If it's audible, open with
   ffplay's `loop` option (`ff_opts={'loop': 0}`) while `loop` is True and
   reopen when `loop` changes (as in item 5), or ask for a runtime loop
   setting in ffpyplayer. Document whatever gap remains.
7. **Extensions.** `extensions()` returns `formats_in`, FFmpeg's demuxer
   names: it contains wav, mp3, ogg, flac, m4a, mp4, aac, caf, aiff, but
   not `opus` (Ogg demuxer), `oga`, `wma` (ASF demuxer) or `mka`, and it
   contains names that aren't extensions (`matroska`, `3dostr`). Return
   `formats_in` plus those aliases, mapped from the demuxers present
   (`ogg` gives `opus`, `oga`; `asf` gives `wma`; `matroska` gives `mka`).
8. **Lifecycle** (C9). Today `unload()` drops the player without
   `close_player()`, so its threads run until garbage collection. Call
   `close_player()`, unschedule Clock events, then `super()`. The callback
   runs on ffpyplayer's thread: deliver `'eof'` and errors through
   `self._post()`. `__del__` closes the player without events and restores
   the log callback as today. 50 cycles: thread count
   (`threading.active_count()` and the OS thread count) back to its
   starting value.
9. **Mono PCM** (S2). 4.5.4 doesn't play `short1.wav`, `.aiff` or `.caf`
   (mono s16 with no channel layout): `ffpyplayer_abuffersink: Channel
   layout change is not supported`, then `Audio thread error: Not yet
   implemented in FFmpeg`; `get_pos()` stays 0 and no end comes. Compressed
   mono files play. Try forcing a layout when opening (for example
   `ff_opts={'af': 'aformat=channel_layouts=mono|stereo'}`); otherwise
   report it upstream and add per-format `_KNOWN_FAILURES` entries.
10. Remove `ffpyplayer` from `_KNOWN_CRASHES` (and from any
   `_KNOWN_FAILURES` entries); run S2's suite and the probe on macOS,
   twice in one process each, to show the segfaults are gone. Check whether
   [#8546](https://github.com/kivy/kivy/pull/8546) (volume at load) is
   covered; close it if so.
11. Separate small PR: drop the `python_version < "3.14"` markers on
    `ffpyplayer` in `pyproject.toml`'s `media` and `full` extras, and the
    matching TODO in `test_ubuntu_python.yml`, now that 4.5.4 ships 3.14
    wheels.

PR title: "ffpyplayer audio: pause, pitch, on_eos, on_error and fallback on
load failure".

## M6. Phase 6: Apple streaming

Branch `audio-avplayer-streaming`, after S1 and S3.

`AVAudioPlayer` can't open URLs. Add an `AVPlayer` path to the `avplayer`
provider for URL sources:

1. `schemes()` returns `('http', 'https')`; `avplayer` owns them on Apple
   (C6). `load()` picks the `AVAudioPlayer` path for local files and an
   `AVPlayer` path for URLs. As the URL's owner it returns immediately
   (C2) and reports failures through `on_error`.
2. The `AVPlayer` path uses both polling and notifications (SP4, no KVO):
   a 0.1 s Clock interval polls `currentItem.status` only while loading,
   until it leaves `unknown` (load errors such as refused, 404, DNS and ATS
   only show there), then is unscheduled (C9). `DidPlayToEndTime` and
   `FailedToPlayToEndTime` observers cover the rest; polling alone misses
   a dropped stream (`status` stays `readyToPlay`). Rubicon details from
   SP4: register a ctypes `CMTime` for the encoding `{?=qiIq}` and convert
   with CoreMedia's `CMTimeGetSeconds` (NaN means indefinite); get the
   notification names with `objc_const`; wrap the block's argument in
   `ObjCInstance()` (it arrives as a raw `objc_id`); call properties that
   come back as bound methods. Every property and call:

   | Kivy | `AVPlayer` |
   |---|---|
   | ready / failed | `currentItem.status` (`readyToPlay`, `failed`), polled while loading |
   | `length` | `currentItem.duration` in seconds; 0 while unknown and for live streams (duration indefinite) |
   | `get_pos()` | `currentTime()`; 0 when stopped. For live streams this is the stream's timeline, not 0 at the start (document it) |
   | `play()` | `seekToTime:` zero (C4 restart), then `play`, then set `rate` to the `pitch` value |
   | `pause()` / `resume()` | `pause` / `play` plus `rate = pitch` |
   | `stop()` | `pause`, `seekToTime:` zero |
   | `seek(s)` | `seekToTime:toleranceBefore:toleranceAfter:` with zero tolerance; ignored for live streams (debug log) |
   | `volume` | `volume` |
   | `pitch` | `rate` while playing; set `currentItem.audioTimePitchAlgorithm = AVAudioTimePitchAlgorithmSpectral` so pitch is kept, as on the `AVAudioPlayer` path. Clamp to 0.5-2.0 for consistency with it |
   | end of item | `AVPlayerItemDidPlayToEndTimeNotification` (or `currentTime >= duration` when polling): `loop` False calls `_do_eos()`; `loop` True seeks to zero and plays (document the gap; `AVPlayerLooper` needs `AVQueuePlayer` and is a follow-up). Live streams never end; a dropped live stream is an error |

3. Errors: `currentItem.error` (while loading) and
   `AVPlayerItemFailedToPlayToEndTime` (its `...ErrorKey`) call
   `_do_error` with the error's `localizedDescription` (follow the wording
   of #9555, which names the cause for video). For AVFoundationErrorDomain
   -11800, whose description is generic, append `localizedFailureReason`;
   an underlying -1022 becomes "plain http:// blocked by App Transport
   Security; use https:// or allow it in the app's Info.plist
   (NSAllowsArbitraryLoadsForMedia)". A ready stream that stalls
   (`PlaybackStalled`, `NewErrorLogEntry`) is not an error unless it
   fails; log those at debug. AVFoundation turns a stall into
   `FailedToPlayToEndTime` by itself (about 25 s after the buffer ran out
   in SP4). After a failure the item is dead: the next `play()` builds a
   new `AVPlayerItem` from the URL (`replaceCurrentItemWithPlayerItem:`)
   and re-adds the observers.
   Platform notes for the docs: the unbundled Python on macOS refuses
   plain `http://` to named hosts (ATS); `https://`, `localhost` and IP
   addresses work. The iPhone test app wasn't blocked; recheck with a
   release build.
4. iOS: the session category from S3 step 4 is set before the first
   `AVPlayer` play too (SP4 found `SoloAmbient` when SDL3 hadn't opened
   its device).
5. Lifecycle (C9): `unload()` removes every notification observer token,
   unschedules the poll, pauses, calls `replaceCurrentItemWithPlayerItem:`
   with `None`, drops the player, then calls `super()`. Callbacks go
   through `self._post()`. 50 cycles against a local HTTP server: no
   observer left registered (count the tokens) and no event after
   `unload()`.
6. Test with `spikes/SP4/stream_server.py` (progressive MP3, HLS on
   demand and live, 404, `/drop` or `--auto-drop`; on the iPhone use the
   Mac's LAN address) and the public streams in
   `notes/video-providers/stream-check/` on the `video-provider-notes`
   branch, on macOS and the iPhone: every row of the table above, the
   SP4 cases (refused, 404, unknown host, plain HTTP, live drop, `play()`
   after a failure), plus the S2 behavior tests that apply to streams.
7. Docs: which schemes each platform's provider opens (C6's owner table in
   the module docstring, filled in by both machines' phase 6 PRs).

PR title: "avplayer audio: play http and https streams".

Pushed 2026-12-01: `83f8fe937` on `audio-avplayer-streaming`, stacked on
S3 (`4a5d31aa8`); rebased onto S3 `a4664cb93` (CI test fix) as `44d19fb0b`. Findings and differences from the steps above:

- Threading: every `AVPlayer` call measured under 1 ms on Kivy's thread
  (`playerWithPlayerItem` 0.1-0.9 ms, `play`, `pause`, `seekToTime:`,
  `rate`, `volume` 0.02-0.05 ms, `replaceCurrentItemWithPlayerItem:`
  0.1-0.2 ms), so the stream path doesn't use S3's queue.
- Seeks: `currentTime` keeps the old position for up to ~0.3 s after
  `seekToTime:` on a ready item, so `get_pos()` returns the target until
  the completion handler runs (a rubicon block `(finished: bool)`, on the
  main thread). A superseded seek completes with `finished` NO; replacing
  the item completes a pending one with YES, hence the token. Seeking
  before the item is ready works for on-demand streams, but a live stream
  isn't known to be live until then, so seeks wait for the status. Each
  seek pauses the player; a playing sound resumes from its completion.
- `stop()` only pauses; `play()` seeks to 0 unless the item is fresh. A
  live stream renews its item on `play()` after `stop()` (rejoins the
  live edge). A live stream ignores `rate` (stays 1.0) and mis-seeks, so
  seeks are dropped there.
- The end pauses the player (`actionAtItemEnd`). An end that arrives with
  a seek pending is ignored and the seek's completion restarts playback;
  an end while paused is reported on `resume()` (with the start mark
  cleared so it isn't taken for a damaged-file end).
- `FailedToPlayToEndTime` while stopped only marks the item dead (debug
  log); `on_error` only for a playing or paused sound.
- The status interval needs the main run loop running (an app's window
  does; tests run it themselves). Kivy's Clock holds an event strongly
  until its first call, so a dropped sound is collectable after one
  frame; the `weakref.finalize` on the stream then removes its observers.
- `notaudio.mp3` over HTTP: `AVPlayer` opens it too (length 2.01 s) and
  plays to the end; `_KNOWN_FAILURES` gets the two `http-mp3` entries.
- Behavior suite: new `STREAM` cases (ext `http-mp3`) for every provider
  that declares `http`; 17 of 19 pass for `avplayer` (the two
  `notaudio` cases are known failures), twice in a row.
- Local server (`spikes/SP4/stream_server.py`): MP3 and HLS on demand
  (length, pause without drift, seek, 1.5x, end, loop, restart, unload),
  HLS live (length 0, `get_pos()` 2.0 at the start, stop and play
  reconnect), and errors, each within 0.1 s:
  - 404: "Unable to open the stream: The requested URL was not found on
    this server. (NSURLErrorDomain -1100, NSOSStatusErrorDomain -12938)"
  - refused: "... Could not connect to the server. (NSURLErrorDomain
    -1004)"
  - unknown host: "... A server with the specified hostname could not be
    found. (NSURLErrorDomain -1003)"
  - `http://example.com`: "... The operation could not be completed
    (AVFoundationErrorDomain -11800, NSOSStatusErrorDomain -1022): plain
    http:// blocked by App Transport Security; ..."
  - live HLS dropped at 4 s: `on_error` at 36.2 s, "The stream failed:
    The network connection was lost. (NSURLErrorDomain -1005)"; `play()`
    after the server came back reconnected and played.
- Public streams: SoundHelix MP3 over https (372.7 s, playing after
  2.2 s, seek to the middle), Apple's bipbop fMP4 HLS (600 s) and Mux's
  test HLS (634.6 s), audio only, both seek; BBC World Service (live,
  length 0); SomaFM's Icecast MP3 is endless but `AVPlayer` reports a
  length of 67,111 s (an estimate from the headers), so it's treated as
  on demand. Documenting that isn't worth it; noted here.

iPhone run 1 (2026-12-01, wheel from `44d19fb0b`): 146 passed, 4 xfailed,
2 failed, both stream cases. Fixed in `f60fc193b` (pushed; S3 also got
`1a02f1489`, a test-only fix for a leak check that failed 1 run in ~8):

- `test_random_operations[avplayer-http-mp3]`: `play()` on an item at its
  end with a seek to 0 pending. The seek took ~1 s
  (`WhileEvaluatingBufferingRateReason`), and a stale `DidPlayToEndTime`
  processed after the seek's completion ended the sound with `on_eos`
  before it played. Reproduced on macOS (`ios-check` scenario
  `streamdiag`, `scratch/m6_bisect.py`). Now every native seek pauses the
  player first and a playing sound starts again from the seek's
  completion, so the player never runs on from the old position or past
  the end. After the fix: restarts move within 0.04-0.2 s and the final
  play ends at 1.3 s (it ended at 2.1 s, or never, before). A check on
  the position to ignore stale ends was rejected: progressive MP3
  durations are estimates, so it could ignore real ends.
- `test_pause[avplayer-http-mp3]`: a stream takes ~0.18 s to start on the
  iPhone (0.13-0.18 s on macOS), so 0.3 s after `play()` the position was
  0.12. The test now waits up to 1 s for the position to move after
  `play()` and `resume()`, for every provider.
- An item's `duration` is indefinite (flags 0x11) until it's ready, so
  `is_live()` was True for every stream while it opened: `seek()` then
  was dropped and `play()` after `stop()` reconnected. `is_live()` now
  needs `readyToPlay`.
- rubicon's `register_encoding` uses `setdefault`: if the app (or rubicon
  itself, for a `CMTime` it has already returned) registered `{?=qiIq}`
  first, our class is ignored and rubicon rejects our instances
  ("expected CMTime instance instead of CMTime"). `_objc()` now takes the
  registered type from `ctype_for_encoding`, builds it positionally and
  reads the flags by the third field's name; a test registers a class
  with other field names first.

iPhone run 2 (wheel from `2546612a9`): 147 passed, 4 xfailed, 1 failed:
`test_random_operations[avplayer-flac]`, a false "Playback ended after
0.09 s of 1.00 s; the audio data may be damaged" on the final `play()`.
An S3 bug, also on macOS (1 in ~40). Traced: the native player reported
a successful end 11 ms after `play()` from 0. Reproduced without Kivy
(`scratch/s3_flac_end.py`): pause a FLAC player, set `currentTime` to 0,
`play()` ends at once in 3 of 40 trials; calling `stop()` before the
rewind, 0 of 40; MP3 never. S3's `_apply()` now calls `stop()` for a
stop target whenever the player is playing or `currentTime > 0`
(`177e622a9` on #9574, cherry-picked to M6). The stress test then passed
96 of 96. Earlier runs 2 and 3 stalled because the phone locked; the
`ios-check` app now sets `idleTimerDisabled`.
CI on #9574 then failed `test_pause` for four `avplayer` file types on
macos-latest (0.11-0.14 s after 0.3 s): S3 got M6's wait for the start
(`f22100b06`). Cherry-picking that onto M6 took S3's whole file in the
conflict and dropped the stream cases; `7d6362d95` restored them.

iPhone run 3 (same wheel): 148 passed, 4 xfailed. Draft PR
[#9577](https://github.com/kivy/kivy/pull/9577) opened 2026-12-01.
