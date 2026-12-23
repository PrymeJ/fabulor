"""The fade buttons' "Right-click to set as default" tooltip stops once a default was set
that way, and stays gone at later launches (Pryme, 2026-12-23)."""
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QApplication

from fabulor.config import Config
from fabulor.ui.sleep_timer import SleepTimerPanel


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def _panel(config):
    return SleepTimerPanel(MagicMock(), config, MagicMock())


def test_hint_shown_until_a_right_click_default_then_never_again(qapp):
    config = Config()
    panel = _panel(config)
    btns = list(panel._sleep_fade_btns.values())
    assert all(b.toolTip() == "Right-click to set as default" for b in btns)

    panel.set_sleep_fade(60, save=False)              # a plain click: still a hint
    assert all(b.toolTip() for b in btns)

    btns[2].rightClicked.emit()                       # right-click: set as default
    assert config.get_sleep_fade_duration() == 60
    assert all(b.toolTip() == "" for b in btns)

    relaunched = _panel(Config())                     # a later launch
    assert all(b.toolTip() == "" for b in relaunched._sleep_fade_btns.values())
