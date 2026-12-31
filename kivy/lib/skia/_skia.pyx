# cython: language_level=3
# distutils: language = c++
'''
Cython wrapper around the parts of Skia that Kivy uses. The C++ code is in
``skia_glue.cpp`` and ``skia_paragraph.cpp``.
'''

import os
import struct
import sys
from collections import namedtuple

from cpython.buffer cimport PyBuffer_FillInfo
from cpython.mem cimport PyMem_Calloc, PyMem_Free
from libc.stdint cimport int32_t, uint8_t, uint32_t
from libc.math cimport INFINITY, ceil, floor
from libc.string cimport memset

cdef extern from "skia_glue.h" nogil:
    ctypedef struct kivy_skia_target:
        void* pixels
        int32_t width, height
        int32_t one_color
    int kivy_skia_milestone()
    int kivy_skia_init_icu()
    void kivy_skia_fill(const kivy_skia_target*, uint32_t color)
    void kivy_skia_finish_text(kivy_skia_target*, uint32_t color)

    int kivy_skia_load_font(const char* path)
    int kivy_skia_count_system_families()
    int kivy_skia_uses_system_fonts()

    ctypedef struct kivy_skia_feature:
        pass
    ctypedef struct kivy_skia_style:
        int32_t font, exact, weight, italic
        float size
        uint32_t color
        float letter_spacing, baseline_shift
        uint8_t underline, strikethrough, antialias, hinting
        const char* language
        const kivy_skia_feature* features
        int32_t feature_count
    ctypedef struct kivy_skia_run:
        int32_t length
        const kivy_skia_style* style
        float width, height
        int32_t align
        float baseline
    ctypedef struct kivy_skia_options:
        int32_t rtl, justify, max_lines
        const char* ellipsis
        float line_height
        int32_t line_spacing
        const kivy_skia_style* strut
    ctypedef struct kivy_skia_line:
        int32_t start, end, visible_end, hard_break, top, height, baseline
        float x, width, full_width
    ctypedef struct kivy_skia_metrics:
        int32_t line_count, height
        float width, min_width, max_width
        int32_t truncated, missing_glyphs
    ctypedef struct kivy_skia_paragraph:
        pass
    kivy_skia_paragraph* kivy_skia_paragraph_new(
        const char* utf8, size_t size, const kivy_skia_run* runs, int count,
        const kivy_skia_options* options)
    void kivy_skia_paragraph_free(kivy_skia_paragraph*)
    void kivy_skia_paragraph_layout(kivy_skia_paragraph*, float width)
    const kivy_skia_metrics* kivy_skia_paragraph_metrics(
        const kivy_skia_paragraph*)
    const kivy_skia_line* kivy_skia_paragraph_lines(const kivy_skia_paragraph*)
    int kivy_skia_paragraph_missing(
        kivy_skia_paragraph*, uint32_t* out, int capacity)
    int kivy_skia_paragraph_has_color_glyphs(kivy_skia_paragraph*)
    int kivy_skia_paragraph_paint(
        kivy_skia_paragraph*, const kivy_skia_target*, int x, int y, int first,
        int last, const float* offsets, float outline_width,
        uint32_t outline_color)

    ctypedef struct kivy_skia_box:
        float left, top, right, bottom
        int32_t line, rtl
    ctypedef struct kivy_skia_caret:
        float x
        int32_t line, rtl
    kivy_skia_caret kivy_skia_paragraph_caret(
        kivy_skia_paragraph*, int index, int upstream)
    int kivy_skia_paragraph_hit_test(
        kivy_skia_paragraph*, float x, float y, int* upstream)
    int kivy_skia_paragraph_grapheme(
        kivy_skia_paragraph*, int index, int* start, int* end,
        kivy_skia_box* box)
    int kivy_skia_paragraph_range(
        kivy_skia_paragraph*, int start, int end, kivy_skia_box* boxes,
        int capacity)
    void kivy_skia_paragraph_word(
        kivy_skia_paragraph*, int index, int* start, int* end)
    int kivy_skia_paragraph_placeholders(
        kivy_skia_paragraph*, kivy_skia_box* boxes, int capacity)
    void kivy_skia_paragraph_ink(
        kivy_skia_paragraph*, float outline_width, kivy_skia_box* boxes)


MILESTONE = kivy_skia_milestone()


def init_icu():
    '''Load the ICU data that Skia needs to lay out text. Raises
    :class:`RuntimeError` if it's missing.

    On Windows the data is in ``icudtl.dat``, next to this extension. On other
    platforms it's inside the extension.
    '''
    cdef int found
    with nogil:
        found = kivy_skia_init_icu()
    if not found:
        raise RuntimeError(
            'Skia could not load its ICU data, so it cannot lay out text. On '
            'Windows, icudtl.dat must be in the same folder as '
            '{}'.format(__file__))


# So that a row of pixels fits in 31 bits
cdef int _MAX_SIDE = 0x1FFFFFFF


cdef uint32_t _argb(color) except? 0:
    # From Kivy's colors: red, green, blue and maybe alpha, from 0 to 1
    r, g, b, a = color if len(color) == 4 else (*color, 1)
    r, g, b, a = [int(min(max(c, 0), 1) * 255 + 0.5) for c in (r, g, b, a)]
    return <uint32_t>a << 24 | <uint32_t>r << 16 | <uint32_t>g << 8 | \
        <uint32_t>b


cdef class SkiaSurface:
    '''RGBA pixels that Skia draws into, one byte per channel, with straight
    alpha and rows from the top. That's what
    :meth:`~kivy.graphics.texture.Texture.blit_buffer` expects, and it reads
    them without a copy through the buffer protocol. A new surface is
    transparent.

    Only one thread can use it at a time. Drawing releases the GIL, and until
    it's done, any other call raises :class:`RuntimeError`.
    '''
    cdef kivy_skia_target target
    cdef Py_ssize_t size
    cdef int exports
    cdef bint busy, used

    def __cinit__(self, int width, int height):
        self.allocate(width, height)

    @property
    def width(self):
        return self.target.width

    @property
    def height(self):
        return self.target.height

    @property
    def is_empty(self):
        '''True if nothing was drawn since it was made or cleared. False if
        something had access to the pixels, because it could have changed them.
        '''
        return not self.used

    cdef int check_not_busy(self) except -1:
        if self.busy:
            raise RuntimeError(
                '{} is in use by another thread'.format(type(self).__name__))
        return 0

    cdef int allocate(self, int width, int height) except -1:
        cdef void* pixels
        if not (0 < width <= _MAX_SIDE and 0 < height <= _MAX_SIDE):
            raise ValueError(
                'invalid size: {} x {} pixels'.format(width, height))
        pixels = PyMem_Calloc(height, <size_t>width * 4)
        if pixels == NULL:
            raise MemoryError()
        PyMem_Free(self.target.pixels)
        self.target.pixels = pixels
        self.target.width = width
        self.target.height = height
        self.target.one_color = False
        self.size = <Py_ssize_t>width * height * 4
        self.used = False
        return 0

    def resize(self, int width, int height):
        '''Change the size, and clear all pixels. Raises
        :class:`BufferError` while something uses the buffer, such as a
        :class:`memoryview`.
        '''
        self.check_not_busy()
        if self.exports:
            raise BufferError(
                'cannot resize {} while its buffer is in use'.format(
                    type(self).__name__))
        self.allocate(width, height)

    def __getbuffer__(self, Py_buffer* view, int flags):
        self.check_not_busy()
        if self.target.one_color:
            raise RuntimeError('call finish_text() first')
        PyBuffer_FillInfo(view, self, self.target.pixels, self.size, 0, flags)
        self.exports += 1
        self.used = True

    def __releasebuffer__(self, Py_buffer* view):
        self.exports -= 1

    def __dealloc__(self):
        PyMem_Free(self.target.pixels)


    def clear(self, color=(0, 0, 0, 0)):
        '''Give all pixels one color.'''
        cdef uint32_t argb = _argb(color)
        self.check_not_busy()
        kivy_skia_fill(&self.target, argb)
        self.target.one_color = False
        self.used = argb != 0 or self.exports > 0

    def begin_text(self):
        '''Make :meth:`Paragraph.paint` several times faster until
        :meth:`finish_text`, which has to be called before the pixels are used.
        This only works for text in one color, without glyphs that have colors
        of their own, and if :attr:`is_empty` is True.

        Skia chooses the weight of text by its color, so the styles of the text
        need the color that :meth:`finish_text` gets.
        '''
        self.check_not_busy()
        if self.used:
            raise ValueError('the surface is not empty')
        self.target.one_color = True

    def finish_text(self, color):
        '''After :meth:`begin_text`: make RGBA pixels of what was painted, in
        this color. Transparent ones get it too. If they were black, the text
        would have a dark edge when its texture is scaled.
        '''
        cdef uint32_t argb = _argb(color)
        self.check_not_busy()
        if not self.target.one_color:
            raise RuntimeError('call begin_text() first')
        self.busy = True
        with nogil:
            kivy_skia_finish_text(&self.target, argb)
        self.busy = False
        self.used = True


def count_system_families():
    '''How many of the system's font families Skia can use. 0 on Linux if
    fontconfig isn't installed. Fonts from files work without it.
    '''
    cdef int count
    with nogil:
        count = kivy_skia_count_system_families()
    return count


def uses_system_fonts():
    '''If the fonts of the system are loaded. That happens at the first
    character that a text's own font doesn't have.
    '''
    return bool(kivy_skia_uses_system_fonts())


# Every file is loaded once, whatever names it has. The key is the path, and the
# time and size, in case the file is replaced.
cdef dict _files = {}

# The numbers of a font's files: regular, italic, bold, bold italic. A style
# without a file has None.
cdef dict _fonts = {}


cdef object _load_font(path):
    if path is None:
        return None
    path = os.path.realpath(os.fspath(path))
    info = os.stat(path)
    key = os.path.normcase(path), info.st_mtime_ns, info.st_size
    number = _files.get(key)
    if number is None:
        number = kivy_skia_load_font(path.encode('utf-8'))
        if number < 0:
            message = 'Skia could not load the font {}'.format(path)
            if sys.platform in ('darwin', 'ios'):
                message += (
                    '. Apple\'s systems have no support for fonts that only '
                    'have bitmaps, such as some color emoji fonts.')
            raise ValueError(message)
        _files[key] = number
    return number


def register_font(str name, regular, italic=None, bold=None, bold_italic=None):
    '''Give font files a name that :class:`TextStyle` can use. The arguments
    are the same as for
    :meth:`LabelBase.register() <kivy.core.text.LabelBase.register>`, but the
    paths have to be complete. For a style without a file, Skia makes the letters
    of another one bolder or slanted.

    Apple's systems can't load a font that only has bitmaps, such as the usual
    file of Noto Color Emoji. They have a color emoji font of their own, which
    is used for characters that a font lacks.

    A name can be registered again. That only affects new styles. Register fonts
    on the main thread; other threads can lay out text meanwhile.
    '''
    _fonts[name] = tuple(
        [_load_font(path) for path in (regular, italic, bold, bold_italic)])


cdef dict _HINTING = {'none': 0, 'slight': 1, 'normal': 2, 'full': 3}


cdef class TextStyle:
    '''How a part of a text looks. It can't be changed, and any number of
    texts can use it.

    - `font`: a name from :func:`register_font`.
    - `size`, `letter_spacing`, `baseline_shift`: in pixels. A positive shift
      moves the text down.
    - `color`: red, green, blue and maybe alpha, from 0 to 1.
    - `weight`: 100 to 900. 400 is regular, and from 600 the bold file is used.
    - `language`: such as ``'ja'``. It chooses between the Chinese, Japanese and
      Korean forms of a character, for example.
    - `features`: OpenType features, such as ``{'liga': 0, 'tnum': 1}``.
    - `hinting`: ``'none'``, ``'slight'``, ``'normal'`` or ``'full'``.
    '''
    cdef kivy_skia_style style
    cdef bytes language, features

    def __cinit__(self, str font, float size, color=(1, 1, 1, 1), *,
                  int weight=400, bint italic=False, bint underline=False,
                  bint strikethrough=False, float letter_spacing=0,
                  float baseline_shift=0, str language=None, features=None,
                  bint antialias=True, str hinting='slight'):
        if not 0 < size < 1e6:
            raise ValueError('invalid font size: {}'.format(size))
        try:
            files = _fonts[font]
        except KeyError:
            raise ValueError(
                'there is no font called {!r}'.format(font)) from None
        cdef int wanted = (2 if weight >= 600 else 0) + italic
        # Without the right file: bold for bold italic, or else the regular one
        for i in (wanted, wanted & 2, 0):
            if files[i] is not None:
                self.style.font = files[i]
                self.style.exact = i == wanted
                break
        self.style.weight = min(max(weight, 1), 1000)
        self.style.italic = italic
        self.style.size = size
        self.style.color = _argb(color)
        self.style.letter_spacing = letter_spacing
        self.style.baseline_shift = baseline_shift
        self.style.underline = underline
        self.style.strikethrough = strikethrough
        self.style.antialias = antialias
        if hinting not in _HINTING:
            raise ValueError('invalid hinting: {!r}'.format(hinting))
        self.style.hinting = _HINTING[hinting]
        if language:
            self.language = language.encode('utf-8')
            self.style.language = self.language
        if features:
            parts = []
            for tag, value in features.items():
                tag = tag.encode('ascii')
                if len(tag) != 4:
                    raise ValueError(
                        'invalid font feature: {!r}'.format(tag.decode()))
                parts.append(struct.pack('=4si', tag, value))
            self.features = b''.join(parts)
            self.style.features = \
                <const kivy_skia_feature*><const char*>self.features
            self.style.feature_count = <int32_t>len(parts)


cdef dict _ALIGN = {'baseline': 0, 'above': 1, 'below': 2, 'top': 3,
                    'bottom': 4, 'middle': 5}


cdef class Placeholder:
    '''Free space in a text, such as for a picture. In the text it's one
    character, U+FFFC.

    `align` says where it is next to the text: its bottom is on the baseline
    (``'above'``), its top is (``'below'``), or it's aligned with the ``'top'``,
    ``'middle'`` or ``'bottom'`` of the line. With ``'baseline'``, a point
    `baseline` pixels from its own top is on the baseline.
    '''
    cdef float width, height, baseline
    cdef int align

    def __cinit__(self, float width, float height, str align='above',
                  float baseline=0):
        if not (0 <= width < 1e6 and 0 <= height < 1e6):
            raise ValueError(
                'invalid placeholder size: {} x {}'.format(width, height))
        if align not in _ALIGN:
            raise ValueError('invalid alignment: {!r}'.format(align))
        self.width = width
        self.height = height
        self.align = _ALIGN[align]
        self.baseline = baseline


Line = namedtuple('Line', (
    'start', 'end', 'visible_end', 'hard_break', 'top', 'height', 'baseline',
    'x', 'width', 'full_width'))
Line.__doc__ = '''A line of a :class:`Paragraph`.

- `start`, `end`: which part of the text it has, without the newline.
- `visible_end`: `end` without the spaces before it.
- `hard_break`: False if the text is wrapped here.
- `top`, `height`: whole pixels.
- `baseline`: whole pixels from the top of the line.
- `x`, `width`: where the text is, without the spaces at the end.
- `full_width`: the width with these spaces, unless the text is wrapped here.
'''

Box = namedtuple('Box', ('left', 'top', 'right', 'bottom', 'line', 'rtl'))
Box.__doc__ = '''A box around text in a :class:`Paragraph`, and the number of its
line. The height is that of the letters, which can be less than the line's.
`rtl` is True if the text goes to the left.
'''

Caret = namedtuple('Caret', ('x', 'line', 'rtl'))
Caret.__doc__ = '''Where a caret goes: `x`, and the number of the line. `rtl` is
the direction of the character that it's next to.
'''


cdef list _boxes(const kivy_skia_box* box, int count):
    return [
        Box(box[i].left, box[i].top, box[i].right, box[i].bottom, box[i].line,
            bool(box[i].rtl))
        for i in range(count)]


cdef class Paragraph:
    '''Text in lines. Positions in the text are the same as in the string.
    Lines are on whole pixels, with y going down from the top.

    - `runs`: tuples of a length and a :class:`TextStyle` or
      :class:`Placeholder`, which cover the whole text. An empty text needs a
      run too. It gets one line, as high as its style asks for.
    - `rtl`: the direction of the paragraph, for the order of texts with
      different directions.
    - `justify`: make all lines equally wide, except the last one.
    - `max_lines`, `ellipsis`: leave out the lines after that, and end the last
      one with the `ellipsis`.
    - `line_height`: a factor for the height of all lines.
    - `line_spacing`: pixels between the lines. If it's negative, they overlap,
      but each line starts at least a pixel below the one before.
    - `strut`: a :class:`TextStyle`. All lines get the height of its font,
      whatever other fonts they have.

    Call :meth:`layout` before anything else. Only one thread can use a paragraph
    at a time. :meth:`layout` and :meth:`paint` release the GIL, and until
    they're done, any other call raises :class:`RuntimeError`.
    '''
    cdef kivy_skia_paragraph* paragraph
    cdef bint busy, ready, rtl

    def __cinit__(self, str text, runs, *, bint rtl=False, bint justify=False,
                  int max_lines=0, str ellipsis=None, float line_height=1,
                  int line_spacing=0, TextStyle strut=None):
        cdef bytes data = text.encode('utf-8'), end = None
        cdef const char* text_data = data
        cdef kivy_skia_options options
        cdef kivy_skia_run* found
        cdef kivy_skia_run* run
        cdef TextStyle style
        cdef Placeholder placeholder
        cdef Py_ssize_t at = 0
        cdef int styles = 0, i, length
        if not 0 < line_height < 1000:
            raise ValueError('invalid line height: {}'.format(line_height))
        memset(&options, 0, sizeof(kivy_skia_options))
        options.rtl = self.rtl = rtl
        options.justify = justify
        options.max_lines = max_lines
        options.line_height = line_height
        options.line_spacing = line_spacing
        if ellipsis:
            end = ellipsis.encode('utf-8')
            options.ellipsis = end
        if strut is not None:
            options.strut = &strut.style
        runs = list(runs)
        found = <kivy_skia_run*>PyMem_Calloc(
            len(runs) + 1, sizeof(kivy_skia_run))
        if found == NULL:
            raise MemoryError()
        try:
            for i, item in enumerate(runs):
                length, kind = item
                run = &found[i]
                run.length = length
                if length < 0:
                    raise ValueError('a run has a negative length')
                if isinstance(kind, Placeholder):
                    if text[at:at + length] != '\ufffc':
                        raise ValueError(
                            'a placeholder stands for one U+FFFC in the text')
                    placeholder = kind
                    run.width = placeholder.width
                    run.height = placeholder.height
                    run.align = placeholder.align
                    run.baseline = placeholder.baseline
                else:
                    style = <TextStyle?>kind
                    run.style = &style.style
                    styles += 1
                at += length
            if at != len(text):
                raise ValueError(
                    'the runs have {} characters, but the text {}'.format(
                        at, len(text)))
            if not runs or not text and not styles:
                raise ValueError('a text needs at least one run')
            self.paragraph = kivy_skia_paragraph_new(
                text_data, len(data), found, <int>len(runs), &options)
        finally:
            PyMem_Free(found)
        if self.paragraph == NULL:
            init_icu()  # raises an error
            raise RuntimeError('Skia could not make a paragraph')

    def __dealloc__(self):
        if self.paragraph != NULL:
            kivy_skia_paragraph_free(self.paragraph)

    cdef int check_not_busy(self) except -1:
        if self.busy:
            raise RuntimeError('Paragraph is in use by another thread')
        return 0

    cdef const kivy_skia_metrics* metrics(self) except NULL:
        self.check_not_busy()
        if not self.ready:
            raise RuntimeError('call layout() first')
        return kivy_skia_paragraph_metrics(self.paragraph)

    def layout(self, width=None):
        '''Break the text into lines that aren't wider than `width`, or only
        at newlines if that's None.
        '''
        cdef float limit = -1 if width is None else max(0, width)
        self.check_not_busy()
        self.busy = True
        with nogil:
            kivy_skia_paragraph_layout(self.paragraph, limit)
        self.busy = False
        self.ready = True

    @property
    def lines(self):
        '''A list of :class:`Line`.'''
        cdef int count = self.metrics().line_count, i
        cdef const kivy_skia_line* line = \
            kivy_skia_paragraph_lines(self.paragraph)
        return [
            Line(line[i].start, line[i].end, line[i].visible_end,
                 bool(line[i].hard_break), line[i].top, line[i].height,
                 line[i].baseline, line[i].x, line[i].width,
                 line[i].full_width)
            for i in range(count)]

    def place_lines(self, cls, list lines, list moves, int start, int end,
                    int top, double room, str align):
        '''Add the lines to a :class:`~kivy.core.text_layout.TextLayout`. This
        is here because it's done for every label, and takes much longer in
        Python.

        - `cls`: the tuple to make for each line, with the fields of
          :class:`Line`. They go to the end of `lines`, and how far each line is
          moved to the right goes to the end of `moves`.
        - `start`, `end`: where this text is in the whole text.
        - `top`: where the first line goes.
        - `room`, `align`: the width to align the lines in, and ``'left'``,
          ``'center'`` or ``'right'``.
        '''
        cdef int count = self.metrics().line_count, i
        cdef const kivy_skia_line* line = \
            kivy_skia_paragraph_lines(self.paragraph)
        cdef double x, width, full_width, free, move
        cdef bint center = align == 'center', right = align == 'right'
        for i in range(count):
            x, width, full_width = line.x, line.width, line.full_width
            free = room - full_width
            if free < 0:
                # It doesn't fit. Show the side where one starts to read.
                move = free if self.rtl else 0
            elif center:
                move = free / 2
            else:
                move = free if right else 0
            if self.rtl:
                # Spaces at the end are to the left of x
                move -= x - (full_width - width)
            moves.append(move)
            lines.append(tuple.__new__(cls, (
                line.start + start, min(line.end, end) + start,
                min(line.visible_end, end) + start, bool(line.hard_break),
                line.top + top, line.height, line.baseline, x + move, width,
                full_width)))
            line += 1

    @property
    def height(self):
        '''The height of all lines, in whole pixels.'''
        return self.metrics().height

    @property
    def width(self):
        '''The largest `full_width` of the lines.'''
        return self.metrics().width

    @property
    def min_width(self):
        '''The width of the widest part that can't be wrapped, such as a
        word.'''
        return self.metrics().min_width

    @property
    def max_width(self):
        '''How wide the text is without wrapping.'''
        return self.metrics().max_width

    @property
    def truncated(self):
        '''If `max_lines` left out a part of the text.'''
        return bool(self.metrics().truncated)

    @property
    def missing_characters(self):
        '''A string with the characters that no font has.'''
        cdef int count, i
        cdef uint32_t* found
        if not self.metrics().missing_glyphs:
            return ''
        count = kivy_skia_paragraph_missing(self.paragraph, NULL, 0)
        found = <uint32_t*>PyMem_Calloc(count + 1, sizeof(uint32_t))
        if found == NULL:
            raise MemoryError()
        try:
            kivy_skia_paragraph_missing(self.paragraph, found, count)
            return ''.join(sorted([chr(found[i]) for i in range(count)]))
        finally:
            PyMem_Free(found)

    @property
    def has_color_glyphs(self):
        '''If a font in use can have glyphs with colors of their own, such as
        emoji.'''
        self.metrics()
        return bool(kivy_skia_paragraph_has_color_glyphs(self.paragraph))

    def caret(self, int index, bint upstream=False):
        '''The :class:`Caret` for a place in the text: next to the character
        after it, or with `upstream`, next to the one before it. The two are
        apart where a line is wrapped and where the direction changes.

        A place inside a grapheme, such as between a letter and its accent,
        counts as the start of the grapheme.
        '''
        self.metrics()
        cdef kivy_skia_caret caret = kivy_skia_paragraph_caret(
            self.paragraph, index, upstream)
        return Caret(caret.x, caret.line, bool(caret.rtl))

    def hit_test(self, float x, float y):
        '''A tuple with the place in the text whose caret is nearest to a point,
        and the `upstream` to give to :meth:`caret`.'''
        cdef int upstream, index
        self.metrics()
        index = kivy_skia_paragraph_hit_test(self.paragraph, x, y, &upstream)
        return index, bool(upstream)

    def grapheme(self, int index):
        '''What a reader sees as one character: a tuple with its start, its end,
        and its :class:`Box`. The box is None for a newline and for text that
        `max_lines` left out.'''
        cdef int start, end, visible
        cdef kivy_skia_box box
        self.metrics()
        visible = kivy_skia_paragraph_grapheme(
            self.paragraph, index, &start, &end, &box)
        return start, end, _boxes(&box, 1)[0] if visible else None

    def range_boxes(self, int start, int end):
        '''A list with the :class:`Box` or boxes in each line for a part of the
        text, from left to right. Text that mixes directions can have several in
        a line. Newlines have none, nor do the spaces where a line is wrapped.
        '''
        cdef kivy_skia_box few[16]
        cdef kivy_skia_box* boxes
        cdef int count
        self.metrics()
        count = kivy_skia_paragraph_range(self.paragraph, start, end, few, 16)
        if count <= 16:
            return _boxes(few, count)
        boxes = <kivy_skia_box*>PyMem_Calloc(count, sizeof(kivy_skia_box))
        if boxes == NULL:
            raise MemoryError()
        try:
            kivy_skia_paragraph_range(self.paragraph, start, end, boxes, count)
            return _boxes(boxes, count)
        finally:
            PyMem_Free(boxes)

    def word(self, int index):
        '''The start and end of the word with a character, or of the spaces or
        the punctuation there.'''
        cdef int start, end
        self.metrics()
        kivy_skia_paragraph_word(self.paragraph, index, &start, &end)
        return start, end

    @property
    def placeholder_boxes(self):
        '''A list with the :class:`Box` of each :class:`Placeholder`, in the
        order of the text. Those that `max_lines` left out are missing at the
        end.'''
        cdef kivy_skia_box* boxes
        cdef int count
        self.metrics()
        count = kivy_skia_paragraph_placeholders(self.paragraph, NULL, 0)
        boxes = <kivy_skia_box*>PyMem_Calloc(count + 1, sizeof(kivy_skia_box))
        if boxes == NULL:
            raise MemoryError()
        try:
            kivy_skia_paragraph_placeholders(self.paragraph, boxes, count)
            return _boxes(boxes, count)
        finally:
            PyMem_Free(boxes)

    def ink_box(self, start=0, stop=None, offsets=None,
                float outline_width=0):
        '''What the lines from `start` up to, but not including, `stop` draw
        on: left, top, right and bottom in whole pixels, or None if they draw
        nothing. Accents, slanted letters and outlines can be outside the line.
        `offsets` is the same as for :meth:`paint`.'''
        cdef int count = self.metrics().line_count, first, last, i
        cdef double left = INFINITY, top = INFINITY, move = 0
        cdef double right = -INFINITY, bottom = -INFINITY
        cdef kivy_skia_box* boxes
        cdef kivy_skia_box* box
        first, last, _ = slice(start, stop).indices(count)
        boxes = <kivy_skia_box*>PyMem_Calloc(count, sizeof(kivy_skia_box))
        if boxes == NULL:
            raise MemoryError()
        try:
            self.busy = True
            with nogil:
                kivy_skia_paragraph_ink(self.paragraph, outline_width, boxes)
            self.busy = False
            for i in range(first, last):
                box = &boxes[i]
                if box.left < box.right:
                    if offsets is not None:
                        move = offsets[i - first]
                    left = min(left, floor(floor(box.left) + move))
                    top = min(top, floor(box.top))
                    right = max(right, ceil(ceil(box.right) + move))
                    bottom = max(bottom, ceil(box.bottom))
        finally:
            PyMem_Free(boxes)
        if left > right:
            return None
        return int(left), int(top), int(right), int(bottom)

    def paint(self, SkiaSurface target not None, int x=0, int y=0, start=0,
              stop=None, offsets=None, float outline_width=0,
              outline_color=(0, 0, 0, 1)):
        '''Draw the lines from `start` up to, but not including, `stop`, with
        the top left of the first one at `x`, `y`. `offsets` has one number for
        each of these lines: how far to move it to the right.
        '''
        cdef int count = self.metrics().line_count, first, last, i, result
        cdef float* moves = NULL
        cdef uint32_t outline = 0 if outline_width <= 0 else \
            _argb(outline_color)
        target.check_not_busy()
        if outline_width > 0 and target.target.one_color:
            raise ValueError('an outline is a second color')
        first, last, _ = slice(start, stop).indices(count)
        if offsets is not None and len(offsets) != max(0, last - first):
            raise ValueError('{} offsets for {} lines'.format(
                len(offsets), max(0, last - first)))
        if first >= last:
            return
        if offsets is not None:
            moves = <float*>PyMem_Calloc(last - first, sizeof(float))
            if moves == NULL:
                raise MemoryError()
        try:
            if moves != NULL:
                for i in range(last - first):
                    moves[i] = offsets[i]
            self.busy = target.busy = True
            with nogil:
                result = kivy_skia_paragraph_paint(
                    self.paragraph, &target.target, x, y, first, last - 1,
                    moves, outline_width, outline)
            self.busy = target.busy = False
            target.used = True
        finally:
            PyMem_Free(moves)
        if not result:
            raise RuntimeError('Skia cannot draw into {} x {} pixels'.format(
                target.width, target.height))
