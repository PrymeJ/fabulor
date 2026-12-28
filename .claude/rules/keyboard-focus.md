---
paths:
  - "src/fabulor/app.py"
  - "src/fabulor/shortcuts.py"
  - "src/fabulor/ui/panels.py"
  - "src/fabulor/ui/book_detail_panel.py"
  - "src/fabulor/ui/tag_manager.py"
  - "src/fabulor/ui/stats_panel.py"
  - "src/fabulor/ui/sleep_timer.py"
  - "src/fabulor/ui/sprint_panel.py"
  - "src/fabulor/ui/chapter_list.py"
  - "src/fabulor/ui/excluded_books.py"
---

# Keyboard focus, confirmations and key dispatch

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

#### Keyboard focus ownership (added 2026-07-11) — one shared fact, five consequences

Load-bearing architecture, not a one-off fix. The invariant: **exactly one widget owns real Qt
keyboard focus at a time, and `MainWindow.keyPressEvent` only hands a key to the shortcut
dispatcher (`MainWindow._focus_allows_global_shortcuts()`) when `QApplication.focusWidget()` is
`None` or `MainWindow` itself** — never when a panel/overlay is open and one of its own widgets
holds real focus. A panel-local focused widget gets first AND FINAL say over a key, even if it
declines it (leaves it unaccepted and lets Qt propagate the event upward) — the key must NOT fall
through to global shortcuts just because the local widget didn't want it.

Two enforcement points, both required (fixing only one leaves the other's failure mode open):
- **Ownership** (`PanelManager._claim_panel_focus`, called from every panel's `_start_*_entry`
  after `.raise_()`): every panel/overlay must claim focus for one of its own widgets on open.
  `raise_()`/`.show()` only change Z-order/paint stacking — they have ZERO effect on keyboard
  focus. Without this, a panel opened over an already-focused panel (e.g. Book Detail opened from
  Library) leaves the PREVIOUS panel's widget (e.g. Library's `_list_view`) holding real focus, so
  arrow keys/Space silently navigate and activate the panel underneath the visible one — this is
  reachable in practice because `open_book_detail` is the one intentionally-ungated overlay path
  (see the `open_book_detail` rule above). Settings/Speed/Sleep reuse `panel_tab_widgets(panel_key)`
  (the same "first focusable widget" list Tab-cycling already uses) as the claim target;
  Stats/Tags/BookDetail (not in that list) claim the panel root itself. Library and ChapterList
  self-manage this already (their own `showEvent`/`show_above`) and are NOT routed through the
  shared helper — leave them as-is.
- **Dispatch** (`MainWindow._focus_allows_global_shortcuts`): without this, a key a focused input
  widget doesn't itself consume (e.g. `Up`/`Down` inside a `QLineEdit`, which only handles
  cursor-relevant keys) propagates up to `MainWindow.keyPressEvent`, which — with no
  focus-awareness — hands it to the dispatcher regardless of what has focus (this is how
  `Up`/`Down` while editing a field used to fire `VOLUME_UP/DOWN` → `_on_volume_changed` →
  `hide_all_panels()`, dismissing the whole panel). The fix does NOT special-case volume or any
  individual handler — that would only close the hole for that one key and leave every other bound
  key free to leak the same way. It must live at the dispatch decision point, once, for every key.

Consequences of this shared fact, each independently load-bearing:

**1. DO NOT let a new panel/overlay skip `_claim_panel_focus`/`_release_panel_focus`** (or
self-manage focus like Library/ChapterList) in its open/close flow — nothing else in the codebase
enforces this per-panel; skipping it silently reintroduces the bleed-through bug.

**1a. The settings Tab cycle is HAND-ROLLED, so it inherits none of Qt's own skip rules.**
`panel_tab_widgets` and `settings_tab_button_rows` (arrow navigation) each filter membership
themselves — `isVisibleTo`, `focusPolicy`, `isEnabled`. **A filter added to one must be mirrored
in the other**, or Tab and the arrows disagree about what is reachable (2026-09-05: Tab landed on
a disabled button the arrows correctly skipped).

**2. The NoFocus sweep must stay complete — this entire mechanism depends on it.**
`_focus_allows_global_shortcuts()`'s "not None, not MainWindow ⇒ panel-local" equivalence is only
true because every always-on chrome widget outside a panel is `Qt.NoFocus`. **Any new always-on
widget added outside a panel (a new transport button, a new status indicator, anything parented
directly to `MainWindow`'s always-visible chrome) MUST be `setFocusPolicy(Qt.NoFocus)`, full
stop** — otherwise it becomes a focus candidate indistinguishable from a real panel-local widget,
and the whole dispatch guard silently breaks. The current sweep covers: the five transport buttons,
the two title-bar buttons, `speed_button`, `sleep_timer_label`, the six sidebar trigger buttons +
`sleep_cancel_btn`, `undo_overlay`, `eof_revert_btn`/`eof_close_btn`/`cancel_scan_btn`,
`scan_now_btn`, `go_to_library_btn`. A single missed chrome widget with a default (`StrongFocus`)
policy reintroduces the exact bug this sweep fixed: focus can land on it (Qt auto-focuses the first
focusable widget at startup, and Tab/arrow navigation can land on any focusable widget), `Space`
fires its `clicked` instead of play/pause, and the dispatcher is starved for as long as it holds
focus. `ClickSlider` (progress/chapter/volume sliders) is a `QWidget` subclass and `NoFocus` by
default with no `keyPressEvent` override — it needs no explicit call, but do not change its base
class or add key handling to it without re-adding one.

**Two Qt defaults that violate this silently, both found the hard way:**
`QScrollArea`'s default `focusPolicy()` is **`StrongFocus`, not `NoFocus`** — only its `viewport()`
defaults to `NoFocus`. `QToolButton` defaults to `TabFocus`. `_history_scroll` (Book Detail's
History tab) was missing an explicit policy, so a click on a `NoFocus`-correct child (`_trash_btn`)
fell through the ancestor chain and silently stole real Qt focus from `BookDetailPanel`, breaking
all of History's keyboard handling until the panel was reopened (2026-08-12, `3f04e03`). Any
`QScrollArea` or `QToolButton` added to a panel that owns its own `keyPressEvent` needs an explicit
`setFocusPolicy(Qt.FocusPolicy.NoFocus)`.

**3. Qt gotcha — clear focus AFTER `.hide()`, never before.** `hide()` on a widget that
still holds real Qt focus makes Qt fall back and silently RE-GRANT focus to that same now-hidden
widget if it's the only (or best) `StrongFocus` candidate around — so a `clearFocus()` call placed
before `hide()` gets invisibly undone by `hide()` itself. `_release_panel_focus` is deliberately
called AFTER `panel.hide()` in every close handler for this reason. Also: `clearFocus()` only acts
on `self` — call it on the actual focused descendant (`QApplication.focusWidget()`, checked via
`panel.isAncestorOf(...)`), never on the panel container, which typically never holds focus
directly itself.

**4. ANY mouse-clickable `QPushButton`/`QToolButton`/`QLineEdit` inside a panel is a
focus-strand risk, not just the panel's own open/close transition.** A user's click grants that
widget real Qt focus; if a later code path then hides, disables (`setEnabled(False)`), or deletes
(`deleteLater()`) that same widget — a confirm banner appearing over it, a list/grid rebuild after
add/remove, a bulk-action button disabling itself on click — Qt does NOT reliably hand focus back
to the panel. **Any panel with a clickable button/field that can be hidden, disabled, or deleted by
its own click handler should have — or be covered by — a general safety net, not rely on
remembering to add a reclaim at every site.** `BookDetailPanel._ensure_panel_owns_focus()` is the
reference implementation: called at the top of `eventFilter` on every `KeyPress`, it reclaims focus
for the panel whenever `QApplication.focusWidget()` is `None` or not a descendant of the panel, so
any future site with this shape self-heals on the very next keypress instead of reintroducing the
bug.

**5. A widget the panel itself opened still reads as FOREIGN to the panel's own containment
checks — this bites two different mechanisms.** Both are cases of "the panel spawned it, so surely
it's ours" being false:

- **Modal dialogs vs. a `QApplication`-wide `eventFilter`.** That filter (the mechanism every
  panel's Tab/Escape handling and consequence 4's safety net are built on) intercepts EVERY key
  event app-wide, including ones meant for an unrelated modal dialog (e.g.
  `QFileDialog.getOpenFileName`) that a panel opened — unless guarded, it steals Escape/keys from
  the dialog before the dialog's own handling ever runs. **Any `QApplication`-wide `eventFilter`
  that owns Escape/Tab/focus-reclaim logic MUST check `QApplication.activeModalWidget() is not
  None` first and decline to handle the event (`return False`) whenever true** — not scoped to
  dialogs the panel itself opened; any modal dialog anywhere in the app must win.
  `BookDetailPanel.eventFilter` does this at its very top, before any other branch.
- **Popups vs. a click-outside handler's `safe` allowlist.** A `Qt.WindowType.Popup` (e.g.
  `ContextIconMenu`) is a separate top-level window. Showing it moves focus off the field, and it
  reads as "outside" by every containment test a click-outside handler cheaply runs — including
  `isAncestorOf`. `BookDetailPanel` and `TagManagerWidget` both revert the in-progress edit when
  focus lands outside a hardcoded `safe` tuple, and the context menu was in neither:
  right-clicking a selection to cut it silently **reverted the edit first**, so the Cut ran against
  a field whose text had already been restored. The selection stays visually highlighted through
  the revert, so the field looks untouched — the reported symptom was just "cut does nothing," and
  Ctrl+X was unaffected, which is what made it look field-specific rather than menu-specific (FIXED
  2026-07-30, `40715cf`; both panels needed it). **Any click-outside/focus-loss handler with a
  `safe` allowlist must list every popup that panel can spawn.**

See SESSION.md, 2026-07-11 Session 3 and Session 4, for the full trace-by-trace investigation that
produced this invariant (three live-reported focus bugs in Session 3; three more focus-strand sites
plus the modal-dialog bug in Session 4).

---

The rules below stood only in the update entries at the end of CLAUDE.md.

### A focus change inside a `returnPressed` slot delivers the same Return a second time; a `clearFocus()` inside an open panel needs a matching `setFocus()`

**New, generalizable Qt fact worth keeping separate from the session narrative:** a `QLineEdit`
slot connected to `returnPressed` that changes focus SYNCHRONOUSLY (e.g. `clearFocus()`) causes Qt
to redeliver the SAME physical Return keypress to an app-wide event filter a SECOND time, once
focus has already moved — confirmed with a live offscreen harness before any fix was written on top
of the claim, precisely because it was the load-bearing fact behind a destructive bug (Enter
removing a book from a tag with no undo). Neither event identity (`id(event)`/`is`) nor
`event.spontaneous()` reliably distinguishes this phantom redelivery from a genuinely separate,
second real keypress — both were tested empirically and both failed as a detection signal. The only
robust fix found was requiring the ACTUAL widget the key is meant to act on to genuinely hold real
Qt `hasFocus()` at the moment of acting, not merely inferring intent from some other piece of state
(a non-`None` cached position, in this case) that a phantom redelivery could still satisfy. Where
that alone isn't enough — because the redelivery arrives AFTER a deliberate focus hand-off to the
very widget that's supposed to act next — the more robust fix is removing the destructive action's
ability to fire from an unselected/neutral state at all, rather than adding a guard against one more
way to reach it: TagManagerWidget's thumbnail grid now only lets Left/Right/Up/Down seed a keyboard
cursor from `None`, never Enter/Space, closing the whole class of "a bare Enter with nothing visibly
selected does something destructive" by construction. A companion, narrower Qt fact from the same
investigation: `MainWindow._focus_allows_global_shortcuts()`'s `focus is None` case (correct for "no
panel is open at all") is NOT safe once a panel IS open but a widget inside it has merely dropped
focus without another panel-local widget claiming it — a bare `clearFocus()` with no follow-up
`setFocus()` onto a sibling can silently leave a panel one arrow-key press away from calling
`hide_all_panels()` via the volume shortcut, the exact old bug the "Keyboard focus ownership"
section already documents, reachable here through a brand-new path. Any future `clearFocus()` call
inside an open panel should have a matching `setFocus()` onto some other panel-local widget in the
same breath, not left to drop to `None`.

### Confirmation dialogs: any other key cancels and is swallowed, and Escape and Tab need their own handling in `eventFilter`

*Previously: 2026-09-09 Session 1 — App-wide confirmation-dialog keyboard consistency: audited
all nine "arm a destructive confirmation, auto-revert after 7s" sites (Book Detail's four, Tag
Manager's delete-a-tag, Stats' reset-all-stats, Sprint's reset-all-sprint-data + a generic
conflict-confirm overlay, Sleep's own conflict-confirm overlay), then unified them on two rules:
Escape (or ANY key other than Space/Enter/Return) cancels just the confirmation and swallows that
press — never falling through to close the whole panel or perform the key's normal action — and,
at three of them, Delete now arms the confirmation from anywhere on the relevant surface.
Committed `dd3b0e6`, `fc29062`, `9eeddbc`, `ca9036f`.

**New load-bearing fact, discovered twice independently in the same pass, worth stating once
here rather than leaving it implicit in two separate commit messages:** a `keyPressEvent`
override on a panel WIDGET is not reliably reachable for every key that widget's own confirm
logic needs to intercept — TWO different keys failed this way, for two different underlying
reasons, at three different confirmations, before the actual fix landed.

- **Escape, at Sprint's and Sleep's conflict-confirm overlays.** Neither panel's widget ever
  holds real Qt focus (`PanelManager._claim_panel_focus` targets a child button instead —
  see the "Keyboard focus ownership" section above), so a `keyPressEvent` override on the
  PANEL itself was silently dead code regardless of what it contained. Confirmed via a direct
  synthetic test (not assumed) that `QObject::installEventFilter`'s documented reverse-install
  order is real: the MOST RECENTLY installed filter runs first, so `MainWindow`'s own
  `__init__`-time `QApplication`-wide filter — installed before any panel exists — runs BEFORE
  a panel's `keyPressEvent` would ever get the chance, for any key that filter chain claims
  first. The fix is the same shape Stats' `StatsPanel.eventFilter` already used correctly:
  install the panel's OWN `QApplication`-wide filter in `showEvent` (i.e. AFTER `MainWindow`'s),
  so it intercepts first. Any future confirm/dismiss logic on Sprint, Sleep, or a similar panel
  that doesn't itself hold real focus must go in `eventFilter`, not `keyPressEvent`.
- **Tab, at three Book Detail confirmations and separately at Tags' delete-tag confirm.**
  Different root cause, same shape of bug: Tab is deliberately dispatched entirely inside
  `BookDetailPanel.eventFilter` (sealed there specifically to stop it leaking to the library
  underneath — see that branch's own long-standing comment), which runs before
  `BookDetailPanel.keyPressEvent` is ever reached — so a swallow-and-dismiss check added to
  `keyPressEvent`/`_history_key_event` could never see a Tab press at all. Found live, THREE
  separate times, all traced to the one root cause and fixed in ONE place: the top of
  `eventFilter`'s own Tab branch, ahead of every tab-specific thing that branch already does
  (entering metadata edit mode, the Tags-tab field-focus toggle) — covering all four Book
  Detail confirms (two top-level: remove/mark-finished; two History-tab-local: bulk delete,
  per-row delete) in that one place, since the branch runs regardless of which tab is active.
  The IDENTICAL root cause was independently found and fixed the same session for Tags' own
  delete-tag confirm (`tag_manager.py`'s `_handle_tag_detail_keys`), where Tab was checked
  unconditionally ahead of the `_confirming_delete` swallow block, for the same underlying
  reason: Tab and "every other key" were never actually the same dispatch path to begin with.

**The transferable lesson, stated once for future reuse:** a swallow/dismiss check placed inside
one method only protects the keys that are ACTUALLY DISPATCHED THROUGH that method. Before
declaring a "catch every key except X/Y/Z" rule complete at any site, check whether every key in
that catch-all genuinely reaches the code doing the catching — Tab, Escape, and any
app-installed-`eventFilter`-intercepted key are the recurring exceptions in this codebase, not a
one-off, having now caused this same class of gap at four confirmations across two files.

**Design note on the swallow-vs-navigate question itself:** the confirm-dismiss rule chose
"swallow the triggering key entirely" (pure dismiss, no side navigation on that same press) over
"dismiss AND also perform the key's normal action" — the ONE pre-existing site that already had
any such behavior (Tags' delete-tag confirm) already swallowed, and it was kept as the reference
design rather than switched to match click-outside's own "dismiss AND land on the click target"
behavior. The two aren't actually parallel: a click's meaning is inherently spatial (it always
lands somewhere concrete), while a key's meaning is entirely contextual — letting Down both
cancel a confirm and silently move a row selection underneath it was judged a busier, less
predictable side effect than a click landing somewhere visible. Live-check list: TESTING.md's
new "Confirmation-dialog keyboard consistency" section. Full narrative, including the two failed
first attempts (an unreachable `keyPressEvent` override; a widened-but-still-incomplete Delete
scope corrected twice from live feedback) and the exact live reports that caught each gap:
SESSION.md, 2026-09-09 Session 1.

### Book Detail's keys only arrive while the panel itself holds focus: tag chips and "Tag management" use a virtual cursor

*Previously: 2026-09-19 Session 2 — Book Detail's Tags tab tag chip grid gained full keyboard
navigation (design settled in TODO.md the same day, implemented directly against it): Down
enters the grid at the first chip; Left/Right wrap reading-order across rows, Up/Down move
column-aware (clamped to shorter rows), both derived from real `FlowLayout` geometry rather than
a bin-packing cache; the tag-add text field stays Tab-only, never arrow-reachable; Right/Down off
the last chip reaches "Tag management" (Up/Left returns); Del removes the selected tag via the
same call the mouse's × uses; Space/Enter filters via the same signal and inert-tag check a mouse
click uses; digits 1-5 jump to a chip. A real mechanism problem was caught before shipping:
`BookDetailPanel.keyPressEvent` only fires while the PANEL ITSELF holds real Qt focus (this class
never uses Qt's native per-widget focus/Tab order), so granting "Tag management" real focus (the
original plan) would have silently killed all further keyboard dispatch — fixed with a plain
virtual-cursor flag instead, same shape as the chip-selection index. Neither the chip grid nor
"Tag management" can use the traveling marker (neither holds real focus, so the marker has
nothing to trace) — found live right after first shipping, fixed with a dedicated QSS
keyboard-selected fill, the same structural answer the Themes swatch grid already uses for the
identical gap. New `tests/test_book_detail_tag_chips_keys.py` (22 tests) against real multi-row
`FlowLayout` geometry — a first draft's zero-size test chips would have silently made every
multi-row test meaningless, caught before commit by inspecting real chip geometry rather than
trusting green tests alone. Live-verified by Pryme. Commit `1a268a7`.
