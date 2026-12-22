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
            open_check.location_reachable = lambda db_, loc: False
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
        out["paused"] = bool(mw.player.pause)
        out["segment_running"] = mw.session_recorder._session_segment_start is not None
        out["time_pos"] = mw.player.time_pos
        out["stored"] = stored(book_id)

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
