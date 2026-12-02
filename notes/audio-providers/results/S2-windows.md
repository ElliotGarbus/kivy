# S2 on the Windows machine's platforms: `_KNOWN_FAILURES`

`kivy/tests/test_audio_behavior.py` from `origin/audio-behavior-tests`
`ec3ac529b` (rebased onto master with #9533, before `4006682b0` added the
CI entries), run 2026-12-01:

| Platform | Build | Providers tested | Result | Files |
|---|---|---|---|---|
| Windows 11 | S2 + W3 (`c821b02dd`) merged locally, `kivy_deps.sdl3` 0.1.0 (SDL3_mixer 3.2.0), GStreamer 1.28.9 wheels | `sdl3`, `mediafoundation`, `gstplayer` | 78 failed, 279 passed, 37 xfailed (with `test_audio_contracts.py` and `test_audio_mediafoundation.py`) | `win-s2/` |
| WSL2 Ubuntu 26.04 | S2 + W3, master's Linux deps (SDL3_mixer 3.2.0), system GStreamer | `sdl3`, `gstplayer` | 78 failed, 103 passed, 35 xfailed | `wsl2-s2/` |
| Android, Pixel 8a (API 37) | master `6b70fbbee` Android wheels built by kivy-mobile-wheels CI (publish off), S2's Python files overlaid; suite run inside the check app | `sdl3`, `android` | 84 failed, 97 passed, 35 xfailed | `android-s2/` |
| Pi 5 | S2 + W3, master's Linux deps (SDL3_mixer 3.2.0), GStreamer 1.26.2 from apt | `sdl3`, `gstplayer` | 78 failed, 103 passed, 35 xfailed, the same cases as WSL2 | `pi5-s2/` |

No XPASS anywhere: the `'*'` `sdl3` entries from macOS fail on every
platform here too. `sdl3` `test_loop` passes on all four (#9533). No
crashes. Every `mediafoundation` case passes (after W3's pitch fix; before
it `test_volume_pitch[mediafoundation-aac]` failed now and then, see
`W3.md`).

## Lines for `_KNOWN_FAILURES`

The platform key is `kivy.utils.platform` (`win`, `linux`, `android`).

Already in S2 `4006682b0` (from CI) and confirmed by these local runs, so
no change: `('gstplayer', '*', '*', <test>)` for the 11 tests below (every
extension fails them on Windows, WSL2 and the Pi, which also confirms the
Linux list CI cut off at 10 failures), and `('sdl3', 'win', 'aiff',
'test_load')`, `('sdl3', 'linux', 'aiff', 'test_load')` (SDL3_mixer 3.2.0
reports `length` 0 for `short1.aiff`; whichever of M1 and S2 merges second
drops them). With `4006682b0` none of those cases would XPASS here.

New, for `android` (12 tests, every extension):

```python
    *[('android', 'android', '*', test)
      for test in ('test_damaged', 'test_loop', 'test_notaudio',
                   'test_pause', 'test_play_to_end', 'test_restart',
                   'test_restart_from_pause', 'test_seek_paused',
                   'test_source_change_playing', 'test_stop_when_stopped',
                   'test_unload_cycles', 'test_unload_playing')],
```

or as 12 tuples in the set's style. `mediafoundation` needs none.

## Failure reasons (for W4a, W4b)

`gstplayer` (Windows and WSL2 alike):

- `test_damaged`: `['on_stop']`, no `on_error` or `on_eos`.
- `test_notaudio`: no `SoundLoadError`; `test_source_notaudio`: no
  `on_error`.
- `test_pause`, `test_restart_from_pause`, `test_seek_paused`: `state`
  stays `'play'` after `pause()` (no `pause()`/`resume()` override yet).
- `test_play_to_end`: `['on_play', 'on_stop']`, no `on_eos`.
- `test_restart`: `['on_play', 'on_play']`, no `on_stop` between.
- `test_source_change_playing`, `test_unload_playing`: `state` stays
  `'play'`.
- `test_unload_cycles`: no `on_stop` per cycle.

`android`:

- `test_notaudio` (7) and `test_damaged[android-mp3]`: a raw
  `JavaException` ("Prepare failed.: status=0x1") instead of
  `SoundLoadError`; the other `test_damaged` cases get `['on_stop']`.
- `test_loop`, `test_stop_when_stopped`, `test_source_change_playing`,
  `test_unload_playing`: `state` stays `'play'`.
- `test_pause`, `test_restart_from_pause`, `test_seek_paused`: `state`
  stays `'play'` after `pause()`.
- `test_play_to_end`: no `on_eos` (6); `aac` fails the duration check
  instead (1.35 for 1.0 ± 0.3).
- `test_restart`: no `on_stop` between the two `on_play`.
- `test_unload_cycles`: no `on_stop` per cycle.
