# W6: `gstplayer` streams (Windows, WSL2)

Branch `audio-gstplayer-streams`: one commit `a3c6f6e74` on #9575's commit
rebased onto S1 (`fb8879280`: the same change as `0e6becabe`, plus
`gstplayer` taken out of S1's `_NOT_RAISING_YET`; the only rebase conflict
was `migration.rst`, both entries kept). First pushed as `894073ffc` on
`0c279f6fd`, without the `_NOT_RAISING_YET` line: CI failed on that strict
XPASS (2026-12-04). Draft PR
[#9584](https://github.com/kivy/kivy/pull/9584), "GStreamer audio: play
network streams". Pure Python: no rebuild over #9575.

Windows 11 26100, Python 3.12, GStreamer 1.28.9 wheels; WSL2 Ubuntu 26.04,
Python 3.14, GStreamer 1.28.2 (`~/kivy-w6g`, upstream deps, script
`KivyPRs-audio-master/scratch/wsl_w6g.sh`); Pi 5, Raspberry Pi OS,
Python 3.13, GStreamer 1.26.2 (`a3c6f6e74`, `pi/run_w6g_on_pi.sh`,
`pi5-w6/`, 2026-12-04; `souphttpsrc`, `hlsdemux2`, `dashdemux2`, `rtspsrc`
all present).

## What the provider does

- `schemes()` is `('http', 'https', 'rtsp', 'rtspt')`.
- A URL `load()` builds the pipeline, sets `PAUSED` and returns; `_poll`
  follows the bus. Local files keep #9575's blocking preroll wait.
- Open: at `async-done`, the stream is open once it has a duration, or 1 s
  later without one (`_LIVE_WAIT`; raw AAC gets its duration just after
  preroll). No duration then means live. RTSP is live from the start:
  `set_state(PAUSED)` returns `NO_PREROLL`.
- Live: `length` 0, `seek()` ignored with a debug log, `stop()` tears the
  pipeline down and `play()` builds a new one (joins the live point;
  #9575's `play()` resumed behind it). #9575's flushing seek in `play()` is
  skipped for live streams and before the stream is open; a `seek()`,
  `loop` or `pitch` set while opening is applied at open.
- Buffering: a stream that isn't a live source stays `PAUSED` while
  `buffering` is below 100%, as the video provider does. A seek keeps
  `buffering` messages (it drops other stale ones), so a 100% isn't lost.
- Errors: GStreamer's text through `on_error`; prefixed with "the stream
  stopped: " when a live stream had played. A live EOS becomes `on_error`
  "the stream ended (the server closed the connection)" (http) or "(the
  server closed the connection or stopped sending)" (RTSP).
- C3: 30 s of `'play'` with neither the position nor a `buffering` message
  moving gives `on_error` "no audio received for 30 s". GStreamer gives up
  on its own in the other cases measured (below), but not on an RTSP stream
  whose audio never arrives.
- C2 item 8: `play()` after `on_error` opens the URL again only if the
  position had moved (a dropped stream); after a URL that never played it
  does nothing, and `load()` tries again. #9583 got the same rule
  (`9a9d4622d`).

## Stream cases

`tools/w6_streams.py --provider gstplayer` on Windows, `--provider loader`
on WSL2 and the Pi (`gstplayer` is first there), with SP4's server, `radio_server.py`
and `rtsp_server.py` (new: RTSP on 8554 `/radio`, MPEG audio as RTP
payload type 14 interleaved over TCP, UDP SETUP answered 461; control on
8555 `/stall`, `/close`, `/restore`). The RTSP cases are new in
`android-check/src/w5_streams.py` (`rtsp=HOST`): `rtsp_stall` (`rtsp://`),
`rtspt_close`, `rtsp_404`, `rtsp_refused`. Results:
`win-w6/gst-streams.json`, `wsl2-w6/gst-streams.json`,
`pi5-w6/gst-streams.json`; `tools/w6_gst_table.py RESULT.json` prints one
line per case. Before this commit (#9575's code): `win-w6/gst-baseline.json`.

| Case | Windows | WSL2 | Pi 5 |
|---|---|---|---|
| MP3, HLS on demand | moving 0.19 s, `length` 60.0 / 60.15, `on_eos` | 0.1 / 0.4 s, same | 0.2 / 3.9 s, same (HLS: the duration, so preroll, arrives at 3.7 s) |
| MP3 on demand, server drops connections | keeps playing what it fetched: no event 40 s after the drop | same | same |
| HLS live, playlist stops | `length` 0, `seek(0)` ignored, rejoin at 0.09; `on_error` "the stream stopped: Internal data stream error. (Could not update any variant playlist)" 0.75 s later; plays again | 1.8 s; same | 1.8 s; same |
| Radio, stall | rejoin at 0.11; `on_error` "the stream stopped: Server does not support seeking. (HTTP 200)" 16.3 s later; plays again | 16.8 s | 16.7 s |
| Radio, server closes | `on_error` "the stream ended (the server closed the connection)" 8.1 s later | 8.4 s | 8.1 s |
| Refused, 404, unknown host http/https | "Could not connect to the server (...)" 2.1 s; "Not Found (HTTP 404)", "Could not connect ..." under 0.1 s | all under 0.1 s | all under 0.1 s |
| Server that never answers | "Could not connect ..." at 15.0 s | 15.0 s | 15.1 s |
| SomaFM `https` | moving 0.56 s, `length` 0 | 0.61 s | 0.71 s |
| RTSP stall (`rtsp://`) | moving 2.2 s (jitter buffer), rejoin at 0.05; `on_error` "the stream ended (... or stopped sending)" 27.1 s after the stall; plays again | 26.8 s | moving 2.3 s, rejoin at 0.14; 28.8 s |
| RTSP close (`rtspt://`) | the same `on_error` 4.2 s after the close | 2.4 s | 2.6 s |
| RTSP 404, refused | "Not found" 0.03 s; "Could not open resource for reading and writing." 2.1 s | under 0.1 s | under 0.1 s |
| Unload before open | no event | no event | no event |

The radio stall text is GStreamer's: `souphttpsrc` times out after 15 s,
reconnects with a Range request, and the server answers 200.

Before this commit: a closed radio gave `on_eos`; `play()` after an error
did nothing; `play()` after a stop resumed a live stream behind the live
point; RTSP URLs had no provider. The 404 and connection error texts are
unchanged.

## RTSP: a test server bug that showed GStreamer never gives up

The first RTSP runs hung at random (position 0, or -1 with no
`async-done`), with `rtsp://` and `rtspt://` alike, and with
`kivy.lib.gstplayer.GstPlayer` alone (`tools/w6_gst_core_probe.py`), so
not the provider. Cause: `rtsp_server.py` announced `RTP-Info: seq=0` but
started at a random sequence number; when that was "behind" 0, the jitter
buffer dropped every packet. Fixed (it announces the real one): 10 of 10
starts at 2.5 s. GStreamer posted no error in those hangs (90 s watched),
which is why the 30 s timeout stays.

## Routing (`tools/w6_routing.py`, `win-w6/routing-gst.txt`)

A throwaway worktree with this branch, #9567's commit and #9583's
(`KivyPRs-audio-w6combo`, detached, built in place; disposable):

- Master's order (`gstplayer` first): `http` goes to `gstplayer`.
- M1's order (`KIVY_AUDIO_OUTPUT=sdl3,mediafoundation,gstplayer`): http MP3
  to `mediafoundation`; with `audio_output_provider='gstplayer'` to
  `gstplayer`; `rtsp` to `gstplayer`.
- Without `gstplayer` (`sdl3,mediafoundation`): `rtsp` gives `None` and
  "No provider opens 'rtsp' URLs"; `audio_output_provider='gstplayer'`
  warns it isn't available and uses `mediafoundation`.

In that tree, with master's order, #9583's
`test_soundloader_gives_http_to_mediafoundation` fails (`gstplayer` takes
`http`): it needs M1's order (hand-off).

## Tests

- `test_audio_gstplayer.py`: new tests for schemes, a URL load that returns
  at once, a 404 through `on_error` (then `play()` does nothing, `load()`
  fails again), the stall timeout at 1 s against a socket that never
  answers. All `test_audio*.py` on the branch: Windows 119 passed, WSL2 113
  passed, plus one strict XPASS on both,
  `test_real_provider_raises_for_a_missing_file[gstplayer]`: S1's
  `_NOT_RAISING_YET` entry, which #9575 makes pass
  (`win-w6/gst-tests.xml`). The XPASS fails the run, so the stack's #9575
  commit now removes the entry (`fb8879280`); the contract and `gstplayer`
  test files then give 86 passed, 1 xfailed (`sdl3`) on Windows. On the Pi
  5 (`a3c6f6e74`, the same four test files as WSL2): 114 passed, 1 xfailed
  (`sdl3`) (`pi5-w6/tests.log`).
- M6's `test_audio_behavior.py` (#9577, `a55109d3b`), run from a scratch
  copy (`-p kivy.tests.conftest`):
  - `gstplayer` on this branch, local files and `http-mp3`: no failures
    except strict XPASS of master's `gstplayer` `_KNOWN_FAILURES` (95, which
    #9575 removes), and the known `test_random_operations` flake (opus this
    run). `win-w6/m6-gstplayer.xml`.
  - Over http, `test_loop` and `test_seek_playing` fail with M6's server
    as pushed: its plain (non-range) response has no `Accept-Ranges`, and
    `souphttpsrc`'s first request has no Range header, so GStreamer logs
    "No Accept-Ranges response header" and refuses every seek. With
    `Accept-Ranges: bytes` on every response, both pass (hand-off).
  - Before the C2 item 8 change, `test_source_notaudio` and `test_damaged`
    over http failed for `gstplayer` and `mediafoundation` (`play()`
    reopened the URL: a second `on_error`).
  - `mediafoundation` on #9583 `9a9d4622d`: 114 passed, local and http
    (`win-w6/m6-mediafoundation.xml`).
