"""The file-details notice in the database (review/Plan_261224_locked_field_notice.md
sections 4-5), through the real scanner on real tagged MP3s: the five columns, the notice
worked out in both upserts, Keep and the older build."""
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

from fabulor.db import FILE_NOTICE_BITS, LibraryDB
from fabulor.library.scanner import ScannerWorker

FRAME = bytes([0xFF, 0xFB, 0x90, 0x00]) + bytes(413)      # 128 kbps 44.1 kHz, ~26.1 ms
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEW_COLUMNS = ("file_title", "file_author", "file_narrator", "file_year", "tag_notice",
               "file_rules")


def write_tags(folder, tags):
    """A one-file book with ``tags`` (title/author/narrator/year; absent: no such tag), or
    no tags at all for an empty dict. Rewriting keeps the audio, so the size stays."""
    from mutagen.id3 import ID3, TCOM, TDRC, TIT2, TPE1
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "01.mp3")
    if not os.path.exists(path):
        with open(path, "wb") as fh:
            fh.write(FRAME * 400)
    id3 = ID3()
    for key, frame in (("title", TIT2), ("author", TPE1), ("narrator", TCOM), ("year", TDRC)):
        if tags.get(key):
            id3.add(frame(encoding=3, text=str(tags[key])))
    if tags:
        id3.save(path)
    else:
        try:
            ID3(path).delete()
        except Exception:
            pass
    # A different mtime, so the change check would also see it.
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))


TAGS = {"title": "Dune Messiah", "author": "Frank Herbert", "narrator": "Scott Brick",
        "year": 1969}


class Lib:
    def __init__(self, tmp_path):
        self.root = tmp_path / "books"
        self.root.mkdir()
        self.db_path = str(tmp_path / "lib.db")
        self.db = LibraryDB(self.db_path)
        self.db.add_scan_location(str(self.root))

    def book(self, name, tags=TAGS):
        folder = str(self.root / name)
        write_tags(folder, tags)
        return folder

    def scan(self, force=False):
        ScannerWorker(self.db_path, force_refresh=force).run_scan()

    def mine(self, path, **values):
        """Pryme's edit in Book Detail: the values saved and the book locked (all four
        fields, round G)."""
        b = self.db.get_book_dict(path)
        merged = {"title": b["title"], "author": b["author"], "narrator": b["narrator"] or "",
                  "year": str(b["year"]) if b["year"] is not None else ""}
        merged.update({k: str(v) for k, v in values.items()})
        self.db.update_book_metadata(path, merged["title"], merged["author"],
                                     merged["narrator"], merged["year"])
        self.db.set_metadata_locks(path, True)
        self.db.settle_tag_notice(path)

    def notice(self, path):
        return self.db.get_file_notice(path)

    def all_notices(self):
        with sqlite3.connect(self.db_path) as c:
            return c.execute("SELECT path, tag_notice FROM books WHERE tag_notice <> 0").fetchall()


@pytest.fixture
def lib(tmp_path):
    return Lib(tmp_path)


def _to_old_schema(db_path):
    """The library as the build before this one left it: no notice columns."""
    with sqlite3.connect(db_path) as c:
        for col in NEW_COLUMNS:
            c.execute(f"ALTER TABLE books DROP COLUMN {col}")


def test_an_existing_library_gets_the_columns_and_no_notice_after_a_full_scan(lib):
    a = lib.book("Frank Herbert - Dune Messiah")
    b = lib.book("Frank Herbert - Children of Dune", {**TAGS, "title": "Children of Dune"})
    lib.scan()
    lib.mine(a, title="Dune: Messiah", narrator="Simon Vance")     # differs from the tags
    lib.mine(b, year=1977)
    _to_old_schema(lib.db_path)
    lib.db = LibraryDB(lib.db_path)                                # the update: migration
    with sqlite3.connect(lib.db_path) as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(books)")}
        assert set(NEW_COLUMNS) <= cols
        assert c.execute("SELECT COUNT(*) FROM books WHERE file_title IS NOT NULL").fetchone()[0] == 0
    lib.scan()                                                     # the launch's normal scan
    assert lib.all_notices() == []
    lib.scan(force=True)                                           # a Full scan right after
    assert lib.all_notices() == []
    lib.scan(force=True)
    assert lib.all_notices() == []
    write_tags(a, {**TAGS, "narrator": "Euan Morton"})             # one tag changes
    lib.scan(force=True)
    assert lib.notice(a) == {"narrator": "Euan Morton"}
    assert lib.notice(b) == {}


def test_a_changed_tag_on_a_locked_book_raises_the_changed_fields(lib):
    a = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(a, title="Dune: Messiah", year=1970)
    lib.scan(force=True)
    assert lib.notice(a) == {}
    write_tags(a, {**TAGS, "title": "Dune Messiah (Unabridged)", "author": "F. Herbert"})
    lib.scan(force=True)
    # The edit locked the whole book (round G), so the author's change waits too.
    assert lib.notice(a) == {"title": "Dune Messiah (Unabridged)", "author": "F. Herbert"}
    assert lib.db.get_book_dict(a)["author"] == "Frank Herbert"   # Pryme's value kept
    lib.scan(force=True)                                           # same tags: still waiting
    assert lib.notice(a) == {"title": "Dune Messiah (Unabridged)", "author": "F. Herbert"}


def test_keep_mine_clears_the_notice_until_a_tag_changes_again(lib):
    a = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(a, title="Dune: Messiah")
    write_tags(a, {**TAGS, "title": "Dune Messiah 2"})
    lib.scan(force=True)
    assert lib.notice(a) == {"title": "Dune Messiah 2"}
    lib.db.clear_tag_notice(a)                                     # Keep mine
    lib.scan(force=True)
    assert lib.notice(a) == {}
    assert lib.db.get_book_dict(a)["title"] == "Dune: Messiah"
    write_tags(a, {**TAGS, "title": "Dune Messiah 3"})
    lib.scan(force=True)
    assert lib.notice(a) == {"title": "Dune Messiah 3"}


def test_a_tag_back_to_the_locked_value_or_gone_and_edits_to_the_files_value(lib):
    a = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(a, title="Dune: Messiah", narrator="Simon Vance")
    write_tags(a, {**TAGS, "title": "Dune Messiah 2", "narrator": "Euan Morton"})
    lib.scan(force=True)
    assert lib.notice(a) == {"title": "Dune Messiah 2", "narrator": "Euan Morton"}
    write_tags(a, {**TAGS, "title": "Dune: Messiah", "narrator": None})
    lib.scan(force=True)
    # The title tag now says what Pryme locked: nothing to offer. The narrator tag is
    # gone: the stored file value and its notice stay.
    assert lib.notice(a) == {"narrator": "Euan Morton"}
    lib.mine(a, narrator="Euan Morton")                            # edited to the file's value
    assert lib.notice(a) == {}


def test_unlocking_drops_the_field(lib):
    a = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(a, year=1970)
    write_tags(a, {**TAGS, "year": 1971})
    lib.scan(force=True)
    assert lib.notice(a) == {"year": "1971"}
    lib.db.set_metadata_locks(a, False)
    lib.db.settle_tag_notice(a)
    assert lib.notice(a) == {}


def test_a_folder_rename_never_raises_a_notice(lib):
    untagged = lib.book("Some Author - Some Title", {})
    tagged = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(untagged, title="My Own Title")
    lib.mine(tagged, title="Dune: Messiah")
    for i in range(3):
        for old in (untagged, tagged):
            new = os.path.join(os.path.dirname(old), f"Renamed {i} - {os.path.basename(old)}")
            shutil.move(old, new)
        untagged = os.path.join(lib.root, f"Renamed {i} - {os.path.basename(untagged)}")
        tagged = os.path.join(lib.root, f"Renamed {i} - {os.path.basename(tagged)}")
        lib.scan(force=bool(i % 2))
        assert lib.all_notices() == [], f"rename {i}"
    with sqlite3.connect(lib.db_path) as c:
        assert c.execute("SELECT file_title FROM books WHERE path = ?",
                         (untagged,)).fetchone() == (None,)


def test_both_upserts_give_the_same_rows(tmp_path):
    steps = [
        {"title": "T", "author": "A", "narrator": "N", "year": 2000,
         "file_title": "T", "file_author": "A", "file_narrator": "N", "file_year": 2000, "file_rules": 1},
        "lock",
        {"title": "T2", "author": "A", "narrator": "", "year": 2001,
         "file_title": "T2", "file_author": "A", "file_narrator": "", "file_year": 2001, "file_rules": 1},
        {"title": "Mine", "author": "A2", "narrator": "N", "year": None,
         "file_title": "Mine", "file_author": "A2", "file_narrator": None, "file_year": None, "file_rules": 1},
        {"title": "T3", "author": "A2", "narrator": "N3", "year": 2003,
         "file_title": " T3 ", "file_author": "A2", "file_narrator": "N3", "file_year": 2003, "file_rules": 1},
    ]
    rows = []
    for single in (True, False):
        db = LibraryDB(str(tmp_path / f"{single}.db"))
        for step in steps:
            if step == "lock":
                db.update_book_metadata("/b", "Mine", "A", "Mine N", "1999")
                db.set_metadata_locks("/b", True)
                continue
            data = {"path": "/b", "folder_name_raw": "A - T", "duration": 10.0,
                    "progress": None, "cover_path": None, **step}
            (db.upsert_book if single else db.upsert_books_batch)(
                data if single else [data])
        with sqlite3.connect(str(tmp_path / f"{single}.db")) as c:
            rows.append(c.execute(
                "SELECT title, author, narrator, year, file_title, file_author, "
                "file_narrator, file_year, tag_notice FROM books").fetchall())
    assert rows[0] == rows[1]
    assert rows[0][0][8] == FILE_NOTICE_BITS["title"] | FILE_NOTICE_BITS["author"] \
        | FILE_NOTICE_BITS["narrator"] | FILE_NOTICE_BITS["year"]


def _main_source(tmp_path):
    """The main branch's src/, or None where git or the branch isn't there."""
    try:
        subprocess.run(["git", "-C", ROOT, "rev-parse", "--verify", "main"], check=True,
                       capture_output=True)
        out = tmp_path / "main"
        out.mkdir()
        archive = subprocess.run(["git", "-C", ROOT, "archive", "main", "src"], check=True,
                                 capture_output=True).stdout
        subprocess.run(["tar", "-x", "-C", str(out)], input=archive, check=True)
        return out / "src"
    except (OSError, subprocess.CalledProcessError):
        return None


def test_the_main_build_still_opens_the_library_and_rereads_a_book(lib, tmp_path):
    src = _main_source(tmp_path)
    if src is None:
        pytest.skip("no main branch to run")
    a = lib.book("Frank Herbert - Dune Messiah")
    lib.scan()
    lib.mine(a, title="Dune: Messiah")
    write_tags(a, {**TAGS, "title": "Dune Messiah 2"})
    lib.scan(force=True)
    assert lib.notice(a) == {"title": "Dune Messiah 2"}
    script = (
        "import sys\n"
        "from fabulor.db import LibraryDB\n"
        "from fabulor.library.scanner import ScannerWorker\n"
        "db = LibraryDB(sys.argv[1])\n"
        "books = db.get_all_books()\n"
        "assert [b.title for b in books] == ['Dune: Messiah'], [b.title for b in books]\n"
        "ScannerWorker(sys.argv[1], force_refresh=True).run_scan()\n"
        "print('ok', db.get_book(sys.argv[2]).title)\n")
    env = {**os.environ, "PYTHONPATH": str(src), "QT_QPA_PLATFORM": "offscreen"}
    r = subprocess.run([sys.executable, "-c", script, lib.db_path, a], env=env,
                       capture_output=True, text=True, cwd=str(tmp_path), timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]
    assert r.stdout.strip().endswith("ok Dune: Messiah")
    # Its notice is still there for this build.
    assert lib.notice(a) == {"title": "Dune Messiah 2"}
