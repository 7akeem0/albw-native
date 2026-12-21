/* Pure-C layout geometry, typography metrics, and hit-testing for the UI overlay.
 * Zero GL / SDL / libm dependencies so host tests and standalone tools compile cleanly.
 */
#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    UI_BP_COMPACT  = 0, /* narrow / touch-portrait (< 640 dp) */
    UI_BP_HANDHELD = 1, /* Deck / landscape handheld (640..1023 dp or handheld mode) */
    UI_BP_DESKTOP  = 2  /* Desktop 3-column workspace (>= 1024 dp) */
} UiBreakpoint;

typedef enum {
    UI_SEC_FILE = 0,
    UI_SEC_DISPLAY,
    UI_SEC_SCREENS,
    UI_SEC_CONTROLS,
    UI_SEC_SUPPORT,
    UI_SEC_ADVANCED,
    UI_SEC_COUNT
} UiSectionId;

typedef enum {
    UI_ROW_ACTION = 0,
    UI_ROW_TOGGLE,
    UI_ROW_CYCLE,
    UI_ROW_SLIDER,
    UI_ROW_CONFIRM,
    UI_ROW_INFO,
    UI_ROW_RESTART_CYCLE
} UiRowKind;

typedef struct {
    float x, y, w, h;
} UiRect;

typedef struct {
    int fb_w, fb_h;
    float scale;          /* effective pixels per dp */
    float dp_w, dp_h;     /* viewport in dp */
    float body_px;        /* base body text size in px (>= 14) */
    float safe_l, safe_t, safe_r, safe_b; /* safe area insets in px */
    UiBreakpoint bp;
    int has_touch;
} UiMetrics;

#define UI_WRAP_MAX_LINES 16
typedef struct {
    int line_count;
    int start[UI_WRAP_MAX_LINES];
    int len[UI_WRAP_MAX_LINES];
    float width[UI_WRAP_MAX_LINES];
} UiWrapLines;

#ifndef UI_FONT_TYPES_DEFINED
#define UI_FONT_TYPES_DEFINED
typedef struct {
    uint32_t cp;
    float adv;
    float pl, pt, pr, pb;
    float al, at, ar, ab;
} UiGlyph;

typedef struct {
    uint32_t pair;
    float kern;
} UiKern;
#endif

#define UI_MAX_VISIBLE_ROWS 128   /* all sections combined (~90 rows) for full settings search */

typedef struct {
    UiRowKind kind;
    int enabled;
    int modified;
    int armed;       /* inline Confirm / Cancel active */
    int has_slider;
    int has_stepper;
    float slider_t;  /* 0..1 */
} UiRowSpec;

typedef struct {
    UiRect row;
    UiRect label;
    UiRect value_pill;
    UiRect dec_btn;
    UiRect inc_btn;
    UiRect slider_track;
    UiRect reset_btn;
    UiRect confirm_btn;
    UiRect cancel_btn;
    int active;
    UiRowSpec spec;
} UiRowLayout;

typedef struct {
    UiMetrics m;
    UiRect outer;
    UiRect header;
    UiRect close_btn;
    UiRect rail;
    UiRect tabs_bar;
    UiRect section_tab[UI_SEC_COUNT];
    UiRect body;
    UiRect body_clip;
    UiRect scrollbar_track;
    UiRect scrollbar_thumb;
    UiRect inspector;
    UiRect preview_card;
    UiRect preview_top_frame;
    UiRect preview_bot_frame;
    UiRect preview_note;
    UiRect detail_card;
    UiRect footer;

    int section_count;
    int row_count;
    float row_h;
    float row_gap;
    float scroll_y;
    float max_scroll_y;
    float total_content_h;
    int top_shown;       /* 1 if top 3DS screen appears in live preview */
    int bot_shown;       /* 1 if bottom 3DS screen appears in live preview */
    UiRowLayout rows[UI_MAX_VISIBLE_ROWS];
} UiWorkspaceLayout;

typedef enum {
    UI_HIT_NONE = 0,
    UI_HIT_OUTSIDE,
    UI_HIT_CLOSE,
    UI_HIT_SECTION,
    UI_HIT_ROW,
    UI_HIT_ROW_VALUE,
    UI_HIT_ROW_DEC,
    UI_HIT_ROW_INC,
    UI_HIT_ROW_SLIDER,
    UI_HIT_ROW_RESET,
    UI_HIT_ROW_CONFIRM,
    UI_HIT_ROW_CANCEL,
    UI_HIT_PREVIEW,
    UI_HIT_SCROLLBAR,
    UI_HIT_BODY
} UiHitKind;

typedef struct {
    UiHitKind kind;
    int index;       /* section index or row index */
    float slider_t;  /* normalized [0..1] when kind == UI_HIT_ROW_SLIDER */
} UiHitResult;

#define UI_PREVIEW_TOP        1
#define UI_PREVIEW_BOT        2
#define UI_PREVIEW_WIDESCREEN 4

typedef struct {
    int fb_w, fb_h;
    UiRect outer;
    UiRect title;
    UiRect field;
    UiRect keys[68];
    uint16_t key_cp[68];   /* the letter each key types (UTF-16 code unit) */
    int    nkeys;
    UiRect space_btn;
    UiRect del_btn;
    UiRect cancel_btn;
    UiRect ok_btn;
    UiRect lang_btn;       /* switches Latin / Arabic letters; zero size on UI_NE_LATIN */
    UiRect note;           /* UI_NE_NOTE_AR, right of the title; zero size on UI_NE_LATIN */
    UiRect hint;
} UiNeLayout;

/* Name Entry keypads: Latin only (no switch key), Latin or Arabic letters with the switch key */
enum { UI_NE_LATIN, UI_NE_LATIN_SWITCH, UI_NE_ARABIC };
#define UI_NE_TITLE "Enter Name"
/* With the Arabic language (the switch key), right of the title at the hint's size: the game draws an Arabic
 * name only in Arabic (blank in any other language; the save keeps it). The short one is for narrow panels. */
#define UI_NE_NOTE_AR       "Arabic names show only in Arabic"
#define UI_NE_NOTE_AR_SHORT "Shown only in Arabic"
/* Name Entry's legend in its hint line (ui_ne_legend; ui_layout_test checks that one fits the hint at 11 px or
 * more with every controller's button names at every UI scale): %s confirm, cancel and, with the Arabic letters,
 * alt. Each shorter one drops what the panel shows anyway: "Pad:", then the keys (the on-screen OK, Cancel and
 * letter switch buttons stand for Enter, Esc and Tab). With no controller (Xbox names) the keys always fit. */
#define UI_NE_LEGEND        "Enter OK / Esc Cancel   |   Pad: Up/Down letter, Right/%s add, Left/%s del, Start OK"
#define UI_NE_LEGEND_MID    "Enter OK / Esc Cancel  |  Up/Down letter, Right/%s add, Left/%s del, Start OK"
#define UI_NE_LEGEND_PAD    "Up/Down letter, Right/%s add, Left/%s del, Start OK"
#define UI_NE_LEGEND_AR     "Tab Letters   |   Pad: Up/Down letter, Right/%s add, Left/%s del, %s Letters, Start OK"
#define UI_NE_LEGEND_AR_MID "Tab Letters  |  Up/Down letter, Right/%s add, Left/%s del, %s Letters, Start OK"
#define UI_NE_LEGEND_AR_PAD "Up/Down letter, Right/%s add, Left/%s del, %s Letters, Start OK"

/* Font atlas decompression & UTF-8 text measurement */
int ui_lz4_decode_block(const uint8_t *src, int slen, uint8_t *dst, int dst_len);
int ui_font_decompress_rgba(uint8_t *dst_rgba, int dst_bytes);
uint32_t ui_utf8_next_n(const char **p, const char *end);
uint32_t ui_utf8_next(const char **p);
const UiGlyph *ui_font_glyph(uint32_t cp);
float ui_font_kern(uint32_t prev_cp, uint32_t cp);
/* Name Entry's Arabic atlas (menu_font_ar.h): the glyph of an Arabic presentation form, else NULL; the atlas
 * as RGBA8 (MENU_FONT_AR_ATLAS_W x _H) */
const UiGlyph *ui_font_ar_glyph(uint32_t cp);
int ui_font_ar_decompress_rgba(uint8_t *dst_rgba, int dst_bytes);
float ui_font_cap_height_em(void);
float ui_font_line_height_em(void);
float ui_font_tab_adv_em(void);
float ui_text_width(const char *s, float px);
float ui_text_width_n(const char *s, int max_bytes, float px);
void ui_text_wrap(const char *s, float px, float max_w, UiWrapLines *out);
/* One line in max_w: the first of the n strings that fits at px, else the last (the shortest) at the size that
 * fits it, but not below min_px (there it is still cut). Returns its index; *fit_px: the size to draw it at. */
int ui_fit_line(const char *const *s, int n, float px, float min_px, float max_w, float *fit_px);
/* Name Entry's legend (UI_NE_LEGEND*, the _AR ones with the Arabic letters) with the active controller's button
 * names, written to buf: the longest that fits max_w at px (ui_fit_line; the shortest at down to 10 px, else cut).
 * Returns its index (0 the whole legend); *fit_px: the size to draw it at. */
int ui_ne_legend(char *buf, size_t n, int arabic, const char *confirm, const char *cancel, const char *alt,
                 float px, float max_w, float *fit_px);

/* Responsive metrics & workspace geometry */
void ui_compute_metrics(UiMetrics *m, int fb_w, int fb_h,
                        float pixel_density, float display_scale,
                        int ui_scale_pct, int has_touch, int is_handheld,
                        int safe_l, int safe_t, int safe_r, int safe_b);

void ui_workspace_compute(UiWorkspaceLayout *wl, const UiMetrics *m,
                          const UiRowSpec *specs, int row_count,
                          float scroll_y, int preview_mask);

void ui_ne_layout_compute(UiNeLayout *out, const UiMetrics *m);   /* UI_NE_LATIN */
void ui_ne_layout_compute_page(UiNeLayout *out, const UiMetrics *m, int page);

UiHitResult ui_workspace_hit(const UiWorkspaceLayout *wl, float mx, float my);

/* Snap row `row_idx` inside visible body_clip and return updated clamped scroll_y */
float ui_workspace_ensure_visible(const UiWorkspaceLayout *wl, int row_idx, float scroll_y);

#ifdef __cplusplus
}
#endif
