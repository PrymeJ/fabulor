"""Hidden names (Pryme, 2026-12-23): a name starting with '.' is hidden. A hidden file is
never book audio, cover art or a cue file; a hidden folder directly inside a location is
never a book. Names starting with '_' are not hidden. The "finished copying" snapshot still
counts hidden files, so an rsync copy (hidden temporary names) still waits.

Why it matters: macOS leaves "._01.mp3" partners beside the real files on NTFS, exFAT and
USB drives. Before this, a book with them was kept pending as unreadable (10 minutes), and
a ".Trash-1000" folder holding an MP3 was added as a book.

Real extraction (real MP3 frames), through the full and the small scan."""
import os
import shutil

from fabulor.library.open_check import OK, check_inputs

from test_content_sig import APPLEDOUBLE
from test_scanner_relink import _write_mp3
from test_small_scan import _library, _small
from test_small_scan_snapshot import _new_folder, _results

from fabulor.library.scanner import ScannerWorker


def _small_scan(db):
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    return got[0]


def _partners(d):
    for f in list(d.iterdir()):
        if f.suffix == ".mp3":
            (d / f"._{f.name}").write_bytes(APPLEDOUBLE)


def test_a_multi_file_book_with_macos_partners_goes_in_at_once(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Copied From A Mac", ("01.mp3", "02.mp3"))
    _partners(d)
    got = _small_scan(db)
    assert got["inserted"] == [str(d)] and got["pending"] == [] and got["unsettled"] == []
    files = [r["file_path"] for r in db.get_book_files(str(d))]
    assert files == [str(d / "01.mp3"), str(d / "02.mp3")]
    assert abs(db.get_book(str(d)).duration - 80) < 2
    assert check_inputs({"location": None, "recorded": None, "files": files}, str(d)) == OK


def test_a_single_file_book_with_a_macos_partner_goes_in_at_once(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Single From A Mac")
    _partners(d)
    got = _small_scan(db)
    assert got["inserted"] == [str(d)] and got["pending"] == []
    assert db.get_book_files(str(d)) == [], "one audio file: a single-file book"
    assert abs(db.get_book(str(d)).duration - 40) < 2


def test_a_hidden_folder_is_never_a_book(tmp_path):
    db, loc, _ = _library(tmp_path)
    trash = _new_folder(loc, ".Trash-1000")
    got = _small_scan(db)
    assert str(trash) not in got["inserted"] + got["pending"] + got["unsettled"]
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    assert db.get_book(str(trash)) is None


def test_a_folder_starting_with_an_underscore_is_a_book(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "_Drafts")
    got = _small_scan(db)
    assert got["inserted"] == [str(d)]
    e = _new_folder(loc, "_Full Scan")
    ScannerWorker(str(db.db_path)).run_scan()
    assert db.get_book(str(e)) is not None


def test_an_rsync_copy_still_waits(tmp_path):
    db, loc, _ = _library(tmp_path)
    d = _new_folder(loc, "C - Rsync")
    (d / ".02.mp3.Ab12Cd").write_bytes(b"\0" * 1000)     # rsync's hidden temporary name
    got = _small_scan(db)
    assert got["unsettled"] == [str(d)] and got["inserted"] == []
    os.rename(d / ".02.mp3.Ab12Cd", d / "02.mp3")
    _write_mp3(d / "02.mp3", 40)
    got = _small_scan(db)
    assert got["inserted"] == [str(d)] and len(db.get_book_files(str(d))) == 2


def test_a_book_whose_folder_becomes_hidden_keeps_its_progress(tmp_path):
    """A known book whose folder is renamed to a hidden name is no longer a book: it is
    flagged missing, like any folder gone, and keeps its row, progress and history. Renamed
    back, it comes back with them."""
    db, loc, (a, _b) = _library(tmp_path)
    db.update_progress(str(a), 55.0)
    hidden = loc / ".A - One"
    shutil.move(str(a), str(hidden))
    _small_scan(db)
    assert db.is_book_missing(str(a))
    assert db.get_book(str(hidden)) is None
    assert db.get_book_by_id(db.get_book_id(str(a))).progress == 55.0
    shutil.move(str(hidden), str(a))
    _small_scan(db)
    assert not db.is_book_missing(str(a))
    assert db.get_book(str(a)).progress == 55.0
    assert len(db.get_book_files(str(a))) == 2


def test_extract_cover_skips_a_macos_partner(tmp_path):
    """Player.extract_cover (the cover fallback) took the first audio file by name, which
    is "._01.mp3" when the partner exists: no cover."""
    import io
    from mutagen.id3 import APIC, ID3
    from PIL import Image
    from PySide6.QtWidgets import QApplication
    from fabulor.player import Player
    QApplication.instance() or QApplication([])
    d = tmp_path / "C - From A Mac"
    d.mkdir()
    _write_mp3(d / "01.mp3", 5)
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), (200, 40, 40)).save(buf, "PNG")
    tags = ID3()
    tags.add(APIC(encoding=3, mime="image/png", type=3, desc="cover", data=buf.getvalue()))
    tags.save(str(d / "01.mp3"))
    (d / "._01.mp3").write_bytes(APPLEDOUBLE)
    assert not Player.extract_cover(None, str(d)).isNull()
