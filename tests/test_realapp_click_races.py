"""Clicks that land while a panel is sliding, in the REAL MainWindow (offscreen, real mpv).

Two races Pryme hit live and nobody could reproduce on demand until 2026-12-28:
1. a right click while a panel slides IN opened the sidebar over it (_is_closing was True in
   both directions);
2. a second click while Book Detail slides out over Stats or Tags closed that panel too, and
   _resume_blur_after_book_detail then blurred it again, leaving the bare main window blurred.

Every group of cases runs in its own process (tests/realapp_click_races_driver.py), a few at a
time; the clicks are timed by the slides' own clock, so running in parallel can't move them.
Skipped when libmpv isn't installed.
"""
import concurrent.futures
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

from realapp_click_races_driver import (CLICKS, CLOSING_AT, DETAIL_AT_MS, OPENING_AT, PANELS,
                                        EARLY_AT_MS, TAB_AT_MS, UNDER_AT_MS)

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_click_races_driver.py")
GROUPS = ("opening", "closing0", "closing1", "closing2", "closing3", "detail_stats_a", "detail_stats_b",
          "detail_tags_a", "detail_tags_b", "over_closing", "speed", "settings_tab", "tripwire",
          *(f"early_{way}{n}" for way in ("opening", "closing") for n in range(4)))
STALL_S = 170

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
    proc = subprocess.run([sys.executable, DRIVER, group, str(root)], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return {"error": (proc.stdout + proc.stderr)[-4000:]}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    roots = {g: tmp_path_factory.mktemp(g) for g in GROUPS}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(5, max(1, (os.cpu_count() or 2) - 2))) as pool:
        return dict(zip(GROUPS, pool.map(lambda g: _run(g, roots[g]), GROUPS)))


def _case(results, group, name):
    r = results[group]
    assert "error" not in r, r.get("error")
    case = r[name]
    assert case.get("hit", True), "the slide was over before the click"
    return case


@pytest.mark.parametrize("share", OPENING_AT)
@pytest.mark.parametrize("key", PANELS)
def test_a_right_click_while_a_panel_slides_in_does_nothing(results, key, share):
    r = _case(results, "opening", f"{key}-{share}")
    assert r["open"] == [key]
    assert not r["sidebar_started"] and not r["sidebar"], "the sidebar opened over the panel"


@pytest.mark.parametrize("share", CLOSING_AT)
@pytest.mark.parametrize("kind", CLICKS)
@pytest.mark.parametrize("key", PANELS)
def test_a_second_click_while_a_panel_slides_out_leaves_no_blur(results, key, kind, share):
    r = _case(results, f"closing{PANELS.index(key) % 4}", f"{key}-{kind}-{share}")
    assert r["open"] == []
    assert not r["overlay"] and r["radius"] == 0, r
    assert "BLUR-WITHOUT-PANEL" not in r["tripwires"], "only the safety net cleared it"
    # July 2026: a right click while a panel is closing opens the sidebar, it isn't swallowed.
    assert r["sidebar"] is (kind == "right")


@pytest.mark.parametrize("ms", EARLY_AT_MS)
@pytest.mark.parametrize("kind", CLICKS)
@pytest.mark.parametrize("key", PANELS)
def test_a_click_at_the_very_start_of_a_slide_in(results, key, kind, ms):
    r = _case(results, f"early_opening{PANELS.index(key) % 4}", f"{key}-{kind}-{ms}")
    assert not r["sidebar_started"] and not r["sidebar"], "the sidebar opened over the panel"
    assert r["open"] == [key] and not r["stuck"], r
    assert r["tripwires"] == ""


@pytest.mark.parametrize("ms", EARLY_AT_MS)
@pytest.mark.parametrize("kind", CLICKS)
@pytest.mark.parametrize("key", PANELS)
def test_a_click_at_the_very_start_of_a_slide_out(results, key, kind, ms):
    r = _case(results, f"early_closing{PANELS.index(key) % 4}", f"{key}-{kind}-{ms}")
    assert r["open"] == [] and not r["overlay"] and r["radius"] == 0, r
    assert r["sidebar"] is (kind == "right")      # over no panel: July's fix, as for later clicks
    assert r["tripwires"] == ""


@pytest.mark.parametrize("ms", DETAIL_AT_MS)
@pytest.mark.parametrize("kind", ("play", *CLICKS))
@pytest.mark.parametrize("under", ("stats", "tags"))
def test_a_second_click_while_book_detail_slides_out_leaves_no_blur(results, under, kind, ms):
    half = "b" if kind in ("right", "space") else "a"
    r = _case(results, f"detail_{under}_{half}", f"{under}-{kind}-{ms}")
    assert not r["stuck"], r
    assert "BLUR-WITHOUT-PANEL" not in r["tripwires"], "only the safety net cleared it"
    assert "book_detail" not in r["open"] and not r["sidebar"]
    if kind in ("play", "cover"):
        assert r["open"] == []                    # play/pause and the cover close everything
    if r["open"]:
        assert r["open"] == [under] and r["overlay"] and r["radius"] > 0


@pytest.mark.parametrize("under", ("stats", "tags"))
def test_closing_book_detail_alone_still_brings_the_blur_back(results, under):
    r = _case(results, f"detail_{under}_b", f"{under}-control")
    assert r["open"] == [under] and r["overlay"] and r["radius"] > 0


@pytest.mark.parametrize("under", ("stats", "tags"))
def test_book_detail_over_a_panel_still_sliding_in_returns_to_it(results, under):
    r = _case(results, f"detail_{under}_b", f"{under}-over_opening")
    assert r["underlay"] == under
    assert r["open"] == [under] and r["overlay"] and r["radius"] > 0


@pytest.mark.parametrize("ms", UNDER_AT_MS)
@pytest.mark.parametrize("under", ("stats", "tags", "library"))
def test_book_detail_over_a_panel_sliding_out_leaves_no_blur(results, under, ms):
    r = _case(results, "over_closing", f"{under}-{ms}")
    assert r["underlay"] is None
    during = r["while_open"]
    assert during["open"] == ["book_detail"] and not during["overlay"] and during["radius"] == 0
    assert r["open"] == [] and not r["overlay"] and r["radius"] == 0
    assert r["tripwires"] == "", "only the safety net cleared it"


@pytest.mark.parametrize("key", PANELS)
def test_the_speed_button_opens_speed_from_any_panel(results, key):
    r = _case(results, "speed", key)
    assert r["open"] == ["speed"] and not r["wedged"]
    assert r.get("closed_first", True)
    assert r["library_after"] == ["library"], "no other panel opens after the Speed button"


def test_the_speed_button_over_a_panel_with_no_close_flow_blocks_nothing(results):
    r = _case(results, "speed", "no_closer")
    assert r["open"] == ["stats"] and not r["wedged"]
    assert r["library_after"] == ["library"]


@pytest.mark.parametrize("ms", TAB_AT_MS)
@pytest.mark.parametrize("start", (0, 1))
def test_a_settings_tab_clicked_while_settings_slides_out_leaves_no_blur(results, start, ms):
    r = _case(results, "settings_tab", f"{start}-{ms}")
    assert r["tab"] == 2
    assert r["open"] == [] and not r["overlay"] and r["radius"] == 0
    assert r["tripwires"] == "", "only the safety net cleared it"
    assert r["reopened"]["open"] == ["settings"] and r["reopened"]["overlay"]


def test_a_settings_tab_clicked_while_settings_is_open_still_sets_the_blur(results):
    assert not _case(results, "settings_tab", "open_on_themes")["overlay"]
    assert _case(results, "settings_tab", "open_to_third")["overlay"]
    assert not _case(results, "settings_tab", "open_back_to_themes")["overlay"]


def test_a_blur_with_no_panel_is_recorded_and_cleared(results):
    r = _case(results, "tripwire", "armed_while_closing")
    assert r["open"] == [] and not r["overlay"] and r["radius"] == 0
    assert r["tripwires"].count("[BLUR-WITHOUT-PANEL]") == 1


def test_the_tripwire_leaves_an_open_panels_blur_alone(results):
    r = _case(results, "tripwire", "panel_open")
    assert r["open"] == ["stats"] and r["overlay"] and r["radius"] > 0
    assert r["tripwires"] == ""


@pytest.mark.parametrize("key", ("stats", "sprint"))
def test_the_speed_button_while_a_panel_slides_in_is_dropped(results, key):
    r = _case(results, "tripwire", f"speed_button_{key}")
    assert r["open"] == [key] and not r["wedged"]
