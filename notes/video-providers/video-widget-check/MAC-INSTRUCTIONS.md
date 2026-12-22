# Check the video widget fixes on macOS (AVFoundation)

Branch under test: `fix-video-widget-bugs` on `ElliotGarbus/kivy`, commit
`29ae562b3`, based on kivy/kivy master `7d053d5f7`. It fixes kivy/kivy issues
8885, 5648, 4535, 3055 and 9131. No PR is open yet.

What is untested on a Mac: `kivy/core/video/video_avfoundation.pyx` no longer
runs its own Clock timer. `VideoBase` now calls `_update()` on every Clock
frame, not 30 times a second. The file passes Cython on Windows but has not
been compiled or run.

Test only: don't change the branch, push, or post on GitHub.

## 1. Build

In the Kivy clone on the Mac (`origin` is the fork here; use the names that
clone has):

    git fetch origin fix-video-widget-bugs video-provider-notes
    git worktree add --detach ../kivy-video-bugs 29ae562b3
    git worktree add --detach ../kivy-video-notes origin/video-provider-notes
    cd ../kivy-video-bugs
    source ../env.sh        # the venv and KIVY_DEPS_ROOT
    python setup.py build_ext --inplace -j 10 > /tmp/video-bugs-build.log 2>&1
    PYTHONPATH=$PWD python -c "import kivy; print(kivy.__file__)"

The last line must print this worktree's path. If a worktree of either name
exists already, use another name, and leave the existing one alone.

## 2. Widget check (about 40 s, opens a window)

    cd ../kivy-video-bugs
    KIVY_NO_ARGS=1 PYTHONPATH=$PWD python \
        ../kivy-video-notes/notes/video-providers/video-widget-check/src/main.py \
        2>&1 | tee /tmp/video-widget-new.txt | grep -E "VCHECK|Traceback"

Keep the window visible: macOS slows down hidden windows. Expected: the INFO
line names `VideoAVFoundation` and this worktree, then `DONE pass=11 fail=0`.

On Windows (Media Foundation) this gives 11 of 11, and 1 of 11 on master.

## 3. Same check on master, for comparison

If a built master checkout is at hand, run step 2 with PYTHONPATH set to it.
Otherwise build one at `7d053d5f7` as in step 1. Most cases should fail there.
Note the frame rates of the two `9131` cases: master runs two 30 Hz timers,
which reach 60 by luck on Windows.

## 4. Tests

    cd ../kivy-video-bugs
    python -m pytest -q kivy/tests/test_video.py \
        kivy/tests/test_video_avfoundation.py kivy/tests/test_uix_videoplayer.py

For a failure, run the same test on master to see whether it is new.

## 5. By eye

Run `python examples/widgets/videoplayer.py` from the worktree with
PYTHONPATH set as above. Play, pause, resume, drag the progress bar, and let
it reach the end and play again. Look for stutter or a black picture.

If nobody is at the Mac to look at it, say so and skip this step.

## Report

- macOS version, Mac model, Python version
- the `VCHECK` lines of steps 2 and 3
- the pytest summary, with the text of any failure
- what step 5 looked like, or that it was skipped
- any compiler error or warning that names `video_avfoundation`
