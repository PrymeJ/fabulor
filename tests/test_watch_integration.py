"""The real FolderWatcher driving the real LibraryScanner in a Qt event loop, on temp
folders, with the watcher's timings shrunk (folder-watch spec 5.3)."""
import shutil
import time

import pytest
import shiboken6
from PySide6.QtCore import QCoreApplication, QEventLoop, QThreadPool, QTimer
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
    watcher = fw.FolderWatcher(scanner, ScannerWorker.AUDIO_EXTS,
                               missing=db.get_missing_book_paths)
    results, rereads = [], []
    scanner.small_scan_result.connect(results.append)
    scanner.small_scan_result.connect(watcher.on_scan_result)
    watcher.reread_requested.connect(rereads.append)
    scanner.small_scan_failed.connect(watcher.on_scan_failed)
    yield db, loc, scanner, watcher, results, rereads
    watcher.stop()
    scanner.stop()
    _spin(1, until=lambda: not scanner.is_running())
    # Deleted here, on the main thread. Left to Python, the watcher (in a reference cycle
    # through its core) is collected later on whatever thread runs the collector, and its
    # QFileSystemWatcher's socket notifier deleted off the main thread crashed a later test
    # in QSocketNotifier::setEnabled (core dump, 2026-12-23). In the app it has a parent.
    QThreadPool.globalInstance().waitForDone(2000)
    shiboken6.delete(watcher)
    shiboken6.delete(scanner)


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
    assert _spin(10, until=lambda: len(db.get_book_files(str(book))) == 2), \
        "the scanner re-read it with both files"
    assert _spin(5, until=lambda: watcher.core._reread_sent == {}), "answered after the DB write"


def _flagged_and_away(db, loc, tmp_path):
    book = loc / "A - Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 30)
    _write_mp3(book / "02.mp3", 30)
    ScannerWorker(str(db.db_path)).run_scan()
    shutil.move(str(book), str(tmp_path / "away"))
    db.mark_books_missing([str(book)])
    return book


def _arrive(folder, name):
    """One file as Dolphin writes it: under a temporary name, then renamed."""
    part = folder / (name + ".part")
    _write_mp3(part, 30)
    _spin(0.4)
    part.rename(folder / name)


@pytest.mark.parametrize("first", ["empty", "part", "cover"])
@pytest.mark.parametrize("at_launch", [False, True])
def test_a_flagged_book_whose_folder_comes_back_before_its_audio(watched, tmp_path, first,
                                                                 at_launch):
    """Pryme, 2026-12-28: a flagged book copied back from another drive stayed missing until
    a Rescan. Its folder appeared before its audio, the root's scan said nothing about it, and
    nothing written inside the folder touches the watched root."""
    db, loc, scanner, watcher, results, rereads = watched
    book = _flagged_and_away(db, loc, tmp_path)
    duration = db.get_book(str(book)).duration

    def begin():
        book.mkdir()
        if first == "part":
            _write_mp3(book / "01.mp3.part", 30)
        elif first == "cover":
            (book / "cover.jpg").write_bytes(b"x" * 100)

    if at_launch:                       # the copy began before Fabulor started
        begin()
        watcher.start([str(loc)], held=True)
        scanner.start_small(wait=False)
        assert _spin(5, until=lambda: results)
        watcher.release()
    else:
        watcher.start([str(loc)], held=False)
        begin()
    _spin(4)
    assert db.is_book_missing(str(book)), "no audio yet: still flagged (spec 3.1)"
    assert db.get_book(str(book)).duration == duration
    assert not any(r["reread"] or r["unflagged"] for r in results)
    if first == "part":
        (book / "01.mp3.part").rename(book / "01.mp3")
    else:
        _arrive(book, "01.mp3")
    _arrive(book, "02.mp3")
    assert _spin(10, until=lambda: not db.is_book_missing(str(book))), \
        [(r["unsettled"], r["reread"]) for r in results]
    assert _spin(10, until=lambda: len(db.get_book_files(str(book))) == 2)



@pytest.mark.parametrize("flagged", ["running", "earlier"])
@pytest.mark.parametrize("cover_first", [False, True])
def test_files_copied_back_into_a_missing_books_leftover_folder(watched, tmp_path, monkeypatch,
                                                                flagged, cover_first):
    """The folder never left the location (a .fuse_hidden file kept it), so its root never
    changes. Flagged while running, or in an earlier run; last changed long ago."""
    from fabulor.library import scanner as sc
    db, loc, scanner, watcher, results, rereads = watched
    book = _flagged_and_away(db, loc, tmp_path)
    book.mkdir()
    (book / ".fuse_hidden0000001a00000001").write_bytes(b"x" * 64)
    db.set_book_missing(str(book), flagged == "earlier")
    with monkeypatch.context() as m:                    # ctime can't be set back
        real = sc.last_change
        for mod in (sc, fw):
            m.setattr(mod, "last_change", lambda p: real(p) - 7200)
        watcher.start([str(loc)], held=True)
        scanner.start_small(wait=False)
        assert _spin(5, until=lambda: results)
        watcher.release()
        if flagged == "running":
            db.set_book_missing(str(book), True)
            watcher.sync_missing()
        assert _spin(5, until=lambda: str(book) in watcher.core._missing)
        _spin(0.5)
    assert str(book) not in watcher.core._tracks
    if cover_first:
        (book / "cover.jpg").write_bytes(b"x" * 100)
        _spin(2)
        assert db.is_book_missing(str(book))
    _arrive(book, "01.mp3")
    _arrive(book, "02.mp3")
    assert _spin(10, until=lambda: not db.is_book_missing(str(book))), results
    assert _spin(10, until=lambda: len(db.get_book_files(str(book))) == 2)
    assert _spin(5, until=lambda: watcher.core._missing == {})


def _slow_listing(monkeypatch, seconds, times=1):
    """The next ``times`` small scans list their locations ``seconds`` late."""
    real = ScannerWorker._list_locations
    left = [times]

    def slow(self, *a, **kw):
        if left[0] > 0:
            left[0] -= 1
            time.sleep(seconds)
        return real(self, *a, **kw)

    monkeypatch.setattr(ScannerWorker, "_list_locations", slow)


def test_an_insert_request_dropped_by_stop_is_made_again(watched, monkeypatch):
    """Pryme, 2026-12-23: scanner.stop() clears the queued request, no result ever comes,
    and the folder stayed awaiting for good."""
    db, loc, scanner, watcher, results, rereads = watched
    watcher.start([str(loc)], held=False)
    book = loc / "A - Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 30)
    # The root event's scan reports it unsettled; once it holds still the watcher asks to
    # insert it. Make that request wait behind a slow scan, then drop the queue.
    assert _spin(5, until=lambda: watcher.core._tracks.get(str(book)) is not None
                 and not scanner.is_running())
    other = loc.parent / "other"                                # a scan that never
    other.mkdir()                                               # mentions the book
    db.add_scan_location(str(other))
    _slow_listing(monkeypatch, 3.0)
    scanner.start_small(locations=[str(other)], wait=False)
    assert _spin(5, until=lambda: scanner._queued_small is not None
                 and str(book) in scanner._queued_small["ready"])
    scanner.stop()                                              # the queue is cleared
    assert _spin(10, until=lambda: db.get_book(str(book)) is not None), \
        [r.get("request") for r in results]


def test_a_failed_scan_is_asked_again(watched, monkeypatch):
    db, loc, scanner, watcher, results, rereads = watched
    real = ScannerWorker._ready_now
    failed = []

    def fail_once(self, *a, **kw):
        if self._ready and not failed:
            failed.append(1)
            raise RuntimeError("a disk error")
        return real(self, *a, **kw)

    monkeypatch.setattr(ScannerWorker, "_ready_now", fail_once)
    watcher.start([str(loc)], held=False)
    book = loc / "A - Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 30)
    assert _spin(10, until=lambda: db.get_book(str(book)) is not None)
    assert failed == [1]
