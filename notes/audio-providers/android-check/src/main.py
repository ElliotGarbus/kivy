"""Device check for the audio providers on Android (W1, W-SP1, SP7).

Records the SDL3 decoders (``sdl3_decoders.decoders()``), then runs
``format_probe.run_probe()`` and ``wsp1_badfiles.run()`` on the bundled
fixtures (run_check.sh copies the three scripts and ``fixtures/`` here
before the build). They log ``APROBE`` and ``WSP1`` lines and write JSON files to the
app's data directory; this logs ``ACHECK DONE <dir>`` (or ``ACHECK FAIL``)
at the end, and run_check.sh pulls the files with ``run-as``.

With ``mode.txt`` containing ``sp7`` (run_sp7.sh writes it), it runs the
SP7 Media3 spike instead and writes ``sp7.json``. With ``s2`` (run_s2.sh),
it runs ``s2/test_audio_behavior.py`` with pytest inside the running app
and writes ``behavior.xml`` and ``behavior.log``. With ``w4b`` (run_w4b.sh),
it runs ``w4b.run()`` and writes ``w4b.json``. With ``w5`` (run_w5.sh),
it runs ``w5_streams.run()`` against the SP4 stream server and writes
``w5.json``. With ``sp8`` (run_sp8.sh), it runs ``sp8.run()`` with the
options in the launch intent's ``sp8`` extra and writes ``sp8-<opts>.json``.
"""

import asyncio
import contextlib
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
MODE_FILE = HERE / "mode.txt"
MODE = MODE_FILE.read_text().strip() if MODE_FILE.exists() else "w1"
LABEL_FILE = HERE / "label.txt"
LABEL = LABEL_FILE.read_text().strip() if LABEL_FILE.exists() else "w1"

SP8_OPTS = []
SP8_BLOCK_HINT = None
if MODE == "sp8":
    import ctypes

    from jnius import autoclass
    intent = autoclass("org.kivy.android.PythonActivity").mActivity.getIntent()
    SP8_OPTS = (intent.getStringExtra("sp8") or "count bg").split()
    # SDL reads the hint once, when its video subsystem starts (the window).
    sdl = ctypes.CDLL("libSDL3.so")
    sdl.SDL_SetHint.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
    sdl.SDL_GetHint.argtypes = [ctypes.c_char_p]
    sdl.SDL_GetHint.restype = ctypes.c_char_p
    if "block0" in SP8_OPTS:
        sdl.SDL_SetHint(b"SDL_ANDROID_BLOCK_ON_PAUSE", b"0")
    SP8_BLOCK_HINT = sdl.SDL_GetHint(b"SDL_ANDROID_BLOCK_ON_PAUSE")
    SP8_BLOCK_HINT = SP8_BLOCK_HINT.decode() if SP8_BLOCK_HINT else None

from kivy.app import App  # noqa: E402
from kivy.uix.label import Label  # noqa: E402

if MODE == "sp7":
    import sp7
    sp7.run_context(FIXTURES, "import")


def log(*parts):
    # One string: Android's stdout redirect logs each write() as its own
    # logcat line, and print() writes every argument separately.
    print(" ".join(["ACHECK"] + [str(part) for part in parts]), flush=True)


class AudioCheckApp(App):
    def build(self):
        self.status = Label(text="audio check running")
        if MODE == "sp7":
            sp7.run_context(FIXTURES, "build")
        return self.status

    def on_start(self):
        if MODE == "sp7":
            sp7.run_context(FIXTURES, "on_start")
            asyncio.get_event_loop().create_task(self.check_sp7())
            return
        if MODE == "s2":
            asyncio.get_event_loop().create_task(self.check_s2())
            return
        if MODE == "w4b":
            asyncio.get_event_loop().create_task(self.check_w4b())
            return
        if MODE == "w5":
            asyncio.get_event_loop().create_task(self.check_w5())
            return
        if MODE == "sp8":
            asyncio.get_event_loop().create_task(self.check_sp8())
            return
        if MODE == "pos":
            asyncio.get_event_loop().create_task(self.check_pos())
            return
        asyncio.get_event_loop().create_task(self.check())

    def on_pause(self):
        if MODE == "sp8":
            import sp8
            sp8.lifecycle("on_pause")
        return True

    def on_resume(self):
        if MODE == "sp8":
            import sp8
            sp8.lifecycle("on_resume")

    async def check_sp8(self):
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            import sp8
            log("SP8 opts", " ".join(SP8_OPTS), "block hint", SP8_BLOCK_HINT)
            name = await sp8.run(FIXTURES, out, SP8_OPTS, SP8_BLOCK_HINT)
            log("DONE", out, name)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check_pos(self):
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            import posprobe
            await posprobe.run(HERE / "s2" / "audio_fixtures", out, log)
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check_w5(self):
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            import w5_streams
            await w5_streams.run("http://127.0.0.1:8765", out / "w5.json")
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check_s2(self):
        # The tests tick the app's Clock themselves (s2/conftest.py), so
        # blocking the event loop while pytest runs is fine.
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            import pytest
            s2 = HERE / "s2"
            # run_s2.sh's K: a pytest -k expression.
            select = s2 / "k.txt"
            extra = (["-k", select.read_text().strip()]
                     if select.exists() else [])
            with open(out / "behavior.log", "w") as f, \
                    contextlib.redirect_stdout(f):
                code = pytest.main([
                    str(s2 / "test_audio_behavior.py"), "-rs", "-q",
                    "-p", "no:cacheprovider", "--capture=sys",
                    "--rootdir", str(s2),
                    "--junitxml", str(out / "behavior.xml")] + extra)
            log("S2 exit", int(code))
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check_w4b(self):
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            import w4b
            phases = HERE / "w4b_phases.txt"
            phases = (phases.read_text().split() if phases.exists()
                      else w4b.PHASES)
            w4b.run(FIXTURES, out / "w4b.json", phases)
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check_sp7(self):
        out = Path(self.user_data_dir)
        try:
            await asyncio.sleep(0.5)
            sp7.run_context(FIXTURES, "task")
            sp7.run_timing(FIXTURES)
            sp7.run_repeat(FIXTURES, "task-spin", spin=True)
            sp7.run_play(FIXTURES)
            sp7.run_many(FIXTURES)
            await asyncio.sleep(3)
            sp7.run_repeat(FIXTURES, "task-late")
            sp7.run_mediaplayer(FIXTURES)
            sp7.write(out / "sp7.json")
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"

    async def check(self):
        out = Path(self.user_data_dir)
        try:
            import json
            from format_probe import run_probe
            from sdl3_decoders import decoders
            from wsp1_badfiles import run as run_wsp1
            (out / "sdl3_decoders.json").write_text(
                json.dumps(decoders(), indent=2) + "\n")
            await run_probe(FIXTURES, out / "probe.json", label=LABEL)
            await run_wsp1(FIXTURES, out / "wsp1.json", timing_too=True,
                           label="android")
            log("DONE", out)
            self.status.text = "done"
        except Exception:
            log("FAIL", traceback.format_exc().replace("\n", " | "))
            self.status.text = "failed"


if __name__ == "__main__":
    asyncio.run(AudioCheckApp().async_run(async_lib="asyncio"))
