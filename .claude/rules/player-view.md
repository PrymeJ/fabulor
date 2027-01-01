---
paths:
  - "src/fabulor/app.py"
  - "src/fabulor/book_switch.py"
  - "src/fabulor/library_controller.py"
  - "src/fabulor/session_recorder.py"
  - "src/fabulor/ui/controls.py"
  - "src/fabulor/ui/carousel.py"
  - "src/fabulor/ui/ui_helpers.py"
---

# Main window player view and book switching

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### DO NOT read `self.progress_slider.value()` (or any slider's `.value()`) in `_on_file_ready` to compute the "new position" for a switch animation
The slider value is stale at that point — `_update_ui_sync`'s `setValue` call is gated on `not slider_animating`, `not seek_under_way` (`is_seeking`, except for a seek past a cut, see "DO NOT remove either gate" below), and `not self._switch.flow_pending_progress`, and may not have run yet. The legitimate pre-switch capture happens earlier, in `self._switch.begin(...)` at selection time; `_on_file_ready` consumes it via `self._switch.take_progress_target()`. Always compute the target slider value from the authoritative data: `int((new_progress / self.player.duration) * 1000)`.

**Duration race corollary (also `_on_file_ready` and `_on_file_loaded_populate_chapters`):** For non-VT books, `player.duration` (`_cached_duration`) is populated by an mpv property observer on the mpv thread. In rare timing conditions it may be None when the queued `book_ready` signal is processed on the Qt main thread. Two rules apply: (1) in `_on_file_ready`, if `not dur`, set `new_val = None` and skip the animation entirely — never animate to 0 as a fallback, because `not dur` and `new_progress == 0` are different cases; (2) in `_on_file_loaded_populate_chapters`, if `not dur`, schedule a 150ms retry via the `self._switch.chaps_dur_retried` flag (reset on each book selection by `self._switch.begin(...)` in `_on_book_selected_from_library`) rather than calling `_set_chapter_ui_active(False)` prematurely — that makes the chapter label text transparent for the entire session.

**Chapter flow animation target:** `_on_file_loaded_populate_chapters` must compute `new_chap_val` from a chapter-list walk against `new_progress` (same algorithm as `_sync_chapter_ui`), NOT from `self.chapter_progress_slider.value()`. At the time this handler runs, the 200ms timer has not ticked; the slider still holds the previous book's chapter position, which equals `pre_chap`, making `pre_chap != new_chap_val` always False and degrading `animate_to` to `setValue`.

### DO NOT remove the animation-state guard in `_sync_progress_sliders` or `_sync_chapter_ui`
Both methods check whether the flow animation is running before calling `setValue`. If that check is removed, the 200ms UI timer will fight the animation frame-by-frame, causing visible jitter. The guard must survive any refactor of those methods.

### DO NOT remove the `self._switch.flow_pending_chapter` guard from `_sync_chapter_ui`
(Formerly `_pre_switch_chap_slider_value is not None` — same predicate, now read off the switch state machine.) Without this guard the 200ms timer can fire between the pre-switch capture in `self._switch.begin(...)` (`_on_book_selected_from_library`) and the `animate_to()` call in `_on_file_loaded_populate_chapters`, writing `setValue(chapter_at_pos_0)` to the slider. `animate_to()` then resets `_value = start` (= pre_chap) before animating, so the user sees: pre_chap → 0 (timer) → pre_chap (animate_to reset) → flow. This is the "blinks first, jumps, then flows" artifact. Mirrors the `flow_pending_progress` guard in `_sync_progress_sliders`. The capture is consumed once via `self._switch.take_chapter_target()`.

### DO NOT remove either gate from `_update_chapter_label_from_index`
Two gates must both survive: `player.is_seeking` and `self._switch.flow_pending_chapter`.

**One exception to the `is_seeking` gate (2026-12-31): a place past a cut** (`Player.stands_elsewhere`: a seek past a
cut file's end, `seek_fell_short`, or a held place). mpv stands somewhere else and never gets there, so on
mpv 0.42 `is_seeking` never clears, and its samples name the wrong chapter. There the label ignores the index it is
given and names the chapter at `player.time_pos`. `_sync_chapter_ui` calls it for such a place, only when the name
differs: it also selects the row in an open chapter list. The two sliders wait for `Player.seek_under_way` instead
of `is_seeking` for the same reason, and so does `_sync_persistence`'s guard (2027-01-01), or a skip back there isn't stored. In every other case `seek_under_way` equals `is_seeking`; do not widen the
exception. `flow_pending_chapter` has none. Pinned by `tests/test_realapp_cut_files.py`, which also checks that the bar
never goes back during an ordinary seek.

`is_seeking` suppresses VU-meter oscillation: intermediate `time_pos` events during a seek fire `chapter_changed` as mpv scans through chapter boundaries; the gate blocks all updates until the seek settles, then fires one clean update. The CUE-mode optimistic emit from `seek_async` is also suppressed — intentional; settle-time `time_pos` provides the update within ~100ms.

`flow_pending_chapter` covers the deferred populate path. When `_on_file_loaded_populate_chapters` is delayed until after `_on_library_hidden`, the seek can settle before the 50ms drain fires — leaving `_is_seeking` already False when `populate()` is called. `populate()` emits `currentRowChanged(0)`, which fires `chapter_changed(0)` and would write chapter 0's name to the label before `_sync_chapter_ui` corrects it. `flow_pending_chapter` is True throughout the `try` block of `_on_file_loaded_populate_chapters` (consumed only after it via `take_chapter_target()`), so this gate blocks the spurious index-0 write regardless of seek state.

### DO NOT let `_do_fade_with_slider_animation` iterate `chapter_progress_slider` when `_chapter_ui_active` is False
The slider loop in `_do_fade_with_slider_animation` must skip `chapter_progress_slider` when `mw._chapter_ui_active` is `False`. The theme overlay punch-through re-exposes the slider during the window between `_apply_stylesheets` (which repolishes child widgets and overwrites transparent colors with theme colors) and the `_set_chapter_ui_active` reapplication at the end of `_apply_stylesheets`. Without the guard the slider briefly renders at full opacity, causing a visible flash. Guard: `if attr == 'chapter_progress_slider' and not mw._chapter_ui_active: continue`.

### DO NOT restore `show_metadata=False` to `library_controller.apply_library_state`
The `show_metadata=False` argument was removed from the `apply_library_state` call in
`library_controller.py` on 2026-05-11. Do not restore it. It was silently overriding cover
display on every book switch — `_load_cover_art` owns `metadata_label` visibility and the
call was fighting it. If you think metadata visibility needs to be controlled at the
`apply_library_state` call site, stop and explain why before touching it.

### DO NOT set cursor or stylesheet on chapter widgets outside `_set_chapter_ui_active`
`_set_chapter_ui_active(active: bool)` is the sole owner of chapter slider cursor, chapter label stylesheets, and `WA_TransparentForMouseEvents` state. Do not set these directly in `_build_secondary_controls`, theme application, or any other call site. Theme changes repolish child widgets and clear instance stylesheets — `_apply_stylesheets` reapplies the correct state by calling `mw._set_chapter_ui_active(mw._chapter_ui_active)` at its end. The `_chapter_ui_active` flag tracks the logical state and must stay in sync: always route through `_set_chapter_ui_active`, never set flag or widget state separately.

### DO NOT call `_set_chapter_ui_active(False)` unconditionally at book selection time
For chaptered→chaptered switches, the chapter slider must remain visible and at the old position — it is the flow animation's start point. Hiding it unconditionally kills the flow: the slider clears, blinks, then animates from the old position instead of flowing smoothly. Protection against the `_set_bg_suppressed` repolish is handled by a lightweight `bg_color`/`fill_color` re-assert in `_set_bg_suppressed` itself, guarded by `not _chapter_ui_active`. That re-assert fires only when the slider is already inactive and is the correct and only place for this protection. The preemptive `_set_chapter_ui_active(False)` that previously lived in `_on_book_selected_from_library` was removed for exactly this reason — do not restore it.

### DO NOT animate a UI count-up toward a target derived from a coarser/truncated value than what live tracking will show
`_animate_percentage_label`'s tween must compute its end value as `round((new_progress/dur)*100, 1)`
— the SAME rounding the live 200ms tracker uses (`f"{percent:.1f}%"`) — not by re-deriving a percent
from the progress slider's `new_val` (`int((new_progress/dur)*1000)`, which TRUNCATES to the
slider's coarser 0-1000 scale). A true value like 739.97 truncates to slider tick 739 ("73.9%") but
rounds to "74.0%" — every book whose saved progress rounds up in its last digit reproduced a
guaranteed one-tick jump the instant the live tracker resumed after the tween. This is a
truncate-vs-round MATH mismatch, not a timing race — a settle-delay guard was tried first and
confirmed not to fix it (the jump was identical with or without the delay). Any future animated
label that shares a "coarse slider scale" data source with a "precise live display" must independently
verify both sides actually agree on rounding before assuming a delay/guard will paper over a gap.

### DO NOT replicate `apply_library_state(compute_library_state())` at a call site
`apply_current_state()` on `LibraryController` is the sole entry point for reconciling library UI state without scan side effects. Any call site that needs compute-and-apply (but not a scan trigger) must call `self.library_controller.apply_current_state()` — never inline the two-liner. Inlining the compute+apply pair creates sync-drift risk identical to the `upsert_book` / `upsert_books_batch` invariant: the pairing can drift independently from `apply_current_state`'s implementation. `_check_library_status` delegates to `apply_current_state` internally and additionally calls `handle_background_tasks`; use it only when a scan trigger is appropriate.

### DO NOT suppress the theme `bg_image` by overriding `visual_area` — regenerate the stylesheet without it
The theme `bg_image` is painted by `content_container`'s `QWidget#visual_area { background-image: url(...) }` rule in `get_player_stylesheet`. It is stripped in the no-book and empty-library states (where it overlapped the prompts/carousel/quote). The ONLY working suppression is `get_player_stylesheet(theme_name, suppress_bg_image=True)`, which omits the image at generation time. Do NOT attempt to cancel it with a child override (`visual_area` instance stylesheet, a `background-image: none` rule, or a dynamic property like the removed `carouselActive`): Qt's QSS cascade treats `background-image: none` as "unspecified", so the ancestor `url()` wins on the child per-property and the image survives (verified — a child `background-color` override applied while the image layered on top). `MainWindow._set_bg_suppressed(suppressed)` is the sole authority: it sets `_bg_suppressed`, sets `setAutoFillBackground(not suppressed)`, and re-applies the regenerated stylesheet. Since 2026-12-30 it does the last two only when the stylesheet's text differs from `content_container`'s: the same text again restyles and repaints the whole player (50-130 ms, seen as a stall in the scan banner's slide). Keep the two together: a restyle turns the fill off again, so setting it without one leaves it on (`test_an_unchanged_background_state_does_not_restyle_the_player`). `apply_library_state` drives it (`True` for empty + no-book, `False` for has_book) and `ThemeManager._apply_stylesheets` reads `_bg_suppressed` so a theme change in those states keeps the image stripped. `_show_carousel`/`_hide_carousel` must NOT touch background or `autoFillBackground` — suppression is owned by the state machine, not the carousel.

### DO NOT revert `_update_cover_art_scaling` to reading `cover_art_label.height()` for `target_h`
`_update_cover_art_scaling` uses `COVER_AREA_HEIGHT` (a module-level constant in `ui/ui_helpers.py`, imported into `app.py`) as `target_h`, not `self.cover_art_label.height()`. The live allocated height is transient and state-dependent — it reflects whatever the layout engine allocated at the moment of the call, which can be wrong during any state transition (empty→book, no-cover→cover, panel open/close). The constant decouples scaling from layout state and prevents any cover aspect ratio or state transition from breaking the layout. `cover_art_label` is also pinned with `setFixedHeight(COVER_AREA_HEIGHT)` in `_build_cover_art`. If the window layout ever changes, re-calibrate `COVER_AREA_HEIGHT` empirically by testing covers of various aspect ratios and confirming no bottom clipping in fit mode.

### DO NOT call `session_recorder.close()` after nulling `_current_book` / `current_file`
`SessionRecorder` is constructed with `get_book_fn=lambda: self._current_book` (`app.py`). `close()`
reads the book through that lambda at call time and gates its entire flush on
`listened >= 60 and book is not None` — if the book is already `None`, the flush is skipped
regardless of how long the session ran, and ONLY the misleading "< 60s threshold" log line prints
(it doesn't distinguish "too short" from "no book"). `_on_book_removed` (the helper called by
scan-location removal, the book-detail trash button, and confirmed-missing handling) used to null
`_current_book`/`current_file` BEFORE calling `close()`, silently discarding every active session —
including multi-hour ones — on any removal of the currently-playing book (FIXED 2026-06-25; see
NOTES.md "`_on_book_removed` nulled `_current_book` before calling `session_recorder.close()`").
Correct order, and the one any future teardown helper must follow: call `close()` FIRST (book and
player both still valid, so the position read is also correct), THEN clear `_current_book` /
`current_file`, THEN `player.terminate()`. `tests/test_session_recorder.py` pins this contract —
keep it green on any change to `_on_book_removed` or to `SessionRecorder.close()`'s guard.
