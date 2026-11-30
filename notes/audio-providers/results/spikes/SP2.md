# SP2. Raising from `on_source` during `Sound.__init__`

Date: 2026-11-30. macOS, Python 3.14.7, Kivy master `96f3c0646` built in
place. Script: `spikes/SP2/sp2_check.py` (fake providers subclassing
`Sound`, plus a `SoundSDL3` subclass whose `load()` raises after a real
`MIX_LoadAudio`). All checks pass as stated below.

## Question

C2 has `Sound.on_source` re-raise `SoundLoadError` during construction so
`SoundLoader` can try the next provider. Does the exception leave
`EventDispatcher.__init__` unchanged, is the half-built object freed, and
does anything created before the failure outlive it?

## What was run, and the results

| # | Check | Result |
|---|---|---|
| 1 | `load()` raises during construction | Propagates unchanged: same type, no `__context__`, traceback `EventDispatcher.__init__` → `Property.__set__` → `_dispatch` → `on_source` → `load`. The half-built object is collected once the exception is dropped |
| 2 | The caller stores the exception | The object stays alive (traceback → frames → `self`) until the exception is dropped. Storing `str(e)`, or `e.with_traceback(None)`, frees it |
| 3 | `load()` schedules `Clock.schedule_interval(self._method, ...)`, then raises | The object is never collected and the interval keeps firing (5 ticks in 5 `Clock.tick()`s). A scheduled Kivy Clock event holds a strong reference to its callback; it only switches to a weak one once it's no longer scheduled (`_release_references` in `kivy/_clock.pyx`), and an interval stays scheduled until cancelled |
| 3b | The same with a lambda closing over `self` | Same leak |
| 4 | Master's `SoundLoader.load()` with a raising first provider | Already falls back: `try_load` and `fallback_load` catch `Exception`; with `audio_output_provider=` naming the failing provider it warns and falls back. The failed instance is collected afterwards |
| 5 | S1's rule (`_constructed` flag; re-raise during construction, report after) | Works: raises from the constructor; setting `source` later doesn't raise and reports the error |
| 6 | `SoundSDL3` subclass raising after a real native load, 50 times | Every `Sound` is collected. `_SDL3AudioTrack` isn't tracked by `gc` (no Python fields), so it can't be counted, but the `Sound` holds its only reference, so `__dealloc__` (`MIX_DestroyAudio`, `MIX_DestroyTrack`) runs with it |

Provider code on master (inspection):

- Every provider sets each attribute its `unload()` touches before calling
  `super().__init__()` (`gstplayer`, `android`, `avplayer`, `ffpyplayer`;
  `sdl3` creates its track before). So `unload()` is safe on a half-built
  object.
- `gstplayer.load()` doesn't raise (`_build()` failures go to `_fail()`),
  but schedules a 1/30 s interval that only `unload()` cancels. By check
  3, a `SoundGstplayer` dropped without `unload()` is never collected and
  its pipeline keeps running. This is a leak on master today, independent
  of S1.
- `android.load()` creates the `MediaPlayer` and sets the completion
  listener before `setDataSource()`/`prepare()`, which raise on a bad
  file. If `load()` raises there, the Java `MediaPlayer` isn't released
  until Java's finalizer runs; `unload()` releases it.
- `avplayer.load()`: `AVAudioPlayer` init returns nil on failure, nothing
  to release. `ffpyplayer.load()`: `MediaPlayer` threads hold
  `self._player_callback`, so only `close_player()` frees it (M2 already
  does that before raising).

## Answer

- `Sound` needs a cleanup step, and `unload()` is it: during construction,
  `on_source` calls `self.unload()` (logging and suppressing anything it
  raises) and then re-raises. That releases whatever `load()` created
  before failing (Clock events, `MediaPlayer`, ffpyplayer threads, Media
  Foundation and Media3 objects), on the one path every provider already
  implements (C9). No provider has to reorder `load()`.
  `unload()` on a half-built object dispatches nothing: `state` is `'stop'`
  (C9 step 1).
- Re-raise any exception during construction, not only `SoundLoadError`
  (master's `SoundLoader` already treats any exception as a failure).
  After construction, `SoundLoadError` goes to `_do_error(str(e))`; any
  other exception too, with the traceback logged.
- `SoundLoader` keeps failure messages (`str(e)`) for the aggregated
  warning, never exception objects.
- Providers must keep setting every attribute `unload()` touches before
  `super().__init__()`.
- Clock intervals must not run while a sound is idle: a `Sound` dropped
  without `unload()` is then never collected. Poll only while playing or
  loading, or schedule a function holding a weak reference to `self`.
  `gstplayer` needs this (W4a). `sdl3`'s 0.1 s `_check_play` runs only
  while playing, which keeps a dropped playing sound alive until it ends;
  that's acceptable (fire-and-forget sounds keep playing).

## Changes

- `CONTRACTS.md` C2 (`on_source` cleanup, any exception, messages only), C8
  (contract tests for this), C9 (attributes before `super().__init__()`,
  Clock intervals).
- `PLAN-MAC.md` S1; `PLAN-WINDOWS.md` W4a (the `gstplayer` tick).
