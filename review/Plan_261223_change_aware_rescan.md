# Plan: check every book for changes, and a change-aware Rescan (2026-12-23)

Written against `3cc3fbe` (branch `feature/book-identity`). Approved by Pryme on 2026-12-23
with the changes worked in below (marked **Pryme**). Steps 1-5 and 7 are being built; step 6
(the file-tag columns and the Book Detail notice) is its own later round.
Measurements: `review/Report_261223_fingerprint_check_cost.md`. Builds on the folder-watch
spec (`review/Spec_261222_folder_watch.md`) and the TODO.md entry "Rescan re-extracts every
book" (2026-10-20, with its 2026-11-18 and 2026-12-22 sub-items).

## What Pryme agreed

1. **At launch**, once everything has loaded and settled, compare every book's folder with its
   stored fingerprint and re-read only the changed ones. This replaces the one-day rule:
   `compare_recent`, `_changed_recent` and `get_recently_added_book_paths` go.
2. **Whatever is visible keeps itself up to date** (**Pryme**, 2026-12-24; replaces the
   earlier single-book rules). While the Library, Stats, Tags or Book Detail is open, every
   book is checked: once after the panel's slide, then in repeated passes, the book in Book
   Detail first. With only the main window showing, just the loaded book is. The next pass
   starts 10 s after the last one ended, or 50 times that pass's length if longer. Nothing is
   checked while the window is minimised. A book also gets one check, at the front, when it
   loads or its Book Detail opens. **Built (`ChangeCheck.start_passes`/`view_changed`) but not
   connected:** the second live frame measurement found panel slides worse with it (median
   worst gap +10-15 ms; book switches unaffected; the first run's switch slowdown was a probe
   artefact), `review/Report_261224_change_check_frame_gaps.md`. The connection waits on local
   branch `book-identity-passes-connection-2`. Until it is connected, only the launch
   pass, the check on load and on Book Detail opening, the watcher and Rescan run.
3. **Rescan** runs the same check on demand, plus new and missing books. **Right-click on
   Rescan** runs today's full re-read ("Full scan"). No hint, popup, tooltip or saved setting
   for it (**Pryme**): the Rescan banner's "Full scan" link replaces the hint, and the README
   mentions the right-click.

## The cost, in one paragraph

Warm, Pryme's 474 folders take 0.16-0.19 s to check (0.36 ms a folder on NTFS over FUSE).
Cold, after dropping the caches, they took 0.504 s (median 0.79 ms, slowest 38 ms a folder;
Pryme's run, 2026-12-23). 5000 synthetic folders take 0.3 s of CPU. A full Rescan re-read 471
books in 49 s, so checking is about 100 times cheaper even cold. On a hard drive, the estimate
is 10-30 ms a folder cold: 1-2.5 minutes for 5000. So the check is background work that can
take minutes, and is ordered so the books that matter come first.

## 1. The checker: outside the scanner

A new `FreshnessChecker` (in `library/freshness.py`) runs on its own Python thread, not on the
scanner's `QThread`:
- **The scanner stays free.** `scanner.is_running()` stays False while it checks, so the
  preloader doesn't pause and a failed-open retry never waits behind it.
- **What it does per book:** fingerprint the folder (`os.scandir`, one stat per file: half
  today's cost, same value) and compare it with the stored one. It reads no tags and opens no
  database.
- **It never touches Qt from its thread.** Results go into a plain `queue.Queue`; a main-thread
  timer (100 ms) drains it. So a thread stuck on a dead drive at quit has nothing it can emit.
- **The fingerprint becomes one function** (`folder_fingerprint(path)`, scandir-based), used
  by the checker and the scanner both, so they can't disagree.
- **It is long-lived:** one thread with a work list. The launch pass and the single-book checks
  (load, Book Detail) go through the same thread, single checks at the front.

### What happens to a changed book

- **Recently touched** (**Pryme**): a temporary file in the folder (`is_temporary_name`,
  touched within 10 minutes), or its newest mtime or ctime under a minute old. It gets the
  2 s settle (`settle_recent`, two snapshots): held still with no temporary file, it is
  re-read; still changing, the next pass tries it again.
- **Anything else is re-read, in batches** (**Pryme**: 500 retagged books must not become one
  scan with 500 re-reads). A main-thread `RereadQueue` hands the scanner 20 books at a time,
  each batch its own small scan and commit (`reread={path: REREAD_NOW}`), and only when the
  scanner has nothing running or queued. A request that arrives meanwhile (a failed-open
  retry, the watcher) is queued behind the running batch and runs before the next one, so it
  waits for at most one batch.
- **The watcher's 10-minute re-check is only for books that arrived**: books the scan
  inserted, and re-read books whose folder the watcher saw arrive. A re-read after a tag edit
  never starts it.

### Order, and giving way

- **Order:** the loaded book first, then recently played books (`last_played`, newest first),
  then the rest by location and path. Path order keeps a hard drive's reads close together.
- **Pause:** before each folder the thread waits on a `paused` flag. The main-thread timer sets
  it while:
  - an animation runs (`_ui_busy()`: theme fade, flow animation, panel slide);
  - a book is loading or reloading (switch state not IDLE, a reload pending);
  - a full scan runs.
- **Quitting** (**Pryme**): `closeEvent` sets `cancel` and joins the thread for up to 1 s. The
  thread checks `cancel` before every folder and between every file stat it can't avoid. If it
  is still stuck on the drive after 1 s, the app quits anyway: the thread is a daemon, the
  timer that drains its queue is stopped, and the queue is dropped, so nothing it finds later
  reaches Qt.
- **Sharing a slow drive with playback:** if a folder took over 20 ms (a hard drive) and the
  playing book is on the same device (`st_dev`), the thread sleeps as long as the folder took.
  That keeps it under half the drive's time, so mpv's reads aren't starved. On an SSD this
  never triggers.
- **When it starts at launch:** after the launch small scan has finished, the window is shown,
  the restore flow is done, and 3 s have passed with no animation. It runs once per launch.

### The passes over what is visible

The same fingerprint, through the same thread. The book loaded (or the one in Book Detail)
goes to the front. A load is never delayed: the book opens from its stored rows, and if its
files changed, the existing `files_changed` path reloads it after the re-read. A pass that
finds nothing does nothing on the main thread but drain its results: no signal, no refresh,
no restyle. A pass due during an animation, a book load or a full scan waits (retried every
500 ms).

## 2. Rescan: the same check, plus new and missing books

Rescan (left-click) becomes a small scan with `check_all=True`:
- **New folders:** inserted (settling as a small scan does). **Gone folders:** flagged missing
  (same reachability rules as now, re-checked just before flagging). **Moves:** relinked.
  **Flagged books back:** unflagged. All of this is today's small scan.
- **Every known book's fingerprint under the scanned locations is compared**, in the scan's
  thread. A changed folder is re-read at once (through the `RereadQueue`, at its front, in
  batches of 20) unless it has a temporary file or its newest mtime or ctime is under a minute
  old; those get the 2 s settle first (**Pryme**).
- The banner shows the result once the scan and its batches are done.
- Rescan with folders selected in Settings checks only those locations, as today.

**Right-click on Rescan** runs today's forced `run_scan` ("Full scan") for the same locations a
Rescan would cover: every book re-read, excluded books stay excluded. No menu.

### The Rescan banner (**Pryme's design**)

- Every normal Rescan ends with its result, a "Full scan" link and the usual ✕:
  `2 new · 1 changed · Full scan`, or `No changes found · Full scan`. No "Library updated:".
- Counts, only the non-zero ones, in this order: `N new`, `N changed`, `N missing`, `N moved`,
  `N back`, `N still copying`.
- The link is underlined on hover, with a pointing-hand cursor. It starts the same Full scan as
  right-clicking Rescan, for the same locations the Rescan covered.
- It hides after 3 s if something was found, after 8 s if nothing was, and never while the
  pointer is on the banner. Any other banner message replaces it, link included.
- A Full scan ends with its own result (`Full scan: 471 books read.`) and no link. A cancelled
  or failed Rescan has no link, and neither does a scan Pryme didn't start (launch, watcher).
- **It must fit:** 300 px wide, one row, 15 px Inter, no smaller font. If the separate counts
  don't fit beside the link, they combine: `7 changes · Full scan`. An unreachable location is
  never dropped (`Audiobooks - Raw not reachable · Full scan`; a long name is shortened in its
  middle), and a Rescan that couldn't reach one never says "No changes found". Every text is
  measured with three-digit counts and a long location name; the shortened ones are listed in
  the as-built notes.

## 3. Books with an empty fingerprint (a damaged file)

Today a book with a file that can't be read stores `content_sig = ""`, so it never looks up to
date. Under "re-read what differs", it would be re-read at every launch (Pryme has one:
`FakeAuthor - Fakebook`, an 18-byte `.m4b`).

Fix: store `"!" + sig` instead of `""`, meaning "the files were these, and they couldn't be
read".
- **The checker** compares the folder's fingerprint with the stored one minus the `!`: equal
  means unchanged, so no re-read. A repaired or replaced file changes the fingerprint, and the
  book is re-read.
- **A marked value is not a readable fingerprint** (**Pryme**: as written, `"!…"` is true, so a
  half-copied or damaged new book would have been inserted at once, and `get_content_sig_map`
  would have returned it). One helper, `is_readable_sig(sig)` (true only for a non-empty value
  without the mark), decides it everywhere:
  - `_small_batch`: whether a new book's audio was all readable (otherwise it stays pending);
  - `get_content_sig_map` (relink first pass, unflag-at-once) and its shape twin: only
    readable values are returned;
  - the checker and Rescan's check (`fingerprint_unchanged`), which also accept a marked value
    whose body equals the folder's.
- **Existing `""` rows** are re-read once at the first check, then stored as `"!sig"` if still
  unreadable. **Rows with no fingerprint** (NULL) are also re-read once.

## 4. FAT and exFAT: file times that shift by whole hours

**Not tested on a real drive** (**Pryme**): this follows the kernel's documented behaviour; no
FAT drive was available, and a loop mount needs root. The tests use synthetic stats.
- **FAT32 (vfat)** stores local time with no zone. Linux converts it with the kernel's time
  zone (`sys_tz`, set at boot) unless the drive was mounted with `tz=UTC` or `time_offset=`.
  After a DST change and a reboot, or on a computer in another zone, every file's mtime as
  Linux reports it moves by the same whole number of hours.
- **exFAT** stores a UTC offset with each time. Windows and Linux's exfat driver write it, but
  some cameras and older devices don't, and files without it behave like FAT32.
- **NTFS, ext4, btrfs** store UTC: no shift.

**The effect.** Every book on such a drive would look changed after a DST change, and the fast
relink and unflag paths would miss.

**Fix: a second, shift-proof fingerprint.** `content_shape` = a hash of the sorted (name, size,
mtime mod 15 minutes). A shift by any whole number of quarter hours leaves it unchanged.
- **Checker and Rescan:** fingerprint differs but shape equal means "the clock moved, the files
  didn't". The stored fingerprint is updated without a re-read, logged `[FP-SHIFT]`.
- **Relink first pass and unflag-at-once:** a match on fingerprint OR shape.
- **The risk it takes:** a file rewritten with exactly the same size and a time exactly a whole
  number of quarter hours away would be missed. Full scan covers it.
- **Migration:** `content_shape` is written at every read, and for unchanged books by the
  first launch check. One batched DB write from the main thread.

**Verifying it (for Pryme, with a FAT32 USB stick):** copy a book folder to the stick, run
`stat -c '%y %n' *` in it, change the time zone (`sudo timedatectl set-timezone
America/New_York`), unmount and remount the stick, and `stat` again. A whole-hour difference
confirms the kernel side. Then set the time zone back.

## 5. The loaded book after a re-read

Today a re-read reaches the loaded book only through `files_changed`, which reloads the player
when the files changed. Its title, author, main cover and cover theme stay old until the next
load. Planned, in `MainWindow._on_loaded_book_reread()`, called from the small scan's result
when the loaded book is among the re-read:
- **Title, author, narrator:** set on their labels if they differ, no animation. Book Detail,
  if open on it, refreshes its header the same way.
- **Cover:** compare the new active cover file's bytes (a hash) with the shown one, and do
  nothing if equal. If different, reload it through the usual path: the theme waits while a
  panel is open (`_pending_cover_pixmap`), and the whole swap waits while `_ui_busy()`.
- **No interruption:** if only tags or the cover changed, the file layout is the same, so
  `files_changed` doesn't fire and playback isn't touched.

## 6. Locked fields still win, and the notice in Book Detail (its own round)

**Planned in detail in `review/Plan_261224_locked_field_notice.md` (2026-12-24)**, which
replaces the notes below where they differ (a tag that disappears keeps its stored value).

A re-read never overwrites a locked field: the upsert guards stay. The notice:
- **New columns** `file_title`, `file_author`, `file_narrator`, `file_year`: what the file's
  **tags** said at the last read (**Pryme**: real tag changes only, never the folder-name
  fallback; an untagged field stores NULL and never raises a notice). And `tag_notice`: the
  fields with a notice waiting.
- **At a read:** for a locked field, if the tag's value differs from the previous `file_*`
  value AND from the locked value, the field joins `tag_notice`. A NULL previous value (the
  first read after the migration) is only stored, with no notice.
- **Book Detail**, under the field: "File tag: «New value»", with Use and Dismiss, each a single
  click (**Pryme**). Use takes the value and removes the lock; Dismiss clears the notice until
  the tag changes again. Right-click on the notice also dismisses it.

## 7. A location that's missing, or drops out halfway

Nothing gets flagged or re-read because a drive went away:
- **The checker never flags.** A folder it can't list is skipped. Before each location it
  checks the root is reachable (`open_check._reachable`: exists, lists, same filesystem as
  recorded). After 3 failures in a row it re-checks the root and abandons that location for
  this pass if the root is gone, logged `[CHECK-UNREACHABLE]`.
- **A batch re-read** of a folder that has gone since is skipped by the scan (it needs audio).
- **Rescan:** flagging stays limited to locations that were reachable and are re-checked just
  before `mark_books_missing` (already so in the small scan). A location it couldn't reach is
  reported in the banner.

## 8. Removed

`compare_recent` (scanner, `start_small`, request merging), `_changed_recent`,
`db.get_recently_added_book_paths`, `changed_recent` in `WatchCore.on_scan_result`, and their
tests. The launch small scan runs as before, without it.

## 9. The click block (**Pryme**)

`_swallow_release` is cleared on every press that gets through, so a lost release can't make
the next real click do nothing.

## Build order (each its own commit, tests with each)

0. The click-block fix; the sleep timer's "Right-click to set as default" tooltip stops once a
   default was set that way (remembered in config).
1. `folder_fingerprint` (scandir) used everywhere; `is_readable_sig`; the `"!"` marker;
   `content_shape` and the shape match in the relink and unflag paths. Unit tests with
   synthetic stats, including whole-hour and quarter-hour shifts and a same-size rewrite.
2. `FreshnessChecker` with ordering, pausing, cancel and the slow-drive throttle, plus the
   `RereadQueue`. Unit tests with fake stats (slow, failing, a root that vanishes).
3. Launch pass replacing `compare_recent`; single-book checks on load and Book Detail.
   Real-app tests: 200 books changed while closed with a failed-open retry in the middle that
   doesn't wait for all of them; quitting during the launch check; a location unplugged.
4. Rescan as a change-aware small scan with counts; right-click Full scan; the banner and its
   link. Tests: the link's click, both hide times, staying while the pointer is on it, being
   replaced by another message, absent after a Full scan; every text measured.
5. The loaded book's labels, cover and theme after a re-read. Real-app test: a book retagged
   while it plays is re-read with no gap in playback.
7. Measurements: the launch pass on 5000 synthetic books (main-thread worst gap while it runs
   during playback and a panel slide).

## As built (2026-12-23 Session 5)

Commits: `a3acc68` (click block), `63e2abe` (sleep hint), `fd99ff0` (step 1), `2ac341e`
(step 2), `6734995` (step 3), `6a2d996` (step 4), `d625bd1` (step 5), `142ec03` (step 7).
Step 6 is not built.

- **The banner's font is Open Sans Condensed 15 px, not Inter.** `main.py` sets it as the app
  font and no stylesheet overrides it for the banner; Inter isn't installed here (`fc-match
  Inter` gives Roboto). Everything was measured in the real font, room 264 px of the 300 px
  banner (the ✕ and margins take the rest).
- **Measured texts.** Fit as they are: `1 new · 1 changed · 1 missing · Full scan`,
  `123 new · 456 changed · Full scan`, `123 new · 456 changed · 789 missing · Full scan`
  (242 px), `345 still copying · Full scan`, `No changes found · Full scan`,
  `Audiobooks - Raw not reachable · Full scan`. Shortened:
  - all six counts at three digits: `621 changes · Full scan`;
  - a long location name: `Audiobooks …aptop Drive not reachable · Full scan`;
  - a long name with three-digit counts: `579 changes · Audi…rive not reachable · Full scan`
    (counts combine first, then the name is shortened);
  - two unreachable locations: `579 changes · 2 locations not reachable · Full scan`.
- **The link** takes the banner text's own colour and is underlined only on hover.
- **A Rescan during the launch scan** still drops the launch restore, as the old Rescan did
  (the new one doesn't stop the launch scan, so it now does this explicitly).
- **README only** for right-click Full scan; no tooltip, KEYBINDINGS.md not touched.
- **Refreshes during the launch pass.** Each re-read batch used to refresh a closed Library in
  full (125-186 ms each, 15 during a 600-book pass). A closed Library's refresh now waits while
  the check is still finding or re-reading books, up to 10 s.
- **Step 7, 5000 synthetic books, 600 changed, 1 ms added per folder, during playback and a
  panel slide (OFFSCREEN, which reads high):** check 8.0 s, re-reads 8.1 s; worst main-thread
  gap 192 ms against 248 ms in a control run without the check; 2 full refreshes. Starting the
  pass costs 65-87 ms on the main thread (building 5000 items); left as is.
- **Cold run on Pryme's drive** (read-only): 474 folders in 0.504 s (median 0.79 ms, slowest
  38 ms a folder); the warm run after it 0.189 s.
- **The FAT/exFAT shift handling has not been tested on a real drive**, only with synthetic
  stats (section 4).

## Fixes after live checks (2026-12-23 evening and 2026-12-24)

- **Rescan and fresh edits:** `is_copying`'s 60 s rule was wrong for a Rescan (people edit a
  tag and press Rescan at once). A Rescan snapshots recently touched folders twice, 2 s apart
  (`settle_recent`); held still with no temporary file means changed and re-read now. The
  passes over what is visible use the same settle (section 1).
- **Book Detail:** shows a re-read for whichever book it holds, keeps its cover (resolved from
  the active cover), and its book goes first in every pass while it is open (section 1).
- **Covers:** thumbnails are written only when their bytes differ; re-read books with a new
  thumbnail go through `covers_changed` and are reloaded in place, Library open or closed,
  after small and Full scans; Stats and Tags follow from the shared cache.
- **The loaded book's Library row** waits for the queued row update while the Library is open.
