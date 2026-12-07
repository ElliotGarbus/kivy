"""Repeat one fps scene per backend, for A/B builds.

Usage: fps_ab.py <python.exe> <kivy checkout> <scene> <runs> <backend>...
"""
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))

python, checkout, scene, runs = sys.argv[1:5]
for backend in sys.argv[5:]:
    env = dict(os.environ, KIVY_GL_BACKEND=backend, KIVY_NO_ARGS="1",
               PYTHONPATH=checkout)
    results = []
    for _ in range(int(runs)):
        out = os.path.join(tempfile.gettempdir(), "fps_ab.json")
        subprocess.run([python, os.path.join(HERE, "probe.py"), "fps", out,
                        scene, "10"], env=env, capture_output=True,
                       timeout=90)
        with open(out) as fh:
            results.append(json.load(fh)["fps"])
    print(backend, scene, results, flush=True)
