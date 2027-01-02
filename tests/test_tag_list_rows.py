"""The rows of the tag list (ui/tag_manager.py): they are kept between openings and only what
differs from the database changes. Real TagManagerWidget, real database. The judge of every case
is a second panel, built new on the same database: kept rows must look exactly like new ones.

The opening in the real window (nothing may land in the slide): tests/realapp_tags_opening_driver.py."""
import json
import os
import sqlite3
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QCursor, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from fabulor.db import LibraryDB
from fabulor.ui import hover_tracker
from fabulor.ui.tag_manager import TagManagerWidget

HERE = os.path.dirname(os.path.abspath(__file__))
K, LEFT, NO_KEY = Qt.Key, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
AWAY = QPoint(700, 700)


@pytest.fixture(scope="module")
def app():
    yield QApplication.instance() or QApplication([])


def settle():
    for _ in range(3):
        QApplication.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class Panel:
    def __init__(self, db, theme="The Color Purple"):
        self.window = QWidget()
        self.window.resize(300, 564)
        self.tags = TagManagerWidget(db, "", self.window)
        self.tags.setGeometry(0, 56, 270, 500)
        self.tags.on_theme_changed(theme)
        self.tags.hide()
        self.window.show()

    def open(self):
        """As PanelManager._start_tags_entry does."""
        if hasattr(self.tags, "prepare_to_show"):
            self.tags.prepare_to_show()
        self.tags.show()
        self.tags.refresh()
        self.tags.tag_scroll_widget().setFocus()
        settle()

    def close(self):
        self.tags.hide()
        settle()

    @property
    def rows(self):
        return self.tags._tag_list_rows()

    @property
    def bar(self):
        return self.tags._tag_scroll.verticalScrollBar()

    def names(self):
        return [r.findChild(QLabel, "tag_list_name").text() for r in self.rows]

    def lit(self):
        return [n for n, r in zip(self.names(), self.rows) if r.property("hovered") == "true"]

    def picture(self):
        """Every row, its text and color, and the counter above."""
        return [self.tags._tag_list_container.grab().toImage(), self.tags._list_widget.grab().toImage()]

    def point_at(self, name):
        row = self.rows[self.names().index(name)]
        QCursor.setPos(row.mapToGlobal(QPoint(100, 16)))
        return row

    def key(self, key):
        QApplication.sendEvent(self.tags.tag_scroll_widget(), QKeyEvent(QEvent.Type.KeyPress, key, NO_KEY))
        settle()

    def end(self):
        self.tags.hide()
        self.window.close()
        self.window.deleteLater()


@pytest.fixture
def db(tmp_path):
    db = LibraryDB(str(tmp_path / "library.db"))
    with sqlite3.connect(db.db_path) as conn:
        for i in range(1, 7):
            conn.execute("INSERT INTO books (id, path, title, author, duration) VALUES (?, ?, 'T', 'A', 60)",
                         (i, f"/b{i}"))
    return db


def tag(db, name, count=1, color=None):
    with sqlite3.connect(db.db_path) as conn:
        for i in range(1, count + 1):
            conn.execute("INSERT INTO book_tags (book_path, tag, book_id) VALUES (?, ?, ?)", (f"/b{i}", name, i))
    if color:
        db.set_tag_color(name, color)


@pytest.fixture
def make(app, db):
    made = []

    def make(**kwargs):
        made.append(Panel(db, **kwargs))
        return made[-1]
    QCursor.setPos(AWAY)
    yield make
    for p in made:
        p.end()
    settle()


@pytest.fixture
def few(db):
    for name, count, color in (("apple", 2, "coral"), ("fig", 1, None), ("melon", 3, "mint"), ("zebra", 1, "sky")):
        tag(db, name, count, color)


CHANGES = {
    "nothing": lambda db: None,
    "one added first": lambda db: tag(db, "aaa", 2, "lime"),
    "one added in the middle, accented": lambda db: tag(db, "élan"),
    "one added last": lambda db: tag(db, "zz"),
    "first one deleted": lambda db: db.delete_tag("apple"),
    "last one deleted": lambda db: db.delete_tag("zebra"),
    "renamed in place": lambda db: db.rename_tag("fig", "grape"),
    "renamed to another place": lambda db: db.rename_tag("zebra", "ábaco"),
    "two names swapped": lambda db: (db.rename_tag("apple", "x"), db.rename_tag("zebra", "apple"),
                                     db.rename_tag("x", "zebra")),
    "recolored": lambda db: db.set_tag_color("melon", "rose"),
    "colored": lambda db: db.set_tag_color("fig", "peach"),
    "color taken off": lambda db: db.set_tag_color("apple", None),
    "a book added": lambda db: db.add_book_tag("/b5", "fig", 5),
    "a book removed": lambda db: db.remove_book_tag(1, "melon"),
    "all gone": lambda db: [db.delete_tag(t) for t in ("apple", "fig", "melon", "zebra")],
    "up to the limit of 50": lambda db: [tag(db, f"n{i:02}", 1 + i % 3, ("coral", None)[i % 2]) for i in range(46)],
}


@pytest.mark.parametrize("panel_is", ["closed", "open"])
@pytest.mark.parametrize("change", CHANGES)
def test_kept_rows_look_like_new_ones_after_a_change(make, db, few, change, panel_is):
    p = make()
    p.open()
    if panel_is == "closed":
        p.close()
        CHANGES[change](db)
        p.open()
    else:                       # on a tag's page, as when Book Detail changes one; then back
        p.tags._open_tag("fig")
        settle()
        CHANGES[change](db)
        p.tags._show_list()
        settle()
    new = make()
    new.open()
    assert p.names() == new.names()
    assert p.picture() == new.picture()


def test_rows_are_kept_and_only_a_new_tag_gets_a_new_one(make, db, few):
    p = make()
    p.open()
    before = dict(zip(p.names(), p.rows))
    p.close()
    tag(db, "banana")
    db.rename_tag("fig", "yam")
    p.open()
    after = dict(zip(p.names(), p.rows))
    assert [after[n] is before[n] for n in ("apple", "melon", "zebra")] == [True] * 3
    p.tags._open_tag("melon")
    p.tags._show_list()
    assert p.rows == [after[n] for n in p.names()]


@pytest.mark.parametrize("by", ["click", "Enter", "Space"])
def test_a_row_opens_the_tag_it_shows_after_a_rename(make, db, few, by):
    p = make()
    p.open()
    p.tags._open_tag("fig")
    p.tags._tag_name_edit.setText("yam")        # sorts after melon now
    p.tags._on_rename()
    p.tags._set_tag_color("rose")
    p.tags._show_list()
    settle()
    assert p.names() == ["apple", "melon", "yam", "zebra"]
    row = p.rows[2]
    if by == "click":
        QTest.mouseClick(row, LEFT, NO_KEY, QPoint(100, 16))
    else:
        for _ in range(3):
            p.key(K.Key_Down)
        p.key(getattr(K, {"Enter": "Key_Return", "Space": "Key_Space"}[by]))
    assert p.tags._current_tag == "yam"


def test_letters_jump_to_the_next_tag_that_starts_with_them(make, db, few):
    tag(db, "ant")
    tag(db, "avocado")
    p = make()
    p.open()

    def type_(letter):
        QApplication.sendEvent(p.tags.tag_scroll_widget(), QKeyEvent(
            QEvent.Type.KeyPress, getattr(K, f"Key_{letter.upper()}"), NO_KEY, letter))
        return p.lit()
    assert [type_("a") for _ in range(4)] == [["ant"], ["apple"], ["avocado"], ["ant"]]     # round again
    p.tags._clear_typeahead_buffer()
    assert type_("m") == ["melon"]
    p.tags._clear_typeahead_buffer()
    assert [type_("a"), type_("v")] == [["ant"], ["avocado"]]       # two letters narrow it
    db.rename_tag("fig", "yam")
    p.close()
    p.open()
    p.tags._clear_typeahead_buffer()
    assert type_("y") == ["yam"]


def test_a_right_click_opens_nothing(make, few):
    p = make()
    p.open()
    QTest.mouseClick(p.rows[0], Qt.MouseButton.RightButton, NO_KEY, QPoint(100, 16))
    assert p.tags._current_tag is None


@pytest.mark.parametrize("closed_on", ["the list", "a tag's page"])
def test_no_keyboard_highlight_is_left_after_reopening(make, few, closed_on):
    p = make()
    p.open()
    p.key(K.Key_Down)
    p.key(K.Key_Down)
    assert p.lit() == ["fig"]
    if closed_on == "a tag's page":
        p.key(K.Key_Return)
    p.close()
    p.open()
    assert p.lit() == []
    p.key(K.Key_Down)
    assert p.lit() == ["apple"]     # starts from the top, no memory


@pytest.mark.parametrize("closed_on", ["the list", "a tag's page"])
def test_no_mouse_highlight_is_left_after_reopening(make, few, closed_on):
    p = make()
    p.open()
    QTest.mouseMove(p.point_at("melon"), QPoint(100, 16))
    settle()
    assert p.lit() == ["melon"]
    if closed_on == "a tag's page":
        p.tags._open_tag("melon")
        settle()
    QCursor.setPos(AWAY)
    p.close()
    p.open()
    assert p.lit() == []


def test_the_row_under_a_still_mouse_is_lit_when_the_list_comes_back(make, db, few):
    p = make()
    p.open()
    p.point_at("fig")
    p.tags._row_hover.resync()
    for change in (lambda: None, lambda: db.delete_tag("apple"), lambda: db.delete_tag("fig")):
        p.tags._open_tag("zebra")
        settle()
        change()
        p.tags._show_list()
        settle()
        assert p.lit() == p.names()[1:2]


@pytest.mark.parametrize("moved", [True, False])
def test_a_mouse_moved_on_the_page_of_a_tag_opened_by_key_lights_its_row_on_the_way_back(make, few, moved):
    """Rows built new used to send the event that told the tracker; kept rows send none."""
    p = make()
    p.open()
    p.point_at("fig")
    for _ in range(3):
        p.key(K.Key_Down)
    spot = p.rows[0].mapToGlobal(QPoint(100, 16))
    p.key(K.Key_Return)
    if moved:
        QCursor.setPos(spot)
        under = p.tags.childAt(p.tags.mapFromGlobal(spot))
        QTest.mouseMove(under, under.mapFromGlobal(spot))   # seen on the tag's page, before the list is back
        settle()
    p.tags._show_list()
    settle()
    assert p.lit() == (["apple"] if moved else [])      # not moved: the keyboard still owns the list


def under(p, y, x=100):
    """Moves the mouse to y in the list's viewport; returns the widget there and the spot in it."""
    spot = p.tags._tag_scroll.viewport().mapToGlobal(QPoint(x, y))
    QCursor.setPos(spot)
    w = p.tags.childAt(p.tags.mapFromGlobal(spot))
    at = w.mapFromGlobal(spot)
    QTest.mouseMove(w, at)
    QApplication.processEvents()
    return w, at


HAND, ARROW = Qt.CursorShape.PointingHandCursor, Qt.CursorShape.ArrowCursor


def test_the_highlight_goes_from_row_to_row_without_a_blink(make, few):
    """Rows of 32 with gaps of 5: the upper 2 pixels of a gap are the row above's, the rest the row below's."""
    p = make()
    p.open()
    expected = ["apple"] * 34 + ["fig"] * 37 + ["melon"] * 37 + ["zebra"] * 35 + [None] * 20
    for ys in (range(len(expected)), reversed(range(len(expected)))):
        for y in ys:
            w, _ = under(p, y)
            name = expected[y]
            assert (y, p.lit(), w.cursor().shape()) == (y, [name] if name else [], HAND if name else ARROW)


@pytest.mark.parametrize("tags, start, end", [(4, 0, -1), (4, 142, 143), (50, 0, -1), (50, 438, 439)])
def test_a_row_left_slowly_does_not_stay_lit(make, db, monkeypatch, tags, start, end):
    """Out over the top of the first row or the bottom of the last one: no event from inside the
    list comes after the pointer is off the row. QCursor.setPos sends one, so the tracker is told
    a position instead."""
    for i in range(tags):
        tag(db, f"n{i:02}")
    p = make()
    p.open()
    under(p, start)
    assert len(p.lit()) == 1
    QTest.qWait(250)
    assert len(p.lit()) == 1        # a still mouse keeps it
    outside = p.tags._tag_scroll.viewport().mapToGlobal(QPoint(100, end))
    with monkeypatch.context() as m:
        m.setattr(hover_tracker, "QCursor", type("Pointer", (), {"pos": staticmethod(lambda: outside)}))
        QTest.qWait(250)
    assert p.lit() == []
    assert not p.tags._row_hover._left_check.isActive()
    QCursor.setPos(AWAY)
    settle()
    under(p, start)
    assert len(p.lit()) == 1        # and it comes back
    p.key(K.Key_Down)
    QCursor.setPos(QCursor.pos() + QPoint(1, 0))
    QTest.qWait(250)
    assert len(p.lit()) == 1        # the keyboard's highlight is not the mouse's to take
    p.close()
    QTest.qWait(150)
    assert not p.tags._row_hover._left_check.isActive()


@pytest.mark.parametrize("y", [31, 32, 33, 34, 36, 37, 70, 71, 142, 143, 150])
@pytest.mark.parametrize("x", [100, 264])       # on the rows, and in the margin beside them
def test_a_click_opens_the_tag_that_is_lit(make, few, y, x):
    p = make()
    p.open()
    width = p.rows[0].width()
    w, at = under(p, y, min(x, width + 1))
    lit = p.lit()
    QTest.mouseClick(w, Qt.MouseButton.RightButton, NO_KEY, at)
    assert p.tags._current_tag is None
    QTest.mouseClick(w, LEFT, NO_KEY, at)
    assert p.tags._current_tag == (lit[0] if lit and x < width else None)


@pytest.mark.parametrize("offset", [0, 30, 33, 35, 36, 200])
def test_a_gap_at_the_edge_belongs_to_the_row_in_sight(make, db, offset):
    for i in range(50):
        tag(db, f"n{i:02}")
    p = make()
    p.open()
    p.bar.setValue(offset)
    settle()
    height = p.tags._tag_scroll.viewport().height()
    for y in (*range(0, 45), *range(height - 45, height)):
        w, _ = under(p, y)
        (name,) = p.lit()           # never none, as there are rows above and below
        row = p.rows[p.names().index(name)]
        top = row.mapTo(p.tags._tag_scroll.viewport(), QPoint(0, 0)).y()
        assert -32 < top < height and top - 5 <= y < top + 34
        assert w.cursor().shape() == HAND


def test_the_pointer_follows_when_the_rows_move_under_a_still_mouse(make, db, few):
    p = make()
    p.open()
    w, _ = under(p, 34 + 74)        # the gap between melon and zebra
    assert w is p.tags._tag_list_container and w.cursor().shape() == HAND
    for name in ("apple", "fig", "melon"):
        db.delete_tag(name)
    p.tags.refresh()
    settle()
    assert (p.lit(), w.cursor().shape()) == ([], ARROW)


@pytest.mark.parametrize("gone", [("apple",), ("apple", "fig"), ("fig", "melon"), ("apple", "fig", "melon", "zebra")])
@pytest.mark.parametrize("still_at", ["apple", "fig"])
@pytest.mark.parametrize("back_from", ["closed", "a tag's page", "the list"])
def test_rows_that_go_are_let_go_of(make, db, few, back_from, still_at, gone):
    """Several at once, the lit one among them, from every place a refresh comes from. The crash
    after closing with Escape needs the real window: see "gone" in the last test."""
    p = make()
    p.open()
    QTest.mouseMove(p.point_at(still_at), QPoint(100, 16))
    settle()
    assert p.lit() == [still_at]
    if back_from == "closed":
        p.close()
    elif back_from == "a tag's page":
        p.tags._open_tag(still_at)
        settle()
    for name in gone:
        db.delete_tag(name)
    if back_from == "closed":
        p.open()
    elif back_from == "a tag's page":
        p.tags._show_list()
    else:
        p.tags.refresh()
    settle()
    left = [n for n in ("apple", "fig", "melon", "zebra") if n not in gone]
    place = ("apple", "fig").index(still_at)
    assert (p.names(), p.lit()) == (left, left[place:place + 1])


@pytest.mark.parametrize("closed_on", ["the list", "a tag's page"])
def test_the_scrolled_place_is_kept_and_ends_with_the_last_row(make, db, closed_on):
    for i in range(50):
        tag(db, f"n{i:02}")
    p = make()
    p.open()
    for deleted in (0, 20, 20):
        p.bar.setValue(370)
        place = p.bar.value()
        if closed_on == "a tag's page":
            p.tags._open_tag("n00")
        p.close()
        for i in range(deleted):
            db.delete_tag(p.names()[-1 - i])
        p.open()
        rows = len(p.rows)
        assert p.bar.maximum() == max(0, rows * 37 - 5 - p.tags._tag_scroll.viewport().height())
        assert p.bar.value() == min(place, p.bar.maximum())
    assert (rows, p.bar.value()) == (10, 0)


def test_a_theme_change_while_closed_reaches_kept_and_new_rows(make, db, few):
    p = make()
    p.open()
    p.close()
    p.tags.on_theme_changed("Waknuk")
    tag(db, "banana", 2, "lemon")
    p.open()
    new = make(theme="Waknuk")
    new.open()
    assert p.picture() == new.picture()


def name_colors(p):
    return [r.findChild(QLabel, "tag_list_name").palette().windowText().color().name().upper() for r in p.rows]


@pytest.mark.parametrize("theme, plain, lit", [("Jade City", "#ECECD6", "#2ECC71"),      # sets tag_list_text_hover
                                               ("Waknuk", None, None)])                  # doesn't
def test_the_name_of_the_lit_row_follows_it(make, few, theme, plain, lit):
    p = make(theme=theme)
    p.open()
    plain = plain or name_colors(p)[0]
    lit = lit or plain
    assert name_colors(p) == [plain] * 4
    fonts = [r.findChild(QLabel, "tag_list_name").font().pixelSize() for r in p.rows]

    def check(name):
        settle()
        assert p.lit() == [name]
        assert name_colors(p) == [lit if n == name else plain for n in p.names()]
        assert [r.findChild(QLabel, "tag_list_name").font().pixelSize() for r in p.rows] == fonts
    for name in ("apple", "melon"):
        QTest.mouseMove(p.point_at(name), QPoint(100, 16))
        check(name)
    p.key(K.Key_Down)           # the keyboard takes over from the mouse
    check("zebra")
    p.key(K.Key_Up)
    check("melon")
    QTest.mouseMove(p.point_at("fig"), QPoint(100, 16))     # and the mouse takes it back
    check("fig")
    QCursor.setPos(AWAY)
    p.close()
    p.open()
    assert name_colors(p) == [plain] * 4


@pytest.mark.parametrize("before, after", [("The Color Purple", "Waknuk"), ("Jade City", "Waknuk"),
                                           ("Jade City", "Goldfinch"), ("Waknuk", "Jade City")])
@pytest.mark.parametrize("lit_by", ["mouse", "keyboard"])
def test_a_theme_change_leaves_no_trace_on_the_row_that_was_lit(make, few, lit_by, before, after):
    """Restyled while lit, its name kept the highlight's color and smaller font for good."""
    p = make(theme=before)
    p.open()
    if lit_by == "mouse":
        QTest.mouseMove(p.point_at("fig"), QPoint(100, 16))
        settle()
    else:
        p.key(K.Key_Down)
        p.key(K.Key_Down)
    assert p.lit() == ["fig"]
    p.close()
    p.tags.on_theme_changed(after)
    QCursor.setPos(AWAY)
    p.open()
    new = make(theme=after)
    new.open()
    assert p.picture() == new.picture()


def test_nothing_lands_in_the_slide_and_nothing_else_runs_before_it(tmp_path):
    """The real window with 50 tags. Counted, not timed, so a busy computer can't fail it."""
    env = dict(os.environ, HOME=str(tmp_path), QT_QPA_PLATFORM="offscreen")
    for name in ("CONFIG", "DATA", "STATE", "CACHE"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        env[f"XDG_{name}_HOME"] = str(folder)
    proc = subprocess.run([sys.executable, os.path.join(HERE, "realapp_tags_opening_driver.py"), str(tmp_path)],
                          env=env, capture_output=True, text=True, timeout=120)
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, proc.stderr[-3000:]
    out = json.loads(lines[-1][7:])
    assert out["errors"] == []
    assert (out["rows"], out["rows_after_deleting"]) == (50, 48)
    # was lit, panel closed by Escape, tag still listed, panel's x after the slide, rows lit
    assert out["gone"] == {by: ["true", True, False, 0, []] for by in ("mouse", "keyboard")}
    assert out["control"] == ["key", "queued signal", "timer"]
    for name, landed in out["landed"].items():
        assert landed == {}, name
    for name, ran in out["ran_before_the_slide"].items():
        assert ran == [], name
