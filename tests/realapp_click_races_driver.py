"""Clicks landing while a panel slides, in the REAL MainWindow (offscreen, real mpv with ao=null,
scratch library, Frosty backdrop). Started by tests/test_realapp_click_races.py, one process per
group of cases, with HOME and every XDG folder pointed at a temp directory. Prints one line:
RESULT <json>, {case: what is on screen once everything has settled}.

A click is timed by the slide's OWN clock (QPropertyAnimation.currentTime()), not the wall clock:
a slow machine, or several groups running at once, can't move it to another part of the slide.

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

PANELS = ("library", "settings", "speed", "sleep", "sprint", "stats", "tags")
CLICKS = ("cover", "beside", "right", "space")
CLOSING_AT = (0.1, 0.5, 0.9)                       # share of the slide's duration
OPENING_AT = (0.3, 0.7)                            # 0.3 of 300 ms = 90 ms, the reported moment
DETAIL_AT_MS = (20, 50, 120, 200, 280)
TAB_AT_MS = (30, 150, 250)
UNDER_AT_MS = (20, 60, 150)
EARLY_AT_MS = (0, 10, 30)                          # 0: before the slide's first frame


def main():
    group, root = sys.argv[1], sys.argv[2]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "170")), exit=True)
    import locale

    import fabulor.logger_setup as logger_setup
    tripwires = logger_setup.Path(root) / "TRIPWIRES.txt"
    logger_setup.tripwire_path = lambda: tripwires          # never the repo's own file
    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has
    logger_setup.setup_logging()

    from PySide6.QtCore import QAbstractAnimation, QEventLoop, QPoint, Qt, QTimer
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
    write_mp3(os.path.join(book, "01.mp3"), 600)
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    config = Config()
    config.set_panel_backdrop("frosty")
    config.set_last_book_id(db.get_book_id(book))

    def wait_until(pred, seconds, step_ms=10):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if pred():
                return True
            loop = QEventLoop()
            QTimer.singleShot(step_ms, loop.quit)
            loop.exec()
        return pred()

    from fabulor.app import MainWindow
    mw = MainWindow()
    scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: scans.append(a))
    wait_until(lambda: scans and not mw._launch_scan_active, 15)
    wait_until(lambda: mw.player.time_pos is not None, 10)
    mw.activateWindow()
    mw.tabs.setCurrentIndex(1)          # Settings' Themes tab never has the transport blur
    pm, overlay = mw.panel_manager, mw.panel_manager._transport_bar_blur
    running = QAbstractAnimation.State.Running

    def widget(key):
        return getattr(pm, f"{key}_panel")

    def anim(key):
        return getattr(pm, f"{key}_panel_animation")

    def settle():
        def quiet():
            return not pm._any_panel_animating() and not pm._panels_settled_waiters \
                and pm._pending_panel_open is None
        wait_until(quiet, 6)
        wait_until(lambda: False, 0.06)
        wait_until(quiet, 6)

    def blur():
        return {"overlay": not overlay._overlay.isHidden() or overlay._active,
                "radius": pm.blur_effect.blurRadius()}

    def state():
        settle()
        open_ = [k for k in (*PANELS, "book_detail") if widget(k).isVisible()]
        b = blur()
        return {"open": open_, "sidebar": pm.sidebar_expanded, **b,
                "stuck": not open_ and (b["overlay"] or b["radius"] > 0),
                "tripwires": tripwires.read_text() if tripwires.exists() else ""}

    def reset():
        """Back to the bare main window, whatever the last case left behind."""
        def slides_over():
            return not pm.is_any_panel_animating() and pm._pending_panel_open is None
        wait_until(slides_over, 6)
        for _ in range(3):
            pm.hide_all_panels()
            wait_until(slides_over, 6)
            if not pm.is_any_panel_visible():
                break
        assert not pm.is_any_panel_visible(), "could not get back to the main window"
        overlay.hide_for_panel()
        pm.blur_animation.stop()
        pm.blur_effect.setBlurRadius(0)
        pm._clear_visual_area_clip()
        settle()                                    # let anything still waiting run
        tripwires.unlink(missing_ok=True)
        if mw.player.instance and not mw.player.instance.pause:
            mw.player.instance.pause = True

    def open_panel(key):
        getattr(pm, f"_open_{key}_flow")()
        wait_until(lambda: anim(key).state() == running, 3, 2)

    def opened(key):
        open_panel(key)
        wait_until(lambda: anim(key).state() != running, 3)
        wait_until(lambda: False, 0.05)
        # Jump to the end of the 1.5 s blur-in. Closed any sooner, a panel has hardly any blur
        # to leave behind, and a stuck one would go unnoticed.
        if pm.blur_animation.state() == running:
            pm.blur_animation.setCurrentTime(pm.blur_animation.duration())

    def at(key, ms):
        """Run the event loop until `key`'s slide has played `ms` ms; False if it is over."""
        a = anim(key)
        wait_until(lambda: a.state() != running or a.currentTime() >= ms, 3, 1)
        return a.state() == running

    def click(kind, detail=False):
        if kind == "cover":
            # Straight to the cover area, whatever covers it: harsher than a real click, which
            # a sliding panel may still catch.
            QTest.mouseClick(mw.visual_area, Qt.MouseButton.LeftButton, pos=QPoint(20, 60))
        elif kind == "beside":
            # A real hit test: the strip right of a 90%-width panel, or, for Book Detail (which
            # leaves to the right), the strip above the panel it uncovers.
            p = QPoint(6, 44) if detail else QPoint(288, 150)
            w = mw.childAt(p) or mw
            QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=w.mapFrom(mw, p))
        elif kind == "right":
            QTest.mouseClick(mw.visual_area, Qt.MouseButton.RightButton, pos=QPoint(20, 60))
        elif kind == "space":
            QTest.keyClick(app.focusWidget() or mw, Qt.Key.Key_Space)
        elif kind == "play":
            mw.toggle_play_pause()

    def landed(case):
        """Run a case again if its click came too late: one slow frame can end the slide before
        a click due near its end. Only a click that never landed is repeated, never a result."""
        for _ in range(3):
            r = case()
            if r["hit"]:
                break
        return r

    def pressed(key, kind):
        """Click, and say where the slide was at that moment."""
        a = anim(key)
        hit = {"hit": a.state() == running, "clicked_at": a.currentTime()}
        click(kind)
        return {**hit, "sidebar_started": pm.sidebar_expanded}

    out = {}
    if group == "opening":
        for key in PANELS:
            for share in OPENING_AT:
                reset()
                open_panel(key)
                hit = at(key, share * anim(key).duration())
                click("right")
                started = pm.sidebar_expanded
                s = state()
                out[f"{key}-{share}"] = {**s, "hit": hit, "sidebar_started": started}
    elif group.startswith("closing"):
        for key in PANELS[int(group[-1])::4]:
            for kind in CLICKS:
                for share in CLOSING_AT:
                    def case():
                        reset()
                        opened(key)
                        getattr(pm, f"_close_{key}_flow")()
                        hit = at(key, share * anim(key).duration())
                        click(kind)
                        return {**state(), "hit": hit}
                    out[f"{key}-{kind}-{share}"] = landed(case)
    elif group.startswith("early_opening"):
        # From the sidebar, as in real use: its own slide-out has only just ended.
        for key in PANELS[int(group[-1])::4]:
            for kind in CLICKS:
                for ms in EARLY_AT_MS:
                    reset()
                    pm._toggle_sidebar()
                    wait_until(lambda: pm.sidebar_expanded and not pm.is_any_panel_animating(), 3)
                    began = []

                    def at_start(new, _old):
                        if new == running and not began:
                            began.append(anim(key).currentTime())
                            if ms == 0:
                                QTimer.singleShot(0, lambda: hit.append(pressed(key, kind)))

                    hit = []
                    anim(key).stateChanged.connect(at_start)
                    getattr(mw, f"{key}_trigger_btn").click()
                    wait_until(lambda: began, 3, 1)
                    if ms:
                        at(key, ms)
                        hit.append(pressed(key, kind))
                    else:
                        wait_until(lambda: hit, 3, 1)
                    anim(key).stateChanged.disconnect(at_start)
                    out[f"{key}-{kind}-{ms}"] = {**state(), **hit[0]}
    elif group.startswith("early_closing"):
        for key in PANELS[int(group[-1])::4]:
            for kind in CLICKS:
                for ms in EARLY_AT_MS:
                    reset()
                    opened(key)
                    getattr(pm, f"_close_{key}_flow")()
                    if ms:
                        at(key, ms)
                    hit = pressed(key, kind)
                    out[f"{key}-{kind}-{ms}"] = {**state(), **hit}
    elif group.startswith("detail"):
        _, under, half = group.split("_")
        kinds = {"a": ("play", "cover", "beside"), "b": ("right", "space")}[half]

        def open_detail():
            pm.open_book_detail({"path": book}, tab="stats", context="")
            wait_until(lambda: anim("book_detail").state() != running, 3)
            wait_until(lambda: False, 0.05)
        for kind in kinds:
            for ms in DETAIL_AT_MS:
                def case():
                    reset()
                    opened(under)
                    open_detail()
                    pm._close_book_detail_flow()
                    hit = at("book_detail", ms)
                    click(kind, detail=True)
                    return {**state(), "hit": hit}
                out[f"{under}-{kind}-{ms}"] = landed(case)
        if half == "b":
            # The control: closing Book Detail and doing nothing else brings the blur back.
            reset()
            opened(under)
            open_detail()
            pm._close_book_detail_flow()
            out[f"{under}-control"] = state()
            # Opened over a panel that is still sliding in: that panel is what it returns to.
            reset()
            open_panel(under)
            hit = at(under, 60)
            pm.open_book_detail({"path": book}, tab="stats", context="")
            named = pm._book_detail_underlay
            settle()
            pm._close_book_detail_flow()
            out[f"{under}-over_opening"] = {**state(), "hit": hit, "underlay": named}
    elif group == "over_closing":
        # Book Detail opened over a panel that is sliding out: nothing to return to.
        for under in ("stats", "tags", "library"):
            for ms in UNDER_AT_MS:
                def case():
                    reset()
                    opened(under)
                    getattr(pm, f"_close_{under}_flow")()
                    hit = at(under, ms)
                    pm.open_book_detail({"path": book}, tab="stats", context="")
                    named = pm._book_detail_underlay
                    while_open = state()
                    pm._close_book_detail_flow()
                    return {**state(), "hit": hit, "underlay": named, "while_open": while_open}
                out[f"{under}-{ms}"] = landed(case)
    elif group == "speed":
        def press():
            QTest.mouseClick(mw.speed_button, Qt.MouseButton.LeftButton)

        for key in PANELS:
            reset()
            opened(key)
            press()
            first = state()
            if key == "speed":              # its own panel: the first press closes it
                press()
                first = {**state(), "closed_first": first["open"] == []}
            wedged = pm._pending_panel_open is not None
            reset()
            opened("library")
            out[key] = {**first, "wedged": wedged, "library_after": state()["open"]}
            pm._pending_panel_open = None   # one failure must not fail the panels after it
        # A panel with no close flow in the table: the press does nothing, nothing is wedged.
        reset()
        opened("stats")
        pm._CLOSE_ANIMS = (*pm._CLOSE_ANIMS, ("nameless", "stats_panel_animation"))
        pm.active_full_panel = lambda: "nameless"
        press()
        wedged = pm._pending_panel_open is not None
        del pm._CLOSE_ANIMS, pm.active_full_panel
        s = state()
        reset()
        opened("library")
        out["no_closer"] = {**s, "wedged": wedged, "library_after": state()["open"]}
    elif group == "settings_tab":
        def press_tab(index):
            bar = mw.tabs.tabBar()
            QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=bar.tabRect(index).center())

        for start in (0, 1):                # from Themes (never blurred) and from Look
            for ms in TAB_AT_MS:
                def case():
                    reset()
                    mw.tabs.setCurrentIndex(start)
                    opened("settings")
                    pm._close_settings_flow()
                    hit = at("settings", ms)
                    press_tab(2)
                    return {**state(), "hit": hit, "tab": mw.tabs.currentIndex()}
                closed = landed(case)
                opened("settings")          # the tab picked on the way out has its blur back
                out[f"{start}-{ms}"] = {**closed, "reopened": state()}
        # The control: the same clicks with Settings simply open.
        reset()
        mw.tabs.setCurrentIndex(0)
        opened("settings")
        out["open_on_themes"] = state()
        press_tab(2)
        out["open_to_third"] = state()
        press_tab(0)
        out["open_back_to_themes"] = state()
    elif group == "tripwire":
        # A blur armed with no panel at all, by whatever route: recorded and cleared.
        reset()
        opened("stats")
        pm.hide_all_panels()
        at("stats", 150)
        pm._apply_transport_bar_blur(pm.stats_panel)
        pm._start_visual_area_blur(pm.stats_panel, animate=False)
        out["armed_while_closing"] = state()
        reset()
        opened("stats")
        out["panel_open"] = state()
        # The Speed button while a panel slides in: the click is dropped, nothing gets wedged.
        for key in ("stats", "sprint"):
            reset()
            open_panel(key)
            hit = at(key, 90)
            mw._on_speed_button_clicked()
            out[f"speed_button_{key}"] = {**state(), "hit": hit,
                                          "wedged": pm._pending_panel_open is not None}
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
