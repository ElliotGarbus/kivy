/* Shared by the C++ files in this folder. */
#ifndef KIVY_SKIA_TARGET_H
#define KIVY_SKIA_TARGET_H

#include "skia_glue.h"

#include "include/core/SkColor.h"
#include "include/core/SkSurface.h"

/* Lets Skia draw into the pixels of a target. Text gets the weight that Kivy
 * uses on this platform. NULL if Skia can't use the size. */
sk_sp<SkSurface> kivy_skia_wrap(const kivy_skia_target* target);

/* A color as RGBA in memory. Every platform Kivy has Skia for is
 * little-endian. */
inline uint32_t rgba_pixel(uint32_t color) {
    return SkColorGetR(color) | SkColorGetG(color) << 8 |
           SkColorGetB(color) << 16 | SkColorGetA(color) << 24;
}

#endif
