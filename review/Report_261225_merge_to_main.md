# Merging `feature/book-identity` into `main`: release notes, data changes, trials

Written 2026-12-25 (round I, item 2), describing `feature/book-identity` at `94c401f` (the
inline-edit fix) plus the docs and tool commits of the same round. Nothing was merged
then; merged on 2026-12-28 as `73876ea`, with rounds J and K (`Report_261225_book_watch.md`) added.

**In short:** the merge is clean (`main` has no commits since the branch left it, at
`c2eee33`, 2026-11-18). A Full scan on a copy of today's library changed one value, a year you
had unlocked. Upgrading the 2026-11-18 main-era backup kept every position, session, tag,
finished date and per-book setting that belongs to a book. `main` can still open the result
afterwards; going back costs per-book speed, EQ and balance, the launch restore of the last
book and three multi-file titles, nothing in the history. The full suite on the trial merge:
no failures (section 5).

## 1. What the branch brings

142 commits from 2026-11-18 to 2026-12-25; 27 source files (+8047 lines), 39 new test files.

**A moved or renamed book stays the same book.** Moving or renaming a book's folder used to
leave its history, tags, position and covers on a hidden row and add the folder again as a new
book. Now the scan recognises the folder (same files, or same length and author or title) and
moves the existing book to the new path: history, tags, finished dates, position, speed, EQ,
covers and locks all follow. If two old books could match, it doesn't guess: it adds the folder
as new and records the pair for a later merge screen. Every relink is logged in the database.

**Per-book settings belong to the book, not its folder.** Position, speed, EQ and balance are
stored under the book's number, so a move can't strand them.

**The app notices changes by itself.**
- At launch every book is checked for changed files (a quick fingerprint of names, sizes and
  times), and changed books are re-read in the background. A book is checked again when it
  loads, and whatever the Library, Stats, Tags or Book Detail shows is checked again while it
  is open, paused during slides and blurs.
- New folders are picked up while the app runs (the scan locations are watched), and a book
  whose folder disappears is noticed. A moved last-played book is found again at launch and
  opens where you left it.
- If the playing book's folder is moved while it plays, the next file open finds it at its new
  path and carries on at the same place; a deleted playing book plays to the end of its current
  file.
- A changed cover or title reaches the player, the Library, Stats, Tags and Book Detail
  without reloading the book.

**Rescan is quick.** Rescan adds new books, finds missing and moved ones, and re-reads only the
books whose files changed, then says what it found ("2 new · 1 changed"). The "Full scan"
link on that banner, or a right-click on Rescan, re-reads every book as Rescan used to.
Missing books are now noticed by every scan, not only a full one, but never when a drive is
unplugged.

**Locks and the file-details notice.** Editing a book's title, author, narrator or year locks
all four. If the file's tags change later, the book keeps your values and Book Detail shows
the file's new value with "Use file's" and "Keep mine". A notice never appears for a value
you have not changed.

**Better reading of tags.** A multi-file book takes its title from all its files (the shared
title, else the album), not from the first file's chapter title. Years from 1000 to 2100 are
read (1623, 1796). Hidden files (`._` partners from macOS copies, temp files) are never taken
for audio or covers.

**Fixes found along the way:** a scan that hits a folder name it can't store no longer stops
for good; a stopped scan writes nothing half-read; a book whose file list changed while the app
was closed opens instead of failing; positions are never reset when a book's files are
replaced; multi-file seeks avoid the last 2 s of a file (where mpv hangs); quitting saves
before waiting for a scan; the Library updates row by row when it's open, keeping the book
under the pointer in place; a re-read that arrives during an inline edit is no longer lost
(round I item 1).

**Under the hood:** the dev venv runs on the system Python (SQLite 3.55.0) and no longer needs
`LD_PRELOAD` or the libcaca shim.

## 2. Database and settings changes

All changes are additive. No column or table is removed, no history row is deleted by a
migration, and every migration runs at startup only where its column or table is missing
(the lock rule below runs at every startup but changes nothing once rows agree).

**`books`, new columns (`db.py`, `_create_tables`):**

| Column | Added as | What fills it |
|---|---|---|
| `content_sig` | TEXT, NULL | the folder's fingerprint, written whenever a book is read |
| `content_shape` | TEXT, NULL | the same fingerprint with times rounded to 15 min (FAT/exFAT clock shifts) |
| `file_title`, `file_author`, `file_narrator` | TEXT, NULL | what the tags said at the last read (never the folder-name fallback) |
| `file_year` | INTEGER, NULL | the same, for the year |
| `tag_notice` | INTEGER NOT NULL DEFAULT 0 | one bit per locked field whose tag changed since |
| `file_rules` | INTEGER NOT NULL DEFAULT 0 | which tag-reading rules wrote `file_*`; set to 1 where any `file_*` value exists when the column is added |

A book with NULL fingerprints counts as changed at the first launch after the upgrade, so the
whole library is re-read once in the background (upgrade trial: the launch check found 365
books changed, and the check and its re-reads in batches of 20 took 50 s; 45 more were gone).
The first read of a book under the new columns is silent: no notice can appear for a book
until it has been read twice.

**Lock migration (every startup):** a book with any of its four lock flags set gets all four
set. Values and notices are not touched. It also evens out a book that an older build
(`main`) locked field by field. In the upgrade trial 75 books went from partial to full locks.

**`scan_locations`, new columns:** `st_dev`, `fs_id` (INTEGER, NULL): which filesystem a
location was on at its last walk that found folders, so an empty mount point is told apart
from an emptied location.

**New tables:** `book_relinks` (id, book_id, old_path, new_path, relinked_at): one row per
relink, the audit trail. `book_copy_candidates` (new_book_id, old_book_id, reason, created_at,
resolved): a new book that may be an earlier copy's successor; recorded only, no screen uses it
yet.

**What a scan now writes that it didn't:** a relink moves `books.path` and rewrites the path
copies in `listening_sessions`, `book_events`, `book_tags`, `book_covers` (its old thumbnail
file is deleted when a new one replaces it) and `book_files`. `book_files` is now written in
the scan's own transaction, and a book down to one file loses its stale rows. When a re-read
changes a book's files, its saved position is converted file by file (never reset to 0).
Missing-book detection runs on every scan.

**Settings (`Fabulor.conf`, `config.py`):**
- `pos_<path>`, `speed_<path>`, `eq_mode_<path>`, `balance_<path>` and the five
  `eq_gain_<band>_<path>` keys become `pos_id_<id>` and so on. `migrate_path_keys_to_ids` runs
  once (flag `config_keys_by_id=true`), copies the file to `Fabulor.conf.bak-pre-id-keys`
  first, converts every key whose path has a book row and drops the rest (a key that belongs to
  no book). Your real settings were converted on 2026-11-18; the backup is still there.
- `last_book` (a path) becomes `last_book_id` (a number).
- New: `sleep_fade_default_hint_done` (the fade buttons' right-click hint, learned once).

## 3. Trials on copies of your library

`tools/merge_trial.sh` copies the database (`sqlite3 .backup`), the settings file and the
thumbnail cache into a scratch folder, points HOME and XDG there, opens the real `MainWindow`
offscreen with mpv's audio off, waits for the launch work, runs a Full scan, closes the window
and snapshots the data (`tools/merge_trial.py`). Deletes outside the scratch folder are refused
(a relink of a copy tries to delete the old thumbnail in your real cache; the scanner swallows
the refusal). The book folders were listed before and after each run: no file changed in any
run.

### 3.1 Today's library, this branch, Full scan

Copy of `library.db` and `Fabulor.conf` at 03:15 today (724 rows, 470 visible). Launch 8 s,
Full scan 474 books in 49 s.

| | Before | After |
|---|---|---|
| Books (visible) | 724 (470) | 724 (470) |
| Positions (`books.progress`, `pos_id_` keys) | | unchanged |
| Listening sessions | 2577 | 2577, no row changed |
| Tags / tag colours | 747 / 146 | unchanged |
| Finished dates (`book_events`) | 93 | unchanged |
| Covers (`book_covers`) | 763 | unchanged |
| Locks, titles, authors, narrators | | unchanged |
| Relinks, copy candidates | 93, 0 | 93, 0 |
| Per-book settings keys | 1092 | unchanged |

**One difference:** The Broom of the System, year 1987 → 2010. 2010 is the year in all its
files' tags. Your log has `[META-LOCKS] ... unlocked by the lock icon` for it at 01:07 tonight,
so 1987 was a locked edit of yours, and an unlocked field follows the file on a re-read (a
Rescan on `main` does the same).

### 3.2 Upgrade from the main-era backup, this branch, Full scan

`library.db.bak-2026-11-18-orphans` (06:55 on 2026-11-18, the schema `main` has: no new columns)
with `Fabulor.conf.bak-pre-id-keys` (path-keyed settings). The disk has changed for five weeks
since, so most differences come from the disk; the control in 3.3 separates them.

- **Settings migration:** 940 keys converted, every value identical to the old key's; 7
  dropped, none belonging to a book: `~/test.m4b` (position and speed), a synthetic test book,
  `/mnt/DriveD/test/snaketest`, an exported MP3, a misspelt path ("Adak Palmer") and a key on
  Snakewood's file rather than its folder. `last_book` (The Loser) became `last_book_id`; The
  Loser's folder is gone, so the window opened with no book.
- **Books:** 647 → 736 rows, 406 → 470 visible. 89 new books (folders added since), 19 relinked
  (moved or renamed since; e.g. Doctor Zhivago, The Monk, Mrs Dalloway, A Drop of Corruption
  from Raw to Audiobooks), 25 flagged missing (folders deleted since; your real library has the
  same 25 flagged), Children of Dune back from missing.
- **Positions:** no change to any existing book's position. **Sessions:** 1984, one row's path
  copy rewritten by a relink (A Drop of Corruption). **Finished dates:** 69, unchanged.
  **Tags:** 609, 24 path copies rewritten by relinks, no tag moved to another book.
  **Covers:** 110 rows for new books, 21 path copies rewritten.
- **Locks:** 75 books from partial to full locks (section 2). No locked value changed.
- **Values:** 41 title/author/narrator/year/duration changes, all on unlocked books: tags you
  edited since November (Bảo Ninh, Stanisław Lem, Mrs. Dalloway, ...), and the new multi-file
  title rule (Shadow Country, Echopraxia, The Book of the New Sun #2-5).
- **One book became a new row:** A Girl Is a Half-formed Thing (folder renamed only in the
  case of "f"). Two old rows matched it: the visible one (id 114260, position 0.2 s, no
  sessions, no tags) and an older copy already flagged missing (id 12016, one tag). The
  matcher doesn't guess between two, so it added the folder as a new book and recorded both
  pairs in `book_copy_candidates`. Nothing of value lost here (0.2 s, no history), but the case
  is real: in your daily use the same rename was relinked, because by then 114260 had a
  fingerprint and the fingerprint rule decided. On an upgrade no book has a fingerprint yet.

### 3.3 Control: `main` on the same main-era backup, Full scan

Same copy, `main`'s code (worktree at `c2eee33`), its forced Rescan. Visible books end at 470
in both. Compared with the branch run, by folder:

- `main` added the 19 moved books as new rows and flagged the old ones missing (755 rows
  against 736). What those rows held stays hidden on `main`: 24 tags, one session, and the
  saved place of 12 books (Blood Meridian at 29.8 s, eleven opened but not started, at
  0.05 s). This is the history loss the branch exists to fix; the backup happens to hold
  little listening on the books moved since.
- Relinked books keep their locked values (Doctor Zhivago's title and author, Moby-Dick's
  title, Annihilation's year); `main`'s new rows take the tags.
- `main` reads three multi-file titles from the first file (Shadow Country "... Part 1",
  "Echopraxia 01-10", "The Claw of the Conciliator") and no year before 1900 (Macbeth, The
  Monk: none).
- Nothing else differs.

## 4. Going back to `main` after the branch

Both trial results were opened with `main`'s code and given `main`'s Full scan.

**`main` opens it.** On today's copy after 3.1: launch 3 s, 470 visible, Full scan 474 books
in 54 s, no error in the log. Sessions, tags, finished dates, covers, positions, locks, relinks
and settings keys all unchanged. `main` ignores the new columns and tables, and its
`ALTER TABLE` checks skip what exists.

**What going back costs:**
- **Per-book speed, EQ and balance** are back at the defaults: `main` reads the path keys,
  which no longer exist. The values stay in the file under `pos_id_`/`speed_id_` keys and
  return when the branch runs again. Positions are not affected (`main` restores from
  `books.progress`).
- **No book at launch**: `main` reads `last_book`, which is gone.
- **Three multi-file titles go back to the old rule** on `main`'s Full scan: The Broom of the
  System becomes "Chapter 01 - 1981", Echopraxia "Echopraxia 01-10", The Book of the New Sun
  #2-5 "The Claw of the Conciliator". Back on the branch they stay so until a Full scan (or a
  change to their files), because `main`'s read leaves the fingerprint as it was and the
  branch sees nothing changed. Checked: the branch opened `main`'s result, its launch check
  found all 474 books unchanged, and the three titles stayed.
- While on `main`: moves create new rows again; edits lock one field at a time (the branch
  evens them out at its next start); `main`'s re-reads don't update `file_*`, so after
  returning, a locked book whose tags changed meanwhile shows a notice (correct: the tag did
  change since the branch last read it).
- `Fabulor.conf.bak-pre-id-keys` (2026-11-18) is the only path-keyed settings file; restoring
  it for `main` would lose every setting changed since.

## 5. Trial merge

`git worktree add -b merge-trial-261225 <scratch>/merge-tree main`, then
`git merge --no-ff feature/book-identity` (at `94c401f`): **no conflicts**. `main` has no
commits since `c2eee33`, so a fast-forward would also work.

Full suite in the merge tree (tests import that tree's `src/`, checked: `conftest.py` and
`realapp_driver.py` put it first on `sys.path`; real-app tests included, libmpv present):
**1582 passed, 2 skipped, exit code 0**
(`pyproject.toml`'s `-q` plus the command's `-q` hid pytest's summary line; counted from the
progress dots: no `F` or `E`). The same as on the branch: 1574 at `309e390` plus round I's 8.
Which two tests skipped isn't in the log; the suite's skips are tests that need the desktop
to give a test window real focus or show a popup.

## 6. What stays open

Before merging, your choice:
- Live checks not yet done: the connected passes (round H) and the seven fixes of 2026-12-24
  (TODO.md, "Change check fixes of 2026-12-23/24"); round I's re-read during an edit.
- Whether to merge with `--no-ff` (one merge commit) or fast-forward.

Kept open in TODO.md, not blocking the merge:
- No screen for `book_copy_candidates` (recorded only; section 3.2 shows a case).
- A Restart doesn't reopen the listening session until the next pause and play.
- Non-UTF-8 names: such books are skipped, not supported.
- `db.py` path-prefix queries use `LIKE` with `_` unescaped.
- `test_app_tooltip.py::test_own_wake_shows_without_qt_tooltip_event` fails alone, passes in
  the suite.
- An open Stats panel's 40 ms still-phase gap (not looked into).
- `fabulorenv-conda/` to delete after 2026-12-30.

Closed by this branch and moved to TODO_ARCHIVE.md: the folder-move data loss, the cover
changed outside the app, metadata changed inside an M4B, folder watching, change-aware
scanning with Full scan, the fingerprint checks, the locked-field notice and stale
`book_files` rows.
