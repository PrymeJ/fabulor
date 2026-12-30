"""Playback that stops at a damaged file, and the loaded book while its files are damaged, in the
REAL MainWindow with real mpv (Pryme, 2026-12-30: "Verify that in the real window, not only in a
simulation"). Each scenario is a process of its own (tests/realapp_driver.py) on made-up MP3s
in a temp library. They wait more than they work, so four run at a time."""
import ctypes.util
from concurrent.futures import ThreadPoolExecutor

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

TEXT = "Can't read this file."
PASSED = "There was a file that couldn't be read."
DAMAGED = ["unreadable_zeros_single_wait", "unreadable_empty_single_wait",
           "unreadable_tail_single_play", "unreadable_zeros_last_play",
           "unreadable_empty_last_wait", "unreadable_zeros_playing_play",
           "unreadable_zeros_next_play"]
SKIPS = ["unreadable_zeros_playing_next", "unreadable_zeros_playing_chapters",
         "unreadable_zeros_playing_slider"]
OTHERS = ["unreadable_none_single_wait", "unreadable_zeros_playing_banner",
          "unreadable_zeros_playing_switch", "unreadable_zeros_playing_repair",
          "unreadable_zeros_next_repair", "loaded_zeros", "loaded_short", "loaded_shortmid"]

# skip_<files that don't open>_<start>_<play|pause>_<steps>, four files of 100 s. What each step
# must come to: the file (1-based), the position it stands at or has played on from, and
# "plays", "rests" (paused, no banner new or old) or "stopped" (the banner, no file open).
WALKS = {
    # Healthy books: every kind of seek across the file boundaries, and Undo.
    "skip_none_192_play_fwd_back_next_undo_prev_bar250_undo_list4_bar50": [
        (2, 192, "rests"), (2, 192, "plays"), (3, 198, "plays"), (2, 196, "plays"),
        (3, 200, "plays"), (2, 193, "plays"), (2, 100, "plays"), (3, 250, "plays"),
        (2, 195, "plays"), (4, 300, "plays"), (1, 50, "plays")],
    "skip_none_192_pause_fwd_back_next_undo_prev_prev_bar250_undo_list4_bar50": [
        (2, 192, "rests"), (2, 197, "rests"), (2, 192, "rests"), (3, 200, "rests"),
        (2, 192, "rests"), (2, 100, "rests"), (1, 0, "rests"), (3, 250, "rests"),
        (2, 192, "rests"), (4, 300, "rests"), (1, 50, "rests")],
    # Healthy, and each file that opens is preceded by a late sample of the one before, as in
    # Pryme's log (2026-12-31): near a file's start it passes for the seek's landing.
    "skip_late_200.4_play_next_prev_list2_undo": [
        (3, 200, "rests"), (3, 200, "plays"), (4, 300, "plays"), (4, 300, "plays"),
        (2, 100, "plays"), (3, 202, "plays")],      # Undo: to where the jumps began
    "skip_late_200.4_pause_next_prev_list1_undo": [
        (3, 200, "rests"), (4, 300, "rests"), (3, 200, "rests"), (1, 0, "rests"),
        (3, 200, "rests")],
    # The second file: played into, skipped, Undo, Play.
    "skip_2_97_play_stop_next_undo_play": [
        (1, 97, "rests"), (1, 97, "plays"), (2, 100, "stopped"), (3, 200, "plays"),
        (2, 201, "stopped"), (3, 201, "plays")],
    "skip_2_50_pause_next_bar150_play": [
        (1, 50, "rests"), (2, 50, "stopped"), (2, 50, "stopped"), (1, 50, "plays")],
    # The first file, with the saved position in it and elsewhere.
    "skip_1_30_play_bar50_prev_next_undo": [
        (1, 30, "stopped"), (1, 30, "stopped"), (1, 30, "stopped"), (1, 30, "stopped"),
        (2, 100, "plays"), (1, 101, "stopped")],
    "skip_1_30_pause_list3_bar50_list1_next": [
        (1, 30, "stopped"), (3, 200, "rests"), (1, 200, "stopped"), (1, 200, "stopped"),
        (2, 100, "rests")],
    "skip_1_150_play_next_undo": [
        (2, 150, "rests"), (2, 150, "plays"), (3, 200, "plays"), (2, 151, "plays")],
    # The last file.
    "skip_4_290_play_next_bar350_play_prev_list4_undo": [
        (3, 290, "rests"), (3, 290, "plays"), (4, 291, "stopped"), (4, 291, "stopped"),
        (3, 291, "plays"), (3, 200, "plays"), (4, 201, "stopped"), (3, 292, "plays")],
    "skip_4_397_pause_play_list2": [
        (4, 397, "stopped"), (4, 397, "stopped"), (2, 100, "plays")],
    # Two in a row.
    "skip_23_97_play_stop_next_next_undo": [
        (1, 97, "rests"), (1, 97, "plays"), (2, 100, "stopped"), (3, 100, "stopped"),
        (4, 300, "plays"), (2, 301, "stopped")],
    "skip_23_97_play_nn_prev_bar250_list4": [
        (1, 97, "rests"), (1, 97, "plays"), (3, 98, "stopped"), (2, 98, "stopped"),
        (3, 98, "stopped"), (4, 300, "plays")],
    "skip_23_350_pause_prev_prev_prev_prev": [
        (4, 350, "rests"), (4, 300, "rests"), (3, 300, "stopped"), (2, 300, "stopped"),
        (1, 0, "rests")],
}

# The bad file is repaired: while stopped at it, then Play (the file opens again; 97 s into a file
# of 99.8 s, the restore lands so near the start of the next file that a seek target is left over);
# while stopped, and the book is read again; the same while the next file plays.
REPAIRS = {"skip_2_97_play_stop_mend_play": [TEXT, None],
           "skip_2_50_play_next_mend_list2": [TEXT, None],
           "skip_2_97_play_stop_fix_play": [None, None],
           "skip_2_225_play_bar150_fix_play": [None, None],     # clicked into from the file after
           "skip_2_97_play_stop_next_fix": [PASSED, None]}


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    pool = ThreadPoolExecutor(4)
    futures = {}

    def result(name):
        # The first test starts them all, unless only some tests were asked for.
        asked = [item for item in request.session.items if item.parent is request.node]
        whole = len(request.node.collect()) == len(asked)
        chosen = [item.callspec.params["scenario"] for item in asked
                  if "scenario" in getattr(getattr(item, "callspec", None), "params", {})]
        for n in (DAMAGED + SKIPS + OTHERS + list(WALKS) + list(REPAIRS) if whole else [name] + chosen):
            if n not in futures:
                futures[n] = pool.submit(_run, n, tmp_path_factory)
        return futures[name].result()

    yield result
    pool.shutdown()


@pytest.mark.parametrize("scenario", DAMAGED)
def test_stopping_at_a_damaged_file_never_finishes_the_book(runs, scenario):
    r = runs(scenario)
    assert r["events"] == [] and r["events_after"] == []
    s = r["stopped"]
    assert s["banner"] == TEXT and s["close"] and r["fits"]
    assert s["icon_play"] and s["paused"] and not s["counting"]
    assert 0 < s["stored"]["config"] < r["length"] - 0.01
    assert s["stored"]["config"] == pytest.approx(s["stored"]["db"])


def test_a_healthy_file_still_finishes_the_book(runs):
    r = runs("unreadable_none_single_wait")
    assert r["events"] == ["finished"] and r["stopped"]["banner"] == "Marked as finished."


@pytest.mark.parametrize("scenario", [n for n in DAMAGED if n.endswith("_play")])
def test_play_without_skipping_shows_the_banner_again(runs, scenario):
    r = runs(scenario)
    assert r["dismissed"] is None
    assert r["after"]["banner"] == TEXT and r["after"]["close"]
    assert not r["after"]["counting"]
    assert r["after"]["stored"]["config"] == pytest.approx(r["stopped"]["stored"]["config"], abs=1)


@pytest.mark.parametrize("scenario", SKIPS)
def test_playback_carries_on_after_a_skip_past_the_bad_file(runs, scenario):
    r = runs(scenario)
    assert r["stopped"]["file"] == 1 and r["after"]["file"] == 2
    assert not r["after"]["paused"] and r["advanced"] > 0.5
    assert r["after"]["counting"] and not r["after"]["icon_play"]
    assert r["after"]["banner"] == PASSED, "it stays until it is dismissed"


def test_the_banner_stays_until_dismissed_and_comes_back_after_another(runs):
    r = runs("unreadable_zeros_playing_banner")
    assert r["after 9 s"] == TEXT and r["after a stray dismissal"] == TEXT
    assert r["taken over"] == ["Another message", False]
    assert r["came back"] == [TEXT, True]
    assert r["after the x"] is None and r["after"]["banner"] is None


def test_the_banner_goes_with_the_book(runs):
    assert runs("unreadable_zeros_playing_switch")["after"]["banner"] is None


@pytest.mark.parametrize("scenario", ["unreadable_zeros_playing_repair",
                                      "unreadable_zeros_next_repair"])
def test_a_repaired_file_plays_again(runs, scenario):
    r = runs(scenario)
    assert r["after"]["file"] == 1 and not r["after"]["paused"] and r["advanced"] > 0.5


def test_the_loaded_book_keeps_its_place_while_a_file_is_unreadable(runs):
    r = runs("loaded_zeros")
    for when in ("before", "damaged", "repaired"):
        assert r[when]["pos"] == 90.0 and r[when]["stored"] == {"config": 90.0, "db": 90.0}
        assert r[when]["length"] == pytest.approx(r["before"]["length"], abs=0.01)
        assert r[when]["events"] == [] and r[when]["loaded"]


@pytest.mark.parametrize("scenario, pos", [("loaded_short", 50.0), ("loaded_shortmid", 110.0)])
def test_the_loaded_books_place_survives_a_copy_that_failed_partway(runs, scenario, pos):
    r = runs(scenario)
    assert r["damaged"]["length"] < r["before"]["length"] - 25, "the shorter length was accepted"
    if scenario == "loaded_short":
        assert r["damaged"]["stored"] == {"config": 50.0, "db": 50.0}
    for value in (r["repaired"]["pos"], r["repaired"]["stored"]["config"],
                  r["repaired"]["stored"]["db"], r["closed"]["config"]):
        assert value == pytest.approx(pos, abs=0.1)
    assert r["damaged"]["events"] == [] and r["repaired"]["events"] == []


@pytest.mark.parametrize("scenario", WALKS)
def test_skipping_around_files_that_do_not_open(runs, scenario):
    r = runs(scenario)
    assert r["events"] == []
    steps = r["log"]
    assert len(steps) == len(WALKS[scenario])
    seen = False
    for (step, s), (file, pos, state) in zip(steps, WALKS[scenario]):
        where = f"{step}: {s}"
        assert s["file"] == file and not s["seeking"] and s["target"] is None, where
        # Playing: a step takes 1.5 s, and each one before it added as much.
        assert -0.9 <= s["pos"] - pos <= (6.5 if state != "rests" else 0.6), where
        assert s["bar"] == pytest.approx(s["pos"], abs=1.0), where
        assert s["stored"]["config"] == pytest.approx(s["pos"], abs=1.0), where
        assert s["open"] is (state != "stopped"), where
        assert s["paused"] is (state != "plays") and s["counting"] is (state == "plays"), where
        if state == "plays" and "advanced" in s:
            assert s["advanced"] > 0.4, where
        seen = seen or state == "stopped"
        assert s["banner"] == (TEXT if state == "stopped" else PASSED if seen else None), where
        if seen and "fits" in s:
            assert s["fits"] and s["close"], where
        if state == "stopped":
            assert s["chapter"] == f"{int((s['pos'] + 0.5) // 99.8) + 1:02}", where
    at_open = WALKS[scenario][0][2] == "stopped"         # up before the slides were counted
    assert r["slides"] == int(seen and not at_open), "one slide-in: the text changes in place"


@pytest.mark.parametrize("scenario", REPAIRS)
def test_the_banner_goes_by_itself_once_the_file_is_fixed(runs, scenario):
    r = runs(scenario)
    (_, before), (step, last) = r["log"][-2:]
    assert [before["banner"], last["banner"]] == REPAIRS[scenario], r["log"][-2:]
    assert last["file"] == (3 if step == "fix" or "_225_" in scenario else 2)
    assert not last["paused"] and last["advanced"] > 0.4 and last["counting"]
    assert r["events"] == []
