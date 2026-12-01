# SP3. `AVAudioPlayer.play()` off the main thread (O3)

Date: 2026-11-30. macOS (Python 3.14.7) and the iPhone 18 Pro Max
(iPhone19,3, Python 3.15, through `ios-check`), Kivy master `96f3c0646` with
#9529 and #9530 merged, rubicon-objc 0.6.0.

Script: `spikes/SP3/sp3_offmain.py` (`AVAudioPlayer` through rubicon-objc
directly, not `SoundAvplayer`). Raw results: `results/spikes/SP3-macos.json`
and the `SP3` lines in `SP3-ios.log`.

## Question

`AVAudioPlayer.play` (and `pause`) block the calling thread for tens of
milliseconds. Can `prepareToPlay`/`play` run on a serial queue so Kivy's
thread isn't blocked, without breaking start latency, state, or delegate
callbacks?

## Modes

- `main`: init at load; `prepareToPlay` and `play` on Kivy's thread at
  `play()` (what `SoundAvplayer` does today).
- `prepared`: `prepareToPlay` at load, `play` on Kivy's thread.
- `queue`: `prepareToPlay` and `play` on a serial `NSOperationQueue`
  (`maxConcurrentOperationCount = 1`, Python blocks through rubicon's
  `addOperationWithBlock:`); delegate callbacks posted back with
  `Clock.schedule_once`.

## Results

Time Kivy's thread spends in `play()`, median of 5 (first call in
brackets), and start latency (`play()` to `currentTime > 0`):

| Mode | macOS `play()` | macOS start | iPhone `play()` | iPhone start |
|---|---|---|---|---|
| main | 11-22 ms (first up to 59) | 54-65 ms | 27-47 ms (first up to 86) | 97-116 ms |
| prepared | 13-16 ms (load +7-9 ms) | 57-59 ms | 19-34 ms (load +9-21 ms) | 89-103 ms |
| queue | 0.3 ms | 54-65 ms | 0.3 ms | 96-118 ms |

Preparing at load doesn't remove the cost: `play` itself blocks. The queue
removes it from Kivy's thread and doesn't change start latency.

Stress (queue mode, `short1.wav`): 1,000 random `play`/`pause`/`resume`/
`stop`/`seek`/volume/rate operations from Kivy's thread, with 0-20 ms
between them, then a final `stop()`, then one natural end:

| | macOS | iPhone |
|---|---|---|
| Crash | no | no |
| Longest Kivy-thread enqueue | 3.6 ms | 7.4 ms |
| Commands pending at the final `stop()` | 147 | 458 |
| Queue drained after the final `stop()` | 1.2 s | 8.9 s |
| Playing after the drain | no | no |
| Delegate callbacks for a stopped player | 0 | 0 |
| Natural end: delegate callbacks | 1 | 1 |
| Time per queued op, median (max): `play` | 20 ms (26) | 21 ms (65) |
| `pause` | 32 ms (36) | 46 ms (68) |
| `resume` | 11 ms (11) | 18 ms (40) |
| `stop`, `seek`, volume, rate | under 0.2 ms (max 21) | under 0.3 ms (max 65) |

Rubicon note: some properties come back as bound methods (`isPlaying`,
`NSOperationQueue.operationCount`) and must be called; `currentTime`,
`volume`, `rate` work as attributes.

## Answer

Ship it in S3: `prepareToPlay`, `play`, `pause` and `resume` run on one
serial queue per process; Kivy's thread only enqueues (under 1 ms, 7 ms
worst case under load on the phone). Start latency is unchanged, and
delegate callbacks behave (delivered through `_post()` in S3).

Two design rules from the stress run:

1. Coalesce. Commands issued faster than the player runs them pile up
   (458 on the phone, 8.9 s to drain). Each `Sound` keeps one desired
   state (play from 0, pause, resume, stop, seek target, volume, rate) and
   at most one queued block per player that applies the latest desired
   state when it runs; a new command updates the desired state instead of
   enqueuing another block. Lag is then bounded by one operation (about
   20-70 ms).
2. Kivy-side truth. `state` (C4) and the position after `seek()` are kept
   on the Kivy side and updated at once; `get_pos()` returns the pending
   seek target until the queued block has applied it, and the player's
   `currentTime` after that.

## Changes

- `CONTRACTS.md`: O3 closed.
- `PLAN-MAC.md` S3 step 5: off the main thread, with the two rules.
