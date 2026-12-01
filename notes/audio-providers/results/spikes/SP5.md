# SP5. Media Foundation audio-only engine

Date: 2026-11-30. Windows 11 Home 26200, MSVC 2022, Python 3.12.10, Kivy
`upstream/master` `96f3c0646` (source build, SDL 3.4.2). Codec packages
installed: Web Media Extensions 2.1.51 (Vorbis, Opus), HEVC, AV1, VP9,
MPEG-2.

Code: `spikes/SP5/sp5_engine.cpp`, a small DLL (built by `build.bat`)
with the COM/`MFStartup` setup, `EngineNotify` and the `IMFSourceResolver`
extension copied from `video_mediafoundation_implem.cpp`, and a C API;
`spikes/SP5/sp5.py` drives it through ctypes. The plan asked for a Cython
wrapper inside a Kivy app; the ctypes DLL makes the same calls on the same
thread (Kivy's main thread, inside a running `App` for `sp5.py kivy`), so
COM and threading are the same. Raw results:
`results/spikes/SP5-{formats,timing,loop,rate,kivy,wma,nodevice}.json`. Loop and
pitch were measured with a WASAPI loopback capture (`soundcard`) of the
default output.

The engine: `IMFMediaEngineClassFactory::CreateInstance` with
`MF_MEDIA_ENGINE_AUDIOONLY`, `MF_MEDIA_ENGINE_CALLBACK` and no DXGI
manager, window or video output format; `SetSource` with a `file:///`
URL. The source extension made no difference for any local file below.

## 1. Does it play `short1.m4a`, `.aac`, `.wma`, `.mp3`?

Yes, each to the end, with no window and no D3D. `short1.wma` was made
with Media Foundation's own WMA encoder (`sp5_make_wma`, WMAudio V8,
`spikes/SP5/wma/`).

| File | Metadata after `SetSource` | `duration` | Played |
|---|---|---|---|
| short1.m4a | 56-64 ms | 1.045 | to the end |
| short1.aac (ADTS) | 46-52 ms | 1.093 | to the end |
| short1.wma | 22-59 ms | 1.034 | to the end |
| short1.mp3 | 53-59 ms | 1.032 | to the end |
| short1.wav | 37-47 ms | 1.0 | to the end |
| short1.flac | 94-121 ms | 1.0 | to the end |
| short1.ogg, short1.opus | 24-73 ms | 1.0, 1.006 | to the end (Web Media Extensions) |
| short1.aiff, short1.caf | | | `MF_MEDIA_ENGINE_ERR_SRC_NOT_SUPPORTED` (0xC00D36C4) in 7-19 ms |

`duration` includes the encoder priming and padding (m4a and aac 45 ms,
mp3 32 ms, wma 34 ms); Media Foundation doesn't apply the gapless
metadata.

## 2. COM inside a running Kivy app

`sp5_com_probe` calls `CoGetApartmentType`, then
`CoInitializeEx(COINIT_APARTMENTTHREADED)` and, on success,
`CoUninitialize`, as the video provider does.

| Where | Apartment before | `CoInitializeEx` |
|---|---|---|
| Before Kivy creates the window | none (`CO_E_NOTINITIALIZED`) | `S_OK` |
| In the running app (main thread) | `APTTYPE_MAINSTA` | `S_FALSE` |
| After the app stopped | `APTTYPE_MAINSTA` | `S_FALSE` |

SDL's window makes Kivy's thread the main STA, so the video provider's
approach works for audio as is: initialize STA, accept `S_OK` and
`S_FALSE` (both balanced by `CoUninitialize`), fail on
`RPC_E_CHANGED_MODE`. A `Sound` loaded before the window exists (at
import or in `build()`) initializes COM itself, so the provider must not
assume SDL did. In the app, m4a, aac and wma played to the end and
`notaudio.m4a` gave the error in 38 ms. 50 open/play/close cycles:
process handles 932 at the start, 1006 after 25 (plateau), 923 one second
after the last close: no leak.

## 3. `SetSource` to `LOADEDMETADATA` / `ERROR`

Median of 20 opens in one process after a cold first open (`timing`):

| File | Metadata | Error |
|---|---|---|
| short1.m4a | cold 57 ms, warm 46 ms | |
| tone10.m4a | 46 ms | |
| short1.mp3 | 49 ms | |
| short1.wav | 36 ms | |
| short1.wma | 60 ms | |
| notaudio.m4a/mp3/wav | | 9 ms, `SRC_NOT_SUPPORTED` |
| damaged.aac/mp3/ogg | | 9-16 ms, `SRC_NOT_SUPPORTED` |
| missing.m4a | | 3 ms, `SRC_NOT_SUPPORTED` with `HRESULT` 0x80070002 (file not found) |
| damaged.m4a, damaged.flac, damaged.wav | 23-75 ms | none at load (see W-SP1) |

Engine creation (`CreateInstance` up to `SetSource`): 2-12 ms.

C2's 2 s timeout is right: the slowest local load was 138 ms (the first
flac with the source extension), more than ten times inside it. No change
to C2.

`damaged.m4a` and `damaged.flac` load (duration 10.048 and 10.0), then
`MF_MEDIA_ENGINE_EVENT_ENDED` arrives 6 ms after `Play()` and
`GetCurrentTime()` returns the full duration. So W3 can't use the position
to recognize "ended having played nothing" (C3, W-SP1 case 2): compare
the wall time from `Play()` to `ENDED` with the duration.

## 4. `SetLoop(TRUE)`: the gap at the wrap

Silent runs (0.5 ms windows) in the loopback capture, 5 s per short file
and 21 s for `tone10`. No `ENDED` event while looping (as C4 wants).

| File | Gap per wrap |
|---|---|
| short1.wav, tone10.wav | none |
| short1.flac | none |
| short1.m4a, tone10.m4a | 45-47.5 ms |
| short1.mp3 | 31.5 ms |
| short1.ogg | 22 ms (11.5 ms at the first wrap) |

The m4a and mp3 gaps equal the priming and padding in `duration`: the
engine wraps instantly but plays the encoder's silence. Ogg's duration is
exact, so its 22 ms is the engine's restart. Only formats with no encoder
delay loop gaplessly; for the formats W3 adds (m4a, aac, wma), expect a
gap of about the priming length (document it).

## 5. `SetPlaybackRate(1.5)`: does pitch stay the same?

Yes. `tone10` (440 Hz) at rates 1.0, 1.5 and 0.75 for wav, m4a and mp3:
`SetPlaybackRate` returns `S_OK`, `GetPlaybackRate` reads it back,
position after 3.2 s is 3.2 / 4.8 / 2.4 s, and the FFT peak of the
captured output stays at 440.0 Hz in every case. So speed changes and
pitch is kept, as C7 says for `mediafoundation`.

## 6. No audio device

Every output device set to "Don't allow" in Sound settings, then
`sp5.py nodevice` with a 10 s wait:

| File | Engine creation | Load result | After `Play()` | `Shutdown` |
|---|---|---|---|---|
| short1.m4a | 10 ms, `S_OK` | `ERROR` after 2213 ms, `SRC_NOT_SUPPORTED` with `HRESULT` 0xC00D36FA (`MF_E_NO_AUDIO_PLAYBACK_DEVICE`) | `S_OK`, no events, position 0 | 220 ms |
| short1.wav | 7 ms, `S_OK` | `ERROR` after 2203 ms, same `HRESULT` | the same | 225 ms |
| notaudio.m4a | 9 ms, `S_OK` | `ERROR` after 122 ms, 0xC00D36C4 (unsupported file) | the same | 4 ms |

The engine is created without complaint and reports the missing device
only after about 2.2 s, never `LOADEDMETADATA`. A first run with the 2 s
wait timed out at 2.01 s for both files with no event. So under C2 a
`mediafoundation` load with no output device always ends in the timeout:
`load()` raises and `SoundLoader` falls back, which is the right outcome
(nothing can play). Only the message differs ("timed out" instead of "no
audio device"). No change to C2. A bad file is still recognized quickly
(122 ms, though slower than the 9 ms with a device). `Shutdown` after the
device error takes about 220 ms.

## Changes to W3's design

- Extensions: m4a, aac, wma, mp4 (and 3gp), as planned. Don't claim ogg
  or opus: they depend on the Web Media Extensions Store package, which
  Windows Server, N/LTSC editions and CI images lack, and `sdl3` plays
  them anyway. aiff and caf aren't supported.
- COM as the video provider: `CoInitializeEx(STA)` on Kivy's thread when
  the first engine is created, without relying on SDL having done it.
- Confirm-before-return (C2): wait for `LOADEDMETADATA` or `ERROR`; 2 s is
  plenty. `missing` and `notaudio` files fail fast with
  `SRC_NOT_SUPPORTED`; put the `HRESULT` in the `SoundLoadError` message.
  With no output device the load times out (section 6); the timeout's
  `SoundLoadError` message should mention a missing audio device as a
  possible cause.
- Case 2 (C3): `ENDED` with `Play()` less than about 10 % of `length` ago
  is `on_error`, not `on_eos`.
- `loop` through `SetLoop`; document the priming gap for compressed
  formats. `pitch` through `SetPlaybackRate`, pitch kept.
- `length` includes encoder priming (1.045 s for 1 s of m4a); document it
  next to the other providers' `length` notes.
