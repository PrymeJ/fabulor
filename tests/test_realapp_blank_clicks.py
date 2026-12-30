"""A press that misses a visible text or icon is a press on blank space, in the REAL MainWindow
(offscreen, real mpv).

Pryme, 2026-12-30: with the sidebar open, a click beside the chapter name or between the two times
didn't close it. Those widgets are wider than what they show, and returned from a missed press
without ignoring it, which Qt takes as handled. A press all over the window, in every state of the
player, looks for any other spot like that. Two more were found: the title bar for a right click,
and the space of the cover in an empty library.

Each group runs in its own process (tests/realapp_blank_clicks_driver.py), two at a time. Skipped
without libmpv.
"""
import concurrent.futures
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

from realapp_blank_clicks_driver import GROUPS, STATES, THINGS

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_blank_clicks_driver.py")
STALL_S = 75

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


def _run(group, root):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, DRIVER, str(root), group], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return {"error": (proc.stdout + proc.stderr)[-4000:]}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    roots = {g: tmp_path_factory.mktemp(g.replace(" ", "_")) for g in GROUPS}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return dict(zip(GROUPS, pool.map(lambda g: _run(g, roots[g]), GROUPS)))


TEXT_H = 21         # the most rows the text takes of its 24 px label


@pytest.mark.parametrize("state", STATES)
def test_no_blank_spot_of_the_player_swallows_a_press(results, state):
    r = results[state]
    assert "error" not in r, r["error"]
    assert r["presses"] > 5000
    assert r["swallowed"]["Left"] == {}
    # A right press on the visible text or icon does nothing, as before.
    allowed = {"current_chapter_label", "chap_duration_label", "total_time_label",
               "muted_icon_label"}
    if state == "one chapter":
        allowed = {"total_time_label"}                      # the chapter row is invisible
    right = r["swallowed"]["Right"]
    assert set(right) <= allowed, right.keys()
    for name, points in right.items():
        x, y, w, h = r["rects"][name]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        assert max(ys) - min(ys) <= TEXT_H, (name, "only the text's own rows")
        if name == "muted_icon_label":
            assert max(xs) - min(xs) <= 14
        if name == "current_chapter_label" and state != "scrolling name":
            assert min(xs) > x + 20 and max(xs) < x + w - 20, "a short name, centred"
        if name.endswith(("time_label", "duration_label")):
            assert max(xs) > x + w - 5, "right-aligned"
    if state == "muted":
        assert "muted_icon_label" in right


@pytest.mark.parametrize("group", [*THINGS, "closes empty"])
def test_a_press_on_blank_space_closes_whatever_is_open(results, group):
    r = results[group]
    assert "error" not in r, r["error"]
    assert r["opened"] and all(r["opened"].values()), r["opened"]
    assert [case for case, ok in r["closed"].items() if not ok] == []
    assert not r.get("playback touched")
    assert not r.get("sidebar without books"), "nothing open: a right click opens nothing there"


def test_the_visible_text_icon_and_volume_bar_do_what_they_did(results):
    r = results["keeps"]
    assert "error" not in r, r["error"]
    assert r["time"] == [True, True] and r["chapter time"], "the time toggles, the sidebar closes"
    assert r["name"] == [True, False], "the chapter list opens instead of the sidebar"
    assert r["indicator"] == 1
    assert r["muted page"] == 2 and r["icon"], "a click on the icon unmutes"
    level, sidebar_closed = r["volume"]
    assert abs(level - 80) <= 2 and sidebar_closed
    assert r["above the bar"] == [level, True], "beside the bar: blank, the volume stays"


def test_the_times_show_a_hand_exactly_where_a_click_toggles_them(results):
    """Pryme: the chapter's time showed a hand over its whole box, with dead spots in it."""
    r = results["times"]
    assert "error" not in r, r["error"]
    for key in ("chap_duration_label", "total_time_label"):
        o = r[key]
        assert 0 < o["hands"] < o["points"], (key, o)
        assert o["differ"] == [], (key, "[remaining, x, y, hand, toggled]")
        # The click drops the "-" the pointer was on; the time coming back brings the hand back.
        assert o["still"][0].startswith("-") and not o["still"][2].startswith("-"), o
        assert [o["still"][1], o["still"][3], o["still"][4]] == [True, False, True], (key, o)
    assert r["ghosted"] == [True, False, True]
