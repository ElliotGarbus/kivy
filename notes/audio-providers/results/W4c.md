# W4c: `sdl3` contract results (S4)

S4 is `origin/audio-sdl3-contract` `19cda2c98` (S1, S2 and the `sdl3`
contract work), measured 2026-12-01. Tests: `test_audio_behavior.py -k sdl3`,
`test_audio.py` and `test_audio_contracts.py`. Measurements:
`tools/w4c_measure.py` (`W4c-<label>.json`): every `damaged.*` fixture
`sdl3` claims, with `loop` off and on, and loop gaps by loopback capture
(SP6's detector: silent 0.5 ms windows under 10% of the 95th percentile).

## Tests

| Platform | SDL3 / SDL3_mixer | Behavior (`-k sdl3`) | `test_audio.py` + contracts | Logs |
|---|---|---|---|---|
| Windows 11, Python 3.12 | `kivy_deps.sdl3` 0.1.0 (3.4.2 / 3.2.0) | 89 passed, 1 xfailed | 87 passed, 1 xfailed | `win-w4c/*-0.1.0.*` |
| Windows 11, Python 3.12 | official 3.4.20 / 3.2.4 DLLs | 89 passed, 1 failed: `test_load[sdl3-aiff]` XPASS(strict) | 87 passed, 1 xfailed | `win-w4c/*-official.*` |
| WSL2 Ubuntu 26.04, Python 3.14 | upstream's Linux deps (3.2.0) | 89 passed, 1 xfailed | 87 passed, 1 xfailed | `wsl2-w4c/*-3.2.0.*` |
| WSL2 | W2's 3.2.4 build | 89 passed, 1 failed: `test_load[sdl3-aiff]` XPASS(strict) | | `wsl2-w4c/behavior-3.2.4.*` |
| Pi 5, Raspberry Pi OS | upstream's Linux deps (3.2.0) | 89 passed, 1 xfailed | 87 passed, 1 xfailed | `pi5-w4c/` |
| Pixel 8a, API 37, check app | real wheels from S4 (kivy-mobile-wheels CI, publish off, `3.0.0.dev202612020039`) | `sdl3` 90 passed (wav, flac, mp3, ogg, aiff); `android` 84 failed, 42 passed | not run in the app | `android-w4c/` |

The xfail in the behavior suite is `test_load[sdl3-aiff]` (`_KNOWN_FAILURES`,
`linux` and `win`); in the other two it is `gstplayer`'s `_NOT_RAISING_YET`
entry, not `sdl3`.

The only `sdl3` failure is with SDL3_mixer 3.2.4: its AIFF decoder loads
`short1.aiff` (`length` 1.0, as in W2), so the `('sdl3', 'linux'|'win',
'aiff', 'test_load')` entries pass, and strict xfail turns that into a
failure. They hold for 3.2.0 only. When the deps move to 3.2.4 (M1) they go;
until then a 3.2.4 build fails them.

On Android the 84 failures are all master's `android` provider: 12 tests for
each of its 7 formats, the set the S2 report has and W4b fixes (W4b is not
in S4). `sdl3` passes everything there, aiff included (no entry for
`android`).

## Damaged files

`damaged.wav`, `.mp3` and `.aiff` raise `SoundLoadError` ("Audio data is in
unknown/unsupported/corrupt format"), `damaged.ogg` raises it with "The file
has no audio frames", on every build. `damaged.flac` loads (`length` 10.0)
and ends in `on_error` with `state` `stop`, with `loop` off and on:

| Build | `damaged.flac` after `play()` |
|---|---|
| 0.1.0 (libFLAC), Windows | `on_error` from `play()` (0.0 s), no `on_play`: "Unable to play: Seeking of FLAC stream failed: libFLAC seek failed" |
| 3.2.0, WSL2 and Pi 5 | the same (0.001 s) |
| official 3.2.4 (dr_flac), Windows | `on_play`, then `on_error` after 15-47 ms (loop off) and 94 ms (loop on): "Playback ended after 0.02 s of 10.00 s; the audio data may be damaged" |
| 3.2.4, WSL2 | `on_play`, then `on_error` after 85-90 ms |

So with `loop` on it does not restart the damaged file over and over: the
early end is caught before the stopped callback restarts it.

## Loop gaps

Loopback capture of the default output, `volume` 0.5, `loop = True`.
`tone10.wav` 22 s (two restarts), `short1.*` 5.5 s (five restarts),
`tone10.wav` at `pitch = 1.5` 15 s:

| File | Windows 0.1.0 | Windows official 3.2.4 | WSL2 3.2.0 | WSL2 3.2.4 | Pi 5 3.2.0 |
|---|---|---|---|---|---|
| `tone10.wav` | none | none | none | none | none |
| `short1.wav`, `.ogg`, `.flac`, `.mp3` | none | none | none | none | none |
| `short1.opus` | 1.0 ms per restart | 1.0 ms | 1.0 ms | 1.0 ms | 1.0 ms |
| `tone10.wav`, `pitch = 1.5` | none; 660 Hz in the first and second pass | the same | the same | the same | the same |

Restarting from the stopped callback is gapless, including mp3 (`gstplayer`
has 31.5-32 ms there, W4a) and the pitch survives the restart. Opus has
1 ms at each restart everywhere; `gstplayer` has 0.5-1 ms (W4a), so it is
the file's end, not the restart. `short1.opus` is not in `extensions()`
(S4's decoder map has no `OPUS`; M1's has), but it loads and loops when
asked directly.

On Windows the capture is taken after the system volume: at a low volume
the tone sits a few quantization steps above zero and the detector sees
noise (the first run, with a peak of 0.006, reported 2,696 "gaps" of
0.5 ms at `pitch = 1.5`). The numbers above are with the volume raised
(peak 0.15).
