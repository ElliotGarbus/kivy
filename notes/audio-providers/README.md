# Kivy 3.0 audio providers: notes

Branch `audio-provider-notes` on the fork. Nothing here goes into an
upstream PR.

| File | What |
|---|---|
| `AUDIO-PLAN.md` | The high-level plan: provider matrix, phases, decisions |
| `CONTRACTS.md` | The API and behavior every provider implements (C1-C9), and the open questions (O1-O4) |
| `MOBILE-AUDIO.md` | SDL3 versus native audio on Android and iOS, for the default order; spike SP8 |
| `PLAN-MAC.md` | Shared work (Python, `sdl3`, test suite, docs), macOS and iOS. Steps M0, M1, M2 (only if ffpyplayer is kept), M6, S1-S4 |
| `PLAN-WINDOWS.md` | Windows, Linux, Raspberry Pi and Android. Steps W1-W6 |
| `tools/` | `make_fixtures.py`, `format_probe.py` (M0), `bench_audio.py`, `summarize_audio.py` (from the rubicon spike) |
| `fixtures/` | Test audio for both machines (M0) |
| `results/` | One directory per platform and step, e.g. `results/pi5-w1/` |

## How the two machines work together

- The Mac owns the shared code and Apple; the Windows machine owns Windows,
  Linux, the Pi and Android. Each plan lists the shared files it may touch.
- Contracts first: both machines implement `CONTRACTS.md`. Provider branches
  start from `upstream/master` and test against the Mac's S1 branch by a
  local merge, then rebase when S1 merges.
- Hand-offs (one machine needs something from the other) go in the table
  below. The receiving machine marks them done.
- Before editing this directory: `git pull --rebase`. Edit only the status
  rows your machine owns. Commit and push right away, so the other machine
  sees it.

## Status

| Step | Owner | Branch / PR | Status |
|---|---|---|---|
| M0 fixtures and probe | Mac | `audio-provider-notes` | done 2026-11-30 (`results/macosx-m0/`) |
| SP1 spike: bad files in `sdl3`/`avplayer` | Mac | `audio-provider-notes` | done 2026-11-30, macOS and iPhone (`results/spikes/SP1.md`); O4 closed with W-SP1 |
| SP2 spike: raising from `on_source` | Mac | scratch | done 2026-11-30 (`results/spikes/SP2.md`) |
| SP3 spike: `AVAudioPlayer.play()` off the main thread | Mac | scratch | done 2026-11-30 (`results/spikes/SP3.md`); O3 closed |
| SP4 spike: `AVPlayer` streams through rubicon-objc | Mac | scratch | done 2026-11-30 (`results/spikes/SP4.md`); M6 updated |
| SP8 spike: mobile audio measurements, iPhone half | Mac | `audio-provider-notes` (results only) | done 2026-12-02 (`results/sp8/ios.md`): items 2, 3 and 5; latency and loop gap dropped (defaults decided, C4). 512 sounds at once on both providers; both suspend with the app and resume; silent switch and ducking as the category says. Found that `avplayer` alone stopped other apps' audio (session activated by `prepareToPlay` before the category was set): fixed in S3 `4af53f9fe`, M6 `f778314f9` |
| M1 `sdl3` first (phase 1) | Mac | `audio-sdl3-first`, PR [#9570](https://github.com/kivy/kivy/pull/9570) | pushed 2026-11-30 (`f40d45f44` order, decoder table, docs, tests; `fa973504d` SDL3_mixer 3.2.4 and dr_flac); macOS and iPhone verified (`results/macosx-m1/`, `results/ios-m1/`; on iOS master's `avplayer` can't load, since pyobjus has no cp315 iOS wheel: needs #9530); rebased 2026-12-01 onto master with #9533 (`dd485a3bf`, `e084ac90e`, force-pushed; `results/macosx-m1-rebased/`); `11859b8f1` docstring (iOS background audio); W2 done on every platform, added to #9570's description 2026-12-02; 2026-12-03 squashed into one commit on the same base (`ad597a63c`, same tree as `11859b8f1`, force-pushed); marked ready for review 2026-12-03; merged 2026-12-04 (`e53ea6d86`) |
| S1 contracts in `Sound`/`SoundLoader` | Mac | `audio-sound-contracts`, PR [#9571](https://github.com/kivy/kivy/pull/9571) | pushed 2026-11-30; rebased 2026-12-01 onto master with #9533 (`199b80551` API and contract tests, `6027234ca` migration notes, now subsections of #9533's Audio section; 104 passed, 2 xfailed); 2026-12-02 timing docs (`bb502b944`, `ef82ec4a8`); marked ready for review 2026-12-03 (the other audio PRs, drafts, wait for it to merge); 2026-12-04 rebased onto master after M1: `fad0d8cb8` (the Windows machine's resolution of the `test_audio_provider.py` conflict, adopted as is); merged 2026-12-04 (`b35c6a370`, squashed) |
| S2 shared behavior suite | Mac | `audio-behavior-tests`, draft PR [#9572](https://github.com/kivy/kivy/pull/9572) (stacked on #9571) | pushed 2026-11-30, rebased 2026-12-01 (`ec3ac529b`, stacked on S1; `sdl3` `test_loop` entry removed, fixed by #9533); macOS: 98 passed, 82 xfailed (`sdl3`, `avplayer`); `ffpyplayer` in `_KNOWN_CRASHES` until M2; first CI run failed on Linux and Windows (`gstplayer` runs there; `sdl3` aiff `test_load` with SDL3_mixer 3.2.0), entries added from CI in `4006682b0`, CI green on every job (so the Linux `gstplayer` list matches Windows); `420f977ff` widens `END_TOLERANCE` to 0.6 s when `CI` is set (macOS runners end a 1 s sound up to 0.38 s late, `sdl3` and `avplayer` alike), also on S4 (`19cda2c98`) and S3 (`4a5d31aa8`, cherry-picked); the Windows machine's local `_KNOWN_FAILURES` still to come; `5cf4c8b82` then `200f54a2f` (W4b, contract change 2026-12-02): end up to 0.3 s early and 1 s late, `test_pause` pauses once playback is under way, no per-provider latency; cherry-picked to S3, S4 and M6; macOS unchanged (S2 98 passed, 82 xfailed; S3 175/34; S4 126/54); 2026-12-04 restacked on S1 `fad0d8cb8` as `f714bc224`, `sdl3` aiff entries dropped (M1: 3.2.4 on Linux; aiff only from 3.2.2); macOS with SDL3_mixer 3.2.4, S1+S2 suites 208 passed, 84 xfailed; 2026-12-04 rebased onto master after S1 merged (`9662acea5`), marked ready for review |
| S3 `avplayer` contract | Mac | `audio-avplayer-contract`, draft PR [#9574](https://github.com/kivy/kivy/pull/9574) (stacked on #9572, #9529, #9530) | pushed 2026-12-01 (`c64df0ee2`, on S2 plus #9529 and #9530 cherry-picked); macOS: behavior suite 175 passed, 34 xfailed (32 `sdl3` from S2, 2 `avplayer` `notaudio.mp3`); iPhone: 131 passed, 2 xfailed, session category as `sdl3` (`results/ios-s3/`) ; macOS Intel CI failed `test_real_play_and_stop` (fixed 0.3 s wait), fixed in `a4664cb93`; later fixes: leak test flake (`1a02f1489`), FLAC ending at once after a paused rewind (`177e622a9`, PLAN-MAC M6), `test_pause` start latency on macos-latest CI (`f22100b06`); 2026-12-02 merged master (`4a3543d84`, `migration.rst` heading conflict) and set the iOS session category before `prepareToPlay` (`4af53f9fe`, SP8: it stopped other apps' audio); 2026-12-04 restacked: S1, S2, #9529 (`780d02ff5`), #9530 (`0c35f389a`), S3 `3dfc68b56` (conflicts: M1's decoder table kept where S3 drops `_AUDIO_CATEGORIES`; `sdl3` `test_random_operations` entry kept); 319 passed, 35 xfailed; 2026-12-04 rebased onto S2 `9662acea5` (`e8c9bccc6` #9529, `a5e3cbedb` #9530, `3251e338b`); 2026-12-04 fixed a stale end report (`73e5a7e85`, amended): the player ended, a seek or resume started it again on the queue, then the end report from before the restart arrived on the next frame and gave a false early end (`test_random_operations[avplayer-flac]` on M6's CI); `_apply()` now counts native `play()` calls and `_on_finished` drops a report from an earlier start; the delegate leak test runs the main run loop while it waits (AVFoundation can hold a delegate in a main-queue block); 286 passed, 35 xfailed; `avplayer` `test_random_operations` 5 of 5 |
| S4 `sdl3` contract | Mac | `audio-sdl3-contract`, draft PR [#9573](https://github.com/kivy/kivy/pull/9573) (stacked on #9572) | pushed 2026-12-01 (`ffd888dab`, rebased onto `4006682b0` as `74ecc4ad9`); macOS: behavior suite 126 passed, 54 xfailed (all `avplayer`); fixes a loop freeze on master (damaged FLAC with `loop` on locks SDL_mixer); iPhone: 72 passed (`results/ios-s4/`); 2026-12-04 restacked on S2 `f714bc224` as `65c8bfa71` (uses M1's decoder table, so `OPUS` is in `extensions()`); 238 passed, 55 xfailed; 2026-12-04 rebased onto S2 `9662acea5` (`8a982a3fc`, plus `2c7ce0450` "make __all__ a tuple", carried over from `37b234ff6` pushed that morning) |
| M2 `ffpyplayer` contract (only if ffpyplayer is kept) | Mac | `audio-ffpyplayer-contract` | parked 2026-12-01: the keep decision (#9546) may be weeks away and isn't ours to make |
| M6 Apple streaming | Mac | `audio-avplayer-streaming`, draft PR [#9577](https://github.com/kivy/kivy/pull/9577) (stacked on S3) | pushed 2026-12-01 (`44d19fb0b` plus fixes up to `7d6362d95`); macOS: `avplayer` behavior suite 148 passed, 4 xfailed (17 of the 19 tests over HTTP; `notaudio.mp3` plays over HTTP too), unit and contract tests 166 passed, 1 xfailed; local server cases, live drop and public streams in PLAN-MAC M6; iPhone: 148 passed, 4 xfailed (run 1 found 2 stream failures, fixed); CI fixes `0c70365e6`; 2026-12-02 merged master (`e05dcaf58`), S3's session fix cherry-picked (`587d2c32a`) and the same for streams, at stream open (`f778314f9`); 2026-12-04 restacked on S3 `3dfc68b56` as one commit `aaa6d69ed` (with `8ea72eddc`, schemes table and `Accept-Ranges`, folded in); 361 passed, 37 xfailed; 2026-12-04 rebased onto S3 `3251e338b` (`bd59af8b5`). CI after the earlier restack: macOS `test_random_operations[avplayer-flac]` false early end (a second FLAC rewind path, also S3) and `test_real_unload_cycles_release_the_delegates` (one delegate still alive; M6's copy had no wait at all); fixed in S3 `73e5a7e85` and rebased (`89b37f56e`, M6's stream tests kept in the conflict); 269 passed, 37 xfailed |
| W1 SDL3 formats per platform, O2 measurement | Windows | `audio-provider-notes` | done 2026-11-30, Windows, WSL2, Pi 5 and Android (`results/W1.md`) |
| W-SP1 spike: bad files on Windows, Linux, Pi, Android | Windows | `audio-provider-notes` | done 2026-11-30, Windows, WSL2, Pi 5 and Android (`results/spikes/W-SP1.md`); O4 can be settled |
| SP5 spike: Media Foundation audio-only engine | Windows | scratch | done 2026-11-30 (`results/spikes/SP5.md`) |
| SP6 spike: GStreamer gapless loop | Windows | scratch | done 2026-11-30 (`results/spikes/SP6.md`): W4a loops with segment seek; the `about-to-finish` path for `pitch` 1 was dropped in W4a (2026-12-01) |
| SP7 spike: Media3 load wait across threads | Windows | scratch | done 2026-11-30 (`results/spikes/SP7.md`) |
| SP8 spike: mobile audio measurements, Android half | Windows | `audio-provider-notes` (results only) | done 2026-12-04 (`results/sp8/android.md`, Pixel 8a, Android 17): items 2 and 3, as on the iPhone. `sdl3` played 512 sounds; `android` 40, the 41st `on_error` at `play()` (AudioFlinger out of tracks; MediaPlayer's tracks are the media server's). Background: `sdl3` pauses and resumes where it was; `android` plays on (not muted by Android 17 in 60 s). Kivy's Clock stops in the background even with `SDL_HINT_ANDROID_BLOCK_ON_PAUSE=0` (Kivy's own pause loop), which only keeps `sdl3` playing; so an `android` loop stops after at most two passes in the background (next pass prepared on Kivy's thread; not changed) |
| W2 phase 1 checks | Windows | none | Windows done 2026-11-30 (`results/win-w2/`), step 5 official SDL3 binaries done (`results/W2-official-sdl3.md`); rebased M1 `e084ac90e` on Windows, WSL2, Pi 5 and Android done 2026-12-01 (`results/W2.md`); done |
| W3 `mediafoundation` (phase 3) | Windows | `audio-mediafoundation` | merged 2026-12-05 (`14b678387`); draft PR [#9567](https://github.com/kivy/kivy/pull/9567) 2026-11-30; rebased onto master with #9533 and pitch-change fix 2026-12-01 (`c821b02dd`); passes S2; rebase again when S1 merges (`results/W3.md`); 2026-12-03 stacked on S1 `3a88bbd2b` as `ffbde43ef` (the tightened fixture made CI fail on master without S1's API); 2026-12-04 conflicts with master after M1 merged (#9570): rebased, S1 as `fad0d8cb8` and W3 as `7194b0f88` on `e53ea6d86`, `mediafoundation` registered in M1's platform block and added to M1's order test and docs; contracts, provider, `mediafoundation` and audio tests 120 passed, 2 xfailed; mergeable (hand-off below); 2026-12-04 after S1 merged (`b35c6a370`): rebased onto master as `73e793892`, audio tests 126 passed, 2 xfailed; marked ready for review |
| W4a `gstplayer` contract | Windows | `audio-gstplayer-contract` | draft PR [#9575](https://github.com/kivy/kivy/pull/9575) 2026-12-01 (`7bbc1e347`); passes S2 with no `gstplayer` entries on Windows, WSL2 and Pi 5, and S3's `test_random_operations`; loops by segment seek only (SP6's `about-to-finish` dropped); rebase when S1 merges (`results/W4a.md`); 2026-12-04 after S1 merged: rebased onto master as `4f549c38a` (#9584's copy, which also takes `gstplayer` out of `_NOT_RAISING_YET`), marked ready for review; its `_KNOWN_FAILURES` entries are in S2 #9572, so whichever of the two merges second removes them; 2026-12-05 after #9567 and #9572 merged: rebased onto master `14d59b41c` as `bb523296d` (`migration.rst`: both new subsections kept), with `gstplayer`'s 11 `_KNOWN_FAILURES` entries removed; Windows, every `test_audio*.py` and `test_video_gstplayer.py`: 426 passed, 1 skipped, 36 xfailed; #9584 restacked as `01a537de0` (430 passed); both force-pushed, mergeable; merged 2026-12-05 as `e6d22ef3a` |
| W4b `android` (`MediaPlayer`) contract | Windows | `audio-android-contract` | draft PR [#9576](https://github.com/kivy/kivy/pull/9576) 2026-12-01; 2026-12-02 rebased and stacked on S1 #9571 (`297d807b0`, `26f1c84b7` with `test_audio_android.py`'s fakes updated for the new provider, `8195dbb61` removing `android` from `_NOT_RAISING_YET`), since CI failed on master without S1's `SoundLoadError` (110 passed, 2 xfailed locally); on a Pixel 8a S2 fails only on `MediaPlayer`'s 0.23-0.33 s start latency (hand-off below), all pass with it allowed for; loops with two players (`setNextMediaPlayer`), gapless for wav/flac/mp3/ogg/m4a (`setLooping` loses 0.2-0.3 s); damaged loops give `on_error`; rebase when S1 merges (`results/W4b.md`). 2026-12-03: `MediaPlayer` bug found: a seek 60-90 ms after a new player's first `start()` can leave it silent until reset (early `on_eos`, or no end at all); filed as [593149488](https://issuetracker.google.com/issues/593149488) (`results/mediaplayer-issue-draft.md`, Java repro in `repro/seek-after-start/`). Waiting for the position to move before the first seek avoids it (0/120 broken against 10/120). Fixed in `69dafa569` (players on one `HandlerThread`, one seek at a time, early seeks held): S2 188 passed, 40 xfailed, no `android` failures; 0 of 336 players silent in the seek probe (`results/W4b.md`). 2026-12-04: M6's behavior suite on the Pixel failed `test_pause[android-wav]` in 2 of 4 runs: `MediaPlayer`'s position runs 40-70 ms ahead early in a pass and steps back once at about 0.2 s (18 of 18 plays, `android-check/run_pos.sh`); `get_pos()` now holds the last position read until the player catches up: 207 passed, 40 xfailed, `test_pause` passes in 6 of 6 runs (`results/W4b.md`). Rebased onto master after S1 merged, with that fix, as `d0798bd55` (audio tests 132 passed, 2 xfailed); marked ready for review; 2026-12-05 after #9567 and #9572 merged: rebased onto master `14d59b41c` as `7eb082b33` (`migration.rst`: both new subsections kept; S2 has no `android` `_KNOWN_FAILURES` entries), every `test_audio*.py` 336 passed, 114 xfailed; mergeable; after #9575 merged (conflict on `_NOT_RAISING_YET`, now `{'sdl3', 'avplayer', 'ffpyplayer'}`, and on `migration.rst`, both subsections kept): rebased onto master `0c68b0d31` as `9c824473e`, every `test_audio*.py` 419 passed, 36 xfailed; description's "whichever merges second" note dropped; mergeable; merged 2026-12-05 as `c76c6ec33` |
| W4c `sdl3` contract checks | Windows | none | done 2026-12-01: Windows (0.1.0 and official 3.2.4), WSL2 (3.2.0 and 3.2.4), Pi 5 (3.2.0) and Android (S4 CI wheels, Pixel 8a) (`results/W4c.md`, hand-off below) |
| W4d `ffpyplayer` contract checks (only if kept) | Windows | none | waits for M2 |
| W5 Media3 (phase 5) | Windows | `audio-android-streams` (with W6's `android` part) | decided 2026-12-01: option 2, Media3 for `http(s)` only; `MediaPlayer` keeps local files and `content://`, since W4b's two-player loops are gapless for wav/flac/mp3/ogg/m4a (`setLooping` alone loses 0.2-0.3 s; `results/W4b.md`). Media3 then has no source until `http(s)`, so W5 and W6's `android` branch are one PR ("Android audio: play network streams through Media3"); MIDI stays on `MediaPlayer`, no `media3-exoplayer-midi`. Branch `audio-android-streams`: one commit `6af4feeab` on #9576 `c8f9a8980` (squashed 2026-12-03, same tree as `2ae5dfc02`); ExoPlayer now runs on the players' thread instead of the UI thread. Decided 2026-12-03: `http(s)` is Media3 only, no `MediaPlayer` fallback (one stream path; `MediaPlayer` would need `prepareAsync`, gives coarse errors, no DASH, and has the Pixel stream drop-outs of Android issue 394350446). Without Media3, `schemes()` leaves out `http(s)`; the migration notes and the packaging guide say which dependency to add, and the provider logs that once at info. Full S2 on the Pixel 8a with Media3: 207 passed, 40 xfailed; all 19 `android-http-mp3` cases pass, no sink warnings (`results/android-w5/s2-2026-12-03/`). Stream checks against SP4's server, debug and release (R8) builds and without Media3: all as expected; a live stream's `get_pos()` now follows the stream instead of the live window (`results/W5-W6-android.md`). Docs: "Playing audio" in the packaging guide and a migration entry. Draft PR: [#9582](https://github.com/kivy/kivy/pull/9582). 2026-12-04: stream checks rerun on the Pixel with the final code, all as recorded; restacked on #9576 `d0798bd55` as `3eed78f51` (audio tests 143 passed, 2 xfailed); 2026-12-05 restacked on #9576 `7eb082b33` as `d52551987` (347 passed, 114 xfailed); restacked on #9576 `9c824473e` as `61df5581d` (430 passed, 36 xfailed); #9576 merged: rebased onto master `c76c6ec33` as `3c59207aa` (430 passed, 36 xfailed), draft note removed, marked ready for review |
| W6 streaming | Windows | per provider | `android`: done with W5 in draft PR [#9582](https://github.com/kivy/kivy/pull/9582) (`results/W5-W6-android.md`). `mediafoundation`: draft PR [#9583](https://github.com/kivy/kivy/pull/9583) (`audio-mediafoundation-streams`, one commit `9a9d4622d` on #9567's commit rebased onto S1, `ffbde43ef`; 2026-12-04 moved with #9567 onto master after M1 as `6b02405a5` on `7194b0f88`, 126 passed, 2 xfailed, mergeable; after S1 merged `1bb3c1f84` on `73e793892`, 132 passed, 2 xfailed; 2026-12-05 #9567 merged: rebased onto master `14d59b41c` as `a11403951` (326 passed, 114 xfailed), marked ready for review; after #9575 and #9576 merged: rebased onto master `c76c6ec33` as `915afd94b` (`migration.rst`: gstplayer, android, then Media Foundation subsections), 425 passed, 36 xfailed, mergeable; amended from `f4c0ebe4c` so `play()` after a URL that never opened does nothing, C2 item 8), 2026-12-03: `http(s)` with a URL load that returns at once; live streams (internet radio) have `length` 0, ignore `seek()`, rejoin on `play()`; `on_error` for a 404 or unknown host (0.1 s), a refused connection (25 s, Media Foundation's own), a live stream the server closes, and 30 s of playing without progress (added: Media Foundation never gives up on a stall or a silent server). HLS/DASH: Windows has no Media Foundation source for them, so `on_error` points to `gstplayer`. S2 for `mediafoundation` still 90 passed; M6's suite, local and http, 114 passed (`results/W6-windows-mediafoundation.md`). `gstplayer`: draft PR [#9584](https://github.com/kivy/kivy/pull/9584) (`audio-gstplayer-streams`, one commit `a3c6f6e74` on #9575's commit rebased onto S1, `fb8879280`, which also takes `gstplayer` out of S1's `_NOT_RAISING_YET`: CI failed on the strict XPASS, 2026-12-04; after S1 merged `3702a4c07` on #9575 `4f549c38a`, 126 passed, 1 xfailed; 2026-12-05 #9575 and #9576 merged: rebased onto master `c76c6ec33` as `631e1f911` (`migration.rst`: android and gstplayer subsections kept), every `test_audio*.py` and `test_video_gstplayer.py` 446 passed, 1 skipped, 36 xfailed; draft note removed, marked ready for review; `unit_test (macos-26, 3.x)` failed cloning freetype for SDL3_ttf (GitHub asked for credentials), before any test; rerun), 2026-12-03: `http`, `https`, `rtsp`, `rtspt` (HLS and DASH included) with a URL load that returns at once; live streams (no duration 1 s after preroll, or RTSP) have `length` 0, ignore `seek()`, rejoin on `play()` with a new pipeline; non-live streams are held while buffering; `on_error` for open failures (GStreamer's text), a live stream that fails, ends or stops sending (GStreamer gives up after 15 s on http, about 27 s on RTSP), and 30 s without progress (added: GStreamer never gives up on an RTSP stream whose audio never arrives). Stream cases (new: RTSP via `tools/rtsp_server.py`) pass on Windows, WSL2 and Pi 5 (2026-12-04, GStreamer 1.26.2: same results, HLS on demand starts in 3.9 s; tests 114 passed); routing as planned with M1's order; M6's suite for `gstplayer` has no failures besides XPASS of entries #9575 removes, once M6's server sends `Accept-Ranges` (hand-off) (`results/W6-windows-gstplayer.md`) |

PRs this depends on: [#9529](https://github.com/kivy/kivy/pull/9529),
[#9530](https://github.com/kivy/kivy/pull/9530),
[#9531](https://github.com/kivy/kivy/pull/9531) (rubicon-objc, avplayer),
[#9533](https://github.com/kivy/kivy/pull/9533) (SDL3 loops and events),
[#9546](https://github.com/kivy/kivy/pull/9546) (ffpyplayer removal: under
discussion; if ffpyplayer is kept, M2 brings it to the contracts; nothing
else waits for the decision).

## Hand-offs

| From | To | What | Done |
|---|---|---|---|
| Mac | Windows | M0: fixtures and `format_probe.py` pushed (run: `cd notes/audio-providers/tools && python format_probe.py --label w1`, with `PYTHONPATH` set to the Kivy build under test; results go to `results/<platform>-w1/probe.json`) | 2026-11-30 |
| Mac | Windows | S1 branch pushed (API usable for local merges). Merge with `git fetch origin && git merge origin/audio-sound-contracts`. Provider-facing API is in the `Sound` docstring ("Implementing a provider"): `SoundLoadError`, `schemes()`, `pause()`/`resume()` calling `super()`, `_do_eos()`, `_do_error()`, `_mark_start()` after a seek, `_ended_early()` for providers that restart a loop themselves, `_post()`, `super().unload()`. Contract tests: `kivy/tests/test_audio_contracts.py`; remove your provider from `_NOT_RAISING_YET` there when its `load()` raises `SoundLoadError` | 2026-11-30 (`95f21fd82`) |
| Mac | Windows | M1 pushed: `origin/audio-sdl3-first`, ready for W2. Linux builds need `tools/build_linux_dependencies.sh` rerun (SDL3_mixer 3.2.4, dr_flac). See W2 step 3 for the AIFF rule. W2 step 5 changed: no kivy-deps PR; check the official SDL3_mixer 3.2.4 Windows zip instead | 2026-11-30 (`fa973504d`) |
| Mac | Windows | S4 pushed for W4c: `origin/audio-sdl3-contract` (includes S1 and S2; use it instead of S2 for `sdl3`). Run `test_audio_behavior.py -k sdl3`, `test_audio.py` and `test_audio_contracts.py` on Windows (`kivy_deps.sdl3` 0.1.0 and the official 3.2.4 DLLs), WSL2, the Pi and Android; report failures. Check on Windows with 0.1.0 that `damaged.flac` (libFLAC) gives `on_error` from `play()`, with `loop` off and on. Looping now restarts from the stopped callback (PLAN-MAC S4): listen for a gap on one platform | 2026-12-01 |
| Mac | Windows | S1 and S2 rebased onto master with #9533 and force-pushed (`6027234ca`, `ec3ac529b`). Reset or re-merge before the `_KNOWN_FAILURES` run; `sdl3` `test_loop` now passes on macOS and its entry is gone, so report it if it fails on your platforms | 2026-12-01 |
| Mac | Windows | S3 pushed (#9574): new behavior test `test_random_operations` (C8 test 12) for every provider; it's in S3's branch only for now, so run it with S3 merged and report it with your `_KNOWN_FAILURES` (`gstplayer` has a `'*'` entry). `KIVY_AUDIO_CATEGORY`'s table moved to `kivy.core.audio_output._audio_category()` (no effect off iOS) | 2026-12-01 |
| Mac | Windows | S2's first CI run (#9572) failed on Linux and Windows: `gstplayer` runs on those runners. `4006682b0` adds `('gstplayer', '*', '*', <test>)` for the 11 tests that failed on Windows CI (all 7 formats), and `sdl3` aiff `test_load` for `linux` and `win` (3.2.0; M1 removes the need, so whichever of M1 and S2 merges second drops those two). Linux CI stops at 10 failures, so the Linux list is unconfirmed. Check these against your local runs: narrow or add entries in your `_KNOWN_FAILURES` report; S4 (`74ecc4ad9`) is rebased onto it | 2026-12-01 |
| Mac | Windows | M1 rebased onto master with #9533 and force-pushed (`e084ac90e`). For the rest of W2 (WSL2, Pi, Android): `git fetch origin && git reset --hard origin/audio-sdl3-first` (or re-merge it) and rebuild; #9533's `sdl3` changes (gapless loop, no spurious `on_stop`) are now in it | 2026-12-01 |
| Mac | Windows | S2 pushed: `origin/audio-behavior-tests` (includes S1; merge it instead of S1 for test runs). Run `python -m pytest kivy/tests/test_audio_behavior.py -rs -q --junitxml=<file>` on Windows (with W3's branch merged too, for `mediafoundation`), WSL2 and the Pi, and the same checks on Android; post the failing test ids (`<test>[<provider>-<ext>]`) per platform, or the `_KNOWN_FAILURES` lines, here. The `sdl3` entries use `'*'` from macOS: report any XPASS. Format and test names: CONTRACTS C8. A case that crashes the process goes in `_KNOWN_CRASHES` | 2026-11-30 (`994cbc92a`) |
| Windows | Mac | W1: SDL3 decoder sets and AIFF `length` per platform (O2). Ready in `results/W1.md` (all 4 platforms): `AIFF` `length` is -0.001 with SDL3_mixer 3.2.0 (every desktop and iOS pin) and right with 3.2.4 (Android); fixed upstream in 3.2.2 | 2026-11-30 (M1 step 4, W2 step 5) |
| Windows | Mac | W-SP1: bad-file behavior per provider (O4, with SP1). Use the outcome categories and the table format of `results/spikes/SP1.md`; `spikes/SP1/sp1_badfiles.py` shows how to read each provider's native load state. Ready 2026-11-30 in `results/spikes/W-SP1.md`: Windows, WSL2, Android, plus `mediafoundation` from SP5. Its "Proposed changes" section is meant to be combined with SP1's for C2, C3, C7, C8 test 11 and O4; main point: C3 case 2 by wall time from `play()`, not `get_pos()` or `length > 0`. Pi 5 added 2026-11-30: same as WSL2 | 2026-11-30 |
| Windows | Mac | SP5, SP7: any change to C2's 2 s load timeout. SP5: no change (Media Foundation metadata within 140 ms, errors within 16 ms; with no output device the error comes after about 2.2 s, so the load times out and falls back, which is the right outcome). SP5 done. SP7: no change (Media3 `STATE_READY` or error within 575 ms on a Pixel 8a). For C7, Media3 can report ADTS `.aac` duration as `C.TIME_UNSET` at `STATE_READY` (unknown, so `length` 0 until the timeline updates). For AUDIO-PLAN's "Media3 when the app has it": a Media3 load takes about 0.2 s (`MediaPlayer` 0.05 s), and an app can hold at most 40 loaded Media3 sounds (one `AudioTrack` each); SP7 proposes that W5 fall back to `MediaPlayer` when the track can't be created | 2026-11-30: no timeout change; W5 records two options (SP7's fallback, or Media3 for `http(s)` only), decided after W4b step 5 measures `setLooping` gaps |
| Windows | Mac | SDL3_mixer for M1/S4 (`results/W1.md`): (1) pin at least 3.2.2 in `tools/build_{linux,macos,ios}_dependencies.sh` and `kivy_deps.sdl3` before mapping `AIFF` (O2); (2) the libFLAC decoder drops the last ~85 ms (one FLAC block) of `short1.flac` on Windows and Linux (loopback-confirmed); dr_flac (Android) doesn't. Build with `SDLMIXER_FLAC_LIBFLAC=OFF`, or report upstream | 2026-11-30 (M1 step 4, W2 step 5) |
| Windows | Mac | W2: phase 1 results on 4 platforms. In `results/W2.md` for M1 `e084ac90e`: Windows, WSL2, Pi 5 and Android as expected (WSL2, Pi 5 and Android `aiff` to `sdl3` with `length` 1.0; Android opus to `android`, no Opus decoder there); M1's tests 40 passed on Windows, WSL2 and Pi 5. Android was checked with real wheels built from `e084ac90e` by kivy-mobile-wheels CI (publish off) | 2026-12-01 |
| Windows | Mac | W2 step 5: official SDL3 3.4.20 + SDL3_mixer 3.2.4 (and 3.2.6) on Windows with M1, in `results/W2-official-sdl3.md`. M1 works unchanged: `aiff` goes to `sdl3` with `length` 1.0, `short1.flac` plays to the end (dr_flac), mp3 is dr_mp3 (`length` 1.032). 3.2.6 gives identical results. For the packaging change: the optional DLLs (opus, wv, tracker, game music) load only when their folder is on `PATH`, not through `os.add_dll_directory`; the zip's DLL names don't clash with GStreamer's, while 0.1.0's codec DLLs were loaded from GStreamer's folder | 2026-12-02: noted in #9570's description for the maintainer's SDL3 packaging change; no code change in M1 |
| Windows | Mac | `_KNOWN_FAILURES` for `gstplayer`, `android`, `mediafoundation`, and `sdl3` on 4 platforms. In `results/S2-windows.md` (S2 `ec3ac529b`) for Windows, WSL2, Pi 5 and Android. `4006682b0`'s CI entries match the local runs exactly (`gstplayer` 11 tests, every extension, on Windows, WSL2 and Pi 5, so the Linux list is confirmed; `sdl3` aiff `test_load` on `win` and `linux`): no change. New: `android`, 12 tests, every extension (lines in the file). `mediafoundation`: none. No XPASS of the `'*'` `sdl3` entries; `sdl3` `test_loop` passes everywhere | 2026-12-01 |
| Mac | Windows | M6 pushed (`origin/audio-avplayer-streaming`): `test_audio_behavior.py` now runs every test over HTTP (ext `http-mp3`, the MP3 fixtures from an in-process server on 127.0.0.1 with range requests) for each provider whose `schemes()` contains `http`. W6 gets those cases by declaring the schemes; `test_notaudio` over HTTP expects `on_error` instead of `SoundLoadError` (C2). Add `(<provider>, <platform>, 'http-mp3', <test>)` entries for what fails | 2026-12-01; 2026-12-03 (W6): no `http-mp3` entries for `mediafoundation` (#9583) or `gstplayer` (#9584) on Windows, once the test server sends `Accept-Ranges` (hand-off below) |
| Windows | Mac | W4c: `sdl3` contract results for S4 `19cda2c98`, in `results/W4c.md`. `sdl3` passes every behavior test on Windows 0.1.0, WSL2 3.2.0 and Pi 5 3.2.0 (1 xfail, aiff `test_load`) and on Android (real CI wheels, 90 passed, aiff included); `test_audio.py` and the contracts pass. Only failure: with SDL3_mixer 3.2.4 (official Windows DLLs, WSL2 3.2.4 build) `test_load[sdl3-aiff]` is XPASS(strict), so the `linux`/`win` aiff entries hold for 3.2.0 only (as planned, M1 drops them). `damaged.flac` gives `on_error` and `state` `stop` with `loop` off and on: from `play()` with 0.1.0's libFLAC, 15-94 ms after `on_play` with dr_flac (3.2.4), no endless restart. Loops from the stopped callback are gapless (loopback on Windows, WSL2 and Pi 5, every build): `tone10.wav`, `short1` wav/ogg/flac/mp3, `pitch = 1.5` kept across the restart; opus 1 ms per restart, as with `gstplayer`. Minor: S4's decoder map has no `OPUS`, so `extensions()` omits opus though it loads (M1's map has it). On Android the 84 failures are master's `android` (W4b) | 2026-12-02: no S4 change; S4 keeps master's `if`/`elif` chain, which lacks `OPUS`, and M1 (#9570) replaces it with a table that has it. Whichever of M1 and S4 merges second takes M1's table |
| Windows | Mac | W4b draft PR [#9576](https://github.com/kivy/kivy/pull/9576) (`audio-android-contract`). S2 needs a start-latency allowance for `android`: `MediaPlayer` is heard 0.23-0.33 s after `start()` on a Pixel 8a (the position moves after 0.08-0.23 s; audio attributes, `USAGE_GAME` and `FLAG_LOW_LATENCY` included, don't change it), and completion comes when the sound is heard to end. So `test_pause` (0.3 s wait, wants > 0.15) fails for all 7 formats and `test_play_to_end` (±0.3) for opus, m4a and aac. With 0.6 s before `pause()` and `LENGTH + 0.35` expected, the whole suite passes in the app (181 passed, 35 xfailed). Suggest a per-provider start latency in S2 (e.g. `{'android': 0.35}` added to both), or `_KNOWN_FAILURES` entries for those two tests; W4b can't add entries itself. Also for AUDIO-PLAN/C7: `android` loops with two players, gapless except raw `.aac` (41 ms) and opus (2-3.5 ms). Details in `results/W4b.md` | 2026-12-01: S2 `5cf4c8b82` (`_START_LATENCY`, hand-off below) |
| Windows | Mac | W4a draft PR [#9575](https://github.com/kivy/kivy/pull/9575) (`audio-gstplayer-contract`, on master). With it, `gstplayer` passes every S2 test on Windows and WSL2, and S3's `test_random_operations`; its 12 `_KNOWN_FAILURES` entries and its `_NOT_RAISING_YET` entry go away when W4a is rebased after S1 (W4a removes them, not S2/S3). Two things that touch shared notes: (1) SP6's `about-to-finish` path is dropped; `gstplayer` loops by segment seek for every `pitch`, so mp3 and AAC loops have 32/45 ms gaps (C7 and AUDIO-PLAN may say "gapless" for `gstplayer`); (2) GStreamer's first initialization can exceed 10 s on Windows, so `load()` waits up to 30 s for it (C2 mentions only the 2 s load wait). Details in `results/W4a.md` | 2026-12-02: C2 and C4 updated, AUDIO-PLAN item 3 (contract change above) |
| Mac | Windows | W4b's start latency, revised 2026-12-02 (contract change above): no per-provider latency. S2 `200f54a2f` (also on S3, S4, M6; replaces `5cf4c8b82`'s `_START_LATENCY`): the end may come up to 0.3 s early and 1 s late after `play()`, and `test_pause` pauses once `get_pos()` passes 0.2 s. (1) Rerun S2 for `android` on the Pixel 8a with it (no edits needed) and report what still fails. (2) Remove measured timing from provider docstrings, e.g. #9576's "`MediaPlayer` starts 0.1-0.3 s": the docs only say timing depends on the provider (S1 `bb502b944`); keep the figures in `results/` | 2026-12-03: (1) and (2) done, reply below |
| Windows | Mac | W4b reply: S2 from M6 `0c70365e6` (S2 `200f54a2f`) on the Pixel 8a with #9576 `69dafa569`: 188 passed, 40 xfailed, nothing fails for `android`, so no `_KNOWN_FAILURES` entries. The docstring has no measured timing (only that `MediaPlayer` starts later than `sdl3`). Also found and worked around a `MediaPlayer` bug that silenced players seeked just after their first `start()` (Android issue [593149488](https://issuetracker.google.com/issues/593149488)); details in `results/W4b.md` | 2026-12-03 |
| Mac | Windows | M1 (#9570) squashed into one commit and force-pushed: `ad597a63c`, same tree as `11859b8f1`. If you have `audio-sdl3-first` locally, `git fetch origin && git reset --hard origin/audio-sdl3-first` (don't merge); nothing to rerun | 2026-12-03: no local `audio-sdl3-first` branch here (the M1 worktree is a detached checkout); nothing to do |
| Mac | Windows | W3 #9567 back to draft (2026-12-03; it had been marked ready). Its CI is green but doesn't exercise the provider: master has no `SoundLoadError`, `_do_eos()`, `_do_error()` or `_mark_start()` (S1 #9571, still a draft), so importing `audio_mediafoundation` raises `ImportError`, `core_register_libs()` skips it, and `test_audio_mediafoundation.py`'s `provider` fixture turns that `ImportError` into "not built in this environment", so the three load tests skip on the Windows runners. (1) Tighten the fixture: on Windows skip only when the compiled module is missing (e.g. `importlib.util.find_spec('kivy.core.audio_output.audio_mediafoundation') is None`), and let any other `ImportError` fail. (2) Keep the PR a draft with its note; rebase onto master and mark it ready once #9571 merges. Stacking on S1 as #9576 did isn't needed | 2026-12-03: (1) done in `35cdc18f2` (amended into the one commit, force-pushed): the fixture skips when `find_spec(...)` is `None` and imports otherwise. Checked against a built provider with S1: 9 passed; with `SoundLoadError` removed from `kivy.core.audio_output` (and `KIVY_AUDIO_OUTPUT=sdl3`, so the fixture does the first import) the three provider tests fail with `ImportError` instead of skipping. (2) Still a draft; the note now says Windows CI fails until #9571 merges |
| Mac | Windows | #9571-#9577 squashed and force-pushed 2026-12-03: one commit per PR, stacked PRs keep one commit per PR below them; every branch's tree is unchanged. S1 `3a88bbd2b`; S2 `8aed8f295` (on S1); S4 `8a1c0e792` (on S2); W4a #9575 `0e6becabe` (one commit, on `6b70fbbee`); W4b #9576 `c8f9a8980` (on S1 `3a88bbd2b`); S3 `b059dcacd` and M6 `a55109d3b` on `fd361a5b5` (#9529, #9530, S1 and S2 as one commit each, no merge commits). Older hashes in these notes are history. Before more work on `audio-gstplayer-contract` or `audio-android-contract`, or any merge of S1/S2/S4: `git fetch origin && git reset --hard origin/<branch>` (don't merge the old history back in); move unpushed commits over with `git cherry-pick`. Nothing to rerun | 2026-12-03: local `audio-android-contract` and `audio-gstplayer-contract` reset to `c8f9a8980` and `0e6becabe` (same trees). W5 #9582 moved onto `c8f9a8980` as one commit, `6af4feeab` |
| Windows | Mac | W5/W6 `android` streams, draft PR [#9582](https://github.com/kivy/kivy/pull/9582) (`audio-android-streams`, stacked on #9576). The URL schemes table in the `audio_output` module docstring (on `audio-avplayer-streaming`) needs an Android row: `content`, `http`, `https` (`android`; `http`/`https` only when the app includes Media3). Without Media3, an `http(s)` URL gets `None` and the "No provider opens" warning, and `android` logs once which dependency to add (no `MediaPlayer` fallback, decided 2026-12-03). Live streams: `length` 0, `seek()` ignored, and `get_pos()` counts up from about 0 where `play()` joined the stream; the Mac's `avplayer` reports the stream's timeline, so live positions differ by platform. Details in `results/W5-W6-android.md` | 2026-12-04: Android row added to the schemes table in M6 `8ea72eddc` (#9577's description says the row describes #9582) |
| Windows | Mac | W6 `mediafoundation` streams, draft PR [#9583](https://github.com/kivy/kivy/pull/9583) (`audio-mediafoundation-streams`, stacked on #9567 rebased onto S1). (1) The schemes table needs a Windows row: `http`, `https` (`mediafoundation`; progressive files and internet radio, MP3 or AAC; no HLS or DASH, whose `on_error` points to `gstplayer`). (2) Windows `http(s)` stays on Media Foundation only if `mediafoundation` comes before `gstplayer` in `PROVIDER_CONFIGS` (M1's order); on master's order `gstplayer` would take them once W6 `gstplayer` declares `http(s)`. (3) Question: Media Foundation has an `rtsp:` scheme handler (the video provider plays RTSP through it), so `mediafoundation` could own `rtsp` on Windows without GStreamer; the plan gives `rtsp` to `gstplayer`, so it doesn't declare it. Keep that? (4) Contract note for C3: Media Foundation never gives up on a stall or a silent server, so the provider adds a 30 s no-progress timeout (in its docstring), and turns the end of a live stream the server closes into `on_error`. Details in `results/W6-windows-mediafoundation.md` | 2026-12-04: (1) Windows row in M6 `8ea72eddc`. (3) Keep the plan: `rtsp` stays `gstplayer`'s on Windows too (one RTSP path); `mediafoundation` doesn't declare it. (4) C3 updated (contract change 2026-12-04). (2) merge-order note added to #9583 and #9584 |
| Mac | Windows | W3 #9567 stacked on S1 (2026-12-03), reversing the "stacking isn't needed" above: with the tightened fixture, Windows CI failed on master (the three provider tests: `ImportError: cannot import name SoundLoadError`). `origin/audio-mediafoundation` is now S1 `3a88bbd2b` plus your `ffbde43ef` (#9583's base; the Mac's own rebase `4f5fdc221` had the same tree and was replaced), force-pushed; PR note updated as #9576's. Check its Windows CI. Nothing to reset if your local branch is at `ffbde43ef` | 2026-12-03: local `audio-mediafoundation` reset to `ffbde43ef` (#9583 was already on it); #9567's Windows CI (`windows-latest / py3.12`) passes |
| Windows | Mac | W6 `gstplayer` streams, draft PR [#9584](https://github.com/kivy/kivy/pull/9584) (`audio-gstplayer-streams`, stacked on #9575 rebased onto S1). (1) Schemes table: `gstplayer` declares `http`, `https`, `rtsp`, `rtspt` on every platform with GStreamer (progressive files, internet radio, HLS, DASH, RTSP); on Windows it gets `http(s)` only when the app passes `audio_output_provider='gstplayer'`, with M1's order. (2) Merge order: if #9583 and #9584 merge before M1 (#9570), Windows `http(s)` goes to `gstplayer` on machines with GStreamer, and #9583's `test_soundloader_gives_http_to_mediafoundation` fails there. (3) M6's `_RangeHandler` sends `Accept-Ranges` only on 206 responses; `souphttpsrc`'s first request has no Range header, so GStreamer treats the file as not seekable and `test_loop`/`test_seek_playing[gstplayer-http-mp3]` fail. Sending `Accept-Ranges: bytes` on every response (e.g. in `end_headers`) fixes both; checked with a patched copy. (4) C2 item 8 over http: `play()` after `on_error` from a URL that never played must do nothing; #9583 and #9584 reopened it (a second `on_error`, failing `test_source_notaudio` and `test_damaged` over http) and now reopen only a stream that had played (a dropped stream), which C2 may want to say. (5) C3: `gstplayer` adds a 30 s no-progress timeout for RTSP streams whose audio never arrives; a live EOS becomes `on_error`, as in #9583. (6) 2026-12-04: on S1, #9575 makes `test_real_provider_raises_for_a_missing_file[gstplayer]` a strict XPASS, which failed #9584's CI; #9584's copy of #9575's commit (`fb8879280`) now removes `gstplayer` from `_NOT_RAISING_YET`, as #9576 does for `android`. When #9575 itself is rebased onto S1, it needs the same line. Details in `results/W6-windows-gstplayer.md` | 2026-12-04: (1) `gstplayer` row (Windows `rtsp`/`rtspt`; Linux and Pi `http`, `https`, `rtsp`, `rtspt`) and an `ffpyplayer` line in M6 `8ea72eddc`. (3) Done in the same commit: `_RangeHandler.end_headers()` sends `Accept-Ranges: bytes` on every response (one header on 200 and 206; `avplayer` http cases 17 passed, 2 xfailed). (4) and (5) in C3 (contract change 2026-12-04). (2) merge-order note added to #9583 and #9584. (6) for the Windows machine when #9575 is rebased onto S1 |
| Windows | Mac | M1 (#9570) merged 2026-12-04 and S1 (#9571, `3a88bbd2b`) now conflicts with master in `test_audio_provider.py`: M1 added `TestProviderOrder` and `TestSDL3DecoderExtensions` just above `_fake_provider`, whose signature S1 changes. #9567's copy of S1 (`fad0d8cb8`, on master `e53ea6d86`) keeps M1's two classes and S1's `_fake_provider(name, extensions=("mp3", "ogg"), schemes=None)`; nothing else in S1 conflicted. Every PR stacked on S1 conflicts until S1 is rebased (#9572-#9577, #9582-#9584). When you rebase S1, use that resolution or tell me to restack #9567 on yours | 2026-12-04: your `fad0d8cb8` adopted as S1 (`audio-sound-contracts` force-pushed to it), so #9567 needs no restack. Mac PRs restacked and pushed (hand-off below) |
| Mac | Windows | Restack on the new S1 (2026-12-04). `audio-sound-contracts` is now your `fad0d8cb8` (on master `e53ea6d86`, after M1). Mac branches, all force-pushed: S2 `f714bc224` (on S1; the two `sdl3` aiff `_KNOWN_FAILURES` entries are gone), S4 `65c8bfa71`, S3 `3dfc68b56` (S1, S2, #9529, #9530 below it), M6 `aaa6d69ed` (one commit). Please move yours onto `fad0d8cb8`: #9576 `audio-android-contract` and #9582 on it; #9575 `audio-gstplayer-contract` (with `gstplayer` out of `_NOT_RAISING_YET`, as in #9584's copy) and #9584 on it. Anything that edits `test_audio_behavior.py`'s `_KNOWN_FAILURES` conflicts with S2's aiff removal (drop both sides' aiff lines). Before more work on any of the Mac branches: `git fetch origin && git reset --hard origin/<branch>` | Superseded 2026-12-04 by the next row (S1 merged) |
| Mac | Windows | S1 #9571 merged 2026-12-04 as `b35c6a370` (squashed; same content as `fad0d8cb8`). Master is `b35c6a370`. (1) Rebase onto master, dropping the copy of S1: `git rebase --onto upstream/master fad0d8cb8 <branch>` for #9567 `audio-mediafoundation` and #9576 `audio-android-contract`. #9575 `audio-gstplayer-contract` is still on old master: rebase it onto master and remove `gstplayer` from `_NOT_RAISING_YET` in `test_audio_contracts.py` (as #9584's copy does), or the strict XPASS fails CI. (2) Move #9582 onto the rebased #9576, #9583 onto the rebased #9567, and #9584 onto the rebased #9575 (`git rebase --onto <new parent> <old parent> <branch>`). (3) Mark #9567, #9575 and #9576 ready for review and remove their draft notes ("once #9571 is merged"); #9582-#9584 stay drafts, stacked. (4) `_KNOWN_FAILURES` lives in S2 #9572 (now ready, not merged): #9575 can't remove its `gstplayer` entries until S2 is on master; whichever of #9572 and #9575 merges second drops them. Same for any `android` or `mediafoundation` entries. Mac side, done: S2 `9662acea5` (ready), S4 `2c7ce0450`, S3 `73e5a7e85`, M6 `89b37f56e`, all on master; the two macOS `avplayer` CI failures are fixed in S3 and M6 (no effect on Windows branches) | 2026-12-04: done, all force-pushed and mergeable. (1) #9567 `73e793892`, #9576 `d0798bd55` (with a `get_pos()` fix from the device run: `MediaPlayer`'s position steps back once early in a pass; W4b row), #9575 `4f549c38a` (from #9584's copy, `gstplayer` out of `_NOT_RAISING_YET`). #9575 and #9576 each edit that line, so whichever merges second has a one-line conflict. (2) #9582 `3eed78f51`, #9583 `1bb3c1f84`, #9584 `3702a4c07`. (3) #9567, #9575, #9576 ready, draft notes removed; #9584's merge-order note dropped (M1 merged). (4) Noted in #9575's description. Audio tests pass on each branch |
| Mac | Windows | Recheck S2 and S4 after the restack onto M1 and S1 (2026-12-04). Last Windows runs were S2 `ec3ac529b` (`results/S2-windows.md`) and S4 `19cda2c98` (`results/W4c.md`), both before M1. Since then S2 dropped its `sdl3` aiff `test_load` entries for `win` and `linux`: M1 claims `aiff` for `sdl3` only with SDL3_mixer 3.2.2 or newer (`AIFF_MIN_MIXER_VERSION`), and CI has 0.1.0 on Windows and 3.2.4 on Linux, but WSL2 and Pi 5 local builds (3.2.0) were not run. S4 now sits on M1's decoder table (its `_AUDIO_CATEGORIES` moved to `kivy.core.audio_output._audio_category()`). Run `kivy/tests/test_audio_behavior.py`, `test_audio_contracts.py` and `test_audio_provider.py` on #9572 `audio-behavior-tests` `9662acea5` and on #9573 `audio-sdl3-contract` `2c7ce0450`, on Windows, WSL2 and Pi 5 (Android not needed: CI does not run it, and #9576 was checked on the Pixel). Report any failure or strict XPASS, with the SDL3_mixer version, in `results/S2-S4-restack.md`. Expected: no failures; on S2 the `gstplayer` and `android` `_KNOWN_FAILURES` entries still xfail (whichever of S2 and #9575/#9576 merges second removes them) | 2026-12-04, `results/S2-S4-restack.md`: SDL3_mixer 3.2.0 on all three, `sdl3` doesn't claim `aiff`, no strict XPASS. WSL2 and Pi 5: S2 205 passed, 114 xfailed; S4 241 passed, 78 xfailed. Windows: 1-3 intermittent failures per run in master's `gstplayer` (`test_seek_playing`, once `test_load[m4a]`), only when the `sdl3` tests run in the same process (never with `-k gstplayer`); with #9575 cherry-picked under S2, two full runs had none. Nothing to change in S2 or S4; #9572's Windows CI passes. S4 is two commits on S2 (`8a982a3fc`, `2c7ce0450`) |
| Windows | Mac | S4 #9573 rebased by the Windows machine at the user's request (2026-12-05), since it conflicted with master after S2 (#9572, squashed as `14d59b41c`), #9575 and #9576 merged. `audio-sdl3-contract` is now `bec7a0345` (`83636bf72`, `bec7a0345`, the same two commits) on master `c76c6ec33`: `git rebase --onto upstream/master 9662acea5`. Conflicts: `_NOT_RAISING_YET` is now `{'avplayer', 'ffpyplayer'}`; in `_KNOWN_FAILURES` the `sdl3` and `gstplayer` blocks are both gone, and S4's rewritten `avplayer` comment kept. Windows, every `test_audio*.py`: 456 passed, no xfails; ruff clean. Force-pushed; "Stacked on #9572" paragraph removed from the description; marked ready for review (mergeable). Before more work on it: `git fetch origin && git reset --hard origin/audio-sdl3-contract`. Mac branches still on S2's old `9662acea5` (S3, M6) need the same `--onto` | |

## Contract changes

Record each change to `CONTRACTS.md` here with the date and the commit.

- 2026-11-24: O1 decided, `android` stays before `sdl3` on Android (C1).
  So `android` is no longer the last candidate there for local files: its
  Media3 backend must confirm a local file opens before `load()` returns
  (C2). O2 decided: map `AIFF` only if W1 finds its `length` correct.

- 2026-11-24: spikes added. C8's single `corrupt` fixture split into
  `notaudio` (tests 7 and 8) and `damaged` (test 10, defined after SP1).
  New open question O4.

- 2026-11-25: review fixes, and O1 reversed.
  - C1: `sdl3` first on Android too (O1 reversed after `MOBILE-AUDIO.md`;
    the first decision assumed `android` led on Android in 2.x and on
    master, which it didn't). The order is set by
    `PROVIDER_CONFIGS['audio_output']` alone (`core_register_libs()`
    imports in `kivy_options` order); the appends only decide what each
    platform can import. Exact lists for M1 and W3 are in C1.
  - C2: `audio_output_provider=` is a preference (tried first, then the
    default order without retrying it), as `load_with_provider_selection()`
    already does; strict mode unchanged. The Media3 backend still confirms
    local files, now for parity with `MediaPlayer`, since `android` is
    last. URLs: one owner, no fallback.
  - C4: a full transition table; providers restart from 0 on `play()`
    while playing or paused; base `stop()` silent when already stopped.
  - C6: `file://` converted to a local path (percent-decoding, `localhost`,
    Windows drives and UNC) before `resource_find()`; URL owner per scheme
    and platform (Windows `http(s)` goes to `mediafoundation`).
  - C7: `length` rule for providers that return early; `pitch` clamping.
  - C8: split into contract tests (no device, never skipped,
    `test_audio_contracts.py`) and behavior tests (device); behavior tests
    construct provider classes directly; test 7 split by synchronous and
    early-returning providers; new tests 9 (restart) and 10 (lifecycle);
    `damaged` moves to test 11; `_KNOWN_FAILURES` keyed by
    `(provider, platform, ext, test)`.
  - C9 (new): lifecycle and native cleanup, `_generation` and `_post()`.

- 2026-11-28: `ffpyplayer` is kept with minimal effort (its removal is
  undecided; the hope is it becomes obsolete).
  - C1: `ffpyplayer` last, after `gstplayer` (as today). Lists: M1 `sdl3,
    avplayer, android, gstplayer, ffpyplayer`; W3 inserts
    `mediafoundation` after `avplayer`.
  - New section "`ffpyplayer`": not held to C2-C9. S1 only overrides
    `pause()`/`resume()` (warn, leave `state`), declares `schemes()`
    (`http`, `https`, `rtsp`) and documents the gaps. C8's behavior suite
    skips it. No contract step, no device checks, no streaming work.
  - M1 no longer waits for #9546.
  - Revised the same day: if ffpyplayer is kept, it meets the contracts
    like every provider (M2, checked by W4d; `pitch` through `atempo`).
    S1's changes become interim, C8 includes it with `_KNOWN_FAILURES`
    until M2, and C7 lists its `pitch` behavior. Still last in C1.
- 2026-11-30: C1 notes that on iOS and Android ffpyplayer needs a build
  tool recipe that builds against SDL3 (today's kivy-ios and
  python-for-android recipes use SDL2) and explicit selection; M2 and W4d
  are desktop only. Corrected the 2.x history: Android apps that bundled
  ffpyplayer played all audio through it (M1 migration note). kivy-ios's
  `KIVY_AUDIO=sdl2` has no effect in 3.0.
- 2026-11-30: S1 step 4 adds a `migration.rst` entry for stopping,
  unloading and changing `source` (C4, C9), with the differences from each
  2.3.1 provider; each provider PR keeps it accurate. C9 records master's
  per-provider `unload()` behavior. C8 test 10 now requires exactly one
  `on_stop` and checks `source` changes.
- 2026-11-30: readiness check. #9533 already fixes `sdl3`'s `on_stop` on
  load (noted in S1). #9565 (Opus in `SoundAndroidPlayer` on Android 10+)
  merged; W2 records whether opus goes to `sdl3` or `android`. kivyforge's
  path added to the Mac environment.
- 2026-11-30: SP2 (`results/spikes/SP2.md`). C2: during construction
  `on_source` calls `unload()` before re-raising, for any exception;
  `SoundLoader` keeps failure messages, not exception objects. C8: a
  contract test for that. C9: `unload()` must be safe on a half-built
  object; no Clock interval while idle (a scheduled Clock event holds a
  strong reference). W4a: `gstplayer`'s 1/30 s tick keeps a dropped sound
  and its pipeline alive on master. W2's opus note corrected to API 21+
  (#9565's title says Android 10+; the code gates on API 21).
- 2026-11-30: SP1 iPhone half: identical to macOS. SP3: O3 closed, ship
  `AVAudioPlayer` calls on a serial queue with coalesced commands and
  Kivy-side state (S3 step 5). `ios-check/` created (`prepare.sh` copies
  the fixtures, scripts and wheels; `src/scenario.txt` picks `probe`,
  `sp1` or `sp3`).
- 2026-11-30: SP4 (`results/spikes/SP4.md`). C3: a stalled stream hasn't
  failed; the drop is reported when the platform gives up, and a provider
  adds its own timeout only if its platform never does (W6: check what
  Media Foundation, GStreamer and Media3 do when the server goes away
  mid-play). M6: status polled only while loading, end and mid-play
  failure through notifications, a new item after a failure, ATS error
  text, iOS session category. `spikes/SP4/stream_server.py` serves test
  streams (MP3, HLS on demand and live, drop switch) without ffmpeg;
  `ios-check` gained the `sp4` scenario.
- 2026-11-30: O4 closed (SP1 and W-SP1, six platforms). C2: `load()`
  raises when the framework's open fails; it isn't required to decode the
  data; `sdl3` also raises on a frame count of 0 and `android` on an
  unknown duration. C3: new "Damaged data" section: native `play()`
  failure and "ended at once" give `on_error`; the base `_do_eos()`
  applies the rule by wall time since the last `play()`/`resume()`/seek
  mark, against `(length - position) / pitch`, only when `length > 0`
  (W-SP1 proposed a 0.2 s rule for unknown `length` too; dropped, since it
  would flag real short sounds). C7: `length` never negative. C8: contract
  tests for the rule, test 7's permanent `avplayer` mp3 entry, test 11
  defined. No `predecode=True`. S1, S3, S4, W3 and W4b updated.
- 2026-11-30: C2: every provider confirms before returning for local
  files; `gstplayer` waits for preroll or an error (2 s, after the runtime
  is ready), so it no longer returns early (W-SP1: errors within 186 ms,
  good files cost 20-105 ms). Only URL owners return at once. C3, C7 and
  C8 follow (test 7: every provider raises; `ASYNC_LOAD_PROVIDERS` gone).
  W4a steps 1 and 7 updated. SDL3_mixer: pin 3.2.4 and build with dr_flac
  instead of libFLAC on Linux and the Pi (M1 step 4); Windows through a
  kivy-deps PR (W2 step 5); Apple already uses dr_flac.
- 2026-11-30: from implementing S1 (`audio-sound-contracts`). C5: the base
  `pause()` warns once and leaves `state` for any provider that doesn't
  override it (all of master's), replacing the `ffpyplayer`-only interim;
  `ffpyplayer`'s `stop()` no longer sets `state` itself. C3: the damaged
  message is `Playback ended after <t> s of <expected> s; the audio data
  may be damaged` (the log adds provider and source); a provider that
  restarts a loop itself checks `_ended_early()` first; natively looping
  frameworks get no end per pass, so each provider step records what a
  damaged file does with `loop` on. C8: `_NOT_RAISING_YET` in
  `test_audio_contracts.py` lists providers whose `load()` doesn't raise
  `SoundLoadError` yet.
- 2026-11-30: SDL3 may come from official release binaries (or an
  in-repo build) instead of `kivy_deps.sdl3`. The official SDL3_mixer
  3.2.4 binaries already use dr_flac and fix AIFF's duration (Windows
  zip: WAV, STBVORBIS, DRFLAC, DRMP3, AIFF, AU, VOC, TIMIDITY, plus
  OPUS, WAVPACK, XMP, GME from optional DLLs; Android AAR: the same set
  as kivyforge's build). W2 step 5's kivy-deps PR is replaced by checking
  that zip on Windows. Contracts and M1's code are unaffected.
- 2026-11-30: SP7 (`results/spikes/SP7.md`). C2's 2 s timeout unchanged.
  W5: Media3 loads cost about 0.2 s and an app holds at most 40 loaded
  Media3 sounds; which sources go to Media3 is open until W4b step 5
  (both options in W5). SP7's implementation notes added to W5.
- 2026-11-30: from implementing S2 (`audio-behavior-tests`). C8: the test
  function names (tests 5, 9 and 10 split into several functions);
  `_KNOWN_CRASHES` (xfail `run=False`) for cases that crash the process;
  `'*'` allowed for `test` too; the device check tries every claimed
  `short1` before skipping a provider; seeks get up to 0.15 s (playing)
  or 0.3 s (paused) to settle; Apple waits run the main CFRunLoop.
  `ffpyplayer` is one `_KNOWN_CRASHES` entry until M2 (master's provider
  segfaults the test process); M2 gains the measured baseline and a
  mono-PCM item.

- 2026-12-01: from implementing S4. C3: `sdl3` with `loop` on and a file
  whose frames don't decode gives `on_error` (master freezes: SDL_mixer's
  endless loop spins on the audio thread). `sdl3` loops by restarting the
  track from its stopped callback, not with SDL_mixer's loop count. C2:
  `sdl3`'s `load()` also raises when the audio device can't be opened.

- 2026-12-01: from implementing S3. C8: new test 12, `test_random_operations`
  (SP3's stress, 200 commands). C5/C9 for `avplayer`: playback commands run on
  a serial queue with one desired state per sound (SP3's rules); delegate
  callbacks carry the load generation, since rubicon-objc 0.6 can't set a
  weak property to None. Each enqueue needs an autorelease pool, or every
  queued block (and the sound it references) leaks.
- 2026-12-02: from W4b's start latency. C4: start and end timing depend on
  the provider and the platform, unbounded by the contract; the docs say
  only that (S1 `bb502b944`), with no measured figures in provider
  docstrings (S3 `d3ea7c805` drops `avplayer`'s "about 20-70 ms"). C8: the
  end may come up to 0.3 s early and 1 s late (`EARLY_END`, `LATE_END`),
  test 4 pauses once `get_pos()` passes 0.2 s; S2's `_START_LATENCY` and
  the CI-only 0.6 s `END_TOLERANCE` are gone (S2 `200f54a2f`).
- 2026-12-02: loop timing. C3: `_ended_early()` counts start and restart
  time as play time, so slow restarts can miss a damaged looping sound
  (never a false error); documented in its docstring (S1 `ef82ec4a8`). C8
  test 3: the loop window is `LENGTH + LATE_END + 0.5` (S2 `ca4d98394`).
  All cherry-picked to S2, S3, S4 and M6.
- 2026-12-02: from W4a. C2: the 2 s load wait doesn't include a
  framework's one-time start; `gstplayer`'s first `load()` waits up to
  30 s for GStreamer's initialization. C4: loop gaps depend on the provider
  and the format (`gstplayer`'s segment seeks replay MP3 and AAC encoder
  padding); AUDIO-PLAN no longer calls every provider's loops gapless.
- 2026-12-04: from W6 (#9583, #9584). C3: a provider whose platform never
  gives up on a stall adds a 30 s no-progress `on_error`
  (`mediafoundation`, `gstplayer` RTSP); a live stream that stops gives
  `on_error`, never `on_eos`; `play()` after `on_error` does nothing for a
  URL that never opened and may reopen a stream that had played. No code
  change: every provider with streams already does this.

## Open questions

None open in `CONTRACTS.md`: O1-O4 are decided (above; O1 revised
2026-11-25, O3 by SP3, O4 by SP1 and W-SP1).

Spike SP8 (`MOBILE-AUDIO.md`) measures latency, concurrent sounds, loop
gaps and background behavior on the Android phone and the iPhone. It
informs the docs, except latency: its figures stay in the notes, and the
docs only say timing depends on the provider (C4). It doesn't block a
step.

## Spikes

Each plan has a "Spikes" section: SP1-SP4 on the Mac, W-SP1 and SP5-SP7 on
the Windows machine. A spike answers one question inside a time box and
writes `results/spikes/<name>.md` before the step that depends on it
starts.
