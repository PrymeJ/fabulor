import os
import re
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta
from contextlib import contextmanager
from .models.book import Book, shows_progress
import platformdirs

# Year bounds for book metadata. Negative years are deliberate (books written before year 0);
# the magnitude cap is what stops a pasted or typed junk value reaching books.year, where it
# persists across restarts and shows up as a "<14451>14451" year-range filter on any year-click
# for that book (2026-07-30, see NOTES.md). Every write path to books.year must go through
# parse_year — the widget validator is a convenience, not the enforcement point.
YEAR_MIN = -9999
YEAR_MAX = 9999


def parse_year(value) -> "int | None":
    """Parse a user-supplied year to int, or None if absent/malformed/out of range.

    Silently drops invalid input rather than raising — a bad year is never worth failing an
    otherwise-valid metadata save over. Accepts a leading minus (str.isdigit() does NOT, which
    is why negative years silently failed to persist before this existed)."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        year = int(text)
    except (TypeError, ValueError):
        return None
    return year if YEAR_MIN <= year <= YEAR_MAX else None



# The file-details notice's fields and their bits in books.tag_notice (Plan_261224 section 5).
FILE_NOTICE_BITS = {"title": 1, "author": 2, "narrator": 4, "year": 8}

# Which reading rules produced a book's file_* values (books.file_rules). 0: not read since
# those columns were added. A read under newer rules stores its values silently the first
# time, so a value that differs only because the rules changed raises no notice (round G).
FILE_RULES = 4                 # 2: multi-file titles from all files' tags; 3: tag
                               # years 1000-2100, was 1800-2030 (round G); 4: a file
                               # that can't be read has no say in the title (round H)


def _tag_notice_case(field, bit, text):
    """One field's bit after a read, from the old row (books.*) and the new tag
    (excluded.file_*): none unless the book is locked; kept as it was when the tag is
    absent; cleared when the tag now equals the locked value; set when the last read was
    under the same rules and its tag was absent or different (a tag appearing for the first
    time counts); else kept as it was (never read, or read under older rules: silent)."""
    if text:
        new = f"NULLIF(excluded.file_{field}, '')"
        mine = f"TRIM(COALESCE(books.{field}, ''))"
    else:
        new = f"excluded.file_{field}"
        mine = f"books.{field}"
    return (f"(CASE WHEN NOT books.{field}_locked THEN 0 "
            f"WHEN {new} IS NULL THEN (books.tag_notice & {bit}) "
            f"WHEN {new} = {mine} THEN 0 "
            f"WHEN books.file_rules = excluded.file_rules "
            f"AND (books.file_{field} IS NULL OR {new} <> books.file_{field}) THEN {bit} "
            f"ELSE (books.tag_notice & {bit}) END)")


# Shared by upsert_book and upsert_books_batch, which must stay identical (CLAUDE.md).
# SET expressions read the old row, so tag_notice compares with the previous file_* values.
_UPSERT_FILE_NOTICE_SET = (
    "file_title=COALESCE(NULLIF(excluded.file_title, ''), books.file_title),\n"
    "                file_author=COALESCE(NULLIF(excluded.file_author, ''), books.file_author),\n"
    "                file_narrator=COALESCE(NULLIF(excluded.file_narrator, ''), books.file_narrator),\n"
    "                file_year=COALESCE(excluded.file_year, books.file_year),\n"
    "                file_rules=COALESCE(excluded.file_rules, books.file_rules),\n"
    "                tag_notice=" + " | ".join(
        _tag_notice_case(f, b, f != "year") for f, b in FILE_NOTICE_BITS.items()) + ",")

# "The book's folder is inside this location." An exact prefix compare, never LIKE: LIKE
# reads "_" as any character and ignores ASCII case, so removing /a/Book_1 also hid the
# books of /a/BookX1 and /a/book_1 (2026-12-29). Bind with _under_args(path).
_UNDER_SQL = "substr(path, 1, length(?)) = ?"


def _under_args(path) -> tuple:
    prefix = str(path).rstrip("/") + "/"
    return (prefix, prefix)


def _starts_with(text) -> str:
    """A LIKE pattern for "starts with ``text``", taken literally: use with ESCAPE '\\'."""
    return re.sub(r"([\\%_])", r"\\\1", text) + "%"


class LibraryDB:
    """Handles all SQLite database operations for the audiobook library."""
    
    def __init__(self, db_path=None):
        if db_path is None:
            # Cross-platform data directory resolution
            data_dir = Path(platformdirs.user_data_dir("fabulor", "fabulor"))
            data_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = data_dir / "library.db"
        else:
            self.db_path = Path(db_path)

        self._create_tables()

    @contextmanager
    def _get_conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _create_tables(self):
        """Initializes the database schema."""
        with self._get_conn() as conn:
            # Stores folders/locations the user wants the app to monitor
            conn.execute("""
                CREATE TABLE IF NOT EXISTS scan_locations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL
                )
            """)
            
            # Stores individual book metadata
            conn.execute("""
                CREATE TABLE IF NOT EXISTS books (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path TEXT UNIQUE NOT NULL,
                    folder_name_raw TEXT,
                    title TEXT,
                    author TEXT,
                    narrator TEXT,
                    duration REAL,
                    progress REAL DEFAULT 0,
                    cover_path TEXT,
                    year INTEGER,
                    date_added DATETIME DEFAULT CURRENT_TIMESTAMP,
                    last_played DATETIME,
                    started_at DATETIME,
                    finished_at DATETIME,
                    chapter_source TEXT DEFAULT 'embedded',
                    is_deleted INTEGER NOT NULL DEFAULT 0
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_books_last_played ON books (last_played)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_books_title ON books (title)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_books_author ON books (author)")
            conn.execute("PRAGMA foreign_keys = ON")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS listening_sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_path TEXT NOT NULL,
                    book_title TEXT,
                    book_author TEXT,
                    book_duration REAL,
                    session_start TEXT NOT NULL,
                    session_end TEXT NOT NULL,
                    position_start REAL,
                    position_end REAL,
                    furthest_position REAL,
                    listened_seconds REAL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_path_start ON listening_sessions (book_path, session_start)")
            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_tags (
                    book_path TEXT NOT NULL,
                    tag TEXT NOT NULL,
                    UNIQUE(book_path, tag)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tags (
                    name TEXT PRIMARY KEY,
                    color TEXT DEFAULT NULL
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_path TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    event_time DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_book_events_book_path ON book_events (book_path)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_book_events_event_type ON book_events (event_type)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_covers (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_path   TEXT NOT NULL,
                    file_path   TEXT NOT NULL,
                    is_locked   INTEGER NOT NULL DEFAULT 0,
                    is_active   INTEGER NOT NULL DEFAULT 0,
                    fit_mode    TEXT NOT NULL DEFAULT 'fit',
                    sort_order  INTEGER NOT NULL DEFAULT 0,
                    added_at    TEXT NOT NULL,
                    FOREIGN KEY (book_path) REFERENCES books(path) ON DELETE CASCADE
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_book_covers_book_path ON book_covers(book_path)")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_files (
                    book_path TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    sort_order INTEGER NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    cumulative_start_ms INTEGER NOT NULL,
                    title TEXT,
                    PRIMARY KEY (book_path, file_path)
                )
            """)

            # Flat date -> 0|1 grid for the 364-day streak panel. Maintained
            # incrementally by write/delete paths; full rebuild on day_start_hour
            # change or cache-date mismatch. See build_streak_grid_cache.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS streak_grid_cache (
                    date TEXT PRIMARY KEY,
                    listened INTEGER NOT NULL DEFAULT 0
                )
            """)

            # One row per sprint armed (SprintPanel.sprint_started), regardless of
            # outcome (completed/cancelled/failed) — drives the Overall tab's
            # "Sprints" started count. No FK to books: a sprint isn't tied to one
            # specific book in the schema (matches how listening_sessions is the
            # source of truth for "books started" rather than a dedicated table).
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sprint_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT
                )
            """)

            # One row per NATURAL sprint completion (SprintPanel.sprint_expired) —
            # duration_s is the elapsed wall-clock time at completion (see
            # _trigger_complete). Drives "Sprints" finished count and "Average
            # successful sprint". Deliberately excludes cancelled/failed sprints.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sprint_sessions (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    completed_at TEXT    NOT NULL,
                    duration_s   INTEGER NOT NULL
                )
            """)

            # Migrate: add book_id FK columns to session/event/tag tables
            ls_cols = {row[1] for row in conn.execute("PRAGMA table_info(listening_sessions)").fetchall()}
            if "book_id" not in ls_cols:
                conn.execute("ALTER TABLE listening_sessions ADD COLUMN book_id INTEGER REFERENCES books(id)")
                conn.execute("""
                    UPDATE listening_sessions
                    SET book_id = (SELECT id FROM books WHERE books.path = listening_sessions.book_path)
                    WHERE book_id IS NULL
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_sessions_book_id ON listening_sessions (book_id)")

            be_cols = {row[1] for row in conn.execute("PRAGMA table_info(book_events)").fetchall()}
            if "book_id" not in be_cols:
                conn.execute("ALTER TABLE book_events ADD COLUMN book_id INTEGER REFERENCES books(id)")
                conn.execute("""
                    UPDATE book_events
                    SET book_id = (SELECT id FROM books WHERE books.path = book_events.book_path)
                    WHERE book_id IS NULL
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_book_events_book_id ON book_events (book_id)")

            # Migrate: add 'source' to book_events. Distinguishes a 'finished' event
            # written by playback (reaching EOF) from one set manually via the detail-
            # panel toggle. Backfills to 'playback' — every pre-existing finished event
            # came from EOF. The streak grid counts only source='playback' finishes
            # (a manual finish is bookkeeping, not listening), so manual finishes are
            # invisible to the grid (no fill, no dot); all other finished queries count
            # both. See review/DESIGN_finished_toggle.md.
            if "source" not in be_cols:
                conn.execute(
                    "ALTER TABLE book_events ADD COLUMN source TEXT NOT NULL DEFAULT 'playback'"
                )

            bt_cols = {row[1] for row in conn.execute("PRAGMA table_info(book_tags)").fetchall()}
            if "book_id" not in bt_cols:
                conn.execute("ALTER TABLE book_tags ADD COLUMN book_id INTEGER REFERENCES books(id)")
                conn.execute("""
                    UPDATE book_tags
                    SET book_id = (SELECT id FROM books WHERE books.path = book_tags.book_path)
                    WHERE book_id IS NULL
                """)
                conn.execute("CREATE INDEX IF NOT EXISTS idx_book_tags_book_id ON book_tags (book_id)")

            # Migrate: add is_deleted column if absent
            col_names = {row[1] for row in conn.execute("PRAGMA table_info(books)").fetchall()}
            if "is_deleted" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0"
                )
            if "is_excluded" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN is_excluded INTEGER NOT NULL DEFAULT 0"
                )
            if "title_locked" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN title_locked INTEGER NOT NULL DEFAULT 0"
                )
            if "author_locked" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN author_locked INTEGER NOT NULL DEFAULT 0"
                )
            if "narrator_locked" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN narrator_locked INTEGER NOT NULL DEFAULT 0"
                )
            if "year_locked" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN year_locked INTEGER NOT NULL DEFAULT 0"
                )
            if "is_missing" not in col_names:
                conn.execute(
                    "ALTER TABLE books ADD COLUMN is_missing INTEGER NOT NULL DEFAULT 0"
                )

            # Book identity across folder moves (review/Spec_261118_book_identity.md).
            # content_sig: fingerprint of the folder's files (name, size, mtime_ns),
            # for change-aware scanning; never used for identity.
            if "content_sig" not in col_names:
                conn.execute("ALTER TABLE books ADD COLUMN content_sig TEXT")
            # content_shape: the same fingerprint with mtimes modulo 15 minutes, so a
            # FAT/exFAT clock shift doesn't read as a change (Plan_261223 section 4).
            if "content_shape" not in col_names:
                conn.execute("ALTER TABLE books ADD COLUMN content_shape TEXT")

            # The file-details notice (review/Plan_261224_locked_field_notice.md section 5):
            # what the tags said at the last read (never the folder-name fallback), and the
            # locked fields whose tags changed since, as bits (FILE_NOTICE_BITS). Added empty:
            # a NULL file value means "nothing to compare with", so no book already in the
            # library gets a notice from the update.
            for col, kind in (("file_title", "TEXT"), ("file_author", "TEXT"),
                              ("file_narrator", "TEXT"), ("file_year", "INTEGER")):
                if col not in col_names:
                    conn.execute(f"ALTER TABLE books ADD COLUMN {col} {kind}")
            if "tag_notice" not in col_names:
                conn.execute("ALTER TABLE books ADD COLUMN tag_notice INTEGER NOT NULL DEFAULT 0")
            # file_rules (round G): the reading rules behind file_*. Books read before the
            # column existed were read under rules 1 if any tag value was stored; the rest
            # count as never read, so their first read is silent.
            if "file_rules" not in col_names:
                conn.execute("ALTER TABLE books ADD COLUMN file_rules INTEGER NOT NULL DEFAULT 0")
                conn.execute("UPDATE books SET file_rules = 1 WHERE file_title IS NOT NULL "
                             "OR file_author IS NOT NULL OR file_narrator IS NOT NULL "
                             "OR file_year IS NOT NULL")
            # The four locks go together (Pryme, round G): a book with any field locked has
            # all four locked. Values and notices stay as they are. Runs at every start, so
            # a mixed state written by an older build is evened out too.
            conn.execute("UPDATE books SET title_locked = 1, author_locked = 1, "
                         "narrator_locked = 1, year_locked = 1 "
                         "WHERE (title_locked OR author_locked OR narrator_locked OR year_locked) "
                         "AND NOT (title_locked AND author_locked AND narrator_locked "
                         "AND year_locked)")

            # st_dev / fs_id: which filesystem a location was on at its last walk
            # that found folders. An EMPTY location counts as reachable only if
            # either value still matches (spec 3.1); fs_id 0 means "no information".
            sl_cols = {row[1] for row in conn.execute("PRAGMA table_info(scan_locations)").fetchall()}
            if "st_dev" not in sl_cols:
                conn.execute("ALTER TABLE scan_locations ADD COLUMN st_dev INTEGER")
            if "fs_id" not in sl_cols:
                conn.execute("ALTER TABLE scan_locations ADD COLUMN fs_id INTEGER")

            # One row per relink (a gone row's path moved to a new folder). A wrong
            # relink can't be undone by a later scan, so this is the audit trail.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_relinks (
                    id          INTEGER PRIMARY KEY AUTOINCREMENT,
                    book_id     INTEGER NOT NULL,
                    old_path    TEXT    NOT NULL,
                    new_path    TEXT    NOT NULL,
                    relinked_at TEXT    NOT NULL
                )
            """)

            # A new book that may be an earlier copy's successor (same title, but a
            # duration mismatch or an ambiguous match). Recorded only; the merge UI
            # is deferred. Foreign keys are OFF on normal connections (_get_conn
            # doesn't enable them), so delete/merge paths remove these rows
            # explicitly; the CASCADE clauses are documentation.
            conn.execute("""
                CREATE TABLE IF NOT EXISTS book_copy_candidates (
                    new_book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                    old_book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                    reason      TEXT    NOT NULL,
                    created_at  TEXT    NOT NULL,
                    resolved    INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (new_book_id, old_book_id)
                )
            """)

            # Populate tags table from existing book_tags (idempotent, safe to run each startup)
            conn.execute("""
                INSERT OR IGNORE INTO tags (name)
                SELECT DISTINCT tag FROM book_tags
            """)


    # --- Scan Locations CRUD ---

    def add_scan_location(self, path):
        """Adds a new directory to the scan list."""
        try:
            with self._get_conn() as conn:
                conn.execute("INSERT INTO scan_locations (path) VALUES (?)", (str(path),))
            return True
        except sqlite3.IntegrityError:
            return False

    def get_location_identity(self, path):
        """(st_dev, fs_id) recorded for a scan location at its last walk that found folders,
        or (None, None) when nothing is recorded (or the path isn't a scan location)."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT st_dev, fs_id FROM scan_locations WHERE path = ?", (str(path),)
            ).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def set_location_identity(self, path, st_dev, fs_id):
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE scan_locations SET st_dev = ?, fs_id = ? WHERE path = ?",
                (st_dev, fs_id, str(path)),
            )

    def restore_books_under_path(self, path):
        """Un-soft-deletes books under `path` whose location was previously
        removed (mirrors remove_scan_location's soft-delete). Books the user
        explicitly excluded (is_excluded = 1) stay hidden — re-adding a
        location must not silently resurrect those; only a manual force
        rescan does."""
        with self._get_conn() as conn:
            conn.execute(
                f"UPDATE books SET is_deleted = 0 WHERE {_UNDER_SQL} AND is_deleted = 1 AND is_excluded = 0",
                _under_args(path)
            )

    def get_scan_locations(self):
        """Returns a list of all registered scan paths."""
        with self._get_conn() as conn:
            cursor = conn.execute("SELECT path FROM scan_locations")
            return [row['path'] for row in cursor.fetchall()]

    def remove_scan_location(self, path):
        """Removes a directory from the scan list."""
        with self._get_conn() as conn:
            conn.execute(
                f"UPDATE books SET is_deleted = 1 WHERE {_UNDER_SQL}",
                _under_args(path)
            )
            conn.execute("DELETE FROM scan_locations WHERE path = ?", (str(path),))

    # --- Books CRUD ---

    def upsert_book(self, book_data):
        """
        Adds a book or updates its metadata if it already exists.
        book_data should be a dictionary containing:
        path, folder_name_raw, title, author, narrator, duration, progress, cover_path
        """
        # Construct parameters dictionary with defaults to prevent binding errors.
        # The scanner typically doesn't provide progress, so we default it to None here
        # and handle the fallback to 0 within the SQL query itself.
        params = {
            "path": book_data.get("path"),
            "folder_name_raw": book_data.get("folder_name_raw"),
            "title": book_data.get("title"),
            "author": book_data.get("author"),
            "narrator": book_data.get("narrator"),
            "duration": book_data.get("duration"),
            "progress": book_data.get("progress"),
            "cover_path": book_data.get("cover_path"),
            "year": book_data.get("year"),
            # None keeps the stored fingerprint; "" clears it; "!"+sig marks a book whose
            # files couldn't all be read (scanner.stored_sig).
            "content_sig": book_data.get("content_sig"),
            "content_shape": book_data.get("content_shape"),
            # The tags alone, never the folder-name fallback (None: no tag read).
            "file_title": book_data.get("file_title"),
            "file_author": book_data.get("file_author"),
            "file_narrator": book_data.get("file_narrator"),
            "file_year": book_data.get("file_year"),
            # None: this write read no tags, so the stored file_* and their rules stay.
            "file_rules": book_data.get("file_rules"),
        }

        cleaned = {
            k: (v.strip() if isinstance(v, str) else v) for k, v in params.items()
        }

        # COALESCE(:progress, 0) ensures new records start at 0 if no progress is supplied.
        # COALESCE(excluded.progress, books.progress) ensures updates don't overwrite saved progress with NULL.
        query = """
            INSERT INTO books (path, folder_name_raw, title, author, narrator, duration, progress, cover_path, year, content_sig, content_shape, file_title, file_author, file_narrator, file_year, file_rules)
            VALUES (:path, :folder_name_raw, :title, :author, :narrator, :duration, COALESCE(:progress, 0), :cover_path, :year, :content_sig, :content_shape, NULLIF(:file_title, ''), NULLIF(:file_author, ''), NULLIF(:file_narrator, ''), :file_year, COALESCE(:file_rules, 0))
            ON CONFLICT(path) DO UPDATE SET
                folder_name_raw=COALESCE(excluded.folder_name_raw, books.folder_name_raw),
                title=CASE WHEN books.title_locked THEN books.title ELSE excluded.title END,
                author=CASE WHEN books.author_locked THEN books.author ELSE excluded.author END,
                narrator=CASE WHEN books.narrator_locked THEN books.narrator ELSE COALESCE(NULLIF(excluded.narrator, ''), books.narrator) END,
                duration=excluded.duration,
                progress=COALESCE(NULLIF(excluded.progress, 0.0), books.progress),
                cover_path=excluded.cover_path,
                year=CASE WHEN books.year_locked THEN books.year ELSE COALESCE(excluded.year, books.year) END,
                content_sig=COALESCE(excluded.content_sig, books.content_sig),
                content_shape=COALESCE(excluded.content_shape, books.content_shape),
                {file_notice}
                is_deleted=0,
                is_excluded=CASE WHEN books.is_excluded THEN 1 ELSE 0 END,
                is_missing=0
        """.replace("{file_notice}", _UPSERT_FILE_NOTICE_SET)
        with self._get_conn() as conn:
            conn.execute(query, cleaned)

    def upsert_books_batch(self, book_data_list, conn=None):
        """``conn``: run inside a caller's transaction (apply_scan_writes) instead of
        opening one. Same SQL either way — keep it in sync with upsert_book."""
        if not book_data_list:
            return
        query = """
            INSERT INTO books (path, folder_name_raw, title, author, narrator, duration, progress, cover_path, year, content_sig, content_shape, file_title, file_author, file_narrator, file_year, file_rules)
            VALUES (:path, :folder_name_raw, :title, :author, :narrator, :duration, COALESCE(:progress, 0), :cover_path, :year, :content_sig, :content_shape, NULLIF(:file_title, ''), NULLIF(:file_author, ''), NULLIF(:file_narrator, ''), :file_year, COALESCE(:file_rules, 0))
            ON CONFLICT(path) DO UPDATE SET
                folder_name_raw=COALESCE(excluded.folder_name_raw, books.folder_name_raw),
                title=CASE WHEN books.title_locked THEN books.title ELSE excluded.title END,
                author=CASE WHEN books.author_locked THEN books.author ELSE excluded.author END,
                narrator=CASE WHEN books.narrator_locked THEN books.narrator ELSE COALESCE(NULLIF(excluded.narrator, ''), books.narrator) END,
                duration=excluded.duration,
                progress=COALESCE(NULLIF(excluded.progress, 0.0), books.progress),
                cover_path=excluded.cover_path,
                year=CASE WHEN books.year_locked THEN books.year ELSE COALESCE(excluded.year, books.year) END,
                content_sig=COALESCE(excluded.content_sig, books.content_sig),
                content_shape=COALESCE(excluded.content_shape, books.content_shape),
                {file_notice}
                is_deleted=0,
                is_excluded=CASE WHEN books.is_excluded THEN 1 ELSE 0 END,
                is_missing=0
        """.replace("{file_notice}", _UPSERT_FILE_NOTICE_SET)
        cleaned_list = [
            {k: (v.strip() if isinstance(v, str) else v) for k, v in {
                "path": d.get("path"), "folder_name_raw": d.get("folder_name_raw"),
                "title": d.get("title"), "author": d.get("author"),
                "narrator": d.get("narrator"), "duration": d.get("duration"),
                "progress": d.get("progress"), "cover_path": d.get("cover_path"),
                "year": d.get("year"), "content_sig": d.get("content_sig"),
                "content_shape": d.get("content_shape"),
                "file_title": d.get("file_title"), "file_author": d.get("file_author"),
                "file_narrator": d.get("file_narrator"), "file_year": d.get("file_year"),
                "file_rules": d.get("file_rules"),
            }.items()}
            for d in book_data_list
        ]
        if conn is not None:
            conn.executemany(query, cleaned_list)
            return
        with self._get_conn() as conn:
            conn.executemany(query, cleaned_list)

    def get_relink_candidate_rows(self):
        """Every books row (any flags) with the fields the relink matcher reads."""
        with self._get_conn() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, path, folder_name_raw, title, author, duration, content_sig "
                "FROM books")]

    def apply_scan_writes(self, inserts, relinks, candidates, convert=None):
        """Write one scan's results in ONE transaction (spec 3.5): relinks, then the batch
        insert, then the relink log and the earlier-copy candidates (which need the new rows'
        ids). A crash can't leave half a scan written.

        ``relinks``: [(meta, row)] — ``row`` is the gone books row (id, path), ``meta`` the
        new folder's extracted metadata. ``candidates``: [(new_path, old_id, reason)].
        Returns (orphaned, cover_changes): the scanner-thumbnail files the relinks orphaned (to
        delete after commit), and [(new_path, active_file_path)] for each relinked book whose
        active cover file changed, so the Library can reload its picture.

        Each meta's ``book_files`` (a list, [] for a single file) replaces that path's rows;
        None or absent leaves them. ``convert``: {path: fn} for books whose files changed;
        ``books.progress`` becomes fn(progress), read and written inside this transaction
        (folder-watch spec 5.3, correction 1). For a relink the path is the new one.
        """
        from datetime import datetime
        from .library.relink import swap_prefix
        now = datetime.now().isoformat()
        orphaned_thumbs = []
        cover_changes = []
        with self._get_conn() as conn:
            for meta, row in relinks:
                old, new, book_id = row["path"], meta["path"], row["id"]
                # 1. Keep the id: move the row to the new path, then let the normal upsert
                #    apply the extracted metadata with its lock guards (is_excluded stays,
                #    is_deleted/is_missing clear).
                conn.execute("UPDATE books SET path = ? WHERE id = ?", (new, book_id))
                self.upsert_books_batch([meta], conn=conn)
                # 2. History follows by book_id already; rewrite the text copies too.
                for table in ("listening_sessions", "book_events", "book_tags"):
                    conn.execute(f"UPDATE {table} SET book_path = ? "
                                 f"WHERE book_id = ? OR book_path = ?", (new, book_id, old))
                # 3. book_files: the new folder's rows are written with the inserts below;
                #    nothing references a book_files row (spec 3.5), so the old ones just go.
                conn.execute("DELETE FROM book_files WHERE book_path = ?", (old,))
                # 4. Covers. Extraction gave the new path a locked slot 0 (its thumbnail) if
                #    the folder has art. The old row's covers are the ones to keep (active flag,
                #    user covers); the extraction-made rows only donate their thumbnail path.
                new_rows = [dict(r) for r in conn.execute(
                    "SELECT id, file_path, is_locked, is_active FROM book_covers "
                    "WHERE book_path = ?", (new,))]
                old_rows = [dict(r) for r in conn.execute(
                    "SELECT id, file_path, is_locked, is_active FROM book_covers "
                    "WHERE book_path = ?", (old,))]
                if old_rows:
                    new_thumb = next((r["file_path"] for r in new_rows if r["is_locked"]), None)
                    conn.execute("DELETE FROM book_covers WHERE book_path = ?", (new,))
                    for r in old_rows:
                        old_fp = r["file_path"] or ""
                        # A rename must not change the picture (Pryme, 2026-12-22: Doctor
                        # Zhivago's locked cover went from thumbnails/<hash>.jpg, the art inside
                        # the MP3s, to thumbnails_v2/<hash>.jpg, made from the folder's
                        # cover.jpg). The new thumbnail replaces the locked one only when that
                        # one is itself a current-scanner thumbnail (thumbnails_v2, made from
                        # the same files in the same order) or its file is gone. A book added
                        # before 89f0595 keeps its thumbnails/ file.
                        take_new = (r["is_locked"] and new_thumb and new_thumb != old_fp
                                    and ("thumbnails_v2" in old_fp or not os.path.exists(old_fp)))
                        if take_new:
                            if "thumbnails_v2" in old_fp:
                                orphaned_thumbs.append(old_fp)
                            path_now = new_thumb
                        else:
                            path_now = swap_prefix(r["file_path"], old, new)
                        if r["is_active"] and path_now != r["file_path"]:
                            cover_changes.append((new, path_now))
                        conn.execute("UPDATE book_covers SET book_path = ?, file_path = ? "
                                     "WHERE id = ?", (new, path_now, r["id"]))
                    # A new thumbnail that wasn't taken is kept: books.cover_path points to it
                    # (the upsert just wrote it), and get_all_cover_paths would otherwise
                    # return a missing file (Pryme, 2026-12-22).
                else:
                    cover_changes += [(new, r["file_path"]) for r in new_rows if r["is_active"]]
                # 5. The audit trail: a wrong relink can't be undone by a later scan.
                conn.execute("INSERT INTO book_relinks (book_id, old_path, new_path, relinked_at) "
                             "VALUES (?, ?, ?, ?)", (book_id, old, new, now))

            self.upsert_books_batch(inserts, conn=conn)

            for meta in [m for m, _ in relinks] + list(inserts):
                files = meta.get("book_files")
                if files is None:
                    continue
                conn.execute("DELETE FROM book_files WHERE book_path = ?", (meta["path"],))
                conn.executemany(
                    "INSERT INTO book_files (book_path, file_path, sort_order, duration_ms, "
                    "cumulative_start_ms, title) VALUES (:book_path, :file_path, :sort_order, "
                    ":duration_ms, :cumulative_start_ms, :title)",
                    [{"book_path": meta["path"], **f} for f in files])

            for path, fn in (convert or {}).items():
                r = conn.execute("SELECT progress FROM books WHERE path = ?", (path,)).fetchone()
                if r is not None and r[0]:
                    conn.execute("UPDATE books SET progress = ? WHERE path = ?",
                                 (fn(r[0]), path))

            for new_path, old_id, reason in candidates:
                r = conn.execute("SELECT id FROM books WHERE path = ?", (new_path,)).fetchone()
                if r is None:
                    continue
                conn.execute(
                    "INSERT OR IGNORE INTO book_copy_candidates "
                    "(new_book_id, old_book_id, reason, created_at) VALUES (?, ?, ?, ?)",
                    (r[0], old_id, reason, now))
        return orphaned_thumbs, cover_changes

    def get_book(self, path):
        """Retrieves a single book's metadata by its path."""
        with self._get_conn() as conn:
            cursor = conn.execute("SELECT * FROM books WHERE path = ?", (str(path),))
            row = cursor.fetchone()
            return Book.from_dict(dict(row)) if row else None

    def get_book_by_id(self, book_id):
        """Retrieves a single book by its id (any flags), or None."""
        if book_id is None:
            return None
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM books WHERE id = ?", (int(book_id),)).fetchone()
            return Book.from_dict(dict(row)) if row else None

    def get_book_id(self, path) -> int | None:
        """The id of the book at ``path`` (any flags), or None."""
        with self._get_conn() as conn:
            row = conn.execute("SELECT id FROM books WHERE path = ?", (str(path),)).fetchone()
            return row[0] if row else None

    def get_path_id_map(self) -> dict:
        """Every books.path -> id, regardless of flags (for the config key migration)."""
        with self._get_conn() as conn:
            return {p: i for p, i in conn.execute("SELECT path, id FROM books")}

    def get_book_dict(self, book_path: str) -> dict | None:
        with self._get_conn() as conn:
            row = conn.execute("SELECT * FROM books WHERE path = ?", (str(book_path),)).fetchone()
            return dict(row) if row else None

    _ALLOWED_SORT_COLUMNS = frozenset({
        "title", "author", "narrator", "duration", "progress",
        "last_played", "date_added", "year", "folder_name_raw",
    })
    _TEXT_SORT_COLUMNS = frozenset({"title", "author", "narrator", "folder_name_raw"})

    def get_all_books(self, sort_by="title", order="ASC"):
        """Returns all books in the library."""
        if sort_by not in self._ALLOWED_SORT_COLUMNS:
            raise ValueError(f"Invalid sort column: {sort_by!r}")
        if order not in ("ASC", "DESC"):
            raise ValueError(f"Invalid sort order: {order!r}")
        collate = " COLLATE NOCASE" if sort_by in self._TEXT_SORT_COLUMNS else ""
        with self._get_conn() as conn:
            cursor = conn.execute(f"SELECT * FROM books WHERE is_deleted = 0 AND is_excluded = 0 AND is_missing = 0 ORDER BY {sort_by}{collate} {order}")
            return [Book.from_dict(dict(row)) for row in cursor.fetchall()]

    def get_visible_books_by_paths(self, paths) -> list:
        """The visible books (not deleted, excluded or missing) among ``paths``, in one query
        per 500 paths: the open Library's row-by-row update fetches only what a scan changed
        (folder-watch spec 5.3), so its cost doesn't grow with the library."""
        paths = [str(p) for p in paths]
        books = []
        with self._get_conn() as conn:
            for i in range(0, len(paths), 500):
                chunk = paths[i:i + 500]
                marks = ",".join("?" * len(chunk))
                rows = conn.execute(
                    f"SELECT * FROM books WHERE path IN ({marks}) AND is_deleted = 0 "
                    f"AND is_excluded = 0 AND is_missing = 0", chunk).fetchall()
                books += [Book.from_dict(dict(r)) for r in rows]
        return books

    def get_stats_history_only_books(self) -> list:
        """Books referenced by Stats period history (listening_sessions/book_events)
        that are currently excluded, soft-deleted, or missing — i.e. invisible to
        get_all_books()'s active-library filter, but still shown by Day/Week/Month
        (a book listened to before being excluded/removed correctly keeps appearing
        in its historical periods; see the soft-delete-flags CLAUDE.md section).

        Exists so the idle preloader (library.py) can warm covers for these books
        too — without this, a book in this category can NEVER have its cover
        preloaded no matter how long the app idles, since get_all_books() fences
        exactly the three flags this method requires be true. Confirmed cheap via
        EXPLAIN QUERY PLAN (both sides SEARCH ... USING COVERING INDEX on the
        existing idx_sessions_book_id/idx_book_events_book_id indexes) and measured
        live (2026-08-08): sub-millisecond (~0.1ms) on this DB's real session/event
        volume — safe to call every time the preload queue is (re)built, not just
        once per app launch."""
        with self._get_conn() as conn:
            cursor = conn.execute("""
                SELECT b.* FROM books b
                WHERE b.id IN (
                    SELECT book_id FROM listening_sessions WHERE book_id IS NOT NULL
                    UNION
                    SELECT book_id FROM book_events WHERE book_id IS NOT NULL
                )
                AND (b.is_deleted = 1 OR b.is_excluded = 1 OR b.is_missing = 1)
            """)
            return [Book.from_dict(dict(row)) for row in cursor.fetchall()]

    def get_all_stats_history_books(self) -> list[tuple]:
        """Every book (any visibility) ever referenced by Stats period history,
        paired with its resolved active_cover_path — the full set Day/Week/Month
        can ever show, active or not. Unlike get_stats_history_only_books() (which
        returns ONLY the currently-hidden subset, for the idle preloader's
        permanent-gap fix), this returns the complete set so a caller can eagerly
        warm _cover_cache for every book a user could conceivably navigate to in
        Stats, not just the specific period/day currently on screen.

        Returns list[(Book, active_cover_path_or_None)] — the active cover is
        resolved via a single LEFT JOIN against book_covers (indexed on
        book_path, idx_book_covers_book_path) rather than N per-book
        get_active_cover_path() calls, so a book with a custom cover set is
        warmed with the RIGHT pixmap on the first pass, not the scanner
        thumbnail. (Fixed 2026-08-08: an earlier version of this eager pre-warm
        used book.cover_path only, on the theory that resolving the active
        cover per-book was too many extra DB calls — that reasoning was wrong
        for two reasons found on live testing: the whole lookup already runs
        off the main thread, so extra query cost here doesn't matter the way
        it would on the UI thread; and _day_ensure_covers_loaded's own
        `if book_id in _cover_cache: continue` guard has no way to tell "warm
        with the right cover" from "warm with the wrong cover", so a wrong
        eager-warmed pixmap was never corrected by a later real visit as
        assumed — it stuck permanently for the session.)

        Exists for the Day-tab-open eager pre-warm (stats_panel.py) — dispatched
        ONCE per Stats session via a QRunnable so this query (measured live
        2026-08-08: ~27ms cold / ~2ms warm on this DB's real 70-book history,
        for the book/id lookup alone — the join adds negligible cost, see the
        method's own docstring measurement note) runs off the main thread, same
        pattern SessionRecorder already uses for threaded DB writes (see
        CLAUDE.md). Never call this synchronously from a tab-refresh path — the
        whole reason for the worker wrapper is to keep this query's cost off
        the UI thread entirely."""
        with self._get_conn() as conn:
            cursor = conn.execute("""
                SELECT b.*, bc.file_path AS active_cover_path
                FROM books b
                LEFT JOIN book_covers bc ON bc.book_path = b.path AND bc.is_active = 1
                WHERE b.id IN (
                    SELECT book_id FROM listening_sessions WHERE book_id IS NOT NULL
                    UNION
                    SELECT book_id FROM book_events WHERE book_id IS NOT NULL
                )
            """)
            results = []
            for row in cursor.fetchall():
                row_dict = dict(row)
                active_cover_path = row_dict.pop("active_cover_path", None)
                results.append((Book.from_dict(row_dict), active_cover_path))
            return results

    def get_all_book_paths(self) -> set:
        """Returns the paths of ALL books regardless of is_excluded or is_deleted.
        Used by the scanner to determine which paths have been seen before — excluded
        and soft-deleted books must be included so they are not re-upserted (which
        would reset is_excluded/is_deleted to 0, resurrecting them)."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT path FROM books").fetchall()
            return {row[0] for row in rows}

    def get_visible_book_paths_under(self, path) -> set:
        """Returns paths of currently-visible (is_deleted=0 AND is_excluded=0
        AND is_missing=0) books under `path`. Used by a force rescan to detect
        books whose folder vanished from disk but were never explicitly
        excluded, missing, or location-removed — those get flagged via
        mark_books_missing. books.path is a folder path (str(book_dir) in
        scanner.py), so the same _UNDER_SQL prefix match used by
        remove_scan_location/restore_books_under_path applies here."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT path FROM books WHERE is_deleted = 0 AND is_excluded = 0 "
                f"AND is_missing = 0 AND {_UNDER_SQL}",
                _under_args(path)
            ).fetchall()
            return {row[0] for row in rows}

    def get_non_deleted_book_paths_under(self, path) -> set:
        """Returns paths of books under `path` with is_deleted=0 — deliberately
        NOT fenced on is_excluded or is_missing, unlike get_visible_book_paths_under.
        Used by the force-rescan missing-detector so an EXCLUDED book whose folder
        later vanishes still gets is_missing=1 set. Without this, an excluded book's
        file-existence was never re-checked at all once excluded (the popup's
        get_excluded_books() correctly hides is_missing=1 rows, so this does not
        resurrect anything into view — see CLAUDE.md's "is_missing"/"is_excluded"
        rules) — found 2026-06-28: exclude a book, delete its folder, rescan; it
        stayed is_excluded=1/is_missing=0 forever, so the eye-click restore put a
        dead book back in the library (the ping-pong this flag was built to kill,
        recurring via a path the original fix didn't cover)."""
        with self._get_conn() as conn:
            rows = conn.execute(
                f"SELECT path FROM books WHERE is_deleted = 0 AND {_UNDER_SQL}",
                _under_args(path)
            ).fetchall()
            return {row[0] for row in rows}

    def get_book_count(self):
        """Returns the total number of books in the library."""
        with self._get_conn() as conn:
            return conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]

    def get_visible_book_count(self) -> int:
        """Returns the number of books visible in the library (excludes
        soft-deleted, excluded, and missing-from-disk books)."""
        with self._get_conn() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM books WHERE is_deleted = 0 AND is_excluded = 0 AND is_missing = 0"
            ).fetchone()[0]

    def has_books_with_progress(self, speed_of=None) -> bool:
        """Does any visible book show a progress in the Library (``shows_progress``)?
        ``speed_of(book_id)`` gives a book's speed, which isn't in the database. The furthest
        book comes first, so usually one book is asked about. 0.25x is the slowest speed there
        is, so a place before 0.25 s never counts: an unplayed book is often saved at 0.05 s."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT id, progress FROM books
                   WHERE is_deleted = 0 AND is_excluded = 0 AND is_missing = 0
                   AND progress >= 0.25
                   ORDER BY progress DESC"""
            )
            return any(shows_progress(progress, speed_of(book_id) if speed_of else None)
                       for book_id, progress in rows)

    def is_book_finished(self, book_id) -> bool:
        with self._get_conn() as conn:
            return conn.execute("SELECT 1 FROM book_events WHERE book_id = ? "
                                "AND event_type = 'finished' LIMIT 1",
                                (book_id,)).fetchone() is not None

    def has_finished_books(self) -> bool:
        with self._get_conn() as conn:
            row = conn.execute(
                """SELECT 1 FROM books b
                   WHERE b.is_deleted = 0 AND b.is_excluded = 0 AND b.is_missing = 0
                   AND EXISTS (
                       SELECT 1 FROM book_events be
                       WHERE be.book_id = b.id
                       AND be.event_type = 'finished'
                   )
                   LIMIT 1"""
            ).fetchone()
            return row is not None

    def get_finished_book_data(self) -> dict:
        """Returns {book_id: most_recent_finished_datetime} for all visible books
        that have at least one finished event."""
        from datetime import datetime
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT b.id, MAX(be.event_time) as last_finished
                   FROM books b
                   JOIN book_events be ON be.book_id = b.id
                   WHERE b.is_deleted = 0 AND b.is_excluded = 0 AND b.is_missing = 0
                   AND be.event_type = 'finished'
                   GROUP BY b.id"""
            ).fetchall()
            result = {}
            for row in rows:
                try:
                    result[row[0]] = datetime.fromisoformat(row[1])
                except (TypeError, ValueError):
                    result[row[0]] = datetime.min
            return result

    def get_all_cover_paths(self) -> list[str]:
        """Returns cached cover paths for all visible books that have one.
        Used by the no-book-state cover carousel."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT cover_path FROM books "
                "WHERE is_deleted = 0 AND is_excluded = 0 AND is_missing = 0 "
                "AND cover_path IS NOT NULL AND cover_path != ''"
            ).fetchall()
            return [row[0] for row in rows]

    def set_metadata_locks(self, book_path: str, locked: bool) -> None:
        """Locks or unlocks the book's title, author, narrator and year together (Pryme,
        round G: all four or none). The four columns stay, so an older build can still
        open the database; this is the only writer, so they never disagree."""
        v = int(bool(locked))
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET title_locked=?, author_locked=?, narrator_locked=?, "
                "year_locked=? WHERE path=?", (v, v, v, v, book_path))

    def get_file_notice(self, book_path: str) -> dict:
        """{field: the file's value} for the fields whose notice bit is set (Plan_261224
        section 5), {} if none. Year as text, as Book Detail shows it."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT tag_notice, file_title, file_author, file_narrator, file_year "
                "FROM books WHERE path=?", (book_path,)).fetchone()
        if row is None or not row['tag_notice']:
            return {}
        out = {}
        for field, bit in FILE_NOTICE_BITS.items():
            value = row[f'file_{field}']
            if row['tag_notice'] & bit and value is not None:
                out[field] = str(value)
        return out

    def get_file_values(self, book_path: str) -> dict:
        """{field: the file's value as last read} for all four fields, None where the read
        found no tag (or the book isn't there). Year as an int."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT file_title, file_author, file_narrator, file_year FROM books "
                "WHERE path=?", (book_path,)).fetchone()
        return {f: (row[f'file_{f}'] if row else None) for f in FILE_NOTICE_BITS}

    def get_file_rules(self, book_path: str) -> int:
        """Which reading rules produced the stored file_* values (FILE_RULES; 0: never read)."""
        with self._get_conn() as conn:
            r = conn.execute("SELECT file_rules FROM books WHERE path = ?", (book_path,)).fetchone()
        return (r[0] or 0) if r is not None else 0

    def raise_tag_notice_fields(self, book_path: str, fields) -> None:
        """The notice for these fields: Pryme saved his own text in a field whose file value
        changed while he was editing it (round I item 1). His text stays; the file's waits."""
        mask = 0
        for f in fields:
            mask |= FILE_NOTICE_BITS.get(f, 0)
        if not mask:
            return
        with self._get_conn() as conn:
            conn.execute("UPDATE books SET tag_notice = tag_notice | ? WHERE path=?",
                         (mask, book_path))

    def clear_tag_notice(self, book_path: str) -> None:
        """No notice for this book until a tag changes again ("Keep mine", and after "Use
        file's"). The file values stay: the next read with the same tags raises nothing."""
        with self._get_conn() as conn:
            conn.execute("UPDATE books SET tag_notice = 0 WHERE path=?", (book_path,))

    def clear_tag_notice_fields(self, book_path: str, fields) -> None:
        """Pryme answered the notice for these fields by editing them: their bits go; the
        notice's other fields keep waiting (Plan_261224, round F item 1)."""
        mask = 0
        for f in fields:
            mask |= FILE_NOTICE_BITS.get(f, 0)
        if not mask:
            return
        with self._get_conn() as conn:
            conn.execute("UPDATE books SET tag_notice = tag_notice & ~? WHERE path=?",
                         (mask, book_path))

    def settle_tag_notice(self, book_path: str) -> None:
        """After Pryme saves a field or changes a lock: a field that is no longer locked, or
        whose value now equals the file's, drops out of the notice (Plan_261224 section 5)."""
        drops = []
        for field, bit in FILE_NOTICE_BITS.items():
            mine = "year" if field == "year" else f"TRIM(COALESCE({field}, ''))"
            drops.append(f"(CASE WHEN NOT {field}_locked OR {mine} = file_{field} "
                         f"THEN {bit} ELSE 0 END)")
        with self._get_conn() as conn:
            conn.execute(f"UPDATE books SET tag_notice = tag_notice & ~({' | '.join(drops)}) "
                         "WHERE path=? AND tag_notice <> 0", (book_path,))

    def get_metadata_locks(self, book_path: str) -> dict:
        """Returns current lock states for a book. Defaults to all False if not found."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT title_locked, author_locked, narrator_locked, year_locked FROM books WHERE path=?",
                (book_path,)
            ).fetchone()
            if row:
                return {
                    'title': bool(row['title_locked']),
                    'author': bool(row['author_locked']),
                    'narrator': bool(row['narrator_locked']),
                    'year': bool(row['year_locked'])
                }
            return {'title': False, 'author': False, 'narrator': False, 'year': False}

    def update_last_played(self, path):
        """Updates the last_played timestamp to the current time."""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET last_played = ? WHERE path = ?",
                (datetime.now().isoformat(), str(path))
            )

    def update_progress(self, path, progress):
        """Updates the saved playback position (in seconds)."""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET progress = ? WHERE path = ?",
                (float(progress), str(path))
            )

    def reparse_library(self, pattern):
        """
        Updates all books in the database by re-parsing the folder_name_raw
        based on the provided pattern ("Author - Title" or "Title - Author").
        If folder_name_raw is missing, falls back to the folder's name from its path.
        """
        with self._get_conn() as conn:
            rows = conn.execute("SELECT id, path, folder_name_raw FROM books").fetchall()
            for row in rows:
                    # Fallback to the directory name from the path if raw string is missing
                    raw = row["folder_name_raw"] or Path(row["path"]).name
                    if not raw:
                        continue

                    if " - " in raw:
                        parts = raw.split(" - ", 1)
                        if pattern == "Title - Author":
                            title, author = parts[0].strip(), parts[1].strip()
                        else: # Default: "Author - Title"
                            author, title = parts[0].strip(), parts[1].strip()
                    else:
                        title, author = raw.strip(), ""

                    # Respect the lock — a locked book keeps both its title and its
                    # author through a naming-pattern re-parse (the four fields are
                    # locked together, round G), mirroring the upserts' CASE WHEN
                    # guards. folder_name_raw is the raw source string (not
                    # user-editable metadata) so it always re-stores.
                    locked = ("(title_locked OR author_locked OR narrator_locked "
                              "OR year_locked)")
                    conn.execute(
                        "UPDATE books SET "
                        f"title  = CASE WHEN {locked} THEN title  ELSE ? END, "
                        f"author = CASE WHEN {locked} THEN author ELSE ? END, "
                        "folder_name_raw = ? "
                        "WHERE id = ?",
                        (title, author, raw, row["id"])
                    )

    # --- Session Recording ---

    def write_session(self, book_path, book_title, book_author, book_duration,
                      session_start, session_end, position_start, position_end,
                      furthest_position, listened_seconds, book_id: int | None = None,
                      day_start_hour: int = 0):
        """Inserts one listening session row and updates the streak grid cell(s)
        for this session's adjusted date(s). A session spanning the day boundary
        updates both its start-day and end-day cells."""
        start_iso = session_start.isoformat()
        end_iso = session_end.isoformat()
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            conn.execute("""
                INSERT INTO listening_sessions
                    (book_id, book_path, book_title, book_author, book_duration,
                     session_start, session_end,
                     position_start, position_end, furthest_position,
                     listened_seconds)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                book_id,
                str(book_path) if book_path else None,
                book_title,
                book_author,
                book_duration,
                start_iso,
                end_iso,
                position_start,
                position_end,
                furthest_position,
                listened_seconds,
            ))
            start_date = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime(?, ?))", (start_iso, offset)
            ).fetchone()[0]
            end_date = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime(?, ?))", (end_iso, offset)
            ).fetchone()[0]
            for d in {start_date, end_date}:  # dedup if same day
                self._update_streak_grid_cache_for_date(conn, d, day_start_hour)

    def get_daily_book_breakdown(self, date_str: str, day_start_hour: int) -> list[dict]:
        """Returns per-book listening rows for a given day, with cover from books table via LEFT JOIN."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    b.id AS book_id,
                    ls.book_path,
                    COALESCE(b.title, ls.book_title) as book_title,
                    COALESCE(b.author, ls.book_author) as book_author,
                    ls.book_duration,
                    SUM(COALESCE(ls.listened_seconds, (julianday(ls.session_end) - julianday(ls.session_start)) * 86400)) as clock_seconds,
                    SUM(ls.position_end - ls.position_start) as book_seconds_advanced,
                    MAX(ls.furthest_position) as furthest_position,
                    b.cover_path,
                    b.is_deleted,
                    b.is_excluded,
                    b.is_missing,
                    (SELECT MAX(CASE WHEN be.event_type = 'finished' THEN 1 ELSE 0 END)
                     FROM book_events be WHERE be.book_id = b.id) as is_finished,
                    (SELECT ls2.position_start FROM listening_sessions ls2
                     WHERE ls2.book_id = ls.book_id
                     AND strftime('%Y-%m-%d', datetime(ls2.session_start, ?)) = ?
                     ORDER BY ls2.session_start ASC LIMIT 1) as period_position_start,
                    (SELECT ls2.position_end FROM listening_sessions ls2
                     WHERE ls2.book_id = ls.book_id
                     AND strftime('%Y-%m-%d', datetime(ls2.session_start, ?)) = ?
                     ORDER BY ls2.session_start DESC LIMIT 1) as period_position_end
                FROM listening_sessions ls
                LEFT JOIN books b ON ls.book_id = b.id
                WHERE strftime('%Y-%m-%d', datetime(ls.session_start, ?)) = ?
                GROUP BY ls.book_id
                ORDER BY clock_seconds DESC, COALESCE(book_seconds_advanced, 0) DESC
            """, (offset, date_str, offset, date_str, offset, date_str)).fetchall()
        return [dict(r) for r in rows]

    def set_started_at(self, book_id: int, started_at: datetime):
        """Sets started_at only if it has not been set yet."""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET started_at = ? WHERE id = ? AND started_at IS NULL",
                (started_at.isoformat(), book_id)
            )

    def get_book_started_at(self, book_id: int) -> datetime | None:
        """Returns the started_at datetime for the given book_id, or None."""
        with self._get_conn() as conn:
            cursor = conn.execute(
                "SELECT started_at FROM books WHERE id = ?",
                (book_id,)
            )
            row = cursor.fetchone()
            if row is None or row["started_at"] is None:
                return None
            return datetime.fromisoformat(row["started_at"])

    # --- Listening Stats ---

    _GRANULARITY_FORMATS = {
        'day':   '%Y-%m-%d',
        'week':  '%Y-W%W',
        'month': '%Y-%m',
        'year':  '%Y',
    }

    def get_active_periods(self, granularity: str, day_start_hour: int,
                           include_playback_finished: bool = False) -> list[str]:
        """Periods with at least one session. With include_playback_finished, a
        period also counts if a playback (EOF) finish landed in it — so a book
        finished without a qualifying session still surfaces in Day/Week/Month.
        Manual (source='manual') finishes never create a period. get_streaks()
        relies on the default False to keep its session-day input unchanged (it
        unions playback-finished dates itself)."""
        if granularity not in self._GRANULARITY_FORMATS:
            raise ValueError(f"Invalid granularity: {granularity!r}")
        fmt = self._GRANULARITY_FORMATS[granularity]
        offset = f'-{day_start_hour} hours'
        sql = (
            "SELECT DISTINCT strftime(?, datetime(session_start, ?)) AS period"
            " FROM listening_sessions"
        )
        params = [fmt, offset]
        if include_playback_finished:
            sql += (
                " UNION"
                " SELECT DISTINCT strftime(?, datetime(event_time, ?))"
                " FROM book_events WHERE event_type = 'finished' AND source = 'playback'"
            )
            params += [fmt, offset]
        sql += " ORDER BY period DESC"
        with self._get_conn() as conn:
            cursor = conn.execute(sql, params)
            return [row['period'] for row in cursor.fetchall()]

    def get_listening_time_per_period(self, granularity: str, day_start_hour: int) -> list[dict]:
        if granularity not in self._GRANULARITY_FORMATS:
            raise ValueError(f"Invalid granularity: {granularity!r}")
        fmt = self._GRANULARITY_FORMATS[granularity]
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            cursor = conn.execute(
                "SELECT"
                "  strftime(?, datetime(session_start, ?)) AS period,"
                "  book_id,"
                "  book_path,"
                "  book_title,"
                "  SUM(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) AS seconds"
                " FROM listening_sessions"
                " GROUP BY period, book_id"
                " ORDER BY period DESC, seconds DESC",
                (fmt, offset)
            )
            return [dict(row) for row in cursor.fetchall()]

    def get_book_stats(self, book_id: int, day_start_hour: int) -> dict:
        with self._get_conn() as conn:
            agg = conn.execute("""
                SELECT
                    MAX(position_end) as furthest_position,
                    SUM(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) as total_seconds,
                    COUNT(*) as session_count,
                    MIN(session_start) as first_session,
                    MAX(session_end) as last_session
                FROM listening_sessions
                WHERE book_id = ?
            """, (book_id,)).fetchone()

            per_day = conn.execute("""
                SELECT
                    strftime('%Y-%m-%d', datetime(session_start, ?)) as date,
                    SUM(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) as seconds
                FROM listening_sessions
                WHERE book_id = ?
                GROUP BY date
                ORDER BY date ASC
            """, (f'-{day_start_hour} hours', book_id)).fetchall()

            finished = conn.execute("""
                SELECT COUNT(*) as n, MAX(event_time) as last_finished
                FROM book_events
                WHERE book_id = ? AND event_type = 'finished'
            """, (book_id,)).fetchone()

        return {
            'furthest_position': agg['furthest_position'] or 0.0,
            'total_seconds': agg['total_seconds'] or 0.0,
            'session_count': agg['session_count'] or 0,
            'first_session': agg['first_session'],
            'last_session': agg['last_session'],
            'finished_count': finished['n'] or 0,
            'last_finished': finished['last_finished'],
            'per_day': [dict(r) for r in per_day],
        }

    def get_overall_stats(self, day_start_hour: int = 0) -> dict:
        with self._get_conn() as conn:
            agg = conn.execute("""
                SELECT
                    COUNT(*) as total_sessions,
                    -- By book_id (2026-11-18), the path only for any pre-migration row
                    -- that never got an id.
                    COUNT(DISTINCT COALESCE(book_id, book_path)) as books_started,
                    SUM(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) as total_seconds,
                    AVG(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) as avg_seconds
                FROM listening_sessions
            """).fetchone()

            longest = conn.execute("""
                SELECT COALESCE(b.title, ls.book_title) as book_title,
                    COALESCE(ls.listened_seconds, (julianday(ls.session_end) - julianday(ls.session_start)) * 86400) as seconds,
                    ls.session_start
                FROM listening_sessions ls
                LEFT JOIN books b ON ls.book_id = b.id
                ORDER BY seconds DESC
                LIMIT 1
            """).fetchone()

            last = conn.execute("""
                SELECT COALESCE(b.title, ls.book_title) as book_title,
                    COALESCE(ls.listened_seconds, (julianday(ls.session_end) - julianday(ls.session_start)) * 86400) as seconds,
                    ls.session_start
                FROM listening_sessions ls
                LEFT JOIN books b ON ls.book_id = b.id
                ORDER BY ls.session_start DESC
                LIMIT 1
            """).fetchone()

            # COUNT(DISTINCT book_path) — unique books ever finished, matching
            # books_started's semantics (a book unfinished then refinished counts
            # once, not twice). No source filter: both 'playback' and 'manual'
            # finishes count. Unfenced by soft-delete flags, matching every other
            # query in this method — see CLAUDE.md's stats-query rule.
            finished = conn.execute("""
                SELECT COUNT(DISTINCT COALESCE(book_id, book_path)) as n FROM book_events WHERE event_type = 'finished'
            """).fetchone()

            # Sprint stats — separate scalar queries against sprint_attempts/
            # sprint_sessions, never joined against listening_sessions (would
            # cartesian-product the same way book_events joined directly against
            # listening_sessions does — see CLAUDE.md).
            sprints_started = conn.execute("SELECT COUNT(*) as n FROM sprint_attempts").fetchone()
            sprints_finished_row = conn.execute("SELECT COUNT(*) as n, AVG(duration_s) as avg_s FROM sprint_sessions").fetchone()

        return {
            'total_sessions': agg['total_sessions'] or 0,
            'books_started': agg['books_started'] or 0,
            'total_seconds': agg['total_seconds'] or 0.0,
            'avg_session_seconds': agg['avg_seconds'] or 0.0,
            'books_finished': finished['n'] or 0,
            'longest_session_title': longest['book_title'] if longest else None,
            'longest_session_seconds': longest['seconds'] if longest else 0.0,
            'longest_session_start': longest['session_start'] if longest else None,
            'last_session_title': last['book_title'] if last else None,
            'last_session_seconds': last['seconds'] if last else 0.0,
            'last_session_start': last['session_start'] if last else None,
            'sprints_started': sprints_started['n'] or 0,
            'sprints_finished': sprints_finished_row['n'] or 0,
            'avg_sprint_s': sprints_finished_row['avg_s'],  # None if no completed sprints yet
        }

    def record_sprint_attempt(self):
        """One row per sprint armed, regardless of outcome — see sprint_attempts'
        CREATE TABLE comment in _create_tables."""
        with self._get_conn() as conn:
            conn.execute("INSERT INTO sprint_attempts DEFAULT VALUES")

    def record_sprint_session(self, duration_s: int):
        """One row per NATURAL sprint completion — see sprint_sessions' CREATE
        TABLE comment in _create_tables. duration_s is the elapsed wall-clock
        time at completion, computed by SprintPanel.update_sprint_state and
        passed through _trigger_complete/sprint_expired."""
        with self._get_conn() as conn:
            conn.execute(
                "INSERT INTO sprint_sessions (completed_at, duration_s) "
                "VALUES (datetime('now'), ?)",
                (duration_s,))

    def reset_sprint_stats(self):
        """Wipes sprint_attempts and sprint_sessions entirely — the Sprint
        equivalent of reset_stats(), triggered by SprintPanel's own
        "Reset all sprint data" button."""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM sprint_attempts")
            conn.execute("DELETE FROM sprint_sessions")

    def has_sprint_data(self) -> bool:
        """True if there is anything for "Reset all sprint data" to actually reset —
        used to dim the button when it would be a no-op (2026-09-10 live ask), same
        idiom as the Library tab's Remove/Rescan buttons and the Themes-tab pool
        buttons. EXISTS is cheap regardless of table size (stops at the first row),
        unlike the COUNT(*) get_overall_stats already runs for the same two tables."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT EXISTS(SELECT 1 FROM sprint_attempts) "
                "OR EXISTS(SELECT 1 FROM sprint_sessions) AS has_data"
            ).fetchone()
        return bool(row['has_data'])

    def get_last_n_days(self, n: int = 7, day_start_hour: int = 0) -> list[dict]:
        """Returns total listening seconds per day for the last N days.
        Days with no activity are included as zero so the chart has a consistent shape."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    strftime('%Y-%m-%d', datetime(session_start, ?)) as date,
                    SUM(COALESCE(listened_seconds, (julianday(session_end) - julianday(session_start)) * 86400)) as seconds
                FROM listening_sessions
                WHERE datetime(session_start, ?) >= datetime('now', ?)
                GROUP BY date
                ORDER BY date ASC
            """, (
                f'-{day_start_hour} hours',
                f'-{day_start_hour} hours',
                f'-{n} days',
            )).fetchall()

        by_date = {r['date']: r['seconds'] for r in rows}

        now = datetime.now()
        today = (now - timedelta(hours=day_start_hour)).date()

        result = []
        for i in range(n - 1, -1, -1):
            d = (today - timedelta(days=i)).isoformat()
            result.append({'date': d, 'seconds': by_date.get(d, 0.0)})
        return result

    def get_books_listened_in_period(self, granularity: str, period_label: str, day_start_hour: int) -> list[dict]:
        if granularity not in self._GRANULARITY_FORMATS:
            raise ValueError(f"Invalid granularity: {granularity!r}")
        fmt = self._GRANULARITY_FORMATS[granularity]
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    b.id AS book_id,
                    ls.book_path,
                    COALESCE(b.title, ls.book_title) as book_title,
                    COALESCE(b.author, ls.book_author) as book_author,
                    ls.book_duration,
                    SUM(COALESCE(ls.listened_seconds, (julianday(ls.session_end) - julianday(ls.session_start)) * 86400)) as clock_seconds,
                    SUM(ls.position_end - ls.position_start) as book_seconds_advanced,
                    MAX(ls.furthest_position) as furthest_position,
                    b.cover_path,
                    b.is_deleted,
                    b.is_excluded,
                    b.is_missing,
                    (SELECT MAX(CASE WHEN be.event_type = 'finished' THEN 1 ELSE 0 END)
                     FROM book_events be WHERE be.book_id = b.id) as is_finished,
                    (SELECT ls2.position_start FROM listening_sessions ls2
                     WHERE ls2.book_id = ls.book_id
                     AND strftime(?, datetime(ls2.session_start, ?)) = ?
                     ORDER BY ls2.session_start ASC LIMIT 1) as period_position_start,
                    (SELECT ls2.position_end FROM listening_sessions ls2
                     WHERE ls2.book_id = ls.book_id
                     AND strftime(?, datetime(ls2.session_start, ?)) = ?
                     ORDER BY ls2.session_start DESC LIMIT 1) as period_position_end
                FROM listening_sessions ls
                LEFT JOIN books b ON ls.book_id = b.id
                WHERE strftime(?, datetime(ls.session_start, ?)) = ?
                GROUP BY ls.book_id
                ORDER BY clock_seconds DESC, COALESCE(book_seconds_advanced, 0) DESC
            """, (fmt, offset, period_label, fmt, offset, period_label, fmt, offset, period_label)).fetchall()
        return [dict(r) for r in rows]

    def get_finished_in_period(self, granularity: str, period_label: str, day_start_hour: int) -> list[dict]:
        """Returns books with a finished event whose event_time falls within the given period."""
        if granularity not in self._GRANULARITY_FORMATS:
            raise ValueError(f"Invalid granularity: {granularity}")
        fmt = self._GRANULARITY_FORMATS[granularity]
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    be.book_id,
                    be.book_path,
                    be.event_time,
                    b.cover_path,
                    b.is_deleted,
                    b.is_excluded,
                    b.is_missing,
                    COALESCE(b.title, be.book_path) as book_title,
                    COALESCE(b.author, '') as book_author
                FROM book_events be
                LEFT JOIN books b ON be.book_id = b.id
                WHERE be.event_type = 'finished'
                AND strftime(?, datetime(be.event_time, ?)) = ?
                GROUP BY be.book_id
                ORDER BY be.event_time DESC
            """, (fmt, offset, period_label)).fetchall()
        return [dict(r) for r in rows]
    
    def get_recently_finished(self, limit: int = 5) -> list[dict]:
        """Returns the most recently finished books, up to limit."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    be.book_id,
                    be.book_path,
                    MAX(be.event_time) as event_time,
                    b.cover_path,
                    b.is_deleted,
                    b.is_excluded,
                    b.is_missing,
                    COALESCE(b.title, be.book_path) as book_title,
                    COALESCE(b.author, '') as book_author
                FROM book_events be
                LEFT JOIN books b ON be.book_id = b.id
                WHERE be.event_type = 'finished'
                GROUP BY be.book_id
                ORDER BY event_time DESC
                LIMIT ?
            """, (limit,)).fetchall()
        return [dict(r) for r in rows]
    
    def write_book_event(self, book_path: str, event_type: str, book_id: int | None = None,
                         day_start_hour: int = 0, source: str = 'playback'):
        """Writes a book_event. source distinguishes a playback (EOF) finish from a
        manual (detail-panel toggle) finish: only source='playback' finishes light
        the streak grid (a manual finish is bookkeeping, not listening). The cache
        recompute below already filters to playback, so a manual finish touches no
        cell — it shows in the Finished tab / filter / detail icon but is invisible
        to the streak grid (no fill, no dot)."""
        with self._get_conn() as conn:
            event_time = datetime.now().isoformat()
            conn.execute("""
                INSERT INTO book_events (book_id, book_path, event_type, event_time, source)
                VALUES (?, ?, ?, ?, ?)
            """, (book_id, book_path, event_type, event_time, source))
            # A playback 'finished' event lights its day in the streak grid
            # (finished ⟹ listened), even with no qualifying session. Same
            # adjusted-date as sessions so the dot and fill share a cell. A manual
            # finish is streak-neutral — _update_streak_grid_cache_for_date counts
            # only source='playback', so re-evaluating the cell here leaves a
            # manual-only day dark. Non-finished events don't touch the grid.
            if event_type == 'finished':
                adj_date = conn.execute(
                    "SELECT strftime('%Y-%m-%d', datetime(?, ?))",
                    (event_time, f'-{day_start_hour} hours')
                ).fetchone()[0]
                self._update_streak_grid_cache_for_date(conn, adj_date, day_start_hour)

    def unfinish_book(self, book_id: int, day_start_hour: int = 0) -> None:
        """Deletes the most recent 'finished' event for a book, then re-evaluates
        that day's streak cell — if the finish was the only thing lighting the day
        (no qualifying session, no other finished event), the cell darkens. Mirrors
        write_book_event's finished ⟹ listened invariant in reverse."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT id, strftime('%Y-%m-%d', datetime(event_time, ?)) AS d "
                "FROM book_events "
                "WHERE book_id = ? AND event_type = 'finished' "
                "ORDER BY event_time DESC LIMIT 1",
                (offset, book_id)
            ).fetchone()
            if row is None:
                return
            conn.execute("DELETE FROM book_events WHERE id = ?", (row["id"],))
            self._update_streak_grid_cache_for_date(conn, row["d"], day_start_hour)

    def clear_finished(self, book_id: int, day_start_hour: int = 0) -> None:
        """Deletes ALL 'finished' events for a book — the detail-panel toggle-off
        ('Mark unfinished' = status reset, a boolean, vs the banner revert which
        deletes only the most recent). Re-evaluates every affected day's streak cell
        so any playback-finish days darken if nothing else backs them; manual-finish
        days were never lit, so clearing them is a no-op on the grid."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT strftime('%Y-%m-%d', datetime(event_time, ?)) AS d "
                "FROM book_events WHERE book_id = ? AND event_type = 'finished'",
                (offset, book_id)
            ).fetchall()
            conn.execute(
                "DELETE FROM book_events WHERE book_id = ? AND event_type = 'finished'",
                (book_id,)
            )
            for r in rows:
                if r["d"]:
                    self._update_streak_grid_cache_for_date(conn, r["d"], day_start_hour)

    def reset_stats(self):
        """Deletes all listening sessions and book events, resets started_at and finished_at on all books."""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM listening_sessions")
            conn.execute("DELETE FROM book_events")
            conn.execute("UPDATE books SET started_at = NULL, finished_at = NULL")
        # No sessions remain, so every grid cell is 0 — no per-date check needed.
        self.reset_streak_grid_cache()

    def get_book_sessions(self, book_id: int) -> list[dict]:
        """Returns individual sessions for a book, newest first."""
        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    id,
                    session_start,
                    COALESCE(listened_seconds,
                        (julianday(session_end) - julianday(session_start)) * 86400
                    ) as listened_seconds,
                    position_start,
                    position_end
                FROM listening_sessions
                WHERE book_id = ?
                ORDER BY session_start DESC
            """, (book_id,)).fetchall()
        return [dict(r) for r in rows]

    def delete_session(self, session_id: int, day_start_hour: int = 0):
        """Hard-deletes a single listening session by id, then re-evaluates its
        adjusted grid cell(s). Both start-day and end-day are checked so a
        midnight-spanning session clears both. Single transaction so cache never
        disagrees with rows."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime(session_start, ?)), "
                "       strftime('%Y-%m-%d', datetime(session_end, ?)) "
                "FROM listening_sessions WHERE id = ?",
                (offset, offset, session_id)
            ).fetchone()
            conn.execute("DELETE FROM listening_sessions WHERE id = ?", (session_id,))
            if row is not None:
                for d in {row[0], row[1]}:  # dedup if same day
                    self._update_streak_grid_cache_for_date(conn, d, day_start_hour)

    def delete_book_stats(self, book_id: int, book_path: str, day_start_hour: int = 0):
        """Deletes all session and event rows for a specific book, then
        re-evaluates each affected adjusted grid cell. Both start-day and end-day
        of every session are gathered so midnight-spanning sessions clear both;
        'finished' event days are gathered too so a finished-but-no-session day
        darkens correctly (finished ⟹ listened, reversed on delete).
        Single transaction."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime(session_start, ?)), "
                "       strftime('%Y-%m-%d', datetime(session_end, ?)) "
                "FROM listening_sessions WHERE book_id = ?",
                (offset, offset, book_id)
            ).fetchall()
            dates = {d for r in rows for d in r}  # all distinct start/end days
            fin_rows = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime(event_time, ?)) "
                "FROM book_events WHERE book_id = ? AND event_type = 'finished'",
                (offset, book_id)
            ).fetchall()
            dates.update(r[0] for r in fin_rows if r[0])  # finished days too
            conn.execute("DELETE FROM listening_sessions WHERE book_id = ?", (book_id,))
            conn.execute("DELETE FROM book_events WHERE book_id = ?", (book_id,))
            conn.execute(
                "UPDATE books SET started_at = NULL, finished_at = NULL WHERE path = ?",
                (book_path,)
            )
            for d in dates:
                self._update_streak_grid_cache_for_date(conn, d, day_start_hour)

    def get_streaks(self, day_start_hour: int) -> dict:
        """Returns current and longest listening streaks in days.

        A day counts toward a streak if it has a session (by start OR end
        adjusted-date — a session spanning the day_start_hour boundary lights
        both, same as build_streak_grid_cache) OR a 'finished' book_event
        (finished ⟹ listened), using the same day_start_hour adjustment as the
        streak-grid cache. This keeps get_streaks() consistent with the cache and
        with StreakGrid._compute_longest_run — a finished-but-no-session day fills
        its cell AND extends the streak, never one without the other. The
        session-end union mirrors build_streak_grid_cache exactly (get_active_periods
        itself stays start-only — it also drives Day/Week/Month nav, which is
        intentionally start-only and must not change)."""
        from datetime import date, timedelta, datetime

        now = datetime.now()
        adjusted_today = (now - timedelta(hours=day_start_hour)).date()
        adjusted_yesterday = adjusted_today - timedelta(days=1)

        offset = f'-{day_start_hour} hours'
        active_set = set(self.get_active_periods('day', day_start_hour))
        with self._get_conn() as conn:
            end_rows = conn.execute(
                "SELECT DISTINCT strftime('%Y-%m-%d', datetime(session_end, ?)) "
                "FROM listening_sessions",
                (offset,)
            ).fetchall()
            fin_rows = conn.execute(
                "SELECT DISTINCT strftime('%Y-%m-%d', datetime(event_time, ?)) "
                "FROM book_events WHERE event_type = 'finished' AND source = 'playback'",
                (offset,)
            ).fetchall()
        active_set.update(r[0] for r in end_rows if r[0])
        active_set.update(r[0] for r in fin_rows if r[0])
        if not active_set:
            return {'current': 0, 'longest': 0}

        # Convert to date objects, sorted newest first
        dates = sorted(
            [date.fromisoformat(d) for d in active_set],
            reverse=True
        )

        # Current streak — walk back from today or yesterday
        current = 0
        anchor = adjusted_today if dates[0] == adjusted_today else adjusted_yesterday
        for d in dates:
            if d == anchor:
                current += 1
                anchor -= timedelta(days=1)
            elif d < anchor:
                break

        # Longest streak — walk entire history
        longest = 1
        run = 1
        for i in range(1, len(dates)):
            if dates[i - 1] - dates[i] == timedelta(days=1):
                run += 1
                longest = max(longest, run)
            else:
                run = 1

        return {'current': current, 'longest': longest}

    # ---- Streak grid cache (364-day date -> 0|1 grid) ----
    #
    # Date attribution adjusts via strftime('%Y-%m-%d', datetime(ts, '-N hours')),
    # keeping the shift in SQL to avoid Python ISO-parse drift. A session "touches"
    # a grid cell if EITHER its start OR its end adjusted-date equals that cell —
    # so a session spanning the day boundary (e.g. 23:50→00:18) marks BOTH days.
    # This is intentionally broader than get_active_periods (which keys on
    # session_start only); the grid is a "did I listen at all that day" view, so
    # both endpoints count. Sessions spanning >1 full day (paused overnight) only
    # mark their two endpoints, not the interior — acceptable for realistic use.
    # day_start_hour is always threaded in as a parameter (this class never reads
    # config — same contract as every other day-boundary method here).

    _STREAK_GRID_DAYS = 364  # today + previous 363 = 52 weeks

    def build_streak_grid_cache(self, day_start_hour: int) -> None:
        """Full rebuild of the 364-day streak grid.

        Drops rows older than the window, seeds all 364 dates at listened=0,
        then flips listened=1 for every adjusted date that has >=1 session.
        Called on first open and on cache-date / day_start_hour mismatch.
        """
        offset = f'-{day_start_hour} hours'
        span = self._STREAK_GRID_DAYS - 1  # 363
        with self._get_conn() as conn:
            today = conn.execute(
                "SELECT strftime('%Y-%m-%d', datetime('now', 'localtime', ?))",
                (offset,)
            ).fetchone()[0]
            oldest = conn.execute(
                "SELECT date(?, ?)", (today, f'-{span} days')
            ).fetchone()[0]

            conn.execute(
                "DELETE FROM streak_grid_cache WHERE date < ?", (oldest,)
            )
            # Seed every day in the window at 0 (idempotent).
            conn.executemany(
                "INSERT OR IGNORE INTO streak_grid_cache (date, listened) VALUES (?, 0)",
                [(d,) for d in (
                    conn.execute("SELECT date(?, ?)", (today, f'-{n} days')).fetchone()[0]
                    for n in range(self._STREAK_GRID_DAYS)
                )]
            )
            # Flip active days on — both start and end adjusted-dates count, so a
            # midnight-spanning session marks both days. Restricted to the window
            # (IN streak_grid_cache rows) so a stray old session can't resurrect a
            # pruned row. A 'finished' book_event ALSO lights its day: a book taken
            # to finished is a listened day even if no session cleared the 60s
            # threshold — otherwise the grid shows a finished dot on an unlit cell.
            # Finished events use the SAME day_start_hour adjustment as sessions so
            # the dot and the fill land on the same cell (see get_streak_grid_finished_dates).
            conn.execute(
                "UPDATE streak_grid_cache SET listened = 1 WHERE date IN ("
                "  SELECT strftime('%Y-%m-%d', datetime(session_start, ?))"
                "  FROM listening_sessions"
                "  UNION"
                "  SELECT strftime('%Y-%m-%d', datetime(session_end, ?))"
                "  FROM listening_sessions"
                "  UNION"
                "  SELECT strftime('%Y-%m-%d', datetime(event_time, ?))"
                "  FROM book_events WHERE event_type = 'finished' AND source = 'playback'"
                ")",
                (offset, offset, offset)
            )

    def get_streak_grid_cache(self) -> dict[str, int]:
        """Returns the whole grid as {date_str: 0|1}."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT date, listened FROM streak_grid_cache"
            ).fetchall()
        return {row['date']: row['listened'] for row in rows}

    def get_streak_grid_finished_dates(self, day_start_hour: int = 0) -> set[str]:
        """ISO date strings within the last 364 days on which at least one book was
        finished. Sourced from book_events (event_type='finished') — books.finished_at
        is never written. Uses the SAME day_start_hour adjustment as the listened-cell
        cache so the finished dot and the listened fill land on the same grid cell
        (a finished day is always a listened day — see build_streak_grid_cache)."""
        offset = f'-{day_start_hour} hours'
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT strftime('%Y-%m-%d', datetime(be.event_time, ?)) AS d "
                "FROM book_events be WHERE be.event_type='finished' AND be.source='playback' "
                "AND date(be.event_time) >= date('now','-364 days')",
                (offset,)
            ).fetchall()
        return {row['d'] for row in rows if row['d']}

    def _update_streak_grid_cache_for_date(self, conn, date_str: str,
                                           day_start_hour: int) -> None:
        """Re-evaluate one grid cell against current sessions, on an open conn.

        date_str is the adjusted date (already day_start_hour-shifted). The
        COUNT re-derives the adjusted date in SQL so attribution stays in one
        place. A session counts toward this cell if its start OR end adjusted-date
        matches — mirroring build_streak_grid_cache, so midnight-spanning sessions
        keep both days active. A 'finished' book_event on this adjusted date ALSO
        keeps the cell lit — so deleting the last session on a day a book was
        finished does NOT darken it (finished ⟹ listened, consistent with
        build_streak_grid_cache). Only writes rows already inside the window (the
        seeded grid) — a date outside it is silently ignored to avoid resurrecting
        pruned cells.
        """
        offset = f'-{day_start_hour} hours'
        count = conn.execute(
            "SELECT COUNT(*) FROM listening_sessions "
            "WHERE strftime('%Y-%m-%d', datetime(session_start, ?)) = ? "
            "   OR strftime('%Y-%m-%d', datetime(session_end, ?)) = ?",
            (offset, date_str, offset, date_str)
        ).fetchone()[0]
        if count == 0:
            count = conn.execute(
                "SELECT COUNT(*) FROM book_events "
                "WHERE event_type = 'finished' AND source = 'playback' "
                "  AND strftime('%Y-%m-%d', datetime(event_time, ?)) = ?",
                (offset, date_str)
            ).fetchone()[0]
        conn.execute(
            "UPDATE streak_grid_cache SET listened = ? WHERE date = ?",
            (1 if count > 0 else 0, date_str)
        )

    def reset_streak_grid_cache(self) -> None:
        """Sets every grid cell to 0. Used when all sessions are gone
        (reset_stats) or on day_start_hour change before a rebuild."""
        with self._get_conn() as conn:
            conn.execute("UPDATE streak_grid_cache SET listened = 0")

    def update_book_metadata(self, path: str, title: str, author: str,
                          narrator: str, year: str) -> bool:
        try:
            with self._get_conn() as conn:
                conn.execute(
                    """UPDATE books
                    SET title=?, author=?, narrator=?, year=?
                    WHERE path=?""",
                    (title or None, author or None, narrator or None, parse_year(year), path)
                )
            return True
        except Exception:
            return False

    def get_book_tags(self, book_id: int) -> list[str]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT tag FROM book_tags WHERE book_id=? ORDER BY tag",
                (book_id,)
            ).fetchall()
        return [r[0] for r in rows]

    def add_book_tag(self, book_path: str, tag: str, book_id: int | None = None) -> str:
        """Returns "ok" on success, else the specific rejection reason: "empty" (blank after
        strip), "book_limit" (this book already has 5 tags), "global_limit" (50 distinct tags
        already exist and this would be a 51st), or "duplicate" (already on this book, or a
        UNIQUE-constraint race). Book Detail's add-tag flow needs to tell "global_limit" apart
        from the other reasons (to show its own cap message, not just a generic red flash) —
        see book_detail_panel.py's _on_add_tag."""
        tag = tag.strip().lower()[:20]
        if not tag:
            return "empty"
        with self._get_conn() as conn:
            if book_id is None:
                row = conn.execute("SELECT id FROM books WHERE path = ?", (book_path,)).fetchone()
                book_id = row[0] if row else None
            # Per-book limit counted by book_id (2026-11-18); by path only when the book has
            # no row, which the tag UI never reaches.
            if book_id is not None:
                count = conn.execute(
                    "SELECT COUNT(*) FROM book_tags WHERE book_id=?", (book_id,)
                ).fetchone()[0]
            else:
                count = conn.execute(
                    "SELECT COUNT(*) FROM book_tags WHERE book_path=?", (book_path,)
                ).fetchone()[0]
            if count >= 5:
                return "book_limit"
            # Only enforce global limit for new tags not already in use
            is_new_tag = conn.execute(
                "SELECT COUNT(*) FROM book_tags WHERE tag=?", (tag,)
            ).fetchone()[0] == 0
            if is_new_tag:
                global_count = conn.execute(
                    "SELECT COUNT(DISTINCT tag) FROM book_tags"
                ).fetchone()[0]
                if global_count >= 50:
                    return "global_limit"
            try:
                conn.execute(
                    "INSERT INTO book_tags (book_id, book_path, tag) VALUES (?, ?, ?)",
                    (book_id, book_path, tag)
                )
                conn.execute(
                    "INSERT OR IGNORE INTO tags (name) VALUES (?)",
                    (tag,)
                )
                return "ok"
            except Exception:
                return "duplicate"  # UNIQUE constraint hit

    def remove_book_tag(self, book_id: int, tag: str) -> None:
        with self._get_conn() as conn:
            conn.execute(
                "DELETE FROM book_tags WHERE book_id=? AND tag=?",
                (book_id, tag)
            )

    def get_hourly_heatmap(self, n_days: int = 14) -> list[dict]:
        """Returns per-(date, hour) listening data for the last n_days calendar days.

        Uses real wall-clock time with no day-start offset so hours are accurate.
        Each row: {date, hour, seconds, books: [{title, minutes}]}
        Sessions that span multiple hours are split so no cell exceeds 3600s.
        Hours with no activity are omitted — the widget fills them as empty cells.
        """
        from collections import defaultdict
        from datetime import datetime as dt, timedelta

        with self._get_conn() as conn:
            rows = conn.execute("""
                SELECT
                    COALESCE(b.title, ls.book_title, ls.book_path) as title,
                    ls.session_start,
                    ls.session_end,
                    COALESCE(ls.listened_seconds,
                        (julianday(ls.session_end) - julianday(ls.session_start)) * 86400) as seconds
                FROM listening_sessions ls
                LEFT JOIN books b ON ls.book_id = b.id
                WHERE strftime('%Y-%m-%d', ls.session_start) IN (
                    SELECT DISTINCT strftime('%Y-%m-%d', session_start)
                    FROM listening_sessions
                    ORDER BY strftime('%Y-%m-%d', session_start) DESC
                    LIMIT ?
                )
                ORDER BY ls.session_start ASC
            """, (n_days,)).fetchall()

        # Split each session across the clock hours it spans
        cells: dict = defaultdict(lambda: {'seconds': 0.0, 'books': defaultdict(float)})
        for r in rows:
            try:
                t_start = dt.fromisoformat(r['session_start'])
                t_end = dt.fromisoformat(r['session_end'])
            except ValueError:
                continue
            total_wall = (t_end - t_start).total_seconds()
            if total_wall <= 0:
                continue
            listened = float(r['seconds'])
            title = r['title']

            # Walk hour boundaries from t_start to t_end
            cursor = t_start
            while cursor < t_end:
                hour_end = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                slice_end = min(hour_end, t_end)
                wall_slice = (slice_end - cursor).total_seconds()
                # Proportion of total wall time in this slice → same proportion of listened_seconds
                slice_listened = listened * (wall_slice / total_wall)
                date_str = cursor.strftime('%Y-%m-%d')
                hour = cursor.hour
                cells[(date_str, hour)]['seconds'] += slice_listened
                cells[(date_str, hour)]['books'][title] += slice_listened
                cursor = slice_end

        result = []
        for (date_str, hour), data in sorted(cells.items()):
            books = [
                {'title': t, 'minutes': max(1, round(s / 60))}
                for t, s in sorted(data['books'].items(), key=lambda x: -x[1])
            ]
            result.append({
                'date': date_str,
                'hour': hour,
                'seconds': min(data['seconds'], 3600.0),
                'books': books,
            })
        return result

    def get_all_tags(self) -> list[dict]:
        """Returns all unique tags with book count and color, sorted alphabetically."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT bt.tag, COUNT(*) as count, t.color
                FROM book_tags bt
                LEFT JOIN tags t ON bt.tag = t.name
                GROUP BY bt.tag
                ORDER BY bt.tag"""
            ).fetchall()
        return [{'tag': r[0], 'count': r[1], 'color': r[2]} for r in rows]

    def get_tag_color(self, tag: str) -> str | None:
        """Returns the color key for a tag, or None if not set."""
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT color FROM tags WHERE name=?", (tag,)
            ).fetchone()
        return row[0] if row else None

    def set_tag_color(self, tag: str, color: str | None) -> None:
        """Sets the color key for a tag. Pass None to reset to neutral."""
        with self._get_conn() as conn:
            conn.execute(
                "INSERT INTO tags (name, color) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET color=excluded.color",
                (tag, color)
            )

    def get_books_by_tag(self, tag: str) -> list[dict]:
        """Returns books that have the given tag, with path, title, author, cover_path and
        active_cover_path (the same one get_active_cover_path gives, None if there is none)."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT b.id AS book_id, b.path, b.title, b.author, b.cover_path, b.is_deleted, b.is_excluded, b.is_missing,
                    (SELECT c.file_path FROM book_covers c
                     WHERE c.book_path = b.path AND c.is_active = 1 LIMIT 1) AS active_cover_path
                FROM books b
                JOIN book_tags t ON b.id = t.book_id
                WHERE t.tag = ?
                ORDER BY b.title""",
                (tag,)
            ).fetchall()
        return [dict(r) for r in rows]

    def get_paths_for_tag_prefix(self, prefix: str) -> set[str]:
        """Returns the set of book paths that have any tag starting with prefix.

        The path is read from the book's own row via book_id (2026-11-18), not from
        book_tags.book_path, so it is always the book's current path."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT DISTINCT b.path FROM book_tags bt JOIN books b ON b.id = bt.book_id "
                "WHERE bt.tag LIKE ? ESCAPE '\\'",
                (_starts_with(prefix),)
            ).fetchall()
        return {r[0] for r in rows}

    def rename_tag(self, old_tag: str, new_tag: str) -> bool:
        """Renames a tag across all books. Returns False if new_tag already exists."""
        new_tag = new_tag.strip().lower()[:20]
        if not new_tag or new_tag == old_tag:
            return False
        with self._get_conn() as conn:
            existing = conn.execute(
                "SELECT COUNT(*) FROM book_tags WHERE tag=?", (new_tag,)
            ).fetchone()[0]
            if existing:
                return False
            conn.execute("UPDATE book_tags SET tag=? WHERE tag=?", (new_tag, old_tag))
        return True

    def delete_tag(self, tag: str) -> None:
        """Removes a tag from all books."""
        with self._get_conn() as conn:
            conn.execute("DELETE FROM book_tags WHERE tag=?", (tag,))

    def get_unique_tag_count(self) -> int:
        with self._get_conn() as conn:
            return conn.execute("SELECT COUNT(DISTINCT tag) FROM book_tags").fetchone()[0]

    def get_tag_suggestions(self, prefix: str, book_id: int) -> list[str]:
        """LIMIT is the global unique-tag cap (add_book_tag enforces 50), not an arbitrary
        display cap — this guarantees every matching tag is always returned regardless of
        prefix, since the app can never have more than 50 distinct tags to match against.
        A smaller LIMIT here previously truncated a broad prefix (e.g. a shared "ai:" namespace
        prefix) to only its first ~10 alphabetically, silently hiding real matches — reported
        live 2026-09-18."""
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT DISTINCT tag FROM book_tags
                WHERE tag LIKE ? ESCAPE '\\'
                AND tag NOT IN (
                    SELECT tag FROM book_tags WHERE book_id=?
                )
                ORDER BY tag LIMIT 50""",
                (_starts_with(prefix.lower()), book_id)
            ).fetchall()
        return [r[0] for r in rows]

    # --- Book Covers ---

    def get_active_cover(self, book_path: str) -> dict | None:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT id, file_path, fit_mode FROM book_covers "
                "WHERE book_path = ? AND is_active = 1 LIMIT 1",
                (book_path,)
            ).fetchone()
            return dict(row) if row else None

    def get_active_cover_path(self, book_path: str) -> str | None:
        cover = self.get_active_cover(book_path)
        return cover['file_path'] if cover else None

    def get_covers_for_book(self, book_path: str) -> list[dict]:
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT id, file_path, is_locked, is_active, fit_mode, sort_order "
                "FROM book_covers WHERE book_path = ? ORDER BY sort_order",
                (book_path,)
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_cover(self, book_path: str, file_path: str, is_locked: bool,
                     is_active: bool, fit_mode: str, sort_order: int) -> int:
        from datetime import datetime, timezone
        added_at = datetime.now(timezone.utc).isoformat()
        with self._get_conn() as conn:
            cursor = conn.execute(
                "INSERT INTO book_covers "
                "(book_path, file_path, is_locked, is_active, fit_mode, sort_order, added_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (book_path, file_path, int(is_locked), int(is_active), fit_mode, sort_order, added_at)
            )
            return cursor.lastrowid

    def set_active_cover(self, book_path: str, cover_id: int) -> None:
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE book_covers SET is_active = 0 WHERE book_path = ?",
                (book_path,)
            )
            conn.execute(
                "UPDATE book_covers SET is_active = 1 WHERE id = ?",
                (cover_id,)
            )

    def set_fit_mode(self, cover_id: int, fit_mode: str) -> None:
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE book_covers SET fit_mode = ? WHERE id = ?",
                (fit_mode, cover_id)
            )

    def delete_cover(self, cover_id: int) -> None:
        with self._get_conn() as conn:
            conn.execute("DELETE FROM book_covers WHERE id = ?", (cover_id,))

    def count_covers_for_book(self, book_path: str) -> int:
        with self._get_conn() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM book_covers WHERE book_path = ?",
                (book_path,)
            ).fetchone()[0]

    # --- Book Files ---

    def upsert_book_files(self, book_path: str, files: list[dict]) -> None:
        """
        Inserts or replaces per-file records for a multi-file book.
        Each dict in files must have keys:
            file_path (str), sort_order (int), duration_ms (int),
            cumulative_start_ms (int), title (str or None)
        Deletes existing rows for book_path before inserting,
        so the table always reflects the current file set.
        """
        with self._get_conn() as conn:
            conn.execute(
                "DELETE FROM book_files WHERE book_path = ?", (book_path,)
            )
            conn.executemany(
                """INSERT INTO book_files
                   (book_path, file_path, sort_order, duration_ms, cumulative_start_ms, title)
                   VALUES (:book_path, :file_path, :sort_order, :duration_ms, :cumulative_start_ms, :title)""",
                [{"book_path": book_path, **f} for f in files]
            )

    def is_book_excluded(self, path: str) -> bool:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT is_excluded FROM books WHERE path = ?", (path,)
            ).fetchone()
            return bool(row and row[0])

    def is_book_missing(self, path: str) -> bool:
        with self._get_conn() as conn:
            row = conn.execute(
                "SELECT is_missing FROM books WHERE path = ?", (path,)
            ).fetchone()
            return bool(row and row[0])

    def set_book_excluded(self, path: str, excluded: bool) -> None:
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET is_excluded = ? WHERE path = ?",
                (1 if excluded else 0, path)
            )

    def set_book_missing(self, path: str, missing: bool) -> None:
        """Sets is_missing — confirmed gone from disk. Independent of
        is_excluded (user-trash): a book can be missing without being
        user-excluded, or both at once (user trashed an already-missing
        book). Unlike is_excluded, is_missing self-heals — see
        upsert_book/upsert_books_batch, which unconditionally reset it to 0
        whenever the scanner rediscovers the folder."""
        with self._get_conn() as conn:
            conn.execute(
                "UPDATE books SET is_missing = ? WHERE path = ?",
                (1 if missing else 0, path)
            )

    def get_excluded_books(self) -> list[tuple]:
        """Returns (path, title, author) for all user-excluded-but-not-location-removed,
        not-currently-missing books (is_excluded=1 AND is_deleted=0 AND
        is_missing=0), ordered by title. Drives the Excluded Books popup in the
        Library settings tab — restoring one calls set_book_excluded(path, False).
        Missing books are deliberately excluded from this list: there is no
        useful "restore" action for a book whose folder isn't there, and
        un-excluding it anyway would just have it re-flagged missing the next
        time the user tries to load it (this was a real bug — see NOTES.md)."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT path, title, author FROM books "
                "WHERE is_excluded = 1 AND is_deleted = 0 AND is_missing = 0 "
                "ORDER BY title COLLATE NOCASE"
            ).fetchall()
            return [(r[0], r[1], r[2]) for r in rows]

    def mark_books_missing(self, paths) -> None:
        """Batch is_missing=1 for books a force rescan confirmed are gone from
        disk, called from the scanner worker thread in bulk. The book stays in
        the DB (progress, history, tags survive); is_missing self-heals the
        next time the scanner rediscovers the folder (see upsert_book/
        upsert_books_batch). No UI side effects here; the scanner's `finished`
        signal drives the library refresh."""
        if not paths:
            return
        with self._get_conn() as conn:
            conn.executemany(
                "UPDATE books SET is_missing = 1 WHERE path = ?",
                [(p,) for p in paths]
            )

    # A readable fingerprint in SQL: what scanner.is_readable_sig says in Python (non-empty,
    # without the "!" mark of a book whose files couldn't all be read).
    _READABLE_SIG_SQL = ("content_sig IS NOT NULL AND content_sig <> '' "
                         "AND substr(content_sig, 1, 1) <> '!'")

    def get_content_sig_map(self, paths) -> dict:
        """path -> content_sig for the given paths whose fingerprint is readable ("", NULL
        and a "!"-marked value are not). Used by the small scan to spot a renamed folder
        and a flagged book back unchanged."""
        wanted = set(paths)
        if not wanted:
            return {}
        with self._get_conn() as conn:
            rows = conn.execute("SELECT path, content_sig FROM books WHERE "
                                + self._READABLE_SIG_SQL).fetchall()
        return {p: s for p, s in rows if p in wanted}

    def get_content_shape_map(self, paths) -> dict:
        """path -> content_shape for the given paths with a readable fingerprint and a
        shape: get_content_sig_map's twin for a clock-shifted folder (Plan_261223 4)."""
        wanted = set(paths)
        if not wanted:
            return {}
        with self._get_conn() as conn:
            rows = conn.execute("SELECT path, content_shape FROM books WHERE content_shape "
                                "IS NOT NULL AND " + self._READABLE_SIG_SQL).fetchall()
        return {p: s for p, s in rows if p in wanted}

    def get_fingerprint_rows(self, locations=None, paths=None) -> list:
        """[{id, path, content_sig, content_shape, last_played}] of every book that is not
        deleted or missing, for the change check (Plan_261223 section 1). Excluded books
        are included: a re-read keeps them excluded. ``locations``: only those under them;
        ``paths``: only those books."""
        sql = ("SELECT id, path, content_sig, content_shape, last_played FROM books "
               "WHERE is_deleted = 0 AND is_missing = 0")
        args = ()
        if paths is not None:
            paths = list(paths)
            if not paths:
                return []
            sql += f" AND path IN ({','.join('?' * len(paths))})"
            args = tuple(paths)
        with self._get_conn() as conn:
            rows = conn.execute(sql, args).fetchall()
        out = [dict(r) for r in rows]
        if locations is not None:
            prefixes = [loc if loc.endswith(os.sep) else loc + os.sep for loc in locations]
            out = [r for r in out if any(r["path"].startswith(p) for p in prefixes)]
        return out

    def get_fingerprint_page(self, after, limit) -> list:
        """The rows get_fingerprint_rows() returns, ``limit`` at a time in path order, those
        after ``after`` ("" for the first page): a pass is built in slices (round H)."""
        with self._get_conn() as conn:
            rows = conn.execute(
                "SELECT id, path, content_sig, content_shape, last_played FROM books "
                "WHERE is_deleted = 0 AND is_missing = 0 AND path > ? ORDER BY path LIMIT ?",
                (after, limit)).fetchall()
        return [dict(r) for r in rows]

    def set_fingerprints(self, rows) -> None:
        """[(path, content_sig, content_shape)] or [(path, content_sig, content_shape,
        expected)]: rewrite stored fingerprints without a re-read (a clock shift on a FAT
        drive, or a shape seeded for an unchanged book). With ``expected``, only a row
        whose content_sig is still that value is changed, so a re-read that landed after
        the check isn't overwritten."""
        if not rows:
            return
        plain = [(r[1], r[2], r[0]) for r in rows if len(r) == 3]
        guarded = [(r[1], r[2], r[0], r[3]) for r in rows if len(r) == 4]
        with self._get_conn() as conn:
            if plain:
                conn.executemany("UPDATE books SET content_sig = ?, content_shape = ? "
                                 "WHERE path = ?", plain)
            if guarded:
                conn.executemany("UPDATE books SET content_sig = ?, content_shape = ? "
                                 "WHERE path = ? AND content_sig IS ?", guarded)

    def get_missing_book_paths(self) -> set:
        """Paths of books flagged is_missing=1, regardless of the other flags.
        The scanner re-reads any of these whose folder it finds again (a normal
        scan otherwise skips known paths): the upsert clears the flag and the
        extraction rebuilds book_files, so a book flagged because one of its files
        vanished doesn't come back with that file still listed. Called from the
        scanner worker thread."""
        with self._get_conn() as conn:
            rows = conn.execute("SELECT path FROM books WHERE is_missing = 1").fetchall()
        return {r[0] for r in rows}

    def get_layout_sources(self, paths) -> dict:
        """{path: (duration, book_files rows)} for the given book paths that have a books
        row, in one connection (a forced Rescan asks for every book). Rows as get_book_files
        returns them."""
        out = {}
        with self._get_conn() as conn:
            for path in paths:
                r = conn.execute("SELECT duration FROM books WHERE path = ?", (path,)).fetchone()
                if r is None:
                    continue
                rows = conn.execute(
                    "SELECT file_path, sort_order, duration_ms, cumulative_start_ms, title "
                    "FROM book_files WHERE book_path = ? ORDER BY sort_order", (path,)).fetchall()
                out[path] = (r[0], [dict(x) for x in rows])
        return out

    def get_book_files(self, book_path: str) -> list[dict]:
        """
        Returns per-file records for a multi-file book, ordered by sort_order.
        Returns empty list if no records exist (single-file or M4B book,
        or book not yet scanned with this version).
        Each returned dict has keys:
            file_path, sort_order, duration_ms, cumulative_start_ms, title
        """
        with self._get_conn() as conn:
            rows = conn.execute(
                """SELECT file_path, sort_order, duration_ms, cumulative_start_ms, title
                   FROM book_files
                   WHERE book_path = ?
                   ORDER BY sort_order""",
                (book_path,)
            ).fetchall()
        return [dict(row) for row in rows]