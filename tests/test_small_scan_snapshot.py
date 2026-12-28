"""Folder-watch spec 5.3, order of work items 2 and 3: the finished rule (Pryme: two snapshots
about 5 s apart are the same, over every file), temporary and abandoned files, books kept
pending, the watcher's no-wait scan, and the merged small-scan queue.

Real extraction (real MP3 frames); timing constants shrunk per test."""
import os
import time

import pytest
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from fabulor.db import LibraryDB
from fabulor.library import scanner as scanner_mod
from fabulor.library.scanner import (LibraryScanner, ScannerWorker, content_sig,
                                     folder_snapshot, is_temporary_name, last_change,
                                     merge_small_requests)

from test_scanner_relink import _write_mp3
from test_small_scan import _library, _small

AUDIO = ScannerWorker.AUDIO_EXTS


def _results(worker):
    got = []
    worker.result.connect(got.append)
    return got


def _new_folder(loc, name, parts=("01.mp3",)):
    d = loc / name
    d.mkdir()
    for p in parts:
        _write_mp3(d / p, 40)
    return d


# --- the snapshot -----------------------------------------------------------------------

def test_the_snapshot_sees_any_file_the_fingerprint_ignores(tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    (d / "notes.txt").write_text("a")
    before_snap = folder_snapshot(d, AUDIO)[1]
    before_sig = content_sig(list(d.iterdir()), AUDIO)
    (d / "notes.txt").write_text("ab")
    assert folder_snapshot(d, AUDIO)[1] != before_snap
    assert content_sig(list(d.iterdir()), AUDIO) == before_sig, "the fingerprint can't see it"


def test_a_next_file_under_a_temporary_name_is_unfinished(tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    (d / "02.mp3.part").write_bytes(b"\0" * 1000)
    has_audio, _, unfinished = folder_snapshot(d, AUDIO)
    assert has_audio and unfinished


def test_an_abandoned_temporary_file_no_longer_holds_the_folder(tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    part = d / "02.mp3.part"
    part.write_bytes(b"\0" * 1000)
    old = time.time() - scanner_mod.ABANDONED_TEMP_S - 5
    os.utime(part, (old, old))
    assert folder_snapshot(d, AUDIO)[2] is False


def test_fuse_hidden_files_are_ignored(tmp_path):
    d = tmp_path / "book"
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    before = folder_snapshot(d, AUDIO)
    (d / ".fuse_hidden0000001a00000001").write_bytes(b"\0" * 64)
    assert folder_snapshot(d, AUDIO) == before


def test_temporary_names():
    for name in ("02.mp3.part", "x.crdownload", "a.TMP", "b.partial", "c.download",
                 "d.filepart", "e.!qB", "f.opdownload", ".02.mp3.Ab12Cd"):
        assert is_temporary_name(name), name
    # Fabricator's "._fab_tmp_" files and macOS "._" partners are hidden, not temporary
    # (is_hidden_name), so an abandoned one never holds a folder back for 10 minutes.
    for name in ("02.mp3", "cover.jpg", ".fuse_hidden0000001a00000001", "partial.mp3",
                 "_fab_tmp_1.m4b", "._fab_tmp_1782477747930.m4b", "._01.mp3"):
        assert not is_temporary_name(name), name


def test_hidden_names():
    for name in (".Trash-1000", "._01.mp3", ".02.mp3.Ab12Cd", "._fab_tmp_1.m4b",
                 ".DS_Store", ".covers"):
        assert scanner_mod.is_hidden_name(name), name
    for name in ("_Drafts", "_fab_tmp_1.m4b", "01.mp3", "a.mp3"):
        assert not scanner_mod.is_hidden_name(name), name


# --- the waiting small scan (failed-open retry, launch) ---------------------------------

def test_a_book_with_its_next_file_under_a_temporary_name_waits(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Copying")
    (d / "02.mp3.part").write_bytes(b"\0" * 1000)        # still there, not changing
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [str(d)] and got[0]["inserted"] == []
    assert db.get_book(str(d)) is None
    (d / "02.mp3.part").unlink()
    _write_mp3(d / "02.mp3", 40)                          # the rename into place
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["inserted"] == [str(d)]
    assert len(db.get_book_files(str(d))) == 2


def test_an_abandoned_temporary_file_lets_the_book_in(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Cancelled Copy")
    part = d / "02.mp3.part"
    part.write_bytes(b"\0" * 1000)
    old = time.time() - scanner_mod.ABANDONED_TEMP_S - 5
    os.utime(part, (old, old))
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["inserted"] == [str(d)]


def test_a_change_to_a_file_of_any_type_keeps_the_folder_settling(tmp_path):
    """A non-audio file still growing (the fingerprint ignores it) holds the folder."""
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Growing")
    log = d / "copy.log"
    worker = _small(db, interval=0.1, limit=0.6)
    got = _results(worker)
    stop = time.monotonic() + 1.0

    real_state = ScannerWorker._folder_state

    def growing(self, folder):
        if time.monotonic() < stop:
            with open(log, "a") as fh:
                fh.write("x")
        return real_state(self, folder)

    worker._folder_state = growing.__get__(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [str(d)] and got[0]["inserted"] == []


def test_audio_that_cant_be_read_is_kept_pending(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = loc / "C - Broken"
    d.mkdir()
    (d / "01.mp3").write_bytes(os.urandom(4000))
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["pending"] == [str(d)] and got[0]["inserted"] == []
    assert db.get_book(str(d)) is None


def _part_broken(loc, name):
    """A finished 3-file book whose middle file can't be read."""
    d = loc / name
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    (d / "02.mp3").write_bytes(os.urandom(4000))
    _write_mp3(d / "03.mp3", 40)
    return d


def test_a_book_with_one_bad_file_waits_while_it_may_still_be_copying(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _part_broken(loc, "C - One bad file")
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["pending"] == [str(d)] and db.get_book(str(d)) is None


def test_a_book_with_one_bad_file_goes_in_once_it_has_held_still(tmp_path, monkeypatch):
    """Pryme: a finished book with one unreadable MP3 must not be dropped after the hour; it
    goes in as a Rescan would, once unchanged for 10 minutes (shortened here)."""
    db, loc, _ = _library(tmp_path)
    d = _part_broken(loc, "C - One bad file")
    monkeypatch.setattr(ScannerWorker, "UNREADABLE_QUIET_S", 0.3)
    time.sleep(0.4)
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["inserted"] == [str(d)] and got[0]["pending"] == []
    assert db.get_book(str(d)).duration > 0


def test_a_book_with_no_readable_audio_stays_out_however_long_it_waits(tmp_path, monkeypatch):
    db, loc, _ = _library(tmp_path)
    d = loc / "C - Broken"
    d.mkdir()
    (d / "01.mp3").write_bytes(os.urandom(4000))
    monkeypatch.setattr(ScannerWorker, "UNREADABLE_QUIET_S", 0.3)
    time.sleep(0.4)
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["pending"] == [str(d)] and db.get_book(str(d)) is None


def test_a_copied_file_with_an_old_mtime_counts_as_a_recent_change(tmp_path):
    """A copy keeps the source's mtime (Dolphin, cp -p); ctime says when it was written."""
    d = tmp_path / "book"
    d.mkdir()
    f = d / "01.mp3"
    f.write_bytes(b"x")
    os.utime(f, (0, 0))
    os.utime(d, (0, 0))
    assert time.time() - last_change(d) < 60


# --- the watcher's scan (wait=False) ------------------------------------------------------

def test_a_ready_folder_goes_in_without_waiting(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Ready")
    snap = folder_snapshot(d, AUDIO)[1]
    worker = _small(db, interval=5.0, limit=30.0, ready={str(d): snap}, wait=False)
    got = _results(worker)
    t = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - t < 2.0, "no settle wait"
    assert got[0]["inserted"] == [str(d)]


def test_a_folder_not_passed_as_ready_is_reported_not_waited_for(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Unknown")
    worker = _small(db, interval=5.0, limit=30.0, wait=False)
    got = _results(worker)
    t = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - t < 2.0
    assert got[0]["unsettled"] == [str(d)] and got[0]["inserted"] == []
    assert got[0]["snapshots"][str(d)] == folder_snapshot(d, AUDIO)[1]


def test_a_ready_folder_that_changed_since_is_not_inserted(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Changed")
    snap = folder_snapshot(d, AUDIO)[1]
    _write_mp3(d / "02.mp3", 40)
    worker = _small(db, ready={str(d): snap}, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [str(d)] and got[0]["inserted"] == []


def test_an_old_folder_without_audio_is_not_reported(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = loc / "Scans"
    d.mkdir()
    (d / "page.pdf").write_bytes(b"%PDF")
    old = time.time() - 3600
    os.utime(d, (old, old))
    worker = _small(db, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == []


def test_gone_rows_wait_while_a_folder_is_being_copied(tmp_path):
    import shutil
    db, loc, books = _library(tmp_path)
    shutil.rmtree(books[0])
    d = _new_folder(loc, "C - Copying")
    worker = _small(db, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["flagged"] == [] and got[0]["gone_unflagged"] == [str(books[0])]
    assert not db.is_book_missing(str(books[0]))
    # Nothing left being copied: the next watcher scan flags it.
    worker = _small(db, ready={str(d): folder_snapshot(d, AUDIO)[1]}, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["flagged"] == [str(books[0])]


def test_an_explicit_flag_gone_flags_even_while_a_folder_is_being_copied(tmp_path):
    """The watcher's request at the 30 s mark must flag (Pryme ran wait=False, flag_gone=True
    with one folder still copying, and the deleted book came back unflagged)."""
    import shutil
    db, loc, books = _library(tmp_path)
    shutil.rmtree(books[0])
    d = _new_folder(loc, "C - Copying")
    worker = _small(db, wait=False, flag_gone=True)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [str(d)]
    assert got[0]["flagged"] == [str(books[0])] and got[0]["gone_unflagged"] == []
    assert db.is_book_missing(str(books[0]))


def test_flag_gone_false_reports_instead_of_flagging(tmp_path):
    import shutil
    db, loc, books = _library(tmp_path)
    shutil.rmtree(books[0])
    for wait in (True, False):
        worker = _small(db, wait=wait, flag_gone=False)
        got = _results(worker)
        worker.run_small_scan()
        assert got[0]["flagged"] == [] and got[0]["gone_unflagged"] == [str(books[0])]
    assert not db.is_book_missing(str(books[0]))


# --- the merged queue -----------------------------------------------------------------------

def _req(locations=None, ready=None, wait=True, flag_gone=None, reread=None):
    return {"locations": locations, "ready": ready or {}, "wait": wait, "flag_gone": flag_gone,
            "reread": reread or {}, "check_all": False}


def test_merging_keeps_every_callers_request():
    watcher = _req(["/a"], {"/a/x": "s1"}, wait=False, flag_gone=False)
    other = _req(["/b"], {"/b/y": "s2", "/a/x": "s3"}, wait=False, flag_gone=True)
    m = merge_small_requests(merge_small_requests(None, watcher), other)
    assert m == _req(["/a", "/b"], {"/a/x": "s3", "/b/y": "s2"}, wait=False, flag_gone=True)


def test_merging_keeps_re_reads():
    launch = _req()
    watcher = _req([], reread={"/a/x": "s1"}, wait=False)
    later = _req([], reread={"/a/x": "s2", "/a/y": "s3"}, wait=False)
    m = merge_small_requests(merge_small_requests(merge_small_requests(None, launch),
                                                  watcher), later)
    assert m["reread"] == {"/a/x": "s2", "/a/y": "s3"} 


def test_a_request_to_flag_survives_a_later_one_that_would_hold():
    """True over None over False, in either order: holding is a deferral a later scan makes
    up, while a lost request to flag leaves gone rows waiting for another event."""
    def merged(a, b):
        return merge_small_requests(merge_small_requests(None, _req(flag_gone=a)),
                                    _req(flag_gone=b))["flag_gone"]
    for a, b, want in ((True, False, True), (True, None, True), (None, False, None),
                       (False, False, False), (None, None, None)):
        assert merged(a, b) == want and merged(b, a) == want, (a, b)


def test_a_retry_merged_with_a_watcher_scan_still_waits_for_every_location():
    watcher = _req(["/a"], {"/a/x": "s1"}, wait=False)
    retry = _req()
    for m in (merge_small_requests(merge_small_requests(None, watcher), retry),
              merge_small_requests(merge_small_requests(None, retry), watcher)):
        assert m["locations"] is None and m["wait"] is True
        assert m["ready"] == {"/a/x": "s1"}, "the watcher's ready folders still go in"


def _wait_for(predicate, ms=15000):
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: predicate() and loop.quit())
    poll.start(10)
    QTimer.singleShot(ms, loop.quit)
    loop.exec()
    poll.stop()
    return predicate()


def test_requests_queued_behind_a_running_scan_run_once_with_what_they_asked(tmp_path, monkeypatch):
    """The queue used to be a flag: _start_queued launched with no locations, ready or wait."""
    QApplication.instance() or QApplication([])
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Ready")
    snap = folder_snapshot(d, AUDIO)[1]
    real_discover = ScannerWorker._discover

    def slow_discover(self, *a, **kw):
        time.sleep(0.4)
        return real_discover(self, *a, **kw)

    monkeypatch.setattr(ScannerWorker, "_discover", slow_discover)
    runs = []
    real_small = ScannerWorker._run_small_scan

    def recording(self):
        runs.append({"locations": self._locations, "ready": self._ready, "wait": self._wait})
        return real_small(self)

    monkeypatch.setattr(ScannerWorker, "_run_small_scan", recording)
    monkeypatch.setattr(ScannerWorker, "SETTLE_INTERVAL_S", 0.05)
    monkeypatch.setattr(ScannerWorker, "SETTLE_LIMIT_S", 0.5)
    scanner = LibraryScanner(str(db.db_path))
    results = []
    scanner.small_scan_result.connect(results.append)
    scanner.start()                                       # busy: the requests queue
    scanner.start_small([str(loc)], ready={str(d): snap}, wait=False)
    scanner.start_small([str(loc)], wait=False)
    assert _wait_for(lambda: results and not scanner.is_running())
    _wait_for(lambda: False, ms=300)
    assert runs == [{"locations": [str(loc)], "ready": {str(d): snap}, "wait": False}]


# --- a flagged book that comes back (Pryme, 2026-12-23) ---------------------------------

def _flagged_then_back(tmp_path, same_files):
    """Book A (two 40 s files) flagged missing, its folder gone, then back: the same files
    (moved back, mtimes kept), or a fresh copy holding only its first file so far."""
    import shutil
    db, loc, (a, _b) = _library(tmp_path)
    away = tmp_path / "away"
    shutil.move(str(a), str(away))
    db.mark_books_missing([str(a)])
    if same_files:
        shutil.move(str(away), str(a))
    else:
        a.mkdir()
        _write_mp3(a / "01.mp3", 40)
    return db, a


def test_a_flagged_book_back_unchanged_is_unflagged_at_once(tmp_path):
    db, a = _flagged_then_back(tmp_path, same_files=True)
    files = db.get_book_files(str(a))
    worker = _small(db, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unflagged"] == [str(a)] and got[0]["reread"] == []
    assert not db.is_book_missing(str(a))
    assert db.get_book_files(str(a)) == files


def test_a_flagged_book_coming_back_as_a_copy_is_not_read_half_copied(tmp_path):
    """Pryme's run: the book flagged, its folder recreated with one 30 s file, a second file
    4 s later: the library stayed at 30 s. A no-wait scan now reports it unsettled."""
    db, a = _flagged_then_back(tmp_path, same_files=False)
    worker = _small(db, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [str(a)]
    assert got[0]["reread"] == [] and got[0]["unflagged"] == []
    assert db.is_book_missing(str(a))
    _write_mp3(a / "02.mp3", 40)                        # the copy finishes
    snap = folder_snapshot(a, AUDIO)[1]
    worker = _small(db, ready={str(a): snap}, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["reread"] == [str(a)]
    assert not db.is_book_missing(str(a))
    assert len(db.get_book_files(str(a))) == 2


def _flagged_without_audio(tmp_path, files):
    import shutil
    db, loc, books = _library(tmp_path)
    a = books[0]
    shutil.rmtree(a)
    db.mark_books_missing([str(a)])
    a.mkdir()
    for name in files:
        (a / name).write_bytes(b"x" * 100)
    return db, books


@pytest.mark.parametrize("wait", [False, True])
@pytest.mark.parametrize("files", [(), ("01.mp3.part",), ("cover.jpg",)])
def test_a_flagged_book_without_audio_yet_is_reported_not_read(tmp_path, files, wait):
    """Reported as unsettled so the watcher tracks it, but still flagged, unchanged and never
    waited for (a waiting scan is a Rescan or a failed open's retry), and it holds back no
    other gone row's flag."""
    import shutil
    db, (a, b) = _flagged_without_audio(tmp_path, files)
    before = db.get_book(str(a)).duration
    shutil.rmtree(b)
    worker = _small(db, interval=5.0, limit=30.0, wait=wait)
    got = _results(worker)
    t = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - t < 2.0
    assert got[0]["unsettled"] == got[0]["returning"] == [str(a)]
    assert got[0]["snapshots"] == {str(a): folder_snapshot(a, AUDIO)[1]}
    assert got[0]["reread"] == [] and got[0]["unflagged"] == []
    assert got[0]["flagged"] == [str(b)]
    assert db.is_book_missing(str(a)) and db.get_book(str(a)).duration == before


def test_a_flagged_book_emptied_long_ago_is_not_reported(tmp_path, monkeypatch):
    from fabulor.library import scanner as sc
    db, (a, _b) = _flagged_without_audio(tmp_path, ("cover.jpg",))
    real = sc.last_change
    monkeypatch.setattr(sc, "last_change", lambda p: real(p) - sc.NO_AUDIO_LIMIT_S - 1)
    worker = _small(db, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unsettled"] == [] and got[0]["returning"] == []
    assert db.is_book_missing(str(a))


def test_a_waiting_scan_settles_a_returning_copy_before_reading_it(tmp_path):
    """The failed-open retry and the launch scan wait: a copy still growing is read only
    once its snapshot holds still."""
    import threading
    db, a = _flagged_then_back(tmp_path, same_files=False)
    worker = _small(db, interval=0.3, limit=5.0)
    got = _results(worker)
    threading.Timer(0.15, lambda: _write_mp3(a / "02.mp3", 40)).start()
    worker.run_small_scan()
    assert got[0]["reread"] == [str(a)]
    assert len(db.get_book_files(str(a))) == 2


# --- the snapshot before the read (Pryme, 2026-12-23) -----------------------------------

def _file_arrives_during_the_read(monkeypatch, folder):
    real = ScannerWorker._extract_metadata

    def read(self, book_dir, *a, **kw):
        meta = real(self, book_dir, *a, **kw)
        if str(book_dir) == str(folder):
            _write_mp3(folder / "02.mp3", 40)       # the copy finishes meanwhile
        return meta

    monkeypatch.setattr(ScannerWorker, "_extract_metadata", read)


def test_a_small_scan_reports_the_snapshot_from_before_the_read(tmp_path, monkeypatch):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Ready")
    before = folder_snapshot(d, AUDIO)[1]
    _file_arrives_during_the_read(monkeypatch, d)
    worker = _small(db, ready={str(d): before}, wait=False)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["inserted"] == [str(d)]
    assert got[0]["read_snapshots"] == {str(d): before}
    assert folder_snapshot(d, AUDIO)[1] != before


def test_a_full_scan_reports_its_inserted_books_with_those_snapshots(tmp_path, monkeypatch):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - New")
    before = folder_snapshot(d, AUDIO)[1]
    _file_arrives_during_the_read(monkeypatch, d)
    worker = ScannerWorker(str(db.db_path), force_refresh=True)
    got = []
    worker.inserted_books.connect(got.append)
    worker.run_scan()
    assert got == [{str(d): before}], "known books re-read by the Rescan aren't listed"


# --- the watcher's re-read of given books, and the launch comparison ---------------------

def _grown(tmp_path):
    """Book A (two 40 s files) gains a third file after it was read."""
    db, loc, (a, _b) = _library(tmp_path)
    _write_mp3(a / "03.mp3", 40)
    return db, a


def test_a_re_read_asked_with_the_folders_snapshot_rebuilds_the_book(tmp_path):
    db, a = _grown(tmp_path)
    snap = folder_snapshot(a, AUDIO)[1]
    worker = _small(db, locations=[], wait=False, reread={str(a): snap})
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["reread"] == [str(a)] and got[0]["reread_skipped"] == []
    assert got[0]["read_snapshots"] == {str(a): snap}
    assert got[0]["request"]["reread"] == [str(a)]
    assert len(db.get_book_files(str(a))) == 3


def test_a_re_read_of_a_folder_that_changed_again_is_skipped(tmp_path):
    db, a = _grown(tmp_path)
    worker = _small(db, locations=[], wait=False, reread={str(a): "an older snapshot"})
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["reread"] == [] and got[0]["reread_skipped"] == [str(a)]
    assert len(db.get_book_files(str(a))) == 2
