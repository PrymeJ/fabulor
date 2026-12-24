"""Years from tags (round G, 2026-12-24): any four-digit year from 1000 to 2100 (was
1800-2030, while Book Detail accepts any year). Values with no four-digit year are ignored.
A locked book read under the old range gets no notice from the new one."""
import os
import sqlite3

import pytest

from fabulor.db import FILE_RULES, LibraryDB
from fabulor.library.scanner import ScannerWorker

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)


@pytest.mark.parametrize("raw,year", [
    ("1726", 1726), ("1605", 1605), ("1726-10-28", 1726), ("2100", 2100), ("1000", 1000),
    ("0999", None), ("2101", None), ("c. 18th century", None), ("", None), ("17", None),
])
def test_parse_year(raw, year):
    assert ScannerWorker._parse_year(raw) == year


def _book(folder, year):
    from mutagen.id3 import ID3, TDRC, TIT2, TPE1
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "01.mp3")
    with open(path, "wb") as fh:
        fh.write(FRAME * 200)
    id3 = ID3()
    id3.add(TIT2(encoding=3, text="Gulliver's Travels"))
    id3.add(TPE1(encoding=3, text="Jonathan Swift"))
    id3.add(TDRC(encoding=3, text=year))
    id3.save(path)
    return folder


def test_a_full_date_tag_from_1726_is_read(tmp_path):
    root = tmp_path / "books"
    db = LibraryDB(str(tmp_path / "lib.db"))
    db.add_scan_location(str(root))
    path = _book(str(root / "Jonathan Swift - Gulliver's Travels"), "1726-10-28")
    ScannerWorker(str(db.db_path)).run_scan()
    assert db.get_book_dict(path)["year"] == 1726


def test_a_locked_book_read_under_the_old_range_gets_no_notice(tmp_path):
    root = tmp_path / "books"
    db = LibraryDB(str(tmp_path / "lib.db"))
    db.add_scan_location(str(root))
    path = _book(str(root / "Jonathan Swift - Gulliver's Travels"), "1726")
    ScannerWorker(str(db.db_path)).run_scan()
    db.update_book_metadata(path, "Gulliver's Travels", "Jonathan Swift", "", "1735")
    db.set_metadata_locks(path, True)
    with sqlite3.connect(str(db.db_path)) as c:                  # as the 1800 limit left it
        c.execute("UPDATE books SET file_year = NULL, file_rules = 2")
    ScannerWorker(str(db.db_path), force_refresh=True).run_scan()
    assert db.get_file_notice(path) == {}
    assert db.get_book_dict(path)["year"] == 1735
    with sqlite3.connect(str(db.db_path)) as c:
        assert c.execute("SELECT file_year, file_rules FROM books").fetchone() == (1726, FILE_RULES)
