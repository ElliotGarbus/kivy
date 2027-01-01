'''
Tests for the fonts and paragraphs of :mod:`kivy.lib.skia`. They're skipped if
Kivy was built without Skia.
'''

import shutil
import subprocess
import sys
import threading
from os.path import dirname, join

import pytest

skia = pytest.importorskip('kivy.lib.skia')

# Not kivy_data_dir: CI also runs these tests without the rest of Kivy.
FONTS = join(dirname(dirname(dirname(skia.__file__))), 'data', 'fonts')
ROBOTO = [
    join(FONTS, 'Roboto-{}.ttf'.format(style))
    for style in ('Regular', 'Italic', 'Bold', 'BoldItalic')]
EMOJI = join(
    dirname(__file__), 'text_fixtures', 'fonts', 'NotoColorEmoji-Subset.ttf')

# In no font, because it's for private use
MISSING = '\U0010fffd'


@pytest.fixture(scope='module', autouse=True)
def fonts():
    skia.register_font('Roboto', *ROBOTO)
    skia.register_font('Regular only', ROBOTO[0])
    skia.register_font('DejaVu', join(FONTS, 'DejaVuSans.ttf'))


def style(font='Roboto', size=20, color=(0, 0, 0, 1), **kwargs):
    return skia.TextStyle(font, size, color, **kwargs)


def layout(text, width=None, text_style=None, **kwargs):
    paragraph = skia.Paragraph(
        text, [(len(text), text_style or style())], **kwargs)
    paragraph.layout(width)
    return paragraph


def pixels(paragraph, size=(400, 80), pos=(10, 10), **kwargs):
    # Only the alpha
    surface = skia.SkiaSurface(*size)
    paragraph.paint(surface, *pos, **kwargs)
    return bytes(surface)[3::4]


def draw(text, **kwargs):
    return pixels(layout(text, text_style=style(**kwargs)))


# Fonts

def test_styles_use_their_own_files():
    text = 'Sphinx of black quartz 0123'
    found = []
    for path, italic, weight in zip(
            ROBOTO, (False, True, False, True), (400, 400, 700, 700)):
        skia.register_font(path, path)
        found.append(draw(text, italic=italic, weight=weight))
        # The same as the file on its own: not imitated on top of that
        assert found[-1] == draw(text, font=path)
    assert len(set(found)) == 4


@pytest.mark.parametrize('weight, same_as', [
    (100, 400), (300, 400), (500, 400), (600, 700), (900, 700)])
def test_other_weights_use_the_nearest_file(weight, same_as):
    assert draw('weight', weight=weight) == draw('weight', weight=same_as)


def test_app_decides_which_file_is_bold_or_italic():
    # Kivy uses the files that an app names, whatever style they say they have
    skia.register_font('all the same', *[ROBOTO[0]] * 4)
    regular = draw('regular')
    for kwargs in {'weight': 700}, {'italic': True}:
        assert draw('regular', font='all the same', **kwargs) == regular


def test_styles_without_a_file_are_imitated():
    found = [
        draw('one file', font='Regular only', weight=weight, italic=italic)
        for weight in (400, 700) for italic in (False, True)]
    assert len(set(found)) == 4
    if sys.platform not in ('darwin', 'ios'):
        # Apple's systems make regular text heavier, but not the imitated bold
        assert sum(found[2]) > 1.1 * sum(found[0])


def test_bold_italic_without_a_file_is_a_slanted_bold():
    skia.register_font('no bold italic', *ROBOTO[:3])
    found = draw('bold italic', font='no bold italic', weight=700, italic=True)
    assert found not in (
        draw('bold italic', weight=700), draw('bold italic', italic=True))
    assert sum(found) > 1.1 * sum(draw('bold italic', italic=True))


def test_registering_a_name_again_only_affects_new_styles():
    skia.register_font('changing', ROBOTO[0])
    old = style('changing')
    paragraph = layout('changing', text_style=old)
    before = pixels(paragraph)
    skia.register_font('changing', ROBOTO[2])
    paragraph.layout(300)
    assert pixels(paragraph) == before
    assert pixels(layout('changing', text_style=old)) == before
    assert draw('changing', font='changing') == draw('changing', weight=700)


def test_replaced_font_file_is_loaded_again(tmp_path):
    path = tmp_path / 'f\xf6nt \u5b57.ttf'
    shutil.copy(ROBOTO[0], path)
    skia.register_font('file', path)
    assert draw('file', font='file') == draw('file')
    path.unlink()
    shutil.copy(ROBOTO[1], path)
    skia.register_font('file', path)
    assert draw('file', font='file') == draw('file', italic=True)


def test_unusable_fonts(tmp_path):
    with pytest.raises(FileNotFoundError):
        skia.register_font('bad', tmp_path / 'missing.ttf')
    path = tmp_path / 'text.ttf'
    path.write_text('not a font')
    with pytest.raises(ValueError, match='could not load the font .*text.ttf'):
        skia.register_font('bad', path)
    with pytest.raises(ValueError, match="there is no font called 'bad'"):
        style('bad')


@pytest.mark.skipif(
    sys.platform in ('android', 'ios'), reason='needs another process')
def test_system_fonts_load_only_for_a_missing_character():
    # Loading them takes time and memory that most apps don't have to spend
    from kivy.lib.skia import _skia
    code = '''if True:
        import sys
        sys.path.insert(0, sys.argv[1])
        import _skia as skia
        skia.register_font('Roboto', *sys.argv[2:])
        styles = [
            skia.TextStyle('Roboto', 20, weight=weight, italic=italic)
            for weight in (400, 700) for italic in (False, True)]

        def show(text):
            paragraph = skia.Paragraph(
                text, [(len(text), styles[0])] +
                [(0, style) for style in styles[1:]], strut=styles[1])
            paragraph.layout(100)
            paragraph.has_color_glyphs
            paragraph.paint(skia.SkiaSurface(100, 100))
            return paragraph.missing_characters

        # Characters without a glyph of their own don't need another font
        for text in ('', 'Text to wrap, 0123', 'a\\tb\\r\\nc\\x00',
                     'a\\u00ad\\u200b\\u200d\\u200e\\u202a\\u2060\\ufe0f\\ufeff'):
            assert show(text) == ''
            assert not skia.uses_system_fonts(), ascii(text)
        assert show('a\\U0010fffdb') == '\\U0010fffd'
        assert skia.uses_system_fonts()
        '''
    result = subprocess.run(
        [sys.executable, '-c', code, dirname(_skia.__file__), *ROBOTO],
        capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_missing_characters():
    assert layout('all there').missing_characters == ''
    # Skia caches layouts, so ask twice
    for _ in range(2):
        text = 'a{0}b{0}\U0010fffc'.format(MISSING)
        assert layout(text).missing_characters == '\U0010fffc' + MISSING


@pytest.mark.skipif(
    sys.platform not in ('darwin', 'ios'), reason='others can load it')
def test_font_with_only_bitmaps():
    with pytest.raises(ValueError, match='only have bitmaps'):
        skia.register_font('emoji', EMOJI)


def test_color_glyphs():
    if sys.platform in ('darwin', 'ios'):
        # The one of the system
        paragraph = layout('\U0001f600')
    else:
        skia.register_font('emoji', EMOJI)
        paragraph = layout('\U0001f600', text_style=style('emoji'))
    assert paragraph.missing_characters == ''
    assert paragraph.has_color_glyphs
    assert not layout('text').has_color_glyphs
    surface = skia.SkiaSurface(60, 40)
    paragraph.paint(surface, 10, 5)
    found = bytes(surface)
    # Yellow
    assert any(
        found[i] > 200 and found[i + 1] > 150 and found[i + 2] < 100
        for i in range(0, len(found), 4))


# Styles

@pytest.mark.parametrize('kwargs', [
    {'size': 21}, {'letter_spacing': 3}, {'baseline_shift': 6},
    {'underline': True}, {'strikethrough': True}, {'antialias': False},
    {'features': {'liga': 0}}, {'features': {'smcp': 1}}],
    ids=str)
def test_style_changes_the_text(kwargs):
    # In both orders, because Skia caches layouts
    plain = draw('office')
    styled = draw('office', **kwargs)
    assert styled != plain
    assert draw('office') == plain
    assert draw('office', **kwargs) == styled


def test_text_without_antialiasing():
    assert set(draw('office', antialias=False)) == {0, 255}


def test_language_chooses_the_form_of_a_letter():
    # This letter looks different in Serbian
    letter = '\u0431'
    assert draw(letter, font='DejaVu', language='sr') != \
        draw(letter, font='DejaVu', language='ru')


@pytest.mark.parametrize('args, kwargs, error', [
    (('Roboto', 0), {}, 'invalid font size'),
    (('Roboto', float('nan')), {}, 'invalid font size'),
    (('Roboto', 9), {'hinting': 'some'}, 'invalid hinting'),
    (('Roboto', 9), {'features': {'lig': 1}}, 'invalid font feature')])
def test_invalid_style(args, kwargs, error):
    with pytest.raises(ValueError, match=error):
        skia.TextStyle(*args, **kwargs)


# Layout

@pytest.mark.parametrize('text, width, max_lines, lines, truncated', [
    ('', None, 0, [(0, 0, 0, True)], False),
    ('ab', None, 0, [(0, 2, 2, True)], False),
    ('ab ', None, 0, [(0, 3, 2, True)], False),
    ('  ', None, 0, [(0, 2, 0, True)], False),
    ('\n', None, 0, [(0, 0, 0, True), (1, 1, 1, True)], False),
    ('a\n', None, 0, [(0, 1, 1, True), (2, 2, 2, True)], False),
    ('a\n\nb', None, 0,
     [(0, 1, 1, True), (2, 2, 2, True), (3, 4, 4, True)], False),
    ('a\n\n', None, 0,
     [(0, 1, 1, True), (2, 2, 2, True), (3, 3, 3, True)], False),
    ('a\u2028\u2028', None, 0,
     [(0, 1, 1, True), (2, 2, 2, True), (3, 3, 3, True)], False),
    ('one two  three', 60, 0,
     [(0, 4, 3, False), (4, 9, 7, False), (9, 14, 14, True)], False),
    ('one two\n', 60, 0,
     [(0, 4, 3, False), (4, 7, 7, True), (8, 8, 8, True)], False),
    ('a\nb\nc', None, 2, [(0, 1, 1, True), (2, 3, 3, True)], True),
    ('a\n\nc', None, 2, [(0, 1, 1, True), (2, 2, 2, True)], True),
    ('a\n\n', None, 2, [(0, 1, 1, True), (2, 2, 2, True)], True),
    ('a\nb', None, 2, [(0, 1, 1, True), (2, 3, 3, True)], False),
    # Each of these letters is two UTF-16 units and four UTF-8 bytes
    ('\U0001f600\U0001f600 \U0001f600\n\xe4', None, 0,
     [(0, 4, 4, True), (5, 6, 6, True)], False),
])
def test_which_text_is_in_which_line(text, width, max_lines, lines, truncated):
    paragraph = layout(text, width, max_lines=max_lines)
    assert [tuple(line[:4]) for line in paragraph.lines] == lines
    assert paragraph.truncated == truncated


@pytest.mark.parametrize('size', [9, 10.5, 15, 20, 33.3])
@pytest.mark.parametrize('line_height', [0.8, 1, 1.5])
def test_lines_are_on_whole_pixels(size, line_height):
    paragraph = layout(
        'one\ntwo\n\nfour', text_style=style(size=size),
        line_height=line_height)
    top = 0
    for line in paragraph.lines:
        assert type(line.height) is type(line.baseline) is int
        assert line.top == top
        top += line.height
    assert paragraph.height == top
    assert len({line[5:7] for line in paragraph.lines}) == 1
    natural = layout('one', text_style=style(size=size)).height
    # Roboto asks for 1.17
    assert size * 1.17 - 1 < natural < size * 1.18 + 2
    assert line.height == int(natural * line_height)


@pytest.mark.parametrize('spacing', [0, 7, -3, -100])
def test_line_spacing(spacing):
    paragraph = layout('one\ntwo\n\nfour', line_spacing=spacing)
    height = layout('one').height
    step = max(1, height + spacing)
    assert [line.top for line in paragraph.lines] == [
        0, step, 2 * step, 3 * step]
    assert {line.height for line in paragraph.lines} == {height}
    assert paragraph.height == 3 * step + height


def test_wrapped_last_line_is_not_a_hard_break():
    paragraph = layout('one two three', 50, max_lines=1)
    assert paragraph.truncated and not paragraph.lines[0].hard_break
    paragraph = layout('one\ntwo', max_lines=1)
    assert paragraph.truncated and paragraph.lines[0].hard_break


def test_empty_text_is_as_high_as_a_letter():
    empty, letter = [
        layout(text, text_style=style(size=33)) for text in ('', 'a')]
    assert empty.height == letter.height
    assert empty.lines[0][5:7] == letter.lines[0][5:7]
    assert empty.width == empty.min_width == empty.max_width == 0
    assert not any(pixels(empty))


def test_widths():
    space = layout('a a').width - 2 * layout('a').width
    line, = layout('a  ').lines
    assert line.width == pytest.approx(layout('a').width, abs=0.1)
    assert line.full_width == pytest.approx(line.width + 2 * space, abs=0.1)

    text = 'one two three four'
    paragraph = layout(text, 70)
    assert len(paragraph.lines) > 1
    assert all(line.full_width <= 70 for line in paragraph.lines)
    assert paragraph.width == max(
        line.full_width for line in paragraph.lines)
    assert paragraph.min_width == pytest.approx(layout('three').width, abs=0.1)
    assert paragraph.max_width == pytest.approx(layout(text).width, abs=0.1)

    # The same paragraph with other widths
    paragraph.layout()
    assert len(paragraph.lines) == 1
    paragraph.layout(0)
    assert len(paragraph.lines) > 4
    assert paragraph.lines[-1].end == len(text)


def test_long_word_is_broken():
    paragraph = layout('Donaudampfschifffahrt', 60)
    assert len(paragraph.lines) > 1
    assert all(0 < line.width <= 60 for line in paragraph.lines)


def test_justify():
    paragraph = layout('one two three four five six', 120, justify=True)
    *lines, last = paragraph.lines
    assert lines
    for line in lines:
        assert line.width == pytest.approx(120, abs=0.1)
    assert last.width < 110


@pytest.mark.parametrize('rtl', [False, True])
def test_justify_needs_a_width(rtl):
    text = 'one two three\nfour'
    paragraph = layout(text, justify=True, rtl=rtl)
    plain = layout(text)
    assert paragraph.lines == plain.lines
    assert pixels(paragraph) == pixels(plain)
    # And back
    paragraph.layout(90)
    assert paragraph.lines[0].width == pytest.approx(90, abs=0.1)
    paragraph.layout()
    assert paragraph.lines == plain.lines


def test_ellipsis():
    paragraph = layout(
        'one two three four', 90, max_lines=1, ellipsis='\u2026')
    assert paragraph.truncated
    line, = paragraph.lines
    assert line.end < 18
    assert line.width <= 90
    plain = layout('one two three four', 90, max_lines=1)
    assert pixels(paragraph) != pixels(plain)


@pytest.mark.parametrize('rtl', [False, True])
@pytest.mark.parametrize('text', [
    'one two three four', '\u05e9\u05dc\u05d5\u05dd ' * 4])
def test_width_includes_the_ellipsis(text, rtl):
    paragraph = layout(text, 110, style('DejaVu'), max_lines=1, rtl=rtl,
                       ellipsis='\u2026')
    assert paragraph.truncated
    mask = pixels(paragraph)
    right = max(x for x in range(400) if any(mask[x::400])) + 1 - 10
    # There can be a space at the end, next to the ellipsis
    assert right - 1 <= paragraph.width <= min(right + 8, 110)
    assert paragraph.width == paragraph.lines[0].width


def test_direction_of_the_paragraph():
    # Two Hebrew letters, then two Latin ones
    text = '\u05d0\u05d1 ab'
    left, right = [
        layout(text, text_style=style('DejaVu'), rtl=rtl)
        for rtl in (False, True)]
    assert left.width == pytest.approx(right.width, abs=0.1)
    assert pixels(left) != pixels(right)


def test_strut_makes_all_lines_equally_high():
    def heights(**kwargs):
        text = 'small\nBIG\nsmall'
        paragraph = skia.Paragraph(
            text, [(6, style()), (4, style(size=40)), (5, style())], **kwargs)
        paragraph.layout()
        return [line.height for line in paragraph.lines]

    first, second, third = heights()
    assert first == third < second
    assert heights(strut=style(size=30)) == 3 * [
        layout('a', text_style=style(size=30)).height]


@pytest.mark.parametrize('align', [
    'above', 'below', 'top', 'middle', 'bottom', 'baseline'])
def test_placeholder(align):
    space = skia.Placeholder(50, 60, align, baseline=20)
    paragraph = skia.Paragraph(
        'a\ufffcb', [(1, style()), (1, space), (1, style())])
    paragraph.layout()
    assert paragraph.width == pytest.approx(layout('a').width +
                                            layout('b').width + 50, abs=0.2)
    line, = paragraph.lines
    assert line.end == 3
    assert line.height >= 60
    assert paragraph.missing_characters == ''
    if align in ('above', 'below', 'baseline'):
        above = {'above': 60, 'below': 0, 'baseline': 20}[align]
        assert line.baseline == max(above, layout('a').lines[0].baseline)


@pytest.mark.parametrize('width', [30, 50])
def test_spaces_between_a_placeholder_and_a_long_word(width):
    # Every character is in a line, also if the placeholder is wider than that
    text = '\ufffc  incomprehensible'
    paragraph = skia.Paragraph(
        text, [(1, skia.Placeholder(40, 10)), (len(text) - 1, style())])
    paragraph.layout(width)
    lines = paragraph.lines
    assert len(lines) > 2
    assert lines[0].start == 0 and lines[-1].end == len(text)
    for line, after in zip(lines, lines[1:]):
        assert line.end == after.start


@pytest.mark.parametrize('text, runs, error', [
    ('ab', [1], 'the runs have 1 characters, but the text 2'),
    ('ab', [3], 'the runs have 3 characters, but the text 2'),
    ('ab', [3, -1], 'negative length'),
    ('ab', [], 'the runs have 0 characters'),
    ('', [], 'at least one run')])
def test_invalid_runs(text, runs, error):
    with pytest.raises(ValueError, match=error):
        skia.Paragraph(text, [(length, style()) for length in runs])


def test_other_invalid_arguments():
    with pytest.raises(ValueError, match='one U.FFFC'):
        skia.Paragraph('ab', [(1, style()), (1, skia.Placeholder(1, 1))])
    with pytest.raises(TypeError):
        skia.Paragraph('ab', [(2, None)])
    with pytest.raises(ValueError, match='invalid line height'):
        layout('a', line_height=0)
    with pytest.raises(ValueError, match='invalid alignment'):
        skia.Placeholder(1, 1, 'left')
    with pytest.raises(ValueError, match='invalid placeholder size'):
        skia.Placeholder(-1, 1)


def test_layout_is_needed_first():
    paragraph = skia.Paragraph('a', [(1, style())])
    for use in (lambda: paragraph.lines, lambda: paragraph.height,
                lambda: pixels(paragraph)):
        with pytest.raises(RuntimeError, match='layout'):
            use()


# Painting

@pytest.mark.parametrize('line_height', [1, 1.4])
def test_lines_painted_apart_equal_the_whole_text(line_height):
    paragraph = layout(
        'one two  three\nfour five\n\nsix', 90,
        style(underline=True, strikethrough=True), line_height=line_height)
    lines = paragraph.lines
    assert len(lines) == 5
    whole = pixels(paragraph, (120, paragraph.height), (5, 0))
    apart = [
        pixels(paragraph, (120, line.height), (5, 0), start=i, stop=i + 1)
        for i, line in enumerate(lines)]
    assert whole == b''.join(apart)
    assert [any(line) for line in apart] == [True] * 3 + [False, True]
    top = lines[2].top
    assert whole[120 * top:] == pixels(
        paragraph, (120, paragraph.height - top), (5, 0), start=2)
    assert not any(pixels(paragraph, start=5))


def test_offsets():
    paragraph = layout('one\ntwo', text_style=style(underline=True))
    height = paragraph.lines[0].height
    found = pixels(paragraph, (100, 2 * height), (5, 0), offsets=[0, 30])
    apart = [
        pixels(paragraph, (100, height), (x, 0), start=i, stop=i + 1)
        for i, x in enumerate((5, 35))]
    assert found == b''.join(apart)
    with pytest.raises(ValueError, match='1 offsets for 2 lines'):
        pixels(paragraph, offsets=[0])


def rows_with_ink(paragraph):
    size = 200, paragraph.height + 20
    data = pixels(paragraph, size, (10, 10))
    return [
        i // 200 - 10 for i in range(0, len(data), 200)
        if any(data[i:i + 200])]


@pytest.mark.parametrize('strut', [None, 'DejaVu'])
@pytest.mark.parametrize('size', [9, 10.5, 12.3, 15, 20, 33.3])
def test_letters_are_where_the_metrics_say(size, strut):
    kwargs = {'strut': style(strut, size=size)} if strut else {}
    paragraph = layout('HHH', text_style=style(size=size), **kwargs)
    # The letters end at the baseline
    assert rows_with_ink(paragraph)[-1] == paragraph.lines[0].baseline - 1
    # Nothing is outside the line
    paragraph = layout('gjpqy', text_style=style(size=size), **kwargs)
    rows = rows_with_ink(paragraph)
    assert rows[0] >= 0
    assert rows[-1] < paragraph.height


@pytest.mark.parametrize('shifts', [
    (0, 5), (5, 0), (0, -9), (-9, 0), (-1, 0, 1), (4, 5), (-9, -8), (1,)])
@pytest.mark.parametrize('line_height', [1, 1.5])
def test_baseline_ignores_shifted_text(shifts, line_height):
    runs = [(1, style(baseline_shift=shift)) for shift in shifts]
    paragraph = skia.Paragraph('H' * len(runs), runs, line_height=line_height)
    paragraph.layout()
    assert rows_with_ink(paragraph)[-1] == \
        paragraph.lines[0].baseline - 1 + max(shifts)


def test_baseline_with_shifted_text_in_wrapped_lines():
    # Letters of two and three UTF-8 bytes before the shifted ones
    text = '\xe4\u20ac H H H\nHH'
    runs = [(3, style()), (2, style(baseline_shift=4)),
            (4, style(baseline_shift=-6)), (2, style(baseline_shift=5))]
    paragraph = skia.Paragraph(text, runs)
    paragraph.layout(30)
    lines = paragraph.lines
    assert len(lines) == 5
    for i, shift in enumerate((None, 4, -6, -6, 5)):
        if shift is not None:
            data = pixels(paragraph, (50, 80), (5, 10), start=i, stop=i + 1)
            bottom = max(j // 50 for j, value in enumerate(data) if value) - 10
            assert bottom == lines[i].baseline - 1 + shift


def test_underline_is_one_sharp_line():
    paragraph = layout('HHH', text_style=style(underline=True))
    size = 60, paragraph.height
    baseline = paragraph.lines[0].baseline
    below = pixels(paragraph, size, (5, 0))[60 * baseline:]
    assert set(below) == {0, 255}
    assert sum(
        any(below[i:i + 60]) for i in range(0, len(below), 60)) == 1


def test_outline_is_behind_the_text():
    paragraph = layout('outline')
    plain, both = skia.SkiaSurface(100, 40), skia.SkiaSurface(100, 40)
    paragraph.paint(plain, 10, 5)
    paragraph.paint(both, 10, 5, outline_width=2, outline_color=(1, 0, 0, 1))
    plain, both = bytes(plain), bytes(both)
    red = 0
    for i in range(0, len(plain), 4):
        if plain[i + 3] == 255:
            assert both[i:i + 4] == plain[i:i + 4]
        red += both[i:i + 4] == b'\xff\0\0\xff'
    assert red > 100
    surface = skia.SkiaSurface(100, 40)
    surface.begin_text()
    with pytest.raises(ValueError, match='an outline is a second color'):
        paragraph.paint(surface, outline_width=1)


def rgba(paragraph, size, pos, **kwargs):
    surface = skia.SkiaSurface(*size)
    paragraph.paint(surface, *pos, **kwargs)
    data = bytes(surface)
    return [tuple(data[i:i + 4]) for i in range(0, len(data), 4)]


def colors_beside_ink(found, size):
    # The colors of the transparent pixels that touch one that isn't
    width, height = size
    colors = []
    for i, pixel in enumerate(found):
        if pixel[3]:
            continue
        row, column = divmod(i, width)
        if any(found[r * width + c][3]
               for r in range(max(row - 1, 0), min(row + 2, height))
               for c in range(max(column - 1, 0), min(column + 2, width))):
            colors.append(pixel[:3])
    return colors


@pytest.mark.parametrize('pos', [(4, 4), (-3, -5), (30, 12)])
@pytest.mark.parametrize('kwargs', [
    {}, {'outline_width': 2, 'outline_color': (0, 1, 0, 1)}])
def test_transparent_pixels_have_the_color_of_the_text_beside_them(pos, kwargs):
    # A scaled texture mixes each pixel with those next to it. Transparent ones
    # must not add a color that isn't there, such as black.
    first = 'gypsy j '
    second = 'j \u05d0\u05d1'
    paragraph = skia.Paragraph(first + second, [
        (len(first), style(color=(1, 0, 0, 1))),
        (len(second), style('DejaVu', color=(0, 0, 1, 1), underline=True))])
    paragraph.layout()
    size = 90, 40
    beside = colors_beside_ink(rgba(paragraph, size, pos, **kwargs), size)
    assert len(beside) > 50
    # The underline has no outline
    allowed = {(0, 255, 0), (0, 0, 255)} if kwargs else {
        (255, 0, 0), (0, 0, 255)}
    assert set(beside) <= allowed


@pytest.mark.parametrize('alpha', [1, 0.6])
def test_colors_are_exact(alpha):
    # Also where the text is nearly transparent
    orange, teal = (255, 128, 51), (26, 153, 140)
    parts = ('gypsy   ', orange), ('jumps', teal)
    paragraph = skia.Paragraph(''.join([text for text, _ in parts]), [
        (len(text), style(size=30, color=(*[c / 255 for c in color], alpha)))
        for text, color in parts])
    paragraph.layout()
    size = 200, 50
    found = rgba(paragraph, size, (4, 4))
    colors = {pixel[:3] for pixel in found if pixel[3]}
    assert colors == {orange, teal}
    assert set(colors_beside_ink(found, size)) == {orange, teal}


def test_text_without_any_glyph():
    paragraph = layout('\u200b')
    assert not any(pixels(paragraph))
    assert not any(pixels(paragraph, outline_width=2))


def test_paint_adds_to_what_is_there():
    surface = skia.SkiaSurface(60, 40)
    surface.clear((0, 1, 0, 1))
    layout('HI').paint(surface, 5, 5)
    found = bytes(surface)
    assert found[:4] == b'\0\xff\0\xff'
    assert b'\0\0\0\xff' in found


# Threads

def test_calls_fail_while_another_thread_uses_the_paragraph():
    paragraph = layout('busy ' * 5000, 300)
    surface = skia.SkiaSurface(300, 300)
    stop = threading.Event()

    def lay_out_until_stopped():
        while not stop.is_set():
            try:
                paragraph.layout(300)
                paragraph.paint(surface)
            except RuntimeError:
                pass  # a call below was faster

    calls = [
        lambda: paragraph.layout(300), lambda: paragraph.lines,
        lambda: paragraph.height, lambda: paragraph.missing_characters,
        lambda: paragraph.has_color_glyphs, lambda: pixels(paragraph)]
    thread = threading.Thread(target=lay_out_until_stopped)
    thread.start()
    try:
        for call in calls:
            with pytest.raises(RuntimeError, match='in use by another thread'):
                while thread.is_alive():
                    call()
    finally:
        stop.set()
        thread.join()
    for call in calls:
        call()


def test_registering_fonts_while_threads_lay_out_text(tmp_path):
    copies = []
    for i in range(30):
        copies.append(tmp_path / '{}.ttf'.format(i))
        shutil.copy(ROBOTO[i % 4], copies[-1])
    texts = [
        # The second font is for the Hebrew letters, which Roboto doesn't have
        ('{} office \U0001f600 {}\n'.format(i, MISSING) * 4 + '\u05d0\u05d1',
         [style(weight=100 * (i % 9 + 1)), style('DejaVu')])
        for i in range(12)]

    def show(text, styles):
        paragraph = skia.Paragraph(
            text, [(len(text) - 2, styles[0]), (2, styles[1])])
        paragraph.layout(100)
        return paragraph.lines, pixels(paragraph, (120, 300))

    expected = [show(*item) for item in texts]
    stop, errors = threading.Event(), []

    def work(first):
        i = first
        try:
            while not stop.is_set():
                assert show(*texts[i % 12]) == expected[i % 12]
                i += 1
        except BaseException as e:
            errors.append(e)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    try:
        for i, path in enumerate(copies):
            skia.register_font('copy {}'.format(i), path)
            # The new font works while the threads go on
            weight = 700 if i % 4 > 1 else 400
            assert draw('new', font='copy {}'.format(i)) == draw(
                'new', italic=i % 4 in (1, 3), weight=weight)
    finally:
        stop.set()
        for thread in threads:
            thread.join()
    assert not errors, errors[0]
