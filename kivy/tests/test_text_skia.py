'''
Tests for the ``skia`` text provider: what it does differently from the other
ones, and what only it can do. What all providers have to do is in
``test_text_contract.py``. They're skipped if Kivy was built without Skia.
'''

import subprocess
import sys

import pytest

from kivy.tests.common import requires_graphics
from kivy.tests.text_common import (
    MONO, assert_close, columns, create_label, font_path, image, ink_amount,
    ink_box, line_height)

HEBREW = '\u05e9\u05dc\u05d5\u05dd'
ROBOTO = font_path('Roboto-Regular.ttf')
ITALIC = font_path('Roboto-Italic.ttf')
DEJAVU = font_path('DejaVuSans.ttf')


@pytest.fixture(autouse=True)
def provider(kivy_init):
    from kivy.core.text import LabelBase

    if LabelBase.get_provider_class('skia') is None:
        pytest.skip('Kivy was built without Skia')
    return 'skia'


@pytest.fixture(params=[False, True], ids=['plain', 'markup'])
def markup(request):
    return request.param


@pytest.fixture
def messages(monkeypatch):
    '''What is logged as a warning or an error.'''
    from kivy.logger import Logger

    found = []
    monkeypatch.setattr(Logger, 'warning', found.append)
    monkeypatch.setattr(Logger, 'error', found.append)
    return found


def make(text, markup=False, **options):
    return create_label('skia', text, markup, **options)


def painted(text, **options):
    label = make(text, True, **options)
    label.texture.bind()
    return label


class TestProvider:

    def test_it_is_not_the_default(self):
        from kivy.core.text import LabelBase

        providers = LabelBase.available_providers()
        assert providers[-1] == 'skia'

    def test_markup_class(self):
        from kivy.core.text import LabelBase
        from kivy.core.text.markup import get_markup_label_class

        assert issubclass(get_markup_label_class('skia'),
                          LabelBase.get_provider_class('skia'))

    @pytest.mark.parametrize('module', [
        'kivy.core.text', 'kivy.core.text_layout', 'kivy.core.text.markup'])
    def test_import_order(self, module):
        # text_layout and kivy.core.text import each other
        code = (f'import {module}; from kivy.core.text import LabelBase; '
                'assert LabelBase.get_provider_class("skia")')
        subprocess.run([sys.executable, '-c', code], check=True, timeout=60)

    def test_as_the_only_provider(self):
        code = '''
import os
os.environ['KIVY_TEXT'] = 'skia'
from kivy.core.text import Label
from kivy.core.text.markup import MarkupLabel, get_markup_label_class
from kivy.uix.label import CoreMarkupLabel
assert Label.__name__ == 'LabelSkia'
assert issubclass(MarkupLabel, Label)
assert MarkupLabel is CoreMarkupLabel is get_markup_label_class('skia')
label = MarkupLabel(text='a[b]b[/b]')
label.render()
'''
        subprocess.run([sys.executable, '-c', code], check=True, timeout=60)


class TestInk:
    '''Letters can go outside the box of their line. The label has room for
    them.'''

    @requires_graphics
    @pytest.mark.parametrize('text, font, size', [
        ('Wolf', ITALIC, 60), ('fjord f', ITALIC, 60),
        ('\u1ea4\u1ec4\u1ed8', ROBOTO, 12),
        ('\u0628\u0651\u064e\u0650\u0645\u0651\u0650', DEJAVU, 60),
    ], ids=['slanted', 'both ends', 'accents', 'arabic marks'])
    def test_nothing_is_cut_off(self, markup, text, font, size):
        options = {'font_name': font, 'font_size': size, 'markup': markup}
        label = make(text, **options)
        # far more room than needed
        roomy = make(text, padding=[size] * 4, **options)
        # CoreText can make the edges a tiny bit wider than it says
        assert ink_amount(label) == pytest.approx(
            ink_amount(roomy), rel=0.0005)

    @requires_graphics
    @pytest.mark.parametrize('halign', ['left', 'right'])
    def test_with_a_width(self, halign):
        options = {'font_name': ITALIC, 'font_size': 60, 'halign': halign}
        natural = make('Wolf', **options)
        label = make('Wolf', text_size=(natural.size[0] + 20, None), **options)
        assert label.size[1] == natural.size[1]
        assert ink_amount(label) == pytest.approx(
            ink_amount(natural), rel=0.01)

    def test_usual_letters_do_not_change_the_height(self):
        heights = {make(text, font_name=ROBOTO).size[1]
                   for text in ('a', 'gjpqy', 'HTl', '(|)', '\u00c9\u00c4')}
        assert len(heights) == 1

    @pytest.mark.parametrize('font', [ROBOTO, ITALIC, DEJAVU])
    @pytest.mark.parametrize('padding', [0, 2.5, 7])
    def test_its_own_size_is_enough(self, markup, font, padding):
        for text in ('Wolf', 'Hello world', 'AVATAR To', f'a {HEBREW}'):
            for size in (12, 15.5, 33):
                for halign in ('left', 'center', 'right'):
                    options = {
                        'font_name': font, 'font_size': size, 'markup': markup,
                        'padding': [padding] * 4, 'halign': halign}
                    natural = make(text, **options).size
                    label = make(text, text_size=(natural[0], None), **options)
                    assert label.size == natural


class TestLines:

    @requires_graphics
    def test_line_height_is_added_to_the_first_line(self, provider, markup):
        height = line_height(provider)
        label = make('Hg', markup, line_height=2)
        assert_close(label.size[1:], [2 * height])
        assert ink_box(label)[1] > ink_box(make('Hg', markup))[1]

    @requires_graphics
    def test_spaces_at_a_wrap_are_never_shown(self, provider, markup):
        options = {'text_size': (columns(provider, 7), None),
                   'markup': markup, 'halign': 'right'}
        assert image(make('aaaa   bbbb', strip_reflow=False, **options)) == \
            image(make('aaaa\nbbbb', **options))

    @requires_graphics
    def test_tags_are_no_place_to_break_a_line(self, provider):
        options = {'text_size': (columns(provider, 7), None)}
        assert image(make('aaa bb[b][/b]bb[i][/i]b', True, **options)) == \
            image(make('aaa\nbbbbb', True, **options))

    @requires_graphics
    def test_words_look_the_same_across_tags(self):
        options = {'font_name': ROBOTO, 'font_size': 40, 'markup': True}
        assert image(make('A[ref=x]VAT[/ref]AR', **options)) == \
            image(make('AVATAR', **options))

    @requires_graphics
    def test_different_sizes_have_one_baseline(self):
        label = make('[color=ff0000]H[/color][size=40][color=00ff00]H[/color]'
                     '[/size]', True, color=(0, 0, 0, 0))
        small, large = ink_box(label, 0), ink_box(label, 1)
        assert small[3] == large[3]
        assert small[1] > large[1]

    @requires_graphics
    def test_each_paragraph_has_its_own_direction(self):
        label = make(f'abc\n{HEBREW}', font_name=DEJAVU, halign='auto',
                     text_size=(300, None))
        half = label.size[1] // 2
        pixels = label.texture.pixels[3::4]
        rows = [pixels[i:i + 300] for i in range(0, len(pixels), 300)]
        # Latin at the left, Hebrew at the right
        assert not any(any(row[150:]) for row in rows[:half])
        assert not any(any(row[:150]) for row in rows[half:])

    @pytest.mark.parametrize('tab_width', [4, 8])
    def test_tabs(self, provider, markup, tab_width):
        char = make('m').get_extents('m' * 100)[0] / 100
        for text, end in (('\tb', tab_width + 1), ('aa\tb', tab_width + 1)):
            label = make(text, markup, tab_width=tab_width)
            assert_close(label.size[:1], [end * char], 1)

    @requires_graphics
    @pytest.mark.parametrize('end', ['\r\n', '\u2028'])
    def test_line_ends(self, end):
        assert image(make(f'aa{end}bb')) == image(make('aa\nbb'))

    @pytest.mark.parametrize('text_size, expected', [
        ((0, None), (1, 3)), ((None, 0), (3, 1)), ((0, 0), (1, 1))])
    def test_sizes_of_0(self, provider, markup, text_size, expected):
        # As on the first frame of an app
        char, height = make('m').get_extents('m')
        text = 'aaa' if text_size[0] == 0 else 'aaa\naaa'
        label = make(text, markup, text_size=text_size)
        assert_close(label.size, (expected[0] * char, expected[1] * height), 3)

    @pytest.mark.parametrize('option', ['font_size', 'line_height'])
    @pytest.mark.parametrize('value', [0, 0.5, -1])
    def test_very_small_values(self, markup, option, value):
        # As at the start of an animation
        make('Hello', markup, **{option: value}).texture.bind()

    def test_blank_line_with_limit_render_to_text_bbox(self, provider):
        options = {'limit_render_to_text_bbox': True}
        height = make('aa\nbb', **options).size[1]
        assert make('aa\n\nbb', **options).size[1] == \
            height + line_height(provider)


class TestShorten:

    @pytest.mark.timeout(60)
    @pytest.mark.parametrize('side', ['left', 'center', 'right'])
    @pytest.mark.parametrize('split_str', [' ', 'a', 'aa', 'ab'])
    @pytest.mark.parametrize('text', [
        ' aaaa bbbb cccc ', 'a' * 30, 'ab' * 15, 'aab baa ' * 5])
    def test_split_str_at_the_ends(
            self, provider, markup, side, split_str, text):
        for count in (5, 9, 14):
            label = make(
                text, markup, shorten=True, shorten_from=side,
                split_str=split_str, text_size=(columns(provider, count), None))
            assert label.is_shortened
            assert_close(label.size[1:], [line_height(provider)])

    @pytest.mark.parametrize('side', ['left', 'center', 'right'])
    @pytest.mark.parametrize('text', [
        f'{HEBREW} ' * 9, 'e\u0301' * 40, f'abc {HEBREW} 123 ' * 4, 'fjordf' * 9],
        ids=['hebrew', 'accents', 'both directions', 'slanted'])
    def test_it_stays_one_line(self, markup, side, text):
        for width in range(100, 200, 7):
            label = make(
                text, markup, font_name=ITALIC, font_size=33, shorten=True,
                shorten_from=side, split_str='', text_size=(width, None))
            assert label.is_shortened
            assert len(label._layout.lines) == 1
            assert '...' in label._layout.text
            # Nothing comes between a letter and its accent
            assert '.\u0301' not in label._layout.text


class TestMarkup:

    @pytest.mark.parametrize('tag, name', [
        ('size=abc', 'size'), ('size=-5', 'size'), ('size=0', 'size'),
        ('size=', 'size'), ('font=missing', 'font'),
        ('font_features=???', 'font_features')])
    @requires_graphics
    def test_bad_values(self, messages, tag, name):
        label = make(f'a[{tag}]b[/{name}]c', True)
        assert image(label) == image(make('abc', True))
        assert any(tag in str(message) for message in messages)

    def test_closing_tag_without_an_opening_one(self, messages):
        assert make('a[/b]b[/sub]', True).size == make('ab').size
        assert messages

    @requires_graphics
    def test_nested_tags(self):
        options = {'font_name': ROBOTO, 'markup': True}
        nested = make('[size=30]a[size=15]b[/size]c[/size]d', **options)
        flat = make('[size=30]a[/size][size=15]b[/size][size=30]c[/size]d',
                    **options)
        assert image(nested) == image(flat)

    def test_sub_and_sup(self):
        plain = make('aa')
        label = painted('a[sub][ref=x]a[/ref][/sub][sup][ref=y]a[/ref][/sup]')
        assert_close([label.size[0]], plain.size[:1])
        assert label.refs['x'][0][3] > label.refs['y'][0][3]

    def test_ref_in_text_with_different_sizes(self):
        label = painted('[size=60]A[/size] [ref=x]bb[/ref]')
        box, = label.refs['x']
        width, height = label.get_extents('bb')
        assert_close((box[2] - box[0], box[3] - box[1]), (width, height), 2)
        # It's at the baseline, so further down than the middle
        assert box[1] > label.size[1] / 3

    def test_ref_in_text_from_right_to_left(self):
        label = painted(f'[ref=x]{HEBREW}[/ref] {HEBREW} {HEBREW}',
                        font_name=DEJAVU)
        box, = label.refs['x']
        # The first word is at the right
        assert_close([box[2]], label.size[:1], 2)
        assert box[0] > label.size[0] / 2

    def test_ref_with_two_directions(self):
        # In a line, "abc HEBREW" is not one box if only a part of it is in it
        label = painted(f'ab [ref=x]cd {HEBREW[:2]}[/ref]{HEBREW[2:]} ef',
                        font_name=DEJAVU)
        assert len(label.refs['x']) == 2

    def test_anchors_that_are_left_out(self):
        label = painted('a[anchor=x]a\nbb\n[anchor=y]cc', max_lines=2)
        assert list(label.anchors) == ['x']

    def test_ellipsis_options(self):
        label = make('aaaa bbbb cccc', True, shorten=True, split_str='',
                     shorten_from='right', text_size=(100, None))
        label.options['ellipsis_options'] = {'font_size': 40}
        label.refresh()
        assert label.size[1] > make('a').size[1]


class TestMessages:

    def test_missing_characters(self, messages, monkeypatch):
        from kivy.core.text import text_skia

        monkeypatch.setattr(text_skia, '_reported', set())
        # A noncharacter, which no font has
        for _ in range(3):
            make('a\U0001fffe')
        message, = messages
        assert 'U+1FFFE' in message
        make('a\U0001fffe', font_name=ROBOTO)
        assert len(messages) == 2

    @requires_graphics
    def test_text_that_is_too_large(self, messages, monkeypatch, markup):
        from kivy.core.text import text_skia

        monkeypatch.setattr(text_skia, '_SAFE_TEXTURE_SIZE', 100)
        monkeypatch.setattr(text_skia, '_max_texture_size', lambda: 100)
        text = '\n'.join('abcdefgh')
        label = make(text, markup, valign='bottom')
        label.refresh()
        message, = messages
        assert '100' in message
        # The first lines are there
        assert label.size[1] == 100
        count = 100 // line_height('skia')
        monkeypatch.undo()
        expected = make('\n'.join('abcdefgh'[:count]), markup)
        assert ink_amount(label) == ink_amount(expected)

        label.text = 'm' * 50
        label.refresh()
        label.texture.bind()


class TestFonts:

    def test_registered_again(self):
        from kivy.core.text import LabelBase

        sizes = []
        try:
            for file in (ROBOTO, MONO, ROBOTO):
                LabelBase.register('TextSkia', file)
                sizes.append(make('illi', font_name='TextSkia').size)
        finally:
            del LabelBase._fonts['TextSkia']
        assert sizes[0] == sizes[2] != sizes[1]

    def test_missing_file(self):
        with pytest.raises(OSError):
            make('a', font_name='missing')


class TestPaint:

    def test_layout_is_dropped(self, markup):
        label = make('Hello', markup)
        assert label._layout is not None
        label.texture.bind()
        assert label._layout is None

    @requires_graphics
    def test_mipmap(self, markup):
        label = make('Hello', markup, mipmap=True)
        assert label.texture.mipmap
        assert ink_amount(label) == ink_amount(make('Hello', markup))

    @requires_graphics
    @pytest.mark.parametrize('width', [1, 3])
    def test_outline(self, markup, width):
        plain = make('Hg', markup)
        label = make('Hg', markup, outline_width=width,
                     outline_color=(1, 0, 0, 1), color=(0, 1, 0, 1))
        assert_close(label.size, [size + 2 * width for size in plain.size])
        inner, outer = ink_box(label, 1), ink_box(label, 0)
        assert_close([inner[0] - outer[0], inner[1] - outer[1]],
                     [width, width])
