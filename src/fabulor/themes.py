import colorsys
import math
from fabulor.assets import get_asset_path

"""
GROUP 1 — CORE BACKGROUNDS
bg_deep:              The darkest background color. Used for the custom title bar, the background behind the volume overlay, and the status banner at the bottom.
bg_main:              The primary background color for the main window and panels (settings, library, speed, etc.).
bg_sidebar:           The background color for the sliding sidebar on the left.
bg_dropdown:          The background color for lists and dropdown menus (like the chapter list and folder list).
bg_status_banner:     (Optional) The background color for the status banner at the bottom. Fallback: bg_deep, then bg_main.
bg_status_banner_stripe: (Optional) 1 px stripe color on status_banner's top edge. Fallback: accent_dark.
bg_image:             (Optional) A string path (e.g., "img/overlook.png") to set a background image for the cover art area.
panel_opacity_hover:  A float (0.0 to 1.0) defining the transparency of the sidebar and settings panels when interacted with.
undo_hover:           The color used when hovering over the undo button. Fallback: accent.

GROUP 2 — CORE TEXT & ACCENT
text:                 The default color for most labels and UI text.
text_on_light_bg:     (Optional) Used as a fallback for buttons or specific labels placed over light-colored elements.
accent:               The primary interaction color. Used for selected tabs, slider handles (implicitly via fill), and primary buttons.
accent_light:         The color used when hovering over buttons or selecting list items.
accent_dark:          The color used for borders or when a button is actively pressed.

GROUP 3 — PLAYER BUTTONS
button_text:          (Optional) Specific color for text inside buttons. Fallback: text_on_light_bg → text.
button_play:          (Optional) Icon/text color for the play/pause/restart button. Fallback: button_text → text_on_light_bg → text.
button_skip:          (Optional) Icon/text color for the rewind and forward skip buttons. Fallback: button_play.
button_chapter:       (Optional) Icon/text color for the previous and next chapter buttons. Fallback: button_play.
slider_progress:      (Optional) Color for the percentage label that sits on top of the overall progress slider.
button_speed_shimmer:  (Optional) Peak opacity (0.0–1.0) of the diagonal shimmer sweep on the speed button when a new default speed is set via right-click. Lighter button themes may need a higher value so the glint is visible. Fallback: 0.55.
preset_ramp_text_color: (Optional) "#rrggbb" LITERAL text color for every step of the Sleep/Speed/Sprint preset-ramp buttons (see themes.ramp_text_colors) — used exactly as given, no derivation, no per-step contrast adjustment. Checked before preset_ramp_text_hue. Use when a theme needs the text to be a specific, known color rather than one derived toward a hue.
preset_ramp_text_hue: (Optional) "#rrggbb" hue override for the Sleep/Speed/Sprint preset-ramp buttons' text color (see themes.ramp_text_colors). Only the HUE is read — one light/dark direction is chosen for the whole ramp, then saturation/value are computed per step to stay reasonably legible without flipping direction mid-ramp. Use if the derived button_text/accent hue still looks wrong for this theme. Fallback: button_text → text_on_light_bg → text if saturated enough to carry real color, else accent.
preset_ramp_dark_end: (Optional) "#rrggbb" override for the DARK end the Sleep/Speed/Sprint preset-ramp blends FROM (see themes.preset_ramp_rgb). Checked before bg_main. Use if a theme's own bg_main is too close to its accent (in hue or brightness) for the ramp to read as a clear progression even after the brightness-floor boost. Fallback: bg_main.
preset_ramp_bright_end: (Optional) "#rrggbb" override for the BRIGHT end the Sleep/Speed/Sprint preset-ramp blends TOWARD (see themes.preset_ramp_rgb). Checked before accent. Fallback: accent.
preset_ramp_grid_buttons_keep_default: (Optional) bool, default-off. End of chapter/Set (Sleep/Sprint) fold into the ramp's BACKGROUND by default (2026-10-03) — same flat color as the ramp's own brightest step (_resolve_ramp_bright_end), replacing the generic QPushButton rule's gradient/flat-accent style for these two buttons specifically, so they never visually clash with the ramp sitting right next to them (a theme with gradient_accent_start/end previously painted EOC/Set with that gradient while the ramp stayed flat — reported live as discordant on Sunspear/Dorian Gray/Camorr). Set this True to opt a theme OUT of the fold-in and keep the old accent_style behavior (plain gradient or flat accent) instead — used on themes where the gradient on these two buttons was judged to look BETTER than folding in: Gravity's Rainbow, Shade of the Evening, Driftmark.

GROUP 4 — PLAYER SLIDERS
slider_overall_bg:    Background (groove) color of the main book progress bar.
slider_overall_fill:  The filled portion color of the main book progress bar.
slider_chapter_bg:    Background of the chapter-specific progress bar.
slider_chapter_fill:  The filled portion of the chapter-specific progress bar.
slider_vol_bg:        Background of the volume slider.
slider_vol_fill:      The filled portion of the volume slider.
notch_color:          (Optional) The color of chapter markers on the progress bars.
notch_opacity:        (Optional) The transparency (0-255) of chapter markers.

GROUP 5 — CHAPTER DROPDOWN
dropdown_curr_chap:   The color used to highlight the currently playing chapter within the chapter dropdown list.
dropdown_text:        (Optional) Color for text inside the chapter dropdown list.
dropdown_time_text:   (Optional) Color for the duration text inside the chapter dropdown list.
dropdown_expand:      Button color for the chapter list expand/collapse button. Fallback: accent.

GROUP 6 — SIDEBAR
sidebar_text:         (Optional) Color for text and buttons inside the sidebar. Fallback: text.
sidebar_text_hover:   (Optional) Color for text and buttons inside the sidebar when hovered. Fallback: accent.
sidebar_opacity:      A float (0.0 to 1.0) defining how transparent the sidebar is when idle.

GROUP 7 — LIBRARY
library_bg:           The background color for the library book display area. Fallback: #1A1A1A.
library_grid_bg:      Background color for the grid view. Fallback: library_bg.
library_row_one:      Background color for odd rows in 1-per-row and List views. Fallback: library_bg.
library_row_two:      Background color for even rows in 1-per-row and List views. Fallback: library_bg.
library_item_hover_color: Background color for a book item when hovered, and (2026-09-18) also
                          the keyboard-selection highlight in 1-per-row view — the two were
                          unified onto one style/alpha; there is no separate keyboard color key.
library_item_hover_alpha: Opacity (0.0 to 1.0) for the library item hover background (and,
                          as above, 1-per-row's keyboard highlight). Fallback: 0.5.
library_title:        Text color for book titles in the library view.
library_author:       Text color for book authors in the library view.
library_narrator:     Text color for book narrators in the library view.
library_year:         Text color for the year field in 1-per-row view. Fallback: library_narrator.
library_elapsed:      Text color for elapsed time labels in library items.
library_total:        Text color for total duration labels in library items.
library_percentage:   Text color for the progress percentage in library items.
library_slider_bg:    Background color for the progress bar groove in library items.
library_slider_fill:  Fill color for the progress bar in library items.
library_input_bg:     Background color for sort/view dropdowns and the search field in the library. Fallback: bg_dropdown.
library_input_text:   Text color for sort/view dropdowns and the search field in the library. Fallback: text.
search_error_text:    (Optional) Text color for the search field when no results are found. Fallback: #ffaaaa.

GROUP 8 — STATS, BOOK DETAILS AND TAGS
tag_list_text:           (Optional) Color for text inside the tag list. Fallback: text.
tag_list_text_hover:     (Optional) Color of a tag's name in the tag list while its row is lit (mouse or keyboard). No fallback: without it the name keeps its color, as accent_light is hard to read on the lit row in many themes.
session_history_row_one: (Optional) Background color for odd rows in the book detail History tab. Fallback: library_row_one → bg_main.
session_history_row_two: (Optional) Background color for even rows in the book detail History tab. Fallback: library_row_two → bg_main.
## NOT BEING USED YET ## session_history_bg:      (Optional) Background color for the book detail History tab. Fallback: library_bg.
no_listening_cell:       (Optional) Timeline streak grid: fill of a day with no listening. Fallback: accent's hue and saturation, perceived lightness (CIE L*) 35% of the way from bg_main to accent.
regular_streak_cell:     (Optional) Timeline streak grid: fill of a listened day. Fallback: accent.
longest_streak_cell:     (Optional) Timeline streak grid: fill of a day in the longest run. Fallback: regular_streak_cell's hue and saturation, L* 8% of the way from bg_main toward it (a deep shade).
longest_streak_outline:  (Optional) Timeline streak grid: 2px border around each longest-run day. Fallback: accent.
regular_streak_dot:      (Optional) Timeline streak grid: finished-book marker on a listened day. Fallback: regular_streak_cell at half saturation, 20 L* lighter.
longest_streak_dot:      (Optional) Timeline streak grid: finished-book marker on a longest-run day. Fallback: regular_streak_dot.
bookmark_body:           (Optional) Override for the Timeline view-switch bookmark tab's fill color. Fallback: derived from accent (desaturated 35%).
bookmark_icon:           (Optional) Override for the clock/fire icon color on the bookmark tab. Fallback: accent_dark → bg_main.
tassel_cord:             (Optional) Color of the dangling tassel's cord (the bent line from the bookmark to the head). Fallback: tassel_fringe.
tassel_head:             (Optional) Color of the dangling tassel's bound head (the small knot the cord ends in). Fallback: tassel_fringe.
tassel_fringe:           (Optional) Color of the dangling tassel's fringe (the fanned threads below the head). Fallback: accent_light.
stats_carousel_stripe:   (Optional) Background color for the Recently Finished scroll row's edge-scroll arrow sliver (stats_panel.py FinishedScrollRow). Fallback: accent_dark.

GROUP 9 — MISC UI
settings_theme_names_dimmed: Color for theme names in the Settings panel that are currently unselected/dimmed.
focus_marker:         (Optional) Plain base color of the traveling-border-marker keyboard-focus indicator (ui/focus_marker.py), used only where no palette position applies. Fallback: text.
focus_marker_alpha:   (Optional) Opacity (0.0 to 1.0, NOT 0-255) ceiling for the focus marker. Fallback: 1.0.
focus_marker_palette: (Optional) List of 2+ hex colors the traveling-border-marker's rotating sweep walks. Fallback: [accent_light, accent_dark]
focus_marker_tab_palette: (Optional) Same, but ONLY for the marker while it traces a settings TAB. The tab sits on a different background from the buttons (the tab bar, and the selected tab's own accent fill), so a palette that reads well on a button can blend into invisibility there. Fallback: focus_marker_palette — set this only for the themes where the tab actually needs it.
focus_marker_selected_palette: (Optional) Same, but ONLY for the marker while it traces a SELECTED button (any #pattern_button-shaped toggle across Look/Controls/Audio whose "selected" dynamic property is true). A selected button fills with accent, a different backdrop from an unselected button's transparent one, so a palette tuned for the latter can vanish against the former (reported live 2026-09-05: marker plainly visible on an unselected button, barely visible on the selected one, same theme). Fallback: focus_marker_palette — set this only for the themes where the selected state actually needs it.
focus_audio_tab_reset: (Optional) Background of the Audio tab's "Reset to defaults" button while it is ACTIVE — either keyboard-focused or mouse-hovered; both read this one key so they cannot drift. Large filled buttons use a FILL SHIFT instead of the traveling border marker, which is a thin-border affordance and reads as noise on a big surface. Fallback: accent_light.
focus_sleep_disable_btn: (Optional) Same idea as focus_audio_tab_reset, for the Sleep panel's "Disable the sleep timer" button — background while ACTIVE (keyboard-focused or mouse-hovered; both read this one key). A DIFFERENT key, deliberately not unified with focus_audio_tab_reset — see get_sleep_stylesheet's docstring on why this family of reset/destructive buttons is explicitly un-unified across the app. Fallback: accent_light.
focus_folder_list_dot: (Optional) Color of the small keyboard-cursor dot _FolderListItemDelegate paints on the Library folder list's current row (right edge, independent of selection — see that class's docstring for why a dot rather than a fill). Fallback: accent_light.
tags_kbdnav_ring: (Optional) Color of the keyboard-cursor focus ring on the tag detail panel's cover grid (_CoverCanvas) and the color picker's neutral dot (_DotFocusRing — a colored dot's own ring instead matches that dot's own color). Fallback: accent_light.
excluded_scrollbar: (Optional) Background of the Excluded Books popup's scrollbar handle (ui/excluded_books.py). Plain accent blended visually into ExcludedBooksSection's expand arrow directly above it (also accent) — falls back to a derived darkened tint (see _derive_subdued in excluded_books.py; desaturating was tried first and rejected live as muddy) rather than accent itself. Fallback: a darkened accent (same hue/saturation), not accent.
kbdnav_fill_highlight: (Optional) Override for the "fill highlight" keyboard-nav marker style's focused-control background (see config.get_keyboard_marker_style, get_panel_base_stylesheet). Fallback: derived from accent via themes.derive_lighter_accent_rgb (lighten/desaturate). Added 2026-09-08 because no single derivation constant reads well across every theme's accent — some themes' accents are already near-white/high-value, others deeply saturated, so the derived fallback alone can't fit all of them; set this per-theme when the derived color doesn't work.
tab_hover_bg:      Background color for an unselected tab when hovered OR (2026-09-09) when
                    the traveling-marker-vs-fill-highlight keyboard-nav style is set to
                    "fill_highlight" and keyboard focus is genuinely on the tab bar itself —
                    both cases share this one key, deliberately, for visual consistency (see
                    MainWindow._update_focus_marker's kbdnav_tab_focused branch). Shared across
                    every tab bar in the app: get_settings_stylesheet AND get_stats_stylesheet. Fallback: accent.
tab_hover_opacity: Opacity for the above. Fallback: 0.85.
tab_hover_text:    Text color for the above. Fallback: text.
audio_slider_bg: (Optional) Background groove color for the Audio tab's L/R balance and 5 EQ sliders (#balance_slider, #eq_slider_*). Fallback: slider_chapter_bg lightened (+25/255 value, hue/saturation unchanged — see _audio_slider_bg_hex) — reusing slider_chapter_bg verbatim left these small panel sliders nearly invisible against the settings panel background in several themes. Set this per-theme when the derived lighten doesn't fit.
cover_preview_bg:     Background color for book cover previews in the library. Fallback: bg_deep → #000000.

GROUP 10 — PLACEHOLDER COVERS
placeholder_cover:    Color for the Fabulor logo shown in the player cover area when a book has no cover art. Fallback chain: library_narrator → text → #888888.
placeholder_title:    (Optional) Color for the title painted under the no-cover logo in the player. Fallback: placeholder_author lightened and desaturated slightly (themes.derive_placeholder_title_color). Set on low-contrast themes, and on light-background themes where lightening lowers contrast.
placeholder_author:   (Optional) Color for the author line painted under the no-cover logo in the player. Fallback: placeholder_cover's resolved color. Set on themes whose logo color is too dark to read as text.
placeholder_library:  Color for the Fabulor logo shown in library thumbnail grid cells (no-cover books, all four view modes). Fallback chain: placeholder_cover → library_narrator → text → #888888.
placeholder_stats:    Color for the Fabulor logo shown in stats panel book thumbnails (BookDayRow, FinishedBookThumb). Fallback chain: placeholder_cover → library_narrator → text → #888888.
placeholder_tags:     Color for the Fabulor logo shown in tag panel book thumbnails. Fallback chain: placeholder_stats → placeholder_cover → library_narrator → text → #888888.

GROUP 11 — CAROUSEL
carousel_bg:          Fill color for the full-width stripe in the no-book state. Fallback: bg_deep.
carousel_stripe:      Color of the 2px horizontal lines at the top and bottom of the stripe. Fallback: auto-calculated from carousel_bg (lightness-shifted) → accent_light → text.

GROUP 12 — DYNAMIC GRADIENTS
The theme engine supports linear gradients for several components. Define them using these keys:
Prefixes: bg, sidebar, accent, slider_fill
gradient_[prefix]_start: Hex color for the start of the gradient.
gradient_[prefix]_end:   Hex color for the end of the gradient.
gradient_[prefix]_angle: Integer angle in degrees (e.g., 115 or 135).
gradient_bg_split:       (Optional) Float stop position (0.0–1.0) where bg gradient holds before transitioning to the end color.

COVER ART BASED THEME COLORS
These keys are generated dynamically by build_cover_theme() in cover_theme.py and are not set in static theme dicts.
lib_hover:  Background color for library item hover, derived from the dominant cover hue (mid-dark). Used as library_item_hover_color.
chap_fill:  Fill color for the chapter progress bar and library slider, derived from the dominant cover hue (slightly lighter than lib_hover). Used as slider_chapter_fill and library_slider_fill.
"""

THEMES = {
    "Alzabo": {
        "bg_deep":                       "#2B0853",
        "bg_main":                       "#200425",
        "bg_sidebar":                    "#230829",
        "bg_dropdown":                   "#340A0A",
        "panel_opacity_hover":           0.88,
        "undo_hover":                    "#1344B7",
        "text":                          "#C56060",
        "accent":                        "#B41111",
        "accent_light":                  "#9D4F7E",
        "accent_dark":                   "#305674",
        "button_text":                   "#021729",
        "button_play":                   "#460B2F",
        "button_skip":                   "#460B2F",
        "button_chapter":                "#460B2F",
        "slider_progress":               "#DEC9C9",
        "button_speed_shimmer":          0.4,
        "preset_ramp_text_color":        "#F10593",
        "slider_overall_bg":             "#8A0C0C",
        "slider_overall_fill":           "#C71616",
        "slider_chapter_bg":             "#5D053A",
        "slider_chapter_fill":           "#C90B0B",
        "slider_vol_bg":                 "#5D053A",
        "slider_vol_fill":               "#A70606",
        "notch_color":                   "#3DE8EB",
        "notch_opacity":                 110,
        "dropdown_curr_chap":            "#942761",
        "dropdown_time_text":            "#6FA0F9",
        "dropdown_expand":               "#550873",
        "sidebar_text":                  "#C65A5A",
        "sidebar_text_hover":            "#FF0202",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#0D0630",
        "library_grid_bg":               "#04032D",
        "library_row_one":               "#240202",
        "library_row_two":               "#2B0000",
        "library_item_hover_color":      "#CF10BC",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#CA7A7A",
        "library_author":                "#D61F15",
        "library_narrator":              "#9B1205",
        "library_elapsed":               "#BD1616",
        "library_total":                 "#FF0000",
        "library_percentage":            "#FF2F00",
        "library_slider_bg":             "#730202",
        "library_slider_fill":           "#A40A0A",
        "library_input_bg":              "#06263F",
        "library_input_text":            "#D77A60",
        "tag_list_text":                 "#86C6FF",
        "tag_list_text_hover":           "#BD41B1",
        "session_history_row_one":       "#26052B",
        "session_history_row_two":       "#1F0424",
        "no_listening_cell":             "#450606",
        "longest_streak_cell":           "#490449",
        "bookmark_body":                 "#7C1754",
        "bookmark_icon":                 "#1C709D",
        "tassel_head":                   "#B01F78",
        "tassel_fringe":                 "#3593C6",
        "settings_theme_names_dimmed":   "#F5A5A5",
        "focus_marker_palette":         ["#FD0000", "#6D0707"],
        "tab_hover_bg":         "#FF0000",
        "tab_hover_opacity":    0.9,
        "tab_hover_text":       "#150C79",
        "audio_slider_bg":               "#230C49",
        "placeholder_cover":             "#6D1212",
        "placeholder_title":             "#FF5F5F",
        "placeholder_author":            "#EF2727",
        "carousel_bg":                   "#2E184B",
        "carousel_stripe":               "#C31111",
    },
    "Darlington Hall": {
        "bg_deep":                       "#261F6B",
        "bg_main":                       "#3F3794",
        "bg_sidebar":                    "#EDE3D0",
        "bg_dropdown":                   "#DED0B4",
        "panel_opacity_hover":           0.95,
        "text":                          "#FFFEBF",
        "text_on_light_bg":              "#241A0E",
        "accent":                        "#5D55AD",
        "accent_light":                  "#A9764A",
        "accent_dark":                   "#5E3C18",
        "button_text":                   "#FFFEBF",
        "slider_progress":               "#241A0E",
        "slider_overall_bg":             "#DED0B4",
        "slider_overall_fill":           "#A9764A",
        "slider_chapter_bg":             "#DED0B4",
        "slider_chapter_fill":           "#A9764A",
        "slider_vol_bg":                 "#DED0B4",
        "slider_vol_fill":               "#8A5A2E",
        "notch_color":                   "#5E3C18",
        "notch_opacity":                 140,
        "dropdown_curr_chap":            "#A9764A",
        "dropdown_text":                 "#FFFEBF",
        "dropdown_time_text":            "#FFFEBF",
        "sidebar_text":                  "#5E3C18",
        "sidebar_text_hover":            "#8A5A2E",
        "sidebar_opacity":               0.92,
        "library_bg":                    "#F5EDDD",
        "library_grid_bg":               "#F5EDDD",
        "library_row_one":               "#F5EDDD",
        "library_row_two":               "#EAE0C8",
        "library_item_hover_color":      "#8A5A2E",
        "library_item_hover_alpha":      0.16,
        "library_title":                 "#241A0E",
        "library_author":                "#5E3C18",
        "library_narrator":              "#7A6142",
        "library_elapsed":               "#6B5636",
        "library_total":                 "#6B5636",
        "library_percentage":            "#8A5A2E",
        "library_slider_bg":             "#DED0B4",
        "library_slider_fill":           "#8A5A2E",
        "library_input_bg":              "#DED0B4",
        "library_input_text":            "#241A0E",
        "session_history_row_one":       "#F5EDDD",
        "session_history_row_two":       "#EAE0C8",
        "bookmark_body":                 "#C9AF80",
        "bookmark_icon":                 "#5E3C18",
        "tassel_cord":                   "#A9764A",
        "tassel_head":                   "#5E3C18",
        "tassel_fringe":                 "#8A5A2E",
        "settings_theme_names_dimmed":   "#9C8968",
        "focus_marker_palette":         ["#FFFB00", "#540404"],
        "tab_hover_bg":         "#8A5A2E",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#F5EDDD",
        "placeholder_cover":             "#8A5A2E",
        "placeholder_title":             "#FFBC7F",
        "placeholder_author":            "#F49F51",
        "carousel_bg":                   "#DED0B4",
        "carousel_stripe":               "#8A5A2E",
    },
    "Castle Dracula": {
        "bg_deep":                       "#0A0A0A",
        "bg_main":                       "#140606",
        "bg_sidebar":                    "#0A0A0A",
        "bg_dropdown":                   "#1E0A0A",
        "panel_opacity_hover":           0.93,
        "undo_hover":                    "#4A0000",
        "text":                          "#D8C0C0",
        "text_on_light_bg":              "#0A0A0A",
        "accent":                        "#8A0000",
        "accent_light":                  "#B01818",
        "accent_dark":                   "#4A0000",
        "button_text":                   "#1A0A0A",
        "slider_progress":               "#E8D4D4",
        "slider_overall_bg":             "#241010",
        "slider_overall_fill":           "#8A0000",
        "slider_chapter_bg":             "#1E0A0A",
        "slider_chapter_fill":           "#B01818",
        "slider_vol_bg":                 "#1E0A0A",
        "slider_vol_fill":               "#8A0000",
        "notch_color":                   "#B01818",
        "notch_opacity":                 150,
        "dropdown_curr_chap":            "#8A0000",
        "dropdown_text":                 "#D8C0C0",
        "dropdown_time_text":            "#8C6A6A",
        "sidebar_text":                  "#B08A8A",
        "sidebar_text_hover":            "#B01818",
        "sidebar_opacity":               0.72,
        "library_bg":                    "#100505",
        "library_grid_bg":               "#100505",
        "library_row_one":               "#140606",
        "library_row_two":               "#1A0808",
        "library_item_hover_color":      "#8A0000",
        "library_item_hover_alpha":      0.28,
        "library_title":                 "#D8C0C0",
        "library_author":                "#B08A8A",
        "library_narrator":              "#8C6A6A",
        "library_elapsed":               "#785757",
        "library_total":                 "#8C6A6A",
        "library_percentage":            "#B01818",
        "library_slider_bg":             "#241010",
        "library_slider_fill":           "#8A0000",
        "library_input_bg":              "#1E0A0A",
        "library_input_text":            "#D8C0C0",
        "tag_list_text_hover":           "#C7342D",
        "session_history_row_one":       "#140606",
        "session_history_row_two":       "#1A0808",
        "bookmark_body":                 "#6A1414",
        "bookmark_icon":                 "#D8C0C0",
        "tassel_cord":                   "#5A1212",
        "tassel_head":                   "#8A0000",
        "tassel_fringe":                 "#4A0000",
        "settings_theme_names_dimmed":   "#7A5A5A",
        "focus_marker_palette":         ["#FF0000", "#4A0000"],
        "tab_hover_bg":         "#8A0000",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#D8C0C0",
        "placeholder_cover":             "#8A0000",
        "placeholder_title":             "#FF4040",
        "placeholder_author":            "#F20000",
        "carousel_bg":                   "#140606",
        "carousel_stripe":               "#8A0000",
    },
    "The Road": {
        "bg_deep":                       "#101010",
        "bg_main":                       "#1A1A1A",
        "bg_sidebar":                    "#101010",
        "bg_dropdown":                   "#262626",
        "panel_opacity_hover":           0.93,
        "text":                          "#DADAD0",
        "text_on_light_bg":              "#101010",
        "accent":                        "#8F8F87",
        "accent_light":                  "#B0B0A8",
        "accent_dark":                   "#5C5C56",
        "button_text":                   "#141414",
        "slider_progress":               "#DADAD0",
        "slider_overall_bg":             "#262626",
        "slider_overall_fill":           "#8F8F87",
        "slider_chapter_bg":             "#262626",
        "slider_chapter_fill":           "#B0B0A8",
        "slider_vol_bg":                 "#1A1A1A",
        "slider_vol_fill":               "#8F8F87",
        "notch_color":                   "#B0B0A8",
        "notch_opacity":                 130,
        "dropdown_curr_chap":            "#5C5C56",
        "dropdown_text":                 "#C4C4BA",
        "dropdown_time_text":            "#7A7A72",
        "sidebar_text":                  "#9A9A90",
        "sidebar_text_hover":            "#B0B0A8",
        "sidebar_opacity":               0.78,
        "library_bg":                    "#161616",
        "library_grid_bg":               "#161616",
        "library_row_one":               "#161616",
        "library_row_two":               "#1E1E1E",
        "library_item_hover_color":      "#8F8F87",
        "library_item_hover_alpha":      0.16,
        "library_title":                 "#C4C4BA",
        "library_author":                "#9A9A90",
        "library_narrator":              "#767268",
        "library_elapsed":               "#7A7A72",
        "library_total":                 "#7A7A72",
        "library_percentage":            "#8F8F87",
        "library_slider_bg":             "#262626",
        "library_slider_fill":           "#8F8F87",
        "library_input_bg":              "#1E1E1E",
        "library_input_text":            "#C4C4BA",
        "session_history_row_one":       "#181818",
        "session_history_row_two":       "#121212",
        "no_listening_cell":             "#333330",
        "longest_streak_cell":           "#53534E",
        "regular_streak_dot":            "#C7C7BD",
        "bookmark_body":                 "#4A4A44",
        "bookmark_icon":                 "#B0B0A8",
        "tassel_cord":                   "#5C5C56",
        "tassel_head":                   "#3A3A36",
        "tassel_fringe":                 "#6E6E66",
        "settings_theme_names_dimmed":   "#6E6E66",
        "tab_hover_bg":         "#8F8F87",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#141414",
        "placeholder_cover":             "#7A7A72",
        "carousel_bg":                   "#141414",
        "carousel_stripe":               "#5C5C56",
    },
    "Rivendell": {
        "bg_deep":                       "#C4CECE",
        "bg_main":                       "#D6DEDC",
        "bg_sidebar":                    "#C4CECE",
        "bg_dropdown":                   "#AEBAB8",
        "panel_opacity_hover":           0.95,
        "text":                          "#141E1C",
        "text_on_light_bg":              "#141E1C",
        "accent":                        "#2E7A6A",
        "accent_light":                  "#4A9C88",
        "accent_dark":                   "#11775F",
        "button_text":                   "#141A19",
        "slider_progress":               "#141E1C",
        "preset_ramp_text_color":        "#20310A",
        "preset_ramp_dark_end":          "#19725E",
        "preset_ramp_bright_end":        "#71B1A1",
        "slider_overall_bg":             "#AEBAB8",
        "slider_overall_fill":           "#2E7A6A",
        "slider_chapter_bg":             "#AEBAB8",
        "slider_chapter_fill":           "#4A9C88",
        "slider_vol_bg":                 "#AEBAB8",
        "slider_vol_fill":               "#2E7A6A",
        "notch_color":                   "#1C5648",
        "notch_opacity":                 140,
        "dropdown_curr_chap":            "#4A9C88",
        "dropdown_text":                 "#141E1C",
        "dropdown_time_text":            "#4A5654",
        "sidebar_text":                  "#1C5648",
        "sidebar_text_hover":            "#2E7A6A",
        "sidebar_opacity":               0.9,
        "library_bg":                    "#D6DEDC",
        "library_grid_bg":               "#D6DEDC",
        "library_row_one":               "#D6DEDC",
        "library_row_two":               "#CADAD6",
        "library_item_hover_color":      "#2E7A6A",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#141E1C",
        "library_author":                "#1C5648",
        "library_narrator":              "#4A5654",
        "library_elapsed":               "#4A5654",
        "library_total":                 "#4A5654",
        "library_percentage":            "#2E7A6A",
        "library_slider_bg":             "#AEBAB8",
        "library_slider_fill":           "#2E7A6A",
        "library_input_bg":              "#AEBAB8",
        "library_input_text":            "#141E1C",
        "session_history_row_one":       "#D6DEDC",
        "session_history_row_two":       "#CADAD6",
        "no_listening_cell":             "#C1D1CD",
        "regular_streak_cell":           "#2E7A6A",
        "longest_streak_cell":           "#478778",
        "longest_streak_outline":        "#A5CF92",
        "regular_streak_dot":            "#5ECCB1",
        "bookmark_body":                 "#8CB0A8",
        "bookmark_icon":                 "#141E1C",
        "tassel_cord":                   "#4A9C88",
        "tassel_head":                   "#1C5648",
        "tassel_fringe":                 "#2E7A6A",
        "settings_theme_names_dimmed":   "#6E7A78",
        "focus_marker_palette":         ["#FFFB00", "#540404"],
        "tab_hover_bg":         "#2E7A6A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#D6DEDC",
        "placeholder_cover":             "#2E7A6A",
        "placeholder_title":             "#346258",
        "carousel_bg":                   "#AEBAB8",
        "carousel_stripe":               "#2E7A6A",
    },
    "Anomander": {
        "bg_deep":                       "#000000",
        "bg_main":                       "#000000",
        "bg_sidebar":                    "#000000",
        "bg_dropdown":                   "#080808",
        "panel_opacity_hover":           0.9,
        "undo_hover":                    "#404040",
        "text":                          "#FFFFFF",
        "accent":                        "#FFFFFF",
        "accent_light":                  "#E0E0E0",
        "accent_dark":                   "#C9A434",
        "button_text":                   "#000000",
        "slider_progress":               "#FFBF00",
        "slider_overall_bg":             "#1A1A1A",
        "slider_overall_fill":           "#FFFFFF",
        "slider_chapter_bg":             "#111111",
        "slider_chapter_fill":           "#FFFFFF",
        "slider_vol_bg":                 "#000000",
        "slider_vol_fill":               "#FFFFFF",
        "dropdown_curr_chap":            "#DB9B23",
        "sidebar_text_hover":            "#FFBF00",
        "sidebar_opacity":               0.8,
        "library_row_one":               "#000000",
        "library_row_two":               "#0C0C0C",
        "library_item_hover_alpha":      0.15,
        "tag_list_text_hover":           "#FFBF00",
        "session_history_row_one":       "#201F1F",
        "session_history_row_two":       "#161616",
        "no_listening_cell":             "#2F2F2F",
        "longest_streak_cell":           "#FFC518",
        "regular_streak_dot":            "#000000",
        "tassel_fringe":                 "#FFBF00",
        "settings_theme_names_dimmed":   "#FFA807",
        "focus_marker_palette":         ["#FF0000", "#FFFFFF"],
        "tab_hover_text":       "#000000",
        "placeholder_cover":             "#FFBF00",
        "placeholder_title":             "#FFFFFF",
        "carousel_bg":                   "#241203",
        "carousel_stripe":               "#B07E09",
    },
    "Area X": {
        "bg_deep":                       "#0A0F0A",
        "bg_main":                       "#0F1A0F",
        "bg_sidebar":                    "#0A0F0A",
        "bg_dropdown":                   "#1A2A1A",
        "panel_opacity_hover":           0.93,
        "text":                          "#D0F0D8",
        "text_on_light_bg":              "#0A0F0A",
        "accent":                        "#2EAA4A",
        "accent_light":                  "#3AC45A",
        "accent_dark":                   "#1A6A2A",
        "button_text":                   "#173417",
        "slider_progress":               "#D0F0D8",
        "slider_overall_bg":             "#1A2A1A",
        "slider_overall_fill":           "#2EAA4A",
        "slider_chapter_bg":             "#1A2A1A",
        "slider_chapter_fill":           "#3AC45A",
        "slider_vol_bg":                 "#1A2A1A",
        "slider_vol_fill":               "#2EAA4A",
        "notch_color":                   "#3AC45A",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#27AB45",
        "dropdown_text":                 "#99F9B1",
        "dropdown_time_text":            "#53EF78",
        "sidebar_text":                  "#31C854",
        "sidebar_text_hover":            "#55F57D",
        "sidebar_opacity":               0.82,
        "library_bg":                    "#0F1A0F",
        "library_grid_bg":               "#0F1A0F",
        "library_row_one":               "#0F1A0F",
        "library_row_two":               "#122212",
        "library_item_hover_color":      "#2EAA4A",
        "library_item_hover_alpha":      0.18,
        "library_title":                 "#ECEDAC",
        "library_author":                "#96E6AA",
        "library_narrator":              "#6A947A",
        "library_elapsed":               "#2EAA4A",
        "library_total":                 "#2EAA4A",
        "library_percentage":            "#7EC181",
        "library_slider_bg":             "#1A2A1A",
        "library_slider_fill":           "#2EAA4A",
        "library_input_bg":              "#1A2A1A",
        "library_input_text":            "#B4EEC3",
        "tag_list_text_hover":           "#55F57D",
        "session_history_row_one":       "#132013",
        "session_history_row_two":       "#0E190E",
        "no_listening_cell":             "#322F2F",
        "longest_streak_cell":           "#46035A",
        "regular_streak_dot":            "#83F19C",
        "bookmark_body":                 "#14B414",
        "bookmark_icon":                 "#105620",
        "tassel_cord":                   "#19FFCD",
        "tassel_head":                   "#A2FB13",
        "tassel_fringe":                 "#13FB49",
        "settings_theme_names_dimmed":   "#9EC59E",
        "focus_marker_palette":         ["#FFFB00", "#278103"],
        "tab_hover_bg":         "#2EAA4A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#0A0F0A",
        "placeholder_cover":             "#49DC6C",
    },
    "Blindsight": {
        "bg_deep":                       "#0A0A0A",
        "bg_main":                       "#141414",
        "bg_sidebar":                    "#0A0A0A",
        "bg_dropdown":                   "#1E1E1E",
        "panel_opacity_hover":           0.93,
        "text":                          "#9AB8C2",
        "text_on_light_bg":              "#0A0A0A",
        "accent":                        "#3A6A8A",
        "accent_light":                  "#5A8AAA",
        "accent_dark":                   "#1A4A6A",
        "button_text":                   "#0A0A0A",
        "slider_progress":               "#C4DFDE",
        "preset_ramp_text_color":        "#7BAABE",
        "slider_overall_bg":             "#2A2A2A",
        "slider_overall_fill":           "#3A6A8A",
        "slider_chapter_bg":             "#2A2A2A",
        "slider_chapter_fill":           "#5A8AAA",
        "slider_vol_bg":                 "#2A2A2A",
        "slider_vol_fill":               "#3A6A8A",
        "notch_color":                   "#5A8AAA",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#376482",
        "dropdown_text":                 "#7AC6DD",
        "dropdown_time_text":            "#7AC6DD",
        "sidebar_text":                  "#6F95AD",
        "sidebar_text_hover":            "#7AC6DD",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#141414",
        "library_grid_bg":               "#141414",
        "library_row_one":               "#141414",
        "library_row_two":               "#1C1C1C",
        "library_item_hover_color":      "#005289",
        "library_item_hover_alpha":      0.25,
        "library_title":                 "#6E9E9E",
        "library_author":                "#76A1A1",
        "library_narrator":              "#A8A898",
        "library_elapsed":               "#A8A898",
        "library_total":                 "#A8A898",
        "library_percentage":            "#6E9E9E",
        "library_slider_bg":             "#2A2A2A",
        "library_slider_fill":           "#3A6A8A",
        "library_input_bg":              "#080722",
        "library_input_text":            "#64AAC3",
        "session_history_row_one":       "#141212",
        "session_history_row_two":       "#0A0A0A",
        "longest_streak_cell":           "#010132",
        "regular_streak_dot":            "#74A3C2",
        "bookmark_body":                 "#3A6A8A",
        "tassel_cord":                   "#5A8AAA",
        "tassel_head":                   "#4C2566",
        "tassel_fringe":                 "#7D90B6",
        "settings_theme_names_dimmed":   "#97B6C9",
        "focus_marker_palette":         ["#00FFDD", "#120381"],
        "tab_hover_bg":         "#4A7A9A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#E8E8E0",
        "placeholder_cover":             "#3A6A8A",
        "placeholder_library":           "#5397C4",
        "placeholder_stats":             "#5397C4",
        "placeholder_tags":              "#5397C4",
        "carousel_stripe":               "#73BFC7",
    },    
    "Blood Meridian": {
        "bg_deep":                       "#502914",
        "bg_main":                       "#4A2F1F",
        "bg_sidebar":                    "#3C1F10",
        "bg_dropdown":                   "#4A2F1F",
        "panel_opacity_hover":           0.91,
        "text":                          "#F5E6D3",
        "accent":                        "#C10808",
        "accent_light":                  "#BA6767",
        "accent_dark":                   "#CD3F3F",
        "button_text":                   "#EFB1B1",
        "button_play":                   "#F31A1A",
        "preset_ramp_dark_end":          "#490E05",
        "preset_ramp_bright_end":        "#AC2B2B",
        "slider_overall_bg":             "#5A3F2F",
        "slider_overall_fill":           "#8B0000",
        "slider_chapter_bg":             "#3A2316",
        "slider_chapter_fill":           "#7A0000",
        "slider_vol_bg":                 "#2F1A0F",
        "slider_vol_fill":               "#8B0000",
        "dropdown_curr_chap":            "#8B0000",
        "sidebar_text_hover":            "#A52A2A",
        "sidebar_opacity":               0.72,
        "library_bg":                    "#350808",
        "library_grid_bg":               "#300505",
        "library_row_one":               "#340303",
        "library_row_two":               "#2A0303",
        "library_item_hover_color":      "#B0B667",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#FF0000",
        "library_author":                "#D05353",
        "library_narrator":              "#C27D7D",
        "library_elapsed":               "#C4A35B",
        "library_total":                 "#C4A35B",
        "library_percentage":            "#AA832E",
        "library_slider_bg":             "#1A2A1A",
        "library_slider_fill":           "#AA2E2E",
        "library_input_bg":              "#1A2A1A",
        "library_input_text":            "#E79E8A",
        "tag_list_text_hover":           "#F49B9A",
        "session_history_row_one":       "#3F271A",
        "session_history_row_two":       "#4F2813",
        "longest_streak_cell":           "#6E0608",
        "regular_streak_dot":            "#E14F4F",
        "bookmark_body":                 "#A52A2A",
        "tassel_fringe":                 "#E51717",
        "settings_theme_names_dimmed":   "#E47575",
        "focus_marker_palette":         ["#FF0000", "#511356"],
        "placeholder_cover":             "#480505",
        "placeholder_title":             "#D33F3F",
        "placeholder_author":            "#BA1A1A",
        "placeholder_library":           "#A71F1F",
        "placeholder_stats":             "#B3593E",
        "placeholder_tags":              "#B3593E",
        "carousel_bg":                   "#3C1111",
    },
    "Blue Moranth": {
        "bg_deep":                       "#001219",
        "bg_main":                       "#001B2E",
        "bg_sidebar":                    "#001219",
        "bg_dropdown":                   "#001B2E",
        "panel_opacity_hover":           0.95,
        "text":                          "#B9EFEE",
        "accent":                        "#3C7BE0",
        "accent_light":                  "#29E442",
        "accent_dark":                   "#00A32A",
        "slider_progress":               "#F8FAFA",
        "preset_ramp_text_color":        "#AAFFB5",
        "slider_overall_bg":             "#003547",
        "slider_overall_fill":           "#39FF14",
        "slider_chapter_bg":             "#002A38",
        "slider_chapter_fill":           "#3CA4E0",
        "slider_vol_bg":                 "#3CA4E0",
        "slider_vol_fill":               "#39FF14",
        "dropdown_curr_chap":            "#227AED",
        "dropdown_time_text":            "#95AEDC",
        "sidebar_text_hover":            "#7CFF8A",
        "sidebar_opacity":               0.9,
        "library_bg":                    "#11064A",
        "library_row_one":               "#0E0442",
        "library_row_two":               "#0A032A",
        "library_item_hover_color":      "#1049CF",
        "library_item_hover_alpha":      0.24,
        "library_title":                 "#3EA5EA",
        "library_author":                "#10D742",
        "library_narrator":              "#9CC7A7", 
        "library_elapsed":               "#A2BDA9",
        "library_total":                 "#ACC1B1",
        "library_percentage":            "#4FC1C9",
        "library_slider_bg":             "#0A032A",
        "library_slider_fill":           "#10D742",
        "tag_list_text_hover":           "#7CFF8A",
        "session_history_row_one":       "#001F34",
        "session_history_row_two":       "#001A2D",
        "regular_streak_dot":            "#A1FDE1",
        "bookmark_icon":                 "#3C7BE0",
        "tassel_cord":                   "#3328FF",
        "tassel_head":                   "#2A0664",
        "tassel_fringe":                 "#39FF14",
        "settings_theme_names_dimmed":   "#8DCECF",
        "focus_marker_palette":         ["#8EFF74", "#18630C"],
        "placeholder_title":             "#478AF5",
        "placeholder_author":            "#00B202",
        "placeholder_library":           "#39FF14",
    },
    "Camorr": {
        "bg_deep":                       "#0F1419",
        "bg_main":                       "#1A1F24",
        "bg_sidebar":                    "#032516",
        "bg_dropdown":                   "#1A1F24",
        "panel_opacity_hover":           0.88,
        "text":                          "#B1EBAF",
        "accent":                        "#00A98B",
        "accent_light":                  "#00D4B3",
        "accent_dark":                   "#006F5A",
        "slider_progress":               "#C1F4BF",
        "preset_ramp_dark_end":          "#193C35",
        "preset_ramp_bright_end":        "#4DA895",
        "slider_overall_bg":             "#2A2F34",
        "slider_overall_fill":           "#00A98B",
        "slider_chapter_bg":             "#222A32",
        "slider_chapter_fill":           "#008B6F",
        "slider_vol_bg":                 "#0F1419",
        "slider_vol_fill":               "#00A98B",
        "dropdown_curr_chap":            "#00A98B",
        "sidebar_text_hover":            "#00D4B3",
        "sidebar_opacity":               0.65,
        "library_row_one":               "#012D20",
        "library_row_two":               "#082A03",
        "library_item_hover_color":      "#00A98B",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#BEE6DF",
        "library_author":                "#B1EBAF",
        "library_narrator":              "#A9ACA9",
        "library_percentage":            "#5FFD0A",
        "tag_list_text_hover":           "#00D4B3",
        "session_history_row_one":       "#1F242A",
        "session_history_row_two":       "#191E23",
        "no_listening_cell":             "#005445",
        "longest_streak_cell":           "#043818",
        "longest_streak_outline":        "#00A98B",
        "regular_streak_dot":            "#A1FDE1",
        "bookmark_body":                 "#00A98B",
        "bookmark_icon":                 "#00D4B3",
        "tassel_cord":                   "#055B4E",
        "tassel_head":                   "#CBCC83",
        "tassel_fringe":                 "#00D4B3",
        "settings_theme_names_dimmed":   "#81E7E0",
        "focus_marker_palette":         ["#E6FF76", "#2A8F6B"],
        "placeholder_cover":             "#66D3AD",
        "placeholder_library":           "#66D3AD",
        "carousel_bg":                   "#0F1910",
        "carousel_stripe":               "#00A98B",
    },
    "Cerulean Sea": {
        "bg_deep":                        "#181C20",
        "bg_main":                       "#22262C",
        "bg_sidebar":                    "#181C20",
        "bg_dropdown":                   "#2E323A",
        "panel_opacity_hover":           0.92,
        "text":                          "#BDC6D4",
        "text_on_light_bg":              "#181C20",
        "accent":                        "#5AACCC",
        "accent_light":                  "#7AC0DE",
        "accent_dark":                   "#3A7288",
        "button_text":                   "#181C20",
        "slider_progress":               "#DCE0E6",
        "slider_overall_bg":             "#2E323A",
        "slider_overall_fill":           "#5AACCC",
        "slider_chapter_bg":             "#2E323A",
        "slider_chapter_fill":           "#7AC0DE",
        "slider_vol_bg":                 "#2E323A",
        "slider_vol_fill":               "#5AACCC",
        "notch_color":                   "#7AC0DE",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#3C809E",
        "dropdown_text":                 "#DCE0E6",
        "dropdown_time_text":            "#87AEEA",
        "sidebar_text":                  "#5AACCC",
        "sidebar_text_hover":            "#B3C2D7",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#22262C",
        "library_grid_bg":               "#22262C",
        "library_row_one":               "#22262C",
        "library_row_two":               "#282C34",
        "library_item_hover_color":      "#5AACCC",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#B7CBE0",
        "library_author":                "#94AFD0",
        "library_narrator":              "#999FA7",
        "library_elapsed":               "#818E9F",
        "library_total":                 "#A8B0BA",
        "library_percentage":            "#5AACCC",
        "library_slider_bg":             "#2E323A",
        "library_slider_fill":           "#5AACCC",
        "library_input_bg":              "#2E323A",
        "library_input_text":            "#E8ECF0",
        "tag_list_text_hover":           "#5EBBE1",
        "session_history_row_one":       "#272C32",
        "session_history_row_two":       "#21252B",
        "no_listening_cell":             "#284E5C",
        "longest_streak_cell":           "#60036A",
        "regular_streak_dot":            "#38F2FF",
        "bookmark_body":                 "#52C8F7",
        "tassel_head":                   "#57148E",
        "tassel_fringe":                 "#7E6FEF",
        "settings_theme_names_dimmed":   "#6495AE",
        "focus_marker_palette":         ["#0AFFEF", "#808F2A"],
        "tab_hover_bg":         "#5AACCC",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#181C20",
        "placeholder_cover":             "#5AACCC",
        "carousel_stripe":               "#1D93B4",
    },
    "Chatsubo": {
        "bg_deep":                       "#0D001A",
        "bg_main":                       "#1A002E",
        "bg_sidebar":                    "#0D001A",
        "bg_dropdown":                   "#1A1A1A",
        "panel_opacity_hover":           0.9,
        "undo_hover":                    "#12C6D6",
        "text":                          "#C4FFEA",
        "accent":                        "#FF00FF",
        "accent_light":                  "#FF33FF",
        "accent_dark":                   "#CC00CC",
        "slider_progress":               "#FFFCCF",
        "preset_ramp_text_color":        "#000000",
        "slider_overall_bg":             "#4B035D",
        "slider_overall_fill":           "#FF00FF",
        "slider_chapter_bg":             "#2A2A2A",
        "slider_chapter_fill":           "#00FFFF",
        "slider_vol_bg":                 "#0D001A",
        "slider_vol_fill":               "#00FF00",
        "dropdown_curr_chap":            "#FF00FF",
        "dropdown_text":                 "#FFFF00",
        "sidebar_text":                  "#00FFFF",
        "sidebar_text_hover":            "#FF33FF",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#260242",
        "library_row_one":               "#26053F",
        "library_row_two":               "#1A032C",
        "library_item_hover_color":      "#FF66CC",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#00EAFF",
        "library_author":                "#FF00FF",
        "library_narrator":              "#FFFF00",
        "library_elapsed":               "#6CFAFF",
        "library_total":                 "#00C8FF",
        "library_percentage":            "#D97DEC",
        "tag_list_text_hover":           "#FF33FF",
        "no_listening_cell":             "#792179",
        "regular_streak_dot":            "#FFF5C9",
        "longest_streak_dot":            "#38F2FF",
        "bookmark_body":                 "#81FF71",
        "bookmark_icon":                 "#1A839B",
        "tassel_cord":                   "#95B057",
        "tassel_head":                   "#FF00FF",
        "tassel_fringe":                 "#B8EFFA",
        "settings_theme_names_dimmed":   "#00F7FF",
        "focus_marker_palette":         ["#FFFF00", "#A8AF25"],
        "placeholder_cover":             "#FFFF00",
        "placeholder_title":             "#00FFFF",
        "placeholder_library":           "#9DFF00",
        "placeholder_stats":             "#FF00FF",
        "placeholder_tags":              "#00FFEE",
        "carousel_bg":                   "#2F0636",
        "carousel_stripe":               "#F2B54D",
    },
    "Como Agua": {
        "bg_deep":                       "#2F1D15",
        "bg_main":                       "#442416",
        "bg_sidebar":                    "#1A1A1A",
        "bg_dropdown":                   "#343434",
        "panel_opacity_hover":           0.92,
        "text":                          "#D3BCA6",
        "text_on_light_bg":              "#1A1A1A",
        "accent":                        "#6A9A50",
        "accent_light":                  "#8AB86A",
        "accent_dark":                   "#4A6A38",
        "button_text":                   "#2C2F21",
        "slider_progress":               "#F0F0E8",
        "preset_ramp_dark_end":          "#8D1919",
        "slider_overall_bg":             "#5E3A28",
        "slider_overall_fill":           "#6A9A50",
        "slider_chapter_bg":             "#5E3A28",
        "slider_chapter_fill":           "#8AB86A",
        "slider_vol_bg":                 "#5E3A28",
        "slider_vol_fill":               "#885330",
        "notch_color":                   "#8AB86A",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#72955A",
        "dropdown_text":                 "#F0F0E8",
        "sidebar_text":                  "#8AB86A",
        "sidebar_text_hover":            "#D0D0A3",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#311111",
        "library_grid_bg":               "#280E0E",
        "library_row_one":               "#2E0C0C",
        "library_row_two":               "#1D0C0C",
        "library_item_hover_color":      "#55B513",
        "library_item_hover_alpha":      0.24,
        "library_title":                 "#DABB90",
        "library_author":                "#96CA86",
        "library_narrator":              "#989888",
        "library_year":                  "#9DC591",
        "library_elapsed":               "#C0C0A8",
        "library_total":                 "#C0C0A8",
        "library_percentage":            "#6A9A50",
        "library_slider_bg":             "#343434",
        "library_slider_fill":           "#6A9A50",
        "library_input_bg":              "#120D0D",
        "library_input_text":            "#A8CD8F",
        "tag_list_text_hover":           "#8AB86A",
        "session_history_row_one":       "#4A2819",
        "session_history_row_two":       "#3E261C",
        "longest_streak_cell":           "#412929",
        "regular_streak_dot":            "#BEE8A7",
        "bookmark_body":                 "#48A605",
        "bookmark_icon":                 "#ACF07C",
        "tassel_cord":                   "#6A9A50",
        "tassel_head":                   "#2D6210",
        "tassel_fringe":                 "#80871D",
        "settings_theme_names_dimmed":   "#75A963",
        "focus_marker_palette":         ["#FFFF00", "#828815"],
        "tab_hover_bg":         "#8AB86A",
        "tab_hover_opacity":    0.89,
        "tab_hover_text":       "#1A1A1A",
        "placeholder_cover":             "#9B7943",
    },
    "Crimson Guard": {
        "bg_deep":                       "#1A0F1A",
        "bg_main":                       "#2E1A24",
        "bg_sidebar":                    "#1A0F1A",
        "bg_dropdown":                   "#4A2A3A",
        "panel_opacity_hover":           0.92,
        "text":                          "#F2E0E8",
        "accent":                        "#B84A6A",
        "accent_light":                  "#D06A8A",
        "accent_dark":                   "#7A2A4A",
        "slider_progress":               "#FFFEE3",
        "preset_ramp_bright_end":        "#DE6387",
        "slider_overall_bg":             "#4A2A3A",
        "slider_overall_fill":           "#D96A2A",
        "slider_chapter_bg":             "#4A2A3A",
        "slider_chapter_fill":           "#E87A3A",
        "slider_vol_bg":                 "#2E1A24",
        "slider_vol_fill":               "#D96A2A",
        "dropdown_curr_chap":            "#D96A2A",
        "sidebar_text_hover":            "#F19616",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#350808",
        "library_grid_bg":               "#300505",
        "library_row_one":               "#2E1A24",
        "library_row_two":               "#24131A",
        "library_item_hover_color":      "#D1553F",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#ECB3B0",
        "library_author":                "#DE9F3A",
        "library_narrator":              "#D5A37D",
        "library_year":                  "#D5A37D",
        "library_elapsed":               "#F0A9CF",
        "library_total":                 "#F0A9CF",
        "library_percentage":            "#F0A9CF",
        "tag_list_text_hover":           "#D06A8A",
        "session_history_row_one":       "#341E29",
        "session_history_row_two":       "#2D1923",
        "no_listening_cell":             "#522F40",
        "longest_streak_cell":           "#471D2A",
        "regular_streak_dot":            "#E284BE",
        "longest_streak_dot":            "#D87A37",
        "bookmark_body":                 "#D87A37",
        "bookmark_icon":                 "#871133",
        "settings_theme_names_dimmed":   "#D8C0D4",
        "focus_marker_palette":         ["#FFFE69", "#828815"],
        "placeholder_cover":             "#B15F88",
        "placeholder_library":           "#D87A37",
        "carousel_bg":                   "#56275A",
        "carousel_stripe":               "#D06A8A",
    },
    "Dorian Gray": {
        "bg_deep":                       "#222222",
        "bg_main":                       "#333333",
        "bg_sidebar":                    "#222222",
        "bg_dropdown":                   "#333333",
        "panel_opacity_hover":           0.92,
        "undo_hover":                    "#777777",
        "text":                          "#BDB1B1",
        "text_on_light_bg":              "#333333",
        "accent":                        "#BCB8B8",
        "accent_light":                  "#BCB9B9",
        "accent_dark":                   "#A29E9E",
        "button_text":                   "#333333",
        "slider_progress":               "#E0DEDE",
        "preset_ramp_bright_end":        "#A4A2A3",
        "slider_overall_bg":             "#333333",
        "slider_overall_fill":           "#685F5F",
        "slider_chapter_bg":             "#333333",
        "slider_chapter_fill":           "#828282",
        "slider_vol_bg":                 "#333333",
        "slider_vol_fill":               "#D4D4D4",
        "notch_color":                   "#FFF7AD",
        "dropdown_curr_chap":            "#434343",
        "dropdown_text":                 "#D4D4D4",
        "dropdown_time_text":            "#B0AAAA",
        "dropdown_expand":               "#9E9999",
        "sidebar_text":                  "#B7B7B7",
        "sidebar_text_hover":            "#D4D4D4",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#333333",
        "library_row_one":               "#4A4A4A",
        "library_row_two":               "#444444",
        "library_item_hover_color":      "#D4D4D4",
        "library_item_hover_alpha":      0.07,
        "library_title":                 "#D4D4D4",
        "library_author":                "#C4C4C4",
        "library_narrator":              "#B4B4B4",
        "library_elapsed":               "#C4C4C4",
        "library_total":                 "#B4B4B4",
        "library_percentage":            "#D4D4D4",
        "library_slider_bg":             "#333333",
        "library_slider_fill":           "#D4D4D4",
        "library_input_bg":              "#333333",
        "library_input_text":            "#D4D4D4",
        "tag_list_text_hover":           "#FFF7AD",
        "session_history_row_one":       "#2B2B2B",
        "session_history_row_two":       "#292929",
        "no_listening_cell":             "#555555",
        "longest_streak_cell":           "#383737",
        "regular_streak_dot":            "#757373",
        "longest_streak_dot":            "#D4D4D4",
        "tassel_fringe":                 "#E8EED1",
        "settings_theme_names_dimmed":   "#B4B4B4",
        "focus_marker_palette":         ["#F2FF00", "#6D711B"],
        "tab_hover_bg":         "#D4D4D4",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#333333",
        "placeholder_cover":             "#6B6D65",
        "carousel_stripe":               "#6EBBC1",
        "gradient_bg_start":             "#222222",
        "gradient_bg_end":               "#333333",
        "gradient_bg_angle":             135,
        "gradient_accent_start":         "#8D8D8D",
        "gradient_accent_end":           "#686868",
        "gradient_accent_angle":         45,
    },
    "Driftmark": {
        "bg_deep":                       "#0E1A18",
        "bg_main":                       "#142420",
        "bg_sidebar":                    "#0E1A18",
        "bg_dropdown":                   "#1A3028",
        "panel_opacity_hover":           0.92,
        "text":                          "#C0DED6",
        "text_on_light_bg":              "#0E1A18",
        "accent":                        "#5AA898",
        "accent_light":                  "#7AC8B8",
        "accent_dark":                   "#3A7868",
        "button_text":                   "#0E1A18",
        "slider_progress":               "#E8F0EE",
        "preset_ramp_text_color":        "#000000",
        # 2026-10-03: keeps End of chapter/Set painting this gradient instead
        # of folding into the ramp's flat bright-end color — Pryme's own
        # live call, this is one of the themes where the gradient genuinely
        # looks good there. See the theme-key doc block for the full account.
        "preset_ramp_grid_buttons_keep_default": True,
        "slider_overall_bg":             "#1A3028",
        "slider_overall_fill":           "#5AA898",
        "slider_chapter_bg":             "#1A3028",
        "slider_chapter_fill":           "#7AC8B8",
        "slider_vol_bg":                 "#1A3028",
        "slider_vol_fill":               "#5AA898",
        "notch_color":                   "#7AC8B8",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#3F9785",
        "dropdown_text":                 "#CBE9E1",
        "dropdown_time_text":            "#97D9C7",
        "sidebar_text":                  "#E8F0EE",
        "sidebar_text_hover":            "#6AB8A8",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#142420",
        "library_grid_bg":               "#142420",
        "library_row_one":               "#142420",
        "library_row_two":               "#182C28",
        "library_item_hover_color":      "#6AB8A8",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#D5F7D2",
        "library_author":                "#E2E4AE",
        "library_narrator":              "#88A89E",
        "library_elapsed":               "#79A299",
        "library_total":                 "#8DA9A2",
        "library_percentage":            "#A8C8C0",
        "library_slider_bg":             "#384540",
        "library_slider_fill":           "#5AA898",
        "library_input_bg":              "#1A3028",
        "library_input_text":            "#E8F0EE",
        "tag_list_text_hover":           "#78C6B6",
        "session_history_row_one":       "#182A26",
        "session_history_row_two":       "#13231F",
        "no_listening_cell":             "#34574F",
        "longest_streak_cell":           "#472807",
        "regular_streak_dot":            "#E1E3B1",
        "bookmark_body":                 "#F2F5D9",
        "bookmark_icon":                 "#8FB9AF",
        "tassel_head":                   "#B5EC85",
        "settings_theme_names_dimmed":   "#62B29A",
        "focus_marker_palette":         ["#F0FD00", "#186D07"],
        "tab_hover_bg":         "#6AB8A8",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#0E1A18",
        "placeholder_cover":             "#A9D88A",
        "gradient_bg_start":             "#0E1A18",
        "gradient_bg_end":               "#1E3A32",
        "gradient_bg_angle":             135,
        "gradient_accent_start":         "#5AA898",
        "gradient_accent_end":           "#D4AA4A",
        "gradient_accent_angle":         45,
        "gradient_slider_fill_start":    "#5AA898",
        "gradient_slider_fill_end":      "#8AD8C8",
        "gradient_slider_fill_angle":    90,
    },
    "Elphaba": {
        "bg_deep":                       "#0E1E24",
        "bg_main":                       "#183238",
        "bg_sidebar":                    "#0E1E24",
        "bg_dropdown":                   "#14373D",
        "panel_opacity_hover":           0.91,
        "text":                          "#F0F2EA",
        "accent":                        "#4A7A6E",
        "accent_light":                  "#6AAAA0",
        "accent_dark":                   "#2A5248",
        "button_text":                   "#E3EBCD",
        "slider_overall_bg":             "#244A52",
        "slider_overall_fill":           "#5A9A8C",
        "slider_chapter_bg":             "#244A52",
        "slider_chapter_fill":           "#6AAAA0",
        "slider_vol_bg":                 "#183238",
        "slider_vol_fill":               "#5A9A8C",
        "dropdown_curr_chap":            "#47756B",
        "sidebar_text_hover":            "#6AAAA0",
        "sidebar_opacity":               0.83,
        "library_bg":                    "#22262C",
        "library_grid_bg":               "#22262C",
        "library_row_one":               "#222C22",
        "library_row_two":               "#28342A",
        "library_item_hover_color":      "#79AA56",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#D8E0B7",
        "library_author":                "#B3BF54",
        "library_narrator":              "#70AD74",
        "library_elapsed":               "#B7B8AA",
        "library_total":                 "#B7B8AA",
        "library_percentage":            "#8CB7A6",
        "library_slider_bg":             "#313A2E",
        "library_slider_fill":           "#6D9673",
        "library_input_bg":              "#2E3A32",
        "library_input_text":            "#C1E8BA",
        "tag_list_text_hover":           "#B3BF54",
        "session_history_row_one":       "#1B3940",
        "session_history_row_two":       "#183238",
        "no_listening_cell":             "#315249",
        "longest_streak_cell":           "#033C29",
        "regular_streak_dot":            "#BE9A37",
        "bookmark_body":                 "#1D6878",
        "bookmark_icon":                 "#5391D5",
        "tassel_head":                   "#797D3A",
        "settings_theme_names_dimmed":   "#A2C1C8",
        "focus_marker_palette":         ["#F0FD00", "#186D07"],
        "kbdnav_fill_highlight":         "#6D6F48",
        "placeholder_cover":             "#91B392",
    },
    "Emiko": {
        "bg_deep":                       "#0A1F0A",
        "bg_main":                       "#123312",
        "bg_sidebar":                    "#0A1F0A",
        "bg_dropdown":                   "#1F4F1F",
        "panel_opacity_hover":           0.9,
        "undo_hover":                    "#A6A11A",
        "text":                          "#D0FFD0",
        "accent":                        "#2EFF7A",
        "accent_light":                  "#6CFFB0",
        "accent_dark":                   "#1AA652",
        "button_text":                   "#067809",
        "button_play":                   "#F1FD98",
        "slider_progress":               "#FFFFFF",
        "slider_overall_bg":             "#1F4F1F",
        "slider_overall_fill":           "#2EFF7A",
        "slider_chapter_bg":             "#1F4F1F",
        "slider_chapter_fill":           "#4CFF94",
        "slider_vol_bg":                 "#123312",
        "slider_vol_fill":               "#2EFF7A",
        "dropdown_curr_chap":            "#1BD063",
        "dropdown_expand":               "#1BD063",
        "sidebar_text":                  "#91C274",
        "sidebar_text_hover":            "#6CFFB0",
        "sidebar_opacity":               0.82,
        "library_bg":                    "#162C10",
        "library_grid_bg":               "#162C10",
        "library_row_one":               "#16391E",
        "library_row_two":               "#183012",
        "library_item_hover_color":      "#03FF0A",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#99EE93",
        "library_author":                "#38DD22",
        "library_narrator":              "#A6D49C",
        "library_elapsed":               "#67EC69",
        "library_total":                 "#67EC69",
        "library_percentage":            "#E5E39F",
        "library_slider_bg":             "#536F4A",
        "library_slider_fill":           "#2ADD12",
        "library_input_bg":              "#1C3E13",
        "library_input_text":            "#D1D760",
        "tag_list_text_hover":           "#68FCAD",
        "session_history_row_one":       "#143914",
        "session_history_row_two":       "#123212",
        "longest_streak_cell":           "#317000",
        "longest_streak_outline":        "#94EF4F",
        "regular_streak_dot":            "#109408",
        "longest_streak_dot":            "#BC8A58",
        "bookmark_body":                 "#2EFF7A",
        "bookmark_icon":                 "#1AA652",
        "tassel_cord":                   "#1AA652",
        "tassel_head":                   "#BF0AA1",
        "tassel_fringe":                 "#D0FFD0",
        "settings_theme_names_dimmed":   "#38D175",
        "focus_marker_palette":         ["#FFF784", "#0E7B36"],
        "placeholder_cover":             "#88EB88",
        "carousel_bg":                   "#0A1F0A",
        "carousel_stripe":               "#38D175",
    },
    "Eyes of Ibad": {
        "bg_deep":                       "#0A1128",
        "bg_main":                       "#0F1A3A",
        "bg_sidebar":                    "#0A1128",
        "bg_dropdown":                   "#1A2A5A",
        "panel_opacity_hover":           0.94,
        "text":                          "#C4D7F2",
        "accent":                        "#3B6AFF",
        "accent_light":                  "#6B9AFF",
        "accent_dark":                   "#1A3A9A",
        "slider_progress":               "#D5DFED",
        "preset_ramp_text_color":        "#B0C9EC",
        "slider_overall_bg":             "#1A2A5A",
        "slider_overall_fill":           "#3B6AFF",
        "slider_chapter_bg":             "#1A2A5A",
        "slider_chapter_fill":           "#5B8AFF",
        "slider_vol_bg":                 "#0A1128",
        "slider_vol_fill":               "#3B6AFF",
        "dropdown_curr_chap":            "#3534E3",
        "sidebar_text":                  "#6B9AFF",
        "sidebar_text_hover":            "#661DCA",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#141414",
        "library_grid_bg":               "#141414",
        "library_row_one":               "#141414",
        "library_row_two":               "#1C1C1C",
        "library_item_hover_color":      "#0099FF",
        "library_item_hover_alpha":      0.16,
        "library_title":                 "#6B9AFF",
        "library_author":                "#6B9AFF",
        "library_narrator":              "#4776DB",
        "library_year":                  "#B68C44",
        "library_elapsed":               "#6B9AFF",
        "library_total":                 "#8B69DF",
        "library_percentage":            "#4482B6",
        "library_slider_bg":             "#301F86",
        "library_slider_fill":           "#0099FF",
        "library_input_bg":              "#040C2E",
        "library_input_text":            "#9EBAE6",
        "tag_list_text_hover":           "#6B9AFF",
        "session_history_row_one":       "#111D40",
        "session_history_row_two":       "#0F1939",
        "no_listening_cell":             "#203C8C",
        "regular_streak_dot":            "#BDC89B",
        "bookmark_body":                 "#0A19F6",
        "bookmark_icon":                 "#3B6AFF",
        "tassel_cord":                   "#648EAC",
        "tassel_head":                   "#F6710A",
        "tassel_fringe":                 "#6D0E57",
        "settings_theme_names_dimmed":   "#5ED0FB",
        "focus_marker_palette":         ["#84E8FF", "#0E557B"],
        "placeholder_cover":             "#5E85FF",
        "carousel_bg":                   "#0A1128",
        "carousel_stripe":               "#0018F3",
    },
    "Fire and Blood": {
        "bg_deep":                       "#0A0505",
        "bg_main":                       "#0F0A0A",
        "bg_sidebar":                    "#0A0505",
        "bg_dropdown":                   "#1A0A0A",
        "panel_opacity_hover":           0.94,
        "text":                          "#F2D8D8",
        "text_on_light_bg":              "#0A0505",
        "accent":                        "#D42020",
        "accent_light":                  "#E83030",
        "accent_dark":                   "#8A1010",
        "button_text":                   "#0A0505",
        "slider_progress":               "#F2D8D8",
        "slider_overall_bg":             "#1A0A0A",
        "slider_overall_fill":           "#D42020",
        "slider_chapter_bg":             "#1A0A0A",
        "slider_chapter_fill":           "#E83030",
        "slider_vol_bg":                 "#1A0A0A",
        "slider_vol_fill":               "#D42020",
        "notch_color":                   "#E83030",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#C81F1F",
        "dropdown_text":                 "#F2D8D8",
        "dropdown_time_text":            "#FF90B4",
        "sidebar_text":                  "#F2D8D8",
        "sidebar_text_hover":            "#D42020",
        "sidebar_opacity":               0.88,
        "library_bg":                    "#0F0A0A",
        "library_grid_bg":               "#0F0A0A",
        "library_row_one":               "#0F0A0A",
        "library_row_two":               "#140A0A",
        "library_item_hover_color":      "#FF0000",
        "library_item_hover_alpha":      0.33,
        "library_title":                 "#F2D8D8",
        "library_author":                "#FF3939",
        "library_narrator":              "#F2D8D8",
        "library_elapsed":               "#FF4C4C",
        "library_total":                 "#FF4C4C",
        "library_percentage":            "#FF4C4C",
        "library_slider_bg":             "#1A0A0A",
        "library_slider_fill":           "#D42020",
        "library_input_bg":              "#1A0A0A",
        "library_input_text":            "#F2D8D8",
        "tag_list_text_hover":           "#E83030",
        "session_history_row_one":       "#181818",
        "session_history_row_two":       "#131416",
        "longest_streak_cell":           "#000000",
        "regular_streak_dot":            "#FF6262",
        "longest_streak_dot":            "#EC2D2D",
        "bookmark_body":                 "#D42020",
        "tassel_head":                   "#E77934",
        "settings_theme_names_dimmed":   "#CA7E7E",
        "focus_marker_palette":         ["#FF2200", "#6A0808"],
        "tab_hover_bg":         "#D42020",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#F2D8D8",
        "placeholder_cover":             "#D42020",
        "carousel_bg":                   "#4D0008",
        "carousel_stripe":               "#C40015",
        "gradient_bg_start":             "#0A0505",
        "gradient_bg_end":               "#1A0A0F",
        "gradient_bg_angle":             135,
        "gradient_accent_start":         "#D42020",
        "gradient_accent_end":           "#AA1818",
        "gradient_accent_angle":         90,
        "gradient_slider_fill_start":    "#D42020",
        "gradient_slider_fill_end":      "#E83030",
        "gradient_slider_fill_angle":    90,
    },
    "Goldfinch": {
        "bg_deep":                       "#1A0A0A",
        "bg_main":                       "#2A1010",
        "bg_sidebar":                    "#1A0A0A",
        "bg_dropdown":                   "#3A1818",
        "panel_opacity_hover":           0.93,
        "text":                          "#DABB8C",
        "text_on_light_bg":              "#1A0A0A",
        "accent":                        "#E87A2A",
        "accent_light":                  "#F08A3A",
        "accent_dark":                   "#A84A1A",
        "button_text":                   "#1A0A0A",
        "slider_progress":               "#F0E0C8",
        "slider_overall_bg":             "#3A1818",
        "slider_overall_fill":           "#E87A2A",
        "slider_chapter_bg":             "#3A1818",
        "slider_chapter_fill":           "#F08A3A",
        "slider_vol_bg":                 "#3A1818",
        "slider_vol_fill":               "#E87A2A",
        "notch_color":                   "#F08A3A",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#C0580E",
        "dropdown_text":                 "#F7E780",
        "dropdown_time_text":            "#F0E0C8",
        "sidebar_text":                  "#F0E0C8",
        "sidebar_text_hover":            "#D46A1A",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#2A1010",
        "library_grid_bg":               "#2A1010",
        "library_row_one":               "#2A1010",
        "library_row_two":               "#321818",
        "library_item_hover_color":      "#D46A1A",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#FECF88",
        "library_author":                "#D09752",
        "library_narrator":              "#C0A078",
        "library_elapsed":               "#F1C58F",
        "library_total":                 "#F1C58F",
        "library_percentage":            "#E87A2A",
        "library_slider_bg":             "#681B1B",
        "library_slider_fill":           "#E87A2A",
        "library_input_bg":              "#3A1818",
        "library_input_text":            "#F6B95E",
        "search_error_text":             "#FF56F1",
        "tag_list_text_hover":           "#F08A3A",
        "session_history_row_one":       "#301212",
        "session_history_row_two":       "#291010",
        "longest_streak_cell":           "#430B0B",
        "regular_streak_dot":            "#E0D38A",
        "bookmark_body":                 "#6F1111",
        "bookmark_icon":                 "#E87A2A",
        "tassel_cord":                   "#E87A2A",
        "tassel_head":                   "#AE3216",
        "tassel_fringe":                 "#F05B3A",
        "settings_theme_names_dimmed":   "#D15135",
        "focus_marker_palette":         ["#F5670F", "#6A0808"],
        "tab_hover_bg":         "#D46A1A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A0A0A",
        "placeholder_cover":             "#B86332",
    },
    "Gormenghast": {
        "bg_deep":                       "#3B2A24",
        "bg_main":                       "#543D34",
        "bg_sidebar":                    "#3B2A24",
        "bg_dropdown":                   "#5E4338",
        "panel_opacity_hover":           0.92,
        "text":                          "#F0E6D8",
        "accent":                        "#9C6E4E",
        "accent_light":                  "#B88462",
        "accent_dark":                   "#8F694F",
        "slider_progress":               "#F5ECDF",
        "preset_ramp_text_color":        "#D8AC9A",
        "preset_ramp_dark_end":          "#3B2A24",
        "slider_overall_bg":             "#70554A",
        "slider_overall_fill":           "#A57254",
        "slider_chapter_bg":             "#70554A",
        "slider_chapter_fill":           "#B88462",
        "slider_vol_bg":                 "#543D34",
        "slider_vol_fill":               "#A57254",
        "dropdown_curr_chap":            "#9C6E4E",
        "sidebar_text_hover":            "#B88462",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#2A1010",
        "library_grid_bg":               "#2A1010",
        "library_row_one":               "#302A2A",
        "library_row_two":               "#2A2121",
        "library_item_hover_color":      "#D46A1A",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#FECF88",
        "library_author":                "#D09752",
        "library_narrator":              "#C0A078",
        "library_elapsed":               "#F1C58F",
        "library_total":                 "#F1C58F",
        "library_percentage":            "#E87A2A",
        "library_slider_bg":             "#681B1B",
        "library_slider_fill":           "#D88347",
        "library_input_bg":              "#3A1818",
        "library_input_text":            "#F6B95E",
        "search_error_text":             "#FF56F1",
        "tag_list_text_hover":           "#E7B08D",
        "session_history_row_one":       "#47342E",
        "session_history_row_two":       "#402D27",
        "longest_streak_cell":           "#52400B",
        "regular_streak_dot":            "#AD997F",
        "longest_streak_dot":            "#87771A",
        "bookmark_body":                 "#906140",
        "bookmark_icon":                 "#C9906B",
        "tassel_cord":                   "#CF946D",
        "tassel_head":                   "#5E3C24",
        "tassel_fringe":                 "#DFA177",
        "settings_theme_names_dimmed":   "#E4C7B7",
        "focus_marker_palette":         ["#D79B41", "#773232"],
        "placeholder_cover":             "#DFA177",
    },
    "Gravity's Rainbow": {
        "bg_deep":                       "#1A0033",
        "bg_main":                       "#2B0052",
        "bg_sidebar":                    "#1A0033",
        "bg_dropdown":                   "#2B0052",
        "panel_opacity_hover":           0.9,
        "text":                          "#CFECEC",
        "accent":                        "#00FF00",
        "accent_light":                  "#00FFFF",
        "accent_dark":                   "#0000FF",
        "button_text":                   "#156109",
        "button_play":                   "#AD117C",
        "button_skip":                   "#156109",
        "button_chapter":                "#107500",
        "slider_progress":               "#EBE5F7",
        "preset_ramp_bright_end":        "#E4DA42",
        # 2026-10-03: keeps End of chapter/Set at flat accent (#00FF00)
        # instead of folding into preset_ramp_bright_end's #E4DA42 — Pryme's
        # own live call, after confirming it would otherwise fold in cleanly
        # (no special-case needed) but preferring to keep the vivid green
        # there specifically. See the theme-key doc block for the full
        # account, including why this theme was flagged in the first place.
        "preset_ramp_grid_buttons_keep_default": True,
        "slider_overall_bg":             "#4B0082",
        "slider_overall_fill":           "#ED37B3",
        "slider_chapter_bg":             "#330066",
        "slider_chapter_fill":           "#FF7F00",
        "slider_vol_bg":                 "#1A0033",
        "slider_vol_fill":               "#FFFF00",
        "notch_color":                   "#F4D690",
        "dropdown_curr_chap":            "#8B00FF",
        "sidebar_text_hover":            "#00FFFF",
        "sidebar_opacity":               0.77,
        "library_bg":                    "#1A032B",
        "library_grid_bg":               "#26053F",
        "library_row_one":               "#26053F",
        "library_row_two":               "#370B56",
        "library_item_hover_color":      "#DC137B",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#DC137B",
        "library_author":                "#EE62AB",
        "library_narrator":              "#FFFF00",
        "library_year":                  "#BDFFAD",
        "library_elapsed":               "#6CFAFF",
        "library_total":                 "#00C8FF",
        "library_percentage":            "#D97DEC",
        "tag_list_text_hover":           "#00FFFF",
        "session_history_row_one":       "#2E0058",
        "session_history_row_two":       "#2A0051",
        "no_listening_cell":             "#545454",
        "regular_streak_cell":           "#FF63B3",
        "longest_streak_cell":           "#540980",
        "longest_streak_outline":        "#63F1FF",
        "regular_streak_dot":            "#FAFF63",
        "bookmark_body":                 "#1432DD",
        "bookmark_icon":                 "#4E8BE7",
        "tassel_cord":                   "#F2FF4B",
        "tassel_head":                   "#83E054",
        "tassel_fringe":                 "#EC00CB",
        "settings_theme_names_dimmed":   "#E94F4F",
        "placeholder_title":             "#FF00F4",
        "placeholder_author":            "#00E0FF",
        "placeholder_library":           "#00FFF8",
        "carousel_bg":                   "#0E004D",
        "carousel_stripe":               "#FF00FF",
        "gradient_bg_start":             "#D328D3",
        "gradient_bg_end":               "#1900FF",
        "gradient_bg_angle":             115,
    },
    "Hear Me Roar": {
        "bg_deep":                       "#3F1712",
        "bg_main":                       "#A40202",
        "bg_sidebar":                    "#461004",
        "bg_dropdown":                   "#451208",
        "panel_opacity_hover":           0.92,
        "undo_hover":                    "#000000",
        "text":                          "#FDE805",
        "accent":                        "#FDA605",
        "accent_light":                  "#F84949",
        "accent_dark":                   "#A37B14",
        "slider_progress":               "#F6FC99",
        "preset_ramp_text_color":        "#620206",
        "slider_overall_bg":             "#741A06",
        "slider_overall_fill":           "#FDA605",
        "slider_chapter_bg":             "#820D0D",
        "slider_chapter_fill":           "#D60808",
        "slider_vol_bg":                 "#230903",
        "slider_vol_fill":               "#E3B23C",
        "notch_color":                   "#FFFFFF",
        "dropdown_curr_chap":            "#C60C0C",
        "sidebar_text_hover":            "#D60808",
        "sidebar_opacity":               0.8,
        "library_bg":                    "#390606",
        "library_row_one":               "#390606",
        "library_row_two":               "#230303",
        "library_item_hover_color":      "#FF66CC",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#FFBB00",
        "library_author":                "#FF5E00",
        "library_narrator":              "#FFFF00",
        "library_elapsed":               "#DF7C2B",
        "library_total":                 "#FA6B6B",
        "library_percentage":            "#F9B176",
        "library_slider_bg":             "#762222",
        "library_slider_fill":           "#E87A2A",
        "search_error_text":             "#CC0000",
        "session_history_row_one":       "#A31717",
        "session_history_row_two":       "#9E0505",
        "no_listening_cell":             "#DD0000",
        "longest_streak_cell":           "#851C04",
        "regular_streak_dot":            "#FFFFFF",
        "longest_streak_dot":            "#FFFFFF",
        "bookmark_body":                 "#FDA605",
        "bookmark_icon":                 "#A40202",
        "tassel_head":                   "#860404",
        "tassel_fringe":                 "#FF0000",
        "settings_theme_names_dimmed":   "#F47272",
        "focus_marker_palette":         ["#6E2E2C", "#CEC5A4E9"],
        "placeholder_cover":             "#FFF600",
        "placeholder_title":             "#FDC105",
        "placeholder_author":            "#FF0000",
        "placeholder_library":           "#FF0000",
        "placeholder_stats":             "#FDA605",
        "placeholder_tags":              "#FDA605",
        "carousel_bg":                   "#600007",
        "carousel_stripe":               "#FF9619",  
    },
    "Highgarden": {
        "bg_deep":                       "#1A2A1A",
        "bg_main":                       "#2A3E2A",
        "bg_sidebar":                    "#1A2A1A",
        "bg_dropdown":                   "#3A5238",
        "panel_opacity_hover":           0.92,
        "text":                          "#E8F0E0",
        "text_on_light_bg":              "#1A2A1A",
        "accent":                        "#D4A84C",
        "accent_light":                  "#E4B85C",
        "accent_dark":                   "#D4A84C",
        "button_text":                   "#1A2A1A",
        "slider_progress":               "#E8F0E0",
        "preset_ramp_dark_end":          "#3E893A",
        "slider_overall_bg":             "#3A5238",
        "slider_overall_fill":           "#7AAA4C",
        "slider_chapter_bg":             "#3A5238",
        "slider_chapter_fill":           "#8ABA5C",
        "slider_vol_bg":                 "#3A5238",
        "slider_vol_fill":               "#7AAA4C",
        "notch_color":                   "#D4A84C",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#66A02E",
        "dropdown_text":                 "#E8F0E0",
        "dropdown_time_text":            "#F1CB51",
        "sidebar_text":                  "#E8F0E0",
        "sidebar_text_hover":            "#D4A84C",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#2A3E2A",
        "library_grid_bg":               "#2A3E2A",
        "library_row_one":               "#2A3E2A",
        "library_row_two":               "#324632",
        "library_item_hover_color":      "#FF9A03",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#DBEEC8",
        "library_author":                "#B8C8A8",
        "library_narrator":              "#9AB08A",
        "library_elapsed":               "#B8C8A8",
        "library_total":                 "#B8C8A8",
        "library_percentage":            "#7AAA4C",
        "library_slider_bg":             "#3A5238",
        "library_slider_fill":           "#7AAA4C",
        "library_input_bg":              "#3A5238",
        "library_input_text":            "#C7E3AB",
        "session_history_row_one":       "#2E442E",
        "session_history_row_two":       "#293D29",
        "no_listening_cell":             "#6B5426",
        "longest_streak_cell":           "#255F13",
        "regular_streak_dot":            "#416B26",
        "longest_streak_dot":            "#D9D8C7",
        "bookmark_body":                 "#ECE2A6",
        "bookmark_icon":                 "#47A12F",
        "tassel_head":                   "#476A24",
        "tassel_fringe":                 "#A47D2C",
        "settings_theme_names_dimmed":   "#8BB677",
        "focus_marker_palette":         ["#D0FF16", "#089324"],
        "tab_hover_bg":         "#D4A84C",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A2A1A",
        "placeholder_cover":             "#B6DF75",
        "carousel_stripe":               "#D4AA3A",
        "gradient_bg_start":             "#1A2A1A",
        "gradient_bg_end":               "#3E5A3A",
        "gradient_bg_angle":             135,
        "gradient_slider_fill_start":    "#7AAA4C",
        "gradient_slider_fill_end":      "#9ACA6C",
        "gradient_slider_fill_angle":    90,
    },
    "Jade City": {
        "bg_deep":                       "#002E22",
        "bg_main":                       "#003D2E",
        "bg_sidebar":                    "#002E22",
        "bg_dropdown":                   "#003D2E",
        "panel_opacity_hover":           0.9,
        "text":                          "#ECECD6",
        "accent":                        "#00A86B",
        "accent_light":                  "#2ECC71",
        "accent_dark":                   "#007A4D",
        "preset_ramp_text_color":        "#063804",
        "slider_overall_bg":             "#004D3B",
        "slider_overall_fill":           "#00A86B",
        "slider_chapter_bg":             "#003025",
        "slider_chapter_fill":           "#40B58D",
        "slider_vol_bg":                 "#002E22",
        "slider_vol_fill":               "#00A86B",
        "dropdown_curr_chap":            "#00A86B",
        "sidebar_text":                  "#86D1A6",
        "sidebar_text_hover":            "#2ECC71",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#1B2A10",
        "library_grid_bg":               "#112A10",
        "library_row_one":               "#223122",
        "library_row_two":               "#1E271A",
        "library_item_hover_color":      "#03FF0A",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#C9F2B6",
        "library_author":                "#72D052",
        "library_narrator":              "#92C078",
        "library_elapsed":               "#B3F18F",
        "library_total":                 "#A9F18F",
        "library_percentage":            "#79E82A",
        "library_slider_bg":             "#33681B",
        "library_slider_fill":           "#5FE89A",
        "library_input_bg":              "#0C3003",
        "library_input_text":            "#A0F65E",
        "tag_list_text_hover":           "#2ECC71",
        "session_history_row_one":       "#233833",
        "session_history_row_two":       "#1E302C",
        "bookmark_body":                 "#00A86B",
        "bookmark_icon":                 "#1DEA9F",
        "tassel_cord":                   "#38DCA0",
        "tassel_head":                   "#73F2C3",
        "settings_theme_names_dimmed":   "#E1EFD0",
        "placeholder_cover":             "#00A86B",
        "carousel_stripe":               "#C44B17",
    },
    "Melnibonéan": {
        "bg_deep":                       "#2A353C",
        "bg_main":                       "#3E4A52",
        "bg_sidebar":                    "#2A353C",
        "bg_dropdown":                   "#55626B",
        "panel_opacity_hover":           0.9,
        "text":                          "#F0F3F0",
        "accent":                        "#A8C3C6",
        "accent_light":                  "#C2D6D9",
        "accent_dark":                   "#6F868A",
        "slider_progress":               "#F2F5F2",
        "preset_ramp_text_color":        "#0B343A",
        "slider_overall_bg":             "#55626B",
        "slider_overall_fill":           "#8FAAAD",
        "slider_chapter_bg":             "#55626B",
        "slider_chapter_fill":           "#AFC9CC",
        "slider_vol_bg":                 "#3E4A52",
        "slider_vol_fill":               "#8FAAAD",
        "dropdown_curr_chap":            "#8FAAAD",
        "sidebar_text_hover":            "#C2D6D9",
        "sidebar_opacity":               0.82,
        "library_bg":                    "#252222",
        "library_grid_bg":               "#232323",
        "library_row_one":               "#302A2F",
        "library_row_two":               "#2A2129",
        "library_item_hover_color":      "#66FFEC",
        "library_item_hover_alpha":      0.1,
        "library_title":                 "#A9A6A6",
        "library_slider_bg":             "#1A1A1A",
        "library_slider_fill":           "#6A6A6A",
        "library_input_bg":              "#453B54",
        "library_input_text":            "#C6C3C6",
        "session_history_row_one":       "#3A454D",
        "session_history_row_two":       "#343E45",
        "longest_streak_cell":           "#414740",
        "regular_streak_dot":            "#EEEEEE",
        "bookmark_body":                 "#9CD2D8",
        "bookmark_icon":                 "#6A868A",
        "tassel_fringe":                 "#C2F3FA",
        "settings_theme_names_dimmed":   "#7DABB3",
        "placeholder_cover":             "#8FAAAD",
    },
    "Méséglise": {
        "bg_deep":                       "#1E1A24",
        "bg_main":                       "#2C2634",
        "bg_sidebar":                    "#1E1A24",
        "bg_dropdown":                   "#3A3244",
        "panel_opacity_hover":           0.92,
        "undo_hover":                    "#80175B",
        "text":                          "#C895B6",
        "text_on_light_bg":              "#1E1A24",
        "accent":                        "#C496B8",
        "accent_light":                  "#D8AACC",
        "accent_dark":                   "#C47BB1",
        "button_text":                   "#3A3245",
        "button_play":                   "#3A3245",
        "button_skip":                   "#3A3245",
        "button_chapter":                "#3A3245",
        "slider_progress":               "#F5F0F5",
        "preset_ramp_dark_end":          "#38225C",
        "slider_overall_bg":             "#3A3244",
        "slider_overall_fill":           "#DD7AB7",
        "slider_chapter_bg":             "#3A3244",
        "slider_chapter_fill":           "#D8AACC",
        "slider_vol_bg":                 "#3A3244",
        "slider_vol_fill":               "#C496B8",
        "notch_color":                   "#D8AACC",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#AF5F91",
        "dropdown_text":                 "#E8DCE8",
        "dropdown_time_text":            "#F4A0D5",
        "dropdown_expand":               "#AF5F91",
        "sidebar_text":                  "#C496B8",
        "sidebar_text_hover":            "#E8DCE8",
        "sidebar_opacity":               0.6,
        "library_bg":                    "#2C2634",
        "library_grid_bg":               "#2C2634",
        "library_row_one":               "#2C2634",
        "library_row_two":               "#342E3C",
        "library_item_hover_color":      "#A62184",
        "library_item_hover_alpha":      0.23,
        "library_title":                 "#D2CBA6",
        "library_author":                "#C8B0C8",
        "library_narrator":              "#9A869A",
        "library_elapsed":               "#C8B0C8",
        "library_total":                 "#C8B0C8",
        "library_percentage":            "#C496B8",
        "library_slider_bg":             "#3A3244",
        "library_slider_fill":           "#C496B8",
        "library_input_bg":              "#3A3244",
        "library_input_text":            "#F0E8F0",
        "tag_list_text_hover":           "#ECBDE0",
        "session_history_row_one":       "#312B3A",
        "session_history_row_two":       "#2B2533",
        "longest_streak_cell":           "#591048",
        "regular_streak_dot":            "#E6D3B5",
        "bookmark_body":                 "#DD8DA7",
        "bookmark_icon":                 "#5A7085",
        "tassel_cord":                   "#8A6280",
        "tassel_head":                   "#960F6A",
        "tassel_fringe":                 "#AB83A7",
        "settings_theme_names_dimmed":   "#B488B4",
        "focus_marker_palette":         ["#1631FF", "#FF16FB"],
        "tab_hover_bg":         "#C496B8",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1E1A24",
        "placeholder_cover":             "#C47BB1",
        "placeholder_stats":             "#AD80A2",
        "carousel_stripe":               "#CC89B6",
    },
    "Midnight Children": {
        "bg_deep":                       "#0A1228",
        "bg_main":                       "#101A38",
        "bg_sidebar":                    "#0A1228",
        "bg_dropdown":                   "#162248",
        "panel_opacity_hover":           0.92,
        "undo_hover":                    "#23B7D6",
        "text":                          "#EBD6A2",
        "text_on_light_bg":              "#0A1228",
        "accent":                        "#E8943A",
        "accent_light":                  "#F0A84A",
        "accent_dark":                   "#B8681E",
        "button_text":                   "#0A1228",
        "slider_progress":               "#F2F1AF",
        "preset_ramp_dark_end":          "#0A1228",
        "slider_overall_bg":             "#162248",
        "slider_overall_fill":           "#E8943A",
        "slider_chapter_bg":             "#162248",
        "slider_chapter_fill":           "#F0A84A",
        "slider_vol_bg":                 "#162248",
        "slider_vol_fill":               "#E8943A",
        "notch_color":                   "#FBFFAC",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#CE8A31",
        "dropdown_text":                 "#EFEF9B",
        "dropdown_time_text":            "#EFEF9B",
        "sidebar_text":                  "#E0B587",
        "sidebar_text_hover":            "#E97546",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#101A38",
        "library_grid_bg":               "#101A38",
        "library_row_one":               "#101A38",
        "library_row_two":               "#141E40",
        "library_item_hover_color":      "#3F86E2",
        "library_item_hover_alpha":      0.17,
        "library_title":                 "#E9AF1D",
        "library_author":                "#7BA1EE",
        "library_narrator":              "#879AC0",
        "library_year":                  "#C7B294",
        "library_elapsed":               "#A9B5CD",
        "library_total":                 "#A9B5CD",
        "library_percentage":            "#E8943A",
        "library_slider_bg":             "#162248",
        "library_slider_fill":           "#E8943A",
        "library_input_bg":              "#162248",
        "library_input_text":            "#E8ECF4",
        "tag_list_text_hover":           "#F0A84A",
        "session_history_row_one":       "#121D3E",
        "session_history_row_two":       "#101937",
        "no_listening_cell":             "#2C5C2E",
        "longest_streak_cell":           "#0E2451",
        "regular_streak_dot":            "#EDDD89",
        "bookmark_body":                 "#E8943A",
        "bookmark_icon":                 "#223A7B",
        "tassel_head":                   "#223A7B",
        "settings_theme_names_dimmed":   "#C4AB60",
        "focus_marker_palette":          ["#1631FF", "#E97546"],
        "focus_marker_tab_palette":      ["#EFEC61", "#2871F0"],
        "focus_marker_selected_palette": ["#3766C1", "#EDF0BB"],
        "tab_hover_bg":                  "#142496",
        "tab_hover_opacity":             0.85,
        "tab_hover_text":                "#527BF0",
        "placeholder_cover":             "#E8943A",
        "carousel_bg":                   "#0A1228",
        "carousel_stripe":               "#2D1BE6",
        "gradient_bg_start":             "#0A1228",
        "gradient_bg_end":               "#121D3D",
        "gradient_bg_angle":             135,
    },
    "Miss Havisham": {
        "bg_deep":                       "#2E2B33",
        "bg_main":                       "#423E48",
        "bg_sidebar":                    "#2E2B33",
        "bg_dropdown":                   "#4E4759",
        "panel_opacity_hover":           0.93,
        "undo_hover":                    "#857593",
        "text":                          "#ECBEDF",
        "accent":                        "#A89AB5",
        "accent_light":                  "#C2B5CC",
        "accent_dark":                   "#6A607A",
        "button_text":                   "#ECBEDF",
        "button_play":                   "#5A5562",
        "slider_progress":               "#EAEAEA",
        "slider_overall_bg":             "#5A5562",
        "slider_overall_fill":           "#9288A8",
        "slider_chapter_bg":             "#5A5562",
        "slider_chapter_fill":           "#A89AB5",
        "slider_vol_bg":                 "#423E48",
        "slider_vol_fill":               "#9288A8",
        "dropdown_curr_chap":            "#831259",
        "sidebar_text":                  "#CCA7CA",
        "sidebar_text_hover":            "#C47CAC",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#252222",
        "library_grid_bg":               "#2A1010",
        "library_row_one":               "#302A2F",
        "library_row_two":               "#2A2129",
        "library_item_hover_color":      "#C47CAC",
        "library_item_hover_alpha":      0.16,
        "library_title":                 "#DAC4D2",
        "library_input_bg":              "#3A3244",
        "library_input_text":            "#E7CCE7",
        "session_history_row_one":       "#45414A",
        "session_history_row_two":       "#3D3942",
        "no_listening_cell":             "#525252",
        "longest_streak_cell":           "#810B66",
        "regular_streak_dot":            "#E6D3B5",
        "bookmark_body":                 "#BD8EAD",
        "bookmark_icon":                 "#8565A6",
        "tassel_head":                   "#602B93",
        "settings_theme_names_dimmed":   "#BB93B3",
        "focus_marker_palette":         ["#E3B300", "#CF466E"],
        "tags_kbdnav_ring":              "#E7A8D2",
        "placeholder_cover":             "#ECBEDF",
        "placeholder_library":           "#896F81",
    },
    "Not the Only Fruit": {
        "bg_deep":                       "#2C3E50",
        "bg_main":                       "#34495E",
        "bg_sidebar":                    "#2C3E50",
        "bg_dropdown":                   "#34495E",
        "panel_opacity_hover":           0.9,
        "text":                          "#ECF0F1",
        "accent":                        "#E74C3C",
        "accent_light":                  "#F05948",
        "accent_dark":                   "#B02A1B",
        "button_play":                   "#FFC5BE",
        "slider_progress":               "#FEEDEB",
        "preset_ramp_dark_end":          "#150A2A",
        "slider_overall_bg":             "#4A627A",
        "slider_overall_fill":           "#E74C3C",
        "slider_chapter_bg":             "#2B3B4D",
        "slider_chapter_fill":           "#C0392B",
        "slider_vol_bg":                 "#2C3E50",
        "slider_vol_fill":               "#E74C3C",
        "dropdown_curr_chap":            "#E74C3C",
        "sidebar_text_hover":            "#F05948",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#222121",
        "library_item_hover_color":      "#A9A09B",
        "library_item_hover_alpha":      0.17,
        "library_title":                 "#D08B59",
        "library_author":                "#B18E75",
        "library_slider_bg":             "#534843",
        "library_slider_fill":           "#E74C3C",
        "library_input_bg":              "#453B54",
        "library_input_text":            "#C6C3C6",
        "tag_list_text_hover":           "#FF7967",
        "session_history_row_one":       "#304357",
        "session_history_row_two":       "#2B3D4F",
        "no_listening_cell":             "#696969",
        "longest_streak_cell":           "#810B66",
        "regular_streak_dot":            "#F89F44",
        "longest_streak_dot":            "#FF8200",
        "bookmark_body":                 "#F8855E",
        "bookmark_icon":                 "#4C5F70",
        "tassel_head":                   "#AF0C11",
        "settings_theme_names_dimmed":   "#CCF6F9",
        "placeholder_cover":             "#222D38",
        "placeholder_title":             "#AAAAAA",
        "placeholder_author":            "#888888",
        "placeholder_library":           "#F05948",
        "placeholder_stats":             "#B3D5DE",
        "placeholder_tags":              "#EAADA6",
    },
    "Phlegethon": {
        "bg_deep":                       "#4C401A",
        "bg_main":                       "#414035",
        "bg_sidebar":                    "#462828",
        "bg_dropdown":                   "#474234",
        "panel_opacity_hover":           0.9,
        "text":                          "#EBF192",
        "accent":                        "#F6270C",
        "accent_light":                  "#C5B767",
        "accent_dark":                   "#6F868A",
        "button_text":                   "#FFEC81",
        "slider_progress":               "#F6F6BB",
        "preset_ramp_text_color":        "#EFC378",
        "preset_ramp_dark_end":          "#150A2A",
        "slider_overall_bg":             "#6B6855",
        "slider_overall_fill":           "#CEC88F",
        "slider_chapter_bg":             "#5C593F",
        "slider_chapter_fill":           "#C7BC87",
        "slider_vol_bg":                 "#4F523E",
        "slider_vol_fill":               "#EC4C37",
        "dropdown_curr_chap":            "#9E7419",
        "sidebar_text_hover":            "#E3DD34",
        "sidebar_opacity":               0.87,
        "library_bg":                    "#252222",
        "library_grid_bg":               "#232323",
        "library_row_one":               "#2E1C2C",
        "library_row_two":               "#311622",
        "library_item_hover_color":      "#FF6666",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#EC4C37",
        "library_author":                "#C4C36B",
        "library_narrator":              "#9F739F",
        "library_elapsed":               "#CEC88F",
        "library_total":                 "#CEC88F",
        "library_percentage":            "#CEC88F",
        "library_slider_bg":             "#1A1A1A",
        "library_slider_fill":           "#EC4C37",
        "library_input_bg":              "#453B54",
        "library_input_text":            "#C6C3C6",
        "tag_list_text_hover":           "#E1C826",
        "session_history_row_one":       "#3D3C32",
        "session_history_row_two":       "#36352C",
        "longest_streak_cell":           "#651152",
        "regular_streak_dot":            "#F7C48E",
        "longest_streak_dot":            "#FF8200",
        "bookmark_body":                 "#D50F0F",
        "bookmark_icon":                 "#F67676",
        "tassel_fringe":                 "#C5B767",
        "settings_theme_names_dimmed":   "#D8CFA7",
        "placeholder_cover":             "#F74830",
        "carousel_bg":                   "#422424",
        "carousel_stripe":               "#F6270C",
    },
    "Pink Institute": {
        "bg_deep":                       "#1A1428",
        "bg_main":                       "#241E34",
        "bg_sidebar":                    "#1A1428",
        "bg_dropdown":                   "#2E2842",
        "panel_opacity_hover":           0.92,
        "text":                          "#E5C4E5",
        "text_on_light_bg":              "#1A1428",
        "accent":                        "#B85878",
        "accent_light":                  "#D87A98",
        "accent_dark":                   "#783A4A",
        "button_text":                   "#291D4B",
        "slider_progress":               "#E5C4E5",
        "preset_ramp_text_color":        "#1C0B1B",
        "preset_ramp_dark_end":          "#51144B",
        "slider_overall_bg":             "#2E2842",
        "slider_overall_fill":           "#B85878",
        "slider_chapter_bg":             "#2E2842",
        "slider_chapter_fill":           "#D87A98",
        "slider_vol_bg":                 "#2E2842",
        "slider_vol_fill":               "#B85878",
        "notch_color":                   "#D87A98",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#B85878",
        "dropdown_text":                 "#E5C4E5",
        "dropdown_time_text":            "#E5C4E5",
        "sidebar_text":                  "#E5C4E5",
        "sidebar_text_hover":            "#C86A8A",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#241E34",
        "library_grid_bg":               "#241E34",
        "library_row_one":               "#2C243C",
        "library_row_two":               "#241E34",
        "library_item_hover_color":      "#C86A8A",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#EDC4ED",
        "library_author":                "#B8A8C0",
        "library_narrator":              "#8A7898",
        "library_elapsed":               "#9477AF",
        "library_total":                 "#9477AF",
        "library_percentage":            "#C294B7",
        "library_slider_bg":             "#2E2842",
        "library_slider_fill":           "#B85878",
        "library_input_bg":              "#2E2842",
        "library_input_text":            "#E5C4E5",
        "tag_list_text_hover":           "#D87A98",
        "session_history_row_one":       "#28223A",
        "session_history_row_two":       "#231D33",
        "longest_streak_cell":           "#591048",
        "regular_streak_dot":            "#E6D3B5",
        "bookmark_body":                 "#DD8DA7",
        "bookmark_icon":                 "#5A7085",
        "tassel_cord":                   "#C61BB5",
        "tassel_head":                   "#D22098",
        "tassel_fringe":                 "#8A1A7E",
        "settings_theme_names_dimmed":   "#E5B4D0",
        "tab_hover_bg":         "#C86A8A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A1428",
        "placeholder_cover":             "#B85878",
        "carousel_bg":                   "#1A1428",
        "carousel_stripe":               "#C38CC5", 
    },
    "Piranesi": {
        "bg_deep":                       "#1A1E20",
        "bg_main":                       "#2A2E30",
        "bg_sidebar":                    "#1A1E20",
        "bg_dropdown":                   "#3A4042",
        "panel_opacity_hover":           0.91,
        "undo_hover":                    "#8E7A48",
        "text":                          "#F0ECDC",
        "text_on_light_bg":              "#1A1E20",
        "accent":                        "#B8A87A",
        "accent_light":                  "#CCBC8C",
        "accent_dark":                   "#7A6A48",
        "button_text":                   "#202629",
        "slider_progress":               "#F0ECDC",
        "preset_ramp_dark_end":          "#CEAC92",
        "slider_overall_bg":             "#3A4042",
        "slider_overall_fill":           "#B8A87A",
        "slider_chapter_bg":             "#3A4042",
        "slider_chapter_fill":           "#CCBC8C",
        "slider_vol_bg":                 "#3A4042",
        "slider_vol_fill":               "#B8A87A",
        "notch_color":                   "#CCBC8C",
        "notch_opacity":                 160,
        "dropdown_curr_chap":            "#7D755F",
        "dropdown_text":                 "#F0ECDC",
        "dropdown_time_text":            "#CCCCCC",
        "sidebar_text":                  "#C8B898",
        "sidebar_text_hover":            "#F0ECDC",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#222222",
        "library_grid_bg":               "#2A2E30",
        "library_row_one":               "#2A2E30",
        "library_row_two":               "#323638",
        "library_item_hover_color":      "#C8B898",
        "library_item_hover_alpha":      0.10,
        "library_title":                 "#F0ECDC",
        "library_author":                "#DACBA2",
        "library_narrator":              "#9B9283",
        "library_elapsed":               "#B8AC8A",
        "library_total":                 "#B8AC8A",
        "library_percentage":            "#B8A87A",
        "library_slider_bg":             "#3A4042",
        "library_slider_fill":           "#B8A87A",
        "library_input_bg":              "#333333",
        "library_input_text":            "#F0ECDC",
        "tag_list_text_hover":           "#D1BD7F",
        "session_history_row_one":       "#303436",
        "session_history_row_two":       "#292D2F",
        "no_listening_cell":             "#3770A9",
        "longest_streak_cell":           "#2CB1B1",
        "longest_streak_outline":        "#32C9C9",
        "regular_streak_dot":            "#EBE0C3",
        "longest_streak_dot":            "#9CE6E6",
        "bookmark_body":                 "#686258",
        "bookmark_icon":                 "#C8B898",
        "tassel_cord":                   "#827D74",
        "tassel_head":                   "#423D30",
        "tassel_fringe":                 "#3E62C3",
        "settings_theme_names_dimmed":   "#BBBBBB",
        "tab_hover_bg":         "#C8B898",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A1E20",
        "carousel_stripe":               "#D9CC94",
    },
    "Plum Island": {
        "bg_deep":                       "#141E22",
        "bg_main":                       "#1E2A2E",
        "bg_sidebar":                    "#141E22",
        "bg_dropdown":                   "#2A3A42",
        "panel_opacity_hover":           0.92,
        "text":                          "#DEB9D1",
        "text_on_light_bg":              "#141E22",
        "accent":                        "#6A4A6A",
        "accent_light":                  "#8A5A8A",
        "accent_dark":                   "#513171",
        "button_text":                   "#141E22",
        "slider_progress":               "#DEB9D1",
        "preset_ramp_text_color":        "#977B97",
        "slider_overall_bg":             "#2A3A42",
        "slider_overall_fill":           "#6A4A6A",
        "slider_chapter_bg":             "#2A3A42",
        "slider_chapter_fill":           "#8A5A8A",
        "slider_vol_bg":                 "#2A3A42",
        "slider_vol_fill":               "#6A4A6A",
        "notch_color":                   "#8A5A8A",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#6A4A6A",
        "dropdown_text":                 "#E8ECF0",
        "dropdown_time_text":            "#DEB9D1",
        "sidebar_text":                  "#9AA8B8",
        "sidebar_text_hover":            "#936E8D",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#1E2A2E",
        "library_grid_bg":               "#1E2A2E",
        "library_row_one":               "#263238",
        "library_row_two":               "#1E2A2E",
        "library_item_hover_color":      "#883C88",
        "library_item_hover_alpha":      0.21,
        "library_title":                 "#C4BEC2",
        "library_author":                "#CAACC2",
        "library_narrator":              "#808C98",
        "library_elapsed":               "#BCA8C0",
        "library_total":                 "#BAA8C0",
        "library_percentage":            "#9A619A",
        "library_slider_bg":             "#5B3B3B",
        "library_slider_fill":           "#7A5F7A",
        "library_input_bg":              "#232F35",
        "library_input_text":            "#D8B3D2",
        "session_history_row_one":       "#223034",
        "session_history_row_two":       "#1D292D",
        "longest_streak_cell":           "#232836",
        "regular_streak_dot":            "#806F54",
        "bookmark_body":                 "#793A79",
        "bookmark_icon":                 "#3A2A4A",
        "tassel_cord":                   "#827C59",
        "tassel_head":                   "#DBD489",
        "tassel_fringe":                 "#B871B8",
        "settings_theme_names_dimmed":   "#AC84A5",
        "focus_marker_palette":         ["#C80DC8", "#7C1D39"],
        "tab_hover_bg":         "#9AA8B8",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#141E22",
        "placeholder_cover":             "#4F2147",
        "placeholder_title":             "#B971AD",
        "placeholder_author":            "#8B4E9A",
        "placeholder_library":           "#8A608A",
        "placeholder_stats":             "#8A608A",
        "placeholder_tags":              "#8A608A",
        "carousel_stripe":               "#B13F85",
    },
    "Pyke": {
        "bg_deep":                       "#141A1E",
        "bg_main":                       "#1E262E",
        "bg_sidebar":                    "#141A1E",
        "bg_dropdown":                   "#2A343E",
        "panel_opacity_hover":           0.93,
        "text":                          "#D8E4EC",
        "text_on_light_bg":              "#141A1E",
        "accent":                        "#6A8A9A",
        "accent_light":                  "#7A9AAC",
        "accent_dark":                   "#4A5A6A",
        "button_text":                   "#141A1E",
        "slider_progress":               "#D8E4EC",
        "preset_ramp_text_color":        "#A0BBBF",
        "slider_overall_bg":             "#2A343E",
        "slider_overall_fill":           "#6A8A9A",
        "slider_chapter_bg":             "#2A343E",
        "slider_chapter_fill":           "#7A9AAC",
        "slider_vol_bg":                 "#2A343E",
        "slider_vol_fill":               "#6A8A9A",
        "notch_color":                   "#7A9AAC",
        "notch_opacity":                 160,
        "dropdown_curr_chap":            "#2B3740",
        "dropdown_text":                 "#D8E4EC",
        "dropdown_time_text":            "#7A8E9C",
        "sidebar_text":                  "#D8E4EC",
        "sidebar_text_hover":            "#6A8A9A",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#1E262E",
        "library_grid_bg":               "#1E262E",
        "library_row_one":               "#222E36",
        "library_row_two":               "#1E262E",
        "library_item_hover_color":      "#6A8A9A",
        "library_item_hover_alpha":      0.18,
        "library_title":                 "#B4B0B0",
        "library_author":                "#88AEC7",
        "library_narrator":              "#7A8E9C",
        "library_elapsed":               "#9AACB8",
        "library_total":                 "#9AACB8",
        "library_percentage":            "#6A8A9A",
        "library_slider_bg":             "#384551",
        "library_slider_fill":           "#6A8A9A",
        "library_input_bg":              "#2A343E",
        "library_input_text":            "#D8E4EC",
        "session_history_row_one":       "#222B34",
        "session_history_row_two":       "#1D252D",
        "bookmark_body":                 "#A7A5AD",
        "tassel_cord":                   "#616165",
        "tassel_head":                   "#DAD3B1",
        "tassel_fringe":                 "#9EA6A7",
        "settings_theme_names_dimmed":   "#ADBAC1",
        "focus_marker_palette":         ["#DCBADC", "#AD8F0C"],
        "tab_hover_bg":         "#6A8A9A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#D8E4EC",
        "carousel_bg":                   "#1A2933",
        "gradient_bg_start":             "#141A1E",
        "gradient_bg_end":               "#2A3A42",
        "gradient_bg_angle":             115,
    },
    "Razorgirl": {
        "bg_deep":                       "#0A0F1A",
        "bg_main":                       "#1A1F2E",
        "bg_sidebar":                    "#0A0F1A",
        "bg_dropdown":                   "#1A1F2E",
        "panel_opacity_hover":           0.9,
        "undo_hover":                    "#CE06A1",
        "text":                          "#C9FEFE",
        "accent":                        "#00FFFF",
        "accent_light":                  "#66FFFF",
        "accent_dark":                   "#009999",
        "button_text":                   "#2A0A60",
        "slider_progress":               "#ADF6EF",
        "slider_overall_bg":             "#2A344A",
        "slider_overall_fill":           "#A336FC",
        "slider_chapter_bg":             "#151824",
        "slider_chapter_fill":           "#00CCCC",
        "slider_vol_bg":                 "#0A0F1A",
        "slider_vol_fill":               "#00FFFF",
        "notch_color":                   "#EC6ED9",
        "notch_opacity":                 156,
        "dropdown_curr_chap":            "#7F13D7",
        "dropdown_expand":               "#7F13D7",
        "sidebar_text":                  "#A336FC",
        "sidebar_text_hover":            "#66FFFF",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#11171D",
        "library_grid_bg":               "#0E0532",
        "library_row_one":               "#110C3B",
        "library_row_two":               "#1C0738",
        "library_item_hover_color":      "#5EB2DD",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#00FFFF",
        "library_author":                "#8B1AE8",
        "library_narrator":              "#7CECE4",
        "library_elapsed":               "#73A2C1",
        "library_total":                 "#73A2C1",
        "library_percentage":            "#6794AA",
        "library_slider_bg":             "#384551",
        "library_slider_fill":           "#8B1AE8",
        "library_input_bg":              "#1A232C",
        "library_input_text":            "#90BEBE",
        "tag_list_text_hover":           "#66FFFF",
        "session_history_row_one":       "#1E2333",
        "session_history_row_two":       "#161A26",
        "longest_streak_cell":           "#1B267D",
        "regular_streak_dot":            "#6A206E",
        "longest_streak_dot":            "#F4A4E6",
        "bookmark_body":                 "#24DCDC",
        "tassel_cord":                   "#D5CEAE",
        "tassel_head":                   "#A336FC",
        "settings_theme_names_dimmed":   "#A7D9E8",
        "focus_marker_palette":         ["#00FFFF", "#C000FF"],
        "tab_hover_opacity":    0.9,
        "tab_hover_text":       "#0B0A0A",
        "placeholder_cover":             "#A336FC",
        "placeholder_title":             "#00FFFF",
        "placeholder_library":           "#00FFFF",
        "carousel_stripe":               "#CF0E9C",
    },
    "Rebma": {
        "bg_deep":                       "#1A2624",
        "bg_main":                       "#243432",
        "bg_sidebar":                    "#1A2624",
        "bg_dropdown":                   "#304442",
        "panel_opacity_hover":           0.91,
        "text":                          "#E0ECE8",
        "text_on_light_bg":              "#1A2624",
        "accent":                        "#78B8A0",
        "accent_light":                  "#90CCB8",
        "accent_dark":                   "#4A8A72",
        "button_text":                   "#0B3732",
        "slider_progress":               "#E0ECE8",
        "slider_overall_bg":             "#304442",
        "slider_overall_fill":           "#78B8A0",
        "slider_chapter_bg":             "#304442",
        "slider_chapter_fill":           "#90CCB8",
        "slider_vol_bg":                 "#304442",
        "slider_vol_fill":               "#78B8A0",
        "notch_color":                   "#90CCB8",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#287A63",
        "dropdown_text":                 "#E0ECE8",
        "dropdown_time_text":            "#9EC0B5",
        "sidebar_text":                  "#C2BF96",
        "sidebar_text_hover":            "#34B283",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#243432",
        "library_grid_bg":               "#243432",
        "library_row_one":               "#2C3C3A",
        "library_row_two":               "#243432",
        "library_item_hover_color":      "#B2B878",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#A8CCC0",
        "library_author":                "#C2BF96",
        "library_narrator":              "#7A9E94",
        "library_elapsed":               "#A8CCC0",
        "library_total":                 "#D5D6D6",
        "library_percentage":            "#78B8A0",
        "library_slider_bg":             "#142828",
        "library_slider_fill":           "#78B8A0",
        "library_input_bg":              "#243533",
        "library_input_text":            "#C2BF96",
        "tag_list_text_hover":           "#90CCB8",
        "session_history_row_one":       "#283A38",
        "session_history_row_two":       "#233331",
        "longest_streak_cell":           "#3B400E",
        "regular_streak_dot":            "#E1E89F",
        "settings_theme_names_dimmed":   "#94C1B4",
        "focus_marker_palette":         ["#00FF1E", "#AF00FF"],
        "tab_hover_bg":         "#78B8A0",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A2624",
        "carousel_bg":                   "#13312C",
        "carousel_stripe":               "#00A98B",
    },
    "Red Rising": {
        "bg_deep":                       "#2B0000",
        "bg_main":                       "#4A0000",
        "bg_sidebar":                    "#2B0000",
        "bg_dropdown":                   "#4A0000",
        "panel_opacity_hover":           0.9,
        "text":                          "#FFCCCC",
        "accent":                        "#FF0000",
        "accent_light":                  "#FF6666",
        "accent_dark":                   "#800000",
        "button_text":                   "#000000",
        "slider_progress":               "#F5E8E8",
        "slider_overall_bg":             "#1A0000",
        "slider_overall_fill":           "#FF0000",
        "slider_chapter_bg":             "#2B0000",
        "slider_chapter_fill":           "#A30000",
        "slider_vol_bg":                 "#1A0000",
        "slider_vol_fill":               "#FF4D4D",
        "dropdown_curr_chap":            "#D10000",
        "dropdown_text":                 "#FFCCCC",
        "sidebar_text":                  "#FF6666",
        "sidebar_text_hover":            "#C84040",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#380909",
        "library_grid_bg":               "#380909",
        "library_row_one":               "#380909",
        "library_row_two":               "#4A0000",
        "library_title":                 "#FFCCCC",
        "library_author":                "#FFCCCC",
        "library_narrator":              "#FFCCCC",
        "library_elapsed":               "#E27676",
        "library_total":                 "#E27676",
        "library_percentage":            "#E55555",
        "library_slider_bg":             "#1A0000",
        "library_slider_fill":           "#FF0000",
        "search_error_text":             "#CC0000",
        "tag_list_text_hover":           "#FF6666",
        "session_history_row_one":       "#500000",
        "session_history_row_two":       "#490000",
        "longest_streak_cell":           "#590000",
        "regular_streak_dot":            "#C30E0E",
        "longest_streak_dot":            "#FA9191",
        "bookmark_body":                 "#FF0000",
        "tassel_cord":                   "#D82323",
        "tassel_head":                   "#3E0101",
        "tassel_fringe":                 "#8D0B00",
        "settings_theme_names_dimmed":   "#FFC0C0",
        "placeholder_cover":             "#FF0000",
        "placeholder_stats":             "#B80000",
        "placeholder_tags":              "#B80000",
        "carousel_stripe":               "#CD1909",
    },
    "Rose Code": {
        "bg_deep":                       "#2A2030",
        "bg_main":                       "#3A2A3E",
        "bg_sidebar":                    "#2A2030",
        "bg_dropdown":                   "#4A3850",
        "panel_opacity_hover":           0.92,
        "text":                          "#EED6DA",
        "text_on_light_bg":              "#2A2030",
        "accent":                        "#C45A7A",
        "accent_light":                  "#D87A98",
        "accent_dark":                   "#8A3A58",
        "button_text":                   "#2A2030",
        "slider_progress":               "#FFF3C1",
        "preset_ramp_text_color":        "#2A2030",
        "preset_ramp_dark_end":          "#F3EAB1",
        "slider_overall_bg":             "#4A3850",
        "slider_overall_fill":           "#C45A7A",
        "slider_chapter_bg":             "#4A3850",
        "slider_chapter_fill":           "#D87A98",
        "slider_vol_bg":                 "#4A3850",
        "slider_vol_fill":               "#C45A7A",
        "notch_color":                   "#D87A98",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#7D4C7D",
        "dropdown_text":                 "#EEEBC6",
        "dropdown_time_text":            "#E7E19A",
        "sidebar_text":                  "#EDCCDA",
        "sidebar_text_hover":            "#C86A8A",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#3A2A3E",
        "library_grid_bg":               "#3A2A3E",
        "library_row_one":               "#3A2A3E",
        "library_row_two":               "#423246",
        "library_item_hover_color":      "#C86A8A",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#C8A8B8",
        "library_author":                "#C8A8B8",
        "library_narrator":              "#9A8090",
        "library_year":                  "#9A8090",
        "library_elapsed":               "#C8A8B8",
        "library_total":                 "#BB7B9B",
        "library_percentage":            "#C45A7A",
        "library_slider_bg":             "#2B1E2F",
        "library_slider_fill":           "#C45A7A",
        "library_input_bg":              "#3B2B41",
        "library_input_text":            "#C8A8B8",
        "tag_list_text":                 "#E6B9CA",
        "tag_list_text_hover":           "#D87A98",
        "session_history_row_one":       "#3F3042",
        "session_history_row_two":       "#38273B",
        "no_listening_cell":             "#608699",
        "bookmark_body":                 "#D48BA2",
        "bookmark_icon":                 "#C45A7A",
        "tassel_cord":                   "#DF8DAF",
        "tassel_head":                   "#AA3D5E",
        "tassel_fringe":                 "#88C6DE",
        "settings_theme_names_dimmed":   "#E0C3D6",
        "tab_hover_bg":         "#C86A8A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#2A2030",
        "placeholder_cover":             "#C45A7A",
        "carousel_stripe":               "#E48888",
    },    
    "Shade of the Evening": {
        "bg_deep":                       "#0A0A1A",
        "bg_main":                       "#11162B",
        "bg_sidebar":                    "#0A0A1A",
        "bg_dropdown":                   "#1A2140",
        "panel_opacity_hover":           0.92,
        "text":                          "#E9DCB3",
        "accent":                        "#3A5A8A",
        "accent_light":                  "#5B80B8",
        "accent_dark":                   "#1E3A5A",
        "preset_ramp_text_color":        "#F3E9AD",
        # 2026-10-03: keeps End of chapter/Set painting this gradient instead
        # of folding into the ramp's flat bright-end color — Pryme's own
        # live call. See the theme-key doc block for the full account.
        "preset_ramp_grid_buttons_keep_default": True,
        "slider_overall_bg":             "#1A2140",
        "slider_overall_fill":           "#4A6FA5",
        "slider_chapter_bg":             "#1A2140",
        "slider_chapter_fill":           "#5B80B8",
        "slider_vol_bg":                 "#11162B",
        "slider_vol_fill":               "#4A6FA5",
        "dropdown_curr_chap":            "#2C4872",
        "sidebar_text_hover":            "#5B80B8",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#11162B",
        "library_row_one":               "#1A2140",
        "library_row_two":               "#11162B",
        "library_item_hover_color":      "#2576F4",
        "library_item_hover_alpha":      0.19,
        "library_title":                 "#7ED6E0",
        "library_author":                "#B4E5EA",
        "library_narrator":              "#8192AD",
        "library_year":                  "#8192AD",
        "library_elapsed":               "#B4E5EA",
        "library_total":                 "#B4E5EA",
        "library_percentage":            "#E9DCB3",
        "library_slider_bg":             "#526480",
        "library_slider_fill":           "#0731AB",
        "library_input_bg":              "#0A0A1A",
        "tag_list_text_hover":           "#7ED6E0",
        "session_history_row_one":       "#141931",
        "session_history_row_two":       "#10152A",
        "no_listening_cell":             "#273C5C",
        "regular_streak_dot":            "#6ECAD8",
        "bookmark_body":                 "#0002B2",
        "bookmark_icon":                 "#A51E82",
        "tassel_cord":                   "#1935FE",
        "tassel_head":                   "#A51E82",
        "tassel_fringe":                 "#7376E2",   
        "settings_theme_names_dimmed":   "#41BAEA",
        "gradient_bg_start":             "#0A0A1A",
        "gradient_bg_end":               "#1A2860",
        "gradient_bg_angle":             135,
        "gradient_accent_start":         "#4A6FA5",
        "gradient_accent_end":           "#2A4A7A",
        "gradient_accent_angle":         90,
        "gradient_slider_fill_start":    "#4A6FA5",
        "gradient_slider_fill_end":      "#6A8FBD",
        "gradient_slider_fill_angle":    0,
    },
    "Shai-Hulud": {
        "bg_deep":                       "#4A3B2D",
        "bg_main":                       "#6B5A49",
        "bg_sidebar":                    "#4A3B2D",
        "bg_dropdown":                   "#6B5A49",
        "panel_opacity_hover":           0.95,
        "text":                          "#F5F5DC",
        "accent":                        "#D4A85C",
        "accent_light":                  "#DEC08A",
        "accent_dark":                   "#BF924D",
        "button_text":                   "#EEDCA5",
        "slider_progress":               "#FFECDA",
        "preset_ramp_text_color":        "#F3E9AD",
        "preset_ramp_dark_end":          "#B48B4C",
        "preset_ramp_bright_end":        "#73672A",
        "slider_overall_bg":             "#8C7B6A",
        "slider_overall_fill":           "#D4A85C",
        "slider_chapter_bg":             "#6B5A49",
        "slider_chapter_fill":           "#B48B4C",
        "slider_vol_bg":                 "#4A3B2D",
        "slider_vol_fill":               "#D4A85C",
        "dropdown_curr_chap":            "#9B783C",
        "sidebar_text":                  "#FFE5B8",
        "sidebar_text_hover":            "#EAC98C",
        "sidebar_opacity":               0.6,
        "library_bg":                    "#3E3225",
        "library_grid_bg":               "#3E3225",
        "library_row_one":               "#3E3225",
        "library_row_two":               "#45382A",
        "library_item_hover_color":      "#D4A85C",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#F2E3C6",
        "library_author":                "#D4A85C",
        "library_narrator":              "#B39B7C",
        "library_elapsed":               "#DEC08A",
        "library_total":                 "#A88B66",
        "library_percentage":            "#D4A85C",
        "library_slider_bg":             "#2A2118",
        "library_slider_fill":           "#D4A85C",
        "library_input_bg":              "#4A3B2D",
        "library_input_text":            "#F5F5DC",
        "session_history_row_one":       "#635444",
        "session_history_row_two":       "#5C4D3F",
        "no_listening_cell":             "#977759",
        "longest_streak_cell":           "#66503D",
        "tassel_fringe":                 "#A18F69",
        "settings_theme_names_dimmed":   "#E0CA9D",
        "focus_marker_tab_palette":     ["#D6B100", "#FFFFFF"],      
        "placeholder_cover":             "#B19863",
        "carousel_stripe":               "#C5B67F",
        "gradient_bg_start":             "#4A3B2D",
        "gradient_bg_end":               "#7E6B58",
        "gradient_bg_angle":             115,
        "gradient_sidebar_start":        "#3E3024",
        "gradient_sidebar_end":          "#5A4838",
        "gradient_sidebar_angle":        180,
        "gradient_accent_start":         "#D4A85C",
        "gradient_accent_end":           "#C49A4A",
        "gradient_accent_angle":         45,
        "gradient_slider_fill_start":    "#D4A85C",
        "gradient_slider_fill_end":      "#E8BC6C",
        "gradient_slider_fill_angle":    90,
    },
    "Shrike": {
        "bg_deep":                       "#1B2B3B",
        "bg_main":                       "#2E4050",
        "bg_sidebar":                    "#1B2B3B",
        "bg_dropdown":                   "#384954",
        "panel_opacity_hover":           0.94,
        "text":                          "#CDDBE7",
        "accent":                        "#5E8299",
        "accent_light":                  "#7A9BB5",
        "accent_dark":                   "#3A5A72",
        "slider_progress":               "#DDDDDD",
        "preset_ramp_text_color":        "#BAC9C9",
        "slider_overall_bg":             "#4A5F6F",
        "slider_overall_fill":           "#6A8BA0",
        "slider_chapter_bg":             "#4A5F6F",
        "slider_chapter_fill":           "#7A9BB5",
        "slider_vol_bg":                 "#2E4050",
        "slider_vol_fill":               "#7A9BB5",
        "dropdown_curr_chap":            "#87506D",
        "sidebar_text_hover":            "#7A9BB5",
        "sidebar_opacity":               0.88,
        "library_bg":                    "#22303C",
        "library_grid_bg":               "#22303C",
        "library_row_one":               "#22303C",
        "library_row_two":               "#273745",
        "library_item_hover_color":      "#7A9BB5",
        "library_item_hover_alpha":      0.16,
        "library_title":                 "#DCE7F0",
        "library_author":                "#8FB4CF",
        "library_narrator":              "#7F97A9",
        "library_elapsed":               "#A9C2D6",
        "library_total":                 "#7F97A9",
        "library_percentage":            "#8FB4CF",
        "library_slider_bg":             "#16202A",
        "library_slider_fill":           "#7A9BB5",
        "library_input_bg":              "#1B2B3B",
        "library_input_text":            "#CDDBE7",
        "tag_list_text_hover":           "#71A8D3",
        "session_history_row_one":       "#2A3B4A",
        "session_history_row_two":       "#283745",
        "no_listening_cell":             "#3A515E",
        "longest_streak_cell":           "#283745",
        "regular_streak_dot":            "#D0D192",
        "bookmark_body":                 "#5E8299",
        "bookmark_icon":                 "#7A9BB5",
        "tassel_cord":                   "#542F92",
        "tassel_head":                   "#FFF7BA",
        "tassel_fringe":                 "#61AAE3",
        "settings_theme_names_dimmed":   "#CDE1E1",
        "focus_marker_palette":         ["#00D8FF", "#666666"],
        "placeholder_cover":             "#7A9BB5",
        "carousel_stripe":               "#67A0CB",
    },
    "Sitting in the Wing Chair": {
        "bg_deep":                       "#1E1814",
        "bg_main":                       "#2E241E",
        "bg_sidebar":                    "#1E1814",
        "bg_dropdown":                   "#4A3A2E",
        "panel_opacity_hover":           0.9,
        "text":                          "#E5E6B3",
        "accent":                        "#A84C34",
        "accent_light":                  "#CC6C54",
        "accent_dark":                   "#7A3420",
        "preset_ramp_text_color":        "#E5E6B3",
        "slider_overall_bg":             "#4A3A2E",
        "slider_overall_fill":           "#B85C44",
        "slider_chapter_bg":             "#4A3A2E",
        "slider_chapter_fill":           "#CC6C54",
        "slider_vol_bg":                 "#2E241E",
        "slider_vol_fill":               "#B85C44",
        "dropdown_curr_chap":            "#914936",
        "sidebar_text_hover":            "#CC6C54",
        "sidebar_opacity":               0.82,
        "library_bg":                    "#261D18",
        "library_grid_bg":               "#261D18",
        "library_row_one":               "#261D18",
        "library_row_two":               "#2D231D",
        "library_item_hover_color":      "#CC6C54",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#EDE3C0",
        "library_author":                "#CC6C54",
        "library_narrator":              "#A89A7A",
        "library_elapsed":               "#D9C89A",
        "library_total":                 "#A08A6E",
        "library_percentage":            "#CC6C54",
        "library_slider_bg":             "#1A1410",
        "library_slider_fill":           "#B85A3E",
        "library_input_bg":              "#1E1814",
        "library_input_text":            "#E5E6B3",
        "tag_list_text_hover":           "#CC6C54",
        "session_history_row_one":       "#29201B",
        "session_history_row_two":       "#2E251F",
        "no_listening_cell":             "#4D3828",
        "longest_streak_cell":           "#283745",
        "regular_streak_dot":            "#D0D192",
        "bookmark_body":                 "#905B4B",
        "bookmark_icon":                 "#5D2C1E",
        "tassel_cord":                   "#DC4A0F",
        "tassel_head":                   "#EA7B36",
        "tassel_fringe":                 "#971A2A",
        "settings_theme_names_dimmed":   "#ECECAE",
        "placeholder_cover":             "#E5E6B3",
        "placeholder_title":             "#C0851E",
        "placeholder_author":            "#B6543A",
        "placeholder_library":           "#CC6C54",
    },
    "Slow Regard": {
        "bg_deep":                       "#3A2A1E",
        "bg_main":                       "#543F2C",
        "bg_sidebar":                    "#3A2A1E",
        "bg_dropdown":                   "#765A40",
        "panel_opacity_hover":           0.91,
        "text":                          "#FFF2E0",
        "accent":                        "#E4A859",
        "accent_light":                  "#F0BC6C",
        "accent_dark":                   "#B87E3A",
        "slider_progress":               "#FFFCEF",
        "preset_ramp_text_color":        "#2F1F09",
        "preset_ramp_dark_end":          "#94611B",
        "slider_overall_bg":             "#765A40",
        "slider_overall_fill":           "#E4A859",
        "slider_chapter_bg":             "#765A40",
        "slider_chapter_fill":           "#F0BC6C",
        "slider_vol_bg":                 "#543F2C",
        "slider_vol_fill":               "#E4A859",
        "dropdown_curr_chap":            "#9C4C36",
        "sidebar_text":                  "#F0BC6C",
        "sidebar_text_hover":            "#F3DCB9",
        "sidebar_opacity":               0.81,
        "library_bg":                    "#40301F",
        "library_grid_bg":               "#40301F",
        "library_row_one":               "#40301F",
        "library_row_two":               "#483624",
        "library_item_hover_color":      "#D06A48",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#FBE8CC",
        "library_author":                "#E08A62",
        "library_narrator":              "#C99272",
        "library_elapsed":               "#E8C08A",
        "library_total":                 "#B08A62",
        "library_percentage":            "#D9774E",
        "library_slider_bg":             "#2C2015",
        "library_slider_fill":           "#D06A48",
        "library_input_bg":              "#3A2A1E",
        "library_input_text":            "#FFF2E0",
        "tag_list_text_hover":           "#FCC777",
        "session_history_row_one":       "#4F3B29",
        "session_history_row_two":       "#473524", 
        "settings_theme_names_dimmed":   "#E0C2A0",
        "focus_marker_palette":         ["#725235", "#EBFF00"],
        "placeholder_cover":             "#BF9054",
        "carousel_stripe":               "#C79C73",
    },
    "Solaris": {
        "bg_deep":                       "#1A2A44",
        "bg_main":                       "#2B4A6A",
        "bg_sidebar":                    "#1A2A44",
        "bg_dropdown":                   "#2B4A6A",
        "panel_opacity_hover":           0.9,
        "text":                          "#B9D7E2",
        "accent":                        "#4A90A7",
        "accent_light":                  "#6AB8C7",
        "accent_dark":                   "#2F6A80",
        "slider_progress":               "#DBEBF1",
        "preset_ramp_text_color":        "#92C9DE",
        "slider_overall_bg":             "#3A5A7A",
        "slider_overall_fill":           "#4A90A7",
        "slider_chapter_bg":             "#1E3854",
        "slider_chapter_fill":           "#3A7A90",
        "slider_vol_bg":                 "#1A2A44",
        "slider_vol_fill":               "#4A90A7",
        "dropdown_curr_chap":            "#394987",
        "sidebar_text_hover":            "#6AB8C7",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#203357",
        "library_grid_bg":               "#1C2F4A",
        "library_row_one":               "#203357",
        "library_row_two":               "#1C2E52",
        "library_item_hover_color":      "#10BFCF",
        "library_item_hover_alpha":      0.11,
        "library_title":                 "#7ACAC9",
        "library_author":                "#22BDDD",
        "library_narrator":              "#9CBAD4",
        "library_elapsed":               "#9CBAD4",
        "library_total":                 "#9CBAD4",
        "library_percentage":            "#9CBAD4",
        "library_slider_bg":             "#4A5F6F",
        "library_slider_fill":           "#12B5DD",
        "tag_list_text_hover":           "#6EBCCB",
        "session_history_row_one":       "#284563",
        "session_history_row_two":       "#253F5C",
        "longest_streak_cell":           "#244852",
        "bookmark_body":                 "#94D9D9",
        "settings_theme_names_dimmed":   "#D2ECF1",
        "focus_marker_palette":         ["#00D8FF", "#666666"],
        "excluded_scrollbar":            "#1E3854",
        "placeholder_cover":             "#94D9D9",
    },
    "Storm's End": {
        "bg_deep":                       "#0A0A0A",
        "bg_main":                       "#141414",
        "bg_sidebar":                    "#0A0A0A",
        "bg_dropdown":                   "#1E1E1E",
        "panel_opacity_hover":           0.91,
        "undo_hover":                    "#444444",
        "text":                          "#D4AA3A",
        "text_on_light_bg":              "#0A0A0A",
        "accent":                        "#D4AA3A",
        "accent_light":                  "#E4BA4A",
        "accent_dark":                   "#9A7A2A",
        "button_text":                   "#0A0A0A",
        "slider_progress":               "#F2E8D0",
        "slider_overall_bg":             "#2A2A2A",
        "slider_overall_fill":           "#D4AA3A",
        "slider_chapter_bg":             "#2A2A2A",
        "slider_chapter_fill":           "#E4BA4A",
        "slider_vol_bg":                 "#2A2A2A",
        "slider_vol_fill":               "#D4AA3A",
        "notch_color":                   "#E4BA4A",
        "notch_opacity":                 160,
        "dropdown_curr_chap":            "#6C5825",
        "dropdown_text":                 "#D4AA3A",
        "dropdown_time_text":            "#D4AA3A",
        "dropdown_expand":               "#BC8800",
        "sidebar_text":                  "#F2E8D0",
        "sidebar_text_hover":            "#D4AA3A",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#141414",
        "library_grid_bg":               "#141414",
        "library_row_one":               "#141414",
        "library_row_two":               "#1C1C1C",
        "library_item_hover_color":      "#D4AA3A",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#F2E2BD",
        "library_author":                "#B8A878",
        "library_narrator":              "#8A7A58",
        "library_elapsed":               "#B8A878",
        "library_total":                 "#B8A878",
        "library_percentage":            "#D4AA3A",
        "library_slider_bg":             "#2A2A2A",
        "library_slider_fill":           "#D4AA3A",
        "library_input_bg":              "#2A2A2A",
        "library_input_text":            "#F2E8D0",
        "tag_list_text_hover":           "#F9CF61",
        "session_history_row_one":       "#1C1C1C",
        "session_history_row_two":       "#141414",
        "bookmark_body":                 "#6C5825",
        "bookmark_icon":                 "#D4AA3A",
        "tassel_head":                   "#84B7B8",
        "settings_theme_names_dimmed":   "#929231",
        "focus_marker_palette":         ["#FFFE00", "#B21E15"],
        "tab_hover_bg":         "#D4AA3A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#0A0A0A",
        "placeholder_cover":             "#D4AA3A",
        "carousel_bg":                   "#0A0A0A",
        "carousel_stripe":               "#D4AA3A",
    },
    "Sunspear": {
        "bg_deep":                       "#2E1E14",
        "bg_main":                       "#4A3020",
        "bg_sidebar":                    "#2E1E14",
        "bg_dropdown":                   "#5A3A28",
        "panel_opacity_hover":           0.92,
        "text":                          "#F2D8C0",
        "text_on_light_bg":              "#2E1E14",
        "accent":                        "#E87A3A",
        "accent_light":                  "#F0944C",
        "accent_dark":                   "#A85A22",
        "button_text":                   "#2E1E14",
        "slider_progress":               "#F2D8C0",
        "slider_overall_bg":             "#5A3A28",
        "slider_overall_fill":           "#E87A3A",
        "slider_chapter_bg":             "#5A3A28",
        "slider_chapter_fill":           "#F0944C",
        "slider_vol_bg":                 "#5A3A28",
        "slider_vol_fill":               "#E87A3A",
        "notch_color":                   "#F0944C",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#54351B",
        "dropdown_text":                 "#F2D8C0",
        "dropdown_time_text":            "#C09068",
        "sidebar_text":                  "#F2D8C0",
        "sidebar_text_hover":            "#E87A3A",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#4A3020",
        "library_grid_bg":               "#4A3020",
        "library_row_one":               "#4A3020",
        "library_row_two":               "#523828",
        "library_item_hover_color":      "#E87A3A",
        "library_item_hover_alpha":      0.23,
        "library_title":                 "#F2D8C0",
        "library_author":                "#D4A878",
        "library_narrator":              "#C09068",
        "library_elapsed":               "#D4A878",
        "library_total":                 "#A07858",
        "library_percentage":            "#E87A3A",
        "library_slider_bg":             "#5A3A28",
        "library_slider_fill":           "#E87A3A",
        "library_input_bg":              "#5A3A28",
        "library_input_text":            "#F2D8C0",
        "tag_list_text_hover":           "#F79B53",
        "session_history_row_one":       "#4D3425",
        "session_history_row_two":       "#452D1E",
        "regular_streak_dot":            "#F2D8C0",
        "longest_streak_dot":            "#F3A263",
        "settings_theme_names_dimmed":   "#BF8558",
        "tab_hover_bg":         "#E87A3A",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#F2D8C0",
        "placeholder_cover":             "#D77333",
        "carousel_stripe":               "#C44B17",
        "gradient_bg_start":             "#2E1E14",
        "gradient_bg_end":               "#5A3A28",
        "gradient_bg_angle":             135,
        "gradient_accent_start":         "#E87A3A",
        "gradient_accent_end":           "#C06A2A",
        "gradient_accent_angle":         45,
    },
    "Syl Anagist": {
        "bg_deep":                       "#3A2F5F",
        "bg_main":                       "#5A4A7F",
        "bg_sidebar":                    "#3A2F5F",
        "bg_dropdown":                   "#5A4A7F",
        "panel_opacity_hover":           0.9,
        "text":                          "#F1E7C2",
        "accent":                        "#77B2CC",
        "accent_light":                  "#9ACFE0",
        "accent_dark":                   "#4F8FAF",
        "preset_ramp_text_color":        "#B0EEF7",
        "preset_ramp_dark_end":          "#BA5BC7",
        "preset_ramp_bright_end":        "#63B4C2",
        "slider_overall_bg":             "#6A5A8F",
        "slider_overall_fill":           "#77B2CC",
        "slider_chapter_bg":             "#695890",
        "slider_chapter_fill":           "#5A9BBF",
        "slider_vol_bg":                 "#3A2F5F",
        "slider_vol_fill":               "#77B2CC",
        "dropdown_curr_chap":            "#5598B4",
        "sidebar_text_hover":            "#9ACFE0",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#240B2E",
        "library_row_one":               "#200540",
        "library_row_two":               "#180C34",
        "library_item_hover_color":      "#D351DB",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#F1E7C2",
        "library_author":                "#D94BA0",
        "library_narrator":              "#DCD1A5",
        "library_year":                  "#AAA182",
        "tag_list_text_hover":           "#9CE0F6",
        "session_history_row_one":       "#5C4D7A",
        "session_history_row_two":       "#544475",
        "no_listening_cell":             "#3E6C80",
        "regular_streak_cell":           "#A685C0",
        "longest_streak_cell":           "#50375C",
        "longest_streak_outline":        "#A466C3",
        "tassel_cord":                   "#3BA5BA",
        "tassel_head":                   "#A826C9",
        "settings_theme_names_dimmed":   "#C6B3C6",
        "placeholder_library":           "#9782C8",
        "carousel_bg":                   "#56275A",
        "carousel_stripe":               "#BF93BF",
    },
    "The Color Purple": {
        "bg_deep":                       "#0D001A",
        "bg_main":                       "#1A002E",
        "bg_sidebar":                    "#120024",
        "bg_dropdown":                   "#120024",
        "panel_opacity_hover":           0.9,
        "text":                          "#EF94E9",
        "accent":                        "#7B2CBF",
        "accent_light":                  "#9D4EDD",
        "accent_dark":                   "#5A189A",
        "slider_progress":               "#F2E4F1",
        "slider_overall_bg":             "#4B0082",
        "slider_overall_fill":           "#8530C4",
        "slider_chapter_bg":             "#330066",
        "slider_chapter_fill":           "#950E95",
        "slider_vol_bg":                 "#220044",
        "slider_vol_fill":               "#7B2CBF",
        "dropdown_curr_chap":            "#4B0082",
        "sidebar_text_hover":            "#9D4EDD",
        "sidebar_opacity":               0.6,
        "library_bg":                    "#160026",
        "library_grid_bg":               "#160026",
        "library_row_one":               "#160026",
        "library_row_two":               "#1C0631",
        "library_item_hover_color":      "#7D2DBE",
        "library_item_hover_alpha":      0.20,
        "library_title":                 "#F5C6F1",
        "library_author":                "#C77DFF",
        "library_narrator":              "#A57BB8",
        "library_elapsed":               "#E0A6E6",
        "library_total":                 "#9A6FB0",
        "library_percentage":            "#C77DFF",
        "library_slider_bg":             "#0D001A",
        "library_slider_fill":           "#9D4EDD",
        "library_input_bg":              "#120024",
        "library_input_text":            "#EF94E9",
        "session_history_row_one":       "#22003D",
        "session_history_row_two":       "#170129",
        "no_listening_cell":             "#3F1761",
        "longest_streak_cell":           "#1A002E",
        "regular_streak_dot":            "#FF5BE7",
        "bookmark_body":                 "#EB85CB",
        "bookmark_icon":                 "#5A158D",
        "tassel_cord":                   "#9843AA",
        "tassel_head":                   "#F2F0B4",
        "settings_theme_names_dimmed":   "#CD6EB0",
        "kbdnav_fill_highlight":         "#53117B",
        "placeholder_cover":             "#DF5AB7",
        "placeholder_title":             "#B258D1",
        "placeholder_author":            "#7B2CBF",
    },
    "The Eyrie": {
        "bg_deep":                       "#1E2A30",
        "bg_main":                       "#2E3A42",
        "bg_sidebar":                    "#1E2A30",
        "bg_dropdown":                   "#3E4E58",
        "panel_opacity_hover":           0.92,
        "text":                          "#B7D0DA",
        "text_on_light_bg":              "#1E2A30",
        "accent":                        "#8AB8CC",
        "accent_light":                  "#A2C8DC",
        "accent_dark":                   "#5A7A8A",
        "button_text":                   "#1E2A30",
        "slider_progress":               "#E8F0F2",
        "slider_overall_bg":             "#3E4E58",
        "slider_overall_fill":           "#8AB8CC",
        "slider_chapter_bg":             "#3E4E58",
        "slider_chapter_fill":           "#A2C8DC",
        "slider_vol_bg":                 "#3E4E58",
        "slider_vol_fill":               "#8AB8CC",
        "notch_color":                   "#A2C8DC",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#475861",
        "dropdown_text":                 "#B7D0DA",
        "dropdown_time_text":            "#8AA0AC",
        "dropdown_expand":               "#637B87",
        "sidebar_text":                  "#E8F0F2",
        "sidebar_text_hover":            "#AAC8D8",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#2E3A42",
        "library_grid_bg":               "#2E3A42",
        "library_row_one":               "#2E3A42",
        "library_row_two":               "#32424A",
        "library_item_hover_color":      "#7EB0CB",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#E8F0F2",
        "library_author":                "#A8BCC8",
        "library_narrator":              "#8AA0AC",
        "library_elapsed":               "#A8BCC8",
        "library_total":                 "#6A7A84",
        "library_percentage":            "#8AB8CC",
        "library_slider_bg":             "#3E4E58",
        "library_slider_fill":           "#8AB8CC",
        "library_input_bg":              "#3E4E58",
        "library_input_text":            "#E8F0F2",
        "session_history_row_one":       "#32424A",
        "session_history_row_two":       "#2C3840",
        "bookmark_body":                 "#E8F0F2",
        "tassel_head":                   "#ECD386",
        "settings_theme_names_dimmed":   "#98A9B3",
        "focus_marker_tab_palette":     ["#1CCF00", "#EEEEEE"],
        "focus_marker_selected_palette": ["#CF00C3", "#EEEEEE"],
        "tab_hover_bg":         "#AAC8D8",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1E2A30",
    },
    "The Overlook": {
        "bg_deep":                       "#2E1E14",
        "bg_main":                       "#341A25",
        "bg_sidebar":                    "#2E1E14",
        "bg_dropdown":                   "#6B4530",
        "bg_image":                      "img/overlook.png",
        "panel_opacity_hover":           0.93,
        "text":                          "#FFB692",
        "accent":                        "#F05632",
        "accent_light":                  "#BB0606",
        "accent_dark":                   "#8A5428",
        "button_text":                   "#F6EBA9",
        "slider_progress":               "#F6EBA9",
        "preset_ramp_dark_end":          "#6C0F0B",
        "slider_overall_bg":             "#B41E37",
        "slider_overall_fill":           "#F05632",
        "slider_chapter_bg":             "#B41E37",
        "slider_chapter_fill":           "#F05632",
        "slider_vol_bg":                 "#4A2E1E",
        "slider_vol_fill":               "#B41E37",
        "dropdown_curr_chap":            "#850404",
        "dropdown_text":                 "#FF7700",
        "dropdown_time_text":            "#FFAF69",
        "dropdown_expand":               "#210606",
        "sidebar_text_hover":            "#BB0606",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#22060E",
        "library_grid_bg":               "#22060E",
        "library_row_one":               "#22060E",
        "library_row_two":               "#330514",
        "library_item_hover_color":      "#E21685",
        "library_item_hover_alpha":      0.20,
        "library_title":                 "#E9AF1D",
        "library_author":                "#F05632",
        "library_narrator":              "#BA611F",
        "library_year":                  "#BA611F",
        "library_elapsed":               "#E9AF1D",
        "library_total":                 "#E9AF1D",
        "library_percentage":            "#E9AF1D",
        "library_slider_bg":             "#4D1333",
        "library_slider_fill":           "#F05632",
        "library_input_bg":              "#22060E",
        "library_input_text":            "#F05632",
        "tag_list_text_hover":           "#FF6C5B",
        "session_history_row_one":       "#301822",
        "session_history_row_two":       "#2B161F",
        "no_listening_cell":             "#8A0606",
        "longest_streak_cell":           "#BA0808",
        "regular_streak_dot":            "#8F182C",
        "longest_streak_dot":            "#FF9A83",
        "bookmark_body":                 "#BF785C",
        "tassel_head":                   "#DB4825",
        "settings_theme_names_dimmed":   "#F05632",
        "focus_marker_palette":         ["#FFFE00", "#B21E15"],
        "placeholder_cover":             "#FFCF99",
        "placeholder_title":             "#FFFFFF",
        "placeholder_author":            "#FFFFFF",
        "placeholder_library":           "#F05632",
        "carousel_bg":                   "#6B0F1E",
        "carousel_stripe":               "#F05632",
    },
    "Tigana": {
        "bg_deep":                       "#121826",
        "bg_main":                       "#1E2A3E",
        "bg_sidebar":                    "#121826",
        "bg_dropdown":                   "#30405C",
        "panel_opacity_hover":           0.93,
        "text":                          "#F0ECDC",
        "accent":                        "#C0B89C",
        "accent_light":                  "#D8D0B4",
        "accent_dark":                   "#8A8268",
        "slider_progress":               "#EEEEEE",
        "preset_ramp_text_color":        "#41413A",
        "preset_ramp_bright_end":        "#D8D0B4",
        "slider_overall_bg":             "#30405C",
        "slider_overall_fill":           "#C1B081",
        "slider_chapter_bg":             "#30405C",
        "slider_chapter_fill":           "#BABABA",
        "slider_vol_bg":                 "#1E2A3E",
        "slider_vol_fill":               "#E8E2D0",
        "dropdown_curr_chap":            "#4A1530",
        "sidebar_text":                  "#D8D0B4",
        "sidebar_text_hover":            "#B0A57E",
        "sidebar_opacity":               0.86,
        "library_row_one":               "#230B17",
        "library_row_two":               "#1A0710",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#C0B89C",
        "library_author":                "#BDF2EA",
        "library_narrator":              "#AECFCA",
        "library_percentage":            "#E8E2D0",
        "session_history_row_one":       "#1B2536",
        "session_history_row_two":       "#192230",
        "no_listening_cell":             "#324566",
        "regular_streak_cell":           "#C0B89C",
        "regular_streak_dot":            "#5C584B",
        "longest_streak_dot":            "#E1A65B",
        "bookmark_body":                 "#C0B89C",
        "settings_theme_names_dimmed":   "#BDAF80",
        "placeholder_cover":             "#8A8268",
        "placeholder_library":           "#7D7457",
        "carousel_stripe":               "#67A0CB",
    },
    "Turquoise Days": {
        "bg_deep":                       "#0A1A24",
        "bg_main":                       "#0E2430",
        "bg_sidebar":                    "#0A1A24",
        "bg_dropdown":                   "#143440",
        "panel_opacity_hover":           0.91,
        "text":                          "#9EDED7",
        "text_on_light_bg":              "#0A1A24",
        "accent":                        "#2AA8A0",
        "accent_light":                  "#3AB8B0",
        "accent_dark":                   "#1A6A66",
        "button_text":                   "#0A1A24",
        "slider_progress":               "#E0F0EE",
        "slider_overall_bg":             "#143440",
        "slider_overall_fill":           "#2AA8A0",
        "slider_chapter_bg":             "#143440",
        "slider_chapter_fill":           "#3AB8B0",
        "slider_vol_bg":                 "#143440",
        "slider_vol_fill":               "#2AA8A0",
        "notch_color":                   "#3AB8B0",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#168E86",
        "dropdown_text":                 "#E0F0EE",
        "dropdown_time_text":            "#AFD6D4",
        "sidebar_text":                  "#9DD9D2",
        "sidebar_text_hover":            "#3AB8B0",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#0E2430",
        "library_grid_bg":               "#0E2430",
        "library_row_one":               "#0E2430",
        "library_row_two":               "#142C38",
        "library_item_hover_color":      "#3AB8B0",
        "library_item_hover_alpha":      0.14,
        "library_title":                 "#C2F6EF",
        "library_author":                "#90B8B4",
        "library_narrator":              "#6A908C",
        "library_elapsed":               "#6CA9A5",
        "library_total":                 "#6CA9A5",
        "library_percentage":            "#88DCD6",
        "library_slider_bg":             "#143440",
        "library_slider_fill":           "#2AA8A0",
        "library_input_bg":              "#143440",
        "library_input_text":            "#E0F0EE",
        "session_history_row_one":       "#102936",
        "session_history_row_two":       "#0D212B",
        "longest_streak_cell":           "#0D212B",
        "regular_streak_dot":            "#7FEDE7",
        "longest_streak_dot":            "#7FEDE7",
        "bookmark_body":                 "#4CAAA1",
        "bookmark_icon":                 "#39E6DC",
        "tassel_head":                   "#94DC69",
        "settings_theme_names_dimmed":   "#64C6C1",
        "tab_hover_bg":         "#3AB8B0",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#0A1A24",
        "placeholder_cover":             "#3AB8B0",
    },
    "Urras": {
        "bg_deep":                       "#001219",
        "bg_main":                       "#001B24",
        "bg_sidebar":                    "#001219",
        "bg_dropdown":                   "#001B24",
        "panel_opacity_hover":           0.9,
        "text":                          "#E9D8A6",
        "accent":                        "#0A9396",
        "accent_light":                  "#7FB3A2",
        "accent_dark":                   "#008BA8",
        "slider_progress":               "#FFF6DB",
        "preset_ramp_text_color":        "#E9D8A6",
        "slider_overall_bg":             "#003547",
        "slider_overall_fill":           "#0A9396",
        "slider_chapter_bg":             "#002A38",
        "slider_chapter_fill":           "#83C5BE",
        "slider_vol_bg":                 "#001219",
        "slider_vol_fill":               "#0A9396",
        "dropdown_curr_chap":            "#178083",
        "sidebar_text_hover":            "#94D2BD",
        "sidebar_opacity":               0.6,
        "library_bg":                    "#001B24",
        "library_grid_bg":               "#152C24",
        "library_row_one":               "#001B24",
        "library_row_two":               "#0C202E",
        "library_item_hover_color":      "#64D8CF",
        "library_item_hover_alpha":      0.11,
        "library_title":                 "#7ACAC9",
        "library_author":                "#22BDDD",
        "library_narrator":              "#25A3BD",
        "library_year":                  "#E9D8A6",
        "library_elapsed":               "#9CBAD4",
        "library_total":                 "#9CBAD4",
        "library_percentage":            "#9CBAD4",
        "library_slider_bg":             "#205F60",
        "library_slider_fill":           "#CDC3A3",
        "library_input_bg":              "#06263F",
        "library_input_text":            "#E9D8A6",
        "session_history_row_one":       "#102936",
        "session_history_row_two":       "#0D212B",
        "longest_streak_cell":           "#001B24",
        "regular_streak_dot":            "#EDE37F",
        "longest_streak_dot":            "#EDE37F",
        "bookmark_body":                 "#2BB5A0",
        "bookmark_icon":                 "#1A7360",
        "tassel_cord":                   "#1D28C2",
        "tassel_head":                   "#800004",
        "tassel_fringe":                 "#94B46F",
        "settings_theme_names_dimmed":   "#D3EBEC",
        "focus_marker_palette":         ["#0A9396", "#E9D8A6"],
        "placeholder_cover":             "#94D2BD",
        "placeholder_library":           "#25A3BD",
        "carousel_stripe":               "#A6D2C3",  
    },
    "Violeta": {
        "bg_deep":                       "#140A1A",
        "bg_main":                       "#1E1028",
        "bg_sidebar":                    "#140A1A",
        "bg_dropdown":                   "#2A1838",
        "panel_opacity_hover":           0.93,
        "text":                          "#E8CFF4",
        "text_on_light_bg":              "#140A1A",
        "accent":                        "#B84AB8",
        "accent_light":                  "#D46AD4",
        "accent_dark":                   "#7A2A7A",
        "button_text":                   "#140A1A",
        "slider_progress":               "#E1B9F4",
        "preset_ramp_text_color":        "#E7C9F5",
        "slider_overall_bg":             "#2A1838",
        "slider_overall_fill":           "#B84AB8",
        "slider_chapter_bg":             "#2A1838",
        "slider_chapter_fill":           "#D46AD4",
        "slider_vol_bg":                 "#2A1838",
        "slider_vol_fill":               "#B84AB8",
        "notch_color":                   "#D46AD4",
        "notch_opacity":                 180,
        "dropdown_curr_chap":            "#560656",
        "dropdown_text":                 "#F0E8F4",
        "dropdown_time_text":            "#A080B0",
        "sidebar_text":                  "#C290C2",
        "sidebar_text_hover":            "#C545C5",
        "sidebar_opacity":               0.86,
        "library_bg":                    "#1E1028",
        "library_grid_bg":               "#1E1028",
        "library_row_one":               "#1E1028",
        "library_row_two":               "#261830",
        "library_item_hover_color":      "#D46AD4",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#ECDCF4",
        "library_author":                "#C8A8D8",
        "library_narrator":              "#A080B0",
        "library_elapsed":               "#A080B0",
        "library_total":                 "#A080B0",
        "library_percentage":            "#B84AB8",
        "library_slider_bg":             "#2A1838",
        "library_slider_fill":           "#B84AB8",
        "library_input_bg":              "#2A1838",
        "library_input_text":            "#F0E8F4",
        "tag_list_text_hover":           "#D46AD4",
        "session_history_row_one":       "#23132E",
        "session_history_row_two":       "#1D0F27",
        "longest_streak_cell":           "#2A1838",
        "regular_streak_dot":            "#DBD68E",
        "bookmark_body":                 "#A500A5",
        "bookmark_icon":                 "#D467D4",
        "tassel_head":                   "#D46AD4",
        "tassel_fringe":                 "#CFA3E8",
        "settings_theme_names_dimmed":   "#E7BACF",
        "tab_hover_bg":         "#D46AD4",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#140A1A",
        "placeholder_cover":             "#B858B8",
        "placeholder_library":           "#9B5D85",
    },
    "Waknuk": {
        "bg_deep":                       "#1E2229",
        "bg_main":                       "#2E343E",
        "bg_sidebar":                    "#1E2229",
        "bg_dropdown":                   "#343B45",
        "panel_opacity_hover":           0.89,
        "undo_hover":                    "#777777",
        "text":                          "#A4AFC1",
        "accent":                        "#7E8DA8",
        "accent_light":                  "#95A9C9",
        "accent_dark":                   "#818792",
        "button_text":                   "#C0C8D1",
        "slider_progress":               "#EEEEEE",
        "preset_ramp_text_color":        "#C0C8D1",
        "slider_overall_bg":             "#464E5C",
        "slider_overall_fill":           "#8A9BB5",
        "slider_chapter_bg":             "#464E5C",
        "slider_chapter_fill":           "#A2B2CC",
        "slider_vol_bg":                 "#2E343E",
        "slider_vol_fill":               "#8A9BB5",
        "dropdown_curr_chap":            "#454545",
        "dropdown_expand":               "#7887A1",
        "sidebar_text":                  "#A2B2CC",
        "sidebar_text_hover":            "#CCCCCC",
        "sidebar_opacity":               0.85,
        "library_bg":                    "#262B33",
        "library_grid_bg":               "#262B33",
        "library_row_one":               "#262B33",
        "library_row_two":               "#2B313A",
        "library_item_hover_color":      "#95A9C9",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#D3DAE6",
        "library_author":                "#95A9C9",
        "library_narrator":              "#8790A0",
        "library_elapsed":               "#B4BFD0",
        "library_total":                 "#7F8A9C",
        "library_percentage":            "#95A9C9",
        "library_slider_bg":             "#1A1E24",
        "library_slider_fill":           "#8BA3CC",
        "library_input_bg":              "#1E2229",
        "library_input_text":            "#A4AFC1",
        "session_history_row_one":       "#333A45",  
        "session_history_row_two":       "#2C333D",
        "no_listening_cell":             "#1E3352",
        "regular_streak_dot":            "#E4AAC2",
        "bookmark_body":                 "#586372",
        "bookmark_icon":                 "#A2B2CC",
        "tassel_head":                   "#144486",
        "settings_theme_names_dimmed":   "#BBBBBB",
        "focus_marker_palette":         ["#22BBBE", "#E55656"],
        "kbdnav_fill_highlight":         "#4D8790",
        "placeholder_cover":             "#8BA3CC",
        "carousel_bg":                   "#1E2229",
        "carousel_stripe":               "#17C424",
    },
    "Wasp Factory": {
        "bg_deep":                       "#121212",
        "bg_main":                       "#1E1E1E",
        "bg_sidebar":                    "#121212",
        "bg_dropdown":                   "#1E1E1E",
        "panel_opacity_hover":           0.9,
        "text":                          "#E8BC6C",
        "accent":                        "#E67E22",
        "accent_light":                  "#F39C12",
        "accent_dark":                   "#A04000",
        "button_text":                   "#320E0E",
        "slider_progress":               "#FBE9C6",
        "preset_ramp_text_color":        "#FFD993",
        "preset_ramp_dark_end":          "#8A0B03",
        "slider_overall_bg":             "#333333",
        "slider_overall_fill":           "#E67E22",
        "slider_chapter_bg":             "#252525",
        "slider_chapter_fill":           "#8B4513",
        "slider_vol_bg":                 "#121212",
        "slider_vol_fill":               "#D35400",
        "dropdown_curr_chap":            "#7D3E11",
        "sidebar_text_hover":            "#F39C12",
        "sidebar_opacity":               0.8,
        "library_bg":                    "#161616",
        "library_grid_bg":               "#161616",
        "library_row_one":               "#161616",
        "library_row_two":               "#1C1A18",
        "library_item_hover_color":      "#E67E22",
        "library_item_hover_alpha":      0.15,
        "library_title":                 "#F0D9A8",
        "library_author":                "#E67E22",
        "library_narrator":              "#9E8A6A",
        "library_elapsed":               "#E8BC6C",
        "library_total":                 "#8C7552",
        "library_percentage":            "#F39C12",
        "library_slider_bg":             "#0E0E0E",
        "library_slider_fill":           "#E67E22",
        "library_input_bg":              "#121212",
        "library_input_text":            "#E8BC6C",
        "tag_list_text_hover":           "#E29002",
        "session_history_row_one":       "#242424",  
        "session_history_row_two":       "#1A1A1A",
        "no_listening_cell":             "#3B2D21",
        "longest_streak_cell":           "#2E3540",
        "regular_streak_dot":            "#EDD47E",
        "bookmark_icon":                 "#8A582D",
        "settings_theme_names_dimmed":   "#BCB6BB",
        "placeholder_cover":             "#E8BC6C",
        "placeholder_title":             "#E0AE51",
        "placeholder_author":            "#E67E22",
        "carousel_bg":                   "#381D19",
        "carousel_stripe":               "#B4691D",
    },
    "Waste Lands": {
        "bg_deep":                       "#1A1A1A",
        "bg_main":                       "#2F2F2F",
        "bg_sidebar":                    "#1A1A1A",
        "bg_dropdown":                   "#2F2F2F",
        "panel_opacity_hover":           0.91,
        "text":                          "#E8D8B2",
        "accent":                        "#B8860B",
        "accent_light":                  "#DAA520",
        "accent_dark":                   "#8B6914",
        "slider_progress":               "#FFF2CC",
        "preset_ramp_text_color":        "#E8D8B2",
        "preset_ramp_dark_end":          "#5E420D",
        "slider_overall_bg":             "#404040",
        "slider_overall_fill":           "#B8860B",
        "slider_chapter_bg":             "#262626",
        "slider_chapter_fill":           "#A67C00",
        "slider_vol_bg":                 "#1A1A1A",
        "slider_vol_fill":               "#B8860B",
        "dropdown_curr_chap":            "#7A5907",
        "sidebar_text_hover":            "#DAA520",
        "sidebar_opacity":               0.68,
        "library_bg":                    "#262522",
        "library_grid_bg":               "#262522",
        "library_row_one":               "#262522",
        "library_row_two":               "#2C2A26",
        "library_item_hover_color":      "#DAA520",
        "library_item_hover_alpha":      0.11,
        "library_title":                 "#EDE0BF",
        "library_author":                "#DAA520",
        "library_narrator":              "#A39A82",
        "library_elapsed":               "#D9C9A0",
        "library_total":                 "#8F8670",
        "library_percentage":            "#DAA520",
        "library_slider_bg":             "#1A1A1A",
        "library_slider_fill":           "#B8860B",
        "library_input_bg":              "#1A1A1A",
        "library_input_text":            "#E8D8B2",
        "tag_list_text_hover":           "#DAA520",
        "session_history_row_one":       "#292929",  
        "session_history_row_two":       "#242424",
        "longest_streak_cell":           "#2E3540",
        "regular_streak_dot":            "#EDD47E",
        "bookmark_body":                 "#B8860B",
        "bookmark_icon":                 "#4E1212",
        "tassel_head":                   "#4B0D45",
        "tassel_fringe":                 "#247078",
        "settings_theme_names_dimmed":   "#A6ADAE",
        "placeholder_cover":             "#938B64",
        "placeholder_author":            "#B8860B",
        "carousel_stripe":               "#C7C69F",
    },
    "Winterfell": {
        "bg_deep":                       "#212529",
        "bg_main":                       "#343A40",
        "bg_sidebar":                    "#212529",
        "bg_dropdown":                   "#343A40",
        "panel_opacity_hover":           0.9,
        "text":                          "#DDFBFB",
        "text_on_light_bg":              "#111111",
        "accent":                        "#6C757D",
        "accent_light":                  "#DEE2E6",
        "accent_dark":                   "#343A40",
        "button_text":                   "#BBBBBB",
        "button_play":                   "#9BE4E5",
        "slider_progress":               "#FFFFFF",
        "preset_ramp_text_color":        "#E8D8B2",
        "slider_overall_bg":             "#495057",
        "slider_overall_fill":           "#9BE4E5",
        "slider_chapter_bg":             "#2C3136",
        "slider_chapter_fill":           "#CED4DA",
        "slider_vol_bg":                 "#212529",
        "slider_vol_fill":               "#ADB5BD",
        "dropdown_curr_chap":            "#829D98",
        "sidebar_text_hover":            "#9EA9AF",
        "sidebar_opacity":               0.7,
        "library_bg":                    "#2A2F34",
        "library_grid_bg":               "#2A2F34",
        "library_row_one":               "#2A2F34",
        "library_row_two":               "#30363C",
        "library_item_hover_color":      "#9BE4E5",
        "library_item_hover_alpha":      0.13,
        "library_title":                 "#E6F7F7",
        "library_author":                "#9BE4E5",
        "library_narrator":              "#8FA3A8",
        "library_elapsed":               "#C5D9DB",
        "library_total":                 "#7F9196",
        "library_percentage":            "#9BE4E5",
        "library_slider_bg":             "#1C2024",
        "library_slider_fill":           "#9BE4E5",
        "library_input_bg":              "#212529",
        "library_input_text":            "#DDFBFB",
        "session_history_row_one":       "#2F3640",
        "session_history_row_two":       "#2A313B",
        "longest_streak_cell":           "#2E3540",
        "regular_streak_dot":            "#C8F8F9",
        "bookmark_icon":                 "#9BE4E5",
        "tassel_head":                   "#9BE4E5",
        "tassel_fringe":                 "#96B2B3",
        "settings_theme_names_dimmed":   "#DDDDDD",
        "placeholder_cover":             "#9BE4E5",
        "placeholder_library":           "#8FB2B2",
        "carousel_stripe":               "#A3D8D7",
        "gradient_bg_start":             "#343A40",
        "gradient_bg_end":               "#9BE4E5",
        "gradient_bg_angle":             180,
        "gradient_bg_split":             0.82,
    },
    "Yellow Wallpaper": {
        "bg_deep":                       "#1A1812",
        "bg_main":                       "#24201A",
        "bg_sidebar":                    "#1A1812",
        "bg_dropdown":                   "#342E24",
        "panel_opacity_hover":           0.91,
        "undo_hover":                    "#A18C41",
        "text":                          "#D9C89E",
        "text_on_light_bg":              "#1A1812",
        "accent":                        "#E8B020",
        "accent_light":                  "#F0C838",
        "accent_dark":                   "#A07818",
        "button_text":                   "#1A1812",
        "slider_progress":               "#F8F0E0",
        "preset_ramp_text_color":        "#261A03",
        "slider_overall_bg":             "#342E24",
        "slider_overall_fill":           "#E8B020",
        "slider_chapter_bg":             "#342E24",
        "slider_chapter_fill":           "#F0C838",
        "slider_vol_bg":                 "#342E24",
        "slider_vol_fill":               "#E8B020",
        "notch_color":                   "#F0C838",
        "notch_opacity":                 170,
        "dropdown_curr_chap":            "#755910",
        "dropdown_text":                 "#F8F0E0",
        "dropdown_time_text":            "#DBBE84",
        "sidebar_text":                  "#D4B96B",
        "sidebar_text_hover":            "#B28A16",
        "sidebar_opacity":               0.84,
        "library_bg":                    "#24201A",
        "library_grid_bg":               "#24201A",
        "library_row_one":               "#24201A",
        "library_row_two":               "#2C281E",
        "library_item_hover_color":      "#F0C030",
        "library_item_hover_alpha":      0.12,
        "library_title":                 "#F2E2C2",
        "library_author":                "#D0C0A0",
        "library_narrator":              "#A89878",
        "library_elapsed":               "#8F836B",
        "library_total":                 "#8F836B",
        "library_percentage":            "#E8B020",
        "library_slider_bg":             "#342E24",
        "library_slider_fill":           "#E8B020",
        "library_input_bg":              "#342E24",
        "library_input_text":            "#F8F0E0",
        "tag_list_text_hover":           "#F1C616",
        "session_history_row_one":       "#292929",  
        "session_history_row_two":       "#242424",
        "longest_streak_cell":           "#2E3540",
        "regular_streak_dot":            "#FFEFB5",
        "longest_streak_dot":            "#EDD47E",
        "bookmark_body":                 "#E8B020",
        "bookmark_icon":                 "#A07818",
        "tassel_head":                   "#A07818",
        "tassel_fringe":                 "#775410",
        "settings_theme_names_dimmed":   "#AF904D",
        "tab_hover_bg":         "#F0C030",
        "tab_hover_opacity":    0.85,
        "tab_hover_text":       "#1A1812",
        "placeholder_cover":             "#E8B020",
        "placeholder_library":           "#BFA136",
        "carousel_stripe":               "#DEC35E",
    },
}

def _hex_to_rgb(hex_str):
    h = hex_str.lstrip('#')
    return ",".join(str(int(h[i:i+2], 16)) for i in (0, 2, 4))


def _hex_to_rgb_tuple(hex_str, fallback):
    h = (hex_str or fallback).lstrip('#')
    if len(h) != 6:
        h = fallback.lstrip('#')
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))



# --- Colours chosen by measured contrast (the file-details notice, Plan_261224) -------------
# WCAG 2 relative luminance and contrast ratio. Measured against bg_main, the panel's own
# colour, as Pryme measured them (2026-12-24): accent was under 3:1 in 15 of the 62 themes and
# accent_light under 4.5:1 in 7; only text reached 4.5:1 everywhere.

TEXT_CONTRAST = 4.5          # normal-size text (WCAG AA)
NON_TEXT_CONTRAST = 3.0      # graphics, such as the changed-field bar (WCAG 1.4.11)


def _luminance(rgb) -> float:
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(a, b) -> float:
    """Contrast of two colours, each '#RRGGBB' or an (r, g, b) tuple."""
    la = _luminance(_hex_to_rgb_tuple(a, "#000000") if isinstance(a, str) else a)
    lb = _luminance(_hex_to_rgb_tuple(b, "#000000") if isinstance(b, str) else b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _mix(a, b, t):
    """a moved toward b by t (0..1), as (r, g, b)."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _rgb_hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*rgb)


def readable_color(color, backgrounds, minimum, toward):
    """``color`` if it reaches ``minimum`` contrast against every colour in ``backgrounds``,
    else the nearest colour that does on the way from it to ``toward`` (the theme's text),
    then on to black or white. Returns '#RRGGBB'."""
    rgb = _hex_to_rgb_tuple(color, "#888888")
    bgs = [_hex_to_rgb_tuple(b, "#000000") if isinstance(b, str) else b for b in backgrounds]

    def ok(c):
        return all(contrast_ratio(c, b) >= minimum for b in bgs)
    if ok(rgb):
        return _rgb_hex(rgb)
    dark_bg = sum(_luminance(b) for b in bgs) / len(bgs) < 0.18
    extreme = (255, 255, 255) if dark_bg else (0, 0, 0)
    for start, end in ((rgb, _hex_to_rgb_tuple(toward, "#FFFFFF")),
                       (_hex_to_rgb_tuple(toward, "#FFFFFF"), extreme)):
        for i in range(1, 51):
            c = _mix(start, end, i / 50)
            if ok(c):
                return _rgb_hex(c)
    return _rgb_hex(extreme)


def _best_extreme(rgb) -> str:
    return "#000000" if contrast_ratio(rgb, "#000000") >= contrast_ratio(rgb, "#FFFFFF") \
        else "#FFFFFF"


def file_notice_colors(t: dict) -> dict:
    """The file-details notice's colours for resolved theme ``t``: each the theme's usual
    colour where it measures well enough, else the nearest one that does (moved toward the
    theme's text, then black or white).
    - row 1: text at 80% on bg_main, 4.5:1;
    - the link: accent_light on bg_main, 4.5:1;
    - the buttons, styled like the app's other buttons: accent at rest, accent_light hovered,
      accent_dark pressed, each fill 3:1 on bg_main (WCAG 1.4.11; a pressed accent_dark that
      doesn't reach it uses the rest fill), and the text on each fill
      button_text_for_accent's colour if it reaches 4.5:1 there;
    - the changed-field bar: accent on bg_main, 3:1."""
    bg = _hex_to_rgb_tuple(t.get('bg_main'), "#000000")
    text = t.get('text', '#FFFFFF')
    dim_text = _rgb_hex(_mix(bg, _hex_to_rgb_tuple(text, "#FFFFFF"), 0.80))
    accent = t.get('accent', '#9D4EDD')
    light = t.get('accent_light', accent)
    dark = t.get('accent_dark', accent)
    usual_button_text = button_text_for_accent(t)
    fills, texts = [], []
    for colour in (accent, light, dark):
        if colour is dark and contrast_ratio(dark, bg) < NON_TEXT_CONTRAST:
            # Pressed lasts a click (the notice then fades): the rest fill, rather than a
            # dark accent lightened past the rest colour.
            fill = fills[0]
        else:
            fill = readable_color(colour, [bg], NON_TEXT_CONTRAST, text)
        fills.append(fill)
        texts.append(readable_color(usual_button_text, [fill], TEXT_CONTRAST,
                                    _best_extreme(_hex_to_rgb_tuple(fill, "#000000"))))
    return {
        'text': readable_color(dim_text, [bg], TEXT_CONTRAST, text),
        'link': readable_color(light, [bg], TEXT_CONTRAST, text),
        'button_fills': fills,           # rest, hovered, pressed
        'button_texts': texts,
        'bar': readable_color(accent, [bg], NON_TEXT_CONTRAST, text),
    }


def _resolve_ramp_bright_end(theme):
    """The hex color the Sleep/Speed/Sprint preset ramp's BRIGHTEST step (and,
    as of 2026-10-03, `button_text_for_accent`'s own background — see that
    function) actually blends/paints toward, resolving the same override
    chain `preset_ramp_rgb` uses: `preset_ramp_bright_end` override, else the
    DARKER of `gradient_accent_start`/`gradient_accent_end` when a theme sets
    a real accent gradient (what `_get_gradient_style` actually paints for
    every accent-background button — flat `accent` is otherwise unreachable
    dead code once gradient keys are set), else flat `accent`.

    Extracted 2026-10-03 so `preset_ramp_rgb` and `button_text_for_accent`
    cannot drift out of sync the way two independently-maintained copies of
    this resolution would risk — same concern as the upsert_book/
    upsert_books_batch sync rule and `_kbdnav_fill_rgb`'s own extraction note
    elsewhere in this file. See `preset_ramp_rgb`'s docstring for the full
    narrative of why this resolution exists (the Dorian Gray gradient-vs-flat-
    accent mismatch) and `button_text_for_accent`'s for why it also needs it
    (End of chapter/Set must stay visually consistent with the ramp sitting
    right next to it — reported live when a per-theme preset_ramp_bright_end
    tune didn't carry over to those buttons)."""
    bright_end_hex = theme.get('preset_ramp_bright_end')
    if bright_end_hex:
        return bright_end_hex
    grad_start = theme.get('gradient_accent_start')
    grad_end = theme.get('gradient_accent_end')
    if grad_start and grad_end:
        start_rgb = _hex_to_rgb_tuple(grad_start, '#888888')
        end_rgb = _hex_to_rgb_tuple(grad_end, '#888888')
        start_val = colorsys.rgb_to_hsv(*(c / 255 for c in start_rgb))[2]
        end_val = colorsys.rgb_to_hsv(*(c / 255 for c in end_rgb))[2]
        return grad_end if end_val <= start_val else grad_start
    return theme.get('accent')


def _resolve_ramp_grid_button_style(theme, accent_style):
    """QSS `background` value for End of chapter/Set (`#panel_grid_eoc_btn`/
    `#panel_grid_set_btn`, Sleep/Sprint) — the preset ramp's OWN flat
    brightest-step color (`_resolve_ramp_bright_end`) by default, or
    `accent_style` (the generic QPushButton rule's own gradient-or-flat-
    accent style) unchanged when the theme sets
    `preset_ramp_grid_buttons_keep_default`.

    WHY THIS EXISTS (2026-10-03, live-reported with 5 theme screenshots:
    Sunspear, Driftmark, Dorian Gray, Camorr, Fire and Blood). These two
    buttons sit directly beside the ramp's own last/brightest step and used
    to paint via the generic QPushButton rule's `accent_style` — which is a
    REAL GRADIENT whenever `gradient_accent_start`/`gradient_accent_end` are
    set (`_get_gradient_style`), while the ramp itself (`preset_ramp_rgb`)
    is ALWAYS a flat blended color, never a gradient. On a theme with
    gradient keys, that put a visibly gradiented button right next to a flat
    one — reported as discordant on Sunspear/Dorian Gray (both have gradient
    keys). A SECOND, independent cause of the same symptom was found on
    Gravity's Rainbow, which has NO gradient keys at all: its
    `preset_ramp_bright_end` override (`#E4DA42`) only ever fed
    `preset_ramp_rgb`/`button_text_for_accent`'s own background — it never
    reached these two buttons, which kept painting flat `accent` (`#00FF00`)
    regardless, producing a plain flat-color mismatch instead of a
    gradient-vs-flat one. `_resolve_ramp_bright_end` already resolves BOTH
    cases correctly (override, then darker gradient endpoint, then flat
    accent) and was already proven correct for the ramp's own background —
    reusing it here, rather than inventing a third independent resolution,
    is what closes both causes with one fix (same reasoning as that
    function's own "cannot drift out of sync" extraction note).

    `preset_ramp_grid_buttons_keep_default` opts a theme OUT when Pryme
    judged the OLD accent_style look better there specifically, checked live
    theme-by-theme: Gravity's Rainbow, Shade of the Evening, Driftmark.
    Every other theme folds in by default — no new key needed per-theme,
    since most needed the fix and only a few needed to keep the old look.
    """
    if theme.get('preset_ramp_grid_buttons_keep_default'):
        return accent_style
    return _resolve_ramp_bright_end(theme)


# Sleep/Speed preset-button ramp. Reproduces the span of the OLD alpha ramp
# (75..255 out of 255) as colour-mix ratios, so the visual progression is unchanged
# while the emitted colours are fully opaque. See preset_ramp_rgb.
_RAMP_MIN_MIX = 75 / 255
_RAMP_MAX_MIX = 1.0
# Boosts the ramp's BRIGHTNESS (HSV value) floor ahead of where a plain linear-RGB
# blend would put it — see preset_ramp_rgb's "2026-10-02 brightness-eased blend"
# note for why. <1.0 front-loads the value rise (val_ratio = ratio**_RAMP_VALUE_
# EASE_POWER is > ratio for every ratio in (0,1)); 1.0 would disable the boost
# (the floor would never exceed the plain blend's own value, so max() always
# picks the plain blend). 0.5 was the lowest tried that still held worst-case
# contrast steady (see that note) without visibly flattening the top of the ramp.
_RAMP_VALUE_EASE_POWER = 0.5


def preset_ramp_rgb(theme, index, count):
    """OPAQUE "r,g,b" string for step `index` of `count` in the Sleep/Speed preset
    ramp — blended from the panel background toward the theme accent.

    Callers emit it as `rgb({...})`, never `rgba(...)`. Returns a plain string
    rather than a QColor because this module is deliberately Qt-free (it builds
    stylesheet text and imports only `math`).

    WHY THIS EXISTS (2026-07-28, user-found with screenshots). Both panels built the
    ramp by varying ALPHA on the accent —
    `alpha = int(75 + (180 * (i / (n - 1))))`, emitted as
    `background-color: rgba(r, g, b, alpha)` — so the low-alpha buttons were only
    ~29% opaque and composited against whatever sat behind the panel. Since every
    theme's `panel_opacity_hover` is 0.88-0.95, that meant the COVER ART showed
    through: the words "INFINITE JEST" were legible inside the Playback-speed grid.

    The ramp is meant to be a purely visual progression — buttons reading as
    progressively stronger toward the longer durations / higher speeds. Alpha
    achieved that but with a side effect on everything behind it. Blending the same
    ratio in COLOUR SPACE looks the same on an opaque panel and cannot bleed.

    The blend base is `bg_main`, which is what the old alpha was compositing against
    in the normal case, so the appearance is preserved rather than re-tuned.

    NOTE for the three-state panel background (Transparent | Frosty glass | Opaque,
    TODO.md): this is what makes that safe. Under Opaque the old bug would have been
    invisible rather than fixed; under Transparent it would have been worse.

    2026-10-02 brightness-eased blend (TODO.md "Some themes need a preset-ramp
    colour override"). The plain linear-RGB blend above interpolates hue,
    saturation AND brightness at the same rate, so on a theme whose `bg_main`
    and `accent` share a hue (common for a themed accent color — e.g. Area X:
    bg_main #0F1A0F, accent #2EAA4A, both green), the LOW end of the ramp sits
    close to `bg_main`'s own brightness and stays visibly dark/muddy for several
    steps before climbing — live-reported ("the original intent was to tighten
    the spectrum... especially brightening the dark button, which clashed both
    with the text and the background"). Pairing that with ramp_step_text_hex's
    per-step black/white text pick (below) made it WORSE in a different way: the
    dark end's text read white, the bright end's text read black, and because
    the background brightness barely moved for the first several steps while
    the later steps caught up fast, the white->black TEXT crossover landed in a
    narrow band and looked like a sudden flip rather than a gradient — also
    reported live ("this works well up to 2.50, then it goes black all of a
    sudden").

    Fix attempt 1 (reverted): blend hue AND saturation AND value all in HSV at
    the same eased rate. This DID brighten the low end and DID spread the text
    crossover, but introduced a worse, independent bug on any theme whose
    `bg_main` and `accent` sit far apart on the hue wheel (10 of 62 real themes
    have a >72-degree hue gap, e.g. Blindsight: near-gray bg_main, blue accent).
    HSV interpolates hue along the SHORT way around the wheel regardless of
    whether that path passes through unrelated colors — Blindsight's low ramp
    steps came out a muddy yellow-brown, a hue neither endpoint has at all, and
    the synthetic regression test below (`test_progression_is_monotonic_toward_
    the_accent`, purple bg -> red accent) caught this immediately: the mid-ramp
    swung through cyan/green/yellow/orange before reaching red, so distance-to-
    accent stopped being monotonic. The ORIGINAL plain-linear-RGB blend never had
    this problem — RGB-space interpolation always takes the direct straight-line
    path between two colors, never an indirect one through a third hue.

    Fix (shipped): blend hue AND saturation in plain linear RGB, exactly as the
    original blend did (so the straight-line hue path — and the "no backwards
    rainbow" guarantee that comes with it — is preserved exactly), and apply the
    brightness boost as a SEPARATE floor on top: convert the already-blended RGB
    to HSV, compute what value the step WOULD have at a brightness-eased ratio
    (`ratio ** _RAMP_VALUE_EASE_POWER`, interpolating only `bg_main`'s and
    `accent`'s OWN value numbers, not full HSV reconstruction), and take
    whichever of the naturally-blended value or the eased target is higher
    (`max(...)` — a floor, never darkens a step the plain blend already made
    bright enough). Verified against all 62 real themes: worst-case black/white
    text contrast at any step is 4.59:1 (matching the original blend's own
    4.58-4.59:1 floor — the boost costs nothing) and the monotonic-distance-to-
    accent property holds on all 62, not just the synthetic test case.
    """
    # preset_ramp_dark_end/preset_ramp_bright_end (optional, Pryme's own request
    # 2026-10-02): per-theme overrides for the ramp's own two endpoints, checked
    # BEFORE bg_main/accent. For a theme whose bg_main/accent pair still produces
    # a ramp that's hard to make legible even after the brightness-floor boost
    # above (e.g. Violeta, Fire and Blood — both landed in the 2.3-3.0 worst-case
    # contrast band in ramp_text_colors' own verification), this lets the ramp
    # itself start/end somewhere other than the theme's literal bg_main/accent,
    # independent of fixing the text color alone. Resolved via
    # _resolve_ramp_bright_end, which also handles the gradient_accent_start/
    # gradient_accent_end fallback (see that function's own docstring for the
    # 2026-10-03 Dorian Gray mismatch this was built to fix) — shared with
    # button_text_for_accent so the two surfaces can't drift apart again.
    base = _hex_to_rgb_tuple(theme.get('preset_ramp_dark_end', theme.get('bg_main')), '#000000')
    accent = _hex_to_rgb_tuple(_resolve_ramp_bright_end(theme), '#888888')
    span = max(1, count - 1)
    ratio = _RAMP_MIN_MIX + (_RAMP_MAX_MIX - _RAMP_MIN_MIX) * (index / span)

    r = base[0] + (accent[0] - base[0]) * ratio
    g = base[1] + (accent[1] - base[1]) * ratio
    b = base[2] + (accent[2] - base[2]) * ratio
    hue, sat, val = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

    base_val = colorsys.rgb_to_hsv(*(c / 255 for c in base))[2]
    accent_val = colorsys.rgb_to_hsv(*(c / 255 for c in accent))[2]
    eased_ratio = ratio ** _RAMP_VALUE_EASE_POWER
    boosted_val = base_val + (accent_val - base_val) * eased_ratio
    final_val = max(val, boosted_val)

    nr, ng, nb = colorsys.hsv_to_rgb(hue, sat, final_val)
    return ",".join(str(round(c * 255)) for c in (nr, ng, nb))


def _relative_luminance(r, g, b):
    """WCAG relative luminance (0..1) for an sRGB triple. Shared by
    ramp_text_colors' black/white direction pick — see that function for why
    this exists instead of reusing `button_text`."""
    def lin(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = lin(r), lin(g), lin(b)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _wcag_contrast(rgb1, rgb2):
    l1, l2 = _relative_luminance(*rgb1), _relative_luminance(*rgb2)
    l1, l2 = max(l1, l2), min(l1, l2)
    return (l1 + 0.05) / (l2 + 0.05)


_RAMP_TEXT_TARGET_CONTRAST = 3.0  # relaxed from the 4.5 AA floor — see ramp_text_colors
_RAMP_TEXT_SAT = 0.5              # fixed tint strength for every step (no per-step variation)
_RAMP_TEXT_VALUE_STEP = 0.005     # search granularity easing value toward the opposite anchor
_RAMP_TEXT_MAX_VALUE_TRAVEL = 0.3  # caps how far a step's value may wander from the ramp's chosen
                                    # anchor before falling back to desaturating instead — see the
                                    # inline comment at its use site in ramp_text_colors for why an
                                    # uncapped sweep can silently reach the OPPOSITE pole
_RAMP_TEXT_DESAT_STEP = 0.02      # search granularity for the sat-only fallback below
_RAMP_TEXT_COVER_SAT_TIE_EPSILON = 0.03  # cover-theme direction-pick (is_cover_theme=True):
                                           # below this average-saturation gap between the two
                                           # directions' results, fall back to comparing contrast
                                           # instead — see ramp_text_colors' is_cover_theme docstring
_RAMP_TEXT_COVER_SAT_FLOOR = 0.15  # cover-theme path's desaturation floor — the named-theme
                                     # path's own fallback can desaturate all the way to 0 (pure
                                     # black/white), which is correct there (verified against all
                                     # 62 hand-tuned themes) but on a cover theme with a bright/
                                     # saturated accent (e.g. a vivid green) left several LATER
                                     # ramp steps a hair from pure white — "Pure white with many
                                     # covers," reported live. This floor trades contrast margin
                                     # for guaranteed visible hue; see ramp_text_colors' docstring


def ramp_text_colors(theme, count, is_cover_theme=False):
    """List of `count` "#rrggbb" text colors, one per `preset_ramp_rgb` step
    (index 0..count-1), for the Sleep/Speed/Sprint preset-ramp buttons.

    WHY THIS EXISTS (TODO.md "Some themes need a preset-ramp colour override").
    The ramp blends `bg_main` -> `accent` per step, so its background spans
    near-bg-dark to full-accent-bright within a single button row. The three
    call sites (SleepTimerPanel/SpeedControlsPanel/SprintPanel._apply_preset_
    ramp_colors) used to paint EVERY step with one flat `button_text` color —
    correct for a regular button with a fixed accent background, but wrong
    once the background itself is a gradient. A scan of all 62 themes found
    49 with severe (<3:1) contrast failures against their own `button_text`
    and 11 more borderline — effectively universal, not "some themes."

    THREE DESIGNS WERE TRIED AND REJECTED LIVE before this one, each killed by
    a specific screenshot, worth recording so a future pass doesn't re-walk
    the same path:

    1. Per-step black/white pick (whichever of pure black/white has better
       contrast at THAT step). Mathematically solid (worst case 4.59:1 across
       all 62 themes) but rejected on sight: "I hope you won't leave them just
       white and black" — flat, colorless, ignores the theme's own palette.

    2. Per-step black/white TINTED toward a theme hue, searching tint strength
       per step to hold >=4.5:1. Restored color, but inherited problem 1's
       deeper issue: a ramp whose low end is still fairly dark (even after a
       brightness boost — see preset_ramp_rgb's own history above) crosses
       the black/white contrast tie-break partway through the row, so the
       text SNAPS from light to dark at that crossover. Rejected live against
       a real screenshot: "this works well up to 2.50, then it goes black all
       of a sudden... not aesthetically pleasing at all."

    3. Per-step direction + value sweep targeting a lower 3.0 contrast bar
       (still deciding light-vs-dark independently at each step). This FIXED
       problem 2's abruptness on the themes it was checked against, but a
       theme whose ramp passes back and forth across the midpoint luminance
       more than once (reproduced live on "Violeta": a purple accent whose
       low ramp steps favor white text and high steps favor black) can still
       flip mid-ramp under a per-step decision — the exact class of jump
       already rejected once. Pryme's explicit call when this was found:
       "aim for consistent dark or bright text anyway. I don't [want] those
       abrupt switches" — i.e. a few steps being somewhat under-contrasted is
       preferable to ANY mid-ramp flip.

    SHIPPED: decide light-vs-dark ONCE per whole ramp (not per step), then
    ease only the VALUE continuously from that one anchor across every step —
    guarantees zero flips within a row, by construction. Direction is chosen
    by comparing the ramp's AVERAGE contrast (not worst-case min, which can
    be skewed by one outlier step) toward a fully-saturated white-anchored vs
    black-anchored candidate; whichever wins on average governs every step.
    Each step then eases its own VALUE from that anchor (1.0 or 0.0) toward
    the opposite extreme only as far as needed to clear
    `_RAMP_TEXT_TARGET_CONTRAST` (3.0, not full AA 4.5 — Pryme's own call once
    the ramp's brightened low end made the stricter target unnecessary: "I
    think we can get away with less contrast"). A step near the ramp's own
    midpoint sometimes cannot reach 3.0 purely by moving value (its
    background is too close to a mid-gray for ANY single hue/anchor to
    satisfy, the same unavoidable "midpoint valley" problem `preset_ramp_rgb`
    itself has) — for those, saturation is additionally reduced toward
    neutral at the anchor's own extreme value, which strictly improves
    contrast without ever pulling value away from the chosen anchor (so it
    still cannot reintroduce a flip). Verified against all 62 real themes:
    only 3 have any step below the 3.0 target at all (worst case 2.71:1, on
    Violeta, whose two endpoints are both purple hues — pure black/white
    literally cannot do much better there either), and the chosen single
    direction holds across every step of every other theme's ramp.

    Returns a list rather than a single value (unlike `preset_ramp_rgb`,
    which is naturally per-step) because the direction decision needs the
    WHOLE ramp's backgrounds up front — call it once per `_apply_preset_ramp_
    colors` pass, not once per button.

    OPTIONAL per-theme overrides, checked in this order:

    1. `preset_ramp_text_color` ("#rrggbb") — the LITERAL text color, used
       verbatim for every step, no derivation at all. For a theme where even
       the hue-based derivation below doesn't land where wanted — e.g. a
       request to set it to pure red specifically to CONFIRM it is being
       used as given, not as a seed for further HSV math (2026-10-02: the
       hue-only override below was initially the only lever, but a hue alone
       can still end up invisible — HSV value=0/1 is always exactly
       black/white regardless of hue — which is a derivation artifact, not
       what "I want the text to be what I set" asked for). When this key is
       set, every other step of this function is skipped entirely; contrast
       against individual ramp steps is the theme author's own
       responsibility at that point, same as `button_text` already is
       elsewhere in this file.
    2. `preset_ramp_text_hue` ("#rrggbb") — only the HUE is read; saturation
       and value are still computed per step by this function, same as the
       derived button_text/accent chain below. Use this instead of (1) when
       the goal is still "pick the right FAMILY of color, let the function
       keep guaranteeing contrast" rather than "use exactly this color."
    3. Derived from `button_text`/`text_on_light_bg`/`text` (whichever the
       theme already uses for buttons), falling back to `accent`'s hue when
       that color is near-achromatic — the default when neither override is
       set.

    Belongs in `_NO_BASE_INHERIT_KEYS` if either key is ever set on "The
    Color Purple" (see that tuple's own doc note) — not there yet because no
    theme has needed it.

    `is_cover_theme` (2026-10-03): the direction-pick below (tinted white vs.
    tinted black candidate, by average contrast) was built and tuned entirely
    against NAMED themes — Pryme's own hand-tuning pass worked through all 62
    of them and confirmed the result legible everywhere, with `is_cover_theme`
    left False (the default) at every one of their call sites. It silently
    breaks on a cover-art-derived theme (`cover_theme.build_cover_theme`):
    those dicts are far less saturated/contrasty than a hand-authored theme
    (no `button_text`/`text_on_light_bg`, a `text` key around sat~0.2), so the
    ramp's own ~14-step ramp sits in a narrow mid-luminance band where BOTH
    tinted candidates score low average contrast and black wins by sheer
    accident of being untinted at val=0 — reported live, 7 of 7 tested cover
    art pieces all resolving to flat black regardless of how dark/light the
    ramp buttons actually looked. Pryme's own framing, twice: "I don't want
    pure blacks and whites... There should be something that would fit the
    theme's dominant colors better" and "I am talking about cover art based
    by the way. I already handled the named [themes]." So this parameter
    gates a SECOND, cover-theme-only algorithm that trades a lower contrast
    floor for staying visibly tinted: it runs the full per-step search in
    BOTH directions, then keeps whichever direction's results have the
    HIGHER average saturation (closer to the theme's own hue) rather than
    the higher average contrast — breaking only the tie (within
    `_RAMP_TEXT_COVER_SAT_TIE_EPSILON`) on contrast. Verified this does NOT
    touch a single one of the 62 named themes' output (the parameter is only
    ever True from a caller that already knows, via `get_committed_theme()`
    returning a dict rather than a theme name, that it's resolving a cover
    theme) — see test_preset_ramp.py for the full before/after sweep.
    """
    literal_hex = theme.get('preset_ramp_text_color')
    if literal_hex:
        return [literal_hex] * count

    def _hue_of(hex_str, fallback='888888'):
        h = (hex_str or '').lstrip('#')
        if len(h) != 6:
            h = fallback
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        return colorsys.rgb_to_hsv(r, g, b)

    override_hex = theme.get('preset_ramp_text_hue')
    if override_hex:
        hue, _sat, _val = _hue_of(override_hex)
    else:
        src_hex = theme.get('button_text', theme.get('text_on_light_bg', theme.get('text', '#888888')))
        hue, src_sat, _val = _hue_of(src_hex)
        # button_text is near-achromatic on 13 of 62 themes (sat < 0.1) — its hue is then
        # meaningless rounding noise (HSV defines hue=0 for any gray), not a real color, so
        # tinting toward it would impose a stray reddish cast unrelated to the theme. Fall
        # back to accent's hue, which always carries real color even on a near-black/white
        # button_text theme (e.g. Blindsight: button_text #0A0A0A but accent #3A6A8A, a real
        # blue/slate — tinting toward THAT matches the theme's actual character).
        if src_sat < 0.1:
            hue, _sat, _val = _hue_of(theme.get('accent'))

    backgrounds = [
        tuple(int(v) for v in preset_ramp_rgb(theme, i, count).split(","))
        for i in range(count)
    ]

    def _search(toward_white, sat_floor=0.0):
        """Per-step value-then-saturation search in ONE fixed direction —
        see the inline comments below for the two-phase mechanism (value
        sweep, then desaturation fallback). Returns a list of RGB tuples,
        one per background.

        `sat_floor` (2026-10-03): the desaturation fallback's lower bound —
        0.0 (full desaturation allowed, pure black/white reachable) for the
        named-theme path's own calls, unchanged. The cover-theme path passes
        `_RAMP_TEXT_COVER_SAT_FLOOR` instead: reported live that several
        cover themes with a bright/saturated accent (e.g. a vivid green)
        needed near-total desaturation to clear target on their later,
        brighter ramp steps, landing a hair from pure white even though the
        direction-pick itself was correct — "Pure white with many covers."
        A floor trades contrast margin for guaranteed visible hue; only the
        cover-theme caller opts into that trade.
        """
        anchor_val = 1.0 if toward_white else 0.0
        value_step = -_RAMP_TEXT_VALUE_STEP if toward_white else _RAMP_TEXT_VALUE_STEP
        anchor_rgb = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, _RAMP_TEXT_SAT, anchor_val))
        out = []
        for bg in backgrounds:
            val = anchor_val
            candidate = None
            while True:
                nr, ng, nb = colorsys.hsv_to_rgb(hue, _RAMP_TEXT_SAT, val)
                candidate = tuple(round(c * 255) for c in (nr, ng, nb))
                if _wcag_contrast(bg, candidate) >= _RAMP_TEXT_TARGET_CONTRAST:
                    break
                nxt = val + value_step
                # _RAMP_TEXT_MAX_VALUE_TRAVEL caps how far the sweep may wander from the
                # anchor before giving up on value alone — WITHOUT this cap, the sweep
                # would keep going all the way to the OPPOSITE pole (e.g. white anchor
                # sweeping down to near-BLACK) whenever that is the only way to clear
                # target against a particularly saturated background, which is exactly
                # the per-step flip this function exists to prevent, just reached via a
                # different mechanism than the rejected per-step-direction designs
                # above. Confirmed live via trace on Fire and Blood (red theme, white
                # anchor): step 7's sweep silently cleared 3.0:1 only at val=0.055 (near
                # black) while every neighboring step stayed near white — same abrupt
                # jump Pryme already rejected once, just produced by this fallback path
                # instead of a direction flip.
                if nxt < 0.0 or nxt > 1.0 or abs(nxt - anchor_val) > _RAMP_TEXT_MAX_VALUE_TRAVEL:
                    # Value sweep alone can't reach target within the travel cap (a
                    # midpoint-luminance or same-hue-as-background step — see
                    # docstring). Fall back to reducing SATURATION at the anchor's OWN
                    # extreme value (never `val`, which may have drifted toward the
                    # wrong end of the sweep by this point — using it here would
                    # reintroduce the exact flip this guards against). Desaturating
                    # from the anchor only ever improves contrast and never moves away
                    # from the chosen direction, so this cannot cost the no-flip
                    # guarantee.
                    sat = _RAMP_TEXT_SAT
                    best = (anchor_rgb, _wcag_contrast(bg, anchor_rgb))
                    while sat >= sat_floor:
                        nr, ng, nb = colorsys.hsv_to_rgb(hue, sat, anchor_val)
                        desat_candidate = tuple(round(c * 255) for c in (nr, ng, nb))
                        c = _wcag_contrast(bg, desat_candidate)
                        if c > best[1]:
                            best = (desat_candidate, c)
                        if c >= _RAMP_TEXT_TARGET_CONTRAST:
                            break
                        sat -= _RAMP_TEXT_DESAT_STEP
                    candidate = best[0]
                    break
                val = nxt
            out.append(candidate)
        return out

    if not is_cover_theme:
        # NAMED-THEME PATH — byte-for-byte the original mechanism, untouched.
        # Direction is picked ONCE by comparing hue-tinted white/black
        # candidates' average contrast (not the full per-step search output)
        # — a cheap proxy that is good enough across all 62 hand-tuned named
        # themes (verified, see test_preset_ramp.py) but NOT safe to reuse
        # for cover themes (see is_cover_theme's docstring above).
        white_candidate = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, _RAMP_TEXT_SAT, 1.0))
        black_candidate = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, _RAMP_TEXT_SAT, 0.0))
        avg_white = sum(_wcag_contrast(bg, white_candidate) for bg in backgrounds) / count
        avg_black = sum(_wcag_contrast(bg, black_candidate) for bg in backgrounds) / count
        toward_white = avg_white >= avg_black
        rgb_results = _search(toward_white)
    else:
        # COVER-THEME PATH — run the real per-step search in BOTH directions
        # (with _RAMP_TEXT_COVER_SAT_FLOOR, so neither direction can collapse
        # to pure black/white), then keep whichever direction's own results
        # stay more TINTED (higher average saturation), not whichever has
        # more raw contrast. Picking by raw contrast here reliably picks
        # near-black: a cover theme's low-saturation, mid-luminance ramp
        # gives both directions mediocre contrast, and the darker/less-
        # tinted direction wins that comparison purely because it needs less
        # desaturation to clear target — not because it fits the cover's own
        # colors. Ties within _RAMP_TEXT_COVER_SAT_TIE_EPSILON fall back to
        # contrast.
        #
        # RETURNED PER-STEP, not collapsed to one value (2026-10-03, second
        # pass — the first shipped version of this path DID collapse to a
        # single representative color, same "no per-step flip" shape as the
        # named-theme path; reverted after live feedback: "the ease-in
        # spectrum is too narrow. I think the first button can use a bit
        # darker text and make its way up to current last button's text
        # color"). The per-step search is already SAFE to return directly
        # here, with no risk of the abrupt flip the named-theme path's
        # design exists to prevent: each step's candidate is found by moving
        # OUTWARD from the SAME fixed anchor (chosen once, for the whole
        # ramp) only as far as that step's own background demands, and
        # preset_ramp_rgb's background VALUE increases monotonically across
        # the row by construction — so desaturation need can only trend in
        # one direction as the row progresses, never reverse. Verified via a
        # 200-cover/2-direction randomized sweep (see test_preset_ramp.py):
        # 0 non-monotonic sequences found. This is what gives "first button
        # darker, easing up to the last button's color" for free, instead of
        # needing a separate deliberately-designed easing curve (an earlier,
        # more complex approach — smoothly varying VALUE or SATURATION on
        # top of the contrast-safe floor using preset_ramp_rgb's own ratio
        # shape — was explored and dropped before this: on themes whose ramp
        # background barely moves in value, any visible ease had to come
        # from pushing saturation up, which steadily tanks contrast; this
        # per-step-search approach needs no separate curve because the
        # existing contrast-driven search already produces smooth variation
        # as a side effect, wherever the ramp has room to show it).
        results_white = _search(True, sat_floor=_RAMP_TEXT_COVER_SAT_FLOOR)
        results_black = _search(False, sat_floor=_RAMP_TEXT_COVER_SAT_FLOOR)
        sat_white = sum(colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[1] for rgb in results_white) / count
        sat_black = sum(colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[1] for rgb in results_black) / count
        if abs(sat_white - sat_black) > _RAMP_TEXT_COVER_SAT_TIE_EPSILON:
            rgb_results = results_white if sat_white > sat_black else results_black
        else:
            avg_white = sum(_wcag_contrast(bg, c) for bg, c in zip(backgrounds, results_white)) / count
            avg_black = sum(_wcag_contrast(bg, c) for bg, c in zip(backgrounds, results_black)) / count
            rgb_results = results_white if avg_white >= avg_black else results_black

    return ["#" + "".join(f"{c:02x}" for c in candidate) for candidate in rgb_results]


_RAMP_HOVER_TARGET_CONTRAST = 2.5  # relaxed further than the ramp's own 3.0 — this only
                                     # ever PULLS BACK an already-chosen hover lighten factor,
                                     # never improves on what the resting state itself has (see
                                     # safe_ramp_hover_factor's docstring); using the ramp's own
                                     # 3.0 here would make this function fight steps whose
                                     # RESTING contrast is already below 3.0 (accepted there by
                                     # design, e.g. the cover-theme sat floor's own tradeoff) —
                                     # it would always bottom out at min_factor for those, which
                                     # is correct, but then LOOKS indistinguishable from "this
                                     # function is broken" rather than "this step was already a
                                     # known tradeoff." 2.5 keeps it strictly about hover-specific
                                     # degradation, not re-litigating the resting-state target.
_RAMP_HOVER_FACTOR_STEP = 2  # QColor.lighter()-factor search granularity


def safe_ramp_hover_factor(bg_rgb, text_hex, requested_factor, min_factor=100):
    """Largest lighten factor <= `requested_factor` (in the same units as
    `QColor.lighter(factor)` — 100 = no change) for which `text_hex` still
    clears `_RAMP_HOVER_TARGET_CONTRAST` against `bg_rgb` lightened by that
    factor. Never returns less than `min_factor` (100 by default — "no
    lightening at all," never darker than the resting background itself).

    WHY THIS EXISTS (2026-10-03, live-reported: "the contrast becomes an
    issue on hover as the highlight is too bright... not all covers cause
    this, so we should let the calculation stay the same if it won't cause a
    contrast issue, but tame the unruly ones"). Every one of Sleep/Speed/
    Sprint's `_apply_preset_ramp_colors` computes a per-step hover color as
    `QColor(base).lighter(130)` — a fixed 30% brightness boost with zero
    awareness of the text color about to sit on top of it. This is invisible
    on most themes (the ramp's own text-color search already has margin to
    spare), but on a cover theme whose ramp sits in a narrow, already-bright
    band (see `ramp_text_colors`' `is_cover_theme` path), lightening a
    step's background further can tank what was a borderline-but-acceptable
    resting contrast to as low as 1.2:1 on hover — confirmed live on a dark
    green cover (step 11: resting 2.09:1, hover 1.22:1 at the fixed
    factor=130).

    Implemented in plain `colorsys` (this module stays Qt-free — see
    `preset_ramp_rgb`'s own docstring) rather than taking a `QColor`:
    `QColor.lighter(factor)` is a pure `value *= factor/100` operation in
    HSV with hue/saturation held fixed (confirmed empirically before relying
    on it, not assumed) — replicated here exactly, so a caller can convert
    the returned factor straight into its own `QColor(...).lighter(factor)`
    call and get an identical result to what this function evaluated.

    Searches DOWNWARD from `requested_factor` in `_RAMP_HOVER_FACTOR_STEP`
    increments — the requested factor is always tried FIRST and returned
    unchanged if it already clears target, so a safe theme's hover color is
    untouched byte-for-byte (same QColor construction, same result) by this
    function's mere existence. Deliberately bottoms out at `min_factor`
    rather than clearing the target at any cost: if even NO lightening can't
    clear `_RAMP_HOVER_TARGET_CONTRAST`, the step's resting-state contrast
    was already below that (an accepted tradeoff upstream, not something
    this function should try to re-litigate by, say, darkening further or
    picking a different text color) — in that case hover simply stops being
    brighter than rest, which is the best available answer here.
    """
    bg_h, bg_s, bg_v = colorsys.rgb_to_hsv(*(c / 255 for c in bg_rgb))
    text_rgb = _hex_to_rgb_tuple(text_hex, '#ffffff')

    def _lighten(factor):
        v2 = min(1.0, bg_v * factor / 100)
        r, g, b = colorsys.hsv_to_rgb(bg_h, bg_s, v2)
        return tuple(round(c * 255) for c in (r, g, b))

    factor = requested_factor
    while factor > min_factor:
        if _wcag_contrast(_lighten(factor), text_rgb) >= _RAMP_HOVER_TARGET_CONTRAST:
            break
        factor -= _RAMP_HOVER_FACTOR_STEP
    else:
        factor = min_factor
    return max(factor, min_factor)


_COVER_BUTTON_HOVER_TARGET_CONTRAST = 1.9  # darken_accent_pair's own target — calibrated
                                             # live against real library covers, see that
                                             # function's docstring for the full account
_COVER_BUTTON_DARKEN_STEP = 0.01
_COVER_BUTTON_MAX_DARKEN = 0.35
_COVER_BUTTON_MIN_VALUE = 0.05  # never darken all the way to black


def darken_accent_pair(accent_hex, accent_light_hex, text_hex):
    """(new_accent_hex, new_accent_light_hex) for a cover-art theme's main
    `QPushButton` background/hover pair — darkened TOGETHER, by the SAME
    amount, only as far as needed to bring the text's contrast against the
    HOVER color up to `_COVER_BUTTON_HOVER_TARGET_CONTRAST`. Returns both
    hexes unchanged whenever hover already clears target.

    WHY THIS EXISTS, AND WHY NOT THE TWO EARLIER ATTEMPTS (2026-10-03,
    live-reported on the main transport speed button — "Pure white with
    many covers" / "the dullest way possible" / "Hover is gone"). Three
    designs were tried in order on the same underlying problem before this
    one, each killed by a specific live report:

    1. Route resting AND/OR hover text through `button_text_for_accent`
       (contrast-maximizing search, same mechanism the ramp/Settings/etc.
       buttons use). Technically fixed the contrast number but flattened
       the button to a generic, characterless block — "You're choosing the
       simplest way to fix the issue but that decision is making it
       ugly... fixes the problem with the dullest way possible."

    2. Pull `accent_light` back toward `accent` (same blend-search shape as
       `safe_ramp_hover_factor`, applied to a theme-level color pair instead
       of a per-step ramp). This respected the "don't flatten text" request,
       but on covers where `accent` ITSELF only has marginal contrast
       against `text` (confirmed live and by direct measurement: ~1.5-2.0 on
       "The Beam," "Counter-Clock World," "Under the Volcano" — accent and
       text sharing a hue at a similarly high value, with no room between
       them), the search had to blend almost all the way back to `accent`
       to reach target, landing the "tamed" hover color within single-digit
       RGB units of the resting background — "Hover is gone": not tamed,
       erased. Measured: 59/60 jitter rolls on "The Beam" collapsed the
       hover-to-rest RGB-channel distance below 15 (visually indistinguishable).

    3. (THIS ONE, shipped) Darken `accent` AND `accent_light` TOGETHER, by
       the same HSV-value amount — preserving the GAP between them (so the
       hover highlight stays visibly distinct from rest throughout) while
       moving the whole button-color pair further from `text`'s own
       value/hue, buying contrast for BOTH states at once. Confirmed live
       acceptable on a real example (Pryme, pointing at Revolutionary Road's
       own resting-state teal buttons): "Subtle highlight is acceptable, but
       you can also nudge the button colors a bit... In the highlight state,
       whatever you do, there is not much room to make the text legible" —
       i.e. touching the BUTTON's own color, not just text or hover, was the
       explicitly sanctioned lever once 1 and 2 were ruled out. Verified via
       many before/after hex pairs on the actual problem covers before
       shipping (not just contrast NUMBERS) — every darkened pair stays
       within the SAME hue family as the original (teal stays teal, olive
       stays olive), just a deeper/richer shade, confirmed by Pryme as
       reading like "a legitimate design variation... not a degraded/washed
       version." Measured across 5 real problem covers (40 jitter rolls
       each): hover-to-rest RGB distance stays 58-80 post-fix (vs. 7-26 for
       attempt 2), hover contrast recovers to ~1.9-1.94 median, darken
       amount needed is modest (median 0.13-0.16, max 0.23 across all
       samples) — and an already-comfortable cover (Augustus, hover median
       2.92) needs darken=0.00, i.e. is completely untouched, confirming
       "most covers don't cause this, I prefer those untouched."

    Only ever called for cover-art themes — named themes' accent/accent_light
    are hand-tuned by Pryme directly and this problem was never reported on
    a named theme.
    """
    accent = _hex_to_rgb_tuple(accent_hex, '#888888')
    accent_light = _hex_to_rgb_tuple(accent_light_hex, '#aaaaaa')
    text = _hex_to_rgb_tuple(text_hex, '#ffffff')

    if _wcag_contrast(accent_light, text) >= _COVER_BUTTON_HOVER_TARGET_CONTRAST:
        return accent_hex, accent_light_hex

    a_h, a_s, a_v = colorsys.rgb_to_hsv(*(c / 255 for c in accent))
    al_h, al_s, al_v = colorsys.rgb_to_hsv(*(c / 255 for c in accent_light))

    darken = 0.0
    best = (accent, accent_light, _wcag_contrast(accent_light, text))
    while darken < _COVER_BUTTON_MAX_DARKEN:
        darken += _COVER_BUTTON_DARKEN_STEP
        new_a_v = max(_COVER_BUTTON_MIN_VALUE, a_v - darken)
        new_al_v = max(_COVER_BUTTON_MIN_VALUE, al_v - darken)
        nr, ng, nb = colorsys.hsv_to_rgb(a_h, a_s, new_a_v)
        new_accent = tuple(round(c * 255) for c in (nr, ng, nb))
        nr, ng, nb = colorsys.hsv_to_rgb(al_h, al_s, new_al_v)
        new_accent_light = tuple(round(c * 255) for c in (nr, ng, nb))
        c = _wcag_contrast(new_accent_light, text)
        if c > best[2]:
            best = (new_accent, new_accent_light, c)
        if c >= _COVER_BUTTON_HOVER_TARGET_CONTRAST:
            return (
                "#" + "".join(f"{v:02x}" for v in new_accent),
                "#" + "".join(f"{v:02x}" for v in new_accent_light),
            )
    return (
        "#" + "".join(f"{v:02x}" for v in best[0]),
        "#" + "".join(f"{v:02x}" for v in best[1]),
    )


_BUTTON_TEXT_TARGET_CONTRAST = 4.5  # full WCAG AA — unlike the ramp, this is a single
                                     # flat background, not a 13-step gradient, so there
                                     # is no "midpoint valley" forcing a lower target
_BUTTON_TEXT_SAT = 0.5
_BUTTON_TEXT_VALUE_STEP = 0.005
_BUTTON_TEXT_MAX_VALUE_TRAVEL = 0.3
_BUTTON_TEXT_DESAT_STEP = 0.02


def button_text_for_accent(theme):
    """"#rrggbb" contrast-safe text color for a `QPushButton` whose background
    is `theme['accent']` (flat, or `_get_gradient_style`'s accent gradient
    collapsed to its fallback) — used by the generic `QPushButton` rule and
    several other accent-background rules across get_settings_stylesheet/
    get_speed_stylesheet/get_sleep_stylesheet/get_sprint_stylesheet/
    get_stats_stylesheet/get_tags_stylesheet/get_library_stylesheet:
    `QTabBar::tab:selected`, `#disable_sleep_btn`/`#disable_sprint_btn`,
    `QPushButton#pattern_button[selected="true"]`, `QPushButton#tag_add_btn`,
    the library folder-list selected-item rule, several `#stats_reset_btn:
    hover` rules.

    WHY THIS EXISTS (2026-10-03, found while fixing the preset-ramp text
    color — see `ramp_text_colors`). These rules used to paint `color:
    button_text (-> text_on_light_bg -> text)` against `background: accent`
    with NO per-theme contrast check — the exact same flat-color-vs-a-
    background-the-color-wasn't-chosen-for problem the preset ramp had, just
    against a single fixed background instead of a 13-step gradient.
    Reported live: on Melnibonéan, `End of chapter`/`Set` sat right next to
    the newly-fixed, now-legible ramp buttons and showed `button_text`
    falling through to `text` = #F0F3F0 (near-white) against `accent` =
    #A8C3C6 (light teal) — 1.66:1 contrast, reading as a flat muddy block. A
    full 62-theme scan found 20 themes below 3:1 and 38 below the 4.5:1 AA
    floor against their own flat `button_text` read.

    Reuses the exact mechanism `ramp_text_colors` already proved live: decide
    light-vs-dark ONCE, then ease VALUE from that anchor toward the opposite
    extreme (capped at `_BUTTON_TEXT_MAX_VALUE_TRAVEL`, same bug-for-bug
    reasoning as the ramp's own cap — an uncapped sweep can silently clear
    target only near the OPPOSITE pole), falling back to desaturating at the
    anchor's own extreme if value alone can't reach target. Uses the theme's
    own `button_text`/`text_on_light_bg`/`text` hue (falling back to
    `accent`'s hue when that's near-achromatic). Target is full AA (4.5),
    not the ramp's relaxed 3.0 — verified worst case across all 62 themes is
    4.50:1 (Crimson Guard).

    DOES NOT read `preset_ramp_bright_end`/`preset_ramp_text_color`/
    `preset_ramp_text_hue` — a 2026-10-03 same-day attempt to route this
    function's background/text through those ramp-scoped override keys
    shipped, then was reverted the SAME session after it was confirmed live
    to leak into every one of this function's 30 call sites — including
    completely unrelated surfaces like the active Settings-tab text color —
    any time a theme set `preset_ramp_text_color` to tune its own 13-step
    ramp. `preset_ramp_*` are the ramp's own keys, scoped to the ramp (and
    End of chapter/Set used to additionally read them, which was the actual
    bug — not this function). A theme needing a specific color here sets
    `button_text` directly, the pre-existing, documented, narrowly-scoped key.
    """
    def _hue_of(hex_str, fallback='888888'):
        h = (hex_str or '').lstrip('#')
        if len(h) != 6:
            h = fallback
        r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
        return colorsys.rgb_to_hsv(r, g, b)

    src_hex = theme.get('button_text', theme.get('text_on_light_bg', theme.get('text', '#888888')))
    hue, src_sat, _val = _hue_of(src_hex)
    if src_sat < 0.1:
        hue, _sat, _val = _hue_of(theme.get('accent'))

    bg_hex = (theme.get('accent') or '#888888').lstrip('#')
    if len(bg_hex) != 6:
        bg_hex = '888888'
    bg = tuple(int(bg_hex[i:i + 2], 16) for i in (0, 2, 4))

    # Direction-pick uses PURE black/white, not the hue-tinted candidates the
    # search below uses. A hue-tinted "white" (val=1, sat=_BUTTON_TEXT_SAT) can
    # be a weak pastel tint of the source hue — e.g. a red-hued button_text
    # against a saturated red accent tints "white" to a salmon (255,128,128),
    # which contrasts far worse than true white would. Comparing against the
    # tinted candidates then picks black purely because black is accidentally
    # untinted at val=0 regardless of hue/sat, not because black genuinely has
    # more contrast headroom. Found 2026-10-03 on Blood Meridian/Fire and
    # Blood (both red-on-red): verified via a full 62-theme sweep that this
    # narrower fix (direction only; the subsequent search keeps using tinted
    # candidates) improves 5 themes and regresses none — unlike the earlier,
    # reverted attempt to make the WHOLE search pure black/white, which broke
    # already-correct themes (see test_preset_ramp.py's matching note).
    toward_white = _wcag_contrast(bg, (255, 255, 255)) >= _wcag_contrast(bg, (0, 0, 0))
    anchor_val = 1.0 if toward_white else 0.0
    value_step = -_BUTTON_TEXT_VALUE_STEP if toward_white else _BUTTON_TEXT_VALUE_STEP
    anchor_rgb = tuple(round(c * 255) for c in colorsys.hsv_to_rgb(hue, _BUTTON_TEXT_SAT, anchor_val))

    val = anchor_val
    candidate = None
    while True:
        nr, ng, nb = colorsys.hsv_to_rgb(hue, _BUTTON_TEXT_SAT, val)
        candidate = tuple(round(c * 255) for c in (nr, ng, nb))
        if _wcag_contrast(bg, candidate) >= _BUTTON_TEXT_TARGET_CONTRAST:
            break
        nxt = val + value_step
        if nxt < 0.0 or nxt > 1.0 or abs(nxt - anchor_val) > _BUTTON_TEXT_MAX_VALUE_TRAVEL:
            sat = _BUTTON_TEXT_SAT
            best = (anchor_rgb, _wcag_contrast(bg, anchor_rgb))
            while sat >= 0:
                nr, ng, nb = colorsys.hsv_to_rgb(hue, sat, anchor_val)
                desat_candidate = tuple(round(c * 255) for c in (nr, ng, nb))
                c = _wcag_contrast(bg, desat_candidate)
                if c > best[1]:
                    best = (desat_candidate, c)
                if c >= _BUTTON_TEXT_TARGET_CONTRAST:
                    break
                sat -= _BUTTON_TEXT_DESAT_STEP
            candidate = best[0]
            break
        val = nxt

    return "#" + "".join(f"{c:02x}" for c in candidate)


def derive_lighter_accent_rgb(accent_hex: str) -> str:
    """OPAQUE "r,g,b" string: `accent_hex` lightened/desaturated toward a
    tinted highlight — inspired by StreakGrid._derive_longest_fill's same-hue
    lighten/desaturate approach for the streak grid's longest-run fill, but
    tuned separately (see below) rather than reused verbatim, since the same
    +60/255 value boost read as too bright when tried live as a whole-button
    fill (a small grid cell reads a bright tint very differently from a full
    button background). Added 2026-09-08 as the "fill highlight" keyboard-nav
    marker style's focus color: a real tint of the current accent rather than
    a flat, unrelated theme-dict color picked by mistake (the bug that
    prompted this alternate style — see SESSION.md 2026-09-08).

    Value boost is +8/255 (not StreakGrid's +60/255) — three live-tuning passes down from the
    original, each after being reported as still too bright/too strong: +60 -> +25 -> +12 -> +8.
    Saturation cut (55%) is unchanged since that wasn't reported as the problem.

    Returns a plain string rather than a QColor because this module is
    deliberately Qt-free — see preset_ramp_rgb's docstring just above. Uses
    `colorsys` (stdlib, 0..1 float HSV) rather than Qt's 0..255/0..359
    integer HSV; the two conventions round slightly differently (Qt quantizes
    hue to an integer 0-359 degree, colorsys keeps it a continuous float)."""
    h = accent_hex.lstrip('#')
    if len(h) != 6:
        h = '888888'
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    new_sat = sat * 0.55
    new_val = min(1.0, val + 8 / 255)
    nr, ng, nb = colorsys.hsv_to_rgb(hue, new_sat, new_val)
    return ",".join(str(round(c * 255)) for c in (nr, ng, nb))


# No-cover placeholder title tone: the author/logo color, slightly lighter and
# less saturated, so the title reads as related to the logo but not identical.
_PLACEHOLDER_TITLE_VALUE_BOOST = 24 / 255
_PLACEHOLDER_TITLE_SAT_FACTOR = 0.75


def derive_placeholder_title_color(base_hex: str) -> str:
    """"#rrggbb": `base_hex` lightened by _PLACEHOLDER_TITLE_VALUE_BOOST and
    desaturated by _PLACEHOLDER_TITLE_SAT_FACTOR (same hue). Always lighter —
    a light-background theme where that lowers contrast sets
    `placeholder_title` instead (Rivendell)."""
    h = base_hex.lstrip('#')
    if len(h) != 6:
        h = '888888'
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    nr, ng, nb = colorsys.hsv_to_rgb(hue, sat * _PLACEHOLDER_TITLE_SAT_FACTOR,
                                     min(1.0, val + _PLACEHOLDER_TITLE_VALUE_BOOST))
    return "#" + "".join(f"{round(c * 255):02x}" for c in (nr, ng, nb))


def placeholder_colors(t: dict) -> tuple:
    """(logo, title, author) colors for the player's no-cover placeholder.
    Logo: placeholder_cover → library_narrator → text. Author: placeholder_author
    → logo. Title: placeholder_title → derived from the author color."""
    logo = t.get('placeholder_cover', t.get('library_narrator', t.get('text', '#888888')))
    author = t.get('placeholder_author', logo)
    title = t.get('placeholder_title') or derive_placeholder_title_color(author)
    return logo, title, author


def _audio_slider_bg_hex(t: dict) -> str:
    """The Audio tab's balance/EQ slider groove color: the per-theme `audio_slider_bg`
    override if set, else `slider_chapter_bg` lightened. Added 2026-09-19 — reusing
    slider_chapter_bg verbatim (the transport chapter-progress bar's own groove color,
    tuned for a much larger, more prominent widget) left these small panel sliders nearly
    invisible against the settings panel background in several themes (live screenshot).
    Lightened here rather than by adding a literal new key to all 50+ theme dicts (which
    would need per-theme tuning before it's usable at all) — same reasoning as
    derive_lighter_accent_rgb just above: compute a sane default now, let any theme
    override it individually later if the derived value doesn't fit.

    Value boost is +25/255 — a first pass at +60/255 was reported live as "way too
    bright", tuned down once. Independent of derive_lighter_accent_rgb's own +8/255 —
    same shape, unrelated tuning, do not share the constant between the two."""
    override = t.get('audio_slider_bg')
    if override:
        return override
    h = t['slider_chapter_bg'].lstrip('#')
    if len(h) != 6:
        h = '888888'
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, sat, val = colorsys.rgb_to_hsv(r, g, b)
    new_val = min(1.0, val + 25 / 255)
    nr, ng, nb = colorsys.hsv_to_rgb(hue, sat, new_val)
    return "#" + "".join(f"{round(c * 255):02x}" for c in (nr, ng, nb))


def _kbdnav_fill_rgb(t: dict) -> str:
    """The "fill highlight" keyboard-nav style's actual color for theme dict `t`: the
    per-theme `kbdnav_fill_highlight` override (Group 10) if set, else
    derive_lighter_accent_rgb(accent). Extracted 2026-09-09 so get_panel_base_stylesheet and
    get_settings_stylesheet (which needs its own copy for the tab-bar rule — see
    get_settings_stylesheet's own QTabBar fill-highlight rule) can't drift out of sync the way
    two independently-maintained copies of this override/fallback logic would risk — same
    concern as the upsert_book/upsert_books_batch sync rule elsewhere in this codebase."""
    override = t.get('kbdnav_fill_highlight')
    return _hex_to_rgb(override) if override else derive_lighter_accent_rgb(t['accent'])


def _get_gradient_style(t, prefix, fallback_color, opacity=1.0):
    """Helper to construct qlineargradient or fallback to flat color/rgba."""
    start = t.get(f"gradient_{prefix}_start")
    end = t.get(f"gradient_{prefix}_end")
    angle = t.get(f"gradient_{prefix}_angle", 0)
    split = t.get(f"gradient_{prefix}_split")

    if start and end:
        # Convert angle (0=Top-to-Bottom, 90=Left-to-Right) to Qt coordinates
        rad = math.radians(angle)
        x1 = 0.5 - 0.5 * math.sin(rad)
        y1 = 0.5 - 0.5 * math.cos(rad)
        x2 = 0.5 + 0.5 * math.sin(rad)
        y2 = 0.5 + 0.5 * math.cos(rad)
        
        stops = []
        if opacity < 1.0:
            s_rgb = _hex_to_rgb(start)
            e_rgb = _hex_to_rgb(end)
            stops.append(f"stop:0 rgba({s_rgb}, {opacity})")
            if split is not None:
                stops.append(f"stop:{split} rgba({s_rgb}, {opacity})")
            stops.append(f"stop:1 rgba({e_rgb}, {opacity})")
        else:
            stops.append(f"stop:0 {start}")
            if split is not None:
                stops.append(f"stop:{split} {start}")
            stops.append(f"stop:1 {end}")
        
        stops_str = ", ".join(stops)
        return f"qlineargradient(spread:pad, x1:{x1}, y1:{y1}, x2:{x2}, y2:{y2}, {stops_str})"
    
    if opacity < 1.0:
        return f"rgba({_hex_to_rgb(fallback_color)}, {opacity})"
    return fallback_color

# Keys that must never inherit from The Color Purple's base template: each
# theme either derives them from its own accent color (the six streak grid keys —
# see StreakGrid.apply_theme)
# or falls back to one of its own other keys (slider_progress -> text_on_light_bg
# -> text). Letting them inherit from the base template made The Color Purple's
# explicit value leak into every theme that doesn't set its own.
_NO_BASE_INHERIT_KEYS = ("bookmark_body", "bookmark_icon", "tassel_cord", "tassel_head", "tassel_fringe", "no_listening_cell", "regular_streak_cell", "longest_streak_cell", "longest_streak_outline", "regular_streak_dot", "longest_streak_dot", "slider_progress", "placeholder_cover", "focus_marker_palette", "focus_marker_tab_palette", "focus_marker_selected_palette", "excluded_scrollbar", "kbdnav_fill_highlight", "placeholder_title", "placeholder_author", "library_bg", "library_grid_bg", "library_row_one", "library_row_two", "library_item_hover_color", "library_item_hover_alpha", "library_title", "library_author", "library_narrator", "library_elapsed", "library_total", "library_percentage", "library_slider_bg", "library_slider_fill", "library_input_bg", "library_input_text")


# Panel-backdrop alpha override (2026-07-28). None = use each theme's own
# panel_opacity_hover; 1.0 = paint panels fully opaque, for the "Opaque" backdrop
# mode. Set once by SettingsController when the mode changes, and applied inside
# _resolve_theme so it reaches ALL EIGHT `rgba(bg_main, panel_opacity_hover)` sites
# across the stylesheet functions without threading a parameter through each of
# them. Module-level because these functions are pure string builders with no
# instance to hang state on, and every one of them funnels through _resolve_theme.
#
# The library panel is deliberately unaffected — it paints its own opaque
# background already (`library_bg` at :3304 uses panel_opacity_hover but the panel
# is full-width and opaque in practice).
_PANEL_ALPHA_OVERRIDE = None


def set_panel_alpha_override(alpha):
    """Force every panel's background alpha, or pass None to restore per-theme."""
    global _PANEL_ALPHA_OVERRIDE
    _PANEL_ALPHA_OVERRIDE = alpha


def _resolve_theme(theme_name):
    base = THEMES["The Color Purple"].copy()
    for key in _NO_BASE_INHERIT_KEYS:
        base.pop(key, None)
    if isinstance(theme_name, dict):
        base.update(theme_name)
    else:
        base.update(THEMES.get(theme_name, {}))
    if "library_slider_fill" not in base:
        base["library_slider_fill"] = base["accent"]
    if "library_slider_bg" not in base:
        base["library_slider_bg"] = base["bg_deep"]
    if _PANEL_ALPHA_OVERRIDE is not None:
        base["panel_opacity_hover"] = _PANEL_ALPHA_OVERRIDE
    return base


def get_base_stylesheet(theme_name="default"):
    """
    Rules for widgets that live directly on MainWindow or its root_layout:
    main window background, QToolTip, overall progress slider + percentage label,
    status_banner (solid bg_main background, no border/padding), chapter dropdown
    (floating child of MainWindow), undo_overlay.
    """
    t = _resolve_theme(theme_name)
    main_bg_style = _get_gradient_style(t, "bg", t['bg_main'])
    status_banner_bg = t.get('bg_status_banner', t.get('bg_deep', t['bg_main']))
    status_banner_stripe = t.get('bg_status_banner_stripe', t['accent_dark'])

    return f"""
        QWidget#mainwindow {{
            background: {main_bg_style};
            border-radius: 8px;
        }}
        QToolTip {{
            background-color: {t['bg_deep']};
            color: {t['text']};
            border: 1px solid {t['accent']};
            font-size: 11px;
        }}
        /* The in-window tooltip (ui/app_tooltip.py) that replaces QToolTip
           for the main window; the QToolTip rule above stays for the
           fallback path (other windows). Same look.
           Padding starts from Qt's own tooltip spacing (margin 2 on every
           side plus a 1px indent on the left: 2 2 2 3) with 1px trimmed from
           the top: a plain one-line tooltip sat low (2026-11-16). */
        QLabel#app_tooltip {{
            background-color: {t['bg_deep']};
            color: {t['text']};
            border: 1px solid {t['accent']};
            font-size: 11px;
            padding: 1px 2px 2px 3px;
        }}
        /* The Heatmap's HTML tooltip (header, rule, rows) already looks
           centred with Qt's original spacing; it keeps the full 2px top. */
        QLabel#app_tooltip[context="heatmap"] {{
            padding: 2px 2px 2px 3px;
        }}
        QWidget#status_banner {{
            background: {status_banner_bg};
            border-radius: 0px;
            border-top: 1px solid {status_banner_stripe};
        }}
        QWidget#status_banner QLabel {{
            color: {t['text']};
            font-size: 15px;
        }}
        QWidget#status_banner QPushButton {{
            background-color: {t['accent']};
            color: {t['text']};
            font-weight: bold;
            padding: 0px;
            border: none;
        }}
        QWidget#status_banner QPushButton:hover {{
            color: {t['bg_main']};
        }}
        QWidget#status_banner QPushButton#eof_revert_btn {{
            background: transparent;
            border: none;
            padding: 0px;
        }}
        QWidget#status_banner QPushButton#eof_revert_btn:hover {{
            background: transparent;
            color: {t['accent_light']};
        }}
        QWidget#status_banner QPushButton#eof_close_btn {{
            background-color: {t['accent']};
            color: {t['bg_main']};
            border: none;
            border-radius: 6px;
            font-size: 8px;
            margin-top: 4px;
            margin-right: 4px;
        }}
        QPushButton#cancel_scan_btn {{
            font-size: 13px;
            border-radius: 3px;
        }}
        QWidget#status_banner QPushButton#eof_close_btn:hover {{
            background-color: {t['accent_light']};
            color: {t['text']};
        }}
        QProgressBar#scan_progress {{
            background-color: {t['slider_overall_bg']};
            border: none;
            border-radius: 3px;
        }}
        QProgressBar#scan_progress::chunk {{
            background-color: {t['accent']};
            border-radius: 3px;
        }}
        #overall_progress {{
            qproperty-bg_color: "{t['slider_overall_bg']}";
            qproperty-fill_color: "{t['slider_overall_fill']}";
            qproperty-notch_color: "{t.get('notch_color', '#FFFFFF')}";
            qproperty-notch_opacity: {t.get('notch_opacity', 100)};
        }}
        QWidget#traveling_focus_marker {{
            qproperty-focus_marker_color: "{t.get('focus_marker', t['text'])}";
            qproperty-focus_marker_alpha: {t.get('focus_marker_alpha', 1.0)};
            qproperty-focus_marker_palette: "{','.join(t.get('focus_marker_palette', [t['accent_light'], t['accent_dark']]))}";
            qproperty-focus_marker_tab_palette: "{','.join(t.get('focus_marker_tab_palette', t.get('focus_marker_palette', [t['accent_light'], t['accent_dark']])))}";
            qproperty-focus_marker_selected_palette: "{','.join(t.get('focus_marker_selected_palette', t.get('focus_marker_palette', [t['accent_light'], t['accent_dark']])))}";
        }}
        QLabel#percentage_label {{
            color: rgba({_hex_to_rgb(t.get('slider_progress', t.get('text_on_light_bg', t['text'])))}, 0.85);
            font-weight: bold;
            font-size: 16px;
            background: transparent;
        }}
        QListWidget#chapter_dropdown {{
            background-color: {t['bg_deep']};
            border: 1px solid {t['accent']};
            outline: none;
            color: {t.get('dropdown_text', t['text'])};
        }}
        QListWidget#chapter_dropdown QLabel {{
            color: {t.get('dropdown_text', t['text'])};
        }}
        QListWidget#chapter_dropdown QLabel#chapter_time {{
            color: {t.get('dropdown_time_text', t.get('dropdown_text', t['text']))};
        }}
        QListWidget#chapter_dropdown::item:selected {{
            background-color: {t['dropdown_curr_chap']};
            color: {t['text']};
        }}
        QListWidget#chapter_dropdown QScrollBar:vertical {{
            width: 8px;
            background: {t['bg_deep']};
            border: none;
            margin: 0px;
        }}
        QListWidget#chapter_dropdown QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QListWidget#chapter_dropdown QScrollBar::add-line:vertical,
        QListWidget#chapter_dropdown QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QListWidget#chapter_dropdown QScrollBar::add-page:vertical,
        QListWidget#chapter_dropdown QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QPushButton#chapter_expand_btn {{
            font-size: 10px;
            color: {t.get('dropdown_text', t['text'])};
            background-color: {t.get('dropdown_expand', t['accent'])};
            border: 0px solid {t['bg_deep']};
            border-radius: 0px;
            padding: 0px;
        }}
        QPushButton#chapter_expand_btn:hover {{
            background-color: {t['accent']};
            color: {t['bg_main']};
        }}
        QPushButton#undo_overlay {{
            font-size: 11px;
            font-weight: bold;
            color: {t['text']};
            background-color: rgba({_hex_to_rgb(t['bg_deep'])}, 0.8);
            border: 0px solid {t['accent_dark']};
            border-radius: 0px;
            padding: 0px 4px;
        }}
        QPushButton#undo_overlay:hover {{
            background-color: {t.get('undo_hover', t.get('accent'))};
        }}
    """


def get_title_bar_stylesheet(theme_name="default"):
    t = _resolve_theme(theme_name)
    return f"""
        TitleBar {{
            background-color: {t['bg_deep']};
            border-top-left-radius: 8px;
            border-top-right-radius: 8px;
        }}
        TitleBar QLabel {{
            color: {t['text']};
            font-weight: bold;
        }}
        TitleBar QPushButton {{
            background: transparent;
            color: {t['text']};
            border: none;
            font-size: 14px;
            padding: 0;
            border-radius: 2px;
        }}
        TitleBar QPushButton:hover {{
            background: {t['accent']};
        }}
        TitleBar QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
    """


def get_player_stylesheet(theme_name="default", suppress_bg_image=False):
    """
    Rules for content_container and its descendants: playback controls, chapter
    labels, time labels, sliders, visual area. Generic QLabel/QPushButton rules
    here only cascade within content_container's subtree.

    suppress_bg_image: when True, the theme's bg_image is omitted from the
    #visual_area rule entirely. Used by the no-book and empty library states to
    strip the image. It must be omitted at generation time rather than overridden
    on the child widget — Qt's QSS cascade treats `background-image: none` as
    "unspecified" and lets the ancestor rule's url() win, so a child override
    cannot kill the image. The only reliable suppression is to not emit it.
    """
    t = _resolve_theme(theme_name)
    # Cover-art-theme-only button-color darkening (2026-10-03) — see
    # darken_accent_pair's own docstring for the full account of what was
    # tried and reverted before this (routing through button_text_for_accent,
    # twice; blending accent_light alone back toward accent). Darkens BOTH
    # the resting accent and the hover accent_light together, only as much as
    # needed to keep the hover highlight legible, preserving the gap between
    # them so the highlight never goes invisible. Named themes are
    # unaffected — accent/accent_light there are hand-tuned, and this was
    # never reported as an issue on a named theme. Cover themes never set
    # gradient_accent_start/end (build_cover_theme's own output — confirmed),
    # so accent_style below is always the flat (possibly darkened) accent for
    # a cover theme, never a gradient.
    player_accent_hex, player_accent_light_hex = (
        darken_accent_pair(t['accent'], t['accent_light'], t.get('button_text', t.get('text_on_light_bg', t['text'])))
        if isinstance(theme_name, dict) else (t['accent'], t['accent_light'])
    )
    accent_style = _get_gradient_style(t, "accent", player_accent_hex)

    visual_area_bg = ""
    if t.get("bg_image") and not suppress_bg_image:
        bg_path = get_asset_path(t["bg_image"])
        visual_area_bg = f"background-image: url({bg_path}); background-position: center; background-repeat: no-repeat;"

    return f"""
        QWidget#visual_area {{
            background-color: transparent;
            {visual_area_bg}
        }}
        QLabel {{
            color: {t['text']};
        }}
        QPushButton {{
            /* Deliberately NOT routed through button_text_for_accent(t) — tried
               2026-10-03, reverted same day, TWICE: once for named themes
               (contrast-safe derivation visibly changed the transport speed
               button's text color and was reported live as worse on the
               theme in use at the time), and a second time the same day for
               cover-art themes specifically — a live report of "totally
               washed" transport-button text on a cover-art theme (traced to
               cover_theme.build_cover_theme's unseeded per-launch jitter
               producing an occasionally low-contrast `text`/`accent` pair)
               prompted routing JUST the cover-art path through button_text_
               for_accent, which technically fixed the contrast number but
               was rejected live as a worse tradeoff: "You're choosing the
               simplest way to fix the issue but that decision is making it
               ugly... fixes the problem with the dullest way possible" — a
               flat, characterless block, where the ORIGINAL flat-text chain
               (even when its contrast ran a little low) still read as
               visually part of the app's actual theme character. Every
               OTHER get_*_stylesheet's generic QPushButton rule (Settings/
               Speed-panel/Sleep/Sprint/Stats/Tags/Library) DOES use
               button_text_for_accent — this stays the one deliberate
               exception, for the TEXT COLOR of every theme type, named or
               cover-art. The underlying cover-art contrast problem is
               instead fixed on the BACKGROUND side — see darken_accent_pair
               (its own docstring has the full account, including a second
               reverted attempt after this comment was last written). */
            background: {accent_style};
            color: {t.get('button_text', t.get('text_on_light_bg', t['text']))};
            border-radius: 4px;
            padding: 6px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {player_accent_light_hex};
        }}
        QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
        #chapter_selector {{
            background: transparent;
            border: none;
            padding: 2px;
            font-size: 14px;
            color: {t['text']};
        }}
        QLabel#chapter_preview_label {{
            font-size: 12px;
            color: {t['text']};
            background-color: rgba({_hex_to_rgb(t['bg_deep'])}, 0.5);
            border: 1px solid {t['accent_dark']};
            border-radius: 3px;
            padding: 1px 0px 0px 0px;
        }}
        QLabel#quote_label {{
            background-color: rgba(0, 0, 0, 100);
            color: white;
            padding: 15px;
            border-radius: 6px;
            margin: 10px;
        }}
        QPushButton#sleep_timer_display {{
            background: transparent;
            font-size: 16px;
            font-weight: bold;
            border: none;
            padding: 0px;
            color: {t['accent']};
        }}
        #chapter_progress {{
            qproperty-bg_color: "{t['slider_chapter_bg']}";
            qproperty-fill_color: "{t['slider_chapter_fill']}";
            qproperty-notch_color: "{t.get('notch_color', '#FFFFFF')}";
            qproperty-notch_opacity: {t.get('notch_opacity', 100)};
        }}
        #volume_slider {{
            qproperty-bg_color: "{t['slider_vol_bg']}";
            qproperty-fill_color: "{t['slider_vol_fill']}";
        }}
    """


def get_library_stylesheet(theme_name="default"):
    t = _resolve_theme(theme_name)
    lib_bg_rgb = _hex_to_rgb(t.get('library_bg', '#1A1A1A'))
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    input_bg = t.get('library_input_bg', t['bg_dropdown'])
    input_text = t.get('library_input_text', t['text'])

    return f"""
        QFrame#library_panel {{
            background-color: rgb({lib_bg_rgb});
            border: none;
        }}
        QWidget#library_top_bar {{
            background-color: rgb({lib_bg_rgb});
        }}
        QScrollArea,
        QWidget#library_scroll_contents {{
            background-color: rgba({lib_bg_rgb}, {t['panel_opacity_hover']});
            border: none;
        }}
        QScrollArea QWidget#qt_scrollarea_viewport {{
            background-color: transparent;
        }}
        QLabel {{
            color: {t['text']};
        }}
        QPushButton {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            border-radius: 4px;
            padding: 6px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {t['accent_light']};
        }}
        QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
        QComboBox {{
            background-color: {input_bg};
            color: {input_text};
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 3px 5px;
            padding-right: 0px;
            font-size: 12px;
            min-height: 22px;
        }}
        QComboBox::drop-down {{
            border: none;
            width: 20px;
        }}
        QComboBox::down-arrow {{
            image: none;
            border-left: 5px solid transparent;
            border-right: 5px solid transparent;
            border-top: 5px solid {t['accent']};
            margin-top: 2px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {input_bg};
            color: {input_text};
            selection-background-color: {t['accent']};
            border: 1px solid {t['accent']};
            outline: none;
            padding: 0px;
            font-size: 12px;
        }}
        QComboBox QAbstractItemView::item {{
            min-height: 22px;
            border: none;
            padding: 2px 4px;
        }}
        QComboBox QAbstractItemView::item:hover {{
            background-color: {t['accent']};
            color: {input_bg};
        }}
        QComboBox QAbstractItemView::item:selected {{
            background-color: {t['accent']};
            color: {input_bg};
        }}
        QComboBox QAbstractItemView QScrollBar:vertical {{
            width: 8px;
            background: {input_bg};
            border: none;
            margin: 0px;
        }}
        QComboBox QAbstractItemView QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QComboBox QAbstractItemView QScrollBar::add-line:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QComboBox QAbstractItemView QScrollBar::add-page:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QListView {{
            border: none;
            outline: 0;
        }}
        QListView::item {{
            border: none;
            padding: 0px;
            margin: 0px;
        }}
        QLineEdit {{
            background-color: {input_bg};
            color: {input_text};
            selection-background-color: {t['accent']};
            selection-color: {button_text_for_accent(t)};
            font-size: 12px;
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 2px;
        }}
        #book_item {{
            border-radius: 0px;
        }}
        #book_item[alt_row="0"] {{
            background-color: {t.get('library_row_one', t.get('library_bg', '#1A1A1A'))};
        }}
        #book_item[alt_row="1"] {{
            background-color: {t.get('library_row_two', t.get('library_bg', '#1A1A1A'))};
        }}
        #book_item[alt_row="none"] {{
            background-color: transparent;
        }}
        #book_item:hover {{
            background-color: rgba({_hex_to_rgb(t.get('library_item_hover_color', t['accent']))}, {t.get('library_item_hover_alpha', 0.50)});
        }}
        #book_cover {{
            background-color: {t['bg_dropdown']};
            border: 1px solid {t['accent_dark']};
            border-radius: 0px;
        }}
        #book_cover[placeholder="true"] {{
            font-size: 32px;
            font-weight: bold;
            color: {t['accent_light']};
            background-color: {t['bg_deep']};
        }}
        #book_progress_outer {{
            background-color: {t.get('library_slider_bg', t['slider_overall_bg'])};
            border-radius: 0px;
        }}
        #book_progress_inner {{
            background-color: {t.get('library_slider_fill', t['slider_overall_fill'])};
            border-radius: 0px;
        }}
        QProgressBar#overlay_progress_bar {{
            background-color: {t.get('library_slider_bg', t['slider_overall_bg'])};
            border: 1px solid transparent;
            border-radius: 0px;
        }}
        QProgressBar#overlay_progress_bar::chunk {{
            background-color: {t.get('library_slider_fill', t['slider_overall_fill'])};
            border: none;
            border-radius: 0px;
        }}
        #book_item_title {{
            font-weight: bold;
            color: {t.get('library_title', t['text'])};
        }}
        #book_item_author {{
            color: {t.get('library_author', t['accent_light'])};
        }}
        #book_item_narrator {{
            color: {t.get('library_narrator', t['text'])};
        }}
        #book_item_elapsed {{
            color: {t.get('library_elapsed', t['text'])};
        }}
        #book_item_total {{
            color: {t.get('library_total', t['text'])};
        }}
        #book_item_percentage {{
            color: {t.get('library_percentage', t['text'])};
        }}
        QScrollBar:vertical {{
            width: 8px;
            background: {t['bg_deep']};
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical,
        QScrollBar::sub-page:vertical {{
            background: none;
        }}
    """


def get_panel_base_stylesheet(theme_name="default"):
    """
    Rules genuinely shared, identically, by settings_panel, speed_panel,
    sleep_panel, AND sprint_panel — panel chrome/background, generic
    label/button treatment, and the generic scrollbar rules. Every one of
    these selectors was verified against actual object-name usage in
    main_window_builders.py (settings_panel), speed_controls.py, and
    sleep_timer.py before being placed here — see review/ for the 2026-08-03
    classification pass; sprint_panel.py joined the same object-name list
    2026-08-10 (the panel was otherwise getting NO background rule at all —
    not a transparency/opacity-setting bug, the selector simply never matched
    it). get_settings_stylesheet, get_speed_stylesheet, get_sleep_stylesheet,
    and get_sprint_stylesheet each return this base plus their own
    panel-specific rules (Shape A: flat string concatenation, not a QSS
    cascade — see the classification doc for why Shape B was rejected).

    Do NOT add a rule here unless it is confirmed used identically by all
    panels' own widgets, not merely "not obviously wrong" for one of
    them — the split's whole point is to stop panels silently trading
    rules through one shared function.
    """
    t = _resolve_theme(theme_name)
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    kbdnav_fill_rgb = _kbdnav_fill_rgb(t)

    return f"""
        QWidget#settings_panel, QWidget#speed_panel, QWidget#sleep_panel, QWidget#sprint_panel {{
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border-right: 1px solid {t['accent']};
            border-radius: 0px;
        }}
        QLabel {{
            color: {t['text']};
        }}
        QLabel#settings_header {{
            font-weight: bold;
            font-size: 14px;
            margin-top: 10px;
            min-height: 18px;
            max-height: 18px;
            color: {t['accent_light']};
        }}
        QPushButton {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            border-radius: 4px;
            padding: 6px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {t['accent_light']};
        }}
        QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
        QPushButton#pattern_button {{
            background: transparent;
            color: {t.get('settings_theme_names_dimmed', t['accent_dark'])};
            border: 1px solid {t['accent_dark']};
            font-size: 11px;
            padding: 4px;
        }}
        QPushButton#pattern_button[selected="true"] {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#pattern_button[is_default="true"] {{
            border: 2px solid {t['accent_light']};
        }}
        QPushButton#pattern_button:hover {{
            border: 1px solid {t['accent']};
        }}
        QPushButton#pattern_button[is_default="true"]:hover {{
            border: 2px solid {t['accent_light']};
        }}
        /* "Fill highlight" keyboard-nav marker style (2026-09-08, alternate to the traveling
           border marker — see MainWindow._update_focus_marker/config.get_keyboard_marker_style).
           Generic: paints WHATEVER control genuinely has Qt focus, so it needs no per-widget-type
           selector to reach plain Settings pattern_buttons, the tab bar's own buttons-as-tabs
           handoff, Library's folder list, checkboxes, etc. Deliberately placed in the base shared
           by all four panels (settings/speed/sleep/sprint) rather than duplicated per panel.
           Speed/Sleep/Sprint's own preset-ramp buttons are UNAFFECTED despite matching this
           selector too: their :focus color is set via a per-instance setStyleSheet
           (_apply_preset_ramp_colors), which always outranks this panel-level rule in Qt's
           cascade regardless of selector specificity — see CLAUDE.md's ramp-panel design note.

           `kbdnav_fill_active` is EXCLUSIVE to this style — do NOT gate this rule on
           `kbdnav_marker_active` (a live bug shipped exactly that way 2026-09-08: that property
           is the TRAVELING style's own "is the marker's patrol currently visible" flag, written
           by MainWindow._on_focus_marker_dormant_changed independent of which style is active —
           reusing it here made this fill paint on top of the real traveling marker every time it
           was genuinely showing, reported live as "traveling marker still everywhere"). The sole
           writer of `kbdnav_fill_active` is MainWindow._set_kbdnav_fill_active_property, called
           only from _update_focus_marker's fill_highlight branch — there is no marker patrol/
           idle-fade lifecycle to gate on for a static fill. */
        QWidget#settings_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus,
        QWidget#speed_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus,
        QWidget#sleep_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus,
        QWidget#sprint_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus {{
            background-color: rgb({kbdnav_fill_rgb});
        }}
        /* A control that is BOTH mouse-hovered AND keyboard-focused is still focused, so the
           fill has to win — same shape/reasoning as every other focus-fill rule in this file
           (see e.g. #reset_audio_btn:focus:hover below). Live-reported 2026-09-08: without this,
           arrowing onto a button the mouse happens to be resting on painted no fill at all,
           because the generic QPushButton:hover rule above (same specificity, later in the
           traveling-marker case would be irrelevant, but here both rules are plain QPushButton
           pseudo-class selectors of equal specificity) wins ties by source order — QPushButton:hover
           is declared earlier in this same function, so a plain :focus rule alone always lost the
           tie whenever :hover also matched. QPushButton#pattern_button:hover only overrides
           border, not background, so this compound only needs to out-rank the GENERIC
           QPushButton:hover's background-color, not a widget-specific one. */
        QWidget#settings_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus:hover,
        QWidget#speed_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus:hover,
        QWidget#sleep_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus:hover,
        QWidget#sprint_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus:hover {{
            background-color: rgb({kbdnav_fill_rgb});
        }}
        QScrollBar:vertical {{
            width: 8px;
            background: {t['bg_deep']};
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical,
        QScrollBar::sub-page:vertical {{
            background: none;
        }}
    """


def get_settings_stylesheet(theme_name="default"):
    """
    settings_panel-specific rules only: base (get_panel_base_stylesheet) plus
    tab widget styling, theme/pattern buttons, folder list, combo/line-edit
    inputs, and the Audio tab's reset button/balance slider. None of these
    selectors matched a widget outside settings_panel's own build code
    (main_window_builders.py: build_settings_panel + its Audio/Library tabs)
    as of the 2026-08-03 classification pass.

    QComboBox/QScrollArea/QWidget#theme_selector_container are dead code as of
    that same pass — no QComboBox or QScrollArea is constructed anywhere in
    settings_panel, speed_panel, or sleep_panel today. Left in place
    (unverified further, no live effect either way) — see TODO.md.
    """
    t = _resolve_theme(theme_name)
    text_rgb = _hex_to_rgb(t['text'])
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    tab_hover_bg = t.get('tab_hover_bg', t['accent'])
    tab_hover_opacity = t.get('tab_hover_opacity', 0.85)
    tab_hover_text = t.get('tab_hover_text', t['text'])
    panel_dimmed_color = t.get('settings_theme_names_dimmed', t['accent_dark'])
    grid_btn_style = _resolve_ramp_grid_button_style(t, accent_style)

    return get_panel_base_stylesheet(theme_name) + f"""
        QPushButton#panel_grid_eoc_btn, QPushButton#panel_grid_set_btn {{
            /* Fold End of chapter/Set into the preset ramp's own BACKGROUND —
               see _resolve_ramp_grid_button_style's docstring and the
               preset_ramp_grid_buttons_keep_default theme-key doc. An ID
               selector always outranks the generic QPushButton type selector
               below regardless of source order (CSS/QSS specificity), so
               this wins without needing any particular placement — kept
               near the top of this stylesheet for readability, grouped with
               the ramp's own fold-in logic rather than buried after it. */
            background: {grid_btn_style};
        }}
        QLabel#theme_hint {{
            font-size: 12px;
            color: {t['accent']};
        }}
        QComboBox {{
            background-color: {t['bg_dropdown']};
            color: {t['text']};
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 3px 5px;
            padding-right: 0px;
            font-size: 12px;
            min-height: 22px;
        }}
        QComboBox::drop-down {{
            border: none;
            width: 20px;
        }}
        QComboBox::down-arrow {{
            image: none;
            border-left: 5px solid transparent;
            border-right: 5px solid transparent;
            border-top: 5px solid {t['accent']};
            margin-top: 2px;
        }}
        QComboBox QAbstractItemView {{
            background-color: {t['bg_dropdown']};
            color: {t['text']};
            selection-background-color: {t['accent']};
            border: 1px solid {t['accent']};
            outline: none;
            padding: 0px;
            font-size: 12px;
        }}
        QComboBox QAbstractItemView::item {{
            min-height: 22px;
        }}
        QTabWidget::pane {{
            border-top: 1px solid {t['accent_dark']};
            background: transparent;
        }}
        QTabBar::tab {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
            padding: 3px 8px 3px 9px;
            font-size: 12px;
            font-weight: bold;
            border-top-left-radius: 2px;
            border-top-right-radius: 2px;
            margin-right: 0px;
            margin-left: 2px;
        }}
        QTabBar::tab:selected {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QTabBar::tab:hover:!selected {{
            background: rgba({_hex_to_rgb(tab_hover_bg)}, {tab_hover_opacity});
            color: {tab_hover_text};
        }}
        /* Keyboard-mode hover suppression (2026-09-03). While the keyboard is driving,
           MainWindow._set_keyboard_nav_active puts kbdnav="true" on #settings_panel and these
           rules neutralize :hover, so the traveling focus marker is the ONLY thing claiming
           "you are here" — previously the marker and the cursor's :hover both lit up on
           different controls and nothing said which one Enter would act on.

           Scoped to #settings_panel deliberately: #pattern_button:hover lives in the SHARED
           get_panel_base_stylesheet, used by Speed/Sleep/Sprint too. Overriding here (this
           sheet is appended to the base) rather than editing the shared rule leaves Speed
           untouched by construction (Sleep has its own equivalent override — see
           get_sleep_stylesheet).

           Each override restates the widget's non-hover appearance rather than using an
           `inherit`-style reset, which QSS does not support — :hover simply loses. Keep these
           in sync if the base rules' resting colors change.

           ADDED [kbdnav_style="traveling"] (2026-09-08, live regression fix): this suppression
           exists specifically so the TRAVELING marker is the sole "you are here" signal — it
           must NOT apply under "fill_highlight" style, where the fill itself (via the
           QPushButton:focus/:focus:hover rules in get_panel_base_stylesheet) needs mouse hover
           to lose to keyboard focus, not to a blanket transparent override that wins regardless
           of focus. Without this guard, arrowing onto a button the mouse was already resting on
           painted no fill at all under fill_highlight — these unconditional rules silently
           re-applied the "transparent" resting look on top of the (correctly won) :focus:hover
           rule, because #pattern_button:hover's ID selector outranks a bare QPushButton
           pseudo-class chain. See MainWindow._set_keyboard_nav_active's kbdnav_style comment for
           where this property is written — it is ALWAYS set (both styles), unlike
           kbdnav_fill_active/kbdnav_marker_active which are each written only by their own
           style's code path. */
        QWidget#settings_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button:hover {{
            background: transparent;
            border: 1px solid {t['accent_dark']};
        }}
        QWidget#settings_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button[selected="true"]:hover {{
            background: {t['accent']};
        }}
        QWidget#settings_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button[is_default="true"]:hover {{
            border: 2px solid {t['accent_light']};
        }}
        QWidget#settings_panel[kbdnav="true"][kbdnav_style="traveling"] QTabBar::tab:hover:!selected {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
        }}
        /* "Fill highlight" style, tab-bar case (2026-09-09) — the gap Pryme reported: no
           visual distinction for "keyboard focus is on the tab bar itself" (vs. genuinely no
           focus) under fill_highlight, since QTabBar::tab:selected already paints an
           unconditional accent fill regardless of focus. An EARLIER attempt at this used
           `QTabBar:focus::tab:selected` — a :focus PSEUDO-STATE chained directly ahead of a
           ::sub-control on the SAME widget — and caused live, unverifiable paint artifacts
           between tabs on theme switch (removed 2026-09-08, see SESSION.md). This rule
           deliberately avoids that combinator shape entirely: it's a DESCENDANT selector
           (ancestor attribute selector + a plain ::tab:selected sub-control, no pseudo-state
           chained onto QTabBar itself) — the exact same proven shape as the hover-suppression
           rule immediately above this one and at line ~4189, just gated on a DIFFERENT,
           narrower property: `kbdnav_tab_focused`, NOT `kbdnav_fill_active`. The broader
           property means "keyboard nav is active somewhere in this panel" — true even while
           focus is on a BUTTON inside a tab, which would paint this tab's fill AND the
           button's fill at once (the "which one does Enter act on" ambiguity the whole
           modality system exists to avoid). `kbdnav_tab_focused` is exclusively true when the
           tab bar itself is the genuinely focused widget — see
           MainWindow._update_focus_marker's fill_highlight branch, which is the sole writer.

           COLOR SOURCE (2026-09-09 live correction): uses tab_hover_bg/opacity/text — the SAME
           color the mouse-hover rule above uses — NOT kbdnav_fill_rgb (the pattern-button fill
           color). Pryme's explicit call: keyboard focus on the tab bar should look like mouse
           hover for consistency, not like a focused pattern_button; the pattern_button fill
           stays untouched. Since both mouse and keyboard now read the identical key, no new
           theme key was needed — just this rename (see the key's own doc comment above,
           GROUP 8) and this rule reading it instead of the derived fill color. */
        QWidget#settings_panel[kbdnav="true"][kbdnav_tab_focused="true"] QTabBar::tab:selected {{
            background: rgba({_hex_to_rgb(tab_hover_bg)}, {tab_hover_opacity});
            color: {tab_hover_text};
        }}
        /* Mouse-hover takeaway (2026-09-09 live report): "if mouse is hovering over tab 3, if I
           choose tab 2 with the key... mouse hover is not taken away." Most-recent-input-wins,
           same principle the traveling style's own [kbdnav_style="traveling"] suppression rule
           above already applies — but that rule is scoped to "traveling", so fill_highlight had
           NO equivalent at all. Deliberately scoped to [kbdnav_tab_focused="true"] (not the
           broader kbdnav="true"/kbdnav_fill_active) so this ONLY suppresses hover while the
           keyboard is genuinely driving the tab bar specifically — a hovered tab while keyboard
           focus is on a button inside some tab is a different case entirely (not addressed
           here; that's the broader hover-pickup-vs-highlight-consolidation work flagged in
           TODO.md as intentionally deferred). Restates the resting (non-hover, non-selected)
           tab appearance, same shape as every other suppression rule in this file — QSS has no
           `inherit`. */
        QWidget#settings_panel[kbdnav="true"][kbdnav_tab_focused="true"] QTabBar::tab:hover:!selected {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
        }}
        QTabWidget QWidget {{
            background: transparent;
        }}
        QScrollArea,
        QWidget#theme_selector_container {{
            background: transparent;
            border: none;
        }}
        QScrollArea QWidget#qt_scrollarea_viewport {{
            background: transparent;
        }}
        QListWidget#settings_folder_list {{
            background-color: {t['bg_dropdown']};
            border: 1px solid {t['accent']};
            border-radius: 4px;
            color: {t['text']};
            font-size: 12px;
        }}
        QListWidget#settings_folder_list::item:selected {{
            background-color: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        /* No QSS rule for the current-row keyboard cursor: Qt has no `::item:focus` (or any
           per-item "this is the current row") pseudo-state to hook one into — `:focus` in QSS
           applies to the WIDGET as a whole, not a row (confirmed live 2026-09-05: a rule here
           set to solid white produced zero visual change). The cursor is instead painted as a
           small dot by _FolderListItemDelegate (ui/main_window_builders.py), which also isn't
           traced by the traveling border marker (ui/focus_marker.py skips it — see
           _FILL_FOCUS_OBJECT_NAMES). See _FolderListItemDelegate's docstring for why a dot,
           not a fill: an earlier version tried the current row as a distinct FILL shade instead,
           and live use of it surfaced exactly the ambiguity a single fill-based affordance can't
           resolve once several rows are actually selected. focus_folder_list_dot (GROUP 10,
           above) still names the dot's color. */
        QPushButton#theme_item, QPushButton#theme_interval_btn {{
            background: transparent;
            color: {panel_dimmed_color};
            border: none;
            text-align: center;
            font-size: 12px;
            padding: 1px 0px;
        }}
        QPushButton#theme_item {{ font-weight: normal; }}
        QPushButton#theme_item:disabled {{
            color: {panel_dimmed_color};
        }}
        QPushButton#theme_interval_btn {{ font-weight: bold; }}
        QPushButton#theme_item[selected="true"],
        QPushButton#theme_interval_btn[selected="true"] {{
            color: {t['accent']};
            font-weight: bold;
        }}
        QPushButton#theme_item:hover,
        QPushButton#theme_interval_btn:hover {{
            color: {t['accent_light']};
            background: rgba({_hex_to_rgb(t['accent'])}, 0.1);
        }}
        /* Keyboard-navigation's synthetic "hover" look for the swatch grid
           (ThemeManager._set_kbdnav_swatch_hover) — a real PROPERTY, not
           Qt.WidgetAttribute.WA_UnderMouse. WA_UnderMouse was tried first and does NOT drive
           :hover QSS matching the way it looks like it should: confirmed by direct offscreen
           pixel comparison (2026-09-06) that setting it plus unpolish()/polish() — and even
           dispatching a real QEnterEvent via sendEvent() — produced byte-identical output to
           the un-hovered state. Same shape as the `[selected="true"]`/`[active_display="true"]`
           properties directly above/below this rule, which DO reliably repaint via that exact
           setProperty + unpolish/polish sequence — this reuses that same proven mechanism
           instead of a second, broken one. */
        QPushButton#theme_item[kbdnav_hover="true"],
        QPushButton#theme_interval_btn[kbdnav_hover="true"] {{
            color: {t['accent_light']};
            background: rgba({_hex_to_rgb(t['accent'])}, 0.1);
        }}
        QPushButton#theme_item[active_display="true"] {{
            text-decoration: underline;
            font-weight: bold;
        }}
        QLabel#theme_interval_label {{
            color: {panel_dimmed_color};
            font-size: 12px;
            padding: 1px 0px;
        }}
        QLabel#theme_interval_label[selected="true"] {{
            color: {t['accent']};
            font-weight: bold;
        }}
        /* Keyboard focus shown as an underline, not the traveling marker (focus_marker.py
           skips it — see _FILL_FOCUS_OBJECT_NAMES). Same "border marker doesn't read well on
           this control" reasoning as #reset_audio_btn's fill above, confirmed live 2026-09-06
           on this widget specifically (too small/plain a QLabel for the marker to read
           clearly). Scoped to kbdnav="true" so it only shows while the keyboard is driving.

           `text-decoration: underline` was tried first and does NOT render on QLabel via
           QSS — confirmed by direct offscreen pixel comparison (2026-09-06): identical output
           with and without the rule, on a widget that DOES have real Qt focus. Unlike
           QPushButton (theme_item[active_display="true"] above, where the same property
           genuinely works), QLabel's paintEvent doesn't consult the stylesheet's text-
           decoration when drawing its text — the same class of "plausible QSS property,
           silently inert on this specific widget type" gotcha CLAUDE.md documents for
           QComboBox/QListWidget pseudo-states. `border-bottom` is a real box-model property
           every QWidget's style-aware paint path honors, confirmed rendering correctly in the
           same pixel comparison — used here instead as the actual working substitute. */
        QWidget#settings_panel[kbdnav="true"] QLabel#theme_interval_label:focus {{
            border-bottom: 1px solid {t['accent_light']};
        }}
        QPushButton#theme_add_all, QPushButton#theme_remove_all,
        QPushButton#theme_change_now, QPushButton#secondary_button {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            font-size: 11px;
            padding: 4px 8px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#theme_add_all:hover, QPushButton#theme_remove_all:hover,
        QPushButton#theme_change_now:hover, QPushButton#secondary_button:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
            font-weight: bold;
        }}
        /* Add all/Remove all/Change now dim when they'd be a no-op — see
           MainWindow.theme_manager._update_theme_pool_buttons_enabled. Same treatment as
           Library's Add/Remove/Rescan buttons below (transparent-background buttons dim their
           text/border since there's no fill to dim), reported live 2026-09-09 after all three
           stayed clickable while doing nothing (all themes already selected; only one theme
           left in the pool; rotating with a single candidate). secondary_button intentionally
           excluded — it has no enable/disable logic tied to it. */
        QPushButton#theme_add_all:disabled, QPushButton#theme_remove_all:disabled,
        QPushButton#theme_change_now:disabled {{
            background: transparent;
            color: rgba({_hex_to_rgb(t['text'])}, 0.35);
            border: 1px solid rgba({_hex_to_rgb(t['accent_dark'])}, 0.35);
            font-weight: bold;
        }}
        QPushButton#library_add_folder_btn, QPushButton#library_remove_folder_btn,
        QPushButton#library_rescan_btn {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            padding: 4px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#library_add_folder_btn:hover, QPushButton#library_remove_folder_btn:hover,
        QPushButton#library_rescan_btn:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
            font-weight: bold;
        }}
        QPushButton#library_add_folder_btn:pressed, QPushButton#library_remove_folder_btn:pressed,
        QPushButton#library_rescan_btn:pressed {{
            background-color: {t['accent_dark']};
            color: {button_text_for_accent(t)};
            font-weight: bold;
        }}
        /* Remove and Rescan are disabled while no folders are configured (app.py's
           _update_folder_list_widget). Dim the label and the border rather than hiding the
           buttons, which would strand Add alone on the left. These buttons are transparent, so
           there is no fill to dim — the text and border ARE the button.
           Listed after :hover/:pressed so it wins for a disabled button at equal specificity;
           Qt does not deliver those states to a disabled widget anyway, but source order makes
           that explicit rather than incidental. */
        QPushButton#library_add_folder_btn:disabled, QPushButton#library_remove_folder_btn:disabled,
        QPushButton#library_rescan_btn:disabled {{
            background: transparent;
            color: rgba({_hex_to_rgb(t['text'])}, 0.35);
            border: 1px solid rgba({_hex_to_rgb(t['accent_dark'])}, 0.35);
            font-weight: bold;
        }}
        #reset_audio_btn {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            font-size: 14px;
            padding: 10px;
        }}
        /* Mouse hover. Needs its own ID-level rule: the generic `QPushButton:hover` cannot
           reach this button, because the ID selector above outranks a plain type selector on
           specificity and simply wins. That is why this button had no hover response at all
           (pre-existing, found 2026-09-05 — not caused by the keyboard-focus work below).

           Reads the SAME focus_audio_tab_reset key as the keyboard focus fill below, so the two
           can never drift: "this button is active" is one state here, whether you arrived by
           mouse or by keyboard. Overriding the key in a theme moves both together.

           Deliberately NOT extended to #disable_sleep_btn, which has the identical hover gap:
           this family of "reset/destructive action" buttons is explicitly un-unified (see
           get_sleep_stylesheet's docstring) and unifying them is its own TODO item. */
        #reset_audio_btn:hover {{
            background: {t.get('focus_audio_tab_reset', t['accent_light'])};
        }}
        /* Keyboard focus on the Reset button is shown as a FILL SHIFT, not the traveling
           border marker (ui/focus_marker.py skips it — see _FILL_FOCUS_OBJECT_NAMES). The
           marker is a thin-border affordance: it reads well crawling a small #pattern_button
           or a tab, and reads as noise around a large filled button, where the border is not
           what the eye tracks (live judgement 2026-09-04). Same reason Library's list boxes
           will need their own treatment.

           Default is accent_light — the exact step this button's own mouse hover already uses
           (the generic QPushButton:hover rule), so keyboard focus and mouse hover agree.
           focus_audio_tab_reset overrides it per theme.

           Scoped to kbdnav="true" so it applies only while the keyboard is driving; with the
           mouse, ordinary :hover behaviour is unchanged. */
        QWidget#settings_panel[kbdnav="true"] #reset_audio_btn:focus {{
            background: {t.get('focus_audio_tab_reset', t['accent_light'])};
        }}
        /* Keyboard-mode hover suppression, same contract as #pattern_button above: while the
           keys are driving, a hovered-but-unfocused Reset button must not also light up. */
        QWidget#settings_panel[kbdnav="true"] #reset_audio_btn:hover {{
            background: {accent_style};
        }}
        /* ...but a control that is BOTH hovered and keyboard-focused is still focused, so the
           focus fill has to win. Listed after the :hover rule above: equal specificity, so
           source order decides. */
        QWidget#settings_panel[kbdnav="true"] #reset_audio_btn:focus:hover {{
            background: {t.get('focus_audio_tab_reset', t['accent_light'])};
        }}
        QLabel#audio_superseded_label {{
            color: {t['accent_light']};
            font-size: 12px;
            font-style: italic;
            padding: 2px 2px 4px 2px;
        }}
        #balance_slider, #eq_slider_100, #eq_slider_300, #eq_slider_1000, #eq_slider_3000, #eq_slider_8000 {{
            qproperty-bg_color: "{_audio_slider_bg_hex(t)}";
            qproperty-fill_color: "{t['slider_chapter_fill']}";
        }}
        QLabel#eq_freq_label {{
            font-size: 10px;
            font-weight: normal;
            color: {t['text']};
        }}
        QComboBox QAbstractItemView QScrollBar:vertical,
        QListWidget#settings_folder_list QScrollBar:vertical {{
            width: 8px;
            background: {t['bg_deep']};
            border: none;
            margin: 0px;
        }}
        QComboBox QAbstractItemView QScrollBar::groove:vertical {{
            border: none;
            background: transparent;
            margin: 0px;
        }}
        QComboBox QAbstractItemView QScrollBar::handle:vertical,
        QListWidget#settings_folder_list QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QComboBox QAbstractItemView QScrollBar::add-line:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QComboBox QAbstractItemView QScrollBar::add-page:vertical,
        QComboBox QAbstractItemView QScrollBar::sub-page:vertical {{
            background: none;
        }}
    """


def get_speed_stylesheet(theme_name="default"):
    """
    speed_panel-specific rules only: base (get_panel_base_stylesheet) plus...
    nothing. As of the 2026-08-03 classification pass, speed_panel has ZERO
    rules beyond the shared base — every selector speed_controls.py's own
    widgets need (pattern_button, settings_header, the panel chrome itself) is
    already in get_panel_base_stylesheet. Observed and flagged, not
    compensated for: this is not a bug or an oversight in the split, it is
    what the original combined function's rules actually covered for this
    panel. Whether Speed should eventually get its own distinct visual
    treatment is a design question for later, not something this split
    should manufacture a rule to address.
    """
    return get_panel_base_stylesheet(theme_name)


def get_sleep_stylesheet(theme_name="default"):
    """
    sleep_panel-specific rules only: base (get_panel_base_stylesheet) plus the
    custom-duration QLineEdit input and the disable-sleep-timer button.

    #disable_sleep_btn and #reset_audio_btn (settings' Audio tab) used to
    share one combined QSS rule despite belonging to different panels —
    split apart here rather than unified, per Pryme's explicit instruction:
    the app has several visually different "reset/destructive action" button
    styles (this one, Delete-listening-history, Tag deletion, Reset-all-stats)
    with no single intentional system behind them. Unifying them is tracked
    as its own future TODO.md item, not something to solve inside this
    structural split.
    """
    t = _resolve_theme(theme_name)
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    grid_btn_style = _resolve_ramp_grid_button_style(t, accent_style)

    return get_panel_base_stylesheet(theme_name) + f"""
        QPushButton#panel_grid_eoc_btn, QPushButton#panel_grid_set_btn {{
            /* Fold End of chapter/Set into the preset ramp's own BACKGROUND —
               mirrors get_settings_stylesheet's/get_sprint_stylesheet's
               identical rule — see _resolve_ramp_grid_button_style's
               docstring. THIS is the actual sleep_panel stylesheet function
               (get_settings_stylesheet, despite its name, styles the
               SETTINGS tab's panel, not Sleep's — the original 2026-10-03
               fold-in fix was added there and to get_sprint_stylesheet but
               missed this one, since Sleep has its own dedicated function;
               confirmed live the same day when Dorian Gray/Sunspear/Camorr's
               Sleep panel still showed the old, un-folded-in background). */
            background: {grid_btn_style};
        }}
        QLineEdit {{
            background-color: {t['bg_dropdown']};
            color: {t['text']};
            selection-background-color: {t['accent']};
            selection-color: {button_text_for_accent(t)};
            font-size: 12px;
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 2px;
        }}
        #disable_sleep_btn {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            font-size: 14px;
            padding: 10px;
            margin-top: 10px;
        }}
        /* Mouse hover/press. This button had NEITHER — the identical, already-documented
           #reset_audio_btn gap (get_settings_stylesheet), deliberately left open there per
           Pryme's explicit "un-unified reset buttons" instruction above. Filled in now that
           this panel gained keyboard navigation and the gap became directly relevant
           (reported live 2026-09-06/07) — still NOT unified with #reset_audio_btn's rule, same
           reasoning: two different buttons, two independent style choices. Needs its own
           ID-level rule for the same reason #reset_audio_btn does — an ID selector outranks
           the generic QPushButton:hover and simply wins, so the base :hover rule never reached
           this button at all. */
        #disable_sleep_btn:hover {{
            background: {t.get('focus_sleep_disable_btn', t['accent_light'])};
        }}
        #disable_sleep_btn:pressed {{
            background: {t['accent_dark']};
        }}
        /* Keyboard focus shown as the SAME fill mouse hover uses (explicit instruction,
           2026-09-07: "We should add one and use the same for when it becomes active with
           the keyboard navigation") — not the traveling marker, same reasoning as
           #reset_audio_btn's focus fill (a border affordance reads as noise around a large
           filled button). Scoped to kbdnav="true" so it only shows while the keyboard is
           driving; the mouse's own :hover above is unaffected. */
        QWidget#sleep_panel[kbdnav="true"] #disable_sleep_btn:focus {{
            background: {t.get('focus_sleep_disable_btn', t['accent_light'])};
        }}
        /* Keyboard-mode hover suppression, same contract as Settings' #pattern_button rules:
           while the keys are driving, a hovered-but-unfocused control must not also light up. */
        QWidget#sleep_panel[kbdnav="true"] #disable_sleep_btn:hover {{
            background: {accent_style};
        }}
        QWidget#sleep_panel[kbdnav="true"] #disable_sleep_btn:focus:hover {{
            background: {t.get('focus_sleep_disable_btn', t['accent_light'])};
        }}
        /* Keyboard-mode hover suppression for the panel's ordinary pattern_button rows (the
           Fade-out row) — same contract and same reasoning as Settings' equivalent rules
           (get_settings_stylesheet), scoped to #sleep_panel instead of #settings_panel since
           get_panel_base_stylesheet's #pattern_button:hover is shared by all four panels and
           none of the other three had a keyboard marker to compete with until now.

           [kbdnav_style="traveling"] guard added 2026-09-08 — see the identical guard's
           rationale on Settings' equivalent rules in get_settings_stylesheet (same live
           regression, same fix, same reasoning). */
        QWidget#sleep_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button:hover {{
            background: transparent;
            border: 1px solid {t['accent_dark']};
        }}
        QWidget#sleep_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button[selected="true"]:hover {{
            background: {t['accent']};
        }}
        /* Keyboard focus on `end_chap_btn` — the one grid cell that is NOT one of the 14
           ramped duration-preset buttons (those are painted via SleepTimerPanel's own
           per-instance setStyleSheet and need their own :focus rule instead — see
           _apply_preset_ramp_colors). Scoped to its objectName (#panel_grid_eoc_btn), NOT a
           bare QPushButton type selector — that was tried first and was a real, live-reported
           bug: it also matched EVERY other plain button in the panel (set_custom_btn), and
           worse, in Sprint's sibling stylesheet, #stats_reset_btn — which has no :focus rule
           of its own to out-rank a generic one, so it silently gained the same fill it was
           explicitly supposed to be excluded from ("Reset all sprint data should keep the
           traveling marker"). A plain :focus rule (not a synthetic property) is still correct
           because this is a real QPushButton that genuinely receives Qt focus when the grid
           cursor lands on it — only the SELECTOR'S SCOPE was wrong, not the mechanism. */
        QWidget#sleep_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:focus {{
            background-color: {t['accent_light']};
        }}
        /* Keyboard-mode hover suppression for the SAME button — the mouse-hovered button, if
           different from the keyboard-focused one, must not also light up. Restates the base
           rule's own resting/hover colors (get_panel_base_stylesheet) rather than an
           `inherit`-style reset, which QSS doesn't support — same shape as every other kbdnav
           suppression rule in this file. */
        QWidget#sleep_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:hover {{
            background: {accent_style};
        }}
        QWidget#sleep_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:focus:hover {{
            background-color: {t['accent_light']};
        }}
        QLabel#sleep_conflict_confirm {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
    """


def get_sprint_stylesheet(theme_name="default"):
    """
    sprint_panel-specific rules only: base (get_panel_base_stylesheet) plus the
    custom-duration QLineEdit input, the disable-sprint button, the conflict/
    reset confirm labels, and the reset-sprint-data button (#stats_reset_btn,
    shared object name with StatsPanel's own reset button and Book Detail's
    "Delete listening history" — copied here verbatim since each panel's
    stylesheet function is self-contained and this object name was previously
    undefined in THIS function's scope, silently falling back to Qt's default
    QPushButton styling: outline-only with no hover/pressed fill, reported
    live via screenshot comparison against Stats' own button, 2026-08-12).
    Mirrors get_sleep_stylesheet's shape exactly — see that function's
    docstring for why #disable_sprint_btn isn't unified with the other
    destructive-action button styles in this app.

    The grace-period row (objectName #pattern_button, same as sleep's fade row)
    needs NO sprint-specific rule here — it's already fully covered by
    get_panel_base_stylesheet's #pattern_button/#pattern_button[selected="true"]
    rules. Sprint never sets the is_default property (no persisted default grace
    exists, only the in-memory _grace_pool_s_setting — see sprint_panel.py), so
    that selector variant simply never matches for these buttons; no rule is
    needed or added for it here.
    """
    t = _resolve_theme(theme_name)
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    grid_btn_style = _resolve_ramp_grid_button_style(t, accent_style)

    return get_panel_base_stylesheet(theme_name) + f"""
        QPushButton#panel_grid_eoc_btn, QPushButton#panel_grid_set_btn {{
            /* Fold End of chapter/Set into the preset ramp's own BACKGROUND —
               mirrors get_settings_stylesheet's identical rule (Sleep) —
               see _resolve_ramp_grid_button_style's docstring. */
            background: {grid_btn_style};
        }}
        QLineEdit {{
            background-color: {t['bg_dropdown']};
            color: {t['text']};
            selection-background-color: {t['accent']};
            selection-color: {button_text_for_accent(t)};
            font-size: 12px;
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 2px;
        }}
        #disable_sprint_btn {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            font-size: 14px;
            padding: 10px;
            margin-top: 10px;
        }}
        /* Mouse hover/press + keyboard focus — same gap, same fix shape as
           get_sleep_stylesheet's #disable_sleep_btn (see that function's docstring for the
           full reasoning: an ID selector outranks the generic QPushButton:hover, so this
           button had neither state at all). Keyboard focus uses the SAME look as mouse hover
           (explicit instruction, 2026-09-07 — "Cancel the sprint should have used the hover
           styling instead of the traveling marker, mimicking the Disable sleep timer
           button"), not a separately-tunable color — hence no focus_sprint_disable_btn theme
           key; both states read t['accent_light'] directly. */
        #disable_sprint_btn:hover {{
            background: {t['accent_light']};
        }}
        #disable_sprint_btn:pressed {{
            background: {t['accent_dark']};
        }}
        QWidget#sprint_panel[kbdnav="true"] #disable_sprint_btn:focus {{
            background: {t['accent_light']};
        }}
        QWidget#sprint_panel[kbdnav="true"] #disable_sprint_btn:hover {{
            background: {accent_style};
        }}
        QWidget#sprint_panel[kbdnav="true"] #disable_sprint_btn:focus:hover {{
            background: {t['accent_light']};
        }}
        /* Keyboard focus on `_eoc_btn` ("End of chapter," the grid's one non-ramped cell —
           the 10 duration presets are painted via SprintPanel's own per-instance
           setStyleSheet and have their own :focus rule instead, see _apply_preset_ramp_
           colors). Scoped to its objectName (#panel_grid_eoc_btn), NOT a bare QPushButton
           type selector — that was tried first and was a real, live-reported bug: a claim
           here that "#stats_reset_btn's own ID-scoped rule outranks this generic type
           selector" was WRONG — #stats_reset_btn has :hover/:pressed rules but no :focus rule
           of its own, so there was nothing to out-rank the generic one with, and it silently
           gained the same fill it was explicitly supposed to be excluded from ("Reset all
           sprint data should keep the traveling marker" — confirmed broken live via
           screenshot, 2026-09-07). Fixed by scoping to the button's own objectName instead of
           relying on a specificity fight that didn't actually exist. */
        QWidget#sprint_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:focus {{
            background-color: {t['accent_light']};
        }}
        QWidget#sprint_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:hover {{
            background: {accent_style};
        }}
        QWidget#sprint_panel[kbdnav="true"] QPushButton#panel_grid_eoc_btn:focus:hover {{
            background-color: {t['accent_light']};
        }}
        QLabel#sprint_conflict_confirm {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
        QLabel#sprint_reset_confirm {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
        QPushButton#stats_reset_btn {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            padding: 4px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#stats_reset_btn:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#stats_reset_btn:pressed {{
            background: {t['accent_dark']};
            color: {button_text_for_accent(t)};
        }}
    """


def get_stats_stylesheet(theme_name="default"):
    """
    Dedicated stylesheet for the StatsPanel. Copy of settings style but with
    reduced horizontal padding for tabs to accommodate more categories.
    """
    t = _resolve_theme(theme_name)
    text_rgb = _hex_to_rgb(t['text'])
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    tab_hover_bg = t.get('tab_hover_bg', t['accent'])
    tab_hover_opacity = t.get('tab_hover_opacity', 0.85)
    tab_hover_text = t.get('tab_hover_text', t['text'])
    panel_dimmed_color = t.get('settings_theme_names_dimmed', t['accent_dark'])
    finished_color = t.get('stats_finished_title', t.get('accent_light', t.get('accent_dark', '#BA7BBA')))
    kbdnav_fill_rgb = _kbdnav_fill_rgb(t)
    notice = file_notice_colors(t)

    return f"""
        QWidget#book_detail_panel {{
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border-radius: 0px;
        }}
        QLabel#book_detail_save_label {{
            color: {t['accent']};
        }}
        QLabel#book_detail_confirm_remove {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
        QLabel#book_detail_confirm_finished {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
        QLineEdit#book_detail_title,
        QLineEdit#book_detail_author,
        QLineEdit#book_detail_narrator,
        QLineEdit#book_detail_year {{
            background: transparent;
            border: 1px solid transparent;
            font-size: 14px;
            border-radius: 0px;
            padding: 0px;
            margin: 0px;
            color: {t['text']};
            selection-background-color: {t['accent']};
        }}
        QWidget#stats_panel {{
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border-right: 1px solid {t['accent']};
            border-radius: 0px;
        }}
        QLabel {{
            color: {t['text']};
        }}
        QLabel#settings_header {{
            font-weight: bold;
            font-size: 14px;
            margin-top: 10px;
            color: {t['accent_light']};
        }}
        QLabel#stats_day_label {{
            font-size: 15px;
            font-weight: bold;
            color: {t['accent']};
        }}
        QLabel#stats_day_total {{
            font-weight: bold;
            font-size: 15px;
            margin-top: 0px;
            color: {t['accent_light']};
        }}
        QLabel#stats_history_header {{
            font-weight: bold;
            font-size: 15px;
            color: {t['accent_light']};
        }}
        QPushButton {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            border-radius: 4px;
            padding: 6px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {t['accent_light']};
        }}
        QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
        QPushButton#book_detail_close_btn {{
            background-color: {t['accent']};
            color: {t['bg_main']};
            border: none;
            border-radius: 7px;
            font-size: 9px;
            padding: 0px;
        }}
        QPushButton#book_detail_close_btn:hover {{
            background-color: {t['accent']};
            color: {t['text']};
        }}
        QTabWidget::pane {{
            border-top: 1px solid {t['accent_dark']};
            background: transparent;
        }}
        QTabBar::tab {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
            padding: 3px 7px;
            min-height: 20px;
            font-size: 12px;
            font-weight: bold;
            border-top-left-radius: 2px;
            border-top-right-radius: 2px;
            margin: 0px 1px;
        }}
        QTabBar::tab:selected {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QTabBar::tab:hover:!selected {{
            background: rgba({_hex_to_rgb(tab_hover_bg)}, {tab_hover_opacity});
            color: {tab_hover_text};
        }}
        QTabWidget#stats_tabs QTabBar::tab:last {{
            padding-top: -2px;
            padding-bottom: 0px;
        }}
        QTabWidget QWidget {{
            background: transparent;
        }}
        QWidget#stats_time_tab {{
            background: {t['bg_main']};
        }}
        QWidget#stats_time_tab QWidget {{
            background: transparent;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollArea QWidget#qt_scrollarea_viewport {{
            background: transparent;
        }}
        QPushButton#pattern_button {{
            background: transparent;
            color: {panel_dimmed_color};
            border: 1px solid {t['accent_dark']};
            font-size: 11px;
            padding: 4px;
        }}
        QPushButton#pattern_button[selected="true"] {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#pattern_button:hover {{
            border: 1px solid {t['accent']};
        }}
        /* Keyboard-nav QSS for Stats (2026-09-08, first pass) — this stylesheet is a fully
           standalone copy (see this function's own docstring), NOT built on
           get_panel_base_stylesheet, so none of that function's kbdnav rules reach here for
           free the way they do for settings/speed/sleep/sprint. Reported live: "Fill highlight
           doesn't have any affect. It just doesn't appear" — the panel WAS correctly wired into
           the modality system (kbdnav/kbdnav_fill_active properties get set), there was just no
           QSS rule here to actually paint anything. Mirrors get_panel_base_stylesheet's
           QPushButton:focus/:focus:hover pair exactly (same property gate, same color source).
           Speed/Sleep/Sprint's own ramp-preset buttons have no equivalent in Stats — nothing
           here plays that role, so no analogous "keep the existing color" carve-out is needed. */
        QWidget#stats_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus {{
            background-color: rgb({kbdnav_fill_rgb});
        }}
        QWidget#stats_panel[kbdnav="true"][kbdnav_fill_active="true"] QPushButton:focus:hover {{
            background-color: rgb({kbdnav_fill_rgb});
        }}
        /* Traveling-style hover suppression, added proactively alongside the fill-highlight fix
           above rather than waiting for a second live report of the same gap already fixed for
           Settings/Sleep this session (see get_settings_stylesheet's identical rule and its own
           comment for the full "why" — the traveling marker must be the ONLY thing claiming
           "you are here" while the keyboard drives, or the marker and a stale mouse :hover can
           disagree about which control Enter would act on). */
        QWidget#stats_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button:hover {{
            background: transparent;
            border: 1px solid {t['accent_dark']};
        }}
        QWidget#stats_panel[kbdnav="true"][kbdnav_style="traveling"] QPushButton#pattern_button[selected="true"]:hover {{
            background: {t['accent']};
        }}
        /* Traveling-style tab-bar hover suppression (2026-09-15) — the ACTUAL original gap
           this whole investigation started from (live report: "Stats doesn't have that,
           and two highlights coexist at the same time"). Mirrors get_settings_stylesheet's
           identical rule exactly. This is NOT the same fix as MainWindow._resync_tab_bar_hover
           (app.py) — that one corrects Qt's native :hover state at the MOMENT keyboard mode
           hands back to the mouse (a poll-driven, one-shot dispatch); THIS rule is what keeps
           a stale native :hover from ever being visible AT ALL while the keyboard is actively
           driving, including when the keyboard switches tabs with the mouse sitting
           COMPLETELY STILL the whole time — a case the poll never fires for at all, since it
           only reacts to mouse MOVEMENT. Two earlier attempts at this exact rule (2026-09-10,
           see NOTES.md "Stats tab-bar hover-suppression port") were reverted because native
           :hover never recovered afterward once suppressed — that reclaim bug is what
           _resync_tab_bar_hover now fixes (confirmed via live [KBDNAV-TRACE] logging,
           2026-09-15: the poll/dispatch mechanism is proven correct and identical to
           Settings'), so this rule is safe to add now where it wasn't before. */
        QWidget#stats_panel[kbdnav="true"][kbdnav_style="traveling"] QTabBar::tab:hover:!selected {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
        }}
        /* Fill-highlight, tab-bar case — mirrors get_settings_stylesheet's identical rule
           (added 2026-09-08) using the SAME tab_hover_bg/opacity/text key mouse hover already
           uses, for the same "keyboard focus should look like mouse hover on a tab, not like a
           focused pattern_button" consistency call. Gated on `kbdnav_tab_focused`, NOT
           `kbdnav_fill_active` — see get_settings_stylesheet's own rule comment for why the
           broader property would double-paint a tab's fill alongside a focused button's.
           MainWindow._kbdnav_tab_bar_for("stats") is what makes this property ever go true for
           Stats' own tab bar (added 2026-09-09 — it was hardcoded to Settings' tab bar only
           and Stats' fill-highlight tab case silently never fired at all until this). */
        QWidget#stats_panel[kbdnav="true"][kbdnav_tab_focused="true"] QTabBar::tab:selected {{
            background: rgba({_hex_to_rgb(tab_hover_bg)}, {tab_hover_opacity});
            color: {tab_hover_text};
        }}
        /* Fill-highlight mouse-hover takeaway, tab-bar case — mirrors get_settings_
           stylesheet's identical rule; see this file's own traveling-style suppression
           rule above for why this is safe to add now (2026-09-15) where it wasn't in the
           2026-09-10 reverted attempt (_resync_tab_bar_hover's reclaim fix). Same
           kbdnav_tab_focused scoping as the :selected fill rule immediately above —
           suppresses ONLY while the tab bar itself is the genuinely focused widget. */
        QWidget#stats_panel[kbdnav="true"][kbdnav_tab_focused="true"] QTabBar::tab:hover:!selected {{
            background: {t['bg_deep']};
            color: rgba({text_rgb}, 0.9);
        }}
        QSpinBox {{
            background-color: {t['bg_dropdown']};
            color: {t['text']};
            selection-background-color: {t['accent']};
            selection-color: {button_text_for_accent(t)};
            border: 1px solid {t['accent']};
            border-radius: 4px;
            padding: 1px 2px;
            max-height: 18px;
            font-size: 12px;
        }}
        /* `margin-top: 10px` removed 2026-09-08 (day_start_spin is the only QSpinBox in the
           app). Dated to this rule's original 2026-04-25 commit, from when the spinbox sat
           inline with its "Day starts at" label in one row — no comment ever explained it as
           deliberate vertical-centering, and it happened to match settings_header's own
           margin-top coincidentally. Once the label moved to its own header line above the
           spinbox (matching every other setting on this tab), the two margins stacked and
           doubled the visual gap between the header and the control — reported live. */
        QSpinBox::up-button, QSpinBox::down-button {{
            width: 16px;
            border: none;
            background-color: {t['accent_dark']};
        }}
        QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
            background-color: {t['accent']};
        }}
        QLabel#stats_key_label {{
            color: {t['accent_light']};
            font-size: 12px;
        }}
        QLabel#stats_session_label {{
            color: {t['accent_light']};
            font-size: 13px;
        }}
        QLabel#stats_session_label_dim {{
            color: rgba({_hex_to_rgb(t['text'])}, 0.80);
            font-size: 13px;
        }}
        QLabel#tag_display_chip {{
            color: {t['accent_light']};
            font-size: 12px;
            padding: 2px 0px;
        }}
        QLabel#file_notice_text {{
            color: {notice['text']};
            font-size: 12px;
        }}
        QLabel#file_notice_link {{
            color: {notice['link']};
            font-size: 12px;
        }}
        QPushButton#file_notice_btn {{
            color: {notice['button_texts'][0]};
            background-color: {notice['button_fills'][0]};
            border: none;
            border-radius: 4px;
            font-size: 12px;
            padding: 0px;
        }}
        QPushButton#file_notice_btn:hover {{
            color: {notice['button_texts'][1]};
            background-color: {notice['button_fills'][1]};
        }}
        QPushButton#file_notice_btn:pressed {{
            color: {notice['button_texts'][2]};
            background-color: {notice['button_fills'][2]};
        }}
        QLabel#stats_book_title_finished {{
            color: {finished_color};
        }}
        QLabel#stats_book_time_label_dim {{
            color: rgba({_hex_to_rgb(t['text'])}, 0.70);
        }}
        /* Driven by ScrollHoverTracker's dynamic property, not Qt's :hover
           pseudo-state — :hover only updates on mouse MOVEMENT, so it goes
           stale when the list scrolls under a stationary cursor. See
           ui/hover_tracker.py. */
        QWidget#stats_book_day_row[hovered="true"],
        QWidget#stats_book_day_row_alt[hovered="true"] {{
            background-color: rgba({_hex_to_rgb(t['accent'])}, 0.12);
        }}
        QLabel#stats_value_label {{
            color: {t['text']};
            font-weight: bold;
            font-size: 13px;
        }}
        QLabel#stats_placeholder_label {{
            color: {t['accent_dark']};
            font-style: italic;
        }}
        QPushButton#stats_nav_btn:disabled {{
            color: rgba({_hex_to_rgb(t['accent_dark'])}, .90);
        }}
        QPushButton#stats_reset_btn {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            padding: 4px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#stats_reset_btn:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#stats_reset_btn:pressed {{
            background: {t['accent_dark']};
            color: {button_text_for_accent(t)};
        }}       
        QScrollBar:vertical {{
            width: 8px;
            background: {t['bg_deep']};
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical,
        QScrollBar::sub-page:vertical {{
            background: none;
        }}
        QScrollBar:vertical[inert="true"] {{
            background: transparent;
        }}
        QScrollBar::handle:vertical[inert="true"] {{
            background: transparent;
        }}
        QWidget#tag_manager_row {{
            border-radius: 4px;
        }}
        QWidget#tag_manager_row:hover {{
            background-color: rgba({_hex_to_rgb(t['accent'])}, 0.15);
        }}
        QWidget#tag_manager_row QLabel#tag_chip_label {{
            color: {t['text']};
            font-size: 13px;
        }}
        QPushButton#stats_nav_btn {{
            background: transparent;
            color: {t['accent_light']};
            border: none;
            font-size: 18px;
            font-weight: bold;
            padding: 0px;
        }}
        QPushButton#stats_nav_btn:hover {{
            color: {t['text']};
        }}
        QWidget#tag_chip {{
            background-color: rgba({_hex_to_rgb(t['accent'])}, 0.12);
            border: 1px solid rgba({_hex_to_rgb(t['accent'])}, 0.40);
            border-radius: 0px;
        }}
        /* Keyboard-cursor state (2026-09-19, tag chip grid navigation) — a tag chip never
           holds real Qt focus (see _TagChip.set_keyboard_selected's own docstring), and the
           traveling marker only ever traces real focus, so neither the marker NOR a
           :focus-gated fill can reach this widget regardless of the configured keyboard-nav
           style — same structural gap the Themes swatch grid has its own synthetic-hover
           highlight for. This plain dynamic property is that highlight for tag chips: a
           visibly stronger fill/border than the resting state, applied under BOTH marker
           styles (there is no style-specific branch here, unlike the balance/EQ sliders'
           kbd_fill_active — a chip's affordance was never the marker to begin with, so
           there is nothing for a style toggle to switch away from). */
        QWidget#tag_chip[keyboard_selected="true"] {{
            background-color: rgba({_hex_to_rgb(t['accent'])}, 0.30);
            border: 1px solid {t['accent']};
        }}
        QWidget#tag_chip QLabel#tag_chip_label {{
            color: {t['accent_light']};
            font-size: 14px;
            background: transparent;
            border: none;
        }}
        QWidget#tag_chip QPushButton#tag_chip_remove_btn {{
            background: transparent;
            color: rgba({_hex_to_rgb(t['accent_light'])}, 0.60);
            border: none;
            font-size: 11px;
            font-weight: bold;
            padding: 0px;
        }}
        QWidget#tag_chip QPushButton#tag_chip_remove_btn:hover {{
            color: {t['text']};
        }}
        QLineEdit#tag_add_field {{
            background-color: rgba({_hex_to_rgb(t['bg_dropdown'])}, 0.6);
            color: {t['text']};
            selection-background-color: {t['accent']};
            font-size: 13px;
            border: 1px solid {t['accent_dark']};
            border-radius: 6px;
            padding: 4px 8px;
        }}
        QLineEdit#tag_add_field:focus {{
            border: 1px solid {t['accent']};
        }}
        QLabel#tag_cap_message {{
            color: #E8735A;
            font-size: 13px;
            padding: 2px 2px 0px 2px;
        }}
        QPushButton#tag_add_btn {{
            background-color: {t['accent']};
            color: {button_text_for_accent(t)};
            border: none;
            border-radius: 6px;
            font-size: 18px;
            font-weight: bold;
            padding: 0px;
        }}
        QPushButton#tag_add_btn:hover {{
            background-color: {t['accent_light']};
        }}
        QPushButton#tag_add_btn:pressed {{
            background-color: {t['accent_dark']};
        }}
        QPushButton#tag_manager_nav_btn {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            padding: 4px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#tag_manager_nav_btn:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#tag_manager_nav_btn:pressed {{
            background: {t['accent_dark']};
            color: {button_text_for_accent(t)};
        }}
        /* Keyboard-cursor state (2026-09-19, tag chip grid navigation) — this button never
           holds real Qt focus (see BookDetailPanel._tag_manager_kbd_selected's own comment
           for why), so its "the keyboard cursor is here" indicator is a plain dynamic
           property instead of :focus, reusing the same fill this button's own :hover
           already uses for visual consistency. */
        QPushButton#tag_manager_nav_btn[keyboard_selected="true"] {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        /* Book Detail's EQ tab (2026-10-02) — mirrors Settings > Audio's own slider rule
           (#balance_slider, #eq_slider_*) verbatim but under book_eq_* object names, since
           this tab's sliders are separate widget instances editing a different config row
           (per-book override vs. global). #eq_freq_label is deliberately SHARED with the
           global tab's freq labels (same text, same role) — not duplicated here. */
        #book_eq_balance_slider, #book_eq_slider_100, #book_eq_slider_300, #book_eq_slider_1000,
        #book_eq_slider_3000, #book_eq_slider_8000 {{
            qproperty-bg_color: "{_audio_slider_bg_hex(t)}";
            qproperty-fill_color: "{t['slider_chapter_fill']}";
        }}
        QLabel#book_eq_state_label {{
            color: {t['accent_light']};
            font-size: 13px;
            font-weight: bold;
            padding-bottom: 4px;
        }}
    """


def get_tags_stylesheet(theme_name="default"):
    """Stylesheet for the standalone TagManagerWidget panel."""
    t = _resolve_theme(theme_name)
    accent_style = _get_gradient_style(t, "accent", t['accent'])
    # The name's own property, which _TagRow sets: a rule through the row's [hovered="true"]
    # doesn't show until the name is polished itself (2026-07-31 to 2027-01-02).
    name_lit = (f'QLabel#tag_list_name[lit="true"] {{ color: {t["tag_list_text_hover"]}; }}'
                if "tag_list_text_hover" in t else "")

    return f"""
        QWidget#tags_panel {{
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border-right: 1px solid {t['accent']};
            border-radius: 0px;
        }}
        QWidget#tag_manager_list,
        QWidget#tag_manager_panel,
        QWidget#tag_list_container {{
            background: transparent;
        }}
        QScrollArea,
        QScrollArea QWidget#qt_scrollarea_viewport {{
            background: transparent;
            border: none;
        }}
        QLabel {{
            color: {t['text']};
        }}
        QLabel#settings_header {{
            font-weight: bold;
            font-size: 14px;
            margin-top: 10px;
            color: {t['accent_light']};
        }}
        QLabel#tag_list_count {{
            font-size: 12px;
            margin-top: 10px;
            color: {t['text']};
        }}
        QLabel#tag_list_count[at_cap="true"] {{
            color: {t['accent_light']};
            font-weight: bold;
        }}
        /* See the stats_book_day_row note above — same tracker, same reason.
           The resting background was previously a :!hover rule; it is the base
           rule now, since [hovered="true"] overrides it by specificity. */
        QWidget#tag_list_row {{
            border-radius: 6px;
            background-color: rgba({_hex_to_rgb(t['bg_deep'])}, 0.6);
        }}
        QWidget#tag_list_row[hovered="true"] {{
            background-color: rgba({_hex_to_rgb(t['accent_dark'])}, 0.6);
        }}
        QLabel#tag_list_name {{
            color: {t.get('tag_list_text', t['text'])};
            font-size: 14px;
            padding-left: 0px;
        }}
        {name_lit}
        QLabel#book_count_label {{
            font-size: 14px;
            font-weight: bold;
            color: {t['accent']};
        }}
        QLabel#tag_count_badge {{
            background-color: rgba({_hex_to_rgb(t['accent_dark'])}, 0.5);
            color: {t['accent_light']};
            border-radius: 4px;
            font-size: 11px;
            padding: 1px 4px;
        }}
        QLabel#tag_dot_neutral {{
            color: {t['accent_light']};
            padding-top: 0px;
        }}
        QLabel#tag_dot_colored {{
            padding-top: 0px;
        }}
        /* List-row dots only — NOT the picker swatches (20x20) or the tag
           panel's header row and are correctly positioned.

           Why it needed re-nudging: the dot is a 20px label centred in the row.
           At the old 31px row height the leftover was an odd 11px so the dot
           rode a pixel high; at 32px it splits 6/6 evenly and dropped to true
           centre. Reinstates the knob 5654f57 zeroed when it replaced a blanket
           -2px with the 14x20 label sizing.

           NOTE the value is NOT a pixel count. Negative padding grows the
           label's contentsRect UPWARD while the label itself stays put (measured:
           pad=-8 gives contentsRect y=-8 h=28, label.y unchanged at 6), and the
           glyph is AlignCenter'd inside that rect — so it moves by HALF the
           padding, then rounds to whole pixels. Confirmed live: -1px and -2px
           are visually identical, -8px is plainly high. Do not read -2px as
           "2px up", and do not expect a 1px change here to do anything. */
        QWidget#tag_list_row QLabel#tag_dot_neutral,
        QWidget#tag_list_row QLabel#tag_dot_colored {{
            padding-top: -2px;
        }}
        QLineEdit#tag_name_field {{
            background: transparent;
            border: 1px solid transparent;
            font-size: 14px;
            border-radius: 0px;
            padding: 0px;
            padding-left: -2px;
            padding-bottom: -1px;
            margin: 0px;
            color: {t['text']};
            selection-background-color: {t['accent']};
        }}
        QPushButton#tag_icon_btn {{
            background: transparent;
            color: {t['accent']};
            border: none;
            padding: 0px;
            padding-bottom: -2px;
        }}
        QLabel#tag_confirm_delete {{
            font-size: 12px;
            color: {t['accent_light']};
            background-color: rgba({_hex_to_rgb(t['bg_main'])}, {t['panel_opacity_hover']});
            border: 2px solid {t['accent']};
            padding: 0px 0px;
        }}
        QPushButton {{
            background: {accent_style};
            color: {button_text_for_accent(t)};
            border-radius: 4px;
            padding: 6px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {t['accent_light']};
        }}
        QPushButton:pressed {{
            background-color: {t['accent_dark']};
        }}
        QPushButton#stats_nav_btn {{
            background: transparent;
            color: {t['accent_light']};
            border: none;
            font-size: 18px;
            font-weight: bold;
            padding: 0px;
        }}
        QPushButton#stats_nav_btn:hover {{
            color: {t['text']};
        }}
        QPushButton#stats_nav_btn:disabled {{
            color: rgba({_hex_to_rgb(t['accent_dark'])}, .90);
        }}
        QPushButton#stats_reset_btn {{
            background: transparent;
            color: {t['text']};
            border: 1px solid {t['accent_dark']};
            padding: 4px;
            border-radius: 4px;
            font-weight: bold;
        }}
        QPushButton#stats_reset_btn:hover {{
            background: {t['accent']};
            color: {button_text_for_accent(t)};
        }}
        QPushButton#stats_reset_btn:pressed {{
            background: {t['accent_dark']};
            color: {button_text_for_accent(t)};
        }}
        QLabel#stats_key_label {{
            color: {t['accent_light']};
            font-size: 12px;
        }}
        QLabel#stats_value_label {{
            color: {t['text']};
            font-weight: bold;
            font-size: 13px;
        }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QScrollArea QWidget#qt_scrollarea_viewport {{
            background: transparent;
        }}
        QScrollBar:vertical {{
            width: 8px;
            background: transparent;
            border: none;
            margin: 0px;
        }}
        QScrollBar::handle:vertical {{
            background: {t['accent']};
            min-height: 20px;
            border-radius: 4px;
        }}
        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        QScrollBar::add-page:vertical,
        QScrollBar::sub-page:vertical {{
            background: none;
        }}
    """


def get_sidebar_stylesheet(theme_name="default"):
    t = _resolve_theme(theme_name)
    sidebar_style = _get_gradient_style(t, "sidebar", t['bg_sidebar'], t['sidebar_opacity'])
    sidebar_hover_style = _get_gradient_style(t, "sidebar", t['bg_sidebar'], t['panel_opacity_hover'])
    sidebar_text_rgb = _hex_to_rgb(t.get('sidebar_text', t['text']))
    sidebar_text_hover_rgb = _hex_to_rgb(t.get('sidebar_text_hover', '#FFFFFF'))

    return f"""
        QWidget#sidebar {{
            background: {sidebar_style};
            border-right: 1px solid {t['slider_overall_bg']};
            border-radius: 0px;
        }}
        QWidget#sidebar:hover {{
            background: {sidebar_hover_style};
        }}
        #sidebar QLabel {{
            font-size: 12px;
            color: rgb({sidebar_text_rgb});
            background: transparent;
            border: none;
            text-align: left;
            font-weight: bold;
            padding: 0;
        }}
        #sidebar QPushButton {{
            font-size: 13px;
            color: rgb({sidebar_text_rgb});
            background: transparent;
            border: none;
            margin-left: 0px;
            text-align: left;
            font-weight: bold;
            padding: 0;
        }}
        #sidebar QLabel:hover, #sidebar QPushButton:hover {{
            color: rgb({sidebar_text_hover_rgb});
        }}
        QLabel#sidebar_title {{
            font-weight: bold;
            margin-bottom: 10px;
        }}
    """


def get_cover_panel_stylesheet(theme_name="default"):
    t = _resolve_theme(theme_name)
    accent            = t.get('accent', '#5A8A9F')
    accent_dark       = t.get('accent_dark', '#3A6A7F')
    text              = t.get('text', '#FFFFFF')
    cover_preview_bg  = t.get('cover_preview_bg', 'transparent')

    return f"""
        QLabel#CoverPreview {{
            background-color: {cover_preview_bg};
        }}
        QFrame#CoverThumbnail {{
            background: transparent;
        }}
        QFrame#CoverThumbnailActive {{
            background: transparent;
        }}
        QPushButton#FitModeButton {{
            background-color: transparent;
            color: {text};
            border: 1px solid {accent_dark};
            border-radius: 3px;
            padding: 4px 8px 6px 8px;
            font-size: 12px;
        }}
        QPushButton#FitModeButton:checked {{
            background-color: {accent};
            color: {text};
            border: 1px solid {accent};
        }}
        QPushButton#FitModeButton:hover:!checked {{
            background-color: {accent_dark};
        }}
        QPushButton#CoverAddButton {{
            background-color: #2A2A2A;
            color: {accent};
            border: 1px solid {accent_dark};
            border-radius: 0px;
            font-size: 18px;
            font-weight: bold;
        }}
        QPushButton#CoverAddButton:hover, QPushButton#CoverAddButton[kbdSelected="true"] {{
            background-color: {accent_dark};
            color: {text};
        }}
    """
