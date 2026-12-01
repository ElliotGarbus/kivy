"""SDL3 and SDL3_mixer versions and the mixer's decoders, in the order the
mixer tries them (W1). Uses the libraries Kivy's sdl3 provider loaded.

    python sdl3_decoders.py [--out PATH]

From a check app: ``from sdl3_decoders import decoders; decoders()``.
"""
import argparse
import ctypes
import json
import os
import sys
from pathlib import Path


def _lib(names):
    for name in names:
        try:
            return ctypes.CDLL(name)
        except OSError:
            continue
    raise OSError("none of {} could be loaded".format(names))


def _version(v):
    return "{}.{}.{}".format(v // 1000000, v // 1000 % 1000, v % 1000)


def decoders():
    from kivy.utils import platform
    from kivy.core.audio_output.audio_sdl3 import SoundSDL3
    SoundSDL3.extensions()  # initializes the mixer, as the provider does
    if platform == "win":
        mixer, sdl = _lib(["SDL3_mixer.dll"]), _lib(["SDL3.dll"])
    elif platform == "macosx":
        mixer = _lib(["libSDL3_mixer.0.dylib", "SDL3_mixer"])
        sdl = _lib(["libSDL3.0.dylib", "SDL3"])
    else:
        mixer = _lib(["libSDL3_mixer.so.0", "libSDL3_mixer.so"])
        sdl = _lib(["libSDL3.so.0", "libSDL3.so"])
    mixer.MIX_GetAudioDecoder.restype = ctypes.c_char_p
    names = [mixer.MIX_GetAudioDecoder(i).decode()
             for i in range(mixer.MIX_GetNumAudioDecoders())]
    return {"platform": platform, "sdl": _version(sdl.SDL_GetVersion()),
            "sdl_mixer": _version(mixer.MIX_Version()), "decoders": names}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    os.environ.setdefault("KIVY_NO_ARGS", "1")
    result = decoders()
    print("SDL3DECODERS " + json.dumps(result), flush=True)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    sys.exit(main())
