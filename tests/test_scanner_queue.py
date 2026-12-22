"""LibraryScanner runs one scan at a time and queues the rest (folder-watch spec section 3,
"Overlap"). Through the real QThread.

- A small scan requested while any scan runs happens afterwards; several requests become one.
- A full scan (Rescan) requested during a small scan is queued, not dropped, and ends the
  small scan's settle wait so it starts promptly.
- Small scans report on their own signals, never on the full scan's finished."""
import time

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from fabulor.db import LibraryDB
from fabulor.library.scanner import LibraryScanner, ScannerWorker

from test_scanner_relink import _write_mp3


def _library(tmp_path):
    QApplication.instance() or QApplication([])
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    d = loc / "A - One"
    d.mkdir()
    _write_mp3(d / "01.mp3", 70)
    return db, loc


def _wait_for(predicate, ms=15000):
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: predicate() and loop.quit())
    poll.start(10)
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    poll.stop()
    return predicate()


def _events(scanner):
    events = []
    scanner.finished.connect(lambda n, c: events.append(("full", c)))
    scanner.small_scan_finished.connect(lambda n, c: events.append(("small", c)))
    scanner.small_scan_result.connect(lambda r: events.append(("result", None)))
    return events


def test_small_scans_requested_during_a_full_scan_run_once_afterwards(tmp_path, monkeypatch):
    db, _ = _library(tmp_path)
    real = ScannerWorker._discover

    def slow_discover(self, *a, **kw):
        time.sleep(0.4)
        return real(self, *a, **kw)

    monkeypatch.setattr(ScannerWorker, "_discover", slow_discover)
    scanner = LibraryScanner(str(db.db_path))
    events = _events(scanner)
    scanner.start()
    assert scanner.is_running() and scanner.is_full_scan_running()
    for _ in range(3):
        scanner.start_small()
    assert _wait_for(lambda: ("small", False) in events and not scanner.is_running())
    _wait_for(lambda: False, ms=300)            # nothing else may follow
    assert events == [("full", False), ("result", None), ("small", False)]


def test_a_rescan_during_a_small_scan_is_queued_and_ends_the_wait(tmp_path, monkeypatch):
    db, loc = _library(tmp_path)
    ScannerWorker(str(db.db_path)).run_scan()
    (loc / "C - Arriving").mkdir()               # recent and empty: keeps the settle waiting
    monkeypatch.setattr(ScannerWorker, "SETTLE_INTERVAL_S", 0.1)
    monkeypatch.setattr(ScannerWorker, "SETTLE_LIMIT_S", 20.0)
    scanner = LibraryScanner(str(db.db_path))
    events = _events(scanner)

    scanner.start_small()
    assert scanner.is_running() and not scanner.is_full_scan_running()
    _wait_for(lambda: False, ms=300)             # the small scan is now waiting
    start = time.monotonic()
    scanner.start(force_refresh=True)
    assert scanner.is_full_scan_running(), "a queued Rescan counts as scanning"
    assert _wait_for(lambda: ("full", False) in events and not scanner.is_running())
    assert time.monotonic() - start < 5.0, "the settle wait ended; it didn't run its 20 s"
    assert events == [("result", None), ("small", True), ("full", False)]


def test_a_full_scan_requested_during_a_full_scan_is_dropped(tmp_path, monkeypatch):
    db, _ = _library(tmp_path)
    real = ScannerWorker._discover

    def slow_discover(self, *a, **kw):
        time.sleep(0.3)
        return real(self, *a, **kw)

    monkeypatch.setattr(ScannerWorker, "_discover", slow_discover)
    scanner = LibraryScanner(str(db.db_path))
    events = _events(scanner)
    scanner.start()
    scanner.start(force_refresh=True)
    assert _wait_for(lambda: events and not scanner.is_running())
    _wait_for(lambda: False, ms=300)
    assert events == [("full", False)]
