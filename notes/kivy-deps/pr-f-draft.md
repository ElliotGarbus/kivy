# PR F draft (kivy/kivy-sdk-packager)

Branch `ci/retire-sdl3-wheels`, worktree `C:\Users\ellio\PycharmProjects\kivy-sdk-packager-sdl3`, stacked on #196. Opened as a draft 2026-12-26: [kivy/kivy-sdk-packager#199](https://github.com/kivy/kivy-sdk-packager/pull/199).

**Title:** Stop building kivy_deps.sdl3; Kivy 3 bundles its own libraries

**Body:**

Kivy 3's Windows wheels include SDL3 and ANGLE since kivy/kivy#9708, and Kivy `master` no longer uses any `kivy_deps` package. Nothing needs new `kivy_deps.sdl3` or `kivy_deps.sdl3_dev` wheels, so this PR stops building them. **The SDL2, ANGLE, GLEW and GStreamer builds stay as they are, because Kivy 2.x needs them.**

**Stacked on #196** (which is stacked on #194, #193 and #192). Only the last commit, `Stop building kivy_deps.sdl3; Kivy 3 bundles its own libraries`, is new here; I'll rebase once those merge.

## What changes

- **SDL3 build removed:** `windows_sdl3_wheels.yml`, `win/sdl3.py`, `win/build_sdl3.ps1` and the SDL3 smoke test. The published wheels stay on PyPI for older Kivy 3 development versions.
- **`Test-kivy`'s `development` profile removed.** It built Kivy `master` against these wheels, which no longer works: on Windows, `master` now takes its libraries from `KIVY_DEPS_ROOT`. Only the SDL3 workflow still used it. The `-KivyTestTarget` parameter stays, for the Kivy 2.4 profile in #195.
- **READMEs** say these wheels are for Kivy 2.x and link to Kivy 3's own build script. The coverage table goes from 25 to 20 combinations (16 Kivy 2.3.2, 4 smoke).

## Verification

- `ci/tests/test_local_wheels.py`: all 8 tests pass. `sdl3` is now the unsupported target in the smoke-helper test.
- `ci/smoke_test_wheels.py` passes for `sdl2`, `glew` and `angle` against the published wheels (Python 3.12), and rejects `sdl3`.
- Structural check of the four remaining workflows: 5 rows each, matching push and pull request filters, and no filter names a removed file.
- The full wheel builds and Kivy 2.3.2 suites run in this PR's CI.
