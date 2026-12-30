"""Real mouse clicks on the status banner over every open panel and popup, in the REAL MainWindow
(real mpv with ao=null, scratch library). Started by tests/test_realapp_banner_clicks.py with
HOME and every XDG folder in a temp directory. Prints one line: RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)


# What is open under the clicks, by process; "controls" clicks the banner's buttons and link.
GROUPS = {"panels a": ("library", "settings", "speed", "sleep"),
          "panels b": ("sprint", "stats", "tags", "book_detail", "sidebar"),
          "popups": ("chapter list", "excluded books"),
          "controls": ()}
MOST_CLOSED = 5         # then the rest of that panel's clicks are left out: reopening takes 2 s


def main():
    root, group = sys.argv[1], sys.argv[2]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "75")), exit=True)
    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has
    from PySide6.QtCore import QEventLoop, QPoint, Qt, QTimer
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import write_mp3
    db = LibraryDB()
    lib = os.path.join(root, "books")
    book = os.path.join(lib, "A - Book")
    os.makedirs(book)
    for i in range(3):                                      # three files: three chapters
        write_mp3(os.path.join(book, f"{i + 1:02}.mp3"), 300)
    excluded = []
    for i in range(20):
        folder = os.path.join(lib, f"C - Filler {i:02}")
        os.makedirs(folder)
        write_mp3(os.path.join(folder, "01.mp3"), 5)
        if i < 9:
            excluded.append(folder)
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    for folder in excluded:
        db.set_book_excluded(folder, True)
    book_id = db.get_book_id(book)
    Config().set_last_book_id(book_id)

    def wait_until(pred, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if pred():
                return True
            loop = QEventLoop()
            QTimer.singleShot(10, loop.quit)
            loop.exec()
        return pred()

    def settle(seconds):
        wait_until(lambda: False, seconds)

    from fabulor.app import MainWindow
    mw = MainWindow()
    scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: scans.append(1))
    wait_until(lambda: scans and not mw._launch_scan_active, 15)
    wait_until(lambda: mw.player.chapter_list and mw._load_pos_known, 10)
    settle(1)
    pm, banner, chapters = mw.panel_manager, mw.status_banner, mw.chapter_list_widget
    excluded_popup = mw.excluded_books_popup

    def open_excluded():
        pm._open_settings_flow()
        settle(0.6)
        mw.tabs.setCurrentWidget(mw.library_tab)
        settle(0.3)
        excluded_popup.set_expanded(True)
        mw.excluded_books_section.set_expanded(True)

    def panel(key):
        w = getattr(pm, f"{key}_panel")
        return lambda: w.isVisible() and not pm._is_closing(key)

    # name: (opens it, is it open)
    things = {key: (getattr(pm, f"_open_{key}_flow"), panel(key))
              for key in ("library", "settings", "speed", "sleep", "sprint", "stats", "tags")}
    things["book_detail"] = (lambda: pm.open_book_detail(
        {"id": book_id, "path": book, "title": "Book", "author": "A"}), panel("book_detail"))
    things["sidebar"] = (pm._toggle_sidebar, lambda: pm.sidebar_expanded)
    fading = []
    real_fade = chapters.fade_out
    chapters.fade_out = lambda *a, **k: (fading.append(1), real_fade(*a, **k))[1]
    things["chapter list"] = (lambda: (fading.clear(), mw._show_chapter_dropdown()),
                              lambda: chapters.isVisible() and not fading)
    things["excluded books"] = (open_excluded, lambda: excluded_popup.is_expanded
                                and panel("settings")())

    def click(p, button=Qt.MouseButton.LeftButton, double=False):
        """Through the window itself, so that Qt finds the target and the app's filter sees
        the same events as with a real mouse."""
        (QTest.mouseDClick if double else QTest.mouseClick)(
            mw.windowHandle(), button, Qt.KeyboardModifier.NoModifier, p)

    def nothing_open():
        return (not pm.is_any_panel_visible() and not chapters.isVisible()
                and not pm._any_panel_animating() and not pm.is_overlay_open_or_committed())

    def close_all():
        for _ in range(4):
            pm.hide_all_panels()
            if wait_until(nothing_open, 2):
                break
        settle(0.1)

    def open_thing(name):
        close_all()
        begin, is_open = things[name]
        begin()
        ok = wait_until(is_open, 3)
        wait_until(lambda: not pm._any_panel_animating(), 3)
        settle(0.1)
        return ok and is_open()

    def scan_message():
        mw._update_status_banner_ui("Loading library... (1/9)", show_banner=True,
                                    show_cancel=True)

    def rescan_result():
        mw._show_rescan_result({}, [], [], None)

    def eof_prompt():
        mw._update_status_banner_ui(text="Marked as finished.", show_banner=True,
                                    show_cancel=False, retire_eof_prompt=False)
        mw._set_eof_close_handler(mw._dismiss_eof_prompt)
        mw.eof_revert_btn.setEnabled(True)
        mw.eof_revert_btn.show()
        mw.eof_close_btn.show()

    def plain():
        mw._update_status_banner_ui(text="A message.", show_banner=True, show_cancel=False)
    messages = {"scan": scan_message, "rescan result": rescan_result, "finished": eof_prompt,
                "plain": plain}

    def show(message):
        messages[message]()
        mw.status_hide_timer.stop()
        settle(0.35)

    def places():
        """name: a point of the window. The banner's edges and corners, its middle row where
        no button is, and beside each control."""
        top, w = banner.y(), banner.width()
        at = {f"{x_name} {y_name}": QPoint(x, top + y)
              for x_name, x in (("left", 0), ("middle", w // 2), ("right", w - 1))
              for y_name, y in (("top", 0), ("centre", 18), ("bottom", 35))}
        at["under the text"] = QPoint(60, top + 34)
        for name in ("cancel_scan_btn", "eof_close_btn", "eof_revert_btn"):
            btn = getattr(mw, name)
            if btn.isVisible():
                g = btn.geometry()
                at[f"left of {name}"] = QPoint(g.x() - 1, top + g.center().y())
                at[f"below {name}"] = QPoint(g.center().x(), top + g.y() + g.height())
        return at

    out = {"height": banner.height(), "closed": {}, "opened": {}, "clicks": 0,
           "missed": [], "outside": {}}
    for name in GROUPS[group]:
        is_open = things[name][1]
        closed = out["closed"][name] = []
        out["opened"][name] = open_thing(name)
        for message in messages:
            show(message)
            if message != "scan" and name not in ("settings", "chapter list"):
                continue
            up = banner.isVisible() and banner.y() == mw.height() - 36
            for place, p in places().items():
                hit = mw.childAt(p)
                if not up or not (hit is banner or banner.isAncestorOf(hit)):
                    out["missed"].append([name, message, place, type(hit).__name__])
                    continue
                kinds = ("left", "right", "double") if place in (
                    "middle bottom", "right centre") else ("left",)
                for kind in kinds if len(closed) < MOST_CLOSED else ():
                    out["clicks"] += 1
                    click(p, Qt.MouseButton.RightButton if kind == "right"
                          else Qt.MouseButton.LeftButton, kind == "double")
                    settle(0.02)
                    if not is_open():
                        closed.append(f"{message}: {place}, {kind}")
                        open_thing(name)
                        show(message)
        # A click beside the banner still closes it.
        if name in ("settings", "chapter list"):
            click(QPoint(mw.width() - 4, banner.y() - 6))
            settle(0.05)
            out["outside"][name] = is_open()
        mw._dismiss_status_banner()
        settle(0.3)

    # The banner's controls, clicked once each over an open panel and an open chapter list.
    real_read = ScannerWorker._extract_metadata
    ScannerWorker._extract_metadata = lambda *a, **k: (time.sleep(0.1), real_read(*a, **k))[1]
    full = []
    real_full = mw.library_controller.start_full_scan
    mw.library_controller.start_full_scan = lambda *a, **k: (full.append(1), real_full(*a, **k))[1]

    def middle(btn):
        return btn.mapTo(mw, btn.rect().center())
    out["controls"] = {}
    for name in ("settings", "chapter list") if group == "controls" else ():
        is_open = things[name][1]
        c = out["controls"][name] = {}

        def after(what, done):
            c[what] = [bool(wait_until(done, 4)), is_open()]
            if not is_open():
                open_thing(name)
        open_thing(name)
        real_full()
        wait_until(mw.scanner.is_full_scan_running, 5)
        settle(0.4)
        click(middle(mw.cancel_scan_btn))
        after("cancel", lambda: mw.status_label.text() == "Scan cancelled.")
        wait_until(lambda: not mw.scanner.is_running(), 10)
        show("rescan result")
        click(middle(mw.eof_close_btn))
        after("close", lambda: not banner.isVisible())
        # The 200 ms timer retires the prompt of a book that isn't at its end.
        mw.ui_timer.stop()
        mw._eof_book_id = book_id
        show("finished")
        click(middle(mw.eof_revert_btn))
        after("revert", lambda: mw.status_label.text() == "Finished status reverted.")
        mw.ui_timer.start()
        show("rescan result")
        fm = mw.status_label.fontMetrics()
        text_w = fm.horizontalAdvance("No changes found · Full scan")
        label = mw.status_label
        x = label.x() + (label.width() + text_w) // 2 - 15     # inside "scan", at the end
        full.clear()
        click(QPoint(x, banner.y() + label.geometry().center().y()))
        after("link", lambda: full)
        mw.library_controller._on_cancel_scan_clicked()
        wait_until(lambda: not mw.scanner.is_running(), 10)
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
