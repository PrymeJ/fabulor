"""A relinked book keeps its cover in the Library before the post-scan refresh (2026-12-23).

The relink deletes the old thumbnails_v2 file, while the Library model kept the old path until
_refresh_when_settled ran. A cover load in that gap found no active cover for the old path,
fell back to the deleted file, and the row showed no cover. LibraryPanel.on_book_relinked now
updates the model's path and cover path at once, without a reset."""
import logging
import shutil
from types import SimpleNamespace

from PIL import Image

from fabulor.db import LibraryDB
from fabulor.library import scanner as scanner_mod
from fabulor.library.scanner import ScannerWorker
from fabulor.ui.cover_loader import CoverLoaderWorker
from fabulor.ui.library import BookDelegate, BookModel, LibraryPanel

from test_scanner_relink import _write_mp3


def _relinked(tmp_path, monkeypatch):
    monkeypatch.setattr(scanner_mod.platformdirs, "user_cache_dir",
                        lambda *a, **k: str(tmp_path / "cache"))
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    old = loc / "Some Author - Covered Book"
    old.mkdir()
    _write_mp3(old / "01.mp3", 40)
    _write_mp3(old / "02.mp3", 40)
    Image.new("RGB", (60, 90), (200, 30, 30)).save(old / "cover.jpg")
    ScannerWorker(str(db.db_path)).run_scan()
    model = BookModel(db=db)
    model.set_books(db.get_all_books())
    book_id = db.get_book_id(str(old))
    new = loc / "Some Author - Covered Book (Unabridged)"
    shutil.move(str(old), str(new))
    ScannerWorker(str(db.db_path)).run_scan()               # relinks, deletes the old thumb
    return db, model, book_id, new


def _load_cover(db, model, book_id):
    """What LibraryPanel._trigger_cover_load does for the model's book, run synchronously."""
    book = next(b for b in model._books if b.id == book_id)
    worker = CoverLoaderWorker(book, active_cover_path=db.get_active_cover_path(book.path))
    images = []
    worker.cover_loaded.connect(lambda bid, image: images.append(image))
    worker.run()
    return images[0]


def test_a_cover_load_between_the_relink_and_the_refresh_finds_the_cover(tmp_path, monkeypatch):
    db, model, book_id, new = _relinked(tmp_path, monkeypatch)
    delegate = BookDelegate(theme={})
    old_path = next(b for b in model._books if b.id == book_id).path
    delegate._kbd_selected_path = old_path                   # the keyboard highlight on it
    delegate._hover_fade[old_path] = 120
    panel = SimpleNamespace(db=db, _book_model=model, _delegate=delegate)
    LibraryPanel.on_book_relinked(panel, book_id)            # what _on_books_relinked calls
    book = next(b for b in model._books if b.id == book_id)
    assert book.path == str(new)
    assert not _load_cover(db, model, book_id).isNull()
    # The delegate's path-keyed states moved with the book (spec 5.3).
    assert delegate._kbd_selected_path == str(new)
    assert delegate._hover_fade == {str(new): 120}


def test_without_the_update_the_cover_is_missing_and_logged(tmp_path, monkeypatch, caplog):
    """The control: the bug as it was, and the new warning."""
    db, model, book_id, new = _relinked(tmp_path, monkeypatch)
    with caplog.at_level(logging.WARNING):
        assert _load_cover(db, model, book_id).isNull()
    assert "[COVER-MISSING]" in caplog.text


def test_the_update_repaints_one_row_without_a_reset(tmp_path, monkeypatch):
    db, model, book_id, new = _relinked(tmp_path, monkeypatch)
    events = []
    model.modelReset.connect(lambda: events.append("reset"))
    model.dataChanged.connect(lambda a, b, roles=None: events.append(("changed", a.row())))
    LibraryPanel.on_book_relinked(
        SimpleNamespace(db=db, _book_model=model, _delegate=BookDelegate(theme={})), book_id)
    assert "reset" not in events and len(events) == 1
