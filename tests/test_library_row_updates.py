"""The open Library's row-by-row update (folder-watch spec 5.3, Pryme 2026-12-23).

BookModel.sync_filtered shows a change as remove runs, at most one reorder (layoutChanged
with changePersistentIndexList), then insert runs. These tests drive it with random scan-like
changes under QAbstractItemModelTester, compare every result with a from-scratch filter and
sort, and check that a real QListView's current row and selection stay with their books.
"""
import random
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QItemSelectionModel
from PySide6.QtTest import QAbstractItemModelTester
from PySide6.QtWidgets import QApplication, QListView

from fabulor.models.book import Book
from fabulor.ui.library import BookModel


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


_WORDS = ["amber", "birch", "cedar", "dusk", "ember", "fjord", "grove", "heath", "isle",
          "juniper", "kestrel", "loch", "moor", "nettle", "oriel", "pine", "quill", "rowan"]
_T0 = datetime(2026, 1, 1)


def _book(rng, book_id):
    b = Book(path=f"/lib/{book_id}",
             title=f"{rng.choice(_WORDS)} {rng.choice(_WORDS)}",
             author=f"{rng.choice(_WORDS).title()} {rng.choice(_WORDS).title()}",
             narrator=rng.choice([None, "Ann Reader", "Bo Voice"]),
             duration=float(rng.randint(600, 90_000)),
             progress=rng.choice([0.0, 0.0, float(rng.randint(5, 500))]),
             year=rng.choice([None, rng.randint(1900, 2020)]),
             id=book_id,
             date_added=_T0 + timedelta(seconds=rng.randint(0, 50)))
    return b


def _fresh(model):
    """What the view should show: the same rule run from scratch on a copy."""
    other = BookModel()
    other._books = list(model._books)
    other._filter_text = model._filter_text
    other._sort_field = model._sort_field
    other._sort_direction = model._sort_direction
    other._finished_dates = dict(model._finished_dates)
    other._apply_filter_and_sort()
    return [b.id for b in other._filtered]


def _shown(model):
    return [model.index(r).data(Qt_UserRole_Book).id for r in range(model.rowCount())]


from fabulor.ui.library import ROLE_BOOK as Qt_UserRole_Book  # noqa: E402

_SORTS = ["title", "author", "duration", "progress", "year", "date_added", "last_played",
          "finished"]
_FILTERS = ["", "", "", "e", "@a", "_b", ">1950", "<1980", "=2001", "moor", "zzzz"]


def _random_change(rng, model, next_id):
    """One scan-like change: inserts, removals, re-reads (new title/author/duration/year),
    in any mix. Returns (upserts, removed_ids, next_id)."""
    upserts, removed = [], set()
    ids = [b.id for b in model._books]
    for _ in range(rng.randint(0, 4)):                       # inserted / unflagged
        upserts.append(_book(rng, next_id))
        next_id += 1
    for _ in range(rng.randint(0, 3)):                       # flagged missing
        if ids:
            removed.add(rng.choice(ids))
    for _ in range(rng.randint(0, 3)):                       # re-read
        if ids:
            i = rng.choice(ids)
            if i in removed:
                continue
            b = _book(rng, i)
            upserts.append(b)
    return upserts, removed, next_id


@pytest.mark.parametrize("seed", range(6))
def test_random_changes_match_a_fresh_sort(qapp, seed):
    rng = random.Random(seed)
    model = BookModel()
    tester = QAbstractItemModelTester(
        model, QAbstractItemModelTester.FailureReportingMode.Fatal)
    model._sort_field = rng.choice(_SORTS)
    model._sort_direction = rng.choice(["ascending", "descending"])
    model._filter_text = rng.choice(_FILTERS)
    books = [_book(rng, i) for i in range(1, 120)]
    model._finished_dates = {b.id: _T0 for b in books if rng.random() < 0.2}
    model.set_books(books)
    next_id = 1000
    kinds = set()
    for _ in range(300):
        upserts, removed, next_id = _random_change(rng, model, next_id)
        kinds.add(model.apply_book_changes(upserts, removed))
        assert _shown(model) == _fresh(model)
        assert [b.id for b in model._filtered] == _shown(model)
        if rng.random() < 0.05:                              # the search or sort changes
            model.filter_books(rng.choice(_FILTERS))
            model.sort_books(rng.choice(_SORTS), rng.choice(["ascending", "descending"]))
    assert "rows" in kinds
    del tester


def test_no_match_toggle_is_one_reset(qapp):
    rng = random.Random(1)
    model = BookModel()
    model.set_books([_book(rng, i) for i in range(1, 20)])
    model.filter_books("xyzzy")                              # no match: shows every book
    assert model._filter_no_match and model.rowCount() == 19
    resets = []
    model.modelReset.connect(lambda: resets.append(1))
    hit = _book(rng, 99)
    hit.title = "xyzzy found"
    assert model.apply_book_changes([hit], set()) == "reset"
    assert resets == [1] and _shown(model) == [99]


def _select(view, model, ids):
    sm = view.selectionModel()
    sm.clearSelection()
    for r in range(model.rowCount()):
        if model.index(r).data(Qt_UserRole_Book).id in ids:
            sm.select(model.index(r), QItemSelectionModel.SelectionFlag.Select)


def _selected_ids(view):
    return {i.data(Qt_UserRole_Book).id for i in view.selectionModel().selectedIndexes()}


@pytest.mark.parametrize("seed", range(4))
def test_current_row_and_selection_follow_their_books(qapp, seed):
    rng = random.Random(100 + seed)
    model = BookModel()
    view = QListView()
    view.setSelectionMode(QListView.SelectionMode.ExtendedSelection)
    view.setModel(model)
    model._sort_field = rng.choice(["title", "author", "duration", "year", "date_added"])
    model.set_books([_book(rng, i) for i in range(1, 80)])
    next_id = 1000
    for _ in range(200):
        ids = [b.id for b in model._filtered]
        cur_id = rng.choice(ids)
        view.setCurrentIndex(model.index(ids.index(cur_id)))
        chosen = set(rng.sample(ids, min(5, len(ids))))
        _select(view, model, chosen)
        upserts, removed, next_id = _random_change(rng, model, next_id)
        removed.discard(cur_id)
        model.apply_book_changes(upserts, removed)
        cur = view.currentIndex()
        assert cur.isValid() and cur.data(Qt_UserRole_Book).id == cur_id
        assert _selected_ids(view) == {i for i in chosen if i not in removed}


def test_metadata_edit_moves_the_row_with_signals(qapp):
    """update_book_metadata used to re-sort with no signal: the view kept the old order."""
    rng = random.Random(7)
    model = BookModel()
    view = QListView()
    view.setModel(model)
    books = [_book(rng, i) for i in range(1, 30)]
    model.set_books(books)
    first = model._filtered[0]
    view.setCurrentIndex(model.index(0))
    moved = []
    model.layoutChanged.connect(lambda *a: moved.append(1))
    model.update_book_metadata(first.id, "zzz last", first.author, first.narrator, first.year)
    assert moved == [1]
    assert _shown(model)[-1] == first.id
    assert view.currentIndex().data(Qt_UserRole_Book).id == first.id


def test_a_swallowed_press_takes_its_release_with_it(qapp, monkeypatch):
    """Pryme, 2026-12-23: the click block swallowed a press inside its 0.5 s but let the
    release through after it, which could arm a click-to-filter for the next click."""
    from types import SimpleNamespace
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from fabulor.ui import library as lib
    from fabulor.ui.library import LibraryPanel

    def ev(kind):
        return QMouseEvent(kind, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.LeftButton,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    now = [100.0]
    monkeypatch.setattr(lib.time, "monotonic", lambda: now[0])
    panel = SimpleNamespace(_click_block_until=100.5, _swallow_release=False)
    swallows = lambda kind: LibraryPanel._click_block_swallows(panel, ev(kind))
    P, R = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease
    assert swallows(P)                       # inside the window
    now[0] = 101.0                           # the window is over
    assert swallows(R)                       # ...but its release still goes with it
    assert not swallows(P) and not swallows(R)   # a later click goes through whole
    now[0] = 100.2
    panel._click_block_until = 100.5
    assert not swallows(R)                   # a release whose press got through: kept


def test_a_lost_release_does_not_eat_the_next_click(qapp, monkeypatch):
    """Pryme, 2026-12-23: if a swallowed press's release never arrives (the pointer left the
    window holding the button), the next press that gets through clears the pending release,
    so that click's release isn't swallowed."""
    from types import SimpleNamespace
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from fabulor.ui import library as lib
    from fabulor.ui.library import LibraryPanel

    def ev(kind):
        return QMouseEvent(kind, QPointF(5, 5), QPointF(5, 5), Qt.MouseButton.LeftButton,
                           Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    now = [100.0]
    monkeypatch.setattr(lib.time, "monotonic", lambda: now[0])
    panel = SimpleNamespace(_click_block_until=100.5, _swallow_release=False)
    swallows = lambda kind: LibraryPanel._click_block_swallows(panel, ev(kind))
    P, R = QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease
    assert swallows(P)                       # swallowed; its release never comes
    now[0] = 102.0
    assert not swallows(P)                   # a real click later
    assert not swallows(R)                   # ...keeps its release
