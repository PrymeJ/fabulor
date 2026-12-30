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


def _run(scenario, tmp_path_factory, stall_s=75):
    if scenario in _results:
        return _results[scenario]
    root = tmp_path_factory.mktemp(scenario)
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(stall_s))
    proc = subprocess.run([sys.executable, DRIVER, scenario, str(root)], env=env,
                          capture_output=True, text=True, timeout=stall_s * 2)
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
    assert r["trusted"] is False, "the tick ran in the gap"
    assert 43 <= r["player_pos_in_gap"] <= 46, "it was a file too far, 89.9, until 2026-12-30"
    assert 43 <= r["guard_pos"] <= 46, "the guard holds the boundary, not the end"
    assert 45 < r["time_pos"] < 55, "carried on from the boundary"
    assert r["paused"] is False and r["segment_running"] is True
    assert r["missing"] is False
    for where in ("config", "db"):
        assert 43 <= r["stored"][where] <= 55


def test_the_watcher_relinks_a_renamed_playing_book_before_its_next_file(tmp_path_factory):
    """Folder-watch spec 5.3, connected: renamed in place while playing at 36 s of two 45 s
    parts. The watcher's scan relinks it within a few seconds; part 2 opens from the new
    path, with no failed open."""
    r = _run("watch_rename_playing", tmp_path_factory)
    assert r["played"] and r["relinked"] and r["relinked_after_s"] < 5
    assert r["pos_at_relink"] < 45, "relinked before the boundary"
    assert r["past_boundary"] and r["vt_index"] == 1
    assert r["load_failures"] == [] and r["paused"] is False and r["missing"] is False
    assert 45 < r["stored"]["config"] < 60, "the tick saves past the boundary"
    assert 36 <= r["stored"]["db"] < 60, "the DB is written on saves, not every tick"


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


# --- Folder-watch spec 5.2: the small scan at launch (2026-12-23) -------------------------------

SAVED = {"config": 100.0, "db": 100.0}      # a multi-file book saved in part 3 (two 45 s parts
                                            # before it), so the restore has to cross files


def _positions_held(r, stages):
    for stage in stages:
        assert r[stage] == SAVED, f"{stage}: config and the DB disagree or moved: {r[stage]}"


def test_a_last_played_book_moved_while_closed_is_restored(tmp_path_factory):
    r = _run("launch_moved", tmp_path_factory)
    assert r["restore_armed"] and r["no_book_at_launch"]
    assert r["restored"] and r["current_file_is"] == "moved"
    assert r["paused"] is True and r["time_pos"] == 100.0
    assert r["missing"] is False and r["banners"] == []
    assert r["flow_done_before_refresh"], "the lists refresh after the book's flow"
    _positions_held(r, ("before_close", "after_launch", "after_restore", "after_quit"))


def test_a_book_relinked_in_time_opens_the_window_on_it(tmp_path_factory):
    """Pryme, 2026-12-23: no carousel flash before a moved last-played book. The window
    waits for the launch scan and opens straight into the player with the book."""
    r = _run("launch_moved", tmp_path_factory)
    assert r["visible_after_init"] is False, "held back while the scan runs"
    assert r["shown"]["file"].endswith("A - Moved (Unabridged)"), r["shown"]
    assert r["shown"]["at"] < 1.6 and r["no_book_screen_while_shown"] == [], r["shown"]
    assert r["paused"] is True and r["time_pos"] == 100.0


def test_a_scan_slower_than_the_limit_shows_the_carousel_then_restores(tmp_path_factory):
    """The scan takes 3 s: the window opens with the carousel at the 1.5 s limit, the scan
    carries on, and the late relink restores the book as before."""
    r = _run("launch_slow", tmp_path_factory)
    assert r["visible_after_init"] is False
    assert 1.4 <= r["shown"]["at"] < 2.5 and r["shown"]["file"] == "", r["shown"]
    assert r["no_book_screen_while_shown"], "the no-book screen, as on any no-book launch"
    assert r["restored"] and r["current_file_is"] == "moved" and r["paused"] is True
    assert r["flow_done_before_refresh"]
    _positions_held(r, ("after_launch", "after_restore", "after_quit"))


def test_a_launch_with_nothing_armed_shows_the_window_at_once(tmp_path_factory):
    r = _run("launch_nothing_changed", tmp_path_factory)
    assert r["visible_after_init"] is True and r["restore_armed"] is False
    assert r["no_book_screen_while_shown"] == [] and r["shown"]["file"].endswith("A - Moved")


def test_a_launch_with_nothing_changed_writes_refreshes_and_shows_nothing(tmp_path_factory):
    r = _run("launch_nothing_changed", tmp_path_factory)
    assert "scan_finished" in r["events"], "the launch scan ran"
    assert r["scanner_writes"] == []
    assert r["refreshes_after_scan"] == [] and r["banners"] == []
    assert r["restore_armed"] is False and r["current_file_is"] == "a"
    _positions_held(r, ("before_close", "after_launch", "after_restore", "after_quit"))


def test_a_missing_location_is_left_alone(tmp_path_factory):
    r = _run("launch_location_missing", tmp_path_factory)
    assert r["raw_flagged"] is False
    assert r["current_file_is"] == "c" and r["restored"], "the other location's book as usual"
    assert r["scanner_writes"] == []


@pytest.mark.parametrize("panel", ["library", "settings"])
def test_the_restore_never_closes_a_panel_the_user_opened(tmp_path_factory, panel):
    r = _run(f"launch_panel_{panel}", tmp_path_factory)
    assert r["panel_still_open"] and r["loaded_while_open"] is False
    assert r["restored"] and r["current_file_is"] == "moved" and r["paused"] is True
    assert r["flow_done_before_refresh"]
    _positions_held(r, ("after_launch", "after_restore", "after_quit"))


def test_a_book_picked_during_the_launch_scan_is_not_replaced(tmp_path_factory):
    r = _run("launch_pick_during", tmp_path_factory)
    assert r["scanning_at_pick"] and "relinked" in r["events"]
    assert r["current_file_is"] == "c"


def test_a_rescan_during_the_launch_scan_drops_the_restore(tmp_path_factory):
    r = _run("launch_rescan_during", tmp_path_factory)
    assert r["scanning_at_rescan"] and "relinked" in r["events"]
    assert r["current_file_is"] == "", "relinked, but not loaded: the Rescan dropped it"
    _positions_held(r, ("after_launch", "after_restore", "after_quit"))


def test_quitting_during_the_launch_scan_keeps_the_book_and_its_position(tmp_path_factory):
    r = _run("launch_quit_during", tmp_path_factory)
    assert r["scanning_at_quit"] and r["last_book_kept"]
    _positions_held(r, ("before_close", "after_launch", "after_quit"))


def test_the_restore_does_not_wait_for_another_folder_still_settling(tmp_path_factory):
    """Restored on books_relinked. With the watcher on, the launch scan doesn't wait for the
    folder still being copied: it hands it over, and the watcher inserts it once the copy
    stops (correction 2)."""
    r = _run("launch_other_settling", tmp_path_factory)
    assert r["restored"] and r["current_file_is"] == "moved"
    assert r["restored_at"] < r["events"]["relinked"] + 2
    assert r["events"]["scan_finished"] < r["events"]["relinked"] + 2, "the scan didn't wait"
    assert r["e_tracked_at_scan_end"] and not r["e_in_db_at_scan_end"]
    assert not r["e_in_db_while_copying"]
    assert r["e_inserted"] and r["e_inserted_after_copy_s"] < 25
    assert r["flow_done_before_refresh"]
    _positions_held(r, ("after_launch", "after_restore", "after_quit"))


# --- Folder-watch spec 5.3, correction 1 (2026-12-23) ----------------------------------------

def test_a_file_added_before_the_playing_one_keeps_the_listener_in_place(tmp_path_factory):
    """Pryme's case: 02.mp3 playing alone at ~31 s, 01.mp3 (20 s) added, Rescan. The book is
    reloaded in 02.mp3 at the same offset, playing, and the position saved at quit is that
    place in the new files (20 s + offset), in config and the DB."""
    r = _run("file_added_before", tmp_path_factory)
    assert r["played"] and r["reloaded"]
    assert r["file"] == "02.mp3"
    assert r["before"] - 1 <= r["offset"] <= r["before"] + 4, "same file, same offset"
    for where in ("config", "db"):
        in_02 = r["stored"][where] - r["first_len"]
        assert r["before"] <= in_02 <= r["at_quit"] - r["first_len"] + 1, where


def test_the_end_of_the_old_files_reloads_into_the_new_file(tmp_path_factory):
    """Pryme's review: at the old end (120.0) the reload played on from 60. 01/02 of 60 s,
    03.mp3 added and scanned without files_changed reaching the app: the end-of-book check
    reloads at the start of 03.mp3, playing, not finished."""
    r = _run("eof_reload", tmp_path_factory)
    assert r["played"] and r["reloaded"]
    assert r["vt_index"] == 2 and 119 < r["time_pos"] < 125
    assert r["paused"] is False and r["finished"] is False


def test_opening_2_5_s_before_a_files_end_lands_there(tmp_path_factory):
    r = _run("near_file_end_117.5", tmp_path_factory)
    assert r["opened_at"] == pytest.approx(117.5, abs=0.3)


@pytest.mark.parametrize("state", ["paused", "playing"])
@pytest.mark.parametrize("action", ["open", "skip", "wheel", "click"])
def test_a_seek_into_a_files_last_2_s_goes_to_the_next_file(tmp_path_factory, action, state):
    """Pryme's review: 60/60/30 s files saved at 119 opened at 60.0 (mpv 0.37; 0.42.0 here).
    Opening, a skip forward, a chapter-slider wheel step and a progress click all aimed at
    119 now land at the start of 03.mp3 (plus 0.05 s), settled, in the same play state."""
    r = _run(f"file_end_{action}_{state}", tmp_path_factory)
    assert r["vt_index"] == 2 and 119.5 < r["time_pos"] < 123
    assert r["seeking"] is False
    assert r["paused"] is (state == "paused")
    if state == "playing":
        assert r["advanced"] > 0.5
    else:
        assert r["time_pos"] < 119.8, "03's start plus 0.05 s (the files are 59.84 s)"


@pytest.mark.parametrize("state", ["paused", "playing"])
def test_short_rewinds_from_a_files_start_are_not_trapped(tmp_path_factory, state):
    """1 s rewinds from 120.6: one landing in 02's last 2 s goes just before that zone, not
    forward to where it came from, and later ones keep going back."""
    r = _run(f"file_end_rewind_{state}", tmp_path_factory)
    positions = [p for p, _ in r["rewinds"]]
    assert r["rewinds"][-1][1] == 1 and positions[-1] < 119.0
    assert r["seeking"] is False and r["paused"] is (state == "paused")
    if state == "paused":
        assert positions == pytest.approx([117.63, 116.63, 115.63, 114.63], abs=0.1)


# --- The folder watcher, connected (review/Spec_261222_folder_watch.md 5.3) -------------------

def test_a_flagged_book_coming_back_as_a_copy_ends_with_all_its_files(tmp_path_factory):
    """Pryme's run (item 3): one 30 s file, a 4 s pause, a second file."""
    r = _run("watch_flagged_copy", tmp_path_factory)
    assert r["reported_unsettled"], "settled like a new folder, not read at once"
    assert r["two_files"] and r["duration"] > 55


@pytest.mark.parametrize("kind", ["playing", "restart"])
def test_a_missing_book_copied_back_into_its_leftover_folder_returns(tmp_path_factory, kind):
    """Pryme, 2026-12-28 (FUSE drive): .fuse_hidden files kept the folder, so the location's
    listing never changed, and nothing watched a missing book's folder."""
    r = _run(f"watch_leftover_{kind}", tmp_path_factory, stall_s=150)
    if kind == "playing":
        assert r["played"] and r["flagged"]
    assert r["missing_before_copy"] is True
    assert r["back"], r
    assert r["files"] == 3 and r["back_after_s"] < 30 and r["leftover_still_there"]


def test_an_unloaded_book_leaves_none_of_its_files_open(tmp_path_factory):
    """An open file is what makes a FUSE drive keep a .fuse_hidden copy and the folder."""
    r = _run("watch_leftover_playing", tmp_path_factory, stall_s=150)
    assert r["open_playing"], "the check sees the playing book's files"
    assert r["closed"] and r["open_unloaded"] == [] and r["open_after_reread"] == []


@pytest.mark.parametrize("how", ["drop", "fail"])
def test_a_lost_insert_request_is_made_again(tmp_path_factory, how):
    """Item 4: a dropped request (stop() clears the queue) or a failed scan sends no
    result; the folder used to stay awaiting for good."""
    r = _run(f"watch_lost_{how}", tmp_path_factory)
    assert r["lost"] and r["inserted"] and r["awaiting_left"] == []
    assert r["inserted_after_loss_s"] < 20


def test_a_book_changed_while_closed_is_re_read_at_launch_however_old(tmp_path_factory):
    r = _run("watch_launch_changed", tmp_path_factory)
    assert r["a_reread"] and r["a_after_s"] < 25
    assert r["c_files"] == 3, "added two days ago: the change check finds it too"


def test_200_changed_books_are_re_read_in_batches_and_a_failed_open_waits_for_one(
        tmp_path_factory):
    r = _run("check_many_changed", tmp_path_factory, stall_s=400)
    assert r["batches_started"] and r["retry_started"] and r["resolved"]
    assert r["left_at_resolve"] > 0, "the retry didn't wait for every re-read"
    assert r["batches_before_retry"] <= 1, "at most the running batch went first"
    assert r["all_reread"]
    assert max(r["batch_sizes"]) <= 20 and sum(r["batch_sizes"]) == 200
    assert r["rechecked"] == 0, "batch re-reads get no 10-minute re-check"


def test_quitting_during_the_change_check_waits_at_most_a_second(tmp_path_factory):
    r = _run("check_quit_during", tmp_path_factory)
    assert r["stuck"]
    assert r["stop"]["ended"] is False and r["stop"]["s"] <= 1.3
    assert r["late_writes"] == [] and r["reread_after_quit"] == 0
    assert r["last_book_kept"] and r["after_quit"]["config"] >= 1.0, "position not lost"


def test_a_book_retagged_while_playing_is_re_read_without_a_gap(tmp_path_factory):
    r = _run("check_retag_playing", tmp_path_factory)
    assert r["played"] and r["title_before"] != "New Title"
    assert r["reread"] and r["shown_title"], "the player has the new title"
    assert r["loads"] == 0 and r["files_changed"] == 0, "playback wasn't reloaded"
    assert r["paused_any"] is False
    assert r["max_stall_s"] < 0.5 and r["advanced_s"] > 2


def test_a_check_finding_nothing_does_nothing_and_a_closed_library_updates_one_row(
        tmp_path_factory):
    r = _run("check_reread_closed", tmp_path_factory)
    assert r["nothing"] == {"refresh": 0, "state": 0, "restyle": 0, "found": 0, "rows": 0}, r
    assert r["reread"] and r["row_title"] == "B New", r
    c = r["changed"]
    assert c["refresh"] == 0 and c["state"] == 0 and c["restyle"] == 0, c
    assert c["rows"] == 1, c


def test_a_slide_or_a_switch_pauses_the_change_check_at_once(tmp_path_factory):
    r = _run("check_pause_at_once", tmp_path_factory)
    assert r["slide"] and r["switch"], r
    assert r["resumed"], ("the drain tick resumes it once nothing is busy", r)


def test_no_folder_is_checked_while_the_blur_runs(tmp_path_factory):
    """Round H item 1: the pause covers the panels' blur, not only their slides."""
    r = _run("check_blur_pause", tmp_path_factory)
    assert len(r["blur_spans"]) == 4 and min(r["blur_spans"]) > 0.2, r
    assert r["checks_outside"] > 10, ("the checker ran between the blurs", r)
    assert r["checked_during_blur"] == 0, r


def test_the_change_check_leaves_an_unreachable_locations_books_alone(tmp_path_factory):
    r = _run("check_unreachable", tmp_path_factory)
    assert r["a_reread"]
    assert r["far_files"] == 0 and r["far_missing"] is False, "a single file: not re-read"
    assert r["unreachable"] == [r["unreachable"][0]] and r["unreachable"][0].endswith("books2")


def test_a_missing_location_lets_the_check_finish_and_is_checked_when_it_returns(
        tmp_path_factory):
    r = _run("check_location_returns", tmp_path_factory)
    assert r["launch_done"]
    assert r["finished"] and r["waiting"] == [], "its books were left waiting"
    assert r["drain_timer_running"] is False
    assert r["launch_counts"] == {"unchanged": 2, "skipped": 3}
    assert r["returned"] and r["return_counts"] == {"changed": 1, "unchanged": 2}
    assert r["far_reread"] and r["finished_after"]


def test_a_re_read_of_the_loaded_book_waits_for_the_open_panel(tmp_path_factory):
    r = _run("watch_reread_loaded_panel", tmp_path_factory)
    assert r["played"] and r["panel_opened"] and r["files_changed"]
    assert r["held"] and r["panel_still_open"], "the panel didn't close by itself"
    assert r["player_files_while_held"] == 2 and r["db_files"] == 3
    # Saved converted into the new files: 00.mp3 (~30 s) now comes first.
    assert r["config_while_held"] == pytest.approx(r["live_while_held"] + 29.9, abs=1.5)
    assert r["reloaded"] and not r["held_after"] and r["playing_after"]
    assert r["time_pos_after"] == pytest.approx(r["live_while_held"] + 29.9, abs=4)


def test_a_new_book_appears_in_the_open_library_without_a_refresh(tmp_path_factory):
    r = _run("watch_new_book_library_open", tmp_path_factory)
    assert r["library_opened"] and r["inserted"]
    # The open Library shows it row by row (spec 5.3), so closing needs no refresh.
    assert not r["forced_refresh_while_open"] and r["in_list_while_open"]
    assert not r["refreshed_after_close"] and r["in_list_after_close"]


def test_a_location_added_in_settings_is_watched_and_dropped_when_removed(tmp_path_factory):
    r = _run("watch_location_added", tmp_path_factory)
    assert r["watched"] and r["inserted"]
    assert r["unwatched"] and r["still_watching_lib"]


@pytest.mark.parametrize("kind", ["multi", "single"])
def test_a_file_that_grew_under_its_name_reloads_when_the_library_closes(kind, tmp_path_factory):
    # Pryme, 2026-12-23: the held reload was dropped when the names hadn't changed, leaving
    # the player at 90 s against 120 (multi) and 30 s against 60 (single).
    r = _run(f"watch_grow_{kind}", tmp_path_factory)
    assert r["launch_reread"] and r["library_opened"] and r["files_changed"]
    assert r["held"] and r["library_still_open"]
    old, new = (30.0, 60.0) if kind == "single" else (90.0, 120.0)
    assert r["duration_while_held"] == pytest.approx(old, abs=1.5)
    assert r["reloaded"] and not r["held_after"]
    assert r["duration_after"] == pytest.approx(new, abs=1.5)
    # Only a file's end moved: the position stays where it was.
    assert r["config_while_held"] == pytest.approx(r["live_while_held"], abs=1.5)
    assert r["time_pos_after"] == pytest.approx(r["live_while_held"], abs=4)


def test_the_end_reached_while_a_reload_is_held_is_not_a_finish(tmp_path_factory):
    # 02 grows 30 -> 40 while the Library is open. mpv plays the grown data past the old
    # length (89.8), so the end-of-book check comes at 02's real end; with the reload held
    # it must wait, not write "finished" (Pryme, 2026-12-23).
    r = _run("watch_grow_eof", tmp_path_factory)
    assert r["launch_reread"] and r["library_opened"] and r["files_changed"] and r["held"]
    assert r["played"] and r["reached_old_end"], "the end-of-book check never ran"
    assert r["library_still_open"]
    assert not r["finished_while_held"] and r["finished_events_while_held"] == 0
    assert r["reloaded"] and r["duration_after"] == pytest.approx(99.7, abs=1.5)
    # Reloaded where playback stopped, which is the new end: finishing there is right.
    assert r["time_pos_after"] == pytest.approx(r["eof_pos_while_held"], abs=2)


@pytest.mark.parametrize("kind", ["multi", "single"])
def test_a_book_with_macos_partners_goes_in_at_once_and_opens(kind, tmp_path_factory):
    # Hidden names (Pryme, 2026-12-23): "._01.mp3" partners are never book audio. Such a
    # book used to be kept pending as unreadable, so it went in 10 minutes late.
    r = _run(f"hidden_partners_{kind}", tmp_path_factory)
    assert r["inserted"] and r["inserted_after_s"] < 20
    names = ["01.mp3", "02.mp3"] if kind == "multi" else []
    assert r["db_files"] == names and r["player_files"] == names
    assert r["duration"] == pytest.approx(80.0 if kind == "multi" else 40.0, abs=1.5)
    assert r["opened"] and r["played"] and r["load_failures"] == []
    assert r["player_duration"] == pytest.approx(r["duration"], abs=1.5)


@pytest.mark.parametrize("case", ["recent_launch", "old_launch", "recent_pick", "old_pick",
                                  "recent_late"])
def test_a_book_without_rows_for_its_files_is_re_read_and_opens(case, tmp_path_factory):
    # A single-file book that gained a second file while Fabulor was closed (Pryme,
    # 2026-12-23): added today the launch re-read fixed the rows but left it unloaded; added
    # 10 days ago it failed at every open until a Rescan. Now its failed open asks for a
    # re-read of that book and reloads it at the saved position, which the scan converted.
    r = _run(f"stale_rows_{case}", tmp_path_factory)
    assert r["load_failures"] == ["no audio files in folder"]
    # recent_late: the launch comparison fixed the rows before the check ran (result OK,
    # nothing loaded); the others: the check finds the rows don't match (stale).
    assert r["checks"] == (["ok"] if case == "recent_late" else ["stale"])
    assert r["opened"] and r["played"]
    assert r["db_files"] == 2 and r["duration"] == pytest.approx(89.8, abs=1.5)
    assert r["time_pos"] == pytest.approx(30.0, abs=1.5)
    assert not r["missing"] and r["stored"]["config"] == pytest.approx(30.0, abs=1.5)


# ── The open Library updates row by row (folder-watch spec 5.3, Pryme 2026-12-23) ──────────

def _case_ok(c):
    assert c["applied"] and c["kind"] == "rows" and c["resets"] == 0
    assert c["anchor_dy"] == 0 and c["row_aligned"]
    assert c["current_kept"] and c["selection_kept"] and c["matches_fresh"]


def test_open_library_rows_in_every_view_mode(tmp_path_factory):
    # A book sorting above the view, one inside it above the anchor, one below: the current
    # (anchor) book keeps its place on screen, with no reset.
    r = _run("rows_modes", tmp_path_factory)
    assert r["library_opened"]
    for mode in ("List", "1 per row", "2 per row", "3 per row", "Square"):
        _case_ok(r[mode])
        assert r[mode]["rows_added"] == 3 and all(r[mode]["new_in_list"])


def test_open_library_rows_with_a_search_and_last_added(tmp_path_factory):
    r = _run("rows_search", tmp_path_factory)
    for case in ("List_search", "2_search"):
        _case_ok(r[case])
        # The fourth book doesn't match the search: not shown.
        assert r[case]["new_in_list"] == [True, True, True, False]
    _case_ok(r["3_added"])
    assert r["3_added_row"] == 0


def test_open_library_at_the_top_stays_at_the_top(tmp_path_factory):
    r = _run("rows_top", tmp_path_factory)
    assert r["applied"] and r["resets"] == 0
    assert r["scroll"] == 0 and r["new_row"] == 0


def test_open_library_waits_for_a_still_pointer(tmp_path_factory):
    r = _run("rows_pointer", tmp_path_factory)
    assert r["pointer_seen"] and r["inserted"] and r["applied"] and r["resets"] == 0
    assert 1.9 <= r["waited_s"] <= 3.5
    assert r["anchor_dy"] == 0
    # The insert above moved visible rows: clicks are ignored for 0.5 s, then not.
    assert r["click_blocked"] and r["click_unblocked"]


def test_open_library_pointer_gone_from_the_window(tmp_path_factory):
    # A Leave with QCursor.pos() unchanged (Wayland, pointer in another window): the insert
    # applies at once, and no book gets the hover.
    r = _run("rows_left", tmp_path_factory)
    assert r["pointer_seen"] and not r["seen_after_leave"]
    assert r["inserted"] and r["applied"] and r["waited_s"] < 1.0
    assert r["hovered_id"] is None and r["hovered_path"] is None


def test_open_library_add_and_remove_cycles_dont_drift(tmp_path_factory):
    # One book added above the view and removed again, three times: every view mode ends at
    # the same scrollbar value and first visible book after each cycle.
    r = _run("rows_drift", tmp_path_factory, stall_s=600)
    for mode in ("List", "1 per row", "2 per row", "3 per row", "Square"):
        c = r[mode]
        assert c["applied"], mode
        assert all(tuple(s) == tuple(c["start"]) for s in c["after"]), (mode, c)


def test_open_library_removed_current_book(tmp_path_factory):
    r = _run("rows_remove", tmp_path_factory)
    assert r["applied"] and r["removed"] and r["resets"] == 0
    assert r["current_moved_to_next"]


@pytest.mark.skipif(not os.environ.get("FABULOR_SCALE"), reason="measurement: FABULOR_SCALE=1")
def test_open_library_50_arrivals_into_5000(tmp_path_factory):
    r = _run("rows_scale", tmp_path_factory, stall_s=900)
    for key, c in r.items():
        if "|" in key:
            assert c["ok"] and c["shown"] == 50 and c["resets"] == 0, key


# --- the change-aware Rescan and its banner (Plan_261223 section 2) ------------------------

def test_every_rescan_banner_text_fits_one_row(tmp_path_factory):
    r = _run("rescan_fit", tmp_path_factory)
    dump = os.environ.get("RESCAN_FIT_DUMP")
    if dump:
        with open(dump, "w") as fh:
            json.dump(r, fh, indent=1)
    for name, c in r["cases"].items():
        assert c["font"][1] == 15, name
        assert c["hint_w"] <= c["room"] and c["label_w"] >= c["hint_w"], (name, c)
        assert c["label_right"] <= c["close_left"], (name, c)
        assert c["one_row"], (name, c)
        assert c["text"].endswith(" · Full scan")
    cases = r["cases"]
    assert cases["nothing"]["text"] == "No changes found · Full scan"
    for name in ("unreachable_short", "unreachable_long", "unreachable_long_3digit",
                 "two_unreachable_3digit"):
        assert "not reachable" in cases[name]["text"] and "No changes" not in cases[name]["text"]


def test_a_rescan_reports_its_result_with_the_full_scan_link(tmp_path_factory):
    r = _run("rescan_flow", tmp_path_factory, stall_s=150)
    assert r["link_shown"] and r["link1"]["text"] == "1 new · 1 changed · 1 missing"
    assert r["a_files"] == 3, "the changed book was re-read before the banner"
    assert r["timer1"] == [True, 3000]
    assert r["timer_while_in"] is False and r["shown_after_3_5_s_in"]
    assert r["timer_after_leave"] == [True, 3000]
    assert r["hover"] == [True, True] and r["unhover"] == [False, False]
    assert r["replaced"] == [True, "Another message.", True, False]
    assert r["link2_shown"] and r["text2"] == "No changes found"
    assert r["timer2"] == [True, 8000] and r["hides_after_8"]
    assert r["full_started"]
    assert r["full_text"][0].startswith("Full scan: ") and r["full_text"][1]
    assert r["cancel"] == ["Scan cancelled.", True, True]
    assert r["right_click_full"]


def test_the_rescan_result_never_shows_its_markup_on_the_way_out(tmp_path_factory):
    """Pryme, 2026-12-30: the ✕ made it a plain label still holding the HTML. What is painted
    from the dismissal on: nothing new, or only the next message."""
    ways = _run("rescan_dismiss", tmp_path_factory)["ways"]
    for name, w in ways.items():
        assert w["painted"] and not any("<a" in text for text, _x, _w in w["painted"]), (name, w)
    for name in ("close", "timeout", "link, no scan started"):
        assert ways[name]["gone"], name
        assert ways[name]["painted"] == ways["timeout"]["painted"], "nor does it move"
        assert ways[name]["painted"][0][0] == "rich", name
    for name, text in (("new message", "Another message."),
                       ("text only", "Library updated: 2 books."),
                       ("sound banner", "Waiting for the sound output…"),
                       ("timeout, then sound banner", "Waiting for the sound output…")):
        assert ways[name]["painted"][-1][0] == text and not ways[name]["link_left"], (name, ways)
    assert not ways["link"]["link_left"]
    assert not any(w["close_left"] for w in ways.values()), "no ✕ on the next message"


def test_scan_cancelled_replaces_the_text_of_a_banner_already_up(tmp_path_factory):
    """Pryme, 2026-12-30: cancelling a scan threw the banner below the window and slid it up
    again. ``places`` is every move, hide and show from the cancel on."""
    ways = _run("scan_cancel_banner", tmp_path_factory, stall_s=110)["ways"]
    for name, w in ways.items():
        assert w["running"] and w["said"] and w["text"] == "Scan cancelled.", (name, w)
        assert w["visible"] and w["up"] == 36 and not w["cancel_button"], (name, w)
        assert w["gone"], (name, "it still hides by itself", w)
    for name in ("full", "rescan", "rescan stopped by something else"):
        assert ways[name]["was"] != "Scan cancelled." and ways[name]["at"] == 36, (name, ways)
        assert ways[name]["places"] == [], (name, ways[name])
    going_up = ways["sliding in"]
    assert 0 < going_up["at"] < 36, "cancelled in the middle of the slide"
    assert going_up["places"] == sorted(going_up["places"]), "it only goes on upwards"
    assert going_up["places"][0] >= going_up["at"], going_up
    assert "Show" in ways["hidden"]["places"], "not up: it slides in as before"
    assert 0 < ways["sliding out"]["at"] < 36 and "Hide" not in ways["sliding out"]["places"]


def test_a_rescan_result_replaces_the_text_of_a_banner_already_up(tmp_path_factory):
    """It threw "Rescanning…" below the window and slid up again, right after the first slide."""
    ways = _run("rescan_in_place", tmp_path_factory)["ways"]
    for name, w in ways.items():
        assert w["was"] == ["Rescanning all folders...", 36, True], (name, w)
        assert w["shown"] and w["text"] == "No changes found" and w["rich"], (name, w)
        assert w["up"] == 36 and w["buttons"] == [False, True], (name, "the ✕ closes it", w)
        assert w["timer"] == [True, 8000], (name, w)
    assert ways["up"]["places"] == []
    assert "Show" in ways["hidden"]["places"], "not up: it slides in as before"


def test_an_unchanged_background_state_does_not_restyle_the_player(tmp_path_factory):
    """Setting the same stylesheet again stalled the banner's slide at a scan's start."""
    r = _run("bg_suppressed_repeat", tmp_path_factory)
    assert r["scan"][0] > 0 and r["scan"][1] == 0, r
    assert r["differ"], "the theme has a background image"
    restyled = [c[0] > 0 for c in r["calls"]]
    assert restyled[1:] == [False, True, False, True, True], r
    assert all(c[1:] == [True, True, False] for c in r["calls"]), (
        "the right stylesheet and flag, and no fill left on by a skipped restyle", r)


def test_a_rescan_right_after_a_tag_edit_says_changed(tmp_path_factory):
    r = _run("rescan_edit_at_once", tmp_path_factory)
    assert r["link_shown"] and r["text"] == "1 changed", r
    assert r["title"] == "Edited Title", "re-read before the banner"
    assert not r["watcher_rechecks"], "a tag edit doesn't start the watcher's re-check"
    assert r["took_s"] >= 2.0


def test_book_detail_on_a_book_not_loaded_shows_its_reread(tmp_path_factory):
    r = _run("check_detail_reread", tmp_path_factory)
    assert r["loaded_is_a"] and r["db_title"]
    assert r["shown"], "the open panel shows the new title"
    assert r["db_title2"] and r["while_editing"] == [True, "Typed"]


def test_the_loaded_book_reread_under_a_moving_pointer_waits(tmp_path_factory):
    r = _run("check_retag_library", tmp_path_factory)
    assert r["loaded"] and r["library_opened"] and r["pointer_seen"]
    assert r["reread"] and r["player_title"]
    assert r["while_moving"] == ["Book 518"], "no row moved while the pointer moved"
    assert r["queued"] and r["applied"]


def test_a_title_edit_keeps_the_cover_in_book_detail(tmp_path_factory):
    r = _run("check_detail_cover", tmp_path_factory)
    assert r["before"] == "red" and r["shown"]
    assert r["after"] == "red", r


def test_a_replaced_cover_reaches_the_library_open_closed_and_after_a_full_scan(
        tmp_path_factory):
    r = _run("check_cover_replace", tmp_path_factory, stall_s=150)
    assert r["cached"] and r["start"] == "red"
    assert r["closed"] and r["closed_sized_gone"], "Library closed: new picture cached"
    assert r["open"] and r["open_painted"] == "green", "Library open: new picture painted"
    assert r["full"], "after a Full scan"
    assert not r["placeholder_gap"], "the old picture stays until the new one arrives"
    x = [p for p in r["covers_changed"]]
    assert all(len(p) == 1 and p[0].endswith("X - Covered") for p in x), x
    assert r["y_thumb_untouched"] and r["y_colour"] == "red"


def test_whatever_is_visible_keeps_itself_up_to_date(tmp_path_factory):
    r = _run("check_visible_passes", tmp_path_factory, stall_s=150)
    assert r["passes_on"] and r["loaded_is_a"], r
    assert r["main_scope"][0] == "one" and r["main_scope"][1].endswith("PA - Loaded"), r
    assert r["a_main"][0], ("the loaded book is re-read", r)
    assert r["b_untouched"], "main window only: a book that isn't loaded is left alone"
    assert r["detail_scope"][0] == "all" and r["detail_scope"][1].endswith("PB - Second"), r
    assert r["detail_open"][0] and r["detail_open"][1] <= 5.0, r
    # one pass gap (3 s here) plus the 2 s settle, with room for the drain
    assert r["detail_live"][0] and r["detail_live"][1] <= 9.0, r
    assert r["detail_cover"] == "blue", r
    assert r["closed_scope"][0] == "one", r
    assert r["library_scope"][0] == "all", r
    assert r["library_live"][0] and r["library_live"][1] <= 9.0, r


def test_the_cancel_scan_tooltip_stays_above_the_banner(tmp_path_factory):
    r = _run("check_tooltip_banner", tmp_path_factory, stall_s=120)
    assert r["progress_samples"] >= 5 and r["texts"] >= 3, r
    assert r["tip_hidden"] == 0 and r["tip_below"] == 0, r


def test_the_launch_pass_at_5000_books(tmp_path_factory):
    """Plan_261223 step 7. OFFSCREEN timings (they read ~25% high for widget work); the
    numbers are written to CHECK_SCALE_DUMP for the as-built notes."""
    r = _run("check_scale", tmp_path_factory, stall_s=1200)
    dump = os.environ.get("CHECK_SCALE_DUMP")
    if dump:
        with open(dump, "w") as fh:
            json.dump(r, fh, indent=1)
    assert r["played"] and r["still_playing"] and r["slide_during_pass"]
    assert r["changed_reread"] == 600 and r["pass"]["counts"]["changed"] == 600


def test_the_sound_banner_stays_until_the_sound_is_back(tmp_path_factory):
    """Pryme, 2026-12-30: it went away on Pause, as if pausing had fixed the output."""
    r = _run("sound_banner", tmp_path_factory)
    waiting = "Waiting for the sound output…"
    assert r["quiet"] is None and r["shown"] and r["picked"]
    assert r["stayed"] == waiting and r["slides"] == ["in"], "Pause, Play, a pick, a quiet scan"
    assert r["other_message"] == "Scan cancelled." and r["returned"] and r["still"] == waiting
    assert r["gone"] and r["paused"] and not r["silent"]


def test_the_sound_banner_shows_after_full_scans_were_cancelled(tmp_path_factory):
    """Pryme, 2026-12-30: each cancelled Full scan left a cover theme waiting for a Library
    close, and that kept every later banner away."""
    r = _run("sound_banner_scans", tmp_path_factory)
    assert r["first"] and r["cancelled"] == 3
    assert r["cover_waits"], "the scenario no longer reproduces what blocked it"
    assert r["returned"] and r["back"] and r["gone"]
    assert r["again"] and r["paused"]


def test_press_play_to_retry_is_true_however_it_gave_up(tmp_path_factory):
    r = _run("sound_gave_up", tmp_path_factory, stall_s=170)
    waiting = "Waiting for the sound output…"
    assert len(r["ways"]) == 5
    for name, w in r["ways"].items():
        assert w["played"] and w["gave_up"] and w["state"] == "gave up", (name, w)
        assert w["button"] == w["button_again"] == "play", (name, w)
        assert w["retried"] and w["while_retrying"] == ["pause", waiting], (name, w)
        assert w["fails_again"], name
    fits = r["fits"]
    assert fits["one_row"] and fits["text_w"] <= fits["label_w"] < fits["banner_w"] - 20, fits
