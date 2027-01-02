"""Opening the Tags panel with 50 tags in the REAL MainWindow (offscreen, real mpv with ao=null,
scratch library). Started by tests/test_tag_list_rows.py with HOME and every XDG folder in a temp
directory. Prints one line: RESULT <json>.

For each opening: which work of the panel's widgets ran between the start of the slide and its
first frame, and which click, timer or queued signal ran inside _start_tags_entry (none may).
Not collected by pytest (no test_ prefix).
"""
import json
import os
import sqlite3
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "src"), HERE]


def main():
    root = sys.argv[1]
    import faulthandler
    faulthandler.dump_traceback_later(100, exit=True)
    import locale
    errors = []
    sys.excepthook = lambda *a: errors.append("".join(traceback.format_exception(*a))[-1500:])

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV
    player_mod.MPV = lambda *a, **k: real_mpv(*a, **{**k, "ao": "null"})
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY
    from PySide6.QtCore import QAbstractAnimation, QEvent, QEventLoop, QObject, QPoint, Qt, QTimer, Signal
    from PySide6.QtGui import QCursor, QKeyEvent
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.db import LibraryDB
    db = LibraryDB()
    assert os.path.abspath(db.db_path).startswith(root)
    books = os.path.join(root, "books")
    os.makedirs(books)
    db.add_scan_location(books)
    with sqlite3.connect(db.db_path) as conn:
        for i in range(1, 8):       # 6 and 7 stay without tags
            path = os.path.join(books, f"B{i}")
            os.makedirs(path)
            conn.execute("INSERT INTO books (id, path, title, author, duration) VALUES (?, ?, 'T', 'A', 60)", (i, path))
        for t in range(50):
            conn.execute("INSERT OR REPLACE INTO tags (name, color) VALUES (?, ?)", (f"t{t:02}", ("coral", None)[t % 2]))
            for i in range(1, 2 + t % 5):
                conn.execute("INSERT INTO book_tags (book_path, tag, book_id) SELECT path, ?, id FROM books WHERE id=?",
                             (f"t{t:02}", i))

    from fabulor.app import MainWindow
    QCursor.setPos(QPoint(900, 900))
    mw = MainWindow()
    mw.show()
    pm, tags, slide = mw.panel_manager, mw.tags_panel, mw.tags_panel_animation

    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            loop = QEventLoop()
            QTimer.singleShot(5, loop.quit)
            loop.exec()

    T = QEvent.Type
    WORK = {T.Polish, T.PolishRequest, T.LayoutRequest, T.UpdateLater, T.Show, T.Resize, T.StyleChange,
            T.FontChange, T.DeferredDelete}

    class Watch(QObject):
        """Work done for the panel's widgets while `on`."""
        on, seen = False, {}

        def eventFilter(self, obj, event):
            if self.on and event.type() in WORK and isinstance(obj, QWidget) and (
                    obj is tags or tags.isAncestorOf(obj) or obj.objectName().startswith("tag_")):
                self.seen[event.type().name] = self.seen.get(event.type().name, 0) + 1
            return False
    watch = Watch()
    app.installEventFilter(watch)

    class Foreign(QObject):
        """A key for the panel, a timer and a queued signal, all due during the opening."""
        fired = Signal()

        def __init__(self, parent):
            super().__init__(parent)
            self.ran = []
            self.fired.connect(lambda: self.ran.append("queued signal"), Qt.ConnectionType.QueuedConnection)
            self.fired.connect(self.on_widget, Qt.ConnectionType.QueuedConnection)
            tags.tag_scroll_widget().installEventFilter(self)

        def on_widget(self):
            pass

        def queue(self):
            self.ran.clear()
            self.fired.emit()
            QTimer.singleShot(0, lambda: self.ran.append("timer"))
            app.postEvent(tags.tag_scroll_widget(), QKeyEvent(T.KeyPress, Qt.Key.Key_Shift, Qt.KeyboardModifier.NoModifier))

        def eventFilter(self, obj, event):
            if event.type() == T.KeyPress and event.key() == Qt.Key.Key_Shift:
                self.ran.append("key")
            return False
    foreign = Foreign(tags)     # inside the panel: the strictest place for its queued signal

    def on_state(new, _old):
        if new == QAbstractAnimation.State.Running:
            watch.seen, watch.on = {}, True
    slide.stateChanged.connect(on_state)
    frames = []

    def on_frame(pos):
        frames.append(pos.x())
        if len(frames) > 1 and pos.x() > -tags.width():
            watch.on = False
    slide.valueChanged.connect(on_frame)

    landed, ran, control = {}, {}, []

    def open_tags(name):
        frames.clear()
        wait(3, lambda: not mw.panel_manager.is_any_panel_animating())
        foreign.queue()
        mw.panel_manager._open_tags_flow()
        ran[name] = list(foreign.ran)
        wait(3, lambda: slide.state() != QAbstractAnimation.State.Running)
        landed[name] = dict(watch.seen)
        control[:] = sorted(foreign.ran)        # they did run afterwards
        wait(0.2)

    def close():
        pm.hide_all_panels()
        wait(3, lambda: not tags.isVisible() and not pm.is_any_panel_animating())

    wait(1.5)
    open_tags("first opening")
    close()
    open_tags("again")
    tags._open_tag("t07")
    close()
    open_tags("closed on a tag's page")
    close()
    db.rename_tag("t03", "zz")
    db.delete_tag("t10")
    db.delete_tag("t11")
    db.add_book_tag(os.path.join(books, "B6"), "new", 6)
    db.add_book_tag(os.path.join(books, "B7"), "aaa", 7)
    db.set_tag_color("t20", "mint")
    open_tags("tags changed while closed")
    close()
    rows = len(tags._tag_list_rows())
    db.delete_tag("t21")
    db.delete_tag("t22")
    open_tags("tags deleted while closed")
    rows_after_deleting = len(tags._tag_list_rows())

    # The row under the mouse, or under the keyboard's highlight, loses its tag while closed.
    gone = {}
    for lit_by, row_index in (("mouse", 2), ("keyboard", 0)):
        row = tags._tag_list_rows()[row_index]
        if lit_by == "mouse":
            QCursor.setPos(row.mapToGlobal(QPoint(100, 16)))
            QTest.mouseMove(row, QPoint(100, 16))
        else:
            QTest.keyClick(tags.tag_scroll_widget(), Qt.Key.Key_Down)
        lit, name = row.property("hovered"), row.tag
        QTest.keyClick(tags.tag_scroll_widget(), Qt.Key.Key_Escape)
        wait(3, lambda: not tags.isVisible() and not pm.is_any_panel_animating())
        closed = not tags.isVisible()
        QCursor.setPos(QPoint(900, 900))
        with sqlite3.connect(db.db_path) as conn:
            ids = [i for i, in conn.execute("SELECT book_id FROM book_tags WHERE tag=?", (name,))]
        for i in ids:
            db.remove_book_tag(i, name)
        try:
            open_tags(f"tag of the row lit by the {lit_by} gone")
        except RuntimeError as e:
            errors.append(str(e))
            break
        gone[lit_by] = [lit, closed, name in [r.tag for r in tags._tag_list_rows()], tags.x(),
                        [r.tag for r in tags._tag_list_rows() if r.property("hovered") == "true"]]
    print("RESULT " + json.dumps({"errors": errors, "rows": rows, "rows_after_deleting": rows_after_deleting, "gone": gone, "landed": landed,
                                  "ran_before_the_slide": ran, "control": control}), flush=True)
    os._exit(0)


main()
