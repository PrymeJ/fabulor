"""Books whose cover picture is damaged, in the REAL MainWindow (real mpv with ao=null, scratch
library). Started by tests/test_realapp_bad_covers.py with HOME and every XDG folder in a temp
directory. Prints one line: RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import io
import json
import os
import struct
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)


def _png(colour):
    from PIL import Image
    buf = io.BytesIO()
    Image.open(io.BytesIO(_jpeg(colour))).save(buf, "PNG")
    return buf.getvalue()


def _jpeg(colour):
    from realapp_driver import cover_jpeg
    return cover_jpeg(colour)


def _huge_png():
    """A few hundred bytes that claim to be 50000 x 50000 pixels."""
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data
                + struct.pack(">I", zlib.crc32(kind + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 50000, 50000, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(1000))) + chunk(b"IEND", b""))


# kind: (cover file in the folder, its bytes, picture inside the MP3)
COVERS = {
    "healthy": ("cover.jpg", lambda: _jpeg("green"), None),
    "noise": ("cover.jpg", lambda: bytes(range(256)) * 200, None),
    "empty": ("cover.jpg", lambda: b"", None),
    "header only": ("cover.jpg", lambda: _jpeg("red")[:200], None),
    "half a jpg": ("cover.jpg", lambda: _jpeg("red")[:len(_jpeg("red")) // 2], None),
    "half a png": ("cover.png", lambda: _png("red")[:len(_png("red")) // 2], None),
    "text": ("cover.png", lambda: b"<html>404 Not Found</html>", None),
    "huge": ("cover.png", _huge_png, None),
    "noise inside the mp3": (None, None, lambda: bytes(range(256)) * 50),
    "noise, good one inside the mp3": ("cover.jpg", lambda: bytes(range(256)) * 200,
                                       lambda: _jpeg("blue")),
}


def main():
    root = sys.argv[1]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "75")), exit=True)
    import locale
    import threading

    errors = []

    def record(kind, value, tb, *_):
        import traceback
        errors.append("".join(traceback.format_exception(kind, value, tb))[-1500:])
    sys.excepthook = record
    threading.excepthook = lambda a: record(a.exc_type, a.exc_value, a.exc_traceback)

    import fabulor.player as player_mod
    real_mpv = player_mod.MPV

    def mpv_without_audio(*args, **kwargs):
        kwargs["ao"] = "null"
        return real_mpv(*args, **kwargs)

    player_mod.MPV = mpv_without_audio
    from fabulor import audio_output
    audio_output.check_output = lambda: audio_output.READY    # whatever this machine has
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from mutagen.id3 import APIC, ID3
    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import colour_of, write_mp3
    db = LibraryDB()
    lib = os.path.join(root, "books")
    paths = {}
    for kind, (name, data, inside) in COVERS.items():
        paths[kind] = d = os.path.join(lib, f"Author - {kind}")
        os.makedirs(d)
        mp3 = os.path.join(d, "01.mp3")
        write_mp3(mp3, 120)
        if inside is not None:
            tags = ID3()
            tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="", data=inside()))
            tags.save(mp3)
        if name is not None:
            with open(os.path.join(d, name), "wb") as fh:
                fh.write(data())
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    out = {"scanned": sorted(k for k, p in paths.items() if db.get_book(p) is not None)}
    ids = {k: db.get_book_id(p) for k, p in paths.items()}
    for path in paths.values():
        db.add_book_tag(path, "t")
    Config().set_last_book_id(ids["healthy"])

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
    from fabulor.ui import library as library_mod
    mw = MainWindow()
    pm = mw.panel_manager
    wait_until(lambda: mw.player.duration and mw._load_pos_known, 15)
    settle(1)

    def quiet():
        return not pm._any_panel_animating() and pm._pending_panel_open is None

    def main_shows():
        if not mw.current_cover_pixmap.isNull():
            return colour_of(mw.current_cover_pixmap) or "other"
        label = mw.cover_art_label
        return "placeholder" if label.isVisible() and not label.pixmap().isNull() else "nothing"

    out["main"], out["detail"] = {}, {}
    for kind, path in paths.items():
        if kind != "healthy":
            mw._on_book_play_requested(path)
        loaded = wait_until(lambda: mw.current_file == path and mw.player.duration
                            and mw._load_pos_known and not mw._switch.in_deadzone and quiet(), 5)
        settle(0.2)
        out["main"][kind] = [loaded, main_shows()]
        pm.open_book_detail({"id": ids[kind], "path": path, "title": kind, "author": "A"})
        wait_until(lambda: pm.book_detail_panel.isVisible() and quiet(), 4)
        panel = pm.book_detail_panel
        out["detail"][kind] = [panel.isVisible(), panel.grab().isNull()]
        pm.hide_all_panels()
        wait_until(lambda: quiet() and not panel.isVisible(), 4)

    pm._open_library_flow()
    wait_until(lambda: mw.library_panel.isVisible() and quiet()
               and not pm._library_entry_animation_pending, 5)
    combo = mw.library_panel.style_combo
    out["views"] = []
    for i in range(combo.count()):
        combo.setCurrentIndex(i)
        settle(0.5)
        out["views"].append([combo.itemText(i), mw.library_panel.grab().isNull()])
    out["library"] = {k: colour_of(library_mod._cover_cache.get(i)) for k, i in ids.items()}
    pm.hide_all_panels()
    wait_until(quiet, 4)
    for name in ("stats", "tags"):
        getattr(pm, f"_open_{name}_flow")()
        wait_until(quiet, 4)
        settle(0.5)
        pm.hide_all_panels()
        wait_until(quiet, 4)

    # Adding a damaged picture by hand, then a good one that breaks on the disk afterwards.
    from PySide6.QtWidgets import QFileDialog
    path = paths["healthy"]
    pm.open_book_detail({"id": ids["healthy"], "path": path, "title": "healthy", "author": "A"})
    wait_until(lambda: pm.book_detail_panel.isVisible() and quiet(), 4)
    cover_panel = pm.book_detail_panel._cover_panel
    told = []
    cover_panel.cover_error.connect(told.append)
    out["added"] = {}
    for kind in ("noise", "empty", "text", "huge"):
        name = COVERS[kind][0]
        QFileDialog.getOpenFileName = staticmethod(
            lambda *a, _p=os.path.join(paths[kind], name), **k: (_p, ""))
        before = len(db.get_covers_for_book(path))
        cover_panel._on_add_cover()
        out["added"][kind] = [told[-1:], len(db.get_covers_for_book(path)) - before]
        told.clear()
    good = os.path.join(root, "good.jpg")
    with open(good, "wb") as fh:
        fh.write(_jpeg("yellow"))
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (good, ""))
    cover_panel._on_add_cover()
    settle(0.2)
    user = [c for c in db.get_covers_for_book(path) if not c["is_locked"]]
    out["good added"] = [told, len(user)]
    db.set_active_cover(path, user[0]["id"])
    pm.hide_all_panels()
    wait_until(quiet, 4)
    out["chosen"] = []
    for damaged in (False, True):
        if damaged:
            with open(user[0]["file_path"], "wb") as fh:
                fh.write(bytes(1000))
        library_mod._cover_cache.clear()
        mw._load_cover_art(path)
        settle(0.2)
        out["chosen"].append(main_shows())

    # A Full scan reads the damaged pictures again.
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    out["rescanned"] = sorted(k for k, p in paths.items() if db.get_visible_books_by_paths([p]))
    out["playing"] = mw.player.instance is not None
    out["errors"] = errors
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
