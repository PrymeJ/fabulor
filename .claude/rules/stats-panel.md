---
paths:
  - "src/fabulor/ui/stats_panel.py"
---

# Stats panel: Timeline, streak counter, tassel, rows

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### DO NOT fold `animate_conceal` duration logic into `HourlyHeatmap.animate_reveal`
`animate_conceal` (on both `HourlyHeatmap` and `StreakGrid`) is **additive-only**: it reuses the `reveal_progress` property in reverse (1.0→0.0, 600ms) and is the streak↔heatmap transition's drain phase. `HourlyHeatmap.animate_reveal` and `paintEvent` stay byte-for-byte unchanged. `animate_conceal` restores the 1000ms reveal duration in its `finished` callback so the following construct wave runs full-length, and tracks its pending slot in `self._conceal_slot` (disconnect only when present — avoids `Failed to disconnect (None)`). The asymmetric duration restore is the whole point; do NOT share a `setDuration(600)` between the two methods. Relatedly: `StreakGrid.set_data` must NOT call `animate_reveal()` — the caller (`_switch_timeline_view` / `_on_tab_changed`) fires exactly one reveal on the visible grid, else the tab-change reveal double-fires and hitches.

### DO NOT give the label-cascade enter/exit `_label_local` the same opacity-window formula
`HourlyHeatmap`/`StreakGrid`'s per-label cascade (top date labels, left-gutter date/hour labels) must
use a DIFFERENT window-placement formula for entering vs. exiting, not the same formula run with
`_label_progress` going the other direction. Enter anchors each label's fade-in window from the START
of the timeline (`start` to `start + span`); exit must anchor from the END (`end - span` to `end`,
where `end = 1.0 - start`). Reusing the enter formula for exit (just feeding it a falling
`_label_progress`) silently breaks because clamping (`max(0, min(1, ...))`) masks the asymmetry: the
"leading" label ends up holding at full opacity until late in the exit animation instead of fading
first, which reads as the wrong cascade direction even though the per-label rank assignment
(`cascade_pos`) is correct. This was found and fixed 2026-06-18 — see NOTES.md "Timeline tab visual
rework" for the verification approach (hand-computed opacity at several progress values per rank
before trusting it visually). Also: `_label_sweep_in` must be initialized in `__init__` (both
classes) — it was previously only ever set inside `animate_labels_in`/`animate_labels_out`, so the
very first paint before either had run raised `AttributeError`.

### DO NOT keep the streak count-up's "previous shown" value in-memory only
`StreakGrid.animate_streak_count(previous=...)` needs to know the streak value as of the last time it
actually animated, to decide whether to run the pause-then-tick second leg. That value MUST be
persisted via `Config.get_last_shown_streak()`/`set_last_shown_streak()` (QSettings-backed), not kept
only in `StreakGrid._last_animated_streak` (in-memory instance state). An in-memory-only value resets
to `None` on every app launch, so the session's first reveal always falls into the "no prior value,
skip the pause" branch — even when the streak genuinely grew while the app was closed. `None` (not
`0`) is the correct "never tracked" sentinel: defaulting to `0` would make a pre-feature upgrade with
a real non-zero streak misread "never tracked" as "previous was 0" and spuriously play a 0→N
pause-then-tick that implies growth from nothing.

### DO NOT let the Stats panel's Timeline slide-reopen skip the streak catch-up tick
`QTabWidget.currentChanged` only fires when the active tab index changes. If the Stats panel slides
open with Timeline already the remembered active tab (the normal case — panel was last closed on
Timeline/Streak), `_on_tab_changed` never runs that session; the only code path is
`refresh_current_tab() -> _refresh_time() -> StreakGrid.set_data()`, which correctly never animates the
grid (slide-reopen must never animate grid cells/labels — established rule, see the `animate_conceal`
rule above). Without an explicit exception, that same flow also silently swallowed the streak
count-up: `set_data()` snapped the number straight to its new value with zero comparison against the
persisted previous value, so a streak that grew while the panel was closed showed the new number with
no visual call-out at all. Fix: `StatsPanel._refresh_time(streak_mode=...)` takes `"full"` (tab click /
view-switch seam — runs the normal two-leg `animate_streak_count()`), `"catch_up"` (wired only from
`refresh_current_tab`'s Timeline branch — calls `StreakGrid.catch_up_streak_count(previous)`, which
snaps to the old value and ticks to the new one WITHOUT touching the grid at all), or `"none"`
(background refreshes like `refresh_all` — leaves `set_data()`'s plain snap untouched). This is the
one deliberate place where the streak number's animation rule diverges from the grid's blanket
"never animate on slide-reopen" rule — the grid stays fully static every time, the number gets a
narrow exception so a real change is never silently dropped.

### DO NOT trust a callee's busy/no-op guard to protect a caller's OWN side effects
`TasselOverlay.play()`'s `_busy` flag correctly no-ops repeat calls for the bookmark slide animation
itself, but `StatsPanel._on_tassel_clicked` also independently calls `_switch_timeline_view()` on
every click — and that call was NOT gated on anything, so rapid clicking queued up multiple
overlapping `_switch_timeline_view()` cycles (each its own `animate_conceal`/`animate_labels_out`
pair) racing over the same grid visibility state, which could hang the Timeline view indefinitely
with both grids left hidden. Fixed via a public `TasselOverlay.is_busy` property that
`_on_tassel_clicked` checks itself before doing anything. General rule: if a caller triggers a side
effect ALONGSIDE calling a method that has its own internal busy/idempotency guard, the guard
living inside that method does not protect the caller's side effect — the caller must check the
same busy state itself (via an exposed property, not by assuming the callee's no-op will be enough).

### DO NOT let `TasselOverlay`'s hand cursor and clickable region diverge
`TasselOverlay.__init__` does NOT call `setCursor(PointingHandCursor)` on the whole widget — that
was the original (2026-06-19) implementation and it was a real UX bug: the widget is wider/taller
than its actual clickable area (the tab rect plus the tight tassel body box, via
`_in_hit_region()`), so a blanket cursor showed a hand over dead space where clicking did nothing.
The cursor is instead set dynamically in `mouseMoveEvent`, calling `setCursor`/`unsetCursor` based
on the exact same `_in_hit_region()` test that `mousePressEvent` uses. Any future change to the
clickable region (`_tab_rect`, `_tassel_rect`) must keep reading through `_in_hit_region()` from
both methods — do not special-case the cursor logic or the click logic separately, or they will
silently drift apart again.

### DO NOT pass raw DB rows directly to `StatsRowModel` or `FinishedBookThumb`
Always call `StatsPanel._inject_active_covers()` on the row list first. Raw rows carry only `cover_path` (scanner thumbnail); `_inject_active_covers` adds `active_cover_path` from `book_covers`. Skipping it causes stats panel thumbnails to show scanner art instead of the user-selected cover. (Heading formerly named `BookDayRow`, the widget-per-row class `StatsRowModel`/`StatsRowDelegate` replaced in the 2026-08-05/09 Stats delegate migration; the rule is unchanged and applies at every row site.)
