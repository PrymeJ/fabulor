"""A healthy multi-file book that opened at 0:00 and lost its place (Pryme, 2026-12-31), in the
REAL MainWindow, with real mpv. Each scenario runs tests/realapp_driver.py in its own process, on a
scratch library (see test_realapp_open_recovery.py)."""
import ctypes.util

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


def test_the_place_is_restored_when_both_threads_look_at_once(tmp_path_factory):
    r = _run("restore_crossed", tmp_path_factory)
    assert r["pos"] == pytest.approx(250, abs=0.5)
    assert r["stored"]["db"] == pytest.approx(250, abs=0.5)
    assert r["stored"]["config"] == pytest.approx(250, abs=0.5)
    assert r["clicked"]["db"] == pytest.approx(150, abs=2)


def test_a_restore_nobody_came_for_does_not_cost_the_saved_place(tmp_path_factory):
    r = _run("restore_owed", tmp_path_factory)
    assert r["pos"] < 1, "the scenario must leave the book at its start"
    assert r["stored"] == {"config": 250.0, "db": 250.0}
    assert r["clicked"]["db"] == pytest.approx(150, abs=2), "a click saves again"
