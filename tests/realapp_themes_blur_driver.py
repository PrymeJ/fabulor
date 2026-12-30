"""The next-chapter hint, held while Settings' Themes tab is open and a book plays, in the REAL
MainWindow (offscreen, real mpv with ao=null, scratch library, Frosty backdrop). Started by
tests/test_realapp_themes_blur.py with HOME and every XDG folder in a temp directory. Prints
one line: RESULT <json>.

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

CHANGED = 12        # a channel moved by more than this: the hint, not blur or antialiasing noise
MARGIN = 8          # px around the hint also looked at; the time labels start below that


def main():
    root = sys.argv[1]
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

    from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QRect, QTimer
    from PySide6.QtGui import QEnterEvent, QImage
    from PySide6.QtWidgets import QApplication
    app = QApplication([])
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.config import Config
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    from realapp_driver import cover_jpeg, write_mp3

    # Long names: the hint is right-aligned, and a short one lies mostly beside the panel.
    db = LibraryDB()
    lib = os.path.join(root, "books")
    book = os.path.join(lib, "Author - Book")
    os.makedirs(book)
    for n in range(1, 4):
        write_mp3(os.path.join(book, f"0{n} A chapter with quite a long name {n}.mp3"), 300)
    with open(os.path.join(book, "cover.jpg"), "wb") as fh:
        fh.write(cover_jpeg("blue"))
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
    settle(1)
    hint = mw.chapter_preview_label

    def picture():
        return blur._overlay.pixmap().toImage().convertToFormat(QImage.Format.Format_RGB32)

    def hint_rect():
        """The part of the hint under the panel, in the overlay's coordinates: from the
        widgets' real places, not from the code under test."""
        at = QRect(hint.mapTo(mw, QPoint(0, 0)), hint.size())
        overlay = QRect(blur._overlay.mapTo(mw, QPoint(0, 0)), blur._overlay.size())
        panel = QRect(mw.settings_panel.mapTo(mw, QPoint(0, 0)), mw.settings_panel.size())
        return at.intersected(overlay).intersected(panel).translated(-overlay.topLeft())

    def differs(a, b, x, y):
        p, q = a.pixelColor(x, y), b.pixelColor(x, y)
        return max(abs(p.red() - q.red()), abs(p.green() - q.green()),
                   abs(p.blue() - q.blue())) > CHANGED

    def place(before, now):
        """Share of the hint's own area that changed, and the box around every change in it
        and MARGIN pixels around it."""
        r = hint_rect()
        near = r.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN).intersected(now.rect())
        hits = [(x, y) for y in range(near.top(), near.bottom() + 1)
                for x in range(near.left(), near.right() + 1) if differs(before, now, x, y)]
        inside = sum(r.contains(x, y) for x, y in hits)
        xs, ys = [x for x, _ in hits], [y for _, y in hits]
        return {"share": round(inside / (r.width() * r.height()), 3),
                "box": [min(xs), min(ys), max(xs), max(ys)] if hits else None}

    def hold():
        c = mw.next_button.rect().center()
        app.sendEvent(mw.next_button, QEnterEvent(
            QPointF(c), QPointF(mw.next_button.mapTo(mw, c)),
            QPointF(mw.next_button.mapToGlobal(c))))
        assert wait_until(lambda: mw.preview_opacity.opacity() >= 1.0, 3)

    def let_go():
        app.sendEvent(mw.next_button, QEvent(QEvent.Type.Leave))
        assert wait_until(lambda: mw.preview_opacity.opacity() <= 0.0, 3)

    mw.tabs.setCurrentIndex(0)
    pm._open_settings_flow()
    assert wait_until(lambda: mw.settings_panel.isVisible()
                      and not pm._any_panel_animating(), 10)
    assert wait_until(blur._overlay.isVisible, 5)
    mw.player.pause = False
    settle(1)
    out = {"themes_tab": mw.tabs.currentIndex() == 0}
    before = picture()
    start = mw.player.time_pos

    hold()
    settle(0.2)
    held = []
    for _ in range(12):
        held.append(place(before, picture()))
        settle(0.1)
    out["held"] = held
    out["played"] = mw.player.time_pos - start
    r = hint_rect()
    out["hint"] = [r.left(), r.top(), r.right(), r.bottom()]
    out["hint_text"] = hint.text()

    # The picture under the hint, against a real grab of the same moment.
    mw.player.pause = True
    settle(0.3)
    rect = r.translated(blur._overlay.geometry().topLeft())
    drawn = blur._capture(rect).toImage()
    photo = blur._grab_and_blur(rect).toImage()
    out["source_off"] = max(
        abs(getattr(drawn.pixelColor(x, y), c)() - getattr(photo.pixelColor(x, y), c)())
        for y in range(drawn.height()) for x in range(drawn.width())
        for c in ("red", "green", "blue"))
    mw.player.pause = False

    # A full redraw while it is held (what a tab switch or a theme change asks for).
    blur.force_refresh_now()
    out["after_full_redraw"] = place(before, picture())

    let_go()
    settle(0.5)
    out["let_go"] = place(before, picture())
    print("RESULT " + json.dumps(out), flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
