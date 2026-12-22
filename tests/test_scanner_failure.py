"""A scan always finishes, and one bad folder can't fail the rest (2026-12-22).

Found by Pryme: one book folder with a Latin-1 (non-UTF-8) name among good folders made
apply_scan_writes raise (SQLite can't store the surrogate characters), nothing was saved,
finished was never emitted and is_running() stayed True, so no later scan could start."""
import os
from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from fabulor.db import LibraryDB
from fabulor.library.scanner import LibraryScanner, ScannerWorker
from fabulor.library_controller import LibraryController

from test_scanner_relink import _write_mp3


def _library(tmp_path, names=("A - Good One", "B - Good Two")):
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
    return db, loc, books


def test_latin1_folder_is_skipped_and_the_rest_is_saved(tmp_path):
    db, loc, good = _library(tmp_path)
    bad = os.fsencode(str(loc)) + b"/C - Caf\xe9"
    try:
        os.mkdir(bad)
    except OSError:
        pytest.skip("filesystem rejects non-UTF-8 file names")
    _write_mp3(type(loc)(os.fsdecode(bad)) / "01.mp3", 70)

    worker = ScannerWorker(str(db.db_path))
    finished, failed = [], []
    worker.finished.connect(lambda n, c: finished.append((n, c)))
    worker.failed.connect(failed.append)
    worker.run_scan()

    assert failed == []
    assert finished == [(2, False)]
    for d in good:
        assert db.get_book_id(str(d)) is not None


def test_latin1_audio_names_skip_only_that_multi_file_book(tmp_path):
    db, loc, good = _library(tmp_path)
    book = loc / "C - Three Parts"
    book.mkdir()
    try:
        for n in (b"01 caf\xe9.mp3", b"02 caf\xe9.mp3"):
            with open(os.fsencode(str(book)) + b"/" + n, "wb") as fh:
                fh.write((bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)) * 1600)
    except OSError:
        pytest.skip("filesystem rejects non-UTF-8 file names")

    finished = []
    worker = ScannerWorker(str(db.db_path))
    worker.finished.connect(lambda n, c: finished.append((n, c)))
    worker.run_scan()

    assert finished and finished[-1][1] is False
    assert db.get_book_id(str(book)) is None
    for d in good:
        assert db.get_book_id(str(d)) is not None


def _wait_for(predicate, ms=10000):
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: predicate() and loop.quit())
    poll.start(10)
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    poll.stop()
    return predicate()


def test_a_raising_scan_finishes_once_reports_failure_and_allows_another(tmp_path, monkeypatch):
    """Through LibraryScanner and its real QThread."""
    QApplication.instance() or QApplication([])
    db, _, good = _library(tmp_path)

    def boom(self, *a, **kw):
        raise RuntimeError("simulated write failure")

    monkeypatch.setattr(LibraryDB, "apply_scan_writes", boom)
    scanner = LibraryScanner(str(db.db_path))
    finished, failed = [], []
    scanner.finished.connect(lambda n, c: finished.append((n, c)))
    scanner.failed.connect(failed.append)

    scanner.start()
    assert _wait_for(lambda: finished and not scanner.is_running())
    QApplication.processEvents()
    assert len(finished) == 1 and finished[0][1] is True
    assert len(failed) == 1 and "simulated write failure" in failed[0]

    monkeypatch.undo()
    scanner.start()
    assert _wait_for(lambda: len(finished) == 2 and not scanner.is_running())
    assert finished[1][1] is False
    assert len(failed) == 1
    for d in good:
        assert db.get_book_id(str(d)) is not None


def test_controller_reports_a_failed_scan(tmp_path):
    db, _, _ = _library(tmp_path)
    ui, app = MagicMock(), MagicMock()
    app.get_current_file.return_value = ""
    controller = LibraryController(db, MagicMock(), MagicMock(), ui, app, MagicMock())

    controller._on_scan_failed("RuntimeError: simulated")
    controller._on_scan_finished(0, True)

    ui.set_scan_buttons_enabled.assert_called_with(True)
    texts = [c.kwargs.get("text", c.args[0] if c.args else None)
             for c in ui.update_status.call_args_list]
    assert "Scan failed." in texts
    assert not any(t and t.startswith("Library updated") for t in texts)
    assert controller._scan_failed is False, "cleared for the next scan"
