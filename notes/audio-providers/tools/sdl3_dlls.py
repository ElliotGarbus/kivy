"""SDL3 decoders plus the DLL files the process actually loaded (Windows,
W2 step 5).

    python sdl3_dlls.py [--add-dll-dir DIR] [--out PATH]

--add-dll-dir registers DIR with os.add_dll_directory only (not PATH)
before Kivy starts, to see whether SDL3_mixer finds optional DLLs there.
"""
import argparse
import json
import os
import sys

ap = argparse.ArgumentParser()
ap.add_argument('--add-dll-dir')
ap.add_argument('--out')
ap.add_argument('--strip-path', action='store_true',
                help="remove kivy_deps.sdl3's bin from PATH after import")
args = ap.parse_args()
if args.add_dll_dir:
    os.add_dll_directory(args.add_dll_dir)
if args.strip_path:
    import kivy_deps.sdl3
    os.environ['PATH'] = os.pathsep.join(
        p for p in os.environ['PATH'].split(os.pathsep)
        if p not in kivy_deps.sdl3.dep_bins)
os.environ.setdefault('KIVY_NO_ARGS', '1')

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import psutil
from sdl3_decoders import decoders

result = decoders()
names = ('sdl3', 'flac', 'mpg123', 'ogg', 'opus', 'vorbis', 'wavpack', 'gme',
         'xmp')
result['loaded'] = sorted({
    m.path for m in psutil.Process().memory_maps()
    if m.path.lower().endswith('.dll')
    and any(n in os.path.basename(m.path).lower() for n in names)})
print('W2DLLS ' + json.dumps(result), flush=True)
if args.out:
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, 'w') as f:
        json.dump(result, f, indent=2)
        f.write('\n')
