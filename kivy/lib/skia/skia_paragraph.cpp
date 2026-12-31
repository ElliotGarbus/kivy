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
    bool rtl = false;
    bool mixes_directions = false;  // or could
    bool has_decoration = false;
    // Skia's positions are UTF-16. Where each code point starts, and the end.
    // Empty if that's the same.
    std::vector<uint32_t> units;
    std::vector<int> newlines;
    std::vector<int> indents;       // spaces at the start or after a newline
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
    // Lines where Skia's boxes aren't where it draws the letters. Empty if no
    // line has that.
    struct Place { int start; float left, right; };
    struct Gap {
        // Where a caret goes for the spaces that aren't drawn, or NaN if they
        // are beside the text
        float spaces = NAN;
        // Where the characters are, if Skia's boxes have a hole
        std::vector<Place> places;
    };
    std::vector<Gap> gaps;
    bool gaps_found = false;
    // Only for text that mixes directions
    std::string text;
    std::vector<uint8_t> levels;    // of each code point, once they are needed
    std::vector<int> placeholders;  // where they are in the text

    int from_utf16(size_t unit) const {
        if (units.empty()) return (int)std::min<size_t>(unit, length);
        return (int)(std::upper_bound(units.begin(), units.end(),
                                      (uint32_t)unit) - units.begin()) - 1;
    }
    unsigned to_utf16(int index) const {
        return units.empty() ? (unsigned)index : units[index];
    }
    // The line with a character
    int line_of(int index) const {
        auto after = std::upper_bound(
            lines.begin(), lines.end(), index,
            [](int i, const kivy_skia_line& line) { return i < line.start; });
        return std::max(0, (int)(after - lines.begin()) - 1);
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
    // If Skia's boxes for a line are wrong
    bool has_places(int line) const {
        return !gaps.empty() && !gaps[line].places.empty();
    }
    // Move a box to where a character is, if Skia's box is wrong
    void correct(SkRect* box, int line, int index) const {
        if (!has_places(line)) return;
        const std::vector<Place>& places = gaps[line].places;
        auto after = std::upper_bound(
            places.begin(), places.end(), index,
            [](int i, const Place& place) { return i < place.start; });
        if (after == places.begin()) return;
        box->fLeft = after[-1].left;
        box->fRight = after[-1].right;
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

// If text that goes to the left can start with this UTF-8 character: the blocks
// for such scripts, and the marks and controls for the direction
static bool is_right_to_left(const char* utf8, size_t bytes) {
    const auto byte = [&](int i) { return (unsigned char)utf8[i]; };
    if (bytes == 2) return byte(0) >= 0xD6 && byte(0) <= 0xDF;
    if (bytes == 3)
        return (byte(0) == 0xE0 && byte(1) < 0xA4) ||   // U+0800 to U+08FF
               (byte(0) == 0xEF && byte(1) >= 0xAC) ||  // U+FB00 and later
               (byte(0) == 0xE2 && (byte(1) == 0x80 || byte(1) == 0x81));
    return bytes == 4 && byte(0) == 0xF0 &&             // U+10000, U+1E000
           (byte(1) == 0x90 || byte(1) == 0x9E);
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
    paragraph->rtl = paragraph->mixes_directions = options->rtl != 0;
    paragraph->justify = options->justify != 0;
    paragraph->has_ellipsis = options->ellipsis && *options->ellipsis;

    std::vector<uint32_t> units;
    uint32_t unit = 0;
    for (size_t i = 0; i < size; paragraph->length++) {
        const size_t bytes = utf8_length(utf8[i]);
        units.push_back(unit);
        if (utf8[i] == ' ' &&
            (i == 0 || (!paragraph->newlines.empty() &&
                        paragraph->newlines.back() == paragraph->length - 1)))
            paragraph->indents.push_back(paragraph->length);
        if (is_newline(utf8 + i, bytes))
            paragraph->newlines.push_back(paragraph->length);
        paragraph->mixes_directions |= is_right_to_left(utf8 + i, bytes);
        unit += bytes == 4 ? 2 : 1;
        i += bytes;
    }
    if (paragraph->mixes_directions) paragraph->text.assign(utf8, size);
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
    int character = 0;
    for (int i = 0; i < count; i++) {
        if (has_shift)
            paragraph->shifts.emplace_back(
                (uint32_t)at, runs[i].style ? runs[i].style->baseline_shift : 0);
        size_t end = at;
        for (int n = 0; n < runs[i].length; n++) end += utf8_length(utf8[end]);
        if (runs[i].style) {
            if (runs[i].style->underline || runs[i].style->strikethrough)
                paragraph->has_decoration = true;
            builder->pushStyle(text_style(*runs[i].style));
            builder->addText(utf8 + at, end - at);
            builder->pop();
        } else {
            paragraph->placeholders.push_back(character);
            builder->addPlaceholder(PlaceholderStyle(
                runs[i].width, runs[i].height,
                (PlaceholderAlignment)runs[i].align,
                TextBaseline::kAlphabetic, runs[i].baseline));
        }
        at = end;
        character += runs[i].length;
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

// The left and right of Skia's boxes around text, from left to right
static std::vector<std::pair<float, float>> spans(const kivy_skia_paragraph* p,
                                                  int start, int end) {
    std::vector<std::pair<float, float>> found;
    for (const TextBox& box : p->skia->getRectsForRange(
             p->to_utf16(start), p->to_utf16(end), RectHeightStyle::kTight,
             RectWidthStyle::kTight))
        found.emplace_back(box.rect.fLeft, box.rect.fRight);
    std::sort(found.begin(), found.end());
    return found;
}

// Find where the characters of a line are from how wide they are, and the order
// that their directions put them in. Skia's boxes have the right widths. But
// after a hole, how far they are off can be different for each piece of text.
static void place_characters(kivy_skia_paragraph* p, int number) {
    if (p->levels.empty()) {
        std::vector<SkUnicode::BidiRegion> regions;
        unicode()->getBidiRegions(
            p->text.data(), (int)p->text.size(),
            p->rtl ? SkUnicode::TextDirection::kRTL
                   : SkUnicode::TextDirection::kLTR,
            &regions);
        p->levels.reserve(p->length);
        for (size_t at = 0, i = 0; at < p->text.size();
             at += utf8_length(p->text[at])) {
            while (i < regions.size() && regions[i].end <= at) i++;
            p->levels.push_back(i < regions.size() ? regions[i].level : p->rtl);
        }
    }
    const kivy_skia_line& line = p->lines[number];
    const int end = line.hard_break ? line.end : line.visible_end;
    std::vector<kivy_skia_paragraph::Place>& places = p->gaps[number].places;
    std::vector<uint8_t> levels;
    float width = 0;
    for (int index = line.start; index < end;) {
        Paragraph::GlyphInfo info;
        int next = index + 1;
        if (p->skia->getGlyphInfoAtUTF16Offset(p->to_utf16(index), &info)) {
            const float own = info.fGraphemeLayoutBounds.width();
            places.push_back({index, 0, own});  // the width, for now
            levels.push_back(p->levels[index]);
            width += own;
            next = std::max(
                next, p->from_utf16(info.fGraphemeClusterTextRange.end));
        }
        index = next;
    }
    std::vector<int32_t> order(places.size());
    unicode()->reorderVisual(levels.data(), (int)levels.size(), order.data());
    // On the side where the text ends, there can be spaces and an ellipsis
    float x = p->rtl ? line.x + line.width - width : line.x;
    for (int32_t logical : order) {
        places[logical].left = x;
        x = places[logical].right += x;
    }
}

// In text that mixes directions, the spaces where a line is wrapped can be in
// the middle of it, and the newline on the left. Skia doesn't draw these, but
// its boxes can have a hole there. This waits for the first question about a
// place in the text, because most paragraphs are only painted.
static void find_gaps(kivy_skia_paragraph* p) {
    if (p->gaps_found) return;
    p->gaps_found = true;
    if (!p->mixes_directions) return;
    for (size_t i = 0; i < p->lines.size(); i++) {
        const kivy_skia_line& line = p->lines[i];
        if (line.start == line.visible_end) continue;
        // Skia is a few pixels off here too, but there is no telling how many
        if (p->justify && std::binary_search(p->indents.begin(),
                                             p->indents.end(), line.start))
            continue;
        float spaces = NAN;
        const float right = line.x + line.width;
        if (!line.hard_break && line.visible_end < line.end) {
            const auto found = spans(p, line.visible_end, line.end);
            if (!found.empty() && found.front().first < right - 0.5f &&
                found.back().second > line.x + 0.5f)
                spaces = p->rtl ? found.front().first : found.back().second;
        }
        bool has_hole = false;
        const auto text = spans(p, line.start, line.visible_end);
        if (!text.empty() && text.back().second > right + 0.5f) {
            float end = line.x;
            for (const auto& [from, to] : text) {
                if (from > end + 0.5f) {
                    has_hole = true;
                    if (!line.hard_break) spaces = end;
                    break;
                }
                end = std::max(end, to);
            }
        }
        if (!has_hole && std::isnan(spaces)) continue;
        p->gaps.resize(p->lines.size());
        p->gaps[i].spaces = spaces;
        if (has_hole) place_characters(p, (int)i);
    }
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
    p->gaps.clear();
    p->gaps_found = false;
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

    // From now on, paint nothing. Add the bars, such as underlines, to these
    // boxes, one for each line.
    void collect_bars(std::vector<SkRect>* boxes) { bars = boxes; }

    void drawTextBlob(const sk_sp<SkTextBlob>& blob, SkScalar x, SkScalar y,
                      const SkPaintOrID& paint) override {
        if (bars) return;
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
        if (only_outline || bars || hidden()) return;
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
        if (bars) {
            // With the same margin as letters. See kivy_skia_paragraph_ink().
            (*bars)[line].join(bar.makeOutset(1, 1));
        } else {
            canvas->drawRect(bar, decoration(style));
            touched.join(bar.makeOutset(2, 2));
        }
    }

    const kivy_skia_paragraph* paragraph;
    SkCanvas* canvas;
    const bool opaque;
    const int first, last;
    const float* offsets;
    SkPaint outline;
    bool only_outline = false;
    std::vector<SkRect>* bars = nullptr;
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

// ---- Places in the text

static kivy_skia_box make_box(const SkRect& rect, int line, bool rtl) {
    return {rect.fLeft, rect.fTop, rect.fRight, rect.fBottom, line,
            rtl ? 1 : 0};
}

// Skia's box around text, where our layout has it
static SkRect place(const kivy_skia_paragraph* p, const SkRect& box, int line) {
    return box.makeOffset(0, p->shift(line));
}

// A grapheme that is in a line. Skia knows where the parts of a ligature are.
struct Grapheme {
    int start = 0, end = 0;
    float left = 0, right = 0;
    bool rtl = false;

    float leading() const { return rtl ? right : left; }
    float trailing() const { return rtl ? left : right; }
};

static bool find_grapheme(const kivy_skia_paragraph* p, int index,
                          Grapheme* found, SkRect* rect = nullptr) {
    Paragraph::GlyphInfo info;
    *found = {index, std::min(index + 1, p->length)};
    if (index < 0 || index >= p->length ||
        !p->skia->getGlyphInfoAtUTF16Offset(p->to_utf16(index), &info)) {
        // Skia may not know the later parts of a grapheme that isn't shown
        for (int i = index - 1; i >= 0 && i > index - 32; i--)
            if (p->skia->getGlyphInfoAtUTF16Offset(p->to_utf16(i), &info)) {
                const auto range = info.fGraphemeClusterTextRange;
                if (p->from_utf16(range.end) > index)
                    *found = {p->from_utf16(range.start),
                              p->from_utf16(range.end)};
                break;
            }
        return false;
    }
    found->start = p->from_utf16(info.fGraphemeClusterTextRange.start);
    found->end = p->from_utf16(info.fGraphemeClusterTextRange.end);
    const int number = p->line_of(index);
    const kivy_skia_line& line = p->lines[number];
    SkRect bounds = place(p, info.fGraphemeLayoutBounds, number);
    p->correct(&bounds, number, found->start);
    if (!p->gaps.empty() && !std::isnan(p->gaps[number].spaces) &&
        index >= line.visible_end && index < line.end)
        bounds.fLeft = bounds.fRight = p->gaps[number].spaces;
    found->left = bounds.fLeft;
    found->right = bounds.fRight;
    found->rtl = info.fDirection == TextDirection::kRtl;
    if (rect) *rect = bounds;
    return !info.fIsEllipsis && index >= line.start && index < line.end;
}

kivy_skia_caret kivy_skia_paragraph_caret(kivy_skia_paragraph* p, int index,
                                          int upstream) {
    find_gaps(p);
    index = std::clamp(index, 0, p->length);
    int number = p->line_of(index);
    if (upstream && number > 0 && p->lines[number - 1].end == index) number--;
    const kivy_skia_line& line = p->lines[number];
    // It can be after the line, in text that max_lines left out
    index = std::min(index, (int)line.end);
    if (line.start == line.end) return {line.x, number, p->rtl};

    const bool at_end = index == line.end;
    const bool before = at_end || (upstream && index > line.start);
    Grapheme g;
    if (!find_grapheme(p, before ? index - 1 : index, &g))
        return {line.x + line.width, number, p->rtl};
    const bool inside = g.start < index && index < g.end && !at_end;
    return {before && !inside ? g.trailing() : g.leading(), number, g.rtl};
}

int kivy_skia_paragraph_hit_test(kivy_skia_paragraph* p, float x, float y,
                                 int* upstream) {
    find_gaps(p);
    *upstream = 0;
    int number = 0;
    while (number + 1 < (int)p->lines.size() && y >= p->lines[number + 1].top)
        number++;
    const kivy_skia_line& line = p->lines[number];
    if (line.start == line.end) return line.start;
    // Far away, a float can't tell the first character from the last
    x = std::clamp(x, line.x - 1e5f, line.x + line.width + 1e5f);

    Grapheme best;
    float distance = std::numeric_limits<float>::infinity();
    const auto look_at = [&](int index, float x) {
        Grapheme g;
        if (index < line.start || index >= line.end ||
            !find_grapheme(p, index, &g))
            return;
        const float d = std::max({g.left - x, x - g.right, 0.f});
        if (d < distance) {
            distance = d;
            best = g;
        }
    };

    // Beside the text, there can be spaces from the start or end of the line
    const float left = line.x, right = line.x + line.width;
    const float outside = std::max({left - x, x - right, 0.f});
    if (outside > 0) {
        look_at(line.start, x);
        for (int i = line.visible_end; i < line.end; i++) look_at(i, x);
    }
    if (outside == 0 || distance > outside) {
        // Skia finds the character, or one near it: it can name the wrong side
        // of one that goes to the left, and it doesn't know about ligatures.
        distance = std::numeric_limits<float>::infinity();
        const float inside = std::clamp(x, left, std::max(left, right));
        const int hit = p->has_places(number) ? line.start : p->from_utf16(
            p->skia->getGlyphPositionAtCoordinate(
                inside, p->tops[number] + 0.5f).position);
        for (int i = 0; distance > 0.05f &&
                 (hit - i > line.start || hit + i < line.end); i++) {
            look_at(hit + i, inside);
            look_at(hit - i - 1, inside);
        }
    }
    if (std::isinf(distance)) return line.start;
    if ((x < (best.left + best.right) / 2) != best.rtl) return best.start;

    // After the character. Only say upstream if that makes a difference.
    const int index = std::min(best.end, (int)line.end);
    const kivy_skia_caret after = kivy_skia_paragraph_caret(p, index, 0);
    *upstream = after.line != number ||
                std::fabs(after.x - best.trailing()) > 0.01f;
    return index;
}

int kivy_skia_paragraph_grapheme(kivy_skia_paragraph* p, int index, int* start,
                                 int* end, kivy_skia_box* box) {
    find_gaps(p);
    Grapheme g;
    SkRect rect;
    const bool visible = find_grapheme(p, index, &g, &rect);
    *start = g.start;
    *end = g.end;
    if (!visible) return 0;
    *box = make_box(rect, p->line_of(index), g.rtl);
    return 1;
}

int kivy_skia_paragraph_range(kivy_skia_paragraph* p, int start, int end,
                              kivy_skia_box* boxes, int capacity) {
    find_gaps(p);
    start = std::clamp(start, 0, p->length);
    end = std::clamp(end, 0, p->length);
    if (start >= end) return 0;
    // Whole graphemes
    Grapheme g;
    if (find_grapheme(p, start, &g)) start = g.start;
    if (find_grapheme(p, end - 1, &g)) end = g.end;

    std::vector<kivy_skia_box> found;
    for (int i = p->line_of(start); i < (int)p->lines.size(); i++) {
        const kivy_skia_line& line = p->lines[i];
        if (line.start >= end) break;
        const int from = std::max(start, (int)line.start);
        // The spaces where a line is wrapped have no place on the screen
        const int to = std::min(
            end, (int)(line.hard_break ? line.end : line.visible_end));
        if (from >= to) continue;
        const size_t first = found.size();
        if (p->has_places(i)) {
            SkRect rect;
            for (int at = from; at < to; at = std::max(at + 1, g.end))
                if (find_grapheme(p, at, &g, &rect))
                    found.push_back(make_box(rect, i, g.rtl));
        } else {
            for (const TextBox& text : p->skia->getRectsForRange(
                     p->to_utf16(from), p->to_utf16(to),
                     RectHeightStyle::kTight, RectWidthStyle::kTight))
                found.push_back(make_box(
                    place(p, text.rect, i), i,
                    text.direction == TextDirection::kRtl));
        }
        std::stable_sort(
            found.begin() + first, found.end(),
            [](const kivy_skia_box& a, const kivy_skia_box& b) {
                return a.left < b.left;
            });
        // Skia has a box for each style and font
        size_t last = first;
        for (size_t j = first + 1; j < found.size(); j++) {
            kivy_skia_box& a = found[last];
            const kivy_skia_box& b = found[j];
            if (a.rtl == b.rtl && std::fabs(a.right - b.left) < 0.1f) {
                a.right = b.right;
                a.top = std::min(a.top, b.top);
                a.bottom = std::max(a.bottom, b.bottom);
            } else {
                found[++last] = b;
            }
        }
        if (found.size() > first) found.resize(last + 1);
    }
    std::copy_n(found.begin(), std::min((int)found.size(), capacity), boxes);
    return (int)found.size();
}

void kivy_skia_paragraph_word(kivy_skia_paragraph* p, int index, int* start,
                              int* end) {
    *start = *end = std::clamp(index, 0, p->length);
    if (*start == p->length) return;
    const SkRange<size_t> range = p->skia->getWordBoundary(p->to_utf16(*start));
    *start = p->from_utf16(range.start);
    *end = p->from_utf16(range.end);
}

int kivy_skia_paragraph_placeholders(kivy_skia_paragraph* p,
                                     kivy_skia_box* boxes, int capacity) {
    find_gaps(p);
    int count = 0;
    for (const TextBox& box : p->skia->getRectsForPlaceholders()) {
        const int line = p->line_at(box.rect.centerY());
        SkRect rect = place(p, box.rect, line);
        if (count < (int)p->placeholders.size())
            p->correct(&rect, line, p->placeholders[count]);
        if (count < capacity)
            boxes[count] = make_box(rect, line,
                                    box.direction == TextDirection::kRtl);
        count++;
    }
    return count;
}

void kivy_skia_paragraph_ink(kivy_skia_paragraph* p, float outline_width,
                             kivy_skia_box* boxes) {
    const size_t count = p->lines.size();
    std::vector<SkRect> ink(count, SkRect::MakeEmpty()), glyphs;
    if (p->length > 0) {
        // Not extendedVisit(): its bounds leave out where accents were moved to
        p->skia->visit([&](int line, const Paragraph::VisitorInfo* run) {
            if (!run || run->count == 0) return;
            glyphs.resize(run->count);
            run->font.getBounds({run->glyphs, (size_t)run->count},
                                {glyphs.data(), glyphs.size()}, nullptr);
            const float y = to_pixel(run->origin.fY + p->shift(line));
            // One pixel more, because hinting and smooth edges can go beyond
            // the bounds that the font reports, and so can imitated bold.
            // With CoreText, Skia adds that pixel to the bounds by itself.
#ifdef __APPLE__
            float margin = 0;
#else
            float margin = 1;
#endif
            // The outline goes around the letter's shape without hinting, which
            // can be another pixel larger
            if (outline_width > 0) margin += 1 + outline_width;
            if (run->font.isEmbolden()) margin += run->font.getSize() / 24;
            for (int i = 0; i < run->count; i++)
                if (!glyphs[i].isEmpty())
                    ink[line].join(
                        glyphs[i]
                            .makeOffset(run->origin.fX + run->positions[i].fX,
                                        y + run->positions[i].fY)
                            .makeOutset(margin, margin));
        });
    }
    if (p->has_decoration) {
        LinePainter painter(p, nullptr, false, 0, (int)count - 1, nullptr);
        painter.collect_bars(&ink);
        p->skia->paint(&painter, 0, 0);
    }
    for (size_t i = 0; i < count; i++)
        boxes[i] = make_box(ink[i], (int)i, false);
}
