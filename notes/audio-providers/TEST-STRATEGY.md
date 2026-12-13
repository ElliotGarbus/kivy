# Audio test strategy review

Started 2026-12-12, after the provider work. Question: does CI gate on the
right audio checks, and is the suite robust on shared runners?

Short answer: CI gates on two kinds of check that need different handling.
Correctness checks (events, state, errors, unload) belong in CI and should
be made immune to runner stalls. Timing checks (how fast a provider starts,
ends, seeks or opens a file) on a shared runner time the runner, not Kivy;
they leave CI entirely and run only on real hardware. The gap that leaves is
written down in P3. Some CI coverage is also lost silently today: providers
that skip instead of fail.

**Status (2026-12-13).** Every proposal is in a PR:

| Step | PR | State |
|---|---|---|
| P2 + P4: stall-proof waits, no silent skips | kivy/kivy#9619 | merged |
| GStreamer 4472 skip for `test_unload_cycles` (section 7) | kivy/kivy#9615 | merged |
| P5: CI configuration | kivy/kivy#9621 | merged |
| P6: clean-up, `test_audio.py` removed | kivy/kivy#9620 | merged |
| Media Foundation URL test fix (section 8) | kivy/kivy#9623 | merged |
| Media Foundation docs: unanswered URLs block their host (section 8) | kivy/kivy#9626 | open, needs review |
| P3: timing checks on hardware only | kivy/kivy#9627 | open, needs review |
| P7: one format per provider, every format when audio changes | kivy/kivy#9628 | draft on #9627 |

Still waiting: the GStreamer 1.28.10 pin bump, until PyPI has Windows
wheels (only `macosx_10_13_universal2` on 2026-12-13).

## 1. What CI runs today

Real playback in CI, per job (master, run of 2026-12-12):

| Job | `sdl3` | platform provider | `gstplayer` | `ffpyplayer` |
|---|---|---|---|---|
| Windows 3.11-3.14 | plays (dummy driver) | `mediafoundation`: **skipped**, no device ("did not open the file within 2 s") | plays | not installed |
| Ubuntu 3.13 | plays (dummy driver) | none | plays | xfail, not run (`_KNOWN_CRASHES`) |
| Ubuntu 3.14 | **no audio at all** (`KIVY_TEST_AUDIO=0`) | none | unit tests only | none |
| macOS (4 jobs) | plays (dummy driver) | `avplayer` plays (S3's xfails) | not built | xfail, not run |
| Android, iOS | mocks only (`test_audio_android.py`, `test_audio_avplayer.py`) | | | |

Notes:

- `SDL_AUDIO_DRIVER=dummy` makes `sdl3` play in real time with no device,
  so the default provider is covered on every desktop job. Good.
- Ubuntu 3.14's `KIVY_TEST_AUDIO=0` carries a stale TODO ("once ffpyplayer
  works with Python 3.14"). `ffpyplayer` is now `_KNOWN_CRASHES` in the
  behavior suite and `sdl3` is first, so the reason no longer applies.
- `mediafoundation` never plays in CI. Its behavior coverage is the Windows
  machine only. That is fine if it's deliberate and written down.
- Windows uses the default `fail-fast: true`: one flaky audio test cancels
  the other three Python versions mid-run (PR 9607), hiding their results.
  macOS already sets `fail-fast: false`.

## 2. The checks, by kind

The 8 files: `test_audio_contracts.py` (60 tests, fakes, never skipped),
`test_audio_provider.py` (27, selection API), `test_audio_android.py` (31,
fake jnius), `test_audio_avplayer.py` (13, mostly fakes), the provider files
`test_audio_gstplayer.py` (9) and `test_audio_mediafoundation.py` (12), the
legacy `test_audio.py` (7) and `test_audio_behavior.py` (18 tests, each run
per provider and format).

Every wall-clock dependency is in the last four. Classified:

**A. Correctness, already robust.** Waiting longer only helps, or nothing
waits: `test_stop_when_stopped`, `test_notaudio`, `test_volume_pitch`,
`test_unload_playing`, `test_unload_loaded`, `test_source_change_*`,
`test_damaged`, `test_restart*` (since 22c47c891 times from the restart),
`test_seek_paused`.

**B. Correctness, with a stall-sensitive step.** The rule checked is
Kivy's, but one step has a deadline a stalled runner can miss:

| Check | Deadline | What a stall does |
|---|---|---|
| every load of a good file (all tests; 50 per format in `test_unload_cycles`) | provider load timeout, 2 s (`gstplayer`, `mediafoundation`) | `SoundLoadError` -> failure (PR 9607, master 2026-12-06) |
| `test_source_notaudio` | `on_error` within 1.0 s | failure |
| `test_pause` | position > 0.2 within 1.2 s; moves within 1 s of resume | failure |
| `test_loop` | a wrap seen within 2.5 s | failure |
| `test_play_to_end` | `wait_for` stop within 3 s | failure (before the duration check even runs) |

**C. Timing: measures the provider and the machine.**

| Check | Bound |
|---|---|
| `test_play_to_end` duration | end between 0.7 s and 2.0 s after `play()` |
| `test_seek_playing` | position within 0.1 s of the target after 0.15 s |
| `test_pause` | position steady within 0.05 s over 0.3 s paused |
| `test_audio.py` `AudioSDL3TestCase` loop tests | fixed `time.sleep()` then state checks |
| `test_audio.py` `test_length_*` | length within 1 % |
| `test_audio_gstplayer.py`, `test_audio_mediafoundation.py` `test_url_load_returns_at_once` | URL load under 1 s |

**D. Silent coverage loss: skips that should be failures in CI.**

- `test_audio_behavior.py` `_why_cannot_play`: if no format reaches
  position > 0 within 1 s, the provider is skipped **for the whole
  session**. A stall during that one probe turns every behavior test for
  that provider (18 per format) into a skip, and the job stays green.
- `test_audio_gstplayer.py` `load` fixture: any `SoundLoadError`, a load
  timeout included, is a skip ("GStreamer cannot play here").
- `test_audio.py` `AudioSDL3TestCase.play`: skips if the sound isn't
  playing.

These are right on a developer machine without a device. In CI, where we
know which providers play, they hide both flakes and real breakage.

**E. Dead or duplicate.** `test_audio.py` `AudioGstreamerTestCase.make_sound`
imports `audio_gstreamer`, which no longer exists, and nothing calls it: the
class reruns `AudioTestCase` unchanged through `SoundLoader`. `AudioTestCase`
itself (length via the default provider) is covered by `test_load` for every
provider. The SDL3 cases predate S4 and overlap `test_loop`/`test_damaged`.

## 3. CI history

Scanned the last 500 runs of each test workflow (Windows, Ubuntu, macOS;
2026-11-11 to 2026-12-12): every failed run, plus the failed first attempts
of runs that were re-run. A failure counts as a flake when the branch didn't
cause it: it hit one job, or code the branch doesn't touch, and passed on
re-run or elsewhere. Failures from work in progress on the branch itself
(missing imports, strict XPASS after a fix, avplayer streaming on its own
branch) are left out.

**Re-runs hide most flakes.** A re-run that passes replaces the run's
conclusion, so a list of failed runs misses them. 10 of the 13 flakes below
were visible only in first attempts.

Flakes since the behavior suite merged (2026-12-05, plus 2026-12-04 on a
stacked branch):

| Date | Job | Test | What happened | Kind (section 2) | Status |
|---|---|---|---|---|---|
| 12-12 | Windows 3.14 (PR 9607) | `test_unload_cycles[gstplayer-aac]` | `SoundLoadError`: didn't open in 2 s | B, load | open |
| 12-12 | Windows 3.11 (`resvg-svg-providers`) | `test_unload_cycles[gstplayer-opus]` | same | B, load | open |
| 12-10 | Windows 3.12 (`feat/ime-composition-range`) | `test_unload_cycles[gstplayer-m4a]` | same | B, load | open |
| 12-06 | Windows 3.14, **master** | `test_restart_from_pause[gstplayer-mp3]` | same | B, load | open |
| 12-04 | Windows 3.14 (avplayer branch) | `test_loop[gstplayer-mp3]` | no wrap seen within 2.5 s | B | open |
| 12-09 | Windows 3.13 (`feat/ime-composition-range`) | `test_audio_mediafoundation.py::test_url_failure_dispatches_on_error` | no `on_error` for a 404 within 10 s (normally 0.1 s) | **investigate**: a 10 s wait is not a runner stall; possibly a real miss | open |
| 12-09 | macOS-26, **master** | `test_restart_from_pause[sdl3-wav]` | position 0.534 > 0.2 | C | fixed (22c47c891, same day) |
| 12-09 | macos-latest 3.14 (`feat/ime-composition-range`) | `test_restart[avplayer-m4a]` | position 0.297 > 0.2 | C | fixed (22c47c891) |
| 12-06 | macos-latest 3.14 (avplayer branch, both attempts) | `test_play_to_end[avplayer-mp3]` | ended 2.05 s after `play()`, bound 2.0 | C | open |
| 12-06 | macos-latest (two branches) | `test_audio.py::AudioSDL3TestCase::test_turning_loop_off_lets_the_sound_end` | still playing after a fixed `sleep` | C, legacy | open |
| 12-12 | macos-latest 3.14 (`fix-9609-android-audio-without-clock`) | `test_audio.py::AudioSDL3TestCase::test_loop_continues_past_the_end` | position 1.393 after a fixed `sleep`: no wrap yet | C, legacy | open |
| 12-06 | Windows 3.13 (`audio-sdl3-contract`) | `test_audio_android.py::...test_media_usage_and_music_content` | fake handler thread not yet running | mock race | fixed (#9590) |

Before the suite: 11-24 master, Windows, `test_audio.py::AudioTestCase::test_length_playing`
(length 0 while playing).

What this says:

- About 1.5 flaky audio failures a day across the three workflows, on
  branches that have nothing to do with audio. That is the cost the user
  noticed.
- **`gstplayer` load timeout: 4 of 10 open**, 3 of them in
  `test_unload_cycles` (50 loads per format). Not stalls, as first
  thought: a GStreamer deadlock fixed in 1.28.10 (section 7).
- **Legacy `test_audio.py`: 3 open** (plus the 11-24 one). P6 deletes them.
- **Category B waits other than load: 1** (`test_loop`). P2 fixes it.
- **Category C: 1 open**, 2 fixed by adjusting the bound. Taking C out of
  CI (P3) ends this cycle of widening bounds one by one.
- **One possibly real bug**: Media Foundation missing a 404 for 10 s.
- No Ubuntu audio flakes: Ubuntu 3.13 runs `sdl3` and `gstplayer`, and 3.14
  runs no audio at all. Windows (`gstplayer`) and macOS (`sdl3`/`avplayer`
  on slower runners) carry all of them.
- With `fail-fast: true`, the PR 9607 flake also cancelled the other three
  Windows jobs mid-run.

### For comparison: how SDL tests audio (checked 2026-12-12)

From `libsdl-org/SDL` `test/` and `libsdl-org/SDL_mixer` `test/` on main:

- SDL's CI runs one test program, `testautomation` (ctest, 120 s limit),
  with `SDL_AUDIO_DRIVER=dummy`. Its audio part checks the API and the
  maths: subsystem init/quit per driver, device open/close and enumeration,
  stream creation, bad arguments, and format conversion and resampling
  accuracy on generated sine waves (error bounds on computed buffers). None
  of that depends on wall-clock time.
- Its one real-time playback check (`audio_pauseUnpauseAudio`: wait up to
  1 s for the callback, pause, check no more callbacks) is disabled with
  `#if 0` and a FIXME.
- Playback on real devices is left to interactive programs run by people
  (`testaudio`, `testmultiaudio`, `testaudiohotplug`, `testaudiorecording`).
  SDL_mixer has only interactive programs (`testmixer`, `testaudiodecoder`,
  `testspatialization`), no automated tests.
- The dummy and disk drivers take a timescale (`SDL_AUDIO_DUMMY_TIMESCALE`,
  `SDL_AUDIO_DISK_TIMESCALE`, default 1.0, real time); the disk driver
  writes what was played to a file (`SDL_AUDIO_DISK_OUTPUT_FILE`).

What it means here:

- It backs P3: SDL keeps real-time checks out of CI altogether, and tests
  devices by hand. Kivy's behavior suite already goes further than SDL in
  CI (it plays in real time to the dummy driver); P2 and P4 make that
  part stall-proof instead of dropping it, since its rules (events, state,
  errors, unload) are Kivy's own.
- Kivy's equivalent of SDL's clock-free tests is `test_audio_contracts.py`
  (fake providers, fake clock). A rule that can be checked there should be,
  with the behavior suite as the integration check per provider.
- A timescale above 1 would not speed up the `sdl3` tests: `_ended_early`
  reports a sound that ends in under 10 % of its length as damaged.
- Possible later addition, not proposed now: the disk driver could check
  *what* `sdl3` played (samples, volume 0 is silence), independent of when.

### For comparison: how GStreamer tests itself (checked 2026-12-12)

From the `GStreamer/gstreamer` GitHub mirror of main (`.gitlab-ci.yml`,
`ci/scripts/test.sh`, `subprojects/gst-devtools/validate/launcher/`;
gitlab.freedesktop.org refuses automated reads):

- Tests run on Linux only (Fedora containers): `check fedora` runs the
  unit tests (`check.gst*`), `integration testsuites fedora` runs the
  GstValidate media tests in 9 parallel parts. The Windows (MSVC, MinGW,
  cross) and macOS jobs build and run `gst-inspect-1.0 --version`; they run
  no tests. So nothing upstream exercises `playbin3` on Windows in CI.
- Playback tests use fake sinks, never a device:
  `fake{audio,video}sink sync={needs_clock}`, with `sync` true only for
  scenarios that need a running clock. Unit tests use GstCheck and its
  harness and test clock.
- Timeouts: every test's timeout is multiplied by `--timeout-factor`, 2 in
  CI (`TIMEOUT_FACTOR: "2"`). The same idea as P2's CI factor.
- Flaky tests are listed per test with a reason, almost always an issue
  link: `BLACKLIST` (skipped; e.g. two system-clock stress tests, "flaky
  under high server load"), `CI_BLACKLIST`, `VALGRIND_BLACKLIST`, and
  `KNOWN_ISSUES` (expected failures, `'sometimes': True`, or
  `"max_retries": 1` for one test). `--check-bugs` makes CI check the
  linked issues, so a fixed bug whose test is still listed is noticed.
- The integration suite also runs with `--retry-on-failures`: a test that
  fails is rerun once, alone, after the others; a pass then counts as a
  pass, and its logs are kept in `flaky_tests/`. The unit tests get no such
  rerun, only the per-test `max_retries`.
- An integration variant that isn't trusted yet (`playbin3 integration`)
  runs with `allow_failure: true` instead of gating.
- Job-level `retry: max 2` is for infrastructure only
  (`runner_system_failure`, `stuck_or_timeout_failure`, ...), never for a
  test failure.
- Every run uses `--shuffle`, `--dump-on-failure`, `PYTHONFAULTHANDLER`,
  xunit output and logs kept as artifacts for 14 days.

What it means here:

- GStreamer's own CI never runs playback on Windows, so a Windows-only
  `playbin3` problem under rapid create/destroy (section 7) is something
  upstream CI would not catch; Kivy's suite is the first place it shows.
- The CI timeout factor matches upstream practice (they use 2, P2 uses 5).
- Their per-test known-issue list with an issue link is the model for
  `_KNOWN_FAILURES`; `--check-bugs` is worth copying in spirit: each entry
  names an issue, so a fixed one can be found.
- Their rerun-once-alone for the integration suite is the one thing Kivy
  doesn't do. It isn't proposed: a rerun hides a provider bug like the
  Windows load hang, which a retry would have turned into a pass.
- Fake sinks in CI: Kivy can't swap the sink from a test without changing
  the provider, and the real default sink is what users get. Not proposed.

### P1. A longer load timeout in CI, set by the tests (dropped 2026-12-12)

Dropped after section 7: the 4 load timeouts it was meant for are a
GStreamer deadlock (issue 4472), which failed at a 10 s limit on the fork
just as at 2 s. No other observed failure needs it. The fix is the
GStreamer 1.28.10 pin. The original proposal, kept for the record:


The load timeout is not a timing check: nearly every behavior test loads a
file first, and a runner stall past the provider's limit fails a
correctness test (4 of the 10 open flakes). So CI needs a longer limit even
with timing checks gone. It doesn't need a public setting:

- Only `gstplayer` (`_LOAD_TIMEOUT = 2.0`, a Python module constant) and
  `mediafoundation` (`cdef int _LOAD_TIMEOUT_MS = 2000`) have one, since
  both open files asynchronously and wait in `load()`.
- `mediafoundation` never plays in CI (no audio device), so only
  `gstplayer`'s limit matters there.
- A fixture in `test_audio_behavior.py` and `test_audio_gstplayer.py`
  raises `audio_gstplayer._LOAD_TIMEOUT` to 10 s when `CI` is set
  (`monkeypatch`). No change to provider code; Kivy's tests already reach
  into provider internals (`_audiotrack`, `_gstplayer._players`).
- No user need is known: a `gstplayer` load takes about 0.13 s on the
  Windows machine (50-cycle measurement, 2026-12-12) against the 2 s limit,
  and nobody has reported hitting it.

### P2. CI gates on correctness, with stall-proof waits (tests)

- One helper for "wait for a condition", with its timeout multiplied under
  `CI` (for example x5). A long timeout costs nothing when the condition
  comes on time; it only matters when the runner stalls. Applies to every
  row of table B. Fixed waits that check something does *not* happen stay
  as they are.
- Category C leaves CI (P3). `test_play_to_end` keeps its event-order
  check in CI and moves its duration bounds.

### P3. Timing checks run on hardware only (decided 2026-12-12; kivy/kivy#9627)

**As built (2026-12-13).** Whole tests aren't marked; each timing check is
split, so the correctness half stays in CI:

- `test_play_to_end` keeps "the end isn't early", timed from before
  `play()` (a stall only makes the sound seem longer); `test_timing_end`
  checks the end within `LATE_END`.
- `test_pause` allows a paused position to drift 0.15 s (a playing sound
  moves 0.3 s); `test_timing_pause` checks 0.05 s.
- `test_seek_playing` checks state and events only; `test_timing_seek`
  checks the position within 0.1 s after 0.15 s. Where a seek lands is
  checked in CI by `test_seek_paused`, where the position can't move by
  itself.
- `test_seek_paused` checks the position never goes back after `resume()`,
  instead of reading it once after a fixed 0.05 s.
- `audio_timing` in `kivy/tests/audio_common.py` is a `skipif`: it skips
  unless `KIVY_TEST_AUDIO_TIMING=1`, with the reason "timing check: run
  with KIVY_TEST_AUDIO_TIMING=1 on a machine with an audio device".
- `avplayer`: `test_timing_pause` is in `_KNOWN_FAILURES` (its `pause()`
  does nothing); `test_timing_end` passes for it (`state` goes to `stop`
  at the end, without `on_eos`), so no entry. Checked on a macOS runner
  with `--runxfail` and on the Mac.
- Runs with `KIVY_TEST_AUDIO_TIMING=1`: Windows machine, all 51 timing
  cases pass; Mac (M5 Pro, macOS 26.7.3) sdl3 88/88 after rebuilding a
  stale `audio_sdl3` module (built before #9573, it failed every pause and
  `on_eos` test), avplayer as listed.
- Telling contributors: `CONTRIBUTING.md` has an "Audio tests" section on
  `KIVY_TEST_AUDIO`, `KIVY_TEST_AUDIO_REQUIRE`, `KIVY_TEST_AUDIO_FORMATS`
  and `KIVY_TEST_AUDIO_TIMING`; P7's CI step adds a notice to runs that
  change `kivy/core/audio_output/`. Decided 2026-12-13: no PR template
  line (the template is the maintainers' merge checklist), and the timing
  tests stay opt-in, not on by default when `CI` is unset.
- The URL tests' `< 1 s` load check (`test_url_load_returns_at_once`,
  gstplayer and mediafoundation) stays in CI (decided 2026-12-13); revisit
  only if it fails there.

The plan as proposed:


- Mark category C `@pytest.mark.audio_timing`. Skipped unless
  `KIVY_TEST_AUDIO_TIMING=1`. No CI job sets it: not on PRs, not on a
  schedule, not as a manual workflow. On a shared runner these checks time
  the runner, and the results mean nothing.
- Run them on the Windows machine, WSL2, the Pi 5 and the Mac before an
  audio PR merges (the plans already record these runs by hand).
- Keeping timing checks out of CI loses no bug-finding: the real race CI
  flakes found (S3 `73e5a7e85`, the stale `avplayer` end report found by
  `test_random_operations`) failed a correctness check (`on_error` against
  `on_eos`), which stays in the gate. No timing bound has caught a bug in
  CI; they have only been widened.

**What CI does not check** (the gap, accepted):

- How fast any provider starts, ends, seeks, pauses or opens a file. A
  latency regression shows up only in hardware runs or user reports.
- `mediafoundation` playback at all: Windows runners have no audio device.
  Its unit and URL tests run; its behavior suite runs on the Windows
  machine only.
- `android` and `avplayer` on devices: CI runs fakes (`test_audio_android.py`,
  most of `test_audio_avplayer.py`); `avplayer` plays on macOS runners,
  never on iOS. Device runs are the Pixel 8a and the iPhone.
- `ffpyplayer`: listed in `_KNOWN_CRASHES`, never run.

### P4. No silent skips in CI (tests and CI)

- `KIVY_TEST_AUDIO_REQUIRE` (comma-separated provider names), set per job:
  Windows `sdl3,gstplayer`; Ubuntu `sdl3,gstplayer`; macOS
  `sdl3,avplayer`. A required provider that can't play fails instead of
  skipping, in `_why_cannot_play`, the `test_audio_gstplayer.py` fixture and
  `AudioSDL3TestCase`.
- The probe retries once before deciding a provider can't play (a stall in
  the probe shouldn't decide the session).

### P5. CI configuration

- Windows and Ubuntu: `fail-fast: false`, so one failure doesn't cancel the
  other jobs.
- Ubuntu 3.14: drop `KIVY_TEST_AUDIO=0` and its stale TODO (check one run
  first).
- A short note in the test docs (module docstring of
  `test_audio_behavior.py`) listing P3's gap, so it is visible upstream and
  not only in these notes.

### P6. Clean-up

- Remove `AudioGstreamerTestCase` (dead) and `AudioTestCase` (covered by
  `test_load`).
- Move the `AudioSDL3TestCase` cases that S4's behavior tests don't cover
  into `test_audio_behavior.py` or a `test_audio_sdl3.py`, then delete
  `test_audio.py` (`sample1.ogg` stays: `test_audio_provider.py` uses it).
- Drop the local `fix-unload-cycles-load-timeout` branch (a retry that P1
  and P2 replace).

### P7. Gate on Kivy's interface; check the format matrix on dependency changes (proposed 2026-12-12; Q3 decided; draft kivy/kivy#9628)

**As built (2026-12-13).**

- `GATE_FORMATS = ('mp3', 'wav')`: each provider plays the first it
  claims. Extra cases: `_GATE_EXTRA` (`test_load[*-aac]`) and the
  `_ERROR_REQUIRED` rows of `test_damaged`.
- `KIVY_TEST_AUDIO_FORMATS`: `all`, or a list such as `m4a,aac`
  (`formats_wanted()` in `audio_common.py`).
- `.ci/audio_formats.sh`, a step before "Test Kivy" in the Windows, Ubuntu
  and macOS test workflows, lists the changed files with `gh api` (pull
  request files; for a push, a compare with `github.event.before`, or with
  the default branch for a new branch) and sets
  `KIVY_TEST_AUDIO_FORMATS=all` when any matches:
  `kivy/core/audio_output/`, `test_audio_behavior.py`, `audio_common.py`,
  `audio_fixtures/`, `pyproject.toml`, `tools/build_{linux,macos}_dependencies.sh`,
  `.ci/{audio_formats,ubuntu_ci,osx_ci}.sh`, `.ci/windows_ci.ps1`, and the
  three test workflows. If it can't list them, every format. Provider code
  was added to the proposal's dependency-only filter: audio PRs get the
  full matrix, unrelated PRs the gate.
- A change under `kivy/core/audio_output/` also gets a `::notice` asking
  for the timing checks on real hardware.
- Duplicates removed: `test_audio_provider.py`'s
  `test_registration_follows_kivy_options` (the `test_audio_contracts.py`
  version is general) and `test_audio_mediafoundation.py`'s
  `test_provider_configs_order` (`test_audio_provider.py` checks the whole
  order).
- Windows machine: the behavior file collects 73 cases instead of 375
  (about 1 min instead of 5); `all` passes 317, skips 58 (51 timing, 7
  deadlock). As CI: 63 passed, 10 skipped. The script, tried on real PRs:
  #9626 every format with the notice, #9627 every format, #9601 the gate.

The proposal:


Why: the behavior suite runs its 18 scenarios for every provider and
format (gstplayer 7 formats, sdl3 5, mediafoundation 5: 306 tests on the
Windows machine, about 216 per Windows CI job). What Kivy adds is the same
for every format: native signals mapped to `on_play` / `on_eos` /
`on_stop` / `on_error`, restart and pause rules, volume, pitch and loop
passed through, unload. Whether m4a seeks within 0.1 s or opus reports its
length is the decoder's job (GStreamer, SDL_mixer, Media Foundation,
AVFoundation). The format dimension multiplies real-time tests, and with
them flake exposure, without testing more Kivy code.

What the audio tests check today, by owner:

| Area | Files | Kivy's logic? | Real audio, real time? |
|---|---|---|---|
| Provider order, routing, fallback, URL schemes, extension tables | `test_audio_contracts.py`, `test_audio_provider.py` | yes | no (fakes, fake clock) |
| `Sound` state machine, events, lifecycle, damaged-data rules | `test_audio_contracts.py` | yes | no |
| Adapter specifics: polling while playing, dropped sounds released, async URL loads, error mapping, seek/start races | `test_audio_gstplayer.py`, `_mediafoundation.py`, `_avplayer.py`, `_android.py` | yes | partly (Android: all fakes) |
| Behavior scenarios x every format | `test_audio_behavior.py` | the scenarios yes, the formats mostly no | yes |

Counterpoint, kept in the proposal: this "duplicate" testing found
GStreamer issue 4472 (section 7), which GStreamer's own CI could not
(no playback on Windows). What Kivy uniquely checks is not the decoders in
general but the binaries it ships (the 1.28.9 PyPI wheels, Kivy's SDL3
build and its decoder DLLs) on the platforms it supports. Worth checking,
but as a check of the shipped dependencies, not on every unrelated PR.

Proposal:

1. **Every PR gates on Kivy's interface.**
   - All fake-based tests (`test_audio_contracts.py`,
     `test_audio_provider.py`, `test_audio_android.py`, the fake parts of
     the provider files): unchanged.
   - The behavior scenarios with one format per provider, which checks
     each adapter end to end. mp3 is a candidate: every provider plays it,
     it goes through a decoder plugin (SDL_mixer's mp3 decoder,
     GStreamer's parsebin, the path of the deadlock), so
     `test_unload_cycles` still stresses the real pipeline.
   - The format-specific Kivy logic as named tests, not as a matrix:
     raw AAC's length estimate (`test_load[*-aac]` for gstplayer and
     mediafoundation), and the damaged files a provider must report
     through `on_error` (`_ERROR_REQUIRED` rows only).
   - About 36 real-time behavior tests per Windows CI job instead of about
     216; the provider files' real-device tests stay as they are.
2. **The full format matrix is a check of the shipped dependencies.**
   `KIVY_TEST_AUDIO_FORMATS=all` (default: the gate formats) runs every
   provider x format, including `test_unload_cycles` for each. It runs:
   - in CI, as a path-filtered job (Q3, decided 2026-12-12): on a push
     or PR that changes an audio dependency file. Candidates for the
     filter: `pyproject.toml` (the `gstreamer-*` and `kivy_deps.sdl3`
     pins), `tools/build_linux_dependencies.sh` and
     `tools/build_macos_dependencies.sh` (SDL3 / SDL_mixer versions and
     decoders), `.ci/windows_ci.ps1` and `.ci/ubuntu_ci.sh` (how GStreamer
     is installed), and the job's own workflow file. It runs
     `KIVY_TEST_AUDIO_FORMATS=all` on the same platforms as the gate. A
     `pyproject.toml` filter also fires on unrelated edits of that file;
     acceptable, since such edits are rare and the job is a few minutes;
   - with P3's hardware runs, before a release.
3. **Fold the literal duplicates.**
   - `test_registration_follows_kivy_options` is in both
     `test_audio_provider.py` and `test_audio_contracts.py`; keep one.
     `test_provider_configs_order` is in `test_audio_provider.py` and
     `test_audio_mediafoundation.py`: check whether both are needed.
   - The legacy `AudioSDL3TestCase` tests repeat behavior scenarios with
     fixed sleeps; they are every macOS failure of the fork runs (section
     6 follow-up). P6 deletes them; P7 makes that urgent.

Not proposed: running the audio integration tests on one Python version
per OS. The adapters don't change with the Python version, but with one
format per provider the cost is about a minute per job, and the Cython
providers are built per version.

What is lost: a decoder regression in the shipped binaries between pin
changes. The binaries only change with the pins, which is when the full
matrix runs.

Q3 (decided 2026-12-12): a path-filtered job. Path filtering was
rejected for timing checks because such a job still times the runner;
the full format matrix is a compatibility check of the shipped binaries,
so that reason doesn't apply. Setting `KIVY_TEST_AUDIO_FORMATS=all` by hand
in the PR was the alternative, rejected as easy to forget.

### Rejected

- **Retrying failed tests** (`pytest-rerunfailures`): hides real
  intermittent bugs, like the `avplayer` end report race.
- **Timing checks in CI in any form** (decided 2026-12-12): a scheduled
  job nobody watches goes red and stays red, and points at a week of
  commits; a manual or path-filtered job still times the runner. See P3.
- **Retries inside individual tests**: covers one test at a time (the
  2026-12-06 failure was in a different test from PR 9607's).
- **Raising the providers' default load timeout**: changes user-visible
  behavior to make CI pass.
- **A public load timeout setting** (`Sound.load_timeout`, or a config
  value; decided 2026-12-12): CI doesn't need one (P1) and no user has
  asked. API Kivy would have to keep. A small change later if users ask, or
  if a test ever needs to change `mediafoundation`'s `cdef` constant.

## 5. Order of PRs

1. P2 + P4, tests only (one PR: the CI multiplier for waits, required
   providers). No provider code changes. P1 dropped (section 7).
   kivy/kivy#9619 (branch `audio-ci-robust-waits`), merged 2026-12-13.
   Alongside: kivy/kivy#9615 skips gstplayer
   `test_unload_cycles` on Windows with GStreamer older than 1.28.10
   (section 7); the 1.28.10 pin bump waits for its Windows wheels
   (Renovate's #9613 and #9614 bump one line each and fail Windows install:
   don't merge). #9615 merged 2026-12-13.
2. P5 (CI only): kivy/kivy#9621, merged 2026-12-13.
3. P3 (marker and env var; no workflow): kivy/kivy#9627, open.
4. P6 (clean-up): kivy/kivy#9620, merged 2026-12-13 (done before P3).
5. P7 (gate formats, `KIVY_TEST_AUDIO_FORMATS`, the path-filtered
   full-matrix job, duplicates): draft kivy/kivy#9628 on #9627's branch;
   rebase onto master and mark ready once #9627 merges.

Open questions (all closed):

- Q3. (Closed 2026-12-12: a path-filtered job; see P7.)

- Q1. (Closed 2026-12-12: no public load timeout setting; see P1.)
- Q2. (Closed 2026-12-12.) Neither S3 (#9574, `origin/audio-avplayer-contract`
  `ad051aa97`) nor M6 (#9577, `origin/audio-avplayer-streaming`
  `410bb85e7`) adds a category C check, so nothing goes behind the
  `audio_timing` marker:
  - S3's `test_random_operations` checks correctness (on_play/on_stop
    pairs, no `on_error`, then a clean play to the end). Its one deadline
    is the final `_play_to_end` wait: category B, covered by P2.
  - M6's HTTP cases wait for `length > 0` within 5 s: category B.
  - Their `test_audio_avplayer.py` real-AVFoundation tests wait on
    condition loops with their own deadlines (2 s, 5 s): category B. P2
    covers these too (see below).

Notes from Q2:

- P2's multiplier applies to every wait-for-condition loop in the audio
  tests, not only the behavior suite's helper: `test_audio_gstplayer.py`
  `_pump`, the loops in `test_audio_mediafoundation.py`, and
  `test_audio_avplayer.py`'s `test_real_*` deadlines. One shared helper
  (for example in `kivy/tests/common.py` or a small `audio_wait` module)
  that all of them use.
- Merge order: the first PR edits `test_audio_behavior.py`, as S3 and M6 do.
  Whichever lands second rebases; the Mac owns S3 and M6, so it goes in the
  hand-off table when the first PR is pushed.

## 6. Verification of the first PR (local, 2026-12-12)

Branch `audio-ci-robust-waits` (on `upstream/master` `c3b408599`, not
pushed yet), Windows machine.

Full runs of every `test_audio*.py`: 489 passed, 2 skipped (macOS only),
both plain and with `CI=true KIVY_TEST_AUDIO_REQUIRE=sdl3,gstplayer,mediafoundation`.

Stall injection with `tools/stall_plugin.py` and `tools/run_stalls.sh`: each
scenario simulates one runner stall at a chosen point. A load stall jumps
the provider's clock while the pipeline makes no progress (sleeping only the
test thread lets GStreamer finish meanwhile, so it reproduces nothing).

| Scenario | Stall | master | branch, no `CI` | branch, `CI` |
|---|---|---|---|---|
| A `test_unload_cycles[gstplayer-wav]` | 3 s in the 10th load | fail: didn't open in 2 s | fail (same) | pass |
| B `test_restart_from_pause[gstplayer-mp3]` | 3 s in the load | fail: didn't open in 2 s | fail (same) | pass |
| C `test_audio_gstplayer.py::test_unload_releases_the_pipeline` | 3 s in the 5th load | fail: didn't open in 2 s | fail (same) | pass |
| E `test_loop[gstplayer-wav]` | 2 s during the wait for a wrap | fail: no wrap seen | fail | pass |
| F `test_play_to_end[gstplayer-wav]` (control) | 3.5 s while playing | fail: ended 3.5 s after `play()` | fail | fail (category C: P3) |
| H `test_load[gstplayer-wav]` | probe fails once | **skip** (every gstplayer test would) | pass | pass |
| I same, `KIVY_TEST_AUDIO_REQUIRE=gstplayer` | probe fails twice | **skip** | error: "gstplayer is in KIVY_TEST_AUDIO_REQUIRE, but: ... nothing plays" | same |
| J `test_required_providers_are_registered`, `REQUIRE=sdl3,nosuchprovider` | none | (test doesn't exist) | fail | fail |

So: master reproduces the CI flakes on demand (A-C give the CI message word
for word); the branch under CI absorbs them; developer machines keep the
short limits (no `CI`: same failures as master); a stalled probe no longer
skips a provider; a required provider that can't play fails loudly.

Not reproducible locally: a stall during a wait for an asynchronous error
(`test_source_notaudio`). `gstplayer`, `sdl3` and `mediafoundation` all
report it before the test starts waiting.

### On real runners (fork, 2026-12-12)

Branch commit 059d4be46 (with P1, since dropped) and master, each plus a
fork-only commit that runs only the audio tests, 3 times per job, in 3
copies of every job (9 audio runs per job): about 270 suite runs per
branch. Unittests workflows enabled for the run, disabled after.

| Platform | Branch (12 / 6 jobs) | Master |
|---|---|---|
| Windows | 4 jobs fail: `test_unload_cycles[gstplayer-aac/m4a/opus]` x4 and once `test_audio_gstplayer.py::test_unload_releases_the_pipeline`, all "didn't open the file in 10 s" | 1 job fails: `test_unload_cycles[gstplayer-opus]`, "in 2 s" |
| Ubuntu | all pass | all pass |
| macOS | 7 jobs fail, only `AudioSDL3TestCase.test_loop_continues_past_the_end` (7) and `test_turning_loop_off_lets_the_sound_end` (9) | 7 jobs fail, the same two tests (7, 11) |

- Windows: the 10 s limit didn't help; that led to section 7 (GStreamer
  deadlock) and P1 being dropped.
- macOS: no behavior-suite or avplayer failure in either branch; the two
  legacy fixed-sleep tests fail in about half the jobs on macOS runners
  (P6, P7).
- Required providers: no job failed for a required provider that couldn't
  play.

## 7. The GStreamer load failures are a GStreamer deadlock (2026-12-12)

The fork runs of section 6's branch on real runners
(`audio-ci-robust-waits-forktest`, `audio-ci-baseline-forktest`, 9 audio
runs per job) failed `test_unload_cycles[gstplayer-aac|m4a|opus]` on
Windows 3 times with "GStreamer didn't open the file in 10 s": the raised
limit, so not a runner stall. Master failed the same way at 2 s.

Diagnosis (fork branch `audio-gst-hang-diag-forktest`, Windows runners,
GStreamer 1.28.9 wheels, `GST_DEBUG=2,GST_STATES:4`, a 50-cycle
load/play/unload loop as in `test_unload_cycles`):

- 12 of 12 jobs froze for good, after 2 to 324 pipelines; no thread logged
  again for 50 minutes. The same loop locally: 6,000 loads, none over
  0.33 s, with and without an audio device.
- Every freeze is at the same step: `urisourcebin`'s `parsebin` going
  READY -> PAUSED, its `typefind` activating. Over 1,319 pipelines,
  `parsebin` was started 1,307 times from `urisourcebin`'s typefind
  streaming thread (all loaded) and 12 times from the thread changing the
  pipeline's state (all 12 deadlocked).
- That is GStreamer issue 4472, fixed by MR 13249 ("urisourcebin: Hold
  parsebin's state lock while unlocking and syncing it", main 53e883a73,
  1.28 branch e02fc4e59, 2026-11-30). `setup_parsebin_for_slot()` unlocks
  `parsebin` and syncs its state from typefind's streaming thread, holding
  typefind's stream lock; a READY -> PAUSED of the bin in between activates
  `parsebin` in pull mode, which waits for that stream lock, while the
  streaming thread waits for `parsebin`'s state lock. Reported on Android,
  1.28.8: about 6 % of starts right after a stop.
- 1.28.10 has the fix, 1.28.9 doesn't. PyPI's newest `gstreamer-*` wheels
  are 1.28.9 (checked 2026-12-12).
- All 4 GStreamer load timeouts in the CI history (section 3) are Windows,
  gstplayer, compressed formats: this bug, not stalls.
- Not pinned down: in the repro the frozen thread is the one calling
  `set_state()` (the app's thread: a frozen app, not an error), while the
  CI tests got their timeout error, so there the colliding state change ran
  on another thread. The same two-lock wait either way.

Consequences:

- For users: on Windows with 1.28.9, a `gstplayer` load can hang for good,
  sometimes freezing the app. The fix is the 1.28.10 pin (already approved
  for work item 5459), when its wheels are on PyPI.
- For P1: no observed failure needs a longer load timeout in CI; the
  failures it was meant for were this deadlock, which no timeout fixes.
  P1 is dropped, and the PR branch no longer raises `_LOAD_TIMEOUT`
  (commit 658e367cc; 405 tests pass plain, 316 with `CI=true` and
  `KIVY_TEST_AUDIO_REQUIRE=sdl3,gstplayer`).
- Upstream CI runs no playback on Windows (section 3, GStreamer
  comparison), and the bug was found on Android; Kivy's 50-cycle test is a
  useful stress test of `playbin3`.

## 8. The Media Foundation URL test timeout: a WinINet connection limit (2026-12-13)

One Windows CI failure (2026-12-09, Python 3.13):
`test_audio_mediafoundation.py::test_url_failure_dispatches_on_error` got
no `on_error` within 10 s for a 404 that normally arrives in 0.2 s.

Found:

- Not a race in the provider: `EngineNotify` sets `errored` before
  `SetEvent(ready)`. A 404 alone took 0.2-0.3 s in 160 loads.
- The whole file, run repeatedly, made the 404 about 2 s late in 7 of 16
  runs. The trigger is the two tests before it
  (`test_url_load_returns_at_once`, `test_soundloader_gives_http_to_mediafoundation`):
  each opens a URL on `silent_server` (accepts, never answers), then
  unloads it.
- `unload()` (`IMFMediaEngine::Shutdown()`) doesn't close a connection
  still waiting for an answer. It stays until the server answers or closes
  it, or until `MFShutdown`, when no Media Foundation sound or video is
  left in the process.
- WinINet, which Media Foundation's HTTP byte stream uses, allows 2
  connections per host (port ignored). Two stuck connections to 127.0.0.1
  block every later URL to 127.0.0.1; on 127.0.0.2 they block nothing; one
  blocks nothing. With the silent server left open and the runtime held:
  no error in 15 s, 18 of 20 runs.
- When the silent server's fixture closes, the stuck connections fail and
  free the slots: about 2 s locally, once more than 10 s on the runner.

Tried in the provider and ruled out:

- Opening the HTTP byte stream through the source resolver in
  `SourceExtension` (`MF_OBJECT_BYTESTREAM`), keeping its cancel cookie,
  and cancelling in `CancelObjectCreation` and before `Shutdown()`. The
  cancel resets the socket at once, but WinINet immediately resends the
  same GET on a new connection, which stayed open more than 3 minutes. The
  404 still blocked in 6 of 10 runs (8 of 10 before). Patch kept in the
  session scratchpad only.
- `MFNETSOURCE_AUTORECONNECTLIMIT = 0` in the resolver's property store:
  no change.
- WinINet's process-wide receive timeout (`InternetSetOption` 6, 4 s): no
  change.
- Raising WinINet's per-host limit process-wide (`InternetSetOption` 73
  and 74, to 10) unblocks it: 0.14-0.19 s in 6 of 6. Not done: it changes
  a setting for all WinINet use in the process and only gives more room.

Outcome:

- kivy/kivy#9623 (merged): `silent_server` listens on 127.0.0.2; the 404
  test was on time in 16 of 16 runs of the file.
- kivy/kivy#9626: the provider's docs say a server that accepts but never
  answers keeps its connection after `unload()`, and that after two such
  URLs every later URL to that host waits.
- A failed load of a file that isn't audio releases the runtime
  (`storage.release()` on every error path); if Media Foundation stays up
  after it, that's inside Windows, not a Kivy leak.
- CI search (2026-12-13): no URL test failure in the 19 still-failed
  Windows and Ubuntu runs since the URL tests were added (2026-12-05).
  Runs re-run to success aren't searchable that way; the 2026-12-09 failure
  was one (passed on attempt 5).
