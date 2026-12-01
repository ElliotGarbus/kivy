"""Audio-only test streams for SP4, served from the Mac (no ffmpeg).

    python stream_server.py [--port 8765]

Uses ``work/tone60.aac`` and ``work/tone60.mp3`` (committed; if missing,
they're built on macOS: a 60 s 440 Hz tone with a click every second, as
MP3 through soundfile and ADTS AAC through afconvert), and serves:

- ``/tone60.mp3``: progressive HTTP MP3.
- ``/vod/index.m3u8``: HLS packed audio (ADTS AAC segments of about 2 s,
  each with the ID3 PRIV timestamp HLS requires), with EXT-X-ENDLIST.
- ``/live/index.m3u8``: the same segments looped as a live stream: a
  sliding window of 5 segments, media sequence advancing with wall time,
  no EXT-X-ENDLIST, timestamps increasing forever.
- ``/missing.mp3``: 404.
- ``/drop`` makes every other request fail (connection closed) until
  ``/restore``; ``--auto-drop`` does the same on a timer.
"""
import argparse
import math
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
WORK = HERE / "work"
RATE = 48000
FRAME_SAMPLES = 1024
FRAMES_PER_SEG = 94  # 94 * 1024 / 48000 = 2.005 s
SEG_DUR = FRAMES_PER_SEG * FRAME_SAMPLES / RATE
WINDOW = 5
dropped = threading.Event()
auto_armed = threading.Event()
AUTO_DROP = 0
T0 = time.monotonic()


def build():
    WORK.mkdir(exist_ok=True)
    wav, mp3, aac = WORK / "tone60.wav", WORK / "tone60.mp3", WORK / "tone60.aac"
    if not (aac.exists() and mp3.exists()):
        t = np.arange(RATE * 60) / RATE
        y = 0.3 * np.sin(2 * np.pi * 440 * t)
        for s in range(60):
            y[s * RATE:s * RATE + 240] = 0.9
        sf.write(str(wav), y.astype(np.float32), RATE, subtype="PCM_16")
        sf.write(str(mp3), y.astype(np.float32), RATE, format="MP3",
                 subtype="MPEG_LAYER_III")
        subprocess.run(["afconvert", "-f", "adts", "-d", "aac", "-b",
                        "128000", str(wav), str(aac)], check=True)
    data = aac.read_bytes()
    frames, pos = [], 0
    while pos + 7 <= len(data):
        if data[pos] != 0xFF or (data[pos + 1] & 0xF0) != 0xF0:
            raise ValueError("lost ADTS sync at %d" % pos)
        length = ((data[pos + 3] & 3) << 11) | (data[pos + 4] << 3) | (
            data[pos + 5] >> 5)
        frames.append(data[pos:pos + length])
        pos += length
    segs = [b"".join(frames[i:i + FRAMES_PER_SEG])
            for i in range(0, len(frames), FRAMES_PER_SEG)]
    if len(segs[-1]) < len(segs[0]) // 2:
        segs = segs[:-1]
    return mp3.read_bytes(), segs


def synchsafe(n):
    return bytes([(n >> 21) & 0x7F, (n >> 14) & 0x7F, (n >> 7) & 0x7F,
                  n & 0x7F])


def id3_timestamp(seconds):
    pts = int(round(seconds * 90000)) & ((1 << 33) - 1)
    owner = b"com.apple.streaming.transportStreamTimestamp\x00"
    body = owner + struct.pack(">Q", pts)
    frame = b"PRIV" + synchsafe(len(body)) + b"\x00\x00" + body
    return b"ID3\x04\x00\x00" + synchsafe(len(frame)) + frame


def playlist(first, count, endlist):
    lines = ["#EXTM3U", "#EXT-X-VERSION:3",
             "#EXT-X-TARGETDURATION:%d" % math.ceil(SEG_DUR),
             "#EXT-X-MEDIA-SEQUENCE:%d" % first]
    for n in range(first, first + count):
        lines += ["#EXTINF:%.3f," % SEG_DUR, "seg%d.aac" % n]
    if endlist:
        lines.append("#EXT-X-ENDLIST")
    return ("\n".join(lines) + "\n").encode()


class Handler(BaseHTTPRequestHandler):
    mp3 = b""
    segs = []

    def log_message(self, fmt, *args):
        pass

    def send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/drop":
            dropped.set()
            return self.send(b"dropped\n", "text/plain")
        if path == "/restore":
            dropped.clear()
            return self.send(b"restored\n", "text/plain")
        if dropped.is_set():
            self.close_connection = True
            return
        n = len(self.segs)
        if path == "/tone60.mp3":
            return self.send_range(self.mp3, "audio/mpeg")
        if path == "/vod/index.m3u8":
            return self.send(playlist(0, n, True),
                             "application/vnd.apple.mpegurl")
        if path == "/live/index.m3u8":
            if AUTO_DROP and not auto_armed.is_set():
                auto_armed.set()
                threading.Timer(AUTO_DROP, dropped.set).start()
                threading.Timer(AUTO_DROP + 38, dropped.clear).start()
            newest = int((time.monotonic() - T0) / SEG_DUR) + WINDOW
            return self.send(playlist(newest - WINDOW + 1, WINDOW, False),
                             "application/vnd.apple.mpegurl")
        for prefix in ("/vod/seg", "/live/seg"):
            if path.startswith(prefix) and path.endswith(".aac"):
                k = int(path[len(prefix):-4])
                body = id3_timestamp(k * SEG_DUR) + self.segs[k % n]
                return self.send(body, "audio/aac")
        self.send(b"not found\n", "text/plain", 404)

    def send_range(self, body, ctype):
        rng = self.headers.get("Range")
        if not rng:
            return self.send(body, ctype)
        start, _, end = rng.split("=")[1].partition("-")
        start = int(start)
        end = int(end) if end else len(body) - 1
        chunk = body[start:end + 1]
        self.send_response(206)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Range",
                         "bytes %d-%d/%d" % (start, end, len(body)))
        self.send_header("Content-Length", str(len(chunk)))
        self.end_headers()
        self.wfile.write(chunk)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--auto-drop", type=float, default=0, metavar="S",
                    help="drop S seconds after the first live playlist "
                    "request and restore 38 s later (for clients that "
                    "can't reach /drop, such as iOS without the local "
                    "network permission)")
    args = ap.parse_args()
    global AUTO_DROP
    AUTO_DROP = args.auto_drop
    Handler.mp3, Handler.segs = build()
    print("SP4 server: %d segments of %.3f s on port %d"
          % (len(Handler.segs), SEG_DUR, args.port), flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
