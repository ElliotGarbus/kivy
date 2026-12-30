'''
Skia
====

Internal binding to the parts of `Skia <https://skia.org>`_ that Kivy uses to
lay out and draw text. Apps shouldn't import it: it can change in any release.

It's only built when Skia's static libraries are found. See
``tools/fetch_skia.sh``.
'''

from kivy.lib.skia._skia import (
    MILESTONE, Box, Caret, Line, Paragraph, Placeholder, SkiaMask, SkiaSurface,
    TextStyle, count_system_families, init_icu, register_font,
    uses_system_fonts)

__all__ = (
    'MILESTONE', 'Box', 'Caret', 'Line', 'Paragraph', 'Placeholder', 'SkiaMask',
    'SkiaSurface', 'TextStyle', 'count_system_families', 'init_icu',
    'register_font', 'uses_system_fonts')
