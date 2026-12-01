# W-SP1. When does a provider notice a bad file? (Windows half)

Date: 2026-11-30. Kivy `upstream/master` `96f3c0646`, the same builds as
W1 (`results/W1.md`): Windows 11 (SDL3_mixer 3.2.0, GStreamer wheels
1.28.9), WSL2 Ubuntu 26.04 (SDL3_mixer 3.2.0, GStreamer 1.28.2), Android
on a Pixel 8a, API 37 (SDL3_mixer 3.2.4, master's `audio_android.py`).
`mediafoundation` rows come from SP5's scratch engine (`IMFMediaEngine`,
audio only; `results/spikes/SP5.md`), since the provider doesn't exist
yet.

Scripts: `spikes/W-SP1/wsp1_badfiles.py` (SP1's script for `sdl3`,
`gstplayer` and `android`) and `spikes/W-SP1/gst_error_timing.py` (step
2). Raw results: `results/spikes/W-SP1-{win,wsl2,android}.json`,
`results/{win,wsl2}-wsp1/gst_timing.json`, `results/spikes/SP5-timing.json`.

Status: done on Windows, WSL2 and Android; ready for the Mac to combine
with SP1. The Pi 5 run comes later as a check: it uses the same
SDL3_mixer 3.2.0, libFLAC/libvorbis decoders and GStreamer as WSL2, so the
same results are expected (unverified).

## Native load state

As in SP1. `sdl3`: `MIX_LoadAudio` returned an audio (`is_audio_set()`).
`gstplayer`: master's `load()` returns before GStreamer opens the file, so
the script polls the bus (`_update`) for up to 2 s after `load()` and
records whether an error or the preroll (`async-done`) comes first; an
error counts as `load_fails`. That's what C2's confirm-before-return will
see. `android`: `MediaPlayer.prepare()` inside `load()` didn't raise.
`mediafoundation`: `MF_MEDIA_ENGINE_EVENT_ERROR` before `LOADEDMETADATA`.

## Results

Outcomes as in SP1: `load_fails`, `play_fails` (`play()` failed, nothing
played), `stops_early` (played under 1 s, then stopped like a normal end),
`plays` (over 1 s). No file hung once the native load state was read
(the script's extra `hangs` outcome never occurred; see the `gstplayer`
bug below for master).

| Provider | Platform | File | Outcome | `length` | Played | Notes |
|---|---|---|---|---|---|---|
| sdl3 | all | notaudio.aiff/flac/mp3/ogg/wav | load_fails | 0 | | "Audio data is in unknown/unsupported/corrupt format" |
| sdl3 | all | damaged.aiff, damaged.mp3, damaged.wav | load_fails | 0 | | |
| sdl3 | Windows, WSL2 | damaged.flac | play_fails | 10.0 | 0 s | libFLAC: `MIX_PlayTrack` fails, "Seeking of FLAC stream failed: libFLAC seek failed." |
| sdl3 | Android | damaged.flac | stops_early | 10.0 | 0 s | dr_flac: ends 0.13 s after `play()`, only `on_stop` (as macOS) |
| sdl3 | Windows, WSL2 | damaged.ogg | stops_early | 0 | 0 s | libvorbis: loads with `length` 0, ends 0.04-0.1 s after `play()` |
| sdl3 | Android | damaged.ogg | play_fails | 0 | 0 s | stb_vorbis: "VORBIS_seek_without_length" (as macOS) |
| gstplayer | Windows, WSL2 | notaudio.aac/flac/m4a/mp3/ogg/opus/wav | load_fails | 0 | | "Could not determine type of stream." Windows 3-5 ms (aac 75 ms cold), WSL2 25-65 ms |
| gstplayer | Windows, WSL2 | damaged.aac, damaged.mp3 | load_fails | 0 | | "Could not determine type of stream." 3-43 ms |
| gstplayer | Windows, WSL2 | damaged.flac/m4a/ogg/opus | load_fails | 0 | | "No valid frames decoded before end of stream." Windows 82-130 ms, WSL2 28-186 ms |
| gstplayer | Windows, WSL2 | damaged.wav | stops_early | 0.683 | 0.68 s | prerolls; plays the 64 KiB of random bytes as PCM, then a normal end |
| android | Android | notaudio.aac/flac/m4a/mp3/ogg/opus/wav | load_fails | | | `prepare()` raises `JavaException` "Prepare failed.: status=0x1" (28-58 ms); master lets it escape `load()` |
| android | Android | damaged.mp3 | load_fails | | | same |
| android | Android | damaged.aac | stops_early | 0.021 | 0 s | ends 0.14 s after `play()` |
| android | Android | damaged.flac | stops_early | 10.0 | 0 s | ends 0.12 s after `play()` |
| android | Android | damaged.m4a | stops_early | 10.048 | 0 s | ends 0.63 s after `play()` |
| android | Android | damaged.ogg | stops_early | 6.436 | 0 s | `on_stop` three times |
| android | Android | damaged.opus | stops_early | -0.001 | 0 s | `on_stop` twice |
| android | Android | damaged.wav | stops_early | 10.0 | 0.68 s | noise, then a normal end at 0.97 s; `length` from the header |
| mediafoundation | Windows | notaudio.m4a/mp3/wav | load_fails | | | `MF_MEDIA_ENGINE_ERR_SRC_NOT_SUPPORTED` (0xC00D36C4), 9 ms |
| mediafoundation | Windows | damaged.aac/mp3/ogg | load_fails | | | same, 9-16 ms |
| mediafoundation | Windows | damaged.flac, damaged.m4a | stops_early | 10.0, 10.048 | 0 s | metadata loads; `ENDED` 6 ms after `Play()` and `currentTime` jumps to the duration |
| mediafoundation | Windows | damaged.wav | stops_early | 0.683 | 0.68 s | noise, then a normal end |

Load times, median of 20 (`--timing`): `sdl3` 0.15-1.1 ms on Windows and
Android, 3.5-21 ms on WSL2 (files on `/mnt/c`). `gstplayer` `load()` 1 ms
(Windows) and 5 ms (WSL2), then preroll 82-107 ms on Windows (145 ms for
the first ogg) and 17-32 ms on WSL2. `android` 45-57 ms.
`mediafoundation` 36-60 ms to metadata (57 ms cold).

## Master `gstplayer` bug (for W4a)

If the error is seen before `play()` (for example because `length` was
read: `_get_length()` polls the bus for up to 1 s), `_fail()` tears the
player down while `state` is `'stop'`. A later `play()` sets `state` to
`'play'` with no player, and `_update()` returns early forever because
`_error` is set: no `on_stop`, `state` stays `'play'`. W1's probe hit
this for `damaged.flac/m4a/mp3/ogg/opus` on Windows and WSL2 (5 s
timeout). C2's confirm-before-return removes the path (`load()` raises),
and W4a's C4 table makes `play()` after an error a no-op.

## Answer

Combined with SP1 (macOS, iOS), the same three later failure kinds
appear, plus one detail for kind 2:

1. `play()` fails at once: `sdl3` flac with libFLAC (desktop), `sdl3` ogg
   with stb_vorbis (Android, Apple), `avplayer` flac.
2. The track ends at once having played nothing: `sdl3` flac with
   dr_flac, `sdl3` ogg with libvorbis (`length` 0), `android` aac, flac,
   m4a, ogg, opus (`length` 10, 6.4, 0.02 or -0.001), `mediafoundation`
   flac and m4a. SP1's rule "ended with nothing played while `length > 0`"
   misses the libvorbis and `android` opus cases (`length` 0 or
   unknown), and `mediafoundation` reports the position at the duration
   after such an end, so `get_pos()` can't tell either.
3. The framework plays random data as audio: `damaged.wav` on every
   provider that opens it (`gstplayer`, `android`, `mediafoundation`,
   `avplayer`), and `avplayer` aiff, caf, m4a, `notaudio.mp3`. Nothing to
   detect.

Every `notaudio` file fails at the framework's open on every provider
(`avplayer` mp3 excepted, SP1), so C8 test 7 (fallback) works once
`load()` raises.

`gstplayer` with C2's confirm-before-return catches every bad file at
load except `damaged.wav`: all errors arrive within 186 ms, far inside
C2's 2 s timeout. The cost is the wait for preroll on good files: about
90-105 ms per `load()` on Windows, 20-30 ms on WSL2.

## Proposed changes (with SP1's, before editing `CONTRACTS.md`)

- C2: as SP1 proposes. Add: `android` turns `prepare()`'s
  `JavaException` into `SoundLoadError` and releases the `MediaPlayer`
  (W4b); `gstplayer` raises when the bus error arrives before preroll
  (W4a); `mediafoundation` raises on `ERROR` before `LOADEDMETADATA` (W3).
  The 2 s timeout stays (slowest error 186 ms, slowest preroll 145 ms;
  SP5: metadata within 60 ms, errors within 16 ms).
- C3, case 2: "playback ended having played nothing", measured as wall
  time from `play()` to the end against the expected duration (for
  example under 10 % of `length`, or under 0.2 s when `length` is 0 or
  unknown), not by `get_pos()`. Then `on_error` instead of
  `on_stop`/`on_eos`. Implemented by S4 (`sdl3`), S3 (`avplayer`), W3,
  W4b; `gstplayer` doesn't need it (its damaged files fail at load).
- `sdl3`: a load with `length` 0 is `damaged.ogg` on desktop (libvorbis)
  and Android (stb_vorbis); S4 could raise `SoundLoadError` for it
  without predecoding. Predecoding small files (SP1) still covers flac.
- `android` (W4b): exactly one `on_stop`/`on_error` per end; today
  `damaged.ogg` gives three and `damaged.opus` two.
- C7: `android` reports `length` -0.001 for `damaged.opus` (unknown
  duration); return 0 for unknown, as C7 says.
- C8 test 11 (`damaged`): as SP1 proposes; no `_KNOWN_FAILURES` needed for
  `gstplayer`. Files played as noise (`damaged.wav` everywhere) need only
  an end with one terminal event.
- O4: answered for every platform except the Pi (expected as WSL2).
