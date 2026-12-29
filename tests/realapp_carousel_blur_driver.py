"""The playing book is removed under an open panel, in the REAL MainWindow (offscreen, real mpv
with ao=null, scratch library, Frosty backdrop). Started by tests/test_realapp_carousel_blur.py,
one process per case, with HOME and every XDG folder in a temp directory. Prints one line:
RESULT <json>.

Not collected by pytest (no test_ prefix).
"""
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, HERE)

SLIDE_AT = 0.5               # share of the panel slide gone when the book is removed


def main():
    case, root = sys.argv[1], sys.argv[2]
    import faulthandler
    faulthandler.dump_traceback_later(int(os.environ.get("REALAPP_STALL_S", "60")), exit=True)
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

    from PIL import Image, ImageDraw
    from PySide6.QtCore import QEventLoop, QPoint, QRect, QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import write_mp3

    # Four covers or fewer stand still; checkerboards make any movement show.
    random.seed(4)
    db = LibraryDB()
    lib = os.path.join(root, "books")
    for i in range(14):
        folder = os.path.join(lib, f"Author {i:02} - Book {i:02}")
        os.makedirs(folder)
        write_mp3(os.path.join(folder, "01.mp3"), 60)
        img = Image.new("RGB", (300, 450))
        draw = ImageDraw.Draw(img)
        for y in range(0, 450, 50):
            for x in range(0, 300, 50):
                draw.rectangle((x, y, x + 50, y + 50),
                               fill=tuple(random.choice((0, 255)) for _ in range(3)))
        img.save(os.path.join(folder, "cover.jpg"))
    book = os.path.join(lib, "Author 00 - Book 00")
    db.add_scan_location(lib)
    ScannerWorker(str(db.db_path)).run_scan()
    config = Config()
    config.set_panel_backdrop("frosty")
    config.set_last_book_id(db.get_book_id(book))

    def wait_until(pred, seconds, step_ms=5):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if pred():
                return True
            loop = QEventLoop()
            QTimer.singleShot(step_ms, loop.quit)
            loop.exec()
        return bool(pred())

    def settle(seconds):
        wait_until(lambda: False, seconds)

    from fabulor.app import MainWindow
    mw = MainWindow()
    pm, blur = mw.panel_manager, mw.panel_manager._transport_bar_blur
    assert wait_until(lambda: mw.isVisible() and mw.player.time_pos is not None, 20)
    settle(1.5)

    def rect(r):
        return None if r is None or r.isEmpty() else list(r.getRect())

    def state():
        """What each blur covers, next to where its panel and the visible controls really are
        (mapped here, not read from the code under test)."""
        chrome = QRect()
        for w in blur._all_tracked_widgets():
            if w.isVisible():
                chrome = chrome.united(QRect(w.mapTo(mw.content_container, QPoint(0, 0)),
                                             w.size()))
        shown = not blur._overlay.isHidden()
        snap = blur._panel_open_snapshot
        return {
            "overlay": rect(blur._overlay.geometry()) if shown else None,
            "overlay_pixmap": list(blur._overlay.pixmap().size().toTuple()) if shown else None,
            "snapshot": list(snap.size().toTuple()) if snap is not None else None,
            "chrome": rect(chrome),
            "radius": mw.blur_effect.blurRadius(),
            "clip": rect(mw.blur_effect.clip_rect()),
            "carousel_x": mw._carousel.x() if mw._carousel else None,
            "carousel_radius": mw._carousel_blur.blurRadius() if mw._carousel else None,
            "carousel_clip": rect(mw._carousel_blur.clip_rect()) if mw._carousel else None,
        }

    def moving_rows():
        """Share of the rows under the panel, across the carousel, that change in half a
        second. A frozen picture over part of it leaves its rows out."""
        c = mw._carousel
        area = QRect(c.mapTo(mw, QPoint(12, 14)).x(), c.mapTo(mw, QPoint(0, 14)).y(),
                     240, c.height() - 28)
        a = mw.grab(area).toImage()
        settle(0.5)
        b = mw.grab(area).toImage()
        moved = sum(any(a.pixel(x, y) != b.pixel(x, y) for x in range(a.width()))
                    for y in range(a.height()))
        return moved / a.height()

    def carousel_settled():
        return mw._carousel is not None and mw._carousel.x() == 0

    def sample(seconds, until=lambda: False):
        seen = []

        def look():
            seen.append(dict(state(), detail=mw.book_detail_panel.isVisible()))
            return until()
        wait_until(look, seconds)
        return seen

    def distinct(seen, *keys):
        return sorted({json.dumps([s[k] for k in keys]) for s in seen})

    def remove():
        mw._mark_book_missing(book)

    out = {}
    if case in ("volume_on", "volume_0"):
        if case == "volume_0":
            mw.volume_slider.setValue(0)
            mw._on_volume_changed(0)
            assert wait_until(lambda: mw.muted_icon_label.isVisible(), 10)
            settle(0.5)
        pm._open_stats_flow()
        settle(2.3)
        out["before"] = state()
        remove()
        settle(1.5)
        out["after"] = state()
        out["moving"] = moving_rows()
    elif case == "tags_sliding_in":
        pm._open_tags_flow()
        anim = mw.tags_panel_animation
        assert wait_until(lambda: anim.currentTime() >= anim.duration() * SLIDE_AT, 5, 1)
        out["hit"] = anim.state() == anim.State.Running
        remove()
        seen = sample(3, lambda: anim.state() != anim.State.Running)[:-1]
        out["while_sliding"] = distinct(seen, "clip", "carousel_clip")
        settle(2)
        out["after"] = state()
    elif case == "stats_sliding_out":
        pm._open_stats_flow()
        settle(2.3)
        pm._close_stats_flow()
        anim = mw.stats_panel_animation
        assert wait_until(lambda: anim.currentTime() >= anim.duration() * SLIDE_AT, 5, 1)
        out["hit"] = anim.state() == anim.State.Running
        remove()
        out["seen"] = distinct(sample(1), "clip", "carousel_clip")
        out["after"] = state()
    elif case == "detail_exclude":
        pm._open_stats_flow()
        settle(2.3)
        out["before"] = state()
        pm.open_book_detail({"path": book, "title": "Book 00", "author": "Author 00"})
        settle(1)
        db.set_book_excluded(book, True)
        mw._on_book_detail_removed()
        out["carousel_in"] = wait_until(carousel_settled, 5)
        settle(0.5)
        pm._close_book_detail_flow()
        seen = sample(2)
        out["samples_during_slide"] = sum(s["detail"] for s in seen)
        out["samples_after"] = sum(not s["detail"] for s in seen)
        out["seen"] = distinct(seen, "radius", "carousel_radius", "clip", "carousel_clip")
        out["after"] = state()
        out["moving"] = moving_rows()
    out["unloaded"] = mw.current_file == ""
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
