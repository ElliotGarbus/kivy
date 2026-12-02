# SP6. GStreamer gapless loop

Date: 2026-11-30. Kivy `upstream/master` `96f3c0646` plus the scratch
commit `f75ea4159` (local branch `scratch/sp6-gst-loop`, not pushed):
Windows 11 (GStreamer wheels 1.28.9), WSL2 Ubuntu 26.04 (GStreamer 1.28.2,
WSLg PulseAudio), Pi 5 (Raspberry Pi OS, GStreamer 1.26.2, PipeWire).

Script: `spikes/SP6/sp6_loop.py`; raw results
`results/spikes/SP6-{win,wsl2,pi5}.json`. It drives `GstPlayer` (audio only,
playbin3) as the provider would, polling the bus every 1/30 s like Kivy's
Clock, and records the default output with a loopback capture (WASAPI on
Windows, the sink's monitor on Linux). A gap is a silent run of at least
0.5 ms between the first and last loud sample. Volume 0.5; 5.5 s per
`short1` (about 5 wraps), 22 s per `tone10` (2 wraps).

## The two methods, and what they need

**Segment seek.** After preroll, a flushing seek with
`GST_SEEK_FLAG_SEGMENT` from 0 to the end; the end of the segment then
posts `GST_MESSAGE_SEGMENT_DONE` instead of EOS, and the provider answers
with a non-flushing segment seek back to 0. New code:

- `_gst_loader.h`: `gst_element_seek` in the function table (stable 1.x
  API, required).
- `_gstplayer.pyx`: `MSG_SEGMENT_DONE = 1 << 17` reported by
  `pop_messages()` as `('segment-done',)`, `SEEK_SEGMENT = 1 << 3`, and a
  `segment_seek(start, rate, flush, segment)` method.
- Provider: on `segment-done` with `loop` on, `segment_seek(0, rate,
  flush=False)` (about 0.1 ms per call); with `loop` off, `_do_eos()`
  (there is no EOS in segment mode). Handle the message whenever it comes:
  a 1 s file is read completely during preroll, so `segment-done` can be
  in the same bus batch as `async-done`, before `PLAYING`.

No C callback and no thread: everything stays on Kivy's thread, polled.
`SEGMENT_DONE` is posted when the demuxer reaches the end of the file, so
it arrives ahead of the audio by the queued data (the sink's buffer, about
200 ms by default); polling at 1/30 s never caused a gap. A Kivy frame
stall longer than the queued audio would.

**`about-to-finish`.** playbin3 emits the signal on a streaming thread
shortly before the current stream runs out; setting `uri` to the same file
in the handler queues it to follow without a gap. New code:

- `_gst_loader.h`: a C handler (`kgst_on_about_to_finish`) that sets
  `uri` from a small struct (enabled flag, counter, URI), connected with
  `g_signal_connect_data` (already in the table). It must not touch
  Python: it runs on GStreamer's thread without the GIL. The struct is
  freed after the pipeline is set to NULL and unreffed.
- `_gstplayer.pyx`: `set_uri_loop(enabled)`; `MSG_STREAM_START = 1 << 28`
  reported as `('stream-start',)` (one per wrap, for the provider's
  bookkeeping and position).

Master's way, for comparison: a flushing seek to 0 on EOS.

## Gap at the wrap

| File | Master (seek on EOS) | Segment seek | `about-to-finish` |
|---|---|---|---|
| short1.wav | Windows 10-20 ms, WSL2 90-270 ms, Pi 43-110 ms | none | none |
| short1.ogg | 9.5-19.5 ms, 90-270 ms, 30-97 ms | none | none |
| short1.flac | 9.5-19.5 ms, 90-180 ms, 33-99 ms | none | none |
| short1.mp3 | 9.5-19.5 ms, 90-270 ms, 33-99 ms | 31.5-32 ms (all three) | none |
| short1.m4a | 9.5-19.5 ms, 90-270 ms, 34-101 ms | 45 ms (all three) | none |
| tone10.wav | 10-20 ms, 270 ms, 69 ms | none | none |
| tone10.ogg | 20-30 ms, 270 ms, 26.5-81 ms | none | none |

Windows, WSL2 and the Pi agree for both new methods. The segment seek's mp3 and
m4a gaps are the encoder delay and padding: GStreamer trims them
(LAME/iTunes gapless info) at the start of a stream, but a segment seek
back to 0 replays them. `about-to-finish` starts a new stream each time,
so it is trimmed every time.

## `pitch` (rate seek, C7)

`tone10` (440 Hz) at rate 1.5, 15 s, FFT peak of each pass (the same on
all three platforms):

| Method | First pass | After the wrap |
|---|---|---|
| Segment seek (rate in every seek) | 660 Hz | 660 Hz |
| `about-to-finish` | 660 Hz | 440 Hz |

A rate seek changes speed and pitch together (playbin3 adds no
time-stretching), as C7 says for `gstplayer`. The segment loop keeps the
rate, since every re-seek carries it. `about-to-finish` loses it: the new
stream starts at rate 1.0. Re-applying it on `stream-start` with an
instant rate change (`GST_SEEK_FLAG_INSTANT_RATE_CHANGE`, 1.18+) was
accepted but had no effect (still 440 Hz, and on ogg a 429 ms gap at the
following wrap). A flushing rate seek on `stream-start` would bring back
the gap the method avoids.

## Answer: the method W4a uses

2026-12-01, W4a: segment seeks only; the `about-to-finish` path was
dropped. The signal fires once per stream when its input has been read,
which for a short file is during preroll, before an app sets `loop`, and
re-arming it costs `get_pos()` accuracy (details in `results/W4a.md`).

Decided 2026-11-30: both, chosen by `pitch` as below, in two commits:
first the segment seek (needed in any case, for `pitch != 1`), then the
`about-to-finish` path for `pitch == 1`. If review objects to the C
callback on GStreamer's thread, the second commit is dropped and the
encoder-padding gap is documented for all `pitch` values.

Both meet the target (under 10 ms) for `tone10.wav` and `tone10.ogg`.
They differ in what else they handle:

- Segment seek: no thread, no C callback; keeps `pitch` across wraps;
  leaves the encoder padding (32 ms mp3, 45 ms m4a/aac) at each wrap.
- `about-to-finish`: gapless for every format, including m4a and mp3; a
  C handler on a GStreamer thread; loses `pitch` at each wrap.

After M1, `gstplayer` mostly plays what SDL3 doesn't: m4a and aac on Linux
and the Pi (and on Windows when GStreamer is installed and
`mediafoundation` isn't used). Those are exactly the formats where the
segment seek leaves 45 ms. So W4a uses both:

- `loop` on and `pitch == 1`: `about-to-finish` (gapless everywhere).
- `loop` on and `pitch != 1`: segment seek (the flushing rate seek that
  `on_pitch` does anyway carries the SEGMENT flag; disable the URI loop).
  Document the encoder-padding gap for compressed formats at `pitch != 1`.
- `on_pitch` and `on_loop` switch between them; `segment-done` with
  `loop` off and EOS both end in `_do_eos()`.
- `loop` turned off after `about-to-finish` has fired: the next pass is
  already queued, so the provider stops at the next `stream-start`
  (test it).

If one method is preferred for simplicity, the segment seek is the one
that needs no new threading, at the cost of the m4a/mp3 gap.

W4a step 3's check (`tone10.wav` on Windows, WSL2 and the Pi) applies to
whichever is chosen; `spikes/SP6/sp6_loop.py` measures it.
