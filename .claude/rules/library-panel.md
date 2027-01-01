---
paths:
  - "src/fabulor/ui/library.py"
  - "src/fabulor/ui/scrollbar_jump.py"
---

# Library panel

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### DO NOT call `search_field.setText(...)` directly anywhere in `LibraryPanel` outside `set_search`/`clear_tag_filter_if_active`
Every direct write to the library search field must go through `self._programmatic_search_update = True` / `setText(...)` / `= False`, or through `clear_tag_filter_if_active()` (which already does this). `_on_search_changed` reads any unguarded `setText` as genuine user typing and overwrites `self._explicit_filter_text` — the value click-filter toggle-off/revert (author/narrator/year re-click, library reopen, left-click into the field) restores to instead of clearing to `""`. This bit twice in one day (2026-07-05, `6847330` and `a7271a5`) via two DIFFERENT pre-existing direct-`setText` call sites (`clear_tag_filter_if_active`'s old body, `focusInEvent`'s handler) that predated the guard and were never routed through it. If a new call site ever needs to change the field's text programmatically, route it through the guard or through `clear_tag_filter_if_active()` — never call `setText` on `search_field` bare.

### DO NOT remove the `has_progress` gate on speed application in `BookDelegate._resolve_playback`
Speed is only applied to `dur_disp` when `has_progress` is `True`. Books with no progress always show total duration at 1x regardless of per-book speed. Removing this gate causes incorrect duration display in the library view.

### DO NOT lay out a library row from the live viewport width — reserve the scrollbar's space
Any per-row geometry with **right-aligned** content (author, time column, progress %) must NOT derive its width or right edge from `option.rect.width()` / `r.right()` (the live viewport), because that value drops by `SCROLLBAR_EXTENT` (14px) when the vertical scrollbar appears and regains it when the scrollbar disappears — so filtering, which shrinks the list and toggles the scrollbar, makes right-aligned content jump by 14px. Lay out against a **stable** width/right edge that reserves the scrollbar gutter unconditionally: `BookDelegate._row_content_width(...)` (= `view.width() - 2*frameWidth - SCROLLBAR_EXTENT`) and `_row_stable_right(r)` (the stable right-edge x, use in place of `r.right()`) — 2026-07-06. The view width is fixed (the scrollbar takes space *inside* it, shrinking the viewport but not the view), so this is constant regardless of scrollbar state. Left-aligned content (title, the progress bar itself) is unaffected. **Fixed in both List (`_list_author_layout`, commit `9c20f40`) and 1-per-row (`_paint_one_per_row`, commit `9f8b06f`).** When adding ANY new right-aligned row content in ANY mode, route it through `_row_stable_right`/`_row_content_width`, never `r.right()`/`option.rect.width()` directly.

### DO NOT size a fixed-width IconMode grid cell against the nominal viewport width with zero slack
`QListView`'s default `frameWidth()` is 1px, taken off BOTH sides of the viewport (2px total) — the
real usable width for column math is `nominal_width - 2*frameWidth`, not the nominal width itself.
Confirmed live (2026-07-10): sizing 2-per-row's cell at `w=146` so `2*146` landed exactly on the
292px nominal viewport (zero slack) silently collapsed the grid to a single column — Qt had no
room to fit two cells once the real frame-adjusted width (290) was accounted for. Fixed by using
`cell_w=145` (`2*145=290`). Any future fixed-width grid-cell sizing in `library.py` must budget
against the frame-adjusted width, or verify live that the exact intended column count actually
renders — this failure mode is silent (no error, no log, just fewer columns) and is NOT caught by
arithmetic that only checks against the nominal window width.

### DO NOT use a uniform per-cell margin when a grid mode needs a middle gap smaller than its outer margins
For two adjacent cells sharing a uniform left/right margin `L`/`R` (every grid mode before
2-per-row), the visual gap between them is always `R + L` — with the normal symmetric case
(`L == R`), that's `2L`, exactly double the outer margin, for any `L`. There is no way to make the
middle gap SMALLER than the outer margins with a single per-mode margin; it requires per-COLUMN
margins instead. `BookDelegate._TWO_PER_ROW_LEFT_MARGIN` (a 2-tuple, one entry per column, derived
from `index.row() % 2`) is the pattern: column 0 gets a wide left / narrow right, column 1 gets the
mirror image, so the shared middle gap (`right_of_col0 + left_of_col1`) can be tuned independently
of the outer edges. `_cover_rect()` and `cover_cell_size()` must stay in lockstep with this (both
already take/use the column) — any new per-cell geometry in a multi-column mode that needs
independent outer/middle spacing should follow this same column-aware shape rather than trying to
force it out of a single margin value.

### DO NOT leave a `beginResetModel()` without a `finally`-guaranteed `endResetModel()`
`BookModel.set_books`/`sort_books`/`filter_books` wrap their reset pairs in `try/finally`. An
exception between the two calls leaves Qt permanently mid-reset: every subsequent filter or sort
logs `beginResetModel called ... without calling endResetModel first`, and the library panel stays
broken until the app restarts. One transient exception becomes a session-long outage. This bit for
real on 2026-07-30 — an emptied book title made `_apply_filter_and_sort` dereference
`None.lower()`, and the resulting strand broke the panel far more visibly than the crash itself
(`8678d68`). The `None` guard is fixed too, but **do not remove the `finally` on the grounds that
the known trigger is handled** — it guards the class of failure, not that one instance.

### DO NOT hold the list's drawing back with `setUpdatesEnabled(False)` while covers load
The window is still repainted around it, so the whole panel flashes between its bare background and the page (wheel and scrollbar drag, 2027-01-01; Pryme: "Horrible for people with seizure").
To keep placeholders from being drawn, change when the list moves, not whether it is drawn: `scrollbar_jump.page_on_next_turn` pages one event-loop turn after the click, because Qt repaints
the scrollbar, and everything else that is waiting, inside its own press handler. Check any change here on real frames from the window, not by counting missing covers: that count was
zero while the panel flashed. Pinned for the click by `tests/test_cover_memory.py`.
