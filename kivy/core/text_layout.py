'''
Text layout
===========

.. versionadded:: 3.0.0

.. warning::
    This is provisional. It can still change in a later release.

:class:`TextLayout` breaks styled text into lines, answers questions about
places in it, and paints it. Use it for a widget that needs more than
:class:`~kivy.uix.label.Label` and :class:`~kivy.uix.textinput.TextInput` can
do::

    from kivy.core.text_layout import (
        ParagraphStyle, Placeholder, Span, TextLayout, TextStyle)

    normal = TextStyle(font_name='Roboto', font_size=16)
    strong = normal.replace(bold=True, color=(1, 0, 0, 1))

    layout = TextLayout(
        [Span('Hello ', normal), Span('world', strong), Placeholder(24, 24)],
        ParagraphStyle(halign='center'),
        width=300)

    layout.hit_test(40, 5)      # which place is at this point
    layout.range_boxes(6, 11)   # where "world" is

    target = layout.create_target(*layout.size)
    layout.paint(target)
    texture = Texture.create(size=layout.size, colorfmt='rgba')
    texture.blit_buffer(target, colorfmt='rgba')
    texture.flip_vertical()

- Places in the text are indices into :attr:`TextLayout.text`.
- Coordinates and sizes are numbers of pixels. The origin is at the top left,
  and y goes down. Use :func:`~kivy.metrics.sp` for font sizes.
- Only one thread at a time can use a layout. Different threads can use
  different ones.

It needs Kivy's Skia extension. Without it, :class:`TextLayout` raises a
:class:`RuntimeError`.
'''

import re
from bisect import bisect_right
from collections import namedtuple
from dataclasses import dataclass, field, fields, replace
from math import ceil, floor
from unicodedata import bidirectional

from kivy.core.text import DEFAULT_FONT, LabelBase
from kivy.utils import path_to_str

try:
    from kivy.lib import skia
except ImportError as e:
    skia = None
    _skia_error = e

__all__ = ('TextLayout', 'Span', 'Placeholder', 'TextStyle', 'ParagraphStyle',
           'RasterTarget', 'Line', 'Box', 'Caret')

# Widths can be a hair larger than the room that the text was laid out in.
# This much of a pixel is ignored.
_SLACK = 0.05

# How often tabs are placed again after they changed where lines are wrapped.
# Each time, at least one more line is right.
_TAB_PASSES = 10

_HINTING = {None: 'none', 'normal': 'slight', 'light': 'slight', 'mono': 'full'}

# A font feature as in CSS, "liga" 0, or as in Pango, liga=0 or -liga
_FEATURE = re.compile(
    r'''\s*([+-]?)(?:"([ -~]{4})"|'([ -~]{4})'|(\w{4}))'''
    r'''\s*=?\s*(\d+|on|off|)\s*''', re.ASCII)

# Text without any of these only goes to the right
_RIGHT_TO_LEFT = re.compile(
    '[\u0590-\u08ff\u200f\u202b\u202e\u2067\u2068\ufb1d-\ufdff\ufe70-\ufefc'
    '\U00010800-\U00010fff\U0001e800-\U0001efff]')

# What separates paragraphs that can have different directions
_PARAGRAPH_END = re.compile('[\n\u2029]')

# The font files that Skia has for a name
_registered = {}


def _find_font(name):
    # Give Skia the files that Label would use, and return its name for them
    name = path_to_str(name)
    files = LabelBase._fonts.get(name)
    if files is None:
        files = (LabelBase._find_font_file(name, LabelBase._fonts_cache),)
    if _registered.get(name) != files:
        # LabelBase has the regular file again where a style has none. Skia then
        # makes the letters bold or slanted by itself.
        regular, *others = files
        skia.register_font(
            name, regular, *(None if f == regular else f for f in others))
        _registered[name] = files
    return name


def _parse_features(text):
    features = {}
    for part in text.split(',') if text.strip() else ():
        match = _FEATURE.fullmatch(part)
        if not match:
            raise ValueError('invalid font_features: {!r}'.format(text))
        sign, *tags, value = match.groups()
        features[''.join(filter(None, tags))] = \
            int(value) if value.isdigit() else int(
                value != 'off' and sign != '-')
    return features


def _unpickle(cls, values):
    return cls(**values)


class _Style:
    # What the two styles share

    def replace(self, **changes):
        '''A copy with some options changed.'''
        return replace(self, **changes)

    def __reduce__(self):
        # Without what belongs to Skia
        return _unpickle, (type(self), {
            item.name: getattr(self, item.name)
            for item in fields(self) if item.init})


@dataclass(frozen=True, kw_only=True)
class TextStyle(_Style):
    '''How a part of a text looks. It can't be changed, and any number of spans
    can use it.

    Options that :class:`~kivy.uix.label.Label` has too work the same here. The
    others are:

    - `letter_spacing`: pixels to add after each letter.
    - `baseline_shift`: how many pixels to move the text up, or down if it's
      negative.

    A bad value raises :class:`ValueError`, and a font file that doesn't exist
    :class:`OSError`. If a font has no file for bold or italic, its regular
    letters are made bolder or slanted.
    '''

    font_name: str = DEFAULT_FONT
    font_size: float = 15
    color: tuple = (1, 1, 1, 1)
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strikethrough: bool = False
    text_language: str = None
    font_features: str = ''
    font_kerning: bool = True
    font_hinting: str = 'normal'
    font_blended: bool = True
    letter_spacing: float = 0
    baseline_shift: float = 0
    _native: object = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        # Properties of widgets have lists, which can't be hashed
        object.__setattr__(self, 'color', tuple(self.color))
        if self.font_hinting not in _HINTING:
            raise ValueError(
                'invalid font_hinting: {!r}'.format(self.font_hinting))
        object.__setattr__(
            self, '_native', skia and self._make(self.letter_spacing))

    def _make(self, letter_spacing):
        features = None
        if self.font_features or not self.font_kerning:
            features = {} if self.font_kerning else {'kern': 0}
            features.update(_parse_features(self.font_features))
        language = self.text_language
        return skia.TextStyle(
            _find_font(self.font_name), self.font_size, self.color,
            weight=700 if self.bold else 400, italic=self.italic,
            underline=self.underline, strikethrough=self.strikethrough,
            letter_spacing=letter_spacing, baseline_shift=-self.baseline_shift,
            language=language and language.replace('_', '-'),
            features=features, antialias=self.font_blended,
            hinting=_HINTING[self.font_hinting])

    def _space_width(self):
        paragraph = skia.Paragraph(' ', [(1, self._make(0))])
        paragraph.layout()
        return paragraph.width


@dataclass(frozen=True, kw_only=True)
class ParagraphStyle(_Style):
    '''How the lines of a text are arranged. It can't be changed.

    - `halign`: ``'left'``, ``'center'``, ``'right'``, ``'justify'`` or
      ``'auto'``, which is the side where the text starts.
    - `base_direction`: ``'ltr'`` or ``'rtl'``. With None, each paragraph has
      the direction of its first letter. ``'weak_ltr'`` and ``'weak_rtl'`` do
      the same, and say which direction a text without letters has.
    - `line_height`: a factor for the height of the lines.
    - `line_spacing`: pixels between the lines. If it's negative, they overlap.
    - `max_lines`: leave out the lines after that. 0 is no limit.
    - `ellipsis`: what to show at the end if `max_lines` leaves something out.
    - `tab_width`: how far apart tab stops are, in spaces of the first style.
    - `strut`: a :class:`TextStyle`. All lines get the height of its font,
      whatever is in them.
    - `outline_width`, `outline_color`: the outline of all letters.

    A bad value raises :class:`ValueError`.
    '''

    halign: str = 'auto'
    base_direction: str = None
    line_height: float = 1.0
    line_spacing: float = 0
    max_lines: int = 0
    ellipsis: str = ''
    tab_width: float = 4
    strut: TextStyle = None
    outline_width: float = 0
    outline_color: tuple = (0, 0, 0, 1)

    def __post_init__(self):
        object.__setattr__(self, 'outline_color', tuple(self.outline_color))
        for name, valid in (
                ('halign', self.halign in (
                    'auto', 'left', 'center', 'right', 'justify')),
                ('base_direction', self.base_direction in (
                    None, 'ltr', 'rtl', 'weak_ltr', 'weak_rtl')),
                ('line_height', 0 < self.line_height < 1000),
                ('max_lines', self.max_lines >= 0),
                ('tab_width', self.tab_width > 0),
                ('outline_width', self.outline_width >= 0),
                ('outline_color', len(self.outline_color) in (3, 4))):
            if not valid:
                raise ValueError(
                    'invalid {}: {!r}'.format(name, getattr(self, name)))


@dataclass(frozen=True)
class Span:
    '''A piece of text and its :class:`TextStyle`.'''

    text: str
    style: TextStyle


@dataclass(frozen=True)
class Placeholder:
    '''Free space in a text, for example for a picture. In the text it's one
    character, U+FFFC.

    `align` says where it goes: on the baseline (``'above'``), under it
    (``'below'``), or at the ``'top'``, ``'middle'`` or ``'bottom'`` of the line.
    '''

    width: float
    height: float
    align: str = 'above'

    def __post_init__(self):
        if self.align not in ('above', 'below', 'top', 'middle', 'bottom'):
            raise ValueError('invalid align: {!r}'.format(self.align))
        if not (0 <= self.width < 1e6 and 0 <= self.height < 1e6):
            raise ValueError('invalid placeholder size: {} x {}'.format(
                self.width, self.height))


Line = namedtuple('Line', (
    'start', 'end', 'visible_end', 'hard_break', 'top', 'height', 'baseline',
    'x', 'width', 'full_width'))
Line.__doc__ = '''A line of a :class:`TextLayout`.

- `start`, `end`: which part of the text it has, without the newline.
- `visible_end`: `end` without the spaces before it.
- `hard_break`: False if the text is wrapped here.
- `top`, `height`: whole pixels.
- `baseline`: whole pixels from the top of the line.
- `x`, `width`: where the text is, without the spaces at its end.
- `full_width`: the width with these spaces, unless the text is wrapped here.
'''

Box = namedtuple('Box', ('left', 'top', 'right', 'bottom', 'line', 'rtl'))
Box.__doc__ = '''A box around text in a :class:`TextLayout`, and the number of its
line. It's as high as the letters, which can be less than the line. `rtl` is True
if the text goes to the left.
'''

Caret = namedtuple('Caret', ('x', 'top', 'bottom', 'line', 'rtl'))
Caret.__doc__ = '''Where a caret goes: `x`, the `top` and `bottom` of its line,
and the number of that line. `rtl` is the direction of the character that it's
next to.
'''


if skia:
    class RasterTarget(skia.SkiaSurface):
        '''RGBA pixels that :meth:`TextLayout.paint` draws into, made by
        :meth:`TextLayout.create_target`. `width` and `height` are its size.

        :meth:`~kivy.graphics.texture.Texture.blit_buffer` can read it. It has
        the buffer protocol, with one byte per channel, rows from the top, and
        colors that aren't multiplied by alpha.
        '''

        __slots__ = ('_mask',)

        def clear(self):
            '''Make all pixels transparent.'''
            super().clear()
else:
    class RasterTarget:
        pass


def _base_direction(text):
    # That of the first letter, or None. Text inside isolates doesn't count.
    if not _RIGHT_TO_LEFT.search(text):
        return 'ltr' if any(bidirectional(c) == 'L' for c in text) else None
    depth = 0
    for char in text:
        kind = bidirectional(char)
        if kind in ('LRI', 'RLI', 'FSI'):
            depth += 1
        elif kind == 'PDI':
            depth = max(0, depth - 1)
        elif depth == 0 and kind in ('L', 'R', 'AL'):
            return 'ltr' if kind == 'L' else 'rtl'
    return None


def _split_directions(text, base_direction):
    # The parts of a text that have one direction: (start, end, rtl). The
    # character between two of them ends a paragraph.
    default = base_direction in ('rtl', 'weak_rtl')
    if base_direction in ('ltr', 'rtl') or not _RIGHT_TO_LEFT.search(text):
        if default and base_direction == 'weak_rtl':
            default = _base_direction(text) is None
        return [(0, len(text), default)]
    parts = []
    start = 0
    for end in [m.start() for m in _PARAGRAPH_END.finditer(text)] + [len(text)]:
        direction = _base_direction(text[start:end])
        rtl = None if direction is None else direction == 'rtl'
        # One without letters goes with the one before, or after at the start
        if parts and (rtl is None or parts[-1][2] in (None, rtl)):
            first, _, before = parts.pop()
            parts.append((first, end, before if rtl is None else rtl))
        else:
            parts.append((start, end, rtl))
        start = end + 1
    return [(start, end, default if rtl is None else rtl)
            for start, end, rtl in parts]


class _Part:
    # Paragraphs that follow each other and have the same direction. They are one
    # paragraph for Skia, which has only one direction for each.

    def __init__(self, text, runs, start, rtl):
        self.text = text
        self.runs = runs            # (length, TextStyle or Placeholder)
        self.start = start
        self.rtl = rtl
        self.tabs = {}              # their places, and how wide they are
        self.max_lines = None
        self.whole = None           # the paragraph with all of the text
        self.shown = None           # the one to show, which can end earlier
        self.end = 0                # where that one ends
        self.hidden = False         # if max_lines left it out
        self.line = 0               # the number of its first line
        self.top = 0


class TextLayout:
    '''Text in lines. The text and the styles can't be changed. The width can,
    with :meth:`set_width`.

    - `spans`: a sequence of :class:`Span` and :class:`Placeholder`. There must
      be a :class:`Span` even if the text is empty, because its style says how
      high the line is.
    - `style`: a :class:`ParagraphStyle`.
    - `width`: the text is wrapped to fit into that many pixels. With None, only
      newlines end a line.
    '''

    #: What this implementation can do. Another one could have less.
    capabilities = frozenset((
        'bidi', 'color_glyphs', 'ellipsis', 'font_fallback', 'font_features',
        'grapheme_navigation', 'hit_test', 'justify', 'letter_spacing',
        'placeholders', 'script_itemization', 'shaping', 'spans'))

    def __init__(self, spans, style=ParagraphStyle(), width=None):
        if skia is None:
            raise RuntimeError(
                'TextLayout needs Kivy\'s Skia extension, which could not be '
                'imported: {}'.format(_skia_error))
        spans = list(spans)
        styles = [span.style for span in spans if isinstance(span, Span)]
        if not styles:
            raise ValueError('a text needs at least one Span')
        text = ''.join(
            span.text if isinstance(span, Span) else '\ufffc' for span in spans)
        if not text.isascii():
            # Half of a surrogate pair isn't a character, and can't be encoded
            text = re.sub('[\ud800-\udfff]', '\ufffd', text)
        self._text = text
        self._style = style
        self._first_style = styles[0]
        runs = [
            (len(span.text), span.style) if isinstance(span, Span)
            else (1, span) for span in spans]
        colors = {item.color for length, item in runs
                  if length and isinstance(item, TextStyle)}
        # Only text in one color can be painted as a mask
        self._color = colors.pop() if len(colors) == 1 and \
            not style.outline_width else None
        parts = _split_directions(text, style.base_direction)
        if len(parts) == 1:
            self._parts = [_Part(text, runs, 0, parts[0][2])]
        else:
            self._parts = [
                _Part(text[start:end], _cut_runs(runs, start, end), start, rtl)
                for start, end, rtl in parts]
        if '\t' in text:
            for part in self._parts:
                part.tabs = dict.fromkeys(
                    [m.start() for m in re.finditer('\t', part.text)])
        self.set_width(width)

    # Laying out

    def set_width(self, width):
        '''Wrap the text to another `width`. This is much faster than a new
        layout.'''
        self._width = width
        room = None if width is None else max(0, width) + _SLACK
        max_lines = self._style.max_lines
        self._parts_shown = shown = []
        self._truncated = False
        self._min_width = self._max_width = 0
        left = max_lines
        for part in self._parts:
            part.hidden = max_lines > 0 and left == 0
            self._lay_out(part, room, left or max_lines)
            self._min_width = max(self._min_width, part.whole.min_width)
            self._max_width = max(self._max_width, part.whole.max_width)
            if part.hidden:
                self._truncated = True
                continue
            shown.append(part)
            self._truncated |= part.whole.truncated
            if max_lines:
                left -= len(part.shown.lines)
        if self._truncated and self._style.ellipsis:
            self._add_ellipsis(shown[-1], room)
        self._place_lines()

    def _make(self, part, text, runs, tabs, max_lines, justify=None):
        # A paragraph for Skia
        items = []
        at = 0
        for length, item in runs:
            if not isinstance(item, TextStyle):
                items.append((1, skia.Placeholder(
                    item.width, item.height, item.align)))
            elif not tabs or not length:
                items.append((length, item._native))
            else:
                # Each tab is a letter with as much space after it as needed.
                # That keeps it a tab for the order of mixed directions.
                first = at
                for tab, extra in tabs.items():
                    if at <= tab < at + length:
                        items += [(tab - first, item._native), (1, item._make(
                            extra or 0))]
                        first = tab + 1
                items.append((at + length - first, item._native))
            at += length
        style = self._style
        if justify is None:
            justify = style.halign == 'justify'
        return skia.Paragraph(
            text, [item for item in items if item[0] or not text],
            rtl=part.rtl, justify=justify, max_lines=max_lines,
            ellipsis=style.ellipsis or None, line_height=style.line_height,
            line_spacing=round(style.line_spacing),
            strut=style.strut and style.strut._native)

    def _lay_out(self, part, room, max_lines):
        if part.tabs:
            self._place_tabs(part, room, max_lines)
        if part.whole is None or part.tabs or part.max_lines != max_lines:
            part.whole = self._make(
                part, part.text, part.runs, part.tabs, max_lines)
        part.max_lines = max_lines
        part.whole.layout(room)
        part.shown = part.whole
        part.end = len(part.text)

    def _place_tabs(self, part, room, max_lines):
        # Lay out the text to find where the tabs are, and make each as wide as
        # it takes to reach the next stop. That can change where lines are
        # wrapped, so repeat it until nothing changes.
        space = self._first_style._space_width()
        stop = self._style.tab_width * space
        extra = part.tabs
        for tab in extra:
            extra[tab] = 0
        for _ in range(_TAB_PASSES):
            paragraph = self._make(
                part, part.text, part.runs, extra, max_lines, False)
            paragraph.layout(room)
            lines = paragraph.lines
            changed = False
            moved = 0
            last = None
            for tab in extra:
                box = paragraph.grapheme(tab)[2]
                if box is None:     # not shown
                    continue
                if box.line != last:
                    last = box.line
                    moved = 0
                line = lines[last]
                before = (line.x + line.width - box.right if part.rtl
                          else box.left - line.x) + moved
                natural = box.right - box.left - extra[tab]
                width = stop - before % stop
                if width < space / 2:
                    width += stop
                change = width - natural - extra[tab]
                if abs(change) > 0.01:
                    extra[tab] += change
                    moved += change
                    changed = True
            if not changed:
                break

    def _add_ellipsis(self, part, room):
        # Skia adds it if a line is cut, but not if the last line ends at a
        # newline. Then it goes into the text.
        end = part.shown.lines[-1].end
        if end < len(part.text) and not _PARAGRAPH_END.match(
                part.text, end) and part.text[end] not in '\v\f\u2028':
            return
        ellipsis = self._style.ellipsis
        runs = _cut_runs(part.runs, 0, end)
        style = next((item for _, item in reversed(runs)
                      if isinstance(item, TextStyle)), self._first_style)
        part.shown = self._make(
            part, part.text[:end] + ellipsis, runs + [(len(ellipsis), style)],
            {tab: extra for tab, extra in part.tabs.items() if tab < end},
            part.max_lines)
        part.shown.layout(room)
        part.end = end

    def _place_lines(self):
        # Put the lines of all parts below each other, and align them
        halign = self._style.halign
        spacing = round(self._style.line_spacing)
        found = [part.shown.lines for part in self._parts_shown]
        room = self._width
        if room is None:
            room = max([line.full_width for lines in found for line in lines])
        self._size = (max(0, ceil(room - _SLACK)), 0)
        self._lines = result = []
        self._moves = moves = []    # how far each line is moved to the right
        top = 0
        for part, lines in zip(self._parts_shown, found):
            part.line = len(result)
            part.top = top
            align = halign
            if halign in ('auto', 'justify'):
                align = 'right' if part.rtl else 'left'
            for (start, end, visible_end, hard_break, line_top, height,
                 baseline, x, width, full_width) in lines:
                free = room - full_width
                if free < 0:
                    # It doesn't fit. Show the side where one starts to read.
                    move = free if part.rtl else 0
                elif align == 'center':
                    move = free / 2
                else:
                    move = free if align == 'right' else 0
                if part.rtl:
                    # Spaces at the end are to the left of x
                    move -= x - (full_width - width)
                moves.append(move)
                result.append(Line(
                    start + part.start, min(end, part.end) + part.start,
                    min(visible_end, part.end) + part.start, hard_break,
                    line_top + top, height, baseline, x + move, width,
                    full_width))
            last = result[-1]
            top = last.top + max(1, last.height + spacing)
        self._size = self._size[0], last.top + last.height
        self._lines = tuple(result)

    # What it was made from, and what came out

    @property
    def text(self):
        '''The text of all spans. A :class:`Placeholder` is U+FFFC.'''
        return self._text

    @property
    def width(self):
        '''The width that the text was wrapped to, or None.'''
        return self._width

    @property
    def lines(self):
        '''A tuple of :class:`Line`, at least one.'''
        return self._lines

    @property
    def size(self):
        '''The room that the text takes, as whole pixels: :attr:`width`, or that
        of the widest line if it's None, and the height of all lines. Outlines
        and accents can go outside; see :meth:`ink_box`.'''
        return self._size

    @property
    def min_width(self):
        '''The width of the widest part that can't be wrapped, such as a
        word.'''
        return self._min_width

    @property
    def max_width(self):
        '''How wide the text is without wrapping.'''
        return self._max_width

    @property
    def truncated(self):
        '''If `max_lines` left out a part of the text.'''
        return self._truncated

    @property
    def missing_characters(self):
        '''A string with the characters that no font has.'''
        if len(self._parts_shown) == 1:
            return self._parts_shown[0].shown.missing_characters
        return ''.join(sorted(set().union(*[
            part.shown.missing_characters for part in self._parts_shown])))

    # Places in the text

    def _part_of(self, index):
        parts = self._parts
        if len(parts) == 1:
            return parts[0]
        return parts[max(0, bisect_right(
            parts, index, key=lambda part: part.start) - 1)]

    def _part_of_line(self, line):
        parts = self._parts_shown
        if len(parts) == 1:
            return parts[0]
        return parts[bisect_right(
            parts, line, key=lambda part: part.line) - 1]

    def _move_box(self, part, box):
        line = part.line + box.line
        move = self._moves[line]
        return Box(box.left + move, box.top + part.top, box.right + move,
                   box.bottom + part.top, line, box.rtl)

    def caret(self, index, upstream=False):
        '''The :class:`Caret` for a place in the text: next to the character
        after it, or with `upstream`, next to the one before it. The two are
        apart where a line is wrapped and where the direction changes.

        A place inside a grapheme, such as between a letter and its accent,
        counts as the start of the grapheme.
        '''
        part = self._part_of(index)
        if part.hidden:
            part = self._parts_shown[-1]
        x, line, rtl = part.shown.caret(
            min(index - part.start, part.end), upstream)
        line += part.line
        found = self._lines[line]
        return Caret(x + self._moves[line], found.top,
                     found.top + found.height, line, rtl)

    def hit_test(self, x, y):
        '''The place in the text whose caret is nearest to a point: a tuple with
        its index, and the `upstream` to give to :meth:`caret`.'''
        lines = self._lines
        number = max(0, bisect_right(lines, y, key=lambda line: line.top) - 1)
        line = lines[number]
        if number + 1 < len(lines) and \
                lines[number + 1].top - y < y - (line.top + line.height):
            number += 1     # between two lines, but nearer to the second
            line = lines[number]
        part = self._part_of_line(number)
        index, upstream = part.shown.hit_test(
            x - self._moves[number], line.top - part.top)
        if index > part.end:
            index, upstream = part.end, False
        return index + part.start, upstream

    def range_boxes(self, start, end):
        '''A list with the :class:`Box` or boxes in each line for a part of the
        text, from left to right. Text that mixes directions can have several in
        a line. Newlines have none, nor do the spaces where a line is wrapped.
        '''
        return [
            self._move_box(part, box) for part in self._parts_shown
            if start < part.start + part.end and end > part.start
            for box in part.shown.range_boxes(
                max(0, start - part.start), min(part.end, end - part.start))]

    def grapheme(self, index):
        '''What a reader sees as one character: a tuple with its start, its end,
        and its :class:`Box`. The box is None for a newline and for text that
        `max_lines` left out.'''
        index = min(max(0, index), len(self._text))
        part = self._part_of(index)
        at = index - part.start
        if at == len(part.text) and part is not self._parts[-1]:
            return index, index + 1, None   # the newline between two parts
        start, end, box = part.whole.grapheme(at)
        if part.shown is not part.whole:
            box = part.shown.grapheme(at)[2] if at < part.end else None
        if box:
            box = None if part.hidden else self._move_box(part, box)
        return start + part.start, end + part.start, box

    def word(self, index):
        '''The start and end of the word with a character, or of the spaces or
        the punctuation there.'''
        part = self._part_of(index)
        at = index - part.start
        if at == len(part.text) and part is not self._parts[-1]:
            return index, index + 1
        start, end = part.whole.word(at)
        return start + part.start, end + part.start

    @property
    def placeholder_boxes(self):
        '''A list with the :class:`Box` of each :class:`Placeholder`, in the
        order of the text. Those that `max_lines` left out are missing at the
        end.'''
        return [self._move_box(part, box) for part in self._parts_shown
                for box in part.shown.placeholder_boxes]

    # Painting

    def _lines_of_parts(self, start, stop):
        # Which lines of which parts are in a range of lines
        start, stop, _ = slice(start, stop).indices(len(self._lines))
        ends = [part.line for part in self._parts_shown[1:]]
        for part, end in zip(self._parts_shown, ends + [len(self._lines)]):
            first, last = max(start, part.line), min(stop, end)
            if first < last:
                yield part, first, last

    @staticmethod
    def create_target(width, height):
        '''A transparent :class:`RasterTarget`, `width` x `height` pixels. Any
        layout can be painted into it.'''
        return RasterTarget(width, height)

    def paint(self, target, x=0, y=0, start=0, stop=None):
        '''Draw the lines from `start` up to, but not including, `stop` into a
        :class:`RasterTarget`. The top left of the first one goes to `x`, `y`,
        which are whole pixels. What doesn't fit is cut off.
        '''
        if not isinstance(target, RasterTarget):
            raise TypeError('cannot paint into {!r}'.format(target))
        found = list(self._lines_of_parts(start, stop))
        if not found:
            return
        style = self._style
        surface = target
        if target.is_empty:
            # Transparent pixels get the color of the text too. If they were
            # black, the text would have a dark edge when its texture is scaled.
            color = self._color or self._first_style.color
            if self._color and not any(
                    part.shown.has_color_glyphs for part, _, _ in found):
                # The faster way, which replaces all pixels
                surface = getattr(target, '_mask', None)
                if surface is None or (surface.width, surface.height) != (
                        target.width, target.height):
                    surface = target._mask = skia.SkiaMask(
                        target.width, target.height)
                elif not surface.is_empty:
                    surface.clear()
            else:
                skia.SkiaSurface.clear(target, (*color[:3], 0))
        y -= self._lines[found[0][1]].top
        for part, first, last in found:
            part.shown.paint(
                surface, x, y + self._lines[first].top, first - part.line,
                last - part.line, self._moves[first:last],
                style.outline_width, style.outline_color)
        if surface is not target:
            surface.expand(target, color)

    def ink_box(self, start=0, stop=None):
        '''What the lines from `start` up to, but not including, `stop` draw on:
        a tuple with left, top, right and bottom in whole pixels, or None if they
        draw nothing. It includes outlines, and letters and accents that go
        outside their line. On each side it has at least one pixel more, for
        smooth edges.'''
        boxes = []
        for part, first, last in self._lines_of_parts(start, stop):
            found = part.shown.ink_boxes(self._style.outline_width)
            for line in range(first, last):
                box = found[line - part.line]
                if box:
                    left, top, right, bottom = box
                    move = self._moves[line]
                    boxes.append((
                        floor(left + move), top + part.top,
                        ceil(right + move), bottom + part.top))
        if not boxes:
            return None
        left, top, right, bottom = zip(*boxes)
        return min(left), min(top), max(right), max(bottom)


def _cut_runs(runs, start, end):
    # The runs for a part of the text. An empty part keeps a style.
    result = []
    at = 0
    style = None
    for length, item in runs:
        size = min(end, at + length) - max(start, at)
        if size > 0:
            result.append((size, item))
        if isinstance(item, TextStyle) and (style is None or at <= start):
            style = item
        at += length
    return result or [(0, style)]
