"""What the mouse cursor does while the blur grabs the window under a still pointer, in the REAL
MainWindow (real mpv with ao=null, scratch library). Started by tests/test_realapp_cursor.py
with HOME and every XDG folder in a temp directory. Argument 2 is the panel backdrop. Prints
one line: RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

WATCH_S = 0.7


def main():
    root, backdrop = sys.argv[1], sys.argv[2]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "60")), exit=True)
    import locale
    import sqlite3

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has
    from PySide6.QtCore import QEventLoop, QPoint, QRect, QTimer
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import set_tags, write_mp3
    db = LibraryDB()
    lib = os.path.join(root, "books")
    for i in range(12):
        folder = os.path.join(lib, f"Author - Book {i:02}")
        os.makedirs(folder)
        write_mp3(os.path.join(folder, "01.mp3"), 3000 if i == 0 else 3)
        set_tags(os.path.join(folder, "01.mp3"), f"Book {i:02}", "red")
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    book = os.path.join(lib, "Author - Book 00")
    book_id = db.get_book_id(book)
    now = datetime.now()
    with sqlite3.connect(str(db.db_path)) as conn:
        conn.execute("INSERT INTO listening_sessions (book_id, book_path, book_title, book_author,"
                     " book_duration, session_start, session_end, position_start, position_end,"
                     " furthest_position, listened_seconds) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (book_id, book, "Book 00", "Author", 3000,
                      (now - timedelta(seconds=600)).isoformat(), now.isoformat(),
                      0, 600, 600, 600))
    config = Config()
    config.set_last_book_id(book_id)
    config.set_last_position(book_id, 60.0)
    db.update_progress(book, 60.0)
    config.set_panel_backdrop(backdrop)

    def wait_until(pred, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(15, loop.quit)
            loop.exec()
            if pred():
                return True
        return pred()

    def settle(seconds):
        wait_until(lambda: False, seconds)

    from fabulor.app import MainWindow
    mw = MainWindow()
    scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: scans.append(1))
    wait_until(lambda: scans and not mw._launch_scan_active, 15)
    settle(1)
    mw.toggle_play_pause()
    wait_until(lambda: mw.player.time_pos and not mw.player.pause, 10)

    def showing():
        return (QApplication.overrideCursor() or mw.windowHandle().cursor()).shape().name

    # The cursor at each grab, taken while the panel is out of the way. The Themes tab draws
    # its blur without that; its grab is content_container's.
    grabs, watching = [], [False]
    for widget in (mw, mw.content_container):
        def watched(*args, _grab=widget.grab, **kwargs):
            if watching[0]:
                grabs.append(showing())
            return _grab(*args, **kwargs)
        widget.grab = watched

    out = {}

    def point_at(where):
        QCursor.setPos(mw.mapToGlobal(QPoint(150, 5)))
        settle(0.1)
        QCursor.setPos(where + QPoint(1, 1))
        settle(0.05)
        QCursor.setPos(where)
        settle(0.3)

    def watch(name, during=None):
        grabs.clear()
        watching[0] = True
        t0 = time.monotonic()
        shown = [showing()]
        between = time.monotonic() + WATCH_S
        if during:
            during()
        while time.monotonic() < between:
            loop = QEventLoop()
            QTimer.singleShot(2, loop.quit)
            loop.exec()
            shown.append(showing())
        watching[0] = False
        under = app.widgetAt(QCursor.pos())
        print("WATCHED", name, round(t0, 4), round(time.monotonic(), 4), flush=True)
        out[name] = {"shown": sorted(set(shown)), "in_grabs": sorted(set(grabs)),
                     "grabs": len(grabs), "under": type(under).__name__,
                     "widget_cursor": under.cursor().shape().name if under else None}

    def centre(widget):
        return widget.mapToGlobal(widget.rect().center())

    panels = mw.panel_manager
    # A Stats row (hand), then Book Detail over it, on two of its hands.
    panels._open_stats_flow()
    settle(1)
    tabs = mw.stats_panel.tabs
    tabs.setCurrentIndex([tabs.tabText(i) for i in range(tabs.count())].index("Day"))
    settle(0.8)
    from fabulor.ui.stats_panel import StatsRowListView
    rows = next(v for v in tabs.currentWidget().findChildren(StatsRowListView) if v.isVisible())
    row = rows.viewport().mapToGlobal(rows.visualRect(rows.model().index(0, 0)).center())
    point_at(row)
    watch("stats row")
    panels.open_book_detail({"id": book_id, "path": book, "title": "Book 00",
                             "author": "Author"})
    settle(1.2)
    detail = mw.book_detail_panel
    point_at(centre(detail._remove_btn))
    # Its own refresh comes every 10 s: ask for it.
    watch("book detail", lambda: [panels._apply_transport_bar_blur_full(detail)
                                  for _ in range(3)])
    panels.hide_all_panels()
    settle(1)

    panels._open_settings_flow()
    settle(1.2)
    from fabulor.ui.title_bar import ThemeItem
    mw.tabs.setCurrentIndex(0)
    settle(0.5)
    panel = QRect(mw.settings_panel.mapToGlobal(QPoint(0, 0)), mw.settings_panel.size())
    swatch = next(t for t in mw.settings_panel.findChildren(ThemeItem)
                  if t.isVisible() and panel.contains(centre(t))
                  and app.widgetAt(centre(t)) is t)
    point_at(centre(swatch))
    watch("theme swatch")
    from PySide6.QtWidgets import QLabel
    point_at(centre(next(lbl for lbl in mw.settings_panel.findChildren(QLabel)
                         if lbl.objectName() == "theme_interval_label" and lbl.isVisible())))
    watch("theme interval")
    mw.tabs.setCurrentIndex(2)
    settle(0.5)

    # The banner slides in over the remaining-time label, under a pointer that doesn't move.
    label = mw.total_time_label
    point_at(label.mapToGlobal(QPoint(label.width() - 8, label.height() // 2 + 2)))
    out["on the label"] = showing()
    mw._update_status_banner_ui("Loading library... (1/9)", show_banner=True, show_cancel=True)
    settle(0.5)
    watch("banner")
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
