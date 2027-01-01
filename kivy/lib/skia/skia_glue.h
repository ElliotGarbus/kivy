/* The C interface between _skia.pyx and Skia.
 *
 * Only plain C types cross it. On Windows, Skia and this glue use the static C
 * runtime, while Python uses the shared one. So memory, FILE pointers and
 * exceptions must stay on the side that created them. */
#ifndef KIVY_SKIA_GLUE_H
#define KIVY_SKIA_GLUE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* The Skia milestone this was built with, such as 159. */
int kivy_skia_milestone(void);

/* Loads ICU's data. Returns 1 if it worked, 0 if the data wasn't found. */
int kivy_skia_init_icu(void);

/* Pixels for Skia to draw into, rows from the top, with no gaps between them.
 * They belong to the caller. */
typedef struct {
    void* pixels;
    int32_t width, height;
    int32_t one_color;          /* 0: RGBA with straight alpha. 1: see
                                 * kivy_skia_finish_text(). */
} kivy_skia_target;

/* Gives all pixels one color. color is ARGB. */
void kivy_skia_fill(const kivy_skia_target* target, uint32_t color);

/* Skia draws text into its own format several times faster than into RGBA. For
 * text in one color, set one_color to 1 while all pixels are transparent black,
 * and call this after painting. It makes RGBA of the pixels: all of them get
 * this color, and its alpha is multiplied by theirs.
 *
 * Transparent pixels get the color too. If they were black, the text would have
 * a dark edge when its texture is scaled.
 *
 * It can't be used for several colors. In Skia's format they are multiplied by
 * alpha, so where alpha is low, too little is left of them for such an edge. */
void kivy_skia_finish_text(kivy_skia_target* target, uint32_t color);

/* ---- Fonts ----
 * Load fonts on one thread at a time. Other threads can lay out text meanwhile. */

/* Loads a font file. path is UTF-8. Returns the number of the font, or -1. */
int kivy_skia_load_font(const char* path);

/* How many font families of the system Skia can use. 0 on Linux without
 * fontconfig. */
int kivy_skia_count_system_families(void);

/* 1 once the fonts of the system are in use. That's the case after the first
 * text with a character that its own font doesn't have. */
int kivy_skia_uses_system_fonts(void);

/* ---- Paragraphs ----
 * Positions in the text are code points. Lines are on whole pixels, with y
 * going down from the top of the paragraph. */

typedef struct {
    char tag[4];                /* such as "liga" */
    int32_t value;
} kivy_skia_feature;

typedef struct {
    int32_t font;               /* from kivy_skia_load_font() */
    int32_t exact;              /* 1: the font is made for this weight and
                                 * slant. 0: Skia may have to imitate them. */
    int32_t weight;             /* 100 to 900 */
    int32_t italic;
    float size;                 /* pixels */
    uint32_t color;             /* ARGB */
    float letter_spacing;
    float baseline_shift;       /* down is positive */
    uint8_t underline;
    uint8_t strikethrough;
    uint8_t antialias;
    uint8_t hinting;            /* 0 none, 1 slight, 2 normal, 3 full */
    const char* language;       /* BCP 47, or NULL */
    const kivy_skia_feature* features;
    int32_t feature_count;
} kivy_skia_style;

/* A part of the text in one style. Without a style it's a placeholder: free
 * space in the text, which stands for one code point, U+FFFC. */
typedef struct {
    int32_t length;             /* code points */
    const kivy_skia_style* style;
    float width, height;
    int32_t align;              /* Skia's PlaceholderAlignment */
    float baseline;             /* from the top of the placeholder */
} kivy_skia_run;

typedef struct {
    int32_t rtl;
    int32_t justify;
    int32_t max_lines;          /* 0 for no limit */
    const char* ellipsis;       /* UTF-8, or NULL */
    float line_height;          /* 1 is what the fonts ask for */
    int32_t line_spacing;       /* pixels between the lines, can be negative */
    const kivy_skia_style* strut;   /* All lines are as high as this style asks
                                     * for. NULL for no strut. */
} kivy_skia_options;

typedef struct {
    int32_t start, end;         /* without the newline */
    int32_t visible_end;        /* also without the spaces at the end */
    int32_t hard_break;         /* 0 if the text is wrapped here */
    int32_t top, height;
    int32_t baseline;           /* from the top of the line */
    float x, width;             /* without the spaces at the end */
    float full_width;           /* with them, unless the text is wrapped here */
} kivy_skia_line;

typedef struct {
    int32_t line_count;
    int32_t height;
    float width;                /* the largest full_width */
    float min_width;            /* of the widest part that can't be wrapped */
    float max_width;            /* without wrapping */
    int32_t truncated;          /* 1 if max_lines left something out */
    int32_t missing_glyphs;
} kivy_skia_metrics;

typedef struct kivy_skia_paragraph kivy_skia_paragraph;

/* The runs cover the whole text. Everything is copied except the text's fonts,
 * which are never unloaded. NULL if the ICU data is missing. */
kivy_skia_paragraph* kivy_skia_paragraph_new(
    const char* utf8, size_t size, const kivy_skia_run* runs, int count,
    const kivy_skia_options* options);
void kivy_skia_paragraph_free(kivy_skia_paragraph* paragraph);

/* Everything below needs a layout first. Without wrapping, width is negative. */
void kivy_skia_paragraph_layout(kivy_skia_paragraph* paragraph, float width);

const kivy_skia_metrics* kivy_skia_paragraph_metrics(
    const kivy_skia_paragraph* paragraph);
const kivy_skia_line* kivy_skia_paragraph_lines(
    const kivy_skia_paragraph* paragraph);

/* The code points that no font has a glyph for. Returns how many there are, and
 * writes at most `capacity` of them. */
int kivy_skia_paragraph_missing(kivy_skia_paragraph* paragraph, uint32_t* out,
                                int capacity);

/* 1 if a font in use has glyphs with colors of their own, such as emoji. */
int kivy_skia_paragraph_has_color_glyphs(kivy_skia_paragraph* paragraph);

/* Draws the lines first to last, with the top left of the first one at x, y.
 * offsets has how far to move each of them to the right, or is NULL. With an
 * outline width, the outline is drawn below the text, on RGBA targets only.
 * Returns 0 if Skia can't draw into the target. */
int kivy_skia_paragraph_paint(
    kivy_skia_paragraph* paragraph, const kivy_skia_target* target, int x,
    int y, int first, int last, const float* offsets, float outline_width,
    uint32_t outline_color);

#ifdef __cplusplus
}
#endif

#endif
