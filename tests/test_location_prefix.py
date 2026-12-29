"""A location's queries touch only the books inside it (2026-12-29).

They used ``path LIKE 'location/%'``, where ``_`` stands for any character and ASCII case is
ignored: removing one location hid the books of another whose name differed only there."""
import pytest

from fabulor.db import LibraryDB

LOC = "/a/Book_1"


@pytest.fixture(params=["/a/BookX1", "/a/book_1", "/a/Book_12"])
def two_locations(request, tmp_path):
    db = LibraryDB(tmp_path / "library.db")
    other = request.param
    for loc in (LOC, other):
        db.add_scan_location(loc)
        db.upsert_book({
            "path": f"{loc}/x", "folder_name_raw": "x", "title": "x", "author": "",
            "narrator": "", "duration": 100.0, "cover_path": "", "year": None,
        })
    return db, other


def test_listing_a_location_leaves_out_its_lookalike(two_locations):
    db, _ = two_locations
    assert db.get_visible_book_paths_under(LOC) == {f"{LOC}/x"}
    assert db.get_non_deleted_book_paths_under(LOC) == {f"{LOC}/x"}


def test_removing_a_location_keeps_its_lookalikes_books(two_locations):
    db, other = two_locations
    db.remove_scan_location(LOC)
    assert db.get_visible_book_paths_under(LOC) == set()
    assert db.get_visible_book_paths_under(other) == {f"{other}/x"}


def test_adding_a_location_back_restores_only_its_own_books(two_locations):
    db, other = two_locations
    db.remove_scan_location(LOC)
    db.remove_scan_location(other)
    db.restore_books_under_path(LOC)
    assert db.get_visible_book_paths_under(LOC) == {f"{LOC}/x"}
    assert db.get_visible_book_paths_under(other) == set()


@pytest.mark.parametrize("loc", ["/", "/a/", "/a/100%", "/a/Çağrı"])
def test_other_location_names_still_match(tmp_path, loc):
    db = LibraryDB(tmp_path / "library.db")
    path = loc.rstrip("/") + "/x"
    db.upsert_book({
        "path": path, "folder_name_raw": "x", "title": "x", "author": "",
        "narrator": "", "duration": 100.0, "cover_path": "", "year": None,
    })
    assert db.get_visible_book_paths_under(loc) == {path}
