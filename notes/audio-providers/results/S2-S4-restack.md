# S2 and S4 after the restack onto M1 and S1 (2026-12-04)

Hand-off from the Mac (2026-12-04): run `test_audio_behavior.py`,
`test_audio_contracts.py` and `test_audio_provider.py` on #9572
`audio-behavior-tests` `9662acea5` (S2) and #9573 `audio-sdl3-contract`
`2c7ce0450` (S4), on Windows, WSL2 and Pi 5. Built from source in place
(Windows: detached worktrees; WSL2 and Pi: `git archive` of the commit).
Tools: `pi/run_s2s4_on_pi.sh` (`pi/pi_s2s4.sh`) for the Pi; WSL2 ran the
same steps from a scratch script. Logs and JUnit XML in `win-s2s4/`,
`wsl2-s2s4/` and `pi5-s2s4/`.

| Machine | SDL3_mixer | `sdl3` claims `aiff` | S2 | S4 |
|---|---|---|---|---|
| Windows 11, Python 3.12, GStreamer 1.28.9 wheels | 3.2.0 (`kivy_deps.sdl3`) | no | 204 passed, 114 xfailed, 1 failed (twice; a different `gstplayer` case each time, see below) | 238-239 passed, 78 xfailed, 2-3 failed (the same) |
| Ubuntu 26.04 on WSL2, Python 3.14, GStreamer 1.28.2 | 3.2.0 (`libSDL3_mixer.so.0.2.0`, upstream's deps) | no | 205 passed, 114 xfailed | 241 passed, 78 xfailed |
| Raspberry Pi 5, Raspberry Pi OS, GStreamer 1.26.2 | 3.2.0 (`libSDL3_mixer.so.0.2.0`) | no | 205 passed, 114 xfailed | 241 passed, 78 xfailed |

No strict XPASS anywhere. The `gstplayer` and `android` entries in S2's
`_KNOWN_FAILURES` still xfail (`android` doesn't run on these machines). The
`sdl3` aiff entries S2 dropped aren't missed: with 3.2.0, `sdl3` doesn't
claim `aiff`, and no `sdl3` aiff case failed.

## Windows: master's `gstplayer`, intermittently

Failures, all master's `gstplayer` (cases not in `_KNOWN_FAILURES`):

| Run | S2 | S4 |
|---|---|---|
| 1 (WSL2 building and testing at the same time) | `test_load[gstplayer-m4a]`: `length` 0 | `test_seek_playing[gstplayer-flac, -mp3, -m4a]`: position 0-0.15 |
| 2 (machine idle) | `test_seek_playing[gstplayer-wav]` | `test_seek_playing[gstplayer-opus, -aac]` |

`test_seek_playing` seeks 0.1 s after `play()`; master's `gstplayer` drops a
seek that lands while the pipeline is still starting, and its `load()`
returns before preroll (so `length` can still be 0). Neither was seen in
the earlier Windows runs (S2 `ec3ac529b`, before M1), and #9572's CI passes
on Windows.

They appear only when the `sdl3` tests run in the same process:

- `-k "gstplayer and (test_seek_playing or test_load)"`: 14 passed, 5 of 5
  runs.
- `-k gstplayer` (the whole file): 49 passed, 77 xfailed, 2 of 2 runs.

Likely cause: since M1, `sdl3`'s audio device stays open once the first
`sdl3` sound is created, and GStreamer's output starts later beside it.

With #9575 (`4f549c38a`, S2's commit cherry-picked on top,
`win-s2s4/s2-with-9575-run*.log`), two full runs: no failures besides the
77 strict XPASS of the 11 `gstplayer` `_KNOWN_FAILURES` entries #9575
fixes (expected: whichever of S2 and #9575 merges second removes them).
`test_seek_playing` and `test_load` pass for every `gstplayer` format.

So nothing for S2 or S4 to change: the failures are master's `gstplayer`
on this machine, gone with #9575. If #9572's Windows CI ever hits them
before #9575 merges, that's the cause.
