# W4b: `android` (`MediaPlayer`) meets the contracts

Draft PR [#9576](https://github.com/kivy/kivy/pull/9576), branch
`audio-android-contract` (`7f24573cd`, on master `6b70fbbee`). Measured
2026-12-01 on a Pixel 8a (API 37) in the android-check app: master CI wheels
(`3.0.0.dev202612011445`) with the test branch's audio Python files laid over
them (`make_wheels.py`): S1 and S2 `420f977ff` merged, plus the provider.

Tools: `android-check/run_w4b.sh` and `src/w4b.py` (probe; `PHASES` picks
parts), `tools/w4b_analyze.py` (microphone recordings). Raw rows in
`android-w4b/`.

## S2 in the app

| Run | Result |
|---|---|
| Master provider (S2 report, `S2-windows.md`) | 12 `android` tests fail, every extension |
| W4b, S2 as is (`s2-behavior.log`) | 171 passed, 10 failed, 35 xfailed |
| W4b, S2 with the start latency allowed for (`s2-behavior-latency-allowed.log`) | 181 passed, 35 xfailed |

The 10 failures are all start latency (below): `test_pause` for all 7
formats (position 0.05-0.13 s after 0.3 s of play; the test wants > 0.15)
and `test_play_to_end` for opus, m4a and aac (1.30-1.36 s for a 1 s sound;
±0.3 allowed). Allowing for it means 0.6 s instead of 0.3 s before
`pause()` in `test_pause`, and `LENGTH + 0.35` in `test_play_to_end`. With
those, `test_pause`'s resume checks pass too. Hand-off to the Mac (S2 owns
these tolerances).

## Start latency (`run1`, `run2`)

`MediaPlayer.start()` on a prepared player, 1 s files:

| Measure | Result |
|---|---|
| Position first moves | 80-230 ms after `start()` |
| Tone heard (microphone, wav / m4a) | 234 / 325 ms after `start()` |
| Completion vs heard end | completion 14 ms before the tone stops (1223 / 1237 ms for wav) |
| Audio attributes | no difference: legacy `STREAM_MUSIC` (Kivy's), `USAGE_MEDIA`, `USAGE_GAME`, `USAGE_GAME` + `FLAG_LOW_LATENCY` |
| `seekTo(0)` before `start()` | no difference |
| Started silently 0.3 s, paused, `seekTo(0)`, 0.5 s later | position moves after 25-45 ms; heard after 133-138 ms |
| The same after 5 s idle | 80-90 ms, and the first position read is stale (the paused one) |

So warming players up in `load()` wouldn't help an app that loads at start
and plays later. The provider's docstring says `MediaPlayer` starts 0.1-0.3 s
late and points to `sdl3` for effects.

## Loop gaps (`run2`, `run3`, `run4`, `run5`)

Microphone recordings (`AudioRecord`, `UNPROCESSED` source, 48 kHz) of
`short1.*` (440 Hz) looping for 5.5 s at 60% media volume, band-passed to
380-500 Hz; a gap is a run below 25% of the tone's median level, 1 ms or
longer.

| Format | `setLooping(True)` | Two raw players, `setNextMediaPlayer()` | Provider (two runs) |
|---|---|---|---|
| wav | 195-216 ms | none | none |
| flac | 195-235 ms | none | none; 1.5-2 ms dips once, 5.2 s in |
| mp3 | 256-276 ms | none | none |
| ogg | 276 ms | none | none; 4 ms dips as the tone starts and 5.2 s in |
| opus | 278 ms | 2.5-3 ms | 1.5-3.5 ms |
| m4a | 256 ms | none | none |
| aac (ADTS) | 295 ms | 41 ms | 27-41 ms |

`setLooping()` loses 0.2-0.3 s per wrap on this phone, so it isn't gapless
enough. The pair works only if the finished player is `reset()` and prepared
again: re-queueing it after just `seekTo(0)` played two passes, then the
completions came every 10-30 ms with `IllegalStateException`s and the sound
went silent (console output only; that run's file was overwritten).

Positions with the pair (`run5` traces): wall time minus position is
constant within a pass and steps by exactly the length per pass, but the old
player's completion arrives 0.3-0.6 s before its pass is heard to end, and
the new player then reports a stuck, wrong value until about 0.25 s into its
own audible pass. The provider follows on from the last position read until
0.35 s after the predicted start of the next pass; positions then rise
smoothly and wrap once per pass. m4a corrects by about 40 ms at that point,
because `length` (1.045 s) includes the encoder priming that playback trims.

## Damaged files with `loop = True` (`run1` master-style, `run4` provider)

| File | `setLooping` (first provider draft) | W4b provider |
|---|---|---|
| damaged.wav | loops the 0.68 s of noise forever | `on_error` after 0.44 s (passes far shorter than the 10 s header length) |
| damaged.flac | `'play'` forever at position 0, no event | `on_error` after 0.2 s |
| damaged.m4a | `'play'` forever at position 0, no event | `on_error` after 0.9 s |
| damaged.ogg | `on_error` after 0.14 s | `on_error` after 0.15 s |
| damaged.aac | `'play'` forever at position 0 (length 0.021) | `SoundLoadError` (length under 0.1 s for a 64 KiB file) |
| damaged.mp3 | `SoundLoadError` ("Prepare failed.: status=0x1") | the same |
| damaged.opus | `SoundLoadError` (duration -1) | the same |

## Lifecycle (C9, `run4`)

50 load/play/stop/unload cycles of `short1.ogg` (9 s), then 20 sounds
dropped while playing: no `_Listener` or sound alive after `gc.collect()`,
and no error lines from the app's process or `MediaPlayer`/`NuPlayer`/
`AudioTrack` in logcat between the markers.

## Player thread and held early seeks (2026-12-03, `69dafa569`)

`69dafa569` moves every `MediaPlayer` call and listener onto one
`HandlerThread`, runs seeks one at a time with `start()` waiting for them,
and holds a seek of a player that started less than 0.5 s ago until its
position moves (or the 0.5 s pass). The hold works around an Android bug:
a seek that lands while a new player's decoder reports its first output
format leaves the player silent until reset, every later `start()`
completing at once or never (`audio sink is not ready` in logcat). Filed
as [593149488](https://issuetracker.google.com/issues/593149488);
`mediaplayer-issue-draft.md` has the analysis and `repro/seek-after-start/`
a plain Java reproducer. With that app: seeks 60-90 ms after `start()`
broke 8-10 of 120 players per run; waiting for the position to move first,
0 of 120; pausing in the window and seeking 200 ms later, 0 of 120.

Pixel 8a, master CI wheels with `69dafa569` laid over them (raw files in
`android-w4b/fix-2026-12-03/`):

| Run | Result |
|---|---|
| S2 from M6 `0c70365e6` (S2 `200f54a2f` tolerances), all tests | 188 passed, 40 xfailed; no `android` failures |
| Seek-after-start probe (play, wait 0-400 ms, seek 0.5, stop, play, check the end; 8 per format and delay) plus `test_random_operations` | 0 of 336 players silent (before the hold: 1 of 8 at 60 ms for wav, flac, mp3, opus); `test_random_operations` passes for all 7 formats |

Neither run logged `audio sink is not ready`.

The loop, damaged-file and lifecycle checks again with `69dafa569`
(`run6-*`, `run7-lifecycle.json`), as the thread change touches all
three:

- Loop gaps (microphone, as above): none at the wraps for wav, flac, mp3,
  ogg and m4a; opus 2-2.5 ms at every wrap; aac 26-40 ms at some. A few
  1.5-4 ms dips in mp3, m4a and ogg fall between wraps, in clusters about
  30-40 ms apart, which looks like room or microphone noise; ogg's 12-18
  ms dips come as the tone starts, where `run4` had 4 ms.
- Damaged files with `loop = True`: as in the table above; `on_error`
  after 0.55 s (wav), 0.31 s (flac, ogg) and 0.89 s (m4a); mp3, opus and
  aac raise `SoundLoadError`.
- Lifecycle: no listener alive 0.3 s after the 50th `unload()` (one just
  after it: `unload()` releases the players on the players' thread, which
  holds the listeners until then), no dropped sound or listener alive, and
  no error lines from the app or `MediaPlayer`/`NuPlayer`/`AudioTrack`.

## Position stepping back early in a pass (2026-12-04, `d0798bd55`)

M6's behavior suite (`aaa6d69ed`'s `test_audio_behavior.py`, with the http
cases) on the Pixel 8a with the final #9582 code: 206 passed, 40 xfailed,
1 failed, `test_pause[android-wav]`: it pauses once `get_pos()` is past
0.2 s, and `get_pos()` right after read 0.124. The older `test_pause`
waited a fixed 0.3 s, so it never saw this. Reruns of the `android` pause
tests: 1 of 3 failed the same way (0.142); 2 of 4 runs in all.

`android-check/run_pos.sh` (`src/posprobe.py`) reads `get_pos()` every
10 ms over the first second of play, 6 plays each of `short1.wav`, `.mp3`
and `.ogg` (`android-pos/posprobe.json`). The position starts moving
0.14-0.23 s after `play()`, runs 40-70 ms ahead of the sound, and steps back
once when it reads 0.22-0.25 s (the first `AudioTrack` timestamp replacing
NuPlayer's estimate), then rises steadily: 18 of 18 plays, every format.
WAV fails the test because it reaches 0.2 s soonest and lands at
0.155-0.17, around the test's 0.15 s limit.

Fix: `get_pos()` keeps the last position read from the player and reports
it while a new reading is up to 0.25 s lower; `_seek_to()` (play, seek,
stop, the loop fallback) and `_reset_transport()` (unload, errors, a
gapless handover) clear it. After: the full suite 207 passed, 40 xfailed
(`android-pos/behavior-after.log`), and the `android` pause tests passed
in 5 of 5 more runs.

## For W5 (Media3 routing)

PLAN-WINDOWS W5: "Choose 2 if W4b step 5 finds `MediaPlayer.setLooping`
gapless enough, otherwise 1." `setLooping` isn't (0.2-0.3 s), but the W4b
provider doesn't use it: its two-player loop is gapless for wav, flac, mp3,
ogg and m4a. Raw `.aac` (41 ms) and opus (2-3.5 ms) still have small gaps,
and the start latency is the same for every attribute. Media3's
`REPEAT_MODE_ONE` would be needed only for those, so option 2 (Media3 for
`http(s)` only) now looks enough; the choice is W5's.
