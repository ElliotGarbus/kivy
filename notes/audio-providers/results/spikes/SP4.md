# SP4. `AVPlayer` streams through rubicon-objc

Date: 2026-11-30. macOS (Python 3.14.7) and the iPhone 18 Pro Max
(iPhone19,3, Python 3.15, through `ios-check`), Kivy master `96f3c0646` with
#9529 and #9530 merged, rubicon-objc 0.6.0.

Scripts: `spikes/SP4/stream_server.py` (test streams served from the Mac)
and `spikes/SP4/sp4_streams.py`. Raw results: `results/spikes/SP4-macos.json`,
`SP4-ios.json` (from `SP4-ios.log`; the live case from `SP4-ios-live.log`).

## Setup

The Pi stream server wasn't running, so `stream_server.py` serves from the
Mac, without ffmpeg:

- a 60 s MP3 over progressive HTTP, with range requests;
- HLS packed audio: ADTS AAC segments of 2.005 s, each starting with the
  ID3 `PRIV` timestamp HLS requires;
- a live version of the same stream: a sliding window of 5 segments,
  media sequence advancing with wall time, no `EXT-X-ENDLIST`;
- a 404, and a drop switch (every request fails until restored). The
  iPhone app's own sockets can't reach the Mac until the user grants the
  Local Network permission (`No route to host`), while `AVPlayer`'s
  requests can, so the phone's live case used `--auto-drop 6` instead.

In a Kivy `App`, `sp4_streams.py` polls `currentItem.status`, `error`,
`duration`, `currentTime`, `rate`, `timeControlStatus` and
`reasonForWaitingToPlay` every 0.1 s, and subscribes to
`DidPlayToEndTime`, `FailedToPlayToEndTime`, `PlaybackStalled` and
`NewErrorLogEntry` with `addObserverForName:object:queue:usingBlock:`
(queue nil, except one main-queue observer).

## Results

macOS and the iPhone behaved the same except where noted.

| Case | Result |
|---|---|
| MP3, on demand | Ready and playing in 0.1 s (iPhone 0.2 s); duration 60.024; no drift while paused; resuming goes `waiting` for 0.1 s, then `playing`; `DidPlayToEndTime` once at the end |
| HLS, on demand | Same; ready in 0.1 s (iPhone 0.3 s); duration 60.15 (the playlist's EXTINF sum) |
| HLS, live | Duration indefinite (NaN, so `None`); `currentTime` starts at 2.005, the stream's timeline, not 0; one seekable range |
| HLS, live, server dropped at 6 s | `NewErrorLogEntry` "-1005 The network connection was lost." on every retry; `PlaybackStalled` and `waiting` (`ToMinimizeStalls`) at 12 s when the buffer ran out; `FailedToPlayToEndTime` with NSURLErrorDomain -1005 "The network connection was lost." at 36-37 s, and the player pauses (rate 0). `status` stays `ready` and `error` stays nil the whole time |
| Same, after the server is back | Stays paused. `play()` goes `waiting` and never plays again (the live window has moved on); a new item is needed |
| MP3, server dropped at 4 s | No effect: the whole file (267 KB) was already buffered from the local server; a slow server or a long file would behave like the live case |
| Connection refused | `status` failed after 0.1 s: NSURLErrorDomain -1004 "Could not connect to the server." No notification |
| 404 | `status` failed after 0.1 s: NSURLErrorDomain -1100 "The requested URL was not found on this server." No notification |
| `https://` unknown host | NSURLErrorDomain -1003 "A server with the specified hostname could not be found." |
| `http://` named host (unknown, and example.com) | macOS: AVFoundationErrorDomain -11800 "The operation could not be completed", reason "An unknown error occurred (-1022)": App Transport Security refuses plain HTTP, even in the unbundled Python. iPhone (no ATS keys in the app's `Info.plist`): not blocked (DNS error and example.com's 404) |
| Observer removed before the end | No block called |
| Session category (iPhone) | `SoloAmbient`, mode default, before and after: nothing had opened SDL3's audio, so `AVPlayer` played under the default category |

Notification blocks with queue nil ran on the main thread (Kivy's thread)
every time, on both platforms; the main-queue observer also ran under
Kivy's loop.

## Rubicon notes

Nothing needs Objective-C beyond rubicon:

- `CMTime`: a ctypes `Structure` (`value` int64, `timescale` int32,
  `flags` uint32, `epoch` int64) registered with
  `rubicon.objc.types.register_encoding(b"{?=qiIq}", CMTime)`. Then
  `currentTime()` and `duration` return it, `seekToTime:` takes it, and
  CoreMedia's `CMTimeGetSeconds` (through `load_library("CoreMedia")`)
  converts it; NaN means indefinite or invalid.
- Notification names and the `AVPlayerItemFailedToPlayToEndTimeErrorKey`
  come from `objc_const(load_library("AVFoundation"), name)`.
- A block is an annotated Python function
  (`def block(note: ObjCInstance) -> None`), but the argument arrives as a
  raw `objc_id`: wrap it with `ObjCInstance(note)` before use.
- Like SP3: most properties come back as bound methods and must be called
  (`currentItem`, `status`, `duration`, `error`, `rate`,
  `timeControlStatus`, `currentTime`, `userInfo`). `volume` can be set as
  an attribute.

## Answer

1. Polling versus notifications: both, each for what it does reliably.
   - Poll `status` (0.1 s Clock interval) only while loading, until it
     leaves `unknown`; `failed` there is the load error (refused, 404,
     DNS, ATS), which no notification reports. Then stop the interval
     (C9: no interval while idle).
   - `DidPlayToEndTime` for the end and `FailedToPlayToEndTime` for a
     failure mid-play. Polling alone misses the dropped stream: `status`
     stays `ready` and `error` stays nil, only the notification reports it.
   - `PlaybackStalled` and `NewErrorLogEntry` aren't errors (C3); log them
     at debug. AVFoundation decides when a stall becomes a failure (about
     25 s after the buffer ran out here).
2. Error texts: `localizedDescription` is clear for NSURLErrorDomain
   (-1003, -1004, -1005, -1100). AVFoundationErrorDomain -11800 is generic:
   append `localizedFailureReason`, and translate an underlying -1022 into
   "plain http:// blocked by App Transport Security; use https:// or allow
   it in the app's Info.plist (NSAllowsArbitraryLoadsForMedia)".
3. After `FailedToPlayToEndTime` the item is dead: the next `play()`
   builds a new `AVPlayerItem` from the URL
   (`replaceCurrentItemWithPlayerItem:`) and re-adds the observers.
4. Live streams: `length` 0; `get_pos()` reports `currentTime`, which is
   the stream's timeline (not 0 at the start); document it.
5. iOS: the S3 session category step applies to the `AVPlayer` path too
   (it played under `SoloAmbient`).
6. macOS, unbundled Python: plain `http://` to a named host is refused by
   ATS; `https://`, `localhost` and IP addresses work. Packaged apps can
   set `NSAllowsArbitraryLoadsForMedia`. The iPhone test app wasn't
   blocked; recheck with a release build in M6.

## Changes

- `PLAN-MAC.md` M6: steps 2-5 updated with the above; SP4 points at
  `stream_server.py`.
