"""A book whose file ends before its saved place, in the REAL MainWindow with real mpv: a copy that
failed partway, or a file whose length reads as too short (2026-12-31). It opened at 0:00, and the
next save wrote that over the place. Each scenario is a process of its own on made-up MP3s."""
import ctypes.util
import os
import shutil
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

STOPPED = "Can't read this file."
PASSED = "There was a file that couldn't be read."

# After opening and after each step: the position, and "stopped" (paused, the banner), "passed" (paused, the
# banner in the past tense), "plays",
# "rests" (paused, no banner), "ended" (100%, Restart), "gone" (another book, this one's stored place),
# The position "saved" is the one stored at the step before.
CASES = {
    # Healthy: nothing is held, whatever the place, and a finished book stays at its end.
    "cut_none_single_launch_play_other_back": [
        (80, "rests"), (80, "plays"), (85, "gone"), ("saved", "rests")],
    "cut_none_long_launch_late_play": [(6000, "rests"), (6000, "plays")],
    # Undo while the jump's own reload is still opening the file.
    "cut_none_long_launch_soon90u0_play": [(6000, "rests"), (6000, "rests"), (6000, "plays")],
    "cut_none_long_launch_play_soon90u20": [(6000, "rests"), (6000, "plays"), (6005, "plays")],
    "cut_none_big2_launch_soon58u0_play": [(6500, "rests"), (6500, "rests"), (6500, "plays")],
    "cut_none_big2_launch_play_soon58u20": [(6500, "rests"), (6500, "plays"), (6505, "plays")],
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
    # The same reached by a click or Undo, where mpv 0.37 reports the place asked for as its own.
    "cut_half_far3_launch_play_bar92_hold_undo": [
        (50, "rests"), (50, "plays"), (550.7, "stopped"), (550.7, "stopped"), (55, "plays")],
    "cut_half_far3_launch_bar92_play_play_mend_play": [
        (50, "rests"), (550.7, "rests"), (550.7, "stopped"), (550.7, "stopped"),
        (550.7, "rests"), (550.7, "plays")],
    "cut_half_in3_launch_bar5_undo_play_hold": [
        (550, "rests"), (29.9, "rests"), (550, "rests"), (550, "stopped"), (550, "stopped")],
    "cut_half_in2_launch_bar5_undo_play_hold": [
        (350, "rests"), (29.9, "rests"), (350, "rests"), (350, "stopped"), (350, "stopped")],
    "cut_half_far2_launch_play_bar58_hold": [
        (50, "rests"), (50, "plays"), (347.2, "stopped"), (347.2, "stopped")],
    # Undo before the banner: it had started to count the end, and did so at the place gone back to.
    "cut_half_far2_launch_play_soon58u100": [(50, "rests"), (50, "plays"), (55, "plays")],
    "cut_half_far2_launch_play_soon58u500": [(50, "rests"), (50, "plays"), (55, "plays")],
    "cut_half_far2_launch_play_soon58u1100": [(50, "rests"), (50, "plays"), (55, "plays")],
    "cut_half_far3_launch_play_soon92u800": [(50, "rests"), (50, "plays"), (55, "plays")],
    "cut_half_in2_launch_bar40_play_soon58u800": [
        (350, "rests"), (239.4, "rests"), (239.4, "plays"), (244.5, "plays")],
    "cut_half_big2_launch_play_bar40_soon60u300": [
        (6500, "rests"), (6500, "plays"), (7183.6, "plays"), (7187, "plays")],
    "cut_half_big2_launch_play_soon58u800": [
        (6500, "rests"), (6500, "plays"), (6505, "plays")],
    # Over 40 MB a long seek loads the file again, and lands on any mpv.
    "cut_half_big3_launch_play_bar92_hold": [
        (12500, "rests"), (12500, "plays"), (16522.2, "stopped"), (16522.2, "stopped")],
    "cut_half_big2_launch_play_bar58_hold": [
        (6500, "rests"), (6500, "plays"), (10416.2, "stopped"), (10416.2, "stopped")],
    # Short skips from a cut end: still past it, so the book stays stopped, where the skip went. Then
    # back into the part that is there. Over 40 MB, and below.
    "cut_half_big3_launch_play_bar92_rew_arrow_fwd_bar70": [
        (12500, "rests"), (12500, "plays"), (16522.2, "stopped"), (16517.2, "stopped"),
        (16512.2, "stopped"), (16517.2, "stopped"), (12571.2, "plays")],
    "cut_half_big2_launch_bar58_rew_play_arrow_mend_play": [
        (6500, "rests"), (10416.2, "rests"), (10411.2, "rests"), (10411.2, "stopped"),
        (10406.2, "stopped"), (10406.2, "rests"), (10406.2, "plays")],   # from the place shown, not the one last stored
    "cut_half_far2_launch_play_bar58_rew_fwd_undo": [
        (50, "rests"), (50, "plays"), (347.2, "stopped"), (342.2, "stopped"),
        (347.2, "stopped"), (347.2, "stopped")],   # that offer is over: to where the skips began
    # Short skips from a held place: back into what is there, or not far enough.
    "cut_near_single_launch_rew_undo": [
        (80, "stopped"), (75, "passed"), (80, "stopped")],
    "cut_half_long_launch_rew_arrow_fwd_other_back": [
        (6000, "stopped"), (6000, "stopped"), (6000, "stopped"), (6000, "stopped"),
        (6000, "gone"), (6000, "stopped")],
    # Healthy, varying bitrate, no length header: mpv reads file 2 as much shorter than stored. A
    # seek past what it reads plays, and where the sound ends the book goes on to file 3.
    "cut_vbrhi_far2_launch_play_bar56_thru": [
        (50, "rests"), (50, "plays"), (296.6, "plays"), (330.1, "plays")],
    "cut_vbrhi_far2_launch_bar56_play_thru": [
        (50, "rests"), (296.6, "rests"), (296.6, "plays"), (330.1, "plays")],
    "cut_vbrfar_far2_launch_play_bar37_thru": [
        (50, "rests"), (50, "plays"), (295.8, "plays"), (599.5, "plays")],
    "cut_vbrfar_tail2_launch_play": [(328.7, "rests"), (599.5, "plays")],
    # The same, but mpv takes it for longer than its sound: it stops there (TODO.md).
    "cut_vbrlo_far2_launch_play_bar35_thru": [
        (50, "rests"), (50, "plays"), (286.2, "plays"), (304.2, "stopped")],
    # Undo after leaving a held place holds it again: the place, both stored ones, the banner.
    "cut_half_long_launch_bar30_undo_play_close": [
        (6000, "stopped"), (2155, "passed"), (6000, "stopped"), (6000, "stopped"),
        (6000, "closed")],
    "cut_half_long_launch_play_soon30u90_mend_play": [     # within the long seek's reload
        (6000, "stopped"), (6000, "stopped"), (6000, "stopped"), (6000, "rests"),
        (6000, "plays")],
    "cut_half_long_launch_play_soon30u900_bar20": [        # it plays, or is about to
        (6000, "stopped"), (6000, "stopped"), (6000, "stopped"), (1436.7, "plays")],
    # Further seeks while Undo is offered don't change where it goes, as in a healthy book.
    "cut_half_long_launch_bar30_rew_undo_close": [
        (6000, "stopped"), (2155, "passed"), (2150, "passed"), (6000, "stopped"),
        (6000, "closed")],
    "cut_half_long_launch_bar30_fwd_arrow_undo": [
        (6000, "stopped"), (2155, "passed"), (2160, "passed"), (2155, "passed"),
        (6000, "stopped")],
    "cut_half_long_launch_play_soon30ru600": [
        (6000, "stopped"), (6000, "stopped"), (6000, "stopped")],
    "cut_half_long_launch_bar30_bar10_undo": [
        (6000, "stopped"), (2155, "passed"), (359.2, "passed"), (6000, "stopped")],
    "cut_none_long_launch_bar30_rew_undo": [
        (6000, "rests"), (2155, "rests"), (2150, "rests"), (6000, "rests")],
    # A new offer replaces it; nor is it kept once the offer is gone, or in another book.
    "cut_half_long_launch_bar30_expire_bar10_undo": [
        (6000, "stopped"), (2155, "passed"), (2155, "passed"), (359.2, "passed"),
        (2155, "passed")],
    "cut_half_long_launch_bar30_expire_undo": [
        (6000, "stopped"), (2155, "passed"), (2155, "passed"), (2155, "passed")],
    "cut_half_long_launch_bar30_other_undo": [
        (6000, "stopped"), (2155, "passed"), (2155, "gone"), (2155, "gone")],
    # Undo back to a multi-file book's cut, before the click away has played: its banner again.
    "cut_half_in2_launch_play_soon5u90_bar30": [
        (350, "rests"), (350, "stopped"), (350, "stopped"), (179.6, "plays")],
    "cut_half_in2_launch_play_soon5u500_play": [
        (350, "rests"), (350, "stopped"), (350, "stopped"), (350, "stopped")],
    # Finished: Undo goes back to the end, without a seek or a second mark, and it stays there.
    "cut_none_long_launch_done_atend_bar30_undo_reopen": [
        (7183.6, "ended"), (2155, "rests"), (7183.6, "ended"), (7183.6, "ended")],
    "cut_none_long_launch_done_atend_soon30u90_reopen": [
        (7183.6, "ended"), (7183.6, "ended"), (7183.6, "ended")],
    "cut_none_far2_launch_done_atend_soon30u90_reopen": [      # another file being opened
        (598.6, "ended"), (598.6, "ended"), (598.6, "ended")],
    "cut_none_far2_launch_done_atend_bar30_play_bar60_undo": [
        (598.6, "ended"), (179.6, "rests"), (179.6, "plays"), (359, "plays"), (185, "plays")],
    "cut_none_far2_launch_done_atend_bar30_undo_bar10_play": [
        (598.6, "ended"), (179.6, "rests"), (598.6, "ended"), (59.9, "rests"), (59.9, "plays")],
    "cut_none_long_launch_done_atend_right_undo_other_back": [  # a right click plays
        (7183.6, "ended"), (6465, "plays"), (7183.6, "ended"), (7183.6, "gone"),
        (7183.6, "ended")],
    # Healthy, playing and paused, in one file and across files, with and without a reload.
    "cut_none_far2_launch_play_soon58u90_bar58": [
        (50, "rests"), (50, "plays"), (55, "plays"), (347.2, "plays")],
    "cut_none_long_launch_play_soon30u90": [(6000, "rests"), (6000, "plays"), (6005, "plays")],
    "cut_none_long_launch_bar30_undo": [(6000, "rests"), (2155, "rests"), (6000, "rests")],
    "cut_half_first_launch_play": [(170, "rests"), (170, "plays")],
    # Safe before as well.
    "cut_zeros_single_launch_play_other": [(None, "stopped"), (None, "stopped"), (80, "gone")],
    "cut_xing_single_launch_play_other": [(80, "rests"), (80, "stopped"), (80, "gone")],
}


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    tmp_path_factory.getbasetemp()           # made once, not by four threads at the same time
    pool = ThreadPoolExecutor(int(os.environ.get("CUT_THREADS", 4)))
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
            step_s = s["row_length"] / 1000
            assert abs(s["bar"] - s["pos"]) < max(1.0, pos / 500, step_s), where
        # A finished book stands at its end without mpv, which hangs in a file's last 2 s.
        if step.startswith("soon") and scenario.startswith("cut_none") and state != "ended":
            assert abs(s["mpv_at"] - s["pos"]) < 1, where     # the sound is where the bar is
        if s["chapters"]:
            assert s["chapter"] == [t for at, t in s["chapters"] if at <= s["pos"] + 0.5][-1], where
        assert s["eof"] is (state == "ended"), where
        assert s["paused"] is (state != "plays") and s["counting"] is (state == "plays"), where
        assert s["wants"] is (state == "plays"), where
        assert (s["banner"] == STOPPED) is (state == "stopped"), where
        if state == "passed":
            assert s["banner"] == PASSED, where
        elif state == "stopped" and pos is not None:
            if step in ("rew", "fwd", "arrow"):   # the config follows by 0.1%, the database later
                assert abs(s["stored"]["config"] - s["pos"]) < 1 + s["row_length"] / 1000, where
            else:
                for value in s["stored"].values():
                    assert abs(value - s["pos"]) < 1, where
        if state in ("rests", "ended"):
            assert s["banner"] is None, where


@pytest.mark.parametrize("scenario, clicked", [
    ("cut_none_far2_launch_play_soon58u90_bar58", 580),     # into another file
    ("cut_none_far2_launch_bar20_play_bar30", 300),         # in the same one
    ("cut_none_long_launch_bar30_undo", 300),               # one file, with a reload
    ("cut_none_long_launch_play_bar30", 300)])
def test_the_bar_never_goes_back_during_an_ordinary_seek(runs, scenario, clicked):
    """Only a seek past a cut lets the bar move before it lands."""
    step, s = [e for e in runs(scenario)["log"] if e[0].startswith("bar")][-1]
    assert s["bars"] and all(clicked - 3 <= v <= clicked + 12 for v in s["bars"]), s["bars"]
