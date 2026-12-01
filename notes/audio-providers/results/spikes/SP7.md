# SP7. Media3 load wait across threads

Date: 2026-11-30. Pixel 8a, Android 17 (API 37). The Android check app
(`android-check/`, Kivy `3.0.0.dev202611071844`, Python 3.14.6, pyjnius)
with `androidx.media3:media3-exoplayer:1.11.1` added to
`[tool.kivy.android.gradle]`. Media3 1.11.1 needs `compile_sdk = 36`;
with kivyforge's default (`target_sdk`, 35) the Gradle build fails.

Code: `spikes/SP7/sp7.py`, run by `android-check/run_sp7.sh SERIAL`
(copies it into the app and sets `mode.txt`). Raw results:
`android-check/results/56051JEKB16396-sp7{-run1,-run2,}/sp7.json` (three
runs, the same within a few ms; the numbers below are from runs 2 and 3,
run 1 lacked the UI-thread check and the event times).

Each load does what C2 has the Media3 backend do: Kivy's thread posts a
`Runnable` to the UI thread (`Activity.runOnUiThread`), which builds the
ExoPlayer (audio attributes `USAGE_MEDIA`/`CONTENT_TYPE_MUSIC`, no audio
focus), adds a `Player.Listener`, sets the `MediaItem` and calls
`prepare()`; the listener sets a `threading.Event` on `STATE_READY` or
`onPlayerError` and reads `getDuration()` there; Kivy's thread waits on
the event with a 2 s timeout. The player is only touched on the UI thread.

## 1. Deadlock and timing

No deadlock in any context: a load at import time (before `App.run`), in
`build()`, in `on_start()` and in an asyncio task all completed.
`Event.wait()` releases the GIL, so the `Runnable` and the listener
(Python, on the UI thread) run while Kivy's thread waits. They do need
the GIL: with Kivy's thread busy-waiting instead (holding the GIL), each
load took 1.46-1.59 s instead of 0.2 s. W5 must wait with
`Event.wait()` (or another call that releases the GIL), never poll in
Python.

The listener and the `Runnable` run on the UI thread (thread name
`SDLActivity`: SDL3 renames the main thread).

Time from `load()` to the event, `short1.mp3`:

| When | Media3 `STATE_READY` | `MediaPlayer.prepare()` (today) |
|---|---|---|
| Cold (first ExoPlayer in the process, at import) | 272-283 ms | |
| In `build()`, `on_start()` | 53-67 ms | |
| Later (task, 0.5 s and 3 s after start) | 172-288 ms, median about 225 ms | 29-47 ms |

The fast loads in `build()` and `on_start()` are probably Android's CPU
boost at app launch; every later load, at 0.5 s or 3 s, was 4 to 7 times
slower than `MediaPlayer`. Other files, later:

| File | `STATE_READY` | Duration known (`onTimelineChanged`) | `MediaPlayer` |
|---|---|---|---|
| short1.m4a | 243-305 ms | 99 ms | 47-52 ms |
| short1.aac (ADTS) | 255-283 ms | 215 ms (see below) | |
| short1.wav | 106-149 ms | 80 ms | 46-61 ms |
| short1.ogg | 242-264 ms | 95 ms | 48-60 ms |
| short1.opus | 306-350 ms | 162 ms | |
| short1.flac | 226-262 ms | 73 ms | |
| tone10.mp3, tone10.m4a | 200-287 ms | 80-95 ms | |
| damaged.m4a | 484-575 ms | 58 ms | |

Errors:

| File | Media3 error | After | `MediaPlayer` |
|---|---|---|---|
| notaudio.mp3 | `ERROR_CODE_PARSING_CONTAINER_UNSUPPORTED` | 210-237 ms | `IOException` "Prepare failed" in 45-49 ms |
| notaudio.m4a | the same | 114-136 ms | |
| damaged.mp3 | the same | 355-367 ms | |
| missing.mp3 | `ERROR_CODE_IO_FILE_NOT_FOUND` | 55-60 ms | `FileNotFoundException` in 12 ms |

The slowest load was 575 ms (`damaged.m4a`), well inside C2's 2 s. **No
change to C2's timeout.**

Where the time goes: posting to the UI thread 5-65 ms (it is busy
releasing the previous player in this sequence), `ExoPlayer.Builder.build()`
to `prepare()` about 20 ms, then the duration is known after about 80 ms
and `STATE_READY` comes about 120-150 ms later: ExoPlayer creates the
decoder (`MediaCodec`) and the `AudioTrack` before it reports ready.
`MediaPlayer.prepare()` only parses the file; its decoder and track are
created at `start()`.

`length` at `STATE_READY`: exact for every file except ADTS `.aac`, whose
duration ExoPlayer estimates; it was `C.TIME_UNSET` at `STATE_READY` in
run 1 and 1033 ms (the true length is about 1.0 s; `MediaPlayer` and
Media Foundation say 1.045-1.093) in runs 2 and 3, known 215 ms after the
load started. Media3 trims the mp3 encoder delay (999 ms); `MediaPlayer`
doesn't (1032 ms).

## 2. Audio-only playback with no `Surface`

`short1.mp3` and `tone10.mp3` played to the end (`STATE_ENDED`), with no
video output set. The app's own log lines during playback are routine
platform ones (`SpeakerLayoutUtil`, `CCodec` resource queries,
`AudioTrack` timestamp correction, `AIBinder_linkToDeath`); nothing from
ExoPlayer, and nothing about a missing `Surface` or video renderer.
`STATE_ENDED` came 210-245 ms after the duration, counting from the
`play()` call on Kivy's thread.

The listener has about 30 default methods and ExoPlayer calls 14 of them
for one load and play (`onEvents`, `onTimelineChanged`,
`onPlayerStateChanged`, ...). A pyjnius `PythonJavaClass` that defines
only the two it needs prints a "Python/java method missing" report for
every other call; the spike overrides `invoke()` to dispatch by method
name and return `None` for the rest. `equals` must work
(`removeListener` calls it): compare `hashCode()` values. W5 should use
the same override, or a polling `Runnable` as the video provider does.

## 3. 20 sounds in a row, and the 40-track limit

20 loads in a row (mp3, m4a, wav, ogg, aac, all kept): 3.6-3.7 s in
total, 200-208 ms median, 239 ms max. One of the 20 played to the end.
`MediaPlayer`: 50 loads in 2.55 s (about 51 ms each).

**Media3 can hold at most 40 loaded sounds.** Loads 41 to 50 failed after
330-530 ms with `ERROR_CODE_AUDIO_TRACK_INIT_FAILED`
(`AudioTrack.Builder.build()` throws "Cannot create AudioTrack"), in all
three runs. Every prepared ExoPlayer holds an `AudioTrack` in the app's
process, and Android allows an app 40 tracks. Releasing players frees
them (after releasing all 50, the next loads worked). `MediaPlayer`
doesn't hit this: 50 prepared players, and the first and the 50th both
played, because its tracks are created at `start()`, in the media
server. Each ExoPlayer also has its own playback thread and decoder
while loaded. Releasing 50 ExoPlayers took 1.2 s on the UI thread;
50 `MediaPlayer`s 0.34-0.37 s.

## Changes to W5's design

- Load: as C2 and W5 say, wait on Kivy's thread with
  `threading.Event.wait(2)` for `STATE_READY` or `onPlayerError`; create
  and call the player only on the UI thread; read `getDuration()` in the
  listener. Waiting for the duration only (about 80 ms) would be faster,
  but decoder and `AudioTrack` failures would then come after `load()`
  returned; keep `STATE_READY`.
- `length`: map `C.TIME_UNSET` to 0, and update it on
  `onTimelineChanged` (ADTS `.aac` may not have it at `STATE_READY`).
- Errors: put `getErrorCodeName()` in the `SoundLoadError` message.
- **`AUDIO_TRACK_INIT_FAILED` at load: fall back to the `MediaPlayer`
  backend for that sound** (log at debug). Without it, an app with more
  than 40 loaded sounds on the `android` provider gets `None` from
  `SoundLoader` for the 41st, while the same app works on today's
  provider. Video players count against the same 40.
- Document in the `android` provider and the Android packaging guide's
  "Playing audio": a Media3 load takes about 0.2 s (`MediaPlayer` about
  0.05 s); 40 Media3 sounds at most at once; `unload()` sounds that are
  no longer needed. Short effects belong on `sdl3`, which takes wav,
  ogg, mp3 and flac on Android (W1); `android` gets m4a, aac and (on
  master) opus.
- Listener: override `invoke()` as above (or poll), and `equals`/
  `hashCode` must work.
- Docs: Media3 1.11.1 needs `compile_sdk = 36`; the packaging guide's
  Media3 example (shared with video) should say so.
