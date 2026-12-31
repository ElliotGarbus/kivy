'''
Skia text provider
==================

.. versionadded:: 3.0.0

.. warning::
    This is provisional. It can still change in a later release.

Based on :class:`~kivy.core.text_layout.TextLayout`. The layout has the whole
text, with all of its styles. So lines are wrapped the same way with and without
markup, and languages that are written from right to left can be mixed with
others.

It isn't the default. To use it for one label::

    Label(text='Hello', text_provider='skia')

What is different from the other providers:

- `line_height` applies to every line, including the first one.
- Spaces where a line is wrapped are never shown, whatever `strip_reflow` is.
- Tabs move the text to the next tab stop. See `tab_width`.
- A tag with a bad value, such as ``[font=missing]``, logs a warning and has no
  effect.
- The boxes in `refs` aren't rounded to whole pixels.
- `font_context`, `font_family`, `font_direction` and `font_script_name` have no
  effect. Direction and script come from the text and `base_direction`.
'''

__all__ = ('LabelSkia', 'MarkupLabelSkia')

import re
from bisect import bisect_right
from functools import lru_cache
from math import ceil
from operator import itemgetter

# text_layout imports kivy.core.text, which imports this module. It can still be
# loading here, so take names from it only when they are used.
import kivy.core.text_layout as text_layout
from kivy.core.text import LabelBase
from kivy.lib import skia  # noqa: F401, there is no provider without it
from kivy.logger import Logger
from kivy.parser import parse_color
from kivy.properties import dpi2px

# Every device can have textures of this size
_SAFE_TEXTURE_SIZE = 2048

_STRIP = re.compile(r'\A\s+|\s+\Z|[^\S\n]+(?=\n)|(?<=\n)[^\S\n]+')

# A shortened text is one line
_LINE_ENDS = dict.fromkeys(map(ord, '\n\v\f\r\x1c\x1d\x1e\x85\u2028\u2029'), ' ')

_TAG = re.compile(r'\[(/?)(\w+)(?:=(.*))?\]')

# (font name, character) that were reported as missing
_reported = set()


# The options of a TextStyle that are the same for a label
_STYLE_OPTIONS = (
    'bold', 'italic', 'underline', 'strikethrough', 'text_language',
    'font_features', 'font_kerning', 'font_hinting', 'font_blended')

_get_style = itemgetter('font_name', 'font_size', 'color', *_STYLE_OPTIONS)


# Every label asks for its styles each time it changes, so these two caches take
# their arguments in the way that is the fastest to look up

@lru_cache(1024)
def _text_style(files, font_name, font_size, color, shift, *options):
    # `files` is only there because a font name can be registered again
    options = dict(zip(_STYLE_OPTIONS, options))
    options['font_features'] = options['font_features'] or ''
    return text_layout.TextStyle(
        font_name=font_name, font_size=font_size, color=color,
        baseline_shift=shift, **options)


def _make_style(options):
    font, size, color, *others = _get_style(options)
    # A size of 0 is normal at the start of an animation, for example
    return _text_style(
        LabelBase._fonts.get(font), font, max(1, size), tuple(color),
        options.get('baseline_shift', 0), *others)


@lru_cache(256)
def _paragraph_style(halign, base_direction, line_height, tab_width, max_lines,
                     outline_width, outline_color):
    return text_layout.ParagraphStyle(
        halign=halign, base_direction=base_direction, line_height=line_height,
        tab_width=tab_width, max_lines=max_lines, outline_width=outline_width,
        outline_color=outline_color)


_get_paragraph_style = itemgetter(
    'halign', 'base_direction', 'line_height', 'tab_width')


@lru_cache(1)
def _max_texture_size():
    from kivy.graphics.opengl import GL_MAX_TEXTURE_SIZE, glGetIntegerv
    return glGetIntegerv(GL_MAX_TEXTURE_SIZE)[0]


class _Content:
    # A text without its markup:
    # - runs: (length, TextStyle) for each part of the text
    # - refs: (name, start, end)
    # - anchors: (name, index)

    def __init__(self, text, runs, refs=(), anchors=()):
        self.text = text
        self.runs = runs
        self.refs = refs
        self.anchors = anchors

    def lay_out(self, style, width=None):
        return text_layout.TextLayout._from_runs(
            self.text, self.runs, style, width)

    def remove(self, cuts):
        '''Without the parts in `cuts`, a list of (start, end) in order.'''
        starts = [start for start, _ in cuts]
        gone = [0]              # how much is gone after each cut
        for start, end in cuts:
            gone.append(gone[-1] + end - start)

        def move(index):
            i = bisect_right(starts, index)
            if i and index < cuts[i - 1][1]:
                return starts[i - 1] - gone[i - 1]
            return index - gone[i]

        runs = []
        at = 0
        for length, style in self.runs:
            size = move(at + length) - move(at)
            if size:
                runs.append((size, style))
            at += length
        kept = zip([0] + [end for _, end in cuts], starts + [len(self.text)])
        return _Content(
            ''.join([self.text[start:end] for start, end in kept]),
            runs or [(0, self.runs[0][1])],
            [(name, move(start), move(end)) for name, start, end in self.refs
             if move(start) < move(end)],
            [(name, move(index)) for name, index in self.anchors])

    def insert(self, at, text, style):
        '''With `text` before the character `at`.'''
        size = len(text)
        runs = []
        left = at               # how far it is to the place
        for length, run_style in self.runs:
            if 0 <= left < length:
                runs += (left, run_style), (size, style)
                length -= left
                left = -1
            else:
                left -= length
            runs.append((length, run_style))
        if left == 0:
            runs.append((size, style))
        return _Content(
            self.text[:at] + text + self.text[at:],
            [run for run in runs if run[0]],
            [(name, start + size * (start >= at), end + size * (end > at))
             for name, start, end in self.refs],
            # One at the start of the text stays there
            [(name, index + size * (index >= at and index > 0))
             for name, index in self.anchors])


@lru_cache(64)
def _measure_dots(dots, style):
    return text_layout.TextLayout([text_layout.Span(dots, style)]).size[0]


def _text_width(layout):
    # A width of 0 has at least a letter in each line
    return layout.size[0] or ceil(max(
        [line.full_width for line in layout.lines]))


def _box_width(boxes):
    return sum([box.right - box.left for box in boxes])


def _fit(layout, split, side, room):
    '''Which part of a text in one line to leave out, so that the rest fits in
    `room` pixels: (start, end), or None if nothing fits. It's cut at the string
    `split`, or between any two characters if that's empty.'''
    text = layout.text
    size = len(text)

    def next_cut(at, first=False):
        # Where the kept text at the start can end, after `at`, and its width
        if split:
            found = text.find(split, at + (not first))
            return found, _box_width(layout.range_boxes(at, found))
        _, end, box = layout.grapheme(at)
        return end, _box_width([box])

    def previous_cut(at, first=False):
        # Where the kept text at the end can start
        if split:
            found = text.rfind(split, 0, at - (not first)) + len(split)
            return found, _box_width(layout.range_boxes(found, at))
        start, _, box = layout.grapheme(at - 1)
        return start, _box_width([box])

    start, end = 0, size
    left = right = 0
    if split:
        # The first and the last word are always kept
        if split not in text:
            return None
        start, left = next_cut(0, True)
        end, right = previous_cut(size, True)
        if left + right > room:
            return None
    while start < end - len(split):
        if side == 'right' or side != 'left' and left <= right:
            cut, width = next_cut(start)
            if left + width + right > room:
                break
            start = cut
            left += width
        else:
            cut, width = previous_cut(end)
            if left + width + right > room:
                break
            end = cut
            right += width
    return start, end


class LabelSkia(LabelBase):
    _provider_name = 'skia'

    # What the last call of render() found, for painting. Afterwards it's
    # dropped, because a layout needs much more memory than its text.
    _layout = None

    _too_large = False

    def _paragraph_style(self):
        options = self.options
        return _paragraph_style(
            *_get_paragraph_style(options), options.get('max_lines') or 0,
            options['outline_width'] or 0, tuple(options['outline_color']))

    def _content(self):
        text = self.text
        return _Content(text, [(len(text), _make_style(self.options))])

    def _ellipsis_style(self, content):
        return content.runs[0][1]

    # Measuring

    def _overhang(self, layout, first=0, last=None):
        # How much the ink goes outside the box of these lines: left, top, right
        # and bottom. Slanted letters and tall accents do that. The texture is
        # made larger for them, or they would be cut off.
        box = layout.ink_box(first, last)
        if box is None:
            return 0, 0, 0, 0
        side, above = self._outline_room()
        lines = layout.lines[first:last]
        left, top, right, bottom = box
        # ink_box() has one pixel more on each side
        left, right = -left - 1 - side, right - 1 - side - _text_width(layout)
        if self.options['limit_render_to_text_bbox']:
            top = bottom = 0
        else:
            top = lines[0].top - top - 1 - above
            bottom -= 1 + above + lines[-1].top + lines[-1].height
        return max(0, left), max(0, top), max(0, right), max(0, bottom)

    def _find_lines(self, layout, first, last):
        # Where the lines go: (y, height, how far below the top of the line
        # that y is), and the height of all of them
        found = []
        y = 0
        for number in range(first, last):
            line = layout.lines[number]
            top, height = 0, line.height
            if self.options['limit_render_to_text_bbox']:
                box = layout.ink_box(number, number + 1)
                # An empty line has its full height
                if box:
                    top = box[1] + 1 - line.top
                    height = max(1, box[3] - box[1] - 2)
            found.append((y, height, top))
            y += height
        return found, y

    def _outline_room(self):
        # How much an outline adds above and below, and on both sides. The
        # height of a line that is limited to its ink has it already.
        outline = ceil(self.options['outline_width'] or 0)
        return outline, (
            0 if self.options['limit_render_to_text_bbox'] else outline)

    def get_extents(self, text):
        layout = _Content(text, [(len(text), _make_style(
            self.options))]).lay_out(self._paragraph_style())
        side, above = self._outline_room()
        left, top, right, bottom = self._overhang(layout, 0, 1)
        return (_text_width(layout) + 2 * side + left + right,
                self._find_lines(layout, 0, 1)[1] + 2 * above + top + bottom)

    def _measure(self, content, width):
        # The layout of a text in one line, and how much too wide it is
        layout = content.lay_out(self._paragraph_style())
        over = layout.size[0] - width
        if over <= 0:
            # It takes a while to find the ink, and this is only a little more
            left, _, right, _ = self._overhang(layout)
            over += left + right
        return layout, over

    def _shorten(self, content, width):
        # Leave out a part of the text and put an ellipsis there
        options = self.options
        content.text = content.text.translate(_LINE_ENDS)
        width = max(0, int(width) - 2)
        layout, over = self._measure(content, width)
        if over <= 0:
            return content
        self.is_shortened = True

        style = self._ellipsis_style(content)
        for dots in ('...', '..', '.'):
            dots_width = _measure_dots(dots, style)
            if dots_width <= width:
                break
        if dots != '...':
            return _Content(dots, [(len(dots), style)])

        room = width - dots_width
        while True:
            for split in (options['split_str'], ''):
                cut = _fit(layout, split, options['shorten_from'], room)
                if cut:
                    break
            result = content.remove([cut]).insert(cut[0], dots, style)
            # Letters can be wider next to the ellipsis than where they were
            over = self._measure(result, width)[1]
            if over <= 0 or cut == (0, len(content.text)):
                return result
            room -= over

    def _limit_size(self, size):
        # The size that a texture can have
        if max(size) <= _SAFE_TEXTURE_SIZE or max(size) <= _max_texture_size():
            self._too_large = False
            return size
        limit = _max_texture_size()
        if not self._too_large:
            self._too_large = True
            Logger.error(
                f'Label: a text of {size[0]} x {size[1]} pixels is cut off, '
                f'because textures can have only {limit} x {limit} here. It '
                f'starts with {self.text[:40]!r}')
        return tuple([min(value, limit) for value in size])

    def _report_missing(self, layout):
        missing = layout.missing_characters
        if not missing:
            return
        font = self.options['font_name']
        missing = [char for char in missing if (font, char) not in _reported]
        if missing:
            _reported.update([(font, char) for char in missing])
            Logger.warning('Label: no font has {}, used with {!r}'.format(
                ', '.join([f'U+{ord(char):04X}' for char in missing]), font))

    # The label

    def render(self, real=False):
        if real:
            return self._paint()

        options = self.options
        self._layout = None
        self._refs = {}
        self._anchors = {}
        self.is_shortened = False
        left, top, right, bottom = options['padding']
        width, height = options['text_size'] = self._text_size
        side, above = self._outline_room()

        content = self._content()
        if options['strip'] or options['halign'] == 'justify':
            spaces = [match.span() for match in _STRIP.finditer(content.text)]
            if spaces:
                content = content.remove(spaces)
        # The room for the text. Labels cut off a part of a pixel from their
        # size, and here it's added, so a label's own size is enough for it.
        room = None if width is None else max(
            0, ceil(int(width) - left - right) - 2 * side)
        if options['shorten'] and room is not None and content.text:
            content = self._shorten(content, room)
        if not content.text or options['line_height'] <= 0:
            return 0, 0

        layout = content.lay_out(self._paragraph_style(), room)
        self._report_missing(layout)
        over = self._overhang(layout)
        # One pixel can come from rounding. It would wrap a label that has just
        # the right size.
        if room and over[0] + over[2] > 1 and all(
                [line.width <= room for line in layout.lines]):
            layout.set_width(max(0, room - over[0] - over[2] + 1))
            over = over[0], *self._overhang(layout)[1:]
        side_left = left + side + over[0]
        side_right = right + side + over[2]

        # Leave out lines that don't fit, but always draw one,
        # also with a height of 0
        first, last = 0, 1 if height == 0 else len(layout.lines)
        if last < len(layout.lines):
            over = over[0], *self._overhang(layout, first, last)[1:]
        lines, used = self._find_lines(layout, first, last)
        full = self._limit_size((
            int(width or _text_width(layout) + side_left + side_right),
            int(height or used + 2 * above + top + bottom + over[1] + over[3])))
        free = ceil(full[1] - top - bottom) - 2 * above
        # Without a height, only the end can be too much
        valign = options['valign'] if height else 'top'
        drop_first = valign == 'bottom'
        while used > free and last - first > 1:
            if drop_first:
                used -= lines[first][1]
                first += 1
            else:
                last -= 1
                used -= lines[last][1]
            if valign not in ('top', 'bottom'):
                drop_first = not drop_first
        start = lines[first][0]
        self._lines = [(number, y - start, height, ink_top)
                       for number, (y, height, ink_top) in enumerate(lines)
                       if first <= number < last]

        # Where they go, on whole pixels
        if last - first < len(lines):
            over = self._overhang(layout, first, last)
        free = ceil(full[1] - top - bottom) - 2 * above - used
        y = {'top': 0, 'bottom': free}.get(valign, int(free / 2))
        if free > 0:
            y = max(min(y, free - over[3]), min(over[1], free))
        self._x = int(side_left)
        self._y = int(top) + above + y
        self._layout = layout
        self._internal_size = (layout.size[0] + side_left + side_right,
                               used + 2 * above + top + bottom)
        if content.refs or content.anchors:
            self._place(content.refs, content.anchors)
        if full[1] > 1 and full[0] < 2:
            full = 2, full[1]
        if min(full) <= 1:
            self._layout = None     # nothing is painted
        return full

    def _place(self, refs, anchors):
        # Find the boxes of the refs, and the places of the anchors
        layout = self._layout
        lines = {number: (y + self._y, height, layout.lines[number].top + top)
                 for number, y, height, top in self._lines}
        for name, start, end in refs:
            for box in layout.range_boxes(start, end):
                if box.line in lines:
                    y, height, top = lines[box.line]
                    box_top, box_bottom = box.top - top, box.bottom - top
                    if self.options['limit_render_to_text_bbox']:
                        box_top, box_bottom = 0, height
                    self._refs.setdefault(name, []).append((
                        box.left + self._x, y + box_top,
                        box.right + self._x, y + box_bottom))
        for name, index in anchors:
            caret = layout.caret(index)
            # Text that is left out has a caret too, at the end of the rest
            if caret.line in lines and index <= layout.lines[-1].end:
                self._anchors.setdefault(
                    name, (caret.x + self._x, lines[caret.line][0]))

    def _paint(self):
        if self._layout is None:
            self.render()
        layout = self._layout
        if layout is None:
            return
        target = layout.create_target(*self.texture.size)
        lines = self._lines
        if self.options['limit_render_to_text_bbox']:
            for number, y, _, top in lines:
                layout.paint(
                    target, self._x, self._y + y - top, number, number + 1)
        else:
            layout.paint(
                target, self._x, self._y, lines[0][0], lines[-1][0] + 1)
        self.texture.blit_buffer(target, colorfmt='rgba')
        self._layout = None

    @property
    def content_size(self):
        # Without a text, the texture has one pixel and no padding
        if self.texture is None or self.texture is self.texture_1px:
            return 0, 0
        return self.content_width, self.content_height

    @staticmethod
    def find_base_direction(text):
        return text_layout._base_direction(text)


class MarkupLabelSkia(LabelSkia):
    '''The same with markup. See :mod:`kivy.core.text.markup`.'''

    # tag: (option, its value in the tag)
    _FLAGS = {'b': ('bold', True), 'i': ('italic', True),
              'u': ('underline', True), 's': ('strikethrough', True)}

    # tag: option. Fonts have no family or context here.
    _VALUES = {'size': 'font_size', 'color': 'color', 'font': 'font_name',
               'font_features': 'font_features',
               'text_language': 'text_language', 'ref': 'ref',
               'font_family': 'font_family', 'font_context': 'font_context'}

    # tag: how far it moves the text up, as a part of the font size
    _SCRIPTS = {'sub': -0.15, 'sup': 0.35}

    _refs, _anchors = {}, {}

    @property
    def refs(self):
        return self._refs

    @property
    def anchors(self):
        return self._anchors

    @property
    def markup(self):
        return [item for item in re.split(r'(\[.*?\])', self.text) if item]

    @staticmethod
    def _read_value(tag, value):
        if tag == 'color':
            return tuple(parse_color(value))
        if tag == 'size':
            if value[-2:] in ('px', 'pt', 'in', 'cm', 'mm', 'dp', 'sp'):
                value = dpi2px(value[:-2], value[-2:])
            else:
                value = int(value)
            if value <= 0:
                raise ValueError('a size has to be more than 0')
        elif tag == 'text_language' and value.lower() in ('', 'none'):
            return None
        return value

    def _ellipsis_style(self, content):
        extra = self.options.get('ellipsis_options')
        return _make_style(dict(self.options, **extra)) if extra else \
            super()._ellipsis_style(content)

    def _content(self):
        options = dict(self.options, baseline_shift=0, ref=None)
        stacks = {}             # the values that the tags have replaced
        style = _make_style(options)
        text, runs, refs, anchors = [], [], [], []
        size = 0
        for item in self.markup:
            closing, tag, value = '', None, None
            match = _TAG.fullmatch(item)
            if match:
                closing, tag, value = match.groups()

            if tag == 'anchor' and value is not None:
                anchors.append((value, size))
                continue
            if tag in self._VALUES and (value is None) == bool(closing):
                new = {self._VALUES[tag]: value}
            elif tag in self._FLAGS and value is None:
                new = dict([self._FLAGS[tag]])
            elif tag in self._SCRIPTS and value is None:
                em = options['font_size']
                new = {'font_size': em / 2, 'baseline_shift':
                       options['baseline_shift'] + em * self._SCRIPTS[tag]}
            else:
                # Not a tag
                item = item.replace('&bl;', '[').replace(
                    '&br;', ']').replace('&amp;', '&')
                if options['ref'] is not None:
                    refs.append((options['ref'], size, size + len(item)))
                text.append(item)
                size += len(item)
                if runs and runs[-1][1] is style:
                    runs[-1] = runs[-1][0] + len(item), style
                else:
                    runs.append((len(item), style))
                continue

            if closing:
                for name in new:
                    if stacks.get(name):
                        options[name] = stacks[name].pop()
                    else:
                        Logger.warning('Label: pop style stack without push')
                style = _make_style(options)
            else:
                for name in new:
                    stacks.setdefault(name, []).append(options.get(name))
                try:
                    if value is not None:
                        new = {name: self._read_value(tag, value)
                               for name in new}
                    new = dict(options, **new)
                    style = _make_style(new)
                except (ValueError, OSError) as e:
                    Logger.warning(f'Label: ignoring {item}: {e}')
                else:
                    options = new
        return _Content(
            ''.join(text), runs or [(0, style)], refs, anchors)


LabelSkia._markup_class = MarkupLabelSkia

LabelBase.register_provider(LabelSkia)
