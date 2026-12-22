"""library.open_check.check_openable and run_check_async (spec section 5.0)."""
import os
import shutil
import threading

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from fabulor.db import LibraryDB
from fabulor.library import open_check
from fabulor.library.open_check import MISSING, OK, UNREACHABLE, check_openable
from fabulor.library.scanner import ScannerWorker

from test_scanner_relink import _write_mp3


def _library(tmp_path, files=("01.mp3", "02.mp3")):
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "A - One"
    book.mkdir()
    for name in files:
        _write_mp3(book / name, 40)
    other = loc / "B - Two"                     # keeps the location non-empty
    other.mkdir()
    _write_mp3(other / "01.mp3", 70)
    ScannerWorker(str(db.db_path)).run_scan()
    return db, loc, book


def test_ok(tmp_path):
    db, _, book = _library(tmp_path)
    assert check_openable(db, str(book)) == OK


def test_folder_gone(tmp_path):
    db, _, book = _library(tmp_path)
    shutil.rmtree(book)
    assert check_openable(db, str(book)) == MISSING


def test_folder_left_behind_with_only_a_fuse_hidden_file(tmp_path):
    """Pryme's FUSE NTFS drive, 2026-12-22: the open files were renamed to .fuse_hidden…
    and the folder couldn't be removed."""
    db, _, book = _library(tmp_path)
    for f in book.iterdir():
        f.unlink()
    (book / ".fuse_hidden0000001a00000001").write_bytes(b"\x00" * 64)
    assert book.exists()
    assert check_openable(db, str(book)) == MISSING


def test_a_stored_part_of_a_multi_file_book_is_gone(tmp_path):
    db, _, book = _library(tmp_path, files=("01.mp3", "02.mp3", "03.mp3"))
    (book / "02.mp3").unlink()
    assert check_openable(db, str(book)) == MISSING
    assert check_openable(db, str(book), files=False) == OK, "the cheap check skips parts"


def test_a_book_reduced_to_one_file_is_ok_despite_stale_rows(tmp_path):
    """Pryme, 2026-12-22: Restart flagged and unloaded a playable book. Its book_files rows
    are stale (TODO.md), but Player._resolve_playlist plays a lone file without reading
    them, so they are checked only while the folder has more than one audio file."""
    db, _, book = _library(tmp_path)
    (book / "02.mp3").unlink()
    assert len(db.get_book_files(str(book))) == 2, "the stale rows are still there"
    assert check_openable(db, str(book)) == OK


def test_unreachable_location(tmp_path):
    db, loc, book = _library(tmp_path)
    shutil.rmtree(loc)
    assert check_openable(db, str(book)) == UNREACHABLE


def test_unplugged_fixed_mount_is_unreachable(tmp_path, monkeypatch):
    """An empty location on a different filesystem than recorded is an unplugged mount."""
    db, loc, book = _library(tmp_path)
    for d in list(loc.iterdir()):
        shutil.rmtree(d)
    from fabulor.library import scanner
    monkeypatch.setattr(scanner, "_fs_identity", lambda path: (99999, 0))
    assert check_openable(db, str(book)) == UNREACHABLE


def test_unlistable_location_is_unreachable(tmp_path):
    db, loc, book = _library(tmp_path)
    os.chmod(loc, 0o000)
    try:
        assert check_openable(db, str(book)) == UNREACHABLE
    finally:
        os.chmod(loc, 0o755)


def test_run_check_async_delivers_on_the_main_thread(tmp_path):
    QApplication.instance() or QApplication([])
    db, _, book = _library(tmp_path)
    got = []
    main = threading.current_thread()
    from fabulor.library.open_retry import run_check_async
    run_check_async(db, str(book), 7,
                    lambda t, r: got.append((t, r, threading.current_thread() is main)))
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: got and loop.quit())
    poll.start(10)
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    assert got == [(7, OK, True)]


def test_the_background_check_opens_no_database_connection(tmp_path, monkeypatch):
    """Pryme, 2026-12-22: _CheckTask opened LibraryDB on a pool thread on every resume,
    Restart and failed open while the main thread used the database: the SQLite 3.51.0
    deadlock pattern (CLAUDE.md). The inputs are read on the main thread now."""
    import sqlite3
    QApplication.instance() or QApplication([])
    db, _, book = _library(tmp_path, files=("01.mp3", "02.mp3", "03.mp3"))
    main = threading.get_ident()
    off_main = []
    real_connect = sqlite3.connect

    def watched_connect(*a, **kw):
        if threading.get_ident() != main:
            off_main.append(threading.current_thread().name)
        return real_connect(*a, **kw)

    monkeypatch.setattr(sqlite3, "connect", watched_connect)
    from fabulor.library.open_retry import run_check_async
    got = []
    (book / "02.mp3").unlink()                # the per-file part runs too
    run_check_async(db, str(book), 1, lambda t, r: got.append(r))
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: got and loop.quit())
    poll.start(10)
    QTimer.singleShot(5000, loop.quit)
    loop.exec()
    assert got == [MISSING]
    assert off_main == [], f"database opened off the main thread: {off_main}"
