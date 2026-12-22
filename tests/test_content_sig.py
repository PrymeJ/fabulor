"""``books.content_sig``: a fingerprint of a book folder's audio and image files, written at
extraction (folder-watch spec section 8 step 1, 2026-12-22). Not identity: it tells an
unchanged folder from a changed one.

Through the real ``_extract_metadata`` (real MP3 frames, real mutagen tag saves)."""
import os
import shutil
from pathlib import Path

from mutagen.id3 import ID3, TIT2

from fabulor.db import LibraryDB
from fabulor.library import scanner as scanner_mod
from fabulor.library.scanner import ScannerWorker, content_sig

from test_scanner_relink import _write_mp3

AUDIO = {".mp3", ".m4b", ".m4a", ".flac"}


def _library(tmp_path):
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "Some Author - Some Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 40)
    _write_mp3(book / "02.mp3", 40)
    (book / "cover.jpg").write_bytes(b"\xff\xd8 not really a jpeg")
    return db, loc, book


def _scan(db, force=False):
    ScannerWorker(str(db.db_path), force_refresh=force).run_scan()


def _sig(db, path):
    return db.get_book_dict(str(path))["content_sig"]


def _folder_sig(path):
    return content_sig([f for f in Path(path).iterdir() if f.is_file()], AUDIO)


def test_written_at_extraction(tmp_path):
    db, _, book = _library(tmp_path)
    _scan(db)
    assert _sig(db, book)
    assert _sig(db, book) == _folder_sig(book)


def test_same_after_a_folder_rename(tmp_path):
    db, loc, book = _library(tmp_path)
    _scan(db)
    before = _sig(db, book)
    renamed = loc / "Some Author - Some Book (Unabridged)"
    shutil.move(str(book), str(renamed))
    assert _folder_sig(renamed) == before


def test_carried_through_a_relink(tmp_path):
    db, loc, book = _library(tmp_path)
    _scan(db)
    book_id, before = db.get_book_id(str(book)), _sig(db, book)
    renamed = loc / "Some Author - Some Book (Unabridged)"
    shutil.move(str(book), str(renamed))
    _scan(db)
    assert db.get_book_id(str(renamed)) == book_id, "relinked, same row"
    assert _sig(db, renamed) == before


def test_different_after_a_tag_save(tmp_path):
    db, _, book = _library(tmp_path)
    _scan(db)
    before = _sig(db, book)
    tags = ID3()
    tags.add(TIT2(encoding=3, text="A New Title"))
    tags.save(str(book / "01.mp3"))
    assert _folder_sig(book) != before
    _scan(db, force=True)
    assert _sig(db, book) == _folder_sig(book) != before


def test_different_after_a_cover_change(tmp_path):
    db, _, book = _library(tmp_path)
    _scan(db)
    before = _sig(db, book)
    (book / "cover.jpg").write_bytes(b"\xff\xd8 a different cover, longer")
    assert _folder_sig(book) != before
    (book / "cover.jpg").unlink()
    assert _folder_sig(book) != before, "a removed cover counts too"


def test_empty_when_an_audio_file_cannot_be_read(tmp_path):
    db, _, book = _library(tmp_path)
    _scan(db)
    assert _sig(db, book)
    (book / "03.mp3").write_bytes(b"\x00")          # not audio mutagen can read
    _scan(db, force=True)
    assert _sig(db, book) == "", "an unreadable file clears the stored value"


def test_taken_before_the_tags_are_read(tmp_path, monkeypatch):
    """A file that changes while it is being read must look changed next time."""
    db, _, book = _library(tmp_path)
    real_file = scanner_mod.mutagen.File

    def file_changing_during_read(path, *a, **kw):
        m = real_file(path, *a, **kw)
        if Path(path).name == "02.mp3":
            with open(path, "ab") as fh:
                fh.write(b"\x00" * 417)
        return m

    before_read = _folder_sig(book)
    monkeypatch.setattr(scanner_mod.mutagen, "File", file_changing_during_read)
    _scan(db)
    assert _sig(db, book) == before_read
    assert _folder_sig(book) != _sig(db, book)


def test_a_caller_without_one_keeps_the_stored_value(tmp_path):
    db, _, book = _library(tmp_path)
    _scan(db)
    before = _sig(db, book)
    row = db.get_book_dict(str(book))
    data = {k: row[k] for k in ("path", "folder_name_raw", "title", "author",
                                "narrator", "duration", "cover_path", "year")}
    db.upsert_book(data)
    db.upsert_books_batch([data])
    assert _sig(db, book) == before
