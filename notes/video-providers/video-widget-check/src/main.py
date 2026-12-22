"""Check of the Video and VideoPlayer widget fixes, on a real provider.

Prints one ``VCHECK`` line per result and exits by itself after about 40 s:

- ``VCHECK CASE_OK <name> <detail>`` / ``VCHECK CASE_FAIL <name> <detail>``
- ``VCHECK DONE pass=<n> fail=<n>``

On a desktop, run it with the Kivy to test:  python main.py
On macOS and iOS it also plays a sound through the avplayer provider while
a video plays (kivy/kivy PRs 9574 and 9577).
On Android, run_android.sh picks the Python video modules to use, from
src/overlay/old or src/overlay/new, with a system property.
"""

import importlib.abc
import importlib.util
import logging
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
OVERLAY = None


class OverlayFinder(importlib.abc.MetaPathFinder):
    '''Loads the modules in OVERLAY instead of the installed ones.'''

    def find_spec(self, name, path, target=None):
        base = os.path.join(OVERLAY, *name.split('.'))
        if os.path.isfile(base + '.py'):
            return importlib.util.spec_from_file_location(name, base + '.py')
        init = os.path.join(base, '__init__.py')
        if os.path.isfile(init):
            # Submodules that aren't in the overlay still come from Kivy.
            import kivy
            installed = os.path.join(
                os.path.dirname(kivy.__file__), *name.split('.')[1:])
            return importlib.util.spec_from_file_location(
                name, init, submodule_search_locations=[installed])


if os.path.isdir(os.path.join(HERE, 'overlay')):
    which = subprocess.run(
        ['/system/bin/getprop', 'debug.videocheck'],
        capture_output=True, text=True).stdout.strip() or 'new'
    OVERLAY = os.path.join(HERE, 'overlay', which)
    sys.meta_path.insert(0, OverlayFinder())
    if subprocess.run(['/system/bin/getprop', 'debug.videocheck.url'],
                      capture_output=True, text=True).stdout.strip():
        import stream_check  # noqa: F401  (runs its app)
        sys.exit()

from kivy.app import App
from kivy.clock import Clock
from kivy.core.video import Video as CoreVideo
from kivy.logger import Logger
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.video import Video
from kivy.uix.videoplayer import VideoPlayer
import kivy


def clip(name):
    path = os.path.join(HERE, 'clips', name)
    if os.path.exists(path):
        return path
    return os.path.join(kivy.kivy_examples_dir, 'widgets', name)


CITY = clip('cityCC0.mp4')
CLIP60 = clip('clip60.mp4')


def log(*parts):
    print(' '.join(['VCHECK'] + [str(part) for part in parts]), flush=True)


class ImageMessages(logging.Handler):
    '''Collects what the Image code logs about the videos.'''

    def __init__(self):
        super().__init__(logging.WARNING)
        self.found = []

    def emit(self, record):
        text = record.getMessage()
        if text.startswith('Image') and (
                'mp4' in text or 'Not found' in text):
            self.found.append(text)


class Failed(Exception):
    pass


def until(predicate, timeout=15):
    end = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() > end:
            raise Failed('timed out')
        yield 0.02


def near(value, target, tolerance=1.):
    return -.2 <= value - target <= tolerance


# Each case yields the seconds to sleep and returns (ok, detail).


def case_4535_no_image_warning(app):
    handler = ImageMessages()
    Logger.addHandler(handler)
    app.video(state='play')
    yield .5
    Logger.removeHandler(handler)
    return not handler.found, handler.found


def case_3055_loaded_last(app):
    video = app.video(state='play')
    seen = []
    video.bind(loaded=lambda v, loaded: loaded and seen.append(
        (round(v.duration, 2), round(v.position, 2), v.texture is not None)))
    yield from until(lambda: seen)
    return abs(seen[0][0] - 7.6) < .3 and seen[0][2], \
        '(duration, position, texture) = {}'.format(seen[0])


def case_3055_many_loads(app, count=25):
    # A provider can show its first frame before it knows the duration, in
    # some loads only.
    durations = []
    for _ in range(count):
        video = app.video(state='play')
        video.bind(loaded=lambda v, loaded: loaded and durations.append(
            round(v.duration, 2)))
        wanted = len(durations) + 1
        yield from until(lambda: len(durations) == wanted)
        app.clear()
    wrong = [d for d in durations if abs(d - 7.6) > .3]
    return not wrong, '{} of {} loads without the duration {}'.format(
        len(wrong), count, wrong[:3])


def resume(widget, core):
    yield from until(lambda: core().position > 1.)
    widget.state = 'pause'
    yield .5
    paused = core().position
    widget.state = 'play'
    yield .7
    after = core().position
    return near(after, paused), 'paused at {:.2f}, then {:.2f}'.format(
        paused, after)


def case_8885_resume_video(app):
    video = app.video(state='play', eos='loop')
    yield from until(lambda: video.loaded)
    return (yield from resume(video, lambda: video._video))


def case_8885_resume_player(app):
    player = app.player(state='play', options={'eos': 'loop'})
    yield from until(lambda: player._video and player._video.loaded)
    return (yield from resume(player, lambda: player._video._video))


def case_5648_position_playing(app):
    video = app.video(state='play')
    yield from until(lambda: video.position > .2)
    video.position = 4
    yield .7
    return near(video.position, 4), 'set 4, then {:.2f}'.format(
        video.position)


def case_5648_position_paused(app):
    video = app.video(state='play')
    yield from until(lambda: video.position > .5)
    video.state = 'pause'
    yield .4
    video.position = 5
    yield .7
    core = video._video.position
    return near(core, 5, .3) and near(video.position, 5, .3), \
        'set 5, core {:.2f}, widget {:.2f}'.format(core, video.position)


def case_5648_position_player(app):
    player = app.player(state='play')
    yield from until(lambda: player.position > .2)
    player.position = 4
    yield .7
    return near(player.position, 4), 'set 4, then {:.2f}'.format(
        player.position)


def case_loop(app):
    video = app.video(state='play', eos='loop')
    yield from until(lambda: video.loaded)
    ends = []
    video._video.bind(on_eos=lambda *args: ends.append(1))
    video.seek((video.duration - .5) / video.duration)
    yield from until(lambda: ends)
    yield 1.5
    return len(ends) == 1 and .5 < video.position < 2.5, \
        'eos {} times, position {:.2f} 1.5 s later'.format(
            len(ends), video.position)


def case_replay_after_end(app):
    video = app.video(state='play')
    yield from until(lambda: video.loaded)
    video.seek((video.duration - .5) / video.duration)
    yield from until(lambda: video.eos)
    yield .3
    video.state = 'play'
    yield 1.5
    return video.state == 'play' and .3 < video.position < 2.5, \
        'state {}, position {:.2f}'.format(video.state, video.position)


def frame_rate(app, **options):
    video = app.video(CLIP60, state='play', options=options)
    yield from until(lambda: video.position > .5)
    frames, ticks = [], []
    video._video.bind(on_frame=lambda *args: frames.append(1))
    event = Clock.schedule_interval(lambda dt: ticks.append(1), 0)
    start = time.monotonic()
    yield 3.
    elapsed = time.monotonic() - start
    event.cancel()
    return len(frames) / elapsed, len(ticks) / elapsed


def case_9131_60_fps(app):
    video, clock = yield from frame_rate(app)
    return video > .9 * min(60, clock), \
        'video {:.1f}, app {:.1f} frames/s'.format(video, clock)


def case_9131_fps_option(app):
    if CoreVideo.__name__ == 'VideoGstplayer':
        return True, 'not supported by this provider'
    video, clock = yield from frame_rate(app, fps=10)
    return 5 < video < 13, 'fps=10: video {:.1f}, app {:.1f} frames/s'.format(
        video, clock)


def case_avplayer_sound_with_video(app):
    from kivy.core.audio_output import SoundLoader
    provider = next(cls for cls in SoundLoader._classes
                    if cls._provider_name == 'avplayer')
    video = app.video(state='play', eos='loop')
    video.volume = .1
    yield from until(lambda: video.position > .3)
    errors = []
    video.bind(on_error=lambda v, error: errors.append(('video', error)))
    sound = provider(source=clip('tone.mp3'))
    sound.bind(on_error=lambda s, error: errors.append(('sound', error)))
    sound.volume = .1
    sound.loop = True
    moved = []

    def advances(seconds=.8):
        start = video.position
        yield seconds
        moved.append(round(video.position - start, 2))

    sound.play()
    yield from advances()
    playing = sound.state
    sound.pause()
    yield from advances()
    paused = sound.state
    sound.resume()
    video.state = 'pause'
    yield .5
    resumed = sound.state
    video.state = 'play'
    sound.stop()
    sound.unload()
    yield .3
    yield from advances()
    states = (playing, paused, resumed)
    return (not errors and states == ('play', 'pause', 'play')
            and all(.4 < m < 1.3 for m in moved)), \
        'sound states {}, video moved {} in 0.8 s each, errors {}'.format(
            states, moved, errors)


if sys.platform not in ('darwin', 'ios'):
    del case_avplayer_sound_with_video

CASES = [(name[5:], case) for name, case in list(globals().items())
         if name.startswith('case_')]


class CheckApp(App):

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

    def steps(self):
        log('INFO', CoreVideo.__name__, OVERLAY or kivy.__file__)
        failures = 0
        for name, case in CASES:
            try:
                ok, detail = yield from case(self)
            except Exception as e:
                ok, detail = False, '{}: {}'.format(type(e).__name__, e)
            log('CASE_OK' if ok else 'CASE_FAIL', name, detail)
            failures += not ok
            self.clear()
            yield .3
        log('DONE', 'pass={}'.format(len(CASES) - failures),
            'fail={}'.format(failures))

    def video(self, source=CITY, **kwargs):
        video = Video(source=source, volume=0, **kwargs)
        self.root.add_widget(video)
        return video

    def player(self, **kwargs):
        player = VideoPlayer(source=CITY, volume=0, **kwargs)
        self.root.add_widget(player)
        return player

    def clear(self):
        for widget in self.root.children[:]:
            core = widget._video if isinstance(widget, VideoPlayer) else widget
            if core:
                core.unload()
        self.root.clear_widgets()


CheckApp().run()
