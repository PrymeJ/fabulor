"""The cover grid of an open tag (ui/tag_manager.py, _TagBookGrid and _CoverCanvas): one widget
draws every cover, so everything Qt did per widget (pointer shape, tooltips, which cover a click
meant) is worked out from a position. Real TagManagerWidget, real database, real mouse events.

How it looks was compared with the widget-per-book grid picture by picture when it was replaced
(2027-01-01); only what can break later is pinned here."""
import os
import sqlite3

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt, QThreadPool
from PySide6.QtGui import QColor, QCursor, QHelpEvent, QKeyEvent, QPixmap, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from fabulor.db import LibraryDB
from fabulor.ui import app_tooltip
from fabulor.ui.cover_memory import COVERS
from fabulor.ui.tag_manager import TagManagerWidget

LEFT, RIGHT, NO_KEY = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier
HAND, ARROW = Qt.CursorShape.PointingHandCursor, Qt.CursorShape.ArrowCursor
GAP = QPoint(48, 20)        # between the first two covers


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


class Panel:
    """The Tags panel in a window the size of the app's, with a tag of `count` books open."""

    def __init__(self, tmp_path, count, colour="red", others=None):
        self.dir = tmp_path
        self.db = LibraryDB(str(tmp_path / "library.db"))
        with sqlite3.connect(self.db.db_path) as conn:
            for i in range(count):
                book_id = conn.execute(
                    "INSERT INTO books (path, title, author, duration, cover_path) VALUES (?, ?, 'A', 60, ?)",
                    (f"/b{i:04}", f"Book {i:04}", self.cover(colour))).lastrowid
                conn.execute("INSERT INTO book_tags (book_path, tag, book_id) VALUES (?, 't', ?)",
                             (f"/b{i:04}", book_id))
            # More tags, on the same books: {name: how many}
            for tag, n in (others or {}).items():
                conn.execute("INSERT INTO book_tags (book_path, tag, book_id) "
                             "SELECT path, ?, id FROM books ORDER BY id LIMIT ?", (tag, n))
        self.window = QWidget()
        self.window.resize(300, 564)
        self.tip = app_tooltip.install(QApplication.instance(), self.window)
        self.tags = TagManagerWidget(self.db, "", self.window)
        self.tags.setGeometry(0, 56, 270, 500)
        self.tags.on_theme_changed("The Color Purple")
        self.opened = []
        self.tags.detail_requested.connect(self.opened.append)
        QCursor.setPos(QPoint(700, 700))
        self.window.show()
        self.open()

    def cover(self, colour):
        path = str(self.dir / f"{colour}.png")
        if not os.path.exists(path):
            pixmap = QPixmap(60, 90)
            pixmap.fill(QColor(colour))
            pixmap.save(path)
        return path

    def open(self, tag="t"):
        self.tags._open_tag(tag)
        settle()

    def back_and_open(self, tag):
        self.tags._show_list()
        settle()
        self.open(tag)

    @property
    def grid(self):
        return self.tags._book_grid

    @property
    def canvas(self):
        return self.grid._container

    def at(self, index):
        return self.canvas.rect_of(index).center()

    def move(self, pos):
        QCursor.setPos(self.canvas.mapToGlobal(pos))
        QTest.mouseMove(self.canvas, pos)
        QApplication.processEvents()

    def click(self, pos, button=LEFT):
        QTest.mouseClick(self.canvas, button, NO_KEY, pos)

    def key(self, key, modifiers=NO_KEY):
        QApplication.sendEvent(self.grid, QKeyEvent(QEvent.Type.KeyPress, key, modifiers))

    def colour(self, index):
        picture = self.canvas.grab(self.canvas.rect_of(index)).toImage()
        return picture.pixelColor(23, 23).name()

    def paths(self):
        return [b['path'] for b in self.grid.books]

    def pointer(self):
        return self.canvas.cursor().shape()

    def wake(self):
        """What the hover delay does when it runs out."""
        assert self.tip._filter._wake.isActive()
        self.tip._filter._wake.stop()
        self.tip._filter._on_wake()


def settle():
    for _ in range(4):
        QApplication.processEvents()
        QThreadPool.globalInstance().waitForDone()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QApplication.processEvents()


@pytest.fixture
def panel(app, tmp_path):
    made = []

    def make(count, **kwargs):
        made.append(Panel(tmp_path, count, **kwargs))
        return made[-1]
    COVERS.full.clear()
    COVERS.scaled.clear()
    yield make
    for p in made:
        app.removeEventFilter(p.tip._filter)
        p.tags.hide()
        p.window.close()
        p.window.deleteLater()
    app_tooltip._instance = None
    COVERS.full.clear()
    settle()


# ── Cost ─────────────────────────────────────────────────────────────────────

def test_a_big_tag_makes_no_more_widgets_and_reads_only_the_covers_on_screen(panel, tmp_path):
    (tmp_path / "small").mkdir()
    small, big = Panel(tmp_path / "small", 5), panel(1000)
    assert len(big.tags.findChildren(QWidget)) - len(small.tags.findChildren(QWidget)) == 0
    assert len(big.grid.books) == 1000
    assert len(big.canvas._copies) <= 45
    QApplication.instance().removeEventFilter(small.tip._filter)
    small.window.close()


def test_one_query_brings_the_active_covers(panel):
    p = panel(3)
    with sqlite3.connect(p.db.db_path) as conn:
        for path, name, active in (("/b0000", "old", 0), ("/b0000", "new", 1), ("/b0001", "off", 0)):
            conn.execute("INSERT INTO book_covers (book_path, file_path, is_locked, is_active, fit_mode, "
                         "sort_order, added_at) VALUES (?, ?, 0, ?, 'fit', 0, 'x')", (path, name, active))
    books = p.db.get_books_by_tag("t")
    assert [b["active_cover_path"] for b in books] == ["new", None, None]
    assert [b["active_cover_path"] for b in books] == [p.db.get_active_cover_path(b["path"]) for b in books]


# ── Clicks and the pointer ───────────────────────────────────────────────────

def test_left_click_removes_that_book_and_right_click_opens_it(panel):
    p = panel(12)
    p.click(p.at(6), RIGHT)
    assert p.opened == ["/b0006"] and len(p.paths()) == 12
    p.click(p.at(6))
    assert "/b0006" not in p.paths() and len(p.paths()) == 11
    assert "/b0006" not in [b["path"] for b in p.db.get_books_by_tag("t")]
    assert p.tags._book_count_label.text() == "11 books"


@pytest.mark.parametrize("where", ["between", "below", "beside"])
def test_a_click_off_the_covers_reaches_the_panel(panel, where):
    p = panel(7)
    pos = {"between": GAP, "below": QPoint(20, 300), "beside": p.at(6) + QPoint(50, 0)}[where]
    p.tags._toggle_color_picker()
    assert p.tags._reserved_layout.currentWidget() is p.tags._color_picker_row
    p.click(pos)
    assert p.tags._reserved_layout.currentWidget() is p.tags._reserved_empty
    p.tags._on_delete_tag()
    assert p.tags._confirming_delete
    p.click(pos)
    assert not p.tags._confirming_delete
    assert len(p.paths()) == 7


def test_a_click_on_a_cover_while_locked_only_unlocks(panel):
    p = panel(7)
    for lock in (p.tags._toggle_color_picker, p.tags._on_delete_tag):
        lock()
        assert p.grid._locked
        p.click(p.at(2))
        assert not p.grid._locked and len(p.paths()) == 7
    assert len(p.db.get_books_by_tag("t")) == 7


def test_pointer_is_a_hand_only_over_a_cover_that_can_be_clicked(panel):
    p = panel(7)
    for pos, shape in ((p.at(0), HAND), (GAP, ARROW), (p.at(1), HAND), (QPoint(20, 48), ARROW),
                       (p.at(6), HAND), (p.at(6) + QPoint(50, 0), ARROW), (QPoint(20, 300), ARROW)):
        p.move(pos)
        assert p.pointer() == shape, pos
    p.move(p.at(0))
    p.tags._toggle_color_picker()           # the mouse stays where it is
    assert p.pointer() == ARROW
    p.move(p.at(1))
    assert p.pointer() == ARROW
    p.tags._show_reserved("none")
    assert p.pointer() == HAND


def test_pointer_follows_what_comes_under_a_still_mouse(panel):
    p = panel(203)
    p.move(p.at(0))
    bar = p.grid.verticalScrollBar()
    for value, shape in ((25, ARROW), (30, HAND), (75, ARROW), (0, HAND)):     # 25, 75: between rows
        bar.setValue(value)
        assert p.pointer() == shape, value


def test_pointer_after_the_last_cover_under_it_was_removed(panel):
    p = panel(7)
    p.move(p.at(6))
    p.click(p.at(6))
    assert len(p.paths()) == 6 and p.pointer() == ARROW


# ── Tooltips ─────────────────────────────────────────────────────────────────

def test_tooltip_changes_from_one_cover_to_the_next(panel):
    """Without any ToolTip event from Qt: none comes while the blur grab runs."""
    p = panel(12)
    p.move(p.at(0))
    assert not p.tip.isVisible()
    p.wake()
    assert p.tip.isVisible() and p.tip.text() == "Book 0000"
    p.move(p.at(0) + QPoint(5, 5))              # still the same cover
    assert p.tip.isVisible() and not p.tip._filter._wake.isActive()
    p.move(p.at(1))
    assert not p.tip.isVisible()                # never the title of the cover before
    assert p.tip._filter._wake.interval() == app_tooltip._WAKE_DELAY_AWAKE_MS
    p.wake()
    assert p.tip.isVisible() and p.tip.text() == "Book 0001"


def test_no_tooltip_in_a_gap(panel):
    p = panel(12)
    p.move(p.at(0))
    p.wake()
    p.move(GAP)
    assert not p.tip.isVisible() and not p.tip._filter._wake.isActive()
    p.move(p.at(1))                             # waiting for this one ...
    p.move(GAP)                                 # ... and gone before it came
    assert not p.tip._filter._wake.isActive()


def test_two_books_with_the_same_title_are_two_tooltips(panel):
    p = panel(3)
    for book in p.canvas.books:
        book["title"] = "Same"
    p.move(p.at(0))
    p.wake()
    p.move(p.at(1))
    assert not p.tip.isVisible()
    p.wake()
    assert p.tip.isVisible() and p.tip.source_index == "/b0001"


def test_tooltip_survives_the_blur_grab_and_still_changes_after_it(panel):
    p = panel(12)
    p.move(p.at(0))
    p.wake()
    for _ in range(3):
        with app_tooltip.suppress_for_grab():
            p.tags.hide()
            assert not p.tip.isVisible()
            p.tags.show()
        assert p.tip.isVisible() and p.tip.text() == "Book 0000"
    p.move(p.at(1))
    with app_tooltip.suppress_for_grab():       # a grab must not restart or drop the wait
        p.tags.hide()
        p.tags.show()
    p.wake()
    assert p.tip.text() == "Book 0001" and p.tip.isVisible()


def test_qts_own_tooltip_event_tells_covers_apart_too(panel):
    p = panel(12)
    for index in (3, 4):
        pos = p.at(index)
        QApplication.sendEvent(p.canvas, QHelpEvent(QEvent.Type.ToolTip, pos, p.canvas.mapToGlobal(pos)))
        assert p.tip.isVisible() and p.tip.text() == f"Book {index:04}"
    QApplication.sendEvent(p.canvas, QHelpEvent(QEvent.Type.ToolTip, GAP, p.canvas.mapToGlobal(GAP)))
    assert not p.tip.isVisible()


# ── Covers ───────────────────────────────────────────────────────────────────

def test_a_cover_dropped_from_memory_stays_on_screen(panel):
    p = panel(3)
    assert p.colour(0) == "#ff0000"
    COVERS.full.clear()
    for b in p.grid.books:
        os.path.exists(b["cover_path"]) and os.remove(b["cover_path"])
    p.canvas.update()
    settle()
    assert p.colour(0) == "#ff0000"


def test_a_shrunk_copy_in_memory_is_enough(panel, monkeypatch):
    p = panel(3)
    blue = QPixmap(88, 88)
    blue.fill(QColor("blue"))
    monkeypatch.setattr(COVERS, "reached", True)
    COVERS.scaled[(p.grid.books[0]["book_id"], 88, 88)] = blue
    p.canvas.set_books(p.grid.books)
    assert p.colour(0) == "#0000ff"             # at once, nothing read from disk


def test_a_changed_cover_shows_after_a_reload_with_no_placeholder_in_between(panel):
    p = panel(3)
    with sqlite3.connect(p.db.db_path) as conn:
        conn.execute("UPDATE books SET cover_path = ? WHERE path = '/b0000'", (p.cover("blue"),))
    p.tags._open_tag("t")
    assert p.colour(0) == "#ff0000"             # the new one is still being read
    settle()
    assert p.colour(0) == "#0000ff"


def test_a_picture_asked_for_before_a_reload_is_not_used(panel):
    p = panel(3)
    p.tags._open_tag("t")
    p.colour(0)
    stale = next(iter(p.canvas._loading))
    p.tags._open_tag("t")
    p.canvas._on_cover_loaded(stale, QPixmap(p.cover("blue")).toImage())
    assert p.colour(0) == "#ff0000"
    settle()
    assert p.colour(0) == "#ff0000"


def test_removed_books_are_gray_and_books_without_a_cover_get_the_placeholder(panel):
    p = panel(3)
    with sqlite3.connect(p.db.db_path) as conn:
        conn.execute("UPDATE books SET is_excluded = 1 WHERE path = '/b0000'")
        conn.execute("UPDATE books SET cover_path = NULL WHERE path = '/b0001'")
    p.open()
    gray = QColor(p.colour(0))
    assert gray.red() == gray.green() == gray.blue() != 255
    assert p.colour(2) == "#ff0000"
    border = p.canvas.grab(p.canvas.rect_of(1)).toImage().pixelColor(0, 20).name()
    assert border == p.tags._placeholder_color_tags.lower()
    p.grid.set_placeholder_color("#123456")     # a theme change
    assert p.canvas.grab(p.canvas.rect_of(1)).toImage().pixelColor(0, 20).name() == "#123456"


# ── Keyboard, wheel ──────────────────────────────────────────────────────────

def test_enter_and_space_never_start_a_cursor(panel):
    p = panel(7)
    p.move(p.at(3))
    for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
        p.key(key)
        assert p.grid.kbdnav_pos() is None and len(p.paths()) == 7


def test_keyboard_removal_keeps_the_cursor_on_the_closest_cover(panel):
    p = panel(7)
    for key in (Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Right):
        p.key(key)
    assert p.grid.kbdnav_pos() == (1, 1) and p.canvas.ring_index == 6
    p.key(Qt.Key.Key_Return)
    assert p.paths()[-1] == "/b0005"
    assert p.grid.kbdnav_pos() == (1, 0) and p.canvas.ring_index == 5
    p.key(Qt.Key.Key_Return, Qt.KeyboardModifier.AltModifier)
    assert p.opened == ["/b0005"] and len(p.paths()) == 6


def test_first_arrow_starts_from_the_cover_under_the_mouse_also_after_scrolling(panel):
    p = panel(203)
    p.move(p.at(7))
    p.key(Qt.Key.Key_Right)
    assert p.grid.kbdnav_pos() == (1, 2)
    p.grid.set_kbdnav_pos(None)
    p.grid.verticalScrollBar().setValue(500)    # ten rows, the mouse still
    p.key(Qt.Key.Key_Right)
    assert p.grid.kbdnav_pos() == (11, 2)


def test_wheel_rests_on_a_row_or_at_the_very_end(panel):
    p = panel(203)
    bar, seen = p.grid.verticalScrollBar(), []
    for _ in range(60):
        QApplication.sendEvent(p.grid.viewport(), QWheelEvent(
            QPointF(50, 50), QPointF(p.grid.viewport().mapToGlobal(QPoint(50, 50))), QPoint(), QPoint(0, -120),
            Qt.MouseButton.NoButton, NO_KEY, Qt.ScrollPhase.NoScrollPhase, False))
        QApplication.processEvents()
        seen.append(bar.value())
    assert seen[-1] == bar.maximum() == 41 * 50 - 3 - p.grid.viewport().height()
    assert all(v % 50 == 0 for v in seen if v != bar.maximum()) and len(set(seen)) > 5


@pytest.mark.parametrize("rows", [8, 9, 10, 41])
def test_the_wheel_gets_to_the_end_and_back_to_the_top(panel, rows):
    """Eight rows can scroll by less than a row: going up snapped back to the end."""
    p = panel(rows * 5)
    bar = p.grid.verticalScrollBar()

    def wheel(delta):
        QApplication.sendEvent(p.grid.viewport(), QWheelEvent(
            QPointF(50, 50), QPointF(p.grid.viewport().mapToGlobal(QPoint(50, 50))), QPoint(), QPoint(0, delta),
            Qt.MouseButton.NoButton, NO_KEY, Qt.ScrollPhase.NoScrollPhase, False))
        QApplication.processEvents()
        return bar.value()
    assert [wheel(-120) for _ in range(rows)][-1] == bar.maximum() > 0
    assert [wheel(120) for _ in range(rows)][-1] == 0


@pytest.mark.parametrize("count", [1, 35])
def test_a_small_tag_opened_after_a_scrolled_big_one_shows_its_books_and_cannot_scroll(panel, count):
    p = panel(200, others={"small": count})
    bar = p.grid.verticalScrollBar()
    bar.setValue(bar.maximum())
    p.back_and_open("small")
    assert (bar.value(), bar.maximum(), p.canvas.y()) == (0, 0, 0)
    assert p.canvas.height() == p.grid.viewport().height()
    assert p.grid.viewport().grab().toImage().pixelColor(23, 23).name() == "#ff0000"


def test_another_tag_opens_at_its_top_and_the_same_one_where_it_was_left(panel):
    p = panel(200, others={"other": 150})
    bar = p.grid.verticalScrollBar()
    bar.setValue(500)
    p.open()                    # a refresh while it is open
    assert bar.value() == 500
    p.back_and_open("t")
    assert bar.value() == 500
    p.back_and_open("other")
    assert (bar.value(), bar.maximum()) == (0, 30 * 50 - 3 - p.grid.viewport().height())


def test_scrolling_ends_with_the_last_row_left_after_removing_books(panel):
    p = panel(41)               # the last one is alone in its row
    bar = p.grid.verticalScrollBar()
    bar.setValue(bar.maximum())
    p.click(p.at(40))
    assert bar.value() == bar.maximum() == 8 * 50 - 3 - p.grid.viewport().height()


def test_a_jump_on_the_scrollbar_lands_on_a_row(panel):
    from fabulor.ui import scrollbar_jump
    bar = panel(203).grid.verticalScrollBar()
    assert [scrollbar_jump._snap_fns[bar](v) for v in (0, 49, 50, 777)] == [0, 0, 50, 750]


# ── Others that read the grid ────────────────────────────────────────────────

def test_book_detail_probe_counts_the_books_of_the_tag(panel):
    from types import SimpleNamespace
    from fabulor.ui.panels import _book_detail_probe_context
    p = panel(7)
    fake = SimpleNamespace(_book_detail_underlay="tags", book_detail_panel_animation=None, tags_panel=p.tags)
    assert _book_detail_probe_context(fake) == "tags(?, tag='t', books=7)"
