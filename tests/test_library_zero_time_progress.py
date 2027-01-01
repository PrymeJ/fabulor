"""A book whose time reads 0:00:00 in the Library has no progress there.

The Library shows time at the book's own speed, so at 2.1x a place 1.35 s in reads 0:00:00. The
limit used to be one second of the book: such a book drew a bar and stood under Progress.
"""
import pytest
from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem

from fabulor.db import LibraryDB
from fabulor.models.book import Book, shows_progress
from fabulor.ui.library import BookDelegate, BookModel


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _book(book_id, progress, speed, **kw):
    return Book(path=f"/lib/{book_id}", title=f"t{book_id}", id=book_id, duration=5000.0,
                progress=progress, speed=speed, **kw)


@pytest.mark.parametrize("progress", [0.0, 0.05, 0.99, 1.0, 1.04, 1.35, 2.0, 2.1, 2.2, 7.9, 60.0])
@pytest.mark.parametrize("speed", [0.5, 1.0, 1.7, 2.1, 7.8])
def test_progress_is_shown_exactly_when_the_time_is_not_zero(progress, speed):
    book = _book(1, progress, speed)
    has_progress = BookDelegate._resolve_playback(None, book, progress, 5000.0)[4]
    assert has_progress == (BookDelegate._fmt(progress / speed) != "0:00:00")


def test_nothing_stored_is_no_progress():
    assert not shows_progress(None, None)
    assert not shows_progress(None, 2.0)
    assert shows_progress(1.5, None)        # no speed of its own: the Library shows 1x


def test_the_sorts(qapp):
    model = BookModel()
    model.set_books([_book(1, 1.35, 2.1), _book(2, 3.0, 2.1), _book(3, 0.0, 1.0),
                     _book(4, 1.35, 1.0)])
    model.sort_books("progress", "ascending")
    # Without a progress: at the end, by title.
    assert [b.id for b in model._filtered] == [4, 2, 1, 3]
    model.sort_books("progress", "descending")
    assert [b.id for b in model._filtered] == [2, 4, 1, 3]
    model.sort_books("last_played", "ascending")
    assert {b.id for b in model._filtered} == {2, 4}


def _with_books(tmp_path, *progresses):
    db = LibraryDB(str(tmp_path / "library.db"))
    ids = []
    for n, progress in enumerate(progresses):
        db.upsert_book({"path": f"/lib/{n}", "title": f"t{n}", "author": "a", "duration": 5000.0,
                        "progress": progress})
        ids.append(db.get_book(f"/lib/{n}").id)
    return db, ids


def test_the_sort_menu_offers_progress_only_when_a_book_shows_one(tmp_path):
    db, ids = _with_books(tmp_path, 0.05, 1.35, None)
    assert not db.has_books_with_progress({ids[1]: 2.1}.get)
    assert db.has_books_with_progress({ids[1]: 1.0}.get)
    assert db.has_books_with_progress()


def test_a_slower_book_behind_a_faster_one_counts(tmp_path):
    db, ids = _with_books(tmp_path, 3.0, 1.5)
    assert db.has_books_with_progress({ids[0]: 7.8, ids[1]: 1.0}.get)


def test_the_slowest_speed_there_is(tmp_path):
    db, ids = _with_books(tmp_path, 0.3, 0.24)
    assert db.has_books_with_progress(lambda i: 0.25)
    assert not db.has_books_with_progress(lambda i: 0.35)


def test_speeds_are_asked_for_the_furthest_book_only(tmp_path):
    db, ids = _with_books(tmp_path, *[10.0 * n for n in range(1, 30)])
    asked = []
    assert db.has_books_with_progress(lambda i: asked.append(i) or 2.0)
    assert asked == [ids[-1]]


@pytest.mark.parametrize("progress,toggles", [(0.0, False), (0.05, False), (1.35, False),
                                              (500.0, True)])
@pytest.mark.parametrize("mode", ["1 per row", "2 per row", "3 per row", "Square", "List"])
def test_a_click_on_the_time_opens_a_book_without_progress(qapp, mode, progress, toggles):
    """It used to switch a time that isn't shown, and the book didn't open."""
    model = BookModel()
    model.set_books([_book(1, progress, 2.1)])
    delegate = BookDelegate(theme={})
    delegate._view_mode = mode
    option = QStyleOptionViewItem()
    option.rect = QRect(0, 0, 290, 200 if mode != "List" else 26)
    index = model.index(0, 0)
    at = QPointF(delegate._time_label_rect(option, index).center())
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        event = QMouseEvent(kind, at, at, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
        assert delegate.editorEvent(event, model, option, index) == toggles
    assert delegate.last_event_was_toggle == toggles
