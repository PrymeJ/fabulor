"""Runs one scenario against the REAL MainWindow, offscreen, with real mpv (ao=null), on a
scratch library. Started by tests/test_realapp_open_recovery.py in its own process, with HOME
and every XDG folder pointed at a temp directory, so nothing touches the user's library or
settings. Prints one line: RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)      # 128 kbps 44.1 kHz, ~26.1 ms


def write_mp3(path, seconds):
    with open(path, "wb") as fh:
        fh.write(FRAME * int(seconds / 0.026122))


def main():
    scenario, root = sys.argv[1], sys.argv[2]
    import faulthandler
    # A stall dumps every thread's stack and exits, so a hang shows where it is.
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "75")), exit=True)
    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):            # ao=null: no sound device needed
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio

    from fabulor.logger_setup import setup_logging
    setup_logging()                    # into $XDG_STATE_HOME, i.e. the scratch folder
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker

    db = LibraryDB()
    lib = os.path.join(root, "books")
    os.makedirs(lib)
    db.add_scan_location(lib)
    other = os.path.join(lib, "B - Other")
    os.makedirs(other)
    write_mp3(os.path.join(other, "01.mp3"), 70)

    def wait_until(pred, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(20, loop.quit)
            loop.exec()
            if pred():
                return True
        return pred()

    def settle(seconds):
        wait_until(lambda: False, seconds)

    config = Config()
    out = {}

    def make_book(name, parts, seconds):
        d = os.path.join(lib, name)
        os.makedirs(d)
        for i in range(parts):
            write_mp3(os.path.join(d, f"{i + 1:02}.mp3"), seconds)
        return d

    def save_position(path, pos):
        book_id = db.get_book_id(path)
        config.set_last_position(book_id, pos)
        db.update_progress(path, pos)
        config.set_last_book_id(book_id)
        return book_id

    def stored(path_or_id):
        book_id = path_or_id if isinstance(path_or_id, int) else db.get_book_id(path_or_id)
        book = db.get_book_by_id(book_id)
        return {"config": Config().get_last_position(book_id),
                "db": book.progress if book else None}

    def start():
        from fabulor.app import MainWindow
        mw = MainWindow()
        mw.show()
        return mw

    def wait_playing(mw, seconds=10):
        return wait_until(lambda: mw.player.time_pos and not mw.player.pause, seconds)

    if scenario.startswith("launch_fail_"):
        book = make_book("A - Book", 3, 100)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 150.0)
        kind = scenario[len("launch_fail_"):]
        if kind == "leftover":
            for f in os.listdir(book):
                os.remove(os.path.join(book, f))
            with open(os.path.join(book, ".fuse_hidden0000001a00000001"), "wb") as fh:
                fh.write(b"\x00" * 64)
        else:
            os.remove(os.path.join(book, "01.mp3"))
        if kind == "unreachable":
            from fabulor.library import open_check
            open_check._reachable = lambda loc, recorded: False
        mw = start()
        out["unloaded"] = wait_until(lambda: mw.current_file == "", 20)
        settle(1)
        out["stored"] = stored(book_id)
        out["missing"] = db.is_book_missing(book)

    elif scenario == "mp3_long_seek":
        book = make_book("A - Single", 1, 240)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 20.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1.5)
        before = mw.player.time_pos
        renamed = book + " (Unabridged)"
        os.rename(book, renamed)
        mw.player.seek_async(before + 120)                 # > 60 s: stop-and-load reload
        out["recovered"] = wait_until(
            lambda: mw.current_file == renamed and mw._open_guard is None
            and mw._reload_pending is None and mw._open_intent is None, 30)
        settle(1.5)
        out["before"] = before
        out["target"] = before + 120
        # The finished seek is itself a long MP3 seek (stop-and-load, which pauses for the
        # reload): wait until it has landed and is playing before measuring.
        out["seek_landed"] = wait_until(
            lambda: (mw.player.time_pos or 0) > out["target"] - 1 and not mw.player.pause
            and not mw.player.mp3_seek_reload_pending, 15)
        settle(1)
        out["after_seek"] = mw.player.time_pos
        out["paused"] = bool(mw.player.pause)
        out["segment_running"] = mw.session_recorder._session_segment_start is not None
        out["time_pos"] = mw.player.time_pos
        out["stored"] = stored(book_id)

    elif scenario == "reload_no_fade":
        # The cover-art theme on and a cover.jpg: a reload of the same book after a retry
        # must not start a theme fade (the cover theme has random jitter), and no fade may
        # snapshot the banner.
        from PIL import Image
        book = make_book("A - Single", 1, 240)
        Image.new("RGB", (300, 450), (30, 140, 200)).save(os.path.join(book, "cover.jpg"))
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 20.0)
        config.set_cover_art_theme_mode("with_pool")
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(2)
        tm = mw.theme_manager
        fades = []
        real_fade = tm._do_fade_with_slider_animation

        def counting_fade(*a, **kw):
            fades.append(mw.status_banner.isVisible())
            return real_fade(*a, **kw)

        tm._do_fade_with_slider_animation = counting_fade
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1.5)
        fades.clear()
        renamed = book + " (Unabridged)"
        os.rename(book, renamed)
        mw.player.seek_async(mw.player.time_pos + 120)
        out["recovered"] = wait_until(
            lambda: mw.current_file == renamed and mw._open_guard is None
            and mw._reload_pending is None and mw._open_intent is None, 30)
        settle(2)
        out["fades"] = len(fades)

    elif scenario == "banner_snapshot":
        # A Library pick found by its retry: the banner is dismissed, then the switch's cover
        # theme fades while the banner still slides out. Compare the fade's snapshot with
        # the screen just before, with and without the banner.
        from PIL import Image
        from PySide6.QtCore import QRect
        from PySide6.QtGui import QPixmap
        book = make_book("A - Single", 1, 240)
        Image.new("RGB", (300, 450), (30, 140, 200)).save(os.path.join(book, "cover.jpg"))
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 20.0)
        config.set_cover_art_theme_mode("with_pool")
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(2)
        tm, b = mw.theme_manager, mw.status_banner
        real_fade = tm._do_fade_with_slider_animation
        rec = {}

        def probe(*a, **kw):
            part = QRect(b.pos(), b.size()).intersected(mw.rect())
            rec["banner_on_screen"] = b.isVisible() and not part.isEmpty()
            with_b = mw.grab(part).toImage()
            b.hide()
            without_b = mw.grab(part).toImage()
            b.show()
            real_fade(*a, **kw)
            snap = tm._fade_overlay.pixmap().copy(part).toImage()
            px = [(x, y) for x in range(snap.width()) for y in range(snap.height())]
            rec["equal_with_banner"] = sum(snap.pixel(x, y) == with_b.pixel(x, y) for x, y in px)
            rec["equal_without_banner"] = sum(snap.pixel(x, y) == without_b.pixel(x, y)
                                              for x, y in px)
            rec["pixels"] = len(px)
            kids = mw.children()
            rec["banner_above_overlay"] = kids.index(b) > kids.index(tm._fade_overlay)

        tm._do_fade_with_slider_animation = probe
        mw._show_looking_banner()
        settle(1.5)
        mw._dismiss_status_banner()
        tm.apply_cover_theme(QPixmap(os.path.join(book, "cover.jpg")))
        settle(1)
        out.update(rec)

    elif scenario in ("no_flow_single", "no_flow_multi", "mp3_saved_over_60",
                      "pause_during_reload"):
        # A failed seek after a rename: the bars must not flow (shown at the target, set at
        # once), the seek must be finished, and the play state must be what the user asked
        # for. "mp3_saved_over_60": the restore itself is a stop-and-load (Pryme, 4 of 8
        # came back paused with the seek dropped). "pause_during_reload": Pause pressed
        # right after the reload starts.
        multi = scenario == "no_flow_multi"
        if multi:
            book = make_book("A - Parts", 3, 45)
            saved, jump = 10.0, 100.0          # part 1 -> part 3: a cross-file seek
        else:
            book = make_book("A - Single", 1, 300)
            saved = 100.0 if scenario in ("mp3_saved_over_60", "pause_during_reload") else 20.0
            jump = None                         # +120: a long MP3 seek (stop-and-load)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, saved)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1.5)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1.5)
        animations = []
        for name in ("progress_slider", "chapter_progress_slider"):
            slider = getattr(mw, name)
            real_animate = slider.animate_to

            def counting(*a, _n=name, _real=real_animate, **kw):
                animations.append(_n)
                return _real(*a, **kw)

            slider.animate_to = counting
        if scenario == "pause_during_reload":
            real_reload = mw._reload_current

            def reload_then_pause(*a, **kw):
                real_reload(*a, **kw)
                mw.toggle_play_pause()            # Pause, while the reload is under way
                out["pressed_during_reload"] = mw._reload_pending is not None

            mw._reload_current = reload_then_pause
        renamed = book + " (Unabridged)"
        os.rename(book, renamed)
        target = jump if multi else mw.player.time_pos + 120
        out["target"] = target
        # The bars as a click on the progress bar leaves them: at the clicked point (Pryme's
        # live case). A programmatic seek alone leaves them at the old position, and then
        # nothing would ever flow back and forth.
        mw.progress_slider.setValue(int(target / mw.player.duration * 1000))
        if mw._chapter_ui_active:
            mw.chapter_progress_slider.setValue(900)
        mw.player.seek_async(target)
        out["recovered"] = wait_until(
            lambda: mw.current_file == renamed and mw._open_guard is None
            and mw._reload_pending is None and mw._open_intent is None
            and mw._finish_seek is None, 30)
        out["at_target"] = wait_until(
            lambda: abs((mw.player.time_pos or 0) - target) < 4
            and not mw.player.mp3_seek_reload_pending and not mw.player.is_seeking, 10)
        settle(2)
        out["animations"] = animations
        out["time_pos"] = mw.player.time_pos
        out["paused"] = bool(mw.player.pause)
        out["segment_running"] = mw.session_recorder._session_segment_start is not None

    elif scenario == "switch_flows":
        # A normal book switch still flows on both bars (the failed-seek rule must not
        # leak into ordinary loads).
        a = make_book("A - First", 3, 45)
        b = make_book("C - Second", 3, 45)
        ScannerWorker(str(db.db_path)).run_scan()
        for path, pos in ((b, 20.0), (a, 60.0)):
            save_position(path, pos)            # A last: the one restored at launch
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None and mw.current_file == a, 10)
        settle(2)
        animations = []
        for name in ("progress_slider", "chapter_progress_slider"):
            slider = getattr(mw, name)
            real_animate = slider.animate_to

            def counting(*args, _n=name, _real=real_animate, **kw):
                animations.append(_n)
                return _real(*args, **kw)

            slider.animate_to = counting
        mw._on_book_play_requested(b)
        out["switched"] = wait_until(lambda: mw.current_file == b
                                     and mw.player.time_pos is not None, 10)
        settle(2)
        out["animations"] = sorted(set(animations))

    elif scenario.startswith("bar_stays_"):
        # Pryme, 2026-12-23: a chapter-bar click after a rename went back, then returned:
        # the tick redrew the old position during the open check and the small scan. Both
        # are delayed by 0.5 s here so that window is wide, the real bar is clicked with
        # QTest, and the bar is sampled every 20 ms until the seek has landed.
        # bar_stays_chapter_playing / _chapter_paused / _progress_playing.
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        import fabulor.app as app_mod
        bar_name = "progress_slider" if "_progress_" in scenario else "chapter_progress_slider"
        playing = scenario.endswith("_playing")
        # Multi-file, so the chapter bar is active (one chapter per file). Part 1 is 45 min,
        # over the player's 40 MB threshold, so a long click inside it is a stop-and-load
        # that reopens the file: the failure a rename causes.
        book = os.path.join(lib, "A - Parts")
        os.makedirs(book)
        write_mp3(os.path.join(book, "01.mp3"), 2700)
        write_mp3(os.path.join(book, "02.mp3"), 60)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 20.0)
        real_check = app_mod.run_check_async

        def slow_check(db_, path, token, cb, files=True):
            real_check(db_, path, token,
                       lambda t, r: QTimer.singleShot(500, lambda: cb(t, r)), files)

        app_mod.run_check_async = slow_check
        real_small = ScannerWorker.run_small_scan

        def slow_small(self):
            time.sleep(0.5)
            return real_small(self)

        ScannerWorker.run_small_scan = slow_small
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None and mw._chapter_ui_active, 10)
        settle(1.5)
        if playing:
            mw.toggle_play_pause()
            out["played"] = wait_playing(mw)
            settle(1)
        out["chapter_ui"] = mw._chapter_ui_active
        os.rename(book, book + " (Unabridged)")
        bar = getattr(mw, bar_name)
        x = int(bar.width() * (0.9 if bar_name == "chapter_progress_slider" else 0.5))
        QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(x, bar.height() // 2))
        clicked = bar.value()
        samples = []

        def done():
            samples.append(bar.value())
            return (mw._open_guard is None and mw._reload_pending is None
                    and mw._open_intent is None and mw._finish_seek is None
                    and mw._pending_failed_check is None
                    and not mw.player.mp3_seek_reload_pending and not mw.player.is_seeking)

        out["recovered"] = wait_until(done, 20)
        end = time.monotonic() + 2
        while time.monotonic() < end:
            settle(0.02)
            samples.append(bar.value())
        out["clicked"] = clicked
        out["min"], out["max"] = min(samples), max(samples)
        out["samples"] = len(samples)
        out["paused"] = bool(mw.player.pause)

    elif scenario == "play_during_check":
        book = make_book("A - Single", 1, 240)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 20.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1)
        renamed = book + " (Unabridged)"
        os.rename(book, renamed)
        pressed = []

        def press_once(_reason):
            if not pressed:                 # right after _on_load_failed queued its check
                pressed.append(mw._pending_failed_check is not None)
                mw.toggle_play_pause()

        mw.player.load_failed.connect(press_once)
        mw.player.seek_async(mw.player.time_pos + 120)
        out["recovered"] = wait_until(
            lambda: mw.current_file == renamed and mw._open_guard is None
            and mw._reload_pending is None and mw._open_intent is None, 30)
        settle(1.5)
        out["pressed_during_check"] = pressed
        out["paused"] = bool(mw.player.pause)
        out["segment_running"] = mw.session_recorder._session_segment_start is not None
        out["stored"] = stored(book_id)

    elif scenario == "restart_stale_rows":
        book = make_book("A - Two Parts", 2, 40)
        ScannerWorker(str(db.db_path)).run_scan()
        os.remove(os.path.join(book, "02.mp3"))
        book_id = save_position(book, 10.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.play_pause_button.setText("Restart")
        mw.toggle_play_pause()
        settle(3)
        out["loaded"] = mw.current_file == book
        out["missing"] = db.is_book_missing(book)
        out["playing"] = not mw.player.pause

    elif scenario == "multifile_boundary":
        # Two 45 s parts: a book must be longer than 60 s to relink (identity spec 3.2).
        # Deterministic, not timing-dependent (Pryme, 2026-12-22: 2 failures in 14 runs, and
        # a jump to 90 passed): when the failure arrives, a 200 ms tick runs first, inside
        # the gap before part 2 has loaded, and the player's own end-of-file pause is on.
        from fabulor.app import MainWindow
        seen = {}
        real_failed = MainWindow._on_load_failed

        def failed_with_tick_in_the_gap(self, reason):
            if "trusted" not in seen:
                seen["trusted"] = self._position_trusted()
                # mpv's last position sample of part 1 arriving after the player moved to
                # part 2: the logical position resyncs to offset + 45 = ~90. That is what a
                # tick in the gap read and saved (Pryme's trace); fed here so it happens on
                # every run instead of when the timing allows.
                self.player._on_time_pos_change("time-pos", 44.9)
                seen["player_pos_in_gap"] = self.player.time_pos
                self._update_ui_sync()                    # the tick that used to save ~90
                self.player.pause = True                  # the end-of-file pause still on
            real_failed(self, reason)
            if self._open_guard is not None and "guard_pos" not in seen:
                seen["guard_pos"] = self._open_guard["pos"]

        MainWindow._on_load_failed = failed_with_tick_in_the_gap
        book = make_book("A - Parts", 2, 45)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 41.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()          # resumes with the folder still in place: no scan
        out["played"] = wait_playing(mw)
        renamed = book + " (Unabridged)"
        os.rename(book, renamed)        # part 2 opens at ~45 s, from the old path: fails
        out["recovered"] = wait_until(
            lambda: mw.current_file == renamed and mw._open_guard is None
            and mw._reload_pending is None and mw._open_intent is None
            and mw.player.time_pos and mw.player.time_pos > 45.5, 40)
        settle(1.5)
        out.update(seen)
        out["paused"] = bool(mw.player.pause)
        out["segment_running"] = mw.session_recorder._session_segment_start is not None
        out["time_pos"] = mw.player.time_pos
        out["missing"] = db.is_book_missing(renamed)
        out["stored"] = stored(book_id)

    elif scenario == "quit_during_banner":
        book = make_book("A - Single", 1, 240)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 20.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(3)
        out["saved_before"] = mw._last_saved_pos
        # Out of every scan location, so the small scan won't find it; a new, empty,
        # recent folder keeps the small scan settling (up to its 30 s limit), so the
        # banner stays up. Quit as soon as the retry is waiting.
        shutil.move(book, os.path.join(root, "elsewhere"))
        os.makedirs(os.path.join(lib, "C - Arriving"))
        config.set_last_position(book_id, 999.0)           # a slider's seek target
        mw.player.seek_async(mw.player.time_pos + 120)
        out["waiting"] = wait_until(lambda: mw._open_intent is not None, 15)
        out["guard_pos"] = mw._open_guard["pos"] if mw._open_guard else None
        mw.close()
        out["stored"] = stored(book_id)

    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
