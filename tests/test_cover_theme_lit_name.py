"""The cover-based theme's own color for a tag's name in a lit row (tag_list_text_hover): readable
on that row, clearly different from the name's usual color, and left out when no color of the
cover's hue can be both."""
import math
import random

import pytest
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication

from fabulor.themes import contrast_ratio, get_tags_stylesheet
from fabulor.ui.cover_theme import _from_oklab, _to_oklab, build_cover_theme


def _theme(hue, saturation=0.75, value=0.7):
    _theme.app = QApplication.instance() or QApplication([])
    random.seed(1)      # build_cover_theme varies its colors a little
    cover = QPixmap(64, 64)
    cover.fill(QColor.fromHsvF(hue, saturation, value))
    return build_cover_theme(cover)


def _rgb(color):
    return QColor(color).getRgb()[:3]


@pytest.mark.parametrize("hue", [h / 12 for h in range(12) if h != 6])
def test_the_lit_name_is_readable_and_different(hue):
    t = _theme(hue)
    lit = _rgb(t["tag_list_text_hover"])
    row = [0.6 * a + 0.4 * b for a, b in zip(_rgb(t["accent_dark"]), _rgb(t["bg_main"]))]
    assert contrast_ratio(lit, row) >= 3.2
    assert math.dist(_to_oklab(lit), _to_oklab(_rgb(t["text"]))) >= 0.1
    got, asked = (QColor(*c).hslHueF() for c in (lit, _rgb(t["accent_light"])))
    assert min(abs(got - asked), 1 - abs(got - asked)) < 0.06, "it keeps the cover's hue"
    assert f'[lit="true"] {{ color: {t["tag_list_text_hover"]}; }}' in get_tags_stylesheet(t)


def test_a_cover_without_a_fitting_color_leaves_the_name_as_it_is(monkeypatch):
    from fabulor.ui import cover_theme
    monkeypatch.setattr(cover_theme, "_LIT_NAME_CONTRAST", 21)
    t = _theme(0.0)
    assert "tag_list_text_hover" not in t
    assert '[lit="true"]' not in get_tags_stylesheet(t)     # nor another theme's


def test_oklab_there_and_back():
    for rgb in ((255, 0, 0), (12, 200, 90), (255, 255, 255), (0, 0, 0), (30, 60, 220)):
        assert max(abs(a - b) for a, b in zip(_from_oklab(*_to_oklab(rgb)), rgb)) <= 1
