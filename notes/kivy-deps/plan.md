# Kivy 3.0 without `kivy_deps.*`: proposal plan

## Goal

A proposal to the other maintainers: Kivy 3.0 stops using the `kivy_deps.*`
packages and `kivy-sdk-packager` for its libraries. On Windows, as already on
Linux and macOS, the libraries are built from pinned upstream sources by a
script in the kivy repository and bundled inside Kivy's own wheels.

The case is simpler build, maintenance and delivery: one way to build and
ship Kivy's libraries on every platform, in the kivy repository. The proposal
must show that with data, plus the costs, risks and decisions it needs. The
spikes below provide that data. Implementation PRs start only once the
maintainers agree.

## What the proposal will say (outline)

1. **Today.** What `kivy_deps.*` are, where they're built, how Kivy uses them
   (facts below).
2. **Proposal.** `tools/build_windows_dependencies` builds SDL3 and its
   libraries into `KIVY_DEPS_ROOT` (D2); the Windows wheels bundle the DLLs
   with `delvewheel` (D3), as `auditwheel` and `delocate` do on Linux and
   macOS. GLEW and ANGLE: the decisions below (D4, D5).
3. **Simpler build, maintenance and delivery,** with D2-D5's numbers.
4. **Costs and risks:** CI time, wheel size, building from source on
   Windows, PyInstaller (D3).
5. **Decisions for the maintainers:** the Windows OpenGL default, and where
   Windows ANGLE comes from.
6. **PR sequence and timeline.**

## Facts so far (2026-12-06)

- Left on master, all Windows only: `kivy_deps.sdl3` and `sdl3_dev` (SDL3,
  SDL3_image, SDL3_mixer, SDL3_ttf and 10 codec DLLs), `kivy_deps.glew` and
  `glew_dev`, `kivy_deps.angle` (`libEGL`, `libGLESv2`, `d3dcompiler_47`).
  `kivy_deps.gstreamer` is already gone (official GStreamer wheels, #9550 and
  the video work).
- Built in `kivy-sdk-packager` and published to PyPI. Kivy uses them in
  `setup.py` (`kivy_deps.sdl3_dev` for headers and import libraries),
  `kivy/__init__.py` (imports every `kivy_deps.*` package to add its DLL
  folder), the PyInstaller hooks, `pyproject.toml`, the Windows packaging
  guide, and the PyInstaller test specs (`from kivy_deps import sdl3, glew`).
- Linux, macOS and iOS already build their libraries from pinned sources with
  `tools/build_{linux,macos,ios}_dependencies.sh` into `KIVY_DEPS_ROOT`; their
  wheels bundle them. ANGLE for macOS and iOS comes from `kivy/angle-builder`
  releases, which have no Windows builds. Windows CI already builds ThorVG
  from source the same way (`tools/build_thorvg.sh`).
- `kivy-sdk-packager` is also used to make the macOS `Kivy.dmg`
  (`.ci/osx_ci.sh`): out of scope for now.
- Every `kivy_deps` package is published per CPython version (`cp39` to
  `cp314`) although it only holds DLLs, and only for `win_amd64`. A new Python
  needs every package republished before Kivy can ship Windows wheels for it;
  there are no Windows-on-ARM wheels.
- Versions drift between platforms:

  | Library | Windows (`kivy_deps.sdl3` 0.1.0) | macOS/iOS scripts | Linux script |
  |---|---|---|---|
  | SDL3 | 3.4.2 | 3.4.20 | 3.4.0 |
  | SDL3_image | 3.4.0 | 3.4.0 | 3.2.6 |
  | SDL3_mixer | 3.2.0 | 3.2.4 | 3.2.4 |
  | SDL3_ttf | 3.2.2 | 3.2.2 | 3.2.2 |

  With SDL3_mixer 3.2.0, `sdl3` doesn't claim AIFF on Windows (Kivy needs
  3.2.2, `AIFF_MIN_MIXER_VERSION`).
- `kivy_deps.angle` 0.5.0 (required on master) is ANGLE 2.1.24600 (0.4.0 was
  2.1.21998); `kivy_deps.glew` is GLEW 2.2.0.
- GLEW is the default OpenGL backend on Windows (`cgl.pyx`), but only loads
  function pointers: SDL creates the desktop OpenGL context for both the
  `glew` and `sdl3` backends. `gl_redirect.h` includes `GL/glew.h` for
  constants on Windows and `setup.py` links `glew32`.
- Windows CI runs all tests with `KIVY_GL_BACKEND=angle_sdl3`: the runners
  have no GPU, and ANGLE runs on Direct3D 11's software renderer.
- Sizes: `libGLESv2` 6.6 MB, `libEGL` 0.4 MB, `d3dcompiler_47` 4.7 MB (also
  in `System32` on Windows 10+), `glew32` 0.4 MB, the SDL3 set about 7.4 MB.

## Spikes

Each spike answers questions the proposal needs, and writes its results to
`results/<spike>.md`. Machine: this Windows box unless noted.

D1 (the history of `kivy_deps` delays) and D6 (counting apps that import
`kivy_deps`) were dropped: the decision rests on simplifying build,
maintenance and delivery, not on past costs or downstream counts.

### D2: Building the Windows libraries in the kivy repository

- Questions: can SDL3, SDL3_image, SDL3_mixer (with its codecs) and SDL3_ttf
  be built on Windows from the same pinned versions as the other platforms;
  how long does it take in CI; does it match or beat `kivy_deps.sdl3`'s
  formats; does arm64 work?
- Method: a prototype `tools/build_windows_dependencies` (CMake, MSVC, SDL's
  vendored codecs) writing `KIVY_DEPS_ROOT/dist`; build time locally and in a
  GitHub Actions job; formats checked with the audio behavior tests and the
  image tests. Also measure the alternative of SDL's official prebuilt
  Visual C++ packages (no build at all): what they include, codecs above all.
  Stretch: an arm64 build (cross-compiled, and on GitHub's Windows ARM
  runner).
- Output: the script, times, sizes, a format comparison, a recommendation
  (build or prebuilt).
- **Done (2026-12-07), `results/D2.md`:** in-tree build works for x64 and
  arm64 (~6 / ~5 min in CI), four statically-linked DLLs (6.6 MB) that beat
  `kivy_deps.sdl3` on formats and need no `PATH`. Official SDL VC prebuilts
  rejected (runtime `LoadLibrary` of optionals). ~~Open: SDL 3.4.20 halves
  FBO/screenshot pixels on Windows NVIDIA; 3.4.2 is fine.~~ Resolved by D3:
  the cause is SDL_image 3.4.0's grayscale PNG palette (fixed in 3.4.10), not
  SDL 3.4.20.

### D3: A self-contained Kivy wheel on Windows

- Questions: does `setup.py` build against `KIVY_DEPS_ROOT` on Windows; does
  `delvewheel` bundle the DLLs so a clean venv works with no `kivy_deps`;
  wheel size against today's Kivy plus `kivy_deps` downloads; do PyInstaller
  apps still package; do kivyforge apps still package and run; what happens
  when old `kivy_deps` packages are also installed; what does building from
  the sdist on Windows need?
- Method: build a wheel with D2's output, repair with `delvewheel`, install in
  a clean venv, run the full test suite and the PyInstaller tests; install
  the old `kivy_deps.sdl3` alongside and check which DLLs load.
- kivyforge check (requirements in `kivyforge-requirements.md`): build a
  kivyforge bundle from the repaired wheel and run it on a clean machine or
  VM under `sdl3` and `angle_sdl3`. Check with the loaded-modules list
  (`d5/loaded_dlls.py`) that every SDL and ANGLE DLL loads from inside the
  bundle, including the ones SDL loads by name (requirements 3 and 4). Repeat
  with an old `kivy_deps.sdl3` pinned in the lock and check it isn't loaded
  (requirement 5).
- Output: sizes, test results, the list of code and doc changes needed.
- **Done (2026-12-08), `results/D3.md`:** a delvewheel-repaired wheel passes
  the full suite in a clean venv under `sdl3` and `angle_sdl3` (2251 passed,
  0 failed each); all SDL and ANGLE DLLs load from inside the wheel in a venv,
  PyInstaller and kivyforge, also with stale `kivy_deps` installed. Release
  download 18.7 -> 12.0 MB. Findings: SDL_image 3.4.0 halves untextured
  drawing (pin 3.4.10; also explains D2's "3.4.20" pixels); `angle_sdl3`
  preloads `libGLESv2` + `SDL_HINT_EGL_LIBRARY` (not
  `SDL_HINT_OPENGL_LIBRARY`); the `KIVY_DEPS_ROOT` error goes in
  `build_ext.run`; ANGLE copied in `build_ext` and pruned from the sdist.
  Run on the development box, not a clean VM.

### D4: The OpenGL default on Windows

- Questions: can `sdl3` replace `glew` with no visible change; how do desktop
  OpenGL and ANGLE compare in correctness, speed and where they run?
- Method: the full test suite and screenshots of a set of examples (FBOs,
  stencil, shaders, Media Foundation video, text, high-DPI) under `glew`,
  `sdl3` and `angle_sdl3`; frame rate and startup time; which backends start
  on harder machines (a VM without a GPU, a remote-desktop session, an older
  Intel laptop, Windows on ARM: whatever is available).
- Output: a comparison and a recommended default.
- **Done (2026-12-06), `results/D4.md`:** `sdl3` replaces `glew` with
  identical pixels and test results, and is faster on shader-heavy scenes
  (`glew`'s `glFlush()` workaround). `angle_sdl3` is the only backend that
  starts without a GPU driver (both GitHub runners). Recommendation: `sdl3`
  default, drop `glew` and `kivy_deps.glew`, keep ANGLE; optional follow-up,
  fall back to ANGLE when desktop OpenGL is below 2.0.

### D5: Windows ANGLE

- Questions: can `kivy/angle-builder` produce Windows builds of the same
  ANGLE version as macOS and iOS; build time and size; can the bundled
  `d3dcompiler_47.dll` be dropped in favor of the system one?
- Method: a Windows job in a fork of `angle-builder`; run Kivy with it
  (`angle_sdl3`), with and without a bundled `d3dcompiler_47.dll`. Note the
  alternatives (vcpkg's `angle`, dropping ANGLE) with their costs.
- Output: a working build or the blocker, times, sizes.
- **Done (2026-12-06), `results/D5.md`:** `angle-builder` builds Windows
  x64 and arm64 `chromium/7151` (33 min each, D3D11-only, 5.4/5.1 MB) on
  windows-2022; vcpkg builds `chromium/7258` in 8-11 min on any runner.
  Both pass Kivy's suite. `d3dcompiler_47.dll` is never loaded from the
  bundle (System32 wins): drop it. Recommendation: `angle-builder`
  releases, vcpkg as fallback.

## Order

D2, D3, D4 and D5 are done. The concept has agreement; the work moves
straight to PRs (`roadmap.md`), with these notes as their evidence.
PRs A and C are merged. PR B is a draft PR
([kivy/kivy#9708](https://github.com/kivy/kivy/pull/9708), rebased and retested 2026-12-23) and waits only on angle-builder's `chromium-7151_rev2`
release; see `roadmap.md`. The macOS/iOS SDL_image check is handed to the
Mac (`mac-sdl-image-check-prompt.md`).
