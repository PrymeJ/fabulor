"""The change check's fingerprints (review/Plan_261223_change_aware_rescan.md sections 3 and
4): folder_fingerprint (scandir) agrees with content_fingerprint; is_readable_sig and
fingerprint_unchanged; content_shape survives whole quarter-hour time shifts (a FAT/exFAT
drive after a DST or time-zone change). Shifts are synthetic (os.utime): no FAT drive."""
import os

from fabulor.db import LibraryDB
from fabulor.library.scanner import (ScannerWorker, content_fingerprint, folder_fingerprint,
                                     fingerprint_unchanged, is_readable_sig, stored_sig)

from test_scanner_relink import _write_mp3
from test_small_scan import _small

AUDIO = ScannerWorker.AUDIO_EXTS


def _book(tmp_path, name="A - Book"):
    d = tmp_path / name
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    _write_mp3(d / "02.mp3", 40)
    (d / "cover.jpg").write_bytes(b"\xff\xd8 jpeg")
    (d / "notes.txt").write_text("ignored")
    (d / "._01.mp3").write_bytes(b"\0" * 10)        # hidden: ignored
    os.mkdir(d / "extras")                           # a subfolder: ignored
    return d


def _shift(d, seconds):
    for f in d.iterdir():
        st = f.stat()
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + int(seconds * 1e9)))


def test_scandir_and_list_agree(tmp_path):
    d = _book(tmp_path)
    files = [f for f in d.iterdir() if f.is_file()]
    assert folder_fingerprint(d, AUDIO) == content_fingerprint(files, AUDIO)
    assert folder_fingerprint(tmp_path / "nope", AUDIO) is None


def test_readable_and_unchanged():
    assert is_readable_sig("abc")
    assert not is_readable_sig("") and not is_readable_sig(None)
    assert not is_readable_sig("!abc")
    assert stored_sig("abc", True) == "abc" and stored_sig("abc", False) == "!abc"
    assert stored_sig(None, False) == ""
    assert fingerprint_unchanged("abc", "abc") and fingerprint_unchanged("!abc", "abc")
    assert not fingerprint_unchanged("abc", "abd") and not fingerprint_unchanged("!abc", "abd")
    assert not fingerprint_unchanged("", "abc") and not fingerprint_unchanged(None, "abc")
    assert not fingerprint_unchanged("abc", None)


def test_shape_survives_whole_hour_and_quarter_hour_shifts(tmp_path):
    d = _book(tmp_path)
    sig0, shape0 = folder_fingerprint(d, AUDIO)
    for seconds in (3600, -3600, 2 * 3600, 900, -5 * 3600 - 1800):
        _shift(d, seconds)
        sig, shape = folder_fingerprint(d, AUDIO)
        assert sig != sig0 and shape == shape0, seconds
        _shift(d, -seconds)
    assert folder_fingerprint(d, AUDIO) == (sig0, shape0)
    _shift(d, 7 * 60)                                # not a quarter hour: a real change
    assert folder_fingerprint(d, AUDIO)[1] != shape0


def test_a_same_size_rewrite_changes_both(tmp_path):
    d = _book(tmp_path)
    sig0, shape0 = folder_fingerprint(d, AUDIO)
    f = d / "01.mp3"
    data = bytearray(f.read_bytes())
    data[-1] ^= 0xFF                                 # same size, different bytes
    st = f.stat()
    f.write_bytes(bytes(data))
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 37_000_000_000))
    sig, shape = folder_fingerprint(d, AUDIO)
    assert sig != sig0 and shape != shape0


def test_a_flagged_book_back_with_shifted_times_is_unflagged_at_once(tmp_path):
    """A flagged book on a FAT drive comes back after a DST change: the same files with
    their times an hour off. Unflagged at once, its stored fingerprint updated."""
    import shutil
    from test_small_scan import _library
    db, loc, (a, _b) = _library(tmp_path)
    shape = db.get_content_shape_map([str(a)])[str(a)]
    away = tmp_path / "away"
    shutil.move(str(a), str(away))
    db.mark_books_missing([str(a)])
    shutil.move(str(away), str(a))
    _shift(a, 3600)
    worker = _small(db, wait=False)
    got = []
    worker.result.connect(got.append)
    worker.run_small_scan()
    assert got[0]["unflagged"] == [str(a)] and got[0]["reread"] == []
    assert db.get_content_sig_map([str(a)])[str(a)] == folder_fingerprint(a, AUDIO)[0]
    assert db.get_content_shape_map([str(a)])[str(a)] == shape


def test_fingerprint_rows_and_set_fingerprints(tmp_path):
    db = LibraryDB(str(tmp_path / "library.db"))
    db.upsert_book({"path": "/l/A - B", "title": "B", "content_sig": "s", "content_shape": "h"})
    db.upsert_book({"path": "/m/C - D", "title": "D", "content_sig": "!x"})
    rows = {r["path"]: r for r in db.get_fingerprint_rows()}
    assert rows["/l/A - B"]["content_shape"] == "h" and rows["/m/C - D"]["content_sig"] == "!x"
    assert [r["path"] for r in db.get_fingerprint_rows(["/l"])] == ["/l/A - B"]
    db.set_fingerprints([("/l/A - B", "s2", "h2")])
    assert db.get_content_sig_map(["/l/A - B", "/m/C - D"]) == {"/l/A - B": "s2"}
    assert db.get_content_shape_map(["/l/A - B"]) == {"/l/A - B": "h2"}
    assert [r["path"] for r in db.get_fingerprint_rows(paths=["/m/C - D"])] == ["/m/C - D"]
    assert db.get_fingerprint_rows(paths=[]) == []
    # Guarded: only a row still holding the checked value is rewritten.
    db.set_fingerprints([("/l/A - B", "s3", "h3", "s-old")])
    assert db.get_content_sig_map(["/l/A - B"]) == {"/l/A - B": "s2"}
    db.set_fingerprints([("/l/A - B", "s3", "h3", "s2"), ("/m/C - D", "!y", "hy", "!x")])
    assert db.get_content_sig_map(["/l/A - B"]) == {"/l/A - B": "s3"}
    assert [r["content_sig"] for r in db.get_fingerprint_rows(paths=["/m/C - D"])] == ["!y"]
