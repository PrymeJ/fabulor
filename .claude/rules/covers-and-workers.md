---
paths:
  - "src/fabulor/ui/library.py"
  - "src/fabulor/ui/cover_loader.py"
  - "src/fabulor/ui/cover_memory.py"
  - "src/fabulor/ui/stats_panel.py"
  - "src/fabulor/ui/tag_manager.py"
---

# Cover caches and background workers

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### DO NOT rely on a lambda's `w=worker`-style default argument to survive a signal connection when that signal carries its own payload
A `w=worker` default in `lambda w=worker: ...` only protects against the *closure* capturing a
mutated `worker` variable later (the classic late-binding trap) — it does nothing to stop Qt from
overwriting that default with a real positional argument when the signal being connected to actually
emits one. `CoverLoaderWorker.finished = Signal()` (cover_loader.py) is a no-argument signal, so this
pattern works everywhere it's used in that class (`library.py`'s `_active_workers.discard(w)`
cleanup lambdas, `stats_panel.py`'s equivalents) — Qt calls the slot with zero arguments and `w`
correctly falls back to its default. `_StatsHistoryLookupWorker.finished = Signal(list)`
(stats_panel.py, added 2026-08-08 for the Stats eager-cover-warm fix) carries the query result as
its one argument — connecting `lambda w=worker: self._day_active_workers.discard(w)` to it crashed
live (`TypeError: unhashable type: 'list'`) because Qt bound the emitted `list` to the lambda's first
positional parameter regardless of the default, landing the list into `w` instead of the worker.
Fixed by giving the emitted value its own real parameter name (`def _on_finished(books, w=worker):`)
so `w` is never in the collision path. Before copying a `w=worker`-default cleanup lambda onto a new
signal connection, check whether that signal is genuinely no-argument like `CoverLoaderWorker`'s — if
it carries a payload, the payload needs its own named parameter, not a second default-argument slot.

### A shared, session-lifetime cache (`_cover_cache`, `_sized_cover_cache`, etc.) resets to empty on every app restart — "warmed once this session" is not "warmed," it recurs every launch
Confirmed the hard way (2026-08-08, Stats Day-tab cover-flash investigation): an early read of this
bug treated the first-ever-load-per-book flash as the same rare, accepted edge case the 2026-06-04
carousel fix (`b20a08e`) left in place — reasoning that a book only flashes once per session, so it's
a minor cosmetic cost. That framing missed that "once per session" is not "once" for a cache that
starts empty on every launch: a tab that surfaces many distinct books quickly (Day tab backfilling
through months of listening history) hits this "rare" case constantly, every single session, for
every book the idle preloader hasn't reached yet or structurally can't reach (see the preload-scope
consequence above). Before characterizing any cache-miss cost as "accepted" or "rare" because it's
gated on "has this book been seen this session," check what resets the cache and how often that reset
actually happens in real use — a session boundary that recurs on every app launch is not a rare
boundary.

#### `_sized_cover_cache`/`_get_sized_cover` — one shared fact, three consequences

This cache is load-bearing, not a performance nicety layered on top of an already-correct render.
Confirmed by direct measurement (2026-06-24): the scanner-side fixes alone (cover discovery,
LANCZOS thumbnail resampling, 320×480 cap) produced **zero visible improvement** in the library
grid, even after a full force rescan + app restart. The reason is `_draw_cover`'s own
`painter.drawPixmap(rect, cover, src_rect)` — a single Qt bilinear downscale straight from the
cached thumbnail (up to 320×480) down to the real cell size (as small as ~88×88) — which erases a
better source's quality gain regardless of how good that source is. `_get_sized_cover` exists
specifically to remove that downscale's *magnitude* (pre-shrink close to cell size via LANCZOS
first, so the final `drawPixmap` is a near-1:1 blit).

1. **DO NOT remove `_sized_cover_cache`/`_get_sized_cover` as "just an optimization."** If this cache is ever removed or bypassed, the library grid will silently regress to the exact "no visible difference" state this was built to fix — the scanner-side quality work is necessary but was proven, by measurement, insufficient on its own.
2. **DO NOT change `_get_sized_cover`'s scale mode to `KeepAspectRatioByExpanding`.** `_get_sized_cover` (`BookDelegate`, `library.py`) pre-scales the cached cover to roughly the grid cell size before `_draw_cover` runs its square/crop/letterbox branching. It deliberately uses a plain aspect-preserving bounded fit (scale by `max(dev_w/w, dev_h/h)`, same shape as `KeepAspectRatio`), NOT `KeepAspectRatioByExpanding` cropped exactly to the cell. This looks like the "more correct" choice for a pre-sized thumbnail cache — it isn't: `_draw_cover`'s letterbox branch needs the pixmap's real, uncropped proportions to compute its own centered inset; feeding it an already-cell-cropped pixmap breaks letterbox specifically while leaving the square/stretch/crop branches looking fine, so the bug would only surface on covers whose aspect ratio lands in the letterbox bucket (>8% ratio mismatch from the cell). Also do not raise the `UnsharpMask` strength in `_lanczos_qimage` (currently `radius=0.8, percent=25`; this is where the scale logic lives as of 2026-07-04 — `_lanczos_scale` is now just its main-thread `QPixmap` tail) without re-checking against a *photographic* cover, not just a flat-color graphic one — a stronger pass (`percent=60` was tried and reverted) reads as fine on graphic art but produces visible edge haloing on photographic gradients (skies, faces), described by the user as "out of focus, then we slapped an HDR filter on it." Full root-cause writeup in NOTES.md, 2026-06-24.
3. **DO NOT write `_sized_cover_cache` from a worker thread, read DPR off the main thread, or let the preloader's key drift from `_get_sized_cover`'s.** The idle preloader warms `_sized_cover_cache` off-thread (2026-07-04). Three invariants make that safe; all are load-bearing:
   - **The scale is split for thread-safety.** `_lanczos_qimage(QImage→QImage)` (the PIL LANCZOS + UnsharpMask) is the ONLY part that may run on a `CoverLoaderWorker` thread — it touches only `QImage` (a pure raster container) and PIL. `QPixmap` is a GUI-thread-only paint device: creating or reading one off-thread is undefined behaviour (works sometimes, crashes others). So the worker emits a `QImage` (`sized_cover_loaded`), and the `QImage→QPixmap` conversion + the `_sized_cover_cache` write happen on the main thread in `_on_preload_sized_cover_loaded` (QueuedConnection). NEVER write either cover cache from a worker; NEVER move the QPixmap step off-thread.
   - **DPR is read on the main thread at enqueue time and passed by value** into the worker (`_current_sized_key_dims()` reads `self.screen()`), because `screen()`/DPR access off the GUI thread is unsafe. Do not read it inside the worker.
   - **The preloader's key MUST equal `_get_sized_cover`'s paint-time key**, `(book_id, round(target_w*dpr), round(target_h*dpr))`. `BookDelegate.cover_cell_size()` is the single source of the per-view-mode `target_w/target_h` and MUST stay in lockstep with the cover-rect math in `_paint_grid_cell` (`r.width()-4, r.height()-4`), `_paint_one_per_row` (100×151), and `_paint_two_per_row` (118×180, column-aware X via `_TWO_PER_ROW_LEFT_MARGIN`, fixed size regardless of column). A mismatch is silent: the preloaded entry keys on the wrong size, is never hit at paint time, and the LANCZOS runs on the main thread during the slide anyway — the exact stall this warming exists to remove. Verified matching for all five modes when added; re-verify if any cover-rect formula changes. Warming is **current view mode only** (all-modes doesn't scale by library size — see NOTES.md cost table and the "FUTURE IDEA" first-page-per-mode note). Batching is also load-bearing: dumping all workers at once froze the main thread ~766ms (completion slots pile onto it), so keep `PRELOAD_BATCH_SIZE` batched — 4 is the measured ceiling; do not raise without re-measuring the real two-slot completion path.
4. **DO NOT assume `get_all_books()`'s active-library filter (`is_deleted=0 AND is_excluded=0 AND is_missing=0`) covers every book a preload/warm pass needs to reach.** The idle preloader's queue source is exactly this filtered query, which means a book can be excluded/soft-deleted/missing from the active library while still correctly appearing in Stats' Day/Week/Month history (a book listened to before being removed keeps showing in its historical periods — see the soft-delete-flags section above). Such a book's cover could NEVER preload, no matter how long the app idled — a permanent gap, not a timing one. Measured on a real library (2026-08-08): 21 of 70 distinct books referenced in Stats history fell into this gap. `db.get_stats_history_only_books()` (a cheap indexed query, sub-millisecond measured) closes it by feeding the currently-hidden-but-historically-relevant subset into the same preloader queue, appended after the active library. Any future preload/warm pass that sources its book list from `get_all_books()` alone should ask the same question before assuming full coverage.

### Do not go back to evicting a changed cover first
Copied from WHATS_BUILT.md (Scanner).

The thumbnail is written only when its bytes differ (2026-12-24), and re-read books whose thumbnail changed are reported through `covers_changed`; the app reloads their cached pictures in place (`LibraryPanel.reload_covers_in_place`, old picture until the new one arrives), which Stats and Tags share. Do not go back to evicting a changed cover first: that flashes the placeholder.

### DO NOT read `_cover_cache` to draw a cover or to decide that one must be loaded: ask `COVERS`
Since 2027-01-01 covers in memory have a limit (`ui/cover_memory.py`). Once it has been reached a full picture may be gone while its shrunk copy is still there. The Library asks
`COVERS.for_library(id)`, small thumbnails ask `COVERS.any_size(id)`; only the player's large cover wants the full picture or nothing (`get_cached_cover`). Reading the cache
directly gives a placeholder, or loads the cover again and again. Below the limit all three answer the same: keep it so, a library that fits must behave as if
there were no limit (Pryme).

**A list that asks for its covers only once must register its books in `COVERS.in_use`**, as the Library does for the rows on screen and Stats for its three lists. A cover dropped
from under such a list stays a placeholder until the list is rebuilt. Lists that keep their own scaled picture (Tags' `_CoverCanvas`, recently finished) don't need it; such a list must drop its own copies when it is loaded again, or a changed cover never shows. Pinned by `tests/test_cover_memory.py`.

### DO NOT move the lookup of a cover's file off the main thread in `_trigger_cover_load`
It looks like a free win (about 0.6 ms a cover). It is what hides the placeholders: it holds a new page back for the few ms its covers need to arrive.
Measured 2027-01-01 in a fast scroll: 5 to 15 placeholders as it is, 149 to 181 with an instant lookup, 339 to 370 in a prototype that did it in the background (`review/Report_270101_cover_memory.md`).
