---
paths:
  - "src/fabulor/themes.py"
  - "src/fabulor/ui/theme_manager.py"
  - "src/fabulor/ui/cover_theme.py"
---

# Themes, hover preview and the theme fade

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### Hover-preview theme application must never reach `_schedule_deferred_restyle` or any panel-level stylesheet
Previews are confined to main window, settings panel, and title bar via `get_base_stylesheet` — this
confinement is deliberate, not an oversight: a preview must not also restyle the library/stats/tags/
book_detail surfaces, which is real work avoided. **The confinement is narrower work, not cheap
work** — `mw.setStyleSheet(get_base_stylesheet(...))` targets the ROOT widget, so Qt re-polishes all
~642 descendants on every hover tick regardless. (Historical note: a rationale claiming the
confinement avoids "walking the whole widget tree" stood here until measurement killed it,
2026-08-01. The confinement stayed load-bearing for the reasons below; only its cost claim was
false.)

**The cost is not the sheet's SCOPE and not its CONTENT — this kills every content-based fix**
(measured 2026-08-02). `mw.setStyleSheet()` costs the same regardless of argument: the full 27-rule
sheet, a **single** `QWidget#mainwindow` rule, an **identical** re-set of the current sheet, and an
**empty** string all measure the same. Qt does not no-op an identical sheet, and clearing is as
expensive as setting. So: splitting the base sheet across the nine widgets its rules actually
target (all depth 1-2 under `mw`) saves **nothing**, and neither does emptying the root sheet by
moving the main-window background out of QSS — both were measured and are dead. Only *not calling
it*, or a shallower tree, helps. **Cost is panel-open-state dependent, not cadence dependent** (see
NOTES.md "hover-preview cadence vs. panel-state" for the full breakdown):
- **~430-440ms live** — theme apply with no panel/Themes-tab open (startup `apply_full_pass`,
  `_rotate_theme`, snapback-with-panel-closed). Matches the original n=120 organic-session figure.
- **~590-620ms live** — theme apply while the settings panel/Themes tab is open (hover preview,
  unhover snapback, panel-close snap-forward). **This is the figure that governs hover-preview
  responsiveness specifically** — it is what a user actually pays while browsing themes.
- Call cadence (fast/slow/organic-paced access) does **not** move either figure — confirmed across
  fast (~220ms), slow (paced past every debounce/fade constant in play), and human-jittered
  conditions, all landing in the same 588-620ms band regardless of pacing. Panel-open state is the
  variable, not timing between calls.
- An offscreen harness reads ~25% high on this same measurement — quote the live figures above, not
  an offscreen one.

Cost also tracks **visibility** (~22% higher with the four heavy panels shown, at identical widget
count) — consistent with the panel-open-state split above, not a separate effect. The multiplier is
tree DEPTH, not widget count (600 widgets flat = 11.9ms, the same 600 nested = 123.3ms, non-linear).
Note also that `_apply_stylesheets` has **no `hover` gate on any of its work** — a preview and a snapback do
identical work — so a design of the form "preview styles only the visible elements, revert reverts
only those" cannot be built on the current code without first adding that gate, which
`5cfe3a3` §2 records being reverted once as a regression. See NOTES.md 2026-08-02. A
preview must never be replayed through the same apply path as a genuine selection — any code that
drains, resumes, or re-applies a stashed/pending theme-change call must preserve whether that call
was a hover preview or a real selection, and a hover preview being replayed must stay confined to the
preview-safe surfaces, never reach `_schedule_deferred_restyle` (library/stats/tags/book_detail,
Sleep/Speed's per-button colors) or any other panel-level `setStyleSheet()`.

### DO NOT let `_pending_fade_call`'s stash tuple drop any `_on_theme_changed` parameter it needs to replay correctly
`_on_theme_changed`'s `elif _fade_running and not _hover_may_interrupt:` branch (`theme_manager.py:995`)
stashes a call that arrives while a fade is already in flight into `self._pending_fade_call`,
to be replayed once the fade settles by one of three drain sites: `_on_fade_finished`,
`snap_theme_forward`, `complete_main_fade`. As of 2026-07-22 this is a 6-tuple —
`(theme_name, save, fade_ms, hover, user_initiated, bypass_panel_open_guard)`. It was previously a
5-tuple that silently dropped `bypass_panel_open_guard`: `_on_theme_unhovered()` always calls with
`bypass_panel_open_guard=True` so its snapback can apply even while a panel is open, but a stashed
snapback replayed with the default `False` at every drain site, landing the replay in the
`_any_animating or _panel_open` guard branch instead of applying — which then queued it into the
single-slot `_panel_guard_timer`, a timer that gets disconnected/re-armed by every subsequent
hover-driven call, so the snapback could hang indefinitely instead of firing once the fade ended.
Fixed by widening the stash to carry the flag through (`8243959`; full trace in NOTES.md, 2026-07-22).
**If `_on_theme_changed`'s signature ever gains a new parameter that affects how a replayed call
should behave, it must be added to this stash tuple too, at all three drain sites, or the same class
of bug reopens for that parameter.** `snap_theme_forward` previously hardcoded
`bypass_panel_open_guard=True` on replay rather than reading it from the stash — this happened to
mask the drop (its only real trigger, the settings-close snapback path, always passes `True` at the
source anyway) but was still the wrong shape; it now reads the real stashed value. Before widening
this tuple again, re-confirm the same exclusivity check performed for `bypass_panel_open_guard`: no
call site may pass `hover=True` together with whatever new flag is being added set to a value that
would let the hover-preview confinement discard rule (`pending[3]`, unaffected by this rule) be
bypassed on replay — see the "Hover-preview theme application must never reach
`_schedule_deferred_restyle`..." rule area (2026-07-21) for why that confinement exists.

#### The Themes tab's hover machinery vs. the blur grab's synthetic events — one shared fact, four consequences

**The shared fact:** with the transport-bar blur effect enabled,
`transport_bar_blur._grab_and_blur` hides and re-shows the active panel roughly every ~65-200ms
while a book plays, in order to grab a clean backdrop. Every one of those hide/show cycles fires
**synthetic** enter/leave events on `swatch_box` and every descendant widget in between — events Qt
delivers identically to real ones. So every piece of the Themes tab's hover machinery has to answer
one question correctly: *did the user actually leave, or did the blur grab just blink the widget?*
Getting that wrong in either direction is a shipped bug — three distinct times so far, plus a layout
consequence from the containment fix.

Current wiring: **`swatch_box.leaveEvent` is the SOLE trigger** for
`ThemeManager._on_themes_tab_left(tab_widget)` (`theme_manager.py`, near `_on_theme_unhovered`).
That method's first check is `tab_widget.isVisible()` — a leave arriving while the widget is hidden
is the blur grab's, not the user's.

Consequences of this shared fact, each independently load-bearing:

**1. Never add a second bare `_on_theme_unhovered()` lambda anywhere in the Themes tab hierarchy.**
A deliberately-still hover on a theme swatch could
silently never convert into an applied preview (confirmed live 2026-07-22: a genuine
`enterEvent PASSED` followed 7ms later by a leave recorded as synthetic, with no
`[hover debounce] firing preview` line ever appearing). Root cause: `themes_tab.leaveEvent` and, at
the time, `pool_container.leaveEvent` were bare `lambda _: mw.theme_manager._on_theme_unhovered()`
lambdas with no equivalent of `ThemeItem`'s own `_last_leave_was_synthetic` suppression (see the
2026-07-21 heartbeat fix above), so a grab-fired synthetic leave called
`_hover_debounce_timer.stop()` unconditionally. A grab tick landing inside the swatch's
`_HOVER_DEBOUNCE_MS` window (80ms then, 150ms now) — likely at that cadence — killed the debounce before it could fire.

Fixing only the OUTER container was insufficient, confirmed live rather than assumed from the shared
lambda shape: a caller-identifying trace showed 133 of 134 calls in one hover session came from
`pool_container.leaveEvent`, not `themes_tab.leaveEvent` — the inner widget receives the grab's
hide/show before the cursor's hit-test ever reaches the outer one. Both wirings were later removed
when `swatch_box` was introduced (consequence 3), but **the lesson stands regardless of which widget
currently owns it: do not add a new bare `lambda _: mw.theme_manager._on_theme_unhovered()` anywhere
in the Themes tab hierarchy** — any future container needing unhover-on-leave must route through
`_on_themes_tab_left`, or this bug reopens for that container. NOTES.md, 2026-07-22.

**2. DO NOT replace the visibility check with a cursor-position/delta test.**
The `isVisible()` premise was re-verified by counting (2026-07-28): over a full live session, 6 real
mouse-outs, ALL `visible=True`, all at the right-hand edge (x = 254, 254, 256, 254, 254, 238) exiting
toward the dismiss sliver — and 12 leaves classified genuine while hidden, all false positives.
A delta test was tried twice on 2026-07-28, both times reasoning from a single trace, and both
attempts shipped a regression:
1. Position vs. the last genuine ENTER, consuming the reference on a genuine leave — every later
   synthetic leave hit the `None` fallback and fired a snapback (~70 in 5s, cursor frozen at
   `pos=(222,271)`).
2. Position vs. the last LEAVE (rolling reference) — consecutive synthetic leaves are ~65ms apart,
   so a cursor merely MOVING ACROSS the swatch area travels 4-14px between them, past the jitter
   threshold. Every one read as genuine, and `_on_theme_unhovered`'s `_hover_debounce_timer.stop()`
   killed the debounce (80ms then) ~15x/sec — previews never fired while the cursor was in motion. That is
   consequence 1's bug, reopened by a different route.

Both share one root error: inferring "did the user leave?" from cursor deltas when the widget's own
visibility answers it directly. A position check remains ONLY as a secondary guard for a leave
delivered while VISIBLE with the cursor unmoved (a stylesheet-cascade artifact); it anchors to the
last genuine ENTER (`_last_swatch_pos`, written only by `_on_theme_hovered`), never to the last
leave, and is never consumed. `_MOUSE_JITTER_PX` (2) absorbs sub-pixel reporting noise there. Both
failed variants are pinned by tests that fail against them
(`tests/test_hover_interrupts_snapback.py`).

**The `[SWATCH-LEAVE-SUSPECT]` probe — contract CHANGED, read this before acting on a hit.** The
probe fires at WARNING when a leave is suppressed while hidden AND the cursor is outside
`swatch_box`'s bounds. It was added as a **falsification probe** for this branch's premise ("a real
mouse-out never arrives while hidden"), originally carrying a `grep -c "SWATCH-LEAVE-SUSPECT"` →
**must be 0** contract. **That premise was falsified live on 2026-08-03, and the probe was upgraded
from detect-only to detect-and-correct on 2026-08-05** (`17d46e2`,
`review/Design_260805_swatch_leave_suspect_correction.md`): the `if outside:` branch now calls
`_on_theme_unhovered()` immediately after the warning log. **A non-zero count is therefore the
expected, handled case — it is no longer a signal to revert anything.** Correcting unconditionally
here is safe because this condition is not an inference: unlike the sibling jitter guard (which
infers intent from a position *delta*, with the two documented false-positive regressions above),
it is a direct geometric fact — is the cursor outside the rect right now — independent of *why* the
widget is hidden. Before the correction landed, this gap produced real stuck windows of 62s, 80s,
106s, 125s and 277s within single sessions, with `_is_hover_active` stranded `True` and nothing to
clear it, starving `transport_bar_blur`'s `hover_active_gate` for the whole window. The probe's log
lines still carry the cursor pos and widget rect and remain the diagnostic for this branch — keep
them.

**3. The hover-active region is `swatch_box` only — not the whole Themes tab, not `pool_container`.**
As of 2026-07-22, hovering a theme swatch only keeps previewing while the cursor stays inside
`swatch_box` (`main_window_builders.py`, `build_themes_tab`) — a narrow container holding ONLY the
"Cover art based theme" entry and the theme swatch rows. The "Theme pool" header, the Add
all/Remove all/Change now row, and the Interval Selection row all sit outside it (still inside the
wider `pool_container`, which now exists ONLY as the Exclusive-mode show/hide unit — see
`update_cover_art_mode_visuals`, `theme_manager.py`). Moving onto any of those, or off the tab
entirely, reverts the preview to the active theme — previously the whole tab (then the whole
`pool_container`) counted as "still hovering," so moving onto the header/buttons/interval row while
a preview was showing silently left it stuck. Do not re-add `themes_tab.leaveEvent` or
`pool_container.leaveEvent` wiring; both were removed when `swatch_box` was introduced specifically
to avoid a duplicate/racing revert trigger.

**4. `_swatch_leave_backstop_timer` covers a THIRD failure mode — the visible-branch jitter guard's
own false-suppression case, not a reopening of either regression above.**
Confirmed live twice (2026-08-02, `review/Investigation_260802_swatch_leave_jitter_suppression.md`):
hovering a swatch near `swatch_box`'s own edge, then leaving toward the gutter, can report a
`leaveEvent` position within `_MOUSE_JITTER_PX` (2px) of the recorded enter position — **not**
because the cursor failed to move (the case that check exists for), but because a genuine boundary
crossing at a shallow angle or short distance is itself small relative to the tolerance. Both repros
showed `ThemeItem.leaveEvent` and `swatch_box.leaveEvent` firing in the same millisecond at the
identical position, ruling out a stale-cursor-sample theory. Structurally independent of blur and
panel-backdrop mode (reproduced identically in Frosty and Transparent) — the misfiring branch
(`visible=True` jitter check) never reads blur/backdrop state at all; only its sibling does.

This is in the **visible-widget** branch, where the compared delta is doing exactly what it was
designed to do — the tolerance is just too narrow for a real, short crossing. Narrowing/widening
`_MOUSE_JITTER_PX` or changing what it compares against was explicitly ruled out (same class of risk
as the two regressions above); the guard's condition, constant, and reference semantics
(enter-anchored, never consumed, never rolled forward) are all unchanged.

**The fix (2026-08-03, `1a82c11`) is a periodic backstop, not a guard redesign.**
`ThemeManager._swatch_leave_backstop_timer` (a repeating `QTimer`, `_SWATCH_LEAVE_BACKSTOP_MS = 500`)
is armed/disarmed **only** inside `_mark_theme_applied` — the sole writer of `_is_hover_active` — on
its `False`↔`True` transitions, so it only ticks while a preview is genuinely showing. Its tick
(`_check_swatch_still_hovered`) asks a structurally different question than the jitter guard: an
**absolute** cursor-vs-`swatch_box`-rect containment check, using the same
`mapFromGlobal`/`rect().contains()` pattern the `SWATCH-LEAVE-SUSPECT` branch uses. It never compares
two time-adjacent samples, so it cannot reproduce either regression: there is no reference to consume
(attempt 1's failure), and no pair of close-in-time leaves to compare (attempt 2's failure) — one
absolute check against one static rect, on a 500ms cadence far outside the ~65-200ms grab cadence
that made those attempts fail. On finding the cursor genuinely outside while a preview is active it
calls the existing `_on_theme_unhovered()` — this backstop widens WHEN that call can fire, never what
it does.

**Dismiss-time correctness needed no new code.** `_close_settings_flow` (`panels.py:1379-1383`)
already calls `_on_theme_unhovered()` unconditionally on every Settings dismiss, regardless of timer
or leave-event history — confirmed in both repro logs, where the dismiss click forced the theme back
even after the preview had been stuck 7s and ~34s. A fast edge-out-then-immediate-dismiss-click was
a stated concern before this fix and was already closed by that call, which is why the backstop only
covers the DWELL window (a stuck preview visible for a noticeable duration), not dismiss itself.

**Cost is logged permanently, unconditionally, from the first commit — not added later if found
expensive.** `[SWATCH-BACKSTOP-COST] tick=X.XXXms` fires on every tick regardless of outcome. This
was a deliberate requirement (not an afterthought): the timer can stay armed for several seconds
during genuinely common usage on this app (deliberate slow hovering to compare theme colors), and
"this is surely negligible" has been wrong before on this exact codebase — the `_apply_stylesheets`
cost investigation (2026-08-01/02, see the section above) started from exactly that kind of
unverified assumption. Do NOT downgrade this log to DEBUG or remove it as "clearly fine" without
first checking a real session's worth of `[SWATCH-BACKSTOP-COST]` lines.

Full design rationale, the side-by-side comparison against both 2026-07-28 failed redesigns, and the
cost analysis showing dismiss itself pays no new cost (an already-corrected `_is_hover_active` hits
`_on_theme_changed`'s existing cheap no-op guard) are in
`review/Design_260803_swatch_leave_jitter_backstop.md`.

### DO NOT add a key to "The Color Purple" without checking `_NO_BASE_INHERIT_KEYS` (themes.py)
Every theme is resolved by `_resolve_theme()` as `THEMES["The Color Purple"].copy()` overlaid with
the requested theme's own dict — "The Color Purple" is the base template every other theme
inherits from for any key it doesn't set itself. This is correct for plain literal-value keys
(a theme that doesn't set `bg_deep` should get Purple's), but WRONG for any key whose intended
"unset" behavior is a *derived* per-theme fallback rather than Purple's literal value — e.g.
the six streak grid keys `no_listening_cell`/`regular_streak_cell`/`longest_streak_cell`/
`longest_streak_outline`/`regular_streak_dot`/`longest_streak_dot` (meant to fall back to values
derived from that theme's own `accent`/`bg_main`, via `StreakGrid.apply_theme`) and `slider_progress`
(meant to fall back to `text_on_light_bg` → `text`). Without exclusion, Purple's literal value
would silently inherit into every theme that doesn't define its own, masking the derived fallback
entirely. `_NO_BASE_INHERIT_KEYS` (a tuple near `_resolve_theme`) lists every such key; `_resolve_theme`
pops them from the copied base before overlaying. **Any new optional/fallback-driven theme key
that "The Color Purple" itself ever defines a value for MUST be added to `_NO_BASE_INHERIT_KEYS` in
the same change** — added 2026-06-19 (Session 4): the five tassel/bookmark keys
(`bookmark_body`/`bookmark_icon`/`tassel_cord`/`tassel_head`/`tassel_fringe`) do NOT need to be in
the tuple today because "The Color Purple" doesn't set any of them yet — but if it ever does (e.g.
giving the reference theme an explicit tassel color), that addition must land together with adding
those keys to `_NO_BASE_INHERIT_KEYS`, or every other theme that relies on the
`tassel_cord`/`tassel_head` → `tassel_fringe` → `accent_light` fallback chain will silently start
showing Purple's literal tassel color instead.

### Settings' Themes tab and every other panel are mutually exclusive — hover-confinement verification must be synthetic, never assumed reachable live
Settings' Themes tab and every other panel (Library, Stats, Sleep, Speed, Tags) are mutually exclusive — only one panel can be visible at a time. The one exception is Book Detail, which can open over Stats or Library. Any theme-hover interaction with another panel simultaneously visible is therefore impossible by construction, not just rare — verification of hover-confinement fixes must be synthetic/instrumented, never assumed reachable by live manual interaction.

### Arrow navigation on the Themes tab: `WA_UnderMouse` and `text-decoration` do nothing, and a keyboard exit must not reuse the mouse leave handler

*Previously: 2026-09-06 Session 2 — Full keyboard navigation added to Settings' Themes tab
(branch `feature/traveling-focus-marker`, still NOT merged), closing out keyboard nav for the
whole Settings panel — Themes was the one tab deferred across every prior pass because its swatch
grid is bin-packed (a variable item count per row), not a fixed button row. `PanelManager.
themes_tab_rows()` is a Themes-specific row source (the generic `settings_tab_button_rows()` walk
can't see inside `pool_container`, which nests the bulk/interval rows); the swatch grid itself is
ONE opaque row (`swatch_box`, same shape as `folder_list_widget`) that owns its own internal
Left/Right/Up/Down (`MainWindow._handle_themes_swatch_arrows`) once focus reaches it. Left/Right
wrap in reading order across rows; Up/Down move by column, clamped — deliberately different
gestures. Arrival at a swatch previews it automatically through the existing 150ms hover-debounce
pipeline; Space toggles pool membership (left-click equivalent), Enter selects and activates
immediately (right-click equivalent) — these were briefly built identical and split apart after a
live design correction. **Two new "plausible QSS property, silently inert on this widget" gotchas
found by direct pixel comparison, joining the QComboBox/QListWidget ones already documented**:
`Qt.WA_UnderMouse` (even paired with `unpolish`/`polish`, even via a real dispatched
`QEnterEvent`) does NOT drive `:hover` QSS matching — confirmed by identical before/after
screenshots; fixed with a plain QSS property (`kbdnav_hover`) instead, the same mechanism
`selected`/`active_display` already use successfully in this file. `text-decoration: underline`
does NOT render on `QLabel` via QSS at all (same pixel-comparison method) — fixed with
`border-bottom` instead. A third bug needed log tracing rather than pixel comparison: the grid's
row model could silently diverge from the real on-screen layout, because `build_themes_tab` bin-
packs the swatch rows ONCE against `settings_panel`'s pre-layout width, while the keyboard-nav
code was recomputing that same limit from the panel's CURRENT (wider, post-layout) width on every
call — invalidating `get_packed_themes()`'s limit-keyed cache and returning a different packing
than what was actually painted; fixed by reading the cache directly. A fourth needed the same
category-error framing as the transport-bar-blur bug below it in this file: the keyboard exit path
was reusing `swatch_box`'s real MOUSE leaveEvent handler (`_on_themes_tab_left`), whose entire job
is telling a genuine mouse leave apart from a stationary-cursor/blur-grab artifact by comparing the
mouse's CURRENT position against where it last hovered — a keyboard exit never moves the mouse, so
a resting cursor near its last real hover position silently swallowed every arrow/Tab exit as
spurious jitter; fixed by calling the revert directly, bypassing mouse-specific disambiguation a
keyboard action doesn't need. Full narrative, including the exact live reports that caught each of
these, in SESSION.md 2026-09-06 Session 2; live checks in TESTING.md; the TODO.md item this closed
is removed — next up: Playback, Sleep and Sprint panels.
