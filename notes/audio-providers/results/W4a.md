# W4a: `gstplayer` meets the contracts

Draft PR: [kivy/kivy#9575](https://github.com/kivy/kivy/pull/9575), branch
`audio-gstplayer-contract` on `upstream/master` `6b70fbbee`:

- `ddda1e99b` GstPlayer: segment seeks with a rate (core)
- `98724ff13` the provider, `test_audio_gstplayer.py`, `migration.rst`
- `0bc04d81a` 30 s bound on GStreamer's first initialization; dropped
  stopped sound test
- `7bbc1e347` wait for raw AAC's duration estimate in `load()`

It stays a draft until S1 merges. The rebase then also removes `gstplayer`'s
11 entries from S2's `_KNOWN_FAILURES` and `'gstplayer'` from
`_NOT_RAISING_YET` in `test_audio_contracts.py` (both files come from
S1/S2, so the PR can't touch them yet), and `migration.rst` may conflict
(the `gstplayer` subsection goes at the end of the Audio section). The
tested state is the local branch `audio-gstplayer-contract-test` in
`KivyPRs-audio-gst`: the PR branch, S2 `4006682b0` merged, and
`03786befc`/`c10395f42` removing those entries.

## What changed against the plan

**Loop: segment seeks only, not `about-to-finish`.** SP6 chose
`about-to-finish` for `pitch == 1`. Implementing it showed:

- playbin3 emits `about-to-finish` once per stream, when the stream's
  input has been read completely, not shortly before the audio ends. For a
  1 s file that happens during preroll, before an app can set `loop`
  (`SoundLoader.load()` then `loop = True` then `play()`); for `tone10.wav`
  it had fired before 8 s. A handler that was disabled at that moment never
  wraps that stream, and flushing seeks don't re-emit the signal. SP6 never
  saw this because it enabled the loop before preroll.
- A flushing seek while a next pass is queued switches to that pass at
  once (a new stream, `stream-start` at the seek). Setting `uri` from the
  main thread, then a flushing seek, does re-arm the signal, but
  `get_pos()` then resets about 0.5 s before each audible wrap and runs
  0.5 s ahead of the audio; turning the loop off that way stalled (no EOS).
- `stream-start` of a queued pass arrives about 0.5 s before the audible
  wrap, so "loop turned off, end at the next `stream-start`" would cut the
  sound short.

So the provider loops with segment seeks for every `pitch` (SP6's
fallback). WAV, Ogg, Opus and FLAC are gapless; MP3 and AAC replay their
encoder padding (32 and 45 ms), documented in the docstring and
`migration.rst`. The core gets only `gst_element_seek`, `segment-done` and
`segment_seek()`; no C handler, no `stream-start`.

**`get_pos()` near a wrap.** With a segment loop the audio sink receives the
next pass's segment about 0.5 s before it's heard, and its position query
reports 0 from then until the wrap (Windows; seen as 0.42 then 0.00 for
0.5 s). In loop mode `get_pos()` extrapolates from the last good reading
while the sink reports less than that (by over 0.1 s) and the extrapolation
hasn't reached `length`. S2's `test_loop` failed without it.

**Initialization bound: 30 s, not 10 s.** With the registry file deleted,
GStreamer's first initialization on Windows (wheels 1.28.9) took 4.1 and
4.9 s; the first such run, with the plugins presumably not in the OS file
cache, ran past 10 s and the load raised. It only applies until GStreamer
has initialized once in the process (warm: 0.06 s on Windows, 0.01 s on
WSL2).

**Raw AAC `length`.** On Linux, GStreamer posts the ADTS duration estimate
about 10 ms after preroll, so `length` was 0 when `load()` returned
(`short1.aac`). `load()` now waits up to 0.25 s after preroll for an unknown
duration. Windows already had it at preroll.

**Dropped sounds.** A playing sound dropped without `unload()` keeps
playing to its end (the Clock interval holds it, which is what
`SoundLoader.load(f).play()` needs), then is released. A stopped one is
released at once.

## Stale messages

Every flushing seek pops the bus first and keeps only errors (reported by
the next poll): a `segment-done` from before the seek would otherwise queue
a pass the seek discarded. `segment-done` can arrive while the pipeline is
still `PAUSED` (a 1 s file is read during preroll); the poll handles it
once the state is `'play'`.

## Results

Every run with the test branch; `gstplayer`'s known-failure entries removed.

| Platform | Suite | Result |
|---|---|---|
| Windows 11, Python 3.12, GStreamer wheels 1.28.9 | behavior, `test_audio_gstplayer`, contracts, provider, audio, `test_video_gstplayer`, policy | 396 passed, 37 xfailed (other providers), no XPASS (`win-w4a/`) |
| WSL2 Ubuntu 26.04, Python 3.14, GStreamer 1.28.2 | the same without the video test | 373 passed, 37 xfailed (`wsl2-w4a/`) |
| Pi 5, Raspberry Pi OS, GStreamer 1.26.2 | the same | 373 passed, 37 xfailed (`pi5-w4a/`) |

All 126 `gstplayer` behavior cases pass on Windows (wav, flac, mp3, ogg,
opus, m4a, aac). S3's new `test_random_operations` (from
`origin/audio-avplayer-contract` `4a5d31aa8`, run as a copy without the
`gstplayer` entries) passes for all 7 `gstplayer` formats on Windows and
WSL2, so its `('gstplayer', '*', '*', 'test_random_operations')` entry goes
with the other 11 when W4a is rebased.

`load()` of `short1.*` (median of 5, `tools/w4a_measure.py`,
`W4a-<label>.json`): Windows 89-105 ms, WSL2 26-32 ms, Pi 5 42 ms; `length` 1.0 for
every file (aac 1.045, an estimate).

Loop gaps (loopback capture, SP6's detector): `tone10.wav` none on Windows,
WSL2 and the Pi 5 (target under 10 ms); `short1` wav, ogg, flac none, opus
0.5-1 ms, mp3 31.5-32 ms, m4a 45 ms, the same on all three. `tone10.wav` at `pitch = 1.5`: 660 Hz in the first
and second pass.
