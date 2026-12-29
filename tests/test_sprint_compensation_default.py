"""Listening Sprint's backward-seek compensation is On unless Off was chosen (2026-12-29)."""
from fabulor.config import Config


def test_on_when_never_set():
    assert Config().get_sprint_backward_seek_compensation() is True


def test_a_saved_off_is_kept():
    Config().set_sprint_backward_seek_compensation(False)
    assert Config().get_sprint_backward_seek_compensation() is False
