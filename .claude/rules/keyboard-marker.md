---
paths:
  - "src/fabulor/app.py"
  - "src/fabulor/ui/focus_marker.py"
  - "src/fabulor/ui/panels.py"
  - "src/fabulor/ui/hover_tracker.py"
  - "src/fabulor/ui/ramp_highlight_fade.py"
  - "src/fabulor/ui/speed_controls.py"
  - "src/fabulor/ui/sleep_timer.py"
  - "src/fabulor/ui/sprint_panel.py"
  - "src/fabulor/ui/audio_controls.py"
  - "src/fabulor/ui/excluded_books.py"
  - "src/fabulor/ui/main_window_builders.py"
  - "src/fabulor/ui/stats_panel.py"
---

# Traveling marker, fill highlight, arrow navigation and mouse/keyboard hover

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

---

The rules below stood only in the update entries at the end of CLAUDE.md.

### `_kbdnav_cursor_anchor` cannot be shared, and `QTabBar` hover needs a `QHoverEvent`

**Two generalizable facts worth keeping separate from the session narrative:**

1. **`_kbdnav_cursor_anchor` cannot be shared by any second consumer, even read-only, even with
   care.** It answers one specific question — "where was the mouse when keyboard mode BEGAN" — and
   `_set_keyboard_nav_active(True)` fires on EVERY qualifying keypress, not just the first; its
   early-return only skips the anchor WRITE once already active, so the very FIRST arrow press
   after a panel opens (the `False`→`True` transition) always re-stamps this anchor to the mouse's
   CURRENT position before any handler that reads it runs. A hover-pickup feature needing "has the
   mouse moved since I last checked" needs its OWN anchor (`_pickup_cursor_anchor`, added this
   session) — this is the THIRD independently-discovered failure from assuming these two questions
   could share one variable (TODO_ARCHIVE.md's "Attempt 1"/"Attempt 2" for the first two, in a
   different form each time).
2. **`QTabBar`'s native `:hover` is driven by real `HoverEnter`/`HoverMove`/`HoverLeave` events
   (`WA_Hover`), not `MouseMove`.** A synthetic `QMouseEvent(MouseMove)` dispatched via
   `QApplication.sendEvent` does NOT update `State_MouseOver` (confirmed directly — matches this
   file's documented Wayland/KDE synthetic-event unreliability elsewhere, e.g. the Themes swatch
   grid), but a synthetic `QHoverEvent(HoverMove)` DOES, cleanly and correctly. While the keyboard
   suppresses native hover via QSS (`[kbdnav="true"]...`), the mouse resting elsewhere never
   delivers such an event to the bar, so Qt's internal hover state goes stale and does NOT
   self-correct even on later genuine mouse movement (leaving and re-entering the bar doesn't fix
   it — only a click does). `MainWindow._resync_tab_bar_hover` dispatches one corrective
   `QHoverEvent(HoverMove)` at the real cursor position the instant keyboard mode releases — this
   is what finally makes Settings' two pre-existing tab-bar hover-suppression QSS rules safe to
   port to Stats (two earlier 2026-09-10 attempts broke reclaim in exactly this way and were
   reverted with "no mechanism confirmed" — see NOTES.md 2026-09-10 and 2026-09-15).

### Mouse against keyboard hover on a list: poll `QCursor.pos()`, never react to `entered`

**Mouse/keyboard hover fight — the fix is now the reference implementation for this app's
"most-recent-input-wins" principle on a `QAbstractItemView`, and TWO EARLIER ATTEMPTS at the
identical Stats bug both failed live before this one shipped.** Keyboard Up/Down/PgUp/PgDn/
Home/End on `StatsRowListView` (Day/Week/Month) move `_hovered_row` — the SAME state mouse hover
writes, by explicit live design call ("down arrow goes to the first row, highlights using the
current mouse hover"). `keyPressEvent`'s own `self.scrollTo(...)` moves row content under a
stationary cursor, and Qt still re-evaluates what's under it and can re-fire `entered` for
whatever row the mouse now occupies — even with zero real movement. Attempt 1 (exact
`QCursor.pos()` equality, refreshed on every `mouseMoveEvent`) failed live: this desktop's
cursor-position reporting is not reliably exact-equal across two reads even with the physical
mouse untouched (matches this file's own existing Wayland/KDE cursor-and-hover-quirk catalog), so
the gate was a near-always-true "moved" reading — "goes back to mouse... more aggressively"
(worse than before the fix, since the accompanying cursor-shape fix made Qt's hover
re-evaluation fire more reliably). Attempt 2 (a flat 150ms suppression window after every
keyboard move) never addressed the deeper problem: reacting to `entered` AT ALL inherits its
firing-order ambiguity relative to `scrollTo()`, which is a Qt internal, not a contract.

**The fix that actually worked ports `MainWindow._kbdnav_cursor_poll`/`_KBDNAV_CURSOR_JITTER_PX`
verbatim in shape** (the traveling-focus-marker's own, proven mechanism, already used by
Settings/Speed/Sleep/Sprint) rather than inventing a fourth mechanism: `StatsRowListView` gets its
own `QTimer` (`_kbdnav_hover_poll`, same 60ms/3px constants as the app-level version, see
`_STATS_KBDNAV_HOVER_POLL_MS`/`_STATS_KBDNAV_HOVER_JITTER_PX`) that independently samples
`QCursor.pos()` on its own clock — never reacting to any Qt hover SIGNAL while keyboard mode is
active (`_on_entered` is silenced outright) — and only hands control back to the mouse once it has
moved past jitter tolerance AND is genuinely resting over a real, DIFFERENT row (mirrors
`_cursor_over_navigable_control`'s two-part test: moved, AND actually over something). **If any
future panel needs this same "keyboard wins unless the mouse genuinely moved onto something else"
behavior, start from this poll design — an anchor-refresh design (the shape both failed Stats
attempts used, and the shape the still-paused Settings/Speed/Sleep/Sprint hover-pickup TODO item
tried and abandoned twice, see TODO.md) has now failed at this exact problem three separate
times.** Pryme's own framing, worth keeping verbatim for any future session extending this:
"Make the keys pickup from where the mouse is, and make the keys win unless the mouse hovered over
something else. This principle should be observed throughout the app with a holistic approach" —
named explicitly as not-yet-applied to Library's own pagination (same symptom: "Library doesn't
get it correctly either. Pagination makes it jump to the mouse"), deferred to TODO.md.

A SECOND, related bug surfaced from the same live re-test once the poll shipped: `showEvent` and
`leaveEvent` (both pre-existing, from the 2026-08-09 blur-grab hover-flicker fix) fire on EVERY
one of `TransportBarBlurOverlay._grab_and_blur`'s 5-15x/sec hide/show ticks while blur is enabled
and a book plays, completely unrelated to real mouse input — and both were unconditionally
re-deriving/blanking `_hovered_row` from the current cursor position on every single tick,
defeating the poll's exclusivity entirely. Pryme's own diagnosis pinned it directly: "The problem
is the blur. If I turn it off, I can navigate there with arrows. If it is on, mouse always wins."
Fixed by making both handlers defer to keyboard-hover mode exactly like `_on_entered` does — an
EARLIER version of the `showEvent` fix had called `_exit_kbdnav_hover_mode()` unconditionally
there, reasoning (wrongly) that a blur-grab-triggered visibility change was "unrelated to keyboard
state" and should always win; it is in fact the opposite, being the highest-frequency source of
spurious hover reclaims in the whole system.

### A property rule that targets a `QTabBar`/`::tab` must repolish the tab bar itself

*Previously: 2026-09-08 Session 3 — Fill-highlight follow-up fixes, and a theme-key rename.
Two real regressions found in Session 2 earlier the same day: `kbdnav_fill_active` could get stuck
`"true"` on a panel after switching from "fill_highlight" back to "traveling" — nothing ever
cleared it under traveling style, since it's written only from the fill_highlight branch — fixed
via `MainWindow.clear_all_kbdnav_fill_active()`, the mirror-image of the existing switch-TO-
fill_highlight clear that only handled one direction. Also: **`_set_kbdnav_property`'s repolish
loop never walked the settings `QTabBar` itself, only `QPushButton` children** — `QTabBar`'s
`::tab` sub-controls cache their own style state and don't re-resolve from an ancestor's
unpolish/polish alone (the exact same fact `_set_keyboard_nav_active` already has its own
tab-bar-specific repolish block for, 2026-09-04 — the newer, more general helper never got the
same treatment). This made a new `kbdnav_tab_focused` property's own QSS rule (added this session
so fill_highlight shows a highlight on the tab bar itself, not just inside a tab) appear to work
only when an UNRELATED event — a theme switch, which does its own full repolish — happened to
also repolish the tab bar; reported live as "worked for some themes, then didn't on the same
themes again." **Any future property whose QSS rule targets a `QTabBar`/`::tab` must repolish the
tab bar explicitly — repolishing an ancestor is not enough**, joining the existing "polishing a
parent does not re-resolve a child's cached style" rule in this file's Debugging discipline
section as a second, tab-bar-specific instance of it. Also fixed: `kbdnav_fill_highlight` was
missing from `_NO_BASE_INHERIT_KEYS`, so every theme silently inherited The Color Purple's
override; and — per live color-consistency feedback comparing a Look-tab pattern-button screenshot
against a Library-tab tab-bar screenshot — keyboard focus on the tab bar was switched from the
pattern-button fill color to the SAME color mouse hover already uses, surfacing that the relevant
key was already shared across Settings/Stats/Book Detail despite its `settings_tab_hover_*`
name — renamed to `tab_hover_bg`/`_opacity`/`_text` (all ~30 theme entries, both stylesheet
functions, and a stray reference in `cover_theme.py`'s cover-art generator that the rename grep
caught). Mouse hover on a different tab is now also suppressed once keyboard focus lands on the
tab bar (narrow fix, not the full hover-pickup consolidation — that stays paused, see TODO.md).
Theme-key doc groups renumbered (GROUP 8 had shrunk to one entry, folded into GROUP 9/MISC UI).
Also this session: Look/Controls tab reordering, a Themes-tab label/spacing fix, and dimming the
theme-pool bulk buttons when they'd be a no-op — all direct live-feedback fixes, no new mechanism.
Full trace: SESSION.md, 2026-09-08 Session 3. Commits `ac0c9f1`, `8eedb00`.

### Fill highlight: `kbdnav_fill_active`, `kbdnav_marker_active` and `kbdnav_style` must never be conflated

*Previously: 2026-09-08 Session 2 — Added a second, alternate keyboard-nav marker style:
"fill highlight" (Settings > Look toggle, alongside the existing "Traveling marker", default
unchanged) tints the focused control's own background toward a lighter/desaturated accent instead
of drawing the separate `TravelingFocusMarker` overlay widget. `config.get_keyboard_marker_style()`
("traveling" | "fill_highlight"). New: `themes.derive_lighter_accent_rgb()` (Qt-free, `colorsys`,
same hue/lighten-desaturate design as `StreakGrid._derive_longest_fill` but independently tuned —
+12/255 value boost after two live tune-downs from +60/255, since a single global boost read wrong
on some themes' accents regardless of tuning); `kbdnav_fill_highlight` (Group 10 optional
per-theme hex override, for exactly the themes where the derived color still doesn't fit — see the
theme-key doc block); `kbdnav_fill_active` (a THIRD kbdnav QSS property, deliberately distinct
from the pre-existing `kbdnav_marker_active` — the two must never be conflated, see below);
`kbdnav_style` (a new, always-set property recording which style is active, needed because the
two style-specific properties above are each written only by their own style's code path and are
therefore unreliable to gate an "is NOT this style" check on).

**Four live-reported bugs in one feature, escalating in subtlety, each requiring the fix to be
re-opened rather than a fresh guess layered on top:** a genuinely novel QSS combinator
(`QTabBar:focus::tab:selected`, a pseudo-state chained ahead of a sub-control — nothing else in
this codebase's stylesheets does this) caused paint artifacts on Settings tab switch and was
removed outright rather than debugged blind; the new fill rule was first gated on the PRE-EXISTING
`kbdnav_marker_active` property, which is the traveling style's own "is the marker's patrol
visible" flag — conflating the two made the fill paint on top of the real traveling marker
whenever it was genuinely showing ("traveling marker still everywhere" after supposedly switching
to fill_highlight — the two style names were briefly swapped in the live bug report itself, caught
and corrected mid-diagnosis); a missing `QPushButton:focus:hover` compound (this codebase's
established pattern for a control that's simultaneously hovered and keyboard-focused) was a real
but INSUFFICIENT fix for "fill skips painting when the mouse rests on the target button" — the
actual, deeper cause was a set of pre-existing, style-unaware `[kbdnav="true"] #pattern_button:hover
{ background: transparent; }` suppression rules (2026-09-03/04 vintage, written when only the
traveling style existed) whose ID-selector specificity beat even the `:focus:hover` fix; fixing
that split the ramp-preset buttons' own separate highlight (`kbdnav_marker_active` no longer went
true at all under fill_highlight, since it's normally set only by the marker's own dormant-state
callbacks) — closed by also driving that property off the same active/inactive value
`kbdnav_fill_active` gets. Full trace-by-trace narrative, including which fixes were later shown
incomplete rather than wrong: SESSION.md, 2026-09-08 Session 2.

### Arrow navigation on Speed, Sleep and Sprint: rows, grids, and why not Qt's native arrow stepping

*Previously: 2026-09-07 Session 1 — Full keyboard navigation added to the Speed, Sleep and
Sprint panels (branch `feature/traveling-focus-marker`, still NOT merged) — the three panels
that were never tab-based, so this also required GENERALIZING the traveling-marker modality
machinery (`_set_keyboard_nav_active`, `_focus_marker_in_scope`, the `kbdnav` QSS property,
the cursor hand-back poll) beyond Settings for the first time, via a new
`_kbdnav_active_panel_key` that parameterizes on the active panel rather than rewriting the
Settings-only logic — Settings' own path stayed byte-for-byte reachable throughout, verified
against the full 504-test suite plus no live regression reports. `PanelManager.
flat_panel_rows()`/`grid_layout_for()` are the new row source for a tabless panel — a third row
shape (a real `QGridLayout`, unlike anything on a Settings tab) is represented as one opaque
stop, same architecture as Themes' `swatch_box`, that hands off to `MainWindow.
_handle_panel_grid_arrows` for real 2-D grid movement read straight from Qt's own row/column/
span structure. **Five live-found bugs, several requiring a second correction after an
initially-plausible fix was shown wrong by direct evidence**: Sprint's entire grace-period
submenu was unreachable (`flat_panel_rows`'s walk had no case for a bare `QWidget` row-wrapper —
added recursive handling that tells a `QHBoxLayout` wrapper, one row, apart from a `QVBoxLayout`
wrapper, several rows); plain Space did nothing because the code explicitly swallowed it instead
of deferring to Qt's own native Space-click; Right/Left at any row boundary could silently jump
to an unrelated row because deferring to Qt's native inter-sibling arrow stepping is NOT actually
scoped to the visual row — it follows construction order — the exact same shape
`_handle_settings_arrows` also uses and has "never shown live, but only out of luck," now flagged
in TODO.md rather than left implicit; a keyboard-focus QSS rule written as a bare
`QPushButton:focus` type selector leaked onto every plain button in the panel including
`stats_reset_btn` (a wrong in-code claim that its own ID rule would "outrank" the generic one —
it had no competing `:focus` rule at all), fixed by giving the grid's one non-ramped button
(`end_chap_btn`/`_eoc_btn`) a dedicated objectName; and the marker visibly slid off-panel with a
closing panel's slide-out on Speed/Sleep/Sprint (Settings already had this exact fix from an
earlier session, just never generalized) — now one shared `_clear_focus_marker_for_close`
helper instead of three near-copies. Also fixed: Sprint was completely missing from Tab/
Shift+Tab cycling, a pre-existing gap unrelated to this session's own work. Design corrections
applied live, not deferred: a text field's Left/Right went from "defer to native" (wrong — moves
the text cursor) to "swallow" (also rejected — "just let them continue the navigation") to
remapping Left/Right onto Up/Down for a one-item row; Sprint's duration field gained the same
digit-redirect Sleep already had, with an explicit rule that a bare digit always means duration,
never the second, conditional grace-custom field. Full narrative, including every live report
that caught each bug, in SESSION.md 2026-09-07 Session 1; live checks in TESTING.md; the
now-closed TODO.md item is removed, with the Settings-side Left/Right risk newly flagged there
instead of left implicit.

### DO NOT use `QListWidget.setCurrentRow()` in arrow navigation; suppress both halves of a spurious leave/enter pair

*Previously: 2026-09-05/06 Session 1 — Library's folder-list keyboard model rebuilt: cursor
position and selection are now fully independent — arrows never touch selection, Space/Enter is
the only thing that does, toggling (never splitting into add/remove keys).
`QListWidget.setCurrentRow()` is banned from this codebase's own arrow-nav paths for exactly this
widget's `ExtendedSelection` mode — it silently does `ClearAndSelect`; `_move_list_current_row`
(`QItemSelectionModel.setCurrentIndex(idx, NoUpdate)`) is the only correct way to move the cursor
alone. The current row shows as a small dot (`_FolderListItemDelegate`, `focus_folder_list_dot`),
not the traveling marker or a second fill — a fill couldn't stay legible once real selection
existed alongside it. Excluded Books (`ExcludedBooksPopup`) gained a full keyboard model of its
own, mirroring `ChapterList`'s Up/Down-scroll / Left-Right-expand / Space-Enter-activate split,
with the per-row hover-reveal eye itself standing in for a marker. Along the way: a genuine,
branch-independent interference bug between `transport_bar_blur`'s hide/show grab cycle and any
hover-driven UI (a real, matched leave+enter pair delivered to a perfectly stationary mouse,
confirmed live) — see that file's `_grab_and_blur` docstring and the "Hover-flicker" section
above, and `_leave_suppressed_recently` in `excluded_books.py` for the fix shape (suppressing only
half of a spurious pair is not enough; the matching half needs its own flag). Full narrative in
SESSION.md 2026-09-05/06 Session 1; live checks in TESTING.md.

### Adding a tab of button rows to the arrow navigation

*Previously: 2026-09-05 — Keyboard navigation extended from Look to Controls, Audio and Library
(branch `feature/traveling-focus-marker`, still NOT merged). Adding a button-row tab is now one
line in `panels._ARROW_NAV_TABS`; row membership goes by focus policy, and a widget in a tab's own
column becomes a one-item row (Audio's slider, Library's folder list). Large filled controls show
focus as a QSS fill shift instead of the marker (`_FILL_FOCUS_OBJECT_NAMES`). Full narrative in
SESSION.md 2026-09-05; live checks in TESTING.md; open items in TODO.md.
