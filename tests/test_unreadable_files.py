"""A file of a known book that can't be read for a moment costs the book nothing, and a file
that got shorter isn't believed while it may still be being copied (TODO.md 2026-12-29, done
2026-12-30). Real scans of real files in a temp library; what the player and the window do with
such files is in test_realapp_unreadable.py."""
import os
import shutil

import pytest
from mutagen.id3 import APIC, ID3, TCOM, TDRC, TIT2, TPE1

from fabulor.config import Config
from fabulor.db import LibraryDB
from fabulor.library.freshness import check_folder
from fabulor.library.relink import convert_kept
from fabulor.library.scanner import (REREAD_NOW, SHORTENED_MARK, UNREADABLE_MARK, ScannerWorker)

from realapp_driver import cover_jpeg
from test_scanner_relink import _write_mp3

POS = {"01.mp3": 30.0, "02.mp3": 90.0, "03.mp3": 150.0}


def _tag(path):
    tags = ID3()
    tags.add(TIT2(encoding=3, text="Real Title"))
    tags.add(TPE1(encoding=3, text="Real Author"))
    tags.add(TCOM(encoding=3, text="Real Narrator"))
    tags.add(TDRC(encoding=3, text="1999"))
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover_jpeg("red")))
    tags.save(path)


def differences(a, b):
    """Every column that isn't the same. Lengths may differ by the milliseconds that adding
    up stored lengths rounds off."""
    assert {t: len(rows) for t, rows in a.items()} == {t: len(rows) for t, rows in b.items()}
    return {(t, i, k): (row[k], b[t][i][k])
            for t in a for i, row in enumerate(a[t]) for k in row
            if (row[k] != pytest.approx(b[t][i][k], abs=0.01) if k == "duration"
                else row[k] != b[t][i][k])}


class Book:
    def __init__(self, tmp_path, parts, pos):
        self.db = LibraryDB(str(tmp_path / "library.db"))
        self.loc = tmp_path / "books"
        self.dir = self.loc / "Folder Author - Folder Title"
        self.dir.mkdir(parents=True)
        self.db.add_scan_location(str(self.loc))
        for i in range(parts):
            _write_mp3(self.dir / f"{i + 1:02}.mp3", 60)
            _tag(self.dir / f"{i + 1:02}.mp3")
        self.scan(full=True)
        self.path = str(self.dir)
        self.id = self.db.get_book_id(self.path)
        self.db.update_progress(self.path, pos)
        Config().set_last_position(self.id, pos)

    def scan(self, full=False):
        """Returns (files_changed payloads, recheck_later payloads)."""
        w = ScannerWorker(str(self.db.db_path), force_refresh=full, **(
            {} if full else dict(locations=[], wait=False, reread={self.path: REREAD_NOW})))
        changed, later = [], []
        w.files_changed.connect(changed.append)
        w.recheck_later.connect(later.append)
        (w.run_scan if full else w.run_small_scan)()
        return changed, later

    def sig(self):
        return self.db.get_fingerprint_rows(paths=[self.path])[0]["content_sig"]

    def check(self):
        row = self.db.get_fingerprint_rows(paths=[self.path])[0]
        return check_folder(self.path, row["content_sig"], row["content_shape"],
                            ScannerWorker.AUDIO_EXTS)[0]

    def everything(self):
        """All that is stored of the book, but for the files' own fingerprint."""
        with self.db._get_conn() as conn:
            rows = {t: [dict(r) for r in conn.execute(f"SELECT * FROM {t}")]
                    for t in ("books", "book_files", "book_covers")}
        for r in rows["books"]:
            del r["content_sig"], r["content_shape"]
        for r in rows["book_files"]:
            r.pop("id", None)
        return rows

    def positions(self):
        return (self.db.get_book_by_id(self.id).progress, Config().get_last_position(self.id))

    def durations(self):
        return [round(r["duration_ms"] / 1000) for r in self.db.get_book_files(self.path)]


def damage(path, how):
    healthy = path.read_bytes()
    if how == "zeros":
        path.write_bytes(bytes(len(healthy)))
    elif how == "empty":
        path.write_bytes(b"")
    elif how == "no permission":
        path.chmod(0)
    return healthy


def repair(path, healthy):
    path.chmod(0o644)
    path.write_bytes(healthy)


@pytest.fixture
def quiet(monkeypatch):
    """As if every folder had been unchanged for 10 minutes."""
    monkeypatch.setattr(ScannerWorker, "UNREADABLE_QUIET_S", 0.0)


# --- 1: an unreadable file ------------------------------------------------------------------

@pytest.mark.parametrize("full", [False, True], ids=["watcher", "full scan"])
@pytest.mark.parametrize("how", ["zeros", "empty", "no permission"])
@pytest.mark.parametrize("parts, bad, pos", [
    (1, [1], 30.0), (3, [1], 150.0), (3, [2], 90.0), (3, [2], 150.0), (3, [3], 150.0),
    (3, [1, 2, 3], 90.0)])
def test_an_unreadable_file_costs_the_book_nothing(tmp_path, quiet, parts, bad, pos, how, full):
    if how == "no permission" and os.geteuid() == 0:
        pytest.skip("root reads everything")
    book = Book(tmp_path, parts, pos)
    before = book.everything()
    assert before["books"][0]["title"] == "Real Title" and before["books"][0]["cover_path"]
    files = [book.dir / f"{i:02}.mp3" for i in bad]
    healthy = [damage(f, how) for f in files]

    changed, later = book.scan(full)
    assert differences(before, book.everything()) == {}
    assert book.positions() == (pos, pos)
    assert changed == [] and later == []
    assert book.sig().startswith(UNREADABLE_MARK)

    for f, data in zip(files, healthy):
        repair(f, data)
    changed, _ = book.scan(full)
    assert differences(before, book.everything()) == {}
    assert book.positions() == (pos, pos)
    assert changed == [] and not book.sig().startswith(UNREADABLE_MARK)


def test_a_repaired_file_is_noticed_without_a_scan(tmp_path, quiet):
    book = Book(tmp_path, 3, 90.0)
    healthy = damage(book.dir / "02.mp3", "zeros")
    book.scan()
    assert book.check() != "changed", "not read over and over while nothing changes"
    repair(book.dir / "02.mp3", healthy)
    os.utime(book.dir / "02.mp3", (1, 1))
    assert book.check() == "changed"


def test_a_book_moved_after_an_unreadable_file_is_still_the_same_book(tmp_path, quiet):
    """The stored length was wrong by then, so the moved folder matched nothing: a second book,
    with the history left on the first."""
    book = Book(tmp_path, 3, 30.0)            # a book under a minute is never matched
    healthy = damage(book.dir / "01.mp3", "zeros")
    book.scan()
    repair(book.dir / "01.mp3", healthy)
    new = book.loc / "Elsewhere"
    shutil.move(book.dir, new)
    book.scan(full=True)
    assert book.db.get_book_id(str(new)) == book.id
    assert book.db.get_book_by_id(book.id).progress == 30.0


def test_a_new_books_unreadable_file_is_still_left_out(tmp_path, quiet):
    book = Book(tmp_path, 1, 30.0)
    other = book.loc / "B - New"
    other.mkdir()
    for i in (1, 2, 3):
        _write_mp3(other / f"{i:02}.mp3", 60)
    damage(other / "02.mp3", "zeros")
    book.scan(full=True)
    assert [os.path.basename(r["file_path"]) for r in book.db.get_book_files(str(other))] \
        == ["01.mp3", "03.mp3"]


# --- 2: a file that got shorter -------------------------------------------------------------

@pytest.mark.parametrize("full", [False, True], ids=["watcher", "full scan"])
@pytest.mark.parametrize("parts, bad, pos", [(1, 1, 50.0), (3, 2, 110.0), (3, 1, 150.0)])
def test_a_file_that_just_got_shorter_keeps_its_length_until_it_holds_still(
        tmp_path, monkeypatch, parts, bad, pos, full):
    book = Book(tmp_path, parts, pos)
    before = book.everything()
    f = book.dir / f"{bad:02}.mp3"
    data = f.read_bytes()
    f.write_bytes(data[:len(data) // 2])

    changed, later = book.scan(full)
    assert differences(before, book.everything()) == {}
    assert book.positions() == (pos, pos)
    assert changed == []
    assert 590 < later[0][book.path] <= 600, "asks to be read again after the 10 minutes"
    assert book.sig().startswith(SHORTENED_MARK)
    assert book.check() == "unchanged", "not read again before that"

    monkeypatch.setattr(ScannerWorker, "UNREADABLE_QUIET_S", 0.0)       # 10 minutes later
    assert book.check() == "changed", "after a restart too, where no timer is left"
    changed, later = book.scan(full)
    assert len(changed) == 1 and later == []
    assert not book.sig().startswith(UNREADABLE_MARK)
    assert book.db.get_book(book.path).duration == pytest.approx(60 * parts - 30, abs=2)


def test_a_copy_that_finishes_in_time_changes_nothing(tmp_path):
    book = Book(tmp_path, 1, 50.0)
    before = book.everything()
    f = book.dir / "01.mp3"
    data = f.read_bytes()
    f.write_bytes(data[:len(data) // 2])
    book.scan()
    f.write_bytes(data)
    changed, later = book.scan()
    assert differences(before, book.everything()) == {}
    assert changed == [] and later == []
    assert not book.sig().startswith(UNREADABLE_MARK)


def test_a_change_dated_in_the_future_is_believed_at_once(tmp_path, monkeypatch):
    """Else a wrong clock would keep the old length for good."""
    import fabulor.library.scanner as scanner_mod
    book = Book(tmp_path, 1, 10.0)
    f = book.dir / "01.mp3"
    data = f.read_bytes()
    f.write_bytes(data[:len(data) // 2])
    import time
    monkeypatch.setattr(scanner_mod, "last_change", lambda folder: time.time() + 86400)
    _, later = book.scan()
    assert later == []
    assert book.db.get_book(book.path).duration == pytest.approx(30, abs=1)


# --- A: the shorter length accepted, the place in the book kept -----------------------------

def _cut(book, name):
    f = book.dir / name
    data = f.read_bytes()
    f.write_bytes(data[:len(data) // 2])
    return f, data


@pytest.mark.parametrize("parts, name, pos", [(1, "01.mp3", 50.0), (3, "03.mp3", 170.0)])
def test_a_position_past_the_accepted_end_stays(tmp_path, quiet, parts, name, pos):
    book = Book(tmp_path, parts, pos)
    f, data = _cut(book, name)
    book.scan()
    assert book.db.get_book(book.path).duration < pos
    assert book.positions() == (pytest.approx(pos), pytest.approx(pos))
    f.write_bytes(data)
    book.scan()
    assert book.positions() == (pytest.approx(pos, abs=.1), pytest.approx(pos, abs=.1))


def test_a_position_in_an_earlier_file_comes_back_with_the_file(tmp_path, quiet):
    """Those seconds are the next file's now, so the position waits at the cut file's end."""
    book = Book(tmp_path, 3, 110.0)
    f, data = _cut(book, "02.mp3")
    book.scan()
    assert book.positions()[1] == pytest.approx(90, abs=2)
    f.write_bytes(data)
    book.scan()
    assert book.positions() == (pytest.approx(110, abs=.1), pytest.approx(110, abs=.1))


def test_the_place_stays_known_for_the_loaded_book(tmp_path, quiet):
    """The player holds the cut file's end while the stored position never moved: the window
    needs the place too, or it writes that end over it (found in the real window)."""
    book = Book(tmp_path, 1, 50.0)
    f, data = _cut(book, "01.mp3")
    book.scan()
    f.write_bytes(data)
    book.scan()
    assert Config().get_kept_position(book.id)["offset"] == pytest.approx(50.0)


def test_a_position_moved_since_is_not_taken_back(tmp_path, quiet):
    book = Book(tmp_path, 3, 110.0)
    f, data = _cut(book, "02.mp3")
    book.scan()
    book.db.update_progress(book.path, 20.0)
    Config().set_last_position(book.id, 20.0)
    f.write_bytes(data)
    book.scan()
    assert book.positions() == (20.0, 20.0)
    assert Config().get_kept_position(book.id) is None


def test_convert_kept_returns_to_the_file_wherever_it_starts_now():
    a, b, c = ("01", 60.0), ("02", 60.0), ("03", 60.0)
    short = ("02", 30.0)
    pos, kept = convert_kept([a, b, c], [a, short, c], 110.0, None)
    assert pos == pytest.approx(90.05) and kept["file"] == "02" and kept["offset"] == 50.0
    assert convert_kept([a, short, c], [("00", 10.0), a, b, c], pos, kept) \
        == (pytest.approx(120.0), None)
    # Longer again, but still not long enough: it waits at the new end.
    pos2, kept2 = convert_kept([a, short, c], [a, ("02", 40.0), c], pos, kept)
    assert kept2["offset"] == 50.0 and kept2["end"] == 100.0
