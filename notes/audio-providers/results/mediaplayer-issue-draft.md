# Draft: Android issue tracker report

Filed 2026-12-03 as https://issuetracker.google.com/issues/593149488
(Android Public Tracker, Media component 898361), with the files in
`repro/seek-after-start/` attached. Title as filed: "MediaPlayer stays
silent until reset after a seek just after the first start()".

---

**Title:** MediaPlayer: a seekTo() just after the first start() can leave
the player without an AudioTrack for good ("audio sink is not ready"),
because NuPlayer::Decoder drops CB_OUTPUT_FORMAT_CHANGED while flushed

**Device / build:** Pixel 8a (akita), Android 17, build
CP3A.261005.005 (google/akita/akita:17/CP3A.261005.005/16271449). Local
files: WAV (PCM, raw decoder), FLAC, MP3, Ogg Vorbis, Opus, M4A, ADTS AAC.

**Summary**

NuPlayer instantiates the audio decoder on the first start(), and the
renderer opens the AudioSink only when the decoder reports
CB_OUTPUT_FORMAT_CHANGED. If a pause() + seekTo() 60 to 90 ms after the
first start() flushes the decoder at the moment its first output format is being
reported, the report is dropped:

```
// NuPlayerDecoder.cpp, Decoder::onMessageReceived()
case kWhatCodecNotify:
    ...
    if (mPaused) {      // set by doFlush() until the decoder resumes
        break;          // CB_OUTPUT_FORMAT_CHANGED is discarded here too
    }
```

MediaCodec does not report the format again, so
Decoder::handleOutputFormatChange() / Renderer::changeAudioFormat() never
run and the AudioSink is never opened for the life of the player. From then
on Renderer::onDrainAudioQueue() fails getPosition(), logs
"onDrainAudioQueue(): audio sink is not ready", and calls
drainAudioQueueUntilLastEOS(), which drops the decoded audio and posts EOS.
This is the case the TODO above that check in NuPlayerRenderer.cpp
suspects ("possible interactions with flush immediately after start").

**What the app sees, every time afterwards, for that player**

- start() plays nothing, and OnCompletionListener fires within tens of
  milliseconds, with getCurrentPosition() still at the start position; or
- once the EOS has been consumed, start() plays nothing and no completion
  ever comes: isPlaying() is true and getCurrentPosition() never moves.
- No OnErrorListener call. Only reset()/release() and a new prepare()
  recover.

**Steps to reproduce**

Attached: a one-Activity app (MainActivity.java, AndroidManifest.xml,
build.ps1 using the SDK command-line tools, and the built APK). It writes
a 1.5 s 44.1 kHz stereo PCM WAV to its cache directory (or uses
`--es file <path>`), then for each delay, 10 times, on the main thread:

```java
player = new MediaPlayer();
player.setAudioAttributes(new AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_MEDIA)
        .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
        .build());
player.setOnCompletionListener(mp -> completedAt = SystemClock.uptimeMillis());
player.setOnSeekCompleteListener(mp -> {
    mp.start();
    handler.postDelayed(this::check, 400);  // position advanced? completed?
});
player.setDataSource(path);
player.prepare();
player.start();
handler.postDelayed(() -> {
    player.pause();
    player.seekTo(500);
}, delayMs);
```

With `--ez guard true`, each delay is counted from the moment
getCurrentPosition() first moves past 0 instead of from start().

`check()` counts the player as broken if it has already completed or its
position moved less than 200 ms, then releases it.

```
adb install seekafterstart.apk
adb shell am start -n org.example.seekafterstart/.MainActivity
adb logcat -s SeekAfterStart NuPlayerRenderer
```

Two runs, 10 players per delay:

| Delay between start() and pause() + seekTo(500) | Broken, run 1 | Broken, run 2 |
|---|---|---|
| 0, 30, 45, 50, 55 ms | 0 | 0 |
| 60 ms | 2 | 0 |
| 65 ms | 0 | 0 |
| 70 ms | 0 | 1 |
| 75 ms | 1 | 2 |
| 90 ms | 5 | 5 |
| 120, 200 ms | 0 | 0 |

Every broken player looks the same: after the second start(),
NuPlayerRenderer logs "onDrainAudioQueue(): audio sink is not ready"
several times, OnCompletionListener fires 23 to 30 ms later, and
getCurrentPosition() stays at 500. No audio is heard.

```
W NuPlayerRenderer: onDrainAudioQueue(): audio sink is not ready
W NuPlayerRenderer: onDrainAudioQueue(): audio sink is not ready
I SeekAfterStart: delay  90 ms #1: position  500 ms, completed after 25 ms -> BROKEN
```

The same failure shows up in a real app (Kivy's MediaPlayer audio
provider) with WAV, FLAC, MP3 and Opus files, and under rapid random
play / pause / seek commands it breaks 1 to 3 of 7 test files per run.
Players that get past the first flush never log the warning, even after
hundreds of later seeks.

**Expected**

A seek at any time after start() leaves the player able to play; the
AudioSink is opened once the decoder's output format is known, whatever
the timing of a flush.

The calls follow the documented state machine: seekTo() is listed as
valid in the Started and Paused states, and the documentation gives no
condition to wait for before seeking. There is no documented signal that
audio output has started (only MEDIA_INFO_VIDEO_RENDERING_START for
video), and isPlaying() is documented to lag the state.

**Possible fix**

Keep a CB_OUTPUT_FORMAT_CHANGED that arrives while the decoder is paused
for a flush (for example, handle it, or store it and apply it on resume)
instead of discarding it with the other codec callbacks.

**Workaround in apps**

Do not flush a new player until getCurrentPosition() has moved past its
start position after the first start(). The attached app does this with
`--ez guard true` (it polls getCurrentPosition() every 5 ms, then applies
the same delays): 0 of 120 players broke, against 10 of 120 in an
unguarded run on the same device just before. In the unguarded run, all
10 broken players still reported position 0 when the seek was issued;
the 10 players whose position had moved by then all played correctly.
The position first moved 140 to 150 ms after start().

getTimestamp() is not a usable signal: it is non-null from start() on
and reports the same media time as getCurrentPosition().
