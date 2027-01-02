---
paths:
  - "src/fabulor/app.py"
  - "src/fabulor/ui/*.py"
---

# Qt widget traps that apply to any UI file

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### A widget's clickable/hoverable zone must match its RENDERED content, not its layout bounds — and resync the cursor inside whatever sets the content, not just on mouseMoveEvent
Found live 2026-09-16 (Session 2), as a chain of six instances of the same underlying shape across the vol_stack area and the chapter label: `muted_icon_label` (a 14x14 icon centered in a 104x24 `QStackedWidget` page), `sleep_timer_label` (centered text in a full 104x24 `QPushButton` with a transparent background), and `current_chapter_label` (a `ScrollingLabel` in a `stretch=1` layout cell far wider than its title text) all gated click/hover-cursor on the WIDGET's own bounds — which is correct for a widget whose content fills its bounds, but reaches well past what's actually on screen for any widget laid out wider than its content. Each was narrowed to hit-test against the content's own rendered rect (`_muted_icon_rect` — from the pixmap's real size; `_indicator_label_text_rect`/`ScrollingLabel._text_rect` — from font metrics, covering every rendering mode: static centered, elided, and actively scrolling).

**Narrowing the hit-test rect creates a second, distinct bug if not paired with a forced resync: a STALE cursor when the content changes shape under a stationary mouse.** `mouseMoveEvent` only fires on genuine mouse movement — it does not fire when a page swaps (`_settle_vol_stack` swapping to the muted icon on scroll-to-mute), when a countdown label's text changes width every tick, or when `setText` lands new, differently-sized content (advancing chapters via keyboard while hovering near the edge of a scrolling title, landing on a short chapter that doesn't scroll). In every one of these, the widget's cursor PROPERTY can be set correctly and the platform still shows the previous cursor at the previous position until something moves. The fix is a resync that reads `QCursor.pos()` (mapped to local coordinates via `mapFromGlobal`) and re-evaluates the hit-test against it, called from wherever the content actually changes — not from `mouseMoveEvent` alone. Two shapes were used: an external resync the CALLER must remember to invoke (`_resync_muted_icon_cursor` called from `_settle_vol_stack`; `_resync_indicator_label_cursor` called from both `_on_sleep_display_text_updated`/`_on_sprint_display_text_updated`) — works, but is forgettable by a future call site — versus the more robust shape used for the chapter label, where the resync lives INSIDE `ScrollingLabel.setText` itself, the one choke point every text change already routes through regardless of caller, so it cannot be forgotten. **Prefer the internal-to-the-content-setter shape when the widget is a reusable class with multiple/future call sites; the external per-caller shape is acceptable only when there is exactly one call site and it is unlikely to grow more.**

Before trusting either half of this fix (the narrowed rect, or the resync), each was verified against a live Qt harness driving real `QMouseEvent`s/`setText` calls and checking press-inside-fires vs. press-outside-doesn't and cursor-shape-after — not just read from the source and assumed correct, per this file's "never substitute a plausible explanation for a checked one" rule. One case (`sleep_timer_label`) was initially suspected of a real click-routing bug reaching past its own widget bounds entirely; confirmed via direct questioning of the live symptom (not assumed) that this was actually correct `QPushButton` behavior — a transparent background just made the real, legitimately-clickable bounds invisible — before deciding whether to narrow it anyway (narrowed per user preference, not because it was broken). Commits `f2526d7`, `0370816`.

**One exception, on purpose (Pryme, 2027-01-02): the 5px gaps of the Tags list.** Each gap is split between its two rows for hovering, clicks and the pointer, or the highlight blinks as the mouse moves
down the list. Highlight, click and pointer all ask `ScrollHoverTracker._row_at`; keep it that way. Pinned by `tests/test_tag_list_rows.py`.

### DO NOT use `load_themed_icon` for `currentColor` SVGs — use `load_currentcolor_icon`
clock.svg / calendar.svg use `fill="currentColor"`. `load_themed_icon` only swaps `fill="#000000"`; it happens to tint these anyway via its `<style>`-injection fallback, but that is incidental, not contractual. `load_currentcolor_icon` recolors `currentColor` explicitly via regex (mirrors `render_logo_placeholder`). Use it for these icons; do not "simplify" back to `load_themed_icon` on the theory they're equivalent.

### DO NOT trust `QComboBox` popup pseudo-state QSS (`::item:hover`/`::item:selected`) or `::down-arrow` on this app's target desktop — paint them manually instead
Confirmed on the primary dev desktop (KDE Plasma, Wayland, Fusion style — `QApplication.style().objectName() == "fusion"`, no `QT_QPA_PLATFORMTHEME` set), and reproduced in complete isolation outside the app: `QComboBox QAbstractItemView::item:hover` / `::item:selected` QSS rules do **not** reach the popup's paint at all (a rule swapped to glaring red produced zero visual change, ruling out a color/subtlety problem). The SAME desktop also ignores `QComboBox::down-arrow`'s `image: none` + border-triangle QSS trick — the native style paints its own arrow glyph there regardless. Fix for both, in `library.py`: `_ComboItemDelegate` (installed via `combo.view().setItemDelegate(...)`) paints popup item hover/selection backgrounds directly instead of relying on native pseudo-state painting; `_ThemedComboBox` (a `QComboBox` subclass, used in place of a plain `QComboBox()` for `sort_combo`/`style_combo`) overrides `paintEvent` to call `super().paintEvent()` first (background/border/text via the style still work fine — only the popup-item and arrow pseudo-states are broken) then paints its own triangle over just the arrow sub-control's rect. **Do not fill the arrow rect edge-to-edge** — `subControlRect(SC_ComboBoxArrow)` spans the FULL control height including the rounded top/bottom-right corners; a flat fill there squares off those corners — see the `corner_clearance` inset in `_ThemedComboBox.paintEvent`. Do not attempt a QSS-only re-fix for either of these without re-confirming on the affected desktop first — this is a known-failed approach (this exact area was attempted and abandoned once before, undocumented at the time). See SESSION.md, 2026-07-09 Session 1, for the diagnostic trail (including the isolation/screenshot tests) and NOTES.md for the writeup.

### DO NOT rely on `WA_PaintUnclipped` to let a child widget paint past its parent's bounds, and DO NOT pin a widget's width with `setFixedWidth` inside a `QGridLayout`/stretch column without checking what it steals
Two separate traps hit in the same investigation (Book Detail Stats/History tab alignment, 2026-08-13), both plausible-sounding APIs that were shipped without being checked against real rendering first — see CLAUDE.md's "never substitute a plausible explanation for a checked one" section, which this is a concrete instance of.

`Qt.WidgetAttribute.WA_PaintUnclipped` does **nothing** on an ordinary `QWidget` — it is a documented no-op outside `WA_PaintOnScreen` contexts (native/GL surfaces). A plain `QWidget` clips its children's painting to its own rect regardless of the child's own `setGeometry()`. Setting a child's geometry wider than its parent and expecting the overflow to render anyway will silently do nothing — a live geometry probe (`mapTo`/`.size()`) will report the correct, wider geometry, making this look fixed when it isn't; only an actual screenshot/live check catches it. If a widget needs to visually extend past its layout-assigned cell, give the CONTAINER itself the extra width (so the layout genuinely reserves the space), not the child.

Separately: pinning a widget's width via `setFixedWidth` while it participates in a `QGridLayout` column that has `setColumnStretch` applied changes that column's width computation — the pin can steal space back from the stretched column, moving OTHER widgets in unexpected directions (confirmed live: pinning a pct label's width moved it left, the opposite of the intended right-nudge, because the pin shrank the stretched bar column next to it). A `QGridLayout` column/row that isn't itself stretched to fill its parent (`addWidget(grid_widget, 0, ...)` — stretch factor 0) sizes to its own `sizeHint`, which is the MAX demand across every row sharing that column — so a single row's attempt to claim more width can hit a hard, confusing cap dictated by an unrelated row's content (the fix, in this case, was giving `grid_widget` a real stretch factor so column width wasn't capped by whichever row's text happened to be longest).

### DO NOT assume a text label's horizontal position is "the box's position" without checking its alignment
A left-aligned `QLabel` in an auto-sized box and a right-aligned `QLabel` in a fixed-width box can look identical for one specific text value and diverge for every other value the label will ever show. The Stats-tab furthest-position pct label was `AlignLeft` in an auto-sized box while every other pct label in the app (`_RecentHistoryWidget`'s and `_HistoryRow`'s) is `AlignRight` in a `setFixedWidth(32)` box — a left-aligned narrow string ("0%", "5%") does not reach as far right as a wider one ("28%", "100%") even when the box itself is positioned identically, which made a pure alignment bug look like an inconsistent, book-dependent spacing bug across several rounds of live measurement before the actual difference (alignment, not position) was spotted. When matching one label's position against a sibling label elsewhere in the app, match its alignment and fixed-width convention first, not just its container's x — and re-verify with more than one sample of visible text (different digit counts), since a single fixed test value can hide this class of bug entirely.

### DO NOT use a bare `QLineEdit` for a new text input — subclass `DragSafeLineEdit`
On this app's target desktop (KDE Plasma / Wayland), a `mouseMoveEvent` with **zero displacement**
arrives ~40ms after a press while the button is still down. `QLineEdit` reads any move in that
window as the start of a drag-select: it discards a double-click's word selection and re-anchors
the caret mid-word, and it turns a plain click into a selection running from the press point to the
release point. In a metadata editor this is data loss, not a cosmetic glitch — a Cut following a
double-click acts on the truncated selection ("Andrew" → "And", leaving "rew Kishino" behind).
Measured live with the mouse physically untouched; full traces in NOTES.md, 2026-07-30.

`ui/line_edit_dragfix.py`'s `DragSafeLineEdit` consumes moves that have not **both** travelled
`QApplication.startDragDistance()` (10px) **and** been sustained `_DRAG_DWELL_MS` (120ms). **Both
conditions are required** — the distance check alone was the first attempt and left occasional
one-character selections, because a spurious move can jump well past 10px in a single event. Do not
simplify it back to a distance-only check.

All five current text inputs use it (library search, sleep custom-duration, tag name, tag input,
and `_ElidingLineEdit`); no bare `QLineEdit()` remains. The defect is Qt-level and applies to every
field in the app, so a new input that skips this base class reintroduces it for that field alone —
which is exactly how it surfaced twice, reported first in Book Detail and then independently in the
Tags panel.

### DO NOT rely on a `QApplication`-level `QEvent.MouseMove` filter branch to detect "any mouse movement anywhere in the window"
Qt only **generates** `MouseMove` events for a widget that has `setMouseTracking(True)` enabled (or
has a mouse button held) — confirmed live, 2026-08-09. Almost nothing in this app's widget tree has
tracking enabled (only `total_time_label` did, at the time this was found). A `QApplication`-level
`eventFilter` branch on `QEvent.Type.MouseMove` only sees events Qt actually generated, so it will
fire during drags but silently never fire for ordinary cursor movement over any widget that didn't
opt in — there is no cascade from a parent's `setMouseTracking` to its children. The corner-hotspot
sidebar trigger's idle-dismiss timer (`review/Plan_260809_corner_hotspot_sidebar_trigger.md`) was
originally *designed* this way and would have silently never reset on real mouse movement; caught
before shipping by testing the mechanism directly (a synthesized `sendEvent` proved nothing, since it
bypasses the generation step this gotcha is about — the platform integration itself has to be
consulted, or the underlying Qt behavior reasoned from first principles). Fixed by polling
`QCursor.pos()` on a repeating `QTimer` instead (`ui/panels.py`, `_sidebar_idle_poll_timer`, 500ms
cadence) — sidesteps the tracking-cascade problem entirely and touches no existing widget. Prefer a
`QCursor.pos()` poll over a `MouseMove`-filter interception for any future "detect activity anywhere
in the window" need; only reach for real `MouseMove` events for a hover mechanism scoped to a single
widget that can set its own tracking (the pattern every other hover feature in this app already
uses).

### DO NOT show a tooltip in the main window with `QToolTip` — route it through `ui/app_tooltip.py`
Tooltips are an in-window `QLabel` (`AppTooltip`, `#app_tooltip`) since 2026-11-16, not Qt's popup
window. Widgets keep calling `setToolTip()`; an app-wide filter picks the text up (an item view's
hovered item's `ToolTipRole` included). **A widget that draws many items itself must not call
`setToolTip()` as the pointer moves:** the filter sees one source, and a tooltip that is up keeps the
previous item's text. Give it `tooltip_at(pos)` returning `(key, text)` or None (Tags' covers,
2027-01-01; pinned by `tests/test_tag_grid.py`). Code that shows one by hand calls
`app_tooltip.show_text()`/`hide_text()`, as the Heatmap does. Three facts, each measured live, make
`QToolTip` unusable here:

- **Qt only keeps its tooltip on the screen, and on native Wayland it cannot be moved back into the
  window after creation.** A probe correcting the position on Show/Move saw Qt accept every move,
  then a Move event put the tooltip back at its original spot within milliseconds; nothing in our
  code moved it. A child widget of the main window can't be drawn outside it, so containment holds
  by construction. Do not retry a reposition-after-show clamp.
- **Qt never asks for a tooltip while the blur grab runs.** Its ~700ms wake-up never completes when
  `transport_bar_blur._grab_and_blur` hides and re-shows the panel every ~64ms: zero `ToolTip`
  events across a 4s hover with grabs running, events arriving only once grabs went idle. So
  native tooltips were already dead inside panels with the blur on and a book playing, before this
  change. `_TooltipFilter` runs its own hover delay instead (Enter/Hover/MouseMove arm it, 700ms, or
  100ms within 2s of a tooltip being up); Qt's own `ToolTip` event is still honoured when it comes.
- **The blur grab photographs the main window.** `_grab_and_blur` wraps its whole hide → grab →
  show span in `app_tooltip.suppress_for_grab()`: the tooltip is hidden for the photograph, and the
  filter ignores the Hide/Leave/Enter the panel's hide/show sends to its children (all synchronous,
  so they land inside the span). Without the second half a tooltip shown from inside a panel closes
  within a fraction of a second, and the grab's synthetic Enter re-arms the hover delay. Any new
  code that hides and re-shows a panel while tooltips may be up needs the same guard.

Placement (`place_tip`): below the cursor, above it if it doesn't fit, sliding left as far as needed
so a tooltip stays on one line; only text wider than the window wraps. Spacing is
`QLabel#app_tooltip` in `get_base_stylesheet`; the `context` property (`_CONTEXT_BY_CLASS`, by the
source's class or an ancestor's) selects a variant, currently only `heatmap`. The `QToolTip` rule
stays for other windows (dialogs keep Qt's tooltips). Gotcha if it's ever tuned again: on Qt's own
tooltip label a stylesheet `padding-left` is added to the label's margin on **every** side, so it
grows the whole box; `qproperty-margin`/`qproperty-indent` are the per-side levers there. Known
open item: the below-cursor gap is a constant sized for a default arrow, and a large pointer
overlaps the tooltip — parked under the custom-pointers TODO item. An app-wide filter also
receives Enter/Hover events for `QWindow` objects, which are not `QWidget`s: guard with
`isinstance(obj, QWidget)` before calling widget methods such as `isAncestorOf()` on the event's
object (a `TypeError` from the filter, 2026-11-17, `9b5cb86`). Pinned by
`tests/test_app_tooltip.py`.

### DO NOT draw a widget that has a graphics effect with `QWidget.render()` — it can land at twice its position or be left out; use `grab()`
Measured 2026-12-29 (PySide6, Qt 6.11.0; same on offscreen and X11, and at 2x scale), for
`render()` into a painter and straight into a pixmap. It doesn't matter how deep the widget sits,
and it affects any `render()` whose tree contains such a widget, not only one on the widget itself.
What decides it is how the effect draws at that moment:

- **The effect draws its source directly** (`drawSource()`): opacity exactly 1.0, blur radius
  below 1, and `ClippedBlurEffect` with no clip or radius 0. The widget lands at **twice its
  position in the target**, the target offset passed to `render()` included. Only a widget whose
  position in the target is (0,0) comes out right.
- **The effect draws from a pixmap**: opacity below 1 (0.9999 too), blur radius 1 or more,
  `ClippedBlurEffect` with a clip. As a **child** of the rendered widget, at any depth, it is
  correct. As the **rendered widget itself** it is **not drawn at all**, even at (0,0).
- No effect, or a disabled one: correct.

So the same widget can be right in mid-fade and wrong once the fade ends, and neither way of calling
`render()` works for both: rendering the widget by itself loses it below opacity 1, rendering its
parent misplaces it at exactly 1.

**`grab()` was correct in every one of these cases**, on the widget itself or on a parent. The
pattern to copy is `TransportBarBlurOverlay._draw_controls` (`ui/transport_bar_blur.py`):
- `grab()` fills the gaps between the children with the palette's opaque window color.
  `WA_NoSystemBackground` on the grabbed widget for the length of the call leaves them transparent.
- A child that must stay out of the picture (there, the overlay itself) is kept out by its own
  effect drawing nothing (`_OverlayOpacityEffect.skip`), not by hiding it.
- On a transparent pixmap text gets grayscale antialiasing instead of subpixel, so it never matches
  an opaque grab exactly.

`render()` is fine for a widget's own background (`DrawWindowBackground` alone), which is what
`_draw_controls` still uses it for. Pinned for the chapter hint by
`tests/test_realapp_themes_blur.py`. Writeup: NOTES.md, 2026-12-29.
