"""Failed opens and spec 5.1 in the REAL MainWindow, offscreen, with real mpv (ao=null).

Asked for by Pryme's review (2026-12-22): the MagicMock stand-ins in test_open_recovery.py
hid two bugs (a failed launch load wrote 0 over the saved position; a playing reload came
back paused while its listening session counted). Each scenario runs tests/realapp_driver.py
in its own process with HOME and every XDG folder pointed at a temp directory, so a real
window, its timers, threads and mpv never leak into other tests, and the user's library and
settings are never touched. Skipped when libmpv isn't installed.

A run that stalls dumps every thread's stack (faulthandler) and fails the test. (Until the venv
moved to the system Python on 2026-12-22, a stall with two threads inside LibraryDB._get_conn was
the old conda venv's SQLite 3.51.0 deadlock and was retried; nothing is retried now.)
"""
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_driver.py")

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

_results = {}


def _run(scenario, tmp_path_factory):
    if scenario in _results:
        return _results[scenario]
    root = tmp_path_factory.mktemp(scenario)
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen", REALAPP_STALL_S="75")
    proc = subprocess.run([sys.executable, DRIVER, scenario, str(root)], env=env,
                          capture_output=True, text=True, timeout=150)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            _results[scenario] = json.loads(line[len("RESULT "):])
            return _results[scenario]
    pytest.fail(f"{scenario}: no result\n{(proc.stdout + proc.stderr)[-4000:]}")


@pytest.mark.parametrize("kind", ["leftover", "first_file_missing", "unreachable"])
def test_a_failed_launch_load_keeps_the_saved_position(tmp_path_factory, kind):
    """Saved 150 became 0 in config and the DB (Pryme, 2026-12-22): the startup restore
    never seeded _last_saved_pos, so the guard held 0.0 and wrote it."""
    r = _run(f"launch_fail_{kind}", tmp_path_factory)
    assert r["unloaded"]
    assert r["stored"] == {"config": 150.0, "db": 150.0}
    assert r["missing"] is (kind != "unreachable"), "an unreachable drive is never flagged"


def test_a_failed_long_mp3_seek_comes_back_playing_and_counts_listening(tmp_path_factory):
    """load_book(start_paused=False) never clears mpv's pause, which _mp3_stop_and_load set:
    the book came back paused while the session counted the paused time as listening."""
    r = _run("mp3_long_seek", tmp_path_factory)
    assert r["played"] and r["recovered"]
    assert r["paused"] is False
    assert r["segment_running"] is True


def test_a_failed_long_mp3_seek_never_costs_the_position(tmp_path_factory):
    r = _run("mp3_long_seek", tmp_path_factory)
    # Either side of the failed seek (and, once it is finished, where it went plus playback),
    # never 0 because of the failure.
    for where in ("config", "db"):
        assert 0 < r["stored"][where] <= r["target"] + 15


def test_play_during_the_failed_open_check_flips_how_it_comes_back(tmp_path_factory):
    """Resume used to take the shared token and cancel the pending check, leaving the guard
    on with no retry and nothing playing."""
    r = _run("play_during_check", tmp_path_factory)
    assert r["pressed_during_check"] == [True], "pressed while the check was still running"
    assert r["recovered"]
    assert r["paused"] is True and r["segment_running"] is False


def test_restart_of_a_book_reduced_to_one_file_is_not_flagged(tmp_path_factory):
    """Stale book_files rows made check_openable(files=True) say missing, so Restart
    flagged and unloaded a playable book."""
    r = _run("restart_stale_rows", tmp_path_factory)
    assert r["loaded"] and r["missing"] is False


def test_a_renamed_multi_file_book_carries_on_past_the_boundary(tmp_path_factory):
    """Deterministic: a tick runs inside the gap before part 2 loads, with the end-of-file
    pause on (Pryme, 2026-12-22: the guard held 90.0, the book reloaded at its end, and it
    could come back paused). Two 45 s parts: the boundary is at 45."""
    r = _run("multifile_boundary", tmp_path_factory)
    assert r["played"] and r["recovered"]
    assert r["trusted"] is False and r["player_pos_in_gap"] > 80, "the tick ran in the gap"
    assert 43 <= r["guard_pos"] <= 46, "the guard holds the boundary, not the end"
    assert 45 < r["time_pos"] < 55, "carried on from the boundary"
    assert r["paused"] is False and r["segment_running"] is True
    assert r["missing"] is False
    for where in ("config", "db"):
        assert 43 <= r["stored"][where] <= 55


def test_quitting_during_the_banner_writes_the_guarded_position(tmp_path_factory):
    """A slider's seek target (999 here) must not survive a quit during the wait."""
    r = _run("quit_during_banner", tmp_path_factory)
    assert r["played"] and r["waiting"]
    assert r["guard_pos"] == pytest.approx(r["saved_before"]) and r["guard_pos"] > 0
    assert r["stored"]["config"] == pytest.approx(r["guard_pos"])
    assert r["stored"]["db"] == pytest.approx(r["guard_pos"])


# --- Review round 11 (2026-12-22, Pryme's live checks) -----------------------------------------

def test_the_users_failed_seek_is_finished_after_the_retry(tmp_path_factory):
    """Pryme had to skip again after each retry. The reload restores the guarded position,
    then the original seek is issued."""
    r = _run("mp3_long_seek", tmp_path_factory)
    assert r["recovered"] and r["seek_landed"]
    assert r["target"] - 1 <= r["after_seek"] <= r["target"] + 10


def test_a_same_cover_reload_starts_no_theme_fade(tmp_path_factory):
    """The cover-art theme is built with random jitter, so re-applying the same cover on a
    reload faded the whole window for nothing."""
    r = _run("reload_no_fade", tmp_path_factory)
    assert r["played"] and r["recovered"]
    assert r["fades"] == 0


def test_a_fade_never_snapshots_the_banner(tmp_path_factory):
    """The snapshot's copy of a sliding banner faded while the live one slid out under the
    overlay, seen only through the cut-outs. The snapshot now matches the screen without
    the banner, and the live banner is above the overlay."""
    r = _run("banner_snapshot", tmp_path_factory)
    assert r["banner_on_screen"], "the banner was still sliding out at the snapshot"
    assert r["equal_without_banner"] == r["pixels"]
    assert r["equal_with_banner"] < r["pixels"]
    assert r["banner_above_overlay"]


# --- Retry-reload bars and play state (Pryme's prototype, 2026-12-23) ---------------------------

@pytest.mark.parametrize("kind", ["single", "multi"])
def test_a_failed_seek_does_not_make_the_bars_flow(tmp_path_factory, kind):
    """The bars animated from the clicked point to the guarded position, then the finished
    seek jumped them back. While the failed seek is pending they show its target, set at
    once; the seek is still finished."""
    r = _run(f"no_flow_{kind}", tmp_path_factory)
    assert r["played"] and r["recovered"] and r["at_target"]
    assert r["animations"] == []
    assert r["paused"] is False and r["segment_running"] is True


def test_a_normal_book_switch_still_flows_on_both_bars(tmp_path_factory):
    r = _run("switch_flows", tmp_path_factory)
    assert r["switched"]
    assert r["animations"] == ["chapter_progress_slider", "progress_slider"]


def test_a_single_mp3_restored_past_60s_comes_back_playing_at_the_target(tmp_path_factory):
    """_restore_position's own stop-and-load read the old pause state and its load then
    re-applied it over the unpause: 4 of 8 runs came back paused with the seek dropped."""
    r = _run("mp3_saved_over_60", tmp_path_factory)
    assert r["recovered"] and r["at_target"]
    assert r["paused"] is False and r["segment_running"] is True


def test_pause_pressed_during_the_reload_stays_paused(tmp_path_factory):
    r = _run("pause_during_reload", tmp_path_factory)
    assert r["pressed_during_reload"] and r["recovered"] and r["at_target"]
    assert r["paused"] is True and r["segment_running"] is False


# --- The bars during the whole wait (Pryme, 2026-12-23) ----------------------------------------

@pytest.mark.parametrize("kind", ["chapter_playing", "chapter_paused", "progress_playing"])
def test_a_clicked_bar_never_leaves_the_clicked_point(tmp_path_factory, kind):
    """A chapter-bar click after a rename went back and then returned: the tick redrew the
    old position during the open check and the small scan (both delayed 0.5 s here). The
    real bar is clicked with QTest and sampled every 20 ms until the seek has landed, plus
    2 s. Part 1 is 45 min, so playing moves the bar less than one step in that time."""
    r = _run(f"bar_stays_{kind}", tmp_path_factory)
    assert r["chapter_ui"] and r["recovered"]
    assert r["clicked"] - 2 <= r["min"] and r["max"] <= r["clicked"] + 3
    assert r["paused"] is kind.endswith("_paused")
