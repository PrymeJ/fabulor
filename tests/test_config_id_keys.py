"""Per-book settings keyed by books.id — review/Spec_261118_book_identity.md section 5.

Position, speed and the per-book EQ/balance settings used to be QSettings keys built from the
book's folder path ("pos_/mnt/.../Book"), so a folder move stranded them. They are now keyed by
id ("pos_id_42"), and ``Config.migrate_path_keys_to_ids`` converts the old keys once, after
backing the settings file up. ``conftest.py`` binds Config's QSettings to a per-test INI file.
"""
import os

from fabulor.config import Config


def _seed_old_keys(cfg):
    s = cfg.settings
    s.setValue("pos_/lib/Author - Book", 1234.5)
    s.setValue("speed_/lib/Author - Book", 1.4)
    s.setValue("eq_mode_/lib/Author - Book", "custom")
    s.setValue("balance_/lib/Author - Book", -0.25)
    s.setValue("eq_gain_100_/lib/Author - Book", 2.0)
    s.setValue("eq_gain_1000_/lib/Author - Book", 3.5)
    s.setValue("pos_/lib/Gone Book", 99.0)       # no books row
    s.setValue("last_book", "/lib/Author - Book")
    s.setValue("speed_increment", 0.05)          # not a per-book key
    s.sync()


def test_migration_converts_path_keys_to_id_keys():
    cfg = Config()
    _seed_old_keys(cfg)
    converted, dropped = cfg.migrate_path_keys_to_ids({"/lib/Author - Book": 7})

    assert (converted, dropped) == (6, 1)
    assert cfg.get_last_position(7) == 1234.5
    assert cfg.get_book_speed(7) == 1.4
    assert cfg.get_book_eq_mode(7) == "custom"
    assert cfg.get_book_balance(7) == -0.25
    assert cfg.get_book_eq_gain_100(7) == 2.0
    assert cfg.get_book_eq_gain_1000(7) == 3.5
    assert cfg.get_book_eq_gain_8000(7) is None
    assert cfg.get_last_book_id() == 7
    keys = cfg.settings.allKeys()
    assert not [k for k in keys if "/lib/" in k], keys
    assert "last_book" not in keys
    assert cfg.get_speed_increment() == 0.05


def test_migration_backs_up_the_settings_file_first():
    cfg = Config()
    _seed_old_keys(cfg)
    cfg.migrate_path_keys_to_ids({"/lib/Author - Book": 7})
    backup = cfg.settings.fileName() + ".bak-pre-id-keys"
    assert os.path.exists(backup)
    with open(backup, encoding="utf-8") as f:
        assert "Gone%20Book" in f.read()  # the dropped key survives in the backup


def test_migration_runs_once():
    cfg = Config()
    _seed_old_keys(cfg)
    cfg.migrate_path_keys_to_ids({"/lib/Author - Book": 7})
    cfg.settings.setValue("pos_/lib/Author - Book", 1.0)  # an old build wrote a path key again
    assert cfg.migrate_path_keys_to_ids({"/lib/Author - Book": 7}) == (0, 0)
    assert cfg.get_last_position(7) == 1234.5


def test_existing_id_key_wins_over_old_path_key():
    cfg = Config()
    cfg.settings.setValue("pos_id_7", 50.0)
    cfg.settings.setValue("pos_/lib/Author - Book", 1234.5)
    cfg.migrate_path_keys_to_ids({"/lib/Author - Book": 7})
    assert cfg.get_last_position(7) == 50.0


def test_last_book_without_a_row_is_dropped():
    cfg = Config()
    cfg.settings.setValue("last_book", "/lib/Moved Away")
    cfg.migrate_path_keys_to_ids({})
    assert cfg.get_last_book_id() is None
    assert "last_book" not in cfg.settings.allKeys()


def test_none_book_id_reads_defaults_and_drops_writes():
    cfg = Config()
    cfg.set_last_position(None, 10.0)
    cfg.set_book_speed(None, 2.0)
    cfg.set_book_eq_mode(None, "off")
    assert cfg.get_last_position(None) == 0.0
    assert cfg.get_book_speed(None) is None
    assert cfg.get_book_eq_mode(None) == "global"
    assert [k for k in cfg.settings.allKeys() if "id_" in k] == []


def test_last_book_id_round_trip_and_clear():
    cfg = Config()
    cfg.set_last_book_id(42)
    assert cfg.get_last_book_id() == 42
    cfg.set_last_book_id(None)
    assert cfg.get_last_book_id() is None


def test_db_path_id_map_and_lookups(tmp_path):
    from fabulor.db import LibraryDB
    db = LibraryDB(tmp_path / "library.db")
    for p in ("/lib/A - One", "/lib/B - Two"):
        db.upsert_book({"path": p, "folder_name_raw": p.rsplit("/", 1)[1], "title": "t",
                        "author": "a", "narrator": "", "duration": 10.0, "cover_path": "",
                        "year": None})
    db.set_book_excluded("/lib/B - Two", True)  # flags don't hide a book from the map
    m = db.get_path_id_map()
    assert set(m) == {"/lib/A - One", "/lib/B - Two"}
    assert db.get_book_id("/lib/B - Two") == m["/lib/B - Two"]
    assert db.get_book_by_id(m["/lib/A - One"]).path == "/lib/A - One"
    assert db.get_book_by_id(None) is None
    assert db.get_book_id("/nope") is None


# --------------------------------------------------------------------------- reads by id

def _db_with_book(tmp_path, path):
    from fabulor.db import LibraryDB
    db = LibraryDB(tmp_path / "library.db")
    db.upsert_book({"path": path, "folder_name_raw": path.rsplit("/", 1)[1], "title": "t",
                    "author": "a", "narrator": "", "duration": 10.0, "cover_path": "",
                    "year": None})
    return db, db.get_book_id(path)


def test_tag_prefix_returns_the_books_current_path(tmp_path):
    db, bid = _db_with_book(tmp_path, "/lib/A - One")
    db.add_book_tag("/lib/A - One", "scifi", book_id=bid)
    with db._get_conn() as c:  # a path change that left book_tags' text copy behind
        c.execute("UPDATE books SET path = '/lib/A - One (moved)' WHERE id = ?", (bid,))
    assert db.get_paths_for_tag_prefix("sci") == {"/lib/A - One (moved)"}


def test_tag_limit_counts_by_book_id(tmp_path):
    db, bid = _db_with_book(tmp_path, "/lib/A - One")
    for i in range(5):
        assert db.add_book_tag("/lib/A - One", f"t{i}", book_id=bid) == "ok"
    with db._get_conn() as c:
        c.execute("UPDATE books SET path = '/lib/moved' WHERE id = ?", (bid,))
    assert db.add_book_tag("/lib/moved", "t5") == "book_limit"


# --------------------------------------------------------------------------- startup restore

def test_restorable_last_book(tmp_path):
    from fabulor.app import restorable_last_book
    loc = tmp_path / "lib"
    book = loc / "A - One"
    book.mkdir(parents=True)
    db, bid = _db_with_book(tmp_path, str(book))
    db.add_scan_location(str(loc))
    cfg = Config()

    assert restorable_last_book(db, cfg) == ""        # nothing remembered
    cfg.set_last_book_id(bid)
    assert restorable_last_book(db, cfg) == str(book)
    cfg.set_last_book_id(bid + 100)
    assert restorable_last_book(db, cfg) == ""        # no such row


def test_restorable_last_book_after_a_move_while_closed(tmp_path):
    """The folder moved with the app closed: no scan has run, the row still holds the old
    path, so nothing is restored and nothing raises."""
    from fabulor.app import restorable_last_book
    loc = tmp_path / "lib"
    book = loc / "A - One"
    book.mkdir(parents=True)
    db, bid = _db_with_book(tmp_path, str(book))
    db.add_scan_location(str(loc))
    cfg = Config()
    cfg.set_last_book_id(bid)
    book.rename(loc / "A - One (moved)")
    assert restorable_last_book(db, cfg) == ""


def test_a_deleted_books_id_is_never_reused(tmp_path):
    """Per-book settings are keyed by id, so a new book must never get a deleted book's id
    (it would inherit its position, speed and EQ). books.id is AUTOINCREMENT, which
    guarantees this; a table rebuild that drops AUTOINCREMENT would break it silently."""
    db, old_id = _db_with_book(tmp_path, "/lib/Newest")
    cfg = Config()
    cfg.set_last_position(old_id, 5000.0)
    cfg.set_book_speed(old_id, 1.8)
    cfg.set_book_eq_mode(old_id, "custom")
    with db._get_conn() as c:
        c.execute("DELETE FROM books WHERE id = ?", (old_id,))
    db.upsert_book({"path": "/lib/Brand New", "folder_name_raw": "Brand New", "title": "t",
                    "author": "a", "narrator": "", "duration": 10.0, "cover_path": "",
                    "year": None})
    new_id = db.get_book_id("/lib/Brand New")
    assert new_id != old_id
    assert cfg.get_last_position(new_id) == 0.0
    assert cfg.get_book_speed(new_id) is None
    assert cfg.get_book_eq_mode(new_id) == "global"
