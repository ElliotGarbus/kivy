"""One Kivy process for D4: report the GL backend and renderer, screenshot
an example, or measure frame rate.

    probe.py info  <out.json>
    probe.py shot  <out.json> <example.py> <out.png> [delay]
    probe.py fps   <out.json> <scene> [seconds]

KIVY_GL_BACKEND must be set by the caller. Writes one JSON object to
out.json; a process that dies before writing it is a failure.
"""
import json
import os
import runpy
import sys
import time

T0 = time.perf_counter()
mode, out_json = sys.argv[1], sys.argv[2]
os.environ.setdefault('KIVY_NO_ARGS', '1')
os.environ.setdefault('KIVY_METRICS_DENSITY', '1')
os.environ.setdefault('KIVY_DPI', '96')

from kivy.config import Config  # noqa: E402

Config.set('graphics', 'width', '800')
Config.set('graphics', 'height', '600')
Config.set('graphics', 'resizable', '0')
Config.set('graphics', 'vsync', '0' if mode == 'fps' else '1')
Config.set('graphics', 'maxfps', '0' if mode == 'fps' else '60')
Config.set('input', 'mouse', 'mouse,disable_multitouch')

from kivy.clock import Clock  # noqa: E402
from kivy.core.window import Window  # noqa: E402

result = {'mode': mode, 'backend_requested': os.environ.get('KIVY_GL_BACKEND')}


def gl_info():
    from kivy.graphics import cgl
    from kivy.graphics.opengl import (
        glGetString, GL_VENDOR, GL_RENDERER, GL_VERSION,
        GL_SHADING_LANGUAGE_VERSION)

    def s(name):
        try:
            value = glGetString(name)
            return value.decode('utf-8', 'replace') if value else None
        except Exception as e:
            return 'error: {}'.format(e)

    result.update({
        'backend': cgl.cgl_get_initialized_backend_name(),
        'vendor': s(GL_VENDOR),
        'renderer': s(GL_RENDERER),
        'version': s(GL_VERSION),
        'glsl': s(GL_SHADING_LANGUAGE_VERSION),
    })


def finish(*_):
    if 'backend' not in result:
        gl_info()
    result['ok'] = True
    with open(out_json, 'w') as f:
        json.dump(result, f, indent=1)
    from kivy.app import App
    app = App.get_running_app()
    if app is not None:
        app.stop()
    else:
        from kivy.base import stopTouchApp
        stopTouchApp()


def first_frame(*_):
    result['first_frame_s'] = round(time.perf_counter() - T0, 3)
    Window.unbind(on_flip=first_frame)
    gl_info()


Window.bind(on_flip=first_frame)

if mode == 'info':
    from kivy.base import runTouchApp
    from kivy.uix.label import Label
    Clock.schedule_once(finish, 1)
    runTouchApp(Label(text='D4 probe'))

elif mode == 'shot':
    example, png = os.path.abspath(sys.argv[3]), os.path.abspath(sys.argv[4])
    delay = float(sys.argv[5]) if len(sys.argv) > 5 else 3

    def shoot(*_):
        result['screenshot'] = Window.screenshot(name=png)
        finish()

    Clock.schedule_once(shoot, delay)
    os.chdir(os.path.dirname(example))
    sys.path.insert(0, os.path.dirname(example))
    sys.argv = [example]
    runpy.run_path(example, run_name='__main__')

elif mode == 'fps':
    scene = sys.argv[3]
    seconds = float(sys.argv[4]) if len(sys.argv) > 4 else 10
    from random import random
    from kivy.base import runTouchApp
    from kivy.graphics import Color, Rectangle, Rotate, PushMatrix, PopMatrix
    from kivy.uix.widget import Widget

    root = Widget()
    rotations = []
    if scene == 'rects':
        with root.canvas:
            for _ in range(5000):
                Color(random(), random(), random(), 0.5)
                PushMatrix()
                rotations.append(Rotate(angle=0, origin=(400, 300)))
                Rectangle(pos=(random() * 800, random() * 600), size=(20, 20))
                PopMatrix()
    elif scene == 'effect':
        from kivy.uix.effectwidget import EffectWidget, HorizontalBlurEffect, \
            VerticalBlurEffect
        from kivy.uix.label import Label
        root = EffectWidget(effects=[HorizontalBlurEffect(size=4),
                                     VerticalBlurEffect(size=4)])
        labels = Widget()
        for i in range(60):
            labels.add_widget(Label(text='Kivy D4 %d' % i, font_size=30,
                                    pos=(random() * 700, random() * 550)))
        root.add_widget(labels)
        with labels.canvas.before:
            rotations.append(Rotate(angle=0, origin=(400, 300)))

    frames = []

    def count(*_):
        frames.append(time.perf_counter())
        for r in rotations:
            r.angle += 0.5

    def start(*_):
        Window.bind(on_flip=count)
        Clock.schedule_once(stop, seconds)

    def stop(*_):
        Window.unbind(on_flip=count)
        if len(frames) > 1:
            result['fps'] = round((len(frames) - 1) / (frames[-1] - frames[0]),
                                  1)
        result['frames'] = len(frames)
        finish()

    Clock.schedule_interval(lambda dt: Window.canvas.ask_update(), 0)
    Clock.schedule_once(start, 2)
    runTouchApp(root)
