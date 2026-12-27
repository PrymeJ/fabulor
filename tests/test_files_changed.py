"""A book whose files change keeps its listener in the same file at the same offset
(review/Spec_261222_folder_watch.md 5.3, correction 1).

Scan side: real scans on temp libraries; the saved position is converted in the DB (inside
the scan's transaction) and in config (after the commit), each from its own value.
App side: the real MainWindow methods on the stand-in from test_open_recovery."""
import types
from unittest.mock import MagicMock

import pytest

from fabulor.app import MainWindow
from fabulor.config import Config
from fabulor.db import LibraryDB
from fabulor.library.scanner import ScannerWorker

from test_open_recovery import _mw
from test_scanner_relink import _write_mp3

APP = ["_player_layout", "_files_differ_from_player", "_in_stored_layout", "_on_files_changed",
       "_adopt_new_files", "_check_loaded_files", "_eof_files_reload"]


def _book(tmp_path, files):
    """A library with one book holding ``files`` {name: seconds}, scanned."""
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    d = loc / "A - Book"
    d.mkdir()
    for name, secs in files.items():
        _write_mp3(d / name, secs)
    ScannerWorker(str(db.db_path)).run_scan()
    return db, d


def _rescan(db):
    worker = ScannerWorker(str(db.db_path), force_refresh=True)
    got = []
    worker.files_changed.connect(got.append)
    worker.run_scan()
    return got


def _saved(db, d, db_pos, config_pos):
    book_id = db.get_book_id(str(d))
    db.update_progress(str(d), db_pos)
    Config().set_last_position(book_id, config_pos)
    return book_id


# --- the scan -------------------------------------------------------------------------------

def test_a_file_added_before_a_single_file_book_keeps_file_and_offset(tmp_path):
    """Pryme's case on an unloaded book: 02.mp3 alone, then 01.mp3 arrives. The books row
    doesn't know the old file's name; the one new file of the old length is it."""
    db, d = _book(tmp_path, {"02.mp3": 60})
    book_id = _saved(db, d, 30.0, 25.0)
    _write_mp3(d / "01.mp3", 20)
    got = _rescan(db)
    first = db.get_book_files(str(d))[0]["duration_ms"] / 1000
    assert db.get_book(str(d)).progress == pytest.approx(first + 30.0, abs=0.05)
    assert Config().get_last_position(book_id) == pytest.approx(first + 25.0, abs=0.05), \
        "config converted from its own value"
    assert [c[0] for c in got[0]] == [book_id]


def test_a_file_added_before_the_playing_one_of_a_multi_file_book(tmp_path):
    db, d = _book(tmp_path, {"02.mp3": 40, "03.mp3": 40})
    rows = db.get_book_files(str(d))
    in_03 = rows[1]["cumulative_start_ms"] / 1000 + 10.0
    _saved(db, d, in_03, in_03)
    _write_mp3(d / "01.mp3", 20)
    _rescan(db)
    rows = db.get_book_files(str(d))
    assert [r["file_path"].rsplit("/", 1)[1] for r in rows] == ["01.mp3", "02.mp3", "03.mp3"]
    assert db.get_book(str(d)).progress == pytest.approx(
        rows[2]["cumulative_start_ms"] / 1000 + 10.0, abs=0.05)


def test_a_book_down_to_one_file_loses_its_rows_and_keeps_its_place(tmp_path):
    db, d = _book(tmp_path, {"01.mp3": 40, "02.mp3": 40})
    rows = db.get_book_files(str(d))
    _saved(db, d, rows[1]["cumulative_start_ms"] / 1000 + 10.0, 0.0)
    (d / "01.mp3").unlink()
    _rescan(db)
    assert db.get_book_files(str(d)) == [], "else the player would play the old list"
    assert db.get_book(str(d)).progress == pytest.approx(10.0, abs=0.05)


@pytest.mark.parametrize("case", ["renamed", "one_file", "stale_rows"])
def test_no_name_match_never_resets_a_position(tmp_path, case):
    """Pryme, 2026-12-23: three 60 s files saved at 130 s, then a Rescan, gave 0.0 when the
    files were renamed in place, replaced by one file, or (a book converted earlier) when
    stale rows of the old files were still in the DB."""
    db, d = _book(tmp_path, {"01.mp3": 60, "02.mp3": 60, "03.mp3": 60})
    if case == "renamed":
        for i in (1, 2, 3):
            (d / f"0{i}.mp3").rename(d / f"Part {i}.mp3")
    else:
        rows = db.get_book_files(str(d))
        for i in (1, 2, 3):
            (d / f"0{i}.mp3").unlink()
        _write_mp3(d / "Book.mp3", 180)
        if case == "stale_rows":
            # The book as an earlier scan left it: one file, the three old rows kept.
            ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
            db.upsert_book_files(str(d), rows)
    book_id = _saved(db, d, 130.0, 130.0)
    _rescan(db)
    assert db.get_book(str(d)).progress == pytest.approx(130.0)
    assert Config().get_last_position(book_id) == pytest.approx(130.0)


def test_an_unstarted_book_stays_unstarted(tmp_path):
    db, d = _book(tmp_path, {"02.mp3": 60})
    book_id = db.get_book_id(str(d))
    _write_mp3(d / "01.mp3", 20)
    _rescan(db)
    assert not db.get_book(str(d)).progress
    assert Config().get_last_position(book_id) == 0.0


def test_unchanged_files_convert_nothing(tmp_path):
    db, d = _book(tmp_path, {"01.mp3": 40, "02.mp3": 40})
    book_id = _saved(db, d, 50.0, 45.0)
    assert _rescan(db) == []
    assert db.get_book(str(d)).progress == pytest.approx(50.0)
    assert Config().get_last_position(book_id) == pytest.approx(45.0)


# --- the loaded book ------------------------------------------------------------------------

def _loaded(tmp_path, monkeypatch, playing=True):
    """The loaded single-file book 02.mp3 (60 s) at 30 s; then 01.mp3 (20 s) is added and a
    Rescan commits. Returns (mw, db, d, changes); files_changed not yet delivered."""
    db, d = _book(tmp_path, {"02.mp3": 60})
    mw = _mw(db, d, monkeypatch, playing=playing)
    for name in APP:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    target = str(d / "02.mp3")
    mw.player.__dict__.update(_play_target=target, duration=60.0, time_pos=30.0,
                              _logical_pos=30.0, _cached_time_pos=30.0)
    mw._last_saved_pos = 30.0
    _write_mp3(d / "01.mp3", 20)
    changes = _rescan(db)[0]
    mw._current_book = db.get_book(str(d))
    first = db.get_book_files(str(d))[0]["duration_ms"] / 1000
    return mw, db, d, changes, first


@pytest.mark.parametrize("playing", [True, False])
def test_the_loaded_book_is_reloaded_in_the_same_file_at_the_same_offset(tmp_path, monkeypatch,
                                                                        playing):
    mw, db, d, changes, first = _loaded(tmp_path, monkeypatch, playing)
    mw._on_files_changed(changes)
    book_id = mw._current_book.id
    assert mw.reloads == [(str(d), {"reload": True, "start_paused": not playing})]
    assert mw._open_guard["pos"] == pytest.approx(first + 30.0, abs=0.05)
    assert mw.config.positions[book_id] == pytest.approx(first + 30.0, abs=0.05)
    assert db.get_book(str(d)).progress == pytest.approx(first + 30.0, abs=0.05)
    # Until the reload has loaded, the 200 ms tick writes nothing in the old files' seconds.
    mw.config.positions.clear()
    MainWindow._sync_persistence(mw, 31.0, 60.0)
    mw._save_current_progress()
    assert mw.config.positions == {}


def test_quitting_before_files_changed_saves_in_the_new_files(tmp_path, monkeypatch):
    """Pryme's point 6: the scan committed, files_changed never arrives (the app quits), and
    closeEvent's save would write 30 s of the old single file into the new two-file book."""
    mw, db, d, _changes, first = _loaded(tmp_path, monkeypatch)
    mw._save_current_progress()
    assert mw.config.positions[mw._current_book.id] == pytest.approx(first + 30.0, abs=0.05)
    assert db.get_book(str(d)).progress == pytest.approx(first + 30.0, abs=0.05)


def test_the_end_of_the_old_files_is_not_a_finish(tmp_path, monkeypatch):
    """The player reaches its old end: the stored list differs, so it reloads where the next
    file begins, once; a second end with the same list finishes normally."""
    db, d = _book(tmp_path, {"01.mp3": 40})
    mw = _mw(db, d, monkeypatch)
    for name in APP:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw.player.__dict__.update(_play_target=str(d / "01.mp3"), duration=40.0, time_pos=40.0)
    _write_mp3(d / "02.mp3", 40)
    _rescan(db)
    mw._current_book = db.get_book(str(d))
    assert mw._eof_files_reload() is True, "no finish at the old end"
    assert len(mw.reloads) == 1
    start_02 = db.get_book_files(str(d))[1]["cumulative_start_ms"] / 1000
    assert mw._open_guard["pos"] == pytest.approx(start_02, abs=0.05)
    assert mw._eof_files_reload() is True, "the reload is still on its way"
    mw._reload_pending = None                       # loaded, but still the old list (stand-in)
    assert mw._eof_files_reload() is False, "at most one reload per change"
    assert len(mw.reloads) == 1


def test_lengths_alone_never_hold_a_finish(tmp_path, monkeypatch):
    """A single file measured differently by the scanner and mpv: no reload, it finishes."""
    db, d = _book(tmp_path, {"01.mp3": 40})
    mw = _mw(db, d, monkeypatch)
    for name in APP:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw.player.__dict__.update(_play_target=str(d / "01.mp3"), duration=43.0, time_pos=43.0)
    assert mw._eof_files_reload() is False
    assert mw.reloads == []


# --- quitting -------------------------------------------------------------------------------

class _Hung(Exception):
    pass


def _quitting(tmp_path, monkeypatch, on_wait):
    """The loaded single-file book 02.mp3 (60 s) at 30 s, and a scanner whose thread is
    still running at quit; ``on_wait(mw)`` runs where closeEvent waits for it."""
    db, d = _book(tmp_path, {"02.mp3": 60})
    mw = _mw(db, d, monkeypatch)
    for name in APP + ["_close_resave_state", "_resave_after_scan"]:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw.player.__dict__.update(_play_target=str(d / "02.mp3"), duration=60.0, time_pos=30.0,
                              _logical_pos=30.0, _cached_time_pos=30.0)
    mw.config.set_volume = mw.config.set_last_book_id = lambda *a: None
    mw.session_recorder.clear_checkpoint = lambda: mw.session_recorder.events.append("clear")
    thread = types.SimpleNamespace(isRunning=lambda: True, quit=lambda: None,
                                   wait=lambda: on_wait(mw))
    mw.scanner = types.SimpleNamespace(stop=lambda: None, _worker_thread=thread)
    return mw, db, d


def test_a_hung_scanner_never_stops_the_save(tmp_path, monkeypatch):
    """Pryme: if the drive hangs, waiting for the scanner never ends, so everything is
    saved before that wait."""
    seen = {}

    def hang(mw):
        seen["positions"] = dict(mw.config.positions)
        seen["events"] = list(mw.session_recorder.events)
        raise _Hung                              # stands in for a wait that never returns

    mw, db, d = _quitting(tmp_path, monkeypatch, hang)
    book_id = mw._current_book.id
    with pytest.raises(_Hung):
        MainWindow.closeEvent(mw, MagicMock())
    assert seen["positions"][book_id] == pytest.approx(30.0)
    assert db.get_book(str(d)).progress == pytest.approx(30.0)
    assert ("close", 30.0) in seen["events"] and "clear" in seen["events"]


def test_files_changed_while_quitting_are_saved_again(tmp_path, monkeypatch):
    """A Rescan adds 01.mp3 (20 s) while closeEvent waits, and the first save (30 s of the
    old single file) lands after its commit: the second save converts it to 01's length
    plus 30."""
    def rescan_then_late_save(mw):
        from pathlib import Path
        _write_mp3(Path(mw.current_file) / "01.mp3", 20)
        _rescan(mw.db)
        mw._write_position(mw._current_book.id, 30.0)

    mw, db, d = _quitting(tmp_path, monkeypatch, rescan_then_late_save)
    book_id = mw._current_book.id
    MainWindow.closeEvent(mw, MagicMock())
    first = db.get_book_files(str(d))[0]["duration_ms"] / 1000
    assert mw.config.positions[book_id] == pytest.approx(first + 30.0, abs=0.05)
    assert db.get_book(str(d)).progress == pytest.approx(first + 30.0, abs=0.05)


def test_nothing_is_saved_again_when_the_files_did_not_change(tmp_path, monkeypatch):
    mw, db, d = _quitting(tmp_path, monkeypatch, lambda mw: None)
    mw._write_position = MagicMock(side_effect=mw._write_position)
    MainWindow.closeEvent(mw, MagicMock())
    assert mw._write_position.call_count == 0
    assert db.get_book(str(d)).progress == pytest.approx(30.0)
