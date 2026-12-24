"""Look-only preview of Book Detail's file-details notice (review/Plan_261224_locked_field_notice.md),
on a scratch library. Never Pryme's real one: HOME and every XDG folder point into the scratch
folder before Fabulor is imported, and the database and settings paths are checked before
anything is written.

    source fabulorenv/bin/activate && python tools/preview_file_notice.py

The scratch folder (/tmp/fabulor-notice-preview) is rebuilt on every run. The file values come
from this script, not the database: no database or scanner change is involved. "Use file's"
writes the values into the scratch library with the existing save, so the Library shows them.
"""
import os
import shutil
import sys
import tempfile

SCRATCH = os.path.join(tempfile.gettempdir(), "fabulor-notice-preview")
MARKER = os.path.join(SCRATCH, ".fabulor-notice-preview")

if os.path.exists(SCRATCH):
    if not os.path.exists(MARKER):
        sys.exit(f"{SCRATCH} exists but isn't this preview's folder; not touching it.")
    shutil.rmtree(SCRATCH)
os.makedirs(SCRATCH)
open(MARKER, "w").close()
for _name in ("config", "data", "cache", "state"):
    os.makedirs(os.path.join(SCRATCH, _name))
    os.environ[f"XDG_{_name.upper()}_HOME"] = os.path.join(SCRATCH, _name)
os.makedirs(os.path.join(SCRATCH, "home"))
os.environ["HOME"] = os.path.join(SCRATCH, "home")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, ROOT)

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)      # 128 kbps 44.1 kHz, ~26.1 ms
LONG = "The Hitchhiker's Guide to the Galaxy: The Original Radio Scripts, Volume 1"

# Each book: folder, the file's tags, Pryme's locked values (None: same as the file's), tags,
# and whether its notice waits from the start ("arrives": comes while its Book Detail is open).
BOOKS = [
    ("Douglas Adams - Radio Scripts",
     {"title": LONG[:-1] + "2", "author": "Douglas Adams", "narrator": "Simon Jones",
      "year": "1985"},
     {"title": LONG}, ["radio", "comedy"], "waiting"),
    ("Frank Herbert - Dune Messiah",
     {"title": "Dune Messiah", "author": "Frank Herbert", "narrator": "Scott Brick",
      "year": "1969"},
     {"title": "Dune: Messiah (Book Two)", "author": "F. Herbert", "narrator": "Simon Vance",
      "year": "1970"}, ["science fiction"], "waiting"),
    ("Ursula K. Le Guin - The Left Hand of Darkness",
     {"title": "The Left Hand of Darkness", "author": "Ursula K. Le Guin",
      "narrator": "George Guidall", "year": "1969"},
     {"narrator": "Alan Cumming"},
     ["science fiction", "classics", "gender", "winter", "hainish"], "waiting"),
    ("Italo Calvino - Invisible Cities",
     {"title": "Invisible Cities", "author": "Italo Calvino", "narrator": "John Lee",
      "year": "1972"},
     {"year": "1974"}, [], "waiting"),
    ("Arrives While Open - The Notice Fades In",
     {"title": "The Notice Fades In", "author": "Arrives While Open", "narrator": "",
      "year": "2001"},
     {}, ["demo"], "arrives"),
]
# The "arrives" book: 4 s after its Book Detail opens, then newer values 8 s after that.
ARRIVAL = [(4000, {"title": "The Notice Fades In, Revised"}),
           (12000, {"title": "The Notice Fades In, Revised Again", "year": "2002"})]


def write_book(folder, tags):
    from mutagen.id3 import ID3, TCOM, TDRC, TIT2, TPE1
    os.makedirs(folder)
    path = os.path.join(folder, "01.mp3")
    with open(path, "wb") as fh:
        fh.write(FRAME * int(90 / 0.026122))
    id3 = ID3()
    id3.add(TIT2(encoding=3, text=tags["title"]))
    id3.add(TPE1(encoding=3, text=tags["author"]))
    if tags["narrator"]:
        id3.add(TCOM(encoding=3, text=tags["narrator"]))
    id3.add(TDRC(encoding=3, text=tags["year"]))
    id3.save(path)


def main():
    import locale

    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtGui import QFont, QFontDatabase
    from PySide6.QtWidgets import QApplication

    from fabulor.logger_setup import setup_logging
    setup_logging()
    app = QApplication(sys.argv)
    from fabulor.ui.no_focus_rect_style import NoFocusRectStyle
    app.setStyle(NoFocusRectStyle(app.style()))
    fonts = os.path.join(ROOT, "src", "fabulor", "assets", "fonts")
    fid = QFontDatabase.addApplicationFont(os.path.join(fonts, "OpenSans-CondensedRegular.ttf"))
    if fid != -1:
        fams = QFontDatabase.applicationFontFamilies(fid)
        target = next((f for f in fams if "Condensed" in f), fams[0] if fams else None)
        if target:
            app.setFont(QFont(target, 11))
    from fabulor.ui.cover_placeholder_layout import PLACEHOLDER_FONT_FILES
    for fn in PLACEHOLDER_FONT_FILES:
        QFontDatabase.addApplicationFont(os.path.join(fonts, fn))
    locale.setlocale(locale.LC_NUMERIC, "C")

    from fabulor.db import LibraryDB
    from fabulor.library.scanner import ScannerWorker
    db = LibraryDB()
    settings = QSettings("Fabulor", "Fabulor").fileName()
    for what, path in (("database", str(db.db_path)), ("settings", settings)):
        if not os.path.realpath(path).startswith(os.path.realpath(SCRATCH)):
            sys.exit(f"The {what} would be at {path}, outside {SCRATCH}: stopping.")

    lib = os.path.join(SCRATCH, "books")
    os.makedirs(lib)
    db.add_scan_location(lib)
    for folder, tags, _mine, _t, _when in BOOKS:
        write_book(os.path.join(lib, folder), tags)
    ScannerWorker(str(db.db_path)).run_scan()

    provider_values = {}
    arrives = None
    for folder, tags, mine, book_tags, when in BOOKS:
        path = os.path.join(lib, folder)
        merged = {**tags, **mine}
        db.update_book_metadata(path, merged["title"], merged["author"], merged["narrator"],
                                merged["year"])
        db.set_metadata_locks(path, **{f: f in mine for f in ("title", "author", "narrator",
                                                               "year")})
        for t in book_tags:
            db.add_book_tag(path, t)
        if when == "waiting":
            provider_values[path] = dict(tags)
        else:
            arrives = path

    from fabulor.app import MainWindow
    mw = MainWindow()
    bdp = mw.book_detail_panel
    bdp.file_details_provider = lambda path: provider_values.get(path)

    def used(path, values):
        """Saved with the existing save, as an inline edit does; only those locks go."""
        book = db.get_book_dict(path)
        merged = {"title": book["title"], "author": book["author"],
                  "narrator": book["narrator"] or "",
                  "year": str(book["year"]) if book["year"] is not None else ""}
        merged.update(values)
        db.update_book_metadata(path, merged["title"], merged["author"], merged["narrator"],
                                merged["year"])
        locks = db.get_metadata_locks(path)
        locks.update({f: False for f in values})
        db.set_metadata_locks(path, **locks)
        provider_values.pop(path, None)
        from fabulor.db import parse_year
        bdp.metadata_saved.emit(book["id"], merged["title"], merged["author"],
                                merged["narrator"], parse_year(merged["year"]))

    bdp.file_details_used.connect(used)
    bdp.file_details_kept.connect(lambda path: provider_values.pop(path, None))

    # The arriving notice: armed each time the "arrives" book's Book Detail opens.
    state = {"open": False, "timers": []}

    def watch():
        is_open = bdp.isVisible() and bdp._book_path == arrives
        if is_open and not state["open"]:
            provider_values.pop(arrives, None)
            base = {"title": "The Notice Fades In", "author": "Arrives While Open",
                    "narrator": "", "year": "2001"}
            for delay, change in ARRIVAL:
                t = QTimer(bdp)
                t.setSingleShot(True)

                def fire(change=change):
                    if bdp.isVisible() and bdp._book_path == arrives:
                        provider_values[arrives] = {**base, **change}
                        bdp.notify_file_details(arrives)
                t.timeout.connect(fire)
                t.start(delay)
                state["timers"].append(t)
        if not is_open and state["open"]:
            for t in state["timers"]:
                t.stop()
            state["timers"] = []
        state["open"] = is_open

    poll = QTimer(app)
    poll.timeout.connect(watch)
    poll.start(100)

    print(f"Scratch library: {lib}")
    print("Open the Library, then right-click a book for its Book Detail:")
    print("  Radio Scripts       one letter differs near the end of a long title")
    print("  Dune Messiah        all four fields differ")
    print("  Left Hand of D.     two rows of tags; the narrator differs")
    print("  Invisible Cities    no tags; the year differs")
    print("  The Notice Fades In no notice at first: one fades in 4 s after opening,")
    print("                      newer values 8 s later")
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
