# SP1. When does a provider notice a bad file? (Mac half)

Date: 2026-11-30. macOS, Python 3.14.7. Kivy master `96f3c0646` with
#9529 and #9530 merged (rubicon-objc `avplayer`), rubicon-objc 0.6.0,
SDL 3.4.20 / SDL3_mixer 3.2.0 from `KIVY_DEPS_ROOT`. Scratch worktree
`kivy-audio-sp1`, with `audio_sdl3.pyx` patched to read
`KIVY_SDL3_PREDECODE=1` for step 3 (scratch only).

Script: `spikes/SP1/sp1_badfiles.py`. Raw results:
`results/spikes/SP1-macos.json` (streaming, as master) and
`SP1-macos-predecode.json`; the general probe on the same build:
`results/macosx-sp1-master-rubicon/probe.json`.

Status: done on macOS and the iPhone 18 Pro Max (iPhone19,3, Python 3.15,
iOS wheels of the same scratch build, through `ios-check`, streaming only).
The iPhone gives the same outcome and `length` for all 22 file/provider
pairs (`results/spikes/SP1-ios.json`); only the noise durations differ
slightly (0.63 s against 0.75 s for `damaged.aiff`/`caf`).

## Question

C2 assumes `load()` raises for a file that can't be played. `sdl3` loads
with `predecode=False` (decode during playback), and `AVAudioPlayer` may
read only the header at init. Which failures does `load()` catch?

## Fixtures

`notaudio.<ext>`: 4 KiB of random bytes. `damaged.<ext>`: the `tone10`
file's header (everything before the audio data), then 64 KiB of random
bytes (`tools/make_fixtures.py`).

## Results

"Native load" is what master's provider got from the framework (master
never raises; it returns a `Sound` either way). Outcomes: `load_fails`
(native load failed), `play_fails` (`play()` logged a failure, nothing
played), `stops_early` (played under 1 s, then stopped like a normal end),
`plays` (played over 1 s).

| Provider | File | Outcome | `length` | Played | Notes |
|---|---|---|---|---|---|
| sdl3 | notaudio.flac/mp3/ogg/wav | load_fails | 0 | | "Audio data is in unknown/unsupported/corrupt format" |
| sdl3 | damaged.wav | load_fails | 0 | | header's data size exceeds the file |
| sdl3 | damaged.mp3 | load_fails | 0 | | |
| sdl3 | damaged.flac | stops_early | 10.0 | 0 s | track ends 0.1 s after `play()`; only `on_stop`, as for a normal end |
| sdl3 | damaged.ogg | play_fails | 0 | 0 s | `MIX_PlayTrack` fails: "stb_vorbis_seek: VORBIS_seek_without_length" |
| avplayer | notaudio.aac/aiff/caf/flac/m4a/wav | load_fails | 0 | | `initWithContentsOfURL:error:` returns nil |
| avplayer | notaudio.mp3 | stops_early | 0.026 | 0.026 s | accepted: a false MP3 frame sync in random bytes; 26 ms of noise |
| avplayer | damaged.aac, damaged.mp3 | load_fails | 0 | | |
| avplayer | damaged.flac | play_fails | 10.0 | 0 s | `play` returns NO |
| avplayer | damaged.aiff, damaged.caf | stops_early | 10.0 | 0.75 s | plays the 64 KiB of random bytes as PCM: 0.75 s of full-scale noise, then a normal end |
| avplayer | damaged.wav | stops_early | 0.683 | 0.68 s | same; `length` from the actual data size |
| avplayer | damaged.m4a | plays | 10.0 | 2.7 s | decodes random bytes for 2.7 s, then a normal end |

Step 3, `MIX_LoadAudio(..., predecode=True)`:

- `notaudio.*`, `damaged.wav`, `damaged.mp3`: still fail at load.
- `damaged.flac`, `damaged.ogg`: still load, but `length` is 0 (nothing
  decoded) instead of the header's 10 s; playing stops at once. So with
  predecoding, "loaded with `length` 0" identifies both.
- Load time (median of 20): `short1` 0.04-0.54 ms both ways; `tone10`
  0.1-0.4 ms streaming against 0.2-2.5 ms predecoded. The cost that
  matters is memory: predecoding keeps the whole decoded file in memory,
  which for music is tens of MB per track, and grows with every loaded
  `Sound`.

`avplayer` load times: 7-9 ms for every file (`AVAudioPlayer` init plus
`prepareToPlay`).

## Answer

`load()` catches every `notaudio` file on both providers except
`avplayer`'s `notaudio.mp3`, and some `damaged` files. It can't catch the
rest, which fail in three later ways:

1. `play()` fails at once (`sdl3` ogg, `avplayer` flac). The provider
   knows: `MIX_PlayTrack` returns false; `AVAudioPlayer.play` returns NO.
2. The track ends at once having played nothing (`sdl3` flac: `get_pos()`
   still 0, `length` 10). The provider can tell: an end with nothing
   played while `length > 0`.
3. The framework plays the random data as audio, then ends normally
   (`avplayer` aiff, caf, wav, m4a, and `notaudio.mp3`). Indistinguishable
   from a real file; nothing to detect.

## Proposed changes (to combine with W-SP1 before editing `CONTRACTS.md`)

- C2: `load()` raises when the framework's open or load fails; it isn't
  required to validate the audio data. State that some damaged files load
  and fail later (C3), and some play as noise.
- C3: a provider dispatches `on_error` (not `on_stop`/`on_eos`) when
  `play()` fails natively (cases 1), and when playback ends having played
  nothing while `length > 0` (case 2). S4 (`sdl3`) and S3 (`avplayer`)
  implement both.
- `sdl3` predecode: not by default (memory). S4 can use it as a check for
  small files only (for example under 1 MB, typical for sound effects),
  raising `SoundLoadError` when the predecoded `length` is 0, which turns
  cases 1 and 2 into load failures for exactly the files where fallback
  matters most. Decide in S4 after W-SP1.
- C8 test 7 (`notaudio`, fallback): `avplayer` + mp3 goes into
  `_KNOWN_FAILURES` (`('avplayer', '*', 'mp3', 7)`).
- C8 test 11 (`damaged`): require only that playback ends (no hang),
  `state == 'stop'`, and exactly one terminal event, `on_error` or
  `on_eos`; for a provider that implements cases 1 and 2, require
  `on_error` for those files. Don't require `on_error` for files a
  framework plays as noise.
- O4: answered for macOS as above; close it after W-SP1.
