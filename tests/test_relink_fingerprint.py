"""A moved book recognised by its fingerprint (round F item 4, 2026-12-24).

Before the name-and-duration rule (relink.match), a new folder and a gone row with the same
readable fingerprint (every file's name, size and modification time) are the same book, if
that fingerprint is unique both ways. No minimum length and no name test. Through the real
scanner on real (untagged) MP3 frames: a rename keeps the files' names, sizes and times, and
shutil.copytree keeps them too, which makes an identical copy."""
import shutil
from datetime import datetime, timedelta

from fabulor.db import LibraryDB
from fabulor.library import relink
from fabulor.library.scanner import ScannerWorker


def _write_mp3(path, seconds):
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
    path.write_bytes(frame * int(seconds / 0.026122))


class Lib:
    def __init__(self, tmp_path):
        self.db_path = str(tmp_path / "library.db")
        self.db = LibraryDB(self.db_path)
        self.loc = tmp_path / "books"
        self.loc.mkdir()
        self.db.add_scan_location(str(self.loc))

    def book(self, name, seconds=(40, 40)):
        d = self.loc / name
        d.mkdir()
        for i, s in enumerate(seconds, 1):
            _write_mp3(d / f"{i:02d}.mp3", s)
        return d

    def scan(self, force=False):
        worker = ScannerWorker(self.db_path, force_refresh=force)
        got = []
        worker.books_relinked.connect(lambda pairs: got.extend(pairs))
        worker.run_scan()
        return got

    def count(self):
        with self.db._get_conn() as c:
            return c.execute("SELECT COUNT(*) FROM books").fetchone()[0]


def test_an_untagged_book_renamed_completely_keeps_everything(tmp_path):
    lib = Lib(tmp_path)
    old = lib.book("Some Author - Some Book")
    lib.scan()
    book = lib.db.get_book(str(old))
    lib.db.update_progress(str(old), 55.0)
    now = datetime.now()
    lib.db.write_session(str(old), book.title, book.author, book.duration,
                         now - timedelta(minutes=5), now, 0.0, 55.0, 55.0, 300.0,
                         book_id=book.id)
    lib.db.add_book_tag(str(old), "scifi", book_id=book.id)
    lib.db.update_book_metadata(str(old), "My Title", "Some Author", "", "")
    lib.db.set_metadata_locks(str(old), title=True, author=False, narrator=False, year=False)
    custom = tmp_path / "custom.jpg"
    custom.write_bytes(b"jpg")
    lib.db.upsert_cover(str(old), str(custom), False, True, "fit", 1)

    new = lib.loc / "Qwerty Zxcv"          # nothing in common with the old name
    shutil.move(str(old), str(new))
    assert not relink.is_same_book(
        {"path": str(new), "folder_name_raw": new.name, "title": new.name, "author": "",
         "duration": book.duration}, lib.db.get_book_dict(str(old)) or
        {"id": book.id, "path": str(old), "folder_name_raw": old.name, "title": "My Title",
         "author": "Some Author", "duration": book.duration})       # the old rule says no
    got = lib.scan()

    assert got == [(book.id, str(old), str(new))]
    assert lib.count() == 1
    row = lib.db.get_book_dict(str(new))
    assert row["id"] == book.id and row["progress"] == 55.0
    assert row["title"] == "My Title" and row["title_locked"]
    with lib.db._get_conn() as c:
        assert c.execute("SELECT COUNT(*) FROM listening_sessions WHERE book_id=?",
                         (book.id,)).fetchone()[0] == 1
    assert lib.db.get_book_tags(book.id) == ["scifi"]
    assert str(custom) in [c["file_path"] for c in lib.db.get_covers_for_book(str(new))]


def test_a_book_under_60_seconds_renamed_is_recognised(tmp_path):
    lib = Lib(tmp_path)
    old = lib.book("Short One", seconds=(30,))
    lib.scan()
    bid = lib.db.get_book(str(old)).id
    new = lib.loc / "Something Else Entirely"
    shutil.move(str(old), str(new))
    assert lib.scan() == [(bid, str(old), str(new))]
    assert lib.count() == 1


def test_two_identical_copies_that_both_disappear_are_not_matched_by_fingerprint(tmp_path):
    lib = Lib(tmp_path)
    a = lib.book("Copy Alpha")
    b = lib.loc / "Copy Beta"
    shutil.copytree(a, b)                   # the same names, sizes and times
    lib.scan()
    ids = {lib.db.get_book(str(a)).id, lib.db.get_book(str(b)).id}
    assert lib.db.get_book_dict(str(a))["content_sig"] == \
        lib.db.get_book_dict(str(b))["content_sig"]
    c, d = lib.loc / "Renamed Gamma", lib.loc / "Renamed Delta"
    shutil.move(str(a), str(c))
    shutil.move(str(b), str(d))
    assert lib.scan() == []                 # ambiguous: left to the name rule, which says no
    assert lib.db.get_book(str(c)).id not in ids
    assert lib.db.get_book(str(d)).id not in ids


def test_a_copy_made_while_the_original_stays_is_a_separate_book(tmp_path):
    lib = Lib(tmp_path)
    a = lib.book("Original")
    lib.scan()
    aid = lib.db.get_book(str(a)).id
    b = lib.loc / "Its Copy"
    shutil.copytree(a, b)
    assert lib.scan() == []
    assert lib.db.get_book(str(a)).id == aid
    assert lib.db.get_book(str(b)).id != aid
    assert lib.count() == 2


def test_a_rename_while_playing_moves_the_loaded_book_in_memory(tmp_path):
    """The scanner's relink of the loaded book reaches MainWindow._on_books_relinked, which
    swaps the player's paths without a reload (test_relink_inmemory has the swap itself)."""
    from types import SimpleNamespace

    from fabulor.app import MainWindow
    import os
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    from test_relink_inmemory import _main_window
    lib = Lib(tmp_path)
    old = lib.book("Being Played")
    lib.scan()
    bid = lib.db.get_book(str(old)).id
    mw = _main_window(str(old), SimpleNamespace(id=bid, path=str(old)))
    new = lib.loc / "Zzz Totally New"
    shutil.move(str(old), str(new))
    got = lib.scan()
    assert got == [(bid, str(old), str(new))]
    MainWindow._on_books_relinked(mw, got)
    assert mw.current_file == str(new)
    assert mw.player._play_target == str(new) + "/01.mp3"


def test_an_unreadable_fingerprint_decides_nothing():
    meta = {"path": "/n", "content_sig": "!abc", "duration": 10, "title": "x", "author": ""}
    row = {"id": 1, "path": "/o", "content_sig": "!abc", "duration": 10, "title": "y",
           "author": ""}
    assert relink.match([meta], [row]) == ([], [])
    assert relink.matched_paths([meta], [row]) == set()
    good = dict(meta, content_sig="abc"), dict(row, content_sig="abc")
    assert relink.match([good[0]], [good[1]])[0] == [good]
    assert relink.matched_paths([good[0]], [good[1]]) == {"/n"}
