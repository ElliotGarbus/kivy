# W5/W6: `android` plays `http(s)` streams through Media3

Draft PR [#9582](https://github.com/kivy/kivy/pull/9582), branch
`audio-android-streams`, stacked on
[#9576](https://github.com/kivy/kivy/pull/9576). Measured with `2ae5dfc02` on
`69dafa569`; squashed afterwards as `6af4feeab` on `c8f9a8980` (same trees).
Measured
2026-12-03 on a Pixel 8a (API 37) in the android-check app: master CI wheels
with the branch's audio Python files laid over them (`make_wheels.py`),
Media3 1.11.1 (`media3-exoplayer`, `-hls`).

Decisions (README W5 row): Media3 only for `http(s)` (option 2; local files
and `content://` stay on `MediaPlayer`, whose two-player loops are gapless),
and no `MediaPlayer` fallback for `http(s)` without Media3: `schemes()` leaves
them out, `SoundLoader.load()` returns `None`, and the provider logs once, at
info, which dependency and keep rule to add.

Tools: `android-check/run_w5.sh` (`RELEASE=1` for the R8 variant) and
`src/w5_streams.py`, the Kivy-API counterpart of SP4's `sp4_streams.py`,
against `spikes/SP4/stream_server.py` on the PC (the device reaches it through
`adb reverse tcp:8765`). Raw results in `android-w5/`.

## S2 in the app (`android-w5/s2-2026-12-03/`)

207 passed, 40 xfailed: the 188 of #9576 plus the 19 `android-http-mp3`
cases (load, play to end, loop, pause, both seeks, volume/pitch, not-audio,
restarts, unloads, source changes, 50 unload cycles, random operations,
damaged). No `audio sink is not ready`, no crash.

## Streams (`android-w5/streams-*`)

| Case | Result |
|---|---|
| Progressive MP3, 60 s | `load()` returns in 15-90 ms; `length` 59.999 after 0.3-0.4 s; position moves 0.4-0.6 s after `play()`; no drift while paused; seek to 3 s before the end, `on_eos` 2.9-3.0 s later |
| HLS on demand | the same; `length` 60.15 after 0.2 s |
| HLS live | `length` 0; `seek(0)` ignored (debug log); `stop()` then `play()` restarts at the live edge in about 0.4 s |
| HLS live, server dropped | `on_error` 8-10 s later: `ERROR_CODE_IO_NETWORK_CONNECTION_FAILED: Source error (java.io.IOException: unexpected end of stream ...)`; state `'stop'`. After the server is back, `play()` plays again in 0.4 s |
| MP3, server dropped at 8 s | nothing: ExoPlayer had the whole file buffered (as SP4 on the Mac); plays on |
| Refused (`127.0.0.1:9`) | `on_error` after 3.2 s: `ERROR_CODE_IO_NETWORK_CONNECTION_FAILED ... ConnectException: Failed to connect to /127.0.0.1:9` |
| 404 | `on_error` after 3.2-3.3 s: `ERROR_CODE_IO_BAD_HTTP_STATUS: Source error (Response code: 404)` |
| Unknown host, `http` and `https` | `on_error` after 3.1-3.4 s: `... UnknownHostException: Unable to resolve host "no-such-host.invalid"` |
| `unload()` right after `play()`, before the stream opens | `on_stop` from `unload()`, then no event in 3 s |

The 3 s before a failure to open is ExoPlayer retrying (its default load
error policy); a stall while playing isn't reported until those retries run
out, so a live stream that drops plays its buffer and then fails.

### Live position (`streams-1-window-pos` vs `streams-2-stream-pos`)

ExoPlayer's `getCurrentPosition()` on a live stream is within the live
window, which moves on by a segment (2 s here) as the stream plays: run 1's
`get_pos()` read 0.04 s after 2.4 s of play. The provider now adds the
window's offset in its period (`Timeline.Period.getPositionInWindowMs()`), so
`get_pos()` counts up from about 0 where `play()` joined the stream (run 2:
0.09 to 7.7 s over 8 s, steady; after a reconnect it starts near 0 again).
The release run showed two steps of about 0.5-1 s followed by a pause of the
same length (a timeline update between polls); positions never went back.
The Mac reports the stream's timeline (`currentTime`, 2.005 at the start), so
live positions differ by platform; both are documented.

## Release build with R8 (`streams-3-release-r8`)

`kivyforge run -p android --release` (kivyforge from source, with
`[tool.kivy.android.proguard]`), `minify = true`, keep rule
`-keep class androidx.media3.** { *; }`, signed with the debug keystore.
`minifyReleaseWithR8` ran. Every case as in the debug build (the live and
MP3-drop lines are split in logcat; read both halves).

## Without Media3 (`streams-4-no-media3`)

The check app without its Media3 dependencies (debug build). Every case's
`SoundLoader.load()` returns `None` at once, with no event. Logcat, once:

    [INFO   ] [AudioAndroid] http and https sources play through androidx.media3
    ExoPlayer, which is not in this app. Add the Maven dependency
    androidx.media3:media3-exoplayer to the Android build; in a release build
    with R8, also the keep rule "-keep class androidx.media3.** { *; }". See
    "Playing audio" in the Android packaging guide.

then, for each URL, `[WARNING] [Audio] No provider opens 'http' URLs (...)`.

## For other machines

- Mac (owns `audio_output/__init__.py`): the module docstring's URL schemes
  table (added on `audio-avplayer-streaming`) needs an Android row:
  `content`, `http`, `https` (`android`; `http`/`https` only when the app
  includes Media3).
