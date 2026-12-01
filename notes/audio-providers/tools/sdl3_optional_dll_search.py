"""Does SDL3_mixer find its optional decoder DLLs (opus, wavpack, xmp, gme)
when their folder is not on PATH? (Windows, W2 step 5.)

    python sdl3_optional_dll_search.py [DIR_FOR_os.add_dll_directory]

Removes every ``share\\sdl3`` folder from PATH after Kivy starts and before
the mixer initializes, then prints whether the optional formats are claimed.
"""
import os
import sys

os.environ['KIVY_NO_ARGS'] = '1'
import kivy  # noqa: F401  (adds the kivy_deps folders to PATH)
import kivy_deps.sdl3

extra = sys.argv[1] if len(sys.argv) > 1 else None
if extra:
    os.add_dll_directory(extra)
os.environ['PATH'] = os.pathsep.join(
    p for p in os.environ['PATH'].split(os.pathsep)
    if p not in kivy_deps.sdl3.dep_bins and 'share\\sdl3' not in p)
print('NOPATH on PATH:', any('share\\sdl3' in p
                             for p in os.environ['PATH'].split(os.pathsep)))
from kivy.core.audio_output.audio_sdl3 import SoundSDL3
ext = SoundSDL3.extensions()
print('NOPATH opus', 'opus' in ext, 'wv', 'wv' in ext, 'xm', 'xm' in ext,
      'spc', 'spc' in ext)
