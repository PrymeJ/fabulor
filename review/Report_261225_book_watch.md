# Round J: the book-folder watch (2026-12-25)

Pryme's live test failed: a tag change didn't show in an open Book Detail. The passes made the
delay grow with the library, and books not on screen weren't checked at all. New rule: a changed
book updates within seconds, whatever is on screen and whatever the library's size.

Code at the commit that adds this file. Raw data: `review/Data_261225_book_watch.json` (book paths
removed).

## 1. Probe: does inotify see changes on the FUSE drive?

On Pryme's machine, a scratch folder on `/mnt/DriveD` (NTFS, `fuseblk`), inotify through ctypes,
watching IN_CLOSE_WRITE, IN_MOVED_TO, IN_MOVED_FROM and IN_DELETE. Every case was reported:

| Change | Events | After |
|---|---|---|
| temp file + `os.replace` (mutagen on the temp) | CLOSE_WRITE `.book.m4b.tmp`, MOVED_FROM it, MOVED_TO `book.m4b` | 0.05 s |
| in-place mutagen save | CLOSE_WRITE `book.m4b` | 0.00 s |
| cover rewritten in place | CLOSE_WRITE `cover.jpg` | 0.12 s |
| cover temp + rename | CLOSE_WRITE `cover.jpg.part`, MOVED_TO `cover.jpg` | 0.11 s |
| Fabricator's save, run on a copy (ffmpeg to `._fab_tmp_<ms>.m4b`, `rename` over, as in its `src/main/ffmpeg.ts`) | CLOSE_WRITE `._fab_tmp_…`, MOVED_TO `book.m4b` | 0.12 s |
| deleted file | DELETE `cover.jpg` | 0.00 s |
| 10 s in-place write | one CLOSE_WRITE, at its end | +10.0 s |
| book folder renamed (parent watched) | MOVED_FROM / MOVED_TO | 0.00 s |

Adding a watch costs about 0.07 ms a folder on DriveD (Pryme's 477 folders: 34 ms).

Unplanned confirmation: during the slide measurement (section 5) a real book on DriveD was
rewritten at 22:05:29-30 (its `.m4b` and `.jpg`): Pryme saving it, he confirmed afterwards.
Pryme's running Fabulor, restarted by `entr` onto this tree at 21:40, reported the folder at
22:05:30.55 and re-read it at 22:05:32.72.

## 2. What was built

- `library/book_watch.py`: `BookWatcher`, one thread that watches every book folder (books not
  deleted or missing, under a current location, the set the change check uses). An event only
  means "check this folder": it goes to `ChangeCheck.check_books()`, so fingerprints, the settle,
  locks and notices work as before. Hidden and temp names are ignored, and a burst of events is
  one check per folder 0.3 s after its last event (`GROUP_S`, a wait inside the thread, not a
  timer). The platform API sits behind `WatchBackend` (add, remove, wait, wake);
  `InotifyBackend` is the Linux one, and `make_backend()` returns None elsewhere, where the
  passes alone work as before.
- The set of watches is resynced on the thread after every small scan (books added, moved,
  relinked, flagged; a drive back, through the root watcher's scan) and every full scan, after a
  location is added or removed, and when the change check finds a lost location again. A folder
  moved or unmounted loses its watch at once (the kernel's own event); one that isn't there is
  tried again at the next resync.
- A queue overflow, refused watches (a limit or a permission), or the thread failing: logged,
  and every book is checked once (`ChangeCheck.check_all`, not repeated while one runs).
- Pauses: the existing ones hold the adding of watches between 50-folder slices; events are
  still read and reported, and the checker keeps them queued until the pause ends.
- Passes: `PASS_FACTOR = 5`, counting only time spent checking folders (the checker now adds up
  each folder's check, not pauses or the slow-drive throttle). The 10 s floor stays. No other
  timers.

## 3. Real-app tests, passes off

`tests/test_realapp_watch.py`, the real MainWindow offscreen, the passes and the launch pass
turned off so only the watch can find a change. Another book is loaded. Each case is done with a
replaced file (written beside it under a hidden temp name, renamed over) and with an in-place
mutagen save; the clock starts when the last write ended. Seconds until in the database / on
screen ("on screen": Book Detail's title, the locked book's notice, the open Library's row; else
the database). Limit 6 s for all.

| Case | 20 books | 500 | 5000 |
|---|---|---|---|
| Book Detail open, unlocked | 2.49-2.50 | 2.49-2.52 | 2.47-2.51 |
| Book Detail open, locked (notice shown) | 2.50-2.53 | 2.50-2.51 | 2.52-2.53 |
| Library open, row in view (row shown) | 2.79-2.82 | 2.79-2.81 | 2.86-2.87 |
| Library open, row far off screen | 2.45-2.50 | 2.45-2.50 | 2.49-2.53 |
| Library closed | 2.47 | 2.46-2.49 | 2.46-2.47 |
| Stats open | 2.44-2.52 | 2.51 | 2.52-2.53 |
| 30 books at once (19 at 20 books), the last one | 2.46-2.47 | 2.56 | 2.54-2.64 |
| a file that takes 10 s to write, from its end | 2.46-2.47 | 2.46-2.48 | 2.46 |

Ranges are over the two edit kinds. The size makes no difference: the time is the 2 s settle
(`RESCAN_SETTLE_S`, a just-written folder is held still before its re-read) plus the re-read. The
Library row needs about 0.3 s more: its queued row update.

## 4. The same cases on Pryme's machine

A copy of Pryme's library database, settings and thumbnails in a scratch HOME, plus a scratch
location `/mnt/DriveD/fabulor_probe_scratch/library` holding copies of his 32 smallest books
(3.2 GB; one, a test fake whose file isn't audio, was left out): 508 books watched, 31 edited
(`tools/watch_latency.sh`). Only books in the scratch location were written.

| Case | replaced | in place |
|---|---|---|
| Book Detail open, unlocked | 2.58 | 2.60 |
| Book Detail open, locked (notice shown) | 2.51 | 2.59 |
| Library open, row in view | 2.87 | 2.84 |
| Library open, row far off screen | 2.52 | 2.56 |
| Library closed | 2.51 | 2.45 |
| Stats open | 2.77 | 3.36 |
| 30 books at once, the last one | 5.51 | 5.56 |
| 10 s write, from its end | 2.50 | 2.65 |

All under 6 s. The 30-book case is the closest: those are real M4B/MP3 books, re-read in batches of
20 (`RereadQueue.BATCH`), so the last 12 waited for the first batch (about 1 s), then took about
2 s to read. Not changed this round.

## 5. Slide measurement, 4 s variant

`tools/change_check_frame_probe.sh` with `PROBE_STAYS=long`, live, blur frosty, Stats opened,
kept open 4 s, closed; 30 per cell, shuffled. The watch runs in every cell (no file events
except the one in section 1); "on" also runs the passes, now at factor 5 (pass share 0.10 of
ticks, against 0.00 off). Median worst gap and median gap p95, as differences from "off" (ms):

| phase | off worst | off-again | **on** | off p95 | off-again | **on** |
|---|---|---|---|---|---|---|
| sliding | 42.2 | -5.3 | -4.0 | 12.8 | -1.1 | -0.9 |
| blurring | 41.0 | -4.8 | -3.1 | 28.3 | -1.8 | -0.7 |
| still | 34.6 | +3.9 | +2.0 | 5.9 | -0.1 | +0.0 |

**Not worse:** "on" is within the off / off-again spread in every phase, as in round H's long
variant (sliding 41.7 / +3.0 / -1.1, blurring 39.6 / +0.9 / -1.5). 14,308 folder checks started
in the still phase, 2 while blurring, none while sliding.

## 6. Other waits and limits on this branch that grow with the library

Report only. Measured offscreen on tmpfs (synthetic one-file books) unless marked; DriveD values at
5000 are Pryme's 477 folders scaled up (marked "est."). Per-folder check: 0.073 ms on tmpfs,
0.21-0.61 ms median (0.32-0.75 mean) on DriveD, warm then cold.

| What | 20 books | 500 | 5000 |
|---|---|---|---|
| The launch pass (every book once, after launch) | 1.5 ms; DriveD 6-15 ms | 37 ms; DriveD 0.16-0.38 s | 0.37 s; DriveD 1.6-3.8 s (est.) |
| The gap before the next pass: max(10 s, 5 x checking) | 10 s | 10 s | 10 s; DriveD 10-19 s (est.) |
| A change only a pass can find (network drive, refused watch), a panel open: up to gap + pass, then 2 s settle and the re-read | about 12.5 s | about 12.5 s; DriveD up to 12.9 s | about 12.9 s; DriveD up to 25 s (est.) |
| Same, only the main window showing | only the loaded book is checked; any other unwatched book waits until a panel opens (the round F rule, unchanged) | | |
| Building a pass: 50-row pages in about 1 ms slices | 1 slice | 10 slices | 100 slices |
| A watch resync (query + adding every watch; after every small and full scan, on the watch thread) | 1.2 ms | 4.6 ms; DriveD 1.4 + 35 ms | 45 ms; DriveD 18 + 350 ms (est.) |
| The watch-set query alone (in that) | 1.1-1.2 ms | 2.0-2.7 ms | 15.6-19.8 ms |
| A closed Library's refresh after re-reads waits while the check is active, at most `_REREAD_REFRESH_HOLD_S` = 10 s: during the launch pass, up to its length | about 0 | up to 0.04 s; DriveD 0.38 s | up to 0.37 s; DriveD 3.8 s (est.) |
| Everything checked once after an overflow, refused watches, a location coming back, or a Rescan's check | as the launch pass | as the launch pass | as the launch pass |
| The slow-drive throttle: a folder over 20 ms on the playing book's drive is followed by a wait as long | adds up to that drive's slow folders' time again | | |
| The launch small scan (lists every location) | not measured | 58 ms at Pryme's 508 | not measured |
| The lock-evening at every start (one UPDATE) | | | 1.6-4.4 ms (4.4, 2.0, 1.6 in order) |
| The re-read queue, 20 books a batch | grows with the number changed at once, not with the library: 30 real books, 5.5 s (section 4) | | |

## 7. What stays open

- Windows has no backend: `make_backend()` returns None there and only the passes work.
- Network drives: inotify sees only changes made through this machine. A NAS edited from another
  computer relies on the passes (section 6).
- 30 real books at once took 5.5 s of the 6 s. A larger batch, or reading batches in parallel,
  would add margin; not changed.
- Full suite: 1596 passed, 2 skipped, 2 failed. Both failures asserted the old rule: one,
  that a book not loaded is left alone with only the main window showing (the passes-only
  scenario now stops the book watch as well, as the safety-net test it is); the other, one
  row update per save, got two because its own `check_book()` call found the save the watch
  had already found. That call was removed; why a duplicate find gave two row updates rather
  than one wasn't looked into. Both pass now, with `tests/test_realapp_open_recovery.py`
  rerun whole.
- Live check by Pryme: retag a book in Fabricator with Book Detail open on it, with the Library
  open, and with everything closed (TODO.md).

## 8. Round K: a second write during the settle (2026-12-26)

Pryme found a second save 0.5-2 s after the first never read, at 20 and 5,000 books with the
passes off, and the same for a tag save followed by a cover write. The second event arrived
while the folder was settling and was dropped (`_settle_then_reread` returns early for a
folder in `_settling`); the settle then ended unsettled, and only a pass would have checked the
book again.

Fixes:
- **Unsettled is checked again** (`ChangeCheck._after_settle`): the first time at once
  (`check_book`), after that every `SETTLE_RETRY_S` = 10 s while it keeps changing, and at
  10 s from the start if the folder holds a temporary file. A held settle, or any result other
  than "changed, touched recently", resets the count. A re-read the scanner skips
  (`reread_skipped`: unreadable, or a temp file by then) is also checked again after 10 s; it
  too was left to "the next pass".
- **`RereadQueue.add` for a book in flight** was a real loss, not only a theory: the scanner
  takes a book's fingerprint before reading its files (`scanner.py`, `_extract_metadata`), so a
  save landing after the read and before the write stores the old tags with the old
  fingerprint, and the settle's `reread_now` for that save was ignored. Now such a book is read
  again once its batch has answered it.
- **The watch starts first:** `BookWatcher.ready` comes once its first resync has ended; the
  launch pass and the passes start then (at once if there is no backend).
- `test_building_a_pass_of_5000_books_takes_short_steps` now counts pages read per step under
  a fake step clock instead of comparing wall times.

Real-app tests, passes off, only the main window showing (`tests/test_realapp_watch.py`,
second test; seconds from the last write until the database has it):

| case | 20 books | 5,000 books | old code, 20 books |
|---|---|---|---|
| second save 0.5 s later (in place / replaced) | 4.17 / 4.17 | 4.18 / 4.17 | lost / lost |
| second save 1 s later | 3.68 / 3.67 | 3.69 / 3.68 | lost / lost |
| second save 1.5 s later | 3.17 / 3.17 | 3.17 / 3.14 | lost / lost |
| second save 2 s later | 2.68 / 2.58 | 2.70 / 2.67 | lost / 2.52 |
| tags, then a cover 1 s / 1.5 s later | 3.61 / 3.17 | 3.69 / 3.15 | lost / lost |
| a save during its own re-read (in place / replaced) | 3.59 / 3.59 | 3.60 / 3.58 | lost / lost |
| a leftover temp file (older than 10 min) | 2.48 | 2.49 | 2.45 |

The time falls as the gap grows: one settle ends unsettled, the next holds. For the save
during a re-read, the driver holds that re-read 4 s between reading the files and writing
them, and saves 0.5 s into the hold. A temp file still being written (fresh): 3 settles in
25 s (about 0.4, 12.4 and 24.4 s), never read while it was there, read 14.1-14.2 s after it
was deleted (the next 10 s retry plus its settle); the old code settled once and never read
it. The "old code" column is the same driver with `src/` from the round J commit.

A first run of these cases slept on the main thread between the two saves, which held the
first save's event in the queue until the second: every gap measured 2.2 s. The driver now
keeps the event loop running between saves, as a save from another program does.
