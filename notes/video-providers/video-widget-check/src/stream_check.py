"""Check of the Video widget with live and on-demand streams.

    python stream_check.py http://HOST:PORT      (stream_server.py)

On Android, main.py starts it when the property debug.videocheck.url is set.

Prints ``SCHECK`` lines: what each stream did, then OK or FAIL. A live stream
must load, play, resume after a pause, ignore or follow a seek without an
error, and play again after a stop.
"""

import subprocess
import sys
import time

from kivy.app import App
from kivy.clock import Clock
from kivy.core.video import Video as CoreVideo
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.video import Video
from kivy.uix.videoplayer import VideoPlayer
import kivy

if hasattr(sys, 'getandroidapilevel'):
    BASE = subprocess.run(['/system/bin/getprop', 'debug.videocheck.url'],
                          capture_output=True, text=True).stdout.strip()
else:
    BASE = sys.argv[1]


def log(*parts):
    print(' '.join(['SCHECK'] + [str(part) for part in parts]), flush=True)


class Failed(Exception):
    pass


class StreamCheck(App):

    def build(self):
        self.root = BoxLayout()
        return self.root

    def on_start(self):
        self.run = self.steps()
        Clock.schedule_once(self.step, 1)

    def step(self, dt):
        try:
            delay = next(self.run)
        except StopIteration:
            self.stop()
            return
        Clock.schedule_once(self.step, delay)

    def until(self, predicate, what, timeout=12):
        end = time.monotonic() + timeout
        while not predicate():
            if self.errors:
                raise Failed('{}: {}'.format(what, self.errors[0]))
            if time.monotonic() > end:
                raise Failed(what + ': timed out')
            yield .02

    def plays(self, core, what, wait=8):
        '''Frames keep coming: 30 of them, within wait seconds.'''
        frames = []

        def on_frame(*args):
            frames.append(1)

        core.bind(on_frame=on_frame)
        start = time.monotonic()
        yield from self.until(
            lambda: len(frames) >= 30, what, wait)
        core.unbind(on_frame=on_frame)
        return '{} {:.1f}s'.format(what, time.monotonic() - start)

    def widget(self, cls, url):
        self.errors = []
        widget = cls(source=url, state='play', volume=0)
        widget.bind(on_error=lambda w, e: self.errors.append(e)) \
            if widget.is_event_type('on_error') else None
        self.root.add_widget(widget)
        return widget

    def stream(self, url, live):
        out = []
        start = time.monotonic()
        video = self.widget(Video, url)
        yield from self.until(lambda: video.loaded, 'load')
        out.append('load {:.1f}s (duration {:.1f}, position {:.1f}, '
                   'texture {})'.format(
                       time.monotonic() - start, video.duration,
                       video.position, video.texture is not None))
        core = video._video
        out.append((yield from self.plays(core, 'play')))
        before = video.position
        video.state = 'pause'
        yield 1
        video.state = 'play'
        out.append((yield from self.plays(core, 'resume')))
        out.append('position {:.1f} -> {:.1f}'.format(before, video.position))
        video.position = 3
        yield .3
        out.append((yield from self.plays(core, 'set position 3')))
        out.append('at {:.1f}'.format(video.position))
        video.seek(.5)
        yield .3
        out.append((yield from self.plays(core, 'seek .5')))
        out.append('at {:.1f}'.format(video.position))
        video.state = 'stop'
        yield .5
        video.state = 'play'
        out.append((yield from self.plays(core, 'play after stop')))
        if live and video.eos:
            raise Failed('eos on a live stream; ' + ', '.join(out))
        return ', '.join(out)

    def player(self, url, live):
        player = self.widget(VideoPlayer, url)
        yield from self.until(
            lambda: player._video and player._video.loaded, 'load')
        core = player._video._video
        out = [(yield from self.plays(core, 'play'))]
        player.state = 'pause'
        yield 1
        player.state = 'play'
        out.append((yield from self.plays(core, 'resume')))
        out.append('duration {:.1f}, position {:.1f}'.format(
            player.duration, player.position))
        return ', '.join(out)

    def steps(self):
        log('INFO', CoreVideo.__name__, kivy.__file__)
        failures = 0
        for name, case, path, live in (
                ('live_hls', self.stream, '/live/live.m3u8', True),
                ('live_hls_player', self.player, '/live/live.m3u8', True),
                ('vod_hls', self.stream, '/vod/vod.m3u8', False),
                ('live_ts', self.stream, '/live.ts', True)):
            try:
                log('OK', name, (yield from case(BASE + path, live)))
            except Exception as e:
                failures += 1
                log('FAIL', name, '{}: {}'.format(type(e).__name__, e))
            for widget in self.root.children[:]:
                core = widget._video if isinstance(widget, VideoPlayer) \
                    else widget
                if core:
                    core.unload()
            self.root.clear_widgets()
            yield .5
        log('DONE', 'fail={}'.format(failures))


StreamCheck().run()
