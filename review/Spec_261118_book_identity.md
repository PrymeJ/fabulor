# Spec — book identity survives a folder move (2026-11-18)

Branch `feature/book-identity`, written against `c2eee33`, revised the same day after a review
(second Claude instance) and Pryme's answers. Covers TODO.md's Blocking item "Moving a book's folder
loses its tags and listening history", and lays the groundwork the three "Worth fixing" scanner
items depend on (cover and metadata changed outside the app, change-aware scanning). Decisions
below were made with Pryme on 2026-11-18 unless marked open.

## 1. What actually happens today (reproduced)

Repro against a temp DB and library (scratchpad script, not committed): a two-file book with a
session, a tag and a finished event, folder renamed, then scanned.

- **Routine scan** (adding a location, non-force): the new path is unknown, so it is inserted as a
  new row (id 2). The old row (id 1) stays visible. The book is listed twice; id 2 has no history.
- **Rescan** (force): the old row is flagged `is_missing=1` and hidden. Id 2 still has no history.
- **Trash the old row + Rescan** (Pryme's workaround): same as above, old row also excluded.

Nothing is deleted. Sessions, tags and events stay attached to id 1 by `book_id`. The loss is
**detachment**: the history sits on a hidden row. Pryme's real DB had 26 hidden rows with a visible
same-title twin, 4 of them holding data; they were cleared on 2026-11-18 (backup
`library.db.bak-2026-11-18-orphans`, Pryme's call, data not worth keeping).

**When scans run** (checked, `library_controller.handle_background_tasks`): never on a normal
launch of an indexed library (gated since 2026-07-17). Only when a location is added (non-force,
all locations), on Rescan (force, all locations or the selected ones), or when nothing is indexed
yet. So a move made while the app was closed is only noticed at the next Rescan or location add.

## 2. Identity is already the integer `books.id`

- `listening_sessions`, `book_events`, `book_tags` carry `book_id` (migrations in `_create_tables`);
  Pryme's DB has zero null `book_id` rows and zero rows whose `book_path` disagrees with its book's
  `path`. Stats queries group by `book_id`.
- `book_covers` and `book_files` are keyed by `book_path` only.
- Text `book_path` copies are still read in places: `get_paths_for_tag_prefix`, `add_book_tag`'s
  per-book limit count, `get_overall_stats`' `COUNT(DISTINCT book_path)`, title fallbacks
  (`COALESCE(b.title, be.book_path)`).
- QSettings keys `pos_{path}`, `speed_{path}`, `last_book` are path-keyed (`config.py`). Re-keyed by
  id in section 5.
- The covers caches (`_cover_cache`, `_sized_cover_cache`) are keyed by `book_id`.

**So no re-keying of the DB.** A move is fixed by the scanner recognising it and **updating the old
row's path in place**, keeping its `id`. Everything keyed by `book_id` follows for free; the
path-keyed remainder is rewritten in the same transaction (section 4).

## 3. The matching rule

### 3.1 Who is compared

Only **gone rows** against **new folders**, within one scan.

- **New folder**: a folder discovered by this scan's walk whose path is not in `books`.
- **Gone row**: a `books` row (any flag combination: visible, `is_missing`, `is_excluded`,
  `is_deleted`) whose folder does not exist, **and whose parent directory is reachable** (below).
  This is one stat test per row, applied to every row in `books`, not only rows under the
  locations this scan walked. A book can therefore move between locations even when Rescan was run
  on the destination alone.

**A location that does not exist leaves its books alone, always.** This is the case that matters
most on Pryme's machine: his locations (`/mnt/DriveD/Audiobooks`, `/mnt/DriveD/Audiobooks - Raw`)
are folders *inside* the mount, so when the drive isn't mounted they don't exist at all, and the
empty-folder rules below never come into play. Two existing guarantees cover it, and both must
survive this work:

- the scanner skips a location whose root doesn't exist, so it never enters `walked_locations` and
  none of its books are flagged missing (today's behaviour, `scanner.py` Phase 1, pinned by
  `test_offline_location_does_not_flag_its_books`);
- its books' parent directory doesn't exist, so under the reachability test they are never gone
  rows either. They can't be relinked, and so can't be taken over by a matching copy of the same
  book in another location. New with this work; needs its own test.

**Reachable** is the unplugged-drive guard. A parent directory is reachable if it exists and:

- it is not empty, **or**
- it is empty and it is **the same filesystem** as at its last non-empty walk (below).

Why each case:

- A udisks mount (`/run/media/...`) disappears when unplugged, so its books' parent is missing.
- A fixed mount point (`/mnt/books` in fstab) survives unplugging as an empty directory on the root
  filesystem. It then reports the root filesystem's identity, not the recorded drive's, so it is
  unreachable and its books are left alone.
- **A location emptied on purpose** keeps its filesystem, so it is reachable and its rows are gone.
  The case this exists for (found in the second review): consolidating locations by moving all of
  A's books into B and then Rescanning before removing A. An "empty means unplugged" rule would
  insert every book as new in B and leave the history behind on A's rows, permanently, since the
  new rows are then known and never matched.
- **Nothing recorded yet** (the first scan after the migration, or a location never seen
  non-empty): treated as unreachable. That is the safe side.

**"Same filesystem"** uses two recorded values, and either one matching is enough:

- `os.statvfs(path).f_fsid`, when it is non-zero. It identifies the filesystem itself (btrfs: the
  filesystem UUID plus the subvolume; ext4: the UUID), so it survives reboots and plug order. Needed
  because on btrfs (Tumbleweed's default) `st_dev` is an anonymous number handed out at mount
  time, which nothing guarantees to repeat across boots (second review, 2026-11-18).
- `os.stat(path).st_dev`. Needed because `f_fsid` is not always available. Measured on Pryme's
  machine 2026-11-18: both his scan locations are on an NTFS partition mounted through FUSE
  (`fuseblk`, `/dev/sda2`), where `f_fsid` is `0x0` for every path; `st_dev` there is 2050 (8:2,
  the partition's block device), stable for an internal disk. A zero `f_fsid` is treated as no
  information, never as a match: `0 == 0` would say any two FUSE filesystems are the same one.

What is left uncovered is a removable FUSE/FAT drive that comes back under a different device slot
(sdb1 → sdc1): both values say "different", so it reads as unreachable while empty. Safe side; a
non-empty walk records the new values. Whenever an empty location's recorded and current values
differ, the scan logs `[LOCATION-UNREACHABLE] <path> recorded=(dev, fsid) current=(dev, fsid)`, so a
relink that silently didn't happen shows up in the log.

Both are recorded in new `scan_locations.st_dev INTEGER` and `scan_locations.fs_id INTEGER`
columns, written on every walk that discovers at least one folder. For rows from a removed location (`is_deleted`), the parent is no
longer a scan location and has no recorded value, so only the non-empty test applies. They qualify,
which is what lets their history follow them into a remaining location (Pryme, 2026-11-18).

Folder names and titles do not select candidates. Three "Pachinko" folders that all exist are
never compared at all.

### 3.2 When a pair is the same book

Both must hold:

1. **Duration within ±2 s.** Both durations must be > 60 s (a zero/unknown duration never
   matches — `scanner.py` silently produced 0.0 for untagged MP3s until 2026-09-26).
2. **Same author, or the same title** under normalisation (casefold, diacritics stripped, `.m4b`
   etc. extension stripped, bracketed text removed, punctuation dropped):
   - author token sets equal and non-empty, **or**
   - title similarity ≥ 0.8 (`difflib.SequenceMatcher` ratio), **or**
   - one title's token set ⊆ the other's, with at least 2 tokens.

**Which values are compared, on both sides.** The gone row's stored title and author may be locked
user edits that look nothing like the new folder's tags, and a new folder may have junk tags but a
good folder name. Each side therefore offers two (title, author) pairs:

- gone row: its stored values, and the values parsed from its `folder_name_raw` with the current
  naming pattern (the same split `reparse_library` does);
- new folder: its extracted values, and its own folder-name parse.

Test 2 passes if it holds for any of the four combinations. Everything needed is already in the row
or in `pending`; no migration. **It is a yes/no test, never a score that adds up**: the four
combinations are OR-ed, not summed. So a fact that shows up in two pairs (an untagged folder's title
*is* its folder name) can't count twice, and two untagged folders with similar names never outrank
two tagged books with matching titles. Nothing ranks matches; uniqueness (3.3) decides between
them. Keep it that way if the rule is ever tuned: a weighted score would bring the double-count
back.

**Values the app made up are not evidence.** Checked 2026-11-18, the stand-ins that can reach a
compared field:

- `"Unknown Author"`: `_extract_metadata`'s author when there is no author tag and the folder name
  has no `" - "`. Also `Book`'s dataclass default.
- `"Unknown"`: `Book`'s default title when the row's title is empty.
- An empty string or NULL, on either field.

All of these count as empty, and **an empty value never matches**, on either test. This matters
for titles as much as authors: `SequenceMatcher("", "").ratio()` is 1.0, so two empty titles would
otherwise pass the 0.8 test. Compared as names, two unrelated untagged books would share an author
and match on duration alone, which is exactly the false-match class 3.2 exists to stop. The matcher
reads the raw `books` columns, not `Book` objects, so the dataclass defaults can't leak in.

Not a stand-in: a title taken from the folder name when the title tag is missing. That is real
evidence, and it is the folder-name pair anyway; the scanner just lands on the same value for
both pairs. The narrator is never compared, and `""` is its only fallback. Display-only labels
("Unknown title" in Excluded Books, "Unknown book" on the placeholder) are never stored.

**Brackets.** The project's naming convention treats bracket content as part of a folder's identity
(`[Simon Vance]` vs another narrator). Stripping brackets here does not conflict with that: two
such editions differ in duration, and uniqueness (3.3) separates them anyway. Stripping is what
lets a rename that only changes the brackets relink.

**Why both tests** (measured on Pryme's DB, 620 books): duration alone within ±2 s pairs 12 books
with different titles, and 7 are unrelated ("The Tunnel" / "Raw", "Nightwood" / "The Woman in the
Dunes", "The Crying of Lot 49" / "True Grit"). Every unrelated pair scored ≤ 0.42 title similarity
with different authors; every genuine same-book pair passed the second test ("Night at the
Circus" / "Nights at the Circus", "My Antonia.M4B" / "My Ántonia", "The White King (assembled)",
and "The Golden Notebook Doris Lessing" with an empty author via the token-subset test).

**Why ±2 s**: a 130-MP3 → single-M4B remux (Austerlitz) matched to the second; Inherent Vice
differed by 1 s. Re-tagging does not change duration.

**Not stable, deliberately not used**: file count (Austerlitz 130 → 1), file size and mtime
(re-tagging rewrites the file), folder name (renames).

### 3.3 Uniqueness

A pair relinks only if the match is unique both ways: the new folder matches exactly one gone row,
and that gone row matches exactly one new folder. Otherwise nothing is relinked and every new
folder becomes a new book (e.g. one folder copied to two places). Guessing would hang history on
the wrong copy.

### 3.4 Different durations are different books

Pryme's rule: an English and a Danish "Pachinko" share author and title but are different books,
so a duration mismatch never merges, even when author and title match. The cost: a book the user
remade (re-muxed with parts removed, new narrator) starts with fresh history. Recovering it needs
the manual merge in section 7.

### 3.5 Where the matcher runs: hold back, not insert-then-fold

Phase 2 already collects every extracted folder in `pending` and writes them in one
`upsert_books_batch` at the end of the scan (`scanner.py`), so no new row exists until the scan is
over. The matcher runs on `pending` immediately before that write. Matched folders are written as
relinks (section 4); the rest are inserted as today. Nothing is inserted and then folded, and no
duplicate ever reaches the Library.

The write is **one transaction**: the relinks, the batch insert, the relink log rows and the
candidate rows (section 7). Candidates are written after the insert inside it, since
`new_book_id` only exists once the new row does. A crash cannot leave half a scan written.

**Not everything waits for that write** (found writing the step 1 tests): `_extract_metadata`
writes two side tables itself, during Phase 2, keyed by the new folder's path: `book_files`
(`upsert_book_files`) and a locked slot-0 cover (`upsert_cover`, only when that path has no locked
cover yet). So by the time the matcher runs, a relinked folder already has these rows under
`new_path`, and the gone row still has its own under `old_path`. The relink reconciles them:

- `book_files`: the new-path rows are the right ones; the old-path rows are deleted. **Nothing
  references a `book_files` row**, checked 2026-11-18: the table has no id column (its key is
  `(book_path, file_path)`), its only reader is `get_book_files(book_path)` (called by
  `player.py`'s playlist resolver, by book path), and no per-file state exists elsewhere —
  positions are one global offset per book (`pos_`), chapters for multi-file books are rebuilt from
  these rows at load. So deleting the old rows orphans nothing and needs no reference move.
- slot 0: the old row's locked cover is kept (it holds the active flag, and user covers sort after
  it). The extraction-created new-path slot 0 is deleted. **The kept row's `file_path` is
  rewritten**, not just its `book_path`: to the new thumbnail when one was generated, otherwise by
  prefix swap when it points inside the old folder (4.4). Without the delete the book ends up with
  two locked covers; without the rewrite the kept one points at a file that has moved.
- A held-back folder (cancelled scan, below) leaves these side rows under a path with no `books`
  row. Harmless: the next scan's extraction rewrites them.

**A cancelled scan** flushes `pending` early. Uniqueness can't be judged on a partial set (the
second copy may not be extracted yet), so a cancelled scan neither relinks nor inserts any folder
that matched a gone row: those folders are dropped from the flush and come back as new folders on
the next scan. Inserting them would be worse than waiting, since a new folder that becomes a known
row is never matched again. Scans only run on Rescan or a location add, so a held-back book stays
invisible until the next scan completes. Each held-back folder is logged
(`[RELINK-HELD] <path> matched book_id=<id>, scan cancelled`) so "where's my book" has an answer.

## 4. What a relink does (inside the scan's transaction, 3.5)

For a matched (gone row `old`, new folder at `new_path`):

1. `books.path = new_path` on `old`'s row; the extracted metadata is applied through the same
   lock-guarded upsert logic as any rescan (locks still win).
2. `is_missing = 0`, `is_deleted = 0`. **`is_excluded` stays as it was** (Pryme, 2026-11-18: no
   surprises). A trashed book whose folder is later moved stays trashed; it shows in Excluded Books
   at its new path and restores as before. Without relinking it would reappear as a new visible
   book — today's behaviour, which silently undoes the trash.
3. Rewrite `book_path` text to `new_path` in `listening_sessions`, `book_events`, `book_tags`,
   `book_covers`. `book_files` is rebuilt by the normal extraction (`upsert_book_files` deletes and
   reinserts), with the old `book_path` rows deleted.
4. Covers:
   - The scanner thumbnail is regenerated under the new path's hash and the locked slot-0 row is
     repointed to it; the thumbnail filed under the old path's hash is deleted. **Changed
     2026-12-22 (Pryme's live check):** only when the locked cover is itself a current-scanner
     thumbnail (`thumbnails_v2`) or its file is gone. Otherwise (a book added before `89f0595`,
     whose locked cover is in `thumbnails/`, made from the art inside the files) it keeps its
     path and the new thumbnail is deleted: a rename must not change the picture. Doctor
     Zhivago's cover had changed to its folder's `cover.jpg`. A relink that does change the
     active cover file reports it (`covers_changed`) and the Library reloads that picture.
   - Any `book_covers.file_path` under `old_path` is prefix-swapped. **"Under" means
     `Path(p).is_relative_to(old_path)`, never a bare `startswith`**: `/Audiobooks/Dune` would
     otherwise match `/Audiobooks/Dune Messiah/cover.jpg`, and the swap would produce a path that
     doesn't exist. The same applies to every prefix swap in 4.1 (the player's paths, Book
     Detail's) and to any SQL the relink adds: compare with `path = ? OR substr(path, 1, ?) = ?`
     against `old_path + '/'`, not `LIKE`. The existing `LIKE (path + '/%')` queries in `db.py`
     get the separator right, but in `LIKE` the `_` matches any single character, so
     `/a/Book_1/%` also matches `/a/BookX1/...`. That's an older, separate gap, rare in practice
     (it needs two sibling folders that differ only where one has an underscore), and out of
     scope here; it's logged in TODO.md. User covers never need this
     (`save_cover_image` copies them into the covers data dir), but slot 0 can point at the
     original image inside the book folder when thumbnail generation failed (`scanner.py`, the
     `cover_path` fallback).
5. A row is appended to `book_relinks(book_id, old_path, new_path, relinked_at)`. A wrong
   `is_missing` is undone by the next scan; a wrong relink is not, because the history is now on
   another folder and the old path is gone. The log is the audit trail, a future undo, and what the
   earlier-copies tab (section 7) shows.
6. The worker emits `books_relinked([(book_id, old_path, new_path)])` after the commit.

### 4.1 Main-thread handling of `books_relinked`

With section 5's re-keying there is no QSettings work here, and no window where a crash between the
DB commit and a key move loses a position. What remains:

- Refresh the Library and the open panels (the same refresh a finished scan already does).
- **If the relinked book is the loaded one, swap its path strings at once.** No reload, no unload,
  no deferral (Pryme, 2026-11-18, confirmed after the second review). Each is a prefix swap of
  `old_path` → `new_path`:
  - `app.py`: `current_file`; `_current_book`, re-read from the DB by id. The session recorder reads
    the book through `get_book_fn` → `_current_book` and writes `book.path` both at close and into
    the 30 s checkpoint, so a session spanning the relink would otherwise write the old path after
    4.3 has rewritten the table.
  - `player.py`: `_play_target`, each `_virtual_timeline[i]['file_path']`, and `_held_play` while
    playback is still gated.
  - The Library's playing path (`set_playing_path`), so the playing stripe stays on the book.
- **If Book Detail is open on a relinked book** (any book, loaded or not), its `_book_path` is
  swapped too; its cover and metadata writes go through that path.
- Checked, not present: MPRIS (no such code in the app). A crash checkpoint written before the
  swap can still carry the old path into recovery; harmless, since the recovered session is written
  with `book_id` and the reads move to `book_id` in section 5.
  Playback continues on mpv's open handle (a same-filesystem move keeps it valid). Nothing reads
  these strings until the next file open (a VT file switch, an MP3 stop-and-load long seek, which
  reopens `_play_target`), and by then they are correct. No seek state is touched.
- Deferring the swap until a pause or skip was considered and rejected: a file open also happens on
  a natural end-of-file advance, a chapter jump or a seek across files, so the trigger would have
  to sit in front of every open anyway. It would also need a pending state applied on quit and
  unload.
- mpv's own `path` property keeps reporting the old path for the file it has open. Checked: its only
  readers are two diagnostics in `player.py` (`_on_file_loaded`'s trace and the `[VT-DESYNC]`
  tripwire), and both compare basenames, which a folder move does not change.

## 5. Re-key per-book settings by `book_id` (built 2026-11-18)

The review's suggestion, adopted. Every per-book setting was a QSettings key built from the
book's folder path, so it had the stale-path problem on every path change, and a relink would have
needed a cross-thread key move. Building it found **more families than section 2 listed**: besides
`pos_` and `speed_`, the per-book EQ override (2026-10-02) keeps `eq_mode_`, `balance_` and five
`eq_gain_<Hz>_` keys per book. All nine are now `<prefix>id_<id>` (`pos_id_42`), plus
`last_book_id` for `last_book`.

- `Config` methods take a book id; a `None` id reads the default and drops the write. Callers:
  `MainWindow._current_book_id()` (the loaded book: `_current_book.id`, or a lookup by path in the
  short window before `_on_file_ready` sets `_current_book`), `BookDetailPanel._book_id` (from the
  row's `id`/`book_id`, else a lookup), the library's `book.id`, and the two audio tabs, which now
  hold an id instead of a path.
- **One-time migration** at startup, `Config.migrate_path_keys_to_ids(db.get_path_id_map())`,
  before anything reads a per-book setting, guarded by `config_keys_by_id`. It first copies the
  settings file to `Fabulor.conf.bak-pre-id-keys`. A key whose path has no `books` row is dropped
  (kept in the backup). A key reads `<prefix>/<path>` (QSettings splits the path into groups), so
  the prefix must be followed by `/`: `speed_increment` is never touched. Logged once as
  `[CONFIG-ID-KEYS]`.
- **Dry run on a copy of Pryme's real settings** (2026-11-18): 947 path keys, 906 converted, 41
  dropped (no row: `/home/pryme/test.m4b` and folders no longer in the DB), 0 value mismatches,
  `last_book` resolved to its id, no other key changed, a second run a no-op.
- **An older build can't read the id keys.** Checking out `main` after this has run shows every
  book at its start, default speed and global EQ, and that build writes new path keys, which this
  build then ignores (the flag is set). Restoring the backup undoes it.
- **Ids are never reused, and book rows are never deleted** (checked 2026-11-18, second review's
  concern). `books.id` is `INTEGER PRIMARY KEY AUTOINCREMENT` in the code and in Pryme's DB
  (`sqlite_sequence` at 205595, max live id 205249 — the 26 orphans cleared today had the higher
  ids, retired for good). So a new book can't inherit a deleted book's settings; pinned by
  `test_a_deleted_books_id_is_never_reused`, which would catch a table rebuild that drops
  AUTOINCREMENT. And the app never hard-deletes a book: there is no `DELETE FROM books` in `src/`.
  Removing a book or a location only sets `is_excluded`/`is_deleted`, so the row, its id and its
  settings survive, and removing then re-adding a location keeps every position exactly as path
  keys did. No behaviour change. **The one future exception is Merge (section 7)**, which deletes
  the old row: it must move or delete that row's id keys in the same action.
- **The 41 dropped keys, checked against Pryme's backup** (26 distinct paths): none is a spelling
  variant of an existing path (no Unicode-form, trailing-slash, `~` or symlink match). 17 are old
  locations of books moved or renamed before this work — the bug itself. Most of those books have
  newer settings of their own; four hold values the current book lacks (Ada Palmer's ~7h06m
  position from when the folder was spelled "Adak", and three speeds). Not lost by the
  migration: the old builds couldn't read those keys either.
- **Startup with a moved `last_book`** (the folder moved while the app was closed). No scan runs at
  launch, so the row still holds the old path; `restorable_last_book` (`app.py`) returns "" and the
  app opens in the no-book state with no error, as before. The next Rescan relinks the row, and the
  launch after that restores it by id. Loading it mid-session when the relink lands is not done:
  starting a book the user didn't pick is a surprise. **Reversed 2026-12-22 (Pryme)** for the
  launch small scan of [Spec_261222_folder_watch.md](Spec_261222_folder_watch.md) section 5: if it
  relinks `last_book_id`, load that book paused at its saved position once the scan has finished
  and the UI has settled, only if no book has been loaded or selected since launch. It is the book
  the user picked last; a relink found by a later Rescan still doesn't load anything.

The text `book_path` reads from section 2: `get_paths_for_tag_prefix` now joins `books` on
`book_id` and returns the current path; `add_book_tag`'s per-book limit counts by `book_id`; the two
`get_overall_stats` counts use `COUNT(DISTINCT COALESCE(book_id, book_path))`. The two title
fallbacks (`COALESCE(b.title, be.book_path)`) stay: they already join on `book_id` and show the path
only when the book row is gone, when it is the only name left. Tests: `tests/test_config_id_keys.py`.

## 6. Missing detection on every scan — crosses a CLAUDE.md rule (approved)

Relinking needs gone rows found on location-add scans too, or a moved book is listed twice until a
Rescan. CLAUDE.md's soft-delete section lists "runs ONLY on `force_refresh=True`" as a load-bearing
guard. Checked per the "a rationale you inferred is not one that was recorded" rule: the commit
that introduced it (`98def39`, 2026-06-26) states it is load-bearing but gives no reason. The
reasons it records belong to the other guard (reachable locations only, `skipped_dirs` folded into
`discovered`), which stays.

Approved by Pryme, 2026-11-18, on condition of an empty-location guard. The guard is the
reachability test in 3.1: **a walked location that yields zero discovered folders is unreachable
unless it is the same filesystem as recorded (3.1)** — an unreachable location leaves `walked_locations`,
so none of its books are flagged missing. An emptied-on-purpose location (same filesystem) stays
walked, and its books are flagged missing as usual (or relinked, if they moved). The plain "zero
folders means unplugged" form first proposed was replaced after the second review, for the
consolidation case in 3.1. The CLAUDE.md rule is updated in the same commit.

Scope stays as today: `is_missing` is set only for rows under walked locations whose folder was not
discovered. That is a set difference over paths already loaded, no extra I/O. The broader stat test
in 3.1 is used only to find relink candidates.

## 7. Possible earlier copies — recorded now, UI deferred

When a new folder and a gone row share a **title** (the title tests in 3.2 test 2) but fail 3.2
test 1 or 3.3, write a row to a new table. Author alone does not qualify: deleting one Stephen King
book and adding another in the same scan would record a false "earlier copy". The English/Danish
Pachinko case matches on title.

```
book_copy_candidates(new_book_id, old_book_id, reason TEXT, created_at TEXT,
                     resolved INTEGER NOT NULL DEFAULT 0,
                     PRIMARY KEY (new_book_id, old_book_id),
                     FOREIGN KEY (new_book_id) REFERENCES books(id) ON DELETE CASCADE,
                     FOREIGN KEY (old_book_id) REFERENCES books(id) ON DELETE CASCADE)
```

`reason`: `duration_mismatch` or `ambiguous`. The cascade does **not** work as-is: `db.py` sets
`PRAGMA foreign_keys = ON` only inside `_create_tables`, and `_get_conn` opens each connection
without it, so foreign keys are off for normal work. Turning them on in `_get_conn` would start
enforcing every existing `REFERENCES` clause app-wide, which is its own change. So the delete and
merge paths remove candidate rows explicitly instead, and the `ON DELETE CASCADE` stays as
documentation.

**Deferred UI** (Pryme, 2026-11-18): a Book Detail tab that stays hidden unless the book has
unresolved candidates. It lists each earlier copy (title, duration, path, session/tag counts) with
Merge / Keep separate. No popup and no scan-time prompt. Merge = move the old row's
sessions/events/tags/covers to the new `book_id`, move or delete the old row's id-keyed
settings (section 5), and delete the old row; Keep separate =
`resolved = 1`.

## 8. Freshness fingerprint — stored now, used by the next step

New column `books.content_sig TEXT`: a hash of the sorted `(filename, size, mtime_ns)` of the
folder's audio and image files, written at extraction. It covers exactly what extraction reads:
the folder's own files, one level (`_extract_metadata` uses `book_dir.iterdir()`; `CD1/`-style
subfolders are not read today). If extraction ever recurses, the names become paths relative to the
book folder. Relative names, so a move on the same filesystem leaves the fingerprint unchanged (a
copy that resets mtimes reads as changed, which only costs a re-read).

**Used for identity since 2026-12-24** (**Pryme**; supersedes "not used for identity"): before
the matching rule of section 3, a new folder whose readable fingerprint is identical to that of
exactly one gone row, and that row's to exactly one new folder, is the same book (`relink.py`,
`fingerprint_pairs`). No length or name check. Ambiguous fingerprints and everything left over
go through section 3 as before; a row whose folder still exists is never a candidate. Section
3.2 argued only against *requiring* a fingerprint, which this doesn't.

The change-aware scan step uses it to skip unchanged folders in Phase 2. It is also what the two
"changed outside the app" items need: a changed fingerprint means re-read tags and evict the
book's entries from both cover caches. Open there, not here: whether a re-read from a deliberately
fixed file should override a metadata lock (today the lock always wins).

## 9. Known limitation

A known path that now holds a different book is not caught: book X deleted and book Y's folder
renamed to X's old name, or two folders swapping names. The path is neither new nor gone, so Y's
metadata lands on X's history. Rare, out of scope. A later check could flag a known path whose
duration shifted by more than 2 s.

## 10. Implementation order

1. Migrations: `content_sig`, `scan_locations.st_dev` and `fs_id`, `book_copy_candidates`,
   `book_relinks`. Tests in
   `tests/test_scanner_relink.py`: the folder-move repro, plus
   - an unrelated same-duration pair (no relink);
   - Golden Notebook (token subset, empty author);
   - one folder copied to two places (no relink, both new);
   - a trashed book moved (relinks, stays excluded);
   - a move between locations, and a Rescan of the destination alone;
   - **a location that doesn't exist** (Pryme's setup: a folder inside an unmounted drive), while a
     matching copy of one of its books (same duration, same title) is a new folder in another
     location: nothing flagged, nothing relinked, the copy is inserted as a new book;
   - an unplugged udisks location and an unplugged fixed mount point (empty dir, both values
     different): nothing flagged, nothing relinked, logged;
   - every book moved out of location A into B, then Rescan (A empty, same filesystem): all relink;
   - an empty location whose `st_dev` changed but whose non-zero `f_fsid` matches (btrfs
     renumbering): reachable;
   - an empty location with `f_fsid` 0 on both sides and a different `st_dev`: unreachable;
   - an empty location with nothing recorded: left alone;
   - a new folder with junk tags but a good folder name (relinks via its folder-name parse);
   - a gone row with a locked title unlike the new tags (relinks via `folder_name_raw`);
   - slot 0 pointing at an image inside the moved folder (swapped);
   - a cancelled scan with a matched folder pending (neither relinked nor inserted, logged);
   - a session open across a relink (closes with the new path).
2. QSettings re-key by id (section 5), with the backup, the migration test and the
   moved-`last_book` startup test. **Done 2026-11-18.**
3. Missing detection on every scan with the empty-location guard; CLAUDE.md rule updated.
   **Done 2026-11-18.** Two things found building it: `f_fsid` uses the top bit on btrfs and
   overflows SQLite's signed integers, so it is stored as the signed equivalent; and a
   location whose root raises `PermissionError` used to count as walked (zero folders found →
   every book flagged missing on a force rescan), now unreachable
   (`test_unlistable_location_does_not_flag_its_books`, which fails on the old scanner).
   `tests/test_scanner_missing.py::test_non_force_scan_does_not_flag_deleted_folder` asserts the
   old force-only rule. In the same commit it is inverted and renamed to
   `test_normal_scan_flags_deleted_folder`, so the name matches what it asserts and the rule change
   shows in the diff (section 6).
4. Matcher + relink transaction + relink log + candidate recording, in the scanner / `db.py`.
   **Done 2026-11-18.** The rule is `library/relink.py` (pure functions); the one-transaction
   write is `LibraryDB.apply_scan_writes`; the scanner's `_write_results` runs both and emits
   `books_relinked`. Run over every close-duration pair in Pryme's real library (20 pairs within
   ±2 s): the 13 it calls the same book are genuine duplicates (raw and processed copies that
   both exist, so never compared in practice), the 7 it calls different are all unrelated — no
   false match, no miss. Folder names are read the way the scanner reads them ("Author -
   Title"), not through the naming-pattern setting, which the scanner thread can't see.
5. `books_relinked` handling and the loaded-book string swap. **Done 2026-11-18.**
   `MainWindow._on_books_relinked`, `Player.swap_book_paths`, `BookDetailPanel.on_book_relinked`
   (which also updates its cover tab's own `_book_path`, missed in 4.1). Found building it: a
   VT cross-file seek checks `os.path.exists(target_file['file_path'])` and unloads the book as
   missing when it fails, so without the swap, moving the playing book and then crossing a file
   boundary would have unloaded it. Tests: `tests/test_relink_inmemory.py`.
6. Live verification: move a real book folder (multi-file and M4B) with history and a tag; rename
   one; move one between locations; move a trashed one; move the loaded book while it plays (VT,
   then cross a file boundary; single MP3, then a long seek); then Library, Book Detail, Stats.
7. Scale check: a synthetic 3000–5000-book library for the matcher and the per-row stat test
   (CLAUDE.md scale rule). **Done 2026-11-18.** The first matcher compared every new folder with
   every gone row through `SequenceMatcher` and did not finish 50 × 50 in two minutes. Rewritten:
   values normalized once per record; relink pairs only inside the ±2 s window of a
   duration-sorted list (`bisect`); earlier-copy pairs only within a title-key bucket (first
   four letters of the first non-article word). Synthetic results, run on the scanner thread:
   50 moved 0.00 s, 500 moved 0.04 s, **5000 moved (a location renamed) 0.93 s**; relink
   decisions identical to the brute-force version wherever it could run (50, 500, 1000 + 1000).
   The worst case is many new folders plus many *unrelated* gone rows at once: 1000 + 1000 in
   4.1 s (brute force 148.6 s), 3000 + 3000 in 20.4 s, both with a 40-word synthetic vocabulary
   that makes unrelated titles collide far more than real ones do. The title-key index misses
   some earlier-copy suggestions the brute force found (1800 of 4706 there, all same-words-
   different-order synthetic titles); that costs a suggestion in the deferred tab, never a
   relink. The per-row existence check on Pryme's NTFS drive: 621 rows in 106 ms cold, then
   28 / 31 ms (chronological), so under a second cold at 5000 books; it runs only when the scan
   found new folders.

Later, separate steps: change-aware Phase 2 skipping (section 8) with the Full scan affordance
(TODO.md); the cover and metadata re-read; the earlier-copies tab.
