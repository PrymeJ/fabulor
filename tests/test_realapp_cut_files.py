"""A book whose file ends before its saved place, in the REAL MainWindow with real mpv: a copy that
failed partway, or a file whose length reads as too short (2026-12-31). It opened at 0:00, and the
next save wrote that over the place. Each scenario is a process of its own on made-up MP3s."""
import ctypes.util
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

STOPPED = "Can't read this file."
PASSED = "There was a file that couldn't be read."

# After opening and after each step: the position, and "stopped" (paused, the banner), "plays",
# "rests" (paused, no banner), "ended" (100%, Restart), "gone" (another book, this one's stored place).
# The position "saved" is the one stored at the step before.
CASES = {
    # Healthy: nothing is held, whatever the place, and a finished book stays at its end.
    "cut_none_single_launch_play_other_back": [
        (80, "rests"), (80, "plays"), (85, "gone"), ("saved", "rests")],
    "cut_none_long_launch_late_play": [(6000, "rests"), (6000, "plays")],
    "cut_none_single_launch_done_atend_other_back": [
        (99.8, "ended"), (99.8, "gone"), (99.8, "ended")],
    "cut_edge_single_launch_other": [(98, "rests"), (98, "gone")],
    # Cut, before the scan accepts it.
    "cut_half_single_launch_play_other_back": [
        (80, "stopped"), (80, "stopped"), (80, "gone"), (80, "stopped")],
    "cut_half_single_pick_play_close": [(80, "stopped"), (80, "stopped"), (80, "closed")],
    "cut_near_single_launch_play_close": [(80, "stopped"), (80, "stopped"), (80, "closed")],
    "cut_half_long_launch_late_play_close": [
        (6000, "stopped"), (6000, "stopped"), (6000, "closed")],
    "cut_half_single_launch_late_play_play": [
        (80, "stopped"), (80, "stopped"), (80, "stopped")],
    "cut_half_single_launch_sleep_right_bar90": [
        (80, "stopped"), (80, "stopped"), (80, "stopped"), (80, "stopped")],
    "cut_half_single_launch_play_mend_play": [
        (80, "stopped"), (80, "stopped"), (80, "rests"), (80, "plays")],
    # Back into the part that is there: it plays on, and that place is saved.
    "cut_half_single_launch_play_bar30_other": [
        (80, "stopped"), (80, "stopped"), (30, "plays"), (31, "gone")],
    # The scan has accepted the shorter length.
    "cut_half_single_launch_wait_reopen_play_other_back_mend": [
        (80, "stopped"), (80, "stopped"), (80, "stopped"), (80, "stopped"), (80, "gone"),
        (80, "stopped"), (80, "rests")],
    "cut_old_single_pick_done_play_mend_play": [
        (80, "stopped"), (80, "stopped"), (80, "rests"), (80, "plays")],
    # A healthy file that reads as too short; and finished, at its end.
    "cut_vbr_single_launch_play_other_back": [
        (80, "stopped"), (80, "stopped"), (80, "gone"), (80, "stopped")],
    "cut_vbr_single_launch_done_atend_other": [(46.9, "ended"), (46.9, "gone")],
    # Multi-file: the place was safe, but Play did nothing, or went on or finished the book.
    "cut_half_second_launch_play_play_next": [
        (110, "rests"), (110, "stopped"), (110, "stopped"), (120, "plays")],
    "cut_half_second_launch_play_mend_play": [
        (110, "rests"), (110, "stopped"), (110, "rests"), (110, "plays")],
    "cut_half_last_launch_play_play_play": [
        (170, "rests"), (170, "stopped"), (170, "stopped"), (170, "stopped")],
    "cut_half_last_launch_wait_reopen_play_mend": [
        (170, "rests"), (170, "stopped"), (170, "stopped"), (170, "stopped"), (170, "rests")],
    "cut_half_first_launch_play": [(170, "rests"), (170, "plays")],
    # Safe before as well.
    "cut_zeros_single_launch_play_other": [(None, "stopped"), (None, "stopped"), (80, "gone")],
    "cut_xing_single_launch_play_other": [(80, "rests"), (80, "stopped"), (80, "gone")],
}


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    tmp_path_factory.getbasetemp()           # made once, not by four threads at the same time
    pool = ThreadPoolExecutor(4)
    asked = [i.callspec.params["scenario"] for i in request.session.items
             if i.parent is request.node and "scenario" in getattr(
                 getattr(i, "callspec", None), "params", {})]
    futures = {n: pool.submit(_run, n, tmp_path_factory, 110) for n in dict.fromkeys(asked)}
    yield lambda name: futures[name].result()
    pool.shutdown()


@pytest.mark.parametrize("scenario", [
    pytest.param(n, marks=pytest.mark.skipif(
        ("xing" in n or "edge" in n) and not shutil.which("ffmpeg"), reason="needs ffmpeg"))
    for n in CASES])
def test_the_saved_place_survives(runs, scenario):
    log = [(step, s) for step, s in runs(scenario)["log"]
           if step != "close" or CASES[scenario][-1][1] == "closed"]
    assert len(log) == len(CASES[scenario])
    finished = ["finished"] if "_done_" in scenario else []
    for (step, s), (pos, state) in zip(log, CASES[scenario]):
        where = f"{step}: {s}"
        if pos == "saved":
            pos = saved
        saved = s["stored"]["db"]
        if state in ("gone", "closed"):
            for value in s["stored"].values():
                assert -0.2 <= value - pos <= 3, where
            continue
        assert s["loaded"] and s["events"] == finished, where
        if pos is not None:
            assert -0.7 <= s["pos"] - pos <= (7 if state == "plays" else 0.2), where
            assert abs(s["bar"] - s["pos"]) < max(1.0, pos / 500), where
        assert s["eof"] is (state == "ended"), where
        assert s["paused"] is (state != "plays") and s["counting"] is (state == "plays"), where
        assert s["wants"] is (state == "plays"), where
        assert (s["banner"] == STOPPED) is (state == "stopped"), where
        if state in ("rests", "ended"):
            assert s["banner"] is None, where
