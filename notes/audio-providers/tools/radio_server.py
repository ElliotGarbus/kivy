'''An internet-radio style stream for W6: /radio.mp3 loops
spikes/SP4/work/tone60.mp3 forever at real-time pace, with no
Content-Length and no Xing header, so a player sees a live stream with no
duration (as from Icecast or Shoutcast).

    /radio.mp3   the stream (an 8 s burst, then real time; ?burst=S sets
                 the burst in seconds)
    /silent.mp3  accepts the request and never answers
    /stall       stop sending, keep connections open (network stall)
    /close       close every stream connection, and refuse new ones
    /restore     back to normal

Usage: python radio_server.py [port]   (default 8766)
'''

import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mp3_frames import frames  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MP3 = os.path.join(HERE, '..', 'spikes', 'SP4', 'work', 'tone60.mp3')
# Media Foundation never starts a stream sent with under about 3 s of
# head start; Icecast sends 64 KB (8 s at this file's 64-80 kbps).
BURST = 8.0

with open(MP3, 'rb') as f:
    FRAMES, FRAME_SECONDS = frames(f.read())

mode = 'ok'
lock = threading.Lock()


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.0'

    def log_message(self, fmt, *args):
        log(self.address_string(), fmt % args)

    def do_GET(self):
        global mode
        if self.path in ('/stall', '/close', '/restore'):
            with lock:
                mode = 'ok' if self.path == '/restore' else self.path[1:]
            log('mode', mode)
            body = (mode + '\n').encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        path, _, query = self.path.partition('?')
        if path == '/silent.mp3':
            time.sleep(600)
            return
        if path != '/radio.mp3':
            self.send_error(404)
            return
        params = dict(p.split('=', 1) for p in query.split('&') if '=' in p)
        burst = float(params.get('burst', BURST))
        if mode == 'close':
            self.close_connection = True
            return
        self.send_response(200)
        self.send_header('Content-Type', 'audio/mpeg')
        self.send_header('Cache-Control', 'no-cache')
        self.send_header('icy-name', 'W6 test radio')
        self.end_headers()
        start = time.monotonic()
        sent = 0.0
        i = 0
        try:
            while True:
                if mode == 'close':
                    log('closing stream')
                    return
                if mode == 'stall':
                    time.sleep(0.05)
                    start += 0.05
                    continue
                ahead = sent - (time.monotonic() - start)
                if ahead > burst:
                    time.sleep(min(ahead - burst, 0.05))
                    continue
                self.wfile.write(FRAMES[i % len(FRAMES)])
                i += 1
                sent += FRAME_SECONDS
        except (BrokenPipeError, ConnectionResetError,
                ConnectionAbortedError):
            log('client left after %.1f s of audio' % sent)


if __name__ == '__main__':
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8766
    log('serving %d frames (%.1f s) on port %d'
        % (len(FRAMES), len(FRAMES) * FRAME_SECONDS, port))
    ThreadingHTTPServer(('0.0.0.0', port), Handler).serve_forever()
