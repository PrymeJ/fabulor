"""The pointer's shape between two pixels, at every edge in every panel, in the REAL MainWindow
(offscreen, real mpv with ao=null, scratch library). Started by tests/test_realapp_edge_pointer.py
with HOME and every XDG folder in a temp directory. Prints one line: RESULT <json>.

On Wayland the mouse can stand between two pixels. For each panel this looks for the places where
the shape changes from one pixel row to the next, puts the mouse at fractions in between, and
takes the blur's picture of the window there: the shape may not change.
Not collected by pytest (no test_ prefix).
"""
import json
import os
import sqlite3
import sys
import time
import traceback
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "src"), HERE]

FRACTIONS = (0.2, 0.4, 0.6, 0.8)
EDGES_PER_PANEL = 12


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
    from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, Qt, QTimer
    from PySide6.QtGui import QCursor, QKeyEvent, QMouseEvent
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    db = LibraryDB()
    assert os.path.abspath(db.db_path).startswith(root)
    books = os.path.join(root, "books")
    os.makedirs(books)
    db.add_scan_location(books)
    now = datetime.now()
    with sqlite3.connect(db.db_path) as conn:
        for i in range(1, 7):
            path = os.path.join(books, f"B{i}")
            os.makedirs(path)
            conn.execute("INSERT INTO books (id, path, title, author, duration) VALUES (?, ?, 'T', 'A', 3600)", (i, path))
            conn.execute("INSERT INTO listening_sessions (book_id, book_path, book_title, book_author, book_duration,"
                         " session_start, session_end, position_start, position_end, furthest_position, listened_seconds)"
                         " VALUES (?,?,'T','A',3600,?,?,0,600,600,600)",
                         (i, path, (now - timedelta(seconds=700)).isoformat(), now.isoformat()))
        for t in range(20):
            conn.execute("INSERT OR REPLACE INTO tags (name, color) VALUES (?, 'coral')", (f"t{t:02}",))
            conn.execute("INSERT INTO book_tags (book_path, tag, book_id) SELECT path, ?, id FROM books WHERE id=1",
                         (f"t{t:02}",))
    from realapp_driver import set_tags, write_mp3
    first = os.path.join(books, "B1", "01.mp3")
    write_mp3(first, 3000)
    set_tags(first, "T", "red")
    config = Config()
    config.set_last_book_id(1)
    config.set_last_position(1, 60.0)
    config.set_panel_backdrop("frosty")

    from fabulor.app import MainWindow
    mw = MainWindow()
    mw.show()
    pm, blur, win = mw.panel_manager, mw.panel_manager._transport_bar_blur, mw.windowHandle()

    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            loop = QEventLoop()
            QTimer.singleShot(5, loop.quit)
            loop.exec()

    def send_move(x, y, buttons=Qt.NoButton):
        p = QPointF(x, y)
        app.sendEvent(win, QMouseEvent(QEvent.Type.MouseMove, p, p + QPointF(mw.mapToGlobal(QPoint(0, 0))),
                                       Qt.NoButton, buttons, Qt.NoModifier))

    def move(x, y):
        """A real move: the window gets the exact place, QCursor only the rounded one. Off screen
        setPos sends a move of its own, so the exact one has to come after it."""
        QCursor.setPos(mw.mapToGlobal(QPoint(x, round(y))))
        app.sendPostedEvents()
        send_move(x, y)

    def shape():
        return win.cursor().shape().name.replace("Cursor", "")

    def picture():
        blur._grab_and_blur(blur._bounding_rect)

    def edges(panel):
        """(x, y): the shape at y differs from the one at y + 1."""
        top = panel.mapTo(mw, QPoint(0, 0))
        found = []
        for x in (top.x() + 30, top.x() + panel.width() // 2, top.x() + panel.width() - 40):
            move(x, top.y() + 1)
            before = shape()
            for y in range(top.y() + 2, min(top.y() + panel.height(), mw.height()) - 1):
                send_move(x, y)
                if shape() != before:
                    found.append((x, y - 1))
                before = shape()
        step = max(1, len(found) // EDGES_PER_PANEL)
        return found[::step]

    def check(panel):
        out = {"edges": 0, "changed": [], "late_hand": []}
        for x, y in edges(panel):
            out["edges"] += 1
            for f in FRACTIONS:
                move(x, y + f)
                a = shape()
                for _ in range(2):
                    picture()
                    if shape() != a:
                        out["changed"].append([x, y + f, a, shape()])
                # And it still changes when the mouse really gets to the other side.
                for to in (y, y + 1):
                    move(x, to)
                    want = shape()
                    move(x, y + f)
                    picture()
                    move(x, to)
                    if shape() != want:
                        out["late_hand"].append([x, y + f, to, want, shape()])
        return out

    wait(15, lambda: mw.player.time_pos and not mw._launch_scan_active)
    wait(1)
    out = {}
    for name in ("tags", "stats", "settings", "speed", "sleep", "sprint"):
        getattr(pm, f"_open_{name}_flow")()
        wait(3, lambda: not pm._any_panel_animating())
        panel = getattr(mw, f"{name}_panel")
        if name == "stats":
            tabs = mw.stats_panel.tabs
            tabs.setCurrentIndex([tabs.tabText(i) for i in range(tabs.count())].index("Day"))
        if name == "settings":
            mw.tabs.setCurrentIndex(1)
        wait(0.4)
        wait(3, lambda: blur._bounding_rect is not None)
        assert blur._active_panel is panel, name
        out[name] = check(panel)
        if name == "tags":
            # Keys lead, the mouse rests on an edge: the picture may not hand the list to the mouse.
            tags, (x, y) = mw.tags_panel, edges(panel)[1]
            move(x, y + 0.4)
            for _ in range(5):
                app.sendEvent(app.focusWidget() or tags, QKeyEvent(QEvent.Type.KeyPress, Qt.Key_Down, Qt.NoModifier))
            led = tags._kbdnav_row_index
            for _ in range(5):
                picture()
                wait(0.03)
            out["keys"] = [led, tags._kbdnav_row_index]
        pm.hide_all_panels()
        wait(3, lambda: not pm._any_panel_animating())
    out["errors"] = errors
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
