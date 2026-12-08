# PR A: kivy/angle-builder — description draft

Title: **Add Windows x64 and arm64 builds**

---

For Kivy 3.0 I'm getting rid of `kivy_deps.*`.  For ANGLE that means getting Windows builds the same way macOS and iOS get theirs: from an angle-builder release. This PR adds them.

### What's added

- **`windows-x64` and `windows-arm64` targets.** They build `libEGL.dll` and `libGLESv2.dll`. The archive holds the DLLs, their import libraries (`*.dll.lib`), the `include` folder and `LICENSE`. arm64 is cross-compiled on x64.
- **Direct3D 11 only.** The Vulkan, desktop GL, D3D9 and null backends are turned off. D3D11, with its software rasterizer WARP, runs on every supported Windows version. Leaving the other backends out saves about 3 MB (`libGLESv2.dll` 8.7 MB → 5.4 MB on 7151) and a quarter of the build time.
- **No `d3dcompiler_47.dll`.** ANGLE loads it with a plain `LoadLibrary`, which finds the copy every supported Windows version has in `System32` first. Kivy's measurements showed the bundled copy was never loaded under `python.exe`; it only got in the way in frozen apps, as an older compiler next to the `.exe`.
- **The local Visual Studio.** `DEPOT_TOOLS_WIN_TOOLCHAIN=0` is set on Windows, since the default toolchain package is only downloadable by Google employees. Chromium's toolchain pins the Visual Studio version, so `chromium/7151` needs Visual Studio 2022 (`windows-2022` runners).
- **`--gn-arg`**, repeatable, passes extra GN arguments to every build.
- depot_tools commands are found on Windows (they are `.bat` files), and the test fixture's cleanup works on Windows (git's read-only files).

### CI and releases

`build.yml` gains three jobs next to the existing macOS/iOS `build` job:

- `build-windows (x64, arm64)` on `windows-2022`;
- `smoke-windows`: `ci/egl_smoke.py` loads each build with ctypes only, creates a D3D11 display, compiles a shader, draws to a pbuffer and reads the pixel back. It runs on a real machine of each architecture (`windows-2025` x64, `windows-11-arm` arm64), on the default adapter and on WARP;
- `release`: on a tag, after the builds and smoke tests pass, downloads every platform's archives and attaches them to the draft release in one step. Before, the macOS job uploaded its own; one upload job avoids several jobs racing to create the same draft release.

The `release` job asks for `contents: write`, so it works whatever the repository's default token permissions are (on a fork with read-only defaults, the upload failed with 403).

**macOS fix**, in its own commit. The existing macOS/iOS build fails on today's `macos-latest`: "cannot execute tool 'metal' due to missing Metal Toolchain". `chromium/7151` runs the `metal` in Xcode's default toolchain by its full path, and since Xcode 26 that is only a stub: the Metal toolchain is a separate component, which only `xcrun` finds (on the runner it is already installed, and `xcrun metal` works). ANGLE's `main` has since switched to `xcrun metal`. So the job now runs on `macos-15`, whose Xcode 16 still bundles `metal`, as `macos-latest` did when `chromium-7151_rev1` was built; a newer ANGLE branch can go back to `macos-latest`.

So the next release (`chromium-7151_rev2`, from `main` as today) carries the Apple archives plus `angle-windows-x64.tar.gz` and `angle-windows-arm64.tar.gz`.

### Testing

- CI on the fork, [run 47927348454](https://github.com/ElliotGarbus/angle-builder/actions/runs/47927348454): Windows builds 26 min (x64) and 33 min (arm64), archives 2.6 MB and 2.4 MB. The smoke tests pass on `windows-2025` x64 and natively on `windows-11-arm`, on the default adapter and on WARP: red pixel read back, `d3dcompiler_47.dll` loaded from `System32`.
- This PR's CI, [run 47973021538](https://github.com/kivy/angle-builder/actions/runs/47973021538): the macOS/iOS job on `macos-15` builds all seven Apple targets (the Metal shaders compile with Xcode 16's `metal`); the Windows builds and both smoke tests pass.
- Release path, tested on the fork with a throwaway tag (and the macOS job temporarily left out of `needs`): both tag runs (`push` and `create`) succeeded and produced one draft release with `angle-windows-x64.tar.gz` (2.6 MB) and `angle-windows-arm64.tar.gz` (2.4 MB).
- The same 7151 D3D11-only builds, in Kivy: Kivy's full test suite under `angle_sdl3` (2040 passed, 93 skipped, same as today's `kivy_deps.angle`), 14/14 example screenshots identical, frame rates equal within noise.
- `flake8 src tests` and `pytest tests` pass.
