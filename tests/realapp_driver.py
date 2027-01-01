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


COVER_COLOURS = {"red": (200, 30, 40), "blue": (30, 60, 200), "green": (30, 170, 60),
                 "yellow": (220, 200, 30)}


def cover_jpeg(colour):
    """A 300x450 cover-sized JPEG: a two-tone picture with a frame, mostly ``colour``."""
    import io
    from PIL import Image, ImageDraw
    rgb = COVER_COLOURS[colour]
    img = Image.new("RGB", (300, 450), rgb)
    d = ImageDraw.Draw(img)
    d.rectangle((10, 10, 289, 439), outline=(250, 250, 250), width=6)
    d.rectangle((40, 300, 260, 380), fill=tuple(c // 2 for c in rgb))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def set_tags(path, title=None, cover=None):
    """Change an MP3's title and/or embedded cover, keeping its other tags."""
    from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TIT2
    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    if title is not None:
        tags.setall("TIT2", [TIT2(encoding=3, text=title)])
    if cover is not None:
        tags.setall("APIC", [APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover",
                                  data=cover_jpeg(cover))])
    tags.save(path)


def colour_of(pixmap_or_image):
    """The named cover colour closest to the picture's centre, or None (no picture or a
    placeholder: nothing close)."""
    if pixmap_or_image is None or pixmap_or_image.isNull():
        return None
    img = pixmap_or_image.toImage() if hasattr(pixmap_or_image, "toImage") else pixmap_or_image
    c = img.pixelColor(img.width() // 2, img.height() // 3)
    best, dist = None, 1e9
    for name, rgb in COVER_COLOURS.items():
        dd = sum((a - b) ** 2 for a, b in zip((c.red(), c.green(), c.blue()), rgb))
        if dd < dist:
            best, dist = name, dd
    return best if dist < 3 * 40 ** 2 else None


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
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has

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

    def start(wait_launch_scan=True):
        """The real MainWindow. By default, wait until its launch small scan (folder-watch
        spec 5.2) has finished, so a scenario's own renames happen after it and aren't found
        by it. The step 4 scenarios pass False to watch the launch scan itself."""
        from fabulor.app import MainWindow
        mw = MainWindow()
        mw.launch_scans = []
        mw.scanner.small_scan_finished.connect(lambda *a: mw.launch_scans.append(a))
        # MainWindow shows itself, after the launch scan when a moved book is armed.
        if wait_launch_scan:
            wait_until(lambda: mw.launch_scans and not mw._launch_scan_active, 15)
        return mw

    def wait_playing(mw, seconds=10):
        return wait_until(lambda: mw.player.time_pos and not mw.player.pause, seconds)

    if scenario in ("restore_crossed", "restore_owed"):
        # Pryme, 2026-12-31: a healthy multi-file book opened at 0:00, and 0 was saved over its
        # place. crossed: both threads look at the other's mark before either leaves its own.
        # owed: the restore is stashed and nobody comes for it; the saved place must survive.
        import threading
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from fabulor.player import Player
        book = make_book("A - Book", 3, 100)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 250.0)
        if scenario == "restore_owed":
            def stash(self, pos):
                end = time.monotonic() + 5      # no event loop: its tick would save first
                while not self._vt_file_loaded_awaiting_restore and time.monotonic() < end:
                    time.sleep(0.01)
                self._vt_restore_pending = pos
            Player.defer_vt_restore = stash
        else:
            main_looked, mpv_looked = threading.Event(), threading.Event()

            def pending(self):
                value = self.__dict__.get("_pending")
                if (sys._getframe(1).f_code.co_name == "_on_file_loaded"
                        and not mpv_looked.is_set()):
                    mpv_looked.set()
                    main_looked.wait(1)
                return value

            def awaiting(self):
                value = self.__dict__.get("_awaiting", False)
                if (sys._getframe(1).f_code.co_name == "defer_vt_restore"
                        and not main_looked.is_set()):
                    main_looked.set()
                    mpv_looked.wait(1)
                return value

            Player._vt_restore_pending = property(
                pending, lambda self, v: self.__dict__.__setitem__("_pending", v))
            Player._vt_file_loaded_awaiting_restore = property(
                awaiting, lambda self, v: self.__dict__.__setitem__("_awaiting", v))
        mw = start()
        settle(3)
        mw._save_current_progress()
        out["pos"], out["stored"] = mw.player.time_pos, stored(book)
        bar = mw.progress_slider
        QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(bar.width() // 2, 5))
        settle(1)
        mw._save_current_progress()
        out["clicked"] = stored(book)

    elif scenario.startswith("right_click_"):
        # A right click on the bar over 60 s away, in files over 40 MB: the seek loads the file
        # again, and the click unpauses. Each step forces one order of the two, by making the
        # later one wait for the other. Ordinary clicks in between keep the play state.
        # Notches off: with them a right click goes to a chapter, here the start of a file.
        import threading
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        from fabulor.player import Player
        parts = 3 if scenario.endswith("_multi") else 1
        book = make_book("A - Book", parts, 2750)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 100.0)
        config.set_chapter_notches_enabled(False)
        order, events = [None], []
        unpaused, loaded = threading.Event(), threading.Event()
        real_loaded, real_pause, real_load = (
            Player._on_file_loaded, Player.pause, Player._mp3_stop_and_load)

        def file_loaded(self, event):
            if order[0] == "unpause first":
                unpaused.wait(3)
            real_loaded(self, event)
            events.append("loaded")
            loaded.set()

        def set_pause(self, value):
            if order[0] == "reload first" and not value:
                loaded.wait(3)
            real_pause.fset(self, value)
            if not value:
                events.append("unpaused")
                unpaused.set()

        Player._on_file_loaded = file_loaded
        Player.pause = property(real_pause.fget, set_pause)
        Player._mp3_stop_and_load = lambda self, *a, **k: (
            events.append("reload"), real_load(self, *a, **k))[1]
        mw = start()
        settle(2)
        p, bar = mw.player, mw.progress_slider
        log = out["log"] = []

        def click(name, percent, button, forced=None):
            events.clear()
            unpaused.clear()
            loaded.clear()
            order[0] = forced
            at = QPoint(round(bar.width() * percent / 100), bar.height() // 2)
            QTest.mouseClick(bar, button, Qt.NoModifier, at)
            settle(1.5)
            order[0] = None
            pos, seen = p.time_pos, events[:]
            settle(0.6)
            log.append({"what": name, "order": forced, "events": seen, "pos": pos,
                        "asked": at.x() / bar.width() * p.duration, "moved": p.time_pos - pos,
                        "paused": bool(p.instance.pause), "shown": bool(p.pause),
                        "wants": mw._wants_playing, "file": p._current_vt_index + 1,
                        "counting": mw.session_recorder._session_segment_start is not None})

        def pause():
            if not p.pause:
                QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
                wait_until(lambda: p.pause, 3)

        L, R = Qt.LeftButton, Qt.RightButton
        spots = (10, 20, 30) if parts == 3 else (30, 60, 90)      # all in the first file
        for forced in ("unpause first", "reload first"):
            click("left, paused", spots[0], L)
            click("right, paused", spots[1], R, forced)
            click("left, playing", spots[2], L)
            click("right, playing", spots[1], R)
            pause()
        if parts == 3:
            for forced in ("unpause first", "reload first"):
                click("right, paused, another file", 50, R, forced)
                click("right, playing, another file", 20, R)
                pause()
                click("left, paused, another file", 80, L)
                click("left, paused, back", 20, L)
        mw.close()

    elif scenario.startswith("held_skips_"):
        # Three files over the 40 MB from which a long seek loads the file again. Skips are held by
        # the arrow keys (25 a second) and the skip buttons, inside a file and over a boundary,
        # with Undo after and while the next file opens, playing or paused.
        from PySide6.QtCore import QEvent, QPoint, Qt
        from PySide6.QtGui import QKeyEvent
        from PySide6.QtTest import QTest
        from fabulor.player import Player
        part_of, playing = scenario.split("_")[2], scenario.endswith("_playing")
        book = make_book("A - Book", 3, 2750)
        ScannerWorker(str(db.db_path)).run_scan()
        starts = [r["cumulative_start_ms"] / 1000 for r in db.get_book_files(book)]
        save_position(book, starts[1] + 60)
        reloads, seeks = [], []
        real_load, real_seek = Player._mp3_stop_and_load, Player.seek_async
        Player._mp3_stop_and_load = lambda self, *a, **k: (
            reloads.append(1), real_load(self, *a, **k))[1]
        Player.seek_async = lambda self, *a, **k: (seeks.append(1), real_seek(self, *a, **k))[1]
        mw = start()
        settle(2)
        p = mw.player
        if playing:
            QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
            wait_playing(mw)
        step = config.get_skip_duration()
        log = out["log"] = []

        def go(pos):
            p.seek_async(pos)
            wait_until(lambda: p.settled, 5)
            settle(0.5)
            wait_until(lambda: time.time() - p._last_undo_click_time > config.get_undo_duration(), 6)
            reloads.clear()
            seeks.clear()
            return p.time_pos

        def note(name, asked, took):
            quiet = wait_until(lambda: p.settled, 5)
            shown = p.time_pos
            settle(1)
            raw = p.instance.time_pos + starts[[os.path.basename(f["file_path"]) for f in
                                                p._virtual_timeline].index(
                                                os.path.basename(p.instance.path))]
            log.append({"what": name, "asked": asked, "shown": shown, "took": took, "settled": quiet,
                        "mpv": raw, "now": p.time_pos, "file": p._current_vt_index + 1,
                        "paused": bool(p.instance.pause), "reloads": len(reloads),
                        "skips": len(seeks), "chapter": mw.current_chapter_label.text(),
                        "bar": mw.progress_slider.value() / 1000 * p.duration})

        def held(key, n, stop=lambda: False):
            t0 = time.monotonic()
            for i in range(n):
                app.sendEvent(mw, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", i > 0))
                settle(0.04)
                if stop():
                    break
            app.sendEvent(mw, QKeyEvent(QEvent.KeyRelease, key, Qt.NoModifier))
            return (i + 1) * step * (1 if key == Qt.Key_Right else -1), time.monotonic() - t0

        def undo(name, to, took):
            offered = mw.undo_overlay.isVisible()
            seeks.clear()
            mw._perform_undo()
            note(name, to, 0)
            log[-1]["offered"] = offered

        if part_of == "inside":
            for part in (0, 1, 2):
                for key in (Qt.Key_Left, Qt.Key_Right):
                    at = go(starts[part] + 1200)
                    moved, took = held(key, 40)
                    note(f"inside {part + 1}", at + moved, took)
            at = go(starts[1] + 30)
            t0 = time.monotonic()
            QTest.mousePress(mw.rewind_button, Qt.LeftButton)
            settle(2)
            QTest.mouseRelease(mw.rewind_button, Qt.LeftButton)
            note("button", at - len(seeks) * step, time.monotonic() - t0)
            go(starts[2] + 1200)
            bar = mw.progress_slider
            QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier,
                             QPoint(round(bar.width() * .9), 5))
            note("jump", p.time_pos, 0)
        else:
            for key, at in ((Qt.Key_Left, starts[1] + 60), (Qt.Key_Right, starts[1] - 60),
                            (Qt.Key_Left, starts[2] + 60)):
                at = go(at)
                moved, took = held(key, 40)
                note("across", at + moved, took)
                undo("undo after", at, 0)
                at = go(at)
                index = p._current_vt_index
                held(key, 40, lambda: p._current_vt_index != index)
                undo("undo while opening", at, 0)
        mw.close()

    elif scenario.startswith("end_press_"):
        # end_press_<vt|single>: a bar held at a finished book's end. The tick kept writing 100%
        # to it under the mouse (Pryme, 2026-12-31: "blinks").
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        vt = scenario.endswith("_vt")
        book = make_book("A - Book", 3 if vt else 1, 100 if vt else 300)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, db.get_book(book).duration - 0.5)
        for name in ("progress_slider", "chapter_progress_slider")[:2 if vt else 1]:
            if name == "progress_slider":
                mw = start()
            else:
                mw.player.seek_async(200.0)
                settle(0.6)
                mw.player._eof = True               # finished again, for the second bar
            settle(1.5)
            bar, seen = getattr(mw, name), []
            r = out[name] = {"finished": bool(mw.player.eof_reached), "at_end": bar.value()}
            bar.valueChanged.connect(seen.append)
            at = QPoint(int(bar.width() * 0.4), 5)
            QTest.mousePress(bar, Qt.LeftButton, Qt.NoModifier, at)
            settle(1.1)                             # five ticks
            r["held"], r["label"] = seen[:], mw.progress_percentage_label.text()
            QTest.mouseRelease(bar, Qt.LeftButton, Qt.NoModifier, at)
            settle(1)
            r["after"], r["finished_after"] = bar.value(), bool(mw.player.eof_reached)

    elif scenario.startswith("launch_fail_"):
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

    elif scenario == "sound_banner":
        # No sound output, and its return simulated: this never opens a real one.
        from fabulor import audio_recovery as ar
        from fabulor.player import Player
        audio_output.check_output = lambda: audio_output.NO_OUTPUT
        back = []
        Player.open_sound = lambda self: back.append(1)
        Player.sound_open = property(lambda self: bool(back))
        book = make_book("A - Book", 2, 100)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 30.0)
        mw = start()
        wait_until(lambda: mw._load_pos_known and mw.player.settled, 10)
        settle(2)
        slides = []
        for way in ("in", "out"):
            real = getattr(mw, f"_slide_banner_{way}")
            setattr(mw, f"_slide_banner_{way}",
                    lambda way=way, real=real: (slides.append(way), real()))
        text = lambda: mw.status_label.text() if mw.status_banner.isVisible() else None
        out["quiet"] = text()
        mw.toggle_play_pause()
        out["shown"] = wait_until(lambda: text() == ar.TEXT_WAITING, 10)
        for _ in range(3):                                 # Pause, Play, Pause
            settle(0.6)
            mw.toggle_play_pause()
        settle(1)
        mw._on_book_play_requested(other)
        out["picked"] = wait_until(lambda: mw.current_file == other and mw._load_pos_known, 10)
        settle(2)
        if mw._wants_playing:
            mw.toggle_play_pause()
        settle(0.6)
        mw._update_status_banner_ui(text="Library updated: 2 books.", auto_hide=True,
                                    auto_hide_ms=100)
        settle(0.6)
        out["stayed"], out["slides"] = text(), list(slides)
        mw._update_status_banner_ui(text="Scan cancelled.", show_banner=True, auto_hide=True,
                                    auto_hide_ms=500)
        out["other_message"] = text()
        out["returned"] = wait_until(lambda: text() == ar.TEXT_WAITING, 5)
        settle(1)
        out["still"] = text()
        audio_output.check_output = lambda: audio_output.READY
        out["gone"] = wait_until(lambda: text() is None, 15)
        out["paused"], out["silent"] = bool(mw.player.pause), mw.player.silent

    elif scenario == "sound_gave_up":
        # Each way of giving up: the banner, the button, and what a click on Play does.
        # Nothing here opens a real output.
        from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
        from fabulor import audio_recovery as ar
        from fabulor.player import Player
        fonts = os.path.join(ROOT, "src", "fabulor", "assets", "fonts")
        fid = QFontDatabase.addApplicationFont(os.path.join(fonts,
                                                            "OpenSans-CondensedRegular.ttf"))
        app.setFont(QFont(next(f for f in QFontDatabase.applicationFontFamilies(fid)
                               if "Condensed" in f), 11))            # as main.py sets it
        ar.AudioRecovery.SWITCH_S = ar.AudioRecovery.VERIFY_S = 1.5
        opened, works, stands = [], [], []
        Player.open_sound = lambda self: opened.append(1)
        Player.reload_output = lambda self: None
        Player.sound_open = property(lambda self: bool(works))
        real_raw = Player.raw_position
        Player.raw_position = property(lambda self: stands[0] if stands else real_raw.fget(self))
        book = make_book("A - Book", 1, 400)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 30.0)
        mw = start()
        wait_until(lambda: mw._load_pos_known and mw.player.settled, 10)
        settle(1)
        rec, button = mw.audio_recovery, mw.play_pause_button
        text = lambda: mw.status_label.text() if mw.status_banner.isVisible() else None

        def icon():
            key = button.icon().cacheKey()
            return next((n for n in ("play", "pause", "restart")
                         if getattr(mw, f"_icon_{n}").cacheKey() == key), None)

        def freeze():
            stands.append(mw.player.raw_position)

        def drop():
            mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, mw._current_book_id())

        def drop_in_a_reload():
            # A failed open's reload, its file not open yet, when the output fails too.
            mw._reload_pending = {"book_id": mw._current_book_id(), "playing": True,
                                  "seek_target": None}
            drop()
            wait_until(lambda: rec.state == ar.GAVE_UP, 5)
            settle(0.5)
            if mw._reload_pending is not None:
                mw._reload_succeeded()
        ways = {"no pactl, frozen": (audio_output.UNKNOWN, freeze),
                "no pactl, dropped": (audio_output.UNKNOWN, drop),
                "no pactl, dropped in a reload": (audio_output.UNKNOWN, drop_in_a_reload),
                "three tries, frozen": (audio_output.READY, freeze),
                "three tries, dropped": (audio_output.READY, drop)}
        out["ways"] = {}
        for name, (answer, lose) in ways.items():
            works.append(1)
            audio_output.check_output = lambda: audio_output.READY
            if not mw._wants_playing:
                button.click()
            ok = wait_until(lambda: not mw.player.pause and not mw.player.silent
                            and rec.state == ar.IDLE and text() is None, 15)
            settle(0.5)
            works.clear()
            audio_output.check_output = lambda answer=answer: answer
            lose()
            w = out["ways"][name] = {"played": ok}
            w["gave_up"] = wait_until(lambda: text() == ar.TEXT_NO_SOUND, 20)
            settle(0.5)
            w["button"], w["state"] = icon(), rec.state
            if "fits" not in out:
                label = mw.status_label
                fm = QFontMetrics(label.font())
                out["fits"] = {"font": [label.font().family(), label.font().pixelSize()],
                               "text_w": fm.horizontalAdvance(ar.TEXT_NO_SOUND),
                               "label_w": label.width(), "banner_w": mw.status_banner.width(),
                               "label_x": label.x(), "one_row": label.height() < 2 * fm.height()}
            tried = len(opened)
            button.click()
            w["retried"] = wait_until(lambda: len(opened) > tried, 5)
            settle(0.6)
            w["while_retrying"] = [icon(), text()]
            stands.clear()
            w["fails_again"] = wait_until(
                lambda: rec.state == ar.GAVE_UP and text() == ar.TEXT_NO_SOUND, 15)
            settle(0.3)
            w["button_again"] = icon()

    elif scenario == "sound_banner_scans":
        # Full scans cancelled in the Settings panel during a wait; the sound comes back, then
        # goes again while playing. Nothing here opens a real output.
        from fabulor import audio_recovery as ar
        from fabulor.player import Player
        audio_output.check_output = lambda: audio_output.NO_OUTPUT
        back, stands = [], []
        Player.open_sound = lambda self: back.append(1)
        Player.sound_open = property(lambda self: bool(back))
        real_raw = Player.raw_position
        Player.raw_position = property(lambda self: stands[0] if stands else real_raw.fget(self))
        book = make_book("A - Book", 1, 400)
        for i in range(60):
            write_mp3(os.path.join(make_book(f"C - Filler {i:03}", 0, 0), "01.mp3"), 5)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 30.0)
        mw = start()
        wait_until(lambda: mw._load_pos_known and mw.player.settled, 10)
        settle(1)
        text = lambda: mw.status_label.text() if mw.status_banner.isVisible() else None
        mw.toggle_play_pause()
        out["first"] = wait_until(lambda: text() == ar.TEXT_WAITING, 10)
        mw.panel_manager._open_settings_flow()
        settle(1.5)
        ctl = mw.library_controller
        out["cancelled"] = 0
        for _ in range(3):
            ctl.start_full_scan()
            wait_until(lambda: mw.scanner.is_full_scan_running(), 5)
            settle(0.05)
            ctl._on_cancel_scan_clicked()
            out["cancelled"] += text() == "Scan cancelled."
            wait_until(lambda: not mw.scanner.is_full_scan_running(), 10)
            settle(0.6)
        out["cover_waits"] = mw._pending_cover_pixmap is not None
        out["returned"] = wait_until(lambda: text() == ar.TEXT_WAITING, 8)
        mw.panel_manager.hide_all_panels()
        settle(1)
        audio_output.check_output = lambda: audio_output.READY
        out["back"] = wait_until(lambda: not mw.player.pause and not mw.player.silent
                                 and mw.audio_recovery.state == ar.IDLE, 15)
        out["gone"] = wait_until(lambda: text() is None, 5)
        settle(1)
        back.clear()
        audio_output.check_output = lambda: audio_output.NO_OUTPUT
        stands.append(mw.player.raw_position)
        out["again"] = wait_until(lambda: text() == ar.TEXT_WAITING, 10)
        out["paused"] = bool(mw.player.pause)

    elif scenario == "scan_cancel_banner":
        # Where the banner stands from each "Scan cancelled." on, with real scans made slow.
        from PySide6.QtCore import QEvent, QObject
        for i in range(30):
            write_mp3(os.path.join(make_book(f"C - Filler {i:02}", 0, 0), "01.mp3"), 5)
        ScannerWorker(str(db.db_path)).run_scan()
        mw = start()
        mw.change_check._launch_done = True
        settle(1)
        real_read, real_small = ScannerWorker._extract_metadata, ScannerWorker._run_small_scan
        ScannerWorker._extract_metadata = lambda *a, **k: (time.sleep(0.1), real_read(*a, **k))[1]
        ScannerWorker._run_small_scan = lambda self: (time.sleep(1.2), real_small(self))[1]
        ctl, places = mw.library_controller, []

        class Places(QObject):
            def eventFilter(self, obj, event):
                if event.type() in (QEvent.Type.Move, QEvent.Type.Hide, QEvent.Type.Show):
                    places.append(event.type().name if event.type() != QEvent.Type.Move
                                  else mw.height() - obj.y())
                return False
        watch = Places()
        mw.status_banner.installEventFilter(watch)

        def hidden():
            mw._dismiss_status_banner()
            wait_until(lambda: not mw.status_banner.isVisible(), 3)

        def sliding_out():
            mw._dismiss_status_banner()
            settle(0.08)
        # name: (what starts the scan, how long the banner gets, just before, what cancels)
        cancel = ctl._on_cancel_scan_clicked
        ways = {"full": (ctl.start_full_scan, 0.4, None, cancel),
                "rescan": (ctl.start_rescan, 0.4, None, cancel),
                "rescan stopped by something else": (
                    ctl.start_rescan, 0.4, None, lambda: ctl._end_rescan("cancelled")),
                "sliding in": (ctl.start_full_scan, 0.07, None, cancel),
                "hidden": (ctl.start_full_scan, 0.4, hidden, cancel),
                "sliding out": (ctl.start_full_scan, 0.4, sliding_out, cancel)}
        out["ways"] = {}
        for name, (begin, wait_s, before, stop) in ways.items():
            begin()
            settle(wait_s)
            before and before()
            was, running = mw.status_label.text(), mw.scanner.is_running()
            at = mw.height() - mw.status_banner.y()
            places.clear()
            stop()
            said = wait_until(lambda: mw.status_label.text() == "Scan cancelled.", 5)
            settle(0.5)
            out["ways"][name] = {
                "was": was, "running": running, "at": at, "said": said,
                "places": list(places), "text": mw.status_label.text(),
                "up": mw.height() - mw.status_banner.y(), "visible": mw.status_banner.isVisible(),
                "cancel_button": mw.cancel_scan_btn.isVisible(),
                "gone": wait_until(lambda: not mw.status_banner.isVisible(), 5)}
            wait_until(lambda: not mw.scanner.is_running(), 10)

    elif scenario == "bg_suppressed_repeat":
        # How often _set_bg_suppressed really restyles the player.
        from PySide6.QtCore import QEvent, QObject
        from fabulor.themes import THEMES, get_player_stylesheet
        book = make_book("A - Book", 1, 100)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 20.0)
        mw = start()
        wait_until(lambda: mw.player.duration, 10)
        settle(1.5)
        box, restyles = mw.content_container, []

        class Restyles(QObject):
            def eventFilter(self, obj, event):
                if event.type() == QEvent.Type.StyleChange:
                    restyles.append(1)
                return False
        watch = Restyles()
        box.installEventFilter(watch)
        ctl = mw.library_controller
        read = []
        mw.scanner.progress.connect(lambda n, total: read.append(n))
        ctl.start_full_scan()
        wait_until(lambda: read and not mw.scanner.is_running(), 15)
        settle(0.3)
        out["scan"] = [len(read), len(restyles)]
        theme = next(name for name, t in THEMES.items() if t.get("bg_image"))
        mw.theme_manager.get_active_theme = lambda: theme
        want = {s: get_player_stylesheet(theme, suppress_bg_image=s) for s in (True, False)}
        out["differ"] = want[True] != want[False]
        out["calls"] = []
        for suppressed in (False, False, True, True, False, "changed elsewhere"):
            if suppressed == "changed elsewhere":        # as a theme change does
                box.setStyleSheet("")
                suppressed = False
            restyles.clear()
            mw._set_bg_suppressed(suppressed)
            out["calls"].append([len(restyles), box.styleSheet() == want[suppressed],
                                 mw._bg_suppressed is suppressed,
                                 mw.visual_area.autoFillBackground()])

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

    elif scenario.startswith("non_utf8_"):
        # A single-file book whose audio name is Latin-1. "mp3": play, short and long seek
        # (the long one reloads the file), close, reopen, resume. "cue": chapters from a .cue
        # that names the file in Latin-1.
        kind = scenario[len("non_utf8_"):]
        book = os.path.join(lib, "A - Odd Name")
        os.makedirs(book)
        raw = os.fsencode(book) + b"/caf\xe9 \xff."
        write_mp3(raw + (b"m4b" if kind == "cue" else b"mp3"), 400)
        if kind == "cue":
            with open(raw + b"cue", "wb") as fh:
                fh.write(b'FILE "caf\xe9 \xff.m4b" MP3\n')
                for i, at in enumerate(("00:00:00", "02:00:00", "04:00:00")):
                    fh.write(f"  TRACK {i + 1:02} AUDIO\n    TITLE \"Part {i + 1}\"\n"
                             f"    INDEX 01 {at}\n".encode())
            config.set_chapter_list_source("cue")
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = db.get_book_id(book)
        config.set_last_book_id(book_id)
        # A slot that raises only prints: collect those too.
        errors = []
        sys.excepthook = lambda t, v, tb: errors.append(f"{t.__name__}: {ascii(str(v))}")

        def seek(mw, pos):
            mw.player.seek_async(pos)
            return wait_until(lambda: not mw.player.is_seeking and not mw.player.pause
                              and not mw.player.mp3_seek_reload_pending
                              and pos - 1 <= (mw.player.time_pos or 0) <= pos + 5, 15)

        mw = start()
        out["loaded"] = wait_until(lambda: mw.player.duration, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1)
        out["chapters"] = [c["title"] for c in mw.player.chapter_list or []]
        out["short_seek"] = seek(mw, mw.player.time_pos + 20)
        out["long_seek"] = seek(mw, 250.0)
        settle(1)
        mw.toggle_play_pause()
        settle(0.5)
        out["closed_at"] = mw.player.time_pos
        mw.close()
        settle(1)
        out["stored"] = stored(book_id)
        mw = start()
        out["reloaded"] = wait_until(lambda: mw.player.duration
                                     and (mw.player.time_pos or 0) > 1, 10)
        settle(1)
        out["restored_at"] = mw.player.time_pos
        mw.toggle_play_pause()
        settle(2)
        out["resumed_at"] = mw.player.time_pos
        out["paused"] = bool(mw.player.pause)
        out["missing"] = db.is_book_missing(book)
        out["errors"] = errors

    elif scenario.startswith("long_mp3_seek_"):
        # The long MP3 seek reloads the file: as this mpv wants it ("native"), or refused by
        # mpv ("refused": the other version's argument form, which any mpv rejects). Seek
        # while playing and while paused, then restore a saved position (the same reload).
        import mpv
        refused = scenario.endswith("_refused")
        real_command = mpv.MPV.command

        def command(self, name, *args, **kw):
            if name == "loadfile" and str(args[-1]).startswith("start="):
                out["mpv"], out["sent"] = list(self.mpv_version_tuple), len(args)
                if refused:         # drop the index argument, or add it
                    args = (*args[:2], *(() if len(args) == 4 else ("0",)), args[-1])
            return real_command(self, name, *args, **kw)

        mpv.MPV.command = command
        book = make_book("A - Single", 1, 600)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 5.0)
        errors = []
        sys.excepthook = lambda t, v, tb: errors.append(f"{t.__name__}: {ascii(str(v))}")

        def state(mw):
            p = mw.player
            return {"pos": p.time_pos, "raw": p._cached_time_pos, "paused": bool(p.pause),
                    "seeking": p.is_seeking, "target": p._seek_target,
                    "reload_pending": p.mp3_seek_reload_pending, "lock": p.mp3_seek_visual_lock}

        def seek(mw, pos):
            try:
                mw.player.seek_async(pos)
            except Exception as e:
                errors.append(f"seek: {type(e).__name__}: {e}")
            settle(2.5)
            return state(mw)

        mw = start()
        out["loaded"] = wait_until(lambda: mw.player.duration, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1)
        out["playing"] = seek(mw, 200.0)
        out["playing_later"] = (settle(1), state(mw))[1]
        mw.player.pause = True
        settle(0.5)
        out["paused"] = seek(mw, 400.0)
        mw.close()
        settle(1)
        out["stored"] = stored(book_id)
        mw = start()
        settle(3)
        out["restored"] = state(mw)
        out["errors"] = errors

    elif scenario.startswith("sprint_skips_"):
        # Backward-seek compensation: what each skip adds to a sprint started 5 s earlier.
        # sprint_skips_<speed>_<seconds between skips>
        speed, gap = (float(x) for x in scenario.split("_")[2:])
        book = make_book("A - Single", 1, 3600)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(book, 1800.0)
        config.set_skip_duration(5)
        config.set_long_skip_duration(1)
        mw = start()
        wait_until(lambda: (mw.player.time_pos or 0) > 1700 and not mw.player.is_seeking, 10)
        settle(1)
        mw.player.speed = speed
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(2)
        sp = mw.sprint_panel
        sp._set_backward_compensation(True)
        sp._do_arm_sprint(10)
        settle(5)

        def added(action):
            before = sp._sprint_duration_s
            action()
            settle(gap)
            return round(sp._sprint_duration_s - before, 2)

        out["short"] = [added(mw.handle_rewind) for _ in range(10)]
        out["short_forward"] = added(mw.handle_forward)
        out["long"] = [added(lambda: mw.handle_rewind(long_skip=True)) for _ in range(2)]
        before = sp._sprint_duration_s
        mw.player.seek_async(mw.player.time_pos + 1200)
        settle(1)
        mw.player.seek_async(mw.player.time_pos - 1200)
        settle(1)
        out["forward_and_back"] = round(sp._sprint_duration_s - before, 2)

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
        # Delayed inside the scan's own body, which runs on the scanner thread. (Replacing
        # run_small_scan on the class made the scan, and the sleep, run on the main thread.)
        real_list = ScannerWorker._list_locations

        def slow_list(self, *a, **kw):
            time.sleep(0.5)
            return real_list(self, *a, **kw)

        ScannerWorker._list_locations = slow_list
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

    elif scenario.startswith("measure_"):
        # Folder-watch spec 5.2 measurements. measure_noscan / measure_scan / measure_restore.
        from fabulor.app import MainWindow
        mode = scenario[len("measure_"):]
        main_ms = {}
        stamps = []
        t0 = time.monotonic()
        if mode in ("noscan", "pick"):
            MainWindow._arm_launch_scan = lambda self: None
        from fabulor.library.scanner import LibraryScanner
        real_ss = LibraryScanner.start_small

        def timed_ss(self, *a, **kw):
            t = time.perf_counter()
            stamps.append(("start_small", round(time.monotonic() - t0, 3)))
            try:
                return real_ss(self, *a, **kw)
            finally:
                main_ms["start_small"] = (time.perf_counter() - t) * 1000

        LibraryScanner.start_small = timed_ss
        for name in ("_refresh_when_settled", "_maybe_start_launch_scan", "_on_books_relinked", "_on_small_scan_result",
                     "_on_launch_scan_finished", "_try_launch_restore",
                     "_on_relinked_covers_changed"):
            real_m = getattr(MainWindow, name)

            def timed(self, *a, _n=name, _r=real_m, **kw):
                t = time.perf_counter()
                stamps.append((_n, round(time.monotonic() - t0, 3)))
                try:
                    return _r(self, *a, **kw)
                finally:
                    main_ms[_n] = main_ms.get(_n, 0.0) + (time.perf_counter() - t) * 1000

            setattr(MainWindow, name, timed)
        a = make_book("A - Moved", 3, 45)
        ScannerWorker(str(db.db_path)).run_scan()
        save_position(a, 100.0)
        if mode == "restore":
            os.rename(a, a + " (Unabridged)")
        if mode == "pick":                 # the same load, by hand, with nothing loaded at launch
            config.set_last_book_id(-1)
        ticks = []
        timer = QTimer()
        timer.timeout.connect(lambda: ticks.append(time.monotonic()))
        timer.start(10)
        t0 = time.monotonic()
        mw = start(wait_launch_scan=False)
        if mode == "pick":
            QTimer.singleShot(max(0, int((t0 + 2.7 - time.monotonic()) * 1000)),
                              lambda: mw._on_book_play_requested(a))
        settle(6)
        gaps = [(b - a_) * 1000 for a_, b in zip(ticks, ticks[1:])]
        out["worst_gap_ms"] = round(max(gaps), 1) if gaps else None
        out["worst_at_s"] = round(ticks[gaps.index(max(gaps))] - t0, 2) if gaps else None
        out["gaps_over_33ms"] = sum(1 for g in gaps if g > 33)
        out["big_gaps"] = [(round(ticks[i] - t0, 2), round(g)) for i, g in enumerate(gaps) if g > 33]
        out["stamps"] = stamps
        out["main_ms"] = {k: round(v, 1) for k, v in main_ms.items()}
        out["restored"] = mw.current_file.endswith("(Unabridged)")
        out["loaded"] = bool(mw.current_file)

    elif scenario.startswith("launch_"):
        # Folder-watch spec 5.2: the small scan at launch.
        import threading
        from fabulor.app import MainWindow
        kind = scenario[len("launch_"):]
        main_thread = threading.current_thread()
        scanner_writes = []
        for name in ("apply_scan_writes", "mark_books_missing", "set_location_identity",
                     "upsert_book", "upsert_books_batch", "upsert_book_files", "upsert_cover",
                     "set_book_missing", "update_progress"):
            real_m = getattr(LibraryDB, name)

            def counted(self, *a, _n=name, _r=real_m, **kw):
                if threading.current_thread() is not main_thread:
                    scanner_writes.append(_n)
                return _r(self, *a, **kw)

            setattr(LibraryDB, name, counted)
        if kind in ("rescan_during", "quit_during", "panel_library", "panel_settings",
                    "pick_during", "slow"):
            # Widens the window the user acts in, on the scanner thread (see bar_stays).
            # Longer than the 1.5 s the window waits for the scan (_LAUNCH_REVEAL_WAIT_MS),
            # so the window shows the carousel first and the user acts on a shown window.
            real_list = ScannerWorker._list_locations

            def slow_list(self, *a, **kw):
                time.sleep(3.0)
                return real_list(self, *a, **kw)

            ScannerWorker._list_locations = slow_list
        if kind == "other_settling":
            ScannerWorker.SETTLE_INTERVAL_S, ScannerWorker.SETTLE_LIMIT_S = 0.3, 6.0

        a = make_book("A - Moved", 3, 45)               # multi-file, saved in part 3
        c = make_book("C - Kept", 1, 90)
        ScannerWorker(str(db.db_path)).run_scan()
        last = c if kind == "location_missing" else a
        book_id = save_position(last, 100.0 if last == a else 30.0)
        out["before_close"] = stored(book_id)
        if kind == "location_missing":
            raw = os.path.join(root, "raw")
            os.makedirs(raw)
            db.add_scan_location(raw)
            d = os.path.join(raw, "D - Elsewhere")
            os.makedirs(d)
            write_mp3(os.path.join(d, "01.mp3"), 70)
            ScannerWorker(str(db.db_path)).run_scan()
            raw_book = d
            shutil.rmtree(raw)                           # that location isn't there at launch
        moved = a + " (Unabridged)"
        if kind != "location_missing" and kind != "nothing_changed":
            os.rename(a, moved)                          # moved while the app was closed
        if kind == "other_settling":
            grow = os.path.join(lib, "E - Being Copied")
            os.makedirs(grow)
            part = os.path.join(grow, "01.mp3")
            write_mp3(part, 5)
            done = threading.Event()

            def writer():
                while not done.is_set():
                    with open(part, "ab") as fh:
                        fh.write(FRAME * 40)
                    time.sleep(0.05)

            threading.Thread(target=writer, daemon=True).start()

        t0 = time.monotonic()
        shown = {}                       # the first moment the window is visible, and what it shows
        carousel_while_shown = []
        holder = {}

        def watch_window():
            w = holder.get("mw")
            if w is None or not w.isVisible():
                return
            if not shown:
                shown.update(at=round(time.monotonic() - t0, 3), file=w.current_file,
                             carousel=w._carousel is not None)
            # The no-book screen: "Go to library", with the carousel when books have covers
            # (these test books have none, so the carousel itself never builds).
            if w.no_book_section.isVisible() or (w._carousel is not None
                                                 and w._carousel.isVisible()):
                carousel_while_shown.append(round(time.monotonic() - t0, 3))

        window_poll = QTimer()
        window_poll.timeout.connect(watch_window)
        window_poll.start(10)
        mw = start(wait_launch_scan=False)
        holder["mw"] = mw
        out["visible_after_init"] = mw.isVisible()
        out["restore_armed"] = mw._launch_restore == book_id
        out["no_book_at_launch"] = mw.current_file == ""
        out["after_launch"] = stored(book_id)
        refreshes = []
        real_refresh = mw.library_panel.refresh
        mw.library_panel.refresh = lambda *a, **kw: (refreshes.append(time.monotonic() - t0),
                                                     real_refresh(*a, **kw))[1]
        banners = []
        real_banner = mw._update_status_banner_ui

        def banner(*a, **kw):
            if kw.get("show_banner"):
                banners.append(kw.get("text"))
            return real_banner(*a, **kw)

        mw._update_status_banner_ui = banner
        events = {}
        mw.scanner.books_relinked.connect(
            lambda pairs: events.setdefault("relinked", time.monotonic() - t0))
        mw.scanner.small_scan_finished.connect(
            lambda *x: events.setdefault("scan_finished", time.monotonic() - t0))

        if kind in ("panel_library", "panel_settings", "pick_during", "rescan_during",
                    "quit_during"):
            out["shown_before_acting"] = wait_until(lambda: mw.isVisible(), 5)
        if kind in ("panel_library", "panel_settings"):
            settle(0.5)
            if kind == "panel_library":
                mw.panel_manager._open_library_flow()
            else:
                mw.panel_manager._open_settings_flow()
            wait_until(lambda: "relinked" in events, 15)
            settle(1.5)
            out["panel_still_open"] = mw.panel_manager.is_any_full_panel_visible()
            out["loaded_while_open"] = mw.current_file != ""
            mw.panel_manager.hide_all_panels()
        elif kind == "pick_during":
            out["scanning_at_pick"] = wait_until(lambda: mw._launch_scan_active, 10)
            mw._on_book_play_requested(c)
        elif kind == "rescan_during":
            out["scanning_at_rescan"] = wait_until(lambda: mw._launch_scan_active, 10)
            mw.library_controller._on_rescan_clicked()
        elif kind == "quit_during":
            out["scanning_at_quit"] = wait_until(lambda: mw._launch_scan_active, 10)
            mw.close()
            out["after_quit"] = stored(book_id)
            out["last_book_kept"] = Config().get_last_book_id() == book_id
            print("RESULT " + json.dumps(out), flush=True)
            os._exit(0)

        target = moved if kind not in ("location_missing", "nothing_changed") else last
        out["restored"] = wait_until(
            lambda: mw.current_file == target and mw._current_book is not None
            and mw.player.time_pos is not None and not mw.player.is_seeking, 20)
        out["restored_at"] = time.monotonic() - t0
        if kind == "other_settling":
            # With the watcher on, the launch scan doesn't wait for the copy (correction 2):
            # it ends, and the folder being copied is handed over to the watcher.
            wait_until(lambda: "scan_finished" in events, 20)
            settle(0.3)
            out["e_tracked_at_scan_end"] = grow in mw.folder_watcher.core._tracks
            out["e_in_db_at_scan_end"] = db.get_book(grow) is not None
            settle(2)
            out["e_in_db_while_copying"] = db.get_book(grow) is not None
            done.set()
            stopped = time.monotonic()
            out["e_inserted"] = wait_until(lambda: db.get_book(grow) is not None, 40)
            out["e_inserted_after_copy_s"] = round(time.monotonic() - stopped, 1)
        else:
            wait_until(lambda: "scan_finished" in events, 20)
        if kind == "rescan_during":
            wait_until(lambda: not mw.scanner.is_running(), 30)
        settle(1.5)
        out["events"] = events
        window_poll.stop()
        out["shown"] = shown
        out["no_book_screen_while_shown"] = carousel_while_shown[:1]
        out["current_file_is"] = ("moved" if mw.current_file == moved else
                                  "c" if mw.current_file == c else
                                  "a" if mw.current_file == a else mw.current_file or "")
        out["paused"] = bool(mw.player.pause)
        out["time_pos"] = mw.player.time_pos
        out["missing"] = db.is_book_missing(moved) if os.path.exists(moved) else None
        out["after_restore"] = stored(book_id)
        out["scanner_writes"] = sorted(set(scanner_writes))
        out["refreshes_after_scan"] = [t for t in refreshes
                                       if "scan_finished" in events and t >= events.get(
                                           "relinked", events["scan_finished"]) - 0.01]
        out["banners"] = banners
        out["flow_done_before_refresh"] = (
            not out["refreshes_after_scan"]
            or out["refreshes_after_scan"][0] >= out["restored_at"] - 0.05)
        if kind == "location_missing":
            out["raw_flagged"] = db.is_book_missing(raw_book)
        mw.close()
        out["after_quit"] = stored(book_id)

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
        # The failed-open path itself: without the watcher, which would relink the renamed
        # folder before part 2 opens (scenario watch_rename_playing).
        mw.folder_watcher.stop()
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

    elif scenario == "watch_rename_playing":
        # The watcher relinks a playing multi-file book renamed in place, before the player
        # reaches its next file: no failed open, and it carries on past the boundary.
        from fabulor.app import MainWindow
        failures = []
        real_failed = MainWindow._on_load_failed

        def counted_failed(self, reason):
            failures.append(reason)
            real_failed(self, reason)

        MainWindow._on_load_failed = counted_failed
        book = make_book("A - Parts", 2, 45)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 36.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        relinked = []
        mw.scanner.books_relinked.connect(lambda pairs: relinked.append(time.monotonic()))
        renamed = book + " (Unabridged)"
        t_rename = time.monotonic()
        os.rename(book, renamed)
        out["relinked"] = wait_until(lambda: relinked and mw.current_file == renamed, 15)
        out["relinked_after_s"] = round(relinked[0] - t_rename, 2) if relinked else None
        out["pos_at_relink"] = mw.player.time_pos
        out["past_boundary"] = wait_until(
            lambda: mw.player.time_pos and mw.player.time_pos > 46.5, 20)
        out["time_pos"] = mw.player.time_pos
        out["vt_index"] = mw.player._current_vt_index
        out["load_failures"] = failures
        out["paused"] = bool(mw.player.pause)
        out["missing"] = db.is_book_missing(renamed)
        settle(1.5)
        out["stored"] = stored(book_id)

    elif scenario == "watch_flagged_copy":
        # Item 3 (Pryme, 2026-12-23): book flagged, folder recreated, one 30 s file, a 4 s
        # pause, a second file. The library stayed at 30 s and nothing re-checked it.
        a = make_book("A - Copy", 2, 30)
        ScannerWorker(str(db.db_path)).run_scan()
        shutil.move(a, os.path.join(root, "away"))
        db.mark_books_missing([a])
        mw = start()
        results = []
        mw.scanner.small_scan_result.connect(results.append)
        os.makedirs(a)
        write_mp3(os.path.join(a, "01.mp3"), 30)
        settle(4)
        write_mp3(os.path.join(a, "02.mp3"), 30)
        t = time.monotonic()
        out["two_files"] = wait_until(
            lambda: len(db.get_book_files(a)) == 2 and not db.is_book_missing(a), 55)
        out["after_s"] = round(time.monotonic() - t, 1)
        book = db.get_book(a)
        out["duration"] = book.duration if book else None
        out["reported_unsettled"] = any(a in r.get("unsettled", []) for r in results)
        out["reads"] = sum(a in r.get("reread", []) for r in results)

    elif scenario.startswith("watch_leftover_"):
        # Pryme, 2026-12-28, on a FUSE drive: the playing book's folder copied away and its
        # files deleted. The open ones stay as .fuse_hidden files, so the folder never
        # leaves the location's listing; playback flags the book; the files are copied back
        # into the same folder. "restart": flagged like that in an earlier run, an hour ago.
        kind = scenario[len("watch_leftover_"):]
        a = make_book("A - Leftover", 3, 100)
        with open(os.path.join(a, "cover.jpg"), "wb") as fh:
            fh.write(cover_jpeg("red"))
        ScannerWorker(str(db.db_path)).run_scan()
        away = os.path.join(root, "away")
        shutil.copytree(a, away)

        def open_files():
            """This process's open files in the book's folder (deleted ones too)."""
            names = []
            for fd in os.listdir("/proc/self/fd"):
                try:
                    target = os.readlink(f"/proc/self/fd/{fd}")
                except OSError:
                    continue
                if target.startswith(a + os.sep):
                    names.append(os.path.basename(target).replace(" (deleted)", ""))
            return sorted(names)

        def delete_files():
            for f in os.listdir(a):
                os.remove(os.path.join(a, f))
            with open(os.path.join(a, ".fuse_hidden0000001a00000001"), "wb") as fh:
                fh.write(b"\x00" * 64)

        if kind == "restart":
            delete_files()
            db.mark_books_missing([a])
            from fabulor.library import folder_watch, scanner
            real = scanner.last_change                       # ctime can't be set back
            scanner.last_change = folder_watch.last_change = lambda p: real(p) - 3600
            mw = start()
            scanner.last_change = folder_watch.last_change = real
        else:
            save_position(a, 20.0)
            mw = start()
            wait_until(lambda: mw.player.time_pos is not None, 10)
            settle(1)
            mw.toggle_play_pause()
            out["played"] = wait_playing(mw)
            settle(1)
            out["open_playing"] = open_files()
            delete_files()
            mw.player.seek_async(150.0)                      # part 2: gone
            out["flagged"] = wait_until(lambda: db.is_book_missing(a), 60)
            t = time.monotonic()
            out["closed"] = wait_until(lambda: not open_files(), 10)
            out["closed_after_s"] = round(time.monotonic() - t, 2)
        settle(6)                                            # nothing left under way
        out["missing_before_copy"] = db.is_book_missing(a)
        out["open_unloaded"] = open_files()
        out["tracked_before_copy"] = a in mw.folder_watcher.core._tracks
        scans = []
        mw.scanner.small_scan_result.connect(scans.append)
        t = time.monotonic()
        for f in sorted(os.listdir(away)):
            shutil.copyfile(os.path.join(away, f), os.path.join(a, f))
            settle(0.5)
        out["back"] = wait_until(lambda: not db.is_book_missing(a), 40)
        out["back_after_s"] = round(time.monotonic() - t, 1)
        out["scans"] = len(scans)
        out["files"] = len(db.get_book_files(a))
        out["leftover_still_there"] = any(f.startswith(".fuse_hidden") for f in os.listdir(a))
        if kind == "playing" and out["back"]:
            settle(6)
            out["open_after_reread"] = open_files()

    elif scenario in ("watch_lost_drop", "watch_lost_fail"):
        # Item 4: the watcher's insert request is lost (dropped from the queue, as stop()
        # does) or its scan fails; a new book must still go in.
        mw = start()
        lost = []
        if scenario == "watch_lost_drop":
            real_start_small = mw.scanner.start_small

            def dropping(*a, **kw):
                if kw.get("ready") and not lost:
                    lost.append(time.monotonic())
                    return                                  # never queued, never answered
                return real_start_small(*a, **kw)

            mw.scanner.start_small = dropping
        else:
            real_ready = ScannerWorker._ready_now

            def failing(self, *a, **kw):
                if self._ready and not lost:
                    lost.append(time.monotonic())
                    raise RuntimeError("a failed scan (test)")
                return real_ready(self, *a, **kw)

            ScannerWorker._ready_now = failing
        e = make_book("E - New", 1, 40)
        out["inserted"] = wait_until(lambda: db.get_book(e) is not None, 45)
        out["lost"] = bool(lost)
        out["inserted_after_loss_s"] = (round(time.monotonic() - lost[0], 1) if lost else None)
        settle(1)                       # the row is written before the result is delivered
        out["awaiting_left"] = [p for p, t in mw.folder_watcher.core._tracks.items()
                                if t.state == "awaiting"]

    elif scenario == "watch_launch_changed":
        # The change check at launch (Plan_261223 section 1, replacing the one-day rule):
        # every book that gained a file while Fabulor was closed is re-read, however old.
        # Both were written just now, so they count as still being copied and go through
        # the watcher's re-check (two snapshots that agree, then a re-read).
        a = make_book("A - Recent", 2, 30)
        c = make_book("C - Older", 2, 30)
        ScannerWorker(str(db.db_path)).run_scan()
        with db._get_conn() as conn:
            conn.execute("UPDATE books SET date_added = datetime('now', '-2 days') "
                         "WHERE path = ?", (c,))
        write_mp3(os.path.join(a, "03.mp3"), 30)
        write_mp3(os.path.join(c, "03.mp3"), 30)
        mw = start()
        t = time.monotonic()
        out["a_reread"] = wait_until(lambda: len(db.get_book_files(a)) == 3, 30)
        out["a_after_s"] = round(time.monotonic() - t, 1)
        settle(3)
        out["c_files"] = len(db.get_book_files(c))

    elif scenario.startswith("check_"):
        # The change check (review/Plan_261223_change_aware_rescan.md sections 1 and 7).
        import threading
        from fabulor.library import freshness
        freshness.COPYING_RECENT_S = 0.5      # files written by the scenario aren't "copying"
        kind = scenario[len("check_"):]
        if kind == "many_changed":
            # 200 books changed while closed; a failed open in the middle of their re-reads
            # gets its retry after at most the running batch, not after all of them.
            books = [make_book(f"Author {i:03} - Book", 1, 2) for i in range(200)]
            gone = make_book("Zed - Gone", 1, 2)
            ScannerWorker(str(db.db_path)).run_scan()
            for b in books:
                write_mp3(os.path.join(b, "02.mp3"), 2)
            settle(1)
            mw = start()
            batches = []
            real_pump = mw.change_check.rereads.pump

            def pump():
                b = real_pump()
                if b:
                    batches.append((time.monotonic(), len(b)))
                return b
            mw.change_check.rereads.pump = pump
            resolved, left = [], []

            def on_resolved(*_a):
                resolved.append(time.monotonic())
                left.append(len(mw.change_check.rereads))
            mw._open_retry.resolved.connect(on_resolved)
            retry_started = []
            real_start = mw._open_retry.start

            def retry_start(book_id):
                retry_started.append(time.monotonic())
                return real_start(book_id)
            mw._open_retry.start = retry_start
            out["batches_started"] = wait_until(lambda: len(batches) >= 2, 60)
            shutil.rmtree(gone)
            t_open = time.monotonic()
            mw._on_book_selected_from_library(gone)
            wait_until(lambda: resolved, 60)
            out["retry_started"] = bool(retry_started)
            out["resolved"] = bool(resolved)
            out["left_at_resolve"] = left[0] if left else None
            out["batches_before_retry"] = (
                sum(1 for t, _ in batches if t_open < t < resolved[0]) if resolved else None)
            done = wait_until(lambda: all(len(db.get_book_files(b)) == 2 for b in books), 180)
            out["all_reread"] = done
            out["batch_sizes"] = [n for _, n in batches]
            out["rechecked"] = sum(1 for b in books if b in mw.folder_watcher.core._rechecks)
            mw.close()
        elif kind == "quit_during":
            # Quitting while the launch pass is stuck on a dead drive: closeEvent waits at
            # most 1 s for the thread, the book and its position are kept, and nothing the
            # thread finds later reaches the database or Qt.
            books = [make_book(f"Author {i:02} - Book", 1, 2) for i in range(20)]
            ScannerWorker(str(db.db_path)).run_scan()
            book_id = save_position(books[0], 1.0)
            mw = start()
            stuck = threading.Event()
            real_check = mw.change_check.checker._check

            def slow_check(path, *a, **kw):
                if path == books[3]:
                    stuck.set()
                    time.sleep(6)
                    return "changed", False
                return real_check(path, *a, **kw)
            mw.change_check.checker._check = slow_check
            late = []
            real_set = LibraryDB.set_fingerprints
            LibraryDB.set_fingerprints = lambda self, rows: late.append(rows)
            out["stuck"] = wait_until(stuck.is_set, 30)
            real_stop = mw.change_check.stop
            timing = {}

            def timed_stop(timeout=1.0):
                t0 = time.monotonic()
                r = real_stop(timeout)
                timing["s"], timing["ended"] = round(time.monotonic() - t0, 2), r
                return r
            mw.change_check.stop = timed_stop
            t0 = time.monotonic()
            mw.close()
            out["close_s"] = round(time.monotonic() - t0, 2)
            out["stop"] = timing
            n_reread_requests = len(mw.change_check.rereads)
            settle(7)                          # the stuck check returns into nothing
            LibraryDB.set_fingerprints = real_set
            out["late_writes"] = late
            out["reread_after_quit"] = n_reread_requests
            out["after_quit"] = stored(book_id)
            out["last_book_kept"] = Config().get_last_book_id() == book_id
        elif kind == "retag_playing":
            # Plan_261223 section 5: a book retagged while it plays is re-read, its new title
            # reaches the player, and playback runs on with no reload and no gap.
            from mutagen.id3 import ID3, TIT2, TPE1
            from PySide6.QtCore import QTimer as _QTimer
            a = make_book("A - Retag", 1, 90)
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.change_check._launch_done = True        # only the single check below
            out["title_before"] = db.get_book(a).title
            mw.toggle_play_pause()
            out["played"] = wait_playing(mw)
            loads = []
            real_load = mw.player.load_book
            mw.player.load_book = lambda *x, **k: (loads.append(x), real_load(*x, **k))[1]
            changed = []
            mw.scanner.files_changed.connect(changed.append)
            samples = []
            poll = _QTimer()
            poll.timeout.connect(lambda: samples.append(
                (time.monotonic(), mw.player.time_pos, bool(mw.player.pause))))
            poll.start(50)
            settle(1.0)
            tags = ID3()
            tags.add(TIT2(encoding=3, text="New Title"))
            tags.add(TPE1(encoding=3, text="New Author"))
            tags.save(os.path.join(a, "01.mp3"))
            settle(1.0)                                 # past COPYING_RECENT_S
            mw.change_check.check_book(a)
            out["reread"] = wait_until(lambda: db.get_book(a).title == "New Title", 20)
            out["shown_title"] = wait_until(
                lambda: mw._current_book is not None
                and mw._current_book.title == "New Title", 5)
            settle(1.5)
            poll.stop()
            out["loads"] = len(loads)
            out["files_changed"] = len(changed)
            out["paused_any"] = any(p for _, _, p in samples)
            stall, last_t, last_pos = 0.0, None, None
            for t, pos, _ in samples:
                if pos is None:
                    continue
                if last_pos is None or pos > last_pos + 1e-3:
                    last_t, last_pos = t, pos
                else:
                    stall = max(stall, t - last_t)
            out["max_stall_s"] = round(stall, 2)
            out["samples"] = len(samples)
            out["advanced_s"] = round((samples[-1][1] or 0) - (samples[0][1] or 0), 1)
            mw.close()
        elif kind == "pause_at_once":
            # Round G item 4: a panel slide or a book switch pauses the change check's thread
            # the moment it starts, before the event loop runs again.
            a = make_book("PA - Loaded", 1, 30)
            b = make_book("PB - Next", 1, 30)
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.change_check._launch_done = True
            wait_until(lambda: getattr(mw, "_check_pauses_wired", False), 20)
            settle(1.0)
            go = mw.change_check.checker._go
            pm, lp = mw.panel_manager, mw.library_panel
            go.set()
            pm._open_stats_flow()
            out["slide"] = not go.is_set()
            wait_until(lambda: not pm.is_any_panel_animating(), 5)
            pm.hide_all_panels()
            wait_until(lambda: not pm.is_any_panel_visible()
                       and not pm.is_any_panel_animating(), 5)
            settle(0.5)
            pm._open_library_flow()
            wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
            settle(0.5)
            go.set()
            lp.book_selected.emit(b)
            out["switch"] = not go.is_set()
            wait_until(lambda: mw.current_file == b and not mw._switch.is_active, 15)
            settle(1.0)
            out["resumed"] = go.is_set()
            out["why"] = {"busy": mw._change_check_should_wait(),
                          "ui": lp._ui_busy(), "switch": mw._switch.is_active,
                          "reload": mw._reload_pending is not None,
                          "loaded": mw.current_file == b,
                          "timer": mw.change_check._timer.isActive(),
                          "visible": mw.change_check._visible()}
            mw.close()
        elif kind == "blur_pause":
            # Round H item 1: no folder is checked while the panels' blur runs. The checker
            # is kept busy (each folder made 30 ms slower) while Stats opens and closes.
            books = [make_book(f"BL{i:02d} - Book", 1, 30) for i in range(12)]
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(books[0], 1.0)
            mw = start()
            cc = mw.change_check
            cc._launch_done = True
            mw.folder_watcher.stop()
            wait_until(lambda: getattr(mw, "_check_pauses_wired", False), 20)
            mw.config.set_panel_backdrop("frosty")
            settle(1.0)
            starts, blur = [], []
            real_check = cc.checker._check

            def slow_check(*a, **k):
                starts.append(time.monotonic())
                time.sleep(0.03)
                return real_check(*a, **k)
            cc.checker._check = slow_check
            from PySide6.QtCore import QAbstractAnimation
            from PySide6.QtCore import QTimer as _QTimer
            mw.blur_animation.stateChanged.connect(lambda new, _old: blur.append(
                (new == QAbstractAnimation.State.Running, time.monotonic())))
            keep = _QTimer()
            keep.setInterval(50)
            keep.timeout.connect(lambda: cc.checker.pending() < 3
                                 and cc.check_locations(None, "blur-test"))
            keep.start()
            settle(0.5)
            pm = mw.panel_manager
            for _ in range(2):
                pm._open_stats_flow()
                wait_until(lambda: mw.stats_panel.isVisible()
                           and not pm._any_panel_animating(), 6)
                settle(0.5)
                pm.hide_all_panels()
                wait_until(lambda: not pm.is_any_panel_visible()
                           and not pm._any_panel_animating(), 6)
                settle(0.5)
            keep.stop()
            spans, since = [], None
            for running, at in blur:
                if running and since is None:
                    since = at
                elif not running and since is not None:
                    spans.append((since, at))
                    since = None
            # A folder already being checked when the blur starts may finish; the next one
            # must wait. 5 ms covers the step between the pause flag and the check itself.
            inside = [s for s in starts for a, b in spans if a + 0.005 < s < b]
            out["blur_spans"] = [round(b - a, 3) for a, b in spans]
            out["checks"] = len(starts)
            out["checks_outside"] = sum(1 for s in starts
                                        if not any(a <= s <= b for a, b in spans))
            out["checked_during_blur"] = len(inside)
            mw.close()
        elif kind == "reread_closed":
            # Round F item 3 (Pryme, 2026-12-24): a check that finds nothing does nothing on
            # the main thread, and a re-read with the Library closed updates only that row:
            # no full refresh, no state pass, no restyle.
            from mutagen.id3 import ID3, TIT2
            a = make_book("RA - Loaded", 1, 30)
            b = make_book("RB - Other", 1, 30)
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.change_check._launch_done = True
            mw.folder_watcher.stop()
            lp = mw.library_panel
            calls = {"refresh": 0, "state": 0, "restyle": 0, "found": 0, "rows": 0}

            def count(obj, name, key):
                real = getattr(obj, name)

                def wrapped(*x, **k):
                    calls[key] += 1
                    return real(*x, **k)
                setattr(obj, name, wrapped)
            count(lp, "refresh", "refresh")
            count(mw.library_controller, "apply_current_state", "state")
            count(mw.content_container, "setStyleSheet", "restyle")
            count(lp, "_apply_pending_changes", "rows")
            mw.change_check.found_changed.connect(lambda *_: calls.__setitem__(
                "found", calls["found"] + 1))
            settle(1.0)
            mw.change_check.check_book(b)
            mw.change_check.check_book(a)
            settle(3.0)
            out["nothing"] = dict(calls)
            tags = ID3()
            tags.add(TIT2(encoding=3, text="B New"))
            tags.save(os.path.join(b, "01.mp3"))
            # Round J: the folder watch finds the save; no check_book() here.
            out["reread"] = wait_until(lambda: db.get_book(b).title == "B New", 20)
            settle(3.0)
            out["changed"] = dict(calls)
            shown = [x for x in lp._book_model._books if x.path == b]
            out["row_title"] = shown[0].title if shown else None
            mw.close()
        elif kind == "detail_reread":
            # Fix 2 (Pryme, 2026-12-23): Book Detail open on a book that isn't loaded shows
            # its new title once its re-read lands, and leaves a field being edited alone.
            from mutagen.id3 import ID3, TIT2

            def retag(path, title):
                tags = ID3()
                tags.add(TIT2(encoding=3, text=title))
                tags.save(os.path.join(path, "01.mp3"))
            a = make_book("A - Loaded", 1, 30)
            b = make_book("B - Detail", 1, 30)
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.change_check._launch_done = True
            out["loaded_is_a"] = mw.current_file == a
            retag(b, "Detail Title")
            settle(1.0)                                 # past COPYING_RECENT_S
            panel = mw.book_detail_panel
            mw.panel_manager.open_book_detail({"path": b}, tab="stats", context="library")
            wait_until(lambda: panel.isVisible(), 5)
            out["db_title"] = wait_until(lambda: db.get_book(b).title == "Detail Title", 20)
            out["shown"] = wait_until(lambda: panel._title_label.text() == "Detail Title", 5)
            # A field being edited is left alone.
            panel._enter_edit_mode()
            settle(0.3)
            panel._title_label.setText("Typed")
            retag(b, "Second Title")
            settle(1.0)
            mw.change_check.check_book(b)
            out["db_title2"] = wait_until(lambda: db.get_book(b).title == "Second Title", 20)
            settle(1.0)
            out["while_editing"] = [panel._editing, panel._title_label.text()]
            mw.close()
        elif kind == "retag_library":
            # Fix 3 (Pryme, 2026-12-23): the loaded book is re-read while the pointer moves
            # over the open Library. Its row must not move at once (the book under the
            # pointer changed from "Book 518" to "Book 519", with no click block); the queued
            # row update moves it once the pointer has been still 2 s.
            from mutagen.id3 import ID3, TIT2
            from PySide6.QtCore import QEvent, QPoint
            from PySide6.QtCore import QTimer as _QTimer
            from PySide6.QtGui import QCursor
            from fabulor.ui.library import ROLE_BOOK
            paths = {n: make_book(f"Writer - Book {n}", 1, 2) for n in range(500, 530)}
            ScannerWorker(str(db.db_path)).run_scan()
            loaded = paths[505]
            save_position(loaded, 0.5)
            mw = start()
            mw.change_check._launch_done = True
            out["loaded"] = mw.current_file == loaded
            lp = mw.library_panel
            view, model = lp._list_view, lp._book_model
            lp.style_combo.setCurrentIndex(lp.style_combo.findData("List"))
            lp.sort_combo.setCurrentIndex(lp.sort_combo.findData("Title"))
            if not getattr(lp, "_sort_ascending", True):
                lp._toggle_sort_direction()
            mw.panel_manager._open_library_flow()
            out["library_opened"] = wait_until(lambda: lp.isVisible() and not lp._is_animating,
                                               5)
            settle(0.5)
            row = next(r for r, b in enumerate(model._filtered) if b.title == "Book 518")
            view.scrollTo(model.index(row, 0))
            settle(0.3)
            rect = view.visualRect(model.index(row, 0))
            centre = view.viewport().mapToGlobal(rect.center())
            QCursor.setPos(centre)
            QApplication.sendEvent(view.viewport(), QEvent(QEvent.Type.Enter))
            settle(0.3)
            out["pointer_seen"] = lp._pointer_pos_in_list() is not None

            def under():
                idx = view.indexAt(view.viewport().mapFromGlobal(QCursor.pos()))
                book = idx.data(ROLE_BOOK) if idx.isValid() else None
                return book.title if book else None
            seen, step = [], [0]

            def wiggle():                               # the pointer keeps moving in the row
                step[0] += 1
                QCursor.setPos(centre + QPoint(step[0] % 3 - 1, 0))
                seen.append(under())
            mover = _QTimer()
            mover.timeout.connect(wiggle)
            mover.start(100)
            tags = ID3()
            tags.add(TIT2(encoding=3, text="Book 599"))
            tags.save(os.path.join(loaded, "01.mp3"))
            settle(1.0)                                 # past COPYING_RECENT_S
            prev = lp.last_row_update
            mw.change_check.check_book(loaded)
            out["reread"] = wait_until(lambda: db.get_book(loaded).title == "Book 599", 20)
            out["player_title"] = wait_until(
                lambda: mw._current_book is not None and mw._current_book.title == "Book 599",
                5)
            settle(2.0)                                 # still moving: nothing may move
            mover.stop()
            out["while_moving"] = sorted(set(seen))
            out["queued"] = bool(lp._pending_paths)
            out["applied"] = wait_until(lambda: lp.last_row_update is not prev, 10)
            out["click_blocked"] = time.monotonic() < lp._click_block_until
            out["after"] = under()
            mw.close()
        elif kind == "detail_cover":
            # Fix 1 (Pryme, 2026-12-24): a title edit re-read while Book Detail is open
            # keeps the book's real cover in the header (it drew the placeholder).
            a = make_book("A - Loaded", 1, 30)
            b = make_book("B - Covered", 1, 30)
            set_tags(os.path.join(b, "01.mp3"), title="Covered", cover="red")
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.change_check._launch_done = True
            panel = mw.book_detail_panel
            mw.panel_manager.open_book_detail({"path": b}, tab="stats", context="library")
            wait_until(lambda: panel.isVisible(), 5)
            settle(1.0)
            out["before"] = colour_of(panel._cover_label.pixmap())
            set_tags(os.path.join(b, "01.mp3"), title="Covered Again")
            settle(1.0)                                 # past COPYING_RECENT_S
            mw.change_check.check_book(b)
            out["shown"] = wait_until(lambda: panel._title_label.text() == "Covered Again", 20)
            settle(0.5)
            out["after"] = colour_of(panel._cover_label.pixmap())
            mw.close()
        elif kind == "cover_replace":
            # Fix 2 (Pryme, 2026-12-24): a replaced embedded cover reaches the Library's
            # cached pictures (and so Stats and Tags, which share them) with the Library
            # closed, open, and after a Full scan; no placeholder in between, and a Full scan
            # rewrites no unchanged thumbnail.
            from PySide6.QtCore import QTimer as _QTimer
            from fabulor.ui.library import _cover_cache
            x = make_book("X - Covered", 1, 2)
            y = make_book("Y - Steady", 1, 2)
            set_tags(os.path.join(x, "01.mp3"), cover="red")
            set_tags(os.path.join(y, "01.mp3"), cover="red")
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True
            mw.folder_watcher.stop()
            lp, ctl = mw.library_panel, mw.library_controller
            x_id, y_id = db.get_book_id(x), db.get_book_id(y)
            y_thumb = db.get_active_cover_path(y)
            mw.panel_manager._open_library_flow()
            wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
            out["cached"] = wait_until(lambda: x_id in _cover_cache, 10)
            out["start"] = colour_of(_cover_cache.get(x_id))
            mw.panel_manager.hide_all_panels()
            wait_until(lambda: not lp.isVisible(), 5)
            settle(0.5)
            gaps = []
            watch = _QTimer()
            watch.timeout.connect(lambda: gaps.append(x_id not in _cover_cache))
            watch.start(20)
            covers = []
            mw.scanner.covers_changed.connect(lambda c: covers.append([p for p, _ in c]))

            def rescan_to(colour, how):
                set_tags(os.path.join(x, "01.mp3"), cover=colour)
                settle(1.0)
                if how == "full":
                    ctl.start_full_scan()
                    wait_until(lambda: mw.scanner.is_full_scan_running(), 5)
                    wait_until(lambda: not mw.scanner.is_full_scan_running(), 60)
                else:
                    ctl._on_rescan_clicked()
                    wait_until(lambda: mw._banner_link is not None, 60)
                return wait_until(lambda: colour_of(_cover_cache.get(x_id)) == colour, 10)
            y_mtime = os.stat(y_thumb).st_mtime_ns
            out["closed"] = rescan_to("blue", "rescan")
            out["closed_sized_gone"] = not any(k[0] == x_id
                                               for k in lp._delegate._sized_cover_cache)
            mw.panel_manager._open_library_flow()
            wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
            settle(0.5)
            out["open"] = rescan_to("green", "rescan")
            settle(0.5)
            row = next(r for r, b in enumerate(lp._book_model._filtered) if b.id == x_id)
            rect = lp._list_view.visualRect(lp._book_model.index(row, 0))
            shot = lp._list_view.viewport().grab(rect).toImage()
            out["open_painted"] = colour_of(shot)
            mw.panel_manager.hide_all_panels()
            wait_until(lambda: not lp.isVisible(), 5)
            settle(0.5)
            out["full"] = rescan_to("yellow", "full")
            watch.stop()
            out["placeholder_gap"] = any(gaps)
            out["covers_changed"] = covers
            out["y_thumb_untouched"] = os.stat(y_thumb).st_mtime_ns == y_mtime
            out["y_colour"] = colour_of(_cover_cache.get(y_id))
            mw.close()
        elif kind == "visible_passes":
            # Round F item 2 (Pryme, 2026-12-24): whatever is visible keeps itself up to date.
            # Main window only: just the loaded book. Book Detail open: its book first, an
            # edit made while it stays open shows, cover kept. Library open: every book.
            from fabulor.library import change_check as cc_mod
            cc_mod.PASS_GAP_S = 3.0                    # shorter than the real 10 s
            freshness.COPYING_RECENT_S = 60.0          # the real rule: edits settle first
            a = make_book("PA - Loaded", 1, 30)
            b = make_book("PB - Second", 1, 30)
            set_tags(os.path.join(a, "01.mp3"), title="A Title", cover="red")
            set_tags(os.path.join(b, "01.mp3"), title="B Title", cover="blue")
            ScannerWorker(str(db.db_path)).run_scan()
            save_position(a, 1.0)
            mw = start()
            mw.folder_watcher.stop()                    # only the passes (round J: the
            mw.book_watcher.stop()                      # book watch too: the safety net)
            check = mw.change_check
            out["passes_on"] = wait_until(lambda: check._passes_on, 20)
            out["loaded_is_a"] = mw.current_file == a
            out["main_scope"] = mw._visible_for_check()
            settle(1.0)

            def timed(cond, limit):
                t0 = time.monotonic()
                ok = wait_until(cond, limit)
                return ok, round(time.monotonic() - t0, 1)
            # Main window only: B (not loaded) is left alone, A (loaded) is re-read.
            set_tags(os.path.join(b, "01.mp3"), title="B Main")
            set_tags(os.path.join(a, "01.mp3"), title="A Main")
            out["a_main"] = timed(lambda: db.get_book(a).title == "A Main", 15)
            settle(4.0)
            out["b_untouched"] = db.get_book(b).title == "B Title"
            # Book Detail on B: re-read at once, then an edit while it stays open shows.
            panel, pm = mw.book_detail_panel, mw.panel_manager
            pm.open_book_detail({"path": b}, tab="stats", context="library")
            out["detail_open"] = timed(lambda: panel._title_label.text() == "B Main", 15)
            out["detail_scope"] = mw._visible_for_check()
            settle(1.0)
            set_tags(os.path.join(b, "01.mp3"), title="B Live")
            out["detail_live"] = timed(lambda: panel._title_label.text() == "B Live", 15)
            settle(0.5)
            out["detail_cover"] = colour_of(panel._cover_label.pixmap())
            pm._close_book_detail_flow()
            wait_until(lambda: not panel.isVisible(), 5)
            out["closed_scope"] = mw._visible_for_check()
            # Library open: a book that isn't loaded is re-read.
            mw.panel_manager._open_library_flow()
            wait_until(lambda: mw.library_panel.isVisible()
                       and not mw.library_panel._is_animating, 5)
            out["library_scope"] = mw._visible_for_check()
            settle(1.0)
            set_tags(os.path.join(b, "01.mp3"), title="B Library")
            out["library_live"] = timed(lambda: db.get_book(b).title == "B Library", 15)
            mw.close()
        elif kind == "tooltip_banner":
            # Fix 4 (Pryme, 2026-12-24): the "Cancel scan" tooltip stays on top of the
            # banner through a Full scan's progress messages (each one raised the banner
            # over it).
            from PySide6.QtCore import QTimer as _QTimer
            from fabulor.ui import app_tooltip
            for i in range(60):
                d = make_book(f"Author {i:02} - Covered Book", 1, 2)
                set_tags(os.path.join(d, "01.mp3"), cover=("red", "blue")[i % 2])
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True
            real_extract = ScannerWorker._extract_metadata

            def slow_extract(self, *a, **k):            # ~3 s of progress messages
                time.sleep(0.05)
                return real_extract(self, *a, **k)
            ScannerWorker._extract_metadata = slow_extract
            tip = app_tooltip._instance
            samples = []

            def sample():
                kids = [c for c in mw.children() if hasattr(c, "isVisible")]
                samples.append({"text": mw.status_label.text(), "tip_visible": tip.isVisible(),
                                "tip_above": kids.index(tip) > kids.index(mw.status_banner)})
            mw.scanner.progress.connect(lambda *_: _QTimer.singleShot(0, sample))
            mw.library_controller.start_full_scan()
            wait_until(lambda: mw.cancel_scan_btn.isVisible() and mw.status_banner.isVisible(),
                       10)
            settle(0.6)                                 # the banner has slid in
            from PySide6.QtCore import QEvent
            from PySide6.QtGui import QCursor
            btn = mw.cancel_scan_btn
            centre = btn.mapToGlobal(btn.rect().center())
            QCursor.setPos(centre)                      # the pointer resting on the ✕
            QApplication.sendEvent(btn, QEvent(QEvent.Type.Enter))
            app_tooltip.show_text("Cancel scan", btn, centre)
            settle(0.1)
            out["tip_shown"] = tip.isVisible()
            samples.clear()
            wait_until(lambda: not mw.scanner.is_full_scan_running(), 60)
            out["progress_samples"] = len(samples)
            out["texts"] = len({x["text"] for x in samples})
            out["tip_hidden"] = sum(not x["tip_visible"] for x in samples)
            out["tip_below"] = sum(not x["tip_above"] for x in samples)
            mw.close()
        elif kind == "scale":
            # Plan_261223 step 7: the launch pass on 5000 books, 600 of them changed, while a
            # book plays and the Library slides open and shut. The main thread's worst gap
            # (a 5 ms timer) is compared with the same playback and slide without the pass.
            # OFFSCREEN timings: this harness reads ~25% high for widget work (CLAUDE.md).
            n = int(os.environ.get("CHECK_SCALE_BOOKS", "5000"))
            n_changed = int(os.environ.get("CHECK_SCALE_CHANGED", "600"))
            books = []
            for i in range(n):
                d = os.path.join(lib, f"Writer {i % 7} - Title {i:05}")
                os.makedirs(d)
                write_mp3(os.path.join(d, "01.mp3"), 0.3)
                books.append(d)
            playing = make_book("A - Playing", 1, 120)
            t = time.monotonic()
            ScannerWorker(str(db.db_path)).run_scan()
            out["seed_scan_s"] = round(time.monotonic() - t, 1)
            save_position(playing, 1.0)
            for d in books[:n_changed]:
                write_mp3(os.path.join(d, "02.mp3"), 0.3)
            mw = start()
            cc = mw.change_check
            cc._launch_done = True                      # started by hand below
            # The launch pass alone: the passes over what is visible (connected in round H)
            # would check the changed books first, at the control slide below.
            cc.start_passes = lambda: None
            # A slower drive than this scratch disk: 1 ms a folder (5 s for 5000), so the
            # slide below falls inside the check, not only inside the re-reads.
            delay = float(os.environ.get("CHECK_SCALE_DELAY_MS", "1")) / 1000
            real_check = cc.checker._check

            def slow_check(*x, **k):
                time.sleep(delay)
                return real_check(*x, **k)
            cc.checker._check = slow_check
            out["delay_ms"] = delay * 1000
            mw.toggle_play_pause()
            out["played"] = wait_playing(mw)
            ticks = []
            tick = QTimer()
            tick.setInterval(5)
            tick.timeout.connect(lambda: ticks.append(time.perf_counter()))
            pm, lp = mw.panel_manager, mw.library_panel

            def worst(t0, t1):
                ts = [x for x in ticks if t0 <= x <= t1]
                return round(max((b - a for a, b in zip(ts, ts[1:])), default=0) * 1000, 1)

            def slide():
                t0 = time.perf_counter()
                pm._open_library_flow()
                wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
                settle(0.3)
                pm.hide_all_panels()
                wait_until(lambda: not pm.is_any_panel_visible()
                           and not pm.is_any_panel_animating(), 5)
                return t0, time.perf_counter()

            settle(3.0)                                 # past COPYING_RECENT_S, settled
            tick.start()
            c0 = time.perf_counter()
            settle(2.0)
            s0, s1 = slide()
            settle(2.0)
            c1 = time.perf_counter()
            out["control"] = {"worst_ms": worst(c0, c1), "slide_worst_ms": worst(s0, s1)}
            done = []
            cc.tag_done.connect(lambda tag, counts: done.append((time.perf_counter(), counts)))
            refreshes = []
            for obj, name in ((lp, "refresh"), (mw, "_refresh_hidden_lists"),
                              (mw.library_controller, "apply_current_state")):
                real = getattr(obj, name)

                def timed(*x, _r=real, _n=name, **k):
                    t = time.perf_counter()
                    v = _r(*x, **k)
                    refreshes.append((_n, round((time.perf_counter() - t) * 1000, 1)))
                    return v
                setattr(obj, name, timed)
            p0 = time.perf_counter()
            cc._launch_done = False
            cc.start_launch_pass()
            out["start_pass_ms"] = round((time.perf_counter() - p0) * 1000, 1)
            settle(0.2)
            out["slide_during_pass"] = cc.checker.pending() > 0
            s0, s1 = slide()
            wait_until(lambda: done, 600)
            p_done = time.perf_counter()
            wait_until(lambda: not cc.rereads.busy(), 600)
            r_done = time.perf_counter()
            settle(1.0)
            tick.stop()
            out["pass"] = {"check_s": round(done[0][0] - p0, 2) if done else None,
                           "counts": done[0][1] if done else None,
                           "reread_s": round(r_done - p0, 2),
                           "worst_ms": worst(p0, r_done),
                           "worst_check_only_ms": worst(p0, p_done),
                           "slide_worst_ms": worst(s0, s1)}
            out["refreshes"] = refreshes
            out["changed_reread"] = sum(1 for d in books[:n_changed]
                                        if len(db.get_book_files(d)) == 2)
            out["still_playing"] = bool(mw.player.time_pos) and not mw.player.pause
            mw.close()
        elif kind == "unreachable":
            # A location that can't be reached: its changed book isn't judged (not re-read,
            # not flagged); the other location's changed book is re-read.
            lib2 = os.path.join(root, "books2")
            os.makedirs(lib2)
            db.add_scan_location(lib2)
            a = make_book("A - Here", 1, 2)
            far = os.path.join(lib2, "F - Far")
            os.makedirs(far)
            write_mp3(os.path.join(far, "01.mp3"), 2)
            ScannerWorker(str(db.db_path)).run_scan()
            write_mp3(os.path.join(a, "02.mp3"), 2)
            write_mp3(os.path.join(far, "02.mp3"), 2)
            settle(1)
            mw = start()
            mw.change_check.checker._reachable = lambda loc, rec: loc != lib2
            unreachable = []
            mw.change_check.location_unreachable.connect(unreachable.append)
            out["a_reread"] = wait_until(lambda: len(db.get_book_files(a)) == 2, 30)
            settle(2)
            out["far_files"] = len(db.get_book_files(far))
            out["far_missing"] = db.is_book_missing(far)
            out["unreachable"] = unreachable
            mw.close()
        elif kind == "location_returns":
            # Pryme, 2026-12-24: launched with one of two locations missing, the check never
            # finished (its books stayed waiting) and the location's return went unnoticed.
            # The location's folder is really moved away here, and moved back later.
            from fabulor.library import change_check as cc_mod
            lib2 = os.path.join(root, "books2")
            os.makedirs(lib2)
            db.add_scan_location(lib2)
            make_book("A - Here", 1, 2)
            fars = []
            for name in ("F - Far", "G - Far", "H - Far"):
                d = os.path.join(lib2, name)
                os.makedirs(d)
                write_mp3(os.path.join(d, "01.mp3"), 2)
                fars.append(d)
            ScannerWorker(str(db.db_path)).run_scan()
            write_mp3(os.path.join(fars[0], "02.mp3"), 2)     # changed while it was away
            away = os.path.join(root, "books2-away")
            os.rename(lib2, away)
            settle(1)
            mw = start()
            cc = mw.change_check
            done = []
            cc.tag_done.connect(lambda tag, counts: done.append((tag, counts)))
            # The launch pass starts after 3 quiet seconds; its "done" comes with the books
            # still being waited on before the fix.
            out["launch_done"] = wait_until(
                lambda: any(t == cc_mod.LAUNCH_TAG for t, _c in done), 30)
            out["finished"] = wait_until(lambda: not cc.is_active(), 15)
            settle(0.5)
            out["drain_timer_running"] = cc._timer.isActive()
            out["waiting"] = sorted(cc._items)
            out["launch_counts"] = next((c for t, c in done if t == cc_mod.LAUNCH_TAG), None)
            t_back = time.monotonic()
            os.rename(away, lib2)
            out["returned"] = wait_until(
                lambda: any(t == getattr(cc_mod, "RETURN_TAG", "returned") for t, _c in done), 40)
            out["return_s"] = round(time.monotonic() - t_back, 1)
            out["return_counts"] = next((c for t, c in done if t == getattr(cc_mod, "RETURN_TAG", "returned")), None)
            out["far_reread"] = wait_until(lambda: len(db.get_book_files(fars[0])) == 2, 30)
            out["finished_after"] = wait_until(lambda: not cc.is_active(), 30)
            mw.close()

    elif scenario.startswith("rescan_"):
        # The change-aware Rescan and its banner (Plan_261223 section 2).
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QFont, QFontDatabase, QFontMetrics
        from fabulor.library import freshness
        from fabulor.ui.rescan_banner import rescan_banner_text, rescan_counts
        # The app's font, as main.py sets it (the banner's QSS only sets 15px).
        fonts = os.path.join(os.path.dirname(HERE), "src", "fabulor", "assets", "fonts")
        fid = QFontDatabase.addApplicationFont(os.path.join(fonts,
                                                            "OpenSans-CondensedRegular.ttf"))
        fams = QFontDatabase.applicationFontFamilies(fid)
        app.setFont(QFont(next(f for f in fams if "Condensed" in f), 11))
        freshness.COPYING_RECENT_S = 0.5
        kind = scenario[len("rescan_"):]
        if kind == "dismiss":
            # Every way the result goes away, and what the label painted from then on.
            from PySide6.QtCore import QObject
            from fabulor import audio_recovery as ar
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True
            settle(1)
            label, painted = mw.status_label, []

            class Paints(QObject):
                def eventFilter(self, obj, event):
                    if event.type() == QEvent.Type.Paint:
                        plain = label.textFormat() == Qt.PlainText
                        shown = label.text() if plain else "rich"
                        if not painted or painted[-1] != [shown, label.x(), label.width()]:
                            painted.append([shown, label.x(), label.width()])
                    return False
            watch = Paints()
            label.installEventFilter(watch)
            ctl = mw.library_controller
            real_full, ctl.start_full_scan = ctl.start_full_scan, lambda locations=None: None
            say = mw._update_status_banner_ui

            def full_scan():
                ctl.start_full_scan = real_full
                label.linkActivated.emit("full")
            ways = {
                "close": mw.eof_close_btn.click,
                "timeout": lambda: None,
                "link, no scan started": lambda: label.linkActivated.emit("full"),
                "new message": lambda: say("Another message.", show_banner=True),
                "text only": lambda: say("Library updated: 2 books.", auto_hide=True),
                "sound banner": lambda: mw.audio_show_banner(ar.TEXT_WAITING),
                "timeout, then sound banner": lambda: wait_until(
                    lambda: not mw.status_banner.isVisible(), 6)
                    and mw.audio_show_banner(ar.TEXT_WAITING),
                "link": full_scan}
            out["ways"] = {}
            for name, go in ways.items():
                mw._show_rescan_result({"inserted": ["a <b> & c"]}, [], [], None)
                settle(0.4)
                painted.clear()
                go()
                gone = wait_until(lambda: not mw.status_banner.isVisible(),
                                  5 if name in ("close", "timeout", "link, no scan started")
                                  else 0.4)
                out["ways"][name] = {"gone": gone, "painted": list(painted),
                                     "link_left": mw._banner_link is not None,
                                     "close_left": mw.status_banner.isVisible()
                                     and mw.eof_close_btn.isVisible()}
                if name == "sound banner" or name.endswith("then sound banner"):
                    mw.audio_hide_banner()
                elif mw.status_banner.isVisible():
                    mw._dismiss_status_banner()
                wait_until(lambda: not mw.status_banner.isVisible(), 2)
            wait_until(lambda: not mw.scanner.is_full_scan_running(), 10)
            settle(0.5)
            mw.close()
        elif kind == "in_place":
            # Where the banner stands from the moment a Rescan's result comes.
            from PySide6.QtCore import QObject
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True
            settle(1)
            real_small, go_on = ScannerWorker._run_small_scan, []

            def held(self):
                while not go_on:
                    time.sleep(0.01)
                real_small(self)
            ScannerWorker._run_small_scan = held
            places = []

            class Places(QObject):
                def eventFilter(self, obj, event):
                    if event.type() in (QEvent.Type.Move, QEvent.Type.Hide, QEvent.Type.Show):
                        places.append(event.type().name if event.type() != QEvent.Type.Move
                                      else mw.height() - obj.y())
                    return False
            watch = Places()
            mw.status_banner.installEventFilter(watch)
            out["ways"] = {}
            for name in ("up", "hidden"):
                go_on.clear()
                mw.library_controller.start_rescan()
                settle(0.5)
                was = [mw.status_label.text(), mw.height() - mw.status_banner.y(),
                       mw.cancel_scan_btn.isVisible()]
                if name == "hidden":
                    mw._dismiss_status_banner()
                    wait_until(lambda: not mw.status_banner.isVisible(), 3)
                places.clear()
                go_on.append(1)
                shown = wait_until(lambda: mw._banner_link is not None, 10)
                settle(0.5)
                out["ways"][name] = {
                    "was": was, "shown": shown, "places": list(places),
                    "text": mw._banner_link and mw._banner_link["text"],
                    "rich": mw.status_label.textFormat() == Qt.RichText,
                    "up": mw.height() - mw.status_banner.y(),
                    "buttons": [mw.cancel_scan_btn.isVisible(), mw.eof_close_btn.isVisible()],
                    "timer": [mw.status_hide_timer.isActive(), mw.status_hide_timer.interval()]}
                mw._dismiss_status_banner()
                wait_until(lambda: not mw.status_banner.isVisible(), 3)
        elif kind == "fit":
            mw = start()
            mw.change_check._launch_done = True
            settle(0.5)
            long_loc = "/media/drive/Audiobooks - Raw Imports From The Old Laptop Drive"
            cases = {
                "one_each": ({"inserted": [1], "flagged": [1]}, {1}, set(), []),
                "two_3digit": ({"inserted": list(range(123))}, set(range(456)), set(), []),
                "three_3digit": ({"inserted": list(range(123)), "flagged": list(range(789))},
                                 set(range(456)), set(), []),
                "all_six_3digit": ({"inserted": list(range(101)), "flagged": list(range(102)),
                                    "relinked": list(range(103)),
                                    "unflagged": list(range(104))},
                                   set(range(105)), set(range(106)), []),
                "copying_3digit": ({}, set(), set(range(345)), []),
                "nothing": ({}, set(), set(), []),
                "unreachable_short": ({}, set(), set(), ["/media/Audiobooks - Raw"]),
                "unreachable_long": ({}, set(), set(), [long_loc]),
                "unreachable_long_3digit": ({"inserted": list(range(123))}, set(range(456)),
                                            set(), [long_loc]),
                "two_unreachable_3digit": ({"inserted": list(range(123))}, set(range(456)),
                                           set(), ["/a/One", "/b/Two"]),
            }
            out["cases"] = {}
            for name, (res, read, copying, unreach) in cases.items():
                res = {**res, "unreachable": unreach}
                mw._show_rescan_result(res, read, copying, None)
                settle(0.4)
                fm = QFontMetrics(mw.status_label.font())
                room = mw._banner_text_room()
                text, how = rescan_banner_text(
                    rescan_counts(res, read, copying), unreach, room, fm.horizontalAdvance,
                    lambda t, px: fm.elidedText(t, Qt.ElideMiddle, px))
                lab, close = mw.status_label.geometry(), mw.eof_close_btn.geometry()
                out["cases"][name] = {
                    "text": mw._banner_link["text"] + " · Full scan", "how": how,
                    "hint_w": mw.status_label.sizeHint().width(), "label_w": lab.width(),
                    "label_right": lab.x() + lab.width(), "close_left": close.x(),
                    "room": room, "banner_w": mw.status_banner.width(),
                    "font": [mw.status_label.font().family(),
                             mw.status_label.font().pixelSize()],
                    "one_row": fm.height() * 2 > lab.height() >= fm.height()}
            mw.close()
        elif kind == "flow":
            a = make_book("A - Changed", 2, 2)
            g = make_book("G - Gone", 1, 2)
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True       # the Rescan finds the change itself
            mw.folder_watcher.stop()                  # nor the watcher
            write_mp3(os.path.join(a, "03.mp3"), 2)
            shutil.rmtree(g)
            make_book("N - New", 1, 2)
            settle(1.2)
            ctl = mw.library_controller
            ctl._on_rescan_clicked()
            out["link_shown"] = wait_until(lambda: mw._banner_link is not None, 60)
            out["text1"] = mw.status_label.text()
            out["link1"] = dict(mw._banner_link or {}, locations=None)
            out["a_files"] = len(db.get_book_files(a))
            out["timer1"] = [mw.status_hide_timer.isActive(), mw.status_hide_timer.interval()]
            QApplication.sendEvent(mw.status_banner, QEvent(QEvent.Type.Enter))
            out["timer_while_in"] = mw.status_hide_timer.isActive()
            settle(3.5)
            out["shown_after_3_5_s_in"] = mw._banner_link is not None
            QApplication.sendEvent(mw.status_banner, QEvent(QEvent.Type.Leave))
            out["timer_after_leave"] = [mw.status_hide_timer.isActive(),
                                        mw.status_hide_timer.interval()]
            mw.status_label.linkHovered.emit("full")
            out["hover"] = ["underline" in mw.status_label.text(),
                            mw.status_label.cursor().shape() == Qt.PointingHandCursor]
            mw.status_label.linkHovered.emit("")
            out["unhover"] = ["underline" in mw.status_label.text(),
                              mw.status_label.cursor().shape() == Qt.PointingHandCursor]
            mw._update_status_banner_ui("Another message.", show_banner=True)
            out["replaced"] = [mw._banner_link is None, mw.status_label.text(),
                               mw.status_label.textFormat() == Qt.PlainText,
                               mw.eof_close_btn.isVisible()]
            settle(0.5)
            # Nothing changed: the 8 s form, and the link starts a Full scan.
            ctl._on_rescan_clicked()
            out["link2_shown"] = wait_until(lambda: mw._banner_link is not None, 60)
            out["text2"] = (mw._banner_link or {}).get("text")
            out["timer2"] = [mw.status_hide_timer.isActive(), mw.status_hide_timer.interval()]
            out["hides_after_8"] = wait_until(lambda: not mw.status_banner.isVisible(), 10)
            ctl._on_rescan_clicked()
            wait_until(lambda: mw._banner_link is not None, 60)
            mw.status_label.linkActivated.emit("full")
            out["full_started"] = mw.scanner.is_full_scan_running()
            wait_until(lambda: not mw.scanner.is_full_scan_running(), 60)
            settle(0.5)
            out["full_text"] = [mw.status_label.text(), mw._banner_link is None]
            # A cancelled Rescan: no link.
            settle(3.5)
            ctl._on_rescan_clicked()
            ctl._on_cancel_scan_clicked()
            settle(1.0)
            out["cancel"] = [mw.status_label.text(), mw._banner_link is None,
                             ctl._rescan is None]
            # Right-click on Rescan: a Full scan.
            settle(3.5)
            ctl._on_rescan_right_clicked()
            out["right_click_full"] = mw.scanner.is_full_scan_running()
            wait_until(lambda: not mw.scanner.is_full_scan_running(), 60)
            mw.close()

        elif kind == "edit_at_once":
            # Fix 1 (Pryme, 2026-12-23): edit a tag and press Rescan straight away. The
            # folder is seconds old but holds still, so it is re-read now and the banner says
            # "1 changed", not "1 still copying". A tag edit never starts the watcher's re-check
            # (Pryme, 2026-12-24: only books that arrived get it).
            from mutagen.id3 import ID3, TIT2
            freshness.COPYING_RECENT_S = 60.0          # the real rule
            a = make_book("A - Edited", 1, 2)
            make_book("B - Same", 1, 2)
            ScannerWorker(str(db.db_path)).run_scan()
            mw = start()
            mw.change_check._launch_done = True
            settle(0.5)
            tags = ID3()
            tags.add(TIT2(encoding=3, text="Edited Title"))
            tags.save(os.path.join(a, "01.mp3"))
            ctl = mw.library_controller
            t0 = time.monotonic()
            ctl._on_rescan_clicked()
            out["link_shown"] = wait_until(lambda: mw._banner_link is not None, 60)
            out["took_s"] = round(time.monotonic() - t0, 2)
            out["text"] = (mw._banner_link or {}).get("text")
            out["title"] = db.get_book(a).title
            out["watcher_rechecks"] = a in mw.folder_watcher.core._rechecks
            mw.close()

    elif scenario == "watch_reread_loaded_panel":
        # Item 7: a watcher re-read of the loaded book while a panel is open is held until
        # no panel is open (Pryme: the Library mustn't close by itself). Meanwhile the saved
        # position is the one converted into the new files. 00.mp3 sorts first.
        a = make_book("A - Loaded", 2, 45)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(a, 50.0)
        write_mp3(os.path.join(a, "00.mp3"), 30)             # gained while closed
        mw = start(wait_launch_scan=False)
        changed = []
        mw.scanner.files_changed.connect(changed.append)
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(0.5)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        mw.panel_manager._open_settings_flow()
        out["panel_opened"] = wait_until(lambda: mw.settings_panel.isVisible(), 5)
        out["files_changed"] = wait_until(lambda: changed, 30)
        settle(1.5)
        out["held"] = mw._files_reload_held is not None
        out["panel_still_open"] = mw.settings_panel.isVisible()
        out["player_files_while_held"] = len(mw.player._virtual_timeline or [])
        live = mw.player.time_pos
        out["live_while_held"] = live
        out["config_while_held"] = Config().get_last_position(book_id)
        out["db_files"] = len(db.get_book_files(a))
        mw.panel_manager.hide_all_panels()
        out["reloaded"] = wait_until(
            lambda: len(mw.player._virtual_timeline or []) == 3 and mw._open_guard is None
            and mw._reload_pending is None and mw.player.time_pos is not None
            and not mw.player.is_seeking, 20)
        settle(1)
        out["time_pos_after"] = mw.player.time_pos
        out["playing_after"] = not mw.player.pause
        out["held_after"] = mw._files_reload_held is not None

    elif scenario.startswith("watch_grow_"):
        # A file of the loaded book grows under its own name while the Library is open (a
        # stalled Dolphin copy, Pryme 2026-12-23): the held reload must run when the Library
        # closes, though the file names are the same. MP3s without a Xing header, so mpv takes
        # each file's length from its size when it opens it.
        # watch_grow_multi: 01 (60 s) + 02 growing 30 -> 60. watch_grow_single: 01 growing
        # 30 -> 60. watch_grow_eof: 02 grows 30 -> 40 and plays to its end while held.
        from fabulor.library import folder_watch
        folder_watch.IDLE_POLL_S = 2.0      # the re-check's poll; 30 s in the app
        kind = scenario[len("watch_grow_"):]
        single = kind == "single"
        grow = "01.mp3" if single else "02.mp3"
        a = make_book("A - Growing", 1, 20 if single else 60)
        if not single:
            write_mp3(os.path.join(a, grow), 20)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(a, {"single": 10.0, "multi": 50.0, "eof": 80.0}[kind])
        # Grown while Fabulor was closed, so the launch comparison re-reads it and the
        # re-check window is open when the session starts.
        write_mp3(os.path.join(a, grow), 30)
        changed = []
        mw = start(wait_launch_scan=False)
        mw.scanner.files_changed.connect(changed.append)
        want = 30.0 if single else 90.0
        out["launch_reread"] = wait_until(
            lambda: mw.player.duration is not None and abs(mw.player.duration - want) < 1.5
            and mw._open_guard is None and mw._reload_pending is None
            and mw.player.time_pos is not None and not mw.player.is_seeking, 30)
        settle(1)
        changed.clear()
        eof_waits = []
        real_eof = mw._eof_files_reload
        mw._eof_files_reload = lambda: (lambda r: (eof_waits.append(r), r)[1])(real_eof())
        mw.toggle_play_pause()              # playing first: Play closes open panels
        out["played"] = wait_playing(mw)
        mw.panel_manager._open_library_flow()
        out["library_opened"] = wait_until(lambda: mw.library_panel.isVisible(), 5)
        settle(1.5)
        with open(os.path.join(a, grow), "ab") as fh:
            # The end-of-book case grows 02 by 10 s only, so playback reaches its end soon.
            fh.write(FRAME * int((10 if kind == "eof" else 30) / 0.026122))
        out["files_changed"] = wait_until(lambda: changed, 30)
        settle(1)
        out["held"] = mw._files_reload_held is not None
        out["duration_while_held"] = mw.player.duration
        out["time_pos_at_hold"] = mw.player.time_pos
        if kind == "eof":
            out["reached_old_end"] = wait_until(lambda: any(eof_waits), 25)
            settle(2)
            out["eof_pos_while_held"] = mw.player.time_pos
        out["library_still_open"] = mw.library_panel.isVisible()
        out["finished_while_held"] = mw._eof_event_written
        with db._get_conn() as conn:
            out["finished_events_while_held"] = conn.execute(
                "SELECT COUNT(*) FROM book_events WHERE book_path = ? "
                "AND event_type = 'finished'", (a,)).fetchone()[0]
        live = mw.player.time_pos
        out["live_while_held"] = live
        out["config_while_held"] = Config().get_last_position(book_id)
        mw.panel_manager.hide_all_panels()
        want = 60.0 if single else 100.0 if kind == "eof" else 120.0
        out["reloaded"] = wait_until(
            lambda: mw.player.duration is not None and abs(mw.player.duration - want) < 1.5
            and mw._open_guard is None and mw._reload_pending is None
            and mw.player.time_pos is not None and not mw.player.is_seeking, 20)
        settle(1.5)
        out["duration_after"] = mw.player.duration
        out["time_pos_after"] = mw.player.time_pos
        out["held_after"] = mw._files_reload_held is not None
        out["finished"] = mw._eof_event_written
        with db._get_conn() as conn:
            out["finished_events"] = conn.execute(
                "SELECT COUNT(*) FROM book_events WHERE book_path = ? "
                "AND event_type = 'finished'", (a,)).fetchone()[0]

    elif scenario.startswith("hidden_partners_"):
        # Hidden names (Pryme, 2026-12-23): a book copied from a Mac carries "._01.mp3"
        # partners. Copied in while Fabulor runs, it goes in at once (it used to wait 10
        # minutes as unreadable) with the right file count, and opens and plays normally.
        # hidden_partners_multi / hidden_partners_single.
        multi = scenario.endswith("_multi")
        mw = start()
        d = os.path.join(lib, "C - From A Mac")
        os.makedirs(d)
        names = ["01.mp3", "02.mp3"] if multi else ["01.mp3"]
        for name in names:
            write_mp3(os.path.join(d, name), 40)
            with open(os.path.join(d, "._" + name), "wb") as fh:
                fh.write(b"\x00\x05\x16\x07" + b"\x00" * 4092)
        t = time.monotonic()
        out["inserted"] = wait_until(lambda: db.get_book(d) is not None, 40)
        out["inserted_after_s"] = round(time.monotonic() - t, 1)
        if not out["inserted"]:
            print("RESULT " + json.dumps(out), flush=True)
            os._exit(0)
        out["db_files"] = [os.path.basename(r["file_path"]) for r in db.get_book_files(d)]
        book = db.get_book(d)
        out["duration"] = book.duration if book else None
        settle(1)
        failures = []
        mw.player.load_failed.connect(failures.append)
        mw._on_book_play_requested(d)
        out["opened"] = wait_until(lambda: mw.current_file == d
                                   and mw.player.time_pos is not None
                                   and mw._open_guard is None, 15)
        settle(1)
        if mw.player.pause:
            mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        out["player_duration"] = mw.player.duration
        out["player_files"] = [os.path.basename(f["file_path"])
                               for f in (mw.player._virtual_timeline or [])]
        out["load_failures"] = failures

    elif scenario.startswith("stale_rows_"):
        # A single-file book that gained a second file while Fabulor was closed has no
        # book_files rows, so the player can't open its folder (Pryme, 2026-12-23).
        # stale_rows_<age>_<how>: age recent (added today: the launch comparison re-reads it)
        # or old (added 10 days ago: nothing re-reads it); how launch (the last book) or pick
        # (picked from the Library after another book loaded at launch).
        # stale_rows_recent_late: launch, with the failed open's check held until the launch
        # comparison has re-read the book, so the check finds the rows fixed (result OK) with
        # nothing loaded.
        age, how = scenario[len("stale_rows_"):].split("_")
        if how == "late":
            import fabulor.app as app_mod
            real_check = app_mod.run_check_async

            def late_check(db_, path, token, callback, files=True):
                def go(tries=0):
                    if len(db.get_book_files(path)) == 2 or tries > 300:
                        real_check(db_, path, token, callback, files)
                    else:
                        QTimer.singleShot(50, lambda: go(tries + 1))
                go()

            app_mod.run_check_async = late_check
        a = make_book("A - Grown", 1, 60)
        ScannerWorker(str(db.db_path)).run_scan()
        if age == "old":
            with db._get_conn() as conn:
                conn.execute("UPDATE books SET date_added = datetime('now', '-10 days') "
                             "WHERE path = ?", (a,))
        book_id = save_position(a, 30.0)
        if how == "pick":
            save_position(other, 20.0)             # B loads at launch
        write_mp3(os.path.join(a, "02.mp3"), 30)    # gained while closed
        mw = start(wait_launch_scan=False)
        failures = []
        mw.player.load_failed.connect(failures.append)
        checks = []
        real_checked = mw._on_failed_open_checked
        mw._on_failed_open_checked = lambda t, r, *a: (checks.append(r), real_checked(t, r, *a))
        if how == "pick":
            wait_until(lambda: mw.current_file == other
                       and mw.player.time_pos is not None, 15)
            settle(1)
            mw._on_book_play_requested(a)
        out["opened"] = wait_until(
            lambda: mw.current_file == a and len(mw.player._virtual_timeline or []) == 2
            and mw._open_guard is None and mw._reload_pending is None
            and mw._open_intent is None and mw.player.time_pos is not None
            and not mw.player.is_seeking, 40)
        settle(1.5)
        out["load_failures"] = failures
        out["checks"] = checks
        out["time_pos"] = mw.player.time_pos
        out["duration"] = mw.player.duration
        out["db_files"] = len(db.get_book_files(a))
        out["missing"] = db.is_book_missing(a)
        out["stored"] = stored(book_id)
        if mw.player.pause:
            mw.toggle_play_pause()
        out["played"] = wait_playing(mw)

    elif scenario == "watch_new_book_library_open":
        # Item 7: a book copied in shows up; the list refresh waits while the Library is open.
        mw = start()
        mw.panel_manager._open_library_flow()
        out["library_opened"] = wait_until(lambda: mw.library_panel.isVisible(), 5)
        settle(1.5)
        refreshes = []
        real_refresh = mw.library_panel.refresh
        mw.library_panel.refresh = lambda *a, **kw: (refreshes.append(kw.get("force", False)),
                                                     real_refresh(*a, **kw))[1]
        from PySide6.QtCore import QPoint
        from PySide6.QtGui import QCursor
        QCursor.setPos(QPoint(-500, -500))             # the pointer away from the list
        e = make_book("E - New", 1, 40)
        out["inserted"] = wait_until(lambda: db.get_book(e) is not None, 30)
        settle(2)
        # Since 2026-12-23 the open Library shows it row by row, with no refresh.
        out["forced_refresh_while_open"] = any(refreshes)
        out["in_list_while_open"] = any(b.path == e for b in
                                        mw.library_panel._book_model._filtered)
        mw.panel_manager.hide_all_panels()
        settle(1.5)
        out["refreshed_after_close"] = any(refreshes)
        out["in_list_after_close"] = any(b.path == e for b in
                                         mw.library_panel._book_model._books)

    elif scenario.startswith("rows_"):
        # The open Library updates row by row (folder-watch spec 5.3, Pryme 2026-12-23).
        # rows_modes: each view mode, Title sort; rows_search: List and 2 per row with a
        # search, plus 3 per row in Last added; rows_top: Last added descending at the top;
        # rows_pointer: the pointer over the list waits until it has been still 2 s;
        # rows_remove: the current book's folder removed.
        from PySide6.QtCore import QItemSelectionModel, QPoint
        from PySide6.QtGui import QCursor
        from fabulor.ui.library import ITEM_DIMENSIONS, ROLE_BOOK
        group = scenario[len("rows_"):]
        n_books = 150
        if group.startswith("scale"):
            n_books = int(os.environ.get("ROWS_SCALE_BOOKS", "5000"))
            out["books"] = n_books
        for i in range(1, n_books + 1):
            d = os.path.join(lib, f"Writer {i % 7} - Title {i * 10:04}")
            os.makedirs(d)
            write_mp3(os.path.join(d, "01.mp3"), 0.3 if group.startswith("scale") else 2)
        t_scan = time.monotonic()
        ScannerWorker(str(db.db_path)).run_scan()
        out["seed_scan_s"] = round(time.monotonic() - t_scan, 1)
        mw = start()
        lp = mw.library_panel
        view, model = lp._list_view, lp._book_model
        sb = view.verticalScrollBar()
        mw.panel_manager._open_library_flow()
        out["library_opened"] = wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
        settle(1.0)
        resets = []
        model.modelReset.connect(lambda: resets.append(1))
        away = QPoint(-500, -500)

        def row_of(title):
            for r, b in enumerate(model._filtered):
                if b.title == title:
                    return r
            return None

        def book_at(row):
            return model.index(row, 0).data(ROLE_BOOK)

        def setup(mode, sort, ascending, search):
            lp.style_combo.setCurrentIndex(lp.style_combo.findData(mode))
            lp.sort_combo.setCurrentIndex(lp.sort_combo.findData(sort))
            if getattr(lp, "_sort_ascending", True) != ascending:
                lp._toggle_sort_direction()
            lp.search_field.setText(search)
            settle(0.8)

        def scroll_rows(rows):
            h = ITEM_DIMENSIONS[lp._delegate._view_mode]["h"]
            sb.setValue(min(sb.maximum(), rows * h))
            settle(0.3)

        n_added = [0]

        def add_books(titles):
            paths = []
            for t in titles:
                n_added[0] += 1
                d = os.path.join(lib, f"Writer {n_added[0] % 7} - {t}")
                os.makedirs(d)
                write_mp3(os.path.join(d, "01.mp3"), 2)
                paths.append(d)
            return paths

        def wait_applied(before_updates, seconds=40):
            return wait_until(lambda: lp.last_row_update is not before_updates
                              and not lp._pending_paths, seconds)

        def measure_case(name, mode, sort="Title", ascending=True, search="",
                         insert=("above", "inside", "below"), outside=None):
            setup(mode, sort, ascending, search)
            scroll_rows(30)
            first = lp._first_visible_row()
            n_vis = len(lp._visible_rows())
            off = min(3, n_vis - 1)                 # 1 per row shows only 3 rows
            anchor_row = first + off
            anchor = book_at(anchor_row)
            view.setCurrentIndex(model.index(anchor_row, 0))
            sel = {book_at(anchor_row).id, book_at(anchor_row + 1).id}
            view.selectionModel().clearSelection()
            for r in (anchor_row, anchor_row + 1):
                view.selectionModel().select(model.index(r, 0),
                                             QItemSelectionModel.SelectionFlag.Select)
            QCursor.setPos(away)
            y0, v0, n0 = view.visualRect(model.index(anchor_row, 0)).top(), sb.value(), \
                model.rowCount()
            titles = []
            if "above" in insert:
                titles.append(book_at(2).title + "5")
            if "inside" in insert:
                titles.append(book_at(first + max(0, off - 2)).title + "5")   # above the anchor
            if "below" in insert:
                titles.append(book_at(model.rowCount() - 2).title + "5")
            if outside:
                titles.append(outside)
            resets.clear()
            prev = lp.last_row_update
            add_books(titles)
            applied = wait_applied(prev)
            settle(0.3)
            r = row_of(anchor.title)
            h = ITEM_DIMENSIONS[lp._delegate._view_mode]["h"]
            cur = view.currentIndex()
            out[name] = {
                "applied": applied, "kind": (lp.last_row_update or {}).get("kind"),
                "ms": round((lp.last_row_update or {}).get("ms", -1), 1),
                "resets": len(resets),
                "rows_added": model.rowCount() - n0,
                "new_in_list": [row_of(t) is not None for t in titles],
                "anchor_dy": view.visualRect(model.index(r, 0)).top() - y0 if r is not None
                else None,
                "scroll_moved": sb.value() != v0, "row_aligned": sb.value() % h == 0
                or sb.value() == sb.maximum(),
                "current_kept": cur.isValid() and cur.data(ROLE_BOOK).id == anchor.id,
                "selection_kept": {i.data(ROLE_BOOK).id for i in
                                   view.selectionModel().selectedIndexes()} == sel,
                "matches_fresh": [b.id for b in model._filtered] == fresh_order(),
            }

        def fresh_order():
            books = db.get_all_books()
            from fabulor.ui.library import BookModel
            m = BookModel(db=db)
            m._books = books
            m._filter_text, m._sort_field = model._filter_text, model._sort_field
            m._sort_direction = model._sort_direction
            m._finished_dates = dict(model._finished_dates)
            m._apply_filter_and_sort()
            return [b.id for b in m._filtered]

        if group == "modes":
            for mode in ("List", "1 per row", "2 per row", "3 per row", "Square"):
                measure_case(mode, mode)
        elif group == "search":
            measure_case("List_search", "List", search="title 0", outside="Title 1995")
            measure_case("2_search", "2 per row", search="title 0", outside="Title 1985")
            # Last added descending: a new book goes to row 0, above the view.
            measure_case("3_added", "3 per row", sort="Last Added", ascending=False,
                         insert=(), outside="Brand New")
            out["3_added_row"] = row_of("Brand New")
        elif group == "top":
            setup("List", "Last Added", False, "")
            sb.setValue(0)
            settle(0.3)
            QCursor.setPos(away)
            resets.clear()
            prev = lp.last_row_update
            add_books(["Fresh Arrival"])
            out["applied"] = wait_applied(prev)
            settle(0.3)
            out["scroll"] = sb.value()
            out["new_row"] = row_of("Fresh Arrival")
            out["resets"] = len(resets)
        elif group == "pointer":
            setup("3 per row", "Title", True, "")
            scroll_rows(10)
            first = lp._first_visible_row()
            target = first + 4
            rect = view.visualRect(model.index(target, 0))
            target_book = book_at(target)
            QCursor.setPos(view.viewport().mapToGlobal(rect.center()))
            settle(0.3)
            out["pointer_seen"] = lp._pointer_pos_in_list() is not None
            y0 = rect.top()
            prev = lp.last_row_update
            t_add = time.monotonic()
            add_books([book_at(first + 1).title + "5"])
            out["inserted"] = wait_until(lambda: lp._pending_paths, 30)
            t_queued = time.monotonic()
            out["applied"] = wait_applied(prev)
            out["waited_s"] = round(time.monotonic() - t_queued, 2)
            r = row_of(target_book.title)
            out["anchor_dy"] = view.visualRect(model.index(r, 0)).top() - y0
            out["pointer_book_same"] = view.indexAt(
                view.viewport().mapFromGlobal(QCursor.pos())).data(ROLE_BOOK).id == target_book.id
            out["click_blocked"] = time.monotonic() < lp._click_block_until
            settle(0.6)
            out["click_unblocked"] = time.monotonic() >= lp._click_block_until
            out["resets"] = len(resets)
        elif group == "scale":
            # 50 books arriving at once into a large library (plan "50 books arriving at
            # once"). OFFSCREEN timings: this harness reads ~25% high (CLAUDE.md).
            ticks = []
            tick = QTimer()
            tick.setInterval(5)
            tick.timeout.connect(lambda: ticks.append(time.perf_counter()))
            passes = []
            real_apply = lp._apply_pending_changes

            def timed_apply():
                real_apply()
                passes.append(dict(lp.last_row_update or {}))
            lp._apply_pending_changes = timed_apply
            hidden = []
            real_hidden = mw._refresh_hidden_lists

            def timed_hidden():
                t = time.perf_counter()
                real_hidden()
                hidden.append(round((time.perf_counter() - t) * 1000, 1))
            mw._refresh_hidden_lists = timed_hidden
            modes = os.environ.get("ROWS_SCALE_MODES", "List,1 per row,2 per row,3 per row,"
                                   "Square").split(",")
            batch = 0
            for mode in modes:
                for sort, asc in (("Title", True), ("Last Added", False)):
                    setup(mode, sort, asc, "")
                    scroll_rows(40)
                    QCursor.setPos(away)
                    resets.clear()
                    passes.clear()
                    hidden.clear()
                    batch += 1
                    paths = add_books([f"Title {batch:02}{k:02}5" for k in range(50)])
                    ticks.clear()
                    tick.start()
                    ok = wait_until(lambda: all(db.get_book(p) is not None for p in paths)
                                    and not lp._pending_paths and passes
                                    and not mw.scanner.is_running(), 90)
                    settle(0.5)
                    tick.stop()
                    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
                    shown = sum(1 for p in paths
                                if any(b.path == p for b in model._filtered))
                    out[f"{mode}|{sort}"] = {
                        "ok": ok, "shown": shown, "resets": len(resets),
                        "passes": [(p.get("kind"), p.get("inserted"), round(p.get("ms", 0), 1),
                                    p.get("prep"), p.get("model"), p.get("layout"))
                                   for p in passes],
                        "hidden_lists_ms": list(hidden),
                        "worst_gap_ms": round(max(gaps) * 1000, 1) if gaps else None}
        elif group == "left":
            # The pointer leaves the window over a row (Pryme copying in Dolphin): on Wayland
            # QCursor.pos() keeps its last value. Simulated as a Leave on the viewport with the
            # position left where it was. An insert must neither wait nor hover that row.
            from PySide6.QtCore import QEvent
            from PySide6.QtWidgets import QApplication
            setup("3 per row", "Title", True, "")
            scroll_rows(10)
            first = lp._first_visible_row()
            rect = view.visualRect(model.index(first + 4, 0))
            QCursor.setPos(view.viewport().mapToGlobal(rect.center()))
            settle(0.3)
            out["pointer_seen"] = lp._pointer_pos_in_list() is not None
            QApplication.sendEvent(view.viewport(), QEvent(QEvent.Type.Leave))
            settle(0.2)
            out["seen_after_leave"] = lp._pointer_pos_in_list() is not None
            prev = lp.last_row_update
            add_books([book_at(first + 1).title + "5"])
            out["inserted"] = wait_until(lambda: lp._pending_paths, 30)
            t_queued = time.monotonic()
            out["applied"] = wait_applied(prev)
            out["waited_s"] = round(time.monotonic() - t_queued, 2)
            settle(0.5)
            out["hovered_id"] = model._hovered_path
            out["hovered_path"] = getattr(lp, "_hovered_book_path", None)
        elif group == "drift":
            # Three add-and-remove cycles of one book above the view, pointer away, no
            # visible current book: each mode ends where it started (Pryme, 2026-12-23: a
            # grid drifted a row per cycle).
            for mode in ("List", "1 per row", "2 per row", "3 per row", "Square"):
                setup(mode, "Title", True, "")
                scroll_rows(30)
                view.selectionModel().clearCurrentIndex()
                QCursor.setPos(away)
                settle(0.3)
                start_state = (sb.value(), book_at(lp._first_visible_row()).id)
                states, ok = [], True
                for cycle in range(3):
                    prev = lp.last_row_update
                    [d] = add_books([book_at(2).title + "5"])
                    ok = wait_applied(prev) and ok
                    settle(0.3)
                    prev = lp.last_row_update
                    shutil.rmtree(d)
                    ok = wait_applied(prev) and ok
                    settle(0.3)
                    states.append((sb.value(), book_at(lp._first_visible_row()).id))
                out[mode] = {"applied": ok, "start": start_state, "after": states}
        elif group == "remove":
            setup("List", "Title", True, "")
            scroll_rows(30)
            first = lp._first_visible_row()
            gone, nxt = book_at(first + 3), book_at(first + 4)
            view.setCurrentIndex(model.index(first + 3, 0))
            QCursor.setPos(away)
            y_next = view.visualRect(model.index(first + 4, 0)).top()
            prev = lp.last_row_update
            shutil.rmtree(gone.path)
            out["applied"] = wait_applied(prev)
            settle(0.3)
            out["removed"] = row_of(gone.title) is None
            cur = view.currentIndex()
            out["current_moved_to_next"] = cur.isValid() and cur.data(ROLE_BOOK).id == nxt.id
            out["next_dy"] = view.visualRect(view.currentIndex()).top() - y_next
            out["resets"] = len(resets)
        mw.close()

    elif scenario == "watch_location_added":
        # Item 7: a location added in Settings is watched at once; removed, it isn't.
        mw = start()
        more = os.path.join(root, "more")
        os.makedirs(more)
        mw._get_new_folder_path = lambda: more
        mw.library_controller._on_scan_now_clicked()
        out["watched"] = more in mw.folder_watcher.core._roots
        wait_until(lambda: not mw.scanner.is_running(), 15)
        f = os.path.join(more, "F - Fresh")
        os.makedirs(f)
        write_mp3(os.path.join(f, "01.mp3"), 40)
        out["inserted"] = wait_until(lambda: db.get_book(f) is not None, 30)
        mw._get_selected_folder_paths = lambda: [more]
        mw.library_controller._on_remove_folder_clicked()
        out["unwatched"] = more not in mw.folder_watcher.core._roots
        out["still_watching_lib"] = lib in mw.folder_watcher.core._roots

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

    elif scenario == "file_added_before":
        # Folder-watch spec 5.3, correction 1, Pryme's case: a single-file book (02.mp3)
        # playing, then 01.mp3 arrives and a Rescan re-reads it. The listener must stay in
        # 02.mp3 at the same offset, and the position saved at quit must be in the new files.
        book = os.path.join(lib, "A - Book")
        os.makedirs(book)
        write_mp3(os.path.join(book, "02.mp3"), 60)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 30.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None, 10)
        settle(1)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        settle(1)
        write_mp3(os.path.join(book, "01.mp3"), 20)
        out["before"] = mw.player.time_pos
        mw.scanner.start(force_refresh=True)
        out["reloaded"] = wait_until(
            lambda: mw.player._virtual_timeline is not None and mw._open_guard is None
            and mw._reload_pending is None and mw.player.time_pos
            and not mw.player.pause, 30)
        p = mw.player
        entry = p._virtual_timeline[p._current_vt_index] if p._virtual_timeline else None
        out["file"] = os.path.basename(entry["file_path"]) if entry else None
        out["offset"] = (p.time_pos - entry["cumulative_start"]) if entry else None
        out["first_len"] = p._virtual_timeline[0]["duration"] if p._virtual_timeline else None
        settle(1)
        out["at_quit"] = p.time_pos
        mw.close()
        out["stored"] = stored(book_id)


    elif scenario.startswith("near_file_end_"):
        # A saved position within ~2 s of a multi-file book's file end (Pryme's review,
        # 2026-12-23: 60/60/30 s files saved at 119 opened at 60.0 on mpv 0.37).
        target = float(scenario[len("near_file_end_"):])
        book = os.path.join(lib, "A - Parts")
        os.makedirs(book)
        for name, secs in (("01.mp3", 60), ("02.mp3", 60), ("03.mp3", 30)):
            write_mp3(os.path.join(book, name), secs)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, target)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None and not mw.player.is_seeking, 10)
        settle(1.5)
        out["opened_at"] = mw.player.time_pos
        out["vt_index"] = mw.player._current_vt_index
        out["mpv"] = mw.player.instance.mpv_version
        mw.close()


    elif scenario == "eof_reload":
        # The end-of-book check (folder-watch spec 5.3, correction 1): 01/02 (60 s each)
        # playing, 03.mp3 added and scanned without files_changed reaching the app, then the
        # player reaches its old end (120). Pryme's review: it reloaded and played from 60.
        book = make_book("A - Parts", 2, 60)
        ScannerWorker(str(db.db_path)).run_scan()
        book_id = save_position(book, 112.0)
        mw = start()
        wait_until(lambda: mw.player.time_pos is not None and not mw.player.is_seeking, 10)
        settle(1)
        mw.scanner.files_changed.disconnect(mw._on_files_changed)
        write_mp3(os.path.join(book, "03.mp3"), 30)
        mw.scanner.start(force_refresh=True)
        wait_until(lambda: len(db.get_book_files(book)) == 3, 15)
        settle(0.5)
        mw.toggle_play_pause()
        out["played"] = wait_playing(mw)
        out["reloaded"] = wait_until(
            lambda: mw.player._virtual_timeline is not None
            and len(mw.player._virtual_timeline) == 3 and mw._open_guard is None
            and mw._reload_pending is None and mw.player.time_pos, 30)
        settle(1.5)
        out["time_pos"] = mw.player.time_pos
        out["vt_index"] = mw.player._current_vt_index
        out["paused"] = bool(mw.player.pause)
        out["finished"] = mw._eof_event_written
        mw.close()

    elif scenario.startswith("file_end_"):
        # A multi-file seek landing in a file's last 2 s (Player._vt_keep_off_file_ends,
        # Pryme's approval 2026-12-23): files of 60, 60 and 30 s. file_end_<action>_<state>,
        # action: open (saved at 119), skip (forward 10 s from 108.5), rewind (four 1 s
        # rewinds from 120.6), wheel (a chapter-slider step up from 109), click (the progress
        # bar at 119); state: playing or paused.
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from PySide6.QtTest import QTest
        action, state = scenario[len("file_end_"):].rsplit("_", 1)
        playing = state == "playing"
        book = os.path.join(lib, "A - Parts")
        os.makedirs(book)
        for name, secs in (("01.mp3", 60), ("02.mp3", 60), ("03.mp3", 30)):
            write_mp3(os.path.join(book, name), secs)
        ScannerWorker(str(db.db_path)).run_scan()
        saved = {"open": 119.0, "skip": 108.5, "rewind": 120.6, "wheel": 109.0,
                 "click": 100.0}[action]
        save_position(book, saved)
        config.set_skip_duration(1 if action == "rewind" else 10)
        mw = start()

        def still():
            return mw.player.time_pos is not None and not mw.player.is_seeking

        wait_until(still, 10)
        settle(1.0)
        if playing:
            mw.toggle_play_pause()
            out["played"] = wait_playing(mw)
            settle(0.3)
        out["before"] = mw.player.time_pos
        if action == "skip":
            mw.handle_forward()
        elif action == "rewind":
            out["rewinds"] = []
            for _ in range(4):
                mw.handle_rewind()
                wait_until(still, 5)
                settle(0.5)
                out["rewinds"].append([round(mw.player.time_pos, 2),
                                       mw.player._current_vt_index])
        elif action == "wheel":
            for name in ("visual_area", "volume_slider", "muted_icon_label", "speed_button",
                         "progress_slider"):
                getattr(mw, name).underMouse = lambda: False
            mw.chapter_progress_slider.underMouse = lambda: True
            bar = mw.chapter_progress_slider
            centre = QPointF(bar.mapTo(mw, bar.rect().center()))
            mw.wheelEvent(QWheelEvent(centre, centre, QPoint(0, 0), QPoint(0, 120), Qt.NoButton,
                                      Qt.NoModifier, Qt.NoScrollPhase, False))
        elif action == "click":
            bar = mw.progress_slider
            x = round(bar.width() * 119.0 / 150.0)
            QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(x, bar.height() // 2))
        wait_until(still, 10)
        settle(1.5)
        out["time_pos"] = mw.player.time_pos
        out["vt_index"] = mw.player._current_vt_index
        out["seeking"] = mw.player.is_seeking
        out["paused"] = bool(mw.player.pause)
        if playing:
            first = mw.player.time_pos
            settle(1.0)
            out["advanced"] = (mw.player.time_pos or 0) - (first or 0)
        mw.close()

    elif scenario.startswith("unreadable_"):
        # unreadable_<how>_<where>_<action>: a file is damaged while the book plays.
        #   how: zeros, tail (the last 45% zeroed), empty, none (a healthy control)
        #   where: single, last (of 2), next (2 of 4, not open yet), playing (2 of 4, open)
        _, how, where, action = scenario.split("_")
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        parts, bad, pos = {"single": (1, 1, 20.0), "last": (2, 2, 52.0), "next": (4, 2, 54.0),
                           "playing": (4, 2, 65.0)}[where]
        if how in ("tail", "none"):
            pos = 24.0 if how == "tail" else 52.0
        book = make_book("A - Book", parts, 60)
        ScannerWorker(str(db.db_path)).run_scan()
        length = db.get_book(book).duration
        path = os.path.join(book, f"{bad:02}.mp3")
        with open(path, "rb") as fh:
            healthy = fh.read()
        book_id = save_position(book, pos)
        mw = start()
        wait_until(lambda: mw._load_pos_known and mw.player.settled, 8)
        QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
        wait_playing(mw)
        settle(1)
        # Written in place, as a failing drive or a broken copy does: mpv has the file open.
        with open(path, "r+b") as fh:
            if how == "zeros":
                fh.write(bytes(len(healthy)))
            elif how == "tail":
                fh.seek(len(healthy) * 55 // 100)
                fh.write(bytes(len(healthy) - len(healthy) * 55 // 100))
            elif how == "empty":
                fh.truncate(0)

        def banner():
            up = mw.status_banner.isVisible() and not mw._banner_sliding_out
            return mw.status_label.text() if up else None

        def events():
            with db._get_conn() as conn:
                return [r[0] for r in conn.execute("SELECT event_type FROM book_events")]

        def state():
            p = mw.player
            return {"pos": p.time_pos, "file": p._current_vt_index, "paused": bool(p.pause),
                    "banner": banner(), "close": mw.eof_close_btn.isVisible(),
                    "counting": mw.session_recorder._session_segment_start is not None,
                    "wants": mw._wants_playing, "stored": stored(book_id),
                    "seeking": p.is_seeking,
                    "icon_play": mw.play_pause_button.icon().cacheKey() == mw._icon_play.cacheKey()}

        if how == "none":
            wait_until(lambda: "finished" in events(), 20)
        else:
            wait_until(lambda: banner() is not None, 30)
            settle(3)                                   # nor is it finished a moment later
        out["length"], out["stopped"], out["events"] = length, state(), events()
        label = mw.status_label
        out["fits"] = (label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
                       and label.height() < 2 * label.fontMetrics().height())

        if action == "next":
            QTest.mouseClick(mw.next_button, Qt.LeftButton)
        elif action == "chapters":
            mw._show_chapter_dropdown()
            settle(0.6)
            rows = mw.chapter_list_widget
            rows._activate_item(rows.item(2))
        elif action == "slider":
            bar = mw.progress_slider
            QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier,
                             bar.rect().center() + (bar.rect().topRight() - bar.rect().center()) / 3)
        elif action == "back":
            mw.handle_rewind()
        elif action == "play":
            mw.unreadable_file.dismissed()
            settle(0.6)
            out["dismissed"] = banner()
            QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
            wait_until(lambda: banner() is not None, 15)
        elif action == "repair":
            with open(path, "r+b") as fh:
                fh.write(healthy)
            if where == "next":
                QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
            else:
                mw.handle_rewind()          # mpv has the file open: a seek reads it again
            settle(5)
        elif action == "banner":
            settle(9)
            out["after 9 s"] = banner()                 # no timeout
            mw._dismiss_status_banner()                 # meant for some other message
            settle(0.5)
            out["after a stray dismissal"] = banner()
            mw._update_status_banner_ui(text="Another message", show_banner=True, auto_hide=True)
            settle(0.5)
            out["taken over"] = [banner(), mw.eof_close_btn.isVisible()]
            wait_until(lambda: banner() == "Can't read this file.", 8)
            settle(0.4)
            out["came back"] = [banner(), mw.eof_close_btn.isVisible()]
            QTest.mouseClick(mw.eof_close_btn, Qt.LeftButton)
            settle(4)
            out["after the x"] = banner()
        elif action == "switch":
            mw._on_book_selected_from_library(other)
            settle(2)
        settle(2.5)
        out["after"] = state()
        settle(1)
        out["advanced"] = (mw.player.time_pos or 0) - (out["after"]["pos"] or 0)
        out["events_after"] = events()
        mw.close()

    elif scenario.startswith("loaded_"):
        # The open, paused book, and what the app's own re-read makes of a damaged file.
        #   zeros: 02 of 3 unreadable; short: a single file cut in half, the position past the
        #   cut; shortmid: the same in 02 of 3. The cut counts as 10 minutes old.
        how = scenario.split("_")[1]
        ScannerWorker.UNREADABLE_QUIET_S = 0.0
        parts, bad, pos = {"zeros": (3, 2, 90.0), "short": (1, 1, 50.0),
                           "shortmid": (3, 2, 110.0)}[how]
        book = make_book("A - Book", parts, 60)
        ScannerWorker(str(db.db_path)).run_scan()
        path = os.path.join(book, f"{bad:02}.mp3")
        with open(path, "rb") as fh:
            healthy = fh.read()
        book_id = save_position(book, pos)
        mw = start()
        wait_until(lambda: mw._load_pos_known and mw.player.settled, 8)

        def look():
            with db._get_conn() as conn:
                events = [r[0] for r in conn.execute("SELECT event_type FROM book_events")]
            return {"pos": mw.player.time_pos, "stored": stored(book_id), "events": events,
                    "length": db.get_book_by_id(book_id).duration,
                    "loaded": mw.current_file == book}

        def write_and_reread(data):
            read = []
            slot = lambda result: read.extend(result.get("reread", []))
            mw.scanner.small_scan_result.connect(slot)
            with open(path, "wb") as fh:
                fh.write(data)
            mw.change_check.reread_now([book])
            wait_until(lambda: book in read, 20)
            mw.scanner.small_scan_result.disconnect(slot)
            settle(4)
            return look()

        out["before"] = look()
        out["damaged"] = write_and_reread(bytes(len(healthy)) if how == "zeros"
                                          else healthy[:len(healthy) // 2])
        out["repaired"] = write_and_reread(healthy)
        mw.close()
        out["closed"] = stored(book_id)

    elif scenario.startswith("cut_"):
        # cut_<how>_<where>_<launch|pick>_<steps>: a book damaged while the app is closed (launch) or
        # another book plays (pick), then opened at its saved place.
        #   how: half, near (cut 1 s past the place), old (half, and the quiet time is over), zeros,
        #        none (healthy), xing (half of a file that states its length), vbr (healthy, 130 s,
        #        reads as 47 s), vbrlo (file 2 healthy: 105 s, stored as 417, mpv says 118), vbrhi
        #        (file 2 healthy: 131 s, and stored so, mpv says 47), vbrfar (the same, stored as 400), edge (healthy, states 0.05 s less than the scanner measures)
        #   where: single (100 s, saved at 80), long (2 h, 6000), and of 3 x 60 s: second (110),
        #        last (170), first (saved at 170, the first file is damaged); of 3 x 200 s, the
        #        damaged file's number last: far (saved at 50), in (saved inside it), tail (in the last 2 s
        #        of vbrfar's sound); big: 3 x 6000 s,
        #        over the 40 MB from which a long seek loads the file again
        #   steps before opening: done (finished once), atend (saved at the end), late (mpv's
        #        length comes 1 s late). After: play, other and back (pick from the Library), bar30 (a
        #        click at 30%), undo, expire (the Undo offer goes), right (a right click at 90%), sleep (arm the timer), next, mend,
        #        soon58u350 (a click at 58%, Undo 350 ms later; soon58ru350: 5 s back in between), rew, fwd,
        #        arrow (5 s back, on, back by the Left key), hold (3 s), thru (until the next file plays), wait (the quiet time is over), reopen (close and start the app), end (wait for a
        #        finished mark), close
        import subprocess
        import threading
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        _, how, where, entry, *steps = scenario.split("_")
        parts, bad, pos = {"single": (1, 1, 80.0), "second": (3, 2, 110.0), "last": (3, 3, 170.0),
                           "first": (3, 1, 170.0), "long": (1, 1, 6000.0),
                           "far3": (3, 3, 50.0), "far2": (3, 2, 50.0),
                           "in3": (3, 3, 550.0), "in2": (3, 2, 350.0),
                           "tail2": (3, 2, 328.7),
                           "big3": (3, 3, 12500.0), "big2": (3, 2, 6500.0)}[where]
        length = (7200 if where == "long" else 6000 if where in ("big2", "big3")
                  else 200 if where[-1] in "23" else 100 if parts == 1 else 60)
        if how in ("xing", "edge"):
            book = os.path.join(lib, "A - Book")
            os.makedirs(book)
            for i in range(parts):
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                                f"sine=frequency=300:duration={length}", "-q:a", "5",
                                os.path.join(book, f"{i + 1:02}.mp3")], check=True)
        else:
            book = make_book("A - Book", parts, length)
        if how == "vbr":        # healthy: 130 s, but with no header it reads as 47 s
            with open(os.path.join(book, "01.mp3"), "wb") as fh:
                for index, kb, n in ((14, 320, 1000), (5, 64, 4000)):
                    fh.write((bytes([0xFF, 0xFB, index << 4, 0])
                              + bytes(int(144 * kb * 1000 / 44100) - 4)) * n)
        if how in ("vbrlo", "vbrhi", "vbrfar"):   # file 2, healthy: mpv reads much less than is stored
            runs = (((1, 32, 8), (9, 128, 4000)) if how == "vbrlo"
                    else ((14, 320, 1000), (5, 64, 4000)))
            with open(os.path.join(book, "02.mp3"), "wb") as fh:
                for index, kb, n in runs:
                    fh.write((bytes([0xFF, 0xFB, index << 4, 0])
                              + bytes(int(144 * kb * 1000 / 44100) - 4)) * n)
        if how == "old":
            ScannerWorker.UNREADABLE_QUIET_S = 0.0
        ScannerWorker(str(db.db_path)).run_scan()
        if how in ("vbrhi", "vbrfar"):   # as another reader stored it
            ms = 130612 if how == "vbrhi" else 400000
            with db._get_conn() as conn:
                was = conn.execute("SELECT duration_ms FROM book_files WHERE book_path = ? "
                                   "AND sort_order = 1", (book,)).fetchone()[0]
                conn.execute("UPDATE book_files SET duration_ms = ? WHERE book_path = ? "
                             "AND sort_order = 1", (ms, book))
                conn.execute("UPDATE book_files SET cumulative_start_ms = cumulative_start_ms + ? "
                             "WHERE book_path = ? AND sort_order = 2", (ms - was, book))
                conn.execute("UPDATE books SET duration = duration + ? WHERE path = ?",
                             ((ms - was) / 1000, book))
        path = os.path.join(book, f"{bad:02}.mp3")
        with open(path, "rb") as fh:
            whole = fh.read()
        if how == "edge":                       # 2.02 s before the scanner's end, 1.97 before mpv's
            pos = db.get_book(book).duration - 2.02
        book_id = save_position(book, pos)
        local = pos - (bad - 1) * length
        while steps[0] in ("done", "atend", "late"):
            first = steps.pop(0)
            if first == "done":                  # finished before, by the listener
                db.write_book_event(book, "finished", book_id)
            elif first == "atend":
                save_position(book, db.get_book(book).duration)
            else:                                # mpv's length arrives after the restore
                from fabulor.player import Player
                real_length = Player._on_duration_change
                Player._on_duration_change = lambda self, name, value: threading.Timer(
                    1.0, lambda: real_length(self, name, value)).start()

        from fabulor.ui.controls import ClickSlider
        bars = []                       # all that is written to the progress bar in a step
        real_set = ClickSlider.setValue

        def noted_set(self, value):
            if self is getattr(self.window(), "progress_slider", None):
                bars.append(value)
            real_set(self, value)

        ClickSlider.setValue = noted_set

        def damage():
            size = len(whole)
            data = {"zeros": bytes(size), "none": whole, "vbr": whole, "edge": whole,
                    "vbrlo": whole, "vbrhi": whole, "vbrfar": whole,
                    "near": whole[:int(size * (local + 1) / length)]}.get(how, whole[:size // 2])
            with open(path, "wb") as fh:
                fh.write(data)

        def rows(query):
            with db._get_conn() as conn:
                return [list(r) for r in conn.execute(query)]

        def state():
            p = mw.player
            up = mw.status_banner.isVisible() and not mw._banner_sliding_out
            row = db.get_book_by_id(book_id)
            try:                                 # mpv's own, not the believed one
                mpv_at = p.instance.time_pos + (p._file_offset or 0.0)
            except (AttributeError, TypeError):
                mpv_at = None
            return {"pos": p.time_pos, "paused": bool(p.pause), "wants": mw._wants_playing,
                    "mpv_at": mpv_at, "held": p.held_place is not None, "stored": stored(book_id),
                    "chapter": mw.current_chapter_label.text(), "bars": bars[:],
                    "chapters": [[c["time"], c["title"]] for c in p.chapter_list or []],
                    "loaded": mw.current_file == book, "eof": bool(p.eof_reached),
                    "counting": mw.session_recorder._session_segment_start is not None,
                    "bar": mw.progress_slider.value() / 1000 * (p.duration or 0),
                    "row_length": row.duration, "file": p._current_vt_index + 1,
                    "banner": mw.status_label.text() if up else None,
                    "events": [r[0] for r in rows("SELECT event_type FROM book_events")]}

        def pick(which):
            mw.panel_manager._open_library_flow()
            wait_until(lambda: mw.library_panel.isVisible()
                       and not mw.panel_manager._any_panel_animating(), 5)
            settle(0.5)
            mw.library_panel.book_selected.emit(which)
            settle(4)

        if entry == "launch":
            damage()
            mw = start()
        else:
            config.set_last_book_id(db.get_book_id(other))
            mw = start()
            settle(1)
            damage()
            pick(book)
        settle(3)
        log = [["open", state()]]
        for step in steps:
            bars.clear()
            if step == "play":
                QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
                settle(4)
            elif step == "next":
                QTest.mouseClick(mw.next_button, Qt.LeftButton)
            elif step == "other":
                pick(other)
            elif step == "back":
                pick(book)
            elif step == "mend":
                with open(path, "wb") as fh:
                    fh.write(whole)
                settle(7)
            elif step == "end":
                wait_until(lambda: rows("SELECT 1 FROM book_events"), 60)
            elif step == "hold":
                settle(3)
            elif step == "thru":          # until the next file plays (vbrlo, vbrhi)
                at = mw.player._current_vt_index
                wait_until(lambda: mw.player._current_vt_index != at, 40)
            elif step.startswith("bar"):
                bar = mw.progress_slider
                playing = not mw.player.pause
                QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier,
                                 QPoint(round(bar.width() * int(step[3:]) / 100), bar.height() // 2))
                settle(2 if playing else 0)
            elif step == "undo":
                mw._perform_undo()
            elif step == "rew":
                QTest.mouseClick(mw.rewind_button, Qt.LeftButton)
            elif step == "fwd":
                QTest.mouseClick(mw.forward_button, Qt.LeftButton)
            elif step == "arrow":         # the Left key
                QTest.keyClick(mw, Qt.Key_Left)
            elif step == "expire":        # until the Undo offer is gone
                wait_until(lambda: not mw.undo_overlay.isVisible(), 8)
            elif step.startswith("soon"):  # soon<%>u<ms>: click there, and Undo so soon after
                x, ms = step[4:].split("u")
                small, x = x.endswith("r"), x.rstrip("r")
                bar = mw.progress_slider
                QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier,
                                 QPoint(round(bar.width() * int(x) / 100), bar.height() // 2))
                settle(int(ms) / 1000)
                if small:
                    QTest.mouseClick(mw.rewind_button, Qt.LeftButton)
                    settle(int(ms) / 1000)
                mw._perform_undo()
                settle(4)
            elif step == "right":         # a right click on the bar: go there and play
                mw._on_slider_right_clicked(0.9)
                settle(2)
            elif step == "sleep":         # arming the timer starts playback
                mw.sleep_panel.set_sleep_timer(10)
                settle(2)
            elif step == "wait":          # the quiet time is over: the scan takes the new length
                ScannerWorker.UNREADABLE_QUIET_S = 0.0
                mw.change_check.reread_now([book])
                settle(5)
            elif step == "reopen":        # close Fabulor and start it again
                mw.close()
                log.append(["close", {"stored": stored(book_id)}])
                settle(1)
                mw = start()
                settle(3)
            elif step == "close":
                mw.close()
                log.append(["close", {"stored": stored(book_id)}])
                break
            settle(1.5)
            log.append([step, state()])
        else:
            mw.close()
        out["log"] = log

    elif scenario.startswith("skip_"):
        # skip_<bad files>_<start>_<state>_<steps>: a book of four 100 s files, some of which
        # don't open. start: seconds; state: play or pause; steps, each run once the one before
        # has come to rest: next, prev, list3 (the chapter list's third row), bar250 (a click on the
        # progress bar), undo, play, fwd, back, stop (wait until playback stops at a bad file),
        # nn (Next twice at once), mend (the bad files are whole again), fix (mend, and the app has
        # read the book again). Bad files "none": all are healthy; "late": healthy too, and a late sample
        # of the file before comes just ahead of each file that opens.
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        _, bad, pos, how, *steps = scenario.split("_")
        book = make_book("A - Book", 4, 100)
        ScannerWorker(str(db.db_path)).run_scan()
        length = db.get_book(book).duration
        whole = {}
        if bad == "late":
            from fabulor.player import Player
            file_loaded = Player._on_file_loaded

            def after_a_late_sample(self, event):
                if self._pending_local_pos is not None:
                    self._on_time_pos_change("time-pos", 0.2)
                file_loaded(self, event)
            Player._on_file_loaded = after_a_late_sample
        for n in bad.replace("none", "").replace("late", ""):
            path = os.path.join(book, f"0{n}.mp3")
            with open(path, "rb") as fh:
                whole[path] = fh.read()
            size = len(whole[path])
            with open(path, "wb") as fh:
                fh.write(bytes(size))
        book_id = save_position(book, float(pos))
        mw = start()
        config.set_undo_duration(10)
        p = mw.player

        def banner():
            up = mw.status_banner.isVisible() and not mw._banner_sliding_out
            return mw.status_label.text() if up else None

        def moving(seconds=0.6):
            first = p.time_pos
            settle(seconds)
            return (p.time_pos or 0) - (first or 0)

        def state():
            return {"pos": p.time_pos, "file": p._current_vt_index + 1, "open": p._file_open,
                    "paused": bool(p.pause), "wants": mw._wants_playing, "banner": banner(),
                    "seeking": p.is_seeking, "target": p._seek_target,
                    "chapter": mw.current_chapter_label.text(),
                    "bar": mw.progress_slider.value() / 1000 * length,
                    "undo": mw.undo_overlay.isVisible(), "stored": stored(book_id),
                    "counting": mw.session_recorder._session_segment_start is not None}

        def rest():
            def still():
                waiting = mw._waiting_state_for(book_id) is not None or p.is_seeking
                return not waiting and (p.settled or (not p._file_open
                                                      and mw.unreadable_file.dead))
            settle(0.3)
            wait_until(still, 8)
            settle(1.2)

        slides = []
        real_slide = mw._slide_banner_in
        mw._slide_banner_in = lambda: (slides.append(1), real_slide())
        rest()
        log = [["open", state()]]
        if how == "play":
            QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
            rest()
            log.append(["started", state()])
        for step in steps:
            if step == "next":
                QTest.mouseClick(mw.next_button, Qt.LeftButton)
            elif step == "nn":
                mw.handle_next()
                settle(0.05)
                mw.handle_next()
            elif step == "prev":
                QTest.mouseClick(mw.prev_button, Qt.LeftButton)
            elif step.startswith("list"):
                mw._show_chapter_dropdown()
                settle(0.5)
                rows = mw.chapter_list_widget
                rows._activate_item(rows.item(int(step[4:]) - 1))
            elif step.startswith("bar"):
                bar = mw.progress_slider
                x = round(bar.width() * float(step[3:]) / length)
                QTest.mouseClick(bar, Qt.LeftButton, Qt.NoModifier, QPoint(x, bar.height() // 2))
            elif step == "undo":
                mw._perform_undo()
            elif step == "play":
                QTest.mouseClick(mw.play_pause_button, Qt.LeftButton)
            elif step == "fwd":
                mw.handle_forward()
            elif step == "back":
                mw.handle_rewind()
            elif step in ("mend", "fix"):
                for path, data in whole.items():
                    with open(path, "wb") as fh:
                        fh.write(data)
                if step == "fix":
                    read = []
                    mw.scanner.small_scan_result.connect(
                        lambda result: read.extend(result.get("reread", [])))
                    mw.change_check.reread_now([book])
                    wait_until(lambda: book in read, 20)
            elif step == "stop":
                wait_until(lambda: banner() is not None, 20)
            else:
                raise SystemExit(f"no such step: {step}")
            rest()
            s = state()
            s["advanced"] = moving()
            label = mw.status_label
            s["fits"] = (label.fontMetrics().horizontalAdvance(label.text()) <= label.width()
                         and label.height() < 2 * label.fontMetrics().height())
            s["close"] = mw.eof_close_btn.isVisible()
            log.append([step, s])
        with db._get_conn() as conn:
            out["events"] = [r[0] for r in conn.execute("SELECT event_type FROM book_events")]
        out["log"], out["slides"] = log, len(slides)
        mw.close()

    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
