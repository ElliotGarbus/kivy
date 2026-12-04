# W6: `mediafoundation` streams (Windows)

Branch `audio-mediafoundation-streams`: one commit `9a9d4622d` (was
`f4c0ebe4c`; amended 2026-12-03, see the end) on #9567's
commit rebased onto S1 (`ffbde43ef`, the same change as `35cdc18f2`; the
only conflict was `migration.rst`, both entries kept). Draft PR
[#9583](https://github.com/kivy/kivy/pull/9583), "Media Foundation audio:
play http and https streams".

Windows 11 26100, Python 3.12, built in place; GStreamer installed
(`gstplayer` available).

## What the provider does

- `schemes()` is `('http', 'https')`.
- A URL `load()` returns at once (0-16 ms; once 204 ms for the first
  `https` load); `_poll` polls `waitReady(0)`. Local files keep the 2 s
  blocking wait (so a failure falls back to the next provider).
- Errors: `NS_E_FILE_NOT_FOUND` (0xC00D001A) and `NS_E_SERVER_NOT_FOUND`
  (0xC00D0035), Windows Media codes from `nserror.h` that `FormatMessage`
  has no text for, now read `not found on the server` and `could not reach
  the server`.
- Live (no finite duration when the metadata loads; decided once, because
  at the end of a live stream Media Foundation reports what it received as
  the duration): `length` 0, `seek()` ignored with a debug log, `play()`
  after a stop or an error opens the URL again, `pitch` changes the rate in
  place.
- C3: Media Foundation never gives up on a stall or on a server that
  accepts and never answers, so after 30 s of `'play'` without the position
  moving the provider dispatches `on_error` "no audio received for 30 s".
  A live stream the server closes ends with Media Foundation's ENDED event;
  the provider turns it into `on_error` "the stream ended (the server
  closed the connection)".
- HLS/DASH: Windows registers no Media Foundation byte-stream handler for
  `.m3u8`, `application/vnd.apple.mpegurl` or `.mpd` (registry checked;
  scheme handlers are file, http(s) and variants, mms, rtsp and variants,
  ms-app*), so the resolver fails with `MF_E_UNSUPPORTED_BYTESTREAM_TYPE`
  (0xC00D36C4) and IMFMediaEngine has nothing to fall back to. The
  `on_error` message adds "Media Foundation doesn't play HLS (.m3u8) or
  DASH (.mpd) streams, use audio_output_provider='gstplayer'".

## Stream cases

`tools/w6_streams.py --provider loader` (through `SoundLoader`), with
SP4's server on 8765 and `tools/radio_server.py` on 8766 (an endless MP3 at
real-time pace after an 8 s burst, no length, no Xing header; `/stall`,
`/close`, `/silent.mp3`). Final run: `win-w6/mf-streams-2.json` (run 1,
`mf-streams-1.json`, was before the live/stall changes and with a 2 s
burst). `tools/w6_summary.py` prints a result.

| Case | Result |
|---|---|
| Progressive MP3 (SP4 `/tone60.mp3`) | load 15 ms, moving 282 ms, `length` 60.024, pause drift 0.019 s, seek near the end then `on_eos` 2.56 s later |
| HLS on demand, HLS live | `on_error` in 0.09-0.16 s with the HLS hint; `play()` again retries and fails the same way |
| MP3 server drop | no effect: the 60 s file is already buffered |
| Refused (`127.0.0.1:9`) | `on_error` "could not reach the server (HRESULT 0xC00D0035)" after 24.5 s |
| 404 | `on_error` "not found on the server (HRESULT 0xC00D001A)" after 0.09 s |
| Unknown host, `http` / `https` | `on_error` "could not reach the server" after 0.19 / 0.09 s |
| Unload before open | no event after `unload()` |
| Radio, stall | moving after 1.2 s, `length` 0, `seek(0)` ignored, `stop()`+`play()` rejoins at 0; stall: `on_error` "no audio received for 30 s" 37 s later (8 s of buffer, then 30 s); `play()` after restore plays from 0 |
| Radio, server closes | `on_error` "the stream ended ..." 9 s later (the buffer); `play()` plays again |
| Server that never answers | `on_error` "no audio received for 30 s" at 30.0 s |
| SomaFM Groove Salad, `https`, 128 kbps MP3 | moving after 0.66 s, `length` 0, position rises in real time |

Before the live changes (run 1): a closed live stream gave `on_eos`, then
`play()` replayed the received audio from the start (the duration had
become finite, so the stream no longer looked live), and a stall never
ended.

## Live start needs a head start

`tools/w6_radio_probe.py` against the radio server with `?burst=S`:
Media Foundation starts a live stream only once the server is a few
seconds ahead of real time.

| Burst | Started |
|---|---|
| 2 s | never (40 s watched; data kept arriving) |
| 4 s | after 3.5 s |
| 6 s, 8 s | after 1.5 s |
| unpaced | after 0.4 s |

Real stations all start: SomaFM `https` 128 and 256 kbps MP3, 64 and 128
kbps AAC, and BBC World Service (redirect, AAC), in 0.5-2 s, `length` 0.
Icecast sends 64 KB on connect (about 4 s at 128 kbps). A server that
sends no burst at all would hit the 30 s stall error.

## Routing (`tools/w6_routing.py`, `win-w6/routing.txt`)

On this branch (S1 + W3 + W6): providers `['gstplayer', 'sdl3',
'mediafoundation']` (master's order; M1 sets the planned one), schemes
`gstplayer: ()`, `sdl3: ()`, `mediafoundation: ('http', 'https')`.

- `http://.../a.mp3` goes to `mediafoundation` with GStreamer installed.
- With `audio_output_provider='gstplayer'`: "Provider 'gstplayer' does not
  open 'http://' URLs. Using the default provider.", then
  `mediafoundation`. Goes to `gstplayer` once W6 `gstplayer` declares
  `http(s)`.
- `rtsp://...`: `None`, "No provider opens 'rtsp' URLs". Goes to
  `gstplayer` once it declares `rtsp`.

Once `gstplayer` declares `http(s)`, `mediafoundation` must come before it
in `PROVIDER_CONFIGS` for Windows `http(s)` to stay on Media Foundation
(M1's order does that).

## Tests

- `test_audio_mediafoundation.py`: 15 passed (new: schemes, URL load
  returns at once against a socket that never answers, `SoundLoader`
  routing, 404 through `on_error` without `play()`, stall timeout with
  `_STALL_TIMEOUT` at 1 s, HLS hint). The 404 test skips if the machine has
  no audio output device and that error wins.
- All `test_audio*.py` on the branch: 126 passed, 2 xfailed.
- S2 `test_audio_behavior.py -k mediafoundation` (S2's files checked out
  over the branch, then removed): 90 passed
  (`win-w6/s2-mediafoundation.xml`).

## Notes

- Media Foundation's HTTP source sends only GETs (`Range: bytes=0-`, then
  `Icy-Metadata: 1`, then no-cache), retrying a 404 several times before
  the error; User-Agent `NSPlayer/12.00.26100 WMFSDK/12.00.26100`.
- Media Foundation has an `rtsp:` scheme handler (the video provider
  plays RTSP through it). The plan gives `rtsp` to `gstplayer` on Windows,
  so `mediafoundation` doesn't declare it; whether it should is a question
  for the plan (hand-off).

## Amended: `play()` after an open failure (C2 item 8)

M6's `test_audio_behavior.py` (#9577) runs every test over http for
providers that declare `http`. `test_source_notaudio` and `test_damaged`
failed for `mediafoundation`: `play()` after `on_error` reopened the URL,
so a URL that can't be opened gave `on_play` and a second `on_error`;
item 8 says `play()` afterwards does nothing. `9a9d4622d`: `play()` reopens
only if the position had moved (a stream that dropped); otherwise it does
nothing and `load()` tries again. The 404 test checks it. M6's suite for
`mediafoundation`, local and http: 114 passed
(`win-w6/m6-mediafoundation.xml`); `test_audio*.py`: 126 passed, 2
xfailed. Found during W6 `gstplayer`, which has the same rule
(`results/W6-windows-gstplayer.md`).
