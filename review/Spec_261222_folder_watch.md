# Spec — notice moved book folders without a Rescan (2026-12-22, revised the same day)

Branch `feature/book-identity`. **Not yet built.** Decisions marked *Pryme* were made on 2026-12-22;
everything else is proposed. Builds on [Spec_261118_book_identity.md](Spec_261118_book_identity.md)
(the matcher, relink and loaded-book path swap) and sits beside TODO.md's change-aware scanning
item (2026-10-20), which it does not replace.

**Revised after a review** (a second Claude instance, against `d76fd0e`/`a82f6db`). The first
version had three wrong premises, all retracted here: that watching inside book folders would see
tag edits (section 2), that a location change costs one directory read (section 3), and that a pure
rename can skip the settle wait (section 4.1). The review also found that the first version could
unload the playing book a few seconds after a rename. The missing-flag fix it reviewed (`3f2fd29`)
is revised too: a flagged book found again is now re-read, not only unflagged (section 3, step 3).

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

Steps 1-4 of section 8 fix all four cases without a watcher (a failed file open retries after a
small scan; launch runs a small scan). The watcher (step 5) then makes it immediate.

## 2. Scope: the scan locations only (*Pryme*)

- Watch each scan location. A book folder added, renamed, moved between locations or deleted
  changes its location's listing.
- **Not inside book folders.** Dropped (*Pryme*, after the review): Qt's directory watch does not
  report a tag edit. Measured 2026-12-22 on a local disk with the pinned PySide6 (6.11.0), by the
  review and again here: a mutagen tag save gave 0 `directoryChanged` and 1 `fileChanged` on a
  watch of the file itself; a new file in the folder gave 1 `directoryChanged`. Lector's Node
  watcher asks for file-modified events, which Qt's directory watch doesn't, so Lector is not a
  precedent for tags. Per-file watches (130 for some books, renewed whenever a file is replaced) or
  direct inotify (Linux-only, untested) would work, but a missed tag edit only leaves stale text
  on screen, while a missed rename breaks playback.
- Tag and cover edits inside a book are caught by comparing fingerprints at the moments they
  matter (opening Book Detail, loading a book, Rescan). That belongs to the change-aware scanning
  item in TODO.md, not here.

## 3. The small scan

One routine, used by the failed-open retry, at launch, and by the watcher:

1. List each location root, and open (to look for audio) only folders not in `books` and folders
   of books flagged missing. Phase 1 today opens every book folder, so "one directory read per
   location" was wrong: at 5000 books that is ~5000 listings. Tradeoff: a known folder emptied of
   audio isn't noticed until a Rescan.
   Listing a location that raises any `OSError` (not only `PermissionError`) makes it
   unreachable for this scan, in both scans, so one failing drive can't fail the whole scan.
2. Compare with `books`: **new folders** (path not in `books`) and **gone rows** (a non-deleted row
   under the location whose folder wasn't listed).
3. Re-read books flagged missing whose folder is listed again **and holds audio** (see 3.1). A
   flagged book whose folder has no audio stays flagged and unchanged: re-reading it would clear
   the flag and set its duration to 0, which also stops it ever relinking. If that folder changed
   in the last 30 minutes it is reported as unsettled (and in `returning`), so the watcher tracks
   it until its audio arrives: a copy from another drive makes the folder first (2026-12-28).
4. Settle the new folders (4.1). **While any new folder is unsettled, flag nothing missing**, for
   up to about 30 seconds (final value from the section 7 measurements): flagging the old row of a
   renamed folder first would unload the playing book (the old `_on_scan_finished` check) before
   the relink could land. After the limit, gone rows are flagged even if a new folder is still
   settling; a flagged row can still relink later (gone rows include `is_missing` ones). Test: one
   folder still being written and another book deleted; the deleted one is flagged after the limit.
5. Extract tags for settled new folders, run the matcher against gone rows, write with
   `apply_scan_writes` (one transaction), emit `books_relinked`. **In two batches:** first the new
   folders whose fingerprint equals a gone row's (renames) together with the flagged books to
   re-read, written before any waiting, so a rename never waits on an unrelated copy; folders
   sharing that fingerprint stay in the same batch, so the uniqueness rule still sees all of them.
   Then the rest, once settled. Then flag the remaining gone rows, after re-checking them: a path
   that exists again is dropped, a location no longer reachable leaves its books alone, and a row
   already flagged missing isn't rewritten (it stays a relink candidate).
6. **Report** (`ScannerWorker.result`, relayed as `LibraryScanner.small_scan_result`, emitted
   before finished): lists of what was relinked `(book_id, old, new)`, inserted, re-read, flagged,
   held back (4.2) and left unsettled. Launch uses it to skip the refresh when nothing changed; the
   watcher uses `unsettled` to schedule a follow-up scan (section 8, step 5).

**When a small scan is finished** (for its callers): every new folder has settled and been
matched, or the same ~30 s limit has passed. The failed-open retry and the launch restore wait for
that, not for the first pass. The retry ends early once its own book is relinked. While it waits,
a banner shows (e.g. "Looking for the moved book…"); picking another book cancels the retry.

When nothing is new or gone, nothing is written, nothing is signalled and nothing refreshes. That is
the normal case at launch, and what makes it different from the launch scan removed on 2026-07-17,
which ran the whole scan and always finished through `_on_scan_finished`.

**Refactor:** Phase 1 and Phase 2 live in `ScannerWorker.run_scan`. Split them into list / diff /
extract / write steps that both the full and the small scan call, rather than a second copy.

**Refactor (built, `d2af1ed`):** `_discover` / `_location_reachable` / `_flag_missing` /
`_extract` / `_write_results`, shared by both scans.

**Overlap (built):** `LibraryScanner.start_small()` runs a small scan on the scanner thread. A small
scan requested while any scan runs happens afterwards, and several requests become one. A Rescan
pressed during a small scan is queued, not dropped, and stops the small scan, which ends its settle
wait so the Rescan starts promptly (anything the small scan hadn't written, the Rescan does). A full
scan requested while a full scan is active is a duplicate and dropped. **Two states:**
- *Busy* (`is_running()`, the queue): from launch until `_start_queued` has handled that scan's
  thread. Requests in that gap are queued: a start in the gap used to replace the thread, and
  `_start_queued` then waited on the new thread from the main thread, which that thread's quit
  needs, a deadlock (found 2026-12-22). `_start_queued` acts only on the thread that emitted
  `finished` (`sender()`).
- *Full scan active* (`is_full_scan_running()`, the library's "scanning" state and the scan
  buttons): from a full scan's launch until just before `LibraryScanner` relays its `finished`, on
  the main thread; a queued full scan also counts. Not *busy*: `_on_scan_finished` queues
  `apply_current_state` with `singleShot(0)`, which runs before `_start_queued`, so with *busy* the
  empty library kept "Scanning for audiobooks…" on screen (found 2026-12-22, 20 of 20). The same
  state tells a duplicate full-scan request (dropped) from a new one: a start from a `finished`
  handler arrives after the scan stopped being active, so it is queued and runs. (Such a start was
  dropped before the queue existed too.) Small scans report on their own signals
(`small_scan_result`, `small_scan_failed`, `small_scan_finished`), so the controller's full-scan
banner and refresh never see them. `is_full_scan_running()` (a full scan running or queued) is
the library's "scanning" state and drives the scan buttons; `is_running()` (any scan) still pauses
the cover preloader.

### 3.1 A flagged book found again is re-read (built 2026-12-22)

A normal scan used to skip every known path, so a book flagged missing stayed hidden until a forced
Rescan of its location. The first fix (`3f2fd29`) only cleared the flag; the review found that this
brought back a multi-file book that had lost one file with the lost file still in `book_files`,
which would fail at the same boundary again. Now the scanner re-reads such a book
(`db.get_missing_book_paths()`): the upsert clears the flag and the extraction rebuilds
`book_files`. Pinned by `test_normal_scan_rereads_a_flagged_book_that_lost_one_file`.

Correction to SESSION.md's first account: this did not affect Doctor Zhivago. Rescan always forces,
and a Rescan of Audiobooks never walks Raw; Zhivago came back when Raw was rescanned. A small scan
at launch would have, since it lists every location.

Stale rows, older than this work, not a playback bug: `book_files` is rewritten only when a folder
still has more than one audio file, so a two-file book reduced to one keeps a row for the lost
file. `_resolve_playlist` returns a lone audio file before reading `book_files` (checked by Pryme
with a two-file book reduced to one), so playback is unaffected. Low priority (TODO.md).

## 4. The watcher

- `QFileSystemWatcher` on each scan location. `directoryChanged` restarts one debounce timer shared
  by all locations, so a move between locations is one small scan.
- The small scan runs on the scanner thread.

### 4.1 Settling a new folder

A folder copied in appears as soon as it is created, before its files arrive; reading it then gives
a short duration, and a new row with bad metadata is never matched again.

- **Track every unknown folder, including empty ones.** Creating a folder fires one event on the
  location; files arriving later fire none there, and Phase 1 ignores a folder with no audio. While
  a tracked folder is still empty, watch it temporarily so its first files are seen. A folder
  without audio is waited for only if its own mtime is within `SETTLE_LIMIT_S`; an older one
  (a folder of scans, say) is ignored for this scan instead of using up the whole limit.
- A folder is settled when its fingerprint (file names, sizes, mtimes) is unchanged across two
  checks a few seconds apart.
- **A rename skips the settle wait**: if the new folder's fingerprint equals a gone row's stored
  `content_sig`, nothing is still being written, so it goes to the matcher at once. It skips only
  the wait: the normal matcher and its uniqueness rule still decide whether it relinks. A gone row with no
  `content_sig` (not yet re-read since it was introduced) gets the normal wait.
- `content_sig` is written at extraction (step 1, built). **An empty string counts as no
  fingerprint and never matches**, the same as NULL: it is what extraction writes when an audio
  file couldn't be read. **No backfill** (*Pryme*): Pryme's full Rescan of 2026-12-22 filled it in
  for existing books (465 visible books; one empty, an unreadable test file). Backfilling from file
  stats alone would stamp stale tags as current.

### 4.2 Moves across filesystems

A move across filesystems is copy-then-delete, so for the length of the copy the old folder still
exists and the new one looks like a different book. **Hold back** a settled new folder that matches
a still-present row under the identity spec's 3.2 rule, until the old folder goes or a Rescan runs.
Once inserted, the new row is never matched again and the history stays split; a batch move may
delete its sources only at the end, so one debounce is not enough. (Both of Pryme's locations are on
one NTFS partition, where a move is a rename.)

Built in the small scan (`_held_back`, logged `[SMALL-HOLD]`, listed as `held` in the result): the
next small scan after the old folder goes relinks it to the same id; a full Rescan holds nothing
back and inserts it as a new book.

- **Only a possible cross-drive move is held** (*Pryme*: a deliberate second copy must not wait for
  a Rescan). A new folder is held only if a matching row whose folder still exists is on a
  different filesystem (`st_dev`). On the same filesystem a move is a rename, never a copy, so a
  same-filesystem copy (Pryme's raw and processed copies on one drive) is inserted at once.
- **A gone match comes first.** A new folder that also matches a gone row is never held: the
  matcher decides, as in the full scan. Found 2026-12-22: the same book known in both locations,
  one copy renamed; the small scan held the renamed folder and flagged its old row missing, where
  a full scan relinks it.

### 4.3 A location that goes away

An unmounted drive takes its location with it, and Qt drops the watch. After a location is renamed
and recreated, Qt still lists the old path, `addPath` returns False and no events arrive: re-adding
must `removePath` first. While a location is absent, a slow existence check re-arms it on return;
nothing else polls.

## 5. Timing, the failed-open retry, and the launch restore

- **A relink never reloads the loaded book's cover.** Thumbnails are named by a hash of the folder
  path, so a relink that regenerates the thumbnail always changes the cover path; a conditional
  reload would always fire and bring back the ~700ms restyle during playback. The pixmap on screen
  is still correct.
- **Writes and the Library refresh wait for the UI**: no theme fade, no flow animation on either
  slider, no panel slide. `LibraryPanel._preload_paused` already checks exactly these, plus "a scan
  is running", which the scan's own finish must leave out. Do not use `when_animations_done`: it
  silently drops a second callback while one is pending, and the cover theme already uses it.
- **The path swap for the playing book does not wait**: a few string assignments, no restyle.
- **Launch:** start the small scan after startup is done, like the idle cover preloader.

**Retry coverage.** Every place that calls `_mark_book_missing` goes through one shared helper:
`_on_book_selected_from_library`, `_on_file_ready`, `_on_load_failed`, and the Restart branch of
`toggle_play_pause`. (The resume branch follows 5.1 instead.) The reload keeps the playing or
paused state; a Library selection loads the relinked path; Restart starts from 0.

**The small scan may not finish normally.** It can end as cancelled (a Rescan pressed during it
stops it, so the Rescan can start) or never run at all (`LibraryScanner.stop()`, the Cancel button,
drops queued requests). The retry and the launch restore must handle both: treat a cancelled or
dropped small scan as "not relinked", fall back to the missing-file path or the no-book state, and
never wait forever (a timeout on top of `small_scan_finished`, or listening to the Rescan's own
`books_relinked`, rather than waiting only for the small scan's result).

**Failed file open, retry once (app layer).** By the time `_on_load_failed` runs,
`_abandon_seek_missing_file` (or the end-file error path) has already cleared the seek state, so
the retry stays out of the player's seek code:

1. Hold the "missing" verdict, run a small scan, and if the book was relinked, reload it at its
   saved position. Once only.
2. mpv's own load errors (the God Engines case) arrive with a different reason string than
   `"File missing."`; handle them too.
3. **"Can this book be opened" is one shared check, not `os.path.exists`** (*Pryme*, 2026-12-22).
   On the FUSE NTFS drive a deleted folder can stay behind (5.1), so a folder that exists proves
   nothing. The check: the folder can be listed and holds audio, and for a multi-file book every
   stored `book_files` path exists. A location that can't be reached is its own result: its books
   are never flagged missing.
   - The check fails: the retry runs (small scan); not relinked, the book is flagged missing.
   - It passes because a relink landed first (`_on_load_failed` reads `current_file`, which the
     swap may already have moved): reload once, don't flag. If that reload fails too, show the
     error and stop.
   - Callers: `_on_load_failed`, and in place of `os.path.exists` in
     `_on_book_selected_from_library`, `_on_file_ready` and the Restart branch of
     `toggle_play_pause` (there, before the saved position is set to 0). Multi-file checks run off
     the main thread where they could be slow.

### 5.0 Step 3 design (plan approved by Pryme 2026-12-22, with the changes marked *Pryme*)

**The check** (`library/open_check.py`): `check_openable(db, path, files=True)` returns `ok`,
`missing` or `unreachable`. `unreachable`: the book's location root is gone, can't be listed, or is
empty on a different filesystem than recorded (the scanner's empty-location rule). `missing`: the
folder can't be listed, holds no audio (a `.fuse_hidden…` file has no audio extension), or, with
`files=True`, a stored `book_files` path is gone. Off the main thread for the load-failed, Restart
and resume callers. **On the main thread, without the per-file part, for a Library pick and in
`_on_file_ready`:** `_on_book_play_requested` queues `ungate_play` right behind the selection, so a
pick can't wait for a thread; a missing part of a multi-file book is caught when that file opens,
through the retry.

**The retry** (`library/open_retry.py`, `OpenRetry`): asks for a small scan and resolves to
`relinked(new path)` or `not relinked`. It counts only a small scan that started after its own
request (`LibraryScanner.small_scan_started`), so an older one still running can't answer for it.
A cancelled small scan with a full scan active or queued waits for that scan's `finished`; any
scan's `books_relinked` for the book ends the wait at once. Cancelled with no full scan, or never
run (Cancel drops the queue), or no answer within the timeout: not relinked. Each retry has a token;
a late answer for an older one is ignored.

**Intents.** A Library pick (*Pryme*): the previous book keeps playing, the panel closes, the
banner shows, and it switches when the book is found. A failure of the loaded book (load failed,
`_on_file_ready`, Restart): reload at the new path, once; Restart reloads from 0.

**Play state** (*Pryme*): `player.pause` can't be trusted at the failure: `_mp3_stop_and_load` sets
mpv's pause before its `loadfile`, so a failed long MP3 seek reads as paused. While
`mp3_seek_reload_pending` is still set (the player clears it only on a successful load), the play
state is `_mp3_seek_was_playing`; otherwise `not player.pause`. Pressing Play/Pause during the
wait flips that intent (and shows the banner again); the sleep timer firing during the wait
(`player.sleep_fired`) makes it paused.

**Position** (*Pryme*): the recorded position is `_last_saved_pos`, what the 200 ms tick last
saved. Both slider-release handlers write their seek target straight to config, and
`_restore_position` prefers config, so before any reload, and whenever the guard comes off without
a reload, the recorded position is written to config and the DB. **Corrected limit:** the tick can
also store a target while a seek is in flight, so a reload may land on either side of a failed
seek, but never at 0 because of the failure. Restart writes 0 only after the check passes.

**The guard** (*Pryme*): keyed to the book id, so it never affects another book. While it is on,
`_save_current_progress` and `_sync_persistence` write nothing for that book and
`_get_current_position` returns the recorded position. It always comes off: relinked and loaded,
not relinked, cancelled, timed out, another book picked, the book removed. **"Once" survives
`_on_file_ready`** (*Pryme*): a multi-file book's `book_ready` fires before mpv opens the file, so
the reload counts as successful only when mpv has loaded it (`book_ready` for a single-file book,
the first `file_switched` for a multi-file one), and the guard stays on until then. A failure
before that shows the error and stops; after a success, a later failure gets its own retry.

**Listening session** (*Pryme*): not closed when the open fails (sessions under 60 s are
discarded, and nothing would open a new one). Paused during the wait, resumed if the book reloads
playing, closed at the guarded position if it isn't relinked.

**Late results** (*Pryme*): every open check and retry carries a token; a result for anything the
user has moved on from is ignored. A queued `load_failed` from the previous book is ignored too:
it arrives while the player hasn't yet been given the current book (`_player_book` ≠
`current_file`).

**Review round 9 fixes** (*Pryme*, found by running the real `MainWindow` offscreen with real mpv;
pinned by `tests/test_realapp_open_recovery.py`, which runs each scenario in its own process with
`HOME` and every XDG folder in a temp directory):
- **Never 0 over a saved position.** The launch restore now seeds `_last_saved_pos` (config, then
  the DB). The guard takes the stored position when this load's position isn't known yet
  (`_load_pos_known`: set by `_restore_position` and by a tick that saves), and
  `_write_position` never writes 0 over a stored position except for a Restart whose check
  passed. (A failed launch load wrote 0 over a saved 150 with a `.fuse_hidden…` leftover, a
  missing first file, and an unreachable drive.)
- **Play state on success.** `load_book(start_paused=False)` doesn't clear mpv's pause, so the app
  sets `player.pause` itself when the reload has loaded. The session resumes only once the player
  reports it is playing (its pause reaches `player.pause` through mpv's observer, a moment later),
  polled for up to ~3 s.
- **One token per kind of check** (failed open, Restart, resume), and a running failed-open check
  counts as waiting: Play/Pause flips its "playing" (a resume used to cancel it, leaving the
  guard on with no retry).
- **The sleep timer** is recorded when it fires during a wait (`_on_sleep_timer_expired`), not read
  from `player.sleep_fired`, which stays True after the user resumes.
- **Stored `book_files` rows are checked only when the folder has more than one audio file**, as
  `_resolve_playlist` does: a book reduced to one file keeps stale rows and plays.
- **No timeout while a full scan runs**: it starts again once that scan has finished and the small
  scan can run.
- **A second missing pick while the loaded book waits** keeps the dead loaded book guarded; if the
  pick isn't found, the dead book is unloaded (unflagged, `last_book_id` kept).

**Live-check fixes** (*Pryme*, 2026-12-22; positions, retry, Restart and "let it play" passed):
- **A rename keeps the picture:** see the identity spec, section 4 (`thumbnails/` covers stay).
  The Library reloads a relinked book's picture when its active cover file did change.
- **Added covers never overwrite another book's:** they get a filename no file uses
  (`cover_manager.unused_cover_path`); the old `md5(path)_slot` name could be reused by a book
  that later sat at a renamed book's old path.
- **The user's failed seek is finished after the retry:** `Player._failed_seek_target` (the one
  player.py field allowed: set where the two error paths clear `_seek_target`, cleared by
  `load_book`) travels with the wait; the reload restores the guarded position, then, once the
  restore has settled and a book coming back playing reports playing, the original seek is
  issued. A failed file boundary has no target. Any seek control (`_trigger_undo`) or picking
  another book during the wait drops it.
- **The banner:** a reload of the same book with the same picture (compared by content, since a
  relink renames the thumbnail) skips the cover pass, so no cover-theme fade starts (the theme
  is built with random jitter). A relink no longer re-applies the main cover either. When a fade
  does run, the banner is hidden for the snapshot and raised above the overlay (confirmed on the
  real app first: the snapshot matched the screen with the banner, 10800/10800 pixels). Only the
  slider-animation fade path is changed; the Themes-tab fade path can't run during a reload.

**Boundary fixes** (*Pryme*, from 100+ runs of the renamed multi-file boundary under load):
- **No position is trusted while a multi-file book's current file hasn't loaded.** On a
  natural advance the player moves `_current_vt_index` and `_file_offset` before the next file
  loads; a late position sample of the previous file then makes `time_pos` read offset plus that
  file's end (~90 for two 45 s parts). A tick in that gap saved it and the guard held it, and the
  book reloaded at its end. The app records the index the player last reported as loaded
  (`file_switched`); until the current index matches, `_sync_persistence` and
  `_save_current_progress` write nothing, the session's position is the last saved one, and its
  furthest position isn't updated. Not clamped to the failed file's start, which at a failed
  launch is 0. App-side only, no `player.py` change.
- **A failure's play state is what the user last asked for** (`_wants_playing`: Play/Pause,
  slider-release play, a forced-play chapter pick, sleep and sprint starts, sleep expiry,
  Restart, a load), not `player.pause`, which can still hold the player's end-of-file pause.
- **An unused new thumbnail is kept:** `books.cover_path` points to it.

Pinned deterministically: the real-app boundary scenario feeds the late sample and runs a tick
inside the gap with the end-of-file pause on; 50 runs, 4 at a time: 50 passed.

**Screen state** (*Pryme*): a loaded book keeps its player controls when it was the only visible
book and gets flagged (`compute_library_state` no longer returns "empty" while a book is loaded).
Refreshes after a small scan wait until animations and panels have settled
(`LibraryPanel._preload_paused`); the path swap doesn't wait. A drive that isn't available unloads
the book without clearing `last_book_id`.

**Last-played book relinked at launch (*Pryme*):** if the launch small scan relinks
`last_book_id`, load that book paused at its saved position once the scan has finished and the UI
has settled, and only if no book has been loaded or selected since launch. This reverses the
identity spec's section 5, which said not to (updated there).

### 5.1 The playing book's folder is deleted (*Pryme*: let it play)

- A scan (small or explicit Rescan) flags the row missing as usual, so the book leaves the Library,
  but it never unloads the loaded book. The same rule applies to an explicit Rescan:
  `_on_scan_finished` no longer unloads a missing loaded book and skips its cover reload; an
  excluded one still unloads.
- Playback continues on mpv's open file until the next file open fails (a file boundary, a
  cross-file seek, a long MP3 seek, a restart). That failure runs the retry above; if the book was
  not relinked, it shows the missing-file banner and unloads the book.
- Resuming from pause is not a file open. Today `toggle_play_pause` checks the folder exists and
  unloads the book if it doesn't (`app.py`, the resume branch), which would also unload a book that
  was only renamed. Instead: resume at once and run the small scan alongside; if it relinks the
  book, swap the paths. Don't unload.
- Position and listening time keep saving until the unload.
- **A small scan won't notice this kind of delete** (accepted, *Pryme*): on the FUSE NTFS drive the
  folder stays behind (below), and the small scan never opens known folders. The book stays in the
  Library until a Rescan or until someone tries to open it. An explicit Rescan opens the folder,
  finds no audio, flags the book, and doesn't unload it.
- **Nothing may assume the folder empties or disappears** once the book is unloaded: the
  `.fuse_hidden…` files were seen to stay after Fabulor closed, after a Rescan and a relaunch, with
  no process of Pryme's holding them. Fabulor's part, checked in the real app (2026-12-28): while a
  book is loaded, mpv holds its playing audio file and the cover picture beside it open; both are
  closed as soon as the book is unloaded, and nothing in the folder stays open after that.

Tests: folder deleted while playing, then a small scan: still loaded (row flagged missing when the
folder is gone; unchanged when it was left behind). The same with an explicit Rescan: flagged,
still loaded. An excluded loaded book: unloaded on Rescan. Paused, folder deleted, Play: resumes.
Paused, folder renamed, Play: resumes with the new paths. Next file open after a delete: banner,
then unload. **Each delete test runs twice**: once with the folder gone, once with it left behind
holding only a `.fuse_hidden…` file.

**Live check, passed (Pryme, 2026-12-22, FUSE NTFS, single-file book):** after a permanent delete
the book kept playing; a short and a long seek worked, and so did pause, resume and another seek.
The drive didn't remove the open files: it renamed them to `.fuse_hidden…`, so the folder couldn't
be removed and stayed behind. **On this drive, "deleted while playing" means the folder exists but
has no audio.**

### 5.2 Step 4 plan: the small scan at launch (approved by Pryme 2026-12-23, with changes)

**Pryme's changes to the plan below, which they override where they differ:**
- **Rescan during the launch scan drops the pending restore** (decided, as planned).
- **Never close a panel the user has opened.** `_on_book_play_requested` hides all panels, so if
  any panel is open (or sliding) when the answer arrives, the restore waits until every panel is
  closed. A book pick still clears it. Tested with the Library and with Settings.
- **Restore on `books_relinked`, not on the final result**, which can come up to 30 s later if
  another folder is still settling. The marker is cleared when the launch scan ends without
  relinking the book, is cancelled, or fails. Tested with another folder still settling.
- **The marker is set only for a moved folder:** the row exists and isn't deleted or excluded,
  its location is reachable, and its folder is gone.
- **Load the book first, refresh the lists after:** the post-scan refresh waits until the
  restored book's flow animation has finished.
- **Protect the saved position:** config and the DB hold the same position before the app
  closes, after the launch, after the restore, and after quitting during the scan; tested with
  a multi-file book saved in a later file.
- **Measurements** in chronological samples: the main thread's share, and the worst frame gap
  with and without the scan, including a restore. If the startup animation gets noticeably
  worse, stop and say so before tuning anything.

**Added after the live checks (Pryme, 2026-12-23): no carousel flash.** When a restore is
armed, the launch scan starts at once and the window is held back until the scan has relinked
the book, has ended, or 1.5 s have passed (`_LAUNCH_REVEAL_WAIT_MS`), whichever comes first.
Relinked in time: the book is loaded the way a launch loads the last-played book
(`_load_launch_book`, no flow animation) and the window opens on the player, its cover theme
applied without a fade (`ThemeManager._on_theme_changed` treats a held-back window like the
startup apply). Otherwise the window opens on the no-book screen as before, the scan carries on,
and a late relink restores the book through `_try_launch_restore`. Nothing blocks: the wait is
the scan's signals and a timer. Launches with nothing armed show the window in `__init__` as
before (`main.py` no longer calls `show()` a second time).

**When it starts.** Armed once at the end of `_finish_startup` (where the idle cover preloader is
armed). It starts when all of these hold, checked every 100 ms:
- at least 1.5 s since startup finished;
- no flow animation on either slider, no theme fade in flight, no panel sliding: the checks
  `LibraryPanel._preload_paused` already makes, minus its "a scan is running" part (split out
  as a helper both use);
- a scan location exists and no full scan is running or queued (a first launch with an empty
  library runs its full scan instead).

Then `scanner.start_small()`. The scan runs on the scanner thread with its own database
connection (safe now that the venv is on SQLite 3.55.0). The cover preloader already pauses
while any scan runs, and only starts after 5 s idle anyway.

**Nothing changed: nothing happens.** No database writes, no refresh, no banner. Small scans
never show a banner (their own signals). The result handler already returns early when nothing
was relinked, inserted, re-read or flagged. One write needs removing: `_location_reachable` calls
`set_location_identity` on every walk that finds folders, i.e. every launch. Write it only when
the recorded value differs. That also applies to the full scan, harmlessly.

**Restoring the last-played book** (Pryme, section 5). At launch, when `restorable_last_book`
returns "" for a `last_book_id` whose row exists, a `_launch_restore` marker holds that id.
- Any book load or pick before the scan answers clears it: the user has moved on.
- If the launch scan's result relinks that id, once the UI has settled it is loaded the way a
  Book Detail play does (`_on_book_play_requested`): paused, at its saved position (config is
  keyed by id, so the position survives the move), with the normal flow animation.
- What the user sees in between: the no-book screen (carousel, "Go to library") for the scan
  (0.3-0.6 s on Pryme's drive, below) plus the settle wait, then the book flows in. No banner.
- Not restored by a later scan.

**While it runs.**
- **Rescan:** queued, and it stops the small scan (built). The pending restore is dropped:
  pressing Rescan counts as acting. Alternative, if Pryme prefers: restore when the Rescan
  relinks it and nothing was picked.
- **Picking a book:** clears the restore marker; the scan finishes normally and only refreshes
  lists if something changed, after the UI settles.
- **Quitting:** `closeEvent` already stops the scanner. The settle wait checks for a stop every
  50 ms, and a stopped small scan writes nothing for its unfinished batch.

**A location that isn't mounted yet.** It's left alone. Pryme's locations live inside the
mount, so an unmounted drive means the location root doesn't exist and is skipped (an empty
root on another filesystem is skipped too, logged `[LOCATION-UNREACHABLE]`). Nothing is
flagged, and `last_book_id` stays. A drive that mounts after the launch scan isn't looked at
until a Rescan or the step 5 watcher (4.3, existence check while absent).

**Measured 2026-12-23**, chronological, the whole `run_small_scan` on the scanner thread:
- **Synthetic, 5000 book folders in one location, nothing changed** (local disk): 87, 88, 86,
  63, 59, 81 ms.
- **Pryme's real drive** (2 locations on FUSE NTFS, 713 rows), against a scratch copy of his
  database with the thumbnail cache redirected: 637 ms (this run relinked one real pending
  rename, `Derbbie Macomber` -> `Debbie Macomber`, so it also read tags and wrote), then 383,
  425, 318, 313, 308 ms with nothing changed.
- **Built, measured 2026-12-23** (real-app driver, offscreen, `ao=null`, one 3-part book;
  a 10 ms main-thread timer from launch to 6 s; worst gap in ms, chronological, runs interleaved
  restore / pick / scan / no scan):
  - no scan: 55.5, 47.7, 51.9, 50.1, 50.7, 31.6 (one gap, the startup book load);
  - with the scan, nothing changed: 53.7, 60.8, 50.7, 44.6, 54.3, 49.3 (the same single gap; the
    scan adds none);
  - restore: 55.0, 111.8, 80.9, 65.7, 52.1, 64.3. Two gaps at the load, plus one of 35-50 ms
    about 0.7 s later, which is the held list refresh (`_refresh_when_settled`'s refresh, 25-40
    ms);
  - the same book picked by hand at the same moment, nothing loaded at launch: 60.4, 78.6, 63.0,
    56.8, 62.3, 74.6 (two gaps at the load).
  A first batch of five restores read 137.7, 112.1, 222.0, 118.3, 101.2; the interleaved batch
  above didn't repeat that, so this is noise to watch rather than a finding.
- Main-thread time: `start_small` 0.3-1.4 ms; the readiness polls about 1 ms each (14-18 ms in
  all over about 1.5 s); `_on_books_relinked` 0.8-2.5 ms; `_try_launch_restore` 3-7 ms (the
  load it starts is a normal book load); the result handler and the finish handler 0.1-0.3 ms.
  The scan itself took 10-20 ms of scanner-thread time on this test library.
- Startup isn't noticeably worse, so nothing was tuned. As built, `_arm_launch_scan` runs at the
  end of `MainWindow.__init__` rather than in `_finish_startup`; the 1.5 s count starts there.

**Real-app tests** (the subprocess driver):
- the last-played book moved while the app was closed: launches to the no-book screen, then is
  restored at its new path, paused, at its saved position, not flagged;
- nothing changed: the scan ran (an empty result), no database write (write methods counted on
  the scanner thread), no list refresh, the banner never shown;
- one location missing: its books not flagged, a last-played book in the other location
  restores as usual;
- also: a book picked during the scan isn't replaced by the restore; Rescan during it drops the
  restore; quitting during it exits cleanly; the startup flow animation isn't interrupted.

### 5.3 Step 5 plan: the watcher (approved by Pryme 2026-12-23, with corrections)

**Pryme's corrections, which override the plan below where they differ:**
1. **A re-read must not move the listener or the saved position.** Pryme forced a scan on a
   loaded book that had gained a file: the DB went to 120 s and 2 files while the player stayed
   at 60 s, and when the late file sorted before the playing one, the saved position pointed
   into the wrong file at the next launch. Requirements: the listener stays in the same file at
   the same offset; a saved position is converted by file and offset, not kept as a total; the
   book isn't marked finished at its old, short end. The same applies to a book with saved
   progress that isn't loaded, and the Rescan has the same problem today: one fix for both.
   Design below ("Re-reading a book with a position"), to be approved before coding.
2. **Watch the roots before the launch scan lists them**, not after it finishes (that scan can
   wait up to 30 s; anything arriving between its listing and `addPath` would be missed). Events
   are held until the launch scan ends. With the watcher on, the launch scan doesn't wait to
   settle: it hands its unsettled folders to the watcher (`wait=False`, built in the scanner).
   Its own book relinks in the first pass, before any waiting, so the launch restore is unchanged.
3. **Re-check every recently added book**, not only those the watcher inserted: a Rescan, the
   scan after adding a location, or the launch scan can also insert a half-copied folder. The
   10 minutes restart whenever the folder changes. If Fabulor quits inside the window, the next
   launch compares fingerprints once for books added in the last day (`date_added`).
4. **The scanner's queue must carry each request.** It was a flag, and `_start_queued` launched
   with no locations, so `locations`, `ready` and `wait` would be lost. Requests are merged and
   kept; a failed-open retry queued with a watcher scan still gets its own settling (built).
5. **Smaller points.** The pending hour counts from the folder's last change, not from when
   tracking began. The row-by-row Library update replaces only `library_panel.refresh()`; the
   other calls in `_refresh_when_settled` stay, including `apply_current_state()`, so the first
   book added to an empty library updates the main screen.

**Pryme's second review (2026-12-23), on 069794f and the correction 1 design:**
- **Scanner fix 1, flagging.** An explicit `flag_gone=True` was ignored while folders were
  unsettled, so the watcher's 30 s request would never flag. `flag_gone` is now three-way:
  `True` flags, `False` reports instead, `None` (the default) flags unless a no-wait scan still
  has folders settling. Merging: the stronger request wins, True over None over False
  (holding is a deferral a later scan makes up; a lost request to flag leaves the gone rows
  waiting for another event). **Built.**
- **Scanner fix 2, one bad file.** A finished 3-file book with one unreadable MP3 had an
  empty `content_sig`, stayed pending and would be dropped after the hour. Now it stays
  pending only while it may still be copying: once it has some readable length and its
  folder hasn't changed for 10 minutes (`UNREADABLE_QUIET_S`, the newest mtime **or ctime**
  of the folder and its entries: a copy keeps the source's mtime, but ctime is when the file
  was written here, checked on the NTFS drive), it goes in as a Rescan would. A folder with
  no readable audio stays out. **Built.**
- **Correction 1 changes** (3-7), all **built**, in the design section below: a single file
  becoming several finds the old file by name (the loaded book: the player knows it) or, for
  an unloaded book, by the one new file of the old length, else keeps the position and logs;
  the end-of-book check compares file lists, never lengths, and reloads at most once per
  change; config is written after the commit, the DB and config each converted from its own
  value; quitting between the commit and `files_changed` is covered; no player.py change.
- **Plan item 8, an unmount that sends no event:** a slow check of every root (below, "A
  location that goes away and returns").
- **Probe:** Ctrl+C now stops `watch_probe.py` (it was raised inside the poll slot, printed by
  Qt, and the loop went on).

**Pryme's answers:** 10 minutes for both the abandoned-temporary-file limit and the re-check
window; new books just appear (no highlight); the Rescan stays as it is for unreadable audio;
yes to the scripted probe (done, below).

**Main purpose (Pryme):** a book copied into a location appears in the Library without a Rescan.
Pryme copies with Dolphin; other people may use anything (a file manager, `cp`, rsync, a browser
download, a torrent client). Renames, moves and deletes ride on the same machinery, through
the small scan.

**Split of work.** A `FolderWatcher` object on the main thread owns the watches, the timers and
the per-folder state. Everything that touches the disk outside the watch calls (folder snapshots,
existence checks) runs as a `QThreadPool` task and reports back to the main thread; nothing
there opens the database. Database work stays in the scanner (small scans on the scanner thread,
as built). So a long copy never occupies the scanner: the watcher waits, the scanner only runs
once a folder is ready.

#### What is watched, and when watches change

Every `addPath` is preceded by `removePath` for the same path: a renamed and recreated folder
leaves Qt holding a dead watch whose `addPath` returns False (4.3).

- **Location roots.** Added for every reachable location **before the launch scan lists them**
  (correction 2); their events are held until the launch scan ends, then handled as one
  debounced scan. Also added for a location added in Settings, right after
  `add_scan_location`, and for an absent location when it returns. Removed when the location is
  removed in Settings; when a root stops listing, which starts the existence check below; and at
  quit.
- **Each location's parent folder**, for the roots' existence only. The probe showed that
  renaming a watched root gives **no event at all**, and neither does recreating it (below). A
  watch on the parent sees the root go and come back; its events only trigger a check of the
  roots under it, never a scan. One watch per distinct parent (Pryme's two locations share
  `/mnt/DriveD`). What an unmount sends is not known yet (not tested, to keep the drive mounted).
- **The folder of every missing book that still exists** (`sync_missing`, 2026-12-28), however it
  was flagged and across restarts, with no time limit. On the FUSE drive `.fuse_hidden` files keep
  a deleted book's folder in place, so files copied back into it never change the root's listing.
  The list is read again at the start, after every scan, after a failed open flags a book and when
  a location is added. An event there brings a small scan of its location.
- **Unknown folders still empty or being written** (not in `books`, found under a root).
  Added when a scan reports such a folder as not ready. Removed when it is inserted or relinked,
  when it vanishes, when it is judged not to be a book (unchanged, no audio, not empty; a book
  flagged missing is known to be one and gets the empty folder's 30 minutes instead), when an
  empty one has stayed empty for 30 minutes (Dolphin's "New Folder" may wait a while for a
  drag), when its location is removed, and for a book kept pending (below) an hour after the
  folder's last change. A folder's watch only gives early notice of a new file inside it; the
  snapshots decide. **A watch follows the folder, not its name** (probe): after a tracked folder
  was renamed, then deleted from another location, the delete arrived as events on its old path,
  and Qt kept listing the dead watch. So the watch of a folder that stops listing under its
  path is removed at once, and an event is always checked against a listing, never trusted
  for its path.
- **Never the known book folders**, including books the watcher added a moment ago (the
  re-check below polls those instead).

Count: one watch per location plus one per folder in flight. 50 folders copied at once is 52
watches, far below the inotify limit (`max_user_watches`, 8192 or more).

#### Events to scans

- `directoryChanged` on a root restarts one 1 s debounce shared by all roots (a move between
  locations becomes one scan), then requests a small scan of the roots that fired.
- `directoryChanged` on a tracked folder only moves its next snapshot up (see the timing below).
- **The watcher's small scans don't wait.** `start_small(locations, ready=..., wait=False)`:
  the scan lists the roots, relinks fingerprint matches at once (the rename case: the playing
  book's paths swap within about 2 s of the rename), re-reads flagged books found again, inserts
  only the folders the watcher has passed as ready (re-checking each one's snapshot against the
  watcher's, inserting only on a match), and reports every other unknown folder back as
  `unsettled` without waiting. The watcher tracks those. The scan's own settle wait stays for
  the failed-open retry, and for the launch scan when the watcher is off; with the watcher on,
  the launch scan hands its unsettled folders over (correction 2).
- **Flagging gone rows** keeps the 30 s rule (section 3, step 4): a watcher scan flags gone rows
  only when the watcher tracks no unknown folder, or a row has been gone for 30 s. Otherwise it
  reports them, and the watcher requests a flagging scan (`flag_gone=True`) at the 30 s mark if
  still needed; that request flags even with folders still being copied. The default
  (`flag_gone=None`) holds while a no-wait scan has unsettled folders; `False` always holds.
  Merged requests keep the strongest (True, then None, then False).
- Scans coalesce in the scanner's queue (built); a Rescan still stops a small scan.

#### When a new folder is finished (Pryme's rule)

**Two snapshots about 5 s apart are the same.** The snapshot is every entry in the folder:
`(name, is_dir, size, mtime_ns)` for all files, any extension, plus subfolder names. That's not
`content_sig`, which keeps only audio and images: with it, a multi-file book copying its next
file under a temporary name would look finished. `content_sig` stays what it is, for matching.

- **Temporary files mean unfinished**: names ending in `.part`, `.crdownload`, `.tmp`, `.partial`,
  `.download`, `.filepart`, `.!qB`, `.opdownload`, and rsync's hidden `.<name>.<6 chars>`.
  `.fuse_hidden…` files are **not** temporary: they are deleted files the FUSE drive couldn't
  remove (5.1), so they are ignored altogether.
- **Abandoned temporary files:** one whose mtime is more than **10 minutes** old no longer blocks
  the folder, which is then judged by its other files. 10 minutes is well past any pause a
  running copy makes between writes (a spun-down USB drive wakes in seconds), and short enough
  that a copy cancelled halfway (Dolphin leaves its `.part` behind) doesn't hide the files that
  did arrive for long. A copy resumed later is caught by the re-check, or by a Rescan.
- **A fingerprint match still skips the wait** (4.1, unchanged).
- **The existing small scan gets the same rule:** full snapshot, temporary files, the 10-minute
  limit, and `SETTLE_INTERVAL_S` 2 s → 5 s. That matters to the failed-open retry and the launch
  scan only when a copy is running at the time; their own book relinks in the first pass, before
  any waiting.

#### Still wrong after that

- **Audio that can't be read, or has no length:** not inserted while it may still be copying.
  The folder stays tracked (with its watch) as *pending*, and is tried again when it changes,
  for up to an hour. **Some of its audio readable** (a finished book with one bad file): once
  its folder has been unchanged for 10 minutes (newest mtime or ctime of the folder and its
  entries), it goes in as a Rescan would put it, so the watcher tries it once more at that
  mark. **No readable audio:** stays out. The full Rescan is unchanged and still inserts such a
  folder as today (question 3).
- **The re-check (correction 3):** every book inserted by any scan (the watcher's, the launch
  scan, a Rescan, the scan after adding a location), and a re-read book whose folder the
  watcher saw arrive, is re-checked for **10 minutes** (since 2026-12-24 a re-read for any
  other reason, such as a tag edit, never starts it), restarted
  whenever its folder changes: its folder is snapshotted every 30 s (polled, not watched: it's a
  known folder now). If it changed and then holds still (the same two-snapshot rule), the book
  is re-read: tags, duration and `book_files` rebuilt, same id, its saved position converted
  (correction 1). Why: a copy can pause longer than the snapshot gap while it waits on something
  other than the disk. Dolphin's "file already exists" question waits for an answer, and a
  second batch of files may follow from another source. The book then went in with only its
  first files. The full scan and the small scan report what they inserted (the full scan gains
  that list); the watcher starts the window for each. **Across a quit:** at launch, books with a
  `date_added` in the last day get one fingerprint comparison (`content_sig` against the folder),
  and a changed one is re-read. After the window, a change inside a known folder waits for a
  Rescan, as today.

#### Timing: how soon a book appears

Each folder being copied is snapshotted every 5 s for its first minute, then every 10 s while it
keeps changing (a long copy of a big book shouldn't stat hundreds of files every 5 s for twenty
minutes). A directory event inside it, or the first unchanged snapshot, brings the confirming
snapshot to 5 s later, whatever the back-off. From the last byte written:
- the next snapshot sees the change: up to 5 s (10 s after the first minute);
- the confirming snapshot: 5 s later;
- the scan: listing and tags, 0.3-0.6 s on Pryme's drive (5.2 measurements);
- the Library update: as soon as no animation runs.

**About 6-11 s typically, up to about 16 s after a copy longer than a minute.** One snapshot task
covers every tracked folder in turn, so 50 folders don't put 50 tasks in the pool. Snapshots
stat files only; they don't read or decode them.

#### Re-reading a book with a position (correction 1, built 2026-12-23)

**What went wrong.** A position is one number: seconds into the whole book (config, keyed by
id, and `books.progress`). For a multi-file book that number means "file *k*, offset *t*" only
through `book_files`' cumulative starts. A re-read that rebuilt `book_files` (a file added,
removed, or a different length) kept the number and changed what it meant. The loaded book was
worse: the player keeps the timeline it loaded, so every save wrote old-layout seconds into the
new layout, and the player reached the end of its old last file and wrote "finished".

**Layouts and one conversion** (`library/relink.py`, pure). A layout is a book's files in play
order, `[(name, seconds)]`: from its `book_files` rows, or one entry for a single-file book,
whose name is unknown (`None`) when it comes from the books row alone.
`convert_position(old, new, pos)` finds the file and offset `pos` falls in under `old` (the last
file if past the end), then that file **by name** under `new`, and returns its new start plus
the offset, clamped to the file's new length.
- **The old file's name isn't in the new layout** (fixed 2026-12-23, `c421cec`, Pryme's rule:
  the first version reset positions to 0 when files were renamed in place, when MP3s became one
  M4B, and for a converted book whose stale rows were still in the DB): exactly one new file of
  the old file's length (2 s) takes the same offset; else, if the layouts share no names or the
  totals match within 2 s, the position is kept, clamped to the new total; else the file really
  was removed, and the position goes to the start of the first new file that sorts after it in
  the scanner's own file order (`file_order_key`), else the start of the last file.
- **Never in a file's last 2 s** (`7697888`, Pryme's item 3): a converted position within 2 s of
  a file's end goes to the next file's start plus 0.05 s, and one exactly on a boundary 0.05 s
  into the later file. The player abandons a seek into a file's last 2 s and plays that file
  from its start (below, "An open near a file's end").
- **The old file's name is unknown** (Pryme's point 3: `02.mp3` alone, then `01.mp3` arrives):
  the loaded book uses the player's own file name, which it knows; an unloaded book takes the
  one new file whose length matches the old duration within 2 s. None or several: the position
  is kept (clamped to the new end) and logged (`[FILES-CHANGED]`).
- A position of 0 stays 0: an unstarted book must not look started.

**The scan, shared by every scan** (the full scan, the Rescan, the small scan's re-reads and
relinks).
- Extraction no longer writes `book_files`. It hands them to `apply_scan_writes`, which writes
  them in the scan's transaction. A book down to one file gets `[]`, so its old rows go: they
  used to stay, and the player kept playing the old list.
- `_write_results` reads each re-read's (and relink's) old rows and duration before the write,
  in one connection (`get_layout_sources`: a forced Rescan asks for every book). If the names,
  the count or a length (beyond 0.5 s) changed, `books.progress` is converted **inside the
  transaction**, read and written there.
- **After the commit** (Pryme's point 5), config is converted from its **own** value (it can
  differ from the DB's: the player writes config every 0.1%). `QSettings` is used from the
  scanner thread; instances in one process share their data (checked: the main thread's
  object read a value another thread's object had just written).
- Then `files_changed` [(book_id, old, new)] is emitted, relayed by `LibraryScanner`.
- A scan stopped before writing leaves the old rows with the old position, since both are now
  written together.

**The loaded book (`MainWindow._on_files_changed` → `_adopt_new_files`).** No player.py change;
the failed-open machinery does each part:
1. The open guard is set for the book, holding the **converted live** position: the player's
   (in the files it loaded, read off its timeline or its one file), converted to the new files.
   `_sync_persistence` and `_save_current_progress` write nothing while it holds.
2. The listening session is paused; it resumes when the reload has loaded, as after a retry.
3. `_reload_current` writes the converted position to config and the DB (the last write, so a
   save a tick made between the commit and this handler is overwritten) and reloads through
   `_on_book_selected_from_library(reload=True)`: playing or paused as it was. The listener
   lands in the same file at the same offset, after a short gap. Like the retry's reload, it
   closes any open panel.
4. If a retry or reload is already on its way, only the guarded position is converted; after
   any reload has loaded, `_check_loaded_files` compares again.

**The end of the book (Pryme's point 4).** Before writing "finished", `_eof_files_reload`
compares the **file list** the player loaded with the stored one: names only, never lengths
(for one file the scanner and mpv measure differently, and that must never stop a book from
finishing or make it reload). If they differ, it reloads in the new files instead (the old last
file's end is where the next one starts), at most once per file list (`_files_reloaded_for`). A
reload on its way also holds the finish.

**Quitting between the commit and `files_changed`** (Pryme's point 6). `_save_current_progress`
(and the guard's position at quit) converts the player's position into the stored files whenever
their file lists differ, so a commit whose signal was never delivered still gets a position in
the new files. **Order at quit** (`c315cb7`, Pryme's item 4: the first version waited for the
scanner before saving, and a hung drive would have meant no save at all): everything is saved
first (position, session, open guard), then the scanner is stopped and waited for, then, if a
scan changed the loaded book's stored file list in between, its position is saved again,
converted from the player's files (`_close_resave_state` reads what that needs before the player
is terminated; `_resave_after_scan`). The second save covers a first save that landed after a
commit in the old files' terms.

**A narrow case, noted:** the save-at-quit and end-of-book paths build the stored layout from
the DB, which doesn't keep a single-file book's file name. So for a multi-file book reduced to
one file, a quit inside the milliseconds between the commit and `files_changed` assumes the
remaining file is the one that was playing. The scan's own conversion and the `files_changed`
reload know the name and are right.

**Remaining gap, accepted by Pryme:** a book that reaches its old end before any scan has seen
the new file (the copy still running, unnoticed) is still marked finished; the revert banner
undoes it. No in-place timeline swap in the player (point 7). Session history keeps its old
positions.

**Tests:** `tests/test_convert_position.py` (the conversion: added before, after and in the
middle, removed, longer, shorter, past the end, unstarted, by length, no unique match, single to
single); `tests/test_files_changed.py` (a Rescan of an unloaded book, single and multi-file, DB
and config each from its own value; a book down to one file; unchanged files; the loaded book
playing and paused, nothing written until the reload loads; quitting before `files_changed`; no
finish at the old end, one reload per change; lengths alone never hold a finish); the real-app
test `test_a_file_added_before_the_playing_one_keeps_the_listener_in_place` (Pryme's case:
`02.mp3` playing at 30.9 s, `01.mp3` of 19.9 s added, Rescan: back in `02.mp3` at offset 31.0,
playing; saved at quit 51.9 in config and the DB). Each conversion was disabled in turn to check
the tests fail.

#### An open near a file's end (found 2026-12-23, player fix awaiting Pryme's OK)

Pryme's report (mpv 0.37), confirmed here on mpv 0.42.0 with the real-app scenario
`near_file_end_<pos>`: files of 60, 60 and 30 s, saved at 119 (or 118.5), open at 59.84, the
start of `02.mp3`; saved at 117.5, they open at 117.5. The cut-off is the 2.0 s near-EOF guard,
not `_on_pause_test`'s 1.5 s: `seek_async(119)` starts the cross-file play of `02.mp3` with a
pending local seek of 59.2, and `_on_file_loaded` abandons a pending seek with less than 2 s left
in its file, leaving the player at the file's start. It broke the end-of-book reload too (the old
end, 120.0, reloaded and played on from 60); the conversion rule above now keeps converted
positions out of that zone, and `test_the_end_of_the_old_files_reloads_into_the_new_file` checks
the reload lands in `03.mp3`, playing, not finished.

**Proposed player.py change (not made):** where `seek_async` would abandon a VT seek for landing
within 2 s of its file's end (the cross-file pending seek, and the same-file guard), go to the
next file's start plus 0.05 s instead when there is a next file, as natural playback would
reach in under 2 s. The last file keeps today's refusal. The alternative, clamping to 2 s before
the file's end, replays up to 2 s. `test_opening_within_2_s_of_a_files_end_does_not_restart_that_file`
is a strict xfail until then.

#### The open Library

**Superseded by the full plan, `review/Plan_261223_library_row_updates.md` (2026-12-23),
built the same day (`ee51f8c`, `490df44`; see the plan's "As built").** The sketch below is kept
for history.

Not `LibraryPanel.refresh()`: that goes through `BookModel.set_books`, a model reset, which
clears the selection and the current row. I haven't checked whether it keeps the scroll position
(its comment claims a `layoutChanged`, the code resets). The watcher's changes go in row by row:

- **Inserted** books: `beginInsertRows` at the book's place in the current sort, only if it
  matches the current search. **Removed** (flagged missing) books: `beginRemoveRows`.
  **Relinked** books are already updated in place (`on_book_relinked`, built).
- **Kept:** search text, sort, the current (keyboard) row and the selection, which follow their
  books through inserts and removes. Scroll: the first visible book and its offset are recorded
  before the change and put back after, so a book sorting in above the view doesn't push the
  list down. A removed current book hands the current row to the next one.
- **Only `refresh()` is replaced** (correction 5): `_refresh_when_settled`'s other calls stay,
  `apply_current_state()` included, so the first book added to an empty library moves the main
  screen out of the empty state.
- **Nothing during an animation:** changes wait while `_ui_busy()` holds (theme fade, flow
  animation, panel slide) or the Library's own scroll/slide runs, then go in together.
- **What Pryme sees:** a new book appears in its sorted place without animation, its cover
  loading like any row's. A book whose folder was deleted disappears from the list (it's flagged
  missing). The sort box gains "Progress"/"Finished" only through the usual rebuild. With the
  Library closed nothing is done: it refreshes on open, as it does today.
- Tags and Stats don't change: a new book has no history.

#### The playing book

- **Renamed or moved on the same filesystem:** a root event → 1 s debounce → a small scan
  whose first pass relinks it → paths swapped in place, playback untouched (built).
  About 1.5-2.5 s in all. The failed-open retry still covers a file open in that gap: its own
  small scan coalesces with the watcher's in the scanner's queue, and its check passes once the
  relink lands (5.0, built).
- **Deleted:** gone from the listing → flagged after the 30 s rule → it keeps playing (5.1);
  its next failed file open runs the retry, which finds no relink, shows the banner and unloads.
  On the FUSE drive, a folder left behind holding only `.fuse_hidden…` files still lists, so it
  isn't flagged until that open fails (as built).

#### Bursts

- **50 folders added at once:** one debounce, one scan; 50 tracked folders, one snapshot task per
  tick for all of them; folders ready in the same tick go in one scan, one transaction and one
  Library update. Folders finishing at different times go in a few scans; the Library update
  waits for any running animation in between.
- **A whole location moved or renamed:** its root's watch reports it and the root no longer
  lists, so the location is absent: its books are left alone (never flagged) and the existence
  check starts. Pointing Fabulor at the new place stays a Settings action.
- **All books moved from one location to another on the same filesystem:** every folder is a
  fingerprint match, so the first pass relinks them all in one transaction; the Library updates
  them in place, with no inserts or removes.

#### A location that goes away and returns

When a root stops listing (unmounted drive, renamed or deleted location), its watch is removed
and an existence check runs every 10 s on a pool thread (a stat on a dead FUSE mount can hang, so
never on the main thread). It runs only while some location is absent. When the root lists again:
`removePath` + `addPath`, then a small scan of that location.

**An unmount may send no event (Pryme's item 8).** A root rename sends none, so an unmount can't
be relied on to: the drive would come back with a dead watch and nothing would notice. So a
**slow check of every root** runs on a pool thread all the time, every 60 s: it records each
root's device and inode (`st_dev`, `st_ino`) when its watch is added, and if either has changed
(a remount, or a root renamed and recreated), or the root no longer lists, it does
`removePath` + `addPath` and requests a small scan of that location (or, if it doesn't list,
starts the existence check above). One `stat` per location, so its cost doesn't grow with the
library. The parent-folder watch stays as the fast path for the cases that do send an event.

#### A real check on Pryme's NTFS drive

`tools/watch_probe.py` watches the given folders and every folder created directly inside
them, logs each Qt event with a millisecond timestamp, and lists them two levels deep every
100 ms (names and sizes). Read-only.

**Scripted, run 2026-12-23** in a new scratch folder `/mnt/DriveD/fabulor-watch-probe-261223`
(outside both locations, not in the Fabulor library, removed afterwards), with two subfolders
standing in for locations:
- **New folder:** one event on its root, ~60 ms after.
- **A file added to a watched new folder:** one event on that folder; nothing on the root.
- **A file growing in place:** no event at all. Growth is seen only by snapshots.
- **Rename:** one event on the root. Qt kept listing the watch of the old name.
- **Move between the two roots:** one event on each root, at the same moment.
- **Delete:** one event on the root, plus two events on the **old path of the folder before its
  rename**, from the watch that had followed it (see "A watch follows the folder").
- **A root renamed away: no event.** Recreated: no event. A folder made in the recreated root:
  no event (the watch was dead). Hence the parent-folder watch above.
- **A KIO copy** (`kioclient copy`, the copy machinery Dolphin uses) of a 3-file book of
  150 MB files plus a cover, local disk to the drive: done in under a second; every file
  appeared **under its final name**, no `.part`; each new file gave one event on the book's
  folder; sizes grew with no events.

**Pryme's Dolphin copies, 2026-12-23** (`~/dolphin_probe.txt`, three copies into
`/mnt/DriveD/fabulor-dolphin-probe`):
- **Doctor Zhivago (Unabridged), 260 MP3s and two images, from an external drive:** took 31 s.
  Every file appeared **under its final name**, at 0 bytes or partly written, and grew there;
  no temporary name, nothing renamed or removed. About two folder events per new file; growth
  sent none. The two images came last.
- **The same book from DriveD itself:** 4.4 s; files mostly appeared at full size (5 size changes
  in all), 69 events.
- **Crime and Punishment, one 957 MB M4B plus `.cue`, `.jpg`, `.nfo`, from DriveD:** the `.cue`,
  `.jpg` and the M4B appeared together; the M4B grew for about 3.5 s with **no event at all**
  (one event for the folder, when the `.nfo` arrived last).
- **Temporary-name list, set from this:** Dolphin (KIO) writes no temporary names on this
  drive, from either source. The list stays as above (`.part`, `.crdownload`, `.tmp`,
  `.partial`, `.download`, `.filepart`, `.!qB`, `.opdownload`, rsync's `.<name>.<6 chars>`)
  for the other tools people use; it costs nothing when unused. What holds a Dolphin copy back
  is the full snapshot: files growing under their final names, the M4B's 3.5 s of silent
  growth included, change the snapshot every 5 s check.

**Dolphin copy, for Pryme** (needs a real Dolphin; a slow source shows more than a fast one):
1. In a terminal: `cd ~/Coding/Python/fabulor && source fabulorenv/bin/activate`
2. `mkdir /mnt/DriveD/fabulor-dolphin-probe` (outside both Audiobooks folders)
3. `python tools/watch_probe.py /mnt/DriveD/fabulor-dolphin-probe --seconds 900 --quiet-sizes | tee ~/dolphin_probe.txt`
4. In Dolphin, **copy** (Ctrl+C, Ctrl+V; not move) a multi-file book into
   `/mnt/DriveD/fabulor-dolphin-probe`. Best from another drive (`/mnt/DriveC`, a USB stick or
   your home folder), and a large book, so the copy takes a while. If you can, copy a second
   book from inside `/mnt/DriveD` too (a same-drive copy).
5. When Dolphin is done, wait ~10 s, then Ctrl+C the probe (fixed 2026-12-23: it used to print
   the interrupt and carry on, until `--seconds` ran out).
6. Delete `/mnt/DriveD/fabulor-dolphin-probe` and send `~/dolphin_probe.txt`.

#### Tests

Unit tests (fake clock and fake snapshots): the finished rule, temporary and abandoned files,
`.fuse_hidden` ignored, back-off, pending and its hour, the re-check window, watch add/remove
always preceded by a remove, the 30 s flag rule in watcher scans.

Real-app tests (the subprocess driver, real watcher, temp locations):
- a slow copy (one file written over 15 s): appears once, with its full duration;
- a pause longer than the snapshot gap (10 s between two files): inserted after the first,
  re-read with both;
- the next file under a temporary name (`02.mp3.part` growing, then renamed): not inserted
  until the rename;
- a folder that starts empty and gets files 8 s later: appears;
- a rename while playing (a multi-file book): keeps playing, crosses its next file, no banner;
- an open Library keeps its scroll position, current row, selection and search when a book sorts
  in above the view, and when one below is removed;
- also: 50 folders at once; a root renamed and recreated (the dead watch); a location absent
  and back; unreadable audio kept pending; an abandoned `.part` past a shortened limit; a
  deleted book flagged after the 30 s rule.

#### Order of work

1. The probe on the real drive. **Scripted part done 2026-12-23; the Dolphin copy is Pryme's.**
2. The snapshot rule in the small scan (full snapshot, temporary files, 5 s). **Built
   2026-12-23**: `folder_snapshot`, `is_temporary_name`, `ABANDONED_TEMP_S`,
   `SETTLE_INTERVAL_S` 5 s; new folders with unreadable or zero-length audio are kept pending
   (small scans only; the Rescan is unchanged).
3. `start_small(..., ready, wait=False)` and the watcher's flagging rule in the scanner.
   **Built 2026-12-23**: `start_small(locations, ready, wait, flag_gone)`; a no-wait scan
   inserts only ready folders whose snapshot still matches and reports the rest (with their
   snapshots); it leaves gone rows unflagged while any of its new folders is unsettled, or when
   asked (`flag_gone=False`), and reports them as `gone_unflagged`; queued requests are merged
   (`merge_small_requests`). Tests: `tests/test_small_scan_snapshot.py`.
   **Fixed after Pryme's second review (2026-12-23):** `flag_gone` three-way with the stronger
   request winning a merge; a book with some unreadable audio goes in once unchanged for 10
   minutes.
3a. Correction 1 (re-reading a book with a position). **Built 2026-12-23**, with Pryme's
   changes 3-7 (design section above).
4. `FolderWatcher`: roots, debounce, tracked folders, snapshots, pending (and its 10-minute
   retry for partly readable books), the re-check, the existence check, the slow root
   device/inode check (item 8); wired to Settings' add/remove. **Built 2026-12-23 (`fd2b7f9`),
   connected after Pryme's fourth review (below).** `library/folder_watch.py`: `WatchCore` holds the
   rules with the clock, watches, disk work and scanner passed in; `FolderWatcher` is the Qt
   shell (one single-shot timer rearmed to the next due time, pool tasks for snapshots and root
   checks, the disk reporting a folder's age so the core's clock can be monotonic).
   `tests/test_folder_watch.py`: 31 tests at the time.
   **Pryme's fourth review (2026-12-23), then connected.** Fixed first, each in its own commit:
   - `seek_async` (approved): a multi-file seek landing in a file's last 2 s goes to the next
     file's start plus 0.05 s; a backward one goes to just before that 2 s zone, so short
     rewinds from a file's start aren't sent back; the last file keeps today's guard
     (`c0fb607`, real-app tests for open, skip, rewinds, chapter-wheel and progress click,
     playing and paused).
   - A flagged book that comes back: unflagged at once if its fingerprint is the stored one,
     otherwise settled like a new folder and re-read after; re-read books get the re-check
     (`8ff99b2`).
   - Lost requests: each small-scan result echoes its request; a watcher request with no
     answer while no scan runs or is queued (`has_pending_work`), or a failed scan, is made
     again: awaiting folders go back to copying, unsent flags are due at once (`ae8fc60`).
   - The re-check's baseline is the snapshot taken before the scan read the files (small scan
     `read_snapshots`, full scan `inserted_books`), not one taken after the report (`bdac95d`).
   - ~~Fabricator's `._fab_tmp_<ms>.m4b` is a temporary name (`92a26ae`).~~ Replaced by the
     general rule (Pryme, 2026-12-23, `907e39a`): **a name starting with `.` is hidden.** A
     hidden file is never book audio, cover art or a cue file; a hidden folder directly inside
     a location is never a book (full scan, small scan, so the watcher too). `_` names are not
     hidden. One check, `scanner.is_hidden_name`, used by the scanner, `content_sig`,
     `folder_snapshot`'s `has_audio`, `Player._resolve_playlist` (approved) and `open_check`.
     The snapshot still counts hidden files, so an rsync copy still waits; `.fuse_hidden…`
     stays ignored there. A known book whose folder becomes hidden is flagged missing like any
     folder gone (row, progress and history kept) and comes back when renamed back. Why:
     macOS `._01.mp3` partners on NTFS/exFAT/USB kept a book pending 10 minutes as
     unreadable, and a `.Trash-1000` holding an MP3 was added as a book. Pryme's DB has no
     book in a hidden folder and no hidden name in `book_files` except The Golden Notebook's
     stale `._fab_tmp_` row, which a Rescan drops. Not covered: `Player.extract_cover` (a
     cover fallback) still takes the first audio file by name, so `._01.mp3` first; a
     one-line player.py change, waiting for Pryme's OK.
   - A held reload of the loaded book runs when the panels close even if the file names are
     unchanged (a file grew under its name: a stalled Dolphin copy), and the end-of-book check
     waits while one is held, so the old files' end isn't written as "finished" (`05f831b`).

   **The wiring, as built:**
   - **Re-reading a known book:** the re-check asks the scanner directly,
     `start_small(locations=[], ready={}, wait=False, reread={path: snapshot})`. The scan
     re-reads a book only if its folder still has that snapshot, else reports it as
     `reread_skipped` and the re-check asks again once it holds still. A lost re-read request
     is made again like the others. `reread_requested(paths)` stays as a notification.
   - **The launch comparison:** the launch scan passes `compare_recent=True`; books with a
     `date_added` in the last day whose `content_sig` differs from their folder come back as
     `changed_recent`, and the watcher re-checks them already marked changed: re-read once
     they hold still for 5 s, so a book still copying at launch isn't read half-done.
   - **The full scan's inserted books** (`inserted_books`, with their pre-read snapshots) start
     the re-check.
   - **Start and stop:** `MainWindow._start_folder_watch` watches every location's root just
     before the launch scan lists them, held; the launch scan runs with `wait=False` and hands
     its unsettled folders over; `release()` when it ends. With no location, or a first launch
     running its full scan, the watcher starts unheld. Settings' add and remove call
     `_sync_watch_locations` (an added location isn't scanned by the watcher: the controller's
     full scan covers it). `closeEvent` stops the watcher before the scanner.
   - **The loaded book's re-read while a panel is open:** `files_changed` from a small scan
     (`LibraryScanner.mode == "small"`) with a panel open or sliding is held
     (`_hold_files_reload`) and adopted when none is open; a Rescan reloads at once. While
     held, the tick saves the position converted into the new files, never the old files'
     seconds over the scan's conversion.
   - **The list refresh** after a small scan is today's `library_panel.refresh()` while the
     Library is closed; the open Library updates row by row (item 5).
   - **Real-app tests** (`tests/test_realapp_open_recovery.py`): the flagged copy with a 4 s
     pause ends with both files; a dropped and a failed insert request are made again; a
     recent book changed while closed is re-read at launch and an older one isn't; a re-read
     of the loaded book waits for Settings to close and lands at the converted position; a new
     book appears in the open Library without a refresh (changed with item 5); a location
     added in Settings is watched and dropped on removal; a playing multi-file book renamed in place is relinked within about
     1 s, before its next file, with no failed open. Item 3's and item 4's tests fail with
     their fixes reverted. `multifile_boundary` now stops the watcher: it tests the
     failed-open path, which the watcher otherwise heads off.
   - **Timing as built:** a folder event, or the first minute, gives a confirming snapshot 5 s
     after the change was seen. Past the first minute, growth that sends no event is seen at
     the 10 s cadence and confirmed 10 s later: up to about 20 s, not 16.
5. The Library's row-by-row update: built 2026-12-23 (`ee51f8c`, `490df44`) from
   `review/Plan_261223_library_row_updates.md` with Pryme's changes; see its "As built".
6. Real-app tests, measurements (main-thread share while 50 folders copy in; worst frame gap
   during a burst, with and without an open Library), live checks for Pryme.

#### Questions for Pryme

1. Is 10 minutes right for both the abandoned-temporary-file limit and the re-check window?
2. Should a new book show any sign it just arrived in the Library (a brief highlight), or just
   appear? The plan says just appear.
3. Should the full Rescan also hold back a folder whose audio can't be read? The plan leaves the
   Rescan as it is.
4. May I run the probe's scripted part in a scratch folder on the NTFS drive?

## 6. Cover-theme stutter and storing extracted values

Measured from Pryme's own `[STUTTER-TRACE]` logs (2026-12-21, live): `build_cover_theme` took 10ms
and 24ms in two samples; the following `_on_theme_changed` (the restyle) took 721ms. Storing the
cover's derived colors is cheap (well under 1 KB per book) but would not fix the stutter, which is
the restyle. Deferring the theme swap to the end is a later topic (*Pryme*; TODO.md "Theme-apply
ordering/deferral for book-switch flow stutter", 2026-08-02).

## 7. Measure before building

1. The deleted-open-file check in 5.1 (Pryme, live), before step 3.
2. `QFileSystemWatcher` sees a rename on the real drive (location watch only). Lector's watcher on
   the same mount works daily, so this is a confirmation, not a blocker. The tag-save check on the
   real drive no longer blocks anything, since inside-folder watching is dropped.
3. Small-scan cost at launch at 5000 books (CLAUDE.md scale rule): root listings plus the DB path
   set. Chronological samples.
4. Debounce and settle constants, from real renames and copies on Pryme's drive.

## 8. Order

1. Write `content_sig` at extraction (no backfill). **Done 2026-12-22, approved:**
   `scanner.content_sig()` hashes the sorted (name, size, mtime_ns) of the folder's audio and image
   files, built as bytes (`os.fsencode`, so non-UTF-8 names work), from stats taken before the tags
   are read; `""` if any audio file couldn't be read; both upserts write it, keeping the stored
   value when the caller passes none (`COALESCE`). A scan stopped partway through a book writes
   nothing for that book (`_extract_metadata` returns None), and a stop inside the last book
   reports cancelled. Tests: `tests/test_content_sig.py`, `tests/test_scanner_stop.py`.
2. Split `run_scan`; the small scan on top; tests, including that a renamed, playing book is
   relinked and never unloaded. **Done 2026-12-22; the split (`d2af1ed`) approved, the small scan
   revised after review round 5 and awaiting review** (queue through `LibraryScanner`, hold-back,
   two batches, the no-audio mtime rule, the re-check before flagging, the result signal; tests in
   `tests/test_small_scan.py` and `tests/test_scanner_queue.py`). `d2af1ed` splits `run_scan`
   into `_discover` / `_location_reachable` / `_flag_missing` / `_extract` / `_write_results` with
   no behaviour change; the small scan is `ScannerWorker.run_small_scan` (`_settle`,
   `db.get_content_sig_map`), with `SETTLE_INTERVAL_S` 2.0 and `SETTLE_LIMIT_S` 30.0 as provisional
   class constants. Tests: `tests/test_small_scan.py`. At the worker layer "never unloaded" is "the
   old row is never flagged missing"; the unload itself is step 3's (5.1). Not connected to anything
   yet. Before it: every scan finishes even when it raises (`failed` signal, "Scan failed."
   banner), and folders whose names SQLite can't store are skipped (`69c3a69`).
3. The failed-open retry and section 5.1 (needs 7.1 first). **Done 2026-12-22, awaiting review:**
   `c3a431d` (the check and `OpenRetry`, `tests/test_open_check.py`, `tests/test_open_retry.py`)
   and the app wiring commit after it (`tests/test_open_recovery.py`,
   `tests/test_open_recovery_scans.py`). Quitting during a wait also writes the guarded position
   (`closeEvent`), over any seek target a slider wrote.
4. The launch small scan, including the last-played-book restore. **Waits for** Pryme's live checks
   of step 3 (passed) and for fabulorenv to be rebuilt on the system Python (done 2026-12-22,
   SQLite 3.55.0; TODO_ARCHIVE.md): the
   launch scan adds background database work to every launch, the pattern the dev venv's
   SQLite 3.51.0 deadlocks on. The open check's worker reads no database since `b52d5cb`.
5. The location watcher, plus a follow-up small scan whenever a small scan reports `unsettled`
   folders: a long copy sends no further events once its folder exists, so without it a book
   still being copied at the limit would wait for the next unrelated change or a Rescan.
