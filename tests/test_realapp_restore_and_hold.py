"""Two reports of Pryme's (2026-12-31) in the REAL MainWindow, with real mpv: a healthy
multi-file book that opened at 0:00 and lost its place, and the bar blinking under the mouse at
a finished book's end. Each scenario runs tests/realapp_driver.py in its own process, on a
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


@pytest.mark.parametrize("kind", ["vt", "single"])
def test_a_bar_held_at_a_finished_end_stays_under_the_mouse(tmp_path_factory, kind):
    r = _run(f"end_press_{kind}", tmp_path_factory)
    assert set(r) >= ({"progress_slider", "chapter_progress_slider"} if kind == "vt"
                      else {"progress_slider"})
    for name in [n for n in r if n.endswith("slider")]:
        bar = r[name]
        assert bar["finished"] and bar["at_end"] == 1000, name
        assert len(bar["held"]) == 1 and bar["held"][0] == pytest.approx(400, abs=8), name
        assert bar["after"] == pytest.approx(400, abs=10) and not bar["finished_after"], name
