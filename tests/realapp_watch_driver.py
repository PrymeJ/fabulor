"""Round J: how long a book changed on disk takes to reach the screen or the database, with
the passes turned off, so only the folder watch can find it. The REAL MainWindow, offscreen,
real mpv (ao=null). Prints one line: RESULT <json> with the seconds of every case.

Two modes:
- ``synthetic N ROOT [k]``: a scratch library of N one-file books under ROOT (HOME and the
  XDG folders must already point into ROOT: tests/test_realapp_watch.py does that). With
  ``k``, round K's cases instead of round J's (a second write while the first settles or is
  re-read, a leftover temporary file), all with only the main window showing;
- ``library LOC``: the database and config in the scratch HOME are a COPY of Pryme's (see
  tools/watch_latency.sh); LOC is a scratch folder holding copied book folders. LOC is added
  as a location and scanned, its books are the only ones edited (every write is checked to
  be under LOC), and the real books are only watched.

Each case is run twice: the book's files replaced (written beside it under a hidden temp
name, renamed over) and edited in place (mutagen's save). The clock starts when the last
write has ended (the rename returned, the save returned, the file was closed).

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

AUDIO = (".mp3", ".m4b", ".m4a", ".flac")
LIMIT_S = 6.0
WAIT_S = 20.0                 # a case gives up after this (and fails the limit)
SLOW_S = 10.0                 # the slow write's length
HOLD_S = 4.0                  # round K: a re-read held between reading and writing


def audio_files(folder):
    return sorted(os.path.join(folder, n) for n in os.listdir(folder)
                  if n.lower().endswith(AUDIO) and not n.startswith("."))


def main():
    mode = sys.argv[1]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "1500")),
                                      exit=True)
    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has

    # The passes off: only the watch can find a change (the launch pass is a pass too).
    from fabulor.library.change_check import ChangeCheck
    ChangeCheck.start_passes = lambda self: None
    ChangeCheck.start_launch_pass = lambda self: None
    round_k = mode == "synthetic" and sys.argv[4:5] == ["k"]
    # Round K: settles counted per folder, and one re-read held after reading its files and
    # before writing them (hold_reread names the folder), so a save can land in between.
    settles = {}
    real_settle = ChangeCheck._settle_then_reread

    def counting_settle(self, path):
        if path not in self._settling:
            settles[path] = settles.get(path, 0) + 1
        return real_settle(self, path)
    ChangeCheck._settle_then_reread = counting_settle
    import threading as _threading

    from fabulor.library.scanner import ScannerWorker as _SW
    hold_reread = {"path": None, "started": _threading.Event()}
    real_extract = _SW._extract

    def holding_extract(self, db_, book_dirs, known_paths, reread):
        result = real_extract(self, db_, book_dirs, known_paths, reread)
        target = hold_reread["path"]
        if target and target in {str(d) for d in book_dirs} and target in reread:
            hold_reread["path"] = None
            hold_reread["started"].set()
            time.sleep(HOLD_S)
        return result
    _SW._extract = holding_extract

    from fabulor.logger_setup import setup_logging
    setup_logging()
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")
    import mutagen

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from realapp_driver import write_mp3

    db = LibraryDB()
    config = Config()
    out = {"mode": mode, "cases": {}}

    def wait_until(pred, seconds, step_ms=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            loop = QEventLoop()
            QTimer.singleShot(step_ms, loop.quit)
            loop.exec()
            if pred():
                return True
        return pred()

    def settle(seconds):
        wait_until(lambda: False, seconds)

    # --- the library ----------------------------------------------------------------------
    if mode == "synthetic":
        n, root = int(sys.argv[2]), sys.argv[3]
        allowed = os.path.join(root, "books")
        os.makedirs(allowed)
        db.add_scan_location(allowed)
        from mutagen.id3 import ID3, TIT2, TPE1
        for i in range(n):
            d = os.path.join(allowed, f"Writer {i:05} - Book {i:05}")
            os.makedirs(d)
            f = os.path.join(d, "01.mp3")
            write_mp3(f, 1)
            tags = ID3()
            tags.add(TIT2(encoding=3, text=f"Book {i:05}"))
            tags.add(TPE1(encoding=3, text=f"Writer {i:05}"))
            tags.save(f)
    else:
        allowed = os.path.abspath(sys.argv[2])
        if not os.environ.get("PROBE_SCRATCH") or \
                not os.environ.get("HOME", "").startswith(os.environ["PROBE_SCRATCH"]):
            raise SystemExit("library mode needs the scratch HOME (tools/watch_latency.sh)")
        if allowed not in db.get_scan_locations():
            db.add_scan_location(allowed)
        # No delete outside the scratch folders, from any module: the database copy holds
        # cover paths into the real thumbnail cache.
        okdirs = (os.environ["PROBE_SCRATCH"], allowed)
        real_remove, real_unlink = os.remove, os.unlink

        def _check(path):
            p = os.path.abspath(os.fspath(path))
            if not p.startswith(okdirs):
                raise PermissionError(f"refused to delete {p}")

        def _remove(path, *a, **k):
            _check(path)
            return real_remove(path, *a, **k)

        def _unlink(path, *a, **k):
            _check(path)
            return real_unlink(path, *a, **k)
        os.remove, os.unlink = _remove, _unlink
    from fabulor.library.scanner import ScannerWorker
    t0 = time.monotonic()
    ScannerWorker(str(db.db_path)).run_scan()
    out["scan_s"] = round(time.monotonic() - t0, 1)
    prefix = allowed.rstrip(os.sep) + os.sep
    def taggable(folder):
        fs = audio_files(folder)
        return bool(fs) and all(mutagen.File(f, easy=True) is not None for f in fs)
    subjects = sorted(r["path"] for r in db.get_fingerprint_rows(locations=[allowed])
                      if taggable(r["path"]))
    out["books_total"] = len(db.get_fingerprint_rows())
    out["subjects"] = len(subjects)
    loaded = subjects[0]
    pool = subjects[1:]

    def check_ours(path):
        p = os.path.abspath(path)
        if not p.startswith(prefix):
            raise PermissionError(f"refused to write outside the scratch location: {p}")

    # The loaded book (another book than the changed ones), restored at launch, paused.
    book_id = db.get_book_id(loaded)
    config.set_last_position(book_id, 1.0)
    db.update_progress(loaded, 1.0)
    config.set_last_book_id(book_id)

    # --- the edits ------------------------------------------------------------------------
    counter = [0]

    def new_title():
        counter[0] += 1
        return f"Watched Title {counter[0]:03}"

    def tag_copy(src, dst, title):
        """``src`` copied to ``dst`` with its title and album set to ``title``."""
        shutil.copyfile(src, dst)
        retitle(dst, title)

    def retitle(path, title):
        m = mutagen.File(path, easy=True)
        if m.tags is None:
            m.add_tags()
        m["title"] = [title]
        m["album"] = [title]
        m.save()

    def edit(folder, how, title, slow=False):
        """Every audio file of the book gets ``title``. Returns when the last write ended."""
        for f in audio_files(folder):
            check_ours(f)
            d, name = os.path.split(f)
            stem, ext = os.path.splitext(name)
            tmp = os.path.join(d, f".{stem}.tmp{ext}")     # hidden; mutagen needs the ext
            if how == "replace":
                if slow:
                    side = os.path.join(scratch_tmp, name)
                    tag_copy(f, side, title)
                    data = open(side, "rb").read()
                    os.unlink(side)
                    _slow_write(tmp, data, truncate=False)
                else:
                    tag_copy(f, tmp, title)
                os.replace(tmp, f)
            else:
                if slow:
                    side = os.path.join(scratch_tmp, name)
                    tag_copy(f, side, title)
                    data = open(side, "rb").read()
                    os.unlink(side)
                    _slow_write(f, data, truncate=True)
                else:
                    retitle(f, title)
        return time.monotonic()

    def _slow_write(path, data, truncate):
        """``data`` into ``path`` over SLOW_S, in ten pieces; closed at the end."""
        check_ours(path)
        parts = 10
        step = max(1, -(-len(data) // parts))
        with open(path, "r+b" if truncate else "wb") as fh:
            for i in range(parts):
                fh.write(data[i * step:(i + 1) * step])
                fh.flush()
                os.fsync(fh.fileno())
                time.sleep(SLOW_S / parts)
            fh.truncate()

    scratch_tmp = os.path.join(os.environ.get("XDG_CACHE_HOME", "/tmp"), "watch_side")
    os.makedirs(scratch_tmp, exist_ok=True)

    # --- the app --------------------------------------------------------------------------
    from fabulor.app import MainWindow
    mw = MainWindow()
    mw.launch_scans = []
    mw.scanner.small_scan_finished.connect(lambda *a: mw.launch_scans.append(a))
    ok = wait_until(lambda: mw.launch_scans and not mw._launch_scan_active, 60)
    w = mw.book_watcher
    expected = len(db.get_fingerprint_rows(locations=db.get_scan_locations()))
    t0 = time.monotonic()
    out["watching"] = wait_until(lambda: w.resyncs >= 1 and w.watched_count() >= expected, 60)
    out["watch_start_s"] = round(time.monotonic() - t0, 2)
    out["watched"] = w.watched_count()
    out["launch_scan"] = ok
    out["loaded_ok"] = wait_until(lambda: mw.current_file == loaded, 15)
    pm, lp, bd = mw.panel_manager, mw.library_panel, mw.book_detail_panel
    settle(1.0)

    def close_panels():
        pm.hide_all_panels()
        wait_until(lambda: not pm.is_any_panel_visible() and not pm.is_any_panel_animating()
                   and not lp.isVisible(), 5)
        settle(0.3)

    def db_title(path):
        b = db.get_book(path)
        return b.title if b else None

    picks = iter(range(10 ** 6))

    def pick():
        return pool[next(picks) % len(pool)]

    def run(case, how, setup, shown, slow=False, locked=False):
        """One case: ``setup(book)`` opens what the case needs, the book is edited, and the
        time until it is in the database and ``shown(book, title)`` is recorded. A locked
        book's title stays: its database time is when the notice's file value landed."""
        book = pick()
        setup(book)
        title = new_title()
        end = edit(book, how, title, slow=slow)
        if locked:
            in_db_now = lambda: db.get_file_values(book).get("title") == title   # noqa: E731
        else:
            in_db_now = lambda: db_title(book) == title                         # noqa: E731
        got_db = wait_until(in_db_now, WAIT_S, 10)
        t_db = time.monotonic() - end
        got = got_db and wait_until(lambda: shown(book, title), WAIT_S, 10)
        t_shown = time.monotonic() - end
        out["cases"][f"{case}|{how}"] = {
            "db_s": round(t_db, 2) if got_db else None,
            "shown_s": round(t_shown, 2) if got else None}
        close_panels()
        if locked:
            db.set_metadata_locks(book, False)

    def nothing(book):
        pass

    def in_db(book, title):
        return True

    def detail(book, lock=False):
        if lock:
            db.set_metadata_locks(book, True)
        pm.open_book_detail({"path": book}, tab="stats", context="library")
        wait_until(lambda: bd.isVisible() and not pm.is_any_panel_animating(), 5)
        settle(0.5)

    def detail_title(book, title):
        return bd._title_label.text() == title

    def notice_shown(book, title):
        return bd._file_notice.isVisible()

    def library(book, in_view):
        if lp.sort_combo.findData("Title") >= 0:
            lp.sort_combo.setCurrentIndex(lp.sort_combo.findData("Title"))
        pm._open_library_flow()
        wait_until(lambda: lp.isVisible() and not lp._is_animating, 5)
        settle(0.3)
        view, model = lp._list_view, lp._book_model
        rows = list(model._filtered)
        row = next(i for i, b in enumerate(rows) if b.path == book)
        if in_view:
            view.scrollTo(model.index(row, 0))
        else:
            # Far off screen: the view at the other end of the list.
            far = 0 if row > len(rows) // 2 else len(rows) - 1
            view.scrollTo(model.index(far, 0))
        settle(0.3)

    def row_title(book, title):
        model = lp._book_model
        return any(b.path == book and b.title == title for b in model._filtered)

    def stats(book):
        pm._open_stats_flow()
        wait_until(lambda: mw.stats_panel.isVisible() and not pm.is_any_panel_animating(), 5)
        settle(0.5)

    def thumb_bytes(book):
        b = db.get_book(book)
        try:
            with open(b.cover_path, "rb") as fh:
                return fh.read()
        except (OSError, TypeError, AttributeError):
            return None

    def write_cover(book, rgb):
        from PIL import Image
        path = os.path.join(book, "cover.jpg")
        check_ours(path)
        Image.new("RGB", (300, 300), rgb).save(path, "JPEG")
        return time.monotonic()

    def record(case, end, ok_now):
        got = wait_until(ok_now, WAIT_S, 10)
        out["cases"][case] = {"db_s": round(time.monotonic() - end, 2) if got else None,
                              "shown_s": None}

    if round_k:
        for how in ("inplace", "replace"):
            # A second save 0.5, 1, 1.5 or 2 s after the first.
            for gap in (0.5, 1.0, 1.5, 2.0):
                book = pick()
                edit(book, how, new_title())
                settle(gap)            # the app runs meanwhile, as with a save from outside
                title = new_title()
                end = edit(book, how, title)
                record(f"second_save_{gap}s|{how}", end, lambda: db_title(book) == title)
                settle(0.5)
        # Tags saved, then a cover written 1 or 1.5 s later.
        for i, gap in enumerate((1.0, 1.5)):
            book = pick()
            before = thumb_bytes(book)
            title = new_title()
            edit(book, "inplace", title)
            settle(gap)            # the app runs meanwhile, as with a save from outside
            end = write_cover(book, (200, 40 * i, 90))
            record(f"tags_then_cover_{gap}s", end,
                   lambda: db_title(book) == title and thumb_bytes(book) not in (None, before))
            settle(0.5)
        # A save while that book is being re-read: its re-read held for HOLD_S after reading
        # its files, the second save made during the hold.
        for how in ("inplace", "replace"):
            book = pick()
            hold_reread["path"], hold_reread["started"] = book, _threading.Event()
            edit(book, how, new_title())
            started = wait_until(hold_reread["started"].is_set, WAIT_S, 10)
            settle(0.5)
            title = new_title()
            end = edit(book, how, title)
            record(f"save_during_reread|{how}", end, lambda: db_title(book) == title)
            out["cases"][f"save_during_reread|{how}"]["held"] = started
            hold_reread["path"] = None
            settle(0.5)
        # A leftover temporary file (older than the abandoned limit): no hold-up.
        from fabulor.library.scanner import ABANDONED_TEMP_S
        book = pick()
        left = os.path.join(book, ".01.mp3.tmp")
        check_ours(left)
        with open(left, "wb") as fh:
            fh.write(b"x" * 1000)
        old = time.time() - ABANDONED_TEMP_S - 60
        os.utime(left, (old, old))
        settle(1.0)
        title = new_title()
        end = edit(book, "inplace", title)
        record("leftover_temp_file", end, lambda: db_title(book) == title)
        os.unlink(left)
        settle(0.5)
        # A temporary file still being written: not held, so checked again every 10 s,
        # not every 2 s. Counted over 25 s, then the file goes and the book is read.
        book = pick()
        fresh = os.path.join(book, ".01.mp3.tmp")
        check_ours(fresh)
        with open(fresh, "wb") as fh:
            fh.write(b"x" * 1000)
        title = new_title()
        settles.pop(book, None)
        edit(book, "inplace", title)
        settle(25.0)
        n_settles = settles.get(book, 0)
        early = db_title(book) == title
        os.unlink(fresh)
        end = time.monotonic()
        got = wait_until(lambda: db_title(book) == title, 30, 20)
        out["cases"]["fresh_temp_file"] = {
            "db_s": None, "shown_s": None, "settles_in_25s": n_settles,
            "read_while_temp": early,
            "after_temp_gone_s": round(time.monotonic() - end, 2) if got else None}
        out["limit_s"] = LIMIT_S
        out["reported"] = w.reported
        print("RESULT " + json.dumps(out), flush=True)
        mw.close()
        settle(0.5)
        os._exit(0)

    # The far-off-screen book: at one end of the title order, the view at the other.
    for how in ("replace", "inplace"):
        run("detail_unlocked", how, detail, detail_title)
        run("detail_locked", how, lambda b: detail(b, lock=True), notice_shown, locked=True)
        run("library_in_view", how, lambda b: library(b, True), row_title)
        run("library_off_screen", how, lambda b: library(b, False), in_db)
        run("library_closed", how, nothing, in_db)
        run("stats_open", how, stats, in_db)
        run("slow_write_10s", how, nothing, in_db, slow=True)
        # 30 books at once (fewer in a smaller library), the Library closed.
        many = pool[:30]
        titles = {}
        for b in many:
            titles[b] = new_title()
            end = edit(b, how, titles[b])
        done = wait_until(lambda: all(db_title(b) == t for b, t in titles.items()), 30, 20)
        out["cases"][f"many_{len(many)}|{how}"] = {
            "db_s": round(time.monotonic() - end, 2) if done else None, "shown_s": None,
            "missing": [b[len(prefix):] for b, t in titles.items() if db_title(b) != t]}
        settle(1.0)

    out["limit_s"] = LIMIT_S
    out["reported"] = w.reported
    print("RESULT " + json.dumps(out), flush=True)
    mw.close()
    settle(0.5)
    os._exit(0)


if __name__ == "__main__":
    main()
