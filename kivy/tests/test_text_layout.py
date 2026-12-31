'''
Tests for :mod:`kivy.core.text_layout`. They only use its interface, so that any
implementation can run them. They're skipped if Kivy was built without Skia.
'''

import copy
import pickle
import random
import subprocess
import sys
import threading

import pytest

from kivy.core.text import DEFAULT_FONT, LabelBase
from kivy.core import text_layout
from kivy.core.text_layout import (
    ParagraphStyle, Placeholder, RasterTarget, Span, TextLayout, TextStyle)
from kivy.tests.text_common import font_path, load_corpus

if text_layout.skia is None:
    pytest.skip('Kivy was built without Skia', allow_module_level=True)

HEBREW = '\u05e9\u05dc\u05d5\u05dd'
ARABIC = '\u0645\u0631\u062d\u0628\u0627'
FAMILY = '\U0001f468\u200d\U0001f469\u200d\U0001f467'
ELLIPSIS = '\u2026'

CORPUS = load_corpus()

NOTO = {
    'Emoji': 'NotoColorEmoji-Subset.ttf',
    'Hindi': 'NotoSansDevanagari-Regular-Subset.ttf',
    'Thai': 'NotoSansThai-Regular-Subset.ttf',
}


def font_file(name):
    if 'Emoji' in name and sys.platform in ('darwin', 'ios'):
        # Skia can't load it there. Any other font gets the emoji of the system.
        name = 'Roboto-Regular.ttf'
    return font_path(name)


@pytest.fixture(scope='module', params=[TextLayout])
def make(request):
    '''Makes a layout, of each implementation. A text gets the `text_style`, and
    the other options are those of the paragraph.'''
    def make(spans, width=None, text_style=None, **options):
        if isinstance(spans, str):
            spans = [Span(spans, text_style or style())]
        return request.param(spans, ParagraphStyle(**options), width)
    return make


@pytest.fixture(scope='module', autouse=True)
def fonts():
    before = dict(LabelBase._fonts)
    for name, file in NOTO.items():
        LabelBase.register(name, font_file(file))
    yield
    LabelBase._fonts.clear()
    LabelBase._fonts.update(before)


def style(**options):
    # DejaVu has Latin, Hebrew and Arabic, so no system font is needed
    return TextStyle(**{
        'font_name': 'data/fonts/DejaVuSans.ttf', 'font_size': 20, **options})


def paint(layout, size=None, direct=False, **options):
    target = layout.create_target(*(size or layout.size))
    if direct:
        memoryview(target)      # something else could have drawn into it
    layout.paint(target, **options)
    return target


def alphas(target):
    return bytes(target)[3::4]


def assert_same_pixels(a, b):
    # Letters that overlap can be blended in another order, and rounded
    assert len(a) == len(b)
    assert max((abs(x - y) for x, y in zip(a, b)), default=0) <= 1


def ink(target):
    '''The smallest box around everything that can be seen.'''
    data, width = alphas(target), target.width
    rows = [y for y in range(target.height)
            if any(data[y * width:(y + 1) * width])]
    columns = [x for x in range(width) if any(data[x::width])]
    if rows:
        return columns[0], rows[0], columns[-1] + 1, rows[-1] + 1


# Styles

def test_styles_are_values():
    a, b = style(color=[1, 0, 0, 1]), style(color=(1, 0, 0, 1))
    assert a == b and hash(a) == hash(b)
    assert a != style()
    bold = a.replace(bold=True)
    assert bold.bold and bold.color == a.color and not a.bold
    with pytest.raises(AttributeError):
        a.bold = True
    paragraph = ParagraphStyle(halign='center', strut=a)
    assert paragraph.replace(halign='left') == ParagraphStyle(
        halign='left', strut=b)
    assert hash(Span('a', a)) == hash(Span('a', b))


def test_styles_can_be_copied(make):
    paragraph = ParagraphStyle(strut=style(), max_lines=2)
    span = Span('abc', style(font_features='tnum', font_size=30))
    for value in paragraph, span, Placeholder(1, 2):
        assert copy.deepcopy(value) == value
        assert pickle.loads(pickle.dumps(value)) == value
    assert make([copy.deepcopy(span)]).size == make([span]).size


@pytest.mark.parametrize('options', [
    {'font_size': 0}, {'color': (1, 1)}, {'font_hinting': 'some'},
    {'font_features': 'ligatures'}, {'font_features': 'liga 1 2'}])
def test_bad_text_style(options):
    with pytest.raises(ValueError):
        style(**options)


@pytest.mark.parametrize('options', [
    {'halign': 'start'}, {'base_direction': 'auto'}, {'line_height': 0},
    {'max_lines': -1}, {'tab_width': 0}, {'outline_width': -1},
    {'outline_color': (1,)}])
def test_bad_paragraph_style(options):
    with pytest.raises(ValueError, match=next(iter(options))):
        ParagraphStyle(**options)


def test_sizes_are_numbers():
    with pytest.raises(TypeError):
        style(font_size='15sp')


def test_bad_placeholder():
    with pytest.raises(ValueError, match='align'):
        Placeholder(1, 1, 'left')
    with pytest.raises(ValueError, match='size'):
        Placeholder(-1, 1)


def test_text_needs_a_span(make):
    for spans in [], [Placeholder(1, 1)]:
        with pytest.raises(ValueError, match='at least one Span'):
            make(spans)


# Fonts

def test_fonts_are_those_of_label(make):
    def width(**options):
        return make('Kivy', text_style=style(**options)).max_width

    roboto = width(font_name='Roboto')
    assert width(font_name='data/fonts/Roboto-Regular.ttf') == roboto
    assert width(font_name='data/fonts/Roboto-Regular') == roboto
    assert TextStyle().font_name == DEFAULT_FONT
    bold = width(font_name='Roboto', bold=True)
    assert bold == width(font_name='data/fonts/Roboto-Bold.ttf')
    # A name can get another font
    try:
        LabelBase.register('Changes', 'data/fonts/Roboto-Regular.ttf')
        assert width(font_name='Changes') == roboto
        LabelBase.register('Changes', 'data/fonts/Roboto-Bold.ttf')
        assert width(font_name='Changes') == bold
    finally:
        del LabelBase._fonts['Changes']
    with pytest.raises(OSError, match='nothing.ttf'):
        width(font_name='nothing.ttf')


def test_font_without_a_bold_file_is_made_bolder(make):
    regular, bold = [
        sum(alphas(paint(make('Kivy', text_style=style(
            font_name='data/fonts/Roboto-Regular.ttf', bold=bold)))))
        for bold in (False, True)]
    if sys.platform in ('darwin', 'ios'):
        # They make regular text heavier, but not the imitated bold
        assert bold != regular
    else:
        assert bold > regular * 1.1


@pytest.mark.parametrize('features', [
    'tnum', '"tnum"', "'tnum' 1", '"tnum" on', '+tnum', 'tnum=1',
    '"liga" 0, "tnum" 1'])
def test_font_features(make, features):
    def widths(**options):
        return [make(text, text_style=style(font_name='Roboto', **options))
                .max_width for text in ('111', '888')]

    # Roboto's digits already have one width, so ask for the opposite too
    proportional = widths(font_features='"pnum"')
    assert proportional[0] < proportional[1]
    fixed = widths(font_features=features)
    assert fixed[0] == fixed[1]
    off = widths(font_features='pnum 1, pnum off')
    assert off == widths()


def test_kerning(make):
    def width(**options):
        return make('AVAVAV', text_style=style(
            font_name='Roboto', **options)).max_width

    assert width() < width(font_kerning=False)
    assert width(font_kerning=False) == width(font_features='-kern')


def test_letter_spacing_and_baseline_shift(make):
    normal = make('abcd')
    spaced = make('abcd', text_style=style(letter_spacing=3))
    assert spaced.max_width == pytest.approx(normal.max_width + 12, abs=.01)
    spans = [Span('x', style()), Span('x', style(baseline_shift=8))]
    raised = make(spans)
    low, high = raised.range_boxes(0, 1)[0], raised.range_boxes(1, 2)[0]
    assert high.top < low.top
    # The letters end at the baseline
    half = raised.size[0] // 2
    ends = [ink(paint(raised, (half, 60), x=x, y=10))[3] for x in (0, -half)]
    assert ends[0] - ends[1] == 8


def test_missing_characters(make):
    text = 'a\U000f1234b\n' + HEBREW + '\U000f0001'
    assert make(text).missing_characters == '\U000f0001\U000f1234'
    assert make('abc').missing_characters == ''


# Lines

def test_empty_text(make):
    layout = make('')
    line, = layout.lines
    assert line[:4] == (0, 0, 0, True)
    assert layout.size == (0, make('x').size[1])
    assert layout.caret(0) == (0, 0, line.height, 0, False)
    assert layout.hit_test(50, 50) == (0, False)
    assert layout.range_boxes(0, 5) == []
    assert layout.word(0) == (0, 0)
    assert layout.ink_box() is None
    layout.paint(layout.create_target(5, 5))
    right = make('', 100, halign='right')
    assert right.caret(0).x == 100


def test_newline_at_the_end_starts_a_line(make):
    layout = make('ab\n')
    assert [line[:2] for line in layout.lines] == [(0, 2), (3, 3)]
    assert layout.caret(3).line == 1
    assert make('\n').caret(1).line == 1


def test_text_without_a_width_only_ends_lines_at_newlines(make):
    text = 'word ' * 2000 + '\nword'
    layout = make(text)
    assert [line.end for line in layout.lines] == [10000, 10005]
    assert layout.width is None
    assert layout.size[0] == pytest.approx(layout.max_width, abs=60)


@pytest.mark.parametrize('case', CORPUS['texts'], ids=lambda case: case['id'])
def test_lines_have_all_of_the_text(make, case):
    text = case['text']
    text_style = TextStyle(font_name=font_file(case['font']), font_size=18)
    layout = make(text, text_style=text_style)
    for ems in CORPUS['wrap_ems']:
        layout.set_width(ems * 18)
        at = top = 0
        for line in layout.lines:
            assert line.start == at
            assert line.top == top
            assert line.visible_end <= line.end
            at = line.end + line.hard_break
            top += line.height
        assert at == len(text) + 1
        assert layout.size == (ems * 18, top)
        # The same as if it had that width from the start
        assert make(text, ems * 18, text_style).lines == layout.lines
    # It fits into the width that it has without one
    layout.set_width(None)
    lines = layout.lines
    layout.set_width(layout.size[0])
    assert [line[:4] for line in layout.lines] == [line[:4] for line in lines]


def test_half_of_a_surrogate_pair(make):
    layout = make('a\ud83dbc')
    assert layout.text == 'a\ufffdbc'
    assert layout.caret(3).x > layout.caret(2).x


def test_line_spacing(make):
    text = 'one\ntwo\nthree'
    tops = {}
    for spacing in 0, 5, -5, -1000:
        layout = make(text, line_spacing=spacing)
        height = layout.lines[0].height
        tops[spacing] = [line.top for line in layout.lines]
        assert layout.size[1] == tops[spacing][-1] + height
    assert tops[5] == [0, height + 5, 2 * height + 10]
    assert tops[-5] == [0, height - 5, 2 * height - 10]
    assert tops[-1000] == [0, 1, 2]
    # The same between paragraphs with different directions
    layout = make('one\n' + HEBREW + '\nthree', line_spacing=5)
    assert [line.top for line in layout.lines] == tops[5]


def test_touch_between_two_lines_goes_to_the_nearest(make):
    for second in 'two', HEBREW:
        layout = make('one\n' + second, line_spacing=20)
        end = layout.lines[0].height
        for y, line in ((-50, 0), (end + 5, 0), (end + 15, 1), (500, 1)):
            index = layout.hit_test(0, y)[0]
            assert layout.caret(index).line == line


def test_line_height(make):
    height = make('one').size[1]
    assert make('one\ntwo', line_height=2).size[1] == 4 * height


def test_strut_makes_all_lines_equally_high(make):
    spans = [Span('small\n', style()), Span('large', style(font_size=60))]
    small, large = make(spans).lines
    assert large.height > 2 * small.height
    lines = make(spans, strut=style()).lines
    assert [line.height for line in lines] == [small.height] * 2


# Directions

def sides(layout, width):
    return ''.join(
        'l' if line.x < .1 else
        'r' if abs(line.x + line.width - width) < .1 else '?'
        for line in layout.lines)


@pytest.mark.parametrize('text, direction, expected', [
    ('one\n' + HEBREW, None, 'lr'),
    ('one\n' + HEBREW, 'ltr', 'll'),
    ('one\n' + HEBREW, 'rtl', 'rr'),
    ('one ' + HEBREW, None, 'l'),
    (HEBREW + ' one', None, 'r'),
    ('12 ' + ARABIC, None, 'r'),
    # Without letters, the direction is that of the paragraph before, or after
    ('one\n1\n' + HEBREW + '\n2\n\nx', None, 'llrrrl'),
    ('1\n' + HEBREW, None, 'rr'),
    ('1\n' + HEBREW, 'weak_ltr', 'rr'),
    ('1\n2', None, 'll'),
    ('1\n2', 'weak_rtl', 'rr'),
    ('1\none', 'weak_rtl', 'll'),
    # What is isolated doesn't count
    ('\u2067' + HEBREW + '\u2069 one', None, 'l'),
    ('one\u2029' + HEBREW, None, 'lr'),
    # A line separator doesn't end the paragraph
    ('one\u2028' + HEBREW, None, 'll'),
])
def test_base_direction(make, text, direction, expected):
    assert sides(make(text, 300, base_direction=direction), 300) == expected


def test_text_with_two_directions_is_in_one_line(make):
    layout = make('ab ' + HEBREW + ' cd')
    ab, hebrew, cd = [
        layout.range_boxes(*part)[0] for part in ((0, 2), (3, 7), (8, 10))]
    assert ab.right < hebrew.left < hebrew.right < cd.left
    assert (ab.rtl, hebrew.rtl) == (False, True)
    first, last = layout.range_boxes(3, 4)[0], layout.range_boxes(6, 7)[0]
    assert last.right <= first.left + .1
    # Where the direction changes, there are two carets
    before, after = layout.caret(3, upstream=True), layout.caret(3)
    assert before.x < after.x
    assert (before.rtl, after.rtl) == (False, True)


# Alignment

@pytest.mark.parametrize('halign, expected', [
    ('left', 'll'), ('right', 'rr'), ('auto', 'lr'), ('justify', 'lr')])
def test_halign(make, halign, expected):
    layout = make('one\n' + HEBREW, 300, halign=halign)
    assert sides(layout, 300) == expected
    assert layout.size[0] == 300


def test_center(make):
    layout = make('one\n' + HEBREW + ' two', 300, halign='center')
    for line in layout.lines:
        assert line.x == pytest.approx((300 - line.width) / 2)


@pytest.mark.parametrize('text', ['a\nabc', HEBREW + '\n' + HEBREW * 2])
def test_without_a_width_lines_align_to_the_widest(make, text):
    layout = make(text, halign='right')
    short, long = layout.lines
    assert long.x == pytest.approx(0, abs=.01)
    assert short.x + short.width == pytest.approx(long.width)


@pytest.mark.parametrize('halign', ['auto', 'left', 'center', 'right'])
def test_text_that_does_not_fit_starts_at_its_side(make, halign):
    word = make('Incomprehensible\n' + HEBREW * 4)
    line, = make([Span('W', style(font_size=90))], 20, halign=halign).lines
    assert line.x == 0
    line, = make([Span('\u05e9', style(font_size=90))], 20,
                 halign=halign).lines
    assert line.x + line.width == pytest.approx(20)
    assert word.min_width > 20


def test_justify(make):
    text = 'some words that take more than one line, and then a few more'
    for text in text, ' '.join([HEBREW] * 12):
        *full, last = make(text, 200, halign='justify').lines
        natural = make(text, 200).lines[-1]
        assert full
        for line in full:
            assert line.x == pytest.approx(0, abs=.1)
            assert line.width == pytest.approx(200, abs=.1)
        assert (last.x, last.width) == (natural.x, natural.width)


# Leaving out lines

def test_max_lines(make):
    text = 'one two three four five'
    layout = make(text, 80, max_lines=2)
    whole = make(text, 80)
    assert layout.truncated and not whole.truncated
    assert layout.lines == whole.lines[:2]
    assert not layout.lines[-1].hard_break
    assert make('a b\nc', max_lines=1).lines[0].hard_break
    assert not make(text, 80, max_lines=len(whole.lines)).truncated
    assert (layout.min_width, layout.max_width) == (
        whole.min_width, whole.max_width)


@pytest.mark.parametrize('width', [None, 45, 200])
@pytest.mark.parametrize('second', ['two', HEBREW])
def test_ellipsis(make, width, second):
    text = 'one one\n' + second + '\nthree'
    plain = make(text, width, max_lines=1)
    layout = make(text, width, max_lines=1, ellipsis=ELLIPSIS)
    assert len(layout.lines) == 1
    assert layout.truncated
    assert layout.text == text
    assert layout.lines[0].end <= 7
    assert layout.size[0] <= (width or 1000)
    if width != 45:
        assert layout.lines[0].width > plain.lines[0].width + 5
    assert bytes(paint(layout, (200, 30))) != bytes(paint(plain, (200, 30)))
    # Places after it are at its end
    assert layout.caret(len(text)).line == 0
    index, upstream = layout.hit_test(500, 5)
    assert index <= 7
    assert layout.grapheme(12)[2] is None
    assert layout.range_boxes(8, 14) == []
    # Nothing is left out, so there is none
    assert make('one', ellipsis=ELLIPSIS, max_lines=1).lines == \
        make('one').lines


def test_max_lines_counts_all_directions(make):
    text = 'one\n' + HEBREW + '\nthree\n' + HEBREW
    for count in range(1, 5):
        layout = make(text, max_lines=count)
        assert len(layout.lines) == count
        assert layout.truncated == (count < 4)
        assert layout.max_width == make(text).max_width
    layout = make('a b\n' + HEBREW, 20, max_lines=2)
    assert [line[:2] for line in layout.lines] == [(0, 2), (2, 3)]
    layout.set_width(100)
    assert [line[:2] for line in layout.lines] == [(0, 3), (4, 8)]


# Tabs

def tab_ends(layout, rtl=False):
    '''How far each tab reaches from the side where its line starts.'''
    ends = []
    for i, char in enumerate(layout.text):
        if char == '\t':
            box = layout.grapheme(i)[2]
            line = layout.lines[box.line]
            ends.append(line.x + line.width - box.left if rtl
                        else box.right - line.x)
    return ends


@pytest.mark.parametrize('a, b, rtl', [
    ('a', 'long', False), (HEBREW[0], HEBREW, True)])
@pytest.mark.parametrize('width, halign', [
    (None, 'auto'), (600, 'auto'), (600, 'center')])
def test_tabs_make_columns(make, a, b, rtl, width, halign):
    text = '{0}\t{1}\t{0}\n{1}\t{0}\t{1}\n\t{0}\t{0}'.format(a, b)
    layout = make(text, width, tab_width=8, halign=halign)
    stop = 8 * make(' ').max_width
    assert tab_ends(layout, rtl) == pytest.approx(
        [stop, 2 * stop] * 3, abs=.1)
    # They stay tabs, and in order
    boxes = [layout.range_boxes(i, i + 1)[0] for i in (0, 2)]
    assert (boxes[0].left > boxes[1].left) == rtl


def test_tabs_between_words_in_another_direction_keep_their_order(make):
    layout = make(HEBREW + '\t' + HEBREW, base_direction='ltr')
    first, second = layout.range_boxes(0, 4)[0], layout.range_boxes(5, 9)[0]
    assert first.right < second.left


def test_tabs_after_a_soft_wrap(make):
    layout = make('aaa bbb\tccc ddd\teee fff\tggg', 150)
    stop = 4 * make(' ').max_width
    assert len(layout.lines) > 2
    for end in tab_ends(layout):
        assert end / stop == pytest.approx(round(end / stop), abs=.01)


def test_tab_stops_do_not_depend_on_the_style_of_the_tab(make):
    large = style(font_size=40, letter_spacing=3)
    layout = make([Span('a', style()), Span('\t', large), Span('b\n', large),
                   Span('a\tb', style())], tab_width=8)
    first, second = tab_ends(layout)
    assert first == pytest.approx(second, abs=.1)


# Characters, words and places

def test_graphemes_and_words(make):
    layout = make([
        Span('e\u0301x ', style()), Span(FAMILY, style(font_name='Emoji')),
        Span('\u0939\u093f', style(font_name='Hindi')), Placeholder(10, 10),
        Span('\n' + HEBREW, style())])
    text = layout.text
    parts = ['e\u0301', 'x', ' ', FAMILY, '\u0939\u093f', '\ufffc', '\n',
             *HEBREW]
    at = 0
    for part in parts:
        for index in range(at, at + len(part)):
            start, end, box = layout.grapheme(index)
            assert text[start:end] == part
            assert (box is None) == (part == '\n')
        at = end
    assert layout.word(1) == (0, 3)
    assert layout.word(text.index('\n')) == (len(text) - 5, len(text) - 4)
    assert layout.word(len(text) - 2) == (len(text) - 4, len(text))


@pytest.mark.parametrize('text', ['ab', HEBREW + '\nab', ''])
def test_places_outside_the_text(make, text):
    layout = make(text)
    end = len(text)
    for inside, outside in ((0, -1), (0, -99), (end, end + 1), (end, end + 99)):
        assert layout.caret(outside) == layout.caret(inside)
        assert layout.grapheme(outside) == layout.grapheme(inside)
        assert layout.word(outside) == layout.word(inside)
    assert layout.grapheme(end) == (end, end, None)
    assert layout.range_boxes(-5, 99) == layout.range_boxes(0, end)
    for far in 1e3, 1e9:
        assert layout.hit_test(far, far) == (end, False)
        first = layout.hit_test(-far, -far)[0]
        assert first == (4 if text.startswith(HEBREW) else 0)


def test_thai_is_wrapped_between_words(make):
    # "language" and "Thai", without a space between them
    words = '\u0e20\u0e32\u0e29\u0e32', '\u0e44\u0e17\u0e22'
    layout = make(''.join(words), text_style=style(font_name='Thai'))
    layout.set_width(layout.max_width - 5)
    assert [line[:2] for line in layout.lines] == [(0, 4), (4, 7)]


def test_two_carets_where_a_line_is_wrapped(make):
    layout = make('one two', 50)
    first, second = layout.lines
    assert second.start == 4
    before, after = layout.caret(4, upstream=True), layout.caret(4)
    assert (before.line, after.line) == (0, 1)
    assert (before.top, before.bottom) == (0, first.height)
    assert (after.x, after.top) == (0, second.top)


def test_placeholders(make):
    pieces = [Span('a', style()), Placeholder(30, 50, 'middle'),
              Span('\n' + HEBREW, style()), Placeholder(12, 7)]
    layout = make(pieces, 200, halign='right')
    assert layout.text == 'a\ufffc\n' + HEBREW + '\ufffc'
    first, second = layout.placeholder_boxes
    assert (first.right - first.left, first.bottom - first.top) == (30, 50)
    assert first.right == pytest.approx(200)
    assert (second.right - second.left, second.bottom - second.top) == (12, 7)
    assert (first.line, second.line) == (0, 1)
    assert layout.lines[0].height >= 50
    assert len(make(pieces, max_lines=1).placeholder_boxes) == 1


def test_spaces_between_a_placeholder_and_a_long_word(make):
    layout = make([Placeholder(40, 10), Span('  incomprehensible', style())], 50)
    assert [line[:3] for line in layout.lines[:2]] == [(0, 3, 1), (3, 7, 7)]
    assert layout.grapheme(1)[2].line == 0


PIECES = ['a', 'fi', ' ', ' ', '   ', 'word', HEBREW, HEBREW[2],
          ARABIC, '12', '\n', '.', 'e\u0301', None]


def random_layout(make, seed, **options):
    choose = random.Random(seed)
    styles = [style(), style(font_size=31), style(bold=True, color=(1, 0, 0))]
    spans = [
        Placeholder(choose.randint(1, 40), 15) if piece is None
        else Span(piece, choose.choice(styles)) for piece in
        [choose.choice(PIECES) for _ in range(choose.randint(1, 30))]]
    width = choose.choice([None, 90, 200, 333.3])
    return make(
        spans + [Span('', styles[0])], width,
        halign=choose.choice(['auto', 'left', 'center', 'right']),
        base_direction=choose.choice([None, None, 'ltr', 'rtl']),
        line_spacing=choose.choice([0, 7]), **options)


# In the last one, Skia's boxes are wrong by different amounts
@pytest.mark.parametrize('seed', [*range(60), 1306])
def test_places_agree_with_each_other(make, seed):
    layout = random_layout(make, seed)
    text, lines = layout.text, layout.lines
    for line, following in zip(lines, lines[1:]):
        assert line.end + line.hard_break == following.start
    assert lines[-1].end == len(text) and not layout.truncated
    covered = [[] for _ in lines]
    index = 0
    while index < len(text):
        start, end, box = layout.grapheme(index)
        assert start == index < end
        index = end
        if box is None:
            assert text[start] == '\n'
            continue
        line = lines[box.line]
        assert line.start <= start and end <= line.end
        if start < line.visible_end:
            covered[box.line].append((box.left, box.right))
        # Spaces at the end can lie on each other if their styles differ
        if box.right - box.left < 2 or start >= line.visible_end:
            continue
        # The box is where the range is
        found = layout.range_boxes(start, end)
        assert min(b.left for b in found) == pytest.approx(box.left, abs=.1)
        assert max(b.right for b in found) == pytest.approx(box.right, abs=.1)
        # A touch near its left or right side finds the caret there
        y = line.top + line.height / 2
        for x, side in ((box.left + .3, box.left), (box.right - .3, box.right)):
            place, upstream = layout.hit_test(x, y)
            caret = layout.caret(place, upstream)
            assert caret.line == box.line
            assert caret.x == pytest.approx(side, abs=.1)
            assert (caret.top, caret.bottom) == (
                line.top, line.top + line.height)
    # Next to each other, the boxes fill the line
    for line, boxes in zip(lines, covered):
        x = line.x
        for left, right in sorted(boxes):
            assert left == pytest.approx(x, abs=.1)
            x = right
        assert x == pytest.approx(line.x + line.width, abs=.1)


@pytest.mark.parametrize('seed', range(60, 100))
def test_what_is_painted_is_where_the_boxes_are(make, seed):
    outline = seed % 3
    layout = random_layout(make, seed, outline_width=outline)
    width, height = layout.size
    size = width + 100, height + 100
    target = paint(layout, size, x=50, y=50)
    box = layout.ink_box()
    found = ink(target)
    if box is None or found is None:
        assert box is None or found is None
        return
    box = [value + 50 for value in box]
    assert box[0] <= found[0] and box[1] <= found[1]
    assert box[2] >= found[2] and box[3] >= found[3]
    assert all(abs(a - b) <= 6 for a, b in zip(box, found))
    # Lines that are painted one at a time make the same picture
    if len(layout.lines) > 1 and not outline:
        single = layout.create_target(*size)
        for i, line in enumerate(layout.lines):
            layout.paint(single, 50, 50 + line.top, i, i + 1)
        assert_same_pixels(alphas(single), alphas(
            paint(layout, size, direct=True, x=50, y=50)))


# Styles that only change how the text is painted

@pytest.mark.parametrize('text, name', [
    (ARABIC, None), ('office', 'Roboto'), (FAMILY, 'Emoji')])
@pytest.mark.parametrize('change', [
    {'color': (1, 0, 0, 1)}, {'underline': True}, {'strikethrough': True}])
def test_color_and_lines_do_not_move_letters(make, text, name, change):
    base = style(**({'font_name': name} if name else {}))
    whole = make(text, text_style=base)
    expected = [whole.caret(i).x for i in range(len(text) + 1)]
    for at in range(1, len(text)):
        layout = make([Span(text[:at], base),
                       Span(text[at:], base.replace(**change))])
        assert [layout.caret(i).x for i in range(len(text) + 1)] == \
            pytest.approx(expected, abs=.1)


# Painting

@pytest.mark.parametrize('color', [
    (0, 0, 0, 1), (1, 1, 1, 1), (1, 0, 0, 1), (.2, .5, .9, .4)])
@pytest.mark.parametrize('halign', ['left', 'center'])
def test_the_faster_way_to_paint_gives_the_same_pixels(make, color, halign):
    # Where a translucent letter crosses its underline, they can differ
    layout = make('Hello gypsy ' + HEBREW, 201, style(
        color=color, underline=color[3] == 1), halign=halign)
    fast, direct = [
        bytes(paint(layout, direct=direct)) for direct in (False, True)]
    assert any(fast)
    assert_same_pixels(fast[3::4], direct[3::4])
    for i in range(0, len(fast), 4):
        if fast[i + 3] > 1:
            assert_same_pixels(fast[i:i + 3], direct[i:i + 3])


@pytest.mark.parametrize('second', [(1, 0, 0, 1), (0, 0, 1, 1)])
def test_transparent_pixels_have_the_color_of_the_text(make, second):
    # So that the text has no dark edge when its texture is scaled
    layout = make([Span('a ', style(color=(1, 0, 0, 1))),
                   Span('b', style(color=second))])
    data = bytes(paint(layout))
    assert not data[3]
    assert data[:3] == b'\xff\0\0'


@pytest.mark.parametrize('alpha', [1, 0.6])
def test_every_pixel_has_an_exact_color(make, alpha):
    # Also where it's nearly transparent, and next to a letter. A scaled texture
    # mixes those pixels with the ones beside them.
    orange, teal = (255, 128, 51), (26, 153, 140)
    layout = make([
        Span(text, style(color=(*[c / 255 for c in color], alpha), font_size=30))
        for text, color in (('gypsy   ', orange), ('jumps', teal))])
    width, height = layout.size[0] + 9, layout.size[1] + 9
    target = layout.create_target(width, height)
    layout.paint(target, 4, 4)
    data = bytes(target)
    colors = set()
    for y in range(1, height - 1):
        for x in range(1, width - 1):
            i = (y * width + x) * 4
            if any(data[i + (row * width + column) * 4 + 3]
                   for row in (-1, 0, 1) for column in (-1, 0, 1)):
                colors.add(tuple(data[i:i + 3]))
    assert colors == {orange, teal}


def test_pixels_beside_a_letter_have_its_color(make):
    # A scaled texture mixes each pixel with those next to it. Transparent ones
    # must not add a color that isn't there.
    red, blue, green = (255, 0, 0), (0, 0, 255), (0, 255, 0)
    layout = make(
        [Span('gypsy j\n', style(color=(1, 0, 0, 1))),
         Span('j ' + HEBREW, style(color=(0, 0, 1, 1), underline=True))],
        outline_width=2, outline_color=(0, 1, 0, 1))
    plain = make([Span('gypsy j\n', style(color=(1, 0, 0, 1))),
                  Span('j ' + HEBREW, style(color=(0, 0, 1, 1)))])
    # An underline, and characters that have no glyph
    bar = make([Span('\u200b', style(color=(1, 0, 0, 1))),
                Span('     j', style(color=(0, 0, 1, 1), underline=True))])
    for painted, colors in (layout, [green, blue]), (plain, [red, blue]), (
            bar, [blue]):
        width, height = painted.size[0] + 9, painted.size[1] + 9
        # In the middle, and at the edge of the target
        for x, y in (4, 4), (-3, -5), (10, 12):
            target = painted.create_target(width, height)
            painted.paint(target, x, y)
            data = bytes(target)
            pixels = [data[i:i + 4] for i in range(0, len(data), 4)]
            beside = 0
            for i, pixel in enumerate(pixels):
                if pixel[3]:
                    continue
                row, column = divmod(i, width)
                near = [pixels[r * width + c]
                        for r in range(max(row - 1, 0), min(row + 2, height))
                        for c in range(max(column - 1, 0),
                                       min(column + 2, width))]
                if any(other[3] for other in near):
                    beside += 1
                    assert tuple(pixel[:3]) in colors
            assert beside > 50


def test_several_layouts_in_one_target(make):
    layout = make('Hello')
    width, height = layout.size
    target = layout.create_target(width, 2 * height)
    layout.paint(target)
    layout.paint(target, y=height)
    half = len(bytes(target)) // 2
    first, second = alphas(target)[:half // 4], alphas(target)[half // 4:]
    assert any(first) and first == second
    target.clear()
    assert not any(bytes(target))
    layout.paint(target)
    assert alphas(target)[:half // 4] == first
    assert not any(alphas(target)[half // 4:])


def test_painting_keeps_what_is_in_the_target(make):
    target = make('a').create_target(100, 30)
    with memoryview(target) as view:
        view[-4:] = b'\x01\x02\x03\xff'
    make('a').paint(target)
    assert bytes(target)[-4:] == b'\x01\x02\x03\xff'
    assert any(alphas(target)[:-1])


def test_part_of_the_lines(make):
    layout = make('one\ntwo\n' + HEBREW + '\nfour', 100, halign='right')
    whole = alphas(paint(layout, direct=True))
    for start, stop in (0, 1), (1, 3), (2, None), (-1, None):
        lines = layout.lines[start:stop]
        top, end = lines[0].top, lines[-1].top + lines[-1].height
        part = paint(layout, (100, end - top), direct=True, start=start,
                     stop=stop)
        assert alphas(part) == whole[top * 100:end * 100]
    assert not any(bytes(paint(layout, start=2, stop=2)))
    assert layout.ink_box(2, 2) is None
    assert layout.ink_box(1, 2)[1] >= layout.lines[1].top - 3


def test_outline(make):
    normal = make('Hello', text_style=style(color=(1, 1, 1, 1)))
    outlined = make('Hello', text_style=style(color=(1, 1, 1, 1)),
                    outline_width=3, outline_color=(1, 0, 0, 1))
    assert outlined.size == normal.size
    a, b = normal.ink_box(), outlined.ink_box()
    assert b[0] <= a[0] - 3 and b[2] >= a[2] + 3
    data = bytes(paint(outlined, (90, 40), x=5, y=5))
    assert (255, 0, 0, 255) in set(zip(*[iter(data)] * 4))


def test_target(make):
    layout = make('a')
    target = layout.create_target(4, 3)
    assert isinstance(target, RasterTarget)
    assert (target.width, target.height) == (4, 3)
    assert bytes(target) == bytes(4 * 3 * 4)
    with pytest.raises(ValueError):
        layout.create_target(0, 3)
    with pytest.raises(TypeError, match='bytearray'):
        layout.paint(bytearray(48))


def test_emoji_keep_their_colors(make):
    layout = make(FAMILY, text_style=style(font_name='Emoji', font_size=40))
    data = bytes(paint(layout))
    assert len(set(zip(*[iter(data)] * 4))) > 20


# The module

def test_threads_can_use_different_layouts(make):
    texts = ['one ' * 50, HEBREW * 20, 'a\tb\n' * 20, ARABIC + ' x ' * 40]

    def work(text):
        layout = make(text, 150, halign='center')
        return layout.lines, bytes(paint(layout))

    expected = [work(text) for text in texts]
    results = {}

    def run(number):
        results[number] = [work(text) for text in texts] == expected

    threads = [threading.Thread(target=run, args=(i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results == {i: True for i in range(4)}


def test_the_interface_does_not_mention_skia(make):
    layout = make([Span('a b', style()), Placeholder(5, 5)], 100)
    names = set(text_layout.__all__)
    results = [
        layout.lines[0], layout.caret(1), layout.range_boxes(0, 2)[0],
        layout.grapheme(0)[2], layout.placeholder_boxes[0],
        layout.create_target(1, 1), layout, style(), ParagraphStyle()]
    for result in results:
        assert type(result).__name__ in names
        assert type(result).__module__ == 'kivy.core.text_layout'
        assert 'skia' not in repr(result).lower()
    for name in names:
        item = getattr(text_layout, name)
        members = [item] + [getattr(item, n) for n in vars(item)
                            if not n.startswith('_')]
        for member in members:
            # Only the sentence about what Kivy needs may say it
            assert 'skia' not in (getattr(member, '__doc__', '') or '').lower()


def test_module_without_skia():
    result = subprocess.run([sys.executable, '-c', '''
import sys
sys.modules['kivy.lib.skia'] = None
from kivy.core.text_layout import Span, TextLayout, TextStyle
span = Span('a', TextStyle())
try:
    TextLayout([span])
except RuntimeError as e:
    print('error:', e)
'''], capture_output=True, text=True)
    assert 'error: TextLayout needs' in result.stdout, result.stderr
