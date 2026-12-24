"""The lock covers the whole book (Pryme, round G, 2026-12-24): title, author, narrator and
year are locked together or not at all. Found on The Golden Notebook: a saved title edit
locked only the title, and a later author change in the file replaced the author with no
notice while the lock icon showed. Real scanner, real tagged MP3s."""
import os
import sqlite3
import sys

import pytest

from fabulor.db import LibraryDB

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_file_notice_db import Lib, write_tags  # noqa: E402

FIELDS = ("title", "author", "narrator", "year")
MINE = {"title": "The Golden Notebook (Mine)", "author": "D. Lessing",
        "narrator": "Juliet Stevenson", "year": 1962}
FILE_CHANGE = {"title": "The Golden Notebook: A Novel", "author": "Doris May Lessing",
               "narrator": "Nadia May", "year": 1963}
START = {"title": "The Golden Notebook", "author": "Doris Lessing",
         "narrator": "Jenny Agutter", "year": 1962}


@pytest.fixture
def lib(tmp_path):
    return Lib(tmp_path)


def _values(lib, path):
    b = lib.db.get_book_dict(path)
    return {"title": b["title"], "author": b["author"], "narrator": b["narrator"] or "",
            "year": b["year"]}


@pytest.mark.parametrize("edited,changed",
                         [(e, c) for e in FIELDS for c in FIELDS if e != c])
def test_an_edit_of_one_field_keeps_every_field_against_the_file(lib, edited, changed):
    a = lib.book("Doris Lessing - The Golden Notebook", START)
    lib.scan()
    lib.mine(a, **{edited: MINE[edited]})
    assert all(lib.db.get_metadata_locks(a).values()), "one saved edit locks all four"
    before = _values(lib, a)
    write_tags(a, {**START, changed: FILE_CHANGE[changed]})
    lib.scan(force=True)
    assert _values(lib, a) == before, "Pryme's values kept"
    assert lib.notice(a) == {changed: str(FILE_CHANGE[changed])}


def test_a_mixed_lock_left_by_an_older_build_becomes_a_whole_book_lock(tmp_path):
    lib = Lib(tmp_path)
    a = lib.book("Doris Lessing - The Golden Notebook", START)
    lib.scan()
    lib.db.update_book_metadata(a, "Mine", START["author"], START["narrator"], "1962")
    with sqlite3.connect(lib.db_path) as c:
        c.execute("UPDATE books SET title_locked = 1 WHERE path = ?", (a,))
        before = c.execute("SELECT title, author, narrator, year, file_title, tag_notice "
                           "FROM books WHERE path = ?", (a,)).fetchone()
    lib.db = LibraryDB(lib.db_path)                              # the update's migration
    assert lib.db.get_metadata_locks(a) == {f: True for f in FIELDS}
    with sqlite3.connect(lib.db_path) as c:
        assert c.execute("SELECT title, author, narrator, year, file_title, tag_notice "
                         "FROM books WHERE path = ?", (a,)).fetchone() == before
    assert lib.notice(a) == {}
    write_tags(a, {**START, "author": "Doris May Lessing"})
    lib.scan(force=True)
    assert _values(lib, a)["author"] == START["author"]
    assert lib.notice(a) == {"author": "Doris May Lessing"}


def test_set_metadata_locks_cannot_write_a_mixed_state(tmp_path):
    lib = Lib(tmp_path)
    a = lib.book("Doris Lessing - The Golden Notebook", START)
    lib.scan()
    lib.db.set_metadata_locks(a, True)
    assert lib.db.get_metadata_locks(a) == {f: True for f in FIELDS}
    lib.db.set_metadata_locks(a, False)
    assert lib.db.get_metadata_locks(a) == {f: False for f in FIELDS}
    with pytest.raises(TypeError):
        lib.db.set_metadata_locks(a, title=True, author=False, narrator=False, year=False)


def test_a_tag_that_appears_for_the_first_time_raises_the_notice(lib):
    no_narrator = {k: v for k, v in START.items() if k != "narrator"}
    a = lib.book("Doris Lessing - The Golden Notebook", no_narrator)
    lib.scan()
    lib.mine(a, title=MINE["title"])
    write_tags(a, {**no_narrator, "narrator": "Nadia May"})
    lib.scan(force=True)
    assert _values(lib, a)["narrator"] == ""
    assert lib.notice(a) == {"narrator": "Nadia May"}


def test_a_book_never_read_since_the_columns_were_added_stays_silent(lib):
    no_narrator = {k: v for k, v in START.items() if k != "narrator"}
    a = lib.book("Doris Lessing - The Golden Notebook", no_narrator)
    lib.scan()
    lib.mine(a, title=MINE["title"])
    with sqlite3.connect(lib.db_path) as c:                      # as the update leaves it
        c.execute("UPDATE books SET file_title = NULL, file_author = NULL, "
                  "file_narrator = NULL, file_year = NULL, file_rules = 0")
    write_tags(a, {**START, "narrator": "Nadia May"})
    lib.scan(force=True)
    assert lib.notice(a) == {}
    write_tags(a, {**START, "narrator": "Nadia May Again"})       # read since: notices again
    lib.scan(force=True)
    assert lib.notice(a) == {"narrator": "Nadia May Again"}


def test_use_files_keeps_the_lock_so_a_later_change_raises_a_notice_again(lib):
    a = lib.book("Doris Lessing - The Golden Notebook", START)
    lib.scan()
    lib.mine(a, title=MINE["title"])
    write_tags(a, {**START, "author": "Doris May Lessing"})
    lib.scan(force=True)
    offered = lib.notice(a)
    assert offered == {"author": "Doris May Lessing"}
    # "Use file's", as Book Detail does it: the offered values saved, the notice cleared,
    # the locks left alone.
    v = _values(lib, a)
    v.update(offered)
    lib.db.update_book_metadata(a, v["title"], v["author"], v["narrator"], str(v["year"]))
    lib.db.clear_tag_notice(a)
    assert all(lib.db.get_metadata_locks(a).values())
    write_tags(a, {**START, "author": "Doris Lessing (1919-2013)"})
    lib.scan(force=True)
    assert _values(lib, a)["author"] == "Doris May Lessing"
    assert lib.notice(a) == {"author": "Doris Lessing (1919-2013)"}


def test_after_unlocking_a_file_change_is_applied_with_no_notice(lib):
    a = lib.book("Doris Lessing - The Golden Notebook", START)
    lib.scan()
    lib.mine(a, title=MINE["title"])
    lib.db.set_metadata_locks(a, False)
    lib.db.settle_tag_notice(a)
    write_tags(a, {**START, "author": "Doris May Lessing", "title": "Golden Notebook"})
    lib.scan(force=True)
    assert _values(lib, a)["author"] == "Doris May Lessing"
    assert _values(lib, a)["title"] == "Golden Notebook"
    assert lib.notice(a) == {}
