"""Spec 5.1 on the scan side, and the screen state (review/Spec_261222_folder_watch.md 5.0/5.1).

Real LibraryController with a mocked UI and app, real scans on temp libraries. Each delete
case runs twice: the folder gone, and left behind holding only a .fuse_hidden… file."""
import shutil
import types
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fabulor.app import MainWindow
from fabulor.db import LibraryDB
from fabulor.library.scanner import ScannerWorker
from fabulor.library_controller import LibraryController

from test_open_recovery import _delete
from test_scanner_relink import _write_mp3


def _library(tmp_path, names=("A - One", "B - Two")):
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    books = []
    for name in names:
        d = loc / name
        d.mkdir()
        _write_mp3(d / "01.mp3", 70)
        books.append(d)
    ScannerWorker(str(db.db_path)).run_scan()
    return db, loc, books


def _controller(db, current):
    ui, app = MagicMock(), MagicMock()
    app.get_current_file.return_value = current
    scanner = MagicMock()
    scanner.is_full_scan_running.return_value = False
    return LibraryController(db, MagicMock(), scanner, ui, app, MagicMock()), ui, app


@pytest.mark.parametrize("state", ["gone", "leftover"])
def test_a_rescan_flags_the_playing_book_and_does_not_unload_it(tmp_path, state):
    db, _, books = _library(tmp_path)
    playing = str(books[0])
    _delete(books[0], state)
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    assert db.is_book_missing(playing)

    controller, ui, app = _controller(db, playing)
    controller._on_scan_finished(2, False)
    assert not app.on_book_removed.called, "plays on until its next file open fails"
    assert not app.load_cover_art.called, "no cover reload for a missing loaded book"


def test_an_excluded_playing_book_still_unloads_on_rescan(tmp_path):
    db, _, books = _library(tmp_path)
    db.set_book_excluded(str(books[0]), True)
    controller, ui, app = _controller(db, str(books[0]))
    controller._on_scan_finished(2, False)
    assert app.on_book_removed.called


@pytest.mark.parametrize("state", ["gone", "leftover"])
def test_a_small_scan_flags_only_a_gone_folder_and_never_unloads(tmp_path, state):
    """A left-behind folder is known and never opened by the small scan, so the book stays
    until a Rescan or an open attempt (accepted, spec 5.1). The small scan has no unload
    path at all."""
    db, _, books = _library(tmp_path)
    _delete(books[0], state)
    worker = ScannerWorker(str(db.db_path))
    results = []
    worker.result.connect(results.append)
    worker.run_small_scan()
    if state == "gone":
        assert db.is_book_missing(str(books[0]))
        assert results[0]["flagged"] == [str(books[0])]
    else:
        assert not db.is_book_missing(str(books[0]))
        assert results[0]["flagged"] == []


def test_the_only_visible_book_flagged_while_loaded_keeps_its_controls(tmp_path):
    db, _, books = _library(tmp_path, names=("A - One",))
    db.mark_books_missing([str(books[0])])
    assert db.get_visible_book_count() == 0
    controller, ui, app = _controller(db, str(books[0]))
    state = controller.apply_current_state()
    assert state["mode"] != "empty"
    assert ui.set_visible.call_args_list[-1].args == (True,)
    assert not any(c.args == (False,) for c in ui.set_visible.call_args_list)


def test_with_nothing_loaded_the_empty_state_still_shows(tmp_path):
    db, _, books = _library(tmp_path, names=("A - One",))
    db.mark_books_missing([str(books[0])])
    controller, ui, app = _controller(db, "")
    assert controller.apply_current_state()["mode"] == "empty"


def test_a_small_scan_refresh_waits_for_animations_and_panels(monkeypatch):
    import fabulor.app as app_mod
    queued = []
    monkeypatch.setattr(app_mod, "QTimer",
                        SimpleNamespace(singleShot=lambda ms, fn: queued.append(fn)))
    mw = MagicMock()
    for name in ("_on_small_scan_result", "_refresh_when_settled", "_restore_flow_pending"):
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw._settled_refresh_pending = False
    mw._restored_path = None                 # no launch restore waiting (spec 5.2)
    mw._launch_restore_path = None
    mw.change_check.is_active = lambda: False   # no launch change check running
    mw._settled_since = 0.0
    busy = [True]
    library_open = [False]
    mw.library_panel._preload_paused = lambda: busy[0]
    mw.library_panel.isVisible = lambda: library_open[0]

    mw._on_small_scan_result({"relinked": [], "inserted": [], "reread": [], "flagged": ["/x"]})
    mw._on_small_scan_result({"relinked": [], "inserted": ["/y"], "reread": [], "flagged": []})
    assert not mw.library_panel.refresh.called and len(queued) == 1, "waits, coalesced"
    busy[0] = False
    library_open[0] = True
    queued.pop()()
    assert not mw.library_panel.refresh.called and len(queued) == 1, \
        "and waits while the Library is open"
    library_open[0] = False
    queued.pop()()
    assert mw.library_panel.refresh.called and mw.library_controller.apply_current_state.called


def test_a_small_scan_that_changed_nothing_refreshes_nothing():
    mw = MagicMock()
    mw._on_small_scan_result = types.MethodType(MainWindow._on_small_scan_result, mw)
    mw._settled_refresh_pending = False
    mw._on_small_scan_result({"relinked": [], "inserted": [], "reread": [], "flagged": [],
                              "held": ["/h"], "unsettled": ["/u"]})
    assert not mw._refresh_when_settled.called
