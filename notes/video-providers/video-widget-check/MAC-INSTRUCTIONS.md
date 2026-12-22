# Check the video widget fixes on macOS and iOS (AVFoundation)

Branch under test: `test-video-fixes-with-avplayer` on `ElliotGarbus/kivy`,
commit `2f7749cc7`. It is a throwaway merge, never to become a PR, of:

- `fix-video-widget-bugs` (`93749cdb9`, on kivy/kivy master `7d053d5f7`):
  kivy/kivy issues 8885, 5648, 4535, 3055 and 9131. No PR is open yet.
- kivy/kivy PR 9574 (`4f770a9ef`) and PR 9577 (`410bb85e7`): the pending
  `avplayer` audio work for macOS and iOS.

The AVFoundation *video* provider is on master already, and neither PR touches
it. They meet in two places: a sound and a video playing together, and on iOS
the audio session category, which `avplayer` now sets.

The merge had one conflict, in `kivy/tests/test_audio_behavior.py`. PR 9577's
stream cases (`http-mp3`) were added to the formats that always run.

The first Mac run (`29ae562b3`) compiled and played, but `loaded` was set with
a duration of 0 in 21 of 80 loads. The branch now has the `isReady()` check
that run suggested, in `video_avfoundation.pyx` and its `.mm`/`.h`. It passes
Cython on Windows but has not been compiled or run.

Test only: don't change the branches, push, or post on GitHub.

## 1. Build

In the Kivy clone on the Mac (`origin` is the fork here; use the names that
clone has):

    git fetch origin test-video-fixes-with-avplayer video-provider-notes audio-provider-notes
    git worktree add --detach ../kivy-video-combo 2f7749cc7
    git worktree add --detach ../kivy-video-notes origin/video-provider-notes
    cd ../kivy-video-combo
    source ../env.sh        # the venv and KIVY_DEPS_ROOT
    python setup.py build_ext --inplace -j 10 > /tmp/video-combo-build.log 2>&1
    PYTHONPATH=$PWD python -c "import kivy; print(kivy.__file__)"

The last line must print this worktree's path. If a worktree of either name
exists already, use another name, and leave the existing one alone. If an
older check already built `29ae562b3`, keep its results and report them too.

## 2. Widget check on macOS (under a minute, opens a window)

    cd ../kivy-video-combo
    KIVY_NO_ARGS=1 PYTHONPATH=$PWD python \
        ../kivy-video-notes/notes/video-providers/video-widget-check/src/main.py \
        2>&1 | tee /tmp/video-widget-combo.txt | grep -E "VCHECK|Traceback"

Keep the window visible: macOS slows down hidden windows. Expected: the INFO
line names `VideoAVFoundation` and this worktree, then `DONE pass=13 fail=0`.
The last check plays an `avplayer` sound while a video plays; it needs PR 9574
(`pause()`), and it is quietly audible.

The other 12 checks pass on Windows (Media Foundation) and on a Pixel 8a.
Master passes 1 of 11 on Windows and 3 of 12 on the Pixel.

The zero duration was intermittent, so run this step three times, and report
every `3055_many_loads` line (25 loads each). Also play one HLS stream, such as
https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8, in a `Video` widget: it must
still reach `loaded`, since the first frame now waits for `isReady()`.

## 3. Same check on master, for comparison

Run step 2 with PYTHONPATH set to a built checkout of master `7d053d5f7` (build
one as in step 1 if there is none). Most cases should fail. Note the frame
rates of the two `9131` cases. The first Mac run already has master's results; it
only needs repeating for `3055_many_loads`, so this step is optional.

## 4. Tests

    cd ../kivy-video-combo
    python -m pytest -q kivy/tests/test_video.py \
        kivy/tests/test_video_avfoundation.py kivy/tests/test_uix_videoplayer.py
    python -m pytest -q kivy/tests/test_audio_avplayer.py \
        kivy/tests/test_audio_contracts.py kivy/tests/test_audio_behavior.py

For a failure, run the same test on master, or for an audio test on the PR's
own branch, to see whether the combination causes it.

## 5. iOS

Build the device and Simulator wheels from the worktree of step 1 the way
`notes/audio-providers/PLAN-MAC.md` (branch `audio-provider-notes`) describes,
with `video-combo` as the short name. Then:

    cd ../kivy-video-notes/notes/video-providers/video-widget-check/ios
    ./prepare.sh <path to>/ios-build/wheelhouse-video-combo <audio notes checkout> <path to>/kivy-video-combo
    $KF lock -p ios
    $KF run -p ios --device --destination <the iPhone's UDID, see PLAN-MAC.md>

If `prepare.sh` needs a change, make it in a copy
and say what you changed. Expected: `DONE pass=13 fail=0` in the run log.

If the iPhone isn't connected, use the Simulator and say so. Frame rates and
the audio session aren't meaningful there.

## 6. By eye and ear

Run `python examples/widgets/videoplayer.py` from the worktree with PYTHONPATH
set as above. Play, pause, resume, drag the progress bar, let it reach the end
and play again. Look for stutter or a black picture, and listen for the sound.

If nobody is at the Mac, say so and skip this step.

## Report

- macOS version, Mac model, Python version; iOS version and device
- the `VCHECK` lines of steps 2, 3 and 5
- the pytest summaries, with the text of any failure
- what step 6 looked and sounded like, or that it was skipped
- any compiler error or warning that names `video_avfoundation`
