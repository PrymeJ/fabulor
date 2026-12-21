# Spec — watch the scan locations instead of waiting for a Rescan (2026-12-22)

Branch `feature/book-identity` at `26804c6` plus the uncommitted missing-flag fix of 2026-12-22.
**Not yet built.** Decisions marked *Pryme* were made on 2026-12-22; everything else is proposed.
Builds on [Spec_261118_book_identity.md](Spec_261118_book_identity.md) (the matcher, relink and
loaded-book path swap) and sits beside TODO.md's change-aware scanning item (2026-10-20), which it
does not replace.

## 1. Why

The identity work made a moved folder keep its history, but only once a scan runs, and scans run
only on Rescan or a location add (gated since 2026-07-17, see NOTES.md "unconditional
scan-on-launch was the real root cause of the flow-animation stutter"). Live test, 2026-12-22:

- Martin Eden (multi-file) renamed while playing, then Rescan: relinked, paths swapped in place,
  playback continued, history and settings correct. The design works when a scan runs.
- Doctor Zhivago (multi-file MP3) renamed while playing, **no Rescan**: crossing into the next file
  failed ("Failed to load: File missing."), the book unloaded and was flagged missing.
- The God Engines (single MP3) renamed while playing, no Rescan: the next long seek reopened the
  old path and mpv returned an error.
- The last-played book moved while the app was closed: launch opens with no book, Rescan, relaunch
  restores it. Works, but Pryme: cumbersome.

In every failing case the app had no way to know. Pryme's reference point is his book-tracking app
Lector, which watches its folders and notices a change within seconds.

## 2. Scope

- **Watch the scan locations.** A book folder added, renamed, moved between locations or deleted
  changes its location's listing, so a watch on the location sees it. Decided (*Pryme*).
- **Also watch inside the book folders** (*Pryme*, 2026-12-22: yes, provided it costs no
  performance; the measurements in 7.4-7.5 decide), so a metadata change is caught without a scan. Precedent: Lector watches `/mnt/DriveD/Audiobooks` recursively
  (`src/main/index.ts`, `watchFolders`, 2026-12-04) and catches a `.nfo` or cover image change
  within seconds. Its filter takes folder adds/renames, `.nfo` and images, and deliberately **not**
  the audio files: a conversion writing an `.m4b` for hours would keep re-arming its single 3s
  debounce.
  - Fabulor's metadata lives inside the audio files (tags), plus cover images and `.cue` files. So
    the useful filter is the opposite of Lector's for audio: an audio-file event is the tag edit.
  - That works if the wait is per folder, not one shared debounce: an audio event marks that one
    book folder dirty, and it is re-read once its `content_sig` inputs (file list, sizes, mtimes)
    stop changing (4.1). A long conversion then delays only its own folder.
  - Cost: `QFileSystemWatcher` is not recursive, so one watch per book folder (Node does the same
    under the hood on Linux). This machine allows 137096 inotify watches per user
    (`/proc/sys/fs/inotify/max_user_watches`, 2026-12-22); the two locations hold 515 folders. 5000
    books is ~4% of the limit, shared with Lector's own watches on the same tree.
  - A re-read of a known book is what change-aware scanning (TODO.md 2026-10-20) needs anyway, and
    it inherits that item's open question: whether a re-read tag overrides a metadata lock (today
    the lock always wins).
- Either way, Rescan stays as the catch-all.

## 3. The small scan

One routine, used by the watcher, at launch, and (later) by a location add:

1. List each affected location root (one directory read each; Phase 1's existing folder test).
2. Compare with `books`: **new folders** (path not in `books`) and **gone folders** (a non-deleted
   row under the location whose folder wasn't listed).
3. Flag gone rows missing, clear the flag on found-again rows (both already in the scanner,
   the second added 2026-12-22), with the existing reachability guards (root exists, root
   listable, empty-location filesystem check).
4. Extract tags only for the new folders, run the matcher against gone rows, write with
   `apply_scan_writes` (one transaction), emit `books_relinked`.

When nothing is new or gone, step 4 does nothing: no write, no signal, no refresh. That is the
normal case at launch and is what makes a launch small scan different from the one removed on
2026-07-17, which ran the whole scan and always finished through `_on_scan_finished`.

**Refactor needed:** today Phase 1 and Phase 2 live in `ScannerWorker.run_scan`. The small scan is
`run_scan` restricted to the new folders, so the clean shape is to split `run_scan` into list /
diff / extract / write steps that both call, rather than a second copy.

## 4. The watcher

- `QFileSystemWatcher` on each scan location (Linux: inotify, one watch per location).
- `directoryChanged` restarts a single debounce timer shared by all locations. A move between
  locations fires on both roots; one debounce makes them one small scan, so the matcher sees the
  gone row and the new folder together. (They would also relink if split: a gone row flagged
  missing by the first pass is still a relink candidate for the second. The shared debounce is
  for tidiness, not correctness.)
- The small scan runs on the scanner thread, like today's scan.

### 4.1 A folder that is still being written

A folder copied in from elsewhere appears in the listing as soon as it is created, before its files
arrive. Reading it then gives a wrong (short) duration: it inserts with bad metadata, or fails to
relink, and a known row is never matched again. So a new folder waits until it has **settled**:
its file list and sizes (the `content_sig` inputs, spec 2026-11-18 section 8) are unchanged across
two checks a few seconds apart. Until then it is neither inserted nor matched.

### 4.2 Moves across filesystems

A same-filesystem move (both of Pryme's locations are on one NTFS partition) is a rename: the old
folder is gone the instant the new one appears. A move across filesystems is copy-then-delete: for
the length of the copy, the old folder still exists, so it isn't a gone row, and the new folder
would be inserted as a new book. The settle wait in 4.1 normally covers it (the delete follows the
copy within the same window), but not with certainty. **Open:** whether to also hold back a settled
new folder that matches a still-present row under 3.2's rule for one more debounce, to give the
delete time to land.

### 4.3 A location that goes away

An unmounted drive takes its location with it; `QFileSystemWatcher` stops watching a directory that
no longer exists, and does not resume when it returns. Re-add the watch on each small scan and each
Rescan (cheap and idempotent). **Open:** whether a remount should be noticed by itself (a watch on
the mount's parent, or a slow existence poll) or wait for the next launch/Rescan.

## 5. Timing against the flow animation and the theme

The 2026-07-17 stutter was not the scan's own work. It was the scan's *finish*:
`_on_scan_finished` → `load_cover_art` for the loaded book → `apply_cover_theme` → a ~700ms
synchronous restyle, landing inside the book-load flow animation. Rules for the small scan:

- **No cover reload for the loaded book** unless its relink changed its cover path. A relink only
  swaps path strings (spec 2026-11-18 section 4.1); the pixmap on screen is still correct.
- **Writes and the Library refresh wait for the UI to settle**: deferred until no panel slide and no
  flow animation is running. `PanelManager.call_when_panels_settled` covers the panel half; it
  does not check the flow animation, so that half needs its own wait (unchecked: whether an existing
  completion hook fits). The extraction itself is off the main thread and needs no deferral.
- **At launch, start after startup is done**, the same way the idle cover preloader is held back
  (`start_idle_preload`, deferred after `_finish_startup`).
- A path swap for the **playing** book is the exception: it must not wait for the UI, because the
  next file open (a boundary or a long seek) needs it. It is a few string assignments on the main
  thread, no restyle, so it is safe inside an animation.

How quickly the swap must land: before the playing book's next file open. With a debounce of ~2s,
plus 4.1's settle wait (which does not apply to a pure rename: the folder's contents don't change),
a rename near a file boundary can still lose the race. **Open:** whether the player should, on a
failed file open, ask for a small scan and retry once before declaring the book missing. That would
close the race completely, but it touches the player's load/seek error paths, which are in the
fragile zone (CLAUDE.md "Seek/position tracking — VT+Undo is the known-fragile zone").

## 6. Cover-theme stutter and storing extracted values

Pryme asked whether storing per-book extracted values (rather than extracting each time) would help,
noting the flow animation already stutters when the cover-art theme is on.

Measured from Pryme's own `[STUTTER-TRACE]` logs (2026-12-21, live, not offscreen):
`apply_cover_theme` ENTRY → `build_cover_theme` done: **10ms and 24ms** in two samples; the
following `_on_theme_changed` (the restyle): **721ms**. So:

- **Storing the cover's derived colors is cheap**: a small dict per book (well under 1 KB as JSON),
  so 5000 books is a few MB at most, written once when a book's cover is first themed. Key it by the
  active cover's path plus its file size and mtime, so a cover change invalidates it.
- **It would not fix the stutter.** It saves the 10–24ms, not the ~700ms. The stutter is the
  restyle (`mw.setStyleSheet`, which costs the same regardless of the sheet's content, CLAUDE.md's
  hover-preview rule). The existing TODO item "Theme-apply ordering/deferral for book-switch flow
  stutter (cover-theme on)" (2026-08-02) is the one that addresses it.
- Tag metadata for the small scan is already stored (`books` columns); only new folders are read.

## 7. Measure before building

1. **Does inotify fire on Pryme's mount? Yes, by precedent.** Both locations are NTFS through FUSE
   (`fuseblk`, `/dev/sda2`). Lector watches `/mnt/DriveD/Audiobooks` and `/mnt/DriveD/Books` with
   Node's `fs.watch` (inotify on Linux) and picks up changes in seconds in daily use (Pryme). Still
   worth one direct check that `QFileSystemWatcher` behaves the same, but it is no longer a blocker.
   Changes made from another machine (over a network share) would not fire; not a case here.
2. **Small-scan cost at launch at 5000 books** (CLAUDE.md scale rule): two root listings plus the
   DB path set. Expected milliseconds; confirm on a synthetic library, chronological samples.
3. **Debounce and settle constants**, from real renames and copies on Pryme's drive.
4. **Setting up the watches at 5000 folders.** One watch per book folder, added at launch and after
   each scan. Each is one system call, expected microseconds, but unmeasured on FUSE, where a path
   lookup may go through the FUSE daemon. Measure `addPaths` for 5000 folders on the real drive
   (chronological samples); if it is noticeable, add them off the startup path in batches, the way
   the cover preloader is paced.
5. **Event volume.** At rest there should be none: playback only reads, Qt does not ask for read
   events, and Fabulor writes its covers and thumbnails to its own data/cache dirs, never into book
   folders. Unverified: how many `directoryChanged` signals a long write (a conversion, a copy) sends
   for its folder. Each one should only restart that folder's settle timer (a dict lookup), but
   count them during a real copy before trusting that.

## 8. Order

1. A quick `QFileSystemWatcher` check on the real drive (7.1), with 7.4 and 7.5 measured at the same
   time.
2. Split `run_scan` into reusable steps; the small scan on top; tests against a temp library
   (rename, move between locations, copy-in still being written, a location that disappears).
3. Launch small scan, deferred past startup; check the flow animation with the cover theme on and
   off (live, Pryme).
4. The watcher with the shared debounce and settle wait.
5. Live: the four cases in section 1 again, without pressing Rescan.

Change-aware scanning (TODO.md 2026-10-20) remains the answer for changes inside a book folder and
for making Rescan itself fast.
