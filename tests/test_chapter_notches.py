"""Which chapter starts get a notch on the progress bar, read from the painted pixels."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from fabulor.ui.controls import ClickSlider

W, H = 300, 24


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _slider(ratios):
    s = ClickSlider(Qt.Horizontal)
    s.resize(W, H)
    s.bg_color = s.fill_color = QColor("black")
    s.notch_color = QColor("white")
    s.notch_opacity = 255
    s.set_markers(ratios, skip_animation=True)
    return s


def _drawn(s):
    """(x of the notches in the top half, x of those in the bottom half)"""
    im = s.grab().toImage()
    assert (im.width(), im.height()) == (W, H)
    return tuple([x for x in range(W) if im.pixelColor(x, y).lightness() > 200]
                 for y in (3, H - 4))


@pytest.mark.parametrize("starts, top, bottom", [
    ([0], [], []),
    ([0, 150], [], [150]),
    ([0, 100, 200], [200], [100]),
    ([0, 75, 150, 225], [150], [75, 225]),
], ids=["one", "two", "three", "four"])
def test_every_chapter_but_the_first_gets_a_notch(app, starts, top, bottom):
    assert _drawn(_slider([(x + .5) / W for x in starts])) == (top, bottom)


@pytest.mark.parametrize("x, drawn", [(0, False), (2, False), (3, True),
                                      (296, True), (297, False), (299, False), (300, False)])
def test_a_start_within_3_px_of_either_end_gets_none(app, x, drawn):
    s = _slider([0.0, (x + .5) / W])
    assert _drawn(s) == ([], [x] if drawn else [])


def test_a_notch_left_out_at_the_start_does_not_flip_the_others(app):
    s = _slider([0.0, 1.5 / W, 100.5 / W, 200.5 / W, 299.5 / W])
    assert _drawn(s) == ([100], [200])


@pytest.mark.parametrize("from_left, first", [(True, 75), (False, 225)])
def test_the_reveal_runs_over_the_drawn_notches_only(app, from_left, first):
    s = _slider([0.0, 1.5 / W, 75.5 / W, 150.5 / W, 225.5 / W, 299.5 / W])
    assert s.revealedCount == 3
    s._reveal_from_left = from_left
    seen = []
    for count in (0, 1, 2, 3):
        s.revealedCount = count
        seen.append(sorted(sum(_drawn(s), [])))
    assert seen[0] == [] and seen[1] == [first]
    assert seen[2] == sorted([first, 150]) and seen[3] == [75, 150, 225]


def test_the_animated_reveal_ends_with_all_of_them(app):
    s = _slider([])
    s.set_markers([0.0, 100.5 / W, 200.5 / W])
    assert s._reveal_anim.endValue() == 2.0
    s._reveal_anim.setCurrentTime(s._reveal_anim.duration())
    assert _drawn(s) == ([200], [100])


def test_a_right_click_still_reaches_a_chapter_without_a_notch(app):
    from PySide6.QtTest import QTest
    from PySide6.QtCore import QPoint
    last = 299.5 / W
    s = _slider([0.0, 0.5, last])
    got = []
    s.rightClicked.connect(got.append)
    QTest.mouseClick(s, Qt.RightButton, Qt.NoModifier, QPoint(290, 10))
    assert got == [last]
