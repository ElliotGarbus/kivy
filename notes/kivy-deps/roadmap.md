# Kivy 3.0 without `kivy_deps.*`: multi-repo plan

Date: 2026-12-07. Companion to [plan.md](plan.md) (spikes) and `results/D*.md`.

## Goal

Kivy 3.0 stops depending on `kivy_deps.sdl3`, `sdl3_dev`, `glew`, `glew_dev`, and `angle`. Windows matches Linux/macOS: pinned sources built in the kivy repo into `KIVY_DEPS_ROOT`, bundled into Kivy’s own wheels (delvewheel).

**Agreement:** A Discord post describing the approach got a positive response and no pushback. The concept has broad agreement — **move straight to PRs**. No separate maintainer proposal gate. Spike notes (D2–D5, then D3) remain the evidence base for PR descriptions.

## Locked choices (from D2/D4/D5 and the 2026-12-07 review)

- **Build SDL in-tree** (static codecs). Reject SDL’s official VC zips.
- **Default GL backend: `sdl3`.** Drop GLEW / `kivy_deps.glew*`. Keep ANGLE for GPU-less hosts. `KIVY_GL_BACKEND=glew` logs a deprecation warning and falls back to `sdl3` (D4: pixel-identical); it does not fail.
- **ANGLE from `kivy/angle-builder` Windows releases**, D3D11-only, **no `d3dcompiler_47.dll`**. First Windows release: **`chromium/7151`** (decided 2026-12-07), as `chromium-7151_rev2`. angle-builder releases always build the default branch on `main`, which is 7151 (PR #17, chosen to match DexerBR’s `skia-builder`); 7151 is also what D5 fully tested on Windows. Windows then runs a newer ANGLE than the Apple scripts (`chromium-6943_rev1`) until they are bumped to the same release. vcpkg is fallback only, not the shipping path.
- **ANGLE ships in every Windows wheel**, opt-in at run time (`angle_sdl3`, not in the auto list), as `kivy_deps.angle` is a required dependency today.
- **Windows SDL pins: SDL3 3.4.20, SDL3_image 3.4.10, SDL3_mixer 3.2.4, SDL3_ttf 3.2.2** (decided 2026-12-08, after D3). SDL3 matches macOS from the first Windows release. The FBO/screenshot half-intensity that D2 blamed on SDL 3.4.20 is an SDL_image bug: 3.4.0–3.4.8 decode 1-bit grayscale PNGs (Kivy's `default.png`) with white = 127, fixed in 3.4.10. With image 3.4.10 the full suite passes on SDL 3.4.2 and 3.4.20 under `sdl3` and `angle_sdl3` (`results/D3.md`, finding 1). PR D is dropped. Untested as one build: 3.4.20 + image 3.4.10 + mixer 3.2.4 compiled together (D2 built 3.4.20 with mixer 3.2.4; D3 ran image 3.4.10 with 3.4.20's DLL) — PR B's CI covers it. macOS/iOS also pin SDL_image 3.4.0, but its Xcode project leaves out the affected libpng loader (checked 2026-12-31), so they are fine. Linux's 3.2.6 doesn't have this code.
- **Building from the sdist on Windows without `KIVY_DEPS_ROOT` fails** with a clear message naming `tools/build_windows_dependencies.sh` and `KIVY_DEPS_ROOT`. `setup.py` does not run the script itself. The check runs in `build_ext.run` (D3), so building the sdist itself, which Windows CI does, needs no deps.
- **ANGLE in the wheel: `kivy\binary_deps\angle\`** (D3), copied by `build_ext`, pruned from the sdist. `angle_sdl3` preloads `libGLESv2.dll` by absolute path and sets `SDL_HINT_EGL_LIBRARY`; `SDL_HINT_OPENGL_LIBRARY` can't be used (SDL's WGL loader reads it first).
- **Windows on ARM is not driven by this work** (decided 2026-12-07: no test hardware, not a focus; the Kivy 3.0 gaps come first). Nothing may preclude it: angle-builder publishes the arm64 ANGLE archive (PR A), and the deps script and wheel workflow stay architecture-neutral, so `win_arm64` wheels (PR E) are left for a contributor with hardware. Their open question: the default GL backend on Windows on ARM, where desktop OpenGL needs Microsoft's Compatibility Pack (D4: without it Kivy stops at the OpenGL 2.0 message box and never tries ANGLE).
- **Kivy 2.x gets Python 3.15 wheels**, so kivy-sdk-packager’s Windows jobs for 2.x (`sdl2`, `glew`, `angle` 0.5, `gstreamer`) stay maintained. Only the Kivy 3 job (`sdl3`) retires.

```mermaid
flowchart LR
  subgraph parallel [Start now]
    D3[D3 wheel spike]
    AB[PR_A angle-builder]
    KivyB[PR_C drop glew sdl3 default]
  end
  subgraph kivyPRs [kivy]
    KivyA[PR_B deps plus delvewheel]
    KivyE[PR_E win_arm64 - not driven]
  end
  subgraph cleanup [After B on master]
    SDK[PR_F sdk-packager]
    KF[PR_G kivyforge]
    KivyI[PR_I drop deps import loop]
  end
  D3 -.->|informs| KivyA
  AB --> KivyA
  KivyB --> KivyA
  KivyA --> KivyE
  KivyA --> SDK
  KivyA --> KF
  KivyA --> KivyI
```

## Status checklist

| Id | Item | Status |
|---|---|---|
| d3-spike | D3 in parallel: delvewheel wheel at the shipping pins, clean-venv suite, ANGLE placement, sdist error, PyInstaller + kivyforge checks, `results/D3.md` (feeds PR B, does not block PR A or C) | done (2026-12-08) — [results/D3.md](results/D3.md); 2251 passed / 0 failed under `sdl3` and `angle_sdl3`; code in `d3/spike.patch` |
| proposal | Maintainer proposal gate | cancelled (Discord agreement) |
| pr-angle-builder | PR A: angle-builder Windows x64/arm64 + `chromium-7151_rev2` release | **done**: merged 2026-12-09 ([kivy/angle-builder#18](https://github.com/kivy/angle-builder/pull/18), `c2bb2d5`), [`chromium-7151_rev2`](https://github.com/kivy/angle-builder/releases/tag/chromium-7151_rev2) published 2026-12-24 with both Windows archives |
| pr-kivy-glew | PR C: sdl3 default, remove GLEW, `kivy_deps.glew*` out of `pyproject.toml` | **merged** 2026-12-09 ([kivy/kivy#9595](https://github.com/kivy/kivy/pull/9595), `ffaf3e2d6`) |
| pr-kivy-packaging | PR B: build_windows_dependencies + KIVY_DEPS_ROOT + delvewheel + obsolete deps + docs/hooks | **merged** 2026-12-26 ([kivy/kivy#9708](https://github.com/kivy/kivy/pull/9708), `c6d0c282c`) |
| pr-sdl-align | PR D: fix sRGB / raise Windows SDL pin toward 3.4.20 | dropped (2026-12-08): PR B pins SDL 3.4.20 + SDL_image 3.4.10 directly (D3) |
| pr-arm64 | PR E: win_arm64 wheels matrix | not driven — left for a contributor with Windows on ARM hardware; don't preclude it |
| pr-sdk-packager | PR F: sdk-packager — retire the Kivy 3 `sdl3` job; keep 2.x jobs (incl. 3.15) + dmg; README | **draft PR open** 2026-12-26 ([kivy/kivy-sdk-packager#199](https://github.com/kivy/kivy-sdk-packager/pull/199), `ci/retire-sdl3-wheels`, worktree `kivy-sdk-packager-sdl3`); stacked on [#194](https://github.com/kivy/kivy-sdk-packager/pull/194) and [#196](https://github.com/kivy/kivy-sdk-packager/pull/196), which wait for review ([#192](https://github.com/kivy/kivy-sdk-packager/pull/192) and [#193](https://github.com/kivy/kivy-sdk-packager/pull/193) merged 2026-12-31) |
| pr-kivyforge | PR G: kivyforge docs, bundle DLL-origin test | **merged** 2026-12-30 ([ElliotGarbus/kivyforge#264](https://github.com/ElliotGarbus/kivyforge/pull/264), `878ddb79c`), docs only |
| pr-kivy-deps-check | PR H: stop a Windows build when `KIVY_DEPS_ROOT` is incomplete; deps script in deep folders | **merged** 2026-12-31 ([kivy/kivy#9786](https://github.com/kivy/kivy/pull/9786), `c4a4b24ef`); kivyforge guide follow-up: [ElliotGarbus/kivyforge#265](https://github.com/ElliotGarbus/kivyforge/pull/265), merged 2026-12-31 |
| pr-deps-loop | PR I: replace the `kivy_deps` import loop with a warning about leftover packages, `sdl2` included | **open** 2026-12-30 ([kivy/kivy#9788](https://github.com/kivy/kivy/pull/9788), `drop-kivy-deps-loop`), waits for review |
| mac-sdl-image | Check whether macOS/iOS SDL_image 3.4.0 has the grayscale PNG bug | **done** 2026-12-31: not affected, no pin change needed. Settled from CI logs and source, not run on a Mac; see [mac-sdl-image-check-prompt.md](mac-sdl-image-check-prompt.md) |

---

## Phase 0 — D3 validation (parallel with PR A and PR C, informs PR B)

Prove a self-contained Windows wheel against D2’s tree. Does **not** block opening angle-builder, the GLEW PR, or drafting the kivy packaging PR.

- Build the deps tree at the **shipping pins** (SDL3 3.4.2, image 3.4.0, mixer 3.2.4, ttf 3.2.2), not D2’s 3.4.20; confirm mixer 3.2.4 builds against SDL 3.4.2 and the FBO/screenshot tests pass. (Done; led to the 3.4.20 + image 3.4.10 pins.)
- Build with `KIVY_DEPS_ROOT`; repair with **delvewheel** (`--no-mangle` for ANGLE/SDL names if any remain load-by-name).
- **ANGLE placement.** delvewheel only bundles link-time dependencies, and nothing links `libEGL`/`libGLESv2` (SDL loads them by name), so they must be added deliberately: delvewheel `--add-dll` with `--no-mangle` into `kivy.libs\`, or package data in a fixed folder inside `kivy\`. Prefer the fixed folder (kivyforge requirement 8). Record the choice and the load mechanism that works.
- Clean venv: install only the repaired wheel; full suite under `sdl3` and `angle_sdl3`.
- Same venv with the old `kivy_deps.sdl3` also installed: confirm it is not imported and its DLLs don’t load (will need `_OBSOLETE_DEPS` in the spike branch).
- Sizes vs today’s Kivy + `kivy_deps.*` download set.
- `pip install` from the sdist on Windows without `KIVY_DEPS_ROOT`: confirm the clear failure message; with `KIVY_DEPS_ROOT`, confirm it builds.
- PyInstaller hooks/tests without `from kivy_deps import …`. ANGLE is not a link dependency, so PyInstaller won’t find it on its own: the hook must collect it explicitly.
- kivyforge check per [kivyforge-requirements.md](kivyforge-requirements.md): bundle from the wheel; confirm DLLs load from inside the bundle; with a stale `kivy_deps.sdl3` in the lock, confirm it is **not** loaded.
- Document ANGLE load-by-name: with static SDL codecs, only ANGLE still needs absolute-path or PATH help from Kivy/delvewheel layout — record the exact mechanism that works.
- Write [results/D3.md](results/D3.md); update [plan.md](plan.md).

Fold D3 findings into PR B’s description and test plan; no separate proposal document.

**Done 2026-12-08** — see [results/D3.md](results/D3.md). Not covered: a clean VM, arm64, other Python versions, kivyforge `strip_source`.

---

## Phase 1 — Implementation PRs (start now)

Order still matters for merges: ANGLE release artifacts must exist before Kivy’s Windows script downloads them; GLEW must be gone (PR C) before PR B removes the last `kivy_deps` from `pyproject.toml`; sdk-packager’s Kivy 3 publish job stays until master no longer needs it.

### PR A — `kivy/angle-builder`: Windows x64 + arm64 releases (**start first**)

Repo: [kivy/angle-builder](https://github.com/kivy/angle-builder) (upstream from the spike fork `ElliotGarbus/angle-builder` `windows-builds`).

- Land Windows build targets (`windows-x64`, `windows-arm64`; D3D11-only is the default in code, **no** `d3dcompiler`).
- `build.yml`: Windows builds on `windows-2022`, EGL smoke tests on `windows-2025` (x64) and `windows-11-arm` (arm64), default adapter and WARP; one `release` job attaches every platform’s archives to the draft release after the smoke tests pass. The spike workflow (`build-windows.yml`, full-backend and 8205 builds) is dropped.
- After merge, a maintainer tags **`chromium-7151_rev2`** on `main`; the release carries the Apple archives plus `angle-windows-x64.tar.gz` and `angle-windows-arm64.tar.gz`.
- Docs: README lists the Windows targets, the D3D11-only choice, the Visual Studio requirement and `--gn-arg`.
- Follow-up in kivy (with PR B or separately): bump the macOS/iOS scripts from `chromium-6943_rev1` to the same release.

### PR C — `kivy/kivy`: `sdl3` default, remove GLEW (**start now**, independent)

No dependency on A or B: SDL still comes from `kivy_deps.sdl3` until B. Lands before B, because `setup.py` links `glew32`, builds `cgl_glew.pyx`, and `gl_redirect.h` includes `GL/glew.h` on Windows, so `kivy_deps.glew_dev` can’t leave the build requirements until GLEW is gone.

- Default Windows CGL backend → `sdl3` (`cgl.pyx` auto order); remove `cgl_glew.pyx` and its `setup.py` entries.
- `KIVY_GL_BACKEND=glew`: log a deprecation warning and use `sdl3`.
- Replace `GL/glew.h` in `gl_redirect.h` with Kivy's own `common_subset.h` (the GLES 2 subset the mock and Apple builds already compile against): on Windows every GL function is loaded at run time, so only types and constants are needed. Nothing vendored (decided 2026-12-08, replacing the vendored Khronos `glext.h` plan). Remove `glew32` from link libs; `opengl32` stays (Media Foundation's WGL calls). `cgl_gl.link_static` becomes a no-op on Windows (opengl32 only exports GL 1.1; it was only reachable through `cgl_glew`).
- Delete glew-only workaround in `shader.pyx` (`glFlush` in `Shader.use`) if still present.
- `pyproject.toml`: remove `kivy_deps.glew` / `glew_dev` from build and runtime requirements and the `[glew]` extra.
- `kivy/__init__.py`: add `glew`, `glew_dev` to `_OBSOLETE_DEPS`.
- CI: keep a job on `angle_sdl3` for GPU-less runners; default/local path `sdl3`.
- Docs: migration note (`glew` backend removed, env var falls back to `sdl3`), PyInstaller hook/test specs (`from kivy_deps import sdl3, glew`).
- Generated API docs: rewrite the `cgl.pyx` module docstring, which becomes [api-kivy.graphics.cgl](https://kivy.org/doc/stable/api-kivy.graphics.cgl.html). Besides `glew` (listed as the Windows default), it is stale throughout: "Python 3.5+", `kivy_deps.sdl3`/`angle` requirements (go in B), the `USE_OPENGL_MOCK` wording, the `angle` entry's indentation, "Logs al gl calls". Also the Media Foundation provider docstring (`video_mediafoundation.pyx:177`, "``glew`` and ``sdl3`` always run …") and the comment in `video_mediafoundation_implem.h:11`.
- Other GLEW mentions: `installation.rst` (backend list, `kivy_deps.glew`, `KIVY_GL_BACKEND=glew`), `packaging-windows.rst` (`sdl3.dep_bins + glew.dep_bins`, 4 places), `licensing.rst` (glew license), `migration.rst:1490` (Windows GL backends), `kivy/tools/report.py` (`glew` in the reported deps), `doc/sources/images/architecture.svg`. Leave `changelog.rst` (history). Leave the architecture diagram too: the docs show `architecture.png`, rendered long ago from the SVG, and it is out of date throughout (Pygame, Cairo).

### PR B — `kivy/kivy`: Windows dependency build + self-contained wheels

Largest PR (or split B1/B2 if review demands it; prefer one logical change-set). Depends on PR A’s release for ANGLE download URL and on PR C (GLEW gone).

**B1 — build + link**

- Add `tools/build_windows_dependencies.sh` (spike → production): SDL **3.4.20**, SDL_image **3.4.10**, mixer 3.2.4, ttf 3.2.2, static codecs, zlib/libpng for FreeType, ThorVG via existing `build_thorvg.sh`, download ANGLE from the PR A release.
- `setup.py`: honor `KIVY_DEPS_ROOT` on win32 without `-Wl,-rpath`; stop requiring `kivy_deps.sdl3_dev`; on win32 without `KIVY_DEPS_ROOT`, fail with a clear message naming the script.
- Wire `.github/workflows/windows_wheels.yml` and test workflows: run the Windows deps script, set `KIVY_DEPS_ROOT`, **delvewheel repair**, drop `kivy_deps.sdl3` / `sdl3_dev` / `angle` from build/runtime deps in `pyproject.toml`.
- Put ANGLE in the wheel at the place D3 chose (fixed folder inside `kivy\`, or `kivy.libs\` via `--add-dll`, unmangled).
- `kivy/__init__.py`: add `sdl3`, `sdl3_dev`, `angle` to `_OBSOLETE_DEPS` (same pattern as gstreamer; `glew*` added in C).
- Ensure ANGLE DLLs are findable under `angle_sdl3` without `PATH` from an external package (mechanism proven in D3).
- From D3: pin SDL_image **3.4.10**; delvewheel `--add-path` the VC redist folder first (it vendors `msvcp140` from the first one on `PATH`) and `--no-mangle SDL3.dll` (Media Foundation's `GetModuleHandleW`); fix `build_thorvg.sh`'s admin-only `link.exe` rename (put MSVC's bin first on `PATH`); ship SDL's license files; make a missing ANGLE a clear `angle_sdl3` error.

**B2 — can merge with B1 or immediately after**

- Docs: `packaging-windows.rst`, installation (incl. building from source on Windows: the script + `KIVY_DEPS_ROOT`), migration, FAQ, changelog — no `pip install kivy_deps.*` for Kivy 3.
- PyInstaller hooks/tests: stop requiring `kivy_deps`; collect from `kivy.libs` / repaired layout, and collect ANGLE explicitly. D3: PyInstaller 6.22 collects `kivy.libs` on its own; ANGLE goes in the hook's `datas`; `add_dep_paths()` must skip `_OBSOLETE_DEPS`.
- Optional extras: remove the `[angle]` extra that only pulled `kivy_deps.angle`.

**Done locally (2026-12-08): `f33834bd9` on `windows-self-contained-wheels`**, one commit on top of `remove-glew` (PR C), B1 and B2 together. Beyond the spike (`d3/spike.patch`):

- **Unrepaired builds** (in place, editable, or `pip install` of the sdist) have no `kivy.libs`. `setup.py` writes `WINDOWS_DEPS_BIN` (`KIVY_DEPS_ROOT\dist\bin`, absolute) into `setupconfig.py`, and `kivy/__init__.py` passes it to `os.add_dll_directory` when there's no `kivy.libs` next to `kivy` — the Windows counterpart of the Linux/macOS rpath. (A first try copied the DLLs into `kivy\binary_deps\bin` for in-place builds only; it didn't cover sdist installs.)
- **Licenses**: the deps script collects them into `dist\licenses\<component>` (SDL3 and satellites with their vendored codecs, zlib, libpng, FreeType, HarfBuzz, plutosvg/plutovg, ANGLE, ThorVG — 23 files). `build_ext` copies them to `kivy\binary_deps\licenses` next to ANGLE; MANIFEST prunes both; the PyInstaller hook collects both.
- **Missing ANGLE**: `angle_sdl3` on Windows logs a warning naming the folder, and if window creation then fails, `die()` appends what's missing and the fixes (reinstall, `KIVY_GL_BACKEND=sdl3`, `KIVY_DEPS_ROOT` for source builds). `die()` now raises with a `str`, not `bytes`.
- **`get_isolated_env_paths()` removed** from `setup.py`: it read `kivy_deps.sdl3_dev`, and a stale copy in a non-isolated build would put its headers and import libs ahead of `KIVY_DEPS_ROOT`.
- **`build_thorvg.sh`**: puts `dirname(cl)` first on `PATH` (fails clearly without an MSVC env) instead of renaming Git's `link.exe`.
- **Deps script**: `tar --force-local` for the ANGLE archive — GNU tar reads `C:/...` (from `pwd -W`, or a Windows path) as `host:path`; the release download path had the same bug.
- **CI**: all three Windows jobs (unit tests, wheels, sdist test) build the deps tree, cache `kivy-dependencies/dist` keyed on the two scripts' hashes, and set `KIVY_DEPS_ROOT`; the ThorVG-only step and `KIVY_THORVG_*` are gone. `Generate-windows-wheels` builds into `dist-raw` and runs `delvewheel repair` with the VC redist CRT folder (from `VCToolsRedistDir`) and `--no-mangle SDL3.dll`; delvewheel is pinned `~=1.13.4` in `.ci/cicd-requirements.txt`.
- **Docs**: packaging-windows (no `kivy_deps` lines in specs; source builds), installation (Windows source build with the script; `angle`/`sdl3` selectors gone; native deps list), installation-windows (Git Bash, CMake, meson/ninja), environment (`KIVY_DEPS_ROOT` also used at run time by unrepaired builds), FAQ, and a migration section "Native libraries (Windows)".

Tested locally (Python 3.12, NVIDIA RTX 2060; deps built from scratch by the script with PR A's ANGLE archive via `KIVY_ANGLE_ARCHIVE`):

| Install | Check | Result |
|---|---|---|
| Repaired wheel (`Generate-windows-wheels`), fresh venv `[full,dev]` | DLL origins, `sdl3` and `angle_sdl3` | all from `kivy.libs` / `kivy\binary_deps\angle` |
| same | full suite, `sdl3` / `angle_sdl3` | 2316 passed, 3 failed each; the 3 need `kivy_examples` (CI installs it) and pass with it, including the PyInstaller video build |
| Unrepaired wheel (`dist-raw`, as an sdist install) | `sdl3` window, PNG decode | SDL from `kivy-dependencies\dist\bin`; `default.png` white = 255 |
| same, ANGLE folder hidden | `angle_sdl3` | warning, then the new error message |
| Editable install (`pip install -e .`, CI's unit-test path) | `sdl3` and `angle_sdl3` | SDL from the deps tree, ANGLE from `kivy\binary_deps\angle` in the source tree |

Repaired wheel: 11.96 MB (cp312, examples split out); `kivy.libs` holds `SDL3.dll` (unmangled), mangled `SDL3_image`, `SDL3_mixer`, `SDL3_ttf` and `msvcp140`.

Not yet: CI (blocked on A's `chromium-7151_rev2` release; the current `rev1` has no Windows assets), other Python versions, a clean VM.

**Rebased and retested (2026-12-23): `e3e860a6e`**, on `9d181df95` (111 commits newer). Changes since `f33834bd9`:

- **ThorVG 1.1.4 and `tools/thorvg-patches`** (from master): the patches are part of the CI cache key, or a changed patch would reuse an old build.
- **Deps script** retries downloads and `external/download.sh`, like the Linux and macOS scripts now do.
- **`test_thorvg_wrapper.py`**: the truncated-SVG test (new in master) loads `_thorvg.pyd` by path in a process that never imports `kivy`, so a repaired wheel's `msvcp140` in `kivy.libs` wasn't found. The subprocess now registers `kivy.libs`. Apps import `kivy` first and aren't affected.
- **`WINDOWS_NO_DEPS_MSG`** says the script is in Kivy's git repository (the sdist has no `tools/`).

Results (Python 3.12, wheel 12.05 MB, deps rebuilt from scratch in 321 s, wheel in 87 s):

| Check | Result |
|---|---|
| Full suite on the repaired wheel, `sdl3` / `angle_sdl3` | all 2480 collected tests ran under each; 2426 passed, 0 failed (the 2 truncated-SVG tests after the fix above) |
| Unit job's extra passes (`KIVY_SVG=resvg`, `KIVY_LOG_MODE`, `KIVY_TEST_AUDIO_REQUIRE=sdl3,gstplayer`) | pass |
| DLL origins: repaired, unrepaired and editable installs, both backends | as designed |
| Missing ANGLE; build without `KIVY_DEPS_ROOT` | clear messages |
| sdist | builds without `KIVY_DEPS_ROOT`; no `binary_deps` inside |

**CI (2026-12-24, `182126e74`, on `d42a0fce0`), with `[build wheel win]` in the title:** wheels built and tested on Python 3.11 to 3.14, full suite 2597 passed on each installed wheel and on an sdist install; unit jobs 2889 passed on each. The tag has since been taken off the title: put it back and push to build wheels again (a re-run keeps the old title).

Still not covered: a clean VM, win_arm64.

### PR D — dropped

Was: raise the Windows SDL pin from 3.4.2 to 3.4.20 once the sRGB/half-intensity issue was fixed. D3 showed the issue was SDL_image 3.4.0, so PR B ships SDL 3.4.20 with SDL_image 3.4.10 (decided 2026-12-08). Linux's pins (SDL 3.4.0, image 3.2.6) are a separate alignment, not part of this plan.

### PR E — `kivy/kivy`: `win_arm64` wheels (not driven; open to a contributor)

Not part of this plan's work (no test hardware). B and later PRs only keep it possible: no x64-only assumptions in the deps script or the wheel workflow.

- Extend `windows_wheels.yml` matrix with arm64 (`windows-11-arm` or cross), using the same deps script (D2 already built arm64 SDL in CI) and PR A’s arm64 ANGLE archive.

---

## Phase 2 — Downstream and sdk-packager

### What changes on `kivy-sdk-packager`?

Kivy 2.x gets Python 3.15 wheels, so 2.x needs new `cp315` `kivy_deps` wheels: `sdl2`/`sdl2_dev` 0.8, `glew`/`glew_dev` 0.3.1, `angle` 0.5 (Kivy 2.3.2 pins `~=0.5.0` for Python ≥ 3.14), `gstreamer`/`gstreamer_dev` 0.3.3.

**Keep and maintain (Kivy 2.x):**

- macOS **Kivy.dmg** path (`osx/`, used from kivy’s `.ci/osx_ci.sh`).
- `windows_sdl2_wheels.yml`, `windows_glew_wheels.yml`, `windows_angle_wheels.yml`, `windows_gstreamer_wheels.yml`, with their 2.x test rows; these get the 3.15 matrix entries.
- Do **not** delete the repo or the Windows tree while 2.x is supported.

**Change after Kivy master no longer installs `kivy_deps` for 3.0 (after PR B merges):**

- `windows_sdl3_wheels.yml`, `win/sdl3.py`, `win/build_sdl3.ps1` — the only Kivy-3-only parts: stop publishing `kivy_deps.sdl3` / `sdl3_dev`; disable or remove.
- `windows_angle_wheels.yml` — keep building `kivy_deps.angle` 0.5 for 2.x only; README notes Kivy 3 gets ANGLE from `angle-builder` releases.
- README Windows table — Kivy 3 bundles its libraries (`kivy/tools/build_windows_dependencies.sh`); these wheels are for Kivy 2.x.

**No functional change required for the dmg** for this project (explicitly out of scope in the notes).

Prefer **one sdk-packager PR** after B is on master: docs + retire the `sdl3` job, without breaking the 2.x jobs.

**State on 2026-12-26 (B merged):**

- sdk-packager `main` tests the `angle`, `glew` and `gstreamer` rows for Python 3.11+, and all `sdl3` rows, by building Kivy `master` from source. `master` now needs `KIVY_DEPS_ROOT` and no longer uses these packages, so those rows should fail on their next run (not run yet).
- The open kivy/kivy-sdk-packager#194 (stacked on #192 and #193) already moves `angle`, `glew` and `gstreamer` to Kivy 2.3.2. It keeps `sdl3` on `master`, so PR F has to remove those rows.
- **2026-12-31:** #192 and #193 merged. #194, #196 and #199 then showed conflicts on GitHub, though git merged them cleanly. `master` was merged up through the stack (no rebase, no file changes). Merge #194, then #196, with merge commits; then mark #199 ready. The "SDL3 wheels" jobs on #194 and #196 fail as expected (they build Kivy `master` without `KIVY_DEPS_ROOT`); #199 removes them, and a comment on both PRs says so.
- **Nightly uploads** failed with "No space left on device" from 2026-12-25; fixed 2026-12-27. The server has Windows wheels for Python 3.11 to 3.14 (17.5 MB, was 11.4 MB without SDL3 and ANGLE).

### PR G — `kivyforge`

**Tested and merged 2026-12-30 ([ElliotGarbus/kivyforge#264](https://github.com/ElliotGarbus/kivyforge/pull/264)): no code change needed**, docs only.

- Nightly wheel (`8f8be2a`), Python 3.13 and stripped 3.14 bundles, `sdl3` and `angle_sdl3`: every DLL from the bundle or Windows, with `PATH` cut down to Windows.
- An app that still pins `kivy_deps.sdl3` loads only Kivy's SDL3, with the warning.
- Deleting `kivy/binary_deps/angle` leaves the default backend working; `angle_sdl3` fails with the clear message.
- **Found:** kivyforge's guide for packaging with a Kivy development build no longer worked on Windows (plain `pip wheel`). Rewritten: dependencies script, `KIVY_DEPS_ROOT`, delvewheel; plus the nightly wheels.
- The lock fixtures and golden locks pin Kivy 2.x and stay valid. Move `windows-gate` to Kivy 3 once 3.0 is on PyPI.

Still open: a clean VM.

### PR H — `kivy/kivy`: incomplete dependencies and deep folders

[kivy/kivy#9786](https://github.com/kivy/kivy/pull/9786), merged 2026-12-31. Both problems were found while testing the kivyforge guide from scratch:

- `setup.py` accepted an incomplete `KIVY_DEPS_ROOT` and built a wheel without a window provider. `build_ext` now stops before compiling and lists the missing files. A Windows build without ThorVG now needs `USE_THORVG=0`.
- `build_windows_dependencies.sh` failed with "Filename too long" when the Kivy folder's path was longer than about 60 characters. It now turns on git's long paths for the submodule downloads, and stops at the start above 90 characters, where the compiler fails.

Not tested: the script with Windows' own long-path setting off.

kivyforge's `kivy-dev-build.md` is updated to match in [ElliotGarbus/kivyforge#265](https://github.com/ElliotGarbus/kivyforge/pull/265), merged 2026-12-31 (`5f69c8813`).

Its CI hit a flaky macOS test, `test_random_operations[sdl3-mp3]`, which was a real SDL3 audio bug: a seek just after a sound ended was reported as damaged audio. Fixed in [kivy/kivy#9787](https://github.com/kivy/kivy/pull/9787), merged 2026-12-31.

---

### PR I — `kivy/kivy`: drop the `kivy_deps` import loop

Added 2026-12-30, while reviewing [kivy/kivy#9783](https://github.com/kivy/kivy/pull/9783). Opened the same day as [kivy/kivy#9788](https://github.com/kivy/kivy/pull/9788); `master` merged in on 2026-12-31 for the audio fix. As built: `import kivy` only warns about leftover packages, `add_dep_paths()` stays but does nothing (PyInstaller's own hook calls it), and `kivy/deps` is removed. The plan it was built from:

**Why**

- `kivy/__init__.py` still imports every `kivy.deps.*` and `kivy_deps.*` package that isn't in `_OBSOLETE_DEPS`, and `add_dep_paths()` in the PyInstaller hooks does the same. Kivy 3 needs none of them.
- `_OBSOLETE_DEPS` misses `sdl2`, `sdl2_dev` and `angle_dev`, the only other `kivy_deps` packages on PyPI. Kivy 2.3.x installs `kivy_deps.sdl2` on Windows, so an environment upgraded from Kivy 2 probably still has it, and Kivy 3 imports it (from reading the code, not run).

**Change**

- `kivy/__init__.py`: replace the loop with a check that imports nothing and logs one warning for each leftover package, `sdl2` included, pointing to the migration guide.
- `add_dep_paths()`: stop importing packages and extending `sys.path`. Kivy's `hook-kivy.py` calls it; check whether PyInstaller's stock hook does too. If so, keep the function and let it do nothing.
- `kivy/deps/__init__.py`: check whether anything still needs it.
- Tests: `TestKivy2GstreamerDeps` in `test_gstplayer_policy.py` expects an unknown package (`kivy_deps.other`) to still be imported. It should expect the opposite, and cover `sdl2`.
- Migration guide: add `kivy_deps.sdl2` to the uninstall commands, and say that Kivy no longer imports `kivy_deps.*` or `kivy.deps.*` packages. An app with a private one has to import it itself, before `kivy`.

**Risk:** private `kivy_deps.*` packages stop being loaded. No others are on PyPI under `kivy-deps-*`, but private ones can't be ruled out. Fallback if reviewers want to keep the loop: only add `sdl2`, `sdl2_dev` and `angle_dev` to `_OBSOLETE_DEPS`.

**kivy/kivy#9783** guards this loop against a missing module spec ([#8255](https://github.com/kivy/kivy/issues/8255), reported with Nuitka on Kivy 2.x). PR I makes that unnecessary on master. `devel-2.3.x` has the same loop and still needs its `kivy_deps` packages, so the fix belongs there. #9783 was closed; the 2.3.x fix is [kivy/kivy#9789](https://github.com/kivy/kivy/pull/9789), open.

---

## Suggested PR / repo checklist

| # | Repo | PR | Depends on |
|---|---|---|---|
| 0 | local / spike | D3 spike + `results/D3.md` | D2 done; parallel with A and C |
| A | angle-builder | Windows builds + `chromium-7151_rev2` release | **done** |
| C | kivy | sdl3 default, remove GLEW | **merged** |
| B | kivy | In-tree Windows deps + delvewheel + obsolete deps + docs/hooks — [kivy/kivy#9708](https://github.com/kivy/kivy/pull/9708) | **merged** |
| D | kivy | ~~SDL 3.4.20 / sRGB fix~~ dropped: in B | — |
| E | kivy | win_arm64 wheels — not driven, open to a contributor | B (and A’s arm64 archive) |
| F | kivy-sdk-packager | Retire the Kivy 3 `sdl3` job; keep 2.x jobs + dmg | B on master |
| G | kivyforge | Docs + bundle test; no code change needed — [ElliotGarbus/kivyforge#264](https://github.com/ElliotGarbus/kivyforge/pull/264) | **merged** |
| H | kivy | Stop on incomplete Windows dependencies; deps script in deep folders — [kivy/kivy#9786](https://github.com/kivy/kivy/pull/9786) | **merged**; guide update [ElliotGarbus/kivyforge#265](https://github.com/ElliotGarbus/kivyforge/pull/265) **merged** |
| I | kivy | Replace the `kivy_deps` import loop with a leftover-package warning — [kivy/kivy#9788](https://github.com/kivy/kivy/pull/9788) | open |

---

## Risks (cite in PR descriptions)

- ~~**SDL 3.4.20 sRGB / half-intensity** on Windows NVIDIA (D2); mitigated by initial 3.4.2 pin.~~ D3: SDL_image 3.4.0's grayscale PNG bug; PR B pins SDL_image 3.4.10 (and SDL 3.4.20).
- **Unmangled `SDL3.dll`** (for Media Foundation): a stale `share\sdl3\bin` registered with `os.add_dll_directory` (kivyforge) could in principle supply it; not seen in D3. Follow-up: link MF to SDL3 and mangle all.
- **ANGLE Chromium toolchain** needs windows-2022 for 6943/7151; bump cadence is release-based, not every Kivy wheel build.
- **Stale `kivy_deps` in user envs / locks** — `_OBSOLETE_DEPS` + migration guide.
- **PyInstaller / kivyforge** — D3 must prove DLL discovery without package `PATH` side effects; ANGLE load-by-name is the sharp edge, and ANGLE isn’t a link dependency, so neither delvewheel nor PyInstaller picks it up on its own.
- **Format changes vs `kivy_deps.sdl3`** — gains TIFF, WebP, AIFF, CBDT emoji; drops GME (off, LGPL; no Kivy fixtures). Note in the migration guide.
- **sdk-packager dual life** — 2.x still needs Windows wheels, including new 3.15 ones; communicate clearly so nobody deletes the SDL2/glew/angle/gstreamer jobs by mistake.
