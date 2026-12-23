# Plan: check every book for changes, and a change-aware Rescan (2026-12-23)

Written against `3cc3fbe` (branch `feature/book-identity`). Not built: waiting for Pryme's OK.
Measurements: `review/Report_261223_fingerprint_check_cost.md`. Builds on the folder-watch
spec (`review/Spec_261222_folder_watch.md`) and the TODO.md entry "Rescan re-extracts every
book" (2026-10-20, with its 2026-11-18 and 2026-12-22 sub-items).

## What Pryme agreed

1. **At launch**, once everything has loaded and settled, compare every book's folder with its
   stored fingerprint and re-read only the changed ones. This replaces the one-day rule:
   `compare_recent`, `_changed_recent` and `get_recently_added_book_paths` go.
2. **When a book loads or its Book Detail opens**, check that one folder, off the main thread.
3. **Rescan** runs the same check on demand, plus new and missing books. **Right-click on
   Rescan** runs today's full re-read ("Full scan"), with the one-time hint (TODO.md,
   2026-11-18).

## The cost, in one paragraph

Warm, Pryme's 474 folders take 0.16 s to check (0.36 ms a folder on NTFS over FUSE); 5000
synthetic folders take 0.3 s of CPU. A full Rescan re-read 471 books in 49 s, so checking is
about 300 times cheaper than re-reading. Cold is not measured yet (needs Pryme's sudo; the
command is in the report). On a hard drive, the estimate is 10-30 ms a folder cold: 1-2.5
minutes for 5000. So the check is designed as background work that can take minutes, and is
ordered so the books that matter come first.

## 1. The checker: outside the scanner

A new `FreshnessChecker` (in `library/freshness.py`) runs on its own Python thread, not on the
scanner's `QThread`:
- **The scanner stays free.** `scanner.is_running()` stays False while it checks, so the
  preloader doesn't pause and a failed-open retry never waits behind it.
- **What it does per book:** fingerprint the folder (`os.scandir`, one stat per file: half
  today's cost, same value) and compare it with the stored one. It reads no tags and writes
  nothing to the DB from its thread.
- **What it reports:** batches of changed paths, sent to the main thread through a queued
  signal. These go to the watcher's re-check (`folder_watcher.start_rechecks`, marked dirty),
  the way `changed_recent` does today. The watcher re-reads each one once two snapshots 5 s
  apart agree, so a half-copied folder is never read early. A re-read is then a short small
  scan of a few books.
- **The fingerprint becomes one function** (`folder_content_sig(path)`, scandir-based), used
  by the checker and the scanner both, so they can't disagree.

### Order, and giving way

- **Order:** the loaded book first, then recently played books (`last_played`, newest first),
  then the rest by location and path. Path order keeps a hard drive's reads close together.
- **Pause:** before each folder the thread waits on a `paused` flag. A main-thread timer
  (250 ms) sets it while:
  - an animation runs (`_ui_busy()`: theme fade, flow animation, panel slide);
  - a book is loading or reloading (switch state not IDLE, the open guard held, or a reload
    pending);
  - a full scan runs.
- **Stop on quit:** `closeEvent` sets a `cancel` flag, and the thread checks it before every
  folder. The thread is a daemon, so quitting never waits on it. A stat stuck on a dying
  drive can't be interrupted, but it can't hold up quitting either.
- **Sharing a slow drive with playback:** if a folder took over 20 ms (a hard drive) and the
  playing book is on the same device (`st_dev`), the thread sleeps as long as the folder
  took. That keeps it under half the drive's time, so mpv's reads aren't starved. On an SSD
  this never triggers.
- **When it starts at launch:** after the launch small scan has finished, the window is shown,
  the restore flow is done, and 3 s have passed with no animation. It runs once per launch.

### A single book: on load and on Book Detail

The same fingerprint on a `QThreadPool` worker, for one folder. If it changed, the book goes to
the watcher's re-check like any other. A load is never delayed: the book opens from its stored
rows, and if the files themselves changed, the existing `files_changed` path reloads it after
the re-read.
- At most one check per book per 30 s, so opening Book Detail repeatedly doesn't stat the same
  folder each time.
- Skipped while the launch pass hasn't reached that book yet but already holds it as changed.

## 2. Rescan: the same check, plus new and missing books

Rescan (left-click) becomes a small scan with a new `check_all=True`:
- **New folders:** inserted. **Gone folders:** flagged missing (same reachability rules as
  now). **Moves:** relinked. **Flagged books back:** unflagged. All of this is today's small
  scan.
- **Every known book's fingerprint is compared.** The changed ones are re-read in the same
  scan, unless a copy is still in progress in that folder (a temporary file, or two snapshots
  that disagree), in which case they go to the watcher's re-check as now.
- Rescan with folders selected in Settings checks only those locations, as today.
- It does occupy the scanner: Pryme asked for it and is waiting for the counts.

**Right-click on Rescan** runs today's forced `run_scan` ("Full scan"): every book re-read,
excluded books stay excluded. No menu.

**The one-time hint** (TODO.md 2026-11-18): when the first change-aware Rescan finishes, a small
popup above the Rescan button says: "Rescan reads only what changed. Right-click it to read
every book again." with a Dismiss link. Dismissing it, or right-clicking the popup, sets
`rescan_hint_dismissed` in config, and it never shows again. A Full scan also counts as having
found the right-click, so the hint stops.

### What Pryme sees after a Rescan

The status banner gives counts, only the non-zero ones, in this order:
- `Library updated: 2 new · 1 changed · 1 missing · 1 moved`
- `Library updated: 1 back · 2 still copying` (unflagged books, and folders handed to the
  watcher because a copy is in progress)
- Nothing changed: `Library is up to date: 471 books.`
- Full scan: `Full scan: 471 books read.` during it the banner shows today's progress
  (`Loading library... (n/N)`).
- A location that couldn't be reached: `Library updated · Audiobooks - Raw not reachable`,
  so an unplugged drive doesn't read as "up to date".

To check before building: whether the longest line fits the 300 px banner. If not, the order
above is also the order of what gets dropped, and dropped counts are summarised as "· …".

## 3. Books with an empty fingerprint (a damaged file)

Today a book with a file that can't be read stores `content_sig = ""`, so it never looks up to
date. Under "re-read what differs", it would be re-read at every launch (Pryme has one:
`FakeAuthor - Fakebook`, an 18-byte `.m4b`).

Fix: store `"!" + sig` instead of `""`, meaning "the files were these, and they couldn't be
read".
- **The checker** compares the folder's fingerprint with the stored one minus the `!`: equal
  means unchanged, so no re-read. A repaired or replaced file changes the fingerprint, and the
  book is re-read.
- **Everything else** that compares fingerprints (the relink first pass, unflag-at-once, the
  flagged-copy settle) sees `"!…"` as different from any real fingerprint, exactly as it sees
  `""` today. Their behaviour doesn't change.
- **Existing `""` rows** are re-read once at the first check, then stored as `"!sig"` if still
  unreadable. **Rows with no fingerprint** (NULL, none visible in Pryme's DB) are also re-read
  once.

## 4. FAT and exFAT: file times that shift by whole hours

**What the kernel does.** This is from the kernel's documented behaviour, not tested here: no
FAT drive was available, and a loop mount needs root.
- **FAT32 (vfat)** stores local time with no zone. Linux converts it with the kernel's time
  zone (`sys_tz`, set at boot) unless the drive was mounted with `tz=UTC` or `time_offset=`.
  After a DST change and a reboot, or on a computer in another zone, every file's mtime as
  Linux reports it moves by the same whole number of hours.
- **exFAT** stores a UTC offset with each time. Windows and Linux's exfat driver write it, but
  some cameras and older devices don't, and files without it behave like FAT32.
- **NTFS, ext4, btrfs** store UTC: no shift.

**The effect.** Every book on such a drive would look changed after a DST change: a full
re-read the user never asked for. And the fast relink and unflag paths, which compare
fingerprints, would miss. Those books would still relink through the slower metadata match
(duration and author), but only after their copy settles.

**Fix: a second, shift-proof fingerprint.** `content_shape` = a hash of the sorted (name, size,
mtime mod 15 minutes). A shift by any whole number of quarter hours (every UTC offset in use is
one) leaves it unchanged.
- **Checker:** fingerprint differs but shape equal means "the clock moved, the files didn't".
  The stored fingerprint is updated without a re-read, logged `[FP-SHIFT]`.
- **Relink first pass and unflag-at-once:** a match on fingerprint OR shape.
- **The risk it takes:** a file rewritten with exactly the same size and a time exactly a whole
  number of quarter hours away would be missed. A tag edit that keeps the size is already
  invisible to the fingerprint if the tagger keeps the mtime. Full scan covers both.
- **Migration:** `content_shape` is written at every read, and for unchanged books by the
  first launch check (it has the stats already). One batched DB write from the main thread.

**Verifying it (for Pryme, with a FAT32 USB stick):** copy a book folder to the stick, run
`stat -c '%y %n' *` in it, change the time zone (`sudo timedatectl set-timezone
America/New_York`), unmount and remount the stick, and `stat` again. A whole-hour difference
confirms the kernel side. Then set the time zone back. The plan's tests use synthetic stats, so
the fix doesn't depend on a real FAT drive.

## 5. The loaded book after a re-read

Today a re-read reaches the loaded book only through `files_changed`, which reloads the player
when the files changed. Its title, author, main cover and cover theme stay old until the next
load. Planned, in `MainWindow._on_loaded_book_reread(book)`, called from the small scan's
result when the loaded book is among the re-read:
- **Title, author, narrator:** set on their labels if they differ (`ScrollingLabel.setText`,
  no animation). Book Detail, if open on it, refreshes its header the same way.
- **Cover:** compare the new active cover's file bytes (a hash) with the shown one, and do
  nothing if equal. If different, load it and apply it through `_apply_main_cover`:
  - the theme waits while a panel is open (`_pending_cover_pixmap`, existing);
  - the whole swap waits while `_ui_busy()` (a flow animation, a theme fade), so it never
    lands mid-animation;
  - the Library row's cover reloads as built in `ee51f8c`.
- **No interruption:** if only tags or the cover changed, the file layout is the same, so
  `files_changed` doesn't fire and playback isn't touched. A changed file layout reloads as
  now, after the labels and cover.

## 6. Locked fields still win, and the notice in Book Detail

A re-read never overwrites a locked field: the upsert guards stay. The notice Pryme agreed to
(TODO.md, 2026-12-22):
- **New columns** `file_title`, `file_author`, `file_narrator`, `file_year`: what the files
  said at the last read, written at every read whether the field is locked or not. And
  `tag_notice`: the fields with a notice waiting.
- **At a read:** for a locked field, if the file's value differs from the previous `file_*`
  value AND from the locked value, the field joins `tag_notice`. When the previous value is
  NULL (the first read after the migration), it's only stored, with no notice: otherwise
  every locked book would raise one at once.
- **Book Detail**, under the field: "File tag: «New value»", with a Use link and a Dismiss
  link.
  - **Use** takes the value and removes the lock.
  - **Dismiss** clears the notice. Since the file's value is stored, the notice comes back
    only when the file changes again.
  - Mouse-first: right-click on the notice dismisses it; a click on the value focuses it, and
    a second click uses it.
- Nothing in the Library list; the notice lives in Book Detail only.

## 7. A location that's missing, or drops out halfway

Nothing gets flagged or re-read because a drive went away:
- **The checker never flags.** A folder it can't list is skipped and reported as nothing.
  Before each location it checks the root is reachable: it exists, can be listed, and is the
  same filesystem as recorded (`_same_filesystem`, the scanner's rule). If several folders in
  a row fail, it re-checks the root and abandons that location for this pass if the root is
  gone, logged `[CHECK-UNREACHABLE]`.
- **A changed book handed to the re-check** is snapshotted again before any read. A gone
  folder is dropped there, as today.
- **Rescan:**
  - flagging stays limited to locations that were reachable;
  - new: each location's reachability is checked again right before `mark_books_missing`, so a
    drive pulled mid-scan flags nothing;
  - a re-read whose location became unreachable by the time its batch is written is
    discarded, not written. Otherwise an unreadable file would store fallback metadata (the
    folder name as title, no duration) over good data.

## 8. Removed

`compare_recent` (scanner, `start_small`, request merging), `_changed_recent`,
`db.get_recently_added_book_paths` if nothing else uses it, `changed_recent` in
`FolderWatcher.on_scan_result`, and their tests. The real-app scenario `watch_launch_changed`
becomes "a book changed while closed is re-read at launch, whatever its age".

## Build order (each its own commit, tests with each)

1. `folder_content_sig` (scandir) used everywhere; the `"!"` empty fingerprint; `content_shape`
   column and the shape match in the relink and unflag paths. Unit tests with synthetic stats,
   including whole-hour and quarter-hour shifts and a same-size rewrite.
2. `FreshnessChecker` with ordering, pausing, cancel and the slow-drive throttle. Unit tests
   with a fake clock and a fake `stat` (slow, failing, a root that vanishes).
3. Launch pass replacing `compare_recent`; single-book checks on load and Book Detail.
   Real-app tests: a book changed while closed (old and new), the loaded book changed, a
   location unplugged before and during the pass.
4. Rescan as a change-aware small scan with counts; right-click Full scan; the one-time hint.
   Real-app tests for each banner line, including "up to date" and an unreachable location.
5. The loaded book's labels, cover and theme after a re-read; no reload when only tags or the
   cover changed.
6. File-tag columns and the Book Detail notice.
7. Measurements: the launch pass on 5000 synthetic books (main-thread worst gap while it runs
   during playback and a panel slide), and Pryme's cold numbers once he has run the command.

## Questions for Pryme

1. **The hint's wording and moment:** after the first change-aware Rescan finishes, or the
   first time the pointer rests on Rescan?
2. **The tag notice for title and author:** for an untagged book the "file value" is what the
   folder name gives. Should a folder rename raise a notice too, or only real tag changes?
3. **Book Detail's check:** on every opening (at most every 30 s), or only once per launch?
