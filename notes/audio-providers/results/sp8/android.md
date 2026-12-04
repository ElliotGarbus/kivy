# SP8, Android half

2026-12-04, Pixel 8a (Android 17, API 37), the check app
(`android-check/`, `run_sp8.sh`, `src/sp8.py`; summary with
`android-check/sp8_summary.py results/<SERIAL>-sp8`). Kivy: master's CI
Android wheels `dev202612011445` with #9582's audio files overlaid
(`6af4feeab`: S1, #9576 and #9582), so `sdl3` as on S1 and `android` with
W4b's two-player loops. Rows and player states in `sp8/android/`.

Scope: items 2 and 3 of `MOBILE-AUDIO.md` SP8, as on the iPhone. Items 1
(start latency) and 4 (loop gap) are dropped for the same reasons as there
(O1 decided, C4); `android`'s loop gaps are in W4b. Item 5 is iOS only.

## Item 2: sounds at once

`tone10.wav` through one provider (`audio_output_provider=`), each looping
at volume 0.01, added 16 at a time up to 512; after each batch, 1 s, then a
failure is a load that raises, an `on_error`, or a sound not in `'play'`.

| Provider | Played | First failure |
|---|---|---|
| `sdl3` | 512 of 512 (35 s) | none |
| `android`, `loop` | 40 | sound 41: `on_error` "MediaPlayer error: unknown error (1, -19)"; 41-48 all failed the same way |
| `android`, no `loop` | 40 | the same |

The system log at sound 41:

    E AF::Track: Track(4411): no more tracks available
    E AudioTrack: createTrack_l(0): AudioFlinger could not create track, status: -12 output 0
    W NuPlayerRenderer: openAudioSink: non offloaded open failed status: -19

The first line is `audioserver`'s, the other two `mediaserver`'s:
MediaPlayer's audio tracks are created by the media server, not the app, so
the 40 is likely shared with whatever else plays through MediaPlayer on the
device at the time (inferred from the process IDs, not tested). A looping
`android` sound holds a second, prepared MediaPlayer for the next pass, but
it has no track until it starts, so `loop` doesn't halve the count.
`load()` itself never failed: the error comes at `play()`, through
`on_error`, as the contract asks (C3).

## Item 3: background

A looping `tone10.wav` (volume 0.3) through `sdl3`, then through
`android`, in one launch. `run_sp8.sh` presses Home 1.5 s after `play()`,
keeps the app out for 5 s (and once 60 s), brings it back, and reads the
app's players from `dumpsys audio` before, 1 s into the background, 1 s
before return, and after. The app samples `state` and `get_pos()` from the
Clock every 0.25 s; a Python thread notes the time every 0.25 s.

| Provider, lifecycle | Player while out (`dumpsys`) | Position before, after | Clock while out | Events |
|---|---|---|---|---|
| `sdl3`, default, 5 s | AAudio `paused` | 3.92, 4.64 (resumes where it was) | stopped | `on_play` only |
| `android`, default, 5 s | MediaPlayer `started`, `mutedState:none` | 3.21, 9.09 (played on) | stopped | `on_play` only |
| `sdl3`, `BLOCK_ON_PAUSE=0`, 5 s | AAudio `started` | 3.90, 9.66 (played on) | stopped | `on_play` only |
| `android`, `BLOCK_ON_PAUSE=0`, 5 s | MediaPlayer `started` | 3.44, 9.17 | stopped | `on_play` only |
| `sdl3`, default, 60 s | AAudio `paused` at 1 s and 59 s | 3.80, 4.52 | stopped | `on_play` only |
| `android`, default, 60 s | `started` at 1 s; both players `stopped` at 59 s | 3.44, then restarted on return | stopped | `on_play` only |

(The 0.7 s `sdl3` moves between the last sample before `on_pause` and the
first after `on_resume` are the time the app was still, or again, on
screen.) Every run: `on_pause` when the app leaves the screen, `on_resume`
on return, `state` `'play'` throughout, no `on_stop`, `on_eos` or
`on_error` until the script stops the sound.

- Kivy's main loop stops in the background whatever SDL's hint says:
  `window_sdl3.py`'s `mainloop()` waits in its own `_pause_loop` from
  `on_pause` to `on_resume`. With `SDL_HINT_ANDROID_BLOCK_ON_PAUSE=0` (set
  with `SDL_SetHint` before the window opens, confirmed with
  `SDL_GetHint`), SDL stops pausing its audio device, so `sdl3` plays on,
  but the Clock still doesn't run. The Python thread ran throughout (no gap
  over 0.26 s, 60 s runs included): the process wasn't frozen.
- `android`, 60 s: a looping sound stops after at most two passes in the
  background. The player queued with `setNextMediaPlayer()` takes over
  natively, but the provider handles completions on Kivy's thread
  (`_Listener` posts them), and that's where the pass after it is prepared
  and queued (`_on_completion`, `_arm`). On return the queued completion
  restarts the loop. By the same code, a sound that doesn't loop should
  play to its end in the background with its `on_eos` waiting for the
  return (not measured). Not changed in #9576:
  background playback isn't something either provider supports without a
  foreground service, and `sdl3` is first (O1). If wanted, the next pass
  could be armed on the players' thread instead.
- Android 17's background audio restrictions didn't touch a MediaPlayer
  that was already playing: `mutedState:none` and `started` for 60 s (until
  the loop ran out as above). This doesn't test starting playback from the
  background.
- Other apps' audio: neither provider requests audio focus (MOBILE-AUDIO);
  not measured here.
