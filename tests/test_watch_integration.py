"""The real FolderWatcher driving the real LibraryScanner in a Qt event loop, on temp
folders, with the watcher's timings shrunk (folder-watch spec 5.3)."""
import shutil
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from fabulor.db import LibraryDB
from fabulor.library import folder_watch as fw
from fabulor.library.scanner import LibraryScanner, ScannerWorker

from test_scanner_relink import _write_mp3


def _spin(seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        loop = QEventLoop()
        QTimer.singleShot(20, loop.quit)
        loop.exec()
        if until is not None and until():
            return True
    return until() if until is not None else None


@pytest.fixture
def watched(tmp_path, monkeypatch):
    """(db, loc, scanner, watcher, results), the scanner's small-scan results fed to the
    watcher as the app will. Snapshots every 0.3 s; re-check polled every 0.3 s."""
    QCoreApplication.instance() or QApplication([])
    for name, value in (("SNAPSHOT_FAST_S", 0.3), ("SNAPSHOT_SLOW_S", 0.3),
                        ("CONFIRM_S", 0.3), ("IDLE_POLL_S", 0.3), ("DEBOUNCE_S", 0.2)):
        monkeypatch.setattr(fw, name, value)
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    scanner = LibraryScanner(str(db.db_path))
    watcher = fw.FolderWatcher(scanner, ScannerWorker.AUDIO_EXTS)
    results, rereads = [], []
    scanner.small_scan_result.connect(results.append)
    scanner.small_scan_result.connect(watcher.on_scan_result)
    watcher.reread_requested.connect(rereads.append)
    yield db, loc, scanner, watcher, results, rereads
    watcher.stop()
    scanner.stop()
    _spin(1, until=lambda: not scanner.is_running())


def test_a_flagged_book_coming_back_as_a_copy_waits_and_is_re_checked(watched, tmp_path):
    """Pryme's run: book flagged, folder recreated, one file, a 4 s pause, a second file.
    The library stayed at the first file, and nothing re-checked it."""
    db, loc, scanner, watcher, results, rereads = watched
    book = loc / "A - Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 30)
    _write_mp3(book / "02.mp3", 30)
    ScannerWorker(str(db.db_path)).run_scan()
    shutil.move(str(book), str(tmp_path / "away"))
    db.mark_books_missing([str(book)])
    watcher.start([str(loc)], held=False)
    book.mkdir()
    _write_mp3(book / "01.mp3", 30)                     # a fresh copy: new mtimes
    assert _spin(10, until=lambda: any(r.get("reread") for r in results)), results
    reread_at = next(i for i, r in enumerate(results) if r.get("reread"))
    assert any(r.get("unsettled") == [str(book)] for r in results[:reread_at]), \
        "reported unsettled before it was read"
    assert str(book) in watcher.core._rechecks
    _spin(1.0)                                          # the copy pauses
    _write_mp3(book / "02.mp3", 30)
    assert _spin(10, until=lambda: rereads), "the re-check saw the second file"
    assert rereads[-1] == [str(book)]
