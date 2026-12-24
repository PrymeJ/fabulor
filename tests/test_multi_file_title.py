"""A multi-file book's title (Pryme, round G, 2026-12-24): one file as before; several with
the same title tag, that title; differing or partly missing, the album tag if every file
that has one agrees; otherwise the folder name. Real scanner, real tagged MP3s. A locked
book read under the old rule gets no notice from the new one."""
import os
import sqlite3

import pytest

from fabulor.db import FILE_RULES, LibraryDB
from fabulor.library.scanner import ScannerWorker, multi_file_title

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)


def make(folder, files):
    """``files``: one dict of tags per file (title, album, author)."""
    from mutagen.id3 import ID3, TALB, TIT2, TPE1
    os.makedirs(folder, exist_ok=True)
    for i, tags in enumerate(files, 1):
        path = os.path.join(folder, f"{i:02}.mp3")
        with open(path, "wb") as fh:
            fh.write(FRAME * 200)
        id3 = ID3()
        for key, frame in (("title", TIT2), ("album", TALB), ("author", TPE1)):
            if tags.get(key):
                id3.add(frame(encoding=3, text=tags[key]))
        if tags:
            id3.save(path)
    return folder


@pytest.fixture
def lib(tmp_path):
    root = tmp_path / "books"
    root.mkdir()
    db = LibraryDB(str(tmp_path / "lib.db"))
    db.add_scan_location(str(root))
    return root, db


def _scan(db, force=False):
    ScannerWorker(str(db.db_path), force_refresh=force).run_scan()


A = "Doris Lessing"


@pytest.mark.parametrize("files,expected", [
    # one file: its own title tag, as before
    ([{"title": "Track Title", "album": "The Album", "author": A}], "Track Title"),
    # several, all the same title
    ([{"title": "Same", "album": "Alb", "author": A}, {"title": "Same", "album": "Alb"}],
     "Same"),
    # differing titles, agreeing album
    ([{"title": "Part 1", "album": "The Golden Notebook", "author": A},
      {"title": "Part 2", "album": "The Golden Notebook"}], "The Golden Notebook"),
    # partly missing titles, the album where present
    ([{"title": "Part 1", "author": A}, {"album": "The Golden Notebook"}],
     "The Golden Notebook"),
    # differing titles, albums disagree: the folder name
    ([{"title": "Part 1", "album": "Vol 1", "author": A},
      {"title": "Part 2", "album": "Vol 2"}], "Folder Title"),
    # differing titles, no album: the folder name
    ([{"title": "Part 1", "author": A}, {"title": "Part 2"}], "Folder Title"),
])
def test_the_title_rule(lib, files, expected):
    root, db = lib
    path = make(str(root / "Doris Lessing - Folder Title"), files)
    _scan(db)
    assert db.get_book_dict(path)["title"] == expected


def test_the_rule_on_its_own():
    assert multi_file_title(["A", "A"], [None, None]) == "A"
    assert multi_file_title(["A", "B"], ["X", None]) == "X"
    assert multi_file_title(["A", None], ["X", "X"]) == "X"
    assert multi_file_title(["A", "B"], ["X", "Y"]) is None
    assert multi_file_title([None, None], ["X", "X"]) is None    # no title tag at all


def test_a_locked_book_read_under_the_old_rule_gets_no_notice(lib):
    """The stored file title came from the first file (rules 1). The new rule gives the
    album: stored silently, no notice, Pryme's title kept. A later real change notices."""
    root, db = lib
    files = [{"title": "Part 1", "album": "The Golden Notebook", "author": A},
             {"title": "Part 2", "album": "The Golden Notebook"}]
    path = make(str(root / "Doris Lessing - Folder Title"), files)
    _scan(db)
    db.update_book_metadata(path, "My Title", A, "", "")
    db.set_metadata_locks(path, True)
    with sqlite3.connect(str(db.db_path)) as c:                   # as the old rule left it
        c.execute("UPDATE books SET file_title = 'Part 1', file_rules = 1")
    _scan(db, force=True)
    assert db.get_file_notice(path) == {}
    assert db.get_book_dict(path)["title"] == "My Title"
    with sqlite3.connect(str(db.db_path)) as c:
        assert c.execute("SELECT file_title, file_rules FROM books").fetchone() == \
            ("The Golden Notebook", FILE_RULES)
    from mutagen.id3 import ID3, TALB
    for name in ("01.mp3", "02.mp3"):
        id3 = ID3(os.path.join(path, name))
        id3.add(TALB(encoding=3, text="The Golden Notebook (Unabridged)"))
        id3.save()
    _scan(db, force=True)
    assert db.get_file_notice(path) == {"title": "The Golden Notebook (Unabridged)"}


def test_a_title_that_appears_only_because_of_the_new_rule_is_silent(lib):
    """The first file had no title tag, so the old rule stored none; the new rule finds the
    album. On a locked book that is not a tag appearing: stored silently, no notice."""
    root, db = lib
    files = [{"album": "The Golden Notebook", "author": A},
             {"title": "Part 2", "album": "The Golden Notebook"}]
    path = make(str(root / "Doris Lessing - Folder Title"), files)
    _scan(db)
    db.update_book_metadata(path, "My Title", A, "", "")
    db.set_metadata_locks(path, True)
    with sqlite3.connect(str(db.db_path)) as c:
        c.execute("UPDATE books SET file_title = NULL, file_rules = 1")
    _scan(db, force=True)
    assert db.get_file_notice(path) == {}
    assert db.get_book_dict(path)["title"] == "My Title"


def test_a_file_that_cannot_be_read_has_no_say(lib):
    """Round H item 5: a damaged file is not "no title tag", so it doesn't turn a shared
    title into the album name."""
    import mutagen
    root, db = lib
    book = make(str(root / f"{A} - Damaged"),
                [{"title": "Same", "album": "Alb", "author": A}, {"title": "Same", "album": "Alb"}])
    bad = os.path.join(book, "03.mp3")
    with open(bad, "wb") as fh:
        fh.write(b"\x00" * 64)
    try:
        assert mutagen.File(bad) is None
    except Exception:
        pass                                   # unreadable either way
    _scan(db)
    assert db.get_book(book).title == "Same"
