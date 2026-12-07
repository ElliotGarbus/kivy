# What kivyforge needs from Kivy's Windows build without `kivy_deps`

Date: 2026-12-06. Input for D3 (the self-contained Windows wheel). Paths in
`kivyforge/...` are in the kivyforge repository.

## How kivyforge packages a Windows app today

- **Lock.** Every wheel is pinned in `pylock.windows.toml` by URL (or vendored
  path) and SHA-256. Conditional dependencies come from the wheels' metadata,
  so `kivy_deps.*` are locked as ordinary wheels because Kivy's metadata lists
  them for `win32` (`kivyforge/platforms/windows/lock/profile.py`).
- **Install.** A no-pip wheel installer unpacks each locked wheel into the
  bundled CPython prefix (python-build-standalone): the package root and
  `.data/{purelib,platlib}` to `Lib\site-packages`, `.data/data` to the prefix
  root, which is how `share\<dep>\bin` lands
  (`kivyforge/platforms/windows/wheels_stage.py`). Nothing is pruned from
  site-packages.
- **Run.** The launcher `.exe` starts
  `<bundle>\python\python.exe <bundle>\_kivyforge_bootstrap.py` with
  `PYTHONHOME=<bundle>\python`. So the process's executable folder is
  `<bundle>\python`, not the app's folder.
- **DLL search.** The bootstrap registers every `python\share\*\bin` folder
  with `os.add_dll_directory` before `import kivy`, generically, not by name
  (`kivyforge/platforms/windows/launcher/__init__.py`). It puts only
  `<bundle>\bin` (the app's declared native binaries) on `PATH`. The
  `kivy_deps` packages' own `__init__.py` also prepends their `bin` folder to
  `PATH` when Kivy imports them, and that is what currently makes the DLLs
  SDL loads by name findable.
- **Byte compiling.** Release builds can byte-compile and delete the `.py`
  sources (`strip_source`).
- **Signing.** Only the launcher `.exe` is signed; payload DLLs and `.pyd`s
  are not (`kivyforge/platforms/windows/signing.py`).
- **arm64.** Native arm64 bundles are designed but blocked: "upstream Kivy +
  `kivy_deps.*` `win_arm64` wheels exist" is the gate
  (`docs/design/platforms/windows/arm64-windows.md`).

## Requirements on the new build

### Must

1. **One self-contained standard wheel per Python version, on PyPI.** No
   `kivy_deps.*` (or replacement packages) in Kivy's Windows metadata, so the
   lock resolves Kivy alone. No post-install step, and nothing that only pip
   does: kivyforge installs wheels by unpacking them.
2. **Every DLL inside the wheel's normal install tree.** For example
   delvewheel's `kivy.libs\` next to `kivy\`, or DLLs inside `kivy\`. Kivy must
   not rely on a packager copying DLLs somewhere or setting `PATH`.
3. **Kivy finds its import-time DLLs itself, relative to its own
   `__file__`.** delvewheel's injected `os.add_dll_directory` call does this.
   It has to work when:
   - Python runs from a non-standard prefix (`PYTHONHOME`, python-build-standalone);
   - the executable's folder is not site-packages;
   - only `.pyc` files are present (`strip_source`).
4. **DLLs loaded by name at run time are found without help from the
   packager.** This covers ANGLE's `libEGL.dll` and `libGLESv2.dll`, which SDL
   loads for `angle_sdl3`, and the SDL_image and SDL_mixer codec DLLs if
   SDL's official binaries are used. A plain `LoadLibrary` ignores
   `os.add_dll_directory` folders (D5). It searches the executable's folder
   (`<bundle>\python` here), `System32` and `PATH`. Kivy has to load these by
   absolute path (for example through SDL's library hints) or put their folder
   on `PATH` itself, as `kivy_deps`' `__init__.py` does today. These DLLs must
   keep their file names (delvewheel `--no-mangle`).
5. **Old `kivy_deps` packages are ignored.** A stale lock or an app that pins
   `kivy_deps.sdl3` must not load a second SDL3 or GLEW. Add `sdl3`,
   `sdl3_dev`, `glew`, `glew_dev` and `angle` to `_OBSOLETE_DEPS` in
   `kivy/__init__.py`, with the same warning GStreamer gets.
6. **No `d3dcompiler_47.dll` in the wheel.** `System32`'s copy is always used
   under `python.exe` (D5). A bundled copy only matters if it ends up next to
   an executable, where it would override the newer system one.

### Should

7. **`win_arm64` wheels.** That lifts kivyforge's arm64 gate. D5 showed
   arm64 ANGLE builds work, and SDL publishes arm64 builds.
8. **ANGLE in a fixed, documented place in the wheel,** so kivyforge can
   offer to leave it out (about 6 MB) for apps that don't need it. Kivy should
   then fail clearly when `angle_sdl3` is selected and ANGLE is missing,
   without affecting the default `sdl3` backend.
9. **The bundled libraries' license files in the wheel.** kivyforge copies
   site-packages as-is but doesn't collect licenses on Windows. If the
   licenses are in the wheel, they reach the app.

### Not needed

- Anything in `share\*\bin`. kivyforge's scan of it stays for Kivy 2.x and
  current releases, and finds nothing in a Kivy 3 bundle.
- A `dep_bins`-style list. kivyforge doesn't use it; only PyInstaller specs
  do.
- Signed payload DLLs. kivyforge doesn't require them; SDL's official DLLs
  are unsigned and that's fine.

## Changes in kivyforge

- **Code:** none required. Optional: a setting to leave out ANGLE (item 8).
- **Tests:** update the Windows lock fixtures
  (`tests/fixtures/apps/windows-gate/pylock.windows.toml`,
  `tests/platforms/windows/data/golden_pylock.windows*.toml`) once a Kivy
  release without `kivy_deps` exists. Add a bundle test that starts the app
  under `sdl3` and `angle_sdl3` and checks every SDL and ANGLE DLL loads from
  inside the bundle (`d5/loaded_dlls.py` does the check).
- **Docs:** `windows-spec.md`, `windows-dll-findings.md` and the FAQ describe
  the `kivy_deps` / `share\...\bin` layout and `KIVY_GL_BACKEND=angle_sdl2`.
  Describe both layouts and use `angle_sdl3` for Kivy 3. Reword the arm64
  gate in `arm64-windows.md` to "Kivy `win_arm64` wheels".

## For D3

Add a kivyforge check to D3's method: build a bundle from the repaired wheel,
run it on a clean machine or VM, check items 3 and 4 with the loaded-modules
list, and repeat with an old `kivy_deps.sdl3` pinned in the lock (item 5).
