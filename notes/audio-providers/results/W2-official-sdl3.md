# W2 step 5: official SDL3 binaries on Windows

Windows 11, Python 3.12, `origin/audio-sdl3-first` (M1, `fa973504d`) built
from source, GStreamer 1.28.9 wheels installed. The SDL3 DLLs were swapped in
`<venv>\share\sdl3\bin` (where `kivy_deps.sdl3` loads them from; it puts
that folder on `PATH` and registers it with `os.add_dll_directory`).
SDL3_image and SDL3_ttf stayed `kivy_deps.sdl3` 0.1.0's.

| Setup | SDL3 | SDL3_mixer | Results |
|---|---|---|---|
| `kivy_deps.sdl3` 0.1.0 (baseline) | 3.4.2 | 3.2.0 | `win-w2/` |
| Official `SDL3-3.4.20-win32-x64.zip` + `SDL3_mixer-3.2.4-win32-x64.zip` with `optional/` | 3.4.20 | 3.2.4 | `win-w2-official/` |
| The same without `optional/` | 3.4.20 | 3.2.4 | `win-w2-official/decoders-no-optional.json` |
| Official `SDL3_mixer-3.2.6-win32-x64.zip` (released 2026-11-30) with `optional/` | 3.4.20 | 3.2.6 | `win-w2-official-326/` |

Each folder has `probe.json` (`format_probe.py`) and `decoders.json`
(`tools/sdl3_dlls.py`: decoders plus the DLL files actually loaded).

## Decoders

- 0.1.0: WAV, VORBIS, STBVORBIS, OPUS, FLAC, DRFLAC, WAVPACK, GME, XMP, VOC,
  AIFF, AU, MPG123, DRMP3 (+ SINEWAVE, RAW).
- Official 3.2.4 and 3.2.6: WAV, STBVORBIS, OPUS, DRFLAC, WAVPACK, GME, XMP,
  VOC, AIFF, AU, DRMP3 (+ SINEWAVE, RAW). No libvorbis, libFLAC or mpg123.
  TIMIDITY isn't listed by either build at runtime (the Mac's list of the
  zip's decoders included it; the mixer drops it when it finds no
  instrument configuration).
- Without `optional/`: OPUS, WAVPACK, GME and XMP disappear; the rest stay.
  `SoundSDL3.extensions()` follows (no `opus`, `wv`, tracker or game-music
  extensions).

`sdl3` claims the same extensions with 3.2.4 and 3.2.6: `aif`, `aiff`,
`au`, `flac`, `mp3`, `oga`, `ogg`, `opus`, `voc`, `wav`, `wv`, the tracker
formats (`mod`, `xm`, `it`, `s3m`...) and the game-music formats (`spc`,
`nsf`, `vgm`...). No "Unrecognized audio decoder" warning.

## Playback (M1, official DLLs)

- `short1.aiff`: `sdl3` by default, `length` 1.0, plays to 1.0 (M1's
  version check enables AIFF; with 0.1.0 it's unclaimed, `length` -0.001).
- `short1.flac`: plays to 1.0 (dr_flac). With 0.1.0's libFLAC it stops at
  0.914 (the missing last block, W1).
- `short1.mp3`: dr_mp3, `length` 1.032 (`tone10.mp3` 10.032) instead of
  mpg123's 1.0; plays to 1.0.
- `short1.ogg` (stb_vorbis), `short1.opus`, `short1.wav`: play to 1.0.
- A 7.68 s 4-channel MOD (`tools/make_mod.py`): `length` 7.68, plays to
  the end, with 0.1.0 and with the official DLLs.
- Bad files change with the decoders: `damaged.flac` now starts and stops
  at once (libFLAC refused to play it), `damaged.ogg` no longer starts,
  `damaged.aiff` and `notaudio.aiff` now go to `sdl3`. All are S4's
  business (`sdl3` doesn't raise at load yet).
- The probe opens a Kivy window, so the window, `img_sdl3` and `text_sdl3`
  ran on SDL3 3.4.20 with 0.1.0's SDL3_image and SDL3_ttf: no problems.
- 3.2.6 against 3.2.4: identical `sdl3` results for every fixture.

## Packaging findings

1. **Optional DLLs are found only through the normal Windows search
   (`PATH`, the exe's folder, the current folder).** With the folder holding
   `SDL3_mixer.dll` and the optional DLLs removed from `PATH` (and still
   registered with `os.add_dll_directory`), OPUS, WAVPACK, XMP and GME
   don't load, even when the DLLs sit next to `SDL3_mixer.dll`. The same
   with the optional DLLs in their own folder registered with
   `os.add_dll_directory`. On `PATH` they load
   (`tools/sdl3_optional_dll_search.py`). A wheel that ships them must put
   their folder on `PATH`, as `kivy_deps.sdl3` and Kivy's startup do now; a
   PyInstaller app finds them in its own folder.
2. **DLL name clashes with GStreamer.** With 0.1.0, SDL3_mixer loaded
   `FLAC-8.dll`, `ogg-0.dll`, `opus-0.dll`, `vorbis-0.dll` and
   `vorbisfile-3.dll` from `gstreamer_plugins_libs\bin`, not from
   `kivy_deps.sdl3`'s folder, because the names are the same and
   GStreamer's folder was earlier in the search. The official zip's names
   (`libogg-0.dll`, `libopus-0.dll`, `libopusfile-0.dll`,
   `libwavpack-1.dll`, `libxmp.dll`, `libgme.dll`) don't clash with
   GStreamer 1.28.9's: every DLL came from the SDL3 folder.
3. **What a wheel must ship to keep today's formats:** `SDL3.dll`,
   `SDL3_mixer.dll`, and from `optional/`: `libopus-0.dll`,
   `libopusfile-0.dll`, `libogg-0.dll` (opus), `libwavpack-1.dll` (wv),
   `libxmp.dll` (tracker), `libgme.dll` (game music), plus their
   `LICENSE.*.txt`. The `win32-x64` zips have no import libraries or
   headers; building Kivy needs `SDL3-devel-3.4.20-VC.zip` and
   `SDL3_mixer-devel-3.2.4-VC.zip` (both published, with arm64 and x86
   builds too).
4. MIDI: neither build plays it as shipped (no TIMIDITY decoder at
   runtime); `SoundSDL3` ignores TIMIDITY anyway.
