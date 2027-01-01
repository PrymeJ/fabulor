# Fabulor — Claude Context

## What this file is for

This is a reference document for Claude and Claude Code. It records **what has been built**, key
architectural decisions, and current state — it is the single authoritative source for the
architecture rules and project state. (GEMINI.md was removed 2026-06-12 when Gemini left the
workflow; do not reference it.) This file answers "where are we now?"

---

## Do not comment on the time or suggest stopping

Never say the hour is late, suggest wrapping up, or frame a suggestion as "you should probably
rest" / "we can pick this up later" / anything with that parenting undertone — this includes
implying it indirectly, not just saying it outright. Pryme decides when a session ends, not
Claude.

The one exception: if the NEXT task is genuinely large enough that it would reasonably deserve its
own session (not a vague sense that it's getting late), it's fine to note that gently, as
information, not as a decision made on Pryme's behalf. E.g. "this next piece is a big one — worth
knowing that going in" is fine; "I'm not doing this now" or "let's stop here" is not. State it and
let Pryme decide what to do with that information; do not decide for them.

**Context exhaustion is the one thing you MUST raise, and you must name it plainly.** When the
context window is filling and answers are starting to drift, say exactly that — "I'm drifting from
context exhaustion; want me to write a handoff and continue in a fresh window?" — and offer the
handoff. This is not the same as suggesting Pryme stop working: the session continues in a new
window, and it is information only Claude has.

Do NOT dress it up as anything else. The failure mode this exists to prevent (2026-07-28): with the
window near full, Claude proposed ending the session citing its own error rate — "I've been wrong
repeatedly, I don't think I should keep going tonight" — when the actual reason was context. Pryme's
response: *"You are wrong multiple times every day, you find your way after many tries... None of
those are blockers. I am used to it. Just be honest though."* Being repeatedly wrong is normal and
expected here; it is never a reason to stop. Context exhaustion is, and it is the honest one.

---

## Never substitute a plausible explanation for a checked one

When something needs explaining — a symptom, a contradiction, your own behaviour — say what you
actually know and mark the rest as unverified. Do not reach for the explanation that sounds
reasonable and move on as though it were established.

Three instances in one evening (2026-07-28), all corrected by Pryme rather than caught by Claude:

- Log lines showed `Fabulor started` mid-test; Claude attributed them to its own file edits
  triggering `entr`, twice, when Pryme was restarting the app deliberately. The explanation
  dismissed the user's report instead of asking what he had done.
- A grep filtered out the sidebar's closing toggles; Claude reported "three consecutive opens with
  no close between" and called the state machine incoherent. Pryme refused it — *"There is no such
  thing as opening an open sidebar again"* — and was right. The incoherence was in the analysis.
- Asked to explain a sidebar failure, Claude asked Pryme to re-describe what "opens" looks like,
  which he had already stated plainly. That was stalling dressed as diligence.

The check is cheap: before offering an explanation, ask whether you verified it or merely
constructed it. If constructed, say so in the same sentence. "I don't know yet" is a complete and
acceptable answer; a confident wrong one costs a round of Pryme's testing time.

### A report about what Pryme DID is data, not a competing theory — the next action is a lookup, not a restatement

A wrong theory that gets checked against evidence and dropped is working as intended; that is how
the correct one gets bought. The failure mode is narrower and worth naming exactly: **inferring that
an action occurred because a data structure implies it should have, then defending the inference
when Pryme says it didn't happen.**

2026-07-30, the phantom-filter hunt: a stale `pending_field_filter` target held
`('narrator', 'Colin Mace')`. Claude wrote "at some earlier point you left-clicked Colin Mace"
— reasoning backwards from the target's existence to the click that normally creates it. Pryme had
already said thrice, across the session, that he never clicks author/narrator/year fields. The
arming event was **two greps away** in a log already open, and said `button=2` — a *right*-click,
which armed the target through a code path that checked event type but never button. The narrative
was coherent and wrong; the log was one query away and right.

The distinction that matters: Pryme reporting *what he did* or *what he sees* is an observation
about the system's real input, not a hypothesis to be weighed against Claude's. Weighing it as a
hypothesis is a category error — the same one the "user sees the rendered pixels" rule covers for
visual matters, generalized to actions. So:

- When a report contradicts an inference, **the inference is the suspect.** Go find the evidence
  that would settle it before restating the claim even once more.
- Do not ask Pryme to re-describe what he already stated plainly. That is stalling dressed as
  diligence (see the sidebar instance above).
- Not the same as accepting everything uncritically — Pryme has said so directly. Check the claim
  against evidence; just check it *instead of* arguing, and treat "I didn't do that" as pointing at
  where to look, not as something to overcome.

A related trap from the same session: a claim was correctly made ("the DB accepted the bad year"),
then **wrongly retracted** on the basis of a query run *after* Pryme had manually deleted the row.
Absence-after-cleanup is not evidence about the original write. Before retracting, confirm the new
evidence actually bears on the original claim.

---

## Design and test against library sizes an order of magnitude beyond what's on hand

The real library used for day-to-day testing has been ~400 books. That is not representative of what the app needs to handle. Any design assumption, performance claim, or "this is fine" conclusion about scan cost, startup cost, library-panel rendering, cover caching, or anything else that scales with book count must be checked against a library an order of magnitude larger than whatever is actually on hand at the time (e.g. if real data tops out around 400-3000, test synthetic data at 3000-5000+), not just validated against whatever happens to be installed. A cost that's invisible at hundreds of books can be a real, user-facing problem at thousands — don't assume linear scaling without checking, and don't let "it's fine on my machine" stand in for "it's fine at scale."

---

## Debugging discipline

- **Fabulor does no GPU-accelerated rendering anywhere — don't reach for NVIDIA/GPU offload as a
  fix or diagnostic for a performance/jank symptom.** No `QOpenGLWidget` exists in this codebase
  (confirmed via `grep -rn QOpenGLWidget` across `ui/` and the package root, 2026-09-25) — every
  widget paints through Qt's default software/CPU raster backend. The transport-bar blur effect,
  the single heaviest GPU-shaped operation in the app, is `QGraphicsBlurEffect` composited through
  a disposable offscreen `QGraphicsScene` (`transport_bar_blur.py:311`, `_blur_pixmap`) — CPU-side
  software blur, not a GPU shader pass. mpv is `vo='null', vid=False` (no video output, no video
  track — this is an audiobook player) so there is nothing on the mpv side either. Verified live,
  2026-09-25: PRIME render offload genuinely works on this machine under X11 (`xrandr
  --listproviders` lists a real NVIDIA offload sink; `glxinfo` and Fabulor's own process both
  correctly loaded the NVIDIA GLX stack when forced) — GPU utilization still stayed flat 0% / 7MiB
  across 30 samples at 0.3s intervals with a book playing and a panel open (the exact condition that
  repeatedly re-triggers the blur grab). This was independently found once before, months earlier
  (an unrelated Claude 4.6 session, investigating Library panel sliding), reached the same
  conclusion, and was re-investigated from scratch this session before Pryme mentioned the earlier
  finding — recording it here so a third GPU-offload investigation doesn't repeat the same two
  sessions of dead-end work. If a future perf investigation is tempted toward "let's test on the
  other GPU," the answer is already known: there is no GPU-bound code path in this app to move.
- **Colour widgets first** when a bug is about which widget owns which pixel — faster than positional theories.
- **Change-only probes can't prove absence.** Log stationary state too, not just transitions.
- **Verify the app restarted** before trusting a log (`entr` can silently miss edits). Before trusting a capture, confirm
  the running binary/process postdates the code change.
- **A branch switch that resets the working tree to an older branch's files is not data loss** — it
  only changes which branch's files sit on disk right now. Before saying or implying anything is
  gone, run `git branch --show-current` and `git log --oneline`/`git reflog` and report what they
  actually show. If a task requires branching off `main` while unrelated work sits ahead on another
  branch (e.g. `git checkout main -- .` to reset the tree before creating a fresh investigation
  branch), say so plainly before doing it — the app will look and behave like the older branch until
  switched back, and that is expected, not a symptom of anything broken. (2026-08-05: this exact
  sequence briefly read as "30+ commits gone" mid-session; nothing was lost, confirmed via reflog —
  see SESSION.md.)
- **Single-point checks aren't a survey.** Sample edges/full area, not one representative point.
- **`window().cursor()` does not tell you what's displayed.** It returns the
  top-level widget's own cursor property, not the platform's actual visible cursor
  state. Don't use it as a proxy for "what does the user currently see."
- **Qt's `QRect.right()`/`.bottom()` are inclusive (last pixel), not the true edge** — documented historical quirk, not a bug. Use `x()+width()`/`y()+height()`. Suspect first for any single-pixel boundary hit-test mismatch.
- **A 1px antialiased stroke on an INTEGER coordinate straddles two pixel lines at ~50% each; on a
  half-integer it fills one crisply** (measured 2026-09-05: `#7f7f7f`/`#808080` vs. one `#ffffff`
  row). Qt puts pixel centres at half-integers, so a hand-drawn 1px outline wants `+0.5`. Invisible
  on short/diagonal runs, unmissable on a long axis-aligned one — it presents as a horizontal line
  "slanting" at its ends, not as blur. Combined with the `QRect` rule above, the same half-pixel
  inset is also what pulls a right/bottom stroke back ONTO the widget.
- **A QSS ID selector (`#name`) outranks a plain type selector (`QPushButton:hover`), so a widget
  with an `#id` background rule silently has NO hover** unless given its own ID-level `:hover`.
  Found 2026-09-05 on `#reset_audio_btn`, which had never responded to the mouse; `#disable_sleep_btn`
  still has the same gap. Suspect this whenever a styled-by-id control ignores a generically
  defined state rule.
- **A mouse click on a QTabBar tab arrives as `TabFocusReason`, not `MouseFocusReason`** (measured
  2026-09-03) — the reason describes focus moving *to a tab*, not the Tab key. `OtherFocusReason` is
  no better: it covers both a tab click AND the legitimate keyboard hop where Tab lands on the tab
  bar and Qt forwards focus onward ~2ms later. **No `QFocusEvent.reason()` value reliably means
  "the user is on the mouse."** Record modality from the actual `MouseButtonPress`/`KeyPress`
  instead — same shape as the `user_seek_pending`/`sleep_fired` rule: a flag set where intent is
  known beats anything inferred downstream. Two successive fixes here were defeated by trusting a
  reason (see `_set_keyboard_nav_active`'s MODALITY OWNERSHIP notes, app.py).
- **`QAbstractButton::mouseReleaseEvent` repaints the button back to enabled/hover-visible BEFORE
  it emits `clicked()`, not after.** Confirmed via a live paint-event trace with timestamps, not
  assumed — a flash frame painted 0.3ms before a `setEnabled(False)` placed at the very top of the
  `clicked` slot could run. Nothing reachable from inside a `clicked` slot (disabling, hiding,
  reordering statements) can suppress that specific repaint; disabling any EARLIER than release
  (e.g. on `pressed`) instead kills `clicked()` outright, since Qt gates it on `isEnabled()` at
  release time. If a button's own native release-repaint is the thing that needs suppressing —
  not just something to react to afterward — it needs an opaque overlay painted over the button
  itself (with its own full press/drag-off/release state tracking), not a `clicked`-slot fix. See
  NOTES.md, 2026-09-10 (Sleep/Sprint Disable-Cancel button blink — three fix attempts, all reverted).
- **`unpolish`/`polish` on a parent does NOT re-resolve a child's cached style.** A dynamic
  property gating QSS on an ancestor (e.g. `#settings_panel[kbdnav="true"] ... :hover`) will not
  take effect on descendants until each one is polished itself — and `update()` alone is not
  enough. Found twice in one session, separately, on `QTabBar` (whose `::tab` sub-controls cache
  their own hover state) and then on the buttons underneath it (2026-09-04). If a property-gated
  rule "isn't applying" while the property and flag both verify correct, this is the cause.
  **Recurred 2026-09-08** in a NEWER, more general repolish helper (`app.py`'s
  `_set_kbdnav_property`, added after the above finding) that walked only `QPushButton` children
  and never got the tab-bar-specific repolish call the original fix required — surfaced as an
  intermittent bug (worked only when an unrelated theme switch happened to also repolish the tab
  bar) rather than a consistent failure, which is a harder signature to recognize as this same
  cause. Any new helper that repolishes a `#settings_panel`-rooted subtree needs the SAME explicit
  `tabs.tabBar()` unpolish/polish call this rule already documents — do not assume a
  `findChildren(QPushButton)`-style loop covers it.
- **Constraining a lone stretch participant's height moves the whole block.** In a `QVBoxLayout`
  with one `stretch=1` member, that member absorbs all leftover height. `setFixedHeight` or
  `setMaximumHeight` on it withdraws it from the stretch and the layout redistributes the freed
  pixels *around* the block — content drifts down from the top. Pair any such cap with an explicit
  `addStretch()` where the slack should go. Both variants were tried and reverted before this was
  understood (2026-08-01, Stats rows viewport).
- **Pre-screen visual changes before handing them over — but never in place of Pryme's eyes.** Two
  things are sound and were wrongly talked out of once (2026-08-01): reading geometry off the
  RUNNING app (`tools/tags_geometry_probe.py` — open the panel through its real flow, print what Qt
  allocated), and diffing screenshots of the real app numerically (`PIL.ImageChops.difference` for
  "did anything move", scanning for row boundaries for "is the pitch still N"). Both are arithmetic
  on real composited output. What is NOT sound is an offscreen *reconstruction* of a layout — that
  is a different render and has returned confidently wrong numbers here. Don't collapse the two into
  "I can't measure this panel." Pre-screening catches the obviously-broken version; whether it LOOKS
  right is still Pryme's call, every time.
- **If two code paths must agree on a measurement, make one of them call the other.** Text elided to
  one width and painted into another differs silently — it just looks like the font is wrong, or
  like a stray clip. `ChapterItemDelegate.paint` and `ChapterList.populate` each derived the title's
  width from raw margins and disagreed by 9-10px for a long time; both now call
  `_title_draw_width()` (2026-08-01). Same shape as the `_row_content_width`/`_list_author_layout`
  rules for the library rows.
- **A test that shares the code's assumption cannot falsify it.** Derive the check independently of
  the thing being checked. A probe written as `viewport % pitch == 0` encoded the same off-by-one as
  the code (N rows have N−1 gaps, not N) and so reported a perfect fit on a viewport 5px too tall,
  with rows visibly clipped in the app (2026-08-01, Tags list).
- **A rationale you inferred is not a rationale that was recorded.** Before treating a documented
  constraint as load-bearing, check whether it traces to a real decision — `git log -S` the line
  and read the commit that introduced it. Twice now a plausible explanation written into the docs
  was later cited as established fact and constrained real work: the Stats 2px inset (2026-08-01)
  was documented as scroll-step alignment, was actually a leftover from a cosmetic margin pass, and
  described a mechanism (`setSingleStep`) the file never calls.
- **Report timings in CHRONOLOGICAL order, and only sort once you know the samples are
  interchangeable.** Sorting to take a median is correct for i.i.d. samples and actively destroys
  the evidence otherwise — any time the FIRST sample may differ in kind (cold cache, first call in
  a process, first paint, an empty cache being filled), sorting hides exactly the structure you
  need. Two distinct instances in one night (2026-08-02): a sorted median reported an empty-sheet
  restyle at 8.2ms when four of five iterations were no-ops and the lone real measurement was the
  "outlier" at 723ms; and a sorted clear-cost table hid a clean monotonic decay
  (667→583→550→533→536→535) that immediately identified a first-call-in-process effect. Print the
  sequence, look at it, THEN aggregate. Related to the change-only-probe rule above — both are
  cases of an aggregate concealing a state the probe never separated.
- **Measure an existing guard's hit rate before proposing a new one.** Adding a redundant-work guard
  is only worth it if the redundancy is actually frequent, and the codebase may already be catching
  it. Instrument what is there first: a proposed no-op guard on the root restyle (2026-08-02) was
  written up as the "only surviving option" before anyone counted, and counting killed it — the
  proposed sites fired 1 and 4 times in a real session while the EXISTING no-op guard in
  `_on_theme_changed` had silently caught 44 of 120 calls at zero cost. Nobody had that number until
  it was asked for. Hit-rate counters on existing guards are cheap and turn "this seems redundant"
  into a decision.
- **An offscreen harness reads ~25% HIGH for widget-tree/restyle timings on this app** (quantified
  2026-08-02: `mw.setStyleSheet` medians ~535-580ms offscreen vs **436ms** live over 120 real
  samples). Offscreen results remain useful for RATIOS between conditions — that is what killed
  three separate restyle fix proposals — but never quote an offscreen number as the live cost, and
  label every offscreen figure as such at the point it is written down, not once in a caveat further
  up the page.
- **An offscreen harness can also be blind to correctness, not just biased on timing — those are two
  separate risks.** The rule above is about MAGNITUDE (offscreen numbers read high). A different
  failure showed up 2026-07-27 chasing a `visual_area` blur-clip bug: an offscreen harness returned
  byte-identical output for a bug that was plainly visible live — it could not see the
  compositing/paint-order defect at all, not just mismeasure its cost. Do not treat "offscreen
  matches" as evidence a paint/compositing bug is fixed; only a live check settles that class of
  claim. Also from that investigation: take the reported symptom literally rather than reinterpreting
  it to fit the current theory (the actual word "thicker" ruled out every reveal-based explanation a
  theory-first read would have kept alive), and verify the baseline before attributing a symptom to
  your own change — three unrelated pre-existing bugs were found this way (a 10-day-old regression,
  ghost transport buttons, non-blurring carousel thumbnails) that a "must be my change" assumption
  would have missed.
- **Establish a scope by diffing actual output against a baseline, not by reading call sites.**
  Scoping the 2026-08-02 panel-backdrop-alpha restyle fix by reading which widgets *look* like they
  read `panel_opacity_hover` would have missed two real cases: the override reaches
  library/stats/tags/sidebar too (it flows through `_resolve_theme`, not a hardcoded list), and
  `get_tags_stylesheet` was never even imported at the call site that was meant to invoke it. Diffing
  every `get_*_stylesheet`'s actual output with the override at `None` vs. its real value caught both;
  reading the call sites would not have.
- **Before spending effort on a new fix, check whether an existing measurement harness can just
  falsify the plausible-sounding claim behind it.** Three separate 2026-07-28 theme-hover fix
  proposals were killed this way, each in minutes, by pointing an already-built measurement harness
  at the specific claim motivating it ("a blur tween can't hitch a restyle," "a hover restyle is
  cheaper," "the hitch would be hidden") rather than trusting the claim and building the fix first.
  All three would otherwise have shipped.
- **`mutagen.File()`'s return value must be checked with `is not None`, never bare `if m:`** —
  `mutagen.FileType` subclasses `dict` (it IS the file's tag mapping), so a real, fully-parsed,
  PERFECTLY VALID audio file with zero ID3/tag data evaluates as an empty dict and `bool(m)` is
  `False`, even though `m.info` (a genuine, populated `MPEGInfo`/etc. with a real `.length`) is
  sitting right there. `scanner.py`'s `_extract_metadata` used `if m and m.info:` for its whole
  history, silently dropping duration (and, for a multi-file book, the whole file from
  `book_files`) for any track with no tags at all — confirmed live 2026-09-26 on a real, playable,
  untagged single-MP3 book (duration silently 0.0) and, independently in the very same rescan, on
  4 of 5 parts of an unrelated multi-file book (Shadow Country — only the one part that happened
  to carry a tag survived, leaving `book_files` with 1 row instead of 5 and breaking VT stitching
  for the whole book with no error anywhere). Fixed to `if m is not None and m.info:` — `None` is
  mutagen's actual "could not identify/open this file" signal; a falsy-but-non-None `m` is a
  normal, common case (any untagged file) and must not be treated as a parse failure. Generalizes
  beyond this one call site: any `if <library object>:` guard against an unfamiliar third-party
  type's return value should be checked for a customized `__bool__`/`__len__` before trusting
  truthiness as a success signal — `is not None` is the only check that's unambiguous regardless.
  See NOTES.md, 2026-09-26, for the full investigation and the two Book Detail layout bugs found
  in the same session.
- **Hiding or showing a widget only QUEUES a layout pass, and every slide-in grab happens before
  the event loop runs it.** Found 2026-10-30 when Book Detail's Stats rows started hiding per book:
  the Frosty slide animated the previous book's row positions (spread out or overlapping), and the
  real layout appeared only when the slide finished. Running the layout synchronously needs three
  steps, measured one at a time: `invalidate()` the inner layout, call the inner WIDGET's
  `updateGeometry()` (an outer layout caches each child widget's size hint, and only that clears
  it; invalidating layouts alone left the old 152px height), then `activate()` outer before inner.
  Any panel that changes which children are visible inside `load_book`-style code before its slide
  needs the same (`BookDetailPanel._refresh_stats`; pinned by
  `test_rows_are_in_place_before_the_slide_in_grab`).
- **A theme-key change moves every color that falls back to that key, and a resolved-dict
  comparison cannot see it.** 2026-10-30: giving Wasp Factory a dimmer `library_narrator` would
  have dimmed its no-cover logo in the player, Library, Stats and Tags, because the logo chains
  run `placeholder_* → placeholder_cover → library_narrator → text` and the theme set no
  `placeholder_cover`. The dict diff said "only library keys changed". Before changing a key on a
  theme, grep for `get('<key>'` fallbacks in `src/` and compare the derived colors too; pin the old
  value on the dependent key if it must not move. Session history rows (`library_row_*`) and the
  six streak keys are other examples of chained fallbacks.
- **A running slide animation doesn't say which way the panel is going.** Each panel's open and
  close slides share one `QPropertyAnimation`; read `endValue().x()` (`< 0` = sliding out, but
  Book Detail leaves to the RIGHT, so `> 0`). `PanelManager._is_closing(key)` checks this since
  2026-12-28 and is True only on the way out. Before that it was True both ways, so
  `active_full_panel()` was None for a panel sliding in and a right click opened the sidebar over
  it. `active_full_panel()` now names a panel still sliding in: a caller that starts something on
  that panel's `finished` must check the slide isn't already running (`switch_to_speed_panel`).
- **A punch-out from the theme-fade overlay shows the LIVE new theme inside the hole, so its
  background must be backed.** The overlay is an old-theme snapshot fading over the live window;
  wherever the punched widget goes empty (a bar fading, an icon page), the hole shows bare new
  background next to old-theme surroundings: a visible box. A flat color mixed at the overlay's
  opacity fails on gradient themes. What works (2026-11-02, `vol_stack`): grab the real old and
  new backgrounds with the widget hidden, and paint `old` then `new` at `1 - opacity` from the
  overlay animation's own `valueChanged` (`ThemeManager._grab_vol_backing_old`,
  `_CrossfadeBacking`). The progress sliders never needed this because they never go empty.
- **Qt font facts that cost time on the no-cover placeholder (2026-10-27)** — each checked, not
  assumed: (1) `QRawFont.supportsCharacter(str)` returns False for EVERY non-ASCII character in
  PySide6; pass `ord(ch)`. (2) `QFont.setPointSizeF`/fractional sizes snap to whole pixels — 14.2
  measures and paints exactly like 14, and `PreferNoHinting` doesn't change that; only a painter
  `scale()` gives a fractional size. (3) `QFontMetrics(F).horizontalAdvance` includes letter-spacing
  after the LAST glyph, which is never painted — subtract it before centering or fitting. (4) Font
  px sizes don't mean the same visible size across families: Roboto's caps at 14px paint 11px tall
  vs Saira's 9 — compare painted cap heights, not px. Also a probe lesson from the same session: an
  ink-or-not column threshold can only ever report whole-pixel gaps, so it cannot tell whether
  painting snapped glyphs to pixels — that wrong conclusion was drawn from it and retracted (a
  0.25px-shift test showed painting honors fractional positions). Check a probe can represent the
  quantity before concluding from it.

---

## Running the app (Claude Code / Bash tool)

**Always activate the venv before running** — do not invoke `fabulorenv/bin/python` directly:

```bash
source fabulorenv/bin/activate && python main.py
```

`fabulorenv` runs on the system Python (`/usr/bin/python3.13`, SQLite 3.55.0), rebuilt 2026-12-22.
No `LD_PRELOAD` and no library-path shim are needed: `python main.py` and `pytest tests/ -q` run
as is after activation. Its predecessor ran on miniconda's Python and needed both, because conda's
own libraries were loaded in place of the system's (checked 2026-12-22 by loading libmpv in a clean
environment and by `objdump -T`):
- conda's `libstdc++.so.6` lacks the GLIBCXX version `/lib64/libopenal.so.1` needs, so `import mpv`
  failed without `LD_PRELOAD=/usr/lib64/libstdc++.so.6`;
- conda's `libncursesw.so.6` has no `_nc_curscr@NCURSES6_TINFO_5.7.20081102`, which libmpv's
  `libcaca.so.0` imports; the system's `libtinfo.so.6` exports it. This was earlier documented here
  as a broken *system* package pair, which it never was; the venv's `lib/stub/libcaca.so.0` shim
  only papered over conda's copy;
- conda's SQLite 3.51.0 has a WAL lock-order deadlock (fixed in 3.51.2): one thread opening a
  connection while another closes one froze the app at launch about once in six real-app test runs.

If `import mpv` ever fails again, note that `player.py`'s top-level `try/except` masks the real
`OSError` behind a generic "❌ libmpv not found": read the actual exception before assuming the
library is missing. The old venv, kept for rollback, was deleted on 2026-12-30. The shipped
build's SQLite version is a separate pre-release check in TODO.md.

To launch the app in the background and capture output without leaving stray processes:
```bash
source fabulorenv/bin/activate
python main.py > /tmp/fabulor_run.log 2>&1 &
# ... test, then:
kill %1   # or: pkill -f "python main.py" — but check `ps aux` first if an `entr` dev-loop is also running
```

---

## Critical Architecture Rules

These rules exist because violating them caused real bugs. The reasoning is documented in
SESSION.md. They are not arbitrary constraints — they are load-bearing until proven otherwise
in a specific context.

If you believe the cleanest solution requires crossing one of them, stop and explain why before
proceeding. Don't route around them silently. The bar for crossing one is: you've identified a
specific reason the rule doesn't apply in this case, not just that it would be simpler to ignore it.

This section was reorganized 2026-07-13 to group rules that share one underlying fact under a
single statement of that fact, instead of re-explaining the same fact in each rule's own
paragraph. No rule, constant, date, commit hash, or piece of reasoning was removed in that pass —
only repeated explanations were consolidated. A rule with multiple consequences lists them as
bullets beneath the shared fact.

A second consolidation pass ran 2026-08-13 (`3ffa8f3`, `1957430`, `9d54592`), same method and same
non-destructive constraint: seven headings became two shared-fact sections — the Themes tab's hover
machinery vs. the blur grab's synthetic events (four consequences) and keyboard focus ownership
(five consequences) — and five rules had investigation narrative trimmed to the mechanism, the fix,
and the generalization, with the trail cited to NOTES.md rather than retold. Every measurement,
constant, commit hash, pinned test, probe contract and design-doc pointer was verified still
present by grep afterward.

**Two corrections that pass made, both of which would have caused a wrong action if left:**
(1) the `[SWATCH-LEAVE-SUSPECT]` probe was documented — here and in `theme_manager.py` — as
`grep -c` **must be 0**, on a premise that was falsified live on 2026-08-03 and answered by
`17d46e2` upgrading the branch from detect-only to detect-and-correct; a non-zero count is now
expected and handled, so the old contract would have read normal operation as a premise violation.
(2) The hover-preview rule carried two generations of measurement for the same cost, 2026-08-01 and
2026-08-02, with only reading order to say which was current; the superseded figures are gone.

Net line change across the pass was roughly zero. That is the honest result and worth recording:
these clusters overlapped in **cross-references** (each rule re-deriving its relationship to its
siblings) far more than in restated mechanism, and stating a relationship once, explicitly, costs
about what removing the scattered restatements saves. The gain is single-sourcing — one home per
fact, one heading per causal root — not size. A future density pass should expect the same and
judge itself on duplication removed, not lines saved.

---

### The user sees the rendered pixels. You do not. When they say something is visually off, that is ground truth — your calculation is what's wrong.
On any visual/layout/pixel matter, the user's eyes are authoritative and your arithmetic is not.
When a live observation (a screenshot, a measurement like "W: 282", "it's 4px off", "move it right")
disagrees with your computed values, **the computation is the suspect, not the observation.** Do NOT
re-derive, re-measure with a script, or re-question the user to defend your numbers — offscreen
harnesses use default styles/sizes and silently diverge from the real rendered app (e.g. the
scrollbar is 8px via QSS, not the 14px Qt default; assumed widths are wrong). When the user says
"nudge it Npx" or "it ends here," just make that change and let them verify live. Asking them to
reconcile your math against what they can plainly see is not rigor — it wastes their time and
erodes trust. Take the visual correction at face value, apply it, move on. (Added 2026-07-06 after
exactly this failure: clinging to a wrong SCROLLBAR_EXTENT/window-width calculation and repeatedly
questioning the user instead of applying a simple 4px nudge they'd already measured and mocked up.)

Four later rules are direct consequences of this same lesson, each applied to a widget class or Qt
API where a plausible-looking computed/headless result kept diverging from what the live app
actually showed — see, further below: "DO NOT verify a settings-panel/tab visual layout bug with
headless test scripts alone"; "DO NOT trust `QComboBox` popup pseudo-state QSS ... on this app's
target desktop"; "DO NOT rely on `WA_PaintUnclipped` ... and DO NOT pin a widget's width with
`setFixedWidth` inside a `QGridLayout`/stretch column" (a live geometry probe reports the intended
geometry for a child that is in fact being clipped — only a screenshot catches it); and "DO NOT
assume a text label's horizontal position is 'the box's position' without checking its alignment"
(a single test string can hide the bug entirely).

---

### When the user says a specific claim is wrong, retract it explicitly before doing anything else — restate the new belief AND name what it invalidates.
"You're right" is not itself a retraction. Saying it and then moving straight to the next diagnostic
step, while quietly still treating the corrected claim as true in later reasoning, is worse than
never having said it — it reads as agreement while nothing actually changed. The required pattern
when the user flags a claim (a conclusion, a "this data is clean," a "the grab looks fine") as
wrong: (1) state plainly what you now believe instead, (2) name the specific prior claim it
replaces, (3) check every subsequent step or conclusion already taken that depended on the
now-dead claim, and flag which of those are also now unsupported — don't let them silently survive
into the next round of reasoning. If you can't tell whether a downstream step depended on the
retracted claim, say so and check before reusing that step's output.

This mirrors the rule above (the user's eyes are ground truth on rendered pixels) but is broader:
this rule applies to any factual/diagnostic claim the user corrects — not just visual layout — and
specifically targets the failure mode where "you're right" gets said but the retraction never
actually propagates. (Added 2026-07-19 after exactly this failure during the transport-bar blur
investigation: a raw-grab screenshot was called "completely fine, no corruption" — the user
immediately said the grab was wrong, evidence right in front of both of us. "You're right" was
said, but three more diagnostic rounds — an alpha-padding fix, a bounding-rect-size test, a
dirty-tracking-disabled test — were then built on top of the same unretracted "grab is clean"
premise, producing a conclusion of "clean in isolated testing, broken live — unexplained" that was
actually just the original wrong claim never having been corrected.)

---

### DO NOT modify, refactor, or touch any code related to MPV initialization under any circumstances.
This includes the `_ensure_mpv()` method, the `load_book()` method's MPV init block, the
`locale.setlocale(locale.LC_NUMERIC, "C")` call, and all MPV constructor arguments (`vo`, `ao`,
`vid`, `ytdl`, `keep_open`, `audio_client_name`). This code resolves a hard-won, non-obvious bug
involving libcaca, libtinfo, and Qt's locale reset on Wayland/openSUSE. Any "improvement,"
"cleanup," or "fix" to this block will break the app. If you think something in this block needs
changing, say so explicitly and wait for confirmation before touching it.

`audio_client_name='fabulor'` (added 2026-06-26) sets mpv's `--audio-client-name`, which maps to the PulseAudio/PipeWire sink-input `application.name` property. Without it, mpv's `ao='pulse'` stream gets an unstable name (`mpv` or PID-derived), so `module-stream-restore` can't reliably remember a per-app volume across launches — symptom: openSUSE/PulseAudio resets the app's OS-level volume to some stale value (e.g. 5%) on every load, independent of the in-app volume which is correctly persisted. This does NOT fix an already-poisoned stream-restore entry — that must be cleared once via `pavucontrol` or the PipeWire/Pulse stream-restore DB; this just makes the restore key stable going forward.

### DO NOT use `self.player.chapter` to derive which chapter the UI should display
It looks like the obvious choice but it is wrong — mpv updates the chapter property asynchronously and it will be ahead of or behind time_pos after any seek. Always derive the current chapter by walking `self.player.chapter_list` and finding the last entry whose `time <= pos + _CHAPTER_WALK_TOLERANCE`. As of Session 3 (2026-06-13) that tolerance is 0.5 (was 0.35); it must exceed mpv's measured ~0.37s PAUSED-seek undershoot, else a paused Next/Prev resolves the chapter just left and the chapter slider sticks. (The old "~0.25s short of nominal" rationale was disproven by measurement: mpv overshoots ~0.09s while playing and undershoots ~0.37s while paused.) This rule applies everywhere in `_sync_chapter_ui` and any future method that maps a playback position to a chapter index. **Confirmed violated a third time, 2026-09-16: `Player.apply_smart_rewind`'s chapter-boundary clamp read `self.chapter` (native mpv property for non-VT, tolerance-less walk for VT) instead of the standard `chapter_list` + `_CHAPTER_WALK_TOLERANCE` walk every other chapter-position site uses** — harmless most of the time since the clamp only matters near a boundary, but exactly the class of position this rule is about. Fixed to walk `chapter_list` like `previous_chapter`/`next_chapter`/`activate_chapter_index`/`seek_within_chapter` all already do. See `tests/test_smart_rewind.py` for the regression net (a fake mpv `instance` drives `apply_smart_rewind` directly, no QApplication).

### Smart rewind must be reset per book, not carried across a book switch
`Player.apply_smart_rewind` needs a pause timestamp (`MainWindow._last_pause_timestamp`) to know how long playback sat paused. That timestamp lives on `MainWindow`, not `Player`, so `Player.load_book`'s per-book state reset (VT/chapter/seek fields — see its own block of `self._foo = None` assignments) never touches it. Found live 2026-09-16: pausing one book long enough to arm the wait threshold, then switching to a DIFFERENT book before resuming, applied the rewind to the new book's first resume — rewinding by an amount computed from the old book's pause duration, against the new book's (unrelated) chapter boundaries. Fixed by clearing `_last_pause_timestamp = None` at every point that tears down or replaces the current book: `_on_book_selected_from_library` (book switch), the EOF-restart branch of `toggle_play_pause` (reloads the same book at position 0 — a stale timestamp from an earlier pause/resume cycle must not apply to the fresh restart either), and `_on_book_removed` (defensive — the book the pause was armed against no longer exists). The existing clear on a *consumed* rewind (`toggle_play_pause`'s resume branch, `_last_pause_timestamp = None` after `apply_smart_rewind` returns `True`) was already correct and is unchanged; the gap was every *other* path that ends a book's lifecycle without ever consuming the pending rewind. **Both this fix and the chapter-confinement fix above were live-verified 2026-09-16**: no cross-book leak, and a same-book rewind near a chapter start now correctly clamps to that chapter's own 0:00 instead of drifting into the previous chapter.

**Known, separate, pre-existing issue surfaced during this live testing — not a smart-rewind bug, nothing actioned:** landing exactly at a chapter's nominal start (whether via smart rewind's clamp, or via the `|<`/Prev button, which lands on the same boundary through `_chapter_seek_offset()`) can clip the first fraction of a second of narration (e.g. "apter two" instead of "Chapter two"). Reproduces identically via Prev with smart rewind never in the picture, so it belongs to the existing mpv seek-landing drift the `_CHAPTER_WALK_TOLERANCE`/`_EMBEDDED_CHAPTER_SEEK_OFFSET`/`_PAUSED_SEEK_UNDERSHOOT_COMP`/`_CHAPTER_BOUNDARY_EPSILON` constants already compensate for (see the "Chapter-seek constants" section under Player — playback behaviors), not to the chapter-confinement logic added here. No further action taken. **Filed under TODO.md's "Seek-landing precision at chapter boundaries" group** (a dedicated summary-index heading, added 2026-09-16 specifically to collect this sighting alongside every other scattered symptom of the same underlying mpv imprecision — the elapsed-label offset, the load-time retrace, the backward-seek flicker, the notch-click residual clip, and the canonical `_PAUSED_SEEK_UNDERSHOOT_COMP` entry with its reverted 2026-07-14 fix attempt). Also see `SEEK_CONSTANTS.md` for the constant-interaction map. Pryme's own decision: pick this whole cluster up as one dedicated investigation, not fixed symptom-by-symptom — do not start a narrow fix for just this sighting.

### Undo must anchor to a seek spree's start, not to whichever seek happens to individually qualify
Reported live 2026-09-16, separate from smart rewind: sitting in a short (e.g. 40s) chapter, pressing Next repeatedly through several chapters (some short, some long), then Undo, landed on the first LONG chapter's start rather than the position before the short chapter was ever left.

Root cause: every seek-driven call site (`handle_next`/`handle_prev`, chapter-list click, slider release/right-click, chapter-slider release) gated its OWN call to `Player.save_seek_position` on whether THAT SINGLE seek's displacement exceeded a threshold (`60 * speed` seconds — the "don't bother showing undo for a trivial skip" heuristic). A spree of small seeks — e.g. Next through a 40s chapter, whose own displacement never crosses 60s — could clear the threshold in aggregate while no single press ever qualified individually. Because the gate lived at the CALLER and skipped calling `save_seek_position` entirely when it failed, the coalescing anchor (`_undo_pos`) was never captured on the first (non-qualifying) press. Whichever LATER press finally cleared 60s then captured ITS OWN `old_pos` as the anchor — a mid-spree position (the start of the first *long* chapter), not the position before the spree began (the start of the short chapter). `save_seek_position`'s own coalescing window (repeated close-together calls keep the *first* `old_pos`, only resetting once `duration_limit` elapses with no activity) was correct and untouched — the bug was that the gate upstream of it sometimes prevented it from ever being called at all.

Fixed by moving the distance decision INTO `save_seek_position` itself (`player.py`), which is the only place with access to the already-coalesced anchor: `save_seek_position(old_pos, new_pos, duration_limit, threshold)` now captures the anchor UNCONDITIONALLY on every call within a live coalescing spree (whether or not `threshold` is cleared), and only the return value (whether to show the overlay) is gated on `abs(new_pos - _undo_pos) > threshold` — CUMULATIVE distance from the live anchor, never the single call's own displacement. Every call site in `app.py` now calls `MainWindow._trigger_undo(old_pos, new_pos, threshold=...)` unconditionally (no caller-side distance gate) — `_trigger_undo` defaults `threshold` to `60 * speed`, the standard gate. **Silently arming `_undo_pos` without showing the overlay is safe**: `undo_seek()` is reachable only via the overlay button or the `u` shortcut (itself gated on `undo_overlay.isVisible()` — see `_undo_shortcut`), both of which require the overlay to have actually shown at some point, so a quietly-armed anchor can never be acted on before it either graduates to a shown overlay or the coalescing window (default 3s) expires and resets. See `tests/test_undo_position.py` for the regression net (pure logic, no mpv/QApplication). **Live-verified 2026-09-16**: Next through a short chapter into a longer one, then Undo, correctly returns to the position before the spree began.

**Correction, same day:** the paragraph above originally claimed the long-skip buttons, `|<`-to-restart, and the chapter-slider wheel "never had a distance gate before and must not gain one" (`threshold=0.0` at those three sites). That claim did not survive contact with further live testing and has been retracted, not left standing — see the two rules directly below for what actually shipped and why the original claim was wrong.

### DO NOT trust the pre-computed seek target for Undo's distance check — read the position back after seek_async
Found live 2026-09-16, immediately after the fix above shipped: the long-skip buttons (`handle_rewind`/`handle_forward` with `long_skip=True`) and `|<`-to-restart (`_on_prev_right_click`) used `threshold=0.0` (always show Undo), on the assumption that a long skip or restart-to-0 is inherently a big, deliberate jump worth remembering. That assumption breaks at both ends of the book: a forward long-skip within 2s of EOF is silently refused in full by `seek_async`'s near-EOF guard (see "DO NOT seek to a position within 2 seconds of a file's duration") — nothing moves, but Undo showed anyway, for a jump that never happened; and a backward long-skip or restart-to-0 already near the start of the book lands a real but trivial, undo-unworthy seek (e.g. right-clicking `|<` while already sitting at 0:00).

Fixed by giving all three sites the same standard `60 * speed` distance gate every other seek-driven call site uses (dropping `threshold=0.0`), but — critically — measured against the position **actually reached**, not the pre-computed target: `self.player.time_pos` is read back immediately after `seek_async` returns and used as `new_pos` in the `_trigger_undo` call. This works because `time_pos` only updates (`_seek_target`/`_logical_pos` get set) when `seek_async` genuinely issues a seek — every one of its early-return no-op paths (near-EOF, VT past-file-end, missing-file abandon) leaves those fields untouched, so `time_pos` still reads the pre-seek value in exactly the cases where nothing moved. Using the requested target instead of the actual result would have "fixed" the near-start case (small real displacement, correctly gated) while leaving the near-EOF case broken (large *requested* displacement even though the *actual* displacement was zero). This is the same shape as the seek-state architecture's broader "derive intent/result from what actually happened, not from what was requested or inferred" principle documented throughout this file's Player rules — see `_on_chapter_list_selected`, which already read `self.player.time_pos` post-seek rather than the pre-computed target, for the pattern this generalizes from three sites to five.

### The chapter-slider wheel's coalescing timestamp guard was never a substitute for a distance gate on Undo
Found live 2026-09-16, same session: scrolling the chapter progress slider (a fine intra-chapter scrub — `skip = max(10.0, chap_dur * 0.10)`, e.g. ~24s for a 4m04s chapter, as little as 10s for anything shorter) showed Undo on every single tick, `threshold=0.0`. The commit that introduced this (`a3b74ac`, 2026-05-30) reasoned that `save_seek_position`'s existing timestamp/coalescing guard would "prevent spam during rapid scrolling" — this conflated two different things the guard does NOT do together: the coalescing window keeps the *anchor* (`_undo_pos`) stable across rapid calls, but before today's fix (see the rule above) it never gated whether the overlay itself got shown — that was `save_seek_position`'s unconditional `return True`, later `_trigger_undo`'s caller-side `threshold=0.0`. So every tick, however small, re-showed/re-armed the overlay's auto-hide timer, which reads as "Undo won't stop popping up for a trivial nudge."

Fixed the same way as the rule above: standard `60 * speed` gate (dropped `threshold=0.0`), `_trigger_undo` moved to AFTER `seek_async` and given the read-back `self.player.time_pos` instead of the pre-computed, boundary-clamped `new_pos` — this site clamps to the whole book's duration too, so it has the identical near-EOF silent-refusal risk the rule above describes. Because this is a genuine coalescing spree (rapid ticks well within the 3s window), the fix means individual ticks correctly stay quiet unless the CUMULATIVE scroll distance from the spree's start crosses 60s, or a single large step does — same anchoring behavior as "Undo must anchor to a seek spree's start" above, applied to a third input modality (wheel) alongside button-clicks and chapter-nav. Live-verified 2026-09-16 by Pryme against both a short chapter and a real deliberate scrub.

### Regular skip (`</>` buttons, Left/Right keys) participates in the same Undo distance gate as every other seek input
Added 2026-09-16, same session, on Pryme's own initiative after the wheel-scrub fix above shipped: "Should we have something similar for regular skips (multiple clicks or long clicks on `>`/`<` buttons, and multiple presses and long presses on right or left arrow keys) to trigger Undo option when 1 minute is passed in either direction?" `handle_rewind`/`handle_forward` previously called `_trigger_undo` ONLY when `long_skip=True` — a regular-skip tap (default `skip_duration` 10s) never armed or showed Undo at all, no matter how many times it was pressed or how long the button/key was held. Both the `</>` buttons (`setAutoRepeat(True)`, 150ms interval after a 500ms delay) and Left/Right (`Action.SEEK_BACK`/`SEEK_FORWARD`, `allow_autorepeat=True`) can accumulate well past 60s in a few seconds of holding.

Fixed by calling `_trigger_undo` unconditionally in both methods (removing the `if long_skip:` gate), same standard `60 * speed` threshold and read-back `time_pos` pattern as the two rules above. No special-casing was needed for "a single tap should stay silent" — that already falls out of the existing mechanism for free: a lone tap's displacement (10s default) is under the 60s gate on its own, so it's silent; a spree of taps or a held key/button accumulates via `save_seek_position`'s coalescing anchor exactly like the wheel scrub, and earns Undo once cumulative distance crosses 60s. `Action.LONG_SKIP_BACK`/`LONG_SKIP_FORWARD` (Shift+Left/Shift+Right, via `_nudge_long_skip`) already routed through the same `handle_rewind`/`handle_forward` with `long_skip=True`, so both the boundary-no-op fix and this fix cover keyboard long-skip with no separate change. Commit `df1923e`. Live-verified by Pryme. This is the fourth and final input modality to gain the gate this session — Next/Prev, long-skip/restart, chapter-slider wheel, and now regular skip taps/holds all share one mechanism.

### DO NOT connect `_on_file_ready` to the `file_loaded` signal — it must only connect to `book_ready`
`book_ready` fires once per book (before any file for VT books; after file-loaded for non-VT). `file_loaded` fires on every mpv file-loaded event including VT file switches mid-book. If `_on_file_ready` runs on every file switch, it triggers position restore, which triggers another file switch, causing a quadruple-advance feedback loop. This was the root cause of two reverted stage 3 implementations.

**book_ready invariant:** For VT books, `book_ready` is emitted from `ungate_play` or `_on_playlist_resolved` (before any file loads, while VT state is ready). `_on_file_loaded` never emits `book_ready` for VT books — it emits `file_switched` instead. For non-VT books (M4B, single-file), `_on_file_loaded` is the only emitter of `book_ready`. These two paths are mutually exclusive and must never converge.

**Book-switch state machine (`book_switch.py`, `self._switch: BookSwitchState`):** The switch-specific transition flags live on one object, not as loose `MainWindow` attributes. `phase` (`IDLE`/`LOADING`/`RESTORING`) is *derived* from the sub-flags, so there is no fragile terminal transition. Flag mapping (old attr → SM): `_mpv_ready` → `in_deadzone` (inverted; set by `begin()` at selection, cleared by `library_revealed()` in `panels._on_library_hidden`); `_pre_switch_slider_value` → `flow_pending_progress` + `take_progress_target()`; `_pre_switch_chap_slider_value` → `flow_pending_chapter` + `take_chapter_target()`; `_chaps_dur_retried`/`_file_ready_deferred`/`_chaps_deferred` → same-named SM members. The SM owns ONLY switch-specific state. The **orthogonal** guards — `player._is_seeking`/`_seek_target`, the slider-drag flags, `_flow_anim` running state, `mp3_seek_reload_pending` — stay separate and the SM composes with them (e.g. `_sync_progress_sliders` reads `not is_seeking and not slider_animating and not self._switch.flow_pending_progress`). Do NOT fold those into the SM: they fire for chapter nav / manual seeks / theme color animations and are the fixes for the rules below. **Two ways to end the deadzone (2026-11-09):** a Library click ends it in `_on_library_hidden`; Book Detail's play button (Stats/Tags context, `MainWindow._on_book_play_requested`) has no Library slide, so it sets `waits_for_panels` and `_on_panels_cleared_for_switch` (queued via `call_when_panels_settled`) does the same four duties — `library_revealed()`, `ungate_play()`, the deferred drain or the pending cover theme. `_on_file_ready`/`_on_file_loaded_populate_chapters` defer on `library_panel._is_animating OR waits_for_panels`. A new load path that isn't a Library click must route through `_on_book_play_requested`'s shape, or playback stays gated and the deadzone (position saving) never ends. Known gap: no stale-book guard on rapid switching (the SM is the natural home for a future `generation` counter, deliberately not added). **Consume-once constraint:** `take_progress_target()`/`take_chapter_target()` are consuming reads — each captured value can be read exactly once, which is what flips `flow_pending_*` to False and tears the switch down. A future fix that needs to *inspect* a pre-value without consuming it must add a non-consuming peek property; do NOT read-then-restore via `take()`, and do NOT make a guard depend on `take()`'s side effect.

### DO NOT restore the `_seek_target is None` branch in `_on_time_pos_change`
The original `if self._seek_target is None or abs(...) < 1.0` condition caused a race: `load_book` sets `_is_seeking=True` with `_seek_target=None`; the first `time_pos=0` from the new file cleared `_is_seeking=False` immediately; `_sync_progress_sliders` (which guards on `not is_seeking`) was then unblocked before `_on_file_ready` ran, and the 200ms timer wrote 0 to the slider. The fix: only clear `_is_seeking` when `_seek_target is not None` AND position is within 1.0s. `load_book` also now resets `_seek_target = None` (alongside `_cached_time_pos` and `_cached_duration`) to clear any stale target from an interrupted seek on the previous book. `_restore_position` explicitly clears `is_seeking=False` for the no-progress case (where no `seek_async` is called and `_seek_target` stays None), so the slider can update during normal playback. Do NOT add the asymmetric-clear back — it was the root cause of the "0% flash before the flow animation" bug.

### DO NOT store `_seek_target` in LOCAL coordinate space (it must be GLOBAL)
The settle in `_on_time_pos_change` is `abs((value + _file_offset) − _seek_target) < 1.0` — `_seek_target` is compared against the GLOBAL position, so it MUST be global. The VT cross-file follow-up seek in `_on_file_loaded` previously stored `_seek_target = pending` (a LOCAL offset into the just-loaded file); for any file past the first, `abs(global − local) ≈ cumulative_start` never fell below 1.0, so `is_seeking` stuck True forever → permanent chapter-UI freeze (FIXED 2026-06-15, `29b266c`). Correct form there: `_seek_target = pending + target_file['cumulative_start']` (use the timeline entry, self-consistent with `_current_vt_index`, not the bare `_file_offset` field); the mpv `command_async('seek', pending, ...)` stays LOCAL. The `[VT-DESYNC]` tripwire in `_on_file_loaded` guards the assumption that VT loads are serialized (verified — see NOTES).

This is the GLOBAL/local coordinate convention `_logical_pos` (added 2026-07-13, see the
"`Player.time_pos` returns `_logical_pos`" rule further below) also follows — always GLOBAL,
matching `_seek_target`'s convention.

### DO NOT set `is_seeking = True` outside of `seek_async` / a path that also sets `_seek_target`
`is_seeking` and `_seek_target` are cleared together by the settle (`...and _seek_target is not None`), so any path that sets `is_seeking = True` WITHOUT a matching `_seek_target` strands the flag → settle can never clear it → permanent freeze. This bit twice: the chapter-list-click native path (fixed) and `handle_prev`/`handle_next`/`_on_prev_right_click` setting `is_seeking = True` unconditionally after a nav call that no-ops at the chapter[0]/last-chapter boundary (FIXED 2026-06-15, `29b266c`). Rule: let `seek_async` own `is_seeking` — it sets both together, and ONLY when it actually seeks. Do not re-add app-level `is_seeking = True` to nav handlers.

### DO NOT infer "was this a seek?" from `is_seeking`'s timing — set a plain flag at the seek SOURCE instead
Any consumer outside `player.py` that needs to know whether a navigation action (not just whether one is *currently in flight*) caused some later observable change must NOT try to sample or poll `player.is_seeking` for that purpose — `_on_time_pos_change` clears `_is_seeking` *before* running its own chapter walk/emit in the same call, so a queued, cross-thread signal delivered after that point can already read `is_seeking == False` for a transition that genuinely was seek-driven. A polling latch (setting a flag whenever a 200ms UI-timer tick happens to observe `is_seeking == True`) does not fix this — a seek on a local file can fully settle (`True`→`False`) within a single 200ms polling gap, so the poll can miss it entirely. The correct pattern is a plain public flag set unconditionally as the FIRST statement of `seek_async` itself (e.g. `Player.user_seek_pending`) — the one confirmed choke point every navigation action routes through (Next/Prev, chapter-list click, slider drag/wheel, skip buttons, every keyboard shortcut; verified via direct trace, no bypass anywhere) — read and cleared by the consumer. This must be consumed on *every* relevant event the consumer sees, not only the specific transition it cares about (e.g. a seek landing ON a boundary, or staying entirely within the same segment and never producing the event the consumer is watching for) — an uncleared flag survives to falsely tag the next, unrelated event. See `SleepTimerPanel`'s end-of-chapter mode (`ui/sleep_timer.py`) for the reference implementation: `Player.user_seek_pending`, consumed in `_on_chapter_changed` on every call past its mode guard (not just a forward crossing) plus a settle-detection fallback in `update_timer_state` for the same-chapter-seek case. Three earlier attempts at this exact problem (a chapter-index distance heuristic, a bare `is_seeking` poll, and a re-derived-index gate layered on that poll) were each shipped without being checked against a trace and each failed live — full failure trail in NOTES.md, 2026-08-10.

**This is the reference case for a family of rules sharing one fact: intent must be recorded by a
flag set at the source, never inferred from timing or statement ordering.** The others are
`Player.sleep_fired` (`_advance_or_finish`'s unpause must not clear a pause it didn't set), the
per-tick shared-widget emit rule, and the `emit()`/`.show()` same-call-stack rule — all below. Qt
gives no paint or event-loop return between two synchronous statements, and no cross-thread signal
guarantees the flag it would have inferred from is still set by the time it is read.

### Automated tests exist (`tests/`, pytest, dev-only)
`_on_time_pos_change`/seek-state is a near-pure state machine (no mpv, no QApplication). The full suite is `source fabulorenv/bin/activate && pytest tests/ -q`; when to run it is below. Keep green on any seek-path change — these encode the `is_seeking`/`_seek_target` invariants whose violations caused repeated freezes/regressions. pytest is in `requirements-dev.txt` (NOT runtime `requirements.txt`).

**Which tests to run, and when (Pryme, 2026-12-30):**
- **Each pass:** only the individual tests that exercise the changed behavior, real-window ones
  (`tests/test_realapp_*.py`) included: name them (`file.py::test_name`), don't run whole files.
- **Before a merge:** the full suite once, on the final commit. Whole files wait for that run too.
- **Changes to seek or position handling, the database or the scanner:** the full suite in that pass too.
- **Report** which tests ran and how long they took.

**Tests never touch the real config (2026-10-30).** An autouse fixture in `tests/conftest.py` binds
`fabulor.config.QSettings` to a `tmp_path` INI file for every test. Do NOT isolate a new test with
`QSettings.setDefaultFormat(IniFormat)` + `setPath`: `Config` builds `QSettings("Fabulor",
"Fabulor")`, which always uses NativeFormat, so that pattern isolates nothing. One test that used it
wrote `library_view_mode=List` into `~/.config/Fabulor/Fabulor.conf` on every full run, which read
live as the Library switching to List view by itself.

### Seek/position tracking — VT+Undo is the known-fragile zone
Any change to how `time_pos`, `_seek_target`, `_cached_time_pos`, or a seek-settle boundary is computed or read must be live-verified against VT (multi-file) books and Undo before being considered done — not as a general precaution, but because this specific combination has broken four independent times, and been successfully fixed a fifth touch (with a sixth, additive touch closing a consequence the fifth touch exposed) after understanding exactly why the first three attempts at that fifth fix's own mechanism had failed:

- **2026-06-06:** `seek_settled` signal attempt — reverted. Broke slider/fill desync, undo, notch reanimation, VT slider corruption, chapterless-book snaps. Root cause on record: "the 200ms timer is the silent antagonist — it fires regardless of load state and requires guards that have a one-tick gap."
- **2026-06-06:** `file_switched`-deferral attempt — reverted. Broke undo (VT slider stuck after undo).
- **2026-06-15 (`b6a4023`):** backward-jump rejection heuristic (`_STALE_BACKWARD_TOLERANCE`) — verified clean via instrumentation (32/32 known artifacts correctly classified, zero false positives) — shipped, then reverted. Broke VT backward-seek, the play/pause icon, and chapter[1]→[0] click. No mechanism-level cause was ever diagnosed — the record stops at "regressed X/Y/Z."
- **2026-07-13 (drift-fix branch, untracked):** narrowing `_on_vt_file_switched`'s unconditional `is_seeking` clear on `_seek_target is None` — tried twice, reverted both times, trading a data-loss clobber for a permanent UI freeze. **Both attempts were tested exclusively against a seek structurally incapable of ever landing** (the VT-restore-on-load `book_ready`-before-`play()` race, a separate bug fixed later the same session), so the freeze was that bug's inevitable consequence, not evidence against the guard. The same guard was safely re-attempted and shipped once the seek under test could actually land — see the 2026-07-13 FIXED entry below. **Do not treat "reverted twice" alone as a permanent verdict on a guard — check what the seek under test was actually capable of doing first.**

The load-bearing lesson is not any one of these bugs — it's that clean instrumentation data has already been proven insufficient evidence of safety on this exact bug class. A heuristic or new tracking field can score perfectly against captured samples and still break something live, for reasons that may never be diagnosed. Do not treat a green instrumentation run as a stopping point before live testing; do not treat a clean live pass on the presenting symptom (e.g. drift, slider bounce) as sufficient without separately checking VT playback, VT cross-file seeking, and Undo. The 2026-07-13 fix below is the one case in this zone where a reverted approach was later shown, with real evidence rather than a hopeful reinterpretation, to have failed for a reason that no longer applied — this is the exception that proves the rule: it took a fully independent, checkable finding (a git-history + TODO.md audit of what the guard had actually been tested against) to justify re-trying it, not just "it feels different this time."

**Standing rule:** any seek/position-tracking change verifies VT+Undo FIRST, before verifying the symptom the change was meant to fix. If something regresses, stop and report rather than patching inline — patching around an undiagnosed regression in this zone has not worked before.

Full incident detail: NOTES.md entries dated 2026-06-06 (×2), 2026-06-15, and 2026-07-13 ("`_on_file_loaded`'s general... race — FIXED and live-verified"); commits `12dcf32`→`a506de9`, `4ae0783`/`92902cd`.

**Post-settle stale-backward-sample guard (787bfaa, 2026-08-12):** After
settle clears `_is_seeking`, `_post_settle_target` (LOCAL position, not
global) and `_post_settle_deadline` are armed. The suppression block in
`_on_time_pos_change` sits AFTER `_cached_time_pos` and `_logical_pos`
maintenance and BEFORE the chapter walk — this insertion point is not
arbitrary. Moving it earlier would drop `_cached_time_pos` updates on
suppressed samples (reproducing b6a4023's icon regression). Moving it later
or into the chapter-walk branch would require duplicating it across VT and
non-VT paths. The tolerance (0.05s) is tight by design — reference is the
exact settle position, not a magnitude estimate. Do not widen it.

See SEEK_CONSTANTS.md for the full interaction map between seek-related constants.

**`Player.time_pos` returns `_logical_pos` (the app's believed position), NOT raw mpv `_cached_time_pos` — and the two must stay decoupled** (added 2026-07-13 to fix compounding seek drift, `9521ee4`, live-verified — this change also fell under, and was verified against, the VT+Undo standing rule above). `time_pos`'s getter returns `_logical_pos` when set, falling back to the raw `_cached_time_pos` path only before the first sample of a book. `_logical_pos` is the fix for the drift class where `time_pos` was reading mpv's raw per-seek landing residual (the ~0.09/0.37s over/undershoot `_PAUSED_SEEK_UNDERSHOOT_COMP` compensates), so every subsequent seek computed its target from an imprecise base and residuals compounded (alternating scroll/skip crept to EOF). Load-bearing invariants:
- **`_logical_pos` is ALWAYS GLOBAL** (matches `_seek_target`'s convention — never add `_file_offset` to it). Never conflate with `_cached_time_pos`, which is FILE-LOCAL for VT. Do NOT couple a `_logical_pos` write to any `_cached_time_pos` write.
- **`_cached_time_pos` stays raw, unconditional, every sample** — untouched by this fix. It is the raw mirror the chapter-walk and settle-detection read, pinned by `tests/test_seek_state.py::test_cached_time_pos_tracks_every_sample`. The chapter-walk-and-emit block in `_on_time_pos_change` MUST keep reading raw `value`/`global_pos`, never `_logical_pos` — that is what keeps `_CHAPTER_WALK_TOLERANCE`/the seek epsilons calibrated against mpv's actual landing.
- **Lifecycle** (`_on_time_pos_change` maintenance block): set to the target at every `_seek_target` write site; adopted EXACTLY from `_seek_target` at settle (discarding the residual) with `_just_settled = True`; the first post-settle sample is SKIPPED (does not accumulate) so the discarded residual is not re-added; advanced by raw-sample delta during normal playback; resynced to raw on a delta above `_LOGICAL_POS_RESYNC_THRESHOLD` (2.5s, measured). Do NOT replace the `_just_settled` skip-one with a "reprime the baseline at settle" formulation — that was traced and found case-incompatible (same-file-paused vs. VT cross-file want opposite baselines; the reprime breaks whichever it isn't tuned for). Skip-one is the only case-agnostic fix.
- **FIXED (2026-07-13, later the same session):** the VT restore-on-load gap described above (this fix) plus a broader, pre-existing general race it surfaced were both fixed together. **VT restore-on-load**: `_restore_position` (`app.py`) no longer calls `seek_async` directly for a VT book's initial restore — it defers via `Player.defer_vt_restore`/`_vt_restore_pending`, and `_on_file_loaded`'s VT branch issues the real seek only once mpv has actually confirmed the file is loaded (not when `book_ready` fires, which is before `instance.play()` for VT books — see the book_ready invariant above). **The general race this surfaced**: `_on_file_loaded`'s pattern of issuing a seek then unconditionally emitting `file_switched` was found to be a pre-existing, general hazard — not specific to VT restore-on-load — that also intermittently corrupted state on ordinary manual VT cross-file seeks (wheel, arrow-key, seek/skip-button, slider-click, chapter-list-click), just rarely enough to not have surfaced before. Fixed via two required, paired changes: (1) `_on_vt_file_switched` (`app.py:1703`, gate at `app.py:1728`) now gates its clear on `self.player._seek_target is None` instead of clearing unconditionally — safe this time because, unlike the two 2026-07-13 reverted attempts above, it was tested against a seek proven capable of landing, not one that structurally never could; (2) `_on_end_file`'s ERROR branch (`player.py:708`, reset block at `player.py:727-734`) now also resets seek state when a seek was genuinely pending, closing a real, independently-discovered gap (a VT cross-file seek's target file failing to load previously left `is_seeking=True` stranded forever, with no settle and — once (1) landed — no recovery path either). Both required together; (1) alone would have introduced a new unrecoverable freeze for the ERROR case. Verified via two forced-condition harnesses (`tools/vt_restore_race_harness.py`, `tools/fs_race_harness.py`, both 100% pass) plus ~45 real live VT cross-file crossings across all six input methods and Undo, 0 real misses. Full mechanism, evidence, and verification detail in NOTES.md ("`_on_file_loaded`'s general... race — FIXED and live-verified", 2026-07-13).

### DO NOT let a VT cross-file seek reach `os.path.getsize` for a target file that may not exist — check `os.path.exists` first, never a try/except
`seek_async`'s VT same-file branch calls `os.path.getsize(target_file['file_path'])` as part of the MP3-stop-and-load size-threshold test, AFTER `is_seeking`/`_seek_target`/`_logical_pos` are already set. If the VT file is missing from disk (deleted/moved/renamed), `os.path.getsize` raises `FileNotFoundError` mid-seek, stranding those three fields with no settle ever able to arrive — Qt's own default uncaught-exception handling for Python slots prevents a full crash, but nothing recovers the stranded state (found live 2026-07-14, immediately after the Part 1 guard above landed — Part 1's guard removed what used to be an ACCIDENTAL self-healing path for this exact strand, since the pre-guard unconditional `_on_vt_file_switched` clear used to mask it). Fixed via `os.path.exists(target_file['file_path'])` checked BEFORE `os.path.getsize` is ever reached — a pre-check, not a try/except; a try/except would still let the exception get raised and unwind, just caught one frame closer, which is strictly weaker than never raising it at all. On a missing file, `Player._abandon_seek_missing_file()` resets `_is_seeking`/`_seek_target`/`_logical_pos`/`_last_raw_global`/`_just_settled` (the exact same field set the `_on_end_file` ERROR-path reset above uses — mirror that shape, don't reinvent it), emits `self.load_failed.emit("File missing.")`, and `seek_async` returns without issuing any seek command. `_on_load_failed` (`app.py`) routes `"File missing."` through the same `_mark_book_missing(self.current_file)` call the `"no audio files in folder"` reason already used — **this uses `is_missing`, NOT `is_excluded`** (a literal-but-wrong instruction during this fix's planning named `is_excluded`; using it would reintroduce the "ping-pong bug" the "Soft-delete flags" section documents — see that section for why `is_missing` is the only correct flag for a confirmed-gone file). `_mark_book_missing` → `_on_book_removed` was reused entirely as-is; neither was modified. Live-confirmed by the user against the real repro (deleted VT file, Doctor Zhivago): banner shows, book unloads, a manual rescan correctly revives the book with the still-missing files excluded. A second missing-file scenario the user tried produced a sequence they weren't fully certain of — flagged as open, not a confirmed bug; do not change this behavior without a clearer repro from the user. A richer design (a sticky banner offering "remove from library" vs. "rebuild/resync the VT timeline around the gap and keep playing") was explicitly deferred — see TODO.md. Full detail in NOTES.md ("VT missing-file exception strands seek state — FIXED and live-verified", 2026-07-14).

### `Player._vt_failed_at` is set only by a file that failed to open; healthy playback must never see it
From a multi-file book's file failing to open until one opens (added 2026-12-30). While it is set the position is
fixed, late samples are dropped, a seek into that file opens it, and Next/Previous count from it. Any new code
on the VT seek path that reads it must do exactly what it did before when it is None. New code that seeks within the
current VT file must check it: that file isn't open. Pinned by `tests/test_vt_failed_file.py` and the
`skip_*` walks in `tests/test_realapp_unreadable.py` (two of them healthy books).

### `Player._held_place` is set only for a saved place the book's files don't reach; mpv stands somewhere else
From a restore past the end of a cut (or too short reading) file until a seek that can land (added 2026-12-31).
While it is set, `time_pos` and `duration` are the held ones, so what is saved stays right. New code that reads
mpv's own position or end, or unpauses it, must check it first; `restore_unchecked` means the same question is still
open because mpv's length hasn't come. A restore that `seek_async` would refuse must never leave the book at 0:00:
the next save writes that over the place. Undo to such a place, or to a finished book's end, asks `seek_async` for
nothing either: it stands there again (`_left_place`, `_left_end`), and the window saves it. Pinned by `tests/test_place_out_of_reach.py` and
`tests/test_realapp_cut_files.py`.

### The hand-over of a multi-file book's restore is looked at and marked under `Player._restore_lock`
`defer_vt_restore` (main thread) and `_on_file_loaded` (mpv's thread) each look for the other's mark and leave their own if
there is none; the second one makes the seek (added 2026-12-31). Any code that reads one of `_vt_restore_pending` and
`_vt_file_loaded_awaiting_restore` to decide about the other does both in one hold of the lock, and calls `seek_async` outside it.
Without it both can find nothing: the book stays at 0:00, and that is saved. `_position_trusted` stays False while a restore
is owed. Pinned by `tests/test_vt_restore_race.py` and `tests/test_realapp_restore_and_hold.py`.

### A place asked for while a multi-file book's file opens is handed over under `Player._restore_lock` too
mpv drops a seek until the file is open, so `seek_async` leaves the newest place in `_pending_local_pos` and `_on_file_loaded` goes
there (added 2027-01-01). Each side does its whole part in one hold: `_on_file_loaded` takes the place, clears `_is_vt_file_switch`,
sets the target **and sends the seek**; `seek_async` sets the target and looks at `_is_vt_file_switch`. Split either one, and a skip that lands
in between is lost. A new way to open a file goes through `_begin_opening`; one that sets `_is_vt_file_switch` and never clears it freezes
every later skip. Nothing that waits for mpv inside the hold (`command_async` is fine). Pinned by `tests/test_skips_across_files.py`
and `tests/test_realapp_held_skips.py`.
The same goes for a long seek's reload of an MP3 (`_mp3_seek_reload_pending`): the newest place waits in `_reload_then`, a seek into another file
drops it. Pinned by `tests/test_undo_during_a_reload.py`.

### Whether a file's end is real is asked of `Player._sought`, never of the seek state
`_is_seeking`/`_seek_target` can say "landed" for a seek past a cut file's end: mpv 0.37 echoes the place asked for,
and a big file is loaded again (added 2026-12-31). So every place in a multi-file book that sets `_seek_target` for a
new seek sets `_sought` too, and only playback past it clears it (or a new book). Pinned by
`tests/test_place_out_of_reach.py` and `tests/test_realapp_cut_files.py`.

### DO NOT let `_advance_or_finish`'s unpause clear a pause it didn't set
`_advance_or_finish` (player.py, called only from `_on_pause_test`'s near-EOF probe and
`_on_end_file`'s `reason_int == 0` EOF branch — confirmed no other caller, no UI/user-driven path
reaches either) unconditionally cleared `instance.pause` after advancing to the next VT file. That
line exists to lift the pause `_on_pause_test` itself applied while probing near-EOF — it is "clear
the pause I put there," not "clear whatever pause exists." If an unrelated pause (e.g. the sleep
timer firing) lands within the same probe/advance window, it gets silently undone within tens of
milliseconds — confirmed live 2026-08-10: an end-of-chapter sleep timer whose anchor chapter happened
to end exactly at a VT file boundary paused correctly, then kept playing because the VT advance's own
unpause ran ~60ms later. Fixed via `Player.sleep_fired`, a plain public flag set by
`SleepTimerPanel.update_timer_state` at BOTH sleep-fire sites (timed and end-of-chapter — both have
the identical vulnerability) immediately before the pause is applied, cleared by
`disable_sleep_timer()`, and read by the unpause line: `if self.instance.pause and not
self.sleep_fired: self.instance.pause = False`. Same shape as `user_seek_pending` (see the rule
above) — a plain flag set at the moment intent is known, not inferred from timing. If any future
caller of `_advance_or_finish` needs the unpause to fire despite `sleep_fired`, that is new scope —
verify the caller doesn't already special-case sleep before assuming this guard needs weakening.

### DO NOT use `self.chapter = idx` for chapter navigation anywhere
Always navigate to a chapter by seeking to its boundary with a position-based walk of `chapter_list`, never by native `self.chapter = idx` assignment (mpv's native chapter assignment undershoots boundaries and causes drift). This applies in `chapter_list.py`, `player.py`, and anywhere else chapter navigation is triggered. The seek target is `nominal + _chapter_seek_offset()`, where `_chapter_seek_offset()` is mode-aware: `_EMBEDDED_CHAPTER_SEEK_OFFSET` (−0.09, cancels mpv's ~0.09s overshoot) for embedded M4B, `_CHAPTER_BOUNDARY_EPSILON` (+0.35) for VT/CUE.

**As of 2026-06-13 (Session 3 cont.), embedded-M4B chapter-LIST clicks NO LONGER use `self.chapter = idx`.** The old exception ("embedded clicks use native nav because mpv owns boundaries") was carved out (git `e243193`, 2026-05-17) because the *then-current* `seek_async + 0.35` drifted on embedded M4B. The Session-3 calibrated-offset model (−0.09) made that obsolete: embedded clicks now route through `Player.activate_chapter_index(idx)` → `seek_async`, same as Prev/Next and VT/CUE clicks. This was required to fix a freeze — native `self.chapter = idx` never set `_seek_target`, so the chapter-UI's `is_seeking` guard never cleared and the chapter slider/labels stayed frozen until a manual slider click. Do NOT restore the native-click path. The native `chapter` *setter* is now only reachable via the `chapter` property (unused for navigation); the native `chapter` *getter* is still read by `apply_smart_rewind` to clamp to chapter start — that read is valid (mpv updates its native chapter from playback position regardless of how the seek was issued).

### DO NOT restore any emit in `_on_chapter_change` — it is fully suppressed as of 2026-06-01
`_on_chapter_change` now contains only `return`. `_on_time_pos_change` drives `chapter_changed` universally for all book types (VT, CUE, embedded M4B) via position walk. The old `_is_seeking` guard on `_on_chapter_change` was insufficient: `_on_time_pos_change` clears `_is_seeking` first, so by the time `_on_chapter_change` fires the guard is already False — it emitted stale mpv native chapter values, causing snap-back on Prev/Next while paused. Do not add back any emit here.

### DO NOT open mpv's sound output without the watch or the output check, and never unpause while `Player.silent`
While WirePlumber is down, opening an output hangs mpv's core for 30 s, and every ordinary mpv call
then blocks behind it: the window freezes and can't even close. So while there is no output the book
stays open on mpv's own silent one (`ao=null`), paused, with real seeks (NOTES.md, 2026-12-30).
- **Check first** (`audio_output.check_output`, never on the main thread): `Player._start_book` for a
  load, `AudioRecovery` before going back to a lost output. "Can't check" (no `pactl`) is not "no
  output": a load then opens pulse as usual, but a lost output isn't reopened unless Play is pressed.
- **Any call that can open an output**, every cross-file seek included (another sample rate or
  channel count reopens it), calls `Player.watch_output_open` first, which frees mpv if it gets stuck.
  One watch per mpv: extend the running one, never start a second. (Not `_advance_or_finish`: it runs on
  mpv's thread, and a frozen book never reaches a file's end.) New property writes in `Player` that can
  run during a watch go through `_set_mpv`, not `self.instance.x = …`.
- **Never unpaused while silent**, or the book runs on unheard. Use the `pause` setter, which refuses;
  a direct `instance.pause = …` in `Player` must ask `_silent`. Play and Pause go through
  `MainWindow._set_wants_playing`, and a listening session starts only through `_start_listening`.
  A launch must never start sound by itself.
- **`is_seeking` doesn't say that a seek is done:** mpv names the target at once, then decodes its way there. Code that takes a standing position for a
  fault asks `Player.mpv_seeking` too, with a limit.
- **A seek made during the wait wins** over any position held from before. A position may be saved
  only while `Player.position_known`.
- **Once the banner has been shown, only the sound being back takes it down** (`_finish`), not Pause
  and not another message's end.
- `AudioRecovery` takes every book mpv dropped with `Player.AUDIO_OUTPUT_FAILED`; any other failure
  goes the usual way.

Pinned by `tests/test_audio_recovery.py`.

### DO NOT set `_virtual_timeline` for CUE books
CUE mode is indicated solely by `_chapter_list` being non-`None` with `_virtual_timeline` remaining `None`. Setting `_virtual_timeline` would activate VT file-switching machinery on a single-file book.

### DO NOT simplify `Player.terminate()`
It must store the instance reference, clear `self.instance`, call `terminate()`, then `wait_for_shutdown()`. Without `wait_for_shutdown()`, libmpv's internal threads outlive Qt's cleanup and crash in `avformat_close_input`. This was masked for an unknown period by a debug print. The sequence is intentional — do not reorder or remove steps.

---

### DO NOT seek to a position within 2 seconds of a file's duration
mpv hangs silently when seeked within ~2s of EOF — no error, no event, no recovery. Every `command_async('seek', ...)` or `loadfile start=X` call must be preceded by a guard that returns early if `duration - pos < 2.0`. Guards currently live in `seek_async` (player.py): VT same-file branch checks `target_file['duration'] - local_pos < 2.0`; non-VT branch checks `self._cached_duration - pos < 2.0`. The stop-and-load path has its own 5s buffer. If any new seek path is added, the buffer must be present.

---

### A design document you read yourself is not the same as the actual commit — re-derive a cited historical fix from its real diff before treating a summary of it as settled
The same 2026-08-08 investigation initially cited "the June carousel fix accepted the first-visit
cold-cache flash, per SESSION.md/NOTES.md" as grounds for treating the Stats Day-tab flash the same
way — before reading the actual commit (`b20a08e`) itself. The real diff shows something narrower and
different: `FinishedBookThumb.__init__` was restructured to check `_cover_cache` BEFORE ever
constructing or showing a placeholder, and `_on_cover_loaded` was fixed to write the load result INTO
`_cover_cache` (previously discarded) — together, these make a cache hit skip the placeholder
entirely and make every subsequent visit convergently warm, not "accept" anything. The prose summary
in SESSION.md ("First-visit cold-cache flash... is accepted") was accurate as written — about a
genuinely narrower residual case — but got silently widened into "the flash in general is an accepted
design tradeoff" over the course of the investigation, without re-checking the source. When a
historical fix is being cited as precedent for how to treat a current bug, read the actual commit
diff, not a remembered or restated summary of it — a summary can be locally correct and still mislead
about scope when reused for a different decision.

---

## Rule files: read the one for the area before changing it

Rules that belong to one area live in `.claude/rules/`, word for word as they stood here. They load
by themselves when a matching file is opened with the Read tool, or with a shell command that names
just that file. They do NOT load for a script edit, a recursive or multi-file grep, or a chained
command (tested 2026-12-28). **So before editing a file in an area, open its rule file with Read if
its text is not already in context.** After a compaction, open it again.

They are as binding as the rules above. A new rule for one area goes into its file, with its heading
added here; a rule that applies everywhere goes above. **A rule belongs with the file someone would
edit to break it, not with its topic.**

**Checking the rules is Claude's job.** Pryme can't be expected to notice a broken rule.

- **Before committing a code change**, list the files you changed and open every rule file whose paths
  match them, unless its full text is already in context. Check the diff against those rules. In your
  report, name the rule files you checked and any rule the change comes close to. Never skip this
  because an edit was small or made by a script.
- **When a bug turns out to come from breaking a written rule**, say so plainly in the report: which
  rule, and whether its file was loaded when the edit was made. Then fix the reason in the same
  branch: add the missing path if it wasn't loaded, or make the wording clearer if it was. Add a test
  that fails when the rule is broken, if one is possible.

**`.claude/rules/player-view.md`**: Main window player view and book switching. Loads with `app.py`, `book_switch.py`, `library_controller.py`, `session_recorder.py`, `ui/controls.py`, `ui/carousel.py`, `ui/ui_helpers.py`.

- DO NOT read `self.progress_slider.value()` (or any slider's `.value()`) in `_on_file_ready` to compute the "new position" for a switch animation
- DO NOT remove the animation-state guard in `_sync_progress_sliders` or `_sync_chapter_ui`
- DO NOT remove the `self._switch.flow_pending_chapter` guard from `_sync_chapter_ui`
- DO NOT remove either gate from `_update_chapter_label_from_index`
- DO NOT let `_do_fade_with_slider_animation` iterate `chapter_progress_slider` when `_chapter_ui_active` is False
- DO NOT restore `show_metadata=False` to `library_controller.apply_library_state`
- DO NOT set cursor or stylesheet on chapter widgets outside `_set_chapter_ui_active`
- DO NOT call `_set_chapter_ui_active(False)` unconditionally at book selection time
- DO NOT animate a UI count-up toward a target derived from a coarser/truncated value than what live tracking will show
- DO NOT replicate `apply_library_state(compute_library_state())` at a call site
- DO NOT suppress the theme `bg_image` by overriding `visual_area` — regenerate the stylesheet without it
- DO NOT revert `_update_cover_art_scaling` to reading `cover_art_label.height()` for `target_h`
- DO NOT call `session_recorder.close()` after nulling `_current_book` / `current_file`

**`.claude/rules/database.md`**: Database, scanner and session recording. Loads with `db.py`, `session_recorder.py`, `library/*.py`, `library_controller.py`, `ui/excluded_books.py`.

- The checkpoint `unlink` must always run synchronously, never deferred to a daemon write thread's `finally` — true on BOTH the close path and the recovery path
- Soft-delete flags on `books` (`is_deleted` / `is_excluded` / `is_missing`) — one shared fact, five consequences
- DO NOT swap `get_book_count()` and `get_visible_book_count()` — they serve different purposes
- Metadata-preservation guards in `upsert_book`/`upsert_books_batch`/`reparse_library` — one shared fact, three consequences
- Never leave an unsettled or skipped book to "the next pass"
- A file that couldn't be read says nothing about a known book: keep what is stored of it

**`.claude/rules/stats-data.md`**: Stats queries, streaks and the streak grid cache. Loads with `db.py`, `ui/stats_panel.py`.

- DO NOT join `book_events` directly into a query that aggregates `listening_sessions`
- DO NOT query `books.finished_at` for finished state — it is never written
- `get_streaks()` and `StreakGrid`'s cache must derive the longest run from the SAME listened-day set — one shared fact, two consequences
- DO NOT assume `streak_grid_cache` stays fresh for a long-running session — it needs its own rollover timer, not just a startup rebuild

**`.claude/rules/stats-panel.md`**: Stats panel: Timeline, streak counter, tassel, rows. Loads with `ui/stats_panel.py`.

- DO NOT fold `animate_conceal` duration logic into `HourlyHeatmap.animate_reveal`
- DO NOT give the label-cascade enter/exit `_label_local` the same opacity-window formula
- DO NOT keep the streak count-up's "previous shown" value in-memory only
- DO NOT let the Stats panel's Timeline slide-reopen skip the streak catch-up tick
- DO NOT trust a callee's busy/no-op guard to protect a caller's OWN side effects
- DO NOT let `TasselOverlay`'s hand cursor and clickable region diverge
- DO NOT pass raw DB rows directly to `StatsRowModel` or `FinishedBookThumb`

**`.claude/rules/covers-and-workers.md`**: Cover caches and background workers. Loads with `ui/library.py`, `ui/cover_loader.py`, `ui/cover_memory.py`, `ui/stats_panel.py`, `ui/tag_manager.py`.

- DO NOT rely on a lambda's `w=worker`-style default argument to survive a signal connection when that signal carries its own payload
- A shared, session-lifetime cache (`_cover_cache`, `_sized_cover_cache`, etc.) resets to empty on every app restart — "warmed once this session" is not "warmed," it recurs every launch
- `_sized_cover_cache`/`_get_sized_cover` — one shared fact, three consequences
- Do not go back to evicting a changed cover first
- DO NOT read `_cover_cache` to draw a cover or to decide that one must be loaded: ask `COVERS`
- DO NOT move the lookup of a cover's file off the main thread in `_trigger_cover_load`

**`.claude/rules/library-panel.md`**: Library panel. Loads with `ui/library.py`, `ui/scrollbar_jump.py`.

- DO NOT call `search_field.setText(...)` directly anywhere in `LibraryPanel` outside `set_search`/`clear_tag_filter_if_active`
- DO NOT remove the `has_progress` gate on speed application in `BookDelegate._resolve_playback`
- DO NOT lay out a library row from the live viewport width — reserve the scrollbar's space
- DO NOT size a fixed-width IconMode grid cell against the nominal viewport width with zero slack
- DO NOT use a uniform per-cell margin when a grid mode needs a middle gap smaller than its outer margins
- DO NOT leave a `beginResetModel()` without a `finally`-guaranteed `endResetModel()`
- DO NOT hold the list's drawing back with `setUpdatesEnabled(False)` while covers load

**`.claude/rules/themes.md`**: Themes, hover preview and the theme fade. Loads with `themes.py`, `ui/theme_manager.py`, `ui/cover_theme.py`.

- Hover-preview theme application must never reach `_schedule_deferred_restyle` or any panel-level stylesheet
- DO NOT let `_pending_fade_call`'s stash tuple drop any `_on_theme_changed` parameter it needs to replay correctly
- The Themes tab's hover machinery vs. the blur grab's synthetic events — one shared fact, four consequences
- DO NOT add a key to "The Color Purple" without checking `_NO_BASE_INHERIT_KEYS` (themes.py)
- Settings' Themes tab and every other panel are mutually exclusive — hover-confinement verification must be synthetic, never assumed reachable live
- Arrow navigation on the Themes tab: `WA_UnderMouse` and `text-decoration` do nothing, and a keyboard exit must not reuse the mouse leave handler

**`.claude/rules/panels.md`**: Panels: opening, closing, blur and frost, sleep and sprint. Loads with `app.py`, `ui/panels.py`, `ui/book_detail_panel.py`, `ui/transport_bar_blur.py`, `ui/visual_area_blur.py`, `ui/sleep_timer.py`, `ui/sprint_panel.py`, `ui/theme_manager.py`.

- DO NOT let a per-tick state machine emit an unconditional "nothing to show" value into a widget shared with another per-tick state machine
- DO NOT try to fix a visible flash by reordering an `emit()`/`.show()` pair within the same call stack
- DO NOT add separate save/lock widgets to BookDetailPanel
- DO NOT resume a panel-animation wait via a `finished` signal — and DO NOT drop `blur_animation` from `_any_panel_animating()`
- A blur overlay can only cover what shares its parent — `raise_()` does NOT cross parents, and a panel's own QSS wash always paints under its children
- DO NOT hide Book Detail to grab its backdrop — a grab that hides a panel runs that panel's real `hideEvent`
- DO NOT use `active_cover_changed` on `BookDetailPanel` as a single-arg signal
- DO NOT add an overlay-open path that skips `is_overlay_open_or_committed()`
- DO NOT let `open_book_detail` retarget or re-animate an already-visible Book Detail Panel
- The blur grab's hide/show must save and restore focus
- DO NOT make any panel-dismiss path depend on a *stashed* snapback to restore the active theme

**`.claude/rules/keyboard-focus.md`**: Keyboard focus, confirmations and key dispatch. Loads with `app.py`, `shortcuts.py`, `ui/panels.py`, `ui/book_detail_panel.py`, `ui/tag_manager.py`, `ui/stats_panel.py`, `ui/sleep_timer.py`, `ui/sprint_panel.py`, `ui/chapter_list.py`, `ui/excluded_books.py`.

- Keyboard focus ownership (added 2026-07-11) — one shared fact, five consequences
- A focus change inside a `returnPressed` slot delivers the same Return a second time; a `clearFocus()` inside an open panel needs a matching `setFocus()`
- Confirmation dialogs: any other key cancels and is swallowed, and Escape and Tab need their own handling in `eventFilter`
- Book Detail's keys only arrive while the panel itself holds focus: tag chips and "Tag management" use a virtual cursor

**`.claude/rules/keyboard-marker.md`**: Traveling marker, fill highlight, arrow navigation and mouse/keyboard hover. Loads with `app.py`, `ui/focus_marker.py`, `ui/panels.py`, `ui/hover_tracker.py`, `ui/ramp_highlight_fade.py`, `ui/speed_controls.py`, `ui/sleep_timer.py`, `ui/sprint_panel.py`, `ui/audio_controls.py`, `ui/excluded_books.py`, `ui/main_window_builders.py`, `ui/stats_panel.py`.

- `_kbdnav_cursor_anchor` cannot be shared, and `QTabBar` hover needs a `QHoverEvent`
- Mouse against keyboard hover on a list: poll `QCursor.pos()`, never react to `entered`
- A property rule that targets a `QTabBar`/`::tab` must repolish the tab bar itself
- Fill highlight: `kbdnav_fill_active`, `kbdnav_marker_active` and `kbdnav_style` must never be conflated
- Arrow navigation on Speed, Sleep and Sprint: rows, grids, and why not Qt's native arrow stepping
- DO NOT use `QListWidget.setCurrentRow()` in arrow navigation; suppress both halves of a spurious leave/enter pair
- Adding a tab of button rows to the arrow navigation

**`.claude/rules/settings-panel.md`**: Settings panel layout and the Audio tab. Loads with `ui/main_window_builders.py`, `ui/audio_controls.py`, `ui/controls.py`, `ui/excluded_books.py`, `settings_controller.py`.

- `QPushButton#theme_item`'s vertical padding must stay small enough that its `sizeHint()` doesn't exceed what `swatch_box` can actually give it
- DO NOT try to expand a widget's height inside the Library settings tab's `QVBoxLayout` — use a MainWindow-level popup instead
- DO NOT verify a settings-panel/tab visual layout bug with headless test scripts alone
- EQ and balance sliders: gradient anchoring, reachable rows, wheel steps
- mpv's own `pan` filter hides ffmpeg's: use `lavfi=[pan=...]`; the pinned settings header height

**`.claude/rules/qt-widgets.md`**: Qt widget traps that apply to any UI file. Loads with `app.py`, `ui/*.py`.

- A widget's clickable/hoverable zone must match its RENDERED content, not its layout bounds — and resync the cursor inside whatever sets the content, not just on mouseMoveEvent
- DO NOT use `load_themed_icon` for `currentColor` SVGs — use `load_currentcolor_icon`
- DO NOT trust `QComboBox` popup pseudo-state QSS (`::item:hover`/`::item:selected`) or `::down-arrow` on this app's target desktop — paint them manually instead
- DO NOT rely on `WA_PaintUnclipped` to let a child widget paint past its parent's bounds, and DO NOT pin a widget's width with `setFixedWidth` inside a `QGridLayout`/stretch column without checking what it steals
- DO NOT assume a text label's horizontal position is "the box's position" without checking its alignment
- DO NOT use a bare `QLineEdit` for a new text input — subclass `DragSafeLineEdit`
- DO NOT rely on a `QApplication`-level `QEvent.MouseMove` filter branch to detect "any mouse movement anywhere in the window"
- DO NOT show a tooltip in the main window with `QToolTip` — route it through `ui/app_tooltip.py`
- DO NOT draw a widget that has a graphics effect with `QWidget.render()` — it can land at twice its position or be left out; use `grab()`

---

## What's Built

What the app does, by subsystem: [WHATS_BUILT.md](WHATS_BUILT.md). It never loads by itself: read the
section before changing a subsystem. Sections: Player — playback modes; Player — playback behaviors; App shell (`app.py`, `MainWindow`); UI — Player view; Book Detail Panel (`book_detail_panel.py`); Cover Panel (`cover_panel.py`); Library Panel (`library.py`); Stats Panel (`stats_panel.py`); Tag Manager (`tag_manager.py`, `TagManagerWidget`); Theme System (`theme_manager.py`); Panels (`panels.py`, `PanelManager`); Controls & widgets (`controls.py`, `audio_controls.py`, `carousel.py`, `icon_utils.py`, `text_context_menu.py`); Settings Panel; Library state machine, scan & covers (`library_controller.py`, `library/`); Database (`db.py`); Session Recording (`session_recorder.py`); Config (`config.py`); Assets & quotes; Logging (`logger_setup.py`, added 2026-07-01).

---

## Tech Stack

PySide6 (Qt) + mpv via python-mpv. Python. SQLite. Mutagen for metadata.

---

## Collaboration Model

- **Claude**: architecture, decisions, code generation, code review, documentation, root-cause investigation

(Gemini was previously used for pipeline scripts / folder-naming conventions, kept in lane by a
GEMINI.md guardrail file; both were retired 2026-06-12.) The working model is "flag, confirm, then act."

## Conventions

- **SESSION.md entries are always prepended** (newest at the top), not appended. **Session numbers reset every new day** — the first entry on a given date is always Session 1, even if it continues an issue from a prior day's Session 6.
- **All git commit messages must start with a verb** (e.g. `feat:`, `fix:`, `docs:`, `refactor:`).
- **After completing a task, flag if SESSION.md, NOTES.md, CLAUDE.md, or TESTING.md would benefit from an update** — but only when there is something specific and non-obvious worth recording, not as a reflexive offer after every change.
- **Deferred work goes in `TODO.md`** (added 2026-06-19), not buried in NOTES.md prose or an external scratchpad. Short dated entries: what, why deferred, what it's blocked on. NOTES.md stays for root-cause writeups of things already done; TODO.md is for things not yet started. **Closed/fixed/superseded entries move to `TODO_ARCHIVE.md`, not deleted and not left in TODO.md** — TODO.md is open work only; a closed entry left in place defeats the point of a todo list.
- **Theme dicts in `themes.py` keep their keys in the docstring's order, hex values uppercase, every key line with a trailing comma.** Pryme keeps this by hand; a color picker pastes lowercase hex, so check after a tuning pass. Re-sorting all 62 themes is mechanical: verify it by loading `THEMES` before and after (hex case normalized) — only the intended keys may differ.
- **Standalone analysis documents go in `review/`, named `Type_YYMMDD_topic.md`** — see `review/README.md` for the six types and the full rationale, and **`review/INDEX.md`** for a one-line summary of every existing document's actual finding (update it in the same commit that adds a new file — a stale index is worse than none, since it reads as complete). NEVER write one to the repo root, and NEVER give one the same name as a root document. Four rules, each of which exists because it was broken:
  - **The date is mandatory.** Without it a document reads as current forever.
  - **Never collide with a root filename.** `review/DEBT_INVENTORY.md` was read as a second, competing debt index by a reviewer on 2026-08-02 *despite* a `> **STALE**` banner in its first three lines — the filename is what gets seen first, so a header cannot fix a name collision. Now `review/Snapshot_260612_debt_inventory.md`.
  - **Whatever it concludes must be summarized into NOTES.md/TODO.md/DEBT_INVENTORY.md and linked from there**, because **an unreferenced document is an invisible one**: seven such files were written to the root in July 2026 and cited from no main doc; one (`review/Review_260720_theme_reach.md`) was forgotten for six weeks until it happened to be opened in the IDE, while a later session re-derived a worse version of its call-site inventory from greps — unaware that it *and* three closely-related perf reports already sat in `review/`, one of them direct prior art on the exact question being investigated.
  - **A `Snapshot_` document must say what commit it describes, in its own header** (see `review/Snapshot_260717_theming_state.md`, accurate at `5cfe3a3` and stale within two weeks) — otherwise it silently becomes a source of wrong beliefs.
  Being *linked* is not the same as being *findable before starting work* — `review/Report_260715_apply_stylesheets_avoidable_work.md` was linked correctly and still went unread for two weeks, because nothing summarized 21 files into something scannable in one screen. `review/INDEX.md` is that summary; check it before any perf/theme/panel investigation, not just when a doc happens to get opened.

---

## Window

Fixed size: 300×564px (`setFixedSize(300, 564)` in `app.py`). Cover label has no minimum size
so it fills the fixed window. Do not fight this with per-widget minimum sizes.

---
## Pending / Known Debt

- Theme transitions — long-term path is per-element `@Property(QColor)` animation, but Themes tab QSS complexity makes it non-trivial. `THEME_ANIM_TODO` comments mark instrumented widgets.
- `CoverLoaderWorker` anonymous type objects in stats_panel/tag_manager (path→ID migration context). Deferred to next cover refactor.
- Screen drag 4K→1080p: cover scaling doesn't update without scroll (needs `QWindow.screenChanged`).
- MP3 natural sort (2 before 10) — out of scope for v1.
- **Diacritic-folded sort (library author/title, tag list) is a locale-agnostic approximation, not "correct" collation — accepted, not a TODO item.** `library.py`'s `_fold_diacritics` (used for both the library's sort and, since `07f4bdc`, the tag list's) strips every combining mark unconditionally, so an accented letter always sorts adjacent to its plain base form (Álvaro sorts near "Alvaro" by its next letter, not in a separate block) — correct for the vast majority of cases, including the one that prompted this (Ágota Kristóf/Álvaro Enrigue landing with the A's instead of after Z). It is NOT locale-correct: several languages treat a diacritic letter as genuinely distinct from its base rather than a decorated variant of it — Turkish ö sorts as its own letter immediately after o (not folded to o); Swedish/Finnish å/ä/ö sort as their own letters at the END of the alphabet, after z; German traditionally alphabetizes ö near "oe". A real per-language answer needs locale-aware collation (ICU, or Python's `locale` module pinned to a specific language) — genuine added complexity, and there is no single "right" answer across languages to pin it to. Raised and explicitly accepted 2026-09-10 (Pryme's own framing: "Öd... coming before Oz... ö before o not as it is a proper letter by itself in Turkish alphabet") — kept as a known, permanent simplification, not scheduled work.
- **ScrollingLabel first-glyph clipping** — cosmetic, at the shipped `72d80df` 2px-gap tradeoff.
  Seven fix attempts across two sessions (2026-07-01, 2026-09-18) all failed or regressed; accepted,
  not scheduled work. Full trace in NOTES.md (2026-09-18) if revisited.
- **`path_to_index()`** is in `library.py` (`LibraryPanel`, not `BookModel`).
- **`day_start_hour` date adjustment has no named helper** — `(datetime.now() - timedelta(hours=N)).date()` or the same sum is written out in `db.py`, `app.py` and `stats_panel.py` (find the places with `grep -n "timedelta(hours="`); drift risk if one site is touched and the others aren't. Candidate for extraction to a `_adjusted_today(day_start_hour)` helper when any of these sites next needs touching.
- **VT open issues (multi-file MP3) — fully deferred:**
  - Progress slider race on book switch — **traced** (review/Review_260612_6.md §7, NOTES.md): not a missing guard. The authoritative `_on_file_ready` set is protected by three composable guards (`slider_animating`, `is_seeking`, `_switch.flow_pending_progress`); the residual is a guard-release-ordering timing overlap that self-corrects on the next 200ms tick. Lever (if determinism wanted): hold the timer resume until both the flow animation finished AND the restore seek settled.
  - M4B chapter stuck intermittently — **traced** (review/Review_260612_6.md §6, NOTES.md): NOT a Fabulor state-leak. `load_book` resets all VT/chapter state before the M4B loads. The freeze may originate in mpv-native `chapter_list` readiness/timing for specific M4Bs at load time — but note that as of 2026-06-16, `_on_time_pos_change`'s embedded M4B branch now reads `_chapter_list` (the cached snapshot) rather than `self.instance.chapter_list` live, so the original "gated on `instance.chapter_list` being populated" rationale no longer fully applies. If this re-surfaces: check whether `cache_chapter_list()` returned an empty list for the affected file (unchaptered path), and whether the 150ms retry in `_on_file_loaded_populate_chapters` resolves it.
  - Rapid book switch (VT → any) regression: test that the newly selected book's progress slider shows the correct position and not 0%. Symptom of a double-handler invocation resetting progress; fixed via disconnect-before-connect in `load_book`, but should be part of regression runs.

---

## Files and Responsibilities

```
main.py                       # Entry point (repo ROOT, not inside src/fabulor/) — calls setup_logging() before QApplication
tools/                        # Diagnostic harnesses, not shipped. row_hittest_minimal.py is the
                              # reference for the row-boundary pixel Qt delivers to the parent
                              # (run with --show; its offscreen mode is deliberately blind).
src/fabulor/
├── app.py                    # MainWindow wiring + module-level interface classes (VisualsInterface, PanelInterface, UICallbackInterface, LibraryInterface, PlayerInterface, BrowserInterface, UIInterface, AppInterface)
├── player.py                 # MPV wrapper, VT, async seek, gate/ungate
├── db.py                     # SQLite layer
├── config.py                 # QSettings wrapper
├── themes.py                 # Theme dicts + per-component QSS functions (get_player_stylesheet accepts suppress_bg_image)
├── library_controller.py     # Library logic, scan wiring, apply_library_state, _set_bg_suppressed
├── settings_controller.py    # Settings logic (dynamic binding)
├── session_recorder.py       # SessionRecorder — session open/pause/resume/close, checkpoint, furthest-pos tracking
├── audio_output.py           # Is there a real sound output (pactl)? OutputCheck: the same on a thread. StuckWatch: frees mpv when opening an output hangs it. Never calls mpv
├── audio_recovery.py         # AudioRecovery: keeps the book on the silent output while there is none, and brings the sound back
├── memory_trim.py            # MemoryTrim: gives freed memory back to the system after a change of book or dropped covers (glibc only), never while anything slides or fades
├── unreadable_file.py        # UnreadableFileNotice: playback stopped at a file that can't be read; its banner, and carrying on after a skip
├── sprint_ledger.py          # HeardLedger — audio heard before and during a Listening Sprint, for backward-seek compensation (pure, no Qt)
├── book_switch.py            # BookSwitchState — single authority for the book-switch transition lifecycle (phase, deadzone, pre-switch captures, deferred flags)
├── media_controls.py         # MediaControls: earbud gestures and media keys over MPRIS (QtDBus); started from main.py only
├── shortcuts.py              # ShortcutDispatcher — data-driven global key bindings (Action enum, Binding table, declarative per-binding spam-guards); wired in MainWindow.keyPressEvent. See KEYBINDINGS.md
├── logger_setup.py           # setup_logging() — root fabulor logger, rotating file handler (called first in main.py)
├── book_quotes.py            # Quote pool for the empty/no-book state rotation
├── assets.py                 # get_asset_path helper (resolves paths into the assets/ bundle)
├── library/
│   ├── scanner.py            # Async file scan (threading.Event for cancel)
│   ├── change_check.py       # ChangeCheck: fingerprint checks of book folders (launch pass, passes over what's visible, check_books from the watch)
│   ├── freshness.py          # FreshnessChecker thread, settle, RereadQueue
│   ├── folder_watch.py       # FolderWatcher: the scan locations' roots (books added, moved, deleted)
│   ├── open_check.py         # Shared check: can this book be opened (missing vs. unreachable)?
│   ├── open_retry.py         # OpenRetry: after a failed open, asks for a small scan and reports whether the book moved
│   ├── relink.py             # Which moved folder is the same book: pure matching rules, no DB or Qt
│   ├── book_watch.py         # BookWatcher: every book folder (inotify on Linux, behind WatchBackend); events -> ChangeCheck.check_books
│   └── cover_manager.py      # Cover extraction and DB persistence helpers
├── models/
│   └── book.py               # Book dataclass
└── ui/
    ├── controls.py           # ClickSlider (animatedValue, when_animations_done), HoverButton, FreezableLabel
    ├── chapter_list.py       # Chapter list overlay (child widget, not popup)
    ├── library.py            # BookModel, BookDelegate, LibraryPanel (owns evict_cover/get_cached_cover — app.py must not access _cover_cache directly), _cover_cache
    ├── cover_loader.py       # CoverLoaderWorker: Signal(int, QImage)
    ├── cover_memory.py       # COVERS: full and shrunk covers in memory, and their shared limit (an eighth of the RAM); nothing dropped below it
    ├── cover_panel.py        # Cover management panel
    ├── cover_theme.py        # Dominant color extraction
    ├── theme_manager.py      # ThemeManager — overlay, snapback, rotation; reads _bg_suppressed on theme change
    ├── panels.py             # PanelManager — all panel open/close flows
    ├── book_detail_panel.py  # Book detail (stats, history, tags, cover header, inline edit)
    ├── stats_panel.py        # Stats panel, SessionListWidget, _RangeBar, HourlyHeatmap, StreakGrid, TasselOverlay
    ├── tag_manager.py        # TagManagerWidget — tag list, tag panel, book grid, color picker
    ├── title_bar.py          # Custom title bar
    ├── speed_controls.py     # Speed panel
    ├── sleep_timer.py        # Sleep timer panel
    ├── sprint_panel.py       # SprintPanel — Listening Sprint timer, grace-warning pulsation, Reset all sprint data
    ├── audio_controls.py     # Audio settings (voice boost, stereo/mono, channel swap, equalizer, balance) + BookEqualizerTab (Book Detail's EQ tab)
    ├── excluded_books.py     # ExcludedBooksSection (toggle line) + ExcludedBooksPopup (MainWindow-level popup, ChapterList's architecture — hover-reveal-eye restore rows)
    ├── carousel.py           # CoverCarousel — ambient scrolling strip in no-book state
    ├── flow_layout.py        # FlowLayout (heightForWidth implemented)
    ├── icon_utils.py         # load_themed_icon, load_currentcolor_icon, render_logo_placeholder(_bordered) — icon/SVG renderers
    ├── cover_placeholder.py  # No-cover placeholder: paints logo + title/author into the cover label; real QFont measurement (QtFontMeasurer)
    ├── cover_placeholder_layout.py # Pure layout for it: font chains per script, wrap/elide, author spacing steps, Greek caps — headless-tested
    ├── ui_helpers.py         # _load_svg_pixmap/_load_svg_icon (+ LRU cache) — shared by app.py and main_window_builders
    ├── main_window_builders.py # build_* functions extracted from MainWindow._build_* — each takes `mw` and assigns widgets onto it
    ├── transport_bar_blur.py # TransportBarBlurOverlay — live backdrop blur for the mini transport bar behind an open panel
    ├── visual_area_blur.py   # ClippedBlurEffect — blur for `visual_area`, clipped to the panel-occluded region (sliver stays sharp)
    ├── hover_tracker.py      # ScrollHoverTracker — re-resolves a scroll area's hovered row from cursor position (QSS :hover goes stale on scroll); suspend() is the keyboard-coexistence hook
    ├── focus_marker.py       # TravelingFocusMarker — keyboard-focus marker moving along the focused control's border
    ├── ramp_highlight_fade.py # Keyboard-highlight fade for the Speed/Sleep/Sprint preset buttons
    ├── no_focus_rect_style.py # NoFocusRectStyle — removes Qt's dotted focus rectangle app-wide
    ├── rescan_banner.py      # The Rescan banner's text, fitted to one row, and its hover watch
    ├── line_edit_dragfix.py  # DragSafeLineEdit — QLineEdit base for ALL text inputs; suppresses Qt's stray-move drag-select
    ├── scrollbar_jump.py     # ScrollBarJumpFilter — app-wide right-click-gutter-to-jump; suppresses the native scrollbar context menu. PageOnNextTurn: the Library's left-click paging
    ├── sidebar_hotspot.py    # SidebarHotspot — invisible 15x15 hover-intent zone, second sidebar-open method alongside right-click
    ├── app_tooltip.py        # AppTooltip — every main-window tooltip, drawn in-window (not a QToolTip popup); own hover delay, blur-grab guard
    ├── file_notice.py        # FileNotice — Book Detail's file-details notice, sharing a stacked slot with the tag strip (Plan_261224_locked_field_notice.md); fed from books.tag_notice/file_*
    └── text_context_menu.py  # Right-click Cut/Copy/Paste/Delete context menu for metadata and tag fields
```

---

## Stylesheet Architecture

Each major component owns its stylesheet. Never call `main_window.setStyleSheet()` with a full-app stylesheet.

| Widget | Function |
|---|---|
| `main_window` | `get_base_stylesheet()` — bg, tooltips, chapter_dropdown, undo overlay |
| `title_bar` | `get_title_bar_stylesheet()` |
| `content_container` | `get_player_stylesheet()` — cover, sliders, playback buttons, metadata labels |
| `library_panel` | `get_library_stylesheet()` — skipped during hover |
| `settings_panel`, `speed_panel`, `sleep_panel` | `get_settings_stylesheet()` |
| `sprint_panel` | `get_sprint_stylesheet()` — own function, NOT `get_settings_stylesheet()`; any object name shared with another panel (e.g. `#stats_reset_btn`) needs its own rule defined here too, or Qt silently falls back to default styling (see NOTES.md 2026-08-12) |
| `sidebar` | `get_sidebar_stylesheet()` |
| `stats_panel` | `get_stats_stylesheet()` |
| `tags_panel` (`TagManagerWidget`) | `get_tags_stylesheet()` |

### Wrapping a layout in a `QWidget` for naming purposes requires explicit `setSpacing`

When a `QHBoxLayout` is added directly to a parent layout via `addLayout`, it fills the full available width and inherits style-derived spacing. When the same layout is wrapped in a `QWidget` (for `setObjectName`, `setVisible`, etc.) and added via `addWidget`, two things change: (1) the widget shrinks to its children's fixed sizes unless given `setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)`, and (2) spacing is no longer guaranteed by style inheritance. Always call `setSpacing(N)` explicitly on any layout inside a named `QWidget` wrapper.

### `WA_StyledBackground` required for QSS on plain `QWidget` containers

Any `QWidget` subclass (not `QFrame`, not `QLabel`) that owns a background-color QSS rule **must** call `setAttribute(Qt.WA_StyledBackground, True)`. Without it Qt silently ignores the background rule — the widget appears either fully transparent or painted by the system palette. This applies to every panel root widget and any intermediate container that needs its own background. Child containers that should be transparent must NOT set `WA_StyledBackground` — set it only on the root. Verified on `TagManagerWidget` (2026-05-24).

---

Update entries no longer go at the end of this file: they go in SESSION.md, and a rule goes in the
rule it changes. The old ones are in NOTES.md ("CLAUDE.md changelog tail, extracted 2026-12-28").
