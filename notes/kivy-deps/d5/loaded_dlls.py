"""Render shader-heavy content with Kivy, then report which GL DLLs loaded.

Usage: loaded_dlls.py <out.json>   (KIVY_GL_BACKEND must be set)

Shows an EffectWidget (several shader compiles) for 3 s, then writes the
renderer and the paths of the loaded libEGL, libGLESv2 and d3dcompiler
modules to <out.json>.
"""
import ctypes
import json
import os
import sys
from ctypes import wintypes

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.uix.effectwidget import (  # noqa: E402
    EffectWidget, HorizontalBlurEffect, VerticalBlurEffect)
from kivy.uix.label import Label  # noqa: E402

OUT = sys.argv[1]
WATCH = ("libegl", "libglesv2", "d3dcompiler")


def loaded_modules():
    psapi = ctypes.WinDLL("psapi")
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.EnumProcessModules.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD)]
    psapi.GetModuleFileNameExW.argtypes = [
        wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    process = kernel32.GetCurrentProcess()
    modules = (wintypes.HMODULE * 1024)()
    needed = wintypes.DWORD()
    psapi.EnumProcessModules(process, modules, ctypes.sizeof(modules),
                             ctypes.byref(needed))
    paths = []
    for handle in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        name = ctypes.create_unicode_buffer(1024)
        psapi.GetModuleFileNameExW(process, handle, name, 1024)
        if any(w in name.value.lower() for w in WATCH):
            paths.append(name.value)
    return sorted(paths)


class Probe(App):
    def build(self):
        root = EffectWidget(effects=[HorizontalBlurEffect(size=4),
                                     VerticalBlurEffect(size=4)])
        root.add_widget(Label(text="d3dcompiler check", font_size=40))
        Clock.schedule_once(self.report, 3)
        return root

    def report(self, *_):
        from kivy.graphics.opengl import (
            GL_RENDERER, GL_VERSION, glGetString)
        data = {
            "renderer": glGetString(GL_RENDERER).decode(),
            "version": glGetString(GL_VERSION).decode(),
            "modules": loaded_modules(),
        }
        with open(OUT, "w") as fh:
            json.dump(data, fh, indent=1)
        self.stop()


Probe().run()
