"""W6 Windows routing: which provider SoundLoader gives each URL to, and
the warning when none does. Nothing is played; a socket that never
answers stands in for the server.

    python w6_routing.py
"""
import logging
import os
import socket

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.core.audio_output import SoundLoader  # noqa: E402
from kivy.logger import Logger  # noqa: E402

warnings = []


class Catch(logging.Handler):
    def emit(self, record):
        if record.levelno >= logging.WARNING:
            warnings.append(record.getMessage())


Logger.addHandler(Catch())
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(4)
base = "http://127.0.0.1:%d" % server.getsockname()[1]

print("providers:", SoundLoader.available_providers())
print("schemes:", {c._provider_name: c.schemes()
                   for c in SoundLoader._classes})
for url, kwargs in [
        (base + "/a.mp3", {}),
        (base + "/a.mp3", {"audio_output_provider": "gstplayer"}),
        ("rtsp://127.0.0.1:8554/a", {})]:
    del warnings[:]
    sound = SoundLoader.load(url, **kwargs)
    print("%s %s -> %s; warnings: %s" % (
        url, kwargs or "", sound and sound._provider_name, warnings))
    if sound:
        sound.unload()
