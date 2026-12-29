"""Tag lookups by prefix take what was typed literally (2026-12-29). They used a bare LIKE, where
``_`` stands for any character and ``%`` for any text, so ``#sci_f`` also found ``sci-fi``."""
import pytest

from fabulor.db import LibraryDB

TAGS = ["sci-fi", "sci_fi", "100% done", "100 books", "back\\slash"]


@pytest.fixture
def db(tmp_path):
    db = LibraryDB(tmp_path / "library.db")
    for name in [*TAGS, "untagged"]:
        db.upsert_book({
            "path": f"/b/{name}", "folder_name_raw": name, "title": name, "author": "",
            "narrator": "", "duration": 100.0, "cover_path": "", "year": None,
        })
    for tag in TAGS:
        assert db.add_book_tag(f"/b/{tag}", tag) == "ok"
    return db


@pytest.mark.parametrize("typed, found", [
    ("sci_f", ["sci_fi"]),
    ("sci", ["sci-fi", "sci_fi"]),
    ("SCI-", ["sci-fi"]),
    ("100%", ["100% done"]),
    ("_", []),
    ("%", []),
    ("back\\", ["back\\slash"]),
    ("fi", []),
])
def test_a_prefix_is_matched_literally(db, typed, found):
    assert db.get_paths_for_tag_prefix(typed) == {f"/b/{t}" for t in found}
    assert db.get_tag_suggestions(typed, db.get_book_id("/b/untagged")) == found
