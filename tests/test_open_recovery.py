"""Failed opens of the loaded book, and spec 5.1 (review/Spec_261222_folder_watch.md 5.0, 5.1).

Drives the real MainWindow methods on a MagicMock stand-in (no mpv, no full window), with
small fakes for config, the DB, the session recorder and the player, so what gets written
and when can be read back. The check runs for real against temp folders; run_check_async is
replaced by a synchronous call. Every 5.1 delete case runs twice: the folder gone, and the
folder left behind holding only a .fuse_hidden… file (Pryme's FUSE NTFS drive, 2026-12-22).
"""
import shutil
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import fabulor.app as app_mod
from fabulor.app import MainWindow
from fabulor.db import LibraryDB
from fabulor.library import open_check
from fabulor.library.scanner import ScannerWorker
from fabulor.player import Player

from test_scanner_relink import _write_mp3

REAL = [
    "_show_failed_open",
    "_position_trusted", "_set_wants_playing", "_on_vt_file_switched",
    "_open_state_init", "_guard_on_for", "_set_open_guard", "_write_position",
    "_release_open_guard", "_end_failed_open", "_playing_at_failure", "_stored_position",
    "_waiting_state_for", "_on_sleep_timer_expired", "_resume_session_when_playing",
    "_finish_failed_seek", "_drop_failed_seek", "_on_relinked_covers_changed",
    "_pending_seek_display",
    "_show_looking_banner", "_cancel_open_wait", "_begin_current_retry", "_begin_select_retry",
    "_on_open_retry_resolved", "_reload_current", "_reload_succeeded", "_open_not_relinked",
    "_drive_unavailable", "_on_failed_open_checked", "_get_current_position",
    "_save_current_progress", "_sync_persistence", "_on_load_failed", "_reload_failed",
    "_current_book_id", "_on_vt_file_switched", "_on_restart_checked", "_on_resume_checked",
    "toggle_play_pause", "_toggle_play_pause_resume_or_pause", "_on_book_removed",
    "_note_player_load", "_take_dropped_book", "_was_playing",
    "_start_listening", "_resume_playback", "_forget_smart_rewind_if_silent",
]


class Config:
    def __init__(self):
        self.positions = {}
        self.last_book_cleared = False

    def set_last_position(self, book_id, pos):
        self.positions[book_id] = pos

    def get_last_position(self, book_id):
        return self.positions.get(book_id, 0.0)

    def get_kept_position(self, book_id):
        return None

    def set_last_book_id(self, value):
        if value is None:
            self.last_book_cleared = True

    def get_smart_rewind_wait(self):
        return 0

    def get_smart_rewind_duration(self):
        return 0


class Session:
    def __init__(self, mw):
        self.mw, self.is_active, self.events = mw, True, []

    def pause(self):
        self.events.append("pause")

    def resume(self):
        self.events.append("resume")

    def open(self):
        self.is_active = True
        self.events.append("open")

    def close(self):
        if self.is_active:
            self.events.append(("close", self.mw._get_current_position()))
        self.is_active = False


class Retry:
    def __init__(self):
        self.token, self.started, self.cancelled = 0, [], 0

    def start(self, book_id):
        self.token += 1
        self.started.append(book_id)
        return self.token

    def cancel(self):
        self.cancelled += 1


def _library(tmp_path, state="ok"):
    """A real library holding the loaded book; ``state`` = ok / gone / leftover."""
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "A - One"
    book.mkdir()
    _write_mp3(book / "01.mp3", 40)
    _write_mp3(book / "02.mp3", 40)
    other = loc / "B - Two"
    other.mkdir()
    _write_mp3(other / "01.mp3", 70)
    ScannerWorker(str(db.db_path)).run_scan()
    _delete(book, state)
    return db, loc, book


def _delete(book, state):
    if state == "gone":
        shutil.rmtree(book)
    elif state == "leftover":
        for f in book.iterdir():
            f.unlink()
        (book / ".fuse_hidden0000001a00000001").write_bytes(b"\x00" * 64)


def _mw(db, book, monkeypatch, playing=True):
    mw = MagicMock()
    for name in REAL:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw._open_state_init()
    mw.db = db
    mw.config = Config()
    mw.session_recorder = Session(mw)
    mw._open_retry = Retry()
    mw.player = SimpleNamespace(pause=not playing, sleep_fired=False, time_pos=None,
                                is_initialized=True, is_seeking=False,
                                mp3_seek_reload_pending=False, _mp3_seek_was_playing=False,
                                _seek_target=None, _virtual_timeline=None,
                                terminate=lambda: None, forget_undo=lambda: None,
                                position_known=True, can_seek=True, silent=False,
                                eof_reached=False,
                                AUDIO_OUTPUT_FAILED=Player.AUDIO_OUTPUT_FAILED,
                                apply_smart_rewind=lambda *a: False)
    nothing = lambda *a: None
    mw.audio_recovery = SimpleNamespace(book_picked=nothing, book_removed=nothing,
                                        play_pressed=nothing, pause_pressed=nothing)
    mw.unreadable_file = SimpleNamespace(failed_to_open=lambda reason, playing: False,
                                         play_pressed=lambda: False)
    mw.current_file = str(book)
    mw._current_book = db.get_book(str(book))
    mw._player_book = str(book)
    mw._last_saved_pos = 1234.5
    mw._load_pos_known = True               # as if this load's position had been restored
    mw._wants_playing = playing             # what the user last asked for
    mw.reloads, mw.marked_missing, mw.banners = [], [], []
    mw._on_book_selected_from_library = lambda path, **kw: mw.reloads.append((path, kw)) or True
    mw._mark_book_missing = lambda path: mw.marked_missing.append(path)
    mw._update_status_banner_ui = lambda **kw: mw.banners.append(kw.get("text"))
    # The check, synchronously and for real.
    monkeypatch.setattr(app_mod, "run_check_async",
                        lambda db_, path, token, cb, files=True:
                        cb(token, open_check.check_openable(db_, path, files)))
    # Replace the name in app.py only: patching QTimer.singleShot on the class would also
    # silence other code's timers (it hung the timeout test).
    monkeypatch.setattr(app_mod, "QTimer", SimpleNamespace(singleShot=lambda ms, fn: None))
    return mw


def _book_id(mw):
    return mw._current_book.id


# --- The guard -----------------------------------------------------------------------

def test_the_guard_holds_the_position_and_is_keyed_to_the_book(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch)
    mw._set_open_guard(_book_id(mw))
    mw.player.time_pos = 0.0
    mw._save_current_progress()
    MainWindow._sync_persistence(mw, 0.0, 100.0)
    assert mw.config.positions == {}, "no write while guarded"
    assert mw._get_current_position() == 1234.5
    assert not mw._guard_on_for(_book_id(mw) + 999), "another book is not guarded"


@pytest.mark.parametrize("wants,pause,sleep", [
    (True, True, False),     # a failed boundary: the player's end-of-file pause is still on
    (True, True, True),      # MP3 reload paused mpv; sleep_fired stale from an earlier fire
    (False, False, False),
])
def test_play_state_at_the_failure_is_what_the_user_asked_for(tmp_path, monkeypatch, wants,
                                                              pause, sleep):
    """Pryme, 2026-12-22: a failed boundary came back paused (guard at 44.9, playing=False):
    player.pause read the player's own end-of-file pause."""
    db, _, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch, playing=wants)
    mw.player.pause, mw.player.sleep_fired = pause, sleep
    assert mw._playing_at_failure() is wants


# --- A failure of the loaded book ----------------------------------------------------------

@pytest.mark.parametrize("state", ["gone", "leftover"])
def test_next_file_open_after_a_delete_shows_the_banner_then_unloads(tmp_path, monkeypatch,
                                                                    state):
    db, _, book = _library(tmp_path, state)
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    assert mw._open_retry.started == [_book_id(mw)]
    assert "pause" in mw.session_recorder.events, "paused, not closed, while waiting"
    assert "Looking for the moved book…" in mw.banners

    token = mw._open_intent["token"]
    mw._on_open_retry_resolved(token, _book_id(mw), None)        # not relinked
    assert ("close", 1234.5) in mw.session_recorder.events, "closed at the guarded position"
    assert mw._open_guard is None
    assert mw.config.positions[_book_id(mw)] == 1234.5
    assert mw.marked_missing == [str(book)]


def test_relinked_reloads_at_the_recorded_position_and_guards_until_loaded(tmp_path,
                                                                           monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    mw.config.positions[_book_id(mw)] = 9999.0          # a slider wrote its seek target
    new = str(loc / "A - One (Unabridged)")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), new)
    assert mw.reloads == [(new, {"reload": True, "start_paused": False})]
    assert mw.config.positions[_book_id(mw)] == 1234.5, "recorded position, not the target"
    assert mw._open_guard is not None, "still guarded until mpv has loaded the file"

    mw._reload_succeeded()
    assert mw._open_guard is None
    assert "resume" in mw.session_recorder.events


def test_a_multi_file_reload_is_done_only_at_its_first_file_switch(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw._on_vt_file_switched()
    assert mw._reload_pending is None and mw._open_guard is None


def test_a_reload_that_fails_too_stops_without_a_second_retry(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw._on_load_failed("File missing.")                   # before mpv loaded it
    assert mw._open_retry.started == [_book_id(mw)], "no second retry"
    assert mw._open_guard is None and mw.marked_missing == []
    assert any(b and b.startswith("Failed to load") for b in mw.banners)


def test_after_a_successful_reload_a_later_failure_gets_its_own_retry(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw._reload_succeeded()
    mw._on_load_failed("File missing.")
    assert mw._open_retry.started == [_book_id(mw)] * 2


def test_a_check_that_passes_because_a_relink_landed_first_reloads_once(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path, "ok")
    mw = _mw(db, book, monkeypatch)
    mw._relinked_since_load = {_book_id(mw)}
    mw._on_load_failed("File missing.")
    assert mw._open_retry.started == [] and len(mw.reloads) == 1
    assert mw.marked_missing == []


def test_a_check_that_passes_with_no_relink_shows_the_error_and_stops(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path, "ok")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("Some mpv error")
    assert mw._open_retry.started == [] and mw.reloads == [] and mw.marked_missing == []
    assert mw._open_guard is None
    assert "Failed to load: Some mpv error." in mw.banners


def test_an_unreachable_drive_unloads_without_flagging_or_clearing_last_book(tmp_path,
                                                                            monkeypatch):
    db, loc, book = _library(tmp_path)
    shutil.rmtree(loc)
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")
    assert mw._open_retry.started == [] and mw.marked_missing == []
    assert "Library drive not available." in mw.banners
    assert ("close", 1234.5) in mw.session_recorder.events
    assert mw.current_file == "" and not mw.config.last_book_cleared


# --- Late results ----------------------------------------------------------------------------

def test_a_queued_failure_of_the_previous_book_is_ignored(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._player_book = "/previous/book"
    mw._on_load_failed("File missing.")
    assert mw._open_guard is None and mw._open_retry.started == []


def test_late_answers_are_ignored(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._pending_failed_check = {"token": 5, "book_id": _book_id(mw), "playing": True}
    mw._on_failed_open_checked(4, open_check.MISSING, "x", _book_id(mw))
    assert mw._open_retry.started == []
    mw._pending_failed_check = None
    mw._on_load_failed("File missing.")
    old = mw._open_intent["token"]
    mw._cancel_open_wait()
    mw._on_open_retry_resolved(old, _book_id(mw), None)
    assert mw.marked_missing == []


# --- The guard always comes off --------------------------------------------------------------

@pytest.mark.parametrize("exit_by", ["relinked", "not_relinked", "another_book", "timeout",
                                     "removed"])
def test_the_guard_comes_off_on_every_exit(tmp_path, monkeypatch, exit_by):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    if exit_by == "timeout":
        # The real OpenRetry, with a fake scanner whose small scan never runs.
        from PySide6.QtCore import QEventLoop, QTimer as RealTimer
        from PySide6.QtWidgets import QApplication
        from fabulor.library.open_retry import OpenRetry
        from test_open_retry import FakeScanner
        QApplication.instance() or QApplication([])
        retry = OpenRetry(FakeScanner(busy=True))
        retry.TIMEOUT_MS = 50
        retry.resolved.connect(mw._on_open_retry_resolved)
        mw._open_retry = retry
    mw._on_load_failed("File missing.")
    assert mw._open_guard is not None
    token = mw._open_intent["token"]
    if exit_by == "relinked":
        mw._on_open_retry_resolved(token, _book_id(mw), str(loc / "New"))
        mw._reload_succeeded()
    elif exit_by == "not_relinked":
        mw._on_open_retry_resolved(token, _book_id(mw), None)
    elif exit_by == "another_book":
        # What the selection does for a pick: cancel, close the session, take the guard off.
        mw._cancel_open_wait()
        mw.session_recorder.close()
        mw._release_open_guard(write=True)
        assert ("close", 1234.5) in mw.session_recorder.events
    elif exit_by == "timeout":
        loop = QEventLoop()
        RealTimer.singleShot(300, loop.quit)
        loop.exec()
    elif exit_by == "removed":
        mw._on_book_removed()
        assert mw.config.last_book_cleared
    assert mw._open_guard is None


# --- Restart and resume ----------------------------------------------------------------------

@pytest.mark.parametrize("state", ["gone", "leftover"])
def test_a_failed_restart_does_not_write_zero(tmp_path, monkeypatch, state):
    db, loc, book = _library(tmp_path, state)
    mw = _mw(db, book, monkeypatch, playing=False)
    mw.player.eof_reached = True
    mw._restart_check_token = 1
    mw._on_restart_checked(1, open_check.check_openable(db, str(book)), _book_id(mw))
    assert mw.config.positions == {}, "0 not written"
    assert mw._open_intent["kind"] == "restart"
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(loc / "New"))
    assert mw.config.positions[_book_id(mw)] == 0.0, "relinked: restarts from 0"
    assert mw.reloads[-1][1] == {"reload": True, "start_paused": False}


def test_play_during_the_wait_sets_how_the_book_comes_back(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch, playing=True)
    mw._on_load_failed("File missing.")
    assert mw._open_intent["playing"] is True
    mw.toggle_play_pause()
    assert mw._open_intent["playing"] is False
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(loc / "New"))
    assert mw.reloads[-1][1]["start_paused"] is True


def test_the_sleep_timer_during_the_wait_reloads_paused(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch, playing=True)
    mw._on_load_failed("File missing.")
    mw._on_sleep_timer_expired()
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(loc / "New"))
    assert mw.reloads[-1][1]["start_paused"] is True


@pytest.mark.parametrize("state", ["gone", "leftover", "renamed"])
def test_resume_after_a_delete_or_rename_resumes_and_looks_alongside(tmp_path, monkeypatch,
                                                                    state):
    db, loc, book = _library(tmp_path, "gone" if state == "renamed" else state)
    if state == "renamed":
        (loc / "A - One (Unabridged)").mkdir()
    mw = _mw(db, book, monkeypatch, playing=False)
    mw.player.eof_reached = False
    mw.play_pause_button = SimpleNamespace(text=lambda: "Play")
    mw.toggle_play_pause()
    assert mw.player.pause is False, "resumed"
    assert mw.scanner.start_small.called, "a small scan looks alongside"
    assert mw.current_file == str(book) and mw.marked_missing == [], "not unloaded"


# --- Review round 9 (2026-12-22) -------------------------------------------------------------

def test_the_guard_takes_the_stored_position_when_none_is_known(tmp_path, monkeypatch):
    """Pryme: the startup restore never seeded _last_saved_pos, so a failed launch load
    guarded 0.0 and wrote it over a saved 150."""
    db, _, book = _library(tmp_path, "leftover")
    mw = _mw(db, book, monkeypatch)
    mw.config.positions[_book_id(mw)] = 150.0
    mw.config.get_last_position = lambda bid: mw.config.positions.get(bid, 0.0)
    mw._last_saved_pos = 0.0
    mw._load_pos_known = False
    mw._on_load_failed("no audio files in folder")
    assert mw._open_guard["pos"] == 150.0
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), None)
    assert mw.config.positions[_book_id(mw)] == 150.0


def test_zero_is_never_written_over_a_stored_position_except_by_restart(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch)
    mw.config.positions[_book_id(mw)] = 150.0
    mw.config.get_last_position = lambda bid: mw.config.positions.get(bid, 0.0)
    mw._write_position(_book_id(mw), 0.0)
    assert mw.config.positions[_book_id(mw)] == 150.0
    mw._write_position(_book_id(mw), 0.0, allow_zero=True)
    assert mw.config.positions[_book_id(mw)] == 0.0


def test_play_during_the_failed_open_check_flips_the_intent(tmp_path, monkeypatch):
    """Pryme: resume took the shared token and cancelled the pending check; the guard then
    stayed on with no retry. Now the pending check counts as waiting."""
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch, playing=True)
    pending = []
    monkeypatch.setattr(app_mod, "run_check_async",
                        lambda db_, path, token, cb, files=True: pending.append((token, cb)))
    mw._on_load_failed("File missing.")
    mw.toggle_play_pause()                         # while the check is still running
    assert mw._pending_failed_check["playing"] is False
    token, cb = pending[0]
    cb(token, open_check.MISSING)
    assert mw._open_retry.started == [_book_id(mw)], "the retry still starts"
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(loc / "New"))
    assert mw.reloads[-1][1]["start_paused"] is True


def test_a_playing_reload_unpauses_and_resumes_the_session(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch, playing=True)
    mw.player.mp3_seek_reload_pending, mw.player._mp3_seek_was_playing = True, True
    mw.player.pause = True                         # _mp3_stop_and_load paused mpv
    mw._on_load_failed("Failed to open")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw.player.mp3_seek_reload_pending = False        # the real player clears it on load
    mw._reload_succeeded()
    assert mw.player.pause is False
    assert "resume" in mw.session_recorder.events


def test_a_paused_reload_stays_paused_without_resuming_the_session(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch, playing=False)
    mw._on_load_failed("File missing.")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw.player.pause = False
    mw._reload_succeeded()
    assert mw.player.pause is True
    assert "resume" not in mw.session_recorder.events


def test_a_second_missing_pick_not_found_unloads_the_dead_loaded_book(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    mw._on_load_failed("File missing.")            # the loaded book is waiting
    other = db.get_book(str(loc / "B - Two"))
    mw._begin_select_retry(other.path)             # a second missing pick replaces it
    assert mw._open_guard is not None, "the dead loaded book stays guarded meanwhile"
    mw._on_open_retry_resolved(mw._open_intent["token"], other.id, None)
    assert mw.marked_missing == [other.path], "only the pick is flagged"
    assert mw.current_file == "" and not mw.config.last_book_cleared
    assert ("close", 1234.5) in mw.session_recorder.events


# --- Review round 11 (2026-12-22) -------------------------------------------------------------

def _seeking_player(mw, target):
    mw.player._failed_seek_target = target
    mw.player.seeks = []
    mw.player.seek_async = lambda pos: mw.player.seeks.append(pos)
    mw.player._vt_restore_pending = None


def test_a_failed_seek_is_finished_once_the_reload_has_settled(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    _seeking_player(mw, 2500.0)
    mw._on_load_failed("Failed to open")
    assert mw.player._failed_seek_target is None, "taken by the app"
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    assert mw.config.positions[_book_id(mw)] == 1234.5, "reloads at the guarded position"
    mw.player.is_seeking = True                      # the restore's own seek in flight
    mw._reload_succeeded()
    assert mw.player.seeks == [], "waits for the restore to settle"
    mw.player.is_seeking = False
    mw._finish_failed_seek()
    assert mw.player.seeks == [2500.0]


def test_a_failed_boundary_has_no_seek_to_finish(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    _seeking_player(mw, None)
    mw._on_load_failed("Failed to open")
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw._reload_succeeded()
    assert mw.player.seeks == []


def test_a_seek_control_during_the_wait_drops_the_failed_seek(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    _seeking_player(mw, 2500.0)
    mw._on_load_failed("Failed to open")
    mw.player.save_seek_position = lambda *a, **k: False
    mw.config.get_undo_duration = lambda: 3
    mw.player.speed = 1.0
    MainWindow._trigger_undo(mw, 100.0, 130.0)       # every seek control calls this
    mw._on_open_retry_resolved(mw._open_intent["token"], _book_id(mw), str(book))
    mw._reload_succeeded()
    assert mw.player.seeks == []


def test_picking_another_book_drops_the_failed_seek(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    _seeking_player(mw, 2500.0)
    mw._on_load_failed("Failed to open")
    mw._cancel_open_wait()
    assert mw._open_intent is None and mw._finish_seek is None


def test_a_relink_that_changes_the_cover_refreshes_the_library_not_the_main_cover(
        tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch)
    mw._on_relinked_covers_changed([(str(book), "/cache/thumbnails_v2/new.jpg")])
    # Reloaded in place (2026-12-24): no evict, so no placeholder while it loads.
    mw.library_panel.reload_covers_in_place.assert_called_once_with([str(book)])
    assert not mw.library_panel.refresh_book_cover.called
    assert not mw._on_active_cover_changed.called, "no main-cover reload, no theme fade"


# --- Review round 12 (2026-12-22): the gap before a multi-file book's next file loads --------

def _in_the_gap(mw):
    """The player moved to file 1 (index and offset) but it hasn't loaded: time_pos reads
    the new offset plus the previous file's end."""
    mw.player._virtual_timeline = [{"cumulative_start": 0.0}, {"cumulative_start": 45.0}]
    mw._vt_loaded_index = 0
    mw.player._current_vt_index = 1
    mw.player.time_pos = 90.0
    mw._last_saved_pos = 44.9


def test_no_position_is_saved_in_the_gap(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch)
    _in_the_gap(mw)
    MainWindow._sync_persistence(mw, 90.0, 90.0)        # a 200 ms tick inside the gap
    mw._save_current_progress()
    assert mw.config.positions == {}
    assert mw._last_saved_pos == 44.9
    assert mw._get_current_position() == 44.9, "the session reads the last saved position"


def test_a_failure_in_the_gap_guards_the_boundary_not_the_end(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path, "gone")
    mw = _mw(db, book, monkeypatch)
    _in_the_gap(mw)
    MainWindow._sync_persistence(mw, 90.0, 90.0)        # the tick that used to save 90
    mw._on_load_failed("loading failed")
    assert mw._open_guard["pos"] == 44.9


def test_positions_are_trusted_again_once_the_file_has_loaded(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path)
    mw = _mw(db, book, monkeypatch)
    _in_the_gap(mw)
    mw._on_vt_file_switched()                            # the player: file 1 has loaded
    assert mw._position_trusted()
    mw.player.time_pos = 46.0
    assert mw._get_current_position() == 46.0
