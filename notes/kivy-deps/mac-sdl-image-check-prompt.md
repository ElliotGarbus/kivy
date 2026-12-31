# Prompt: SDL_image grayscale-PNG check on macOS (and iOS)

**Answered 2026-12-31 without a Mac: not affected, no pin change needed.**

- Kivy's macOS CI log (kivy/kivy#9786) shows `IMG_png.c` from SDL_image 3.4.0 compiled without `SDL_IMAGE_LIBPNG` or `PNG_USES_IMAGEIO`, so `IMG_LoadPNG_IO` calls SDL3's own `SDL_LoadPNG_IO`. The buggy code in `IMG_libpng.c` is left out.
- The iOS script builds the same Xcode project, where libpng is only a commented-out option in `config.xcconfig`.
- SDL 3.4.20, the version pinned on macOS, iOS and Windows, decodes `default.png` as white = 255 and 1, 2, 4 and 8-bit grayscale test PNGs exactly. Run on Windows through `SDL3.dll`.
- Not covered: a run on a Mac. macOS CI uses the mock GL backend, so it doesn't check the two pixel tests. The steps below still work for that.

Paste the text below into a Claude Code session on the Mac, in the Kivy
checkout there.

---

Check whether Kivy 3 on macOS (and iOS) is hit by an SDL_image bug that we
found on Windows. Report back; don't commit, push or open a PR without asking
me.

**The bug.** SDL_image 3.4.0–3.4.8's libpng loader (`src/IMG_libpng.c`)
builds the palette for 1/2/4/8-bit grayscale PNGs as `(i * 255) / ncolors`
instead of `/ (ncolors - 1)`, so in a 1-bit PNG white decodes as 127.
Kivy's default texture, `kivy/data/glsl/default.png`, is a 1-bit grayscale
PNG, so every untextured instruction (Color + Rectangle, etc.) renders at
half intensity. On Windows that failed `test_fbo.py::FBOGetPixelColorTest`
(36 instead of 72) and `test_window_base.py` `test_screenshot_saves_png`
(127 instead of 255). Fixed upstream in SDL_image 3.4.10 (commit
`641e48ded0`, "Fix loading greyscale with libpng for 1, 2, 4 and 8 bit
formats getting colors off by one").

**Why macOS may be fine.** `tools/build_macos_dependencies.sh` and
`tools/build_ios_dependencies.sh` pin SDL_image 3.4.0 but build it with its
Xcode project (`Xcode/SDL_image.xcodeproj`), which defines `LOAD_PNG` and
`USE_STBIMAGE` but not `SDL_IMAGE_LIBPNG`. `IMG_libpng.c` only compiles under
`SDL_IMAGE_LIBPNG`; without it `IMG_LoadPNG_IO` (in `IMG_png.c`) uses ImageIO
(`PNG_USES_IMAGEIO`) or SDL's own `SDL_LoadPNG_IO`. That's from reading the
3.4.0 source only; confirm it at run time.

**Steps**

1. Use a Python environment where Kivy 3 (master) imports with the macOS
   deps from `tools/build_macos_dependencies.sh`: an in-place build with
   `KIVY_DEPS_ROOT` set, or an installed Kivy 3 dev wheel. Note which, plus
   the SDL3 and SDL3_image versions actually loaded (e.g. `otool -L` on
   `kivy/core/image/_img_sdl3*.so`, and the framework's `Info.plist`
   version).
2. Run this check, which decodes `default.png` through Kivy's own SDL3 image
   loader and needs no window:

   ```python
   import os
   os.environ.setdefault('KIVY_NO_ARGS', '1')
   import kivy
   from kivy.core.image.img_sdl3 import ImageLoaderSDL3
   fn = os.path.join(kivy.kivy_shader_dir, 'default.png')
   d = ImageLoaderSDL3(fn)._data[0]
   px = bytes(d.data[:12])
   print('RESULT', d.fmt, d.width, 'x', d.height, px.hex(' '),
         '=> OK (white 255)' if px[0] == 0xff else
         '=> AFFECTED (white {})'.format(px[0]))
   ```

   On Windows, SDL_image 3.4.10 prints `rgba 64 x 64 ff ff ff ff ...`
   (OK) and 3.4.0 prints `7f 7f 7f ff ...` (AFFECTED).
3. Run the two pixel tests from the checkout:

   ```
   python -m pytest -q kivy/tests/test_fbo.py kivy/tests/test_window_base.py \
       -k "fbo_get_pixel_color or screenshot_saves_png"
   ```

4. Find out which PNG path the built SDL3_image uses: check the Xcode build
   settings / preprocessor definitions for `SDL_IMAGE_LIBPNG`,
   `PNG_USES_IMAGEIO` and `SDL_IMAGE_USE_COMMON_BACKEND` in the 3.4.0
   project, and where `PNG_USES_IMAGEIO` gets defined.
5. iOS: no need to run anything. Say whether `build_ios_dependencies.sh`
   builds SDL_image the same way (same Xcode project and settings), so the
   macOS result carries over.
6. Only if step 2 or 3 shows AFFECTED: in a scratch branch, set
   `MACOS__SDL3_IMAGE__VERSION` (and `IOS__SDL3_IMAGE__VERSION`) to `3.4.10`,
   rebuild the deps, and repeat steps 2–3. Check the 3.4.10 Xcode project
   still builds with the script's `xcodebuild` line.

**Report:** environment (macOS version, arch, how Kivy was built), SDL3 /
SDL3_image versions loaded, the `RESULT` line, the two test results, which
PNG loader the Xcode build uses (with the evidence), the iOS answer, and, if
affected, whether 3.4.10 fixes it.
