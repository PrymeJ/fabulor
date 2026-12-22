"""ScannerWorker.run_small_scan (review/Spec_261222_folder_watch.md section 3, step 2).

Not connected to launch, the failed-open retry or a watcher yet. Runs through the real
extraction (real MP3 frames). Timing constants are shrunk per test so the settle loop runs
in a fraction of a second."""
import os
import shutil
import threading
import time
from pathlib import Path

from fabulor.db import LibraryDB
from fabulor.library.scanner import ScannerWorker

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
        _write_mp3(d / "01.mp3", 40)
        _write_mp3(d / "02.mp3", 40)
        books.append(d)
    ScannerWorker(str(db.db_path)).run_scan()
    return db, loc, books


def _small(db, interval=0.05, limit=0.5, **kw):
    worker = ScannerWorker(str(db.db_path), **kw)
    worker.SETTLE_INTERVAL_S, worker.SETTLE_LIMIT_S = interval, limit
    worker.finished_calls, worker.relinked_calls = [], []
    worker.finished.connect(lambda n, c: worker.finished_calls.append((n, c)))
    worker.books_relinked.connect(worker.relinked_calls.append)
    return worker


def _record(monkeypatch, name):
    calls = []
    real = getattr(LibraryDB, name)

    def spy(self, *a, **kw):
        calls.append(a)
        return real(self, *a, **kw)

    monkeypatch.setattr(LibraryDB, name, spy)
    return calls


def test_nothing_new_or_gone_writes_nothing(tmp_path, monkeypatch):
    db, _, _ = _library(tmp_path)
    writes = _record(monkeypatch, "apply_scan_writes")
    flags = _record(monkeypatch, "mark_books_missing")
    worker = _small(db)
    worker.run_small_scan()
    assert writes == [] and flags == []
    assert worker.relinked_calls == []
    assert worker.finished_calls == [(0, False)]


def test_known_folders_are_never_opened(tmp_path, monkeypatch):
    db, loc, books = _library(tmp_path)
    new = loc / "C - Three"
    new.mkdir()
    _write_mp3(new / "01.mp3", 70)
    opened = []
    real_iterdir = Path.iterdir

    def spy(self):
        opened.append(str(self))
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", spy)
    _small(db).run_small_scan()
    monkeypatch.setattr(Path, "iterdir", real_iterdir)
    assert not any(p == str(b) for b in books for p in opened)
    assert db.get_book_id(str(new)) is not None


def test_renamed_playing_book_is_relinked_and_never_flagged_missing(tmp_path, monkeypatch):
    """Step 2's test (Pryme): a renamed, playing book is relinked and never unloaded. At
    this layer: its old row is never flagged missing, so the unload check can't fire."""
    db, loc, books = _library(tmp_path)
    book_id = db.get_book_id(str(books[0]))
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(books[0]), str(renamed))
    flags = _record(monkeypatch, "mark_books_missing")

    worker = _small(db)
    worker.run_small_scan()

    assert db.get_book_id(str(renamed)) == book_id
    assert not db.is_book_missing(str(renamed))
    assert all(str(books[0]) not in a[0] for a in flags)
    assert worker.relinked_calls == [[(book_id, str(books[0]), str(renamed))]]
    assert worker.finished_calls[-1][1] is False


def test_fingerprint_match_skips_the_settle_wait(tmp_path):
    db, loc, books = _library(tmp_path)
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(books[0]), str(renamed))
    worker = _small(db, interval=5.0, limit=30.0)
    start = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - start < 2.0
    assert db.get_book_id(str(renamed)) is not None


def test_without_a_fingerprint_the_rename_waits_to_settle(tmp_path):
    db, loc, books = _library(tmp_path)
    with db._get_conn() as c:
        c.execute("UPDATE books SET content_sig = '' WHERE path = ?", (str(books[0]),))
    book_id = db.get_book_id(str(books[0]))
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(books[0]), str(renamed))
    worker = _small(db, interval=0.3, limit=5.0)
    start = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - start >= 0.3, '"" never matches, so it had to settle'
    assert db.get_book_id(str(renamed)) == book_id, "the matcher still relinks it"


def test_a_folder_still_being_written_holds_the_flag_until_the_limit(tmp_path):
    """Spec section 3 step 4 (Pryme): one folder still being written and another book
    deleted; the deleted one is flagged after the limit, and the growing folder isn't
    inserted with a partial read."""
    db, loc, books = _library(tmp_path)
    shutil.rmtree(books[1])
    growing = loc / "C - Being Copied"
    growing.mkdir()
    part = growing / "01.mp3"
    _write_mp3(part, 5)
    done = threading.Event()

    def writer():
        frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
        while not done.is_set():
            with open(part, "ab") as fh:
                fh.write(frame * 40)
            time.sleep(0.02)

    t = threading.Thread(target=writer)
    t.start()
    try:
        worker = _small(db, interval=0.1, limit=0.6)
        start = time.monotonic()
        worker.run_small_scan()
        elapsed = time.monotonic() - start
    finally:
        done.set()
        t.join()

    assert elapsed >= 0.6
    assert db.is_book_missing(str(books[1])), "flagged once the limit passed"
    assert db.get_book_id(str(growing)) is None, "left for the next scan"
    assert worker.finished_calls[-1][1] is False


def test_a_folder_that_starts_empty_is_picked_up(tmp_path):
    db, loc, _ = _library(tmp_path)
    new = loc / "C - Arriving"
    new.mkdir()

    def arrive():
        time.sleep(0.15)
        tmp = new / "01.mp3.part"
        _write_mp3(tmp, 70)
        tmp.rename(new / "01.mp3")

    t = threading.Thread(target=arrive)
    t.start()
    _small(db, interval=0.1, limit=3.0).run_small_scan()
    t.join()
    assert db.get_book_id(str(new)) is not None


def test_a_flagged_book_found_again_is_reread(tmp_path):
    db, loc, _ = _library(tmp_path)
    book = loc / "C - Three Parts"
    book.mkdir()
    for name in ("01.mp3", "02.mp3", "03.mp3"):
        _write_mp3(book / name, 40)
    ScannerWorker(str(db.db_path)).run_scan()
    (book / "02.mp3").unlink()
    db.mark_books_missing([str(book)])
    _small(db).run_small_scan()
    assert not db.is_book_missing(str(book))
    assert [Path(f["file_path"]).name for f in db.get_book_files(str(book))] == ["01.mp3", "03.mp3"]


def test_a_missing_location_leaves_its_books_alone(tmp_path):
    db, loc, books = _library(tmp_path)
    shutil.rmtree(loc)
    _small(db).run_small_scan()
    assert not any(db.is_book_missing(str(b)) for b in books)


def test_a_move_between_locations_relinks(tmp_path):
    db, loc, books = _library(tmp_path)
    other = tmp_path / "raw"
    other.mkdir()
    db.add_scan_location(str(other))
    book_id = db.get_book_id(str(books[0]))
    moved = other / books[0].name
    shutil.move(str(books[0]), str(moved))
    _small(db).run_small_scan()
    assert db.get_book_id(str(moved)) == book_id


def test_a_stop_while_settling_writes_nothing(tmp_path, monkeypatch):
    db, loc, books = _library(tmp_path)
    shutil.rmtree(books[1])
    new = loc / "C - Empty For Now"
    new.mkdir()
    writes = _record(monkeypatch, "apply_scan_writes")
    flags = _record(monkeypatch, "mark_books_missing")
    worker = _small(db, interval=0.1, limit=5.0)
    threading.Timer(0.2, worker.stop).start()
    worker.run_small_scan()
    assert writes == [] and flags == []
    assert worker.finished_calls == [(0, True)]


def test_a_raising_small_scan_still_finishes_once(tmp_path, monkeypatch):
    db, loc, _ = _library(tmp_path)
    new = loc / "C - Three"
    new.mkdir()
    _write_mp3(new / "01.mp3", 70)

    def boom(self, *a, **kw):
        raise RuntimeError("simulated")

    monkeypatch.setattr(LibraryDB, "apply_scan_writes", boom)
    worker = _small(db)
    failed = []
    worker.failed.connect(failed.append)
    worker.run_small_scan()
    assert len(failed) == 1
    assert len(worker.finished_calls) == 1 and worker.finished_calls[0][1] is True
    assert db.get_book_id(str(new)) is None


# --- Review round 5 (2026-12-22) -------------------------------------------------------

def _other_drive(monkeypatch, root):
    """Make every path under ``root`` report a different st_dev from everything else."""
    real = ScannerWorker._st_dev

    def fake(path):
        dev = real(path)
        if dev is not None and str(path).startswith(str(root)):
            return dev + 1000
        return dev

    monkeypatch.setattr(ScannerWorker, "_st_dev", staticmethod(fake))


def _two_locations(tmp_path):
    db, loc, books = _library(tmp_path)
    raw = tmp_path / "raw"
    raw.mkdir()
    db.add_scan_location(str(raw))
    return db, loc, books, raw


def test_a_same_drive_copy_is_inserted(tmp_path):
    """Pryme: a deliberate second copy must not wait for a Rescan. On the same
    filesystem a move is a rename, never a copy, so a copy there is inserted."""
    db, loc, books, raw = _two_locations(tmp_path)
    copy = raw / books[0].name
    shutil.copytree(str(books[0]), str(copy))
    worker = _small(db)
    worker.results = []
    worker.result.connect(worker.results.append)
    worker.run_small_scan()
    assert db.get_book_id(str(copy)) is not None
    assert db.get_book_id(str(copy)) != db.get_book_id(str(books[0]))
    assert worker.results[-1]["held"] == []


def test_a_copy_on_another_drive_is_held_then_relinks(tmp_path, monkeypatch, caplog):
    """Spec 4.2: the copy half of a move across drives is held while the old folder still
    exists; once it goes, the next small scan relinks it to the same id."""
    db, loc, books, raw = _two_locations(tmp_path)
    _other_drive(monkeypatch, raw)
    book_id = db.get_book_id(str(books[0]))
    copy = raw / books[0].name
    shutil.copytree(str(books[0]), str(copy))

    worker = _small(db)
    worker.results = []
    worker.result.connect(worker.results.append)
    worker.run_small_scan()
    assert db.get_book_id(str(copy)) is None
    assert worker.results[-1]["held"] == [str(copy)]
    assert "[SMALL-HOLD]" in caplog.text

    shutil.rmtree(books[0])
    _small(db).run_small_scan()
    assert db.get_book_id(str(copy)) == book_id


def test_a_full_rescan_inserts_a_held_copy(tmp_path, monkeypatch):
    db, loc, books, raw = _two_locations(tmp_path)
    _other_drive(monkeypatch, raw)
    copy = raw / books[0].name
    shutil.copytree(str(books[0]), str(copy))
    _small(db).run_small_scan()
    assert db.get_book_id(str(copy)) is None
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    assert db.get_book_id(str(copy)) is not None
    assert db.get_book_id(str(copy)) != db.get_book_id(str(books[0]))


def _same_book_in_both_locations(tmp_path, monkeypatch, other_drive):
    """The same book known in both locations; the raw copy is then renamed."""
    db, loc, books, raw = _two_locations(tmp_path)
    if other_drive:
        _other_drive(monkeypatch, raw)
    twin = raw / books[0].name
    shutil.copytree(str(books[0]), str(twin))
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    twin_id = db.get_book_id(str(twin))
    assert twin_id is not None and twin_id != db.get_book_id(str(books[0]))
    renamed = raw / (books[0].name + " (Unabridged)")
    shutil.move(str(twin), str(renamed))
    return db, books, twin, twin_id, renamed


import pytest


@pytest.mark.parametrize("fingerprint", [True, False])
@pytest.mark.parametrize("other_drive", [False, True])
def test_a_gone_match_comes_before_the_hold(tmp_path, monkeypatch, fingerprint, other_drive):
    """Found 2026-12-22 (Pryme): the renamed folder also matches the present copy in the
    other location. The small scan held it and flagged its old row missing; a full scan
    relinks it. A match with a gone row comes first. With the present copy on another
    drive, the same-drive rule can't hide the bug."""
    db, books, twin, twin_id, renamed = _same_book_in_both_locations(
        tmp_path, monkeypatch, other_drive)
    if not fingerprint:
        with db._get_conn() as c:
            c.execute("UPDATE books SET content_sig = '' WHERE id = ?", (twin_id,))
    worker = _small(db)
    worker.results = []
    worker.result.connect(worker.results.append)
    worker.run_small_scan()
    assert db.get_book_id(str(renamed)) == twin_id
    assert worker.results[-1]["held"] == []
    assert not db.is_book_missing(str(renamed))
    assert db.get_book_id(str(books[0])) not in (None, twin_id), "the other copy is untouched"


def test_an_old_folder_without_audio_is_ignored(tmp_path):
    db, loc, _ = _library(tmp_path)
    extras = loc / "C - Just Scans"
    extras.mkdir()
    (extras / "page1.jpg").write_bytes(b"x")
    old = time.time() - 3600
    os.utime(extras, (old, old))
    worker = _small(db, interval=0.1, limit=5.0)
    worker.results = []
    worker.result.connect(worker.results.append)
    start = time.monotonic()
    worker.run_small_scan()
    assert time.monotonic() - start < 1.0, "didn't wait the limit for it"
    assert worker.results[-1]["unsettled"] == []


def _grow(folder, seconds_each=0.02):
    """Keep appending MP3 frames to a file in ``folder`` until the returned event is set."""
    folder.mkdir()
    part = folder / "01.mp3"
    _write_mp3(part, 5)
    done = threading.Event()
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)

    def writer():
        while not done.is_set():
            with open(part, "ab") as fh:
                fh.write(frame * 40)
            time.sleep(seconds_each)

    t = threading.Thread(target=writer)
    t.start()
    return done, t


def test_a_rename_relinks_before_an_unrelated_copy_settles(tmp_path):
    db, loc, books = _library(tmp_path)
    book_id = db.get_book_id(str(books[0]))
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(books[0]), str(renamed))
    done, t = _grow(loc / "C - Being Copied")
    worker = _small(db, interval=0.1, limit=2.0)
    start, relinked_at = time.monotonic(), []
    worker.books_relinked.connect(lambda _: relinked_at.append(time.monotonic() - start))
    try:
        worker.run_small_scan()
    finally:
        done.set()
        t.join()
    assert relinked_at and relinked_at[0] < 0.5, "relinked in the first batch"
    assert db.get_book_id(str(renamed)) == book_id


def test_a_flagged_book_without_audio_stays_flagged_and_unchanged(tmp_path):
    db, _, books = _library(tmp_path)
    before = db.get_book(str(books[0])).duration
    for f in books[0].iterdir():
        f.unlink()
    (books[0] / "notes.txt").write_text("x")
    db.mark_books_missing([str(books[0])])
    _small(db).run_small_scan()
    assert db.is_book_missing(str(books[0]))
    assert db.get_book(str(books[0])).duration == before


def test_a_path_that_exists_again_is_not_flagged(tmp_path):
    db, loc, books = _library(tmp_path)
    parked = tmp_path / "parked"
    shutil.move(str(books[1]), str(parked))
    done, t = _grow(loc / "C - Being Copied")
    threading.Timer(0.2, lambda: shutil.move(str(parked), str(books[1]))).start()
    try:
        _small(db, interval=0.1, limit=0.6).run_small_scan()
    finally:
        done.set()
        t.join()
    assert not db.is_book_missing(str(books[1]))


def test_a_location_that_goes_away_during_the_wait_leaves_its_books_alone(tmp_path):
    db, loc, books = _library(tmp_path)
    other = tmp_path / "raw"
    other.mkdir()
    db.add_scan_location(str(other))
    gone_book = other / "D - Gone"
    gone_book.mkdir()
    _write_mp3(gone_book / "01.mp3", 70)
    ScannerWorker(str(db.db_path)).run_scan()
    keeper = other / "E - Keeper"
    keeper.mkdir()
    _write_mp3(keeper / "01.mp3", 70)
    ScannerWorker(str(db.db_path)).run_scan()
    shutil.rmtree(gone_book)                          # gone at listing time
    done, t = _grow(loc / "C - Being Copied")
    threading.Timer(0.2, lambda: shutil.rmtree(other)).start()   # then the location goes
    try:
        _small(db, interval=0.1, limit=0.6).run_small_scan()
    finally:
        done.set()
        t.join()
    assert not db.is_book_missing(str(gone_book))
    assert not db.is_book_missing(str(keeper))


def test_already_missing_rows_are_not_rewritten_but_still_relink(tmp_path, monkeypatch):
    db, loc, books = _library(tmp_path)
    book_id = db.get_book_id(str(books[0]))
    parked = tmp_path / "parked"
    shutil.move(str(books[0]), str(parked))
    _small(db).run_small_scan()
    assert db.is_book_missing(str(books[0]))

    flags = _record(monkeypatch, "mark_books_missing")
    _small(db).run_small_scan()
    assert flags == [], "an already-missing row isn't flagged again"

    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(parked), str(renamed))
    _small(db).run_small_scan()
    assert db.get_book_id(str(renamed)) == book_id


def test_the_result_lists_what_happened(tmp_path):
    db, loc, books = _library(tmp_path, names=("A - One", "B - Two", "D - Four"))
    ids = {b.name: db.get_book_id(str(b)) for b in books}
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(books[0]), str(renamed))                 # relinked
    shutil.rmtree(books[1])                                  # flagged
    (books[2] / "02.mp3").unlink()                           # re-read
    db.mark_books_missing([str(books[2])])
    new = loc / "C - Three"                                  # inserted
    new.mkdir()
    _write_mp3(new / "01.mp3", 70)
    done, t = _grow(loc / "F - Being Copied")                # unsettled
    worker = _small(db, interval=0.1, limit=0.6)
    results = []
    worker.result.connect(results.append)
    order = []
    worker.result.connect(lambda _: order.append("result"))
    worker.finished.connect(lambda *_: order.append("finished"))
    try:
        worker.run_small_scan()
    finally:
        done.set()
        t.join()
    r = results[0]
    assert r["relinked"] == [(ids["A - One"], str(books[0]), str(renamed))]
    assert r["inserted"] == [str(new)]
    assert r["reread"] == [str(books[2])]
    assert r["flagged"] == [str(books[1])]
    assert r["held"] == []
    assert r["unsettled"] == [str(loc / "F - Being Copied")]
    assert order == ["result", "finished"]


def test_a_location_that_raises_oserror_is_skipped_in_both_scans(tmp_path, monkeypatch):
    db, loc, books = _library(tmp_path)
    other = tmp_path / "raw"
    other.mkdir()
    db.add_scan_location(str(other))
    new = loc / "C - Three"
    new.mkdir()
    _write_mp3(new / "01.mp3", 70)
    real_iterdir = Path.iterdir

    def failing(self):
        if str(self) == str(other):
            raise OSError(5, "Input/output error")
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", failing)
    worker = ScannerWorker(str(db.db_path))
    finished = []
    worker.finished.connect(lambda n, c: finished.append(c))
    worker.run_scan()
    assert finished == [False] and db.get_book_id(str(new)) is not None

    new2 = loc / "D - Four"
    new2.mkdir()
    _write_mp3(new2 / "01.mp3", 70)
    small = _small(db)
    small.run_small_scan()
    assert small.finished_calls[-1][1] is False and db.get_book_id(str(new2)) is not None
