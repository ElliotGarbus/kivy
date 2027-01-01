'''
Tests for :mod:`kivy.lib.skia`. They're skipped if Kivy was built without Skia.
'''

import os
import platform
import shutil
import subprocess
import sys
import threading
from os.path import dirname, join

import pytest

skia = pytest.importorskip('kivy.lib.skia')

SIZE = 300, 40


@pytest.fixture(scope='module', autouse=True)
def roboto():
    # Not kivy_data_dir: CI also runs these tests without the rest of Kivy.
    kivy_dir = dirname(dirname(dirname(skia.__file__)))
    skia.register_font(
        'Roboto', join(kivy_dir, 'data', 'fonts', 'Roboto-Regular.ttf'))


def make_text(text, color, size=16):
    paragraph = skia.Paragraph(
        text, [(len(text), skia.TextStyle('Roboto', size, color))])
    paragraph.layout()
    return paragraph


def draw(target, color, size=16):
    make_text('The quick brown fox 0123', color, size).paint(target, 5, 5)


def test_milestone_has_thread_safe_font_collection():
    # Skia made FontCollection thread-safe in milestone 158. Kivy lays out text
    # on worker threads, so it can't use an older one.
    assert skia.MILESTONE >= 158


def test_icu_data_is_found():
    skia.init_icu()


@pytest.mark.skipif(
    sys.platform != 'win32', reason='ICU data is a separate file on Windows')
def test_missing_icu_data_is_reported(tmp_path):
    from kivy.lib.skia import _skia
    # A copy of the extension without icudtl.dat next to it.
    shutil.copy(_skia.__file__, tmp_path)
    result = subprocess.run(
        [sys.executable, '-c', 'import _skia; _skia.init_icu()'],
        cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 1
    assert 'RuntimeError: Skia could not load its ICU data' in result.stderr
    assert 'icudtl.dat' in result.stderr


def test_system_fonts():
    count = skia.count_system_families()
    if sys.platform in ('win32', 'darwin', 'android', 'ios'):
        assert count > 0
    elif shutil.which('fc-list'):
        families = subprocess.run(
            ['fc-list', ':', 'family'], capture_output=True, text=True).stdout
        assert (count > 0) == bool(families.strip())


def test_new_and_resized_pixels_are_empty():
    target = skia.SkiaSurface(*SIZE)
    assert (target.width, target.height) == SIZE
    assert bytes(target) == bytes(300 * 40 * 4)
    draw(target, (1, 1, 1, 1))
    assert any(bytes(target))
    target.resize(7, 3)
    assert (target.width, target.height) == (7, 3)
    assert bytes(target) == bytes(7 * 3 * 4)


@pytest.mark.parametrize('size', [(0, 5), (5, 0), (-1, 5), (2 ** 30, 1)])
def test_invalid_size(size):
    with pytest.raises(ValueError, match='invalid size'):
        skia.SkiaSurface(*size)
    target = skia.SkiaSurface(4, 2)
    with pytest.raises(ValueError, match='invalid size'):
        target.resize(*size)
    assert (target.width, target.height) == (4, 2)


def test_clear():
    surface = skia.SkiaSurface(3, 2)
    surface.clear((1, 0.5, 0, 0.2))
    assert bytes(surface) == bytes((255, 128, 0, 51)) * 6
    surface.clear((0, 0, 1))
    assert bytes(surface) == bytes((0, 0, 255, 255)) * 6
    surface.clear((-1, 2, 0, 1))
    assert bytes(surface) == bytes((0, 255, 0, 255)) * 6
    surface.clear()
    assert bytes(surface) == bytes(24)


def test_is_empty():
    surface = skia.SkiaSurface(*SIZE)
    assert surface.is_empty
    draw(surface, (1, 1, 1, 1))
    assert not surface.is_empty
    surface.clear()
    assert surface.is_empty
    # Something could change the pixels, for as long as it has access
    view = memoryview(surface)
    assert not surface.is_empty
    surface.clear()
    assert not surface.is_empty
    view.release()
    surface.clear()
    assert surface.is_empty
    for alpha in 1, 0:
        surface.clear((1, 0, 0, alpha))
        assert not surface.is_empty
    surface.clear()
    surface.begin_text()
    surface.finish_text((1, 0, 0, 1))
    assert not surface.is_empty
    surface.resize(5, 5)
    assert surface.is_empty


def test_rows_start_at_the_top():
    surface = skia.SkiaSurface(40, 100)
    make_text('H', (1, 1, 1, 1), 20).paint(surface, 5, 5)
    half = 40 * 50 * 4
    assert any(bytes(surface)[:half])
    assert not any(bytes(surface)[half:])


def test_resize_fails_while_the_buffer_is_in_use():
    target = skia.SkiaSurface(4, 4)
    first, second = memoryview(target), memoryview(target)
    first[0] = 7
    for view in first, second:
        with pytest.raises(BufferError):
            target.resize(8, 8)
        view.release()
    assert bytes(target)[0] == 7
    target.resize(8, 8)
    assert target.width == 8


def test_buffer_keeps_the_pixels_alive():
    surface = skia.SkiaSurface(2, 1)
    surface.clear((1, 1, 1, 1))
    view = memoryview(surface)
    del surface
    assert bytes(view) == b'\xff' * 8


def test_calls_fail_while_another_thread_draws():
    surface = skia.SkiaSurface(2000, 200)
    text = make_text('busy ' * 200, (1, 1, 1, 1), 150)
    stop = threading.Event()

    def draw_until_stopped():
        while not stop.is_set():
            try:
                text.paint(surface)
            except RuntimeError:
                pass  # a call below was faster

    calls = [
        surface.clear,
        lambda: surface.resize(2000, 200),
        lambda: bytes(surface),
        lambda: draw(surface, (1, 1, 1, 1)),
        surface.begin_text,
        lambda: surface.finish_text((1, 1, 1, 1)),
    ]
    thread = threading.Thread(target=draw_until_stopped)
    thread.start()
    try:
        for call in calls:
            with pytest.raises(RuntimeError, match='in use by another thread'):
                while thread.is_alive():
                    call()
    finally:
        stop.set()
        thread.join()
    # All of it works again
    surface.clear()
    surface.begin_text()
    surface.finish_text((1, 1, 1, 1))
    calls = calls[:4]
    for call in calls:
        call()


@pytest.mark.parametrize('color', [
    (1, 1, 1, 1), (0, 0, 0, 1), (1, 0, 0, 1),
    (1, 1, 1, 0.5), (0.1, 0.5, 0.6, 0.7), (0.1, 0.5, 0.6, 0.1)])
def test_begin_text_only_changes_the_speed(color):
    surface, expected = skia.SkiaSurface(*SIZE), skia.SkiaSurface(*SIZE)
    for size in 12, 16, 30:
        surface.clear()
        surface.begin_text()
        draw(surface, color, size)
        surface.finish_text(color)
        expected.clear()
        draw(expected, color, size)
        pixels, wanted = bytes(surface), bytes(expected)
        assert any(wanted)
        for i in range(0, len(wanted), 4):
            assert abs(pixels[i + 3] - wanted[i + 3]) <= 1
            if wanted[i + 3]:
                assert pixels[i:i + 3] == wanted[i:i + 3]


def test_begin_text():
    surface = skia.SkiaSurface(*SIZE)
    with pytest.raises(RuntimeError, match='call begin_text'):
        surface.finish_text((1, 1, 1, 1))
    surface.begin_text()
    with pytest.raises(RuntimeError, match='call finish_text'):
        bytes(surface)
    surface.finish_text((0, 1, 0, 1))
    # The color is also there where nothing is visible
    assert bytes(surface) == b'\0\xff\0\0' * (SIZE[0] * SIZE[1])
    with pytest.raises(ValueError, match='not empty'):
        surface.begin_text()
    # These two also end it
    for stop in surface.clear, lambda: surface.resize(*SIZE):
        surface.clear()
        surface.begin_text()
        stop()
        assert not any(bytes(surface))


@pytest.mark.skipif(
    not sys.platform.startswith('linux'),
    reason='only Linux gets the system fonts from fontconfig')
def test_works_without_fontconfig(tmp_path):
    from kivy.lib.skia import _skia
    # The first match in the search path isn't a library, so it can't load.
    (tmp_path / 'libfontconfig.so.1').write_text('not a library')
    shutil.copy(_skia.__file__, tmp_path)
    result = subprocess.run(
        [sys.executable, '-c',
         'import _skia; _skia.init_icu(); '
         'print(_skia.count_system_families())'],
        cwd=tmp_path, env=dict(os.environ, LD_LIBRARY_PATH=str(tmp_path)),
        capture_output=True, text=True)
    assert (result.returncode, result.stdout) == (0, '0\n'), result.stderr


@pytest.mark.skipif(
    not sys.platform.startswith(('linux', 'android')),
    reason='elsewhere the system chooses the weight')
def test_white_text_is_not_much_heavier_than_black_text():
    ink = []
    for color in (1, 1, 1, 1), (0, 0, 0, 1):
        surface = skia.SkiaSurface(*SIZE)
        draw(surface, color, 12)
        ink.append(sum(bytes(surface)[3::4]))
    # 1.35 as in Windows, 1.7 with Skia's default contrast and gamma
    assert 1.2 < ink[0] / ink[1] < 1.5


@pytest.mark.skipif(
    sys.platform == 'darwin' and platform.machine() == 'x86_64',
    reason='reading a texture back is unreliable on the Intel CI machines')
def test_pixels_survive_the_upload_to_a_texture():
    pytest.importorskip(
        'kivy.graphics.texture', reason='needs the rest of Kivy',
        exc_type=ImportError)
    from kivy.core.window import Window
    from kivy.graphics.texture import Texture
    if Window is None:
        pytest.skip('needs a window')
    surface = skia.SkiaSurface(*SIZE)
    surface.clear((0.2, 0.4, 0.6, 0.5))
    draw(surface, (1, 0.5, 0, 0.7))
    texture = Texture.create(size=SIZE, colorfmt='rgba')
    texture.blit_buffer(surface, colorfmt='rgba', bufferfmt='ubyte')
    assert texture.pixels == bytes(surface)
    surface.resize(1, 1)  # the upload let go of the buffer
