'''A live RTSP audio stream for W6, standard library only: /radio sends
spikes/SP4/work/tone60.mp3 in a loop as RTP MPEG audio (RFC 2250, payload
type 14) at real-time pace, interleaved over the RTSP connection (TCP).
A UDP SETUP gets 461, so clients fall back to TCP at once.

    rtsp://HOST:8554/radio   the stream
    http://HOST:8555/stall   stop sending, keep sessions open
    http://HOST:8555/close   close every session, and refuse new ones
    http://HOST:8555/restore back to normal

Usage: python rtsp_server.py [rtsp_port [control_port]]
'''

import os
import random
import socket
import struct
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mp3_frames import frames  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
MP3 = os.path.join(HERE, '..', 'spikes', 'SP4', 'work', 'tone60.mp3')
with open(MP3, 'rb') as f:
    FRAMES, FRAME_SECONDS = frames(f.read())

mode = 'ok'
sessions = set()
lock = threading.Lock()


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


class Session:
    def __init__(self, conn, peer):
        self.conn = conn
        self.peer = peer
        self.id = '%08X' % random.getrandbits(32)
        self.channel = 0
        self.playing = False
        # The first RTP sequence number, announced in PLAY's RTP-Info.
        self.seq = random.getrandbits(16)
        self.send_lock = threading.Lock()

    def reply(self, cseq, status='200 OK', headers=(), body=b''):
        lines = ['RTSP/1.0 ' + status, 'CSeq: ' + cseq,
                 'Server: w6-rtsp']
        lines += list(headers)
        if body:
            lines.append('Content-Length: %d' % len(body))
        data = ('\r\n'.join(lines) + '\r\n\r\n').encode() + body
        with self.send_lock:
            self.conn.sendall(data)

    def stream(self):
        seq = self.seq
        ssrc = random.getrandbits(32)
        start = time.monotonic()
        sent = 0.0
        i = 0
        try:
            while self.playing:
                if mode == 'close':
                    log(self.peer, 'closing session')
                    self.conn.close()
                    return
                if mode == 'stall':
                    time.sleep(0.05)
                    start += 0.05
                    continue
                ahead = sent - (time.monotonic() - start)
                if ahead > 0.2:
                    time.sleep(0.02)
                    continue
                frame = FRAMES[i % len(FRAMES)]
                ts = int(sent * 90000) & 0xffffffff
                rtp = struct.pack('!BBHII', 0x80, 0x80 | 14, seq, ts,
                                  ssrc) + b'\0\0\0\0' + frame
                packet = struct.pack('!cBH', b'$', self.channel,
                                     len(rtp)) + rtp
                with self.send_lock:
                    self.conn.sendall(packet)
                seq = (seq + 1) & 0xffff
                i += 1
                sent += FRAME_SECONDS
        except OSError:
            pass
        log(self.peer, 'stream ended after %.1f s of audio' % sent)


def sdp(host):
    return ('v=0\r\no=- 0 0 IN IP4 {0}\r\ns=W6 radio\r\n'
            'c=IN IP4 0.0.0.0\r\nt=0 0\r\nm=audio 0 RTP/AVP 14\r\n'
            'a=rtpmap:14 MPA/90000\r\na=control:track1\r\n'
            ).format(host).encode()


def handle(conn, peer):
    if mode == 'close':
        conn.close()
        return
    s = Session(conn, peer)
    with lock:
        sessions.add(s)
    buf = b''
    try:
        while True:
            while b'\r\n\r\n' not in buf:
                data = conn.recv(4096)
                if not data:
                    return
                buf += data
                # Interleaved RTCP from the client: skip it.
                while buf.startswith(b'$') and len(buf) >= 4:
                    n = struct.unpack('!H', buf[2:4])[0]
                    if len(buf) < 4 + n:
                        break
                    buf = buf[4 + n:]
            head, buf = buf.split(b'\r\n\r\n', 1)
            lines = head.decode('latin-1').split('\r\n')
            method, url = lines[0].split(' ')[:2]
            headers = {}
            for line in lines[1:]:
                k, _, v = line.partition(':')
                headers[k.strip().lower()] = v.strip()
            n = int(headers.get('content-length', 0))
            while len(buf) < n:
                buf += conn.recv(4096)
            buf = buf[n:]
            cseq = headers.get('cseq', '0')
            log(peer, method, url)
            path = url.split('://', 1)[-1].partition('/')[2].split('/')[0]
            if method == 'OPTIONS':
                s.reply(cseq, headers=[
                    'Public: OPTIONS, DESCRIBE, SETUP, PLAY, PAUSE, '
                    'TEARDOWN, GET_PARAMETER'])
            elif path != 'radio':
                s.reply(cseq, '404 Not Found')
            elif method == 'DESCRIBE':
                s.reply(cseq, headers=[
                    'Content-Type: application/sdp',
                    'Content-Base: ' + url.rstrip('/') + '/'],
                    body=sdp(conn.getsockname()[0]))
            elif method == 'SETUP':
                transport = headers.get('transport', '')
                if 'TCP' not in transport.upper():
                    s.reply(cseq, '461 Unsupported Transport')
                    continue
                s.reply(cseq, headers=[
                    'Transport: RTP/AVP/TCP;unicast;interleaved=0-1',
                    'Session: %s;timeout=60' % s.id])
            elif method == 'PLAY':
                s.reply(cseq, headers=[
                    'Session: ' + s.id, 'Range: npt=now-',
                    'RTP-Info: url=%s/track1;seq=%d;rtptime=0'
                    % (url.rstrip('/'), s.seq)])
                if not s.playing:
                    s.playing = True
                    threading.Thread(target=s.stream, daemon=True).start()
            elif method == 'PAUSE':
                s.playing = False
                s.reply(cseq, headers=['Session: ' + s.id])
            elif method == 'TEARDOWN':
                s.playing = False
                s.reply(cseq, headers=['Session: ' + s.id])
                return
            elif method == 'GET_PARAMETER':
                s.reply(cseq, headers=['Session: ' + s.id])
            else:
                s.reply(cseq, '501 Not Implemented')
    except OSError:
        pass
    finally:
        s.playing = False
        with lock:
            sessions.discard(s)
        try:
            conn.close()
        except OSError:
            pass
        log(peer, 'disconnected')


class Control(BaseHTTPRequestHandler):
    def do_GET(self):
        global mode
        if self.path not in ('/stall', '/close', '/restore'):
            self.send_error(404)
            return
        with lock:
            mode = 'ok' if self.path == '/restore' else self.path[1:]
        log('mode', mode)
        body = (mode + '\n').encode()
        self.send_response(200)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8554
    control = int(sys.argv[2]) if len(sys.argv) > 2 else 8555
    httpd = ThreadingHTTPServer(('0.0.0.0', control), Control)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    server = socket.socket()
    server.bind(('0.0.0.0', port))
    server.listen(8)
    log('RTSP on %d (/radio, %d frames), control on %d'
        % (port, len(FRAMES), control))
    while True:
        conn, addr = server.accept()
        peer = '%s:%d' % addr
        threading.Thread(target=handle, args=(conn, peer),
                         daemon=True).start()


if __name__ == '__main__':
    main()
