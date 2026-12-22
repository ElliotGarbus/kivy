"""Test streams for stream_check.py. Needs ffmpeg with libx264.

    python stream_server.py CLIP WORKDIR [PORT]

- /live/live.m3u8  live HLS: 1 s segments, a sliding window, no end, sound
- /vod/vod.m3u8    on-demand HLS of 12 s, with sound
- /live.ts         an endless MPEG-TS, no length and no duration
"""

import http.server
import os
import subprocess
import sys

clip, work = sys.argv[1:3]
port = int(sys.argv[3]) if len(sys.argv) > 3 else 8765
os.makedirs(work + '/live', exist_ok=True)
os.makedirs(work + '/vod', exist_ok=True)

IN = ['ffmpeg', '-nostdin', '-loglevel', 'error', '-re',
      '-stream_loop', '-1', '-i', clip,
      '-re', '-f', 'lavfi', '-i', 'sine=440:r=48000']
ENC = ['-map', '0:v', '-map', '1:a', '-vf', 'fps=30', '-c:v', 'libx264',
       '-preset', 'ultrafast', '-tune', 'zerolatency', '-pix_fmt', 'yuv420p',
       '-g', '30', '-c:a', 'aac', '-ac', '2']

subprocess.run([a for a in IN if a != '-re'] + ENC + [
    '-t', '12', '-f', 'hls', '-hls_time', '2', '-hls_playlist_type', 'vod',
    '-y', work + '/vod/vod.m3u8'], check=True)
live = subprocess.Popen(IN + ENC + [
    '-f', 'hls', '-hls_time', '1', '-hls_list_size', '8',
    '-hls_flags', 'delete_segments', '-y', work + '/live/live.m3u8'])


class Handler(http.server.SimpleHTTPRequestHandler):
    extensions_map = {'.m3u8': 'application/vnd.apple.mpegurl',
                      '.ts': 'video/mp2t', '': 'application/octet-stream'}

    def __init__(self, *args):
        super().__init__(*args, directory=work)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        super().end_headers()

    def do_GET(self):
        if self.path != '/live.ts':
            return super().do_GET()
        self.send_response(200)
        self.send_header('Content-Type', 'video/mp2t')
        self.end_headers()
        source = subprocess.Popen(
            IN + ENC + ['-f', 'mpegts', '-'], stdout=subprocess.PIPE)
        try:
            while data := source.stdout.read1(65536):
                self.wfile.write(data)
        except OSError:
            pass
        finally:
            source.kill()
            source.wait()


try:
    http.server.ThreadingHTTPServer(('', port), Handler).serve_forever()
finally:
    live.kill()
