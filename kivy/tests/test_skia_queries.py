'''
Tests for what a paragraph of :mod:`kivy.lib.skia` tells about places in its
text. They're skipped if Kivy was built without Skia.
'''

import random
import sys
from os.path import dirname, join

import pytest

skia = pytest.importorskip('kivy.lib.skia')

# Not kivy_data_dir: CI also runs these tests without the rest of Kivy.
FONTS = join(dirname(dirname(dirname(skia.__file__))), 'data', 'fonts')
FIXTURES = join(dirname(__file__), 'text_fixtures', 'fonts')

# Kivy's fonts and the fixtures have all of these, so the tests don't depend on
# the system's fonts, except for emoji on Apple's systems
FAMILY = '\U0001f468\u200d\U0001f469\u200d\U0001f467'
FLAG = '\U0001f1eb\U0001f1f7'
THUMB = '\U0001f44d\U0001f3fd'
ACCENTS = 'e\u0301\u0323'
HEBREW = '\u05e9\u05dc\u05d5\u05dd'
ARABIC = '\u0645\u0631\u062d\u0628\u0627'
HINDI = '\u0939\u093f\u0928\u094d\u0926\u0940'
THAI = '\u0e01\u0e35\u0e48'
PLACEHOLDER = '\ufffc'


@pytest.fixture(scope='module', autouse=True)
def fonts():
    skia.register_font(
        'Roboto', *(join(FONTS, 'Roboto-{}.ttf'.format(style))
                    for style in ('Regular', 'Italic', 'Bold', 'BoldItalic')))
    skia.register_font('DejaVu', join(FONTS, 'DejaVuSans.ttf'))
    # Apple's systems can't load this one. Any other font then gets the emoji of
    # the system.
    skia.register_font(
        'Emoji', join(FONTS, 'Roboto-Regular.ttf')
        if sys.platform in ('darwin', 'ios')
        else join(FIXTURES, 'NotoColorEmoji-Subset.ttf'))
    skia.register_font(
        'Hindi', join(FIXTURES, 'NotoSansDevanagari-Regular-Subset.ttf'))
    skia.register_font(
        'Thai', join(FIXTURES, 'NotoSansThai-Regular-Subset.ttf'))


def style(font='DejaVu', size=20, color=(0, 0, 0, 1), **kwargs):
    return skia.TextStyle(font, size, color, **kwargs)


def layout(text, width=None, text_style=None, **kwargs):
    paragraph = skia.Paragraph(
        text, [(len(text), text_style or style())], **kwargs)
    paragraph.layout(width)
    return paragraph


# Pieces of text that a reader sees as one character each, with their fonts
CHARACTERS = [
    ('a', 'Roboto'), ('\xe4', 'Roboto'), (' ', 'Roboto'), ('7', 'DejaVu'),
    (ACCENTS, 'DejaVu'), ('\u05e9', 'DejaVu'), ('\u062d', 'DejaVu'),
    (FAMILY, 'Emoji'), (FLAG, 'Emoji'), (THUMB, 'Emoji'), (THAI, 'Thai'),
    ('\u0939\u093f', 'Hindi'), (PLACEHOLDER, None), ('\n', 'Roboto')]


def random_paragraph(seed):
    '''A paragraph and the length of each of its characters.'''
    choose = random.Random(seed)
    characters = [
        choose.choice(CHARACTERS) for _ in range(choose.randint(1, 25))]
    # At least one that isn't a placeholder, because the text needs a style
    characters.append(('.', 'Roboto'))
    runs = [
        (len(text), style(font) if font
         else skia.Placeholder(choose.randint(1, 30), 10))
        for text, font in characters]
    paragraph = skia.Paragraph(
        ''.join(text for text, _ in characters), runs,
        rtl=choose.random() < .4)
    paragraph.layout(choose.choice([None, 60, 150]))
    return paragraph, characters


# Places

@pytest.mark.parametrize('seed', range(40))
def test_places_are_counted_in_code_points(seed):
    # Skia counts in UTF-16 and in UTF-8. Each character here has a different
    # length in one of them.
    paragraph, characters = random_paragraph(seed)
    start = 0
    placeholders = []
    for text, _ in characters:
        end = start + len(text)
        for index in range(start, end):
            found = paragraph.grapheme(index)
            assert found[:2] == (start, end)
            assert (found[2] is None) == (text == '\n')
        if text == PLACEHOLDER:
            placeholders.append((start, found[2]))
        if text != '\n':
            line = paragraph.lines[found[2].line]
            assert line.start <= start < end <= line.end
        start = end

    boxes = paragraph.placeholder_boxes
    assert len(boxes) == len(placeholders)
    for box, (index, grapheme) in zip(boxes, placeholders):
        line = paragraph.lines[box.line]
        assert line.start <= index < line.end
        assert box.left == pytest.approx(grapheme.left, abs=.05)
        assert box.right == pytest.approx(grapheme.right, abs=.05)


def test_text_that_is_not_shown():
    paragraph = layout('one two three four', 60, max_lines=1)
    assert paragraph.lines[0].end == 4
    assert paragraph.grapheme(5) == (5, 6, None)
    # The caret stays in the text that is shown
    assert paragraph.caret(12) == paragraph.caret(4)
    assert paragraph.range_boxes(5, 12) == []


@pytest.mark.parametrize('index', [-5, 3, 99])
def test_places_outside_the_text(index):
    paragraph = layout('abc')
    assert paragraph.caret(index) == paragraph.caret(min(max(index, 0), 3))
    assert paragraph.grapheme(index)[2] is None


def test_empty_text():
    paragraph = layout('')
    assert paragraph.caret(0) == skia.Caret(0, 0, False)
    assert paragraph.hit_test(5, 5) == (0, False)
    assert paragraph.range_boxes(0, 1) == []
    assert paragraph.placeholder_boxes == []
    assert paragraph.ink_box() is None
    assert paragraph.word(0) == (0, 0)


def test_layout_is_needed_first():
    paragraph = skia.Paragraph('a', [(1, style())])
    for query in (
            lambda: paragraph.caret(0), lambda: paragraph.hit_test(0, 0),
            lambda: paragraph.grapheme(0), lambda: paragraph.range_boxes(0, 1),
            lambda: paragraph.word(0), lambda: paragraph.placeholder_boxes,
            paragraph.ink_box):
        with pytest.raises(RuntimeError):
            query()


# Caret and hit-test

MIXED = [
    'office AVATAR',
    'line one\nline two\n\nlast\n',
    HEBREW,
    ARABIC + ' ' + ARABIC,
    'abc ' + HEBREW + ' def',
    HEBREW + ' abc ' + ARABIC + ' 123, ' + HEBREW,
    HEBREW + '\nabc\n' + ARABIC + ').\n' + HEBREW + ' ',
    ACCENTS + 'a' + ACCENTS + ' ' + ACCENTS]


@pytest.mark.parametrize('rtl', [False, True])
@pytest.mark.parametrize('width', [None, 75])
@pytest.mark.parametrize('text', MIXED, ids=range(len(MIXED)))
def test_caret_and_hit_test_agree(text, width, rtl):
    paragraph = layout(text, width, rtl=rtl)
    index = 0
    while index < len(text):
        start, index, box = paragraph.grapheme(index)
        if box is None or box.right - box.left < 1:
            continue
        # The caret is at the edge of the character where reading starts...
        leading, trailing = box.left, box.right
        if box.rtl:
            leading, trailing = trailing, leading
        before = paragraph.caret(start)
        after = paragraph.caret(index, upstream=True)
        assert before.x == pytest.approx(leading, abs=.05)
        assert after.x == pytest.approx(trailing, abs=.05)
        assert before.line == after.line == box.line
        assert before.rtl == after.rtl == box.rtl

        # ...and touching a character gives the nearest of its two carets
        y = paragraph.lines[box.line].top + 1
        third = (trailing - leading) / 3
        hit = paragraph.hit_test(leading + third, y)
        assert hit == (start, False)
        hit = paragraph.hit_test(trailing - third, y)
        assert hit[0] == index
        assert paragraph.caret(*hit).x == pytest.approx(trailing, abs=.05)
        assert paragraph.caret(*hit).line == box.line


def test_caret_where_a_line_is_wrapped():
    paragraph = layout('aaaa bbbb', 70)
    end = paragraph.lines[0].end
    assert end == 5
    assert paragraph.caret(end) == skia.Caret(0, 1, False)
    before = paragraph.caret(end, upstream=True)
    assert before.line == 0
    assert before.x == paragraph.grapheme(end - 1)[2].right  # the space


def test_caret_where_the_direction_changes():
    paragraph = layout('ab' + HEBREW)
    left = paragraph.caret(2, upstream=True)
    right = paragraph.caret(2)
    assert left.x == pytest.approx(paragraph.grapheme(1)[2].right, abs=.05)
    assert not left.rtl and right.rtl
    assert right.x == pytest.approx(paragraph.width, abs=.05)
    # At the end of the text, the caret is left of the last Hebrew letter
    assert paragraph.caret(6).x == pytest.approx(left.x, abs=.05)


def test_caret_after_a_newline():
    paragraph = layout('ab\n')
    assert paragraph.caret(2).line == 0
    assert paragraph.caret(3) == skia.Caret(0, 1, False)


def test_hit_test_outside_the_text():
    paragraph = layout('one\ntwo')
    second = paragraph.lines[1].top
    assert paragraph.hit_test(-50, 0) == (0, False)
    assert paragraph.hit_test(500, 0) == (3, False)
    assert paragraph.hit_test(-50, second) == (4, False)
    assert paragraph.hit_test(500, second + 500) == (7, False)
    assert paragraph.hit_test(-50, -500) == (0, False)


def test_hit_test_beside_wrapped_text():
    # The end of the first line is also the start of the second
    paragraph = layout('aaaa bbbb', 70)
    index, upstream = paragraph.hit_test(69, 1)
    assert (index, upstream) == (5, True)
    assert paragraph.caret(index, upstream).line == 0


@pytest.mark.parametrize('rtl', [False, True])
def test_hit_test_in_a_line_with_an_ellipsis(rtl):
    # In text that goes to the left, the ellipsis is to the left of the text
    paragraph = layout('one two three four', 110, max_lines=1, rtl=rtl,
                       ellipsis='\u2026')
    assert paragraph.truncated
    for index in range(paragraph.lines[0].visible_end):
        start, end, box = paragraph.grapheme(index)
        assert box.right <= paragraph.width + .05
        assert paragraph.hit_test(box.left + 1, 1)[0] == start


@pytest.mark.parametrize('font', ['Roboto', 'DejaVu'])
def test_ligatures_have_a_caret_between_letters(font):
    paragraph = layout('office', text_style=style(font, 40))
    places = [paragraph.caret(index).x for index in range(7)]
    assert places == sorted(places)
    assert min(b - a for a, b in zip(places, places[1:])) > 3
    for index, x in enumerate(places):
        assert paragraph.hit_test(x + 1, 1)[0] == index


@pytest.mark.parametrize('text, width', [
    ('ab ' + HEBREW + ' cd', 95), (HEBREW + ' ab cd', 90),
    (HEBREW + '\nab', None), ('ab ' + HEBREW + ').\ncd', None)])
def test_boxes_are_where_mixed_text_is_painted(text, width):
    # Skia's own boxes leave room for the spaces and newlines that it doesn't
    # draw, also where they are to the left of other text
    for i, character in enumerate(text):
        if character.isspace():
            continue
        runs = [
            (n, style(color=(0, 0, 0, alpha)))
            for n, alpha in ((i, 0), (1, 1), (len(text) - i - 1, 0)) if n]
        paragraph = skia.Paragraph(text, runs, rtl=True)
        paragraph.layout(width)
        surface = skia.SkiaSurface(200, paragraph.height)
        paragraph.paint(surface, 20, 0)
        alphas = bytes(surface)[3::4]
        columns = [x - 20 for x in range(200) if any(alphas[x::200])]
        box = paragraph.grapheme(i)[2]
        assert box.left - 1.5 <= columns[0]
        assert columns[-1] + 1 <= box.right + 1.5


# Ranges, words and placeholders

def test_range_in_one_line():
    paragraph = layout('one two three')
    box, = paragraph.range_boxes(4, 7)
    assert box.left == pytest.approx(paragraph.caret(4).x, abs=.05)
    assert box.right == pytest.approx(paragraph.caret(7).x, abs=.05)
    line = paragraph.lines[0]
    assert line.top - 1 <= box.top < box.bottom <= line.top + line.height + 1
    assert paragraph.range_boxes(7, 4) == paragraph.range_boxes(4, 4) == []


def test_range_with_many_styles_is_one_box():
    text = 'many styles'
    paragraph = skia.Paragraph(
        text, [(1, style('Roboto', weight=700 if i % 2 else 400))
               for i in range(len(text))])
    paragraph.layout()
    box, = paragraph.range_boxes(0, len(text))
    assert box.left == 0
    assert box.right == pytest.approx(paragraph.width, abs=.05)


def test_range_over_several_lines():
    paragraph = layout('aaaa bbbb\n\ncccc', 70)
    boxes = paragraph.range_boxes(2, 14)
    # The empty line has none, and the space after "aaaa" isn't included
    assert [box.line for box in boxes] == [0, 1, 3]
    assert boxes[0].right == pytest.approx(paragraph.lines[0].width, abs=.05)


def test_range_that_changes_direction():
    text = 'abc ' + HEBREW + ' def'
    paragraph = layout(text)
    # The end of "abc ", and the first two Hebrew letters, which are on the
    # right
    boxes = paragraph.range_boxes(2, 6)
    assert [box.rtl for box in boxes] == [False, True]
    assert boxes[0].right < boxes[1].left
    assert boxes[1].left == pytest.approx(paragraph.caret(6).x, abs=.05)


def test_more_boxes_than_usual():
    text = ' '.join(['ab', HEBREW] * 30)
    paragraph = layout(text, 120)
    boxes = paragraph.range_boxes(0, len(text))
    assert len(boxes) > 30
    assert boxes == sorted(boxes, key=lambda box: (box.line, box.left))


@pytest.mark.parametrize('start', ['', 'ab '])
@pytest.mark.parametrize('sizes', [(30, 20), (30, 30, 30, 20), (20, 30)])
def test_wrapped_spaces_of_different_sizes(start, sizes):
    # Skia leaves room for some of these spaces between the letters. How far its
    # boxes are off then depends on how wide each piece of text is.
    def places(sizes):
        runs = [(len(start), style()), (1, style(size=31)), (1, style()),
                (1, skia.Placeholder(6, 5)), (1, style(size=25)), (4, style())]
        text = start + '\u05d5\u05d5' + PLACEHOLDER + '\u05d5' + HEBREW
        end = len(text)
        paragraph = skia.Paragraph(
            text + ' ' * len(sizes) + HEBREW * 5,
            [run for run in runs if run[0]] +
            [(1, style(size=size)) for size in sizes] + [(20, style())])
        paragraph.layout(130 if start else 100)
        line = paragraph.lines[0]
        assert (line.visible_end, line.end) == (end, end + len(sizes))
        boxes = [paragraph.grapheme(i)[2] for i in range(end)]
        boxes += paragraph.placeholder_boxes + paragraph.range_boxes(
            len(start) + 1, end - 2)
        x = [value for box in boxes for value in (box.left, box.right)]
        x += [paragraph.caret(i)[0] for i in range(end)]
        y = line.height / 2
        return x, [paragraph.hit_test(x, y)
                   for x in range(int(line.x), int(line.x + line.width))]

    expected, hits = places((20, 20))
    found, found_hits = places(sizes)
    assert found == pytest.approx(expected, abs=.1)
    # Rounding can decide between two carets that are equally near
    assert sum(a != b for a, b in zip(hits, found_hits)) <= 2


@pytest.mark.parametrize('text, font', [
    (FAMILY, 'Emoji'), (ACCENTS, 'DejaVu'), (THAI, 'Thai')])
def test_range_covers_whole_characters(text, font):
    paragraph = layout(text, text_style=style(font))
    whole = paragraph.range_boxes(0, len(text))
    assert len(whole) == 1
    for i in range(len(text)):
        assert paragraph.range_boxes(i, i + 1) == whole


def test_words():
    text = "It isn't " + THUMB + ' ' + HEBREW + ', 1.5'
    paragraph = layout(text)
    words = []
    index = 0
    while index < len(text):
        start, end = paragraph.word(index)
        assert start == index
        assert all(paragraph.word(i) == (start, end)
                   for i in range(start, end))
        words.append(text[start:end])
        index = end
    assert [word for word in words if word.strip(' ,')] == [
        'It', "isn't", THUMB, HEBREW, '1.5']


def test_placeholder_boxes():
    text = THUMB + PLACEHOLDER + 'a' + PLACEHOLDER
    paragraph = skia.Paragraph(text, [
        (2, style('Emoji')), (1, skia.Placeholder(30, 12)), (1, style()),
        (1, skia.Placeholder(7, 9))])
    paragraph.layout()
    first, second = paragraph.placeholder_boxes
    assert first.right - first.left == pytest.approx(30, abs=.05)
    assert first.bottom - first.top == pytest.approx(12, abs=.05)
    assert second.right - second.left == pytest.approx(7, abs=.05)
    assert first.left == pytest.approx(paragraph.caret(2).x, abs=.05)
    assert second.left == pytest.approx(paragraph.caret(4).x, abs=.05)


def test_placeholder_that_is_not_shown():
    text = 'aaaa bbbb ' + PLACEHOLDER
    paragraph = skia.Paragraph(
        text, [(10, style()), (1, skia.Placeholder(9, 9))], max_lines=1)
    paragraph.layout(70)
    assert paragraph.placeholder_boxes == []


# Ink

INK = [
    ('Hxgjpq', 'Roboto', {}),
    ('\xc5\u0301\u0302 ' + ACCENTS, 'DejaVu', {}),  # stacked accents
    ('fjord', 'Roboto', {'italic': True}),
    ('Wide', 'DejaVu', {'weight': 700, 'italic': True}),  # both imitated
    (ARABIC + ' ' + HEBREW, 'DejaVu', {'weight': 700}),
    (HINDI, 'Hindi', {}),
    (THAI + THAI, 'Thai', {}),
    (FAMILY + FLAG, 'Emoji', {}),
    ('____', 'Roboto', {'underline': True}),
    ('strike', 'Roboto', {'strikethrough': True}),
    ('up', 'Roboto', {'baseline_shift': 9, 'letter_spacing': 3})]


@pytest.mark.parametrize('outline', [0, 1, 2.5])
@pytest.mark.parametrize('size', [9, 10.5, 16, 33])
@pytest.mark.parametrize('text, font, kwargs', INK, ids=range(len(INK)))
def test_ink_box_contains_what_is_painted(text, font, kwargs, size, outline):
    paragraph = layout(
        text + '\n' + text, text_style=style(font, size, **kwargs))
    width = int(paragraph.width) + 100
    height = paragraph.height + 100
    boxes = []
    for number in range(2):
        box = paragraph.ink_box(number, number + 1, outline_width=outline)
        boxes.append(box)
        surface = skia.SkiaSurface(width, height)
        # Painting starts at the top of the first line
        top = paragraph.lines[number].top
        paragraph.paint(surface, 50, 50, start=number, stop=number + 1,
                        outline_width=outline)
        alphas = bytes(surface)[3::4]
        columns = [x - 50 for x in range(width) if any(alphas[x::width])]
        rows = [y - 50 + top for y in range(height)
                if any(alphas[y * width:(y + 1) * width])]
        painted = columns[0], rows[0], columns[-1] + 1, rows[-1] + 1
        left, top, right, bottom = box
        assert left <= painted[0] and top <= painted[1]
        assert right >= painted[2] and bottom >= painted[3]
        # Not much more than that
        slack = 4 + size / 8 + outline
        assert painted[0] - left <= slack and painted[1] - top <= slack
        assert right - painted[2] <= slack and bottom - painted[3] <= slack
    left, top, right, bottom = zip(*boxes)
    assert paragraph.ink_box(outline_width=outline) == (
        min(left), min(top), max(right), max(bottom))
    assert paragraph.ink_box(1, 2, [7.5], outline) == (
        left[1] + 7, top[1], right[1] + 8, bottom[1])


def test_lines_without_ink():
    paragraph = layout('a\n\n  \nb')
    assert [paragraph.ink_box(i, i + 1) is None for i in range(4)] == [
        False, True, True, False]
