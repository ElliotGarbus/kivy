# SP8, iPhone half

2026-12-02, iPhone 18 Pro Max (iOS 27), Python 3.15, the check app
(`ios-check/`, scenarios `sp8count` and `sp8live`). Logs in `ios-logs/`.

Scope: items 2, 3 and 5 of `MOBILE-AUDIO.md` SP8. Items 1 (start latency)
and 4 (loop gap) were dropped: the defaults they were meant to inform are
decided (O1; iOS keeps SDL's category), the contract leaves start timing to
the provider (C4, 2026-12-02) with no measured figures in the docs, and
loop gaps are known (`sdl3` gapless by W4c's loopback; `avplayer` loops
natively with `numberOfLoops = -1`).

Wheels: `sp8count`, `live-sdl3` and `live-avplayer-before-fix` used M6's
wheels from the earlier iPhone run; the other runs used M6 `f778314f9`,
which has the session fix below (S3 `4af53f9fe`).

## Item 2: sounds at once

`tone10.wav` sounds, each looping, added 16 at a time up to a cap of 512.
Both providers loaded and played all 512, every one in `state` `'play'`
1 s later, no `on_error` (a failed `AVAudioPlayer.play()` would have given
one). `sdl3` took 7.8 s, `avplayer` 9.4 s. No per-sound limit to report.

## Items 3 and 5: session, silent switch, background

A looping `tone10.wav` (volume 0.3) through one provider only, with music
playing in the Music app. Steps on screen: listen, Silent Mode on, Silent
Mode off, Home Screen for about 5 s, back. Heard by the user; state,
position and lifecycle from the log.

| Provider, category | Session after | Music | Silent Mode | Home Screen |
|---|---|---|---|---|
| `sdl3`, default | `playback`, mix + duck | ducked | no effect | tone fades; resumes on return |
| `avplayer`, default, before the fix | `playback`, mix + duck | **stopped** | no effect | tone fades; resumes on return |
| `avplayer`, default | `playback`, mix + duck | ducked | no effect | tone fades; resumes on return |
| `sdl3`, `ambient` | `ambient`, mix | unchanged | mutes | tone fades; resumes on return |
| `avplayer`, `ambient` | `ambient`, mix | unchanged | mutes | tone fades; resumes on return |

- Every run: `on_pause` (dispatched twice) when the app leaves the screen
  and `on_resume` on return. The app has no `audio` background mode, so
  iOS suspends it: the log stops, the sound stops being heard, and it
  carries on from where it was on return. `state` stays `'play'`
  throughout and no `on_stop`, `on_eos` or `on_error` is dispatched; the
  only event in each run is the first `on_play`.
- `avplayer` before the fix played on for about 2 s after `on_pause`
  (position 6.27 to 8.23 over a 5.7 s gap) before going quiet.
- With `kivyforge run`, the app is suspended in the background as usual
  (the debugger doesn't keep it running).

## Finding: `avplayer` stopped other apps' audio (fixed)

`load()` queued `prepareToPlay()`, which activates the audio session, and
the category was set only at the first `play()`. The session was activated
with iOS's default `soloambient`, which stops other apps' audio; by the
time the category changed to `playback` with mix + duck, Music had already
stopped. S3 `4af53f9fe` sets the category before `prepareToPlay()` (when
the sound loads, as `sdl3` does when its device opens), with a unit test;
M6 `f778314f9` does the same for streams, at stream open. The fixed run
above shows Music ducking.
