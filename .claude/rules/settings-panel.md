---
paths:
  - "src/fabulor/ui/main_window_builders.py"
  - "src/fabulor/ui/audio_controls.py"
  - "src/fabulor/ui/controls.py"
  - "src/fabulor/ui/excluded_books.py"
  - "src/fabulor/settings_controller.py"
---

# Settings panel layout and the Audio tab

Moved word for word out of CLAUDE.md on 2026-12-28; CLAUDE.md lists these rules by heading.
"Above", "below" and "this file" in a rule mean the old single CLAUDE.md: look the rule up by
its heading there.

### `QPushButton#theme_item`'s vertical padding must stay small enough that its `sizeHint()` doesn't exceed what `swatch_box` can actually give it
A layout consequence of introducing `swatch_box` (consequence 3 above), not a hover-machinery rule.
`settings_panel` is a fixed 500px-height widget with no scroll area (see the "DO NOT try to expand a
widget's height inside the Library settings tab's `QVBoxLayout`" rule below) — `pool_container`'s
total budget inside it is a genuine, non-negotiable remainder after every sibling above/around it
claims its own space, not a solvable margin puzzle. When `swatch_box` was introduced, the theme
swatch rows started rendering 5px shorter than their own
`sizeHint()` (20px actual vs. 25px wanted, confirmed via live geometry logging, NOT guessed) —
silently clipping the active-theme underline (`QPushButton#theme_item[active_display="true"]`,
`text-decoration: underline`) and glyph descenders (e.g. the 'g' in "Slow Regard"). **Do not try to
fix this by giving `swatch_box` more room** — `setMinimumHeight`, size-policy changes, and swapping
`themes_layout`'s trailing `addStretch()` for a fixed `addSpacing()` were all tried live and each
failed or actively made it worse (the `addSpacing()` swap shrank `pool_container` further, since a
fixed trailing demand competes for the same constrained budget differently than a stretch that can
shrink to zero when nothing needs the space — confirmed via before/after geometry logs, not
theorized). **The fix that actually worked**: reduce the padding itself
(`QPushButton#theme_item, QPushButton#theme_interval_btn`, `themes.py`, `padding: 4px 0px` →
`padding: 1px 0px`) so the button's natural `sizeHint()` shrinks to roughly match the space it was
already being given, instead of asking for space that structurally isn't there. `theme_interval_btn`
shares this rule but is unused in practice (no widget is ever given that object name — the interval
row uses `QLabel#theme_interval_label` instead), so this change only affects `theme_item` swatches.
A follow-up `pool_layout.addSpacing(10)` between `swatch_box` and the Add all/Remove
all/Change now button row added real breathing room, now that the padding fix had genuinely freed
slack (as opposed to the earlier `addSpacing()` attempt, which had nothing real to reclaim). Full
before/after geometry numbers and the failed-attempt trail in NOTES.md, 2026-07-22 — read it before
re-attempting a layout-level fix for this widget class; this is the same underlying lesson as the
"user sees the rendered pixels" and "do not verify a settings-panel layout bug with headless
scripts" rules — live geometry logging, not guessed theory, is what actually found this one.

### DO NOT try to expand a widget's height inside the Library settings tab's `QVBoxLayout` — use a MainWindow-level popup instead
`settings_panel` (`main_window_builders.py` `build_settings_panel`) is a **fixed 500px height** widget, and no settings tab has its own `QScrollArea` (this is intentional — no panel in this app has a scrollbar: Stats, Sleep, and Playback don't, and Library must not either). Any widget inside a settings tab that tries to grow taller than the tab's already-fully-claimed vertical budget has nowhere to put the extra height: Qt either refuses to allocate it, or steals it from a sibling with a flexible size policy (visible as the whole tab drifting). Multiple inline approaches for the Excluded Books expandable list were tried and all failed this way, including a `QScrollArea` with animated `maximumHeight` and an absolute-overlay child of the section widget itself — see SESSION.md, 2026-06-27 Session 2, and NOTES.md "Excluded Books list wouldn't expand..." for the full attempt-by-attempt trail if this shape of bug resurfaces. The fix: anything that needs to expand beyond a settings tab's available space must be a popup parented directly to `MainWindow` (see `ExcludedBooksPopup`, `ui/excluded_books.py`, which copies `ChapterList`'s — `ui/chapter_list.py` — architecture exactly: `QGraphicsOpacityEffect` fade only, no size `QPropertyAnimation`, `show()`/`raise_()`/`setGeometry()` from the click handler). It is never a descendant of the tab's layout, so nothing in that layout is ever asked to renegotiate space for it.

### DO NOT verify a settings-panel/tab visual layout bug with headless test scripts alone
For this exact class of bug (widgets inside a settings tab not sizing/showing correctly), every headless Python verification attempt — `processEvents()` loops, manual `QPropertyAnimation.setCurrentTime()`, synthetic `QMouseEvent` delivery, even instantiating `MainWindow()` without actually opening the settings panel through its real animated entry path or switching to the real active tab — reported "looks correct" at some point, including for an attempt that rendered nothing at all in the live app. The gap between a script reporting correct geometry/`isVisible()`/stylesheet state and what the real, live, actually-opened app shows was real and repeated, not a one-off fluke. For any settings-panel/tab layout or paint bug: do not trust headless assertions as a substitute for the user checking the live app. Make the change, ask them to check, and treat their report as ground truth over any script's output. (Same underlying lesson as the "user sees the rendered pixels" rule at the top of this section — this is that lesson applied to a widget class where even careful headless verification kept giving false confidence.)

**Scope note (2026-07-11):** this distrust is specific to the settings-panel/tab layout/paint bug class above, not a blanket "never trust headless tests" rule. Headless traces were the correct tool, and caught real bugs, for the Qt-KEYBOARD-FOCUS class of bug (the transport-shortcuts/focus-ownership investigation, see the "Keyboard focus ownership" rule) — two of those traces did give false signals, but from test-harness bugs, not from this same headless-vs-live gap, and were re-verified rather than distrusted wholesale. Check which class a new bug belongs to before deciding whether headless verification is trustworthy for it.

---

The rules below stood only in the update entries at the end of CLAUDE.md.

### EQ and balance sliders: gradient anchoring, reachable rows, wheel steps

*Previously: 2026-09-19 Session 1 — EQ/balance sliders got gradient fills, replacing the flat
fill color (`ClickSlider.gradient_style`, a `_center_fill_brush` helper returning a
`QLinearGradient` anchored to the slider's PHYSICAL edges rather than the current fill boundary —
anchoring to the fill boundary instead would compress the whole dark-to-bright range into whatever
short strip is drawn, flashing full brightness at even a 1px deflection, which is exactly the
"single fill color that changes with the level" look this was built to avoid). Balance is
symmetric (brighter toward either edge, darker toward center); EQ is directional (right = boost =
brighter, left = cut = darker — deliberately not mirror images), both tunable via one
`_GRADIENT_STOPS` table. Audio tab reordered (Voice boost / Stereo-Mono / Channel swap / Equalizer
/ L/R balance — EQ deliberately not first, to keep Voice boost one keypress from the tab's top);
EQ sliders now full-width, balance stays a shorter fixed width so it doesn't blend into the cover
art. Two real bugs found while polishing (not design requests): the 5 EQ rows were unreachable by
arrow-key Up/Down (a `QVBoxLayout` wrapper invisible to `panels.settings_tab_button_rows()`'s
single-level walk — flattened to match every other row's shape), and none of the 6 Audio sliders
had mouse-wheel support (`ClickSlider.wheel_step`, opt-in so the three transport sliders' own
wheel handling in `MainWindow.wheelEvent` isn't disturbed). A third gap, found investigating how
sliders should read under the "fill highlight" keyboard-nav style, turned out to be "nothing at
all" (the QSS-only fill can't match a custom-painted widget) — sliders were first given the
traveling marker as a fallback under both styles (SUPERSEDED same session, see below). All
live-verified by Pryme across multiple themes. Commits `3dcab5c`, `9ce9e83`.

**Same session, continued (`718b466`, `7b8af25`):** three more rounds of live feedback. The EQ
freq labels were left-aligned in a fixed-width box, leaving visibly more space on the right side
of each slider than the left — fixed via right-alignment plus narrowing the label box from 20 to
16px so the slider (`stretch=1`) reclaims the freed width. The traveling-marker fallback for
sliders under "fill highlight" (just above) didn't read right in practice — Pryme: "not too happy
with the traveling marker... brighten the slider background slightly... just barely lighter to
signal that it is active" — replaced with `ClickSlider.kbd_fill_active`/`set_kbd_fill_active`, a
widget-local flag `paintEvent` reads to paint `bg_color.lighter(120)` instead of the marker;
`MainWindow._update_focus_marker` syncs it directly on the focused slider (tracked via
`self._kbd_fill_slider`, since the panel-wide `kbdnav_fill_active` QSS property every other
control uses is scoped to `QPushButton:focus` and structurally can't reach a custom-painted
widget). Finally, wheel/arrow-key stepping had no equivalent of the mouse's existing
`snap_to_center` — a step could jump straight past a slider's midpoint without ever landing on it
exactly. `ClickSlider.step_by(delta)` (now shared by `wheelEvent` and `app.py`'s arrow-key
handler) lands exactly on the midpoint first whenever the CURRENT value is closer to it than one
full step, then continues by full steps on subsequent presses — a one-time waypoint, not a
magnet. Verified by hand against Pryme's own worked example (step=5, value=3, stepping toward
center: 3 → 0 → -5) before shipping.

### mpv's own `pan` filter hides ffmpeg's: use `lavfi=[pan=...]`; the pinned settings header height

*Previously: 2026-09-18 Session 3 — Fixed mono/swap/L/R balance (silently broken against mpv's
own native `pan` filter shadowing ffmpeg's filter of the same name — confirmed live against a real
`ao='pulse'` mpv instance, fixed by wrapping as `lavfi=[pan=...]`); added a 5-band EQ to Settings >
Audio replacing Normalization (100/300/1000/3000/8000 Hz, ±6dB, tuned for narration not music,
reusing the confirmed-working `equalizer=f=...` syntax voice_boost already used); fixed a Settings
tab-to-tab header-pitch drift (`#settings_header`'s un-pinned height varied 1-2px per label from
font-metric descenders, independent of available space — proven via a live empirical test padding a
spacious tab with dummy groups to rule out space-driven compression, then fixed by pinning
`min-height`/`max-height: 18px`) and a Themes-tab button-row spacing outlier (a stray
`setSpacing(4)` override, the only one across every Settings button row); and fixed a same-day
regression where the cover-art-theme hover preview (closed earlier the same session) applied
synchronously with no debounce, unlike every theme swatch's 150ms queue — a brief pass-over
committed the preview instantly, fixed by routing it through the same debounce mechanism. All
live-verified by Pryme. Commits `97b5b38`, `119a2e6`, `1cc3ba9`, `b4f1325`, `5757f4e`.
