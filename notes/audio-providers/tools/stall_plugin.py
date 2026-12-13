'''Simulates a CI runner stall in the audio tests. Not part of Kivy.

Run from the Kivy checkout with this directory on PYTHONPATH and
``-p stall_plugin``; run_stalls.sh does the scenarios of TEST-STRATEGY.md
section 6.

STALL_KIND:
  load   during the STALL_AT-th GStreamer load in the test body, the
         provider's clock jumps STALL_SECONDS inside its preroll wait while
         the pipeline makes no progress: what a whole-runner stall looks
         like from _wait_preroll.
  wait   the STALL_AT-th _pump of test_audio_behavior.py in the test body
         stalls STALL_SECONDS.
  probe  test_audio_behavior._why_cannot_play reports "nothing plays" the
         first time (a probe that stalled), then probes for real.
  probe2 the same, the first two times.
'''

import os
import time
import types

import pytest

KIND = os.environ.get('STALL_KIND', '')
AT = int(os.environ.get('STALL_AT', '1'))
SECONDS = float(os.environ.get('STALL_SECONDS', '3'))
# STALL_SCOPE=all: 'wait' counts every _pump, fixed waits included.
ALL_PUMPS = os.environ.get('STALL_SCOPE') == 'all'

_state = {'active': False, 'count': 0, 'armed': False, 'stalls': 0}
_real_sleep = time.sleep


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    _state.update(active=True, count=0, armed=False)
    yield
    _state['active'] = False
    print('\n[stall_plugin] %s: kind=%s stalls=%d' % (
        item.nodeid, KIND, _state['stalls']))
    _state['stalls'] = 0


def _stall():
    _state['stalls'] += 1
    _real_sleep(SECONDS)


@pytest.fixture(autouse=True)
def _inject(monkeypatch):
    if KIND == 'load':
        try:
            from kivy.core.audio_output import audio_gstplayer as gst
        except ImportError:
            yield
            return
        real_wait = gst.SoundGstplayer._wait_preroll

        def wait_preroll(self):
            if _state['active']:
                _state['count'] += 1
                if _state['count'] == AT:
                    _state['armed'] = True
            return real_wait(self)

        # A runner stall freezes GStreamer's threads too: the provider's
        # clock jumps STALL_SECONDS while the pipeline makes no progress.
        # (Sleeping this thread alone would let GStreamer preroll meanwhile.)
        offset = [0.]

        def monotonic():
            return time.monotonic() + offset[0]

        def sleep(seconds):
            if _state['armed']:
                _state['armed'] = False
                _state['stalls'] += 1
                offset[0] += SECONDS
            _real_sleep(seconds)

        monkeypatch.setattr(gst.SoundGstplayer, '_wait_preroll', wait_preroll)
        monkeypatch.setattr(gst, 'time', types.SimpleNamespace(
            monotonic=monotonic, sleep=sleep))
    elif KIND == 'wait':
        # Counts only the pumps of waits for a condition (_wait_for).
        from kivy.tests import test_audio_behavior as behavior
        real_pump = behavior._pump
        real_wait_for = behavior._wait_for
        in_wait = [False]

        def pump(clock):
            if _state['active'] and (in_wait[0] or ALL_PUMPS):
                _state['count'] += 1
                if _state['count'] == AT:
                    _stall()
            real_pump(clock)

        def wait_for(clock, condition, seconds):
            in_wait[0] = True
            try:
                return real_wait_for(clock, condition, seconds)
            finally:
                in_wait[0] = False

        monkeypatch.setattr(behavior, '_pump', pump)
        monkeypatch.setattr(behavior, '_wait_for', wait_for)
    elif KIND in ('probe', 'probe2'):
        from kivy.tests import test_audio_behavior as behavior
        real_probe = behavior._why_cannot_play
        fails = [1 if KIND == 'probe' else 2]

        def probe(provider, clock):
            if fails[0]:
                fails[0] -= 1
                _state['stalls'] += 1
                return 'nothing plays (simulated stall)'
            return real_probe(provider, clock)

        behavior._cannot_play.clear()
        monkeypatch.setattr(behavior, '_why_cannot_play', probe)
    yield
