package org.example.seekafterstart;

import android.app.Activity;
import android.media.AudioAttributes;
import android.media.MediaPlayer;
import android.media.MediaTimestamp;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;

/**
 * For each delay: prepare() a new MediaPlayer, start(), wait the delay,
 * pause() + seekTo(SEEK_MS), start() again on seek complete, then check
 * that playback moves on. A player that completes at once or whose
 * position does not advance counts as broken.
 *
 * With --ez guard true, each delay is counted from the moment
 * getCurrentPosition() first moves past 0 instead of from start().
 * With --ei pause_ms N, pause() comes at the delay and seekTo() N ms
 * later.
 */
public class MainActivity extends Activity {
    private static final String TAG = "SeekAfterStart";
    private static final int[] DELAYS_MS =
            {0, 30, 45, 50, 55, 60, 65, 70, 75, 90, 120, 200};
    private static final int ATTEMPTS = 10;
    private static final int SEEK_MS = 500;
    private static final int CHECK_MS = 400;
    private static final int CLIP_MS = 1500;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private static final int GUARD_TIMEOUT_MS = 1000;

    private final int[] broken = new int[DELAYS_MS.length];
    // [signal at seek: 0 = not ready, 1 = ready][0 = ok, 1 = broken]
    private final int[][] byPosition = new int[2][2];
    private final int[][] byTimestamp = new int[2][2];
    private TextView text;
    private String path;
    private boolean guard;
    private int pauseMs;
    private int delayIndex;
    private int attempt;
    private MediaPlayer player;
    private long startedAt;
    private long seekedAt;
    private long restartedAt;
    private long completedAt;
    private int positionAtSeek;
    private String timestampAtSeek;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        text = new TextView(this);
        text.setTypeface(android.graphics.Typeface.MONOSPACE);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(text);
        setContentView(scroll);

        path = getIntent().getStringExtra("file");
        if (path == null) {
            File wav = new File(getCacheDir(), "tone.wav");
            try {
                writeTone(wav);
            } catch (IOException e) {
                show("cannot write " + wav + ": " + e);
                return;
            }
            path = wav.getPath();
        }
        guard = getIntent().getBooleanExtra("guard", false);
        pauseMs = getIntent().getIntExtra("pause_ms", 0);
        show("file " + path + (guard ? ", guarded" : "")
                + (pauseMs > 0 ? ", seek " + pauseMs + " ms after pause" : ""));
        handler.post(this::nextTrial);
    }

    private void nextTrial() {
        if (attempt == ATTEMPTS) {
            attempt = 0;
            delayIndex++;
        }
        if (delayIndex == DELAYS_MS.length) {
            show("done");
            for (int i = 0; i < DELAYS_MS.length; i++) {
                show(String.format("RESULT delay %3d ms: %d/%d broken",
                        DELAYS_MS[i], broken[i], ATTEMPTS));
            }
            showSignal("position > 0", byPosition);
            showSignal("getTimestamp() != null", byTimestamp);
            return;
        }
        attempt++;
        completedAt = 0;
        player = new MediaPlayer();
        player.setAudioAttributes(new AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
                .build());
        player.setOnCompletionListener(
                mp -> completedAt = SystemClock.uptimeMillis());
        player.setOnSeekCompleteListener(mp -> {
            restartedAt = SystemClock.uptimeMillis();
            mp.start();
            handler.postDelayed(this::check, CHECK_MS);
        });
        try {
            player.setDataSource(path);
            player.prepare();
        } catch (IOException e) {
            show("prepare failed: " + e);
            return;
        }
        player.start();
        startedAt = SystemClock.uptimeMillis();
        if (guard) {
            waitForPosition();
        } else {
            handler.postDelayed(this::seek, DELAYS_MS[delayIndex]);
        }
    }

    private void waitForPosition() {
        if (player.getCurrentPosition() > 0) {
            handler.postDelayed(this::seek, DELAYS_MS[delayIndex]);
        } else if (SystemClock.uptimeMillis() - startedAt > GUARD_TIMEOUT_MS) {
            show("position did not move within " + GUARD_TIMEOUT_MS + " ms");
            handler.post(this::seek);
        } else {
            handler.postDelayed(this::waitForPosition, 5);
        }
    }

    private void seek() {
        seekedAt = SystemClock.uptimeMillis();
        positionAtSeek = player.getCurrentPosition();
        MediaTimestamp ts = player.getTimestamp();
        timestampAtSeek = ts == null ? "null" : String.format(
                "%d ms x%.1f", ts.getAnchorMediaTimeUs() / 1000,
                ts.getMediaClockRate());
        player.pause();
        if (pauseMs > 0) {
            handler.postDelayed(() -> player.seekTo(SEEK_MS), pauseMs);
        } else {
            player.seekTo(SEEK_MS);
        }
    }

    private void check() {
        int position = player.getCurrentPosition();
        boolean early = completedAt != 0;
        boolean stuck = position - SEEK_MS < CHECK_MS / 2;
        int bad = early || stuck ? 1 : 0;
        broken[delayIndex] += bad;
        byPosition[positionAtSeek > 0 ? 1 : 0][bad]++;
        byTimestamp[timestampAtSeek.equals("null") ? 0 : 1][bad]++;
        show(String.format(
                "delay %3d ms #%d: at seek %d ms after start(), position %d,"
                        + " timestamp %s; after restart position %4d ms,"
                        + " completed %s -> %s",
                DELAYS_MS[delayIndex], attempt,
                seekedAt - startedAt, positionAtSeek, timestampAtSeek,
                position,
                early ? "after " + (completedAt - restartedAt) + " ms" : "no",
                bad == 1 ? "BROKEN" : "ok"));
        player.release();
        player = null;
        handler.postDelayed(this::nextTrial, 100);
    }

    private void showSignal(String name, int[][] counts) {
        show(String.format("SIGNAL %s at seek: broken %d/%d;"
                        + " not %s at seek: broken %d/%d",
                name, counts[1][1], counts[1][0] + counts[1][1],
                name, counts[0][1], counts[0][0] + counts[0][1]));
    }

    private void show(String line) {
        Log.i(TAG, line);
        text.append(line + "\n");
    }

    /** 16-bit stereo 44.1 kHz 440 Hz tone, CLIP_MS long, as a WAV file. */
    private static void writeTone(File file) throws IOException {
        int rate = 44100;
        int frames = rate * CLIP_MS / 1000;
        int dataSize = frames * 4;
        ByteBuffer b = ByteBuffer.allocate(44 + dataSize)
                .order(ByteOrder.LITTLE_ENDIAN);
        b.put("RIFF".getBytes()).putInt(36 + dataSize).put("WAVE".getBytes());
        b.put("fmt ".getBytes()).putInt(16).putShort((short) 1)
                .putShort((short) 2).putInt(rate).putInt(rate * 4)
                .putShort((short) 4).putShort((short) 16);
        b.put("data".getBytes()).putInt(dataSize);
        for (int i = 0; i < frames; i++) {
            short s = (short) (3000 * Math.sin(2 * Math.PI * 440 * i / rate));
            b.putShort(s).putShort(s);
        }
        try (FileOutputStream out = new FileOutputStream(file)) {
            out.write(b.array());
        }
    }
}
