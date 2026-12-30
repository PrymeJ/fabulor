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
DAMAGED = ["unreadable_zeros_single_wait", "unreadable_empty_single_wait",
           "unreadable_tail_single_play", "unreadable_zeros_last_play",
           "unreadable_empty_last_wait", "unreadable_zeros_playing_play",
           "unreadable_zeros_next_play"]
SKIPS = ["unreadable_zeros_playing_next", "unreadable_zeros_playing_chapters",
         "unreadable_zeros_playing_slider"]
OTHERS = ["unreadable_none_single_wait", "unreadable_zeros_playing_banner",
          "unreadable_zeros_playing_switch", "unreadable_zeros_playing_repair",
          "unreadable_zeros_next_repair", "loaded_zeros", "loaded_short", "loaded_shortmid"]


@pytest.fixture(scope="module")
def runs(request, tmp_path_factory):
    pool = ThreadPoolExecutor(4)
    futures = {}

    def result(name):
        # The first test starts them all, unless only some tests were asked for.
        whole = len(request.node.collect()) == sum(
            item.parent is request.node for item in request.session.items)
        for n in (DAMAGED + SKIPS + OTHERS if whole else [name]):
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
    assert r["after"]["banner"] == TEXT, "it stays until it is dismissed"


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
