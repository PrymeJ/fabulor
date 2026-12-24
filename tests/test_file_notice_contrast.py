"""The file-details notice's colours, measured in every theme and in cover-art themes
(review/Plan_261224_locked_field_notice.md, round 2): text at least 4.5:1, the buttons' fills
and the changed-field bar at least 3:1 (WCAG non-text), all against bg_main, the panel's
colour. Where the theme's usual colour already reaches it, that colour is kept."""
import pytest

from fabulor.themes import (THEMES, _resolve_theme, button_text_for_accent, contrast_ratio,
                            file_notice_colors, get_stats_stylesheet)


def _check(t):
    c = file_notice_colors(t)
    bg = t['bg_main']
    assert contrast_ratio(c['text'], bg) >= 4.5
    assert contrast_ratio(c['link'], bg) >= 4.5
    assert contrast_ratio(c['bar'], bg) >= 3.0
    for fill, text in zip(c['button_fills'], c['button_texts']):
        assert contrast_ratio(fill, bg) >= 3.0
        assert contrast_ratio(text, fill) >= 4.5
    # The usual colour wherever it measures well enough.
    if contrast_ratio(t['accent_light'], bg) >= 4.5:
        assert c['link'] == t['accent_light'].upper()
    if contrast_ratio(t['accent'], bg) >= 3.0:
        assert c['bar'] == t['accent'].upper()
        assert c['button_fills'][0] == t['accent'].upper()
        if contrast_ratio(button_text_for_accent(t), t['accent']) >= 4.5:
            assert c['button_texts'][0] == button_text_for_accent(t).upper()
    return c


@pytest.mark.parametrize("name", sorted(THEMES))
def test_every_theme_reads_well(name):
    c = _check(_resolve_theme(name))
    sheet = get_stats_stylesheet(name)
    assert c['link'] in sheet and c['button_texts'][0] in sheet and c['text'] in sheet


def test_cover_art_themes_read_well():
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication

    from fabulor.ui.cover_theme import build_cover_theme
    QApplication.instance() or QApplication([])
    checked = 0
    for hue in range(0, 360, 30):
        for sat, val in ((40, 60), (200, 90), (220, 230), (30, 240), (255, 160)):
            pm = QPixmap(64, 64)
            pm.fill(QColor.fromHsv(hue, sat, val))
            theme = build_cover_theme(pm)
            if not theme:
                continue
            _check(_resolve_theme(theme))
            checked += 1
    assert checked > 30
