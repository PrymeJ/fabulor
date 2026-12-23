# Plan: updating the open Library row by row (folder-watch spec 5.3, step 5 item 5)

Written 2026-12-23 against `907e39a` (branch `feature/book-identity`). Approved by Pryme with
changes and built the same day (`ee51f8c`, `490df44`): see "As built" at the end; where it
differs from the plan above it, "As built" holds. Replaces the short sketch under "The open
Library" in `review/Spec_261222_folder_watch.md` 5.3.

## What happens today

When a scan changes books, `_refresh_when_settled` (app.py) waits until no animation is running
and the Library is closed, then calls `LibraryPanel.refresh(force=True)`. That refetches every
book and calls `BookModel.set_books`, a model reset: the current row, the selection and the
hover are dropped, and the view goes back to the top. While the Library is open, nothing
changes at all; a book copied in shows up only after it closes.

The model keeps two lists: `_books` (every visible book) and `_filtered` (what the view shows:
the sort key's subset, then the search, then sorted). `_apply_filter_and_sort` builds
`_filtered` from `_books`, and it is the only place that rule lives.

## The idea in one paragraph

Keep `_apply_filter_and_sort` as the only rule for what is shown and in what order. Update
`_books` from the scan's report, compute the new `_filtered` with that same function, then
compare old and new `_filtered` by book id and tell the view only what differs: rows removed,
rows inserted, rows moved. Qt carries the current row and the selection along with their books
through those three operations by itself. Scroll and hover are not carried by Qt; they are
handled by an anchor (below). Changes wait while anything animates and are applied together.

## Inputs: what a scan reports

`ScannerWorker.result` already lists `inserted`, `reread`, `relinked`, `flagged` and
`unflagged` paths. The update fetches only those books by id (one query, not
`get_all_books`), so its cost doesn't grow with the library:

| Change | In `_books` |
|---|---|
| Inserted, unflagged | added (if visible: not deleted, excluded or missing) |
| Flagged missing | removed |
| Re-read | replaced: title, author, narrator, year (unless locked), duration, cover, files |
| Relinked | path and cover path updated in place (`update_book_location`, built) |

A re-read can move a book: a new title or author moves it in a Title or Author sort, a new
duration in a Duration sort, and a converted saved position in a Progress sort. A re-read can
also take a book into or out of an active search (a year filter, a title match).

## Applying the difference

1. Old order `O` and new order `N`, as lists of book ids.
2. Remove the ids in `O` that aren't in `N`, bottom to top, in contiguous runs
   (`beginRemoveRows`/`endRemoveRows` per run).
3. Walk `N`: a book not present is inserted at its place (runs of consecutive new books are
   one `beginInsertRows`); a book present at the wrong place is moved (`beginMoveRows`).
4. Every operation is wrapped so its end call always runs (the `try/finally` rule for
   `beginResetModel`, CLAUDE.md).
5. Repaint the rows whose content changed without moving (`dataChanged`, by id).

Moves are computed as a longest-increasing-subsequence of the survivors' old positions: the
books on it stay, only the rest move. One re-read book whose title changed is one move, not a
reshuffle of everything between its old and new place.

**When a row-by-row update isn't the right tool:** three cases change the whole list at once,
and there the plan does one reset, with the anchor and the current book put back afterwards:

- The search had no match and now has one, or the other way round. A search with no match
  shows the whole library (red field), so one book can turn 1 row into 700.
- The current sort's entry disappears from the sort menu: sorting by Finished or Progress when
  the last such book is removed. `_rebuild_sort_combo` falls back to another sort.
- A tag search (`#tag`) whose tag was renamed or deleted elsewhere. Not caused by scans, listed
  for completeness.

## Scroll, current row, selection, focus, hover

**Current row and selection** follow their books through every operation (Qt persistent
indexes). Keyboard focus is not touched: the operations don't move focus, and the list keeps
it.

**Scroll: an anchor.** Before the change, record one visible book and its y offset in the
viewport; after, scroll so that book is back at the same offset, in whole rows. The anchor is,
in order:

1. the book under the pointer, if the pointer is over the list;
2. else the current (keyboard) book, if it is visible;
3. else the first visible book (`_first_visible_row`).

So a book sorting in above the view (Last added, descending: new books arrive at the top) doesn't
push the list down, and the book under the pointer stays under it.

**What the anchor can't do:** in a single-column mode (List, 1-per-row) a change inside the
viewport still moves the other visible rows, above or below the anchor. In a grid (2-per-row,
3-per-row, Square) a book inserted or removed before the anchor shifts every following cell by
one place, wrapping between columns, so even the anchor book can change column.

**Recommendation (question 1 below):** changes that touch visible rows wait while the pointer is
over the list; changes outside the viewport apply at once, with the anchor keeping the view
still. When the pointer leaves the list, or the Library closes, the waiting changes go in. So
nothing ever moves under the pointer. With the pointer away and the keyboard in use, changes
apply with the current book as the anchor.

**Hover** is stored by book id in the model (`_hovered_path`, an id despite its name), so it
follows its book. The delegate keeps four more per-book states keyed by **path**:
`_kbd_selected_path`, `_kbd_hover_path`, the hover text scroll, and the List-mode hover fade.
A relink changes a path, so these either move to ids or are renamed in the same step as
`update_book_location`. Part of the work, not a side task.

## A removed book that is current, selected or under the pointer

- **Current or selected:** the current row moves to the book that takes its place (the next
  one), or to the previous one if it was last; its selection is dropped. The keyboard highlight
  (`_kbd_selected_path`) moves with the current row.
- **Under the pointer:** with the recommendation above it isn't removed until the pointer leaves
  the list. A click on it meanwhile plays it, the open check finds it missing, and the usual
  "File missing" path runs, the same as a click a moment before the scan.
- **Open in Book Detail:** Book Detail stays open on it (its own panel; it isn't closed by a
  scan). Its play button runs the same open check.
- **The playing book:** its row is removed like any other flagged book, and it keeps playing
  (spec 5.1: a scan never unloads the loaded book; the next file open that fails does).

## Nothing during an animation

The changes are queued and applied in one pass when none of these is true:
`_ui_busy()` (theme fade, a flow animation, a panel slide), the Library's own slide
(`_is_animating`), a view-mode or sort change in progress, the scrollbar being dragged, a mouse
button held in the list, a smooth wheel step still running. Until then they accumulate: a book
inserted and then flagged before the pass is simply not shown.

## 50 books arriving at once

The watcher already batches a burst into a few scans, and `_refresh_when_settled` coalesces
their reports. One pass then does up to 50 inserts, grouped into runs where they sort together.
Each insert costs Qt a walk of the persistent indexes and a relayout; for a burst, the pass
uses `setUpdatesEnabled(False)` around the operations and one repaint at the end, so there is
one visible change, not 50.

To measure before calling it done (CLAUDE.md: an order of magnitude past the real library):
a synthetic library of 5000 books, 50 arriving, in each view mode and sort order. Record the
pass's time and the worst frame gap with the Library open and scrolling. If a pass over 50 is
too long, the fallback is one reset with the anchor and current book restored (same visible
result, one operation).

## Cover loading and the preloader: what can go wrong

1. **New books have no cover cached.** Visible new rows need `_load_visible_covers` after the
   pass (as `refresh` does today, with its retry while the new rows have no geometry yet).
2. **The preload queue doesn't know new books.** It is built once from `get_all_books`. A new
   book outside the viewport would never be warmed. New ids are appended to the queue and the
   idle preload restarted.
3. **The queue holds stale `Book` objects.** A relinked book's queued entry has the old path and
   cover path, and the relink deleted the old thumbnail, so the preloader loads nothing and the
   row shows no cover. Queue entries are looked up by id at dispatch instead.
4. **A re-read can change the cover** (a `cover.jpg` copied in after the first read). The
   thumbnail is regenerated at the same path, so `_cover_cache[id]` and every
   `_sized_cover_cache` entry for that id are stale: evict both on a re-read whose cover path
   or cover file changed. If it is the loaded book, its main cover and cover theme too.
5. **A worker finishing for a removed book** writes its cover into the cache for an id no row
   shows. Harmless (`_emit_for_id` finds no row); the cache entry stays until eviction.
6. **A worker finishing during the pass's animation wait** must not emit row repaints during a
   slide (`_on_cover_loaded` already skips the emit while `_is_animating`). Unchanged.
7. **2-per-row's per-column margins** come from `row % 2`, so an insert changes every following
   cell's column. Its sized-cover key is the same size in both columns (CLAUDE.md), so the
   cache stays valid; only the paint position moves.
8. **The preloader's sized key** is for the current view mode. Pending changes are applied
   before a view-mode switch, not after, so the switch's own warming sees the new books.
9. **A flagged book's cover file may be gone** with its folder: its load fails and leaves no
   cache entry; it isn't shown anyway.

## Related fixes this would make easy (not in the plan unless asked)

- `BookModel.update_book_metadata` (Book Detail edits) re-sorts `_filtered` with no signal to
  the view at all, so after a title edit the view's rows and the model's rows disagree until
  the next reset. It could use the same difference pass.
- The Library could apply changes while closed as well, instead of `refresh(force=True)`, so it
  keeps its scroll and current book for the next opening. Today's refresh on opening stays as
  it is in this plan.

## Tests

- **Model:** the difference pass against `QAbstractItemModelTester` (PySide6.QtTest), which
  checks every signal Qt receives is consistent; random insert/remove/rename sequences compared
  with a from-scratch `_apply_filter_and_sort`.
- **Real app, offscreen, then live checks for Pryme:** each view mode, each sort order, with
  and without a search; insert above, inside and below the viewport; remove the current book,
  a selected book and the hovered book; relink and re-read a visible book. Measured with
  the view's `visualRect`: the anchor book's y before and after
  (whole pixels), the scrollbar value, the current row's book, the selection, the hovered id.
- **Scale:** the 5000-book, 50-arrivals measurement above.

## Questions for Pryme

1. Changes to visible rows: wait while the pointer is over the list (recommended), or apply at
   once with the pointer's book as the anchor?
2. Should the closed Library also update row by row, so it reopens where it was? The plan
   leaves today's refresh on opening.
3. A new book arriving in view: just appear (as the spec says now), or a brief sign?

## As built (2026-12-23, `ee51f8c` and `490df44`)

**Pryme's changes to the plan:**
- **Pointer over the list:** no waiting for it to leave. Changes apply once the pointer has been
  still for 2 s, with no button held and no scrolling, using the anchor. Clicks on the list are
  ignored for 0.5 s after a pass that moved visible rows (`_click_block_until`, in the viewport
  event filter). All changes wait, not only those touching visible rows: in a grid an insert
  outside the view can still shift visible cells.
- **At the top:** a list scrolled to the top stays at the top, whatever the anchor.
- **Reordering:** one `layoutChanged` with `changePersistentIndexList` for the surviving books,
  instead of `beginMoveRows` and a longest increasing subsequence. Order: remove runs, one
  reorder if needed, insert runs (`BookModel.sync_filtered`).
- **The other refreshes:** while the Library is open, Tags, Stats and Excluded Books refresh at
  once (their panels can't be open with the Library, so nothing moves on screen);
  `apply_current_state()` waits for the Library to close (it can restyle the window behind it).
  The Library can't be opened in the empty state, so correction 5's first-book case is still
  handled on close.
- **`update_book_metadata`** uses `sync_filtered` (its own commit, `490df44`).
- **Answers:** (1) as above; (2) the closed Library keeps today's refresh, and a change that
  never got applied before the Library closed gets it too (`take_pending_changes`); (3) new
  books just appear.

**Where things live:** `BookModel.apply_book_changes` / `sync_filtered` / `book_for_id` (an
id map, also used by the preloader at dispatch); `LibraryPanel.queue_scan_changes`,
`_poll_pending_changes` (100 ms), `_capture_anchor` / `_restore_anchor`,
`_apply_pending_changes`; `BookDelegate.rename_path`; `LibraryDB.get_visible_books_by_paths`;
app `_on_small_scan_result` merges reports into `_settled_changes`, `_refresh_when_settled`
hands them to the open Library.

**Not done from the plan:** the loaded book's main cover and cover theme are not reloaded when a
re-read changes its cover (item 4's last sentence). The Library row's cover is.

**Known limit, as the plan said:** in a grid, a book inserted before the anchor shifts the
anchor one cell, so it keeps its row but can change column; the pointer can end up over the
neighbouring book. The 0.5 s click block covers a click in that moment.

**Tests:** `tests/test_library_row_updates.py` (2400 random scan-like changes under
`QAbstractItemModelTester` in Fatal mode, each compared with a fresh filter and sort; current
row and selection on a real `QListView`; the no-match reset; the metadata edit).
Real app (`rows_*` in `tests/realapp_driver.py`, 150 books): each view mode in Title sort, a
search in List and 2 per row (a non-matching arrival stays out), 3 per row in Last added
descending, the top case, a still pointer (applied after 2.2 s, clicks blocked then free), and
the current book's folder removed (the current row moves to the next book). Every case: no
reset, anchor y unchanged to the pixel, scroll still on a row boundary, current row and
selection kept, order equal to a fresh sort.

**Measured** (offscreen, which reads ~25% high; 5000 books, 50 folders copied in at once, one
pass each time):

| Mode | Title: pass ms | Last added ↓: pass ms | worst main-thread gap ms |
|---|---|---|---|
| List | 60 | 52 | 148 / 92 |
| 1 per row | 40 | 44 | 50 / 68 |
| 2 per row | 53 | 45 | 76 / 68 |
| 3 per row | 47 | 64 | 98 / 100 |
| Square | 46 | 66 | 75 / 74 |

A pass splits into about 10 ms of DB and sort menu, 12-26 ms in the model and 15-30 ms of Qt
layout (`doItemsLayout`, needed to put the anchor back). The worst gap covers the whole window
from the scan's result to the repaint, including Tags/Stats/Excluded refreshes (8-14 ms).
`FABULOR_SCALE=1 pytest -k 50_arrivals` reruns it.

