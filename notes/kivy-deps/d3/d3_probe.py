"""D3 probe: start a Kivy window, then report the GL backend and every loaded
DLL that doesn't come from the Windows folder.

Usage: d3_probe.py <out.json>   (set KIVY_GL_BACKEND to pick a backend)
"""
import ctypes
import json
import os
import sys
from ctypes import wintypes

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.app import App  # noqa: E402
from kivy.clock import Clock  # noqa: E402
from kivy.graphics.cgl import cgl_get_initialized_backend_name  # noqa: E402
from kivy.uix.effectwidget import (  # noqa: E402
    EffectWidget, HorizontalBlurEffect, VerticalBlurEffect)
from kivy.uix.label import Label  # noqa: E402

OUT = os.environ.get("D3_OUT") or sys.argv[1]
WINDIR = os.environ.get("SystemRoot", r"C:\Windows").lower()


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
    modules = (wintypes.HMODULE * 2048)()
    needed = wintypes.DWORD()
    psapi.EnumProcessModules(process, modules, ctypes.sizeof(modules),
                             ctypes.byref(needed))
    paths = []
    for handle in modules[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
        name = ctypes.create_unicode_buffer(1024)
        psapi.GetModuleFileNameExW(process, handle, name, 1024)
        low = name.value.lower()
        if low.startswith(WINDIR) or low.endswith(".pyd"):
            continue
        paths.append(name.value)
    return sorted(paths)


class Probe(App):
    def build(self):
        root = EffectWidget(effects=[HorizontalBlurEffect(size=4),
                                     VerticalBlurEffect(size=4)])
        root.add_widget(Label(text="D3 probe", font_size=40))
        Clock.schedule_once(self.report, 2)
        return root

    def report(self, *_):
        from kivy.graphics.opengl import (
            GL_RENDERER, GL_VERSION, glGetString)
        gmh = ctypes.windll.kernel32.GetModuleHandleW
        gmh.restype = ctypes.c_void_p
        data = {
            "backend": cgl_get_initialized_backend_name(),
            "renderer": glGetString(GL_RENDERER).decode(),
            "version": glGetString(GL_VERSION).decode(),
            # what the Media Foundation code looks up by name
            "GetModuleHandleW(SDL3.dll)": bool(gmh("SDL3.dll")),
            "modules": loaded_modules(),
        }
        with open(OUT, "w") as fh:
            json.dump(data, fh, indent=1)
        self.stop()


Probe().run()
