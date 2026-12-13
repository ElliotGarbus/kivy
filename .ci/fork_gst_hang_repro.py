'''Repeats test_unload_cycles' load/play/unload cycle and reports any load
that takes longer than SLOW seconds, with the pipeline state and the bus
messages seen while it waited. Usage:

    python gst_hang_repro.py <kivy checkout> <rounds> <ext> [<ext>...]
'''
import os
import sys
import time

os.environ.setdefault('KIVY_NO_ARGS', '1')
os.environ.setdefault('KIVY_LOG_MODE', 'PYTHON')

from kivy.clock import Clock  # noqa: E402
from kivy.core.audio_output import audio_gstplayer as gst  # noqa: E402
from kivy.lib.gstplayer import _gstplayer  # noqa: E402

SLOW = 3.0
STATES = {0: 'VOID', 1: 'NULL', 2: 'READY', 3: 'PAUSED', 4: 'PLAYING'}
gst._LOAD_TIMEOUT = 30.0
fixtures = os.path.join(sys.argv[1], 'kivy', 'tests', 'audio_fixtures')
rounds = int(sys.argv[2])
exts = sys.argv[3:]

real_wait = gst.SoundGstplayer._wait_preroll
seen = []


def wait_preroll(self):
    # Record what the bus says while we wait, without consuming anything
    # the provider needs: wrap pop_messages for this one call.
    player = self._player
    real_pop = player.pop_messages
    log = []
    start = time.monotonic()
    reported = [False]

    def pop():
        msgs = real_pop()
        now = time.monotonic() - start
        for m in msgs:
            log.append((round(now, 3), m[:3] if m[0] == 'state' else m[:2]))
        if now > SLOW and not reported[0]:
            reported[0] = True
            cur, pend = player.get_state()
            print('    SLOW: %.1f s, pipeline %s pending %s; messages so '
                  'far: %s' % (now, STATES.get(cur, cur),
                               STATES.get(pend, pend), log), flush=True)
        return msgs
    # GstPlayer is a cdef class: no instance attributes. Wrap in a proxy.
    self._player = _Proxy(player, pop)
    try:
        return real_wait(self)
    finally:
        self._player = player
        seen.append(time.monotonic() - start)


class _Proxy:
    def __init__(self, player, pop):
        self._p = player
        self.pop_messages = pop

    def __getattr__(self, name):
        return getattr(self._p, name)


gst.SoundGstplayer._wait_preroll = wait_preroll

print('GStreamer', gst._version, flush=True)
for ext in exts:
    path = os.path.join(fixtures, 'short1.' + ext)
    for r in range(rounds):
        seen.clear()
        t0 = time.monotonic()
        for i in range(50):
            try:
                sound = gst.SoundGstplayer(source=path)
            except Exception as e:
                print('  %s round %d cycle %d: %s: %s' % (
                    ext, r, i, type(e).__name__, e), flush=True)
                continue
            sound.volume = 0.1
            sound.play()
            sound.unload()
            Clock.tick()
            time.sleep(0.01)
        print('%s round %d: %.1f s, loads max %.3f median %.3f, players %d'
              % (ext, r, time.monotonic() - t0, max(seen),
                 sorted(seen)[len(seen) // 2], len(_gstplayer._players)),
              flush=True)
