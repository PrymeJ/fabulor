"""The limit on covers in memory, and the scrollbar click, in the REAL MainWindow (offscreen, real
mpv with ao=null, scratch library). Started by tests/test_cover_memory.py with HOME and every XDG
folder in a temp directory. Prints one line: RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "src"), HERE]
BOOKS = 130


def main():
    root = sys.argv[1]
    import faulthandler
    faulthandler.dump_traceback_later(100, exit=True)
    import locale
    import traceback

    errors = []

    def record(kind, value, tb, *_):
        errors.append("".join(traceback.format_exception(kind, value, tb))[-1500:])
        print(errors[-1], file=sys.stderr, flush=True)
    sys.excepthook = record
    threading.excepthook = lambda a: record(a.exc_type, a.exc_value, a.exc_traceback)

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV
    player_mod.MPV = lambda *a, **k: real_mpv(*a, **{**k, "ao": "null"})
    from fabulor import audio_output, memory_trim
    audio_output.check_output = lambda: audio_output.READY
    memory_trim.WAIT_MS, memory_trim.RECHECK_MS = 60, 20
    from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.ui import library as library_mod
    from fabulor.ui.cover_memory import COVERS
    from realapp_driver import colour_of, cover_jpeg
    db = LibraryDB()
    lib = os.path.join(root, "books")
    os.makedirs(lib)
    db.add_scan_location(lib)
    books = []
    for i in range(BOOKS):
        folder, cover = os.path.join(lib, f"B{i:03}"), os.path.join(root, f"c{i}.jpg")
        os.makedirs(folder)
        with open(cover, "wb") as fh:
            fh.write(cover_jpeg("red"))
        books.append((folder, cover))
    import sqlite3
    with sqlite3.connect(db.db_path) as conn:
        conn.executemany("INSERT INTO books (path, title, author, duration, cover_path) VALUES (?, ?, 'A', 3600, ?)",
                         [(f, f"Book {i:03}", c) for i, (f, c) in enumerate(books)])
        conn.commit()
    config = Config()
    config.set_library_sort_key("Title")
    config.set_library_view_mode("Square")

    # Before the window exists: PySide looks an override up once.
    drawn, paint = [], library_mod.BookDelegate.paint

    def counted(self, painter, option, index):
        drawn.append(index.row())
        paint(self, painter, option, index)
    library_mod.BookDelegate.paint = counted

    from fabulor.app import MainWindow
    mw = MainWindow()
    mw.show()
    panel = mw.library_panel
    view, bar, delegate = panel._list_view, panel._list_view.verticalScrollBar(), panel._delegate
    out = {"errors": errors, "books": BOOKS}

    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            loop = QEventLoop()
            QTimer.singleShot(5, loop.quit)
            loop.exec()
        return until()

    def quiet():
        return not panel._active_workers and not getattr(panel, "_preload_queue", None)

    def blank():
        """Rows on screen with no picture to draw, by the view's own geometry."""
        rect, model = view.viewport().rect(), panel._book_model
        return [r for r in range(model.rowCount())
                if view.visualRect(model.index(r, 0)).intersects(rect)
                and model.index(r, 0).data(library_mod.ROLE_COVER) is None]

    def browse(check=None):
        """Every view from top to bottom, a page at a time."""
        for i in range(panel.style_combo.count()):
            panel.style_combo.setCurrentIndex(i)
            wait(0.15)
            for value in range(0, bar.maximum() + 1, max(1, bar.pageStep())):
                bar.setValue(value)
                wait(2, quiet)
                app.processEvents()
                if check:
                    check()

    wait(3, lambda: panel._book_model.rowCount() == BOOKS)
    # The scan of an empty-looking folder would drop the books: none runs here.
    mw.panel_manager._open_library_flow()
    wait(2, lambda: panel.isVisible() and not getattr(panel, '_is_animating', False) and not mw.panel_manager.is_any_panel_animating())
    wait(0.3)

    # 1. Everything fits.
    drops = []
    COVERS.limit, COVERS.on_dropped = 10**9, lambda: drops.append(1)
    browse()
    panel.start_idle_preload()
    wait(10, quiet)
    out["fits"] = {"full": len(COVERS.full), "reached": COVERS.reached, "views_dropped": len(drops)}

    # 2. The scrollbar click, in Square, against Qt's own.
    panel.style_combo.setCurrentIndex(next(i for i, (n, _) in enumerate(library_mod.VIEW_MODES) if n == "Square"))
    wait(0.5)
    low = QPoint(bar.width() // 2, bar.height() - 3)

    def click():
        bar.setValue(0)
        wait(0.3)
        drawn.clear()
        QTest.mousePress(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, low)
        inside = len(drawn), bar.value()
        QTest.mouseRelease(bar, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, low)
        wait(0.2)
        return inside, bar.value()
    (inside, moved_inside), moved = click()
    from fabulor.ui.scrollbar_jump import PageOnNextTurn
    filt = bar.findChild(PageOnNextTurn)
    bar.removeEventFilter(filt)
    (native_inside, _), _native_moved = click()
    bar.installEventFilter(filt)
    out["click"] = {"drawn_inside": inside, "moved_inside": moved_inside, "moved": moved,
                    "page": bar.pageStep(), "native_drawn_inside": native_inside}

    # 3. Far over the limit: 40 full pictures' worth for 130 books.
    COVERS.full.clear()
    COVERS.scaled.clear()
    COVERS.limit, most, blanks = 40 * 300 * 450 * 4, [0], []
    trims = []
    mw.memory_trim._trim = lambda _keep: trims.append(1)
    COVERS.on_dropped = mw.memory_trim.after_covers_dropped

    def check():
        most[0] = max(most[0], COVERS.bytes)
        blanks.extend((delegate._view_mode, r) for r in blank())
    browse(check)
    out["over"] = {"reached": COVERS.reached, "most": most[0], "limit": COVERS.limit,
                   "blank_at_rest": blanks[:10]}

    # 4. Memory given back: not while the list scrolls, soon after it rests, the Library still open.
    wait(3, lambda: bool(trims))
    trims.clear()
    for n in range(12):
        bar.setValue(0 if n % 2 else bar.maximum())
        mw.memory_trim.after_covers_dropped()
        wait(0.05)
    scrolling = len(trims)
    out["trim"] = {"while_scrolling": scrolling, "at_rest": wait(4, lambda: bool(trims))}

    # 5. The idle preload goes through the whole library; a Stats list holds six of its books.
    panel.style_combo.setCurrentIndex(next(i for i, (n, _) in enumerate(library_mod.VIEW_MODES) if n == "Square"))
    bar.setValue(0)
    wait(2, quiet)
    shown = panel._book_model._filtered
    stats, held = mw.stats_panel, [shown[i] for i in range(60, 66)]
    rows = [{"book_id": b.id, "book_path": b.path, "cover_path": b.cover_path, "book_title": b.title}
            for b in held]
    stats._day_model.set_rows(rows)
    stats._ensure_covers_loaded(rows)
    wait(3, lambda: all(COVERS.any_size(b.id) for b in held))
    panel.start_idle_preload()
    wait(15, quiet)
    wait(0.2)
    # The same with no shrunk copies to stand in for the Stats books, and many more covers coming.
    for b in held:
        delegate.evict_sized_cover(b.id)
    stats._ensure_covers_loaded(rows)
    wait(3, lambda: all(b.id in COVERS.full for b in held))
    from PySide6.QtGui import QPixmap
    for n in range(1, 100):
        COVERS.full[-n] = QPixmap(300, 450)
    out["preload"] = {"library": blank(),
                      "stats": [b.id for b in held if stats._day_delegate._cover_pixmap(b.id, False) is None]}

    # 6. A book with only its shrunk copy left gets a new cover.
    book = next(b for b in shown[:9] if b.id)
    COVERS.full.pop(book.id, None)
    only_copy = book.id not in COVERS.full and COVERS.for_library(book.id) is not None
    out["player_gets"] = panel.get_cached_cover(book.id)
    before = colour_of(COVERS.for_library(book.id))
    with open(book.cover_path, "wb") as fh:
        fh.write(cover_jpeg("blue"))
    panel.reload_covers_in_place([book.path])
    wait(3, lambda: colour_of(COVERS.for_library(book.id)) == "blue")
    app.processEvents()
    out["changed"] = {"only_copy": only_copy, "before": before,
                      "after": colour_of(delegate._get_sized_cover(
                          book, COVERS.for_library(book.id), *delegate.cover_cell_size()))}
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
