// Fonts and paragraphs. See skia_glue.h for the interface.
#include "skia_glue.h"
#include "skia_target.h"

#include "include/core/SkCanvas.h"
#include "include/core/SkFont.h"
#include "include/core/SkFontMgr.h"
#include "include/core/SkPaint.h"
#include "include/core/SkPath.h"
#include "include/core/SkPoint.h"
#include "include/core/SkStream.h"
#include "include/core/SkTextBlob.h"
#include "include/core/SkTypeface.h"
#if defined(_WIN32)
#include "include/ports/SkTypeface_win.h"
#elif defined(__APPLE__)
#include "include/ports/SkFontMgr_mac_ct.h"
#else
#include "include/ports/SkFontMgr_empty.h"
#include "include/ports/SkFontScanner_FreeType.h"
#if defined(__ANDROID__)
#include "include/ports/SkFontMgr_android.h"
#else
#include "fontconfig_shim.h"
// Declared here because Skia's header needs fontconfig.h
struct _FcConfig;
SK_API sk_sp<SkFontMgr> SkFontMgr_New_FontConfig(
    _FcConfig *, std::unique_ptr<SkFontScanner>);
#endif
#endif
#include "modules/skparagraph/include/FontCollection.h"
#include "modules/skparagraph/include/Paragraph.h"
#include "modules/skparagraph/include/ParagraphBuilder.h"
#include "modules/skparagraph/include/ParagraphPainter.h"
#include "modules/skparagraph/include/ParagraphStyle.h"
#include "modules/skparagraph/include/TextStyle.h"
#include "modules/skparagraph/include/TypefaceFontProvider.h"
#include "modules/skunicode/include/SkUnicode.h"
#include "modules/skunicode/include/SkUnicode_icu.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <limits>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

using namespace skia::textlayout;

// ---- Fonts
//
// Everything here lives as long as the process and is never deleted: at exit,
// the system libraries that Skia uses may be gone already.

static std::atomic<bool> uses_system_fonts{false};

static sk_sp<SkFontMgr> make_system_fonts() {
#if defined(_WIN32)
    return SkFontMgr_New_DirectWrite();
#elif defined(__APPLE__)
    return SkFontMgr_New_CoreText(nullptr);
#elif defined(__ANDROID__)
    return SkFontMgr_New_Android(nullptr, SkFontScanner_Make_FreeType());
#else
    if (!kivy_fontconfig_available()) return nullptr;
    return SkFontMgr_New_FontConfig(nullptr, SkFontScanner_Make_FreeType());
#endif
}

static SkFontMgr* system_fonts() {
    static SkFontMgr* fonts = [] {
        sk_sp<SkFontMgr> made = make_system_fonts();
        uses_system_fonts = true;
        return (made ? made : SkFontMgr::RefEmpty()).release();
    }();
    return fonts;
}

// Loads fonts from files. Where that's possible without the fonts of the
// system, it doesn't touch those: Android's font manager reads all of them,
// which takes 90 ms on a slow core.
static SkFontMgr* font_loader() {
    static SkFontMgr* loader =
#if defined(_WIN32) || defined(__APPLE__)
        make_system_fonts().release();
#else
        SkFontMgr_New_Custom_Empty().release();
#endif
    return loader;
}

namespace {

// The fonts from files. Each has a family of its own, named after its number.
// Fonts are only ever added, so a layout on another thread isn't affected.
class FileFonts : public TypefaceFontProvider {
public:
    int add(const sk_sp<SkTypeface>& face) {
        std::unique_lock<std::shared_mutex> lock(mutex);
        faces.push_back(face);
        const int number = (int)faces.size() - 1;
        registerTypeface(face, name(number));
        return number;
    }
    sk_sp<SkTypeface> get(int number) const {
        std::shared_lock<std::shared_mutex> lock(mutex);
        return faces[number];
    }
    static SkString name(int number) {
        return SkString(std::to_string(number).c_str());
    }

    int onCountFamilies() const override {
        std::shared_lock<std::shared_mutex> lock(mutex);
        return TypefaceFontProvider::onCountFamilies();
    }
    void onGetFamilyName(int index, SkString* family) const override {
        std::shared_lock<std::shared_mutex> lock(mutex);
        TypefaceFontProvider::onGetFamilyName(index, family);
    }
    sk_sp<SkFontStyleSet> onMatchFamily(const char family[]) const override {
        std::shared_lock<std::shared_mutex> lock(mutex);
        return TypefaceFontProvider::onMatchFamily(family);
    }
    sk_sp<SkFontStyleSet> onCreateStyleSet(int index) const override {
        std::shared_lock<std::shared_mutex> lock(mutex);
        return TypefaceFontProvider::onCreateStyleSet(index);
    }

private:
    mutable std::shared_mutex mutex;
    std::vector<sk_sp<SkTypeface>> faces;
};

// Where no font has a character, Apple's systems offer one named .LastResort,
// which has a box for each. Without it, the character counts as missing, and
// looks as it does on other systems.
sk_sp<SkTypeface> unless_last_resort(sk_sp<SkTypeface> face) {
#if defined(__APPLE__)
    if (face) {
        SkString family;
        face->getFamilyName(&family);
        if (family.equals(".LastResort")) return nullptr;
    }
#endif
    return face;
}

// The fonts of the system, which are only loaded when Skia asks for one. It
// does that when a font from a file lacks a character.
class SystemFonts : public SkFontMgr {
protected:
    int onCountFamilies() const override {
        return system_fonts()->countFamilies();
    }
    void onGetFamilyName(int index, SkString* family) const override {
        system_fonts()->getFamilyName(index, family);
    }
    sk_sp<SkFontStyleSet> onCreateStyleSet(int index) const override {
        return system_fonts()->createStyleSet(index);
    }
    sk_sp<SkFontStyleSet> onMatchFamily(const char family[]) const override {
        return system_fonts()->matchFamily(family);
    }
    sk_sp<SkTypeface> onMatchFamilyStyle(
            const char family[], const SkFontStyle& style) const override {
        return system_fonts()->matchFamilyStyle(family, style);
    }
    sk_sp<SkTypeface> onMatchFamilyStyleCharacter(
            const char family[], const SkFontStyle& style,
            const char* languages[], int count,
            SkUnichar character) const override {
        return unless_last_resort(system_fonts()->matchFamilyStyleCharacter(
            family, style, languages, count, character));
    }
    sk_sp<SkTypeface> onMatch(const Request& request) const override {
        return system_fonts()->match(request);
    }
    sk_sp<SkTypeface> onFallback(const Request& request) const override {
        return unless_last_resort(system_fonts()->fallback(request));
    }
    sk_sp<SkTypeface> onLegacyMakeTypeface(
            const char family[], SkFontStyle style) const override {
        return system_fonts()->legacyMakeTypeface(family, style);
    }
    // Fonts from files go through font_loader()
    sk_sp<SkTypeface> onMakeFromData(sk_sp<SkData>, int) const override {
        return nullptr;
    }
    sk_sp<SkTypeface> onMakeFromStreamIndex(
            std::unique_ptr<SkStreamAsset>, int) const override {
        return nullptr;
    }
    sk_sp<SkTypeface> onMakeFromStreamArgs(
            std::unique_ptr<SkStreamAsset>,
            const SkFontArguments&) const override {
        return nullptr;
    }
    sk_sp<SkTypeface> onMakeFromFile(const char[], int) const override {
        return nullptr;
    }
};

}  // namespace

static FileFonts* file_fonts() {
    static FileFonts* fonts = new FileFonts();
    return fonts;
}

static const sk_sp<FontCollection>& font_collection() {
    static sk_sp<FontCollection>* collection = [] {
        sk_sp<FontCollection> made = sk_make_sp<FontCollection>();
        made->setAssetFontManager(sk_ref_sp(file_fonts()));
        made->setDefaultFontManager(sk_make_sp<SystemFonts>());
        made->enableFontFallback();
        return new sk_sp<FontCollection>(std::move(made));
    }();
    return *collection;
}

static const sk_sp<SkUnicode>& unicode() {
    static sk_sp<SkUnicode>* made =
        new sk_sp<SkUnicode>(SkUnicodes::ICU::Make());
    return *made;
}

int kivy_skia_load_font(const char* path) {
    SkFontMgr* loader = font_loader();
    sk_sp<SkTypeface> face = loader ? loader->makeFromFile(path) : nullptr;
    return face ? file_fonts()->add(face) : -1;
}

int kivy_skia_count_system_families(void) {
    return system_fonts()->countFamilies();
}

int kivy_skia_uses_system_fonts(void) { return uses_system_fonts ? 1 : 0; }

// If a font can have glyphs with colors of their own, by its tables
static bool has_color(const SkTypeface* face) {
    static std::mutex* mutex = new std::mutex();
    static auto* known = new std::unordered_map<SkTypefaceID, bool>();
    if (!face) return false;
    std::lock_guard<std::mutex> lock(*mutex);
    auto [entry, added] = known->try_emplace(face->uniqueID(), false);
    if (added)
        for (SkFontTableTag tag : {
                SkSetFourByteTag('C', 'O', 'L', 'R'),
                SkSetFourByteTag('C', 'B', 'D', 'T'),
                SkSetFourByteTag('s', 'b', 'i', 'x'),
                SkSetFourByteTag('S', 'V', 'G', ' ')})
            entry->second |= face->getTableSize(tag) > 0;
    return entry->second;
}

// ---- Paragraphs

struct kivy_skia_paragraph {
    std::unique_ptr<Paragraph> skia;
    int length = 0;                 // code points
    // Skia's positions are UTF-16. Where each code point starts, and the end.
    // Empty if that's the same.
    std::vector<uint32_t> units;
    std::vector<int> newlines;
    float line_height = 1;
    int line_spacing = 0;
    bool justify = false;
    bool has_ellipsis = false;
    bool has_strut = false;
    // The baseline shift of each run, by where the run starts in the UTF-8 text.
    // Empty if no run has one.
    std::vector<std::pair<uint32_t, float>> shifts;
    kivy_skia_metrics metrics = {};
    std::vector<kivy_skia_line> lines;
    // Skia's lines aren't on whole pixels
    std::vector<float> tops;
    std::vector<int> baselines;     // from the top, rounded

    int from_utf16(size_t unit) const {
        if (units.empty()) return (int)std::min<size_t>(unit, length);
        return (int)(std::upper_bound(units.begin(), units.end(),
                                      (uint32_t)unit) - units.begin()) - 1;
    }
    unsigned to_utf16(int index) const {
        return units.empty() ? (unsigned)index : units[index];
    }
    // The line at a height in Skia's layout
    int line_at(float y) const {
        auto after = std::upper_bound(tops.begin(), tops.end(), y);
        return std::max(0, (int)(after - tops.begin()) - 1);
    }
    float shift_at(uint32_t byte) const {
        float shift = 0;
        for (const auto& [start, value] : shifts) {
            if (start > byte) break;
            shift = value;
        }
        return shift;
    }
    // How far a line is below its place in Skia's layout
    float shift(int line) const {
        return lines[line].top + lines[line].baseline -
               (tops[line] + baselines[line]);
    }
};

static size_t utf8_length(char first) {
    const unsigned char c = (unsigned char)first;
    return c < 0x80 ? 1 : c < 0xE0 ? 2 : c < 0xF0 ? 3 : 4;
}

// The characters that always start a new line: the newline, vertical tab, form
// feed, and the line and paragraph separators U+2028 and U+2029
static bool is_newline(const char* utf8, size_t bytes) {
    if (bytes == 1) return *utf8 >= '\n' && *utf8 <= '\f';
    return bytes == 3 && utf8[0] == '\xE2' && utf8[1] == '\x80' &&
           (utf8[2] == '\xA8' || utf8[2] == '\xA9');
}

// Skia imitates a bold or an italic font if the font it has is upright, or at
// least 200 lighter than what the text asks for. It must not do that to a font
// that the app gave us for exactly this style, whatever the font says it is.
static SkFontStyle font_style(const kivy_skia_style& style) {
    int weight = style.weight;
    SkFontStyle::Slant slant =
        style.italic ? SkFontStyle::kItalic_Slant : SkFontStyle::kUpright_Slant;
    if (style.exact) {
        const SkFontStyle own = file_fonts()->get(style.font)->fontStyle();
        weight = std::min(weight, own.weight() + 199);
        slant = own.slant();
    }
    return SkFontStyle(weight, SkFontStyle::kNormal_Width, slant);
}

static TextStyle text_style(const kivy_skia_style& style) {
    TextStyle text;
    text.setFontFamilies({FileFonts::name(style.font)});
    text.setFontStyle(font_style(style));
    text.setFontSize(style.size);
    text.setColor(style.color);
    text.setLetterSpacing(style.letter_spacing);
    text.setBaselineShift(style.baseline_shift);
    if (style.underline || style.strikethrough) {
        text.setDecoration((TextDecoration)(
            (style.underline ? kUnderline : 0) |
            (style.strikethrough ? kLineThrough : 0)));
        text.setDecorationColor(style.color);
        text.setDecorationMode(TextDecorationMode::kThrough);
    }
    text.setSubpixel(true);
    text.setFontEdging(style.antialias ? SkFont::Edging::kAntiAlias
                                       : SkFont::Edging::kAlias);
    text.setFontHinting((SkFontHinting)style.hinting);
    if (style.language) text.setLocale(SkString(style.language));
    for (int i = 0; i < style.feature_count; i++)
        text.addFontFeature(SkString(style.features[i].tag, 4),
                            style.features[i].value);
    return text;
}

static StrutStyle strut_style(const kivy_skia_style& style) {
    StrutStyle strut;
    strut.setStrutEnabled(true);
    strut.setForceStrutHeight(true);
    strut.setFontFamilies({FileFonts::name(style.font)});
    strut.setFontStyle(font_style(style));
    strut.setFontSize(style.size);
    return strut;
}

kivy_skia_paragraph* kivy_skia_paragraph_new(
        const char* utf8, size_t size, const kivy_skia_run* runs, int count,
        const kivy_skia_options* options) {
    if (!unicode()) return nullptr;
    auto paragraph = std::make_unique<kivy_skia_paragraph>();
    paragraph->line_height = options->line_height;
    paragraph->line_spacing = options->line_spacing;
    paragraph->justify = options->justify != 0;
    paragraph->has_ellipsis = options->ellipsis && *options->ellipsis;

    std::vector<uint32_t> units;
    uint32_t unit = 0;
    for (size_t i = 0; i < size; paragraph->length++) {
        const size_t bytes = utf8_length(utf8[i]);
        units.push_back(unit);
        if (is_newline(utf8 + i, bytes))
            paragraph->newlines.push_back(paragraph->length);
        unit += bytes == 4 ? 2 : 1;
        i += bytes;
    }
    if (unit != (uint32_t)paragraph->length) {
        units.push_back(unit);
        paragraph->units = std::move(units);
    }

    ParagraphStyle style;
    for (int i = 0; i < count; i++)
        if (runs[i].style) {
            style.setTextStyle(text_style(*runs[i].style));
            break;
        }
    style.setTextDirection(options->rtl ? TextDirection::kRtl
                                        : TextDirection::kLtr);
    style.setTextAlign(options->justify ? TextAlign::kJustify
                                        : TextAlign::kLeft);
    if (options->max_lines > 0) style.setMaxLines(options->max_lines);
    if (options->ellipsis) style.setEllipsis(SkString(options->ellipsis));
    paragraph->has_strut = options->strut != nullptr;
    if (options->strut) style.setStrutStyle(strut_style(*options->strut));
    style.setReplaceTabCharacters(true);
    style.setApplyRoundingHack(false);

    auto builder =
        ParagraphBuilder::make(style, font_collection(), unicode());
    const bool has_shift = std::any_of(
        runs, runs + count, [](const kivy_skia_run& run) {
            return run.style && run.style->baseline_shift != 0;
        });
    size_t at = 0;
    for (int i = 0; i < count; i++) {
        if (has_shift)
            paragraph->shifts.emplace_back(
                (uint32_t)at, runs[i].style ? runs[i].style->baseline_shift : 0);
        size_t end = at;
        for (int n = 0; n < runs[i].length; n++) end += utf8_length(utf8[end]);
        if (runs[i].style) {
            builder->pushStyle(text_style(*runs[i].style));
            builder->addText(utf8 + at, end - at);
            builder->pop();
        } else {
            builder->addPlaceholder(PlaceholderStyle(
                runs[i].width, runs[i].height,
                (PlaceholderAlignment)runs[i].align,
                TextBaseline::kAlphabetic, runs[i].baseline));
        }
        at = end;
    }
    // An empty text has no lines in Skia. Ours has one, as high as a letter.
    if (size == 0) builder->addText(" ", 1);
    paragraph->skia = builder->Build();
    return paragraph.release();
}

void kivy_skia_paragraph_free(kivy_skia_paragraph* paragraph) {
    delete paragraph;
}

// Where the text of a line starts and ends. Skia counts some newlines as a part
// of the line. And the empty line after a newline at the end of the text starts
// before that newline.
static void set_range(const kivy_skia_paragraph* p, const LineMetrics& skia,
                      const kivy_skia_line* before, kivy_skia_line* line) {
    const std::vector<int>& newlines = p->newlines;
    if (before && before->hard_break && before->end == p->length - 1) {
        line->start = line->end = line->visible_end = p->length;
        return;
    }
    line->start = p->from_utf16(skia.fStartIndex);
    line->end = std::max(line->start, p->from_utf16(skia.fEndIndex));
    if (line->end > line->start && std::binary_search(
            newlines.begin(), newlines.end(), line->end - 1))
        line->end--;
    line->visible_end = std::clamp(
        p->from_utf16(skia.fEndExcludingWhitespaces), line->start, line->end);
}

// Where Skia draws the letters of each line, from the top of the line, on whole
// pixels. The baseline in LineMetrics can be one pixel off: it's the height,
// which Skia rounds, minus the descent, which it doesn't.
static void find_baselines(kivy_skia_paragraph* p,
                           const std::vector<LineMetrics>& lines) {
    for (size_t i = 0; i < lines.size(); i++) {
        // For lines without letters. It can be one pixel off if the font asks
        // for space between lines.
        const LineMetrics& line = lines[i];
        double leading = line.fHeight - line.fAscent - line.fDescent;
        if (leading < 1) leading = 0;  // only the rounding
        p->baselines[i] = (int)std::floor(line.fAscent + leading / 2 + 0.5);
    }
    if (p->has_strut) {
        // It's the same in all lines
        std::fill(p->baselines.begin(), p->baselines.end(),
                  (int)std::floor(p->skia->getAlphabeticBaseline() + 0.5));
        return;
    }
    int found = -1;
    p->skia->visit([&](int line, const Paragraph::VisitorInfo* run) {
        // One is enough. The last one of a line can be the ellipsis.
        if (!run || run->count == 0 || line == found) return;
        found = line;
        // Letters are lower or higher by the baseline shift of their style
        p->baselines[line] = (int)std::lround(
            run->origin.fY - p->tops[line] - p->shift_at(run->utf8Starts[0]));
    });
}

// Skia leaves the ellipsis out of the width of its line
static void add_ellipsis_width(kivy_skia_paragraph* p) {
    const int last = (int)p->lines.size() - 1;
    if (!p->has_ellipsis || !p->metrics.truncated || last < 0) return;
    float right = 0;
    std::vector<float> widths;
    p->skia->visit([&](int line, const Paragraph::VisitorInfo* run) {
        if (!run || line != last) return;
        widths.resize(run->count);
        run->font.getWidths({run->glyphs, (size_t)run->count},
                            {widths.data(), widths.size()});
        for (int i = 0; i < run->count; i++)
            right = std::max(right, run->origin.fX + run->positions[i].fX +
                                        widths[i]);
    });
    kivy_skia_line& line = p->lines[last];
    line.width = std::max(line.width, right - line.x);
    line.full_width = std::max(line.full_width, line.width);
    p->metrics.width = std::max(p->metrics.width, line.full_width);
}

void kivy_skia_paragraph_layout(kivy_skia_paragraph* p, float width) {
    Paragraph* skia = p->skia.get();
    // Skia can't justify text without a width: it would have no lines
    if (p->justify)
        skia->updateTextAlign(width < 0 ? TextAlign::kLeft
                                        : TextAlign::kJustify);
    skia->layout(width < 0 ? std::numeric_limits<float>::infinity() : width);

    std::vector<LineMetrics> found;
    skia->getLineMetrics(found);
    const size_t count = found.size();
    p->lines.assign(count, {});
    p->tops.resize(count);
    p->baselines.resize(count);
    p->metrics = {};
    double skia_top = 0;
    for (size_t i = 0; i < count; i++) {
        p->tops[i] = (float)skia_top;
        skia_top += found[i].fHeight;
    }
    find_baselines(p, found);
    int top = 0;
    for (size_t i = 0; i < count; i++) {
        const LineMetrics& from = found[i];
        kivy_skia_line& line = p->lines[i];
        line.x = (float)from.fLeft;
        if (p->length > 0) set_range(p, from, i ? &line - 1 : nullptr, &line);
        // The last line can also be one that is wrapped, if there is no room for
        // more lines
        line.hard_break = from.fHardBreak || line.end == p->length;
        // Skia gives the spaces after a placeholder to no line if a word follows
        // that is longer than a line
        if (i && !p->lines[i - 1].hard_break) p->lines[i - 1].end = line.start;
        if (p->length > 0) {
            line.width = line.full_width = (float)from.fWidth;
            if (line.hard_break && line.end > line.visible_end)
                for (const TextBox& box : skia->getRectsForRange(
                         p->to_utf16(line.visible_end), p->to_utf16(line.end),
                         RectHeightStyle::kTight, RectWidthStyle::kTight))
                    line.full_width += box.rect.width();
        }

        // Skia rounds the height, so the descent may not fit. 0.01, because
        // these can be a hair above a whole number.
        const double descent = p->tops[i] + from.fHeight - from.fBaseline;
        const int natural = std::max(
            {1, (int)std::ceil(from.fHeight - 0.01),
             p->baselines[i] + (int)std::ceil(descent - 0.01)});
        line.top = top;
        line.height = std::max(1, (int)(natural * p->line_height));
        // More or less space goes above and below the text
        line.baseline = (int)std::lround(
            p->baselines[i] * (double)line.height / natural);
        p->metrics.height = top + line.height;
        // Every line starts below the one before, whatever the spacing
        top += std::max(1, line.height + p->line_spacing);
        p->metrics.width = std::max(p->metrics.width, line.full_width);
    }
    p->metrics.line_count = (int)count;
    if (p->length > 0) {
        p->metrics.min_width = skia->getMinIntrinsicWidth();
        p->metrics.max_width = skia->getMaxIntrinsicWidth();
    }
    // Skia doesn't count an empty line at the end
    p->metrics.truncated =
        skia->didExceedMaxLines() ||
                (count > 0 && p->lines[count - 1].end < p->length) ? 1 : 0;
    add_ellipsis_width(p);
    p->metrics.missing_glyphs = std::max(0, (int)skia->unresolvedGlyphs());
}

const kivy_skia_metrics* kivy_skia_paragraph_metrics(
        const kivy_skia_paragraph* paragraph) {
    return &paragraph->metrics;
}

const kivy_skia_line* kivy_skia_paragraph_lines(
        const kivy_skia_paragraph* paragraph) {
    return paragraph->lines.data();
}

int kivy_skia_paragraph_missing(kivy_skia_paragraph* paragraph, uint32_t* out,
                                int capacity) {
    int count = 0;
    for (SkUnichar character : paragraph->skia->unresolvedCodepoints()) {
        if (count < capacity) out[count] = (uint32_t)character;
        count++;
    }
    return count;
}

int kivy_skia_paragraph_has_color_glyphs(kivy_skia_paragraph* paragraph) {
    bool found = false;
    paragraph->skia->visit([&](int, const Paragraph::VisitorInfo* run) {
        found = found || (run && has_color(run->font.getTypeface()));
    });
    return found ? 1 : 0;
}

namespace {

// The pixel for a baseline. Skia adds up fractions in more than one way, so one
// that is halfway between pixels must not depend on the last digit.
float to_pixel(float y) { return std::floor(y + 0.501f); }

// Moves each line to its place in our layout, and leaves lines out. So one
// layout is enough for any part of the text, any alignment, and the outline.
class LinePainter : public ParagraphPainter {
public:
    LinePainter(const kivy_skia_paragraph* paragraph, SkCanvas* canvas,
                bool opaque, int first, int last, const float* offsets)
        : paragraph(paragraph), canvas(canvas), opaque(opaque), first(first),
          last(last), offsets(offsets) {}

    // From now on, paint only the outline of the letters
    void set_outline(float width, SkColor color) {
        outline.setAntiAlias(true);
        outline.setStyle(SkPaint::kStroke_Style);
        outline.setStrokeJoin(SkPaint::kRound_Join);
        outline.setStrokeWidth(2 * width);  // the inner half is covered
        outline.setColor(color);
        only_outline = true;
    }

    void drawTextBlob(const sk_sp<SkTextBlob>& blob, SkScalar x, SkScalar y,
                      const SkPaintOrID& paint) override {
        // y is the baseline. It can be the top of the next line.
        line = paragraph->line_at(origin.fY + y - 0.5f);
        // There is none if no character has a glyph
        if (hidden() || !blob) return;
        const SkPoint at = {x + dx(), to_pixel(y + dy())};
        canvas->drawTextBlob(blob, at.fX, at.fY,
                             only_outline ? outline : color_of(paint));
        const float margin = 2 + (only_outline ? outline.getStrokeWidth() : 0);
        touched.join(
            blob->bounds().makeOffset(at).makeOutset(margin, margin));
    }

    // Around what was painted, before the canvas moves it
    const SkRect& painted() const { return touched; }

    // Skia draws an underline with one of these three. Before that, it moves
    // the origin to the top left of the line. Like the baseline, underlines go
    // on whole pixels.
    void drawLine(SkScalar x0, SkScalar y, SkScalar x1, SkScalar,
                  const DecorationStyle& style) override {
        const float height = style.getStrokeWidth();
        draw_bar(SkRect::MakeLTRB(x0, y - height / 2, x1, y + height / 2),
                 style);
    }
    void drawFilledRect(const SkRect& rect,
                        const DecorationStyle& style) override {
        draw_bar(rect, style);
    }
    void drawPath(const SkPath& path, const DecorationStyle& style) override {
        line = paragraph->line_at(origin.fY + 0.5f);
        if (only_outline || hidden()) return;
        canvas->save();
        canvas->translate(dx(), dy());
        canvas->drawPath(path, decoration(style));
        touched.join(path.getBounds().makeOffset(dx(), dy()).makeOutset(2, 2));
        canvas->restore();
    }

    void translate(SkScalar x, SkScalar y) override { origin.offset(x, y); }
    void save() override { origins.push_back(origin); }
    void restore() override {
        origin = origins.back();
        origins.pop_back();
    }

    // Not needed for what kivy_skia_style can ask for
    void drawTextShadow(const sk_sp<SkTextBlob>&, SkScalar, SkScalar, SkColor,
                        SkScalar) override {}
    void drawRect(const SkRect&, const SkPaintOrID&) override {}
    void clipRect(const SkRect&) override {}

private:
    bool hidden() const { return line < first || line > last; }
    // How far to move what Skia draws at the current origin
    float dx() const {
        return origin.fX + (offsets ? offsets[line - first] : 0);
    }
    float dy() const { return origin.fY + paragraph->shift(line); }

    SkPaint with_alpha(SkPaint paint) const {
        if (opaque) paint.setAlpha(0xFF);
        return paint;
    }
    SkPaint color_of(const SkPaintOrID& paint) const {
        return with_alpha(std::get<SkPaint>(paint));
    }
    SkPaint decoration(const DecorationStyle& style) const {
        SkPaint paint;
        paint.setColor(style.getColor());
        return with_alpha(paint);
    }
    void draw_bar(const SkRect& rect, const DecorationStyle& style) {
        line = paragraph->line_at(origin.fY + 0.5f);
        if (only_outline || hidden()) return;
        const float top = std::round(rect.fTop + dy());
        const float height = std::max(1.f, std::round(rect.height()));
        const SkRect bar =
            SkRect::MakeXYWH(rect.fLeft + dx(), top, rect.width(), height);
        canvas->drawRect(bar, decoration(style));
        touched.join(bar.makeOutset(2, 2));
    }

    const kivy_skia_paragraph* paragraph;
    SkCanvas* canvas;
    const bool opaque;
    const int first, last;
    const float* offsets;
    SkPaint outline;
    bool only_outline = false;
    SkRect touched = SkRect::MakeEmpty();
    SkPoint origin = {0, 0};
    std::vector<SkPoint> origins;   // saved
    int line = 0;
};

// Gives the transparent pixels in an area the color that is next to them: that of
// the pixel that is the least transparent
void color_edges(const kivy_skia_target* target, SkIRect area) {
    if (!area.intersect(SkIRect::MakeWH(target->width, target->height))) return;
    uint32_t* pixels = static_cast<uint32_t*>(target->pixels);
    constexpr uint32_t alpha = 0xFF000000;
    const int width = area.width();
    // Alpha is the highest byte, so the largest pixel is the one to look for.
    // First in each column of three pixels, with one more on both sides.
    std::vector<uint32_t> columns(width + 2);
    uint32_t* __restrict best = columns.data() + 1;
    const int left = area.fLeft > 0 ? -1 : 0;
    const int right = area.fRight < target->width ? width + 1 : width;
    for (int y = area.fTop; y < area.fBottom; y++) {
        const auto row_at = [&](int row) {
            row = std::clamp(row, 0, target->height - 1);
            return pixels + (size_t)row * target->width + area.fLeft;
        };
        const uint32_t* above = row_at(y - 1);
        const uint32_t* below = row_at(y + 1);
        uint32_t* row = row_at(y);
        for (int x = left; x < right; x++)
            best[x] = std::max(row[x], std::max(above[x], below[x]));
        for (int x = 0; x < width; x++) {
            const uint32_t near =
                std::max(best[x], std::max(best[x - 1], best[x + 1]));
            row[x] = !(row[x] & alpha) && (near & alpha) ? near & ~alpha
                                                         : row[x];
        }
    }
}

}  // namespace

void kivy_skia_finish_text(kivy_skia_target* target, uint32_t color) {
    uint32_t* pixels = static_cast<uint32_t*>(target->pixels);
    const size_t count = (size_t)target->width * target->height;
    const uint32_t rgb = rgba_pixel(SkColorSetA(color, 0));
    const uint32_t alpha = SkColorGetA(color);
    if (alpha == 0xFF) {
        for (size_t i = 0; i < count; i++)
            pixels[i] = rgb | (pixels[i] & 0xFF000000);
    } else {
        for (size_t i = 0; i < count; i++) {
            // Divided by 255 and rounded. This is exact for all values, and
            // compilers can do it for several pixels at once.
            const uint32_t value = (pixels[i] >> 24) * alpha + 128;
            pixels[i] = rgb | (value + (value >> 8)) >> 8 << 24;
        }
    }
    target->one_color = 0;
}

int kivy_skia_paragraph_paint(
        kivy_skia_paragraph* paragraph, const kivy_skia_target* target, int x,
        int y, int first, int last, const float* offsets, float outline_width,
        uint32_t outline_color) {
    sk_sp<SkSurface> surface = kivy_skia_wrap(target);
    if (!surface) return 0;
    if (paragraph->length == 0) return 1;
    SkCanvas* canvas = surface->getCanvas();
    canvas->translate((float)x, (float)(y - paragraph->lines[first].top));
    // With one color for all, that color says how opaque the text is
    const bool opaque = target->one_color;
    SkRect painted = SkRect::MakeEmpty();
    if (outline_width > 0) {
        LinePainter painter(paragraph, canvas, opaque, first, last, offsets);
        painter.set_outline(outline_width, outline_color);
        paragraph->skia->paint(&painter, 0, 0);
        painted = painter.painted();
    }
    LinePainter painter(paragraph, canvas, opaque, first, last, offsets);
    paragraph->skia->paint(&painter, 0, 0);
    painted.join(painter.painted());
    if (!opaque)
        color_edges(
            target,
            canvas->getLocalToDeviceAs3x3().mapRect(painted).roundOut());
    return 1;
}
