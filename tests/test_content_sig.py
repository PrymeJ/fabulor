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


def test_marked_when_an_audio_file_cannot_be_read(tmp_path):
    """Plan_261223 section 3: "!" + the fingerprint, not "", so the book isn't re-read at
    every check while its files stay the same, and isn't readable either."""
    db, _, book = _library(tmp_path)
    _scan(db)
    assert _sig(db, book)
    (book / "03.mp3").write_bytes(b"\x00")          # not audio mutagen can read
    _scan(db, force=True)
    stored = _sig(db, book)
    assert stored == "!" + _folder_sig(book)
    assert not scanner_mod.is_readable_sig(stored)
    assert scanner_mod.fingerprint_unchanged(stored, _folder_sig(book))
    assert db.get_content_sig_map([str(book)]) == {}, "a marked value isn't a fingerprint"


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


def _latin1_file(folder, name_bytes, data):
    """Create a file whose name isn't valid UTF-8; skip if the filesystem refuses it."""
    import pytest
    target = os.fsencode(str(folder)) + b"/" + name_bytes
    try:
        with open(target, "wb") as fh:
            fh.write(data)
    except OSError:
        pytest.skip("filesystem rejects non-UTF-8 file names")


def _frames(seconds):
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
    return frame * int(seconds / 0.026122)


def test_latin1_audio_name_single_file_book(tmp_path):
    """0150941 regression: str.encode() raised on the surrogate characters a Latin-1
    name decodes to, and run_scan skipped the whole book."""
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "Some Author - Some Book"
    book.mkdir()
    _latin1_file(book, b"Caf\xe9.mp3", _frames(70))
    _scan(db)
    row = db.get_book_dict(str(book))
    assert row is not None, "the book is indexed"
    assert row["content_sig"]


def test_latin1_image_name_two_file_book(tmp_path):
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "Some Author - Some Book"
    book.mkdir()
    _write_mp3(book / "01.mp3", 40)
    _write_mp3(book / "02.mp3", 40)
    # A real JPEG: the scanner then stores its own thumbnail's (ASCII) path. A cover it
    # can't decode falls back to storing the image's own path, which SQLite can't hold for
    # a non-UTF-8 name: an older, separate gap, accepted (TODO_ARCHIVE.md).
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (200, 40, 40)).save(buf, "JPEG")
    _latin1_file(book, b"couverture \xe9t\xe9.jpg", buf.getvalue())
    _scan(db)
    row = db.get_book_dict(str(book))
    assert row is not None, "the book is indexed"
    assert row["content_sig"]


def _hidden_audio(book, age_s=3600):
    """A real, playable file under a hidden name, untouched for age_s: a stopped
    Fabricator save ("._fab_tmp_<ms><ext>"). Hidden names are never book audio (Pryme,
    2026-12-23), whatever wrote them."""
    tmp = book / "._fab_tmp_1782477747930.mp3"
    _write_mp3(tmp, 40)
    old = os.path.getmtime(tmp) - age_s
    os.utime(tmp, (old, old))
    return tmp


APPLEDOUBLE = b"\x00\x05\x16\x07" + b"\x00" * 4092     # a macOS "._" partner's header


def test_a_hidden_audio_file_is_not_one_of_the_books_files(tmp_path):
    db, loc, book = _library(tmp_path)
    before = _folder_sig(book)
    tmp = _hidden_audio(book)
    (book / "._01.mp3").write_bytes(APPLEDOUBLE)
    (book / "._cover.jpg").write_bytes(APPLEDOUBLE)
    _scan(db, force=True)
    files = [r["file_path"] for r in db.get_book_files(str(book))]
    assert str(tmp) not in files and len(files) == 2
    assert _sig(db, book) == before == _folder_sig(book)
    assert abs(db.get_book(str(book)).duration - 2 * 40) < 2


def test_a_folder_with_only_a_hidden_audio_file_is_not_a_book(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = loc / "Other - Not A Book"
    d.mkdir()
    _hidden_audio(d)
    _scan(db, force=True)
    assert db.get_book(str(d)) is None


def test_a_hidden_image_is_never_the_cover(tmp_path):
    # The lone-image rule would otherwise take "._front.jpg" as the cover.
    db, loc, _ = _library(tmp_path)
    d = loc / "One - Image"
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    (d / "._front.jpg").write_bytes(APPLEDOUBLE)
    _scan(db, force=True)
    assert "._front" not in (db.get_book(str(d)).cover_path or "")
