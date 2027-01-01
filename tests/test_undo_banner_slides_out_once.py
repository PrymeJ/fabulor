"""The Undo banner slides out once, however often `u` is pressed on the way.

Pryme, 2027-01-01: after an Undo, tapping `u` brought the banner in from the right again with
every tap. It counts as shown until it is out, so each tap started the slide from the beginning.

The window's own banner methods and a real animation, on a bare widget. The animation's clock is
set by hand, so nothing here depends on timing.
"""
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from fabulor.app import MainWindow

IN_VIEW, OUT = 300 - 32, 300


class _Player:
    speed, eof_reached = 1.0, False

    def __init__(self):
        self.anchor, self.undone = None, []

    def save_seek_position(self, old, new, duration, threshold=0.0):
        self.anchor = old if self.anchor is None else self.anchor
        return True

    def undo_seek(self):
        if self.anchor is not None:
            self.undone.append(self.anchor)
        self.anchor = None
        return False

    def forget_left_place(self):
        pass


class _Window(QWidget):
    _trigger_undo = MainWindow._trigger_undo
    _perform_undo = MainWindow._perform_undo
    _undo_shortcut = MainWindow._undo_shortcut
    _hide_undo_banner = MainWindow._hide_undo_banner
    _on_undo_anim_finished = MainWindow._on_undo_anim_finished
    _on_undo_slide_in_done = MainWindow._on_undo_slide_in_done

    def __init__(self):
        super().__init__()
        self.resize(300, 564)
        self.player = _Player()
        self.config = SimpleNamespace(get_undo_duration=lambda: 5)
        self.undo_overlay = QPushButton("Undo", self)
        self.undo_overlay.hide()
        self.undo_anim = QPropertyAnimation(self.undo_overlay, b"pos")
        self.undo_anim.setDuration(400)
        self.undo_anim.setEasingCurve(QEasingCurve.OutCubic)
        self.undo_anim.finished.connect(self._on_undo_anim_finished)
        self._undo_timer = QTimer(self)
        self._undo_timer.setSingleShot(True)
        self._undo_timer.timeout.connect(self._hide_undo_banner)
        self._undo_sliding_in = None

    def _drop_failed_seek(self):
        pass

    _forget_smart_rewind_if_silent = _drop_failed_seek

    def slide(self, ms):
        self.undo_anim.setCurrentTime(ms)
        return self.undo_overlay.x()


@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    w = _Window()
    w.show()
    yield w
    w.undo_anim.stop()
    w._undo_timer.stop()
    w.close()
    app.processEvents()


def jump(w, old=100.0):
    w._trigger_undo(old, old + 1000)
    return w.slide(400)


def test_repeated_u_does_not_bring_the_banner_back(window):
    assert jump(window) == IN_VIEW
    window._undo_shortcut()
    xs = []
    for ms in (50, 100, 150, 200, 300):
        xs.append(window.slide(ms))
        window._undo_shortcut()
        assert window.undo_overlay.x() == xs[-1]
    assert xs == sorted(xs) and xs[0] > IN_VIEW
    assert window.slide(400) == OUT
    assert not window.undo_overlay.isVisible()
    assert window.player.undone == [100.0]


def test_a_jump_while_it_slides_out_brings_it_back(window):
    jump(window)
    window._undo_shortcut()
    window.slide(100)
    assert jump(window, old=700.0) == IN_VIEW
    window._undo_shortcut()
    assert window.slide(400) == OUT
    assert not window.undo_overlay.isVisible()
    assert window.player.undone == [100.0, 700.0]


def test_u_while_it_slides_out_by_itself_still_undoes(window):
    jump(window)
    window._undo_timer.timeout.emit()
    x = window.slide(100)
    window._undo_shortcut()
    assert window.player.undone == [100.0]
    assert window.undo_overlay.x() == x


def test_u_while_it_slides_in_sends_it_out(window):
    window._trigger_undo(100.0, 1100.0)
    window.slide(100)
    window._undo_shortcut()
    assert window.slide(400) == OUT
    assert not window.undo_overlay.isVisible()
    assert window.player.undone == [100.0]
