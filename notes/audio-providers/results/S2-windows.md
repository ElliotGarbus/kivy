# S2 on the Windows machine's platforms: `_KNOWN_FAILURES`

`kivy/tests/test_audio_behavior.py` from `origin/audio-behavior-tests`
`ec3ac529b` (rebased onto master with #9533), run 2026-12-01:

| Platform | Build | Providers tested | Result | Files |
|---|---|---|---|---|
| Windows 11 | S2 + W3 (`c821b02dd`) merged locally, `kivy_deps.sdl3` 0.1.0 (SDL3_mixer 3.2.0), GStreamer 1.28.9 wheels | `sdl3`, `mediafoundation`, `gstplayer` | 78 failed, 279 passed, 37 xfailed (with `test_audio_contracts.py` and `test_audio_mediafoundation.py`) | `win-s2/` |
| WSL2 Ubuntu 26.04 | S2 + W3, master's Linux deps (SDL3_mixer 3.2.0), system GStreamer | `sdl3`, `gstplayer` | 78 failed, 103 passed, 35 xfailed | `wsl2-s2/` |
| Android, Pixel 8a (API 36) | master `6b70fbbee` Android wheels built by kivy-mobile-wheels CI (publish off), S2's Python files overlaid; suite run inside the check app | `sdl3`, `android` | 84 failed, 97 passed, 35 xfailed | `android-s2/` |
| Pi 5 | waiting for the run | | | |

No XPASS anywhere: the `'*'` `sdl3` entries from macOS fail on every
platform here too. `sdl3` `test_loop` passes on all three (#9533). No
crashes. Every `mediafoundation` case passes (after W3's pitch fix; before
it `test_volume_pitch[mediafoundation-aac]` failed now and then, see
`W3.md`).

## Lines for `_KNOWN_FAILURES`

`gstplayer` fails the same 11 tests for all 7 extensions on Windows and
WSL2 (the Pi is likely the same; if it is, `'*'` for the platform):

```python
    *[('gstplayer', platform, '*', test)
      for platform in ('win32', 'linux')
      for test in ('test_damaged', 'test_notaudio', 'test_pause',
                   'test_play_to_end', 'test_restart',
                   'test_restart_from_pause', 'test_seek_paused',
                   'test_source_change_playing', 'test_source_notaudio',
                   'test_unload_cycles', 'test_unload_playing')],
```

`android` fails 12 tests for all 7 extensions:

```python
    *[('android', 'android', '*', test)
      for test in ('test_damaged', 'test_loop', 'test_notaudio',
                   'test_pause', 'test_play_to_end', 'test_restart',
                   'test_restart_from_pause', 'test_seek_paused',
                   'test_source_change_playing', 'test_stop_when_stopped',
                   'test_unload_cycles', 'test_unload_playing')],
```

`sdl3` with SDL3_mixer 3.2.0 (Windows on `kivy_deps.sdl3` 0.1.0, and Linux
on master's deps) reports `length` 0 for `short1.aiff`:

```python
    ('sdl3', 'win32', 'aiff', 'test_load'),
    ('sdl3', 'linux', 'aiff', 'test_load'),
```

Only while S2 lands before M1: M1 builds 3.2.4 on Linux and stops `sdl3`
claiming aiff below 3.2.2, so with M1 neither case runs or fails.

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
