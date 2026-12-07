"""Run D4's probes for one environment and every GL backend.

    run.py <label> <python.exe> <kivy checkout> <out dir>
           [--backends a,b] [VAR=value ...]

Extra VAR=value pairs go into the probes' environment (e.g.
GALLIUM_DRIVER=llvmpipe). Writes <out dir>/<label>/<backend>/... and
<out dir>/<label>/summary.json.
"""
import glob
import json
import os
import statistics
import subprocess
import sys

BACKENDS = ('glew', 'sdl3', 'angle_sdl3')
EXAMPLES = (
    ('canvas/fbo_canvas.py', 3),
    ('canvas/stencil_canvas.py', 3),
    ('canvas/multitexture.py', 3),
    ('canvas/mesh.py', 3),
    ('canvas/lines_extended.py', 3),
    ('canvas/rounded_rectangle.py', 3),
    ('canvas/antialiasing.py', 3),
    ('canvas/repeat_texture.py', 3),
    ('shader/shadertree.py', 3),
    ('widgets/effectwidget.py', 3),
    ('widgets/label_with_markup.py', 3),
    ('widgets/textinput.py', 3),
    ('widgets/image_mipmap.py', 3),
    ('widgets/videoplayer.py', 6),
)
FPS_SCENES = ('rects', 'effect')
HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, 'probe.py')


def run(python, env, args, log, timeout=60):
    try:
        with open(log, 'w', encoding='utf-8', errors='replace') as f:
            p = subprocess.run([python, PROBE] + args, env=env, stdout=f,
                               stderr=subprocess.STDOUT, timeout=timeout)
        code = p.returncode
    except subprocess.TimeoutExpired:
        code = 'timeout'
    out = args[1]
    if os.path.exists(out):
        with open(out) as f:
            data = json.load(f)
    else:
        data = {'ok': False}
    data['exit'] = code
    if not data.get('ok'):
        with open(log, encoding='utf-8', errors='replace') as f:
            lines = [ln.rstrip() for ln in f if ln.strip()]
        data['log_tail'] = lines[-8:]
    return data


def main():
    label, python = sys.argv[1:3]
    # Absolute: the shot probe changes into the example's directory.
    checkout, out_dir = map(os.path.abspath, sys.argv[3:5])
    rest = sys.argv[5:]
    backends = BACKENDS
    if '--backends' in rest:
        i = rest.index('--backends')
        backends = tuple(rest[i + 1].split(','))
        del rest[i:i + 2]
    extra = dict(kv.split('=', 1) for kv in rest)
    examples_dir = os.path.join(checkout, 'examples')
    summary = {'label': label, 'python': python, 'extra_env': extra,
               'backends': {}}
    for backend in backends:
        d = os.path.join(out_dir, label, backend)
        os.makedirs(d, exist_ok=True)
        env = dict(os.environ, KIVY_GL_BACKEND=backend, KIVY_NO_ARGS='1',
                   **extra)
        env.pop('KIVY_NO_CONSOLELOG', None)
        # An unbuilt checkout (CI installs a wheel) only supplies examples.
        if glob.glob(os.path.join(checkout, 'kivy', '_event*.pyd')):
            env['PYTHONPATH'] = checkout
        b = summary['backends'][backend] = {}

        infos = [run(python, env, ['info', os.path.join(d, 'info%d.json' % i)],
                     os.path.join(d, 'info%d.log' % i)) for i in range(3)]
        b['info'] = infos[0]
        starts = [i['first_frame_s'] for i in infos if 'first_frame_s' in i]
        b['first_frame_median_s'] = statistics.median(starts) if starts else None
        print(label, backend, 'starts:', infos[0].get('ok'),
              infos[0].get('renderer'), flush=True)
        if not infos[0].get('ok'):
            continue

        b['shots'] = {}
        for rel, delay in EXAMPLES:
            name = rel.replace('/', '_')[:-3]
            data = run(python, env,
                       ['shot', os.path.join(d, name + '.json'),
                        os.path.join(examples_dir, rel),
                        os.path.join(d, name + '.png'), str(delay)],
                       os.path.join(d, name + '.log'), timeout=60)
            b['shots'][rel] = {k: data.get(k) for k in
                               ('ok', 'exit', 'screenshot', 'log_tail')}
            print(' ', rel, data.get('ok'), flush=True)

        b['fps'] = {}
        for scene in FPS_SCENES:
            data = run(python, env,
                       ['fps', os.path.join(d, 'fps_%s.json' % scene), scene,
                        '10'],
                       os.path.join(d, 'fps_%s.log' % scene), timeout=90)
            b['fps'][scene] = data.get('fps')
            print(' fps', scene, data.get('fps'), flush=True)

    with open(os.path.join(out_dir, label, 'summary.json'), 'w') as f:
        json.dump(summary, f, indent=1)


if __name__ == '__main__':
    main()
