"""A Rescan's small scan with check_all (review/Plan_261223_change_aware_rescan.md section
2): it reports changed books and books still being written, stores clock shifts, leaves the
books it read itself out, and lists unreachable locations. Also the banner's text."""
import os
import time

import pytest

from fabulor.library import freshness
from fabulor.library.scanner import folder_fingerprint
from fabulor.ui.rescan_banner import NO_CHANGES, rescan_banner_text, rescan_counts

from test_scanner_relink import _write_mp3
from test_small_scan import _library, _small
from test_small_scan_snapshot import _results


def test_check_all_reports_changed_and_copying_books(tmp_path, monkeypatch):
    db, loc, books = _library(tmp_path, ("A - Changed", "B - Same", "C - Copying",
                                         "D - Shifted"))
    a, b, c, d = books
    _write_mp3(a / "03.mp3", 40)
    _write_mp3(c / "03.mp3", 40)
    (c / "04.mp3.part").write_bytes(b"\0" * 10)
    old = db.get_content_sig_map([str(d)])[str(d)]
    for f in d.iterdir():
        st = f.stat()
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 3600 * 10 ** 9))
    new_folder = loc / "E - New"
    new_folder.mkdir()
    _write_mp3(new_folder / "01.mp3", 40)
    # A's new file is a second old by the check (ctime can't be backdated); C still has a
    # temporary file, so it counts as being written whatever its age.
    monkeypatch.setattr(freshness, "COPYING_RECENT_S", 0.5)
    monkeypatch.setattr(freshness, "RESCAN_SETTLE_S", 0.2)
    time.sleep(1.0)
    worker = _small(db, check_all=True)
    got = _results(worker)
    worker.run_small_scan()
    r = got[0]
    assert r["inserted"] == [str(new_folder)], "the new book is read by the scan itself"
    assert r["changed"] == [str(a)]
    assert r["copying"] == [str(c)]
    assert r["unreachable"] == [] and r["request"]["check_all"] is True
    assert len(db.get_book_files(str(a))) == 2, "reported, not re-read: the batches do that"
    # The clock shift is stored without a re-read.
    new_sig, shape = folder_fingerprint(d, worker.AUDIO_EXTS)
    assert db.get_content_sig_map([str(d)])[str(d)] == new_sig != old


def test_a_tag_edited_just_before_a_rescan_is_changed_not_copying(tmp_path, monkeypatch):
    """Pryme, 2026-12-23: edit a tag, press Rescan at once. The folder is seconds old but
    holds still over the short wait, so it is re-read now ("1 changed"), and its re-read is
    left unsettled so the watcher still re-checks it."""
    db, loc, books = _library(tmp_path, ("A - Edited", "B - Same"))
    a, _ = books
    _write_mp3(a / "01.mp3", 41)                    # rewritten just now
    monkeypatch.setattr(freshness, "RESCAN_SETTLE_S", 0.3)
    worker = _small(db, check_all=True)
    got = _results(worker)
    t0 = time.monotonic()
    worker.run_small_scan()
    r = got[0]
    assert r["changed"] == [str(a)] and r["copying"] == []
    assert r["recent"] == [str(a)]
    assert time.monotonic() - t0 >= 0.3


def test_a_folder_still_changing_over_the_wait_is_copying(tmp_path, monkeypatch):
    import threading
    db, loc, books = _library(tmp_path, ("A - Growing", "B - Edited"))
    a, b = books
    _write_mp3(a / "03.mp3", 40)
    _write_mp3(b / "01.mp3", 41)
    monkeypatch.setattr(freshness, "RESCAN_SETTLE_S", 0.6)

    def grow():                                     # A's new file keeps growing
        for _ in range(5):
            time.sleep(0.1)
            with open(a / "03.mp3", "ab") as f:
                f.write(b"\0" * 512)
    worker = _small(db, check_all=True)
    got = _results(worker)
    t = threading.Thread(target=grow)
    t.start()
    worker.run_small_scan()
    t.join()
    r = got[0]
    assert r["copying"] == [str(a)]
    assert r["changed"] == [str(b)] and r["recent"] == [str(b)]


def test_without_check_all_nothing_is_compared(tmp_path):
    db, loc, (a, _b) = _library(tmp_path)
    _write_mp3(a / "03.mp3", 40)
    worker = _small(db)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["changed"] == [] and got[0]["copying"] == []


def test_an_unreachable_location_is_listed_and_its_books_left_alone(tmp_path):
    db, loc, (a, _b) = _library(tmp_path)
    far = tmp_path / "far"
    far.mkdir()
    db.add_scan_location(str(far))
    f = far / "F - Far"
    f.mkdir()
    _write_mp3(f / "01.mp3", 40)
    from fabulor.library.scanner import ScannerWorker
    ScannerWorker(str(db.db_path)).run_scan()
    db.set_location_identity(str(far), 999999, "nope")   # recorded on another filesystem
    for x in list(far.iterdir()):
        for y in x.iterdir():
            y.unlink()
        x.rmdir()                                         # empty: looks unplugged
    worker = _small(db, check_all=True)
    got = _results(worker)
    worker.run_small_scan()
    assert got[0]["unreachable"] == [str(far)]
    assert not db.is_book_missing(str(f))


def test_a_stopped_check_ends_cancelled(tmp_path):
    db, loc, books = _library(tmp_path, tuple(f"A{i} - B" for i in range(5)))
    worker = _small(db, check_all=True)
    real = worker._check_known

    def stop_first(*a, **kw):
        worker.stop()
        return real(*a, **kw)
    worker._check_known = stop_first
    got = _results(worker)
    worker.run_small_scan()
    assert worker.finished_calls[-1][1] is True


# --- the banner's text ----------------------------------------------------------------------

def _w(text):
    return 8 * len(text)          # a fixed-width stand-in; the real font is measured live


def _elide(text, px):
    n = max(1, px // 8 - 1)
    return text if len(text) <= n else text[: n // 2] + "…" + text[len(text) - (n - n // 2):]


def test_banner_text_forms():
    room = 8 * 45
    assert rescan_banner_text({}, [], room, _w, _elide) == (NO_CHANGES, None)
    assert rescan_banner_text({"new": 2, "changed": 1}, [], room, _w, _elide) == (
        "2 new · 1 changed", None)
    text, how = rescan_banner_text({"new": 120, "changed": 130, "missing": 140}, [], room,
                                   _w, _elide)
    assert (text, how) == ("390 changes", "combined")
    text, how = rescan_banner_text({}, ["/m/Audiobooks - Raw"], room, _w, _elide)
    assert text == "Audiobooks - Raw not reachable" and how is None
    text, how = rescan_banner_text({"new": 120}, ["/m/A very long location name for a drive"],
                                   room, _w, _elide)
    assert how == "elided" and "…" in text and text.endswith(" not reachable")
    assert text.startswith("120 new · ")
    assert _w(text + " · Full scan") <= room
    text, _ = rescan_banner_text({}, ["/a", "/b"], room, _w, _elide)
    assert text == "2 locations not reachable"


def test_banner_counts():
    result = {"inserted": [1, 2], "flagged": [3], "relinked": [(1, 2, 3)], "unflagged": [],
              "unsettled": [5], "pending": []}
    assert rescan_counts(result, {"x"}, {"y", "z"}) == {
        "new": 2, "changed": 1, "missing": 1, "moved": 1, "back": 0, "copying": 3}
