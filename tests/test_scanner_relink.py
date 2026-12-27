"""Book identity across folder moves — review/Spec_261118_book_identity.md.

A moved or renamed book folder must keep its ``books.id`` (and so its sessions,
tags, events and covers): the scanner matches a *gone row* (folder missing, parent
reachable) to a *new folder* (path not in ``books``) when the duration is within
±2 s AND the author or title matches, unique both ways, and updates the old row's
path in place.

Most tests drive ``ScannerWorker.run_scan`` with ``_extract_metadata`` replaced by
a table lookup (``meta``), so each folder's title/author/duration is exact and no
audio decoding is involved. One test (``test_real_extraction_folder_move``) uses
real, synthetic MP3 frames so the extraction side effects (``book_files``, covers)
are exercised too.

(Each test was written before its behaviour existed, as a strict xfail, and
flipped to passing in the step that built it — spec section 10.)
"""
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from fabulor.db import LibraryDB
from fabulor.library import scanner as scanner_mod
from fabulor.library.scanner import ScannerWorker



# --------------------------------------------------------------------------- helpers

class Lib:
    """A temp DB plus scan locations, with a per-folder metadata table."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp = tmp_path
        self.db_path = str(tmp_path / "library.db")
        self.db = LibraryDB(self.db_path)
        self.meta = {}  # folder name -> {"title", "author", "duration"}
        lib = self

        def fake_extract(worker, book_dir, extensions, db):
            m = lib.meta[book_dir.name]
            hook = m.get("on_extract")
            if hook:
                hook(worker)
            return {
                "path": str(book_dir), "folder_name_raw": book_dir.name,
                "title": m["title"], "author": m["author"], "narrator": "",
                "duration": m["duration"], "cover_path": "", "year": None,
            }

        monkeypatch.setattr(ScannerWorker, "_extract_metadata", fake_extract)

    def location(self, name):
        loc = self.tmp / name
        loc.mkdir()
        self.db.add_scan_location(str(loc))
        return loc

    def folder(self, parent, name, title, author, duration, **extra):
        d = parent / name
        d.mkdir()
        (d / "track.mp3").write_bytes(b"\x00")  # Phase 1 only checks the suffix
        self.meta[name] = {"title": title, "author": author, "duration": duration, **extra}
        return d

    def move(self, src, dst_parent, new_name=None):
        dst = dst_parent / (new_name or src.name)
        shutil.move(str(src), str(dst))
        self.meta[dst.name] = self.meta[src.name]
        return dst

    def scan(self, force=False, locations=None):
        worker = ScannerWorker(self.db_path, force_refresh=force, locations=locations)
        worker.run_scan()
        return worker

    def row(self, path):
        with self.db._get_conn() as c:
            r = c.execute("SELECT * FROM books WHERE path = ?", (str(path),)).fetchone()
        return dict(r) if r else None

    def rows(self):
        with self.db._get_conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM books ORDER BY id")]

    def add_history(self, path):
        book = self.db.get_book(str(path))
        now = datetime.now()
        self.db.write_session(str(path), book.title, book.author, book.duration,
                              now - timedelta(minutes=5), now, 0.0, 10.0, 10.0, 300.0,
                              book_id=book.id)
        self.db.add_book_tag(str(path), "scifi", book_id=book.id)
        self.db.write_book_event(str(path), "finished", book_id=book.id)
        return book.id

    def candidates(self):
        with self.db._get_conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT new_book_id, old_book_id, reason FROM book_copy_candidates")]

    def relinks(self):
        with self.db._get_conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT book_id, old_path, new_path FROM book_relinks")]


@pytest.fixture
def lib(tmp_path, monkeypatch):
    return Lib(tmp_path, monkeypatch)


def _assert_relinked(lib, old_path, new_path, book_id):
    assert lib.row(old_path) is None
    row = lib.row(new_path)
    assert row is not None and row["id"] == book_id
    assert row["is_missing"] == 0 and row["is_deleted"] == 0
    assert len([r for r in lib.rows() if r["title"] == row["title"]]) == 1


# --------------------------------------------------------------------------- schema

def test_migration_adds_identity_columns_and_tables(lib):
    with lib.db._get_conn() as c:
        book_cols = {r[1] for r in c.execute("PRAGMA table_info(books)")}
        loc_cols = {r[1] for r in c.execute("PRAGMA table_info(scan_locations)")}
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "content_sig" in book_cols
    assert {"st_dev", "fs_id"} <= loc_cols
    assert {"book_relinks", "book_copy_candidates"} <= tables


def test_migration_is_idempotent(lib):
    LibraryDB(lib.db_path)  # second open must not fail on existing columns/tables
    LibraryDB(lib.db_path)


# --------------------------------------------------------------------------- the core move

def test_rename_relinks_and_keeps_history(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Angela Carter - Night at the Circus",
                     "Night at the Circus", "Angela Carter", 40000.0)
    lib.scan()
    bid = lib.add_history(old)

    new = lib.move(old, loc, "Angela Carter - Nights at the Circus")
    lib.scan()  # a location-add scan (non-force) must do it, not only Rescan

    _assert_relinked(lib, old, new, bid)
    with lib.db._get_conn() as c:
        for table in ("listening_sessions", "book_events", "book_tags"):
            paths = {r[0] for r in c.execute(f"SELECT book_path FROM {table} WHERE book_id = ?", (bid,))}
            assert paths == {str(new)}, table
    assert lib.relinks() == [{"book_id": bid, "old_path": str(old), "new_path": str(new)}]


def test_move_between_locations_rescanning_destination_only(lib):
    a, b = lib.location("a"), lib.location("b")
    old = lib.folder(a, "W. G. Sebald - Austerlitz", "Austerlitz", "W. G. Sebald", 50000.0)
    lib.scan()
    bid = lib.add_history(old)

    new = lib.move(old, b)
    lib.scan(force=True, locations=[str(b)])

    _assert_relinked(lib, old, new, bid)


def test_trashed_book_moved_stays_excluded(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Author - Trashed", "Trashed", "Author", 30000.0)
    lib.scan()
    bid = lib.add_history(old)
    lib.db.set_book_excluded(str(old), True)

    new = lib.move(old, loc, "Author - Trashed (Unabridged)")
    lib.scan(force=True)

    row = lib.row(new)
    assert row is not None and row["id"] == bid
    assert row["is_excluded"] == 1
    assert lib.row(old) is None


def test_relink_emits_books_relinked(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Author - Book", "Book", "Author", 30000.0)
    lib.scan()
    bid = lib.db.get_book(str(old)).id
    new = lib.move(old, loc, "Author - Book (2019)")

    worker = ScannerWorker(lib.db_path)
    got = []
    worker.books_relinked.connect(lambda pairs: got.extend(pairs))
    worker.run_scan()
    assert got == [(bid, str(old), str(new))]


# --------------------------------------------------------------------------- matching rule

def test_unrelated_same_duration_pair_does_not_relink(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "William Gass - The Tunnel", "The Tunnel", "William Gass", 60000.0)
    lib.scan()
    bid = lib.add_history(old)
    shutil.rmtree(old)
    lib.folder(loc, "Bowling - Raw", "Raw", "Bowling", 60001.0)
    lib.scan()

    raw = lib.row(loc / "Bowling - Raw")
    assert raw is not None and raw["id"] != bid
    assert lib.row(old)["id"] == bid  # history stays on the old row


def test_title_token_subset_with_unknown_author_relinks(lib):
    """The Golden Notebook case: the new folder has no " - " (author falls back to
    "Unknown Author", which must count as empty) and its title holds the author."""
    loc = lib.location("books")
    old = lib.folder(loc, "Doris Lessing - The Golden Notebook",
                     "The Golden Notebook", "Doris Lessing", 70000.0)
    lib.scan()
    bid = lib.add_history(old)
    new = lib.move(old, loc, "The Golden Notebook Doris Lessing")
    lib.meta[new.name] = {"title": "The Golden Notebook Doris Lessing",
                          "author": "Unknown Author", "duration": 70000.5}
    lib.scan()
    _assert_relinked(lib, old, new, bid)


def test_two_unknown_author_books_do_not_match_on_author(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "First Book", "First Book", "Unknown Author", 45000.0)
    lib.scan()
    bid = lib.add_history(old)
    shutil.rmtree(old)
    lib.folder(loc, "Entirely Other", "Entirely Other", "Unknown Author", 45000.0)
    lib.scan()
    assert lib.row(loc / "Entirely Other")["id"] != bid


def test_empty_titles_do_not_match(lib):
    """SequenceMatcher("", "").ratio() is 1.0: an empty title must never count."""
    loc = lib.location("books")
    old = lib.folder(loc, "Alpha Writer - x", "", "Alpha Writer", 45000.0)
    lib.scan()
    bid = lib.add_history(old)
    shutil.rmtree(old)
    lib.folder(loc, "Beta Writer - y", "", "Beta Writer", 45000.0)
    lib.scan()
    assert lib.row(loc / "Beta Writer - y")["id"] != bid


def test_locked_title_relinks_via_folder_name(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Willa Cather - My Antonia", "My Antonia", "Willa Cather", 33000.0)
    lib.scan()
    bid = lib.add_history(old)
    with lib.db._get_conn() as c:  # a user edit that looks nothing like the tags
        c.execute("UPDATE books SET title = 'Prairie favourite', title_locked = 1, "
                  "author = 'W.C.', author_locked = 1 WHERE id = ?", (bid,))
    new = lib.move(old, loc, "Willa Cather - My Ántonia")
    lib.meta[new.name] = {"title": "My Ántonia", "author": "Cather", "duration": 33001.0}
    lib.scan()

    row = lib.row(new)
    assert row is not None and row["id"] == bid
    assert row["title"] == "Prairie favourite"  # the lock still wins


def test_junk_tags_relink_via_new_folder_name(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Thomas Pynchon - Inherent Vice",
                     "Inherent Vice", "Thomas Pynchon", 41000.0)
    lib.scan()
    bid = lib.add_history(old)
    new = lib.move(old, loc, "Thomas Pynchon - Inherent Vice [Ron McLarty]")
    lib.meta[new.name] = {"title": "Track 01", "author": "Audiobook", "duration": 41001.0}
    lib.scan()
    _assert_relinked(lib, old, new, bid)


def test_copy_to_two_places_relinks_neither_and_records_ambiguous(lib):
    a, b = lib.location("a"), lib.location("b")
    old = lib.folder(a, "Author - Copied", "Copied", "Author", 52000.0)
    lib.scan()
    bid = lib.add_history(old)
    lib.folder(b, "Author - Copied", "Copied", "Author", 52000.0)
    lib.folder(b, "Author - Copied (backup)", "Copied", "Author", 52000.0)
    shutil.rmtree(old)
    lib.scan(force=True)

    assert lib.row(old)["id"] == bid
    new_ids = {lib.row(b / "Author - Copied")["id"], lib.row(b / "Author - Copied (backup)")["id"]}
    assert bid not in new_ids
    assert sorted((c["new_book_id"], c["old_book_id"], c["reason"]) for c in lib.candidates()) == \
        sorted((n, bid, "ambiguous") for n in new_ids)


def test_different_duration_records_candidate_not_relink(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Min Jin Lee - Pachinko", "Pachinko", "Min Jin Lee", 60000.0)
    lib.scan()
    bid = lib.add_history(old)
    shutil.rmtree(old)
    lib.folder(loc, "Min Jin Lee - Pachinko [Danish]", "Pachinko", "Min Jin Lee", 64000.0)
    lib.scan()

    new_id = lib.row(loc / "Min Jin Lee - Pachinko [Danish]")["id"]
    assert new_id != bid
    assert lib.candidates() == [{"new_book_id": new_id, "old_book_id": bid,
                                 "reason": "duration_mismatch"}]


def test_same_author_alone_records_no_candidate(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Stephen King - It", "It", "Stephen King", 160000.0)
    lib.scan()
    shutil.rmtree(old)
    lib.folder(loc, "Stephen King - Misery", "Misery", "Stephen King", 43000.0)
    lib.scan()
    assert lib.candidates() == []


# --------------------------------------------------------------------------- reachability

def test_missing_location_leaves_its_books_alone(lib):
    """Pryme's setup: the locations are folders inside a mount, so an unmounted
    drive makes the location itself disappear. A matching copy elsewhere must not
    take over the book's history, and nothing is flagged missing."""
    drive, other = lib.location("drive_books"), lib.location("other")
    old = lib.folder(drive, "Author - On The Drive", "On The Drive", "Author", 48000.0)
    lib.scan()
    bid = lib.add_history(old)

    lib.folder(other, "Author - On The Drive", "On The Drive", "Author", 48000.0)
    shutil.rmtree(drive)  # "unmount": the location folder no longer exists
    lib.scan(force=True)

    old_row = lib.row(old)
    assert old_row["id"] == bid and old_row["is_missing"] == 0
    copy = lib.row(other / "Author - On The Drive")
    assert copy is not None and copy["id"] != bid


def test_location_emptied_on_purpose_relinks_everything(lib):
    """Consolidation: every book moved from A into B, Rescan before removing A."""
    a, b = lib.location("a"), lib.location("b")
    olds = [lib.folder(a, f"Author - Book {i}", f"Book {i}", "Author", 30000.0 + 1000 * i)
            for i in range(3)]
    lib.scan()  # records A's filesystem identity
    ids = [lib.add_history(o) for o in olds]
    news = [lib.move(o, b) for o in olds]
    lib.scan(force=True)
    for o, n, i in zip(olds, news, ids):
        _assert_relinked(lib, o, n, i)


def _fake_identity(monkeypatch, table):
    """Replace the scanner's filesystem-identity probe: path -> (st_dev, fs_id)."""
    real = getattr(scanner_mod, "_fs_identity", None)

    def probe(path):
        for prefix, ident in table.items():
            if str(path).startswith(str(prefix)):
                return ident
        return real(path)

    monkeypatch.setattr(scanner_mod, "_fs_identity", probe, raising=False)


def _emptied_location_scenario(lib, monkeypatch, recorded, current):
    a, b = lib.location("a"), lib.location("b")
    old = lib.folder(a, "Author - Book", "Book", "Author", 30000.0)
    _fake_identity(monkeypatch, {a: recorded})
    lib.scan()
    bid = lib.add_history(old)
    new = lib.move(old, b)
    _fake_identity(monkeypatch, {a: current})
    lib.scan(force=True)
    return old, new, bid


def test_unplugged_fixed_mount_leaves_books_alone(lib, monkeypatch):
    old, new, bid = _emptied_location_scenario(lib, monkeypatch, (2050, 0), (42, 0xA6A0))
    assert lib.row(old)["id"] == bid and lib.row(old)["is_missing"] == 0
    assert lib.row(new)["id"] != bid


def test_btrfs_renumbered_st_dev_with_matching_fsid_is_reachable(lib, monkeypatch):
    old, new, bid = _emptied_location_scenario(lib, monkeypatch, (45, 0xA6A0), (46, 0xA6A0))
    _assert_relinked(lib, old, new, bid)


def test_zero_fsid_on_both_sides_is_not_a_match(lib, monkeypatch):
    old, new, bid = _emptied_location_scenario(lib, monkeypatch, (2050, 0), (2066, 0))
    assert lib.row(old)["id"] == bid and lib.row(old)["is_missing"] == 0


def test_empty_location_with_nothing_recorded_is_left_alone(lib):
    a, b = lib.location("a"), lib.location("b")
    old = a / "Author - Book"
    old.mkdir()
    lib.db.upsert_book({"path": str(old), "folder_name_raw": old.name, "title": "Book",
                        "author": "Author", "narrator": "", "duration": 30000.0,
                        "cover_path": "", "year": None})
    lib.meta[old.name] = {"title": "Book", "author": "Author", "duration": 30000.0}
    bid = lib.db.get_book(str(old)).id
    (old / "track.mp3").write_bytes(b"\x00")
    new = lib.move(old, b)
    lib.scan(force=True)  # A was never walked non-empty: nothing recorded
    assert lib.row(old)["id"] == bid and lib.row(old)["is_missing"] == 0
    assert lib.row(new)["id"] != bid


# --------------------------------------------------------------------------- covers, cancel

def test_slot0_cover_inside_moved_folder_is_swapped(lib):
    loc = lib.location("books")
    old = lib.folder(loc, "Author - Covered", "Covered", "Author", 30000.0)
    (old / "cover.jpg").write_bytes(b"\xff\xd8")
    lib.scan()
    lib.db.upsert_cover(book_path=str(old), file_path=str(old / "cover.jpg"),
                        is_locked=True, is_active=True, fit_mode="fit", sort_order=0)
    new = lib.move(old, loc, "Author - Covered (2020)")
    lib.scan()
    covers = lib.db.get_covers_for_book(str(new))
    assert [c["file_path"] for c in covers if c["is_locked"]] == [str(new / "cover.jpg")]
    assert lib.db.get_covers_for_book(str(old)) == []


def test_cancelled_scan_holds_back_a_matched_folder(lib):
    """A cancelled scan flushes what it extracted so far. A folder matching a gone row is
    held back (neither relinked nor inserted: uniqueness can't be judged on a partial set);
    an unrelated folder is inserted. Driven at the write step: the scan's cancel check runs
    between folders, so which folder a real cancel lands on depends on directory order."""
    loc = lib.location("books")
    old = lib.folder(loc, "Author - Held", "Held", "Author", 30000.0)
    lib.scan()
    bid = lib.add_history(old)
    new = lib.move(old, loc, "Author - Held (moved)")
    other = lib.folder(loc, "Someone - Unrelated", "Unrelated", "Someone", 99000.0)

    def meta(d):
        m = lib.meta[d.name]
        return {"path": str(d), "folder_name_raw": d.name, "title": m["title"],
                "author": m["author"], "narrator": "", "duration": m["duration"],
                "cover_path": "", "year": None}

    worker = ScannerWorker(lib.db_path)
    known = lib.db.get_all_book_paths()
    worker._write_results(lib.db, [meta(new), meta(other)], known, cancelled=True)

    assert lib.row(new) is None          # held back: not inserted as a new book...
    assert lib.row(old)["id"] == bid     # ...and not relinked
    assert lib.row(other) is not None    # the unrelated folder is written as usual
    assert lib.candidates() == [] and lib.relinks() == []

    lib.scan()                           # the next completed scan relinks it
    _assert_relinked(lib, old, new, bid)


# --------------------------------------------------------------------------- real extraction

def _write_mp3(path, seconds):
    """MPEG-1 Layer III 128 kbps 44.1 kHz frames: 417 bytes, ~26.1 ms each."""
    frame = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)
    path.write_bytes(frame * int(seconds / 0.026122))


def test_real_extraction_folder_move(tmp_path):
    """The original repro, through the real _extract_metadata."""
    db_path = str(tmp_path / "library.db")
    db = LibraryDB(db_path)
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    old = loc / "Some Author - Some Book"
    old.mkdir()
    _write_mp3(old / "01.mp3", 40)
    _write_mp3(old / "02.mp3", 40)
    ScannerWorker(db_path).run_scan()
    book = db.get_book(str(old))
    assert book.duration > 60
    db.add_book_tag(str(old), "scifi", book_id=book.id)

    new = loc / "Some Author - Some Book (Unabridged)"
    shutil.move(str(old), str(new))
    ScannerWorker(db_path).run_scan()

    assert db.get_book(str(new)).id == book.id
    with db._get_conn() as c:
        assert c.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 1
        for table in ("book_files", "book_tags", "book_covers"):
            stale = c.execute(f"SELECT COUNT(*) FROM {table} WHERE book_path = ?",
                              (str(old),)).fetchone()[0]
            assert stale == 0, table


def test_same_filesystem_truth_table():
    from fabulor.library.scanner import _same_filesystem
    assert _same_filesystem((2050, 0), (2050, 0))            # NTFS/FUSE: st_dev carries it
    assert not _same_filesystem((2050, 0), (2066, 0))        # 0 == 0 is not a match
    assert _same_filesystem((45, -0x595F38AB802B9E91), (46, -0x595F38AB802B9E91))  # btrfs renumber
    assert not _same_filesystem((2050, 0), (42, 0x123))      # unmounted: root fs shows through
    assert not _same_filesystem((None, None), (2050, 0))     # nothing recorded
    assert not _same_filesystem((2050, 0), (None, None))     # can't stat now


def test_fs_identity_fits_sqlite(tmp_path, lib):
    """f_fsid is unsigned 64-bit and uses the top bit on btrfs; it must round-trip
    through SQLite's signed integers."""
    from fabulor.library.scanner import _fs_identity
    loc = lib.location("books")
    dev, fsid = _fs_identity(loc)
    assert -(1 << 63) <= fsid < (1 << 63)
    lib.db.set_location_identity(loc, dev, fsid)
    assert lib.db.get_location_identity(loc) == (dev, fsid)


def test_large_unsigned_fsid_matches_after_storage(lib, monkeypatch):
    """os.statvfs returns f_fsid unsigned; a btrfs value with the top bit set must convert the
    same way when recorded and when compared later, or a btrfs location emptied on purpose would
    always read as unplugged. The st_dev also changes here, so only f_fsid can match."""
    import os as os_mod
    from fabulor.library import scanner as sc
    raw_fsid = 0xA6A0C7AE7FD4616F  # Pryme's /home subvolume, top bit set
    real_statvfs, real_stat = os_mod.statvfs, os_mod.stat
    dev = {"value": 45}

    class _VFS:
        f_fsid = raw_fsid

    class _Stat:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, name):
            return dev["value"] if name == "st_dev" else getattr(self._st, name)

    a, b = lib.location("a"), lib.location("b")
    in_a = lambda p: str(p).startswith(str(a))
    monkeypatch.setattr(sc.os, "statvfs", lambda p: _VFS() if in_a(p) else real_statvfs(p))
    monkeypatch.setattr(sc.os, "stat", lambda p, *k, **kw: _Stat(real_stat(p, *k, **kw)) if in_a(p) else real_stat(p, *k, **kw))

    old = lib.folder(a, "Author - Book", "Book", "Author", 30000.0)
    lib.scan()
    stored = lib.db.get_location_identity(a)
    assert stored[1] == raw_fsid - (1 << 64)  # recorded as the signed equivalent

    lib.move(old, b)
    dev["value"] = 46  # btrfs handed out a new anonymous st_dev after a remount
    lib.scan(force=True, locations=[str(a)])
    # Reachable: the emptied location was walked, so its moved-away book is flagged missing
    # (with relinking, step 4, it relinks instead — see the emptied-on-purpose test).
    assert lib.row(old)["is_missing"] == 1


def test_real_extraction_cover_thumbnail_follows_the_move(tmp_path, monkeypatch):
    """With folder art, extraction writes a locked slot-0 cover for the NEW path before the
    matcher runs. After the relink the book must have exactly one locked cover, the old row
    (kept for its active flag) pointing at the new thumbnail, and the old thumbnail deleted."""
    from PIL import Image
    monkeypatch.setattr(scanner_mod.platformdirs, "user_cache_dir",
                        lambda *a, **k: str(tmp_path / "cache"))
    db_path = str(tmp_path / "library.db")
    db = LibraryDB(db_path)
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    old = loc / "Some Author - Covered Book"
    old.mkdir()
    _write_mp3(old / "01.mp3", 40)
    _write_mp3(old / "02.mp3", 40)
    Image.new("RGB", (60, 90), (200, 30, 30)).save(old / "cover.jpg")
    ScannerWorker(db_path).run_scan()
    bid = db.get_book(str(old)).id
    [old_cover] = db.get_covers_for_book(str(old))
    assert old_cover["is_locked"] and "thumbnails_v2" in old_cover["file_path"]
    old_thumb = old_cover["file_path"]
    assert os.path.exists(old_thumb)

    new = loc / "Some Author - Covered Book (Unabridged)"
    shutil.move(str(old), str(new))
    ScannerWorker(db_path).run_scan()

    assert db.get_book(str(new)).id == bid
    covers = db.get_covers_for_book(str(new))
    assert len(covers) == 1 and covers[0]["id"] == old_cover["id"]
    assert covers[0]["is_locked"] and covers[0]["file_path"] != old_thumb
    assert os.path.exists(covers[0]["file_path"])
    assert not os.path.exists(old_thumb)
    assert db.get_covers_for_book(str(old)) == []


# --- A rename must not change the picture (Pryme's live check, 2026-12-22) -------------------

def _covered_book(tmp_path, monkeypatch):
    from PIL import Image
    cache = tmp_path / "cache"
    monkeypatch.setattr(scanner_mod.platformdirs, "user_cache_dir", lambda *a, **k: str(cache))
    db_path = str(tmp_path / "library.db")
    db = LibraryDB(db_path)
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    old = loc / "Boris Pasternak - Doctor Zhivago"
    old.mkdir()
    _write_mp3(old / "01.mp3", 40)
    _write_mp3(old / "02.mp3", 40)
    Image.new("RGB", (60, 90), (200, 30, 30)).save(old / "cover.jpg")   # the folder's art
    ScannerWorker(db_path).run_scan()
    return db, db_path, loc, old, cache


def test_a_pre_89f0595_locked_cover_survives_a_rename(tmp_path, monkeypatch):
    """Doctor Zhivago: its locked cover was thumbnails/<hash>.jpg (the art inside the MP3s);
    a rename replaced it with thumbnails_v2/<hash>.jpg made from cover.jpg. The locked
    cover, an added cover that isn't active, and the active choice must all be unchanged.
    The scanner's order (cover.jpg before the art inside the files) is left as it is."""
    from PIL import Image
    db, db_path, loc, old, cache = _covered_book(tmp_path, monkeypatch)
    legacy = cache / "thumbnails" / "a25b-legacy.jpg"
    legacy.parent.mkdir(parents=True)
    Image.new("RGB", (60, 90), (20, 20, 160)).save(legacy)                # different art
    [locked] = db.get_covers_for_book(str(old))
    v2_made_at_scan = locked["file_path"]
    with db._get_conn() as c:
        c.execute("UPDATE book_covers SET file_path = ? WHERE id = ?", (str(legacy), locked["id"]))
    added = tmp_path / "covers" / "added_1.jpg"
    added.parent.mkdir()
    Image.new("RGB", (60, 90), (20, 160, 20)).save(added)
    added_id = db.upsert_cover(book_path=str(old), file_path=str(added), is_locked=False,
                               is_active=False, fit_mode="fit", sort_order=1)
    os.remove(v2_made_at_scan)                       # as if made by the old scanner only

    new = loc / "Boris Pasternak - Doctor Zhivago (Unabridged)"
    shutil.move(str(old), str(new))
    worker = ScannerWorker(db_path)
    changes = []
    worker.covers_changed.connect(changes.extend)
    worker.run_scan()

    covers = {c["id"]: c for c in db.get_covers_for_book(str(new))}
    assert set(covers) == {locked["id"], added_id}
    assert covers[locked["id"]]["file_path"] == str(legacy) and covers[locked["id"]]["is_active"]
    assert covers[added_id]["file_path"] == str(added) and not covers[added_id]["is_active"]
    assert os.path.exists(legacy)
    assert changes == [], "the active cover didn't change"
    # The thumbnail this scan made isn't taken but is kept: books.cover_path points to it
    # (Pryme, 2026-12-22: deleting it left get_all_cover_paths a missing file).
    book = db.get_book(str(new))
    assert book.cover_path and os.path.exists(book.cover_path)
    assert all(os.path.exists(p) for p in db.get_all_cover_paths())


def test_a_current_thumbnail_is_replaced_and_the_library_told(tmp_path, monkeypatch):
    db, db_path, loc, old, cache = _covered_book(tmp_path, monkeypatch)
    [locked] = db.get_covers_for_book(str(old))
    new = loc / "Boris Pasternak - Doctor Zhivago (Unabridged)"
    shutil.move(str(old), str(new))
    worker = ScannerWorker(db_path)
    changes = []
    worker.covers_changed.connect(changes.extend)
    worker.run_scan()
    [cover] = db.get_covers_for_book(str(new))
    assert cover["file_path"] != locked["file_path"] and "thumbnails_v2" in cover["file_path"]
    assert changes == [(str(new), cover["file_path"])]
    assert os.path.exists(db.get_book(str(new)).cover_path)


def test_a_locked_cover_whose_file_is_gone_takes_the_new_thumbnail(tmp_path, monkeypatch):
    db, db_path, loc, old, cache = _covered_book(tmp_path, monkeypatch)
    [locked] = db.get_covers_for_book(str(old))
    with db._get_conn() as c:
        c.execute("UPDATE book_covers SET file_path = ? WHERE id = ?",
                  (str(cache / "thumbnails" / "gone.jpg"), locked["id"]))
    new = loc / "Boris Pasternak - Doctor Zhivago (Unabridged)"
    shutil.move(str(old), str(new))
    ScannerWorker(db_path).run_scan()
    [cover] = db.get_covers_for_book(str(new))
    assert "thumbnails_v2" in cover["file_path"] and os.path.exists(cover["file_path"])
