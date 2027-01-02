# TODO Archive

Closed, fixed, verified, and superseded entries moved out of [TODO.md](TODO.md) to keep the active
list scannable. Kept, not deleted, per the project's normal practice of not throwing away detail
that isn't fully duplicated in NOTES.md/SESSION.md/a commit message. Order is the same relative
order these entries had in TODO.md before the split (2026-07-30).

- **[2027-01-02] The pointer flickers at row edges under the blur.** Arrow and hand in turn when the mouse moved very slowly over the edge of a row (Tags, Stats
  Day/Week/Month, the text fields in Sleep and Sprint). **Done 2027-01-02** (`fix/blur-pointer-flicker`), passed live. SESSION.md, 2027-01-02 Session 2.

- **[2027-01-02] `tag_list_text_hover` for the remaining 48 themes and the cover-based theme.** **Done 2027-01-02** (`feat/tag-hover-colors`) but for two themes, which are in
  TODO.md. SESSION.md, 2027-01-02 Session 2.

- **[2027-01-01] The Tags panel opens slower than the others, because of the number of tags.** Next, on its own branch (Pryme). With 50 tags it
  waits about 0.1 s before the slide and then stands still for about 0.2 s as it starts; with 5 tags both are nearly gone, and the number of books in
  a tag hardly matters (measured off screen). All the rows are deleted and built again at every opening (`TagManagerWidget.refresh`). Idea: keep them
  and change only what changed.
  **Done 2027-01-02** (`perf/tags-panel-opening`): the rows are kept, and what showing them queues is done before the slide. SESSION.md, 2027-01-02.

- [2027-01-01, DONE 2027-01-01] **Opening a tag with 200 books freezes the window.** Built on `feat/drawn-tag-grid`: one widget draws the covers
  (SESSION.md, 2027-01-01 Session 10). The entry as it stood:

  - **[2027-01-01] Opening a tag with 200 books freezes the window for about a second.** 0.94 to 0.96 s on three tries off screen on a
    copy of the real library, every cover already in memory: 0.56 to 0.84 s to build the thumbnails (`_TagBookThumb`, a widget and a label each) and
    0.12 to 0.39 s for the first layout and drawing. So it isn't the covers. Not looked into further. Ideas: build only the rows on
    screen first, or draw the grid with a model and a delegate as Stats does. Kept out of the cover limit's branch (Pryme, 2027-01-01).

- [2027-01-01, DONE 2027-01-01] **Covers are never dropped from memory.** Built on `feat/cover-memory-limit`: an eighth of the computer's memory, nothing dropped below it
  (`review/Report_270101_cover_memory.md`). The entry as it stood:

  - **[2027-01-01] Covers are never dropped from memory.** 333 MB for 584 pictures, 2.9 GB at 5,000 books, and up to 1.2 GB more for the scaled ones. Second step of
    `review/Report_270101_memory_use.md`, which says what to settle first. Next (Pryme, 2027-01-01). The first step, mpv's read-ahead and
    returning freed memory, is done.

- [2027-01-01, DONE 2027-01-01] **The app holds 1 to 2 GB of memory.** The first step is built on `fix/memory-read-ahead-and-trim` (NOTES.md, 2027-01-01). The second, a limit on the cover caches, has its own
  entry in TODO.md. The entry as it stood:

  - **[2027-01-01] NEXT: the app holds 1 to 2 GB of memory.** Measured, with a proposal, in `review/Report_270101_memory_use.md`. mpv reads 150 MB ahead
    for a book on DriveD, and what it frees at a change of book isn't returned to the system. Two mpv options and a `malloc_trim` after a change of book brought six
    books from 2082 to 346 MB. The options go into `_ensure_mpv`, so they need Pryme's explicit OK. Second step: a limit on the cover caches, which would take 2.9 GB
    at 5,000 books.

- [2026-09-17, DONE 2027-01-01] **Cover test gap.** `tests/test_realapp_bad_covers.py`: nine kinds of damaged picture, in every view that shows one. The app copes. The entry as it stood:

  - [2026-09-17] TEST, minor: add a deliberately corrupted image file as a book's cover and confirm
    the app handles it gracefully (no crash, some sane fallback) rather than assuming it does. Not a
    known bug — a gap in test coverage to close.

- [2026-12-31, DONE 2027-01-01] **Books at 0:00:00 in the Library still show a progress and stand under Progress.** Fixed on `fix/zero-time-is-not-progress` as proposed. `_live_pos` stays as it was: it only
  concerns the playing book, and doesn't decide whether a book has a progress. The entry as it stood:

  - **[2026-12-31] Books at 0:00:00 in the Library still show a progress and stand under Progress.** The limit is one
    second of the book (`MIN_PROGRESS` in `ui/library.py`, `progress > 1.0` in `db.has_books_with_progress`), but the
    Library shows the time at the playback speed: at 2.1x, 1.04 s and 1.35 s both read 0:00:00. Three real books are
    like this. It doesn't need the seek-landing work: the limit should be one second of the time that is shown.
    Places: `BookDelegate._resolve_playback`, the Progress sort and filter, `_live_pos`, the database query.

- [2027-01-01, DONE 2027-01-01] **A skip that is still running is taken for lost sound: "No sound. Press Play to retry.".** Fixed on `fix/playback-leftovers`; NOTES.md, 2027-01-01. The entry is wrong in one
  point: the app did ask whether a seek is running, but its own flag had cleared already. The entry as it stood:

  - **[2027-01-01] A skip that is still running is taken for lost sound: "No sound. Press Play to retry.".** Separate from why the
    skip is slow (fixed 2027-01-01, NOTES.md): `FreezeDetector` in `audio_recovery.py` calls the output dead when the position stands still for
    2 s, and doesn't ask whether a seek is running. It then reloads the output three times and shows the banner, though nothing is
    wrong with the sound. Any slow seek can do this, so it is worth fixing even once that hang is gone. Mind that a real
    lost output during a seek must still be found.

- [2027-01-01, DONE 2027-01-01] **Undo right after a jump of over a minute in a big MP3 can be lost.** Fixed on `fix/playback-leftovers` as proposed; NOTES.md, 2027-01-01. The entry as it stood:

  - **[2027-01-01] Undo right after a jump of over a minute in a big MP3 can be lost.** On `main` too, single MP3s included. The jump loads the
    file again (`_mp3_stop_and_load`), and a second seek while that runs is sent to mpv, which has no file yet: the bar shows the old
    place, and the sound plays from the jump's. Seen when Undo came 0 or 20 ms after the jump, never at 50 ms, so not by hand; a slow drive may
    widen it. Idea: remember the newest place, as is done since 2027-01-01 while another file of the book opens (`_pending_local_pos`).

- [2027-01-01, DONE 2027-01-01] **Play after a stop at a bad file starts at the place last stored, up to 0.1% of the book off.** Fixed on `fix/playback-leftovers`: it plays from the
  place shown (`unreadable_try_again`). The entry as it stood:

  - **[2027-01-01] Play after a stop at a bad file starts at the place last stored, up to 0.1% of the book off.** Older than the skip fix.
    Stopped at a cut file's end, one skip back (shown), the file repaired, Play: a book of 5 hours started 10 s after the place shown.
    `unreadable_try_again` takes `_set_open_guard`'s place, which is the stored one, and `_sync_persistence` stores in steps of 0.1%. Idea: store the place
    shown first (`_save_current_progress`). Pinned as it is in `cut_half_big2_launch_bar58_rew_play_arrow_mend_play` (`tests/test_realapp_cut_files.py`).

- [2026-12-31, DONE 2027-01-01] **A right click on the progress bar can leave a long MP3 paused.** Fixed on `fix/right-click-plays`;
  NOTES.md, 2027-01-01. The entry as it stood:

  - **[2026-12-31] A right click on the progress bar can leave a long MP3 paused.** It should go there and play. Healthy
    books, and on `main` too. It is a race: a seek of over 60 s loads the file again (`_mp3_stop_and_load`), and `_on_slider_right_clicked`
    unpauses at once. If the reload finishes after that, `_on_file_loaded` puts back the pause from before the click
    (`_mp3_seek_was_playing`). The session counts listening meanwhile. Likely the same in multi-file books with files over 40 MB,
    which reload too (not tried).
    **How often** (2027-01-01, mpv 0.37, `cut_none_long_launch_done_atend_right_undo_other_back`, a finished book at its end): it depends on
    the machine, and there it can be every time. 6 of 6 in the review sandbox, with `/tmp` on disk (ext4). In an Ubuntu 24.04 container 3 of 3 with
    the test's files in RAM (unpaused 4 ms after the click, loaded after 16 to 19), 0 of 7 on that container's disk (loaded after 11 to 24 ms,
    unpaused after 26 to 192). So RAM isn't required; what sets the order in each place isn't known.
    **To make it fail every time:** hold `_on_file_loaded` up by 0.5 s (8 of 8, mpv 0.42), also in a book that isn't finished. Letting the
    reload remember that the click wants to play cured it (2 of 2, a throwaway version).

- [2026-12-31, DONE 2027-01-01] **Every skip in the second or later file of a book with big MP3 files loads the file again.** Fixed on
  `fix/short-skips-dont-reload`; NOTES.md, 2027-01-01. The entry as it stood:

  - **[2026-12-31] Every skip in the second or later file of a book with big MP3 files loads the file again. Don't just fix the sum.**
    Pryme, "Test 9 - Big files": the total time keeps up, the chapter lags, stops and catches up. `seek_async` takes `_file_offset`
    off `_cached_time_pos`, which is already the place within the file, so there a 5 s skip counts as a jump of hours, over the
    60 s limit. Since `89c9afb`. Taking that out stops the reloads, but puts these skips on mpv's seek in place: on 2026-12-31 that book's last file then
    hung for 7 and 11 s in held skips, and a single paced skip took 11 s. A reload took 0.1-0.35 s in that file. That hang is
    fixed (NOTES.md, 2027-01-01), so this is next, as its own step.
    (A first measurement said 50 ms at worst: it never went far from where the file was opened.)

- [2026-12-31, DONE 2027-01-01] **Holding a skip in a big MP3 can hang the book.** Fixed on `fix/long-skips-back-in-big-mp3s`;
  NOTES.md, 2027-01-01. The entry as it stood:

  - **[2026-12-31] NEXT: holding a skip in a big MP3 can hang the book for many seconds, then "No sound. Press Play to retry.".**
    Pryme, "Torpedo Juice" (one MP3, 1.5 GB, 2x), Left held for 9 and 12 s, twice. Nothing is wrong with the sound: mpv's seek is still
    running. `AudioRecovery` takes the standing position for a dead output. Reproduced with mpv 0.42 alone (`ao=null` too), so no
    branch caused it. After some 10 to 60 minutes of skipping back, mpv's in-place seek lands ever further before the target, at
    times at byte 0, and decodes all of it up to the exact spot: 84 s in one case, over 70 s in another. It doesn't take speed: with each
    skip waiting for the last one to land, single 10 s skips still took 7.6 s, 10 s and over 12 s. Seen in all
    six big files tried (78 MB to 1.5 GB), in Test 9's only at times.
    **Cause (2027-01-01):** ffmpeg keeps a list of the places it has read in an MP3, and seeks to the nearest one before the target. The list is
    capped at 1 MB (`indexmem`, 43690 entries, 19 minutes of audio); when full, every second entry is thrown away (`ff_reduce_index`), so the
    further back, the sparser. Skipping back fills it again and thins it more.
    **Fix that measured well, waiting for Pryme's OK:** mpv's `demuxer-lavf-o=indexmem=268435456`. Five big files, holds of 10 s at 2x from the end:
    sound back within 0.15 s every time; about 5800 single skips, worst 0.13 s; long jumps back in place at most 0.06 s. The sound is the right
    one to 0.02 s (compared with ffmpeg's own decode). About 30 MB more memory in the 1.5 GB file. It can be set on the instance after it is made, before the first file.
    Not tried: mpv 0.37, and the app itself.
    **Loading again after 0.3 s, measured:** works, but sound is back after up to 2.7 s in "Torpedo Juice" (up to 9.8 s with five tests running at once), and
    about a quarter of the skips in a hold are lost. Useless: `usetoc`, a bigger back cache, no cache, `hr-seek=no`, `hr-seek-demuxer-offset`.
    `fflags=+fastseek` is quick but lands 4.6 s off in a varying-bitrate file while mpv says it is exact.

- [2026-12-31, DONE 2026-12-31] **Undo after leaving a held place, and the bar after Undo to a place past a cut.** Fixed on
  `fix/undo-to-a-place-past-a-cut`; NOTES.md, 2026-12-31. The entries as they stood:

  - **[2026-12-31] Single file: Undo after going back from a held place does nothing.** A half-copied MP3 opens held at
    its saved place (80 s; it reads to 49.9 s). A click at 30 s ends the hold and offers Undo. Undo then asks for 80 s,
    `seek_async` refuses it (within 2 s of mpv's end, or past it) and the book stays at 30 s. Either don't offer Undo
    there, or have it hold the place again (`Player.hold_place`).

  - **[2026-12-31] Multi-file: the progress bar stays put after Undo to a place past a cut.** mpv 0.42 only. Saved at
    550 s in a cut last file: click at 5%, then Undo. The position is right (9:10, kept, "Can't read this file." on
    Play), but the bar stays at 5%: the seek never lands, and the bar waits for it (`is_seeking`). Not new.

- [2026-12-30, DONE 2026-12-31] **A half-copied plain MP3 loses the saved position at a launch or a pick.** Fixed with
  Pryme's OK on `fix/short-file-keeps-position`; NOTES.md, 2026-12-31. The entry as it stood:

  - **[2026-12-30] NEXT: a half-copied plain MP3 opened at a launch or a pick starts at 0:00 and loses the saved
    position.** Real window, a made-up 100 s MP3 saved at 80 s and cut in half while the app was closed. The book
    opens at the start, before any scan; 80 stays stored for the moment (Play goes on from the start with 80
    still stored), and picking another book writes 0.05 over it. The scan is not the cause: it keeps the old
    length and the position (`ScannerWorker._keep_stored`). What is known: the restore asks for 80 s, and mpv
    reads the cut file as 49.9 s long. The step that then stores 0 isn't traced. A header (Xing) or an M4B with
    its index in front is safe: mpv knows the real length.

- [2026-12-31, DONE 2026-12-31] **A seek target left over after a skip into another file.** Fixed as proposed, with
  Pryme's OK, on `fix/unreadable-file-keeps-position`. It also happened when a book opened at a place in a file's
  first second. The entry as it stood:

  - **[2026-12-31] A seek target left over after a skip into another file. Waiting for Pryme's OK, because it is seek
    code.** Older than the unreadable-file work. A skip to the first second of another file, made while the open
    file is in its own first second (Next twice, for example): one more position sample of the old file, read with
    the new file's offset, is within 1 s of the target, so the seek counts as landed before the file has opened.
    `_on_file_loaded` then sets `_seek_target` again, but `is_seeking` is already False, and only a running seek
    clears a target. `Player.settled` stays False until the next seek: a file that goes bad while it plays isn't
    noticed, and the sound recovery waits. Playback and position are right. 4 of 212 changes of file in Pryme's
    log. Idea: where `_on_file_loaded` sets the target, set `is_seeking` too, as it already does after a failed
    file. It is True there already in every other case.

- [2026-12-30, DONE 2026-12-30] **Skipping past a file that doesn't open, in a multi-file book.** Built with
  Pryme's OK on `fix/unreadable-file-keeps-position`; NOTES.md, 2026-12-30. The entry as it stood:

  - **[2026-12-30] Skipping past a file that doesn't open, in a multi-file book. Waiting for Pryme's OK, because it
    is seek and multi-file code.** Everything else about "Can't read this file." is done. Skipping works when the
    file went bad while it was open. When it doesn't open at all (measured in the real window, 02 of 4 bad):
    - After the failure the believed position is sometimes a whole file too far (119.8 instead of 59.8), so
      Next goes to 04 and skips 03. After a Play that failed again it is empty, and Next goes back to 02.
    - A click on the progress bar does nothing (`Player.can_seek` is False with no file open).
    - A seek inside the bad file never settles: `is_seeking` stays True until the next skip.

    *Plan, all in `player.py`:* (1) a file that fails to open leaves the believed position where that
    file starts, or, for a failed seek, where the book was; (2) `seek_async` treats a target in the current file as
    a change of file when that file isn't open, so it is opened, or fails with the banner again; (3) `can_seek`
    is also True for a multi-file book stopped this way. Then VT and Undo are checked first, as the rule says.

- [2026-12-29, DONE 2026-12-30] **A book whose file can't be read for a moment loses its position.** Fixed on
  `fix/unreadable-file-keeps-position`; NOTES.md, 2026-12-30. Two follow-ups are in TODO.md under "Worth
  fixing". The entry as it stood:

  - **[2026-12-29] A book whose file can't be read for a moment loses its position.** Found while
    testing the above, and not part of it: the playing book's only file was overwritten with zeros, the
    folder check re-read it with length 0, and `[FILES-CHANGED]` moved the saved position from 152.0 to
    0.0. A file that is half copied when it is read might do the same (not tested). Idea: don't convert the
    position when the new total length is 0 or unknown.

- [2026-07-21, CLOSED 2026-12-30] **Chapter list highlight jumping on click.** Closed by Pryme: not seen since well
  before 2026-09-17. Probably fixed by `787bfaa`; the cause was never confirmed. The entry as it stood:

  - **[2026-07-21, not reproduced in a long time as of 2026-09-17] Chapter list: clicking a chapter
    sometimes made the current-chapter highlight fluctuate between chapter rows and scroll the list
    to the bottom — visual bug, likely already fixed.** User-reported, intermittent ("sometimes"),
    never reproduced under instrumentation, no confirmed root cause at the time (candidate areas
    flagged for whenever it resurfaces: `chapter_list.py`'s selection/scroll handling on click, and
    whether this interacts with `_on_time_pos_change`'s chapter-walk-driven `chapter_changed` emits
    racing the click's own selection — see the CLAUDE.md chapter-navigation rules — but that was
    always a guess, not confirmed). **Likely closed by `787bfaa`** — same mechanism, same code path
    (chapter-list clicks route through `activate_chapter_index` → `seek_async`, same as Prev/Next)
    confirmed in the chapter-flicker investigation. **2026-09-17: Pryme reports he "can't produce [it]
    for a long time," probably fixed** — real evidence toward closing this, but not the formal
    instrumented re-verification this entry has always asked for before removal (the bug was
    intermittent enough originally that a stretch of non-reproduction isn't automatically proof).
    Leave open one more round; if it still doesn't resurface, close outright rather than requiring a
    deliberate repro attempt that may never come.

- [2026-12-23, DONE 2026-12-30] **`fabulorenv-conda/` deleted**, the old conda venv kept for rollback. The system-Python
  venv caused no problems (Pryme).

- [2026-09-24, CLOSED 2026-12-30] **Book Detail paint-suppression: its own branch, and the A/B test before any decision.**
  Done long ago, only found still open here on 2026-12-30: the A/B test was run (2026-09-24/25) and the branch
  merged on 2026-09-27 (`f63e295`). Of the two bugs below, the lit-up Stats tab is fixed (`9d5d274`, `61cc2ba`), and tag
  size was ruled out as the cause of the other. The entry as it stood:

  Book Detail paint-suppression — moved to its own branch, needs a proper A/B before any decision
  - [2026-09-24] The whole paint-suppression thread (event-repaint-cost fix for Book Detail's
    slide, four live-found-and-fixed regressions, an incomplete Transparent-mode attempt) was
    moved off `main` to the **`book-detail-paint-suppression` branch** (commits `c640885` through
    `5dce8f9`) — `main` reset to `1307b02` (pre-thread), with the one unrelated fix in that range
    (theme name "Dorian Grey" → "Dorian Gray", `da54c0d`) cherry-picked back onto `main` as
    `19bfdbc`. Nothing lost; full history intact on the branch.
    - **Why**: after four rounds of live-found regressions (opaque-pop, frost geometry,
      recent-history overlap, gutter exclusion — see NOTES.md) plus a fifth, still-open one
      (Transparent-mode backdrop compositing shipped a NEW hover/click-leak-through-panel bug in
      BOTH modes, and a moving-background regression specific to Transparent), Pryme could not
      reach a confident keep/revert decision from where things stood — every measurement approach
      built this session had already failed to correlate with felt jank, so there was no reliable
      data to weigh the confirmed visual costs against. Verbatim: "I can't decide if I should keep
      this mechanism or go back to less fragile native paint mode... I don't have reliable data...
      Moving these changes to a branch and revert the main to pre-fix would enable us to do A/B
      tests easier."
    - **One clear, already-settled finding from this session, independent of the A/B question**:
      Frosty mode's grab-based backdrop is a REAL, CONFIRMED visual improvement on its own merit,
      separate from whatever paint-suppression itself does. Pryme's own explanation: the OLD
      Frosty behavior faded the gutter/progress-bar area in gradually (a fade the eye adjusts to,
      reads as normal), while a plain paint-suppression proxy without backdrop compositing made
      that same area pop in abruptly (no fade) — jarring specifically BECAUSE it broke the
      expected fade pattern. The whole-area-grab-every-10s fix (this session's final iteration)
      restores a clean, non-abrupt appearance and is "worth keeping on its own merit," Pryme's own
      words — independent of whether paint suppression helps overall jank at all.
    - **The A/B plan for next session, Pryme's own design, not yet built**: keep Frosty mode on
      the grab/paint-suppression mechanism (confirmed visual win, see above); keep Transparent
      mode on NATIVE painting (no proxy, no suppression — it never had a backdrop-compositing
      problem to begin with, and the grab attempt made it strictly worse: a moving background
      where the underlay used to stay fixed, which no other panel in the app does). **Also switch
      Opaque mode to the grab mechanism** (Pryme's own addition to the plan) — Opaque never had a
      translucency/backdrop problem either way, so switching it costs nothing conceptually and
      gives the CLEANEST isolated test of paint-suppression alone (Opaque-native vs. Opaque-grab,
      zero backdrop-compositing complexity in either arm). Comparing felt jank Frosty-vs-Transparent
      (or Opaque-grab-vs-Opaque-native) on the SAME build, switched live, sidesteps the
      cross-build/cross-session trust problem every one of this session's own instrumented
      measurements ran into ("your tests never coincided with what I saw to win my trust on them
      either").
    - **Two known, separate bugs surfaced by this thread, not yet investigated, tracked here so
      they aren't lost**:
      1. A hover-state leak: a Stats tab under the mouse lights up briefly when Book Detail
         closes, in BOTH Frosty and Transparent modes with the grab mechanism active. Pryme's own
         note: this is the SAME SHAPE as an already-known, already-partially-fixed class of bug in
         `transport_bar_blur.py`'s hide/show grab machinery (real clicks/hover landing on
         invisibly-uncovered widgets — see that file's own "INPUT-LEAK FIX" 2026-08-01 comments) —
         "I was able to highlight (and if I remember correctly, even click the transport buttons
         when there was a panel above it)" from an earlier, related investigation. Worth checking
         whether the EXISTING mouse-transparency compensation in `_grab_and_blur` (which already
         exists for the transport-bar's OWN hide/show cycle) is being bypassed or insufficiently
         applied for Book Detail's frost-refresh call specifically, rather than assuming a wholly
         new bug.
      2. Book Detail's slide feels jankier specifically opened from/for a heavily-tagged (~84
         books) context vs. a lightly-tagged one (first reported 2026-09-23, still unconnected to
         any mechanism traced so far). Pryme's own new hypothesis: this may point at Tags'
         widget-per-thumb architecture (`_TagBookThumb`, one real `QWidget` per book in a tag's
         detail grid) rather than anything about Book Detail's OWN slide — i.e. opening Book
         Detail FROM a heavily-populated Tags grid may be paying a cost related to what's
         UNDERNEATH it, not the panel itself. This would connect directly to the already-scoped,
         deliberately-deferred "Tags widget-per-thumb → delegate-model migration" effort (see
         CLAUDE.md's Stats delegate-migration precedent, and this session's much-earlier note that
         this refactor is "a whole work by itself on a new branch... worth doing on its own
         merit"). Not yet tested even informally — a real next step would be checking whether the
         jankiness scales with Tags' own grid population cost specifically, independent of the
         paint-suppression question entirely.
    - **Standing caveat on ALL of tonight's performance work, Pryme's own, worth keeping in view**:
      every measurement, the whole bisect, and this entire paint-suppression thread were built and
      tested on ONE machine (one laptop, one desktop environment — Wayland/KWin). There is no data
      on whether any of this generalizes to other systems, compositors, or hardware — it's
      possible this class of jank is specific to this one environment and not worth chasing
      further as a general Fabulor problem. Not resolved either way; flagged so it isn't
      forgotten as a real possibility before sinking more time into single-machine investigation.

- [2026-07-31, ANSWERED 2026-12-30] **Is `ScrollHoverTracker.suspend()` what keyboard navigation uses?** Checked in
  the code: Tags does, in both its list and its book grid (`tag_manager.py`, `_set_kbdnav_row` and
  `_on_thumb_kbdnav_pos_changed`). Stats and Library poll the pointer instead, which is the written rule for lists
  (`.claude/rules/keyboard-marker.md`, "poll `QCursor.pos()`, never react to `entered`"). Nothing left to do. The entry as it stood:

  - **[2026-07-31] DESIGN: `ScrollHoverTracker.suspend()` is the coexistence hook for mouse vs.
    keyboard highlighting.** `ui/hover_tracker.py` keeps the hovered row as explicit state
    (`hovered_row`) rather than leaving it implicit in Qt's styling, and exposes `suspend(bool)` so
    keyboard navigation can take ownership of the selection without a second highlight rendering.
    Written for the eventual Stats/Tags keyboard nav, which has since shipped via a different
    mechanism (`_pickup_cursor_anchor`/`GridHoverTracker`, 2026-09-15) — worth confirming whether
    that mechanism actually routes through `suspend()` as this entry predicted, or supersedes it.

    The Library-specific instance of this same problem (mouse resting over a row producing two
    highlights during PageUp/PageDown, and `Alt+Enter` opening the mouse's book instead of the
    keyboard-selected one) is now FIXED — see TODO_ARCHIVE.md, "[2026-09-08, FIXED 2026-09-18]
    Library keyboard nav didn't yield to mouse hover during pagination." The remaining open question
    here is narrower: whether `ScrollHoverTracker.suspend()` itself is the mechanism other panels
    should converge on, or whether the poll-based design Stats/Library both ended up using instead
    should be considered the standard going forward.

- [2026-07-18, CLOSED 2026-12-30] **Near-zero progress saved when the app is closed during a book load.** The case
  described below is covered since 2026-09-22: `_save_current_progress` skips the write while `_current_book` isn't the
  loaded file yet (`97abfb4`), and later also while the position isn't known or a multi-file book's file hasn't loaded
  (`position_known`, `_position_trusted`). From reading the code; the 400-launch stress test wasn't run again. The entry as it stood:

  - **[2026-07-18] `closeEvent` can save a near-zero progress if SIGTERM/close lands between
    `load_book` and the VT restore-seek landing — found via a 400-cycle cold-launch stress test,
    narrow and not confirmed to matter in real usage.** Test: 5 VT + 5 M4B books, 40 cold launches
    each (`entr -r` restart via touching `book_quotes.py`, ~2s between touches), cover-theme ON,
    checking DB `progress` for corruption after every launch. Result: 398/400 clean; 2 anomalies, both
    isolated single-event drops that then held perfectly stable for the rest of that book's 40-launch
    batch (no repeating/systematic corruption). One (Colorless Tsukuru Tazaki, launch 24) was traced
    to a burst of `seek_async` calls ~10.75s apart milliseconds apart — stray wheel-scroll input
    landing on the progress slider during this interactive session, not an app bug. The other
    (Austerlitz, launch 2) is real: the first Austerlitz launch's `load_book` fired but
    `_restore_position` had not yet run when `entr` sent SIGTERM (~1.4s later) for the next cycle;
    `closeEvent` (`app.py:3370`) unconditionally calls `_save_current_progress()` whenever
    `current_file` is set, with no check for whether the VT restore-seek actually landed, so it saved
    the just-loaded (~0) position over the real 10420.78s. **Caveat from the user, load-bearing:**
    this test's rapid restart cadence doesn't reproduce the original bug's shape — the original issue
    was progress restoring correctly in the GUI and then *later* dropping to zero, not a load
    interrupted before restore ever ran. Real usage doesn't SIGTERM the app mid-book-load, so it's
    unclear this narrow race is worth pursuing on its own. Not triaged as a priority; revisit only if
    a similar shape shows up from real usage, not from stress-test cadence alone.

- [2026-12-30, FIXED] **The scan banner's slides.** Merged (`1a4bfb7`). What is still open stays in TODO.md. The entry as it stood:

  - **[2026-12-30] The scan banner's slides.** Reported by Pryme while testing the sound recovery. Branch
    `fix/scan-banner-in-place`; passed the live test, except a cancel in the middle of the slide-in, which can't be
    done by hand (a test covers it).
    - **Cancelling:** "Scan cancelled." replaces the text of a banner already up; it was thrown below the
      window and slid up again.
    - **A Rescan's result** does the same over "Rescanning…".
    - **Starting a Full scan:** the slide stalled 50-130 ms, because `_set_bg_suppressed` set the same
      stylesheet again when the first book was read. Skipped now when the text is the same. Not explained: with Frosty on,
      one of three runs still had a 76 ms gap.
    - **Left as they are (Pryme, 2026-12-30): other messages that slide a banner already up in again.**
      "Scan failed."; a scan started while an earlier message is up; "Looking for the moved book…" on each
      Play or Pause during that wait; "Error: File missing!" after it; "Failed to load" after "Reading the
      book's files…"; and any load error, cover error or "Marked as finished." over another message.

- **[2026-12-30, FIXED] Blank space in the player that swallowed a click.** Reported by Pryme with the sidebar open:
  beside the chapter name and between the two times it sometimes didn't close. `main` (`1a4bfb7`) does it. Fixed on
  `fix/blank-space-clicks`; tested and working live, Pryme, 2026-12-30.
  - **Cause:** the chapter name, the chapter's time, the total time, the sleep/sprint text and the muted icon are
    wider than what they show, and returned from a press that missed without ignoring it; Qt takes that as handled.
    "Sometimes" because it depended on the text's length and on what the middle was showing.
  - **Found by pressing all over the window in eight states:** the chapter name and time of a book without chapters
    (invisible, still in the way); the title bar for a right click, with any panel open; and in an empty library
    the whole space of the cover, with a panel open beside it.
  - **Other popups and panels:** the panels cover the row the labels are in, so only the last two reached them. The
    chapter list and Excluded Books close or collapse on any click outside, as before.
  - **As before:** a right click on the visible text or icon of those labels does nothing.
  - **The hand cursor on the times (Pryme: a bug by itself):** the chapter's time showed it over its whole box,
    where a click on the blank part didn't toggle. The total time kept it when a click dropped the "-" under a
    still pointer. Both are a `TimeToggleLabel` now, with one text area for the click and the hand.

- **[2026-12-30, FIXED] A click on the status banner closed the open panel.** Reported by Pryme for the bottom edge
  during a scan; `main` (`4b3b966`) does it too. Fixed on `fix/scan-banner-in-place`, confirmed
  live by Pryme, 2026-12-30. The sidebar, the chapter list, the Excluded Books
  list and the banner's own buttons: confirmed live too.
  - **Cause:** a press nothing on the banner takes goes on to `MainWindow.mousePressEvent`, which spared only the
    panels' own area. The banner reaches past it: its bottom row, and its right end at any height.
  - **Same fault elsewhere:** a click anywhere on it closed the sidebar and the chapter list and collapsed the
    Excluded Books list. With the chapter list open, the banner's buttons and link also ignored the first click.
  - **Fix:** `MainWindow._on_status_banner`, asked in `mousePressEvent` and in `eventFilter`'s two branches.
  - **Left as it is (Pryme, 2026-12-30):** a click on the banner, as anywhere else outside, still drops an unsaved edit or a pending
    confirmation in Book Detail, Tags, Stats and Sprint. The panel stays open.

- **[2026-12-30, FIXED] The cursor flickered between hand and arrow near the scan's cancel button (Blur on).**
  Reported by Pryme; `main` (`4b3b966`) does it too. Fixed on `fix/scan-banner-in-place`; passed the
  live test.
  - **Cause:** the banner slides in over the remaining-time label under a still pointer. Without a mouse
    move Qt keeps showing the label's hand, and each blur grab pinned the cursor of the widget now under the
    pointer (the banner: arrow). The label doesn't show through.
  - **Fix:** `_grab_and_blur` pins the cursor the window is showing. The hand stays until the pointer moves.
  - **Decided against (Pryme):** telling Qt the mouse is there once the banner has slid in. The Rescan result
    holds while the pointer is on the banner, so a resting pointer could keep it up.
  - **Not reproduced as reported:** moving to below the button with the banner already up. Tested on X and
    offscreen, not on Pryme's Wayland desktop.

- [2026-12-29, CLOSED, cause never confirmed] Garbled backdrop after excluding the playing book from Book
  Detail. Closed by Pryme's decision: not seen since 2026-08-14, it never reached `main` (it came from the
  `fix/book-detail-blur-park` branch while that was in progress), and the blur code there was reworked by
  `cc228c9`, so the probe asked for below would only explain code that is gone. If it comes back, start
  from the ruled-out list. The entry as it stood:

  **STATUS (updated 2026-08-14, end of session):** the artifact no longer reproduces on branch
  `fix/book-detail-blur-park` — Pryme confirmed it gone. It is kept open because the fix was arrived
  at by *acting on* the lead below, never by probing the clip rect to confirm that lead was the
  mechanism. So the symptom is gone and the diagnosis is still an inference.

  What landed, both on this branch:
  - `63838bc` — recomputes the blur clips and drops the parked frame when the layout reflows under an
    open panel. This is the "clip boundary in the wrong place" lead described at the bottom of this
    entry, acted on directly.
  - `d52be3a` — fades the `visual_area` blur back in when the layout reflowed under the panel, fixing
    the crisp-then-snap that surfaced once the clip was corrected.

  **Before closing this, do the probe the entry already asks for**: log the `visual_area` clip rect
  and blur radius at removal time, and confirm they were in fact wrong pre-`63838bc` in the way
  predicted. Without that, a future regression here will re-open a bug whose cause was never actually
  verified — and this session already recorded three separate mechanisms that were probe-confirmed to
  execute correctly while the artifact persisted, so "the fix worked" is weaker evidence here than
  usual.

  **Update 2026-12-28 (`cc228c9`, live-checked by Pryme and merged 2026-12-29): still open, the August
  cause is still unconfirmed.** The probe asked for above was not run on the code from before
  `63838bc`, so nothing here settles what made that artifact. What was measured, on `main` as of
  `9a7ecb6`, excluding the playing book from Book Detail over Stats:
  - the frozen half does not appear: the parked frame is hidden at removal;
  - the `visual_area` clip is right, but the carousel's clip came out empty, because it is read while
    the carousel is still off-screen. So the carousel half of `63838bc` never took effect, and the
    carousel was sharp while Book Detail slid away, with the blur then building up over 1.5 s
    (`d52be3a`).

  The fix sets the carousel's clip when it has slid in, clips to the panel under Book Detail rather
  than to Book Detail, and removes `d52be3a`'s ramp: the blur stays at full strength through the close.
  The rule-outs in the original entry below stand as written.

  ---

  **Original entry (2026-08-14), kept verbatim for the ruled-out list:**
  **Repro:** play a book, open Stats, wait for the blur to settle, open Book Detail on that book,
  exclude it via the trash button (Book Detail stays open — `_on_book_detail_removed` only closes it
  for `context=='library'`), then close the panel.

  **Symptom (Pryme's words):** the top part scrolls without blur while the bottom is stale from the
  open, showing the half speed button and the transport buttons blurred. Then it catches up and shows
  the full blurred scrolling carousel. Only the garbling is wrong — the frosted scrolling afterwards
  is correct.

  **Three candidate mechanisms were each ruled out BY PROBE, not by reasoning.** Do not re-propose
  any of them without new evidence:
  1. *The carousel's own blur clip* — `blurred_panel()` returned the underlay (Stats) instead of Book
     Detail, giving an empty clip. Fixed, artifact unchanged. Reverted (`7251782`).
  2. *The parked transport frame* — `force_refresh_now` no-ops while parked, so the frozen frame
     survived. Fixed via a `_parked_frame_invalid` flag; probe confirmed the branch fires
     (`parked=True`, no follow-up grab) and the artifact was unchanged. Reverted (`b15b76a`).
  3. *The Book Detail panel frost* — `frost_panel_backdrop` grabs once at slide-finish and never
     refreshes. Dropping it on invalidation was implemented and probe-confirmed to run
     (`frosted_panel='book_detail_panel'`, cleared, never re-grabbed). Artifact unchanged. Not
     committed.

  **So the image is held by something not yet identified.** Unchecked candidates: Book Detail's own
  QSS background (`QWidget#book_detail_panel`, themes.py ~4019 — the panel sets
  `WA_StyledBackground`), the `visual_area` clip rect during that specific transition, or a cached
  pixmap elsewhere.

  **CORRECTION (same session, after comparing against `main`): this is NOT reachable on main.** An
  earlier version of this entry claimed it was; that was an assumption, never tested, and it is
  wrong. Checked live on `main`: panel closes, carousel scrolls sharp, blur fades in cleanly — late,
  but coherent, and Pryme calls it acceptable-if-not-ideal. The artifact is branch-specific.

  **What that comparison points at, and it is the most promising lead — but UNVERIFIED.** `main`'s
  `_suspend_blur_for_book_detail` does four things at open; the branch keeps only the first two
  (`b94a315` deliberately removed the other two):

      self._clear_transport_bar_blur()      # branch: park_for_panel() instead
      self.blur_animation.stop()            # branch: kept
      self.blur_effect.setBlurRadius(0)     # branch: REMOVED
      self._clear_visual_area_clip()        # branch: REMOVED

  So on the branch, when the book is excluded, the `visual_area` blur is still LIVE at radius 10 with
  its clip still describing the Stats panel — which is gone, with the carousel now in that region.
  "Top part scrolling without blur, bottom stale" reads like a clip boundary in the wrong place
  rather than a frozen snapshot, which would also explain why all three snapshot fixes above changed
  nothing. **Probe the clip rect and radius at removal time before writing any fix.**

  Note the tension if that lead is right: removing those two lines is exactly what fixed the original
  crisp-flash complaint (`b94a315`), so the fix is NOT to restore them. It would be to clear or
  recompute the clip when the underlay goes away.

  **The deeper question Pryme raised, worth settling first: why is anything grabbed here at all?**
  `ClippedBlurEffect` is a live paint-time effect that follows moving content — it is what keeps the
  carousel scrolling frosted on `main`. The grab-and-blur overlay exists only because `visual_area` is
  inset 10px and does not contain the transport bar, and because a panel parented to `main_window`
  sits in a different subtree — i.e. it is a workaround for widget-tree geometry, not a statement
  about how blur should work. For Book Detail over Stats, most of the frosted region
  (`QRect(0, 56, 270, 498)`) is territory the live effect already covers correctly. Pryme's summary:
  *"there is nothing to grab cleanly here, it is scrolling all the time, and the grab rect is
  colliding."* Measure which parts of that rect are genuinely outside `visual_area`'s reach (x=0..10,
  x=260..270, and the transport bar) before assuming a grab is needed for the middle at all.

  **Agreed fallback if a proper fix does not land:** accept `main`'s behaviour for this one
  transition — crisp, then blur fading in — for the no-book carousel state after a book is removed
  from Stats. Not ideal, but coherent, and strictly better than the patchwork.

  **Next step should be to colour the widgets, not to read more code** — this is precisely the case
  CLAUDE.md's "colour widgets first when a bug is about which widget owns which pixel" bullet covers,
  and four inference-led attempts in one session each produced a correct-but-irrelevant fix. The two
  probes that were actually run (a stack trace on `hide_for_panel`, a state dump at
  `force_refresh_now`) each settled their question immediately.

  **Branch-specific** — see the CORRECTION above. Introduced by this branch's blur-park work, most
  likely by `b94a315` leaving a live `visual_area` blur and clip where `main` had already zeroed
  both. Do not treat it as pre-existing.

- [2026-12-29, DONE] Listening Sprint backward-seek compensation didn't net forward+backward
  excursions. The ledger no longer credits audio that was only skipped over
  (`sprint_ledger.py`, `HeardLedger`), pinned by `tests/test_sprint_ledger.py`. The setting is
  On by default since the same day. The entry as it stood:
  - [2026-08-11] The pure tick-to-tick `_last_known_pos` diff in `SprintPanel.update_sprint_state`
    can't tell a genuine rewind from "seeked forward then came back" — seeking forward 20 minutes then
    back to the same spot on a 10-minute sprint currently inflates it to ~30 minutes, since the diff
    has no memory of the position before the forward jump. Needs the detector to track more than one
    prior sample (e.g. a high-water mark, or the position at each direction change) rather than a
    single previous-tick value. Deliberately shipped gated behind a config toggle
    (`sprint_backward_seek_compensation`, default Off) rather than fixed — see NOTES.md 2026-08-11 for
    the full mechanism and the earlier (already-fixed) wall-clock/audio-position unit-mismatch bug in
    the same feature.

- [2026-12-29, DONE] Tag lookups by prefix took `_` and `%` as wildcards. Both are now escaped
  (`_starts_with` in `db.py`), pinned by `tests/test_tag_prefix.py`. The entry as it stood:
  - [2026-12-29] SMALL, not urgent: the two tag prefix lookups in `db.py` (`get_paths_for_tag_prefix`,
    `get_tag_suggestions`) use `LIKE`, so a `_` or `%` typed in a tag matches any character: searching
    `#sci_f` also finds a tag `sci-fi`. It only shows extra matches. Fix: escape both characters
    (`LIKE ? ESCAPE`); keep the case-insensitive match. Left out of the location fix of the same day
    (Pryme).

- [2026-12-29, DONE] Non-UTF-8 file and folder names: closed, the remaining skips are accepted.
  - A single-file book with such an audio name was in the Library but couldn't be played. It now plays,
    seeks and resumes, and finds its `.cue` chapters (`player.py`; `tests/test_non_utf8_audio_name.py`).
  - **Accepted as final (Pryme):** a book folder with such a name, and a multi-file book with such
    audio names, are skipped with a `[SCAN-SKIP]` log warning. Storing those paths would mean changing
    every path column: too much risk for something this rare.
  The entry as it stood:
  - [2026-12-22] Low priority: full support for non-UTF-8 (e.g. Latin-1) file and folder names on
    Linux. Python reads them as text with surrogate characters and SQLite rejects those. Since
    2026-12-22 such books are skipped with a `[SCAN-SKIP]` warning instead of failing: a book folder
    with such a name (skipped in Phase 1, counted in `skipped_dirs`) and a multi-file book with such
    audio names. A Latin-1 cover image and a single-file book with a Latin-1 audio name are indexed
    normally (`0e18964`). Before that, one such folder made the scan's final write raise: nothing was
    saved and `finished` was never emitted, so no later scan could start (confirmed by Pryme; every
    scan now finishes, reporting "Scan failed." on an unexpected exception). Full support would store
    such paths as `os.fsencode` bytes, touching every path column. Rare on a drive written from
    Linux; more likely with files copied from old Windows/FAT media.

- [2026-12-29, DONE] Location queries matched other locations' books. The four queries now compare
  the exact prefix (`_UNDER_SQL` in `db.py`), pinned by `tests/test_location_prefix.py`. It was wider
  than the entry says: `LIKE` also ignores ASCII letter case, so removing `/a/Book_1` hid the books of
  `/a/book_1` as well as `/a/BookX1`. The entry as it stood:
  - [2026-11-18] SMALL, not urgent: `db.py`'s path-prefix queries (`restore_books_under_path`,
    `remove_scan_location`, `get_visible_book_paths_under`, and the one at ~line 590) match with
    `path LIKE (prefix + '/%')`. The separator is right, but `_` in `LIKE` matches any single
    character, so a location or folder name containing `_` also matches siblings that differ only at
    that position (`/a/Book_1/%` matches `/a/BookX1/...`). Rare in practice. Fix: `substr(path, 1,
    len) = prefix` or `LIKE ... ESCAPE`. Found while writing the book-identity spec, whose own new SQL
    avoids `LIKE` (spec 4.4).

- [2026-12-29, DONE] Carousel blur after the playing book is removed. The entry as it stood:
  - [2026-09-17] BUG, visual, minor: the no-book carousel's blur shows half-static/half-scrolling
    when the currently-active book is deleted. **Reproduced and fixed 2026-12-28 (`cc228c9`),
    live-checked by Pryme and merged to `main` 2026-12-29.**
    - Repro: Frosty, a multi-file book playing, Stats or Speed open; delete the book's folder. It
      plays on until its next file is needed, then unloads under the open panel.
    - Frozen lower part: `TransportBarBlurOverlay.force_refresh_now` grabbed the old transport-bar
      rect again although the controls had just been hidden, so a picture of the carousel stayed on
      top of it. It now recomputes the rect (at volume 0 the mute icon is still there).
    - Unblurred upper part: the carousel's clip was read while it was off-screen, or part-way in
      when a panel was opening. It is now read again when its slide ends, and no clip is set for a
      panel that is sliding in or out.
    - Folder back while the panel was still open: the book returned, the stale half stayed until the
      panel closed. A panel closed and reopened, or the book played again, was always clean.
    - Overlap with "Garbled backdrop after excluding the playing book from Book Detail" in TODO.md (its
      August cause is still unconfirmed): the same function and the same carousel clip, reached without Book Detail. See the note there.
    - Tests: `tests/test_realapp_carousel_blur.py`.

- [2026-12-28, DONE] Earbud gestures tested by Pryme and merged. The entry as it stood:
  - **[2026-12-28] Earbud gestures: test with the real earbuds, then merge.** Built on
    `feature/earbud-gestures`; checks in TESTING.md, most passed. Still open:
    - tapping with Fabulor minimised, and closing Fabulor (it leaves KDE's media widget);
    - whether the taps arrive in call mode (HFP) and not only in listening mode (A2DP).
    Left for later: title, cover and position in KDE's media widget; a Windows version
    (SystemMediaTransportControls).

- [2026-12-28, DONE] Outdated passages corrected (Pryme's OK). The entry as it stood:
  - [2026-12-28] Outdated or contradictory text found while splitting CLAUDE.md. Moved as it stood, not
    corrected; each point was checked against the code. Pryme decides what to correct.
    - WHATS_BUILT.md, Chapter list overlay: says a click on an embedded M4B uses native
      `chapter = idx`. It uses `Player.activate_chapter_index`, and the rule in CLAUDE.md forbids the
      native way. The most harmful one: following it brings an old freeze back.
    - WHATS_BUILT.md, Wheel zones: chapter slider step `chap_dur × 0.05`; the code has 0.10.
    - WHATS_BUILT.md, Logging: "no call sites yet", "silent". There are well over 100 logging calls.
    - WHATS_BUILT.md, Scanner: 226×344 thumbnails; the code makes 320×480.
    - WHATS_BUILT.md, Book Detail: four tabs; there are five (EQ).
    - WHATS_BUILT.md, Audio tab: describes normalisation; the equalizer replaced it.
    - `.claude/rules/database.md`: `get_visible_book_count()` is quoted without `is_missing = 0`.
    - `.claude/rules/themes.md`: the swatch hover delay is given as 80 ms; it is 150.
    - CLAUDE.md, Files and Responsibilities: seven files are missing (`library/open_check.py`,
      `library/open_retry.py`, `library/relink.py`, `ui/focus_marker.py`, `ui/no_focus_rect_style.py`,
      `ui/ramp_highlight_fade.py`, `ui/rescan_banner.py`).
    - CLAUDE.md, line numbers that moved: `setFixedSize` (app.py:379) and the five `day_start_hour`
      places under Pending / Known Debt.
- [2026-12-28, DECIDED: no] The seeking rules stay in CLAUDE.md (Pryme). The entry as it stood:
  - [2026-12-28] CLAUDE.md could shrink from 111 to about 68 KB: move the player and seeking rules
    (43 KB) to a rule file that loads with `player.py` and `app.py`. Left in place on purpose, because a
    script edit or a multi-file grep doesn't load rule files and these rules guard the riskiest code.
- [2026-12-28, BUILT on `feature/earbud-gestures`] Earbud gestures and media keys. The entry as it stood:
  - **[2026-12-21] Earbud gestures and media keys via MPRIS — feature, not designed.** Pryme asked
    whether earbud gestures (double tap → skip forward, triple tap → rewind) could control Fabulor.
    Answer (from general knowledge of the Linux stack, not tested on this machine): yes, built into
    Fabulor, no separate helper. A grep on 2026-12-21 found no MPRIS, D-Bus or media-key code in
    `src/`. How it works:
    - The earbud's firmware turns taps into Bluetooth AVRCP commands (Play/Pause, Next, Previous,
      sometimes volume). Fabulor never sees "double tap", only the command. Which gesture sends which
      command is the earbud's choice; many models let it be changed in their phone app, and some
      gestures (noise cancelling, voice assistant) never leave the earbud.
    - BlueZ turns AVRCP into media keys, and KDE routes media keys to the player registered over
      MPRIS (`org.mpris.MediaPlayer2.Player` on D-Bus). So Fabulor must register an MPRIS player.
      mpv's own MPRIS support is a separate Lua plugin and isn't active with embedded libmpv.
      PySide6's QtDBus covers it, so no new dependency.
    - Fabulor decides what Next/Previous mean: skip/rewind (the usual audiobook choice), chapter,
      or long skip. Could be a setting.
    - The same work gives KDE's media widget, lock-screen controls, keyboard media keys, and
      title/cover/position shown by the desktop.

    **Settled with Pryme (2026-12-28), next session's task.** Samsung Galaxy Buds; the gestures below
    are from Galaxy Buds Manager's Touchpad page and are the same for either ear:
    - Single tap (play or pause): play/pause.
    - Double tap (next track): skip forward.
    - Triple tap (previous track): rewind.
    - Double tap on the earbud's edge changes the volume by itself; nothing to build.
    - First version: controls only, no cover, title or position for KDE's media widget.
    - Skip and rewind use the regular skip length by default.
    - Settings > Controls has space for a few options (Pryme). Which ones isn't settled; suggested:
      one row for what double and triple tap do, Skip (default) / Long skip / Chapter.

    **First step:** confirm that the three commands reach the desktop over MPRIS.

    **To check before building:** whether AVRCP commands arrive while the earbuds are in call mode
    (HFP) and not only in listening mode (A2DP) — varies by model. Earbud skips should go through
    `handle_forward`/`handle_rewind` so repeated skips build up toward Undo like the buttons and keys
    do. Counting repeated commands inside Fabulor (two quick Nexts meaning something else) would
    delay every single Next, so not planned. A Windows build would need the separate
    SystemMediaTransportControls equivalent.
- [2026-12-28, DONE on branch `docs/split-claude-md`] CLAUDE.md split: 348 KB down to 111 KB. See
  SESSION.md, 2026-12-28 Session 5. The entry as it stood:
  - [2026-12-28] CLAUDE.md is too big: 348 KB, roughly 85-90k tokens, loaded at the start of every
    session (Pryme). Critical Architecture Rules 52%, "What's Built" 19%, the changelog at the end 16%.
    Suggested, not agreed: move text without rewriting it.
    - Changelog: to NOTES.md, keeping only rules not already stated elsewhere.
    - "What's Built": to its own file, read when needed.
    - Rules for one area (player, stats, library, themes, database, panels): to files loaded only when
      that area's code is opened (`.claude/rules/` with `paths:`); test that they load.
    - CLAUDE.md keeps the general rules, how to run the app, and one line per moved rule.
    - Check by script that every line of the old file still exists somewhere.
- [2026-12-28, CLOSED, not a bug] "Listening after a Restart isn't recorded". The entry below assumed
  that Restart plays on by itself. It doesn't: the book comes back paused at 0:00, and pressing Play
  opens a new session. Pryme pointed this out; confirmed in the real app at a real end of book, with
  a single-file and a four-file book.
  - [2026-12-22] BUG, confirmed in code, not yet seen live: listening after a Restart isn't recorded
    until the next pause and play. The Restart branch of `toggle_play_pause` closes the session and
    reloads the book playing (`load_book(start_paused=False)` + `ungate_play`), but nothing on that
    path calls `session_recorder.open()`; the only opens are in the resume branch, the sleep and
    sprint starts, slider release and a forced-play chapter pick. Fix: open the session once the
    restarted book plays. Found by the folder-watch spec review (step 3), not fixed then by request.
    Related, seen in the real-app test driver (2026-12-22), unverified at a real end of book: a
    Restart pressed on a paused book (not at EOF) came back paused, since `load_book(start_paused=
    False)` doesn't clear mpv's pause (Pryme's finding in the step 3 review). Check whether a
    Restart at EOF plays before fixing both together.
- [2026-12-28, FIXED by the book-identity merge `73876ea`] VT missing-file handling. The three entries
  below were left open by mistake. Run in the real app (offscreen, four-file test book):
  - File deleted while the book plays: picked up in 2-3 s; the book plays on without it, the position
    stays at the same place in the audio, and the chapter list drops that chapter. The chapter after
    it opens normally, and the end of the file before it runs on into the next one left.
  - File deleted while the app is closed: the launch scan does the same.
  - Jump to the missing chapter at once after the delete: "Error: File missing!", the book is unloaded
    and marked missing, instead of the old jump to the book's start. The next scan brings it back.
  - Not built from the design: a notice naming the skipped chapter (TODO.md, low priority) and the
    banner with Dismiss and Rescan (no longer needed: the re-read happens by itself).
  - [2026-07-14, confirmed live 2026-09-17] VT missing-file handling — consolidated design, not yet
    implemented. Pryme reproduced the documented gap directly: deleting a file mid-VT-book shows the
    missing-file banner correctly, but navigating TO that chapter resets to the book's start (the
    cross-file jump in `seek_async` commits `_current_vt_index`/`_file_offset` and calls
    `instance.play()` with no `os.path.exists` pre-check — confirmed at player.py:992-1006, unlike
    the same-file branch's existing check at :975); using the chapter list to skip PAST the missing
    chapter works. This matches part 2 of the design below exactly. **This remains the eventual/
    bigger design (load-time check, sticky banner, Dismiss/Rescan) — see the separate INTERIM fix
    entry below for a smaller, immediately-shippable fix to just the corruption/reset symptom,
    worked out in a follow-up conversation the same night.**

  - [2026-09-17] **INTERIM FIX (smaller than the consolidated design above, not a replacement for
    it) — "never load a missing file; always skip forward to the next present one, always notify."**
    Worked out with Pryme specifically because he's "not keen on refusing to play the whole book"
    for what could be an unimportant missing chapter (author's note, biography, end credits), and
    explicitly rejected silent skip-ahead as worse than an alarming-but-honest stop (a listener not
    looking at the screen could miss a whole chapter with no idea it happened). Unifies FOUR distinct
    code paths under one rule — three of them currently uncovered by any existence check at all, and
    the fourth (the same-file case, already shipped) currently does something more drastic
    (whole-book exclusion) than this design calls for:
    1. **Load-time, first VT file missing** (`_resolve_playlist`, `player.py:404-450`) — currently no
       existence check on `db_files[0]['file_path']` before returning it as the file to load.
    2. **Natural end-of-file advance** (`_advance_or_finish`, `player.py:367-390`) — currently no
       existence check on `next_file['file_path']` before `self.instance.play(...)`. The MORE
       common trigger than a deliberate jump (every listener who reaches that point hits it, not
       just someone who clicks ahead) — was nearly designed to "stop at the boundary" instead of
       skip, then unified to match the other three call sites for consistency rather than leaving an
       inconsistent exception; flagged here in case that unification is revisited.
    3. **Deliberate jump onto a missing file** (`seek_async` VT cross-file branch, `player.py:992-
       1007`) — the originally-reported bug. Unlike the other three, this one has a genuine "stay
       put" option: refuse the jump, leave `_current_vt_index`/`_file_offset`/playback state
       completely untouched (per Pryme: "leave playback state as-is" — paused stays paused, playing
       keeps playing from the old position), just show the notice. Does NOT reset to book start.
    4. **Same-file seek onto a missing file** (`seek_async` same-file branch, `player.py:975`,
       ALREADY SHIPPED as of July) — currently routes through `_abandon_seek_missing_file()` →
       `load_failed("File missing.")` → `_mark_book_missing()`, which excludes the WHOLE BOOK from
       the library for one missing file. Explicitly brought into the same "skip forward + notify,
       book stays loaded" rule rather than left as the more drastic pre-existing behavior — confirmed
       with Pryme directly rather than assumed, since it means changing already-shipped behavior.

    **Shared primitive needed:** a `_find_next_present_vt_file(start_idx) -> int | None` walk over
    `_virtual_timeline`, returning the first index at/after `start_idx` whose file passes
    `os.path.exists`, or `None` if nothing from there on exists (book effectively ends at that
    point — needs its own decision on what happens then, not yet worked out).

    **Notice mechanism:** reuse the `load_failed` signal but with a NEW reason string distinct from
    the existing `"File missing."` (which `_on_load_failed` in app.py currently routes to
    `_mark_book_missing` — that routing must NOT fire for this new reason, or it reintroduces the
    exact whole-book exclusion this fix removes). Needs to be a persistent banner naming the skipped
    chapter, not a transient toast — deliberately per Pryme's "never silently skip" requirement.

    **Scope note, said plainly by Pryme:** this is explicitly NOT the fully-designed load-time
    count-and-compare check from part 1 of the consolidated design above ("not keen on" a bigger
    overhaul right now) — this fix never proactively checks for missing files before they're
    actually about to be loaded; it only ensures that whenever the normal playback flow is ABOUT to
    load one, it skips forward instead. A VT book with every file already gone before the user ever
    opens it still behaves however case 1 above resolves (skip forward through the whole book,
    eventually finding nothing — see the shared primitive's own open "what then" question).

    **This touches `seek_async`/`_advance_or_finish`/`_resolve_playlist` — the exact "Seek/position
    tracking — VT+Undo is the known-fragile zone" CLAUDE.md rule.** Four independently-reverted
    attempts in this same zone are already on record. Needs its own investigate-then-plan session,
    not a quick patch, and must be live-verified against VT cross-file seeking, Undo, and the
    existing missing-file live repro (delete a file mid-VT-book) specifically — not just a clean
    unit-test pass — before being considered done. NOT started; design only, worked out via
    conversation, not yet reduced to a concrete implementation plan.
  - [2026-09-17] Pryme's own restated version of the already-designed-but-unimplemented VT
    missing-file handling: count and compare audio files before loading, show a sticky banner on
    discovery, enter no-book mode, offer to rescan-and-rebuild or remove. This matches the existing
    "VT missing-file handling — consolidated design" entry's three parts almost exactly (load-time
    count comparison, sticky banner with Dismiss/Rescan actions, unload-on-discovery) — see that
    entry (VT / seek / progress tracking, and its fuller Pending write-up) rather than duplicating a
    second design here. Logged as a pointer, not a new entry, so the existing design stays the single
    source of truth for this feature.
  - **[2026-07-14, confirmed live 2026-09-17] VT missing-file handling — consolidated design
    (supersedes three earlier, narrower entries from the same night: the cross-file
    chapter-cycling bug, the discovery-timing/banner-permanence gaps, and the original "richer
    design deferred" sketch — all folded into one plan since they turned out to be facets of the
    same design, not separate problems).** Current shipped behavior (same-file missing-file case
    only): unload + `is_missing`, reusing the existing M4B runtime path. Below is the actual intended
    design, decided in conversation but NOT implemented — needs its own session, deliberately kept
    off this branch to avoid sidetracking from the drift-adjacent fixes it exists for.
    **2026-09-17: Pryme reproduced part 2's exact gap live** — deleted a file mid-VT-book; the
    missing-file banner appeared correctly, but navigating directly TO the now-missing chapter
    resets playback to the book's start rather than showing the error, while skipping past it via
    the chapter list works fine. This matches the diagnosis below almost exactly: `seek_async`'s VT
    cross-file branch (`player.py:992-1006`) has no `os.path.exists` check before committing
    `_current_vt_index`/`_file_offset` and calling `instance.play()`, unlike the same-file branch's
    existing check (`player.py:975`).

    **1. Load-time check (closes the M4B/VT discovery-timing asymmetry — mostly decided, one open
    question).** M4B is a single file: if it's missing, the book can't even load, so the failure is
    exposed immediately and unconditionally. VT is a folder of files: today, the book loads fine
    even if a file is already gone, because nothing checks at load time — a missing file is only
    discovered *reactively*, contingent on some later action (Play, Next, a seek/skip) happening to
    target it. This means a VT book can sit in the library for an arbitrary stretch — across
    sessions, across restarts — reporting as a normal, fully playable book while a file is silently
    gone. Decided direction: at load time, compare the file count the book was built/scanned with
    (`book_files` row count in the DB) against the count of matching audio files actually present in
    the folder (not a full per-file `os.path.exists` sweep — a single directory listing/glob + count
    comparison, cheap regardless of file count, unlike hundreds of individual stat calls). **Open
    question, not yet resolved:** is a listdir+count comparison actually fast enough to add zero
    perceptible load-time latency, including on slow/network-mounted storage or very large VT books?
    Needs to be measured against a real large book (Zhivago, 260 files, is the natural test case)
    before trusting it — this is the one piece of the design that's still genuinely open; everything
    else below is decided pending implementation.

    **2. Post-load discovery (file goes missing after the book already loaded/played once) — the
    bug this actually started from.** `seek_async`'s cross-file `else` branch (`player.py`
    ~820-833, `self.instance.play(target_file['file_path'])`) has no existence check and commits
    `_current_vt_index`/`_file_offset` to the target BEFORE confirming it loaded. When the file is
    missing, mpv's ERROR end-file fires, and `_on_end_file`'s ERROR-path reset (already shipped)
    clears seek state but never touches `_current_vt_index`/`_file_offset` — leaving them pointing
    at a file that was never actually loaded. Live-reproduced result: banner shows mpv's own generic
    error text (not "File missing."); Play does nothing; Next/Prev cycle a fixed subset of the
    book's chapters forever, permanently unable to reach the missing file or anything past it; no
    freeze, no crash. Full mechanism, traced step-by-step, in NOTES.md "VT cross-file missing-file
    jump corrupts `_current_vt_index`/`_file_offset` — DIAGNOSED, NOT FIXED" (2026-07-14) — that
    writeup also settles that no rollback/snapshot mechanism is needed: a pre-check
    (`os.path.exists`, same shape as the already-shipped same-file fix) before committing any state
    resolves the "file doesn't exist" case cleanly, since nothing is ever committed to roll back. A
    file that exists but is corrupt/unreadable (passes `os.path.exists`, still fails at
    `instance.play()`) is the one remaining case needing `_on_end_file`'s ERROR path to recognize a
    VT cross-file jump was in flight and route it into the same handling as (3) below, rather than
    leaving `_current_vt_index`/`_file_offset` stranded. Loose thread, not yet reconciled: a second,
    earlier live test (moved a different file, skipped over it, played the first file successfully,
    then some later navigation triggered an unload the user couldn't precisely reconstruct) is very
    likely this exact bug — but was never deliberately re-reproduced against this now-understood
    mechanism, so treat it as likely-explained, not confirmed, until someone runs that exact sequence
    again on purpose.

    **3. What happens on discovery — decided, and deliberately the SMALL version of this design.**
    Explicitly rejected: blocking playback/UI until the user chooses an action. That was floated and
    immediately ruled out — it would mean disabling the overall progress slider, the chapter slider,
    every transport button, and the chapter list, which is a large, risky surface for what looks
    like a small edge case, and isn't worth the blast radius. **Decided instead: unload the book
    immediately** (reusing the exact same `_mark_book_missing` → `_on_book_removed` path already
    shipped tonight — nothing new needed here), **and show a sticky banner with two actions: Dismiss
    (= exclude — closing the banner without choosing Rescan is equivalent to accepting the
    exclusion) and Rescan.** Banner must not auto-hide, needs a real close button, and — restart
    behavior carried over from the earlier draft of this entry — should never reappear at app start
    just because the book is already excluded; the book should simply already be excluded (via the
    self-healing `is_missing` flag) and the app comes up in its normal state, silently. **Rescan
    means: re-scan just that book's folder** (not a full naming-pattern-style rebuild, not
    timeline-renumbering) — missing files stay missing, but the rest of the book plays normally
    around the gap; this reuses the scanner's existing per-folder rescan machinery rather than
    building something new. **Cover-art flash concern, already raised and already answered:** the
    user doesn't want the excluded/reloaded book's cover art visibly popping in the main UI while
    this resolves — same reasoning as why the existing library-panel slide already hides book-switch
    transitions from view. The intended fix (matching an existing app pattern, not a new one) is to
    route the Rescan-and-reload through the library panel slide, the same way a normal book switch
    already avoids showing intermediate cover-art states in the open.

    **Net effect of this design vs. today's shipped behavior:** (1) closes the "sits broken
    indefinitely" discovery gap for the common case (missing before the book is ever loaded); (2)
    fixes the specific cycling/stuck-book corruption for the case a file goes missing after load;
    (3) gives the user a real choice (exclude vs. rescan-and-keep-playing-around-the-gap) instead of
    today's unconditional silent exclusion, without taking on the blocked-UI design that was
    considered and rejected as disproportionate risk for the size of the problem.
- [2026-12-28, CLOSED] `fix/panel-click-races` merged into `main` as `b7e3d9d` (`--no-ff`), after
  Pryme's live test of the checks in TESTING.md ("Clicks while a panel slides") passed. It closes the
  two entries that follow.
- [2026-12-28, FIXED, `b6892f7`] Transport-bar blur got visibly stuck in the background: likely cause
  found and fixed.
  - [2026-12-28] **A likely match, not a proven one, for the September report below.** Cause: a second
    click while Book Detail slides out over Stats or Tags closes that panel too, and its close clears
    the blur. When Book Detail's slide ended, `_resume_blur_after_book_detail` checked only
    `panel.isVisible()`, still True for a panel sliding out, and blurred it again. Nothing was left
    to clear it. Reproduced on `c5b38ec` with play/pause, a click on the cover and a click beside the
    panel: over Stats at 20-280 ms into the slide, over Tags from 120 ms (its slide is shorter).
    - The same sequence is in Pryme's own log, 2026-12-26: Book Detail starts closing at
      01:41:36.964, Stats at 37.280, the blur is re-armed for Stats at 37.304, Stats is gone at
      37.574. The blur stayed until Settings opened at 01:42:41. That fits what Pryme remembers of
      that night (a panel had just closed, a second click by mistake). It was the only such case in
      the logs kept (2026-12-25 to 28).
    - What doesn't fit September: Pryme remembers a RIGHT click then, on the way to Settings or the
      Library. A right click during this slide does nothing. No log from that day is left.
    - Fixed: a panel on its way out gets no blur back. `BLUR-WITHOUT-PANEL` in `TRIPWIRES.txt`
      records and clears any other route.
  - [2026-12-28] The harness asked for below exists: `tests/test_realapp_click_races.py` (right clicks
    while each panel slides in; cover, beside, right click and Space while each slides out, and
    from the very start of both slides; Book Detail over Stats and Tags; Settings tabs).
  - Original entry:
  - [2026-09-23] Pryme's own report, verbatim: "I was trying to open Settings or the Library, my
    finger slipped and I pressed right click too fast by mistake. Blur got stuck in the background. I
    can't reproduce it again as I don't know how it happened exactly. A race for sure." Screenshot
    showed the transport bar/cover area frozen with an old blurred frame composited behind the live
    UI, inconsistent with the panel actually open at the time. Surfaced during the same session as the
    general-sluggishness investigation (see the entry below) but is a DIFFERENT kind of symptom — a
    genuine stuck/stale visual state, not felt jank — and is being tracked separately rather than
    folded into that inconclusive investigation.
    - **Not something to chase by reading code and guessing.** Per CLAUDE.md's own standing rule
      ("never substitute a plausible explanation for a checked one") and this exact file's history
      with `transport_bar_blur.py` (a documented, previously-fragile area — see the "Hover-flicker"/
      grab-feedback-loop entries already in NOTES.md), a fix attempted without first reproducing the
      actual mechanism would be exactly the kind of unverified patch this codebase has been burned by
      before. Pryme's own framing: log it, don't attempt a fix without knowing the mechanism.
    - **The actual TODO item: build a synthetic rapid-click stress harness**, not a fix. Needs a
      script (or an in-app diagnostic mode) that fires rapid right-click/panel-open events at
      load-boundary moments — right before, during, and right after a panel's slide animation starts/
      finishes, right before/after `frost_panel_backdrop`'s one-shot grab fires, right at a book-switch
      boundary — specifically trying to catch a race between two panel-open requests or a grab firing
      against a half-torn-down panel state. `is_overlay_open_or_committed()` (`panels.py`) is
      supposed to prevent exactly this class of double-open race (see CLAUDE.md's "DO NOT add an
      overlay-open path that skips `is_overlay_open_or_committed()`" rule) — if a real repro is found,
      check whether it's a gap in that gate specifically, or something in `transport_bar_blur.py`'s
      own hide/show/grab sequence racing against a panel teardown that the gate doesn't cover.
    - No repro yet. Do not schedule fix work until one exists. (Superseded 2026-12-28, see above.)

- [2026-12-28, FIXED, `b6255b6`] The Speed button with Sprint open breaks
  every panel until a restart. Sprint is in the table, and the close flow is looked up before
  anything is committed. Tested from all seven panels.
  - [2026-12-28] Found by reading, then confirmed in the real app (offscreen): `switch_to_speed_panel`
    (`ui/panels.py`) has no `"sprint"` entry in its `closer` table, so the click raises
    `KeyError('sprint')` after `_pending_panel_open` was set to `"speed"`. Nothing clears that, so
    `is_overlay_open_or_committed()` stays True and no panel opens again. Older than the click-race
    fixes. Likely fix: add `"sprint": self._close_sprint_flow`; a test over every `_CLOSE_ANIMS` key
    would have caught it.

- [2026-12-28, CLOSED] `feature/book-identity` merged into `main` as `73876ea` (`--no-ff`; the
  state before it is tagged `pre-book-identity`), after Pryme's final live test passed. The merge
  entry and the three live-check entries (round I item 1, rounds J and K, the seven fixes of
  2026-12-24) follow.
  - [2026-12-25] **Merge `feature/book-identity` into `main`: prepared, not done.** Report:
    `review/Report_261225_merge_to_main.md` (release notes, every data change, trials on copies
    of the library, going back to `main`, the trial merge). Pryme's call after the live checks
    below; `--no-ff` or fast-forward both work. After going back to `main` and returning, a Full
    scan is needed to restore three multi-file titles `main` rewrites (report section 4).
  - [2026-12-25] Round I item 1, a re-read during an inline edit (`94c401f`): live-check Esc
    (header shows the file's new title), saving another field (file's change kept, book locked,
    no notice), and saving the same field the file changed (your text, notice with the file's
    value).
  - [2026-12-25] **Round J, the book-folder watch** (`review/Report_261225_book_watch.md`): every
    book folder is watched (inotify); a changed book is re-read within about 2.5-3 s whatever is
    on screen (tested to 5000 books, passes off). Live-check: retag a book in Fabricator with
    Book Detail open on it (unlocked, then locked: the notice), with the Library open, and with
    everything closed; and that slides look as before. The passes (round H, `f5f8e01`) stay as
    the safety net, now at 5 x their checking time. Round K (2026-12-26, report section 8) adds:
    save twice 0.5-2 s apart with everything closed, and retag then replace the cover 1-1.5 s
    later; both should land within about 4 s.
  - [2026-12-24] Seven fixes from Pryme's live checks are pushed but not yet live-tested (see
    SESSION.md 2026-12-24 Session 1): Rescan right after an edit says "1 changed"; Book Detail
    shows re-reads and keeps its cover; a replaced cover reaches
    the Library closed, open and after a Full scan; the loaded book's row waits for the pointer;
    the "Cancel scan" tooltip stays above the banner through a Full scan (checked offscreen
    only).
- [2026-12-25, CLOSED] Fixed on `feature/book-identity` (`e459964`, 2026-12-24): a changed cover
  reaches the Library closed, open and after a Full scan. Original entry follows.
  - [2026-09-17, SEQUENCED behind the ID refactor 2026-09-18] POSSIBLE BUG, needs repro: changing a
  book's cover image file outside the app is not reflected in the library after a rescan — only
  after a full app restart. Suggests the cover cache (`_cover_cache`/`_sized_cover_cache`, see
  CLAUDE.md's cover-caching rules) isn't being invalidated on a rescan-detected cover change, only
  ever read fresh at process start. Needs a live repro (change a cover file, rescan, observe) before
  diagnosing further. **Deliberately deferred until after the content-hash book-identity refactor
  (see the folder-move item below) lands, Pryme's own call, 2026-09-18: the cache is keyed by
  `book_id`, and any fix here needs to reliably tell "same book, cover file changed" apart from
  "different book, coincidentally same path" — exactly the identity ambiguity the ID refactor
  exists to resolve. Fixing this first risks either a narrow patch that gets thrown away once the
  refactor lands, or accidentally reinforcing more path-keyed logic that then has to be unwound.**
- [2026-12-25, CLOSED] Done on `feature/book-identity`: moved folders are relinked to their row
  (spec built, live-tested 2026-12-22); merge report `review/Report_261225_merge_to_main.md`.
  Original entry follows.
  - [2026-09-17, ESCALATED to BLOCKING 2026-09-18, IN PROGRESS 2026-11-18 on `feature/book-identity`]
  **Design: [review/Spec_261118_book_identity.md](review/Spec_261118_book_identity.md).** Correction
  from the 2026-11-18 repro: history is not deleted but detached onto the old, now-hidden row; the
  fix keeps the integer `books.id` and relinks the row's path instead of content-hash re-keying.
  Original entry: BUG: moving a book's folder to a different path is
  not picked up by the scanner — the book has to be manually deleted from the library and rescanned
  from the new location. **Confirmed live by Pryme (2026-09-18): tags and listening sessions do NOT
  survive that manual delete-and-rescan — real data loss on an ordinary user action (reorganizing
  folders), not just an inconvenience.** Planned fix direction (Pryme's own call, 2026-09-18): move
  the library's identity model from path-keyed to an ID based on a content hash, so a book is
  recognized as the same book after a folder move/rename regardless of its current path. This is a
  large refactor — path is currently the identity key threaded through `books`/`book_tags`/
  `listening_sessions`/`book_events`/`book_covers`/`book_files`, the scanner's `known_paths` dedup,
  every soft-delete flag (`is_deleted`/`is_excluded`/`is_missing`), and the stats queries' `book_id`
  vs. `book_path` dual-write pattern (see CLAUDE.md's "DO NOT join `book_events` directly..." and
  the soft-delete-flags section) — touches most of `db.py` and `library/scanner.py`. Needs its own
  dedicated design/implementation session, not a quick patch. **Reminder for whoever picks this up:
  the "cover image changed outside the app" item directly above this one was deliberately sequenced
  to follow this refactor rather than being fixed independently — once book identity survives a
  path change, revisit that item as a natural, much simpler follow-up.** **Also read the
  2026-10-20 entry directly below before designing the ID:** it is the inverse of this bug, and
  it constrains what the content hash may cover. **The refactor must also produce the per-book
  freshness check ("has this book's content changed?"), not only identity** — the change-aware
  scan entry below depends on it and should not grow its own.
- [2026-12-25, CLOSED] Addressed on `feature/book-identity`: changed books are found by fingerprint
  and re-read; a locked field keeps its value and shows the file's as a notice. Original entry
  follows.
  - [2026-10-20, DOCUMENT ONLY — no fix until the identity design is settled, Pryme's call] BUG:
  metadata changed inside an M4B outside the app is not always picked up. Pryme's live case: he
  recreated several M4Bs with a corrected narrator tag, folder and file names unchanged. Deleted the
  old folders, rescanned, put the new folders (same names) back — the app still showed the old
  narrator. Pryme's read: the DB already holds that folder path's metadata and doesn't care what's
  inside the files. **This is the inverse of the folder-move bug above, and the same root:** path is
  identity, so moved content looks like a new book (history lost), and changed content at an
  unchanged path looks like the same, unchanged book (new metadata ignored).
  - **Verified in code (2026-10-20, read only, no repro run):** a non-force scan skips every path
    already in the DB, whatever its flags (`scanner.py:121`, `known_paths` from the unfenced
    `get_all_book_paths()`) — tags are never re-read for a known path. Adding a scan location runs
    a NON-force scan (`library_controller.py:89`/`:124`); only the Rescan button forces
    (`:134`/`:136`). A forced rescan does re-read tags, but the upsert keeps the old narrator when
    `narrator_locked` is set (any earlier in-app edit of that field locks it) or when the new tag is
    empty (`COALESCE(NULLIF(excluded.narrator, ''), books.narrator)`, `db.py:355`/`:377`; title/
    author/year have the same lock guard).
  - **Not verified:** which kind of scan Pryme's sequence actually ran at each step, whether those
    books had a locked narrator, and whether the edited tag is one the scanner's narrator priority
    chain reads at all. Any of the three alone would explain it; a repro with the log open would
    tell them apart.
  - Same cache question as the cover item above: even when the DB row does update, check whether
    anything already in memory (library model, Book Detail) shows the stale value until restart.
  - **Design input for the identity refactor:** a content hash fixes the folder move only if it
    survives the edits a user legitimately makes. If the hash covers the whole file, re-tagging or
    re-muxing an M4B changes it and the book would read as NEW — losing its history the same way a
    folder move does today. So the refactor has to answer two questions, not one: "is this the same
    book?" (identity — needs something stable across moves AND re-tags) and "has this book's content
    changed?" (freshness — e.g. file size + mtime per file, to decide when to re-read tags without a
    full forced rescan). It also has to decide what a re-read does to locked fields: today a lock
    silently wins over the file, which is right for a user's in-app edit but wrong if the user
    fixed the tag in the file on purpose. The scan-design discussion that started here now has its
    own entry below ("Change-aware scanning + a Full scan affordance").
- [2026-12-25, CLOSED] Built on `feature/book-identity` (failed-open retry, launch small scan,
  folder watcher, 2026-12-22/23). Original entry follows.
  - [2026-12-22, DEPENDS ON the identity refactor] Notice moved book folders without a Rescan: a
  failed-open retry, a small scan at launch, then a watch on the scan locations.
  **Design: [review/Spec_261222_folder_watch.md](review/Spec_261222_folder_watch.md)** (revised
  after review the same day). Why: a relink only happens at a scan, so renaming the playing book's
  folder without a Rescan fails at its next file open (Doctor Zhivago at a VT boundary, The God
  Engines on a long MP3 seek, live 2026-12-22), and a moved last-played book needs Rescan +
  relaunch. Scope (Pryme): watch the location paths only, not inside book folders (Qt's directory
  watch doesn't see tag edits). Order: write `content_sig` at extraction (no backfill), split
  `run_scan`, failed-open retry + "let it play" for a deleted playing book (also on Rescan), launch
  small scan with last-book restore, then the watcher. Blocked on Pryme's live check that a deleted
  file keeps playing through the FUSE NTFS mount (before the retry step). Replaces the earlier
  "folder watch ditched" decision (CLAUDE_CHAT_INDEX.md).
- [2026-12-25, CLOSED] Fixed on `feature/book-identity` (`9eb9936`, 2026-12-23): `book_files` is
  written in the scan's transaction and a book down to one file loses its stale rows. Original entry
  follows.
  - [2026-12-22] Low priority, not a playback bug: stale `book_files` rows. They are rewritten only
  when a folder still has more than one audio file (`scanner.py`, `len(audio_files) > 1 and
  book_files`), so a two-file book reduced to one keeps a row for the lost file (and a multi-file
  book whose files all lose their duration keeps stale rows). Playback is unaffected:
  `_resolve_playlist` returns a lone audio file before reading `book_files` (Pryme checked a two-file
  book reduced to one). Fix when convenient: delete the book's rows when the extraction produces
  none.
- [2026-12-25, CLOSED] Built on `feature/book-identity` (2026-12-23/24): change-aware Rescan, Full
  scan link and right-click, launch and visible-book checks, the locked-field notice. Original entry
  follows.
  - [2026-10-20, DEPENDS ON the identity refactor above — kept separate on purpose] Change-aware
  scanning + a "Full scan" affordance. Not a release blocker on its own (speed/UX, no data loss),
  but it builds on the freshness check the refactor must produce, so design the two in the same
  session and ship them as two steps: identity + freshness first, then this. Split rather than
  merged into the Blocking item so Blocking reflects only the data-loss risk, and so the
  refactor (already most of `db.py` + the scanner, in a regression-prone area) doesn't also
  carry UI work.
  **The problem (Pryme, 2026-10-20 — open, not decided).** Pryme's problem with
  today's scanner: the Rescan button re-extracts EVERY book, so a 3000-book library waits for
  3000+1 to add one book — but scanning only new folders isn't right either, since a user may
  genuinely want everything re-read. Two buttons (soft "changes only" + full) were considered and
  disliked: overkill for a regular user, who won't know which does what. A startup soft-scan
  existed earlier and was removed — it hitched the flow animation, and it was never a real
  answer anyway (changes made while the app stays open went unseen until a manual scan).
  **Claude's proposal (unmeasured):** one Scan button that is change-aware. Every scan already
  walks every folder (Phase 1, a directory listing); the cost is Phase 2, which opens every audio
  file (mutagen, cover extraction, thumbnails). With a per-book freshness fingerprint stored at
  extraction time (file list + size + mtime per file), Phase 2 runs only for new folders and
  folders whose fingerprint changed; missing-folder detection (a set difference, cheap) runs on
  every scan instead of force-only. That makes the one button both fast and correct, so the user
  never has to choose. A full re-read stays available as a repair tool, not a peer of Scan — e.g.
  a "Full scan" (name and placement settled below — the "Rebuild library" wording first floated
  here was rejected), somewhere out of the everyday path. Must be
  measured at 3000-5000 books (CLAUDE.md scale rule) before trusting "the walk is cheap" —
  especially on a USB drive or network mount, where per-folder listing is not free. Caveat the
  fingerprint can't see: a tag edited in place with mtime preserved (some taggers can do this);
  the repair tool covers that.
  - **Full-scan affordance (Pryme + Claude, 2026-10-20 — direction agreed, details open).** The
    Library settings tab has no room for another row (confirmed by Pryme's screenshot — the tab is
    full down to the Excluded Books section). Agreed shape: **two ways in, one for those in the
    know.** (1) Discoverable: after every scan, the status banner (the "Library updated: N books."
    strip) reports what changed — e.g. "2 added · 1 removed" — and offers a differently styled
    "Full scan" call to action on its right. It shows after a no-change scan too, which is exactly
    when someone expected a change and didn't get one. Precedent: the banner already carries an
    inline action (the EOF revert button). (2) Direct: right-click on Rescan opens a one-item
    "Full scan" menu — hidden, but fine as a shortcut once the banner path exists, and it covers
    wanting a full scan without sitting through the quick one first. Rejected: a split-button
    sliver on Rescan (cramped in a 300px row, and puts a slow rare action one mis-click from the
    everyday one); a hover popup (Pryme isn't a fan).
    - **Naming:** NOT "Rebuild library" (implies starting over, i.e. excluded books coming back)
      and NOT "Re-read all books" (in an audiobook app it reads as telling the listener to
      re-listen — Pryme's catch). Working name: "Full scan".
    - **Excluded books stay excluded** under a full scan — Pryme's call, and it's what today's
      forced Rescan already does (`is_excluded` is sticky through upserts; only the Excluded Books
      popup restores). Full scan = today's forced Rescan semantics, nothing more.
    - **Unchecked:** whether the banner fits a counts message plus an action at 300px wide, and
      how long it stays visible after a scan. Pryme still weighing whether the two-step banner
      path is too cumbersome.
    - **SUPERSEDED 2026-11-18 (Pryme):** no Full scan button on the post-scan banner (running a
      quick scan first to reach it is odd). Right-click on Rescan runs a Full scan directly, no
      menu. Discoverability: a one-time hint popup explaining the right-click, with a Dismiss link;
      once dismissed it never shows again. The banner may still report counts. Not designed
      further yet.
  - **Fingerprint checks at the moments that matter (Pryme, 2026-12-22).** Moved here from the
    folder-watch spec when watching inside book folders was dropped (Qt's directory watch doesn't
    see tag edits). Compare a book's `content_sig` with its folder and re-read it only if it
    changed: when Book Detail opens or the book loads (one folder, off the main thread), and on
    Rescan for the whole library. Catches edits made while Fabulor was closed too. Gap: the
    Library list can show an old title or cover until one of those runs. A background check at
    launch only if measured cheap on the real drive.
    - **Measured and planned 2026-12-23** (`review/Report_261223_fingerprint_check_cost.md`,
      `review/Plan_261223_change_aware_rescan.md`): checking all 474
      folders takes 0.16 s warm on Pryme's drive, 0.504 s cold, and 0.3 s for 5000 synthetic
      books. Approved with changes 2026-12-23; steps 1-5 and 7 built, step 6 (the locked-field
      notice) is its own round. Plan: a launch-time check of every book on its
      own thread outside the scanner (replaces the one-day `compare_recent`), Rescan as the same
      check plus new and missing books with counts, right-click for a Full scan, `"!"`-marked
      fingerprints for unreadable books, a second time-shift-proof fingerprint for FAT/exFAT, the
      loaded book's labels and cover updated after a re-read, and the locked-field notice.
  - **A changed file tag vs a locked field (Pryme, 2026-12-22; record only, don't build yet).** The
    lock wins. Book Detail shows the file's value with a one-click accept, but only when that value
    has changed since it was last read, not whenever it differs from the locked one. Needs the
    last-read file value stored per field. Accept takes the file's value and removes the lock.
    Dismiss hides the notice until the file's value changes again.
- [2026-12-24, DONE 2026-12-25] **Connected in round H (`f5f8e01`)**: the slide cost was the
  pause missing the blur plus the main-thread pass setup; both fixed, and the third frame run
  found slides and blurs within the normal variation (report section "Third run").
  Previously: **The passes over what is visible are built but not connected** (round F
  item 2, re-measured in round G): `review/Report_261224_change_check_frame_gaps.md`. The
  first run's 392 ms switch slowdown was a probe artefact. The second run, after the checker
  was made to pause the moment an animation or load starts, finds book switches unaffected
  but panel slides worse when the passes run as the app would start them: median worst gap
  +10-15 ms, gap p95 +1.6-3.1 ms, outside the control variation. Lead, half measured:
  view_changed() starts a pass on the main thread as a slide-in ends (about 8 ms at 474
  books: 1.6 ms fetching rows, 6 ms building items, mostly finding each row's location;
  about 80 ms at 5000). Options to weigh: build the items off the main thread, or start the
  pass a moment after the slide-in instead of at its end. The connection is local branch
  `book-identity-passes-connection-2` (not pushed; `tools/change_check_frame_probe.sh`
  re-measures it). Meanwhile Book Detail doesn't update while it stays open.
- [2026-12-22, DONE 2026-12-22] **Rebuild fabulorenv on the system Python.** Done as planned below;
  step 5's checks passed (SQLite 3.55.0, the app and the full suite with no `LD_PRELOAD` or stub),
  and Pryme's live run passed, `fabulorentr` included. CLAUDE.md's TEMPORARY section is gone and its
  libcaca paragraph corrected; the real-app tests no longer retry. `fabulorenv-conda/` kept for a
  week (reminder in TODO.md). Why: the conda Python loads SQLite 3.51.0, whose
  WAL lock-order deadlock (CLAUDE.md "TEMPORARY" section) hit 1 in 6 real-app test launches on
  2026-12-22; step 4's launch scan adds background database work to every launch. The system
  Python 3.13.18 has SQLite 3.55.0.
  - **What changes:**
    1. Move the old venv aside, don't delete it: `mv fabulorenv fabulorenv-conda`.
    2. `/usr/bin/python3.13 -m venv fabulorenv`.
    3. Fix `requirements.txt` line 1 first: it is `-e git+ssh://…/fabulor.git@954a3fe…`, an old
       commit; use `-e .` (pyproject.toml exists). Then `pip install -r requirements.txt -r
       requirements-dev.txt`. Pin what is unpinned to what runs today (old venv, 2026-12-22):
       pillow 12.2.0, platformdirs 4.9.4; the rest is pinned (PySide6/Addons/Essentials and
       shiboken6 6.11.0, python-mpv 1.0.8, mutagen 1.47.0, pytest 9.1.0). The old venv also has
       a separate `mpv==1.0.8` package, which provides the same `mpv.py` as python-mpv: don't
       carry it over.
    4. No `lib/stub` shim and no `LD_LIBRARY_PATH` line in `bin/activate` (a fresh venv has neither).
    5. Verify: `python -c "import sqlite3; print(sqlite3.sqlite_version)"` shows 3.55.0;
       `python main.py` starts with no `LD_PRELOAD`; `pytest tests/ -q` with no `LD_PRELOAD`,
       real-app tests included; then Pryme's live run.
    6. Docs: remove CLAUDE.md's "TEMPORARY: fabulorenv Python is conda-shadowed" section, rewrite
       the libcaca paragraph in "Running the app" (below), and drop the real-app tests' retry on
       the SQLite deadlock signature so a stall fails loudly. Pryme's `fabulorentr` shell
       function (outside the repo) should lose any `LD_PRELOAD`.
  - **How to go back:** `rm -rf fabulorenv && mv fabulorenv-conda fabulorenv`. Nothing else is
    tied to the venv: the library DB, settings and caches live in `~/.local`/`~/.config`.
  - **The two workarounds, checked 2026-12-22** by loading libmpv with `ctypes` in a clean
    environment (`env -i`): the conda Python fails without `LD_PRELOAD` (conda's libstdc++ lacks
    GLIBCXX_3.4.36 for `/lib64/libopenal.so.1`) and, with it, still fails on libcaca's
    `_nc_curscr` (conda ships its own `libncursesw`, the likely shadow). The system Python
    3.13.18 loads libmpv with neither. So both look like conda artifacts, and CLAUDE.md's
    attribution of the libcaca failure to a broken *system* package pair looks wrong. Checked at
    the libmpv-load level only; the app launch and test suite in step 5 settle it.
- **[2026-09-17, FIXED 2026-11-09] Restart button has jagged edges.** Pryme: it looked off next to
  the other transport buttons, worst with a black icon. Cause: `restart.svg` is an auto-traced path
  (715-unit viewBox) with an outline stroke over its fill (8.1 units, about 0.54px at button size),
  which softened and unevenly thickened the edge; the other icons are plain fills on the 48x33 grid.
  Fixed (`26aa86e`) by halving the stroke to 4: removing it left the ring too thin beside pause, and
  thicker strokes (12-32) went the wrong way. A hand-drawn arc-and-triangle redraw was rejected (the
  ring had to shrink to fit the head). Remaining roughness in black is very likely Qt's sRGB edge
  blending on the only curved transport icon at maximum contrast. A restart-only gamma correction
  of the edge alpha (`1 - (1 - a)^(1/2.2)` for dark colors) was tried live with strokes 4, 8.1 and
  12 and dropped as needless complexity.

- **[2026-09-17, SETTLED 2026-10-30] Bare cells for an active longest streak.** Settled in the
  2026-10-30 streak grid rework (`b1dfcab`, `45cf2ab`), archived here 2026-11-09 by Pryme. The
  rework kept a single longest-run look: every longest-run cell gets the deep
  `longest_streak_cell` fill and the `longest_streak_outline` border whether or not the run is
  ongoing (`StreakGrid.paintEvent`). Entry as it stood:
  [2026-09-17] If the longest streak is also the currently-active streak, remove the outline and
    show the cells bare (today the longest run always gets a border via `longest_streak_outline`,
    computed in `StreakGrid._compute_longest_run`/rendered around `stats_panel.py:3645`, regardless of
    whether it's still ongoing) — feature, visual, minor, not decided. Would need a way to tell
    "longest run" and "currently active run" apart in that rendering path, which doesn't exist today.

- **[2026-07-01, CLOSED 2026-11-09] Book Detail panel slide-in feels less smooth from Library than
  from Stats.** Closed by Pryme: superseded by the better-evidenced "Book Detail slide
  paint-suppression" thread and the 2026-09-25 occlusion-guard fix. Entry as it stood:
  User observation, unconfirmed and not yet investigated: right-clicking a book row in the Library
  panel to open Book Detail feels janky compared to clicking a book row in the Stats panel to open
  the same panel — same target panel (`open_book_detail` → `_start_book_detail_entry`,
  `panels.py:578`), so if real, the difference is in what's already on-screen underneath, not the
  panel itself. One structural note found while checking: `_start_book_detail_entry` does NOT touch
  `blur_animation` at all (every other `_start_*_entry` — library/settings/speed/stats/sleep/tags —
  starts/stops it), so whatever blur state the currently-open panel left in place just carries over
  unchanged; unclear if that's relevant. User also flagged this may just be "noticing now because
  I'm paying attention" rather than a real regression — needs a clean side-by-side comparison
  before concluding anything. Do not conflate with the sidebar-bleed-through investigation
  (NOTES.md, same date) — confirmed structurally unrelated: Book Detail never routes through
  `_on_sidebar_closed_for_panel` (no sidebar trigger button opens it; it's reached only from
  library rows, stats rows, and tag chips), so that fix does not touch this path at all.

- **[2026-07-28, CLOSED 2026-11-09] Three-state panel background — click lag.** Pryme confirms
  the lag is fixed; the ~140ms skip-hidden-panels residual below was not pursued. Entry as it
  stood: SHIPPED and confirmed working (`3132be7`): three-state panel background —
  Transparent | Frosty glass | Opaque.** Design notes below are kept as reference, not as an
  unstarted plan — the feature is live and the user has confirmed it works.
  **Perceptible lag when clicking an option — investigated and partially fixed.** `149c647`
  (2026-08-02, "perf: scope the backdrop-mode restyle to the surfaces that read the panel alpha")
  measured the lag directly (~1040ms) and cut it to ~555ms by scoping the restyle to only the
  surfaces that actually read `panel_opacity_hover`/the backdrop mode, rather than a full restyle
  pass. A further residual (~140ms, achievable by also skipping hidden panels) was deliberately
  not bundled into that fix — that residual is the only part of this item still open.

  **Original design notes, kept for reference:** smaller than it first looks, because the opacity
  machinery already exists. **What was already there** (found 2026-07-28 after the user pointed at
  `tab_hover_opacity`, renamed 2026-09-09 from `settings_tab_hover_opacity`): `panel_opacity_hover`
  is a per-theme float (0.88-0.95 across the
  theme set, every theme sets one) and the panel background is ALREADY painted as
  `rgba(bg_main, panel_opacity_hover)` — `themes.py:3458` in `get_settings_stylesheet`, with a
  second consumer around `:3724`. So the three states are mostly a matter of choosing the alpha and
  whether the blur runs:
    Opaque        -> force alpha 1.0 (probably a one-line override at the stylesheet site)
    Frosty glass  -> today's blur + the theme's own `panel_opacity_hover`
    Transparent   -> no blur + the theme's own `panel_opacity_hover`
  The per-theme values stay as the Transparent/Frosty look; only Opaque overrides them.
  Open questions noted at the time, status against the shipped implementation not rechecked:
  (a) whether stats/tags/book-detail panels use this same rule or paint their own backgrounds —
  only the settings/speed/sleep group was traced; (b) whether Opaque should skip the blur work
  entirely. If the panel is fully opaque the blur behind it cannot be seen, which is exactly what
  `_panel_hides_everything` (`transport_bar_blur.py`) already exploits for the Timeline tab —
  reusing it would make Opaque CHEAPER than the other two rather than equal cost.
  **The widening that remains:** confirmed in `config.py` — `blur_enabled` has been fully migrated
  to the three-state `panel_backdrop` key; the old boolean is kept only as a one-time
  backward-compatibility read on upgrade, not as the live setting.

- **[2026-11-09, DONE] Load a book from Book Detail in Stats/Tags (play button).** Built as a
  hover-revealed disc over the header cover (`963aa0f`), following the fix shape below
  (`BookSwitchState.waits_for_panels`, `MainWindow._on_panels_cleared_for_switch`); live-checked
  by Pryme. The analysis as logged 2026-11-02: Today the
  only way to load a book is clicking it in the Library. Useful from Stats and Tags (browsing a tag,
  wanting to load a book means going back to the Library); not worth it in the Library context,
  where the row itself is right there. Pryme is undecided; this records the cost so it isn't
  re-derived.
  - **Why it isn't free:** the book-switch pipeline assumes Library's slide-out.
    `_on_book_selected_from_library` arms the deadzone (`_switch.begin`) and calls
    `hide_all_panels()`; only `PanelManager._on_library_hidden` then calls
    `_switch.library_revealed()`, `player.ungate_play()`, drains `file_ready_deferred` /
    `chaps_deferred`, or runs `_apply_pending_cover_theme()`. `_on_file_ready` and
    `_on_file_loaded_populate_chapters` defer on `library_panel._is_animating` alone.
  - **Reusing it as-is from Stats/Tags would:** never start playback (play held in `_held_play`);
    never end the deadzone (position saving off for the session, silent progress loss); run
    `_on_file_ready` and the flow animation during the Stats/Tags slide (jank); skip the pending
    cover theme.
  - **Fix shape:** move those duties into one "player uncovered" hook, fired when the last covering
    panel finishes sliding out (predicate re-check, the `call_when_panels_settled` shape, not a
    `finished` signal), and make the defer check "any covering panel animating". Roughly 50-100
    lines plus tests on the state machine. Book-switch state is the CLAUDE.md fragile zone: verify
    VT, VT cross-file seeks and Undo first, then a switch from each context. The dual slide (Book
    Detail right, the other panel left) already exists via the title-bar click; just confirm the
    hook fires after the later of the two.
  - **Side questions:** hide the button for archived books (Stats shows excluded/deleted/missing
    ones; `_ghost_label` already marks them); the currently playing book (existing early return
    just closes panels, or hide the button); focus release from both panels; the Stats refresh
    racing the outgoing `session_recorder.close()` write (probably harmless, unchecked).
  - **Side benefit:** any later load path (e.g. from Stats' Recently finished) gets the same
    handling for free.

- **[2026-11-02, FIXED] Mute/unmute: abrupt cut, spam, and ghosting during a theme fade.** Closes
  two entries. (1) 2026-06-23 "Slider→muted-icon transition is abrupt": `8295de7` animates both
  ways (mute drains the fill then fades the empty bar out before the icon; unmute fades the empty
  bar in then grows the fill), the audio follows the fill, and clicks are ignored mid-transition
  (`ClickSlider.input_gate`). Pryme chose the drain over the floated two-sided wipe. (2) 2026-10-30
  "Mute/unmute during a theme fade ghosts": `501e3d0` reverses a moving fill by direction and snaps
  the bar to full on every reversal (spamming `m` shows a solid bar), and defers theme rotation past
  a transition; `997eef6` punches `vol_stack` out of the fade overlay with `_CrossfadeBacking`
  behind it (real old/new background grabs mixed at the overlay's opacity, so no box on gradient
  themes), and makes the deferred panel restyle wait for a transition (it froze a fill for 173ms).
  The cut-to-final-look branches and a flat-color backing were tried and replaced on the way.
  Accepted: the muted icon and sleep/sprint text snap to the new theme's colors ("barely
  noticeable"). Live-checked by Pryme; log clean (34 flows, worst gap 17.8ms).

- **[2026-10-30, FIXED] Excluded Books popup didn't match the folder list above it.** Logged
  2026-06-27 as a corner-radius mismatch (the selection-color half became moot once the popup
  disabled selection; the bg_deep/bg_dropdown half had been closed as not worth chasing). Done
  together in `2ef32d2`: the list now uses `bg_dropdown` like `settings_folder_list`, and has 4px
  corners except the top-right where the toggle arrow attaches; the scrollbar handle rounds only its
  bottom, meeting the corner at the end of its travel. Moving onto `bg_dropdown` brought the derived
  scrollbar close to the background in six themes; Pryme adjusted them in `595a7d9` (five darker
  `bg_dropdown`, Solaris an `excluded_scrollbar`). Live-checked by Pryme.

- **[2026-10-30, FIXED] Hover preview leaked onto the main window after Settings closed.**
  Seen live 06:04: Anomander selected, Settings dismissed, main window and title bar stayed on
  Yellow Wallpaper. A swatch enter during the close flow's settle gap re-armed the hover debounce;
  it fired mid-slide, was queued behind the panel animation, and applied after Settings had closed.
  Fixed by `PanelManager.settings_accepts_hover_preview()` (False from the start of a close: settle
  wait, slide-out read from the animation's end value, hidden) gating `_fire_pending_hover`
  (primary) and the top of `_on_theme_changed` for hover calls (backstop). Each guard writes its own
  tag to `TRIPWIRES.txt`. 18 tests in `tests/test_settings_close_hover_guard.py`, failing against the
  unguarded code. Live-checked by Pryme: hover browsing (including during the open slide), snapback
  on leave, and dismiss-with-preview all unchanged. The race itself can't be produced on demand.
  Full write-up: `review/Spec_261030_settings_close_hover_leak.md`.

- **[2026-10-30, FIXED] Sidebar opened over an open panel after a fast double right-click.**
  Logged the same day from the 15:56:45 trace: a click deferred during the sidebar's
  close-for-handoff slide was replayed after the Library opened, and the replay in
  `_toggle_sidebar` never checked for a panel. The replay now drops a deferred *open* when
  `is_overlay_open_or_committed()` is true and logs `[SIDEBAR-TRACE] deferred open DROPPED`;
  a deferred close is never blocked. Can't be reproduced live on demand, so
  `tests/test_sidebar_deferred_toggle.py` drives the logged sequence (fails without the fix)
  plus a control that a click during a slide with no panel still applies. Live evidence if it
  recurs: a `SIDEBAR-DEFERRED-OPEN-DROPPED` line in `TRIPWIRES.txt` in the repo root, which never rotates (see the
  standing TODO.md reminder); the regular log line rotates away within days.
- **[2026-10-30, DONE] Per-theme library color pass beyond A–S.** Logged 2026-07-07 (`ae4441c`)
  when the pass stopped at S. Pryme tuned the remaining themes' library colors on 2026-10-30
  (`595983e`, `366fcd5`); the eight with no library keys at all got a starting design
  (`e753e4e`, The Color Purple's keys added to `_NO_BASE_INHERIT_KEYS`) and Slow Regard a copper
  one (`109714f`). List view's hover got its own boost and a fixed-length trail (`259c96a`).
- **[2026-10-30, FIXED] Tests wrote into the real `~/.config/Fabulor/Fabulor.conf`.** Logged
  2026-08-09 as a latent gap; it had a visible victim all along. `Config()` builds
  `QSettings("Fabulor", "Fabulor")`, which always uses NativeFormat, so the
  `setDefaultFormat(IniFormat)` + `setPath` pattern isolated nothing.
  `test_library_list_slide_paint_suppression.py` wrote `library_view_mode=List` (and
  `blur_enabled=false`) on every full-suite run, so Pryme kept finding the Library in List view
  "by itself". Found with a `[VIEWMODE-PROBE]`: the saved mode flipped between two app starts with
  no change logged by the app; running that one test reproduced it. Fixed for every test at once:
  an autouse fixture in `tests/conftest.py` swaps `fabulor.config.QSettings` for a subclass bound to
  a `tmp_path` INI file (the workaround three tests already used locally). Verified: the real config
  is byte-identical after a full suite run.
- **[2026-10-28, FIXED] An empty Narrator/Year in Book Detail couldn't be clicked directly.**
  The 2026-09-17 entry described it as a Tab/arrow problem; Pryme corrected that — Tab always
  reached them, only a click on the blank row didn't. Cause: empty fields were hidden (their rows
  kept their space, so the panel looked the same), and a hidden widget gets no clicks. Now always
  shown, painting nothing at rest when empty (`_ElidingLineEdit.placeholder_at_rest`). Same commit
  stopped the mark-finished confirm stretching 2px taller than the exclude confirm.
  `tests/test_book_detail_empty_field_click.py`.
- **[2026-10-28, FIXED] No-cover placeholder text illegible on low-contrast themes, and same
  colour as the logo.** `43b8e33`: author defaults to the logo colour, title to a slightly
  lighter, less saturated tone of it (`themes.derive_placeholder_title_color`). New optional
  keys `placeholder_title`/`placeholder_author` (in `_NO_BASE_INHERIT_KEYS`); 18 themes set them,
  Pryme's final values after Claude's starting picks for Plum Island, Blood Meridian, Not the Only
  Fruit, Alzabo, Darlington Hall, Castle Dracula and Rivendell (light background, darker title).
- **[2026-10-28, FIXED] No-cover placeholder didn't update after a Book Detail metadata edit.**
  `00d7b9e`: `_on_book_metadata_saved` repaints it when it is showing and the edited book is the
  one playing. Live-verified by Pryme.
- **[2026-10-27, CLOSED] No-cover placeholder's "author - title" text needed a visual pass
  (logged 2026-09-17 as VISUAL, MAJOR).** Replaced on `feature/placeholder-title-author-layout`
  (`9bddfde`, `460be19`): title (François One, 1-2 lines) and author (Saira Semi Condensed
  ExtraBold, all caps) painted under the logo, with per-script font chains. NOTES.md 2026-10-27.
- **[2026-09-17, FIXED] Placeholder showed "None - Book Title" for an empty author** — original
  entry, moved here 2026-10-28:
  no-cover-art placeholder showed the literal text "None - Book Title" instead
  of blank/just-the-title when a book's author field was empty. `app.py:3602`'s `metadata_label`
  text built `f"{book.author} - {book.title}"` with no guard for `book.author` being `None`, unlike
  every other author-display site in the codebase (`library.py`, which uses `book.author or ""`
  throughout). Pryme's own note when logging this: "BUG no author - none > just blank. I am not
  sure what I meant when I wrote this. I'll wipe author and title fields to check" — found and
  fixed from the code alone before he could reproduce it live; matches his description exactly.
  Fixed to fall back to just the title (no dangling " - ") when author is empty.

- **[2026-10-03, CLOSED] Some themes need a preset-ramp colour override (`fa6d301`'s honest
  `bg_main` -> `accent` blend exposed low-contrast ramps on themes whose accent/background are
  close in luminance or hue) — AND the two 2026-09-17 theme-pass-adjacent items it generalized
  into: a per-theme ramp-endpoint override key, and ramp-vs-label contrast specifically on
  cover-based themes (Pryme's "2666" example).** Full session (`9ce41f2`..`d133eb1`, 2026-10-03):
  `preset_ramp_rgb` boosts the dark end's brightness via a linear-RGB hue blend plus a separate
  value-only floor boost; `ramp_text_colors` decides light-vs-dark ONCE for the whole ramp (never
  per-step, after three rejected per-step designs — flat black/white, tinted per-step, per-step
  direction+value sweep all flipped mid-ramp on some theme); new override keys
  `preset_ramp_dark_end`/`preset_ramp_bright_end`/`preset_ramp_text_color`/`preset_ramp_text_hue`
  for Pryme's own theme-by-theme tuning pass. `button_text_for_accent`'s direction-pick fixed
  separately (pure black/white comparison, not hue-tinted candidates) for the same contrast
  problem on 30 other call sites (Settings/Speed/Sleep/Sprint/Stats/Tags/Library's generic
  QPushButton/tab rules) — fixed Blood Meridian/Fire and Blood's wrong-direction text, verified
  zero regressions across all 62 themes. End of chapter/Set (Sleep/Sprint) folded into the ramp's
  own text AND background color (`ramp_text_colors(...)[-1]`, a new
  `_resolve_ramp_grid_button_style` helper) instead of running an independent, visibly-mismatched
  calculation — reported live with 5 theme screenshots (Sunspear, Driftmark, Dorian Gray, Camorr,
  Fire and Blood); `preset_ramp_grid_buttons_keep_default` opts three themes OUT of the background
  fold-in (Gravity's Rainbow, Shade of the Evening, Driftmark) where the old gradient/flat-accent
  look was judged better. Cover-art themes (`cover_theme.build_cover_theme`, unseeded per-launch
  jitter) got their own separate contrast-safety track, closing the "2666" item specifically:
  `ramp_text_colors(..., is_cover_theme=True)` keeps the ramp's text tinted and per-step-eased
  instead of collapsing to black/white; `safe_ramp_hover_factor` pulls back the ramp's hover
  highlight when it would tank contrast (found to also affect 19 of 62 NAMED themes, not
  cover-art-exclusive); `darken_accent_pair` fixes the main transport speed button's hover
  legibility on cover themes by darkening `accent`/`accent_light` together (two earlier attempts —
  routing through `button_text_for_accent`, blending `accent_light` alone toward `accent` — were
  both reverted live as either "losing its character" or making the hover highlight disappear
  entirely). Calibrated against real books from Pryme's own library (`library.db`'s actual cover
  thumbnails through `build_cover_theme`, many repeated jitter rolls per book, not single
  snapshots) across several rounds of live relaunch-and-report. New tests:
  `tests/test_button_text_for_accent.py`, `tests/test_cover_button_darkening.py`,
  `tests/test_grid_button_fold_in.py`; extensive additions to `tests/test_preset_ramp.py`. Full
  narrative: SESSION.md, 2026-10-03 Session 1.

- **[2026-10-02, CLOSED] Excluded Books: clicking a row's eye button scrolled the list back to
  row 0 instead of restoring the clicked row.** `_eye_btn` is `NoFocus` itself, but clicking it
  still delivers a mouse press to the `QListWidget` viewport underneath, which Qt's `StrongFocus`
  default turns into a genuine `focusInEvent` for the whole popup, reason `MouseFocusReason`.
  `ExcludedBooksPopup.focusInEvent` unconditionally forced `currentRow()` to 0 on every entry —
  correct for keyboard (Tab) entry, wrong for a mouse click, which visibly scrolled the list to the
  top and revealed row 0's eye instead of the row actually clicked (the clicked button's own
  `clicked` signal, closed over the correct path, still restored the right book — so a second click
  on the same book, or any other row once focus was already held, "worked"). Fixed by skipping the
  row-0 reset when `event.reason() == Qt.FocusReason.MouseFocusReason`. New
  `tests/test_excluded_books_popup_focus.py` (2 tests, real `QFocusEvent`s with each reason).
  Commit `4456bb9`.

- **[2026-10-02, CLOSED] Book Detail: "Confirm to exclude from the library" banner gets clipped.**
  `dur_save_row` (`book_detail_panel.py`) was a plain `QHBoxLayout`:
  `[_duration_label][stretch][_confirm_remove_label]`. `_confirm_remove_label` had no reserved
  width of its own — it only got whatever space was left after `_duration_label`'s own natural
  width, and `_duration_label`'s retain-size-when-hidden policy kept reserving that width even
  while hidden (confirming remove hides `_duration_label`). A longer duration string ate into the
  shared space and clipped the confirm text mid-word, with no ellipsis or wrap — severity scaled
  with the duration string's length. Confirmed pre-existing on `main`, unrelated to the book-based
  EQ work it was found alongside. Fixed by switching `dur_save_row` to a `QStackedLayout` (mirrors
  the existing narrator/finished-confirm pattern elsewhere in the same file), so
  `_confirm_remove_label` owns the full row width when shown instead of sharing it. Commit
  `eccadbe`.

- **[2026-09-17 design question / 2026-09-18 EQ toggle / 2026-10-01-02 implementation, CLOSED,
  merged to `main`] Book-based Equalizer + balance override.** A per-book EQ + balance override on
  top of the global EQ (shipped 2026-09-18, On/Off toggle added 2026-10-02). EQ + balance are
  per-book-overridable; voice boost/mono/swap stay global-only. Book Detail gained its own "EQ" tab
  (placed immediately after "Cover"); Settings > Audio's EQ+balance stay purely global, untouched by
  which book is loaded. 3-state mode per book — Global (inherits live global settings) / Off (no
  processing regardless of global) / Custom (book's own 5 gains + balance) — via
  `config.get_book_eq_mode`/`set_book_eq_mode` and `get_book_eq_gain_*`/`get_book_balance`, mirroring
  `speed_{path}`'s existing per-book-override shape. Settings > Audio shows a superseded-indicator
  (a one-line note, deliberately not naming the book — an earlier version quoted the title and
  wrapped to 2-3 lines for long titles — plus dimming of the global EQ+balance sliders) whenever the
  loaded book's mode is Off or Custom, so editing sliders with no audible effect doesn't read as
  broken. Book Detail's own EQ tab shows a plain state label above its 3-state toggle. A real wiring
  bug was found and fixed during live testing: `BookEqualizerTab.audio_settings_changed` was defined
  and emitted but nothing in `app.py`/`main_window_builders.py` ever connected it to anything, so a
  mode/gain change in Book Detail never reached Settings > Audio or the player until the book was
  reloaded — this was briefly mistaken for evidence the two-tab design itself was too complex, but
  turned out to be a plain missing connection (`MainWindow._on_book_audio_settings_changed`, wired in
  `main_window_builders.py`), not a design flaw. Built on branch `feature/book-based-eq`, with a full
  TESTING.md checklist written and checked off live by Pryme before merge; merged to `main` via
  `f74fcc0`, branch deleted after. A separate, unrelated L/R balance issue was found during this same
  testing pass and deliberately NOT bundled into this entry — see the new open TODO.md item.

- **[2026-09-17, architecture question resolved 2026-10-01, feature shipped 2026-10-02, CLOSED]
  Tags panel: count display and widget-per-row architecture.** Original ask: show "N/50 tags" next
  to the tag list header, and warn when the list is already at 50 and the user tries to add
  another, plus check whether that display feature should wait on a Stats-style model/delegate
  migration first (both the tag list and the per-tag book grid are widget-per-item, the shape Stats
  moved away from in its 2026-08-05/09 migration). Feasibility investigated and answered —
  `review/Investigation_261001_tags_model_delegate_feasibility.md`: no refactor needed at today's
  scale (the tag list is hard-capped at 50 rows by `db.add_book_tag`; the book grid has no cap but
  carries a large, already-working 2-D keyboard/mouse-nav system with no clean delegate equivalent,
  not a good trade unless a tag is ever seen applied to hundreds of books). Shipped directly against
  the current widget-per-row architecture: the tag list now shows "N/50" next to its header
  (`TagManagerWidget.refresh()`, derived from the already-fetched tag list, no extra query); `db.
  add_book_tag` was widened from a bare bool to a reason string ("ok"/"book_limit"/"global_limit"/
  "duplicate"/"empty") so Book Detail's tag-add flow can tell the global-cap rejection apart from
  the other two; hitting the cap there shows a sticky message under the tag-add field (separate from
  its existing momentary red-border flash), staying up for as long as the panel is open and cleared
  only on the next `load_book` (never mid-slide); removing a tag re-checks the global count, but
  only while that message is already showing, since a freed slot is only worth noticing when the
  user is currently blocked by it. Commits `9977c71` (feasibility docs), `3679af7` (feature).

- **[2026-07-01, investigated 2026-09-22, CLOSED as not confirmed — original claim superseded by
  real timing data] "Book Detail slide-in feels less smooth from Library than from Stats."**
  Measured directly with a temporary env-gated `[PANEL-TIMING]` probe (`FABULOR_PANEL_TIMING=1`,
  `panels.py`'s `install_panel_timing_probe`, kept in the tree off-by-default) logging real
  wall-clock start/finish for every panel-open/close animation, across four separate live rounds
  totaling 70+ Book Detail opens. The ORIGINAL claim did not hold up: Library was never the slower
  caller in any round — if anything the opposite showed up in one round (Stats spiking to
  400-700ms while Library/Tags stayed ~350-390ms), but the LARGEST, cleanest round (post-fix,
  below) showed Library/Stats/Tags landing within 5ms of each other (387.5/387.0/392.0ms avg,
  n=6-8 each) — no real, repeatable asymmetry between callers at all.
  What the same investigation DID find and fix, a genuine bug unrelated to which panel opens Book
  Detail: `ThemeManager.apply_pending_panel_sheet` (the catch-up that styles a hidden settings/
  speed/sleep/sprint panel on a theme change it missed while hidden) read its stash with a plain
  `dict.get(...)` and never removed the entry after applying it — so the SAME stash entry was
  reapplied on every subsequent open of ANY panel for the rest of the session, not just the one
  open that genuinely needed to catch up. A `cProfile` capture (`FABULOR_BOOKDETAIL_PROFILE=1`,
  also kept in the tree) of a live Book Detail open showed ~0.30-0.37s of a ~0.76-0.93s open window
  spent in four redundant `setStyleSheet()` calls on panels nobody could see; the session log
  showed one real theme-apply followed by 6+ redundant re-applications over ~40s of ordinary panel
  use. Fixed with `dict.pop(objectName, None)` instead of `dict.get(...)` (`4f4beb6`) — confirmed
  live: the post-fix round's worst-case Book Detail open dropped from a 707.7ms outlier to a
  483.2ms outlier, with the typical case tightening from a wide 325-530ms spread down to a
  consistent 340-395ms band.
  Separately, this same investigation (prompted by Pryme noticing the app felt generally less
  smooth than a month prior, correlated with more tags/tagged-books/sessions rather than book
  count) found `library.db`'s `books` table held 10,549 rows against only 338 actually visible —
  10,000 of the extra 10,212 were confirmed, by path pattern (`/mnt/DriveD/Audiobooks fake/3000/
  Synthetic Author NNNN - Synthetic Book NNNNN`), to be leftover synthetic stress-test data from a
  past library-scaling test (per CLAUDE.md's own "test at 3000-5000+ books" guidance), soft-deleted
  after that test location was removed but never purged. Purged directly (10,000 `books` rows +
  10,000 matching `book_covers` rows, both confirmed to carry zero tags/sessions/events first;
  `library.db` shrank from 10.1MB to 1.6MB after `VACUUM`) — real cause of `get_all_books()`/
  `get_all_book_paths()` full-table-scanning ~10.5K rows instead of ~550 on every scan, though not
  confirmed as the cause of the general slowdown Pryme described; flagged as a real, separate,
  measurable anomaly worth having cleared regardless. Pryme's own framing, near the end of the
  session: "It's the filters [keyboard-navigation event filters added in the last 2 weeks]. Not the
  cause, but purge first anyway." The profiler also surfaced that 43-64% of a Book Detail open's
  wall time is spent walking the app-wide `eventFilter` chain (MainWindow's permanent filter, plus
  whichever panel-specific filters are currently installed — Book Detail is openable from Library,
  Stats, OR Tags, not just Stats, per `PanelManager.active_full_panel()`; the underlay's own filter
  stays live since Book Detail layers on top rather than replacing it). Checked, not assumed, that
  this is NOT driven by book/tag/library count: `ScrollHoverTracker`/`GridHoverTracker`
  (`hover_tracker.py`) install their app-wide filters once in `TagManagerWidget.__init__` at
  startup and are never removed (unlike Sprint/Sleep/Stats/BookDetail, which correctly install on
  `showEvent`/remove on `hideEvent`), so both stay permanently live regardless of whether Tags is
  ever opened — a confirmed real multiplier on filter-stack depth. Whether the transport-bar blur/
  frost grab's repeated hide/show cycling (`_grab_and_blur`, "roughly every ~65-200ms" per this
  file's own existing note) is the other multiplier — the raw event VOLUME each stacked filter has
  to chew through — is UNCONFIRMED: Pryme did an informal blur-off comparison the same session
  (several Book Detail opens with blur disabled in Settings) and did not notice a clear difference,
  and separately noted that simple panels doing no blur/frost work of their own (Sprint/Speed/
  Settings) have also felt less smooth recently — real observations, but neither a controlled
  measurement, and Pryme was explicit this shouldn't be leaned on without "a real test with real
  numbers." Two concrete, not-yet-started follow-ups for a future session: fix the tracker leak
  (small, low-risk), and migrate Tags from widget-per-thumb (`_TagBookThumb`, 2094-line
  `tag_manager.py`) to a delegate model matching Stats' own August migration — a genuinely large
  undertaking, deliberately not started here. Full detail in TODO.md.

- **[2026-07-14, re-tested 2026-09-17, CLOSED 2026-09-22] "VT progress restore silently resets on
  book-switch" — stale entry; the fix that closes it landed 2026-07-17 (`f601da0`), a full two
  months before this closure, and the entry was simply never cleaned up afterward.** Found while
  auditing TODO.md for anything related to the eleven-fix EOF/book-switch investigation directly
  below — Pryme's own framing once shown the timeline: "Apparently that's fixed but never got
  deleted from TODO. In 9 weeks of soaking the app, I would have caught it again at some point.
  But investigate it for the peace of mind." That investigation is the closing evidence here.
  Root cause this entry described: `_restore_position` (sets `_vt_restore_pending`) runs from a
  `Qt.QueuedConnection` slot on the Qt main thread; `_on_file_loaded` (consumes it) fires on mpv's
  own independent event thread — nothing guaranteed the former ran before the latter, and a
  book-switch (unlike cold launch) could let `_on_file_loaded` win, find nothing pending, and never
  re-check, silently dropping the restore seek. `f601da0` (2026-07-17, "Bug 2 fix" per its own code
  comments in `player.py`) fixed this with an order-independent handoff: whichever side runs
  first — `defer_vt_restore` (stashing `_vt_restore_pending`) or `_on_file_loaded`'s VT branch
  (consuming it) — marks its own "I arrived early" flag
  (`_vt_file_loaded_awaiting_restore`/`_vt_restore_pending` itself) instead of assuming the other
  side already ran; the LATER side checks that flag and issues the seek itself. This entry had
  always insisted manual re-testing (even Pryme's own clean 2026-09-17 pass) wasn't sufficient
  evidence to close a timing-dependent race, and asked specifically for
  `tools/vt_restore_race_harness.py` (already built, never run against this question) to be pointed
  at it. Run 2026-09-22: the harness deterministically forces both orderings via a controllable
  fake mpv (no `time.sleep`-based approximation) and confirms the OLD (pre-`f601da0`) shape fails
  every time under the real book_ready-before-`play()` ordering, while the current code succeeds
  every time under the identical ordering, plus a natural-file-advance control confirming no
  spurious re-seek. This is a DIFFERENT mechanism from the eleven-fix investigation directly below
  it — that family is about `_current_book`/`_eof`/`_on_file_ready` staleness across the
  `book_ready → _on_file_ready` chain and `BookSwitchState`'s deferred-handler flags; this one is
  specifically about `_vt_restore_pending`/`_on_file_loaded`'s VT-branch consumption race. Worth
  recording that distinction here since the symptom (progress resetting near-zero on a VT
  book-switch) reads identically from the outside.

- **[2026-09-17, escalated 2026-09-19, fixed 2026-09-21, eleventh fix added 2026-09-22]
  "Resuming an M4B after unfinishing it freezes the app" — eleven fixes across one sustained
  investigation plus a dedicated follow-up stress-testing pass, all live-verified working
  together across VT and M4B.** Root causes and fixes, in the order they were found:
  1. **The freeze itself**: `_restore_position` (app.py) pre-set `self.player.is_seeking = True`
     before calling `seek_async` for a book saved at/near its own duration — `seek_async`'s
     near-EOF guard silently no-ops in exactly that case (never reaching the `is_seeking`/
     `_seek_target` assignment it normally makes together), stranding `is_seeking` at `True`
     forever. Fixed: `_restore_position` no longer pre-sets `is_seeking`; for a book saved within
     2s of its own duration it instead synthesizes `player._eof = True` (the same state
     `_advance_or_finish` sets on genuine natural completion) plus `_logical_pos = duration`,
     which `_update_ui_sync`'s existing `is_eof` branch already renders correctly every tick.
  2. **VT chapter slider retreating to the previous chapter's start**: `_update_ui_sync`'s EOF
     branch forced the overall progress slider/labels to 100% but never touched the chapter
     slider/labels. Fixed: same branch now also forces `chapter_progress_slider` to 1000 and the
     chapter time labels to the last chapter's remaining time.
  3. **VT scrub-past-remaining-time freeze**: a second, self-inflicted instance of the same
     stranded-`is_seeking` shape — `seek_async`'s VT same-file branch had its own near-EOF guard
     positioned AFTER the `is_seeking`/`_seek_target` assignment instead of before. Fixed by
     reordering to match the non-VT branch's already-correct shape.
  4. **Duplicate revert-prompt**: the synthesized `_eof = True` re-triggered the "just now
     finished" DB-write/banner side effect on every reselect, since `_eof_event_written` resets
     `False` on every book load. Fixed: `_restore_position` also sets `_eof_event_written = True`
     for the synthesized case (leaving `_eof_book_id` at `None`, so the revert banner never arms).
  5. **"Goes to 0%" DB corruption**: `Player.time_pos` returns `_logical_pos`, which
     `_restore_position` correctly set to `duration` — but `_on_time_pos_change`'s own
     "logical-position maintenance" block unconditionally resyncs `_logical_pos` to mpv's raw
     sample whenever `_last_raw_global is None` (always true right after a fresh load), silently
     dragging it back to ~0 within one real observer tick, which `_save_current_progress` then
     wrote straight into the DB on the next switch-away. Fixed by guarding that whole block on
     `not self._eof`, so `_logical_pos` stays frozen at a synthesized-or-genuine EOF value until a
     real seek (which always clears `_eof` first) resumes normal tracking.
  6. **VT wheel-scroll-forward near-a-chapter's-end no-op**: fix (3) above turned a legitimate
     "advance into the next VT file" wheel-scroll request into a silent no-op whenever the
     computed target (`min(current_pos + skip, chap_end)`) landed within 2s of the CURRENT file's
     own end but the chapter boundary itself wasn't also a file boundary. Fixed: the same-file
     near-end guard now redirects into the next file (mirroring the cross-file branch) whenever a
     next file exists in the timeline; the genuinely-last-file case still correctly no-ops.
  7. **Chapter label briefly flashed chapter[0] before settling** (found after fixes 1-6 shipped;
     VT was clean, M4B still flashed). `_on_time_pos_change`'s own chapter-walk-and-emit block
     (separate from the `_logical_pos` maintenance block fix 5 guards) reads mpv's raw `value`
     directly with no `_eof` awareness — mpv's genuine first raw sample for a freshly loaded file
     resolves to chapter 0 and fires a real `chapter_changed(0)` that lands after the correct
     restore-time label write and briefly overwrites it. First fix: guard the whole
     walk-and-emit block on `not self._eof`, mirroring fix 5's own guard — this alone fixed VT but
     NOT M4B, because closing THIS gap exposed a deeper one: a genuine cross-thread data race.
     python-mpv runs its event loop (and every `observe_property` callback) on its own background
     thread, independent of Qt. For VT, `book_ready` fires before `instance.play()`, so the
     Qt-queued `_restore_position` (which sets `_eof=True`) always wins before any mpv sample
     exists to race against. For non-VT, `book_ready` only fires from mpv's OWN `file-loaded`
     event handler, so mpv's first raw sample can be processed on that same background thread
     BEFORE the queued `_restore_position` ever runs — confirmed via live `id()`-tagged tracing,
     not assumed. Second, real fix: `Player.load_book` now pre-resolves the identical near-EOF
     check via `self.db.get_book(path)` and sets `_eof=True` synchronously at entry — before
     `_resolve_playlist`'s worker thread is even constructed, i.e. strictly before any possible
     mpv-thread activity for the new book can begin, closing the race by construction rather than
     timing luck. `_restore_position` still runs afterward and reapplies the same state
     (idempotent).
  8. **Play button briefly showed before settling into Restart (M4B only)**: confirmed live via
     id-tagged tracing — `restart` fired correctly on the FIRST tick after a book switch
     (`_eof=True`, `dur` resolved via a DB fallback), then `play` fired ~145ms later on the NEXT
     tick, still `_eof=True` but `dur=None` again. `_update_ui_sync`'s DB-duration-fallback block
     (for a book synthesized at EOF whose own mpv `duration` property hasn't populated yet —
     `self.player.duration` is read fresh from mpv every tick, never cached by `Player`) was
     gated on a ONE-SHOT boolean (`_eof_dur_fetched`) that only protected the DB *call*, not the
     resulting `dur` *value*. The first tick correctly derived `dur` and showed Restart; every
     subsequent tick, while mpv's own duration was still `None` (an unbounded, independent mpv
     async event, not a short deterministic window), the now-tripped guard skipped re-deriving
     `dur`, falling into the `dur is None` early-return, forcing "Play" even though `is_eof` was
     correctly `True` the whole time. Pryme's own framing of the constraint that shaped the fix:
     unlike the chapter label (which can show nothing until the correct value is known), the
     play/pause button always has to show SOME icon, so the fallback must stay effective for as
     long as mpv's own data is missing, not just once. Fixed by caching the FETCHED VALUE itself
     (`_eof_dur_fallback`, replacing the boolean) and reusing it every tick until mpv's own
     `duration` eventually populates.
  9. **Post-revert "Finished status reverted." banner bled into the next loaded book**: switching
     away WITHOUT reverting worked correctly (`_dismiss_eof_prompt()`, gated on `_eof_book_id is
     not None`, catches it) — but a revert already clears `_eof_book_id` before ITS OWN banner
     even shows, so that gate skips right past it. The post-revert banner has an independent 5s
     auto-hide timer that nothing retired on a book switch, so it bled into the newly loaded book
     if the switch happened within that window. Fixed via a dedicated
     `_post_revert_banner_pending` flag, set when the post-revert banner shows and cleared at
     `_slide_banner_out` (the single choke point both the natural timeout and any explicit
     dismiss route through) — `_on_book_selected_from_library` now checks it and force-dismisses
     the banner on switch, scoped narrowly so an unrelated banner (e.g. a library scan's cancel
     banner) still survives a book switch.
  10. **"Marked as finished." re-appeared for the wrong book, silently corrupting a DIFFERENT
      book's finished-event history**: reported as "Mark as finished showed again... for A Shadow
      in Summer," but a direct DB query after reproducing it showed the `'finished'` event that
      actually got written used a completely different book's id — the PREVIOUS book on screen
      before the switch (confirmed via `[REVERTBLEED-TRACE]` id/path logging plus a direct
      `sqlite3` query, not assumed). Root cause: `current_file` (a plain string) is updated
      SYNCHRONOUSLY in `_on_book_selected_from_library`, but `_current_book` (the `Book` object
      `_update_ui_sync`'s finished-write branch reads for both the path AND the id) is only
      reassigned inside `_on_file_ready` — a `QueuedConnection` handler that runs LATER. `Player.
      load_book`'s own near-EOF pre-arm (fix 7's second half, above) sets `_eof = True`
      SYNCHRONOUSLY, well before `_on_file_ready` has any chance to run — so a 200ms UI tick
      landing in that narrow window saw `current_file` already the NEW book, `_eof` already
      `True` for the new book, but `_current_book` still the OLD book, and wrote a `'finished'`
      event against the OLD book's identity while showing the banner over the NEW book. Fixed by
      requiring `self._current_book.path == self.current_file` before this branch derives any
      book identity from `_current_book` — the skipped tick leaves `_eof_event_written`/
      `_eof_book_id` untouched, so the very next tick (once `_current_book` catches up) correctly
      writes the event against the right book. Another instance of this file's "two sources of
      truth" family of bugs (see fix 5's `_logical_pos`/`_eof` shape) — `current_file` and
      `_current_book` were assumed to always be in lockstep and were not.
  11. **A rapid second switch could permanently zero the OUTGOING book's saved progress**
      (found 2026-09-22, one day after fixes 1-10 shipped, during a stress-testing pass
      explicitly requested to probe this historically fragile zone further before closing the
      investigation out). Live report: "Shadow reset to 0 along the way, I had to type the
      name to find and load it." `_current_book` (the `Book` object populated by
      `_restore_position`/`_on_file_ready` with a book's TRUE saved position) is only
      reassigned inside `_on_file_ready` — which DEFERS itself (`BookSwitchState.
      mark_file_ready_deferred()`) whenever the library panel is still mid-close-animation.
      `BookSwitchState.begin()`, called at the START of every new book selection,
      unconditionally resets `_file_ready_deferred = False` — silently DISCARDING a
      still-pending deferred call rather than ever running it. Traced via
      `[BOOKSWITCH-TRACE]`/`[PERSIST-TRACE]` log correlation (not guessed) to the exact
      sequence: switch to book X while the library is still closing from the PREVIOUS switch
      → `_on_file_ready` for X logs "DEFERRED (library still animating)" → a second, rapid
      switch to book Y begins before X's library-close animation ever finishes → `begin()`
      silently drops X's deferred restore → `player.time_pos` for X is still whatever raw,
      untouched transient mpv reported for the freshly-loaded file (~0.0, since
      `_restore_position` never ran for X) → the switch-away's own `_save_current_progress()`
      call (at the top of `_on_book_selected_from_library`, which still correctly targets the
      OUTGOING book X by path) persists that raw ~0.0 as X's new saved progress, permanently
      overwriting its real one. Fixed by requiring `self._current_book.path ==
      self.current_file` before `_save_current_progress` trusts `player.time_pos` for a DB
      write — reusing the EXACT staleness signal fix 10 already established (`_current_book`
      only ever reflects a book whose restore has actually completed), applied at a second call
      site. If they disagree, the save is skipped entirely rather than writing a
      guaranteed-wrong value — the book's last correctly-saved position is simply left
      untouched, not overwritten with a worse one. Live-verified via a rigorous stress-testing
      pass across all three books at varying progress (including one left at 100%) plus a
      screenshot-vs-DB cross-check confirming the Library grid's displayed percentages matched
      the DB exactly for all three afterward.
  New/extended tests: `tests/test_restore_position_eof.py` (new, 34 tests total across fixes
  1-7, including direct `Player._on_time_pos_change` and `Player.load_book` exercises), `tests/
  test_vt_seek.py` (2 new tests for fix 3, 2 more for fix 6). Fixes 8-11 are inside heavily
  Qt-widget-dependent `MainWindow` methods (banner animation/timers, the 200ms UI tick) not
  practically unit-testable in isolation — verified live instead, each confirmed via targeted,
  removed-after-use debug tracing (`[ICONFLASH-TRACE]`, `[REVERTBLEED-TRACE]`) rather than
  guessed, per CLAUDE.md's standing rule for this zone. Fix 11 additionally got three new
  dedicated test files, written specifically to stress-test the whole investigation's logic
  beyond the exact reported repros: `tests/test_eof_race_fuzz.py` (21 randomized-ordering
  tests driving real `Player` state through adversarial interleavings of load/seek/raw-sample
  operations, each asserting a set of invariants after EVERY step — verified to catch two of
  fixes 1-10 when each was deliberately reintroduced, so the harness is proven to have real
  bite, not just tautologically pass), `tests/test_eof_finished_write_integration.py` (real-DB
  integration tests for fix 10's staleness guard, including a randomized rapid-switch
  simulation across three books), `tests/test_eof_save_progress_staleness.py` (real-DB
  integration tests for fix 11, confirmed to reproduce the exact corruption against the
  pre-fix logic before verifying the fix closes it). Commits `94c5187`, `8cd5a9d`, `bd1ffde`,
  `8b14231`, `0cd6ed9` (fix 10), `97abfb4` (fix 11).

- **[2026-09-15, scope corrected 2026-09-17, design settled + IMPLEMENTED 2026-09-19] Book Detail
  panel's Tags tab tag chip grid gained full keyboard navigation.** Design was walked through
  directly by Pryme and confirmed via AskUserQuestion, then implemented the same day against it:
  Down enters the chip grid at the first chip; Left/Right wrap reading-order across rows (past a
  row's last chip, Right continues onto the next row's first — same convention
  `_handle_themes_swatch_arrows` established for the Themes swatch grid); Up/Down move
  column-aware to the row above/below, clamped to a shorter row's own length, derived from real
  `FlowLayout` geometry (`_tag_chip_rows()`, groups by `chip.y()`); the tag-add text field stays
  explicitly OUT of arrow reach at every boundary (Tab only); Right/Down off the LAST chip reaches
  "Tag management" (Up/Left returns) — the one boundary that continues past the grid rather than
  wrapping within it; Del removes the selected chip's tag via the exact same `_on_remove_tag` the
  mouse's × button calls; Space/Enter filters via the exact same `tag_filter_requested` signal and
  inert-tag exclusion (`_tag_chip_is_clickable`) a mouse click uses; digits 1-5 jump straight to
  the Nth chip. A "G opens Tags panel" shortcut was considered and explicitly dropped per Pryme's
  own call. New `_TagChip` class (replacing a bare `QWidget()` chip construction) holds a
  `keyboard_selected` property; "Tag management" is tracked via a plain flag
  (`_tag_manager_kbd_selected`), NOT real Qt focus — granting it real focus would have silently
  stopped `BookDetailPanel.keyPressEvent` from ever firing again (this class doesn't use Qt's
  native per-widget focus/Tab order at all), a real mechanism problem caught before it shipped.
  Neither the chip grid nor "Tag management" can use the traveling marker (neither ever holds
  real Qt focus, so the marker — which only traces real focus — has nothing to trace under either
  keyboard-nav style) — found live immediately after first shipping ("neither fill nor marker
  works"), fixed with a dedicated `QWidget#tag_chip[keyboard_selected="true"]` QSS fill, the same
  structural answer the Themes swatch grid already has for the identical gap. New
  `tests/test_book_detail_tag_chips_keys.py` (22 tests) exercises the real navigation logic
  against genuine multi-row `FlowLayout` geometry — a first draft's zero-size test chips silently
  made every "multi-row" test meaningless (FlowLayout placed everything on one row regardless of
  container width) until caught by directly inspecting chip geometry rather than trusting the
  tests passing. The panel's tab bar itself was intentionally left OUT of scope (not wired into
  the shared `_kbdnav_active_panel_key` mechanism) — see TODO.md's own still-open entry for that
  narrower, unrelated gap. Commit `1a268a7`.

- **[2026-09-18, FIXED same day] REGRESSION: cover-art-theme hover previewed spuriously with no
  mouse hover at all — same-day regression of the hover-from-Off fix (`5f0c45c`).** Root cause:
  `_on_cover_pool_btn_hovered` applied its preview SYNCHRONOUSLY, with no debounce, unlike every
  theme swatch (which queues through `_hover_debounce_timer`, 150ms, via `_on_theme_hovered`/
  `_fire_pending_hover`). Harmless while this method only had a no-op branch for "no cover theme to
  preview," but became a real bug the moment the Off-mode preview branch gave it something to
  actually apply on every hover — a brief, unintended pass-over now committed the preview instantly.
  Pryme's own diagnosis pinned it precisely: "When I pass over the theme swatch quickly, they don't
  trigger as they have a guard for, I think, 80ms. But the cover art theme doesn't have it." Fixed
  by routing `_on_cover_pool_btn_hovered` through the exact same `_pending_hover_theme`/
  `_hover_debounce_timer` queue the swatches use — `_on_theme_changed` and `_fire_pending_hover`'s
  trailing keyboard-hover reassert already accept either a theme name or a dict, so this was a
  drop-in fix, not a new mechanism. Live-confirmed by Pryme. Commit `5757f4e`.

- **[2026-08-03, FIXED 2026-09-18] `af command error` on Audio-tab mono/swap/balance — root cause
  was mpv's native `pan` filter shadowing ffmpeg's filter of the same name.** Mono, Channel swap,
  and L/R balance all threw `('Error running mpv command', -12, (...))` (`mpv.ErrorCode.COMMAND`)
  and produced no audible effect whatsoever — confirmed live against a real `ao='pulse'` mpv
  instance (a `/dev/zero`/`ao='null'` isolated repro attempt masked the bug entirely and returned
  success, which is why it wasn't caught by any earlier isolated test). Root cause: mpv ships its
  own NATIVE `pan` filter (legacy MPlayer libaf, different coefficient syntax) alongside libavfilter's
  `pan` of the identical name — `Player.apply_audio_processing`'s unqualified `pan=...` string with
  ffmpeg-style `c0=.../c1=...` options resolved to mpv's native filter and was rejected outright.
  Fixed by wrapping every `pan=...` filter string as `lavfi=[pan=...]`, which routes explicitly
  through libavfilter. `equalizer=...` (used by voice_boost, and later the new EQ bands below) was
  never affected — no name collision for that filter. Commit `97b5b38`.

- **[2026-09-17, FIXED 2026-09-18] "A working parametric EQ in the Audio tab" — shipped as a 5-band
  fixed-frequency EQ, explicitly NOT fully parametric, per Pryme's own confirmed choice.** Replaced
  "Speech compression (Normalization)" to reclaim panel space. 5 bands (100/300/1000/3000/8000 Hz —
  rumble, warmth, presence, sibilance, air) tuned for narration rather than music, ±6dB at 0.1dB
  resolution. Reused the already-working `equalizer=f=...:width_type=o:width=2:g=...` syntax
  voice_boost relies on; a band within 0.01 of 0.0dB is omitted from the filter chain entirely.
  `Config.get_norm_enabled`/`set_norm_enabled` deliberately left in place, unused (cheap, preserves
  a clean re-add path, avoids an orphaned QSettings value with no getter). Layout iterated across
  three live-feedback rounds (packed narrow sliders → rejected; one full-width slider per row with
  balance moved below → close but one header silently wrapped to two lines; final shape confirmed
  correct). New `tests/test_audio_processing.py`, 10 tests. Commits `119a2e6`, `1cc3ba9`.

  **A pre-existing, silent tab-to-tab spacing drift was found and fixed in the same pass, unrelated
  to the EQ itself.** `#settings_header`'s un-pinned height varied 1-2px per label purely from
  font-metric descenders, independent of available space or group count — proven, not assumed, via
  a live empirical test (temporarily padding the spacious Controls tab with 5 dummy groups to see if
  it also drifted once it had as many groups as the tighter-looking Look tab; it did, ruling out
  space-driven compression as the mechanism). Fixed via `min-height`/`max-height: 18px` on the
  Settings panel's own `#settings_header` QSS rule. A second, independent outlier (the Themes tab's
  Off/With pool/Exclusive row having its own explicit `setSpacing(4)`/zero-margin override, the only
  button row across all Settings tabs with one) was found and fixed the same pass. Commit `b4f1325`.

- **[2026-09-17, FIXED 2026-09-18] Settings' Off/On toggle button order was inconsistent across the
  panel — audited every pair, fixed the two real default mismatches, left the rest as-is.** Full
  inventory (17 toggles/ramp rows across Audio, Appearance, Library, Controls, Sprint, Sleep, Stats'
  ⚙, and Playback) found two genuine families rather than one inconsistent mess: literal Off/On
  toggles split roughly 50/50 between Off-left and On-left with no rule, while every named-option
  pair (Stereo/Mono, Embedded/.cue, By name/By index, Traveling/Fill, Auto-play/Jump only) already
  puts its default on the left with zero exceptions.

  Pryme's own review of the inventory: most of the "inconsistency" is acceptable as two distinct,
  internally-consistent conventions (Off-left toggles that also happen to match "default on the
  left," e.g. Compression/Voice boost/Cover-art-based theme/Backward seek compensation) — not a bug.
  Theme hover fade starts Off but Off isn't its default; explicitly left as-is, not made default.
  Three items were real and fixed:
  1. **Chapter notches** — labels were `["On","Off"]` but the actual default was `False`/Off, so
     the highlighted default sat on the right while every other On-left toggle has its default on
     the left. Fixed by flipping the config default to `True` (`config.py`,
     `get_chapter_notches_enabled`).
  2. **Persist search filter** — button order changed from `["Off","On"]` to `["On","Off"]`
     (`main_window_builders.py`), and the master toggle's config default flipped `False`→`True`
     (`config.py`, `get_persist_filter_enabled`). The Tag/Text/Year sub-filters already defaulted
     to selected individually, so the net effect is On by default with all three sub-filters
     selected, as asked — the pre-existing self-correcting guard (master forced back Off if none of
     the three sub-flags are set) stays intact and is now simply never triggered by the defaults.
  3. **Stats ⚙ Default timeline view** — the only toggle on the whole panel where the left slot
     ("Streak") was the NON-default option (`"heatmap"` was the real default). Fixed by flipping
     the config default to `"streak"` (`config.py`, `get_default_timeline_view`).

  A fourth, unrelated live ask surfaced during the same investigation: the "Day starts at" spinbox
  displayed a bare `0`–`23` instead of an hour ("0:00"–"23:00"). Fixed via `textFromValue`/
  `valueFromText` overrides on `_ThemedSpinBox` (display-only — the stored/emitted value stays a
  plain int, config/signal wiring untouched) — confirmed live. A follow-up ask (remove the
  full-text-selection flash on arrow-click/keyboard-focus) was fixed via `stepBy`/`focusInEvent`
  overrides calling `lineEdit().deselect()` — `QAbstractSpinBox.stepBy` selects the full text
  AFTER updating the value, so a naive `valueChanged`-connected deselect gets clobbered; the fix
  had to run after `super().stepBy()` instead. A further ask (remove the read-only field's blinking
  text caret) was attempted twice and reverted both times: `setReadOnly(True)` also silently blocks
  the up/down arrow buttons (confirmed via a real dispatched-click test, not assumed — Qt's
  `ReadOnly` flag is documented as guarding only the `QLineEdit`'s own typed-input path, but that
  documentation understated its actual scope); a second attempt swallowing the line edit's
  `QEvent.Type.Timer` events (theorized as the blink-driving timer) preserved arrow functionality
  but was confirmed live NOT to stop the blink — the assumption about which timer drives the caret
  was wrong. No further attempt made; Pryme's call to leave the caret as-is (Qt exposes no public
  caret-color API separate from `QPalette::Text`, which the visible digits also use, and no
  `setCursorBlink`/`setCursorVisible` method in this Qt build — genuinely no safe lever available).

  Also this session: Playback defaults changed — speed increment (step) `0.1`→`0.05`, skip duration
  `10s`→`5s` (both `config.py`; both values were already present as existing UI button options in
  `speed_controls.py`, `[0.05, 0.1, 0.25, 0.5]` and `[5, 10, 15, 30]` respectively, so no UI code
  change was needed beyond the config default).

  A second, duplicate TODO.md entry ("Chapter label scroll has a 2px gap on the left before
  scrolling starts") was also removed in this pass — confirmed to be the same ScrollingLabel
  first-glyph-clipping bug the entry itself flagged as a likely duplicate, already closed as
  accepted debt earlier the same session (see NOTES.md, 2026-09-18 — not TODO_ARCHIVE, since that
  bug was never fixed, only investigated and abandoned).

- **[2026-08-08, CLOSED as won't-fix 2026-09-18] Stats archived-book cover dimming — turned out to
  be a grayscale treatment, not an opacity tuning problem, and the underlying code this item
  described no longer exists anyway.** The original entry cited `StatsRowDelegate.paint()`'s
  `painter.setOpacity(0.4)` as too faint against `BookDayRow`'s dimming, plus a suspected GC bug in
  `BookDayRow._dim_effect()`'s bare `QGraphicsOpacityEffect`. Both `BookDayRow` and that opacity
  mechanism were fully removed by the 2026-08-05/09 Stats lazy-delegate migration (see CLAUDE.md's
  Stats Panel section) — current code (`to_grayscale()`/`_cover_pixmap`/`_grayscale_cache` in
  `stats_panel.py`) desaturates archived covers to grayscale, not opacity, so the entry was stale
  before it was even reachable.

  Live-tested 2026-09-18 with real screenshots across four Day-view months: Pryme could reliably
  spot the grayscale treatment on covers with real color, but confirmed two genuinely
  indistinguishable false leads along the way — a small corner "icon" on a couple of covers
  (Solaris, Blood of Amber, The Tunnel) turned out to just be those covers' own naturally
  monochrome artwork, not an archive marker. The actual, load-bearing finding: **a cover that is
  already near-monochrome by design (Death and the Dervish, Auto-da-Fé) renders visually identical
  archived vs. not** — grayscale has nothing left to change on an already-grayscale image. Pryme
  confirmed this is a genuine dead end, not a tuning problem: adjusting opacity instead would look
  bad on covers generally, and a badge overlay was explicitly rejected. Closed as an accepted
  limitation — no fix exists that doesn't trade one problem for a worse one.

- **[2026-09-17, FIXED 2026-09-18, live-confirmed by Pryme] Book Detail's Tags-tab tag-add field —
  five distinct completer bugs, all filed as one detail-free placeholder ("priority but not yet
  reproduced") and all fully diagnosed and fixed in one session once Pryme actually walked through
  the reproduction.** Real screenshots and precise step-by-step reports this time, not a vague
  symptom — see the git log for the exact wording of each.

  1. **Query capped at 10 results regardless of how many tags actually matched a prefix**
     (`db.py`'s `get_tag_suggestions`, `LIMIT 10`). A broad shared-namespace prefix like `"ai:"`
     silently hid every match past the first 10 alphabetically. Raised to `LIMIT 50` — the app's
     own global unique-tag cap (`add_book_tag` enforces it), so every match is now always
     returned regardless of prefix breadth. Zero-risk, one-line fix.
  2. **Typing a more specific prefix right after a broader one could show zero matches for a
     genuinely valid tag** (e.g. "ai:" → "ai: s" briefly showed nothing, even though "ai: scott
     brick" matches). Root cause: Qt's own `QLineEdit`/`QCompleter` wiring re-filters the popup
     IMMEDIATELY on every keystroke against whatever the model currently holds — before this
     app's 200ms debounced DB re-query has a chance to fetch the correct, fresh result set for
     the new prefix. Fixed by calling `self._tag_completer.complete()` explicitly after each
     debounced model update, forcing Qt to re-run completion against the NEW model rather than
     leaving the popup showing a stale filter pass.
  3. **The dropdown wouldn't grow back to fit more results after narrowing then widening the
     search** (backspacing showed a scrollbar instead of a taller popup). Same root cause and
     same fix as #2 — `QCompleter` does not automatically recompute popup geometry when its
     model's row count changes while already visible; the explicit `complete()` call above forces
     that recomputation too.
  4. **Tab while typing wiped the text but left what looked like a stuck cursor, and typing again
     was broken or limited to one character.** Confirmed directly via an isolated Qt test
     (`QLineEdit`+`QCompleter`, not assumed): `clearFocus()` does NOT close an already-open
     `QCompleter` popup — it stays visible, orphaned, floating over the now-cleared/defocused
     field. The "stuck cursor" was this leftover popup, not the `QLineEdit`'s own caret. Fixed
     by calling `self._tag_completer.popup().hide()` explicitly in `_clear_tag_input()`
     (`book_detail_panel.py`), the shared "leave the field" action Tab-away and Escape both use.
  5. **Down/Up arrow navigation through the suggestion popup "quickly selects one as if I
     clicked/pressed Enter on it."** The trickiest of the five — two investigation rounds:
     - **First theory (independently correct, but NOT the actual cause — confirmed by live
       retest making no difference):** `_ensure_panel_owns_focus()` (runs on every keypress) uses
       `isAncestorOf` to detect focus drifting outside the panel — a `QCompleter` popup is a
       genuine top-level `Qt.WindowType.Popup` window, never a widget-tree descendant, so it
       reads as "outside" exactly like any other popup (same shape as this panel's/Tag Manager's
       own documented `safe`-allowlist gotcha, see CLAUDE.md's "Keyboard focus ownership"
       consequence 5). Added a `QApplication.activePopupWidget()` guard, mirroring the existing
       `activeModalWidget()` guard for the file-dialog case. Kept in the final code as
       independently correct, but its docstring now explicitly says it did NOT fix this bug,
       since Pryme confirmed live (tested with the backdrop set to Transparent to rule out blur
       too) that it made no difference.
     - **Real cause, found via temporary `[TAGCOMPLETE-TRACE]` log instrumentation rather than a
       third guess** (per CLAUDE.md's "never substitute a plausible explanation for a checked
       one" rule) — confirmed first that NO `activated` signal or `_on_add_tag` call EVER fired
       on an arrow press (ruling out literal accidental selection), then caught the actual
       mechanism directly in the log: a Down press was followed ~193ms later by
       `_do_tag_suggestions firing... text='ai [listened]' suggestions=1`. Arrow-key navigation
       through a `QCompleter` popup writes the highlighted row's full text into the line edit as
       an inline preview — standard, documented Qt behavior — and `_on_tag_input_changed` had no
       way to tell that apart from genuine typing, so it restarted the 200ms debounce timer for
       the preview text too. 200ms later, `_do_tag_suggestions` re-queried the DB using the FULL
       PREVIEWED TAG STRING as the search prefix, which of course matched only that one tag,
       collapsed the suggestion list to 1 result, and reshaped the popup — visually reading as
       "the arrow key just picked something," even though nothing was ever actually selected or
       added. Fixed by connecting `QCompleter.highlighted` (fires exactly when the inline preview
       is written, before the resulting `textChanged`) to set a one-shot flag
       (`_tag_input_change_from_completer`) that `_on_tag_input_changed` checks and consumes,
       skipping the debounce restart for that one call only — a genuine keystroke immediately
       after still restarts it normally.

  All five fixes committed together with the diagnostic trace stripped back out once the real
  cause was confirmed (`3794231` for #1/#2/#3, `5de212c` for #4/#5, `e2014cf` for the one test
  fixture update carried along with #4). Full pytest suite green throughout; `pyflakes` clean.
  **Live-confirmed fixed by Pryme** for all five, in two rounds — #1-#3 confirmed together, #4
  confirmed separately, then #5 needed the deeper trace-based investigation above before it
  actually resolved.

- **[2026-06-27, re-verified 2026-09-17, FIXED 2026-09-18] Pyflakes: unused imports across 15
  files, plus the `BookDetailPanel` undefined-name reference in `ui/panels.py`.** Pryme's own
  framing going in: "not urgent, and something technically totally for you, not requiring me" —
  low-risk, deletion-only cleanup, done in one pass rather than left open indefinitely.

  Removed ~30 dead imports total (confirmed via `python -m pyflakes src/fabulor/` plus a `grep` of
  each name across its own file before deleting, to rule out a string-quoted type annotation or
  other non-obvious use pyflakes wouldn't see): `app.py` (`QModelIndex`, `QRegularExpression`,
  `QIntValidator`, `QRegularExpressionValidator`, `THEMES`, `ThemeComboBox`, `CoverLoaderWorker`,
  `LibraryPanel`, `StatsPanel`, `BookDetailPanel`, `TagManagerWidget`, `BOOK_QUOTES`),
  `library/scanner.py` (`Qt`), `flow_layout.py` (see below), `carousel.py` (`Qt`),
  `cover_panel.py` (`os`, `QSizePolicy`, `QBrush`, `save_cover_image`, a dead local
  `import tempfile, shutil`), `text_context_menu.py` (`QEvent`), `title_bar.py` (`QPixmap`),
  `book_detail_panel.py` (a dead local `QColor` import), `speed_controls.py` (`THEMES`),
  `theme_manager.py` (`QPushButton`, `QWidget`), `tag_manager.py` (`QImage`), `stats_panel.py`
  (`QEnterEvent`), `library.py` (`QWidget`, `QLabel`, `QGridLayout`, `QProgressBar`, `QDateTime`,
  `QCoreApplication`), `panels.py` (`QLabel`, `QPushButton`, `QVBoxLayout`, `QLineEdit`), and
  `models/book.py` (`field`, `asdict`).

  **The `BookDetailPanel` reference was real, not a lint-only nuisance** — `panels.py`'s
  `self.book_detail_panel: "BookDetailPanel | None" = None` had NO backing import anywhere in the
  file, string-quoted so it never raised at runtime, but genuinely unresolvable by any static
  tooling. Fixed with a `TYPE_CHECKING`-guarded import (`if TYPE_CHECKING: from .book_detail_panel
  import BookDetailPanel`) — confirmed no circular-import risk first (`book_detail_panel.py` does
  not import `panels.py` or anything that does).

  **A second, structurally identical latent bug was found and fixed in the same pass, NOT in the
  original TODO entry's list** — `flow_layout.py`'s `horizontalSpacing()`/`verticalSpacing()`
  referenced a bare `QStyle` name that was only ever imported LOCALLY inside a different method
  (`_smart_spacing`), so those two methods would raise `NameError` if Qt's layout engine ever
  called them directly rather than routing through `_smart_spacing` first — genuinely undefined,
  not just an unused-import false alarm. Moved the `QStyle` import to module level.

  Every touched module import-checked directly (`import fabulor.<module>` for all 15) in addition
  to `pytest tests/ -q` (green) and `py_compile` — Pryme's own live check was "the app is loading
  correctly with no errors in the terminal," which this matches. Commit `e2df6ac`.

- **[2026-09-09, FIXED earlier — 2026-09-06 and 2026-09-10 — closed 2026-09-18, live-confirmed by
  Pryme] Two keyboard-nav consistency gaps that were already fixed before this entry was even
  filed, and just never got moved out of TODO.md.** Both items were logged 2026-09-09 as "not yet
  investigated," but reading the actual code this session found each one had a fix already
  committed with its own detailed root-cause comment still sitting in place — the TODO entry had
  simply gone stale rather than being closed at the time.

  **Settings' Themes-tab interval options had no Tab-focus indicator** ("Tab in Settings doesn't
  underline the interval options. Enter selects them, but they are never indicated"). Fixed
  `3015945`, 2026-09-06 — three days BEFORE this TODO entry was filed. `themes.py`'s
  `QWidget#settings_panel[kbdnav="true"] QLabel#theme_interval_label:focus { border-bottom: ... }`
  rule is the real fix; its own comment already documents that `text-decoration: underline` was
  tried first and confirmed inert on `QLabel` via direct offscreen pixel comparison, with
  `border-bottom` used instead as the actual working substitute. Live-confirmed by Pryme this
  session with a screenshot showing "5" underlined while tabbed to.
  **Speed panel's Tab order skipped Default Speed until after Smart Rewind.** Fixed `e3e8145`,
  2026-09-10 — one day after this entry was filed, evidently without the entry being closed at the
  time. Root cause, per that commit's own comment in `panels.py`'s `panel_tab_widgets`: Speed's
  Default Speed row is deleted and rebuilt on every panel open (`_rebuild_def_speed_row`, called
  from `_start_speed_entry`), so its buttons become the NEWEST entries in Qt's internal
  child-object list — `findChildren` order reflects recreation order, not layout order, the
  moment anything in the panel gets rebuilt after construction. Arrow-key navigation was already
  immune (`flat_panel_rows` reads the real `QVBoxLayout`/`QHBoxLayout`/`QGridLayout` structure via
  `itemAt`, not `findChildren`) — Tab was the only consumer still using the fragile walk. Fixed by
  making `panel_tab_widgets` delegate to `flat_panel_rows` for Speed/Sleep/Sprint instead of its
  own `findChildren`-based walk.

  Both closed on Pryme's own confirmation this session ("Both fixed") rather than fresh
  diagnosis — the investigative work here was locating the pre-existing fixes and their commits,
  not producing new ones.

- **[2026-09-08, FIXED 2026-09-18, not yet live-verified by Pryme] Library keyboard nav didn't
  yield to mouse hover during pagination, and its 1-per-row keyboard-selection tint used its own
  separate color instead of matching mouse hover.** Reported as the Library-specific instance of
  the 2026-09-15 hover-pickup/most-recent-input-wins pass, which had deliberately NOT extended to
  Library: "Library doesn't get it correctly either. Pagination makes it jump to the mouse."
  Pryme's own framing of the underlying principle, worth keeping on record: "Make the keys pickup
  from where the mouse is, and make the keys win unless the mouse hovered over something else.
  This principle should be observed throughout the app with a holistic approach."

  Precise symptom, from Pryme directly: "if the mouse is hovering and stationary over any row
  that is not the first or the last row, that row is visited after pressing up or down keys
  depending on the direction. The same for PgUp and PgDn. Mouse already on the last row, going
  down is smooth and straightforward. Some other row, it jumps there, making you have to press
  PgDn twice." Root cause: `LibraryPanel._on_view_entered` (Qt's `entered` signal) treated every
  call as genuine mouse intent and unconditionally reassigned `currentIndex()` — but `entered`
  also re-fires when `scrollTo()` moves content underneath a PHYSICALLY STATIONARY cursor, which
  is exactly what every keyboard page/line move does (`_flash_keyboard_selection`/
  `_flash_keyboard_selection_list`'s own `scrollTo(index)` call). A keyboard PageDown would move
  `currentIndex` correctly via Qt's native handler, then immediately have it silently overwritten
  by a synthetic `entered` call resolving to whatever row the mouse geometrically ended up over
  after the scroll — explaining both "jumps to a mid-list row" and "press PgDn twice" (the first
  press's real effect was immediately clobbered).

  Fixed by porting `StatsRowListView`'s already-proven jitter-tolerant poll mechanism
  (`stats_panel.py`, itself built for this exact bug shape) to `LibraryPanel`, in shape rather
  than reinvented: `_enter_kbdnav_hover_mode()` (called once, from `_on_keyboard_nav_moved` — the
  single choke point every keyboard-driven `currentIndex` change already routes through) arms an
  anchor at the cursor's current position and silences `_on_view_entered` entirely; a repeating
  60ms poll (`_on_kbdnav_hover_poll`) is the ONLY path that can hand hover back to the mouse, and
  only once the cursor has moved past a 3px jitter tolerance AND rests over a real, different row.
  Confirmed the ordering is safe: native `QListView.keyPressEvent` (which does NOT itself scroll,
  since `setAutoScroll(False)` is set) runs before the poll is armed, but the actual `scrollTo()`
  call — the thing that can trigger a spurious `entered` — happens inside
  `_flash_keyboard_selection[_list]`, called from `_on_keyboard_nav_moved` AFTER the poll is
  already armed. This also resolves a second symptom filed nearby in TODO.md ("`Alt+Enter` opens
  the book under the mouse rather than the keyboard-selected one" and "PageUp/PageDown produce two
  highlights") — both were the same root cause (`currentIndex` being silently stolen by a stray
  `entered` call), not separate bugs.

  **Second, smaller fix bundled into the same investigation, confirmed by Pryme directly**: of the
  five view modes, only 1-per-row still had its own separate keyboard-selection tint
  (`library_item_keyboard_color`/`_alpha`, default `accent`/0.25) — List already reuses the
  mouse's own hover-fade mechanism, and 2-per-row/3-per-row/Square dropped their own tint back in
  2026-07-09 in favor of reusing the same duration/progress overlay mouse hover already shows
  ("2, 3 and 4 modes don't actually have similar highlights. They activate the overlay, which
  works as the focus indicator" — Pryme's own confirmation this session). 1-per-row's
  `_kbd_base_color` now derives from `library_item_hover_color`/`_alpha` (the SAME style/alpha
  mouse hover uses) instead of the separate keyboard keys, which no theme dict ever actually set —
  they were pure dead fallback-to-`accent` the whole time. The two dead keys were removed from
  `themes.py`'s doc block; no theme dict entries existed to remove.

  Both fixes committed together (`9058136`). Full pytest suite green. **Not yet live-verified by
  Pryme** — both are exactly the class of change (visual color, and a live mouse/keyboard
  interaction bug) that needs eyes on the real running app, not just tests, per CLAUDE.md's own
  rule on visual/interaction matters.

- **[2026-08-09, FIXED 2026-09-18, live-confirmed by Pryme] Stats Day/Week/Month row title elision
  truncated well before the row's real right edge, even when nothing else on that line needed the
  space.** Confirmed visually by Pryme comparing Week and Month side by side: "Blood of Amber: The
  Chronicl..." (Week) vs. "...Chronicle..." (Month), "David Foster Wall...". Not a migration
  regression — `_STATS_TITLE_WIDTH`/`_STATS_AUTHOR_WIDTH` (fixed pixel budgets, `stats_panel.py`)
  predate the Day/Week delegate migration; it only became visible from direct side-by-side
  comparison once multiple tabs were showing the same books.

  The TODO entry originally called for porting Library's full invasive elision (title/author share
  space dynamically, with a further hover-expand interaction). Asked Pryme directly whether he
  wanted that full mechanism or a simpler fix scoped to just the truncation complaint — he chose
  the simpler option: no hover-invade added to Stats rows, just let title/author use real free
  space instead of a fixed cap.

  **First attempt was a live-confirmed no-op — root cause was mis-scoped.** `title_w`/`author_w`
  were widened from `min(_STATS_TITLE_WIDTH/_STATS_AUTHOR_WIDTH, ...)` to
  `min(content_w - trailing_budget, max(_STATS_TITLE_WIDTH/_STATS_AUTHOR_WIDTH, real_text_width))`
  — the fixed constants became a floor instead of a ceiling. Pryme reported no visible change.
  Root cause: `trailing_budget` was still the fixed `CLOCK_W`(50px)/`PROG_W`(98px) constants, and in
  a real row (measured 186px `content_w`) `content_w - SPACING - CLOCK_W` (130px) was already *below*
  the old fixed title cap (134px) — so `min(title_max, ...)` was clamped down by `title_max` before
  the new floor logic ever had anything to expand. The actual waste was never the title's own cap;
  it was `CLOCK_W`/`PROG_W` reserving their full fixed budget regardless of how much space the real
  clock/prog text ("14m" vs. the 50px budget sized for "23h 59m") actually needed.

  **Real fix**: `clock_w`/`prog_w` are now `min(CLOCK_W/PROG_W, max(floor, real_text_width + 2))` —
  sized to the row's ACTUAL clock/prog text, floored (`_STATS_CLOCK_MIN_WIDTH=30`,
  `_STATS_PROG_MIN_WIDTH=40`) so a short/empty string can't collapse the column to near-zero and
  crowd the title against the row edge — and `title_max`/`author_max` are computed from these real
  (not fixed) trailing widths. Confirmed safe against the original 2026-08-09 anti-jitter rationale
  for the fixed constants: `clock_rect`/`prog_rect` are always anchored so their RIGHT edge sits at
  `content_x + content_w` regardless of `clock_w`/`prog_w` (right-aligned text within a
  variable-width, fixed-right rect), so the numeric columns' visible right edge never shifts row to
  row — only the title/author's own elision boundary varies, which is the intended effect. Also
  removed a duplicate `clock_seconds`/`prog_text` computation that existed twice in the original
  code (once for layout, once for painting) by computing each once and reusing it.
  `QFontMetrics` added to the module's top-level Qt import.

  Full pytest suite green, no regressions. **Live-confirmed by Pryme** after the second fix.

- **[2026-09-17, FIXED 2026-09-18] Sleep timer's end-of-chapter mode never faded out — timed
  mode's fade ratio is a function of wall-clock time remaining; end-of-chapter mode had no
  equivalent at all, snapping straight from full volume to pause the instant it fired.**
  Design worked through with Pryme before writing any code, specifically around the friction he
  raised directly: what happens if the user seeks within the anchor chapter WHILE a fade is
  already showing (e.g. skips from 5 minutes left to 1 minute left) — the naive answer ("nothing,
  the fade just wasn't tracking position at all") was the actual bug.

  **Design, three decisions made explicitly before implementing:**
  1. The fade ratio recomputes fresh every 200ms tick from live `player_pos` vs. the anchor
     chapter's own end — mirrors timed mode's `remaining / effective_fade` exactly, just measured
     in playback position instead of wall-clock seconds. This makes both seek directions correct
     by construction: a forward seek within the chapter (Pryme's exact scenario) makes the very
     next tick more faded; Pryme confirmed a backward seek should let the volume recover too,
     rather than being a one-way ratchet once dipping starts.
  2. Pryme's own follow-up question surfaced a second real gap: what if the chapter is shorter
     than the configured fade duration, or end-of-chapter is armed with very little of the
     chapter left? Timed mode already has an answer for the equivalent case —
     `effective_fade = min(_current_sleep_fade, _total_timer_duration)`, capping the fade window
     at the timer's own total length so an over-long fade setting can't produce a below-zero or
     instant-near-silent start. End-of-chapter mode needed the same cap, but there's no fixed
     "total duration" — added `_sleep_eoc_distance_at_arm` (`anchor_end - player_pos` at the
     moment Sleep is armed), the direct positional mirror of `_total_timer_duration`.
  3. Whether a backward seek PAST the original arm point should reopen a wider fade window (a
     fresh, larger cap) or leave the original cap frozen — decided to freeze it for the whole arm
     cycle, exactly matching how `_total_timer_duration` itself is set once at arm time and never
     recomputed for timed mode either. One consistent rule between the two modes.

  **Implementation** (`sleep_timer.py`): `_sleep_eoc_distance_at_arm` set in
  `_do_arm_sleep_timer`'s `end_of_chapter` branch (reusing `update_timer_state`'s own
  `anchor_end` derivation — next chapter's start, or total duration if the anchor is the last
  chapter), cleared in `disable_sleep_timer` alongside `_sleep_eoc_anchor`. `update_timer_state`'s
  EOC branch gained an `else` off the existing `reached_end` check, computing
  `remaining = anchor_end - player_pos` and `effective_fade = min(_current_sleep_fade,
  _sleep_eoc_distance_at_arm)` then `set_fade_ratio(remaining / effective_fade)` when within the
  window — same shape as timed mode's fade block, deliberately not a shared helper (the two
  differ in what "remaining" and the cap actually are, and the existing code doesn't share one
  between them either).

  New regression test (`tests/test_sleep_eoc_fade.py`, 5 tests, no Qt/mpv — binds the real
  unbound `update_timer_state`/`_do_arm_sleep_timer`/`disable_sleep_timer` methods to a
  lightweight fake, the same pattern `test_book_detail_panel_keys.py` uses for widgets too
  expensive to construct for real in a unit test) pins all three decisions: forward-seek fades
  further, backward-seek recovers, the arm-time cap holds even against a backward seek past the
  arm point. Full suite green (`pytest tests/`, no regressions). Not yet live-verified by Pryme —
  next real sleep-timer session should confirm the fade sounds right, not just that the math
  checks out.

- **[2026-09-08, FIXED 2026-09-17, live-confirmed by Pryme] Library scan focus strand —
  root-caused and fixed; the ORIGINAL
  THEORY WAS WRONG.** Originally reported as "Rescan clicked, Esc closes Settings while the scan
  is still running, then Space/arrow keys are no-ops," with a working theory that
  `_set_scan_buttons_enabled(False)` moving focus to a sibling scan button was the culprit — that
  theory was investigated, found not to reproduce synthetically, and a diagnostic
  (`[FOCUS-STRAND-TRACE]`) was left in `app.py`'s `_focus_allows_global_shortcuts()`, gated on "no
  panel open AND focus still panel-local," to catch the next live occurrence.

  **Pryme reproduced it live on 2026-09-17 and the trace DID fire** — but pointed at something
  completely different: the stranded focus owner was `fabulor.ui.tag_manager._TagBookGrid`, a
  Tags-panel widget, not a scan button. Tracing the log showed Tags had been closed **31 minutes
  earlier**; the strand had been sitting invisible the whole time, and the scan/Settings-close
  sequence in the original report was just the first moment `_focus_allows_global_shortcuts()`
  happened to run its check while no panel was open — a trigger for the *diagnostic*, not the
  *bug*.

  **A second, more careful repro then broke the original diagnostic entirely**: Pryme reproduced
  the same dead-keys symptom again, but this time `[FOCUS-STRAND-TRACE]` never fired at all.
  Targeted instrumentation added to `tag_manager.py` (`showEvent`/`hideEvent`/`_open_tag`/
  `_show_list`/`eventFilter`, all temporary, all removed once root-caused) caught the real
  mechanism directly: `TagManagerWidget.refresh_books()` (called unconditionally by
  `_on_scan_finished` → `app.refresh_tag_manager()` on every completed scan, among several other
  call sites) called `self._open_tag(self._current_tag)` whenever `_current_tag` was set — with
  **no check that the panel was actually visible**. `_current_tag` is deliberately never cleared
  on close (a reopen should land back on the same tag), so ANY scan finishing after a Tags visit,
  no matter how much earlier, re-triggered `_open_tag()` — which calls
  `QApplication.instance().installEventFilter(self)` and `_book_grid.setFocus(...)` as real side
  effects, reinstalling the app-wide filter and re-focusing `_TagBookGrid` even though the panel
  was genuinely closed (`self.isVisible()=False`, confirmed directly in the trace,
  `[TAG-FILTER-TRACE] _open_tag: installEventFilter self.isVisible()=False panel_visible=False`,
  fired 267ms after `_on_scan_finished`). From that point, `TagManagerWidget`'s own
  `QApplication`-wide event filter — which Qt runs BEFORE `MainWindow`'s own filter, since it was
  installed more recently — silently swallowed every arrow key app-wide before
  `MainWindow.keyPressEvent` (and therefore `_focus_allows_global_shortcuts`) ever saw them. This
  is exactly why the second repro produced dead keys with zero `[FOCUS-STRAND-TRACE]` hits: the
  original diagnostic could only ever catch cases where the key reached `MainWindow` at all, and
  this mechanism guarantees it never does.

  **Both of Pryme's repro observations are fully explained by this mechanism**: "didn't work with
  a fresh start without visiting Tags" — `_current_tag` is never set, so `refresh_books()` is a
  no-op; "the second scan after visiting Tags made it stranded" — any scan after a Tags visit
  retriggers it, reliably.

  **Fix** (`tag_manager.py`, `refresh_books()`): gated the `_open_tag()` call on `self.isVisible()`
  in addition to `self._current_tag` being set — `if self._current_tag and self.isVisible():`.
  `refresh_books()`'s only job is keeping an already-displayed tag's book grid current after a
  scan; there is nothing to refresh, and no side effects to trigger, when the panel isn't on
  screen. All temporary `[TAG-FILTER-TRACE]` instrumentation removed once the mechanism was
  confirmed. `pytest tests/ -k tag` green (29 tests, no new test added for this specific gap — the
  bug requires a real scan-finished signal + prior tag visit + panel-closed state to reproduce,
  which the existing test doubles don't model; worth a dedicated regression test in a future
  session if this area is touched again). **Live-confirmed fixed by Pryme** — retested the exact
  repro (visit a tag, close Tags, run a scan) and keys stayed responsive.

  **The original `[FOCUS-STRAND-TRACE]` diagnostic is left in place, not removed** — it's a
  general-purpose "no panel open, something still holds focus" catch-all that could still be
  useful for a genuinely different future occurrence, and it did correctly catch and disprove the
  original theory even though it wasn't (and structurally couldn't have been) the tool that found
  this actual bug.

- **[2026-09-17] CLOSED: Library 2-per-row grid doesn't fully fill available whitespace.** Confirmed
  fixed by Pryme directly — the layout looks right now. No commit is cited here because the entry
  was caught stale during a routine check of the HTML triage view rather than traced to a specific
  fix; if the exact commit that resolved it is ever needed, `git log -- src/fabulor/ui/library.py`
  around the 2-per-row cell-sizing constants is the place to look.

- **[2026-09-17] CLOSED: sidebar mouse-wheel conflict over the cover art area — turned out to be a
  documentation/framing mistake, not a code bug needing further work.** Pryme originally logged:
  "when the sidebar is open, mouse wheel over art area both closes it and hits the volume... behavior
  to be decided," with a stated lean toward "closing the sidebar if it is over the art area, then
  manipulating the volume as usual with the next flick." Investigation found `visual_area`'s wheel
  branch (`app.py:4031`) was the one wheel-active zone missing the `panel_manager.dismiss_sidebar()`
  call the other two (`speed_button`, `chapter_progress_slider`) already had before their own action,
  same event — added it to match, **same-flick** (dismiss then nudge volume, no `return` in between,
  identical to those two zones' existing pattern). The fix was scoped and confirmed with Pryme via
  AskUserQuestion at build time as "same-flick, matching the pattern" — but the TODO.md entry
  recording it was written sloppily, restating the ORIGINAL "close now, volume on the next flick"
  lean as if that were what got built, when only the same-flick version was ever implemented.
  Pryme tested live post-fix (confirmed fresh app launch, not a stale process) and reported "same
  behavior as before" — correctly, since `_nudge_volume` always ran regardless of sidebar state both
  before and after this change; only the (functionally invisible in this exact repro)
  `dismiss_sidebar()` call was new. On reflection, asked directly, Pryme said he has no strong
  preference between "close-then-volume-on-next-flick" and "close-and-volume-same-flick" — the
  same-flick behavior as built is fine. Closed on "acceptable as built and live-tested," not on
  "matches the original ask," since the original ask was itself mis-scoped in the entry's own first
  draft. Lesson for next time: when an entry's own text later gets contradicted by a live report,
  re-derive what was ACTUALLY built and ACTUALLY confirmed with the user at build time, rather than
  trusting the entry's own retrospective summary of itself.

- **[2026-09-16] CLOSED (corrects the original 2026-07-15 entry's scope): Undo doesn't return to
  the true origin after a rapid spree of small seeks.** The 2026-07-15 entry narrowed this live to
  "Next/Prev specifically — every other undo/restore path correctly returns to the true origin" and
  left the root cause undiagnosed. That narrowing turned out to be an artifact of which repro had
  been tried, not the actual scope: the real root cause, found 2026-09-16, was general to EVERY
  seek-driven call site that gated its own call to `save_seek_position` on that single seek's own
  displacement exceeding a threshold (`60 * speed`) — `handle_next`/`handle_prev`, chapter-list
  click, slider release/right-click, and chapter-slider release all shared the identical shape.
  Next/Prev was simply the easiest to trigger (small chapter-to-chapter jumps make the "spree of
  small seeks that individually never qualify" case common), not a special case. Root cause: a
  caller-side gate that skips calling `save_seek_position` entirely when a single seek doesn't
  qualify also skips capturing the coalescing anchor for that seek — so whichever LATER seek in the
  same spree happens to individually qualify captures ITS OWN start position as the anchor, a
  mid-spree position rather than where the spree began. Fixed by moving the distance decision INTO
  `save_seek_position` itself: the anchor is now captured unconditionally on every call within a
  live coalescing spree, and only the "show the overlay" decision is gated on CUMULATIVE distance
  from that anchor. Two related follow-up bugs found and fixed the same session: the long-skip
  buttons and `|<`-to-restart showed Undo for seeks that didn't actually move (near-EOF silent
  refusal, or a trivial move already at the start) — fixed by reading `time_pos` back after
  `seek_async` rather than trusting the pre-computed target; and the chapter-slider wheel scrub (and
  later, on request, regular skip taps/holds too) showed Undo on every single tick regardless of
  size — given the same standard distance gate, so a spree of small ticks now correctly earns Undo
  only once cumulative distance crosses 60s. Full detail: CLAUDE.md's "Undo must anchor to a seek
  spree's start" rule and its two follow-up rules; `tests/test_undo_position.py`. Commits `3fe85a0`,
  `693274f`, `651c557`, `1a6e633`, `df1923e`. Live-verified by Pryme across all four input
  modalities (Next/Prev, long-skip/restart, wheel scrub, regular skip taps/holds).

- **[2026-09-17] CLOSED by Pryme's own report (a month of real use, zero recurrence): the
  punch-through-FLASH collision.** The spurious-`enterEvent` heartbeat's two triggers were fixed
  2026-07-21 (`1a00abd`) and verified live at the time. The underlying punch-through-FLASH itself —
  a real, event-driven `main_window.grab()` landing right after a restyle against Qt's
  post-restyle repaint/repolish backlog, measured live with outliers up to 357ms — stayed open
  through several rounds because it was "never fixed, only reduced in frequency and de-amplified,"
  and the decisive restyle-and-grab-coinciding capture this item always called for was never
  actually run (a 2026-07-27 13s idle capture was explicitly noted as inconclusive — too short,
  too idle to have a real chance of catching it). Closed 2026-09-17 on Pryme's direct report: "Never
  seen once since the blur branch was done with. More than a month." The transport-bar blur overlay
  went through a substantial rework across 2026-08-01 through 2026-08-18 (park/unpark, manual
  hover-paint into the frost — see the "CLOSED: transport-bar frost hover/pressed/tooltip saga"
  entry below) that concluded around 2026-08-18; git history confirms no further changes to
  `transport_bar_blur.py` until 2026-09-08 (an unrelated focus fix), consistent with "the blur
  branch was done with" over a month before this closure. This is sustained real-use observation,
  not a targeted capture — the open question this entry always carried (whether a recurring flash
  would be the live main window or the overlay's grabbed pixmap) was never answered and would need
  re-investigating from scratch if this ever resurfaces.

- **[2026-09-17] CLOSED by Pryme's own soak testing: theme-bleed, both halves.** Two entries
  (2026-07-21) each said "verified fixed with blur ON, not yet soak-tested" and were held open
  pending a longer soak: (1) hovering a swatch to preview then closing the panel, repeatedly,
  bleeding the preview color into the whole live main window instead of reverting — fixed
  2026-07-20 via two independent causes closed the same day (state-read bypass in
  `_set_bg_suppressed`, hover-unaware blur grab in `refresh_dirty`; NOTES.md "Theme-bleed Pass 1 +
  Pass 2"); (2) the `complete_main_fade()` fix for the same underlying symptom, verified separately
  since the bug's own reproduction was inconsistent (sometimes immediate, sometimes ~5 minutes).
  Pryme confirmed 2026-09-17: "Theme bleed is closed. I have been soaking it for weeks." Both
  closed on that basis. Explicitly distinct from, and does NOT close, the punch-through-FLASH
  collision (`main_window.grab()` landing right after a restyle against Qt's repaint/repolish
  backlog) — that item is separate, was never fixed (only reduced in frequency), and stays open in
  TODO.md under "Right-click / theme-restyle performance." Also does not resolve the untriaged
  "general responsiveness reported slow after this fix landed" follow-up, kept open separately.

- **[2026-09-17] CLOSED: "Cover art based theme" right-click doesn't activate from Off mode when no
  cover theme has been built yet.** Reported by Pryme directly, correcting a wrong "already
  shipped" claim from the same day's staleness audit (see the correction note above). Root cause:
  `apply_cover_theme` (`theme_manager.py`) bare-returns via `clear_cover_theme()` whenever mode is
  Off, without ever building `theme_dict`/setting `self._cover_theme` — so for a book that's been
  Off the whole session, `self._cover_theme` stays `None`. `_on_cover_pool_btn_right_clicked`'s
  `if not self._cover_theme: return` guard then made right-click silently do nothing in exactly
  that state, even though left-click (`_on_cover_pool_btn_clicked` → `set_cover_art_mode`) already
  builds the theme on-demand via `apply_cover_theme(pixmap, user_initiated=True)` when switching
  Off → With pool. Pryme's own framing of the fix: "it is not clear if the user wants to set With
  pool or Exclusive [when right-clicking from Off]... We can make the right click on cover art
  theme label select the With pool option if Off is selected." Fixed by having
  `_on_cover_pool_btn_right_clicked` call `set_cover_art_mode("with_pool")` when `_cover_theme` is
  None and mode is Off, before its existing activation logic — reuses the same on-demand build path
  left-click already uses rather than duplicating it. `pytest tests/ -k "theme or cover"` green
  (no dedicated test existed for this handler; none added, per no test infra covering it was found
  to extend). Live UI verification not yet done by Pryme.

- **[2026-07-21, FIXED 2026-09-18, live-confirmed by Pryme] "Cover art based theme" hover doesn't
  preview from Off mode — the hover half of the sibling right-click fix directly above.**
  `_on_cover_pool_btn_hovered` (`theme_manager.py`) early-returned whenever `self._cover_theme` was
  `None` — which is unconditionally true in Off mode: `clear_cover_theme()` nulls it on every path
  that switches to Off (`_on_cover_pool_btn_clicked`, `set_cover_art_mode`, and
  `apply_cover_theme`'s own `mode == "off"` branch), so hovering the "Cover art based theme" entry
  while Off was selected was always a silent no-op, with no exception. (Live investigation initially
  chased a false lead: Pryme first reported hover working after "With pool → Off" but not after
  "Exclusive → Off" — a real, reproducible-sounding asymmetry that contradicted the code, which has
  no such branch. Added `[COVERHOVER-TRACE]` instrumentation to settle it with evidence rather than
  re-theorize from the source per usual practice; before the trace was even needed, Pryme retested
  more carefully and retracted the claim himself — "It is not previewed when going back to Off. I
  think I confused it with a similar looking theme." The code was right the whole time.)

  Design decision (Pryme, 2026-09-18), settling the open question the original entry deliberately
  left unresolved: hover-from-Off should preview transiently, like every other theme swatch's
  hover, and must NOT commit the mode the way a left/right-click on the same button does. Fixed by
  building a theme dict from the current cover pixmap on demand, purely for the preview call
  (`_on_theme_changed(theme_dict, save=False, fade_ms=fade, hover=True)`) — `self._cover_theme`,
  `self._cover_theme_active`, and the stored config mode are never touched by this path, so the
  existing unhover snapback (`_on_theme_unhovered`) needed no changes: it already reads those same
  two fields and correctly falls through to reverting to `self._current_theme_name` when both are
  unset, exactly the same as leaving any other unselected swatch's hover. Trace instrumentation
  fully removed once the real cause was confirmed live. `pytest tests/ -q` green, pyflakes clean.
  Commit `5f0c45c`.

- **[2026-09-17] CLOSED: two "FIXED" bullets sitting under "Settings keyboard-focus regressions
  found while testing Tags," same class of gap as the entry below (a done-status note left in the
  open-work file).** Both were flagged `— FIXED` in their own text and had nothing outstanding:
  (1) **Excluded Books focus strand.** Un-excluding the LAST remaining book drops
  `ExcludedBooksPopup.book_count` to 0, and `reposition()` hides the popup entirely in that case —
  if the popup itself held real Qt focus, `hide()` stranded it with nothing to reclaim it,
  permanently blocking global shortcuts until a mouse click reset focus elsewhere. Fixed in
  `_on_excluded_book_restored` (app.py) by redirecting to the same target
  `_on_excluded_books_exit_upward` already uses on a normal Up-out-of-the-popup exit. (2)
  **Speed/Sleep/Sprint "ramp-up" buttons' highlight not clearing.** Each panel's per-instance ramp
  stylesheet (`_apply_preset_ramp_colors`) had a bare, unscoped `QPushButton:focus` rule for the
  keyboard-cursor highlight; these buttons keep real Qt focus even after the traveling marker
  itself stops being drawn, so the bare `:focus` rule kept matching and the highlight stayed lit
  indefinitely. Fixed by scoping the rule to `[kbdnav="true"]` in all three panels. The heading
  itself stays open in TODO.md — its middle bullet (the Library-scan focus strand) is a genuine,
  still-unreproduced live bug — only these two flanking done-status bullets are archived here.

- **[2026-09-17] CLOSED: "Book Detail panel blur timing" heading — a fourth instance of the same
  gap, caught during a follow-up triage pass rather than by a fresh audit.** Its sole entry
  described the park/unpark fix (`fix/book-detail-blur-park`, merged) addressing both original
  2026-08-01 entries plus the same-day stale-parked-frame follow-up (`a9dfb06`), with nothing left
  outstanding — the entry's own last sentence already pointed at TODO_ARCHIVE.md for the closure
  record, which is what tipped this off as the same "done-status note sitting in the open-work
  file" shape as the three above. Closed outright; the closure records it already pointed at
  (`a9dfb06`, and the "[2026-08-14] Book Detail panel blur timing" original entries) remain
  elsewhere in this file.

- **[2026-09-17] CLOSED: "Keyboard navigation — remaining surfaces" status note — a pure done-status
  entry that was never actually open work, missed by the same-day staleness audit's own edit.** The
  2026-09-17 audit corrected this entry's stale "not merged" branch reference (`c2023e1` merged
  `feature/traveling-focus-marker` on 2026-09-10) but left the whole heading sitting in TODO.md — an
  "open work" file — describing something with nothing left outstanding: "The whole Settings panel
  ... plus Speed, Sleep, and Sprint are all arrow-navigable ... `disable_sleep_btn`'s and
  `disable_sprint_btn`'s missing-hover gaps ... were both closed this pass ... no longer an open
  item." Pryme caught it directly: "From this wording, I can't see anything outstanding. What am I
  missing?" — correctly, nothing. This is the same class of gap the audit was supposed to be
  hunting for (an entry whose own text says "done" left un-archived), and the audit fixed the
  factual claim inside the entry without asking whether the entry belonged in TODO.md at all.
  Closed outright; the underlying facts (arrow-nav shipped 2026-09-07, hover-gap fixes bundled into
  that pass) are already documented in CLAUDE.md's "What's Built" section, so nothing is lost by
  removing this pointer.

- **[2026-09-17] CLOSED, staleness-audit batch: eleven TODO.md entries found already fixed/shipped
  by later commits, never moved out.** Found via a full audit of TODO.md against git history and
  CLAUDE.md's changelog (2026-09-17). Grouped here as one batch since each was independently
  confirmed against a specific commit or current source, not against each other:

  1. **Diacritic-insensitive library search** [2026-09-08] — fully implemented by `612a946` ("feat:
     add diacritic-aware search and sort to the library", 2026-09-10): `_diacritic_aware_find`/
     `_diacritic_char_matches` in `ui/library.py`, wired into `_apply_filter_and_sort`. The branch
     this entry said to wait for (`feature/traveling-focus-marker`) merged the same day.
  2. **`feature/traveling-focus-marker` "not merged" references** (three places in TODO.md) —
     merged via `c2023e1` on 2026-09-10 (`git log main..feature/traveling-focus-marker` is empty).
     Further keyboard-nav work shipped directly on `main` afterward (`513631e`, 2026-09-15).
  3. **"Traveling focus marker must be keyboard-only, not mouse-activated"** [2026-07-10] —
     implemented; `app.py`'s `_set_keyboard_nav_active`/`_update_focus_marker` has the full
     `TabFocusReason`/`MouseFocusReason` modality-ownership design, matching CLAUDE.md's
     2026-09-03/04 changelog entry.
  4. **"Keyboard-selection focus indicator is nearly invisible"** [2026-07-09] — solved by the
     now-shipped traveling-focus-marker feature (`ui/focus_marker.py`, wired app-wide).
  5. **"Stats Day/Week/Month sub-nav and Tags panel keyboard nav — deferred, larger scope"**
     [2026-07-12] — Tags panel nav shipped (`_handle_tag_list_keys`/`_handle_thumb_grid_keys` in
     `tag_manager.py`, 2026-09-13/15 per CLAUDE.md); Stats' own "⚙" tab got `_handle_stats_arrows`
     (2026-09-08). Narrower residual (Day/Week/Month `‹`/`›` prev/next buttons specifically) kept
     open in TODO.md under "Panel focus / keyboard navigation," reworded to reflect only that gap.
  6. **History tab `_history_scroll` row-height viewport quantization** [2026-07-11] — fixed by
     `b20a1ff` ("fix: eliminate History tab row clipping and keyboard-nav scroll drift",
     2026-08-12) via `layout.addSpacing(3)` making the viewport an exact multiple of the row
     height (`book_detail_panel.py`) — shipped without the tags-gutter-work dependency the entry
     said blocked it.
  7. **Book Detail blur "stale parked frame while parked and book excluded/cover changed"**
     [2026-08-14] — fixed same day by `a9dfb06` ("fix: invalidate a parked frame when content
     changes beneath it"), implementing the `_parked_frame_invalid` flag the entry proposed almost
     verbatim; confirmed present in `transport_bar_blur.py`.
  8. **Book Detail blur "opening slide drops blurred window too early"** [2026-08-01] — fixed by
     the park/unpark mechanism; `park_for_panel`'s own docstring in `transport_bar_blur.py`
     explicitly states it fixes "a visible crisp frame on both the open and the close."
  9. **Book Detail blur "closing reveal-scanner is intermittent"** [2026-08-01] — the
     reveal-scanner mechanism no longer exists in source at all (superseded outright by park/
     unpark, which the "Book Detail panel blur timing" section of TODO.md already noted does not
     use it).
  10. **Three-state panel background "clicking an option has perceptible lag, not yet
      investigated"** [2026-07-28] — investigated and partially fixed by `149c647` ("perf: scope
      the backdrop-mode restyle to the surfaces that read the panel alpha", 2026-08-02, days after
      the entry was written): cut from ~1040ms to ~555ms by scoping the restyle instead of running
      a full pass. A further ~140ms residual (skip-hidden-panels) was deliberately not bundled;
      kept open in TODO.md's Pending section, reworded to describe only that residual. The entry's
      own open question about `blur_enabled` migration is also resolved — `config.py` confirms
      full migration to the three-state `panel_backdrop` key, with the old boolean kept only as a
      one-time backward-compatibility read.
  11. **Volume/muted-icon "don't accept wheel-scroll while visible" and "clicking the muted icon
      should restore volume"** [2026-06-23, both] — both fully implemented in `app.py`:
      `wheelEvent` explicitly handles `volume_slider.underMouse()`/`muted_icon_label.underMouse()`
      (with an inline comment referencing this exact TODO closure), and `_restore_from_mute()`
      implements the "value before manipulation started" capture design (`_pre_mute_volume`),
      wired to `_toggle_mute` (the `m` key), `_on_muted_icon_clicked` (click), and wheel-scroll-up.
      The third sibling entry, "Slider→muted-icon transition is abrupt," is NOT closed by this —
      `_show_volume_overlay` still jumps directly with no transition — and stays open in TODO.md.

  **Correction, retracted the same day it was written:** item 4 of this batch (originally covering
  the "cover art based theme" hover/right-click entry) claimed the right-click-from-Off half was
  "already implemented" via `_on_cover_pool_btn_right_clicked`. That was wrong — Pryme corrected it
  directly: "Not fully implemented. Left click selects the cover art theme, right click doesn't set
  it." Re-reading the handler confirmed Pryme's report, not the original claim: with mode Off,
  `apply_cover_theme` bare-returns via `clear_cover_theme()` and never builds `self._cover_theme`
  for that book, so `_on_cover_pool_btn_right_clicked`'s `if not self._cover_theme: return` guard
  made right-click a no-op from Off whenever no cover theme had been built yet — exactly the
  reported symptom, not a false report. See the separate 2026-09-17 entry below for the actual fix
  applied in response. The lesson: a function existing and being reachable is not the same as it
  producing the claimed behavior in the state the report describes — this should have been
  verified against the specific Off-mode-with-no-prior-cover-theme case, not just confirmed to
  exist.

  Also reworded in place (not archived, since the underlying work is still partially open):
  the "Stats refactor... depth reduction" restyle-perf entry (a same-day-but-later investigation,
  `review/Investigation_260802_restyle_cost_depth_and_narrowing.md`, found depth flat over 2
  months — the depth-reduction framing needs re-verifying against current widget-tree depth,
  possibly already covered by the Stats delegate migration); and the History-tab delete-animation
  "blocked on the above" framing (its blocker, item 6 above, shipped — the animation itself was
  never re-tuned, so it's unblocked-but-not-resumed, not stale in substance).

- **[2026-09-10] CLOSED: Settings/Stats "⚙" tab Right-arrow inconsistency at a row's last
  button.** Reported live 2026-09-09 as "Right arrow is mostly no-op, from Look and Controls it
  goes to the tab" and initially scoped as needing a live `QApplication.focusWidget()` trace to
  diagnose why Qt's native sibling-focus-chain stepping resolved differently per tab. Root cause
  turned out not to need that trace at all, once reframed as a design question rather than a
  diagnosis: `_handle_settings_arrows`/`_handle_stats_arrows` never had a DELIBERATE Right/Left
  model at a row's edge — both deferred to Qt's own native chain (construction order, not the
  visual row model), which is exactly the mechanism `_handle_flat_panel_arrows`'s own comment
  already named as "never actually safe, just lucky" after it caused a REAL escape-to-an-
  unrelated-row bug on Speed/Sleep/Sprint (fixed 2026-09-07). Both methods now use the same
  full reading-order wrap Speed/Sleep/Sprint already had: Right past a row's last item continues
  to the next row's first item, past the LAST row's last item wraps to the tab bar; Left mirrors
  this backward; Down at the last row now wraps to the tab bar (was a swallow); Up from the tab
  bar now lands on the last row (only Down-from-tab-bar existed before). No native-chain
  dependency remains in either method. `7fdd882`.

- **[2026-09-10] INVESTIGATED, NOT RESOLVED: Sleep/Sprint Disable-Cancel button blinks
  highlight→dark→highlight before disappearing.** Root cause fully traced (a live paint-event
  logger, not guesswork): Qt's own `QAbstractButton::mouseReleaseEvent` repaints the button back
  to enabled/hover-visible as part of its internal `isDown()` transition, and only AFTER that
  repaint does it emit `clicked()` — so nothing reachable from the `clicked` slot can suppress it.
  Three fix attempts, each tried live and each failed for a distinct, verified reason: disabling
  on press (kills `clicked()` outright, button gets stuck), disabling in the `clicked` slot or
  fading the hide (too late to help, and the fade version introduced a real focus-jump
  regression), and an opaque click-through scrim overlay (visually worked, but gets permanently
  stuck if the mouse is pressed then dragged off the button before release — a real, natively-
  supported gesture the design never accounted for). Full trace-by-trace writeup, including the
  exact timestamps and synthetic-test evidence for each failure: NOTES.md, 2026-09-10. Left as a
  known, low-priority cosmetic issue — both `sprint_panel.py` and `sleep_timer.py` are back to
  their pre-investigation committed state, no code changes kept.

- **[2026-09-10] CLOSED: Book-detail keyboard shortcut (Alt+Enter/Shift+Enter) consistency across
  panels.** Originally opened 2026-09-08 with two explicit follow-ups after Tags' thumbnail grid
  gained both modifiers as synonyms: (1) give Library's own keyboard nav a matching Shift+Enter
  (it only accepted Alt+Enter); (2) give Speed/Sleep/Sprint's Shift-modifier "other click"
  convention a matching Alt+Enter (it only accepted Shift). Both were deferred to the next session
  pending a decision on whether Alt even made sense outside Tags/Library, discussed and settled:
  Alt+Enter is a real external convention ("get info about the selected thing," e.g. Windows
  Explorer/classic media players' Properties binding) that already matches what Library/Tags use
  it for; Shift+Enter has no comparable external convention, but since it already shipped on
  Speed/Sleep/Sprint and costs nothing to also honor elsewhere, both modifiers are now accepted
  as full synonyms everywhere either existed alone — Library's `_list_key` (`ui/library.py`) and
  `_handle_flat_panel_arrows`/`_handle_panel_grid_arrows` (`app.py`) each OR both modifier checks
  together now, matching Tags' `_handle_thumb_grid_keys` shape exactly.

- **[2026-09-09] CLOSED: confirmation-dialog Escape behavior is inconsistent app-wide.** Originally
  scoped as "not yet started, no sites enumerated" — a full audit (background research agent) found
  nine armed-confirmation sites total: Book Detail's four (remove/exclude book, mark
  finished/unfinished, delete all listening history, per-row delete-session), Tag Manager's
  delete-a-tag, Stats' reset-all-stats, Sprint's reset-all-sprint-data plus a generic
  conflict-confirm overlay, Sleep's own conflict-confirm overlay. Six already handled Escape
  correctly; three did not (Stats' reset, both panels' conflict-confirm overlay) — fixed by moving
  Sprint's/Sleep's Escape handling from a silently-unreachable `keyPressEvent` override into a
  proper `showEvent`-installed `eventFilter` (matching Stats' own already-correct pattern; neither
  panel's widget ever holds real Qt focus, so `keyPressEvent` on the panel itself was dead code).
  The scope then grew past the original ask, per follow-on live requests in the same session: Delete
  now arms three of these confirmations from anywhere on the relevant surface (Stats' reset, Sprint's
  reset, Book Detail's "Delete listening history"); and the whole set was generalized to "any key
  other than Space/Enter dismisses the confirmation and swallows that press," closing a further Tab-
  specific gap that recurred at three Book Detail confirmations (Tab is dispatched inside
  `BookDetailPanel.eventFilter`, which runs before `keyPressEvent`, so a swallow check placed there
  could never see it) and, independently, at Tags' delete-tag confirm (Tab checked ahead of its own
  swallow block). A related, pre-existing subtle bug (`_history_selected_index` could silently point
  at a `'confirming'`-state row without its visual updating) was traced afterward and found already
  closed as a side effect of the swallow-and-dismiss fix — no separate patch needed. Full narrative:
  SESSION.md, 2026-09-09 Session 1. Live-check list: TESTING.md's "Confirmation-dialog keyboard
  consistency" section. Commits `dd3b0e6`, `fc29062`, `9eeddbc`, `ca9036f`, `cab02e4`.

- **[2026-09-08] CLOSED, verified fixed: fill-highlight marker style's selected+focused+hovered
  pattern_button case.** Flagged as unchecked in the same session the `kbdnav_style` fix landed —
  a theme swatch (`#pattern_button[selected="true"]`, ID + attribute selector, higher specificity
  than a bare `:focus`/`:focus:hover`) that is simultaneously the active selection AND keyboard-
  focused AND mouse-hovered was suspected of the same specificity problem plain hover had before
  that fix. Confirmed live-checked (Pryme, next session) and already covered: the `kbdnav_style`
  fix's `[selected="true"]:hover` variant of the `:focus:hover` pairing handles this case too — no
  further work needed.

- **[2026-07-29] CLOSED, not a Fabulor bug: sidebar/theme-swatch right-click dispatch loss.** See
  NOTES.md ("CLOSED, cause is outside Fabulor: right-click loss reproduces on the bare X11 desktop
  with no app involved") for the full account. Right-click misses were independently confirmed to
  reproduce across several unrelated apps (Vivaldi, qBittorrent, VS Code, Calibre) and, decisively,
  on the **bare X11 desktop with no application in the loop at all**. That rules out anything in
  Fabulor's own code as the cause. The `investigate/rclick-contextmenu` branch (the
  `customContextMenuRequested` delivery-mechanism experiment) was discarded — `main` never had it,
  so nothing needed reverting on `main`. The branch itself is kept, not deleted, with the experiment
  and all diagnostic probes (`[EARLIEST]`/`[WCLICK]`/`[RCLICK]`/`[LCLICK]`/`[GUARD-CHAIN]`/
  `[CONTEXTMENU-ARM/RECEIVED/TIMEOUT]`/`[STALL-PROBE]`/`[SETSTYLE-PROBE]`) committed on it as a WIP
  commit, in case any of it is useful again later. Nothing pending on Fabulor's side unless it
  resurfaces with clear evidence it's Fabulor-specific (reproduces in the app but demonstrably not
  on the bare desktop under otherwise-identical conditions).

  **Folded in below: an earlier, narrower write-up of this same symptom** (originally logged
  2026-07-28 as still-OPEN, before the bare-desktop evidence above explained it) — kept for its
  specific diagnostic detail (the contradiction between a logged success and a blank screen, the
  four mechanisms it disproved), now understood to be the same OS/compositor-level issue, not a
  separate open question.

  > *[2026-07-28] Sidebar right-click sometimes does nothing, and the log says it worked.*
  > Right-click the main window with no panel open (the only way to open the sidebar). Nothing
  > appears; the next click opens it. Sometimes takes three.
  > **The contradiction to solve** (captured 21:49:24 with `[SIDEBAR-VIS]`): the click the app logged
  > as a full success — `[RCLICK]` -> toggle `False -> True` -> widget settled at `pos=(0,56)
  > size=(70,200) visible=True hidden=False parent_visible=True` — showed nothing on screen, while
  > the NEXT click logged nothing at all and visibly opened it. **The user's unanswered objection:**
  > if the app thought the sidebar was open after the first click, the second should have logged a
  > CLOSE. It opened instead.
  > **Four mechanisms disproven** (detail in NOTES.md, "OPEN: sidebar right-click sometimes does
  > nothing"): `sidebar.width()==0`, `_on_sidebar_hidden`, `resize_panels`, and widget
  > geometry/visibility at settle — the failing open is byte-identical to a working one on every
  > readable property. Plus the six eliminated earlier in the day for the broader right-click
  > question.
  > **Next measurement, not yet taken:** whether a Paint event is delivered to the sidebar across the
  > slide in the failing case. Everything readable is correct, which points at compositing rather than
  > state — the class this codebase already documents as invisible to offscreen inspection.
  > Probes in the tree: `[RCLICK]`, `[RCLICK-BRANCH]`, `[SIDEBAR-VIS]`.


- **[2026-07-28] CLOSED (live-verified): "my right-clicks are missing" — they were applying one
  step behind** (`4700b31`). Not lost presses: every click reached Qt, the widget and the handler.
  Each applied the PREVIOUS click's theme, because hovering a swatch starts a 375ms preview fade and
  the click ~400ms later stashed behind it — near-universal, since hover-then-click is how the grid
  is used. Fixed by letting a deliberate selection interrupt an in-flight fade (the half explicitly
  left alone when hovers got the same treatment that morning). Verified over a four-minute run: 104
  selections, 104 applied immediately, zero stashed. A DEBUG regression detector remains at that
  site — `grep 'OUTCOME' fabulor.log | grep 'applied=False'` should stay empty for right-clicks.
  Six candidate causes were eliminated en route (hardware, input stack, blur, hit-testing, restyle
  load, animation) — kept in NOTES.md so they are not re-derived.
  **Two adjacent threads also closed (2026-07-28, same session):** (a) the morning's theme-swatch
  log-vs-eyes disagreement (log said 89/90 clicks applied distinct themes while half appeared to do
  nothing) — no longer reproducible after this fix, which is consistent with it having been the same
  one-step-behind bug seen before it was understood; (b) the single 1046ms sidebar drop the 300ms
  slide window did not explain — 30 further app starts with right-clicks, with and without cover-based
  themes, produced no missed sidebar toggles at all. Both put to bed unless they recur; the DEBUG
  regression detector above is how (a) would be spotted again.

- **[2026-07-20] CLOSED (fixed 2026-07-27, live-verified 2026-08-05):
  `refresh_dirty`'s cooldown/hover gates don't re-arm a declined tick.** Both declining gates
  (hover-active, post-restyle cooldown) returned without scheduling any retry, on the documented
  reasoning that "the next real paint picks it up" — the dirty union is deliberately not consumed, so
  a later paint would find it.
  **Why that reasoning did not hold** (static trace, `theme_manager.py`): the hover gate's own
  docstring argued hover-end self-corrects because `_on_theme_unhovered`'s snapback restyle repaints
  the tracked widgets. But the snapback is `_on_theme_changed(..., hover=False)`, and that method's
  no-op guard (`_active_display_theme_internal == theme_name and _is_hover_active == hover`) returns
  early **without calling `_apply_stylesheets`** whenever the requested pair is already the applied
  one — exactly the state after a hover preview was DECLINED here instead of painted: the live theme
  never moved, `_mark_theme_applied` was never reached for the hovered theme, so the snapback is a
  genuine duplicate → guard fires → no restyle → no Paint event → the stranded union is never
  retried. Overlay would hold stale content indefinitely while the app kept running.
  **Fix (`ac87e0a`, 2026-07-27):** `_rearm_after_decline()` / `_fire_rearm()`
  (`transport_bar_blur.py`) — a delayed (`_DECLINE_REARM_MS = 450`, sized above
  `_POST_RESTYLE_COOLDOWN_S` so one retry normally clears the cooldown outright rather than
  spinning) coalescing retry, armed by both declining gates only. Deliberately on its own
  `_rearm_pending` flag, not routed through `_schedule_refresh` — that is the tracker's real-paint
  entry point, and a declined tick must not masquerade as observed paint. A no-dirty tick is not a
  decline and does not re-arm. Cleared in `hide_for_panel`. Pinned by
  `tests/test_blur_decline_rearm.py` (7 tests) — but at the time of that commit, only static-traced
  and unit-pinned, explicitly **not** live-verified (the commit message says so directly): per this
  area's standing rule, offscreen harnesses cannot see compositing defects here, so the actual
  stale-overlay symptom needed a live confirmation the unit tests alone could not provide.
  **Live-verified 2026-08-05** (`tools/blur_rearm_live_probe.py`, a real non-offscreen `MainWindow`
  driven by a script, kept in `tools/` as a diagnostic): opened Settings, hovered a theme different
  from the committed one, then un-hovered back to the already-committed theme — the exact
  no-op-snapback stranding path this fix targets. This organically produced **38 consecutive
  declined ticks** (25 via the hover gate, then 13 via the cooldown gate once the snapback's own
  restyle triggered it) — real repaint pressure from the hover itself, well beyond anything the
  script explicitly drove. The coalesced re-arm retry kept firing through all 38 declines and landed
  a successful `COMPOSITED` refresh once both gates cleared. The overlay never froze. This closes the
  entry as fixed AND live-confirmed, not merely unit-pinned — the gap the original fix left open.
  **Also closes** the related "[2026-07-20] blur overlay's refresh timer permanently stops firing"
  entry below it in the old TODO.md, whose UPDATE 2026-07-27 (b) had already traced this exact
  mechanism as the likely cause without ever reproducing the original screenshot; this live
  reproduction is the confirmation that update was waiting on.
  **Distinct from a SIBLING no-op-guard failure mode** found and fixed separately on 2026-08-03
  (`review/Report_260803_snapback_stuck_theme_fix.md`, `has_settled_waiter`): that fix covers the
  no-op guard firing wrongly when a theme call is deferred via
  `PanelManager.call_when_panels_settled` (the panel-open/blur-animation window) — a different
  trigger of the same underlying guard weakness (`_active_display_theme_internal` trusted as ground
  truth when it shouldn't be), not the `refresh_dirty` gate-decline path this entry covers. The two
  fixes are independent; neither resolves the other's case.

- **[2026-08-05] Transport-bar blur grab volume/cost re-confirmed against July's numbers, no
  regression found.** Investigated in response to a report that the blur "fires too much." Grab
  scope (`self.main_window.grab(padded_rect)`, never a full-window grab) confirmed unchanged from
  July — no drift, unlike the unrelated `mw.grab()` full-window capture found the same night in the
  theme-fade overlay (a different mechanism entirely; see NOTES.md 2026-08-05). Refresh cadence
  confirmed still fully event-driven (`_REFRESH_INTERVAL_MS` no longer exists as a live constant,
  only in a historical comment). Measured over a real ~12-minute session with 32 panel-opens: 590
  total grabs, mean 14.15ms, median 14.95ms, p90 18.77ms, max 72.46ms (first call in process,
  matching this project's documented first-call-elevated pattern) — in line with July's per-call
  cost figures, no evidence of a runaway loop or increased firing rate. The "fires too much"
  complaint is not explained by grab volume or per-call cost; if it recurs, look elsewhere (possibly
  the same general-responsiveness thread flagged in the still-open theme-bleed entry in TODO.md).

- **[2026-07-28] CLOSED (live-verified): sidebar right-clicks discarded mid-slide** (`f0dbc99`,
  `911b4c5`). The re-entrancy guard silently dropped 5 of 25 clicks (20%) arriving inside the 300ms
  slide. The first fix — queueing the toggle — was worse: each replay started a new slide that
  caught the next click, producing eight consecutive toggles at 306-322ms with the sidebar running
  one step behind. Root error was queueing a RELATIVE operation; now defers the desired FINAL state,
  so repeated clicks overwrite and an even number cancels out. Live-confirmed responsive.

- **[2026-07-28 Session 2] CLOSED (live-verified): first theme hover after opening Settings was dead
  ~2s.** Two parts. (1) `8c348b0` — the guard deferred via a flat 700ms retry against a 1500ms
  blur-in, guaranteeing two retry rounds plus up to 700ms of overshoot; replaced with
  `PanelManager.call_when_panels_settled` (~16ms resume) for the animating case only, `_panel_open`
  keeps the timer since it ends on a user action. Deliberately a predicate re-check, NOT a
  `finished` subscription — `stop()` emits no `finished` and `blur_animation.stop()` runs on every
  panel open, so a signal-based resume would be silently dropped (the failure already diagnosed 3x
  against `_fade_anim`). Also fixes the 2026-07-22 starvation: the new arm never restarts a running
  timer, and hover can no longer reach the old one. (2) `434763f` — the remaining ~1.1s was the blur
  itself, so the blur-in is now 400ms when Settings opens onto the Themes tab. Measured: 0ms dead
  window for a hover 400ms+ after open, 366ms worst case, and NO stall (worst frame gap ~17ms,
  identical to baseline). Both live-confirmed; the shorter blur-in does not read as abrupt.
  Full analysis and the disproven alternatives: NOTES.md, 2026-07-28.

- **[2026-07-28 Session 1] CLOSED (live-verified): theme hover previews swallowed, three bugs across six
  commits (`ac87e0a`, `57a7dd0`, `197e112`, `554476b`, `9b8d9df`, `70159d6`, `6eb07ca`).**
  (1) A hover arriving during a **snapback fade** was stashed then discarded — no preview ever
  appeared and nothing retried it. The predicate is now simply `bool(hover)`: a genuine hover
  interrupts ANY in-flight fade, including a genuine selection's settle-fade (that protection had no
  requirement behind it and swallowed previews for 750ms after every click). (2) **`048ae3a`
  reverted** — it keyed on `_is_hover_active`, which means "the last APPLIED theme was a preview",
  not "a hover is live now", so it ate legitimate snapbacks after a real mouse-out. The 775ms
  flash-then-revert it targeted is structural (`_fade_anim.stop()` emits no `finished`) and is now
  handled by clearing the stash at the interrupt site. (3) The **swatch-leave check** ended up back
  where it started: `isVisible()` is the discriminator. Two cursor-delta replacements were tried and
  both shipped regressions (~70 spurious snapbacks; then the 80ms debounce killed ~15x/sec while
  moving). Full analysis: NOTES.md and SESSION.md, 2026-07-28.
  **How to verify live** (the unit suite covers decision logic only; Qt paint/timing is not
  testable here): use the Themes tab normally with a book playing — the blur grab only fires during
  playback, which is what creates the synthetic leaves. Sweep across swatches, sit still on one,
  leave to the dismiss sliver, come back. Then with the app closed (logs rotate at 2MB under DEBUG):
  `grep -c "SWATCH-LEAVE-SUSPECT" ~/.local/state/fabulor/log/fabulor.log` — **must be 0**. That probe
  fires only when a leave is suppressed while hidden AND the cursor is outside `swatch_box`, i.e. a
  real exit that was eaten — the one observation that falsifies the premise. If non-zero, bring the
  lines back rather than patching around them; they carry the cursor position and widget rect.
  **[Superseded 2026-08-05 — do not act on the "must be 0" step above.** The premise was falsified
  live on 2026-08-03; `17d46e2` made the probe detect-and-correct, so a non-zero count is expected
  and handled. See `review/Design_260805_swatch_leave_suspect_correction.md`. Left as the archived
  record.**]**
  Also worth watching: previews appearing reliably while the cursor is in motion (regression 2's
  symptom), and after clicking a theme (the selection-fade case).

- **[2026-07-27] SUPERSEDED by the entry above — the fix described here was reverted 2026-07-28
  (`197e112`); see NOTES.md for why the discriminator was wrong: a theme preview
  self-cancelled ~775ms after appearing, with the mouse sitting still.** Repro: hover outside the
  swatch area, come back onto a swatch, hold still — the preview flashes correctly, then reverts to
  the active theme with no user action. Confirmed PRE-EXISTING (reproduced with the same day's
  declined-tick re-arm fix stashed), so unrelated to that work despite surfacing alongside it.
  **Mechanism** (read from a live DEBUG capture, not theorised — three prior hypotheses all missed
  it): leaving stashes a snapback into `_pending_fade_call` whenever a fade is in flight; re-entering
  and settling applies a genuine preview; `_on_fade_finished` then drains the stash unconditionally
  and replays the obsolete snapback on top, cancelling the live preview. The drain had a discard for
  the OPPOSITE case (`pending[3]` — the 2026-07-21 hover-confinement rule) but no symmetric check
  for a snapback superseded by a live hover; its own trace line was already printing
  `_is_hover_active=True` at that moment, unused. **Fix:** mirror-image discard gated on
  `_is_hover_active and _pending_hover_theme is None` (both halves load-bearing — see NOTES.md).
  Scoped to `_on_fade_finished` ONLY; the other two drain sites are panel-dismiss paths where a
  superseding live hover isn't a real state. `tests/test_superseded_snapback.py` (7 tests).
  **Still to do:** confirm live that the flash-then-revert is gone — it's a visual behaviour and the
  unit tests only pin the drain decision.

- **[2026-07-27] CLOSED (measured, not pursued): blur-grab residual cost.** Re-measured after that
  day's blur fixes and found to be a much smaller problem than first recorded. Kept as a record so
  the analysis is not re-derived; see the reopening bar below before acting on any recurrence.

  **The original characterisation was WRONG in two specific ways** (recorded so they are not
  repeated): (1) "the 50ms `_GRAB_FEEDBACK_SUPPRESS_S` never catches a 64ms loop" — it catches
  **94%** (2655 suppressed vs 157 passed); (2) "all 13 tracked widgets repaint in a synchronized
  self-inflicted burst" — that burst is **gone** once `_compute_bounding_rect` skips hidden widgets.

  **Post-fix measurement** (Settings open, book playing, ~13s idle): 120 grabs/13s (was ~32/s),
  median gap 61ms, **zero full-rect grabs**, cost ≈**3.6% of the main thread** (mean 3.86ms).
  Remaining paint sources are dominated by `chapter_selector` (84) and `play_pause_btn` (36) — a
  scrolling marquee and a playing-state icon, i.e. **genuine content change, not loop-driven**.

  **The 19.11ms outlier was characterised and found to have no condition attached.** Ruled out, each
  by measurement: not the widget or region (its rect `(68,417,164,24)` was the SMALLEST and most
  common, grabbed 83 times at ~2.7ms); not size (area correlates sanely — 7k px→1.64ms,
  51k px→5.80ms, neither near 15ms); not the documented restyle-backlog collision (no
  `_apply_stylesheets` anywhere near it); not a self-inflicted cascade (the preceding paints were
  all correctly SUPPRESSED). Breakdown was `grab_ms=15.28` / blur 3.78 / crop 0.05 — i.e. **`QWidget.grab()`
  itself**, not the blur. Distribution is otherwise tight: p50 3.48ms, p95 6.26ms, p99 8.00ms, and
  **1 of 120** samples above 10ms. Conclusion: environmental tail latency on a synchronous render
  (backing-store realloc / compositor / scheduler preemption), with nothing to fix.

  **REOPENING BAR — deliberately a condition, not a recurrence count.** A single further outlier is
  NOT grounds to reopen; the whole point of this entry is that isolated spikes were already observed
  and explained. Reopen only if a capture shows the spike **correlating with something specific** —
  i.e. one of: (a) it repeatedly lands on a particular widget or rect rather than being spread across
  whichever grab happens to be running; (b) it reproducibly follows a particular app state or action
  (theme change, tab switch, book load, scan, panel transition); (c) it clusters in time rather than
  appearing as isolated samples; or (d) the frequency itself shifts materially — several per
  thousand rather than ~1 in 120. Absent one of those, a recurrence is the same environmental tail
  already documented here. **A user-visible intermittent stutter is independently sufficient** to
  reopen regardless of the above, since that is a symptom rather than a statistic — but capture a
  longer window (minutes, not 13s) before concluding, as one 13s sample can establish "no visible
  condition" but cannot characterise a tail.

  **Still genuinely open and unresolved:** whether the panel `hide()` is strictly necessary for the
  grab. Removing the grab would remove its tail latency too, so this remains the one structural
  improvement available. A prior attempt to avoid it (grab `content_container` + `bg_main` fill) was
  reverted 2026-07-19 because it broke theme hover-preview/snapback for reasons **never diagnosed** —
  confront that first; do not simply re-attempt it. Full detail in NOTES.md (2026-07-27).


- **[2026-07-28] CLOSED: Sleep/Speed preset buttons were translucent, showing the cover art
  through them** (`fa6d301`). Both panels built the ramp as an alpha ramp (75..255) on the accent,
  emitted as `rgba()`; at alpha 75 the first button is ~29% opaque and composited against whatever
  sat behind the translucent panel. Replaced with `preset_ramp_rgb` (`themes.py`) — the same
  progression blended in colour space from `bg_main` toward `accent`, emitted opaque. The old
  75..255 span is reproduced as mix ratios so the look is preserved. Scope note (also in NOTES.md):
  the other `setAlpha` sites are QPainter-drawn against a known surface and are NOT the same bug —
  do not sweep them. `tests/test_preset_ramp.py` (8 tests).

- **[VERIFIED, 2026-07-18] Rapid-switch progress-integrity check against tonight's final
  startup-sequencing state — PASSED, no data-integrity issue found.** Ran the Bug-1/Bug-2-era
  repro (rapid switching between Colorless Tsukuru Tazaki and Sometimes a Great Notion, 00:44-00:46)
  against the committed state (`cd5ec5b` + `0990e00`). Log-confirmed across many rapid switches:
  `_restore_position`'s `book_data.progress` always matched the correct prior value for each book
  (Tazaki → `23307.624886`, Sometimes a Great Notion → `56004.037344...`) on every switch, no
  near-zero transient, no dropped restore. Progress integrity holds.

- **[FIXED, committed `1025b0a`, 2026-07-18] "Theme-ROTATION landing mid-flow-animation" —
  CORRECTED: not a rotation-timer bug at all, it was `clear_cover_theme()`'s revert-to-pool-theme
  path (no cover on the switched-to book) with no stand-down, plus a real second bug it exposed.**
  Originally logged as "theme rotation," but the user later corrected the framing: "Against the
  Day" had no cover art, so the theme change was `clear_cover_theme()` reverting to the pool theme,
  not the independent rotation timer. Two bugs, both fixed, see NOTES.md's 2026-07-18 entry for the
  full trace: (1) `_show_no_cover_state` had no stand-down at all, unlike the has-cover path's
  existing `is_any_panel_visible()` defer — fixed via a new `_PENDING_CLEAR_COVER_THEME` sentinel;
  (2) that fix exposed `_run_deferred_restyle` never checking `_fade_in_flight`, only the flow
  animation, so the fade the reverted-theme starts could still get its flush landed mid-fade if a
  fast-loading (no-cover) book's own flow animation finished first — fixed by adding the
  `_fade_in_flight` guard condition and wiring `_on_fade_finished` to re-trigger the check. Live-
  verified: cover→placeholder switch, cover-art-based theme ON, fade now completes smoothly.

- **[VERIFIED, 2026-07-18] 4-condition × 10-sample worst_gap matrix (VT/ON, VT/OFF, M4B/ON,
  M4B/OFF) re-run against the fully-fixed final state (all five bugs committed) — PASSED, all
  four conditions clean.** 10 samples/condition judged sufficient rather than the original 30 —
  the earlier 30-sample runs were specifically needed to detect an intermittent timing race (scan
  duration vs. animation duration); with that race now removed at the source (no scan on normal
  launch), a smaller sample is enough to confirm the healthy baseline holds, not to hunt for a
  rare collision. Results: VT/OFF 51.8ms/34.2ms median (max 70.1/50.5), VT/ON 50.3ms/33.1ms median
  (max 60.8/47.0), M4B/OFF 41.0ms/25.2ms median (max 61.2/44.4), M4B/ON 32.3ms/17.1ms median (max
  48.8/40.2) — all four in the same healthy ~30-70ms range, cover-ON and cover-OFF statistically
  indistinguishable in both formats, no trace of the original 400-570ms stutter. Corroborated by
  the user's own incidental testing while chasing the other fixes this session: no progress lost,
  flow smooth throughout. This closes out the last open verification item from tonight's work.


- **[FIXED, committed `5cfe3a3`, 2026-07-17] Bare-Qt-chrome-at-startup bug — CORRECTED root cause
  (not "book has a cover + mode Off" as first diagnosed; see NOTES.md correction entry at the
  top).** Real cause: `_setup_ui` applied only the visible-surface pass at startup
  (`_apply_stylesheets` alone), never the deferred invisible-surface pass. Any later startup call
  into `_on_theme_changed` with the same theme name (always true for `clear_cover_theme()`, hit by
  BOTH the no-cover case and the cover-mode-Off case — cover presence is irrelevant) hit the
  same-name no-op guard and never reached the deferred pass, leaving
  library/settings/speed/sleep/stats/book_detail panels unstyled for the session. Fixed via a
  shared `apply_full_pass()` helper, called once at startup. Live-verified (log evidence in
  `review/Snapshot_260717_theming_state.md`): panels show correctly styled on first open after a cold
  launch with cover-theme Off. A SECOND, unrelated regression was found and fixed in the same
  commit — theme hover preview no longer reaching settings/speed/sleep panels (introduced by the
  same night's earlier deferred-restyle narrowing, which had moved that styling into a
  not-hover-gated method alongside panels that were ALREADY correctly hover-gated before the
  narrowing). Also live-verified via real hover events in the log.
  Every cover-OFF trace/number from tonight's Regime A benchmarking (both the original 8-batch
  pass and the corrected V2 re-run) is still VOID and must not be cited going forward — those runs
  predate this fix. Re-running is a separate decision, not automatic.


- **[FIXED, committed `cd5ec5b`, 2026-07-18] Post-library-scan cover-refresh
  (`library_controller.py:161`) racing the book-load flow animation — SUPERSEDES this entry's own
  "not yet confirmed why" open question.** The mechanism traced here (every book-load calling
  `apply_cover_theme` twice — once at startup, again from the post-scan cover-refresh whenever a
  background scan finishes — with the second call's synchronous `_apply_stylesheets` freezing the
  flow animation if the scan happened to finish mid-animation) was correct. The actual fix was
  upstream of this call site entirely: `handle_background_tasks` was starting a library scan on
  EVERY app launch, unconditionally, contradicting CLAUDE.md's own documented contract — gating
  `scanner.start()` behind the same `manual/force_refresh/has_indexed_books` predicate that already
  gated its status message means a normal launch no longer scans at all, so the second
  `apply_cover_theme` call this entry describes never fires in that case. This also answers the
  entry's own deferred question ("why does the second call still hit the no-`_fade_anim` branch") —
  it doesn't anymore, because there's no second call to begin with on a normal launch. Manual/forced
  scans (Rescan, add/remove folder) still trigger the post-scan refresh exactly as before — that
  path was never the bug. See NOTES.md's 2026-07-17/18 entry for the full trace and the empty-
  library-panel regression this fix's first (incomplete) attempt caused and then also fixed in the
  same commit. Confirmed NOT a VT-specific bug either, exactly as this entry's own "likely NOT
  actually a VT bug" note predicted — final 10-sample benchmark (2026-07-18) shows VT and M4B
  behaving identically post-fix.


- **[CLOSED, 2026-07-18, by explicit user decision] Flow-animation/theme-apply narrowing work —
  umbrella issue from 2026-07-16/17, now closed.** Original closure bar was ALL FOUR criteria
  simultaneously: (1) app launch smooth cover ON/OFF × VT/non-VT, (2) book-switch smooth same
  matrix, (3) no progress loss under rapid switching, (4) library panel doesn't stutter on open.
  Status at closure: (1)/(2) — confirmed via the final 10-sample worst_gap benchmark (2026-07-18,
  see entry above), all four conditions in the healthy 30-70ms range. (3) — confirmed via the
  rapid-switch progress-integrity re-check (2026-07-18, see entry above), no data loss across many
  switches. (4) — library-panel-open stutter remains **not separately re-verified this session**;
  it was INCONCLUSIVE at the time this umbrella was written and was not the direct target of any
  of tonight's five fixes (though `cd5ec5b`'s startup-population fix does address a RELATED
  first-open symptom — the empty-panel flash — which is a different bug from the stutter this
  criterion originally meant). Explicitly asked and closed rather than left open on a technicality:
  the user has not observed this stutter during tonight's extensive testing and elected to close
  this umbrella now, on the basis that if it resurfaces it will be noticeable and can be
  investigated fresh at that point — not on the basis that (4) was formally re-verified. If it
  resurfaces, treat as a new investigation; the INCONCLUSIVE trail (cache-miss hypothesis that
  failed correlation testing twice) in NOTES.md's 2026-07-16/17 entry is background, not a
  confirmed dead end to avoid re-checking.


- **[FIXED, committed `cd5ec5b`, 2026-07-18] Cover-theme `_apply_stylesheets` freezing the
  app-start flow animation (Regime B) — same root mechanism as the post-library-scan cover-refresh
  entry above, fixed by the same commit.** This 2026-07-14 measurement (400-600ms worst frame gap,
  up to 791ms, cover-theme-ON cold launches) predates the later, more precise trace that identified
  the actual second-call trigger (the unconditional launch scan). Gating `scanner.start()` behind
  the manual/force/no-indexed-books predicate removes the second `apply_cover_theme` call on a
  normal launch entirely, which is what this entry's "cold launch, no panel animating to trigger
  the existing guard" gap was really describing — there's no longer a second call for that guard to
  need to catch. Final 10-sample benchmark (2026-07-18) confirms cold-launch worst_gap now sits in
  the healthy 30-70ms range across VT/M4B × cover ON/OFF, down from the 400-791ms measured here.
  Superseded, not folded into any future async-`_apply_stylesheets` redesign — the root cause here
  turned out to be a scan-trigger bug, not something requiring the deferred/async stylesheet
  architecture change this entry originally pointed toward.

- **[2026-07-28, CLOSED (live-verified 2026-07-30): `a4f4e71` (mid-close panel no longer dispatched
  to on right-click).** Narrowed from an earlier three-commit bundle logged the same night as
  UNVERIFIED — `3132be7` (three-state panel background) and `f3221f6` were resolved separately (see
  TODO.md's three-state panel background entry and its own closed record above); `a41698c`'s
  remaining performance issue is covered by the app-wide restyle perf-pass item in TODO.md. This was
  the one commit left genuinely unconfirmed. Fix: a panel stays `isVisible()` for its entire ~300ms
  close-slide, and `handle_drag_area_right_click` used to derive "which panel is open" from a
  duplicated `isVisible()` ladder — so a right-click arriving mid-close was routed into that panel's
  own close flow, which early-returns while its animation runs, silently swallowing the click
  instead of falling through to the sidebar toggle. Same shape as the sidebar drop fixed earlier the
  same day, present in four more places (`_close_speed_flow`/`_close_sleep_flow`/
  `_close_stats_flow`/`_close_tags_flow`). Fixed at the dispatcher: `active_full_panel()` now
  excludes a panel via `_is_closing(key)` (checks whether the panel's close *animation* is actually
  running, not just `isVisible()`), so a mid-close panel no longer reads as "the open panel."
  Verified live: right-clicking during a panel's close-slide now correctly falls through to the
  sidebar toggle.

- **[2026-06-25, CLOSED (live-verified 2026-07-30): shimmer plays on speed right-click even when
  speed is already default.** `_on_speed_right_clicked` always played the "just set" shimmer sweep,
  even when the right-clicked speed already equalled the stored default — a silent no-op that looked
  identical to a dropped click. Fixed by comparing `current` speed against
  `config.get_default_speed()` *before* calling `set_default_speed`, and playing the shimmer in
  reverse (top-right to bottom-left, via a new `ShimmerButton.play_shimmer(reverse=...)` parameter)
  when nothing actually changed — distinct, confirmable feedback instead of silence. A repeat
  right-click while the reverse sweep is still running is now a no-op rather than restarting it; the
  forward ("just set") direction keeps its original restart-on-click behavior since it signals a real
  change every time. Live-verified working as intended.

- **[2026-06-25, CLOSED (live-verified 2026-07-30): tag action button's check→delete revert timer
  can fire mid-edit.** After a tag rename, an unguarded `QTimer.singleShot(2000, ...)` reverted the
  action button's visual state; starting a new edit within that 2s window left the stale timer
  running, and when it fired it silently flipped the button back to delete-mode regardless of the
  in-progress "save" state. Fixed by capturing the timer (`self._rename_revert_timer`) and having
  `_on_tag_name_changed` — which fires on every keystroke — stop and clear it before deciding the
  button's mode. Live-verified: starting a new edit within the 2s window no longer gets silently
  reverted out from under it.

- **[2026-06-25, DECIDED AGAINST, not implemented (2026-07-30): Cover Panel has no duplicate-cover
  detection.** Attempted, not shipped. Two detection mechanisms were tried and both failed for the
  same underlying reason: JPEG re-encoding is lossy, so comparing a freshly-picked image (whether by
  raw file bytes, by re-encoded JPEG bytes, or by decoded pixel data) against an already-stored cover
  (itself a previous re-encode) essentially never matches, even for the literal same source file —
  confirmed directly: `QImage.save(..., "JPEG")` does not reproduce identical bytes across separate
  encode calls, and a decode → save → reload → decode round trip does not reproduce identical pixels
  either, at the same resolution, from the same source. A reliable fix needs to compare against
  something that predates the lossy re-encode — e.g. a hash of the original picked file's raw bytes,
  stored in a new `book_covers` column — which is a real schema change for a papercut-level feature
  (wasting one of 4 cover slots on a re-added duplicate is the user's own choice to make, not
  something worth enforcing). Decided not worth pursuing further at this cost/value ratio. If
  revisited, do not re-attempt byte- or pixel-comparison against the stored JPEG — start from the
  schema-change approach or drop it again.

- **[2026-08-07] FIXED and live-verified (2026-08-08): Smart Rewind re-fired on every Play press
  after the first, until the next real pause.** `toggle_play_pause` (app.py) called
  `apply_smart_rewind(self._last_pause_timestamp, ...)` on every unpause, but `_last_pause_timestamp`
  was only ever written at pause (app.py, the `else` branch) and at app init — never reset after a
  rewind actually applied. Diagnosed from log traces alone (`seek_async`/`_on_time_pos_change`/
  persistence) since neither `toggle_play_pause` nor `apply_smart_rewind` had any logging: paused
  ~15min, then 5 Play presses ~1-2s apart produced 5 separate `seek_async` backward seeks (~23-24s
  each = `rewind_sec × speed`), all with `paused=True`, because `away_duration` kept recomputing from
  the same stale timestamp. **Fix**: `Player.apply_smart_rewind` (player.py:1317) now returns `True`
  when it issues a seek and `False` on every early-exit (no instance/timestamp, `wait_min`/
  `rewind_sec` ≤ 0, or away-duration under threshold) — its only call site. `toggle_play_pause`
  (app.py:3137) captures that return and sets `self._last_pause_timestamp = None` only when a rewind
  actually fired, placed after the seek is issued and before `self.player.pause = False`.
  `_last_pause_timestamp` still has exactly one set-site (the pause branch) plus this one new
  `None`-reset site. Full test suite green; live-verified — did not get stuck on repeat Play presses.

- **[2026-08-08] FIXED and live-verified (2026-08-09): Stats Day-tab row hover-highlight flicker,
  specific to blur being enabled.** Root cause: `TransportBarBlurOverlay._grab_and_blur` hides then
  shows the active panel ~5x/sec while blur is enabled and any panel is open (`transport_bar_blur.py`).
  Hiding `StatsRowListView` correctly delivers a real `leaveEvent` (Qt recomputes what's under the
  cursor), clearing the hover fill via the existing `leaveEvent` handler — but re-showing only fires
  `showEvent`/`enterEvent`, never Qt's `entered` signal, since `entered` only fires on an actual
  mouse-move over a new index, not a visibility change alone. With a stationary cursor this read as
  "the highlight vanishes and never comes back until the mouse moves"; with a slowly-moving cursor,
  each ~200ms hide/show cycle raced the movement and produced a visible flicker. Confirmed live via
  temporary `HOVER-TRACE` instrumentation (added and stripped in the same pass): a genuine
  `leaveEvent(hovered_row_was=0)` fired at the hide, followed by `showEvent`/`enterEvent` with no
  `_on_entered` in between. **Fix** (`f2c88ae`): `StatsRowListView.showEvent` re-derives the correct
  hovered row from the CURRENT cursor position via `indexAt()` — the same query a real mouse-move
  would trigger — instead of waiting for `entered` to eventually fire. Live-verified by Pryme for
  both Day and Week (`a103619` extended the same `StatsRowListView` class to Week with zero
  Week-specific change needed, since the fix lives on the shared class).

- **[2026-08-11] FIXED and live-verified (2026-08-12): Chapter title flicker on Prev/Next/chapter-list
  seeks (VT/CUE, non-VT walk).** Fixed in `787bfaa` — see NOTES.md's 2026-08-11 entry, "Resolution
  (2026-08-12)", for the fix shape and live-verification detail (149 settle events, ~50 genuine
  artifact firings, zero chapter regressions, zero false suppressions on legitimate backward seeks
  including Prev across a file boundary). Original investigation, preserved below:

  [2026-08-11] **Reproduced, root-caused, NOT fixed — investigation only, see NOTES.md for full
  write-up + log excerpt.** Every chapter-boundary seek settles correctly, but the very next raw
  `time_pos` sample from mpv reads BACKWARD (into the previous chapter) before resuming forward.
  `_on_time_pos_change`'s non-VT chapter walk (`player.py:317-330`) reads mpv's raw `value`, not the
  settled `_logical_pos`, so the stale sample resolves to the previous chapter for one tick and the
  chapter-list/label flicker back-then-forward. Confirmed via DEBUG-level log trace (excerpt in
  NOTES.md), reproduced on real Prev/Next/chapter-list-click seeks across two VT books.
  **Confirmed present on `main`, unrelated to the sleep-fix/listening-sprint branches** — `git diff
  main -- src/fabulor/player.py` shows zero difference in the affected code.
  **This is a known bug, already fixed once and reverted**: `b6a4023` ("fix: drop mpv's stale
  backward time_pos sample after a seek (chapter-UI bounce/stick)", 2026-06-15) describes this exact
  mechanism almost verbatim and fixed it via a global-position backward-jump reject
  (`_last_global_pos` + `_STALE_BACKWARD_TOLERANCE=0.3`, comparing in global/VT-aware space); reverted
  minutes later by `4ae0783` with no rationale recorded in the revert itself — CLAUDE.md's "VT+Undo
  is the known-fragile zone" section says it broke VT backward-seek, the play/pause icon, and
  chapter[1]→[0] click, with no mechanism-level cause ever diagnosed for any of the three. Neither
  the constant nor the reject-branch exist in the codebase today (confirmed via grep).
  **Open question, unresolved:** the user reported this persisting across a book switch AND a prior
  app restart, but a LATER restart (immediately after this investigation, no code changes) made it
  stop reproducing. Neither "pure mpv timing artifact" nor "stuck app-level flag" cleanly explains
  both observations — re-establish reproducibility before assuming it's gone or attempting a fix.
  **Do not attempt a fix without live-verifying VT backward-seek, the play/pause icon, and
  chapter[1]→[0] click specifically** — those are the three symptoms `b6a4023` is recorded as having
  broken, and no mechanism-level cause was ever found for any of them; a fix that doesn't specifically
  re-check those three risks reintroducing the same regression blind. Standing CLAUDE.md rule
  applies: a clean instrumentation run is not sufficient evidence of safety in this zone — `b6a4023`
  itself had one (32/32 clean) and still broke three other things live.

  This entry's mechanism is closely related to, but not necessarily identical with, two still-open
  TODO.md entries: "Chapter list highlight fluctuates and scrolls to bottom on click" (2026-07-21,
  likely closed by the same fix per the investigation, but explicitly not closed pending
  re-verification) and "Investigate intermittent chapter-number flicker on backward seek to
  boundary" (2026-07-22, working theory is settle undershoot rather than a stale post-settle sample
  — possibly a distinct bug). Both remain in TODO.md; do not assume either is closed by this entry.

- **CLOSED 2026-08-18: transport-bar frost hover/pressed/tooltip saga — original bug statement
  through the render()/children-hide/manual-paint sub-thread and final fix.** Moved as two blocks,
  in order — this one is the originating entry (2026-08-01, measured 2026-08-14: hover
  hit-or-miss + next-chapter tooltip stuck, the shared `_grab_and_blur` hide/show mechanism), the
  next is the 4th–6th direction attempts through the final fix. All three issues (hover flicker,
  chapter_preview_label tooltip, pressed state) are now fixed; see NOTES.md/SESSION.md 2026-08-18
  for the closing summary.
- [2026-08-01, MEASURED 2026-08-14] Transport buttons paint hovered/pressed under an open panel —
  4th instance of the grab's hide/show cycle; synthetic-Enter path measured, but it does NOT explain
  the cursor-far-from-buttons case (NOTES.md). **Affects EVERY panel** (Settings/Sleep/Speed/Stats),
  not Book Detail — its frost is a separate surface that does not use the shared overlay at all.
  Symptom per Pryme: hover is *"a hit and miss, sometimes it highlights and sometimes not"*, and the
  next-chapter tooltip *"stays stuck"*. It runs the whole time a panel is **open**, not only while
  it is opening (the 2026-08-01 framing understated this).
  **2026-08-14 measurement (NOTES.md, top entry):** 225 grabs / 21.1s sustained; of 702 accepted
  paints, **0 land inside the 50ms `_grab_suppress_until` guard and 565 land in the 50-70ms band** —
  the loop clears the guard by 8-15ms every single cycle, always in the same direction. The
  intermittency is a race against that ~60ms flicker, NOT stale state; a fix premised on staleness
  will miss. Probes are permanent and env-gated: `FABULOR_GRAB_TRACE=1`.
  Two directions, neither started: widen `_GRAB_FEEDBACK_SUPPRESS_S` (cheap, symptom-level, and the
  2026-07-27 objection to it stands — though it was written without knowing the margin is this
  thin), or suppress by STATE across the hide/show rather than by a clock deadline (immune to
  round-trip drift, more invasive).
  **2026-08-14, third direction TRIED and REVERTED 2026-08-15:** `_grab_and_blur` was changed to
  grab `content_container` (with `bg_main` composited underneath) instead of `main_window`, removing
  the panel hide/show entirely on the theory that removing the hide/show cycle removes this whole
  entry's mechanism. **It did not fix the symptom.** Pryme confirmed live: highlight was "more
  responsive than before but still not acceptable... stays stale," and the next-button tooltip
  stopped appearing under an open panel AT ALL (not merely stuck — absent). The change was also
  reverted for an unrelated, more urgent reason: `content_container.grab()` returns Qt's default
  palette color (32,35,38), fully opaque, at every pixel it doesn't paint itself (the transport
  controls' inter-row layout gaps), which produced a visible rectangular darkening artifact — see
  the NOTES.md entry "Grab-source switch shipped, restored the frost it broke, then falsified the
  working theory behind per-source rate limits" (2026-08-15) for the full investigation, including
  two failed compositing fixes that could never have worked (same-color-over-itself is a no-op, and
  the opaque grab overwrites any fill painted underneath it regardless of color). Reverted back to
  `main_window` + panel-hide 2026-08-15 (`_grab_and_blur`/`_grab_and_blur_for_frost` also collapsed
  back into one function, `panel` now an explicit parameter). **This entry's underlying bug — hover
  hit-or-miss, tooltip stuck/absent — is CONFIRMED STILL OPEN as of 2026-08-15**, unchanged by any
  of this. Neither direction below was ever tried; both are still live options.

- [2026-08-16] **A FOURTH direction TRIED and REVERTED: `QWidget.render(sourceRegion=...)` in place
  of the per-tick `grab()`+hide/show, keeping `grab()`+hide/show only for `show_for_panel`'s one-time
  panel-open pass.** Premise confirmed real by direct measurement before implementation: render()
  delivers zero synthetic Enter/Leave, and — the load-bearing result — `QApplication.widgetAt()`
  does NOT flip during a render() call the way it demonstrably does across a real `hide()`/`show()`
  (reproduced directly in a scratch harness). This is not a dead premise; the mechanism genuinely
  addresses the hover/tooltip bug's documented root cause. Two real regressions were found and fixed
  in sequence during implementation (a flat `bg_main` hole-fill visible at low, normal
  `panel_opacity_hover`; then a compounding-blur feedback loop from sourcing the fix's replacement
  fill off the live, continuously-updated overlay pixmap instead of a write-once snapshot) — full
  mechanism, root-cause evidence, and the fix for each in NOTES.md ("render() investigated..." entry,
  2026-08-16) and `review/INDEX.md`'s row for `Design_260816_render_hole_fill_feedback_loop.md` (the
  file itself was deleted 2026-08-16 Session 2 once the render() direction was settled dead — see
  below — its content is preserved in that INDEX row). A THIRD issue then
  surfaced under live tab-switching ("wrong state flashes... jumps from one stale image to another")
  that was NOT root-caused — two candidate theories (a timing gap, `show_for_panel` re-firing) were
  checked directly against the log and both ruled out; the likelier remaining direction (the live
  overlay's own accumulated dirty-crop compositing being internally inconsistent, exposed differently
  by whatever a tab switch happens to repaint) was never checked. Pryme's call: "I reverted the
  render() approach. Introduces more issues than it solves." `transport_bar_blur.py` is back to the
  exact previously-committed state (`4c4937f`/`5247177`) — confirmed via grep that zero trace of
  `_render_and_blur`/`_panel_open_snapshot`/the four `[RENDER-*]` probes remains in the file. Nothing
  from this attempt was committed. **This entry's underlying bug — hover hit-or-miss, tooltip
  stuck/absent — remains open, unchanged.** If render() is ever re-attempted: the hole-fill MUST be
  write-once-per-panel-open and read-only (never re-derived from `self._overlay.pixmap()`'s own
  ongoing output, at any remove) — that requirement is now established by two independent live
  failures, not a guess — and the tab-switch inconsistency needs to be root-caused BEFORE
  re-attempting a fill fix, not treated as adjacent to it; it may share a cause with the feedback loop
  or may be the live overlay's own patchwork compositing, unconfirmed either way. Also unchecked: does
  the same tab-switch symptom reproduce on `main` (pre-render(), `_grab_and_blur`-only) — would
  distinguish "render() caused this" from "render() merely exposed a pre-existing issue in
  `refresh_dirty`'s incremental compositing."

- [2026-08-16, Session 2, TRIED and REVERTED — a FIFTH direction, DEAD, not a tunable regression]
  **Hide only the panel's CHILDREN (`panel.findChildren(QWidget)`), leave the panel itself visible,
  instead of hiding the panel.** Premise confirmed real by direct measurement before implementation:
  `QApplication.widgetAt()` stays resolved to the panel (no flip) when only children are hidden, a real
  `grab()` came back correctly panel-colored (not a hole) where children were hidden, and an exhaustive
  `hideEvent` audit across all six panels found no hard-stop-triggering side effect (one real timer-stop,
  `TasselOverlay`, already proven self-healing under a MORE aggressive version of the same mechanism
  today). Implemented, syntax-verified, reviewed. **Shipped a severe, structurally different regression
  from every prior attempt**, Pryme's report verbatim: *"Psychedelic. Everything is everywhere on top of
  everything, they are jumping up and down, the copy paste menu slides down the screen and takes focus
  from my browser."* Screenshots showed every panel tab (Settings, Sprint, Stats) rendering with heavily
  overlapping/ghosted/duplicated content; a popup escaped the application window entirely and stole OS
  focus. **Not diagnosed to a specific widget class before revert** — the working hypothesis, unconfirmed,
  is that `findChildren(QWidget)` recurses into structural widgets (`QStackedWidget` pages, `QTabWidget`
  internals, `QMenu`/popup widgets — which are top-level windows in Qt even when logically nested, scroll
  viewports) that the hideEvent audit never checked for, because that audit's question was "does hiding
  this have a BEHAVIORAL side effect," never "is hiding this AT ALL, independent of any hideEvent
  override, safe for Qt's own layout/stacking/window machinery." Reverted by Pryme himself
  (`transport_bar_blur.py` confirmed back to zero diff against `HEAD`). Assessed directly, when asked
  "is this dead": **yes, not salvageable without treating it as a new, large piece of work** — a real fix
  would mean hand-curating, per panel, which children are safe leaf-content to hide vs. structural and
  must never be touched, as ongoing maintenance for every current and future widget any panel gains, not
  a one-time correction. Combined with the same-day render() dead end (entry above), TWO independent
  hide/show-avoidance strategies have now failed for two different structural reasons in one day.
  **One thread raised and deliberately left unchased this session**: `chapter_preview_label` — the real
  widget behind what this whole investigation has been calling "the tooltip" (see NOTES.md, the button
  hover/tooltip QSS investigation) — is confirmed NOT present in `TransportBarBlurOverlay._widgets`/
  `_all_tracked_widgets()` at all. The dirty tracker has zero visibility into its fade in/out, independent
  of whichever grab mechanism sits underneath. Not yet traced through to what this implies for whether
  the frost shows the label correctly TODAY, under the current (reverted-to) `_grab_and_blur`-only code.
  **Whoever picks this up next should resolve that tracking question first** — it may reframe the whole
  problem, since a fix to the grab mechanism cannot help a widget the dirty tracker never sees change in
  the first place. **This entry's underlying bug — hover hit-or-miss, tooltip/preview stuck/absent —
  remains open, unchanged by any of this.**

- [2026-08-16, Session 3] **A SIXTH direction, still viable and still committed as WIP (`30a19e3`) —
  manual paint: intercept real Enter/Leave on the 6 transport buttons and paint hover state directly
  into the overlay pixmap instead of grabbing it.** Unlike the four/five directions above, this one
  is NOT dead — the core mechanism (verified: correct Enter→paint/Leave→restore mapping, correct
  6-button set, `_button_overlay_rect`'s straddling-button clip for next_button/speed_button) remains
  committed and untouched. Three specific bugs were diagnosed this session, one fix attempt caused a
  real regression (reverted), and a second fix's re-test surfaced a third, worse, unexplained symptom
  that ended the session before a fourth patch was attempted. Full trace: NOTES.md, "manual-paint hover
  mechanism" entry, 2026-08-16 Session 3.
  - **Issue 1 — RESOLVED to root cause, Session 4 (2026-08-16), CONFIRMED PRE-EXISTING, not caused
    by this WIP.** Originally reported as "wrong color during theme hover-preview," suspected to be
    `_paint_button_hover` calling the wrong theme getter — disproven by reading `theme_manager.py`
    (`get_current_theme()` is documented and confirmed hover-inclusive). Correctly reframed from
    Pryme's screenshots: the FROST'S OWN GRABBED-RECT BACKGROUND doesn't update to a hovered theme's
    style during a live swatch preview at all, and streaks in on commit rather than landing atomically.
    **Root cause found**: `refresh_dirty`'s existing `_is_hover_active` gate (added 2026-07-20 to
    prevent a previewed theme's colors baking into the frost) suppresses EVERY grab for the entire
    duration of any hover-preview, with a second `_POST_RESTYLE_COOLDOWN_S` gate extending the freeze
    briefly after unhover — only then does one atomic catch-up grab land. Confirmed live via
    `[TIMER-TRACE]`'s existing `reason=hover_active_gate`/`reason=cooldown_gate` lines: 64+ consecutive
    declines during one real hover, one `COMPOSITED` after. **This is deliberate, pre-existing design,
    NOT something the manual-paint work introduced** — confirmed three ways: (1) an isolation flag
    (`FABULOR_SKIP_HOVER_FILTER=1`, temporary) proved `_HoverPaintFilter`'s mere presence makes no
    difference — same gate/catch-up shape with the filter installed or not; (2) a `git worktree` checkout
    of `4c4937f` (the commit immediately before this WIP — zero button-paint code exists there) reran
    the identical live test and got the identical `hover_active_gate` → `cooldown_gate` → one
    `COMPOSITED` shape. This settled a live disagreement between two Claude sessions (one argued
    pre-existing, one — this WIP's own working assumption — argued newly introduced) with direct
    evidence rather than continued argument. Full trace: NOTES.md, Session 4. **A real fix needs
    either allowing some grab during a hover-preview without re-introducing the 2026-07-20 color-bleed
    bug the gate exists to prevent, or a different mechanism entirely for keeping the frost visually
    coherent during a live preview** — not attempted, investigation only.
  - **Issue 2 (diagnosed, Fix A caused a regression, Fix B's status unconfirmed):** dirty-tracker
    grabs — both a hovered button's own repaint AND unrelated full-region ticks that happen to cover
    a button's rect — can overwrite crisp manual paint with a blurred grab result, confirmed via three
    new instrumentation blocks (`[HOVER-PAINT]`/`[HOVER-RESTORE]`/`[DIRTY-GRAB]`, gated behind
    `FABULOR_GRAB_TRACE=1` — NOT present in the reverted code, would need re-adding if revisited). Fix
    A (exclude buttons from the dirty tracker) shipped a real, live-confirmed regression: manual paint
    never handles `:pressed` (a real, separate QSS state from `:hover`), and the dirty tracker was the
    ONLY mechanism ever capturing it — excluding buttons broke pressed-state feedback in the frost
    entirely ("depressed style... not caught at all or fast... feels like the pre-fix state"). Fix A
    was reverted; Fix B (track hovered buttons, re-apply paint after any composite whose dirty region
    overlaps one) was re-tested alongside Issue 3's fix, but the re-test surfaced Issue 1's screenshot
    (see below) before Fix B could be confirmed clean on its own — **status unconfirmed, not proven
    working or broken**. If revisited: `:pressed` needs its OWN handling (a real gap, not covered by
    any current design) before buttons can safely be excluded from the tracker again — Press/Release
    interception and a `_paint_button_pressed` method were discussed as an option but never built.
  - **Issue 3 (implemented, status unconfirmed for the same reason as Fix B):** `_panel_open_snapshot`
    stale after a theme change while a panel is open — clean, scoped fix identified and implemented
    (a missing line in `force_refresh_now()` mirroring `show_for_panel`'s own snapshot capture, plus
    connecting the already-existing `theme_manager.theme_applied` signal — confirmed `Signal(dict)`,
    fires only on genuine commits — to a new guarded `_on_theme_applied` slot). Implementation itself
    was not the problem; it was re-tested alongside Fix B and neither was isolated from the other
    before the session stopped.
  - **The stopping point**: after reverting Fix A, a re-test screenshot (Waknuk theme, cover-art-pool
    hover-preview active) showed the frost's lower two-thirds as a solid bright orange-to-red gradient
    with button glyphs barely visible through it — not a wrong theme color, not the earlier
    sequenced-paint streaking, not matching any hypothesis tested this session. Pryme's own read:
    this looks like uninitialized/garbage pixel data. **Not diagnosed** — the session stopped here
    rather than propose a fourth patch, on the reasoning that three unresolved/uncertain things were
    now simultaneously true (Issue 1 still completely open, Fix B/Issue 3 never isolated from each
    other or re-verified clean, and now a new, worse, unrecognized failure) and continuing to patch
    forward without understanding the current state was not the responsible move.
  - **Outcome**: `transport_bar_blur.py` reverted to `30a19e3` (the manual-paint WIP commit) — all of
    this session's Issue 2/3 code is gone; the underlying manual-paint mechanism from the WIP commit is
    untouched. **Per Pryme's explicit instruction, take these one at a time next session, starting with
    the reframed Issue 1** (frost grabbed-rect content, not button hover color) — not the original,
    now-disproven "wrong theme getter" framing.
  - **Issue 1 — FIXED (2026-08-16, Session 5, `5d7d7e6`), scoped to the Themes tab only.** Reasoned
    through live with Pryme rather than re-derived: park/unpark (the mechanism used for Book Detail
    parking a panel's frost) does NOT apply here, because Book Detail's underlay is fully occluded
    (nothing changes, safe to freeze) while Settings/Themes's underlay is genuinely live (ticking time
    labels, the progressing chapter slider, and during a hover, the theme colors themselves) — parking
    would freeze a visibly moving scene, which is worse than the original staleness, not a fix for it.
    The shipped fix is narrower than either "make the frost track the preview live" (would mean
    reopening `hover_active_gate`) or "freeze a good-enough frame" (still wrong for a live underlay):
    **suppress the frost entirely while the Themes tab is active**, since `transport_bar_blur`
    (the strip) and `visual_area_blur` (the cover art) are already two independent calls at every
    panel-open site — skipping one while keeping the other required no changes to either blur
    mechanism itself. Wired via `PanelManager._sync_transport_bar_blur_for_settings_tab()`
    (`panels.py`), called from three sites: `QTabWidget.currentChanged` (real tab switches),
    `_start_settings_entry`'s slide-finished handler (panel OPEN — needed separately because
    reopening Settings already on Themes fires no `currentChanged`), and `apply_blur_live` (the live
    Settings > Blur toggle). Live-confirmed working by Pryme, including the reopen-on-Themes and
    toggle-while-on-Themes edge cases. **Does not touch `hover_active_gate`,
    `_POST_RESTYLE_COOLDOWN_S`, park/unpark, or the theme-preview/commit lifecycle at all** — the
    parts of this file with the worst regression track record are untouched by this fix.
  - **Three issues remain open, restated in Pryme's own framing (2026-08-16, Session 5) — all live in
    the separate manual-paint mechanism (`_HoverPaintFilter`/`_paint_button_hover`/
    `_restore_button_from_snapshot`), untouched by the Issue 1 fix above:**
    1. **Hover state inconsistent** — "sometimes blurred, sometimes crisp." Matches this entry's
       original Issue 2 (dirty-tracker grabs racing/overwriting manual paint) — Fix A regressed
       `:pressed` and was reverted; Fix B was never isolated/re-verified clean.
    2. **Tooltip not shown under an open panel.** Matches the `chapter_preview_label` tracking gap
       flagged in Session 2 above (not present in `_all_tracked_widgets()` at all) — still unresolved
       and still the recommended starting point per that entry's own note.
    3. **Pressed state not properly showing.** The confirmed Fix-A regression: manual paint has no
       `:pressed` handling at all; the dirty tracker was the only mechanism ever capturing it, and
       excluding buttons from that tracker (Fix A) broke it. A real fix needs its own
       `_paint_button_pressed` + Press/Release interception, not yet designed.
    Take one at a time, per Pryme's standing instruction — start wherever seems most tractable next
    session; no priority order given among the three.
  - **Issue 1 (hover flicker) and Issue 3 (pressed state) — both worked on Session 6 (2026-08-17),
    both landed real fixes for sub-problems but Issue 3's core mechanism was found fundamentally
    broken and is UNCOMMITTED, left as a starting point for next session.**
    - **Hover flicker (Issue 1) — FIXED, not yet committed.** Root cause: `refresh_dirty`'s per-tick
      composite (an unrelated dirty widget, or the hovered button's own QSS repaint) was overwriting
      crisp manual hover paint with a blurred grab result. Fixed by tracking which buttons are
      currently hovered (`_hovered_buttons`, populated/discarded in `_HoverPaintFilter.eventFilter`'s
      Enter/Leave branches) and re-applying `_paint_button_hover` in `refresh_dirty` for any hovered
      button whose overlay rect intersects the just-composited region. Live-confirmed working.
    - **Content redraw for `next_button`/`speed_button` — FIXED, not yet committed.** The manual fill
      is an opaque `accent_light`/`accent_dark` rect with nothing drawn on top, which hid the button's
      real content (the `▶` chapter-skip glyph, the speed value) entirely — noticeably wrong per
      Pryme, since the real QSS hover keeps content visible over its fill. Scoped to `next_button`/
      `speed_button` only — the two buttons that straddle the panel's right edge into the live
      sliver (per `_button_overlay_rect`'s own comment), so they're the only two whose manual fill is
      ever actually visible. `next_button` draws a Unicode `▶` glyph (not the SVG icon — simpler, and
      this is an approximation on a manual fill, not the real icon); `speed_button` draws its numeric
      value with the trailing "x" dropped (`button.text().rstrip('xX')`). Both blurred at a separate,
      smaller radius (`_CONTENT_BLUR_RADIUS`, tuned live to 6.0) than the background grab, and
      right-aligned within the clipped overlay rect (`target.moveRight(rect.right())`) rather than
      centered — centering left the glyph/text reading as left-aligned within the visible frosted
      strip, confirmed live. `next_button`'s glyph additionally needed a -1px vertical nudge
      (`y_offset`, tuned live) against the font metrics' own centering; `speed_button`'s digits needed
      none.
    - **Pressed state (`:pressed`, `accent_dark`) — FIXED in shape, but the underlying signal it
      depends on was found UNRELIABLE. Root problem NOT solved; a concrete next direction was agreed
      but not implemented.** Full mechanism: `_HoverPaintFilter` gained `MouseButtonPress`/
      `MouseButtonRelease` branches (`_set_pressed(obj, True/False)` — a single mutation point for
      `_pressed_buttons` that also paints/restores and arms/disarms a poll timer), mirroring
      Enter/Leave's shape. `_paint_button_hover`/`_paint_button_pressed` were unified into a shared
      `_paint_button_fill(button, theme_key)` so the accent_dark pressed fill gets the same
      content-redraw treatment as hover. `refresh_dirty`'s re-apply loop was extended to also
      re-apply pressed paint (pressed wins over hover for a button that's in both sets, matching real
      QSS specificity — a pressed button is always also "hovered" since Enter fires before Press).
      **This much works and was live-confirmed for a simple press/release.**
      The harder problem — Qt does not fire Enter/Leave during an active mouse grab (a QPushButton
      grabs the mouse for the duration of a press), so a drag-off/drag-back-in while held only
      generates `MouseMove` — went through three failed iterations before the session ended:
      1. **React to `MouseMove`, reading `isDown()` on each one.** Correct in principle (`isDown()`
         flips exactly in sync with Qt's own rect hit-test, confirmed by direct probe both
         directions) but Qt's actual `MouseMove` delivery during a SLOW drag can gap by 1.5+ seconds
         with zero events (confirmed live via a `[PRESS-BORDER-TRACE]` probe — a real slow-drag repro
         showed a 1.6s gap while the cursor was leaving a pressed button's rect), so this visibly
         lagged the real widget — Pryme's report: "hit or miss... left side catches up" only once the
         cursor moved far enough to generate another event.
      2. **Replace MouseMove-reactive with a 50ms polling timer reading `isDown()` directly**
         (`_pressed_poll_timer`/`_pressed_poll_tick`), independent of event delivery entirely. This
         regressed WORSE per Pryme's live report ("much worse... left side not changing at all")
         before being understood: `isDown()` itself is not perfectly reliable as a live-polled
         signal. Confirmed via a `[POLL-TICK-TRACE]` probe: a single poll tick read `isDown()==False`
         504ms into an otherwise-continuous, cursor-never-moved 4.7s hold — the false reading landed
         22-30ms after a `[GRAB-ENTRY]` for that same button's rect, strongly correlating the glitch
         with `_grab_and_blur`'s panel hide/show cycle (the SAME underlying hazard as the documented
         tassel hand-cursor flicker — hiding/showing a widget mid-interaction perturbs Qt's live
         pointer/press-tracking state — just corrupting `isDown()` instead of the resolved cursor
         shape). One false reading discarded the button from `_pressed_buttons` and stopped the poll
         timer, stranding the frost on the hover fill for the rest of the hold with nothing left
         polling to correct it.
      3. **Add a wall-clock release debounce** (`_pressed_false_since`, `_RELEASE_DEBOUNCE_S = 0.15`
         — require `isDown()==False` to persist 150ms before treating it as a real release, chosen as
         wall-clock rather than a tick count because grabs fire every ~5-15ms, frequently enough that
         a fixed N-tick debounce could still get unlucky within a multi-second hold). **This did NOT
         fix it** — re-tested live and found the false reading is not always a transient blip: in a
         fresh 5-second-hold repro, `isDown()` read `False` starting ~720ms in and STAYED `False`
         continuously for the rest of the hold (not a blip — a sustained wrong value for the
         remainder of the interaction). A debounce of any duration cannot distinguish a sustained
         wrong reading from a genuine release, since from the poller's perspective they're identical.
      **Session ended here — Pryme's explicit call: don't touch the grab cycle to fix this (out of
      scope), and the poller/debounce direction is dead as a sole signal.** Agreed next direction,
      NOT implemented: **poll `QCursor.pos()` against the button's rect instead of trusting
      `isDown()`** — a geometric containment check doesn't depend on Qt's internal press-state
      bookkeeping at all, so it should be immune to whatever the grab hide/show is perturbing.
      Pryme's own framing for the state machine this needs: *"Hover > Mouse pressed (painting
      pressed already here) > Outside the button coords, paint regular. Back inside button coords,
      paint pressed. Simple hover with no mouse, highlight."* This is the explicit session-opener for
      next time.
      **Diagnostic tooling left in place, all gated behind `FABULOR_GRAB_TRACE=1` (inert by
      default), useful for the next attempt:** `[ALL-EVENTS-TRACE]` (unconditional, every event type
      reaching `_HoverPaintFilter`, including `spontaneous()` — the tool that finally confirmed real
      Press/Release delivery once the earlier "Press never fires" scare turned out to be a
      timestamp-reporting mismatch, not a real bug); `[POLL-TICK-TRACE]`; `[SET-PRESSED-TRACE]`;
      `[PAINT-FILL-TRACE]`/`[PAINT-RESTORE-TRACE]` (log the computed rect and whether it came back
      empty — ruled out an empty-rect theory directly). A temporary live clock was also added to
      `title_bar.py` (`_debug_clock_timer`, `HH:MM:SS.mmm`, 50ms update) for correlating
      screen-recorded frames/screenshots against log timestamps — extracting video frames with
      `ffmpeg` and reading the burned-in clock proved far more reliable than manually timed
      screenshots for this class of investigation.
      **Nothing from this session's pressed-state work is committed.** `transport_bar_blur.py` and
      `title_bar.py` both carry a large uncommitted diff — the hover-flicker fix and the
      next/speed content-redraw are working and could be committed separately if picked apart from
      the pressed-state code, but were left together, uncommitted, since the session ended
      mid-investigation. Full trace: NOTES.md, 2026-08-17 Session 6.

  - **ALL THREE ISSUES NOW RESOLVED, 2026-08-18 (Session 1).** Full mechanism/trace: NOTES.md,
    2026-08-18 entry.
    1. **Hover flicker** — already fixed Session 6, committed `7cc8ab6`.
    2. **Tooltip not shown under an open panel** — this was always `chapter_preview_label`, the
       widget the Session 2/5 entries above flagged as missing from `_all_tracked_widgets()`
       entirely. Added to tracking; a new `_paint_preview_label` redraws its real box+text (QSS
       background/border/font, not a manual fill like the buttons) clipped to the panel-covered
       portion. Two real bugs found along the way (fade-together opacity; a stale-panel-open-snapshot
       lingering-border bug, only partially fixed — see the still-open TODO entry below) and one
       real perf bug (see #3). Committed `596e07a` (wip) then `0d39b38` (fix).
    3. **Pressed state** — root cause was NOT the signal (`isDown()` vs. `QCursor.pos()`) and NOT a
       timing lag. The poll iterated `_pressed_buttons` directly, the SAME set `_set_pressed(False)`
       removes a button from on exit — a one-way door: once a button exited during a held press, the
       poll loop could never see it again for the rest of that hold, so re-entry was silently never
       detected. ("Signal swapped to `QCursor.pos()` per the plan above, tested — 'Didn't work. No
       difference,' because the swap could never have fixed this bug.") Fixed by splitting session
       tracking (`_mouse_down_buttons`, opened/closed only by real Press/Release) from paint-state
       tracking (`_pressed_buttons`, freely toggled by the poll in either direction) — the poll now
       iterates the session set, which it never mutates, so re-entry is caught on every tick. The
       release debounce (`_RELEASE_DEBOUNCE_S`) was then shrunk, then removed entirely — the
       geometric signal has no equivalent of `isDown()`'s "brief false positive" hazard, so nothing
       needed debouncing once the one-way door was fixed. Committed `632fccf` then `33a531a`.

    **New still-open item from this session's work**, added to the top of this file's dated list:
    the chapter-preview-label frost redraw has a confirmed-live, deprioritized cosmetic residual — a
    faint border can linger after the preview fully fades, in some cases even after the fresh-grab
    fix (`0d39b38`). Pryme confirmed it does not cause any further update/hitching cost and is not
    visible under a real (non-transparent) panel background — explicitly deprioritized as "not that
    important... a harmless artifact," not reverted or further chased this session.


- [2026-08-15] **Per-source rate limits did NOT fix the rectangular artifact, the stale button
  highlight, or the missing tooltip — Pryme confirmed live, and had predicted this before testing.**
  Checkpoint C (grab frequency/breakdown by category) passed fully: marquee throttled to ~120-184ms
  gaps while scrolling and zero grabs when the title fits (`timer_active=False`, stop-when-fits
  confirmed working); time/slider categories produced zero grabs while paused in every window
  checked. Checkpoint D (live visual) is where it failed — three results, read together:
  - **Rectangular artifact: still present, unchanged.** Pryme's own words: *"has nothing to do with
    the frequency of the grabs."* This retracts the working theory this whole rate-limiting pass was
    built on (a live patch refreshing too often against a frozen backdrop) — reducing refresh
    frequency does not touch it, which means the mechanism is a compositing/coverage defect (wrong
    content, wrong position, or a region not redrawn as part of a coherent whole), not a rate
    problem. Do not re-attempt a frequency-based fix for this artifact without new evidence pointing
    at frequency specifically.
  - **Button highlight: more responsive than before (the immediate category's 0.0s window is doing
    something) but still "not acceptable," "stays stale."** The word "stale" here is the same word
    that describes the artifact's frozen backdrop — plausibly the same underlying cause surfacing as
    two symptoms, not two separate bugs. Not confirmed, just noted as the likelier reading before
    anyone spends time on it as if it were independent.
  - **Next-button tooltip: does not appear AT ALL under an open panel** — not delayed, not
    flickering, absent. This is new information this pass surfaced, not previously isolated. A
    tooltip is a separate top-level window Qt manages outside the widget tree the blur overlay
    composites, so this is unlikely to share a mechanism with the grab/composite pipeline at all —
    worth investigating as its own question (something intercepting the hover before Qt schedules
    the tooltip, or a z-order/focus interaction with the overlay) rather than folding into the
    artifact investigation.
  - **Marquee scroll through frost: "acceptable."** The one thing this pass targeted (unconditional
    high-frequency repaints from a widget with no state change) was the right diagnosis for the
    marquee specifically — confirms rate-limiting was correctly scoped there, and wrong for the
    button/tooltip/artifact cluster.
  Per this pass's own scope limit ("if still present, log to TODO.md, do not fix here"), no further
  fix attempted in this session. The per-source rate limiting code itself stays (Checkpoint C's
  results are real and the marquee behavior is confirmed correct) — it just isn't the fix for the
  artifact/highlight/tooltip cluster, which needs a different investigation.

  **RESOLVED 2026-08-15 (artifact only) — root cause found, unrelated to rate limiting.** A pixel
  probe on the live grab confirmed `content_container.grab()` (the transport path's grab source at
  the time) returns fully opaque, wrongly-colored pixels wherever `content_container` doesn't paint
  its own content — Qt's default palette color, not transparent. That made every compositing fix
  attempted (a flat `bg_main` fill, then a two-pass `bg_main`+wash fill) provably unreachable: an
  opaque `drawPixmap` on top overwrites any fill painted underneath it regardless of color. Fixed by
  reverting the grab source to `main_window` (which is fully, correctly painted) — see the "Blur grab
  hide/show side effects" entry above. Confirmed gone by Pryme on the theme that showed it. The
  **highlight-stale and tooltip-absent halves are NOT resolved** — both persist unchanged with the
  grab source reverted (Pryme: "tooltip and hover broken just like before"), confirming they were
  never caused by the grab-source/rate-limiting work at all. Both remain open; see the "Blur grab
  hide/show side effects" entry above for their status.

- **[2026-09-13] CLOSED: Tags panel: Tab was a no-op on the tag list.** The low-priority item from
  2026-09-09 ("Could be added, but not a big deal") was implemented: Tab moves the keyboard cursor
  down one row (same as Down), Shift+Tab (delivered by Qt as `Key_Backtab`) moves it up one row —
  nothing fancier, no new destination, since Tab has no "next stop" to cycle to in this view. The
  fix needed a second, non-obvious piece: `_tag_scroll`'s own per-widget `eventFilter` (the thing
  that makes Up/Down work) can never see Tab/Backtab at all — Qt resolves those two keys as
  focus-chain navigation inside `QWidget::event()` itself, before a filter installed on a single
  widget ever gets the KeyPress; only an application-level filter runs early enough. Fixed by also
  installing `TagManagerWidget`'s existing app-wide filter while the list view is visible (not just
  while the tag-detail sub-panel is open, as before), with a new branch scoped to exactly those two
  keys so every other list-view key still goes through the unaffected, unchanged
  `_tag_scroll`-scoped path. `3e21fc7`.

- **[2026-09-15] CLOSED: Hover-pickup keyboard navigation for Settings/Speed/Sleep/Sprint/Stats,
  plus the tab-bar mouse/keyboard mutual-exclusion gap it was folded into.** Two previously-paused
  TODO items closed together in one session, since the second (tab-bar reclaim) turned out to need
  the same anchor-discipline lesson the first one's two earlier failed attempts had already learned
  the hard way. Both directions (keys picking up from a stationary mouse; mouse reclaiming from a
  stale keyboard highlight) now ship for Settings' arrow-nav tabs, Speed, Sleep, Sprint, and Stats
  (including its own tab bar and "⚙" tab), plus Tags' thumbnail grid gained the mouse-reclaim half
  for the first time (it never had any reconciliation at all before this).

  **Root cause of both prior anchor-refresh failures (attempts 1/2 above), finally confirmed
  live:** pickup cannot share `_kbdnav_cursor_anchor` with `_set_keyboard_nav_active` at all, in
  either direction (write OR read-only). `_set_keyboard_nav_active(True)` fires on EVERY qualifying
  keypress, not just the first — it only skips the anchor WRITE once already active, but still runs
  unconditionally before any arrow-handler method. On the very first arrow press after a panel
  opens, that call IS the `False`→`True` transition, so it stamps `_kbdnav_cursor_anchor` to the
  mouse's CURRENT position one line before pickup logic ever runs — silently erasing the "did the
  mouse move before this press" signal pickup needs, on exactly the press that needed it most. A
  fresh `_claim_panel_focus` anchor stamp (this session's first attempt at reviving the paused item)
  was stranded the same way. Fixed by splitting off a wholly separate `_pickup_cursor_anchor`
  (app.py) that `_set_keyboard_nav_active` never touches — written only by `_claim_panel_focus` (the
  panel-open baseline) and by `_pickup_hover_target` itself after a successful pickup (so the next
  check is "moved since the last pickup," not "moved since panel open" forever). Confirmed working
  live by Pryme after this specific fix, distinguishing it from the earlier, still-broken attempt
  that read the shared anchor: "Settings, Sprint, Sleep, Speed options buttons finally pick up from
  the mouse highlight."

  **Tab-bar mouse-reclaim (the folded-in second item) — the 2026-09-10 "no mechanism confirmed"
  stuck-hover bug finally explained.** `QTabBar`'s native `:hover` is driven by real Qt
  `HoverEnter/HoverMove/HoverLeave` events (`WA_Hover`, on by default) — while the mouse rests
  somewhere else during keyboard suppression, no such event is ever delivered for the bar, so Qt's
  internal `State_MouseOver` goes stale and does not self-correct, even on later GENUINE mouse
  movement (confirmed directly: leaving and re-entering the bar does not fix it; only a click does).
  Confirmed live via a synthetic `QMouseEvent(MouseMove)` dispatch that this is NOT fixable by
  faking mouse movement — only a real `QHoverEvent` moves the internal state. Fix:
  `MainWindow._resync_tab_bar_hover` dispatches one corrective `QHoverEvent(HoverMove)` at the
  cursor's real position, from the exact call site `_set_keyboard_nav_active` already had for
  repolishing the bar, the instant keyboard mode releases (`active=False`) — pure native-`:hover`
  repaint, no custom paintEvent, so styling stays pixel-identical to native everywhere else in the
  app (a hand-painted `KbdnavHoverTabBar` overlay was tried first this session and correctly
  rejected live as visually inconsistent and fragile across desktop styles — reverted entirely, not
  shipped).

  This fix is *also* what makes the two originally-reverted suppression QSS rules
  (`[kbdnav="true"][kbdnav_style="traveling"/"kbdnav_tab_focused"] QTabBar::tab:hover:!selected`,
  themes.py) finally safe to port to `get_stats_stylesheet` — they were reverted in 2026-09-10
  specifically because native hover never recovered once suppressed, which is precisely the bug
  `_resync_tab_bar_hover` now fixes. Ported both. Without them, a keyboard-ONLY tab-bar session
  (arrow keys only, mouse never moving at all) left a stale native `:hover` visible on whichever tab
  the mouse had hovered before keyboard nav began — for the ENTIRE session, since the reclaim poll
  only ever reacts to mouse MOVEMENT and never fires at all in this case. Live-reported and
  precisely distinguished from the reclaim-poll mechanism (which traced as byte-identical between
  Settings and Stats via a temporary `[KBDNAV-TRACE]` logger, later removed): "Overall tab is
  selected, Month is hovered. I press right arrow, navigate the tabs, traveling marker is shown, the
  Month tab still has the mouse hover highlight... That's the inconsistency between two panels." Two
  more real, independent gaps found and fixed in the same pass: `_cursor_over_navigable_control`
  never recognized Stats' own tab bar OR its "⚙" tab's button rows as navigable controls at all (it
  only checked `flat_panel_rows`, which knows nothing about Stats), so the modality flag could never
  clear there by any path regardless of the QSS/hover-event fixes above.

  **Tags' thumbnail grid — new `GridHoverTracker` (hover_tracker.py), a 2-D sibling to the existing
  `ScrollHoverTracker`** (row-band hit-testing doesn't fit a multi-column grid; `childAt()` does,
  since each thumbnail is a real child widget, unlike a `QTabBar::tab` sub-control). Explicit design
  call: NO mouse-hover visual on thumbnails at all — the tracker feeds keyboard pickup silently,
  only the keyboard's own ring (`set_keyboard_focused`) ever paints. Found and fixed a real ordering
  bug in `_TagBookGrid.set_kbdnav_pos`: applying the keyboard visual BEFORE suspending the mouse
  tracker meant that seeding the keyboard cursor from a hovered thumbnail (the pickup case) had the
  tracker's own suspend-triggered clear immediately undo the visual just shown — first arrow press
  after a hover read as a no-op, second press (a real position change) was the first one that
  visibly worked. Fixed by reordering: suspend first, apply the visual last.

  **Tags list Enter/Space on a hovered-but-not-selected row** — extended to fall back to
  `ScrollHoverTracker.hovered_row` when no keyboard cursor is active, matching how Library's mouse
  hover already IS its real `currentIndex()` so Enter naturally acts on it there with no separate
  mechanism needed. Deliberately scoped to the tag LIST only, NOT the thumbnail grid below it — the
  grid's Enter/Space removes a book from the tag with no undo, and CLAUDE.md documents a real
  2026-09-13 incident (a phantom Qt key-redelivery silently removing a book) that is specifically
  why that grid requires a genuine keyboard press first, never a bare hover; extending hover-acts-
  as-select there was explicitly deferred, not decided against.

  Full session narrative (three rounds of live reports, each traced to a distinct, confirmed root
  cause rather than patched blind) in SESSION.md, 2026-09-15. `513631e`.

  **Not closed by this pass, deliberately left open:** Library's own instance of "keys don't pick up
  from mouse hover, pagination jumps to the mouse" (2026-09-08 Session 4, still below in the open
  TODO list) — named at the time as the natural next target for this same principle, but out of
  scope for this session; Book Detail's tab bar was also never wired into this keyboard-modality
  system at all (confirmed directly this session — `_kbdnav_active_panel_key` only recognizes
  settings/speed/sleep/sprint/stats), a pre-existing gap rather than a regression, explicitly
  deferred to a future session per Pryme's own call ("Fix Stats first, Book Detail later").

- **[2026-09-25, CLOSED — root cause found and fixed] Library List mode's slide was janky at every
  historical checkpoint tested; the earlier same-night bisect couldn't distinguish "inherent
  structural cost" from "always been inefficient" (no regression boundary to find either way). The
  tractable next step it left behind — wire `_wire_paint_probe` to `library_panel_animation`
  specifically while in List mode and read what's actually expensive — is what closed it.**
  Measured across all five view modes (live, `_wire_paint_probe`, already wired unconditionally):
  `QListView`'s own paint cost dominates every mode's slide, but List mode is 2-3x every grid mode
  — 149-187ms of `QListView` paint on OPEN (125-135ms on close) against a ~300-355ms nominal slide,
  vs. 51-90ms for 1-per-row/2-per-row/3-per-row/Square. Root cause: the same structural mechanism
  CLAUDE.md already documents for Book Detail's own slide (a widget that moves gets its full
  content repainted by Qt on every position tick) — List mode's dense, per-row delegate painting
  makes each of those repaints far more expensive than a grid mode's cover-thumbnail cells.

  **Design went through an independent review before any code was written**, which is what caught
  what would otherwise have been three shipped bugs. First draft (grab the viewport at CLOSE,
  cache the pixmap, reuse it as a static proxy at the NEXT open) was rejected: `Off` hover-fade mode
  has no timer/flag to detect a held hover, so a close-time grab there could freeze a highlight with
  nothing to wait on; a fingerprint meant to catch staleness (row count/view mode/sort) missed real
  cases reachable via Book Detail while Library is closed (metadata edits, exclusion, theme); the
  deferred-grab lifecycle had an unguarded reopen-during-pending-grab race. Revised to grab at
  OPEN-START instead — right when content is already current, so nothing can go stale by
  construction — with hover suppressed for that one grab (confirmed live, ~25-38ms steady-state
  cost, against the 149-187ms it removes from the slide). A second review round caught three more
  real bugs before shipping: the hover-suppress flag needed to be set on the delegate INSTANCE, not
  the `BookDelegate` CLASS (an instance attribute of the same name silently shadows a class
  attribute — the class-level assignment would have done nothing, and the bug would have been very
  easy to miss); `setUpdatesEnabled(False)` needed to target the VIEWPORT specifically, not the
  `QListView` itself (which would also freeze the frame/scrollbar, neither of which the proxy
  covers); and the proxy's teardown needed to be idempotent and owned by BOTH the open-finish path
  AND `_close_library_flow`, so a close landing in the gap between the open animation finishing and
  its 16ms settle callback — or a stuck `finished` connection that never fires at all — can't strand
  an orphaned proxy.

  **A real visual bug survived that whole review process and was only caught live, by Pryme, after
  shipping**: on a process's FIRST-EVER Library open only, the panel visibly shifted ~1-2px
  vertically right at the handoff from the frozen proxy to the live list. Root cause: List mode's
  `_apply_view_mode` computes a top-margin correction from `viewport().height() % row_h`, and
  `LibraryPanel.showEvent` already had a PRE-EXISTING, unrelated fix (`QTimer.singleShot(0, ...)`,
  documented in its own comment, originally written for Square mode's identical remainder math) for
  the fact that the very first show's viewport height reads wrong before Qt has settled real layout
  — the correction is deliberately deferred one event-loop tick to run after that settles. The
  open-start grab, being synchronous, was racing that exact correction on a process's first open
  only; every subsequent open was already confirmed clean (the correction had already run once and
  stayed settled). Diagnosed with a temporary live geometry probe (comparing `viewport().geometry()`
  at grab-time vs. handoff-time) rather than guessed — two earlier fix attempts based on plausible-
  sounding Qt mechanisms (`library_panel.layout().activate()`, `QListView.updateGeometries()`) were
  both tried live and BOTH measured to have zero effect before the actual cause was found; neither
  was assumed to have worked without checking. Fixed by giving `LibraryPanel` a
  `_first_show_geometry_settled` flag (set `True` at the end of that same pre-existing deferred
  callback) and having `_start_library_entry` defer its OWN grab by the same one tick, but ONLY
  when that flag is still `False` — every open after a process's first stays on the synchronous,
  zero-added-latency fast path. This introduced one more real gap, caught before it could ship by
  reasoning through the change rather than waiting for a live report: a close issued inside that
  narrow first-open deferral window would have seen `library_panel_animation.state()` still
  `Stopped` (nothing had called `.start()` yet) and slipped past `_close_library_flow`'s existing
  guard, starting a close-slide from the wrong assumed start position. Fixed with a dedicated
  `_library_entry_animation_pending` flag — deliberately NOT reusing `_is_animating`, which stays
  `True` for library_panel's entire open transition including the stuck-`finished`-connection
  scenario the close-side teardown must remain able to recover from; reusing it would have blocked
  that recovery path for the rest of the session, not just this one narrow gap.

  Live-confirmed by Pryme across all three of the scenarios most likely to break something this
  broad: theme changes while Library is closed, scan-location removal, and un-excluding a book —
  each independently traced through the actual code path (`_on_book_metadata_saved`,
  `_on_excluded_book_restored`, `LibraryController._on_remove_location`) to confirm they all update
  `LibraryPanel`'s model synchronously, at the moment of the change, never deferred to Library's
  next open — so the open-start grab is guaranteed to always read current state. 17 new tests
  (`tests/test_library_list_slide_paint_suppression.py`), covering hover suppression in both fade
  modes (including a mid-fade-out trail on a non-hovered row, not just a held hover), proxy
  placement via `mapTo` (not the viewport's raw, locally-scoped geometry), both exception-fallback
  paths (a `grab()` failure and a failure after the proxy was already created and stored), the
  first-open deferral itself, and the close-during-deferral-window guard. 733/733 full suite passes.
  Full design and review trail (both rejected drafts, both review rounds, the exact hover-suppression/geometry-race reasoning) is captured in this NOTES.md entry above — no separate design doc persists outside the session that produced it.

- **[2026-09-25, CLOSED — commit `5b5995b`] Continuous ~90% CPU while Stats' Timeline tab is open.**
  Root cause (found earlier the same night): `TasselOverlay`'s idle sway timer called
  `self.update()` unconditionally every 33ms, and because the widget is non-opaque inside
  `stats_time_tab`'s `WA_StyledBackground` region, EVERY tick forced Qt to repaint the whole
  region — including `HourlyHeatmap`/`StreakGrid`'s own expensive `paintEvent`, even when neither
  actually changed. A first fix attempt gave the grids `WA_OpaquePaintEvent` and CRASHED with a
  real SIGSEGV, tied via `coredumpctl` to one of the grids' own in-flight `QPropertyAnimation`s
  ticking — reverted, root cause of the crash itself never diagnosed. Deliberately not
  re-attempted this time; chose a structurally different, lower-risk fix instead per Pryme's own
  call, avoiding `WA_OpaquePaintEvent` entirely: **throttle the tassel's own repaint rate rather
  than touching the grids' paint contract.**

  Idle sway's entire motion range is `IDLE_AMP = 1.0px` — most individual 33ms ticks were already
  moving the sway by a sub-pixel amount, paying the full expensive cascade for a visually
  imperceptible change. Fix: a new `_IDLE_TICK_MS` (150ms) interval used while idle, with the
  SAME `_sway_timer` switching to the original fast `_TICK_MS` (33ms) for as long as a kick (the
  real, visible ~6px click-triggered swing) is actively decaying, then dropping back to
  idle-slow once its envelope clears. `_idle_phase`'s per-tick step is scaled by the interval
  ratio so the sway's real-world period (~3.5s/cycle) stays correct regardless of which rate is
  currently ticking. Three more call sites had to agree on which interval is current: the
  constructor (starts idle-slow), `showEvent`'s resume (must honor `_kick_active`, which
  deliberately survives the transport-bar blur grab's ~64ms hide/show churn — see that method's
  own docstring), and `set_show_tassel`'s re-enable (always resumes idle-slow, since it
  unconditionally clears kick state first). 10 new tests
  (`tests/test_tassel_overlay_sway_rate.py`).

  **Measurement discipline note, worth keeping for future perf work on this codebase**: the FIRST
  live comparison (Streak ~1.0% at a since-abandoned 180ms candidate, vs. the documented ~90%
  baseline) looked like a dramatic, clean win and was nearly written up as such — it was a bad
  sample. Two separate measurement problems compounded: (1) `ps`'s `%CPU` column is a CUMULATIVE
  average since the process started, not an instantaneous rate — every reading taken with it
  (including the original ~90% baseline claim) was distorted, worse for longer-running processes;
  switched to a correct instantaneous sampler (`/proc/[pid]/stat` deltas over a short window,
  matching `top`'s own method) partway through. (2) Even with the correct method, a single ~1%
  Streak sample at 180ms turned out to be a genuine outlier — a controlled, same-process A/B
  (150ms vs. 180ms, Streak and Heatmap, freshly relaunched process for each condition) instead
  found **BOTH intervals land in the same ~18-31% band for both grids** (Streak ~29-31%, Heatmap
  ~18-22%, at both 150ms and 180ms) — the earlier ~1% was noise, not a real effect of the
  interval. A third data point at an extreme `_IDLE_TICK_MS=2000` (near-off) measured ~15% for
  Streak — confirming the throttle genuinely helps (roughly half of the 150ms figure) but also
  surfacing a real, separate ~15% floor the tassel fix cannot touch, most likely
  `StatsPanel.eventFilter`'s own already-documented app-wide event-filter cost (see the "Book
  Detail slide paint-suppression" TODO.md thread) — a different, already-tracked issue, not a
  residual of this one. **150ms shipped** (equivalent to 180ms, and far smoother visually than
  2000ms's near-static sway) — Pryme's own call, confirmed by the numbers rather than assumed.
  Net result: ~90% sustained CPU while Stats' Timeline tab is open, before → ~18-31% after,
  correctly and repeatably measured.

- [2026-10-03] **Named-theme session-history row colors derived for 22 themes that were silently
  inheriting The Color Purple's literal `#22003D`/`#170129`** — `session_history_row_one`/`two`
  (Book Detail's History tab) were documented to fall back to `library_row_one/two → bg_main` but
  that fallback was never implemented; the real mechanism (`_resolve_theme`'s base-copy skipping
  only `_NO_BASE_INHERIT_KEYS`) silently inherited Purple's own hardcoded purple for any theme that
  didn't set the key, disconnected from themes with warm/green/red palettes (Red Rising, Emiko,
  Highgarden, Goldfinch). Formula reverse-engineered from the ~38 themes Pryme confirmed as
  genuinely hand-tuned (not a blanket "all explicitly-set themes," since some were quick
  alphabetical-pass gaps he'd caught, and two — Darlington Hall, Rebma — were flagged as partial/
  broken): row1 = bg_main nudged slightly lighter (+0.025 value), row2 = row1 darkened a further
  ~0.03 value, with a floor-case flip (both nudge UP instead) below bg_main value 0.09. Fixed 22
  themes: Alzabo, Area X, Blue Moranth, Camorr, Cerulean Sea, Crimson Guard, Driftmark, Emiko, Eyes
  of Ibad, Goldfinch, Gravity's Rainbow, Highgarden, Midnight Children, Méséglise, Pink Institute,
  Piranesi, Plum Island, Pyke, Red Rising, Shade of the Evening, Violeta, Rebma (also fixed a
  second, distinct bug: Rebma's dict only ever set `row_one`, never `row_two`). Chatsubo
  deliberately left on the Purple-inherited fallback (confirmed coincidentally correct, "same kind
  of purple"). No helper/derivation function was added to the codebase — literal hex pairs only,
  per Pryme's explicit instruction, so each could be checked one by one. Cover-art theme path
  (`build_cover_theme`) confirmed to hit the identical bug but deliberately left unfixed this
  session — see TODO.md's updated entry for that follow-up. Commit `91e412c`. Full narrative:
  SESSION.md, 2026-10-03 Session 2.

- [2026-10-29] **Book Detail session-history row colors derived for cover-art themes too,
  closing the follow-up flagged 2026-10-03** — `build_cover_theme` (cover_theme.py) never set
  `session_history_row_one`/`two`, so `_resolve_theme`'s base-copy silently inherited The Color
  Purple's own literal `#22003D`/`#170129` for every cover-art theme — the identical bug the
  2026-10-03 session fixed for 22 named themes (commit `91e412c`), flagged at the time as a
  deliberate follow-up for the cover-art path specifically but not actually applied until now
  (surfaced when Pryme pointed out, from the SESSION.md top entry, that the follow-up had been
  skipped). Derives both keys from the same bg_main-relative formula used for the named-theme fix:
  row1 tracks bg_main's own hue/sat with a slight value lift, row2 a further darken, with a
  floor-flip (both lift instead) below bg_main value 0.09 — anchored on `bg_main`'s OWN
  already-jittered tuple (not a fresh shift from the cover's dominant color), so the two rows
  always agree with whatever `bg_main` that specific call produced. New
  `tests/test_cover_theme_history_rows.py` (5 tests, synthetic covers across the brightness
  range) confirms no fallback to the Purple literal, hue/sat tracking `bg_main`, and the
  floor-case flip. Full test suite green (627 tests). Commit `57fe748`.
