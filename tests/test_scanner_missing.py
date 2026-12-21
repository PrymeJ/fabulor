"""Missing-book detection contract for ``ScannerWorker.run_scan``.

Since 2026-11-18 detection runs on EVERY scan, not only on a force rescan (spec:
review/Spec_261118_book_identity.md section 6); the history below describes the
original force-only version.

Pins the behavior added 2026-06-26, revised 2026-06-27: a book whose folder is
physically deleted from disk must be flagged ``is_missing=1`` (NOT ``is_excluded``,
NOT hard-deleted, NOT ``is_deleted``) on a FORCE rescan — same dedicated-flag
semantics as ``app.py``'s ``_mark_book_missing`` — so it leaves the visible library
but survives in Stats and self-heals (is_missing clears automatically) the next
time a scan rediscovers the folder. Originally this used ``is_excluded`` (the same
flag the user-trash flow uses); that caused a ping-pong bug — un-excluding a missing
book via the Excluded Books popup put a file-less row back in the library, which
got re-flagged the next time the user tried to load it. ``is_missing`` is a separate
flag specifically to avoid that — see CLAUDE.md and NOTES.md, 2026-06-27.

Load-bearing guards these tests pin:
  * (until 2026-11-18) ran only on ``force_refresh=True`` — now every scan;
  * scoped to walked (reachable) locations only — an offline/unmounted location
    (its root does not ``exists()``) must NOT have its books flagged missing;
  * a transient per-folder ``OSError`` during discovery must not read as "gone".

The scanner emits Qt signals (``progress``/``finished``); ``run_scan`` itself can be
called directly on the worker without a running event loop — the signal emits are
no-ops without connected slots, which is fine here.
"""
import os
from pathlib import Path

import pytest

from fabulor.db import LibraryDB
from fabulor.library.scanner import ScannerWorker


def _make_book_folder(parent: Path, name: str) -> Path:
    d = parent / name
    d.mkdir(parents=True)
    # One real audio file so Phase 1 discovers it as a book folder.
    (d / "track.mp3").write_bytes(b"\x00")
    return d


@pytest.fixture
def env(tmp_path):
    """A DB + one scan location holding two indexed, visible books on disk."""
    db = LibraryDB(tmp_path / "library.db")
    loc = tmp_path / "audiobooks"
    loc.mkdir()
    db.add_scan_location(str(loc))

    keep = _make_book_folder(loc, "Author - Keep Me")
    gone = _make_book_folder(loc, "Author - Delete Me")
    for d in (keep, gone):
        db.upsert_book({
            "path": str(d), "folder_name_raw": d.name,
            "title": d.name, "author": "Author",
            "narrator": "", "duration": 100.0, "cover_path": "", "year": None,
        })
    assert db.get_visible_book_count() == 2
    return db, str(loc), str(keep), str(gone)


def test_force_rescan_flags_deleted_folder(env, tmp_path):
    db, loc, keep, gone = env
    # Physically remove one book's folder.
    os.remove(Path(gone) / "track.mp3")
    Path(gone).rmdir()

    worker = ScannerWorker(str(db.db_path), force_refresh=True, locations=[loc])
    worker.run_scan()

    assert db.is_book_missing(gone), "deleted folder must be flagged is_missing"
    assert not db.is_book_missing(keep), "present folder must stay visible"
    assert db.get_visible_book_count() == 1
    # Soft-delete only: the row (and its stats lineage) survives, NOT hard-deleted.
    assert db.get_book(gone) is not None


def test_normal_scan_flags_deleted_folder(env, tmp_path):
    """Inverted 2026-11-18 (was test_non_force_scan_does_not_flag_deleted_folder): missing
    detection now runs on every scan, or a moved book stays listed twice until a Rescan.
    The force-only rule's commit (98def39) gave no reason; the two guards it did explain —
    reachable locations only, and transient errors aren't "gone" — are pinned below.
    See review/Spec_261118_book_identity.md section 6."""
    db, loc, keep, gone = env
    os.remove(Path(gone) / "track.mp3")
    Path(gone).rmdir()

    worker = ScannerWorker(str(db.db_path), force_refresh=False, locations=[loc])
    worker.run_scan()

    assert db.is_book_missing(gone)
    assert not db.is_book_missing(keep)
    assert db.get_visible_book_count() == 1


def test_normal_scan_clears_missing_flag_when_folder_returns(env, tmp_path):
    """A flag set by one scan (or by playback's _mark_book_missing) must clear on the
    next normal scan that finds the folder again. Phase 2 skips known paths unless
    forced, so before 2026-12-22 only a forced scan of that location cleared it. (The
    Rescan button always forces; this matters for location-add scans and the planned
    small scan, review/Spec_261222_folder_watch.md.)"""
    db, loc, keep, gone = env
    db.mark_books_missing([gone])          # as _mark_book_missing would at playback
    db.set_book_excluded(keep, True)
    db.mark_books_missing([keep])          # excluded AND missing

    worker = ScannerWorker(str(db.db_path), force_refresh=False, locations=[loc])
    worker.run_scan()

    assert not db.is_book_missing(gone)
    assert not db.is_book_missing(keep)
    assert db.get_book(keep) is not None
    with db._get_conn() as c:
        assert c.execute("SELECT is_excluded FROM books WHERE path = ?",
                         (keep,)).fetchone()[0] == 1, "is_excluded stays sticky"
    assert db.get_visible_book_count() == 1


def test_offline_location_does_not_flag_its_books(env, tmp_path):
    db, loc, keep, gone = env
    # Simulate the whole location going offline: its root no longer exists, but
    # its books are still indexed and visible in the DB. A force rescan that
    # can't reach the root must NOT flag every book under it as missing.
    import shutil
    shutil.rmtree(loc)
    assert not Path(loc).exists()

    worker = ScannerWorker(str(db.db_path), force_refresh=True, locations=[loc])
    worker.run_scan()

    assert not db.is_book_missing(keep)
    assert not db.is_book_missing(gone)
    assert db.get_visible_book_count() == 2


def test_transient_iterdir_error_is_not_treated_as_missing(env, tmp_path, monkeypatch):
    db, loc, keep, gone = env
    # Make the audio-presence check raise for the "gone" folder only — simulating
    # a flaky mount / permission hiccup, NOT a deleted folder. It must be recorded
    # in skipped_dirs and excluded from the missing diff, so it stays visible.
    real_iterdir = Path.iterdir

    def flaky_iterdir(self):
        if str(self) == gone:
            raise OSError("simulated transient I/O error")
        return real_iterdir(self)

    monkeypatch.setattr(Path, "iterdir", flaky_iterdir)

    worker = ScannerWorker(str(db.db_path), force_refresh=True, locations=[loc])
    worker.run_scan()

    assert not db.is_book_missing(gone), \
        "a transient per-folder I/O error must not flag the book missing"
    assert db.get_visible_book_count() == 2


# --- _on_scan_finished teardown predicate (library_controller.py) ------------
#
# The scan-finished handler tears down the currently-loaded book when it is no
# longer in the library. Both flags are independent, legitimate reasons:
#   - is_missing=1  : force rescan found the folder gone from disk (this file's
#                     scanner tests above prove that flag gets written);
#   - is_excluded=1 : user trashed the book, possibly while it was playing.
# The teardown check is `is_book_missing(current) or is_book_excluded(current)`.
# Before the 2026-06-27 flag split, missing-detection wrote is_excluded, so the
# old `is_book_excluded`-only check happened to cover both; it no longer does.
# These pin the predicate directly (no Qt / controller wiring needed) so the two
# trigger flags can't silently drift apart again.

def _teardown_triggered(db, path) -> bool:
    """Mirror of the boolean evaluated at library_controller.py:_on_scan_finished."""
    return db.is_book_missing(path) or db.is_book_excluded(path)


def test_teardown_predicate_true_for_missing_book(env):
    db, loc, keep, gone = env
    db.mark_books_missing([gone])
    assert _teardown_triggered(db, gone), \
        "a book flagged is_missing must trigger the scan-finished teardown"
    assert not _teardown_triggered(db, keep)


def test_teardown_predicate_true_for_excluded_book(env):
    # Regression guard for the manually-tested path that must NOT break: excluding
    # the currently-loaded book still triggers teardown.
    db, loc, keep, gone = env
    db.set_book_excluded(gone, True)
    assert _teardown_triggered(db, gone), \
        "an excluded book must still trigger the scan-finished teardown"
    assert not _teardown_triggered(db, keep)


def test_teardown_predicate_false_for_visible_book(env):
    db, loc, keep, gone = env
    assert not _teardown_triggered(db, keep)
    assert not _teardown_triggered(db, gone)


def test_unlistable_location_does_not_flag_its_books(env, tmp_path):
    """A location whose root can't be listed is unreachable, not empty. It used to be counted
    as walked, so a force rescan flagged every book under it missing."""
    db, loc, keep, gone = env
    os.chmod(loc, 0o000)
    try:
        ScannerWorker(str(db.db_path), force_refresh=True, locations=[loc]).run_scan()
    finally:
        os.chmod(loc, 0o755)
    assert not db.is_book_missing(keep)
    assert not db.is_book_missing(gone)


def test_normal_scan_rereads_a_flagged_book_that_lost_one_file(tmp_path):
    """A multi-file book flagged missing because one file vanished (playback flags it
    at the failed boundary; its folder still exists) must come back with the lost file
    gone from book_files, not just with the flag cleared. Clearing alone (first
    version of the 2026-12-22 fix) left the deleted file listed, so the book failed at
    the same boundary again: the old ping-pong in a new form."""
    from test_scanner_relink import _write_mp3

    db = LibraryDB(tmp_path / "library.db")
    loc = tmp_path / "audiobooks"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "Some Author - Some Book"
    book.mkdir()
    for name in ("01.mp3", "02.mp3", "03.mp3"):
        _write_mp3(book / name, 40)
    ScannerWorker(str(db.db_path)).run_scan()
    assert len(db.get_book_files(str(book))) == 3

    (book / "02.mp3").unlink()
    db.mark_books_missing([str(book)])      # as _mark_book_missing does at playback

    ScannerWorker(str(db.db_path), force_refresh=False, locations=[str(loc)]).run_scan()

    assert not db.is_book_missing(str(book))
    files = [Path(f["file_path"]).name for f in db.get_book_files(str(book))]
    assert files == ["01.mp3", "03.mp3"]
    assert 70 < db.get_book(str(book)).duration < 90

