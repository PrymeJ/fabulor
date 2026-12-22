"""A scan stopped partway through a book writes nothing for that book (2026-12-22).

``_extract_metadata``'s file loop used to break on a stop and still write the partial
result: a short duration, a cut ``book_files`` list, and for a renamed folder a new row that
is never relinked. And a stop inside the LAST book let ``run_scan`` finish as not cancelled.
Every test stops the scan while file 2 of 4 is being read, through the real extraction."""
import shutil
from pathlib import Path

from fabulor.db import LibraryDB
from fabulor.library import scanner as scanner_mod
from fabulor.library.scanner import ScannerWorker

from test_scanner_relink import _write_mp3

NAMES = ("01.mp3", "02.mp3", "03.mp3", "04.mp3")


def _library(tmp_path):
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "Some Author - Some Book"
    book.mkdir()
    for name in NAMES:
        _write_mp3(book / name, 20)
    return db, loc, book


def _stopping_scan(db, monkeypatch, force=False):
    """Run a scan whose worker is stopped while it reads 02.mp3. Returns finished's args."""
    worker = ScannerWorker(str(db.db_path), force_refresh=force)
    real_file = scanner_mod.mutagen.File

    def file_then_stop(path, *a, **kw):
        if Path(path).name == "02.mp3":
            worker.stop()
        return real_file(path, *a, **kw)

    monkeypatch.setattr(scanner_mod.mutagen, "File", file_then_stop)
    finished = []
    worker.finished.connect(lambda n, cancelled: finished.append((n, cancelled)))
    worker.run_scan()
    monkeypatch.setattr(scanner_mod.mutagen, "File", real_file)
    return finished


def test_known_book_keeps_its_duration_and_files(tmp_path, monkeypatch):
    db, _, book = _library(tmp_path)
    ScannerWorker(str(db.db_path)).run_scan()
    duration = db.get_book(str(book)).duration
    assert len(db.get_book_files(str(book))) == 4

    _stopping_scan(db, monkeypatch, force=True)

    assert db.get_book(str(book)).duration == duration
    assert [Path(f["file_path"]).name for f in db.get_book_files(str(book))] == list(NAMES)


def test_renamed_book_is_not_inserted_and_relinks_next_scan(tmp_path, monkeypatch):
    db, loc, book = _library(tmp_path)
    ScannerWorker(str(db.db_path)).run_scan()
    book_id = db.get_book_id(str(book))
    renamed = loc / "Some Author - Some Book (Unabridged)"
    shutil.move(str(book), str(renamed))

    _stopping_scan(db, monkeypatch)
    assert db.get_book_id(str(renamed)) is None, "not inserted as a new book"
    assert db.get_book_files(str(renamed)) == []

    ScannerWorker(str(db.db_path)).run_scan()
    assert db.get_book_id(str(renamed)) == book_id
    assert len(db.get_book_files(str(renamed))) == 4


def test_stop_in_the_last_book_reports_cancelled(tmp_path, monkeypatch):
    db, _, _ = _library(tmp_path)          # one book, so it is the last one
    finished = _stopping_scan(db, monkeypatch)
    assert finished and finished[-1][1] is True
