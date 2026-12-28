---
paths:
  - "src/fabulor/app.py"
  - "src/fabulor/ui/panels.py"
  - "src/fabulor/ui/book_detail_panel.py"
  - "src/fabulor/ui/transport_bar_blur.py"
  - "src/fabulor/ui/visual_area_blur.py"
  - "src/fabulor/ui/sleep_timer.py"
  - "src/fabulor/ui/sprint_panel.py"
  - "src/fabulor/ui/theme_manager.py"
---

# Panels: opening, closing, blur and frost, sleep and sprint

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### DO NOT let a per-tick state machine emit an unconditional "nothing to show" value into a widget shared with another per-tick state machine
`SleepTimerPanel.update_timer_state`'s trailing `display_text_updated.emit(display_text)` was
unconditional — it ran on every single 200ms tick regardless of whether sleep was armed, sending
`""` whenever it wasn't. This was harmless for years because `sleep_timer_label` (`vol_stack` page
0) had exactly one writer. Adding `SprintPanel` as a second writer of the SAME label (2026-08-11,
by design — sleep and sprint are mutually exclusive, so sharing one indicator slot is correct)
turned the old "harmless redundant `""`" into a live bug: `_sync_playback_state` calls sleep's
`update_timer_state` BEFORE sprint's `update_sprint_state` on every tick, so sleep's redundant
empty-write ran first and clobbered whatever sprint had just written, on every tick sleep wasn't
armed — i.e. constantly, for anyone using sprint alone. This corrupted sprint's own
`_on_sprint_display_text_updated`'s `old_text`/`was_armed` tracking (spuriously reading `newly_armed
= True` far more often than intended), surfacing as two seemingly unrelated symptoms: the mute-icon
transient misfiring, and the cancel/complete message appearing to dismiss early. Two live-tried
fixes addressed the WRONG layer first (a `_cancel_message_active`/`disable_sprint()` reorder — a
real, separately-confirmed bug, but insufficient alone; and the same-call-stack `emit()`/`.show()`
reorder covered by the rule below). Neither was found wrong by re-guessing — both were confirmed
insufficient only by adding `logger.warning` tracing and reading the actual timestamps. Full trail:
NOTES.md, 2026-08-11. Fixed by gating sleep's
trailing emit on `self._sleep_mode is not None`: sleep still emits everything it legitimately needs
to (the running countdown, `[chapter]` text, and `disable_sleep_timer()`'s own explicit `""` on the
real disarm transition) — it just stops repeating a redundant `""` every tick when it was never
armed at all. `SprintPanel.update_sprint_state` was already correctly gated (`if not
self._sprint_active: return` at the top) — the interference was one-directional. **Any future
per-tick state machine that shares a display widget with another one must emit only when it
genuinely has something to say, never an unconditional default value on every poll** — even a value
that looks obviously harmless (an empty string) can silently break a second writer added later.

### DO NOT try to fix a visible flash by reordering an `emit()`/`.show()` pair within the same call stack
`SleepTimerPanel`/`SprintPanel`'s "Disable/Cancel" button flashed visibly for one frame right before
its own panel closed on arm (`timer_started`/`sprint_started` is connected to
`PanelManager._close_sleep_flow`/`_close_sprint_flow`, which starts the close-slide synchronously in
the same call). Reordering `.show()` to run after the `emit()` was tried first, on the theory that
the close-slide would start before the button painted visible — **this has no mechanism to work**:
Qt does not paint between two synchronous Python statements in the same call stack, so both the
button's visibility change and the animation start land in the same paint cycle regardless of
statement order. Confirmed live that the reorder did not fix the symptom. The correct shape, already
shipped elsewhere here: defer the reconciliation to the NEXT panel-open rather than applying it live
during an interaction that would visibly disturb an open/closing panel (`_sync_persist_filter_on_open`,
`app.py`, called from `PanelManager._start_settings_entry`, does this for Settings' "Persist search
filter" master switch). Applied the same shape: `.show()` was removed from the arm path entirely; a
new `sync_disable_button_visibility()` on each panel is called from
`PanelManager._start_sleep_entry`/`_start_sprint_entry` instead, i.e. exactly when the panel is about
to become visible again, never during the arm-then-auto-close sequence.
`disable_sleep_timer()`/`disable_sprint()`'s own `.hide()` calls (the disarm-while-open path, which
never triggers an auto-close) were left untouched. If a
future visible-flash bug looks like an ordering problem, check whether the two statements are
genuinely separated by a return to the Qt event loop (a different call stack) before assuming a
same-call-stack reorder can fix it — most of the time it cannot.

### DO NOT add separate save/lock widgets to BookDetailPanel
The metadata action button state is driven exclusively by `_MetaActionState` enum. Do not add `_save_label` or `_lock_btn` widgets — use `_set_meta_state()` to manage appearance.

### DO NOT resume a panel-animation wait via a `finished` signal — and DO NOT drop `blur_animation` from `_any_panel_animating()`
Two halves of one fact: `_on_theme_changed`'s animation guard must wait for the blur, and it must
not wait for it by subscribing to a signal.

**Why the blur must stay in the predicate** (`panels.py`, `_any_panel_animating` — note the sibling
`is_any_panel_animating` deliberately EXCLUDES it, for the preloader): a ~300ms synchronous
`_apply_stylesheets` landing mid-blur-tween freezes it for **310.9ms** (measured offscreen on the
animation clock; 17.1ms worst gap without). "A blur tween isn't geometry so it can't hitch" is the
obvious instinct and it is wrong.

**Why the resume must not use `finished`:** `QPropertyAnimation.stop()` emits `stateChanged` but
**NOT** `finished` (verified empirically 2026-07-28), and `blur_animation.stop()` runs
unconditionally on every panel open (`_start_visual_area_blur`) and on blur-toggle-off. A
`finished`-based resume is therefore silently dropped — the same failure already diagnosed three
times against `_fade_anim` (see the three `stop()` comments in `theme_manager.py`).
`stateChanged` fails differently: it fires on that same `stop()`, mid-panel-open, *before* the
replacement blur starts — precisely the window the guard exists to protect.

`PanelManager.call_when_panels_settled` is the correct shape: **event-driven in effect** (resumes
within one 16ms tick of the true settle), **predicate-driven in mechanism** (re-checks
`_any_panel_animating()`, so `stop()` cannot drop it). It has NO per-call signal connection — one
permanent `timeout.connect` at construction, a coalescing flag, a waiter list — so double-fire is
structurally impossible and a stale connection is unrepresentable.

`_arm_settled_watch` must **never restart a running timer**. That early-return is what makes the
deadline absolute; `_panel_guard_timer` (which this replaced for the animating case) did
`stop()`+`start()` on every re-arm, so its deadline was retriggerable by mouse motion and a queued
call could starve indefinitely — the 2026-07-22 "snapback hangs" incident, whose fix addressed the
entry into the branch but left that property intact.

The `_panel_open` half still uses `_panel_guard_timer`, correctly: it ends when the USER closes a
panel, not on a clock, so there is no signal to subscribe to and 700ms is a re-check cadence rather
than an overshoot.

### A blur overlay can only cover what shares its parent — `raise_()` does NOT cross parents, and a panel's own QSS wash always paints under its children
Two Qt facts, one shared consequence: an overlay meant to sit *behind translucent content* must be a
child of the widget it is frosting, and the wash must be composited into its pixmap. Both halves were
learned by shipping the wrong thing first (2026-08-01, Book Detail frost).

**`raise_()` only reorders a widget among its OWN siblings.** `TransportBarBlurOverlay._overlay` is a
child of `content_container`; every full panel is a child of `main_window`, raised above it. So the
shared overlay can climb to the top of `content_container`'s children and *still* sit under any
panel — `raise_()` cannot lift it across that boundary. The first Book Detail attempt shipped
completely invisible this way: the log showed 37 correct calls, the right rect, a non-null pixmap and
a completed grab, and nothing on screen. It works for Settings/Speed/Sleep/Stats/Tags **only because
they are 90% width** — the uncovered remainder is the part you actually see. A full-width panel
exposes it totally. `frost_panel_backdrop` therefore parents the frost to the PANEL
(`panel._backdrop_frost`), which makes stacking correct by construction. Do NOT "fix" a future case
by reparenting the shared overlay to `main_window` — that is the documented 2026-07-19 pink-wash
trap, and it would perturb five panels that work today.

**A panel with `WA_StyledBackground` paints its wash BEFORE any child**, so no child can sit beneath
it. `frost.lower()` reaches only the bottom of the *child* stack — still above the wash. The second
attempt did exactly that and covered the `rgba(bg_main, panel_opacity_hover)` wash with an opaque
snapshot, which read as "the panel's background was removed" and made the foreground **harder** to
read — the precise opposite of a frost's purpose. The fix is to paint the wash INTO the frost pixmap
(`QPainter.fillRect` with the live theme's `bg_main` at `panel_opacity_hover`), so the frost is the
finished backdrop and its position in the child stack stops mattering.

**Diagnostic that settled both**, worth reaching for before theorising: dump the raw grab, the
blurred result, and a post-paint window grab, and log `same_parent` / the overlay's sibling index. A
correct pixmap that never appears is a compositing problem, not a grab problem — that one check
eliminated every grab-timing theory at once.

### DO NOT hide Book Detail to grab its backdrop — a grab that hides a panel runs that panel's real `hideEvent`
`TransportBarBlurOverlay._grab_and_blur` historically excluded the panel from the grab with
`panel.hide()`/`panel.show()`. For Book Detail that is not a neutral act: `BookDetailPanel.hideEvent`
is the panel's CLOSE teardown — `_exit_edit_mode(save=False)` (restores pre-edit text, reclaims focus
onto the panel), `_cancel_remove`, `_cancel_finished_confirm`, history/tag-chip clears, event-filter
removal — and the tag field's completer popup closes too. Book Detail's frost refresh grabs every
10s while open, so all of it fired every 10s. Live-reported 2026-10-20: inline metadata edits
reverting "after a few seconds," tag suggestions closing by themselves, the exclusion confirm
dismissing itself — Frosty and Opaque only, because Transparent is the one mode that never grabs.
The existing focus save/restore in the hide branch could not help: focus is restored fine in
isolation; it is the hideEvent's own teardown that moves it.

Fixed by `exclude_by_move=True` (passed only by `frost_panel_backdrop`): the panel is parked just
past the grabbed rect for the grab instant and moved back (also in the `finally`), so no
hide/show event, focus transfer or popup teardown occurs. The transport-bar path for the other
five panels deliberately stays on hide/show — not re-tuned here. Also, Book Detail's grab gates
(`_apply_transport_bar_blur_full`, `_arm_book_detail_frost_refresh`) are now **Frosty only**:
Opaque was added 2026-09-24 as an A/B arm, the A/B found no performance benefit (TODO.md, "source,
not mode"), and the frost is invisible under an opaque panel.

**Pinned by `tests/test_grab_exclude_by_move.py`**, which drives the real `_grab_and_blur` against
a real `BookDetailPanel` (temp DB, mock config) mid-edit and with the remove confirm armed — each
with a hide-path control that must reproduce the bug, so the assertions are proven able to fail.
The popup case can't run on this desktop (offscreen shows no popups; Wayland/Xwayland grant no
focus to a test window) and skips — live check in TESTING.md. **Generalization:** before any
grab/snapshot mechanism hides a widget the user may be interacting with, read that widget's
`hideEvent` — "hide" in this codebase usually means "close."

### DO NOT use `active_cover_changed` on `BookDetailPanel` as a single-arg signal
It emits `(book_path, cover_path)` — both args required at all call sites. `CoverPanel.active_cover_changed` remains `Signal(str)`; the intermediate slot `_on_cover_panel_changed` in `BookDetailPanel` injects `self._book_path` and re-emits. Do not connect `CoverPanel.active_cover_changed` directly to `BookDetailPanel.active_cover_changed`.

### DO NOT add an overlay-open path that skips `is_overlay_open_or_committed()`
Only ONE overlay (the six sidebar panels — library/settings/speed/sleep/stats/tags — the chapter-list dropdown, or a mid-flight sidebar handoff) may open at a time. `PanelManager.is_overlay_open_or_committed()` (`panels.py`) is the single gate: `is_any_full_panel_visible() OR is_any_panel_animating() OR _pending_panel_open is not None`. Every overlay-OPEN entry point consults it FIRST and early-returns (drops the request) if True — the six `_open_*_flow` methods, `_show_chapter_dropdown` (AFTER its own already-visible→`fade_out` toggle), and `_open_library_shortcut`. The speed/sleep buttons delegate to `_open_speed_flow`/`_open_sleep_flow` (which gate) instead of the old unconditional `_hide_popups()`-then-open. **Policy is DROP the second request (ignore), NOT switch or queue** — two opens inside the animation window aren't legitimate intent. Do NOT "fix" a collision by making an opener call `hide_all_panels()` then open: that starts a close-slide that fights the other panel's open-slide (the exact overlap bug this replaced — see `review/Review_260706_2.md`). Load-bearing exclusions that must stay: a **bare expanded sidebar** is NOT blocked (the gate excludes it so the sidebar-queued open path works); the sidebar handoff dispatches via `_start_*_entry` (not `_open_*_flow`) so it's never blocked by its own committed state; `open_book_detail` is intentionally UNGATED (reachable only from within an already-open library/stats/tags panel — never races a fresh open). `_close_*_flow` and the own-panel-visible→close toggles are never gated. The FUTURE "press L in Stats → dismiss Stats, open Library" switch behavior is deliberately NOT built (shortcuts are main-window-exclusive today). `tests/test_panel_exclusion.py` pins the gate's truth table.

### DO NOT let `open_book_detail` retarget or re-animate an already-visible Book Detail Panel
`open_book_detail` (`panels.py`) now no-ops entirely — does not call `load_book`, does not restart the slide-in animation — whenever `book_detail_panel.isVisible()` is already `True`, regardless of which book is showing. `_start_book_detail_entry` is unconditional (always moves the panel off-screen right then slides it back to `x=0`), so calling `open_book_detail` while already open visibly yanks the panel out and back — this is what Library's new Alt+Enter shortcut surfaced (repeatedly pressing it on the already-open book re-triggered the slide every time). Worse without the guard: arrow-navigating to a DIFFERENT book while detail is already open (e.g. after a right-click) and then pressing Alt+Enter would hijack the visible panel onto the new book instead of being blocked — same call path, no protection. The fix is scoped to book-detail-vs-book-detail only; it does **not** touch or weaken `PanelManager.is_overlay_open_or_committed()` (the cross-panel — library/settings/speed/sleep/stats/tags — one-overlay-at-a-time gate), which deliberately still excludes `open_book_detail` for the unrelated reason documented above (it's reachable only from within an already-open library/stats/tags panel, so it never races a *different* panel's opening animation). The user must close the panel via an existing close path (`_close_book_detail_flow` / the panel's own close button) before opening another book's detail.

### The blur grab's hide/show must save and restore focus

**Third bug, found live during the SAME re-test session, not part of any original report: the
marker bled onto Book Detail when opened over Stats with blur on.** Traced to
`TransportBarBlurOverlay.frost_panel_backdrop`'s one-shot backdrop grab (fires once, when Book
Detail's slide-in finishes) passing Book Detail itself as the `panel` to hide for
`_grab_and_blur`'s grab (a deliberate self-exclusion, so the panel BEHIND it shows through the
frost) — Book Detail had just been given real Qt focus by `_claim_panel_focus` moments earlier at
open-start, and `_grab_and_blur`'s bare `panel.hide()`/`panel.show()` had no focus handling around
either call. Per this file's own already-documented Qt gotcha (hide() on a still-focused widget
silently re-grants focus to whatever else is around — see the "Keyboard focus ownership" section's
consequence 3), this hide handed focus back to whatever was focused in Stats BEFORE Book Detail
opened, firing a genuine FocusIn there that re-triggered the marker via the normal
`TabFocusReason`/`_update_focus_marker` path — and `panel.show()` never reclaimed focus
afterward, so it could stay stranded on the underlay rather than only flickering. Fixed by
saving/restoring focus around the hide, joining the two OTHER known side effects
`_grab_and_blur` already compensates for at the exact same hide/show pair: cursor shape
(2026-07-21 fix) and mouse hit-testing (2026-08-01 fix). **Any future addition to
`_grab_and_blur`'s hide/show block should check whether the hidden panel could plausibly hold real
Qt focus at that moment — this is now the third independently-discovered side effect of the same
two lines, not a one-off.** Confirmed working live: "I confirm it fixed. It doesn't reappear."
Also confirmed in the same pass that Session 3's `[STATS-FOCUS-TRACE]` diagnostic probe (armed for
a separate, unrelated intermittent stuck-focus bug) stopped reproducing once the
`_on_tab_changed`-tab-bar-reclaim fix from earlier this session landed — the probe was removed as
no-longer-needed. Live-check list: TESTING.md's new "Stats Day/Week/Month row-list keyboard nav"
section. Full trace, including the exact wording of both failed attempts and Pryme's own
mid-session correction about not extending working logic between panels: SESSION.md 2026-09-08
Session 4.

### DO NOT make any panel-dismiss path depend on a *stashed* snapback to restore the active theme
`_close_settings_flow` (`panels.py`) must call `_on_theme_unhovered()` — which issues a **fresh**
snapback — *before* `snap_theme_forward()`; `hide_all_panels` and `handle_drag_area_right_click`
follow the same ordering. That ordering is what guarantees the active theme is applied when a panel
is dismissed while an unselected preview is showing.

It is load-bearing because `_on_theme_changed`'s interrupt site clears `_pending_fade_call`
whenever a newer call claims the fade slot (added 2026-07-28 — `_fade_anim.stop()` emits no
`finished`, so a stash left against a stopped fade is never drained by the site meant to drain it
and instead fires against the *next* fade: the 775ms flash-then-revert). The clear is correct, and
the dismiss ordering is what makes it safe. **A dismiss path that instead relied on a stashed
snapback would silently strand the UI on an unselected preview** — no exception, no failing test,
just the wrong colors persisting after the panel closes.

This is a silent structural precondition that no assertion enforces: `tests/test_fade_drain.py`
pins today's drain behaviour but cannot stop a future refactor from routing a dismiss path through
the stash. Same shape as the "content change that produces no Paint event strands the blur cache"
class — if you change any dismiss path, re-verify it issues its own snapback rather than inheriting
one.
