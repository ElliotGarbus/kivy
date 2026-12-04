"""W6 on the desktop: the stream cases of W5's Android check
(android-check/src/w5_streams.py) in a Kivy app on this machine.

Start spikes/SP4/stream_server.py first (port 8765), then, with PYTHONPATH
set to the Kivy checkout under test:

    python w6_streams.py --provider mediafoundation --out PATH

``--provider`` opens every URL with that provider's class directly (for a
provider that doesn't declare the schemes yet); ``loader`` goes through
``SoundLoader.load()``, as an app would.
"""
import argparse
import asyncio
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "android-check" / "src"))

PROVIDERS = {
    "mediafoundation": ("kivy.core.audio_output.audio_mediafoundation",
                        "SoundMediaFoundation"),
    "gstplayer": ("kivy.core.audio_output.audio_gstplayer",
                  "SoundGstplayer"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default="loader",
                    choices=["loader"] + sorted(PROVIDERS))
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    ap.add_argument("--radio", help="tools/radio_server.py base URL, "
                    "e.g. http://127.0.0.1:8766")
    ap.add_argument("--internet", help="a real internet radio URL")
    ap.add_argument("--rtsp", help="tools/rtsp_server.py host, "
                    "e.g. 127.0.0.1")
    ap.add_argument("--only", nargs="+", help="case names to run")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.environ.setdefault("KIVY_NO_ARGS", "1")

    import importlib

    import w5_streams
    from kivy.app import App
    from kivy.uix.label import Label

    if args.provider != "loader":
        module, name = PROVIDERS[args.provider]
        w5_streams.FACTORY = getattr(importlib.import_module(module), name)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)

    class W6App(App):
        def build(self):
            return Label(text="W6 streams: " + args.provider)

        def on_start(self):
            async def go():
                try:
                    await w5_streams.run(args.base, args.out, args.radio,
                                         args.internet, args.only,
                                         args.rtsp)
                finally:
                    self.stop()
            asyncio.get_event_loop().create_task(go())

    asyncio.run(W6App().async_run(async_lib="asyncio"))


if __name__ == "__main__":
    main()
