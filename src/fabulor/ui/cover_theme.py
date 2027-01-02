"""
Derives a full theme dict from a QPixmap's dominant color.

Strategy:
  1. Downsample the image to a small thumbnail for speed.
  2. Score pixels by saturation + brightness to find a dominant accent hue.
  3. Also find a secondary hue (most prominent color that differs enough in hue).
  4. Build a dark bg palette from the dominant hue, sprinkle the secondary hue
     on a few accent-adjacent elements to break monotony.
  5. Add small per-session jitter so the same cover doesn't always map to the
     exact same palette.
"""

import math
import random
import colorsys
from PySide6.QtGui import QPixmap, QImage

from ..themes import _mix, contrast_ratio


def _qpixmap_to_rgb_pixels(pixmap: QPixmap, size: int = 64) -> list[tuple[int, int, int]]:
    small = pixmap.scaled(size, size)
    img = small.toImage().convertToFormat(QImage.Format.Format_RGB32)
    pixels = []
    for y in range(img.height()):
        for x in range(img.width()):
            rgb = img.pixel(x, y)
            r = (rgb >> 16) & 0xFF
            g = (rgb >> 8) & 0xFF
            b = rgb & 0xFF
            pixels.append((r, g, b))
    return pixels


def _score_pixel(r: int, g: int, b: int) -> float:
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    if v < 0.15 or (v > 0.97 and s < 0.15):
        return 0.0
    brightness_score = 1.0 - abs(v - 0.55) / 0.55
    return s * 0.7 + brightness_score * 0.3


def _bucket_key(r: int, g: int, b: int) -> tuple[int, int, int]:
    return (r >> 5, g >> 5, b >> 5)


def _find_top_colors(pixels: list[tuple[int, int, int]], count: int = 2) -> list[tuple[int, int, int]]:
    """Return up to `count` dominant accent-worthy colors, differing by at least 30° hue."""
    buckets: dict = {}
    for r, g, b in pixels:
        key = _bucket_key(r, g, b)
        score = _score_pixel(r, g, b)
        if score > 0:
            if key not in buckets:
                buckets[key] = {"score": 0.0, "pixels": []}
            buckets[key]["score"] += score
            buckets[key]["pixels"].append((r, g, b))

    if not buckets:
        return [(120, 80, 160)]

    ranked = sorted(buckets.items(), key=lambda kv: kv[1]["score"], reverse=True)

    results: list[tuple[int, int, int]] = []
    result_hues: list[float] = []

    for _, data in ranked:
        ps = data["pixels"]
        r = sum(p[0] for p in ps) // len(ps)
        g = sum(p[1] for p in ps) // len(ps)
        b = sum(p[2] for p in ps) // len(ps)
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)

        # Only accept if sufficiently different in hue from already-accepted colors
        too_close = any(min(abs(h - rh), 1.0 - abs(h - rh)) < 0.08 for rh in result_hues)
        if not too_close:
            results.append((r, g, b))
            result_hues.append(h)
        if len(results) >= count:
            break

    if not results:
        results.append((120, 80, 160))
    return results


def _hex(r: int, g: int, b: int) -> str:
    return f"#{max(0,min(255,r)):02X}{max(0,min(255,g)):02X}{max(0,min(255,b)):02X}"


def _shift_sv(r: int, g: int, b: int, new_s: float, new_v: float) -> tuple[int, int, int]:
    h, _, _ = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    nr, ng, nb = colorsys.hsv_to_rgb(h, new_s, new_v)
    return (int(nr * 255), int(ng * 255), int(nb * 255))


# What the hover colors Pryme picked for the named themes have in common (2027-01-02): readable on
# the lit row, clearly another color than the name's usual one, and not grey.
_LIT_NAME_CONTRAST = 3.3
_LIT_NAME_DIFFERENCE = 0.11     # distance in OKLab
_LIT_NAME_CHROMA = 0.07


def _to_oklab(rgb) -> tuple[float, float, float]:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in rgb))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _from_oklab(lightness: float, a: float, b: float) -> tuple[int, int, int] | None:
    """None when no screen color has these values."""
    l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    linear = (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
              -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
              -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)
    if not all(-0.0005 <= c <= 1.0005 for c in linear):
        return None
    return tuple(round(255 * min(1.0, 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055))
                 for c in (max(0.0, c) for c in linear))


def _lit_name_color(accent_light, accent_dark, bg_main, text) -> tuple[int, int, int] | None:
    """The color of a tag's name while its row is lit: accent_light, or the nearest color of its
    hue that meets the three numbers above. None when there is none (a grey cover): the name then
    keeps its color."""
    lit_row = tuple(round(c) for c in _mix(bg_main, accent_dark, 0.6))      # as in get_tags_stylesheet
    name = _to_oklab(text)

    def good(rgb):
        lab = _to_oklab(rgb)
        return (math.hypot(lab[1], lab[2]) >= _LIT_NAME_CHROMA and math.dist(lab, name) >= _LIT_NAME_DIFFERENCE
                and contrast_ratio(rgb, lit_row) >= _LIT_NAME_CONTRAST)

    if good(accent_light):
        return accent_light
    start, a, b = _to_oklab(accent_light)
    if math.hypot(a, b) < 0.04:
        return None
    for step in range(1, 40):
        for lightness in (start + step / 50, start - step / 50):
            if not 0.2 <= lightness <= 0.98:
                continue
            for strength in (1.0, 1.15, 1.3, 1.45, 1.6, 0.8):
                rgb = _from_oklab(lightness, a * strength, b * strength)
                if rgb is not None and good(rgb):
                    return rgb
    return None


def _jitter(val: float, amount: float) -> float:
    """Add a small random offset, clamped to [0, 1]."""
    return max(0.0, min(1.0, val + random.uniform(-amount, amount)))


def build_cover_theme(pixmap: QPixmap) -> dict:
    """
    Extract the dominant hue(s) from a QPixmap and return a complete theme dict.
    Small per-call jitter ensures the same cover produces slightly varied palettes.
    """
    if pixmap.isNull():
        return {}

    pixels = _qpixmap_to_rgb_pixels(pixmap)
    colors = _find_top_colors(pixels, count=2)
    dr, dg, db = colors[0]
    sr, sg, sb = colors[1] if len(colors) > 1 else colors[0]

    # Per-session jitter: subtle variation so same cover != identical theme every time
    j = lambda v, a=0.04: _jitter(v, a)

    # --- Dominant-hue palette ---
    bg_deep    = _shift_sv(dr, dg, db, j(0.55), j(0.10))
    bg_main    = _shift_sv(dr, dg, db, j(0.45), j(0.15))
    bg_sidebar = _shift_sv(dr, dg, db, j(0.50), j(0.12))
    bg_lib     = _shift_sv(dr, dg, db, j(0.45), j(0.11))
    lib_row1   = _shift_sv(dr, dg, db, j(0.50), j(0.18))
    lib_row2   = _shift_sv(dr, dg, db, j(0.50), j(0.13))
    lib_grid   = _shift_sv(dr, dg, db, j(0.45), j(0.09))
    bg_drop    = _shift_sv(dr, dg, db, j(0.35), j(0.22))

    accent       = _shift_sv(dr, dg, db, j(0.60), j(0.72))
    accent_light = _shift_sv(dr, dg, db, j(0.60), j(0.85))
    accent_dark  = _shift_sv(dr, dg, db, j(0.65), j(0.65))

    lib_hover    = _shift_sv(dr, dg, db, j(0.65), j(0.45))   # dominant hue, mid-dark for library hover
    chap_fill    = _shift_sv(dr, dg, db, j(0.60), j(0.55))   # dominant hue, slightly lighter for chapter bar
    chap_fill_lighter    = _shift_sv(dr, dg, db, j(0.80), j(0.75))   # dominant hue, slightly lighter for chapter bar


    text        = _shift_sv(dr, dg, db, j(0.20), j(0.90))
    text_dim    = _shift_sv(dr, dg, db, j(0.25), j(0.80))
    text_dimmer = _shift_sv(dr, dg, db, j(0.25), j(0.70))

    slider_bg   = _shift_sv(dr, dg, db, j(0.40), j(0.28))
    slider_bg_lighter   = _shift_sv(dr, dg, db, j(0.50), j(0.38))

    # --- Secondary-hue accents (sprinkled on a few elements) ---
    sec_accent       = _shift_sv(sr, sg, sb, j(0.70), j(0.80))
    sec_accent_light = _shift_sv(sr, sg, sb, j(0.50), j(0.92))
    sec_dark         = _shift_sv(sr, sg, sb, j(0.75), j(0.40))

    # Book Detail's History tab row backgrounds — same bg_main-relative formula
    # derived from the ~38 hand-tuned named themes (2026-10-03): row1 tracks
    # bg_main's own hue/sat with a slight value lift, row2 a further darken,
    # with a floor-flip (both lift instead) when bg_main is already near-black.
    # Anchored on bg_main's OWN (already-jittered) tuple, not a fresh dr/dg/db
    # shift, so these track whatever jitter bg_main got this call.
    bg_main_h, bg_main_s, bg_main_v = colorsys.rgb_to_hsv(
        bg_main[0] / 255, bg_main[1] / 255, bg_main[2] / 255
    )
    if bg_main_v <= 0.09:
        hist_row1_v = min(1.0, bg_main_v + 0.10 + (0.09 - bg_main_v) * 0.3)
        hist_row2_v = min(1.0, bg_main_v + 0.07 + (0.09 - bg_main_v) * 0.3)
    else:
        hist_row1_v = min(1.0, bg_main_v + 0.025)
        hist_row2_v = max(0.0, hist_row1_v - 0.03)
    hist_row1_rgb = colorsys.hsv_to_rgb(bg_main_h, bg_main_s, hist_row1_v)
    hist_row2_rgb = colorsys.hsv_to_rgb(bg_main_h, bg_main_s, hist_row2_v)
    session_history_row_one = tuple(round(c * 255) for c in hist_row1_rgb)
    session_history_row_two = tuple(round(c * 255) for c in hist_row2_rgb)

    lit_name = _lit_name_color(accent_light, accent_dark, bg_main, text)

    return {
        # Backgrounds
        "bg_deep":                  _hex(*bg_deep),
        "bg_main":                  _hex(*bg_main),
        "bg_sidebar":               _hex(*bg_sidebar),
        "bg_dropdown":              _hex(*bg_drop),
        "library_bg":               _hex(*bg_lib),
        "library_grid_bg":          _hex(*lib_grid),
        "library_row_one":          _hex(*lib_row1),
        "library_row_two":          _hex(*lib_row2),
        # Library items
        "library_item_hover_color": _hex(*lib_hover),
        "library_item_hover_alpha": 0.50,
        "library_title":            _hex(*text),
        "library_author":           _hex(*text_dim),
        "library_narrator":         _hex(*text_dimmer),
        "library_elapsed":          _hex(*text),
        "library_total":            _hex(*text),
        "library_percentage":       _hex(*text_dim),
        "library_slider_bg":        _hex(*slider_bg_lighter),
        "library_slider_fill":      _hex(*chap_fill_lighter),
        "library_input_bg":         _hex(*bg_drop),
        "library_input_text":       _hex(*text),
        # Core colors
        "text":                     _hex(*text),
        "accent":                   _hex(*accent),
        "accent_light":             _hex(*accent_light),
        "accent_dark":              _hex(*accent_dark),
        # Main sliders — secondary hue on chapter fill for contrast
        "slider_overall_bg":        _hex(*slider_bg),
        "slider_overall_fill":      _hex(*accent),
        "slider_chapter_bg":        _hex(*_shift_sv(dr, dg, db, j(0.50), j(0.22))),
        "slider_chapter_fill":      _hex(*chap_fill),
        "slider_vol_bg":            _hex(*slider_bg),
        "slider_vol_fill":          _hex(*accent),
        # Sidebar
        "sidebar_text":             _hex(*accent_light),
        "sidebar_text_hover":       _hex(*sec_accent_light),
        "sidebar_opacity":          0.85,
        "panel_opacity_hover":      0.92,
        # Panels / settings
        "tab_hover_bg":             _hex(*sec_accent),
        "tab_hover_opacity":        0.85,
        "tab_hover_text":           _hex(*bg_deep),
        "settings_theme_names_dimmed": _hex(*text_dim),
        # The name in a lit row of the tag list
        **({"tag_list_text_hover": _hex(*lit_name)} if lit_name else {}),
        # Book Detail History tab row backgrounds
        "session_history_row_one":  _hex(*session_history_row_one),
        "session_history_row_two":  _hex(*session_history_row_two),
        # Misc
        "dropdown_curr_chap":       _hex(*sec_dark),
        "dropdown_time_text":       _hex(*text_dimmer),
        "notch_color":              _hex(*sec_accent_light),
        "notch_opacity":            100,
    }
