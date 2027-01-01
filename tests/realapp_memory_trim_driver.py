"""When the memory trim runs, in the REAL MainWindow (offscreen, real mpv with ao=null, scratch
library). Started by tests/test_memory_trim.py. Prints one line: RESULT <json>.

The trim is asked for all the time and replaced by a recorder. What is moving at that moment is
read from every animation object in the process, not from the app's own list.
Not collected by pytest (no test_ prefix).
"""
import gc
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(os.path.dirname(HERE), "src"), HERE]


def main():
    root = sys.argv[1]
    import faulthandler
    faulthandler.dump_traceback_later(80, exit=True)
    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV
    player_mod.MPV = lambda *a, **k: real_mpv(*a, **{**k, "ao": "null"})
    from fabulor import audio_output, memory_trim
    audio_output.check_output = lambda: audio_output.READY
    memory_trim.WAIT_MS = memory_trim.RECHECK_MS = 15
    from PySide6.QtCore import QAbstractAnimation, QEventLoop, QPropertyAnimation, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import write_mp3
    db, lib = LibraryDB(), os.path.join(root, "books")
    books = [os.path.join(lib, n) for n in ("A - One", "B - Two")]
    for book in books:
        os.makedirs(book)
        for i in range(4):
            write_mp3(os.path.join(book, f"{i + 1:02}.mp3"), 300)
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    for book in books:
        db.update_progress(book, 700.0)
    Config().set_last_book_id(db.get_book_id(books[0]))

    from fabulor.app import MainWindow
    from fabulor.themes import THEMES
    mw = MainWindow()
    pm = mw.panel_manager

    def wait(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            loop = QEventLoop()
            QTimer.singleShot(10, loop.quit)
            loop.exec()

    def moving():
        out = []
        for o in gc.get_objects():
            if isinstance(o, QAbstractAnimation):
                try:
                    if o.state() == QAbstractAnimation.State.Running and o.loopCount() > 0:
                        out.append(bytes(o.propertyName()).decode()
                                   if isinstance(o, QPropertyAnimation) else type(o).__name__)
                except RuntimeError:            # its C++ half is gone
                    pass
        return out

    runs, seen = [], set()

    def trim(_keep):
        runs.append(moving())

    mw.memory_trim._trim = trim
    out = {}

    def step(name, act, close=lambda: None):
        seen.clear()
        runs.clear()
        act()
        end = time.monotonic() + 2.2
        while time.monotonic() < end:
            if not mw.memory_trim._timer.isActive():
                mw.memory_trim.after_book_change()
            seen.update(moving())
            wait(0.01)
        during = [r for r in runs if r]
        runs.clear()
        close()
        mw.memory_trim.after_book_change()
        wait(6, lambda: bool(runs))
        during += [r for r in runs if r]
        out[name] = {"moved": sorted(seen), "during": during, "after": bool(runs)}

    mw.show()
    wait(10, lambda: mw.player.duration and mw._load_pos_known)
    wait(2)
    step("still", lambda: None)
    step("change of book", lambda: mw._on_book_play_requested(books[1]))
    for key in ("library", "settings", "stats"):
        step(key, getattr(pm, f"_open_{key}_flow"), pm.hide_all_panels)
    step("sidebar", pm._toggle_sidebar, pm._toggle_sidebar)
    step("chapter list", mw._show_chapter_dropdown, mw.chapter_list_widget.hide)
    other = next(t for t in THEMES if t != mw.theme_manager._current_theme_name)
    step("theme", lambda: mw.theme_manager._on_theme_changed(other))
    step("undo", lambda: mw._trigger_undo(0.0, 500.0))
    step("volume", lambda: mw._on_volume_changed(40) if hasattr(mw, "_on_volume_changed")
         else mw.volume_slider.setValue(40))
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
