"""What holds the app's memory: the REAL MainWindow on a scratch copy of the library and settings,
offscreen and silent, opening six books. The real database and settings are only read.

    python tools/memory_probe.py                       as the app is
    python tools/memory_probe.py --before              as it was until 2027-01-01: mpv's own limits, no trim
    python tools/memory_probe.py --covers              also warm every cover and scroll every view

"live" and "big" are what the C library has handed out, "kept free" what was freed but not given
back to the system. Linux (glibc) only. review/Report_270101_memory_use.md has the results.
"""
import ctypes
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def outer():
    """Copy the database and settings into a scratch home and run again in there."""
    with tempfile.TemporaryDirectory(dir=os.path.expanduser("~/.cache")) as root:
        env = dict(os.environ, HOME=root, QT_QPA_PLATFORM="offscreen", MEMORY_PROBE="1")
        for name in ("config", "data", "cache", "state"):
            os.makedirs(os.path.join(root, name))
            env[f"XDG_{name.upper()}_HOME"] = os.path.join(root, name)
        for sub in ("config/Fabulor", "data/fabulor"):
            os.makedirs(os.path.join(root, sub))
        real = sqlite3.connect("file:" + os.path.expanduser(
            "~/.local/share/fabulor/library.db") + "?mode=ro", uri=True)
        copy = sqlite3.connect(os.path.join(root, "data/fabulor/library.db"))
        real.backup(copy)
        copy.close()
        shutil.copy(os.path.expanduser("~/.config/Fabulor/Fabulor.conf"),
                    os.path.join(root, "config/Fabulor"))
        err = os.path.join(root, "err")
        with open(err, "w") as fh:
            code = subprocess.run([sys.executable, *sys.argv], env=env, stderr=fh).returncode
        if code:
            with open(err) as fh:
                print(fh.read()[-2000:])


class MallInfo(ctypes.Structure):
    _fields_ = [(n, ctypes.c_size_t) for n in (
        "arena ordblks smblks hblks hblkhd usmblks fsmblks uordblks fordblks keepcost").split()]


def inner():
    sys.path.insert(0, os.path.join(ROOT, "src"))
    libc = ctypes.CDLL("libc.so.6")
    libc.mallinfo2.restype = MallInfo
    started = time.monotonic()

    def show(name, extra=""):
        m = libc.mallinfo2()
        with open("/proc/self/status") as fh:
            anon = next(int(line.split()[1]) * 1024 for line in fh if line.startswith("RssAnon"))
        print(f"{time.monotonic() - started:5.1f}s {name:26} in memory {anon / 1e6:5.0f} MB  "
              f"live {m.uordblks / 1e6:5.0f} + big {m.hblkhd / 1e6:4.0f}  "
              f"kept free {m.fordblks / 1e6:5.0f}  {extra}", flush=True)

    import locale

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV
    player_mod.MPV = lambda *a, **k: real_mpv(*a, **{**k, "ao": "null"})
    from fabulor import audio_output, memory_trim
    if "--before" in sys.argv:
        player_mod._READ_AHEAD_BYTES = 150 * 1024 * 1024
        player_mod._KEEP_BEHIND_BYTES = 50 * 1024 * 1024
        memory_trim.find_malloc_trim = lambda: None
    audio_output.check_output = lambda: audio_output.READY
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    def settle(seconds, until=lambda: False):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not until():
            loop = QEventLoop()
            QTimer.singleShot(20, loop.quit)
            loop.exec()

    from fabulor.app import MainWindow
    from fabulor.ui import library as library_mod
    mw = MainWindow()
    show("window made")
    mw.show()
    settle(3)
    show("last book open")
    player, panel = mw.player, mw.library_panel

    real_trim, trims = mw.memory_trim._trim, []

    def timed_trim(keep):
        t = time.perf_counter()
        real_trim(keep)
        trims.append(f"{(time.perf_counter() - t) * 1000:.0f} ms")

    if real_trim is not None:
        mw.memory_trim._trim = timed_trim

    random.seed(2)
    books = [b for b in mw.db.get_all_books() if b.duration and os.path.isdir(b.path)]
    panel._preload_paused = lambda: True
    for book in random.sample(books, min(6, len(books))):
        opened = time.monotonic()
        mw._on_book_play_requested(book.path)
        settle(6, lambda: mw.current_file == book.path and player.duration
               and mw._load_pos_known and not mw._switch.in_deadzone)
        settle(0.5)
        for part in (0.3, 0.6, 0.1):
            if player.duration:
                player.seek_async(player.duration * part)
            settle(0.6)
        settle(8 - (time.monotonic() - opened))      # the app's own trim has run by then
        held = (player.instance.demuxer_cache_state or {}).get("total-bytes", 0)
        show("another book", f"mpv holds {held / 1e6:.0f} MB, trims {trims}")
        trims.clear()

    if "--covers" in sys.argv:
        def pictures(cache):
            size = sum(p.width() * p.height() * 4 for p in cache.values()) / 1e6
            return f"{len(cache)} = {size:.0f} MB"

        def covers():
            return (f"covers {pictures(library_mod._cover_cache)}, "
                    f"scaled {pictures(panel._delegate._sized_cover_cache)}")
        del panel._preload_paused
        panel.start_idle_preload()
        settle(40, lambda: not panel._preload_queue and not panel._active_workers)
        show("covers warmed", covers())
        mw.panel_manager._open_library_flow()
        settle(1.5)
        for i in range(panel.style_combo.count()):
            panel.style_combo.setCurrentIndex(i)
            settle(0.3)
            bar = panel._list_view.verticalScrollBar()
            for value in range(0, bar.maximum() + 1, max(1, panel._list_view.height())):
                bar.setValue(value)
                app.processEvents()
        show("every view scrolled", covers())
    os._exit(0)


if __name__ == "__main__":
    inner() if os.environ.get("MEMORY_PROBE") else outer()
