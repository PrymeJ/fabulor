"""Real mouse presses all over the player view, in the REAL MainWindow (real mpv with ao=null,
scratch library). Started by tests/test_realapp_blank_clicks.py with HOME and every XDG folder in
a temp directory. Prints one line: RESULT <json>.

"map <state>": a press on every third pixel (every twelfth over the cover), with everything it could close or start replaced by a
recorder, so that nothing moves meanwhile. Returned: the presses that reached nothing, by widget.
"closes ...": real panels and popups, really closed. "keeps": the visible text, the icon and the
volume bar with the sidebar open. "times": where the two times show a hand, and where they toggle.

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

# What the player shows. "one chapter" has its chapter row ghosted (transparent text).
STATES = ("sleep text", "nothing in the middle", "muted", "volume bar", "scrolling name",
          "one chapter", "no book", "empty library")
STEP, COVER_STEP = 3, 12
THINGS = {"closes a": ("sidebar", "chapter list", "excluded books"),
          "closes b": ("library", "settings", "speed", "sleep"),
          "closes c": ("sprint", "stats", "tags", "book_detail")}
GROUPS = (*STATES, *THINGS, "closes empty", "keeps", "times")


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
    from PySide6.QtWidgets import QApplication, QPushButton
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import write_mp3
    db = LibraryDB()
    lib = os.path.join(root, "books")
    book, single = os.path.join(lib, "A - Book"), os.path.join(lib, "B - Single")
    empty = group in ("empty library", "closes empty")
    if not empty:
        for folder, parts in ((book, 3), (single, 1)):
            os.makedirs(folder)
            for i in range(parts):
                name = ("A chapter name much too long to fit between the two times"
                        if group == "scrolling name" else "Part")
                write_mp3(os.path.join(folder, f"{i + 1:02} {name}.mp3"), 300)
        fillers = [os.path.join(lib, f"C - Filler {i}") for i in range(9 * (group == "closes a"))]
        for folder in fillers:
            os.makedirs(folder)
            write_mp3(os.path.join(folder, "01.mp3"), 5)
        db.add_scan_location(lib)
        ScannerWorker(str(db.db_path)).run_scan()
        for folder in fillers:
            db.set_book_excluded(folder, True)
        if group != "no book":
            Config().set_last_book_id(db.get_book_id(single if group == "one chapter" else book))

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
    from fabulor.ui.controls import ClickSlider
    mw = MainWindow()
    pm = mw.panel_manager
    if not empty and group != "no book":
        wait_until(lambda: mw.player.duration and mw._load_pos_known, 15)
    settle(2)

    def middle(what):
        """What the slot between the two times shows."""
        mw.vol_hide_timer.stop()
        mw.vol_fade_anim.stop()
        mw.volume_slider.setValue(0 if what == "muted" else 50)
        settle(0.7)                                         # the bar has faded in
        mw.vol_hide_timer.stop()
        if what != "volume bar":
            mw.vol_fade_anim.stop()
            mw.vol_opacity.setOpacity(0.0)
            mw._on_sleep_display_text_updated("12:34" if what == "sleep text" else "")
            mw._settle_vol_stack()

    def press(p, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(mw.windowHandle(), button, Qt.KeyboardModifier.NoModifier, p)

    names = {id(v): k for k, v in vars(mw).items() if hasattr(v, "objectName")}

    def name_of(w):
        while w is not None and id(w) not in names and w is not mw:
            w = w.parentWidget()
        return "main window" if w is None or w is mw else names[id(w)]

    chapters, excluded = mw.chapter_list_widget, mw.excluded_books_popup

    def open_excluded():
        pm._open_settings_flow()
        settle(0.6)
        mw.tabs.setCurrentWidget(mw.library_tab)
        settle(0.3)
        excluded.set_expanded(True)
        mw.excluded_books_section.set_expanded(True)

    def visible(w):
        return lambda: w.isVisible()
    # name: (opens it, is it open)
    things = {key: (getattr(pm, f"_open_{key}_flow"), visible(getattr(pm, f"{key}_panel")))
              for key in ("library", "settings", "speed", "sleep", "sprint", "stats", "tags")}
    things["book_detail"] = (lambda: pm.open_book_detail(
        {"id": db.get_book_id(book), "path": book, "title": "Book", "author": "A"}),
        lambda: pm.book_detail_panel.isVisible())
    things["sidebar"] = (pm._toggle_sidebar, lambda: pm.sidebar_expanded)
    things["chapter list"] = (mw._show_chapter_dropdown, visible(chapters))
    things["excluded books"] = (open_excluded, lambda: excluded.is_expanded
                                or mw.settings_panel.isVisible())

    def quiet():
        return not pm._any_panel_animating() and pm._pending_panel_open is None

    def open_thing(name):
        begin, is_open = things[name]
        if not is_open():
            begin()
        ok = wait_until(is_open, 3)
        # The first Library slide starts late, and a click during a slide-in does nothing.
        wait_until(lambda: quiet() and not pm._library_entry_animation_pending, 3)
        settle(0.05)
        return ok

    def closed(name):
        """Whether it goes away; anything else that opened instead is told too."""
        wait_until(lambda: not things[name][1](), 1.2)
        wait_until(quiet, 2)
        settle(0.05)
        return [n for n in things if n != "excluded books" and things[n][1]()] == [] \
            and not things[name][1]()

    def spots():
        """Points that miss the text or the icon of each widget that is wider than it."""
        def at(w, x, y=None):
            return w.mapTo(mw, QPoint(x, w.height() // 2 if y is None else y))
        name, slot = mw.current_chapter_label, mw.vol_stack
        return {"left of the chapter name": at(name, 6),
                "right of the chapter name": at(name, name.width() - 6),
                "left of the total time": at(mw.total_time_label, 3),
                "left of the chapter's time": at(mw.chap_duration_label, 1),
                "left of the middle": at(slot, 4),
                "right of the middle": at(slot, slot.width() - 4)}

    out = {}
    if group in STATES:
        if group not in ("empty library", "no book", "one chapter", "scrolling name"):
            middle(group)
        out["chapters"] = [mw._chapter_ui_active, mw._chapter_label_clickable,
                           mw.current_chapter_label.text(), mw.vol_stack.currentIndex(),
                           mw.current_chapter_label._timer.isActive()]
        reached = []

        def record(owner, attr):
            setattr(owner, attr, lambda *a, _n=attr, **k: reached.append(_n))
        for attr in ("hide_all_panels", "dismiss_sidebar", "_toggle_sidebar",
                     "handle_drag_area_right_click"):
            record(pm, attr)
        for attr in ("toggle_play_pause", "_restore_from_mute"):
            record(mw, attr)
        pm.is_any_panel_visible = lambda: True              # as if something were open
        pm.active_full_panel = lambda: "settings"
        mw.current_chapter_label.clicked.disconnect()
        mw.current_chapter_label.clicked.connect(lambda: reached.append("name"))
        mw.sleep_timer_label.clicked.disconnect()
        mw.sleep_timer_label.clicked.connect(lambda: reached.append("indicator"))
        out["swallowed"], out["presses"] = {}, 0
        press(QPoint(3, 3))
        for button in ("Left", "Right"):
            swallowed = {}
            top = mw.visual_area.mapTo(mw, QPoint(0, 0)).y()
            cover = range(top + 9, top + mw.visual_area.height() - 9)
            for x, y in [(x, y) for y in range(0, mw.height(), STEP)
                         for x in range(0, mw.width(), STEP)]:
                if y in cover and (x % COVER_STEP or y % COVER_STEP):
                    continue
                w = mw.childAt(x, y)
                # A button or a visible bar is a control over its whole area; the
                # indicator only looks like one where its text is.
                if (isinstance(w, (QPushButton, ClickSlider))
                        and w is not mw.sleep_timer_label):
                    continue
                reached.clear()
                press(QPoint(x, y), getattr(Qt.MouseButton, f"{button}Button"))
                out["presses"] += 1
                if not reached:
                    swallowed.setdefault(name_of(w), []).append([x, y])
            out["swallowed"][button] = swallowed
        out["rects"] = {k: [*w.mapTo(mw, QPoint(0, 0)).toTuple(), w.width(), w.height()]
                        for k, w in ((k, getattr(mw, k)) for s in out["swallowed"].values()
                                     for k in s if k != "main window")}
        if os.environ.get("BLANK_CLICKS_SHOT"):
            mw.grab().save(os.environ["BLANK_CLICKS_SHOT"])
    elif group in THINGS or group == "closes empty":
        middle("nothing in the middle")
        out["closed"], out["opened"] = {}, {}
        paused = mw.player.pause if mw.player.instance else None
        for name in THINGS.get(group, ("settings", "sleep")):
            at = {"title bar": QPoint(150, 16), "beside the cover": QPoint(286, 200)}
            if name in ("sidebar", "chapter list"):
                at.update(spots())
                at["the cover"] = QPoint(150, 80)
                if name == "sidebar":                       # the chapter list covers it
                    at["beside a button"] = QPoint(4, 440)
            elif name not in ("library", "book_detail"):
                at["right of the slider"] = QPoint(296, 508)
                at["below the panel"] = QPoint(150, 560)
            else:
                del at["beside the cover"]                  # these cover the whole width
            for where, p in at.items():
                for button in ("Left", "Right"):
                    case = f"{name}: {where}, {button}"
                    out["opened"][case] = open_thing(name)
                    press(p, getattr(Qt.MouseButton, f"{button}Button"))
                    out["closed"][case] = closed(name)
                    if not out["closed"][case]:
                        pm.hide_all_panels()
                        closed(name)
        if empty:
            press(QPoint(150, 300), Qt.MouseButton.RightButton)
            settle(0.5)
            out["sidebar without books"] = pm.sidebar_expanded
        elif mw.player.instance:
            out["playback touched"] = bool(mw.player.pause) != bool(paused)
    elif group == "times":
        from PySide6.QtGui import QCursor

        def hand():
            return mw.windowHandle().cursor().shape() == Qt.CursorShape.PointingHandCursor

        def point_at(p):
            QCursor.setPos(mw.mapToGlobal(p))
            app.processEvents()

        def show(remaining):
            mw.show_remaining_time = remaining
            mw._update_ui_sync()
        for key in ("chap_duration_label", "total_time_label"):
            lbl = getattr(mw, key)
            o = out[key] = {"differ": [], "hands": 0, "points": 0}
            corner = lbl.mapTo(mw, QPoint(0, 0))
            for remaining in (False, True):
                for y in range(0, lbl.height(), 2):
                    for x in range(0, lbl.width(), 2):
                        show(remaining)
                        p = corner + QPoint(x, y)
                        point_at(p)
                        shown = hand()
                        press(p)
                        toggled = mw.show_remaining_time != remaining
                        o["points"] += 1
                        o["hands"] += shown
                        if shown != toggled:
                            o["differ"].append([remaining, x, y, shown, toggled])
            # A still pointer on the "-" of the remaining time: a click takes it away.
            show(True)
            long_w = lbl.fontMetrics().horizontalAdvance(lbl.text())
            still = corner + QPoint(max(0, lbl.width() - long_w) + 1, 12)
            point_at(corner + QPoint(lbl.width() // 2, -3))
            point_at(still)
            o["still"] = [lbl.text(), hand()]
            press(still)
            o["still"] += [lbl.text(), hand()]
            show(True)
            o["still"].append(hand())
        # Ghosted under a still pointer, and back.
        lbl = mw.chap_duration_label
        point_at(lbl.mapTo(mw, QPoint(lbl.width() - 8, 12)))
        o = out["ghosted"] = [hand()]
        mw._set_chapter_ui_active(False)
        o.append(lbl.cursor().shape() == Qt.CursorShape.PointingHandCursor)
        mw._set_chapter_ui_active(True)
        o.append(lbl.cursor().shape() == Qt.CursorShape.PointingHandCursor)
    elif group == "keeps":
        def at_centre(w):
            return w.mapTo(mw, QPoint(w.width() // 2, w.height() // 2))
        time_text = mw.total_time_label.mapTo(mw, QPoint(mw.total_time_label.width() - 12, 12))
        middle("nothing in the middle")
        open_thing("sidebar")
        was = mw.show_remaining_time
        press(time_text)
        out["time"] = [mw.show_remaining_time != was, closed("sidebar")]
        chap = mw.chap_duration_label
        was = mw.show_remaining_time
        press(chap.mapTo(mw, QPoint(chap.width() - 8, 12)))
        out["chapter time"] = mw.show_remaining_time != was
        open_thing("sidebar")
        press(at_centre(mw.current_chapter_label))
        settle(0.6)
        out["name"] = [chapters.isVisible(), pm.sidebar_expanded]
        press(QPoint(150, 80))
        closed("chapter list")
        middle("sleep text")
        clicks = []
        mw.sleep_timer_label.clicked.connect(lambda: clicks.append(1))
        press(at_centre(mw.vol_stack))
        out["indicator"] = len(clicks)
        settle(0.6)
        pm.hide_all_panels()
        settle(0.8)
        middle("muted")
        out["muted page"] = mw.vol_stack.currentIndex()
        press(at_centre(mw.vol_stack))
        out["icon"] = wait_until(lambda: mw.volume_slider.value() > 0
                                 and not mw.volume_slider.is_flowing(), 4)
        middle("volume bar")
        open_thing("sidebar")
        g = mw.volume_slider
        press(g.mapTo(mw, QPoint(int(g.width() * 0.8), g.height() // 2)))
        out["volume"] = [g.value(), closed("sidebar")]
        # Above the bar, in the same slot: blank.
        mw.vol_hide_timer.stop()
        open_thing("sidebar")
        press(mw.vol_stack.mapTo(mw, QPoint(30, 2)))
        out["above the bar"] = [g.value(), closed("sidebar")]
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
