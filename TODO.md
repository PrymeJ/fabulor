# TODO

Deferred work — short, dated, status-tracked entries. Not for root-cause writeups (those go in
NOTES.md) or session logs (SESSION.md). When an entry is started, move it under "In Progress" with
the date; when done, delete it (the commit/SESSION.md entry is the permanent record).

Closed/fixed/superseded entries live in [TODO_ARCHIVE.md](TODO_ARCHIVE.md), not here — this file is
open/pending work only, grouped by topic (not by date) with a summary index below.

## Summary index

### Check `TRIPWIRES.txt` now and then (standing reminder — not a task to finish)
- [2026-10-30] Guards that catch a rare, unreproducible race write one line to
  `TRIPWIRES.txt` in the repo root (`logger_setup.record_tripwire`; outside a source checkout,
  next to `fabulor.log` instead). It is untracked on purpose: it shows in `git status` and the
  VS Code file tree. Unlike `fabulor.log` it never rotates, so **if the file exists, a catch
  happened**; each line has a
  date and a tag. Tests write to a temp file instead (`tests/conftest.py`), so a real file is
  never a false alarm. Tags so far:
  - `SIDEBAR-DEFERRED-OPEN-DROPPED`: a sidebar click deferred during a slide would have opened
    the sidebar over a panel; the guard in `_toggle_sidebar`'s replay dropped it (fix
    `cd88a32`, see TODO_ARCHIVE.md). A line here means the race recurred and was caught.
  - `HOVER-PREVIEW-DROPPED-SETTINGS-CLOSING`: a theme hover preview fired after a Settings close
    had started (the 2026-10-30 Yellow Wallpaper race) and was dropped by `_fire_pending_hover`.
  - `HOVER-REPLAY-DROPPED-SETTINGS-CLOSING`: a hover call reached `_on_theme_changed` during a
    Settings close by some path other than the debounce. The backstop held, but find the path.
  See `review/Spec_261030_settings_close_hover_leak.md`.
  When adding a new tripwire, add its tag here.

### Change check fixes of 2026-12-23/24: live tests pending (Pryme, next session)
- [2026-12-24] **The passes over what is visible are built but not connected** (round F
  item 2, re-measured in round G): `review/Report_261224_change_check_frame_gaps.md`. The
  first run's 392 ms switch slowdown was a probe artefact. The second run, after the checker
  was made to pause the moment an animation or load starts, finds book switches unaffected
  but panel slides worse when the passes run as the app would start them: median worst gap
  +10-15 ms, gap p95 +1.6-3.1 ms, outside the control variation. Lead, half measured:
  view_changed() starts a pass on the main thread as a slide-in ends (about 8 ms at 474
  books: 1.6 ms fetching rows, 6 ms building items, mostly finding each row's location;
  about 80 ms at 5000). Options to weigh: build the items off the main thread, or start the
  pass a moment after the slide-in instead of at its end. The connection is local branch
  `book-identity-passes-connection-2` (not pushed; `tools/change_check_frame_probe.sh`
  re-measures it). Meanwhile Book Detail doesn't update while it stays open.
- [2026-12-24] Seven fixes from Pryme's live checks are pushed but not yet live-tested (see
  SESSION.md 2026-12-24 Session 1): Rescan right after an edit says "1 changed"; Book Detail
  shows re-reads and keeps its cover; a replaced cover reaches
  the Library closed, open and after a Full scan; the loaded book's row waits for the pointer;
  the "Cancel scan" tooltip stays above the banner through a Full scan (checked offscreen
  only).
- [2026-12-24] `tests/test_app_tooltip.py::test_own_wake_shows_without_qt_tooltip_event`
  fails when run on its own (`assert tip.isVisible()`), at commits from before these fixes
  too, and passes in the full suite. Cause not looked into; likely depends on test order or
  the pointer's position.

### Move the other five panels' backdrop grab to move-aside too (deferred by Pryme — regression risk)
- [2026-10-20] `TransportBarBlurOverlay._grab_and_blur` now excludes Book Detail from its grab by
  moving it aside (`exclude_by_move`, `06407e3`) instead of hiding it — a hide runs the panel's real
  `hideEvent`. The other five panels (Settings/Speed/Sleep/Sprint/Stats/Tags via the transport-bar
  path) still hide/show 5-15x/sec. That hide has now caused at least three separate bugs, each
  patched locally: the Stats tassel kick reset (2026-07-27), the Tags event-filter loss, and Book
  Detail's teardown (2026-10-20). Moving every panel to move-aside would close the class. None of
  those panels' current `hideEvent`s tears down user work (checked 2026-10-20), so nothing is broken
  today. Pryme agrees it makes sense but isn't sure it's worth the regression risk to a separately
  tuned, high-frequency mechanism. If picked up: its own session, live-verified against cursor
  flicker, hover bleed and blur appearance on every panel, not bundled with other work.

### L/R balance reported inconsistent across books (deferred by Pryme — not yet actionable)
- [2026-10-01] BUG REPORT, not yet investigated. Found live while testing the book-based EQ
  override (see TODO_ARCHIVE.md's now-closed entry) but confirmed unrelated to that feature —
  reproducible on `main` independent of any per-book override. Pryme's own framing: "not present in
  all books... I'll load more books to look into it" — he is narrowing the repro himself before
  handing this back. No root cause identified yet; do not start investigating until a concrete
  repro (which specific books, embedded M4B vs. VT vs. CUE) comes back.

### Two open observations from 2026-09-25/26, neither confirmed enough to act on yet
- **A real SIGSEGV crash, cause NOT pinned down, not yet reproduced a second time.**
  `coredumpctl` confirmed a genuine native crash (PID 184751, 2026-09-26 01:53:59) with the same
  structural signature as the earlier, already-reverted `WA_OpaquePaintEvent` crash from earlier
  the same night (`QAnimationDriver::advanceAnimation` → `QAbstractAnimationPrivate::setState` →
  a Qt signal dispatched into Python → `__dynamic_cast` failure in `QtWidgets.abi3.so`) — but the
  code that caused THAT crash is fully reverted and not present in this session's shipped changes
  at all, so this is either a separate trigger of the same underlying Qt/PySide bug class, or
  unrelated. Coredump investigation hit a real dead end: no `py-bt` support and no debuginfo
  installed, so the crashing Python frame's actual identity (which `QPropertyAnimation` —
  `TasselOverlay._slide`, one of the grids' reveal/label animations, or something else) could not
  be determined from the dead core alone; installing debuginfo packages to go further was
  deliberately declined (a real system package-manager change, not offered without asking first).
  Pryme's own call, and the reasonable one: Fabulor had "just started" when this happened — a
  real, plausible confound sitting right next to the crash in time — so until it recurs, treat as
  not having happened. A relaunch immediately after did NOT reproduce it under the same
  conditions (increased system load, active use). If this recurs, the priority next step is
  catching it live (watch what's on screen at the moment, not just the coredump after the fact)
  rather than another blind coredump read.
- **Fabulor reportedly runs SMOOTHER under heavy system load than idle — the opposite of normal
  intuition — reported live, twice, independently, but still anecdotal, not measured.** Pryme's
  own framing: "Although I have been noticing this for days, load vs idle behavior is just
  anecdotal evidence at this point, not backed by numbers." Reported specifically across Book
  Detail's slide, the tassel, and Stats' Month panel — i.e. not scoped to one panel. Two live
  observations tonight matched this direction (janky at idle, smooth once system load was pushed
  up — Chatterbox running, then later a general "full blast" load), but neither was measured with
  `_wire_paint_probe` or any other real instrumentation, and the earlier ~90%-CPU tassel
  investigation this same night already showed how easy it is to draw a wrong conclusion from an
  unmeasured live impression (see the "measurement discipline" note in NOTES.md/TODO_ARCHIVE.md
  for the CPU-storm entry). If this is ever investigated: the natural first step is a controlled
  A/B exactly like tonight's 150ms-vs-180ms tassel comparison — same panel, same interaction,
  fresh process per condition, `_wire_paint_probe` or an equivalent live sampler, system load
  toggled between runs (a synthetic load generator, not another app, to keep the comparison
  clean) — not another round of live impressions.
  - **[2026-09-26] First real `_wire_paint_probe` numbers, under LOAD only (Chatterbox "full
    blast").** Book Detail's own slide-open, split by underlay (`_stats_probe_context`/
    `_book_detail_probe_context`, n=8-13 pairs each, nominal 300ms):
    | Underlay (open) | Wall avg | Max frame gap avg | Worst sample |
    |---|---|---|---|
    | Library | 330ms | 43ms | 59ms gap |
    | Tags | 391ms | 102ms | 284ms gap |
    | Stats | 530ms | 239ms | 478ms gap (n=8, one sample 766ms wall) |

    Close direction is uniform and clean across all three underlays (~307-309ms wall, ~20-23ms
    gap) — the cost is entirely on OPEN, and scales with underlay exactly matching the
    already-documented Stats > Tags > Library severity ranking. Stats'/Settings' OWN panel-slide
    (independent of Book Detail) showed no such problem under the same load — tight, near-nominal
    timing regardless of active tab. So this is specifically "Book Detail is expensive to open
    when Stats is the underlay," not "Stats itself is slow."

  - **[2026-09-27] Idle-vs-load comparison completed — three controlled runs, same machine, same
    sequence, genuinely quiet idle baseline (system freshly booted, settled to loadavg ~0.2-0.4,
    confirmed via `uptime`/`ps` before measuring — see the two idle rounds below). Result:
    NOT a clean "load is smoother" story. It's underlay-dependent and, for the underlay Pryme
    actually complained about, genuinely bimodal — most opens fast and clean, a few severely bad,
    in the SAME run.**

    Book Detail's open, by underlay, all three conditions (wall / max-frame-gap averages):
    | Underlay | Idle run 1 | Idle run 2 | Load run (tonight) | Load run (2026-09-26) |
    |---|---|---|---|---|
    | Library | 376ms / 85ms | 373ms / 88ms | 350ms / 63ms | 330ms / 43ms |
    | Tags | 381ms / 89ms | 399ms / 98ms | 334ms / 45ms | 391ms / 102ms |
    | Stats | 481ms / 180ms | 476ms / 173ms | 433ms / 140ms | 530ms / 239ms |

    Both idle runs (n=9-15 pairs each) landed within a few ms/% of each other on every metric —
    a real, repeatable idle signal, not noise. **Library is clearly WORSE idle than under load**
    (max-gap-avg roughly doubles, 43-63ms under load vs. 85-88ms idle, consistent across both
    idle runs and both load runs) — the opposite of the "smoother under load" framing for this
    specific underlay. Stats and Tags are closer to a wash — Stats trends somewhat better under
    load, Tags is mixed between the two load runs.

    **Live report from tonight's load run, checked against the actual per-sample sequence, not
    just the average — this is the important part.** Pryme's own words: "much better [under
    load]... the numbers won't back it up." Both halves of that turned out true, for different
    reasons: CLOSE direction genuinely was better under load (22-25ms gap vs. idle's 33-43ms) —
    matches the live impression cleanly. OPEN direction is where the average and the felt
    experience diverge, and printing the CHRONOLOGICAL sequence (not sorting it — see this
    project's own "report timings in chronological order" rule) shows why: most individual Stats/
    Tags opens tonight were genuinely fast and clean (327-343ms wall, 32-55ms gap — smoother than
    either idle run's typical sample), but a handful of severe outliers landed in the SAME run
    (Stats: 650ms wall/358ms gap and 590ms/293ms gap; Library: 547ms/262ms gap) and pulled the
    averages back up close to idle's. So "much better" was correct as a description of most
    individual opens; "the numbers won't back it up" was correct as a description of the
    AVERAGE, because a plain mean can't distinguish "consistently OK" from "usually great, rarely
    terrible" — and this run was the latter. **This is now the leading candidate explanation for
    why the load-vs-idle pattern has read as ambiguous/contradictory across multiple live
    sessions**: if "smoother under load" is actually "less prone to severe periodic jank spikes,
    with underlying baseline cost roughly similar or worse," a short live impression would
    correctly notice the ABSENCE of spikes and call it smoother, while any full-session average
    would show something closer to a wash or even worse, exactly what's been measured here.
    **Not yet investigated further**: what causes the spike pattern itself (a scheduler/compositor
    effect that's somehow LESS likely to land mid-open when the CPU is busier is a plausible but
    entirely unconfirmed guess — do not treat it as established). A next step, if pursued: capture
    enough load-condition opens to get a real spike RATE (not just "some runs have one or two"),
    and try to correlate a spike's timing against anything else logged in the same window
    (`loadavg1`/`proc_cpu_s` are already in every `[PANEL-TIMING]` line).
  - **Probe capability gap closed the same night, while chasing the above**: `_wire_timing_probe`/
    `_wire_paint_probe`'s `stats` wiring previously carried no per-tab context (unlike
    `book_detail`, which already had `_book_detail_probe_context` for its underlay) — a run with
    several Stats open/closes had no way to attribute any individual pair back to which tab
    (Month/Week/Day/Overall/⚙) was active, short of an exact click-order transcript reconstructed
    from memory, which isn't reasonable to ask for. New `_stats_probe_context(panel_manager)`
    (`panels.py`, mirrors `_book_detail_probe_context`'s shape — reads real Qt state at start
    time via `stats_panel.tabs.tabText(tabs.currentIndex())`, not inferred from history) is now
    wired into both `_wire_timing_probe`'s generic `animations` loop and the dedicated
    `_wire_paint_probe("stats", ...)` call site. This is a real, permanent capability addition
    (not a one-off script) — every future Stats measurement session gets tab attribution for
    free.
- **[2026-09-26] A Stats Month-tab grid scrolled itself while Book Detail was open over it
  (Transparent backdrop mode), with no user input at the moment it happened — a single,
  unreproduced sighting, no repro steps.** Pryme's own framing: "Another rare occurrence that I
  expect to be able to reproduce since there was no steps involved. Just a random thing." Not
  investigated — nothing to investigate yet without a repro. If this recurs: note the exact
  panel/tab/backdrop-mode combination again, and whether anything else was running or any input
  device was touched in the moments immediately before, before assuming a specific mechanism.
- **[2026-09-26] A new `_wire_text_stall_probe` (`panels.py`) was built and wired onto
  `book_detail`'s slide, but no live data was gathered against it yet.** Added after Pryme
  described a symptom `_wire_paint_probe`'s existing totals-only PAINT line cannot show — "text
  briefly stuck in places," specifically on Book Detail's CLOSE — logs a per-tick paint timeline
  per text-bearing widget and flags any gap between a widget's own consecutive paints wider than
  one 60fps frame. The session moved to the duration/scanner bug reports before this was ever
  actually run against a live "text stuck" repro. Next step, whenever this is picked back up: open
  Book Detail, watch for the specific stuck-text symptom live, close, and check the
  `[PANEL-TIMING] book_detail TEXTSTALL` log line for that exact close.

### Do NOT extend the Library List/Timeline grab-and-proxy paint-suppression pattern to Book Detail or Stats' Week/Month tabs without new, hard evidence — a deliberate non-fix, not an oversight
- [2026-09-25] After shipping the Library List mode fix (see TODO_ARCHIVE.md) and confirming the
  Timeline-tab StreakGrid/HourlyHeatmap fix from earlier the same night, Pryme did a ~2-minute
  live pass and reported the app felt smooth throughout — tassel, Book Detail, and Stats opening
  on Week/Month all felt good — while running under real background load (Chatterbox, Vivaldi, VS
  Code all open, only 3GB RAM free). His own framing, worth keeping verbatim: "I know that it will
  be janky again some other time later... This capricious behavior doesn't allow me to understand
  where I stand." Library and Timeline were the two panels that were ALWAYS problematic, every
  single time, independent of system load — that consistency is exactly what made them safe,
  well-evidenced fixes (`_wire_paint_probe` gave real, repeatable, measured-bad numbers at every
  sample, not an occasional bad run).
- **Explicit decision: do not build the same grab-and-proxy mechanism for Book Detail or Week/
  Month right now.** Two independent reasons, not just caution:
  1. **No hard evidence of a real, repeatable cost for these three**, unlike Library List/Timeline.
     The intermittent jank Pryme sometimes sees on them is fully explained by real background
     system load (confirmed present during tonight's session) — this matches the whole session's
     earlier, much larger "general app sluggishness" investigation (see TODO.md's own entry above
     and NOTES.md), which repeatedly found genuine system/KWin-level confounds and could never pin
     a Fabulor-side cause to this exact class of symptom. Building a fix for an unconfirmed problem
     risks solving nothing while adding real complexity and risk for its own sake.
  2. **Book Detail is not opaque the way Library's `QListView`/Stats' `StreakGrid`/`HourlyHeatmap`
     are — Pryme's own stated reason for reluctance.** Transparent and Frosty backdrop modes mean
     Book Detail's background genuinely shows whatever is behind it; a naive grab-and-freeze proxy
     would bake in that backdrop at grab time and go visibly stale the instant anything behind it
     changes during the slide. This is not a hypothetical risk — it is the EXACT bug class the
     Book Detail slide-paint-suppression work already shipped into and had to correct twice this
     same session (see the "Book Detail slide paint-suppression" entry below and NOTES.md): a
     first attempt composited a wash onto a grabbed backdrop and produced an opaque-looking flash
     in both Transparent and Frosty modes; the working fix ended up being a SEPARATE, static frost
     layer triggered earlier, deliberately NOT folded into the sliding proxy pixmap at all. Week/
     Month tabs (Stats) share this same non-opaque-panel shape. Extending today's simpler
     Library/Timeline pattern to either would very likely reopen that exact class of bug, not
     avoid it.
- **What would change this decision**: a real, repeatable, `_wire_paint_probe`-measured cost for
  Book Detail or Week/Month specifically — the same standard of evidence Library List/Timeline had
  before any fix was attempted, not an impression from a single session (good or bad) under
  whatever system load happened to be present at the time. Until that exists, leave these three
  alone rather than re-litigating this decision cold in a future session.

### General app jank — traced to system/KWin level, NOT Fabulor's own code; two concrete leads, neither pursued yet
- [2026-09-25] Continuation of the "General app sluggishness investigation" (below) and the
  two-month bisect that found the same jank at a commit predating any of this session's own
  changes. See NOTES.md, "General jank investigation, continued," for the full trail. Confirmed
  via THREE independent methods, all outside Fabulor's own process: two real screen recordings
  (with and without VS Code open — ruled out VS Code contention a second time) showing real,
  extracted per-frame gaps (32-38 stutters >100ms per ~90s recording); GPU frequency sampling
  showing the Intel iGPU never leaves its floor frequency even during active jank (rules out
  render/compute saturation); and real kernel-level `trace-cmd`/ftrace captures (a genuine system
  package install + root access, confirmed with Pryme first) showing the same gap pattern via i915
  driver plane-update events, with scheduler data proving Fabulor and KWin both get scheduled
  normally during the gaps (rules out simple CPU starvation).
  - **Two concrete, real, previously-unknown system-level leads found by checking `dmesg`/
    `journalctl` directly**: (1) a single kernel warning inside the i915 driver's own timer code
    (`hrtimer_forward`, `timer->is_queued` assertion, fired once this session — too rare alone to
    be the main cause); (2) **the more promising one** — KWin's own compositor logging `Failed to
    create an offscreen framebuffer` (preceded by a `GL_FRAMEBUFFER_INCOMPLETE_ATTACHMENT` /
    `glTexStorage2D` error), recurring 16 times across one session in irregular bursts, a pattern
    shape consistent with genuinely intermittent jank. This is KWin itself failing to allocate a
    GPU render target — plausibly for a blur effect — which this app leans on heavily.
  - **Not yet started, concrete next steps**: search for this exact KWin error against known
    KDE/Mesa/i915-Optimus bug reports; check KWin's Effects debug-console tab for which effect is
    active when it fires; test whether disabling KWin's own (system-level, not Fabulor's) blur
    effect changes the error's frequency; consider the Mesa/i915 driver version and this laptop's
    specific Optimus/PRIME setup (Dell Inspiron 7577, Intel HD 630 + NVIDIA GTX 1060 Mobile) as a
    real variable. This is genuinely a system/distro-level question now, not an application one —
    any fix here would not be a Fabulor code change.
  - Also see: `trace-cmd` is now installed on this machine (`sudo zypper install trace-cmd`) —
    available for reuse without a re-install next time this angle is picked up.
  - **[2026-09-25] GPU-offload angle closed for good, with a real mechanism**: tried forcing
    Fabulor onto the NVIDIA GPU (both Wayland and, after Pryme logged into an X11 session
    specifically to get a working offload path, X11 too — `xrandr --listproviders` confirmed a
    real NVIDIA offload sink, `glxinfo` and Fabulor's own process both genuinely loaded the NVIDIA
    GLX stack). GPU utilization stayed flat 0%/7MiB across 30 samples at 0.3s intervals with a book
    playing and a panel open. Root cause: Fabulor has **zero `QOpenGLWidget` usage anywhere** — it's
    entirely Qt software/CPU raster painting, and the blur effect (`_blur_pixmap`,
    `transport_bar_blur.py`) is `QGraphicsBlurEffect` via an offscreen `QGraphicsScene`, CPU-side,
    not a GPU shader. mpv is `vo='null'` (no video output — audiobook player) so there's nothing on
    that side either. **This was independently found once before, months earlier, in an unrelated
    Claude 4.6 session investigating Library panel sliding** — same conclusion, same "CPU-only,
    GPU can't help" answer. Now recorded as a standing CLAUDE.md Debugging-discipline rule so a
    third GPU-offload investigation doesn't happen. Full trace: NOTES.md, two entries dated
    2026-09-25 ("Tried forcing Fabulor onto the NVIDIA GPU..." and the follow-up X11/mpv-vo=null
    correction).
  - **[2026-09-25] Sharper characterization of the jank itself, from Pryme directly**: "somewhat
    sporadic... sometimes I get a smooth run for a minute, then it is janky again, or I get mixed
    result with two very smooth slides, then three janky ones." Confirms a consistent severity
    ranking across panels: **Stats always worst, Library best, Tags in between.** **Caveat, Pryme's
    own words, not glossed over**: "I am testing the app on one machine, one desktop environment.
    That's a problem but I can't do anything about it" — every finding in this whole thread
    (GPU-offload, KWin leads, kernel trace, this severity ranking) is single-machine/single-DE
    evidence only, real but not confirmed to generalize.
  - **[2026-09-25] RETRACTED — the original theory here (widget-tree complexity → paint cost)
    was tested and is WRONG; the real signal is somewhere else, now identified precisely.**
    `_wire_paint_probe` (extended with a `from=` context, see the fix commit) was pointed at real
    Book Detail opens from all three sources: paint cost is statistically IDENTICAL across
    Library/Stats/Tags (avg 5.82/5.82/6.11ms, Library and Stats literally tied) — this flatly does
    not track the reported ranking and rules out "Stats' widgets are expensive to paint" entirely.
    **The real signal is in frame-delivery timing, not paint cost** — `_wire_timing_probe`'s
    existing `max_frame_gap`/`jank_frame_rate` data from the SAME test session (n=337/421/354,
    much larger sample) shows the reported ranking cleanly on three independent metrics:
    avg max_frame_gap 40.0/49.3/58.3ms and jank_frame_rate 44.8/51.0/55.4% for library/tags/stats
    respectively, with Stats' single worst frame gap (349.3ms) more than double either other
    panel's worst.
  - **[2026-09-25] Three further candidates checked, ALL ruled out or inapplicable — this is now
    a harder question than "which piece of Stats' own code does more work."** (1) Event-filter
    dispatch cost (`StatsPanel.eventFilter`, `TagManagerWidget.eventFilter`,
    `hover_tracker.py`'s trackers, via a new `_wire_event_filter_cost_probe`): real numbers, but
    Tags' cost (avg 61.9ms, driven by `GridHoverTracker`) is 7x Stats' (8.8ms) — the OPPOSITE of
    what would explain Tags being less janky than Stats. Ruled out. (2) `TasselOverlay`'s ~30fps
    sway timer: ruled out architecturally, no live test even needed — it's parented inside the
    Timeline tab's own page (`stats_panel.py:4027`, `_build_time_tab`), so `QTabWidget` hides it
    (stopping the timer via `hideEvent`) whenever Day/Week/Month is active — and Book Detail can
    only open from clicking a book row, which only exists on Day/Week/Month. Structurally cannot
    overlap. (3) Every other Stats-owned `QTimer` checked: `_kbdnav_hover_poll` (60ms) is gated on
    keyboard nav having been used, inactive during the mouse-driven test samples so far;
    `_scroll_active_timer` is single-shot and scroll-triggered, not continuous; the shared 200ms
    `ui_timer` has exactly one panel-specific branch in its whole sync path and it's for LIBRARY
    (`library_panel.update_current_book_progress()`), not Stats — if anything this would
    disadvantage Library's own slide, the opposite of the reported ranking. **Not yet considered**:
    whether Stats' widget tree DEPTH itself (Qt event-propagation/geometry overhead from more
    nested widgets, independent of what any widget's paint/filter code actually does) could produce
    this pattern — a different mechanism than anything checked, not yet designed or tested. Also
    still not checked: whether the ranking holds with playback OFF (all samples so far had a book
    playing — would help isolate `transport_bar_blur`'s per-tick re-grab cost as a confound).
  - **[2026-09-25] Fourth measurement layer — Qt's own event-dispatch volume/cost (new
    `_wire_event_dispatch_probe`, real `installEventFilter`, all event types not just paint):
    real signal, PARTIAL match, not a full explanation.** On OPEN specifically (had to separate
    from CLOSE — the two are wildly different in cost and averaging them together was hiding this
    initially), Stats is confirmed clearly worst on every metric: avg 696 events/8.07ms dispatch
    cost/477 watched widgets, vs. Library's 416/5.99ms/282 and Tags' 235/4.42ms/162 — the first
    real, measured confirmation that Stats' widget tree genuinely is larger and genuinely does
    cost more to dispatch events to. **But Library costs MORE than Tags here (5.99ms vs
    4.42ms) — the OPPOSITE order from the frame-gap data**, where Library was the BEST/least
    janky panel. So this metric correctly flags Stats as worst but gets Library-vs-Tags backwards.
    On CLOSE, dispatch cost is flat/cheap across all three (all under 1ms) — not a factor there at
    all, though Stats still shows structurally more watched widgets (a snapshot property, not
    active work).
  - **Honest state after four measurement layers**: paint cost (ruled out — identical across all
    three), event-filter dispatch cost (ruled out — inverted from the ranking), Stats-owned timers
    (ruled out or inapplicable), and Qt event-dispatch volume (partial match — correctly flags
    Stats, wrong on Library-vs-Tags). None of these four IS the full explanation. The severity
    ranking itself remains solid on frame-gap timing (`max_frame_gap`/`jank_frame_rate`), but
    nothing checked so far has been shown to actually BE what that timing measures — only
    correlated-or-not with it. **A genuinely different angle, not yet tried**: whether the
    `valueChanged` signal's own delivery timing (what frame-gap timing measures) is itself
    delayed by something upstream of both paint and generic event dispatch — e.g. GPU/compositor
    round-trip cost specific to Stats' larger backdrop-frost/blur composite area, which is a
    precedented mechanism in this codebase (see `covers_opaquely()`'s docstring in `stats_panel.py`
    — a real, already-measured compositor-cost difference tied to the Timeline tab's own opaque
    background, just for a different tab/reason than this investigation). Not yet designed or
    tested for the Book Detail slide specifically.
    Full numbers and reasoning across all four checks: NOTES.md, entries titled "Severity ranking
    now measured, not just felt," "Event-filter dispatch cost ALSO ruled out," "TasselOverlay's
    ~30fps sway timer ruled out by architecture," and "Qt event-dispatch volume confirms Stats'
    tree is genuinely larger... but does NOT fully explain the ranking."
  - **[2026-09-25] Fifth measurement layer, and the strongest evidence yet — a real kernel trace
    at the i915 compositor level (outside Fabulor's process entirely), confirming the ranking is
    real at the layer that actually reaches the screen.** `trace-cmd` capture of
    `i915:intel_plane_update_arm`/`_noarm` events, split into a Library-opens block (06:56:44-
    06:57:20) and a Stats-opens block (06:57:20-06:57:44), confirmed by Pryme directly. Library:
    1701 events, avg gap 20.8ms, worst gap 216.5ms. Stats: 903 events, avg gap 27.2ms, **worst gap
    482.9ms** (more than double Library's worst). Median gap nearly identical (16.6ms vs 16.7ms) —
    the difference concentrates in the worst-case tail, matching the "sometimes smooth, sometimes
    janky" bursty character reported earlier, not a constant slowdown. Normalized >100ms-gap rate
    is closer (1.58/s vs 1.75/s, ~11% higher for Stats) than the raw average/worst-case numbers —
    reported honestly, not cherry-picked. **This is real ground truth, not just another correlated
    signal**: it's the GPU/compositor's own frame-commit events, unfakeable by anything in
    Fabulor's Python process. Confirms the ranking exists at the layer downstream of everything
    checked so far, without yet explaining WHY frames arrive later for Stats specifically.
  - **[2026-09-25] Attempted, hit a real boundary — NOT completed, and the earlier "16 times"
    count is corrected to 115.** A session switch (Wayland↔X11, for the NVIDIA offload testing)
    triggered a full reboot, so the kernel trace above (this boot, started 06:50:14) and the KWin
    offscreen-framebuffer errors (previous boot, `-b -1`) sit in different journal scopes and
    can't be directly timestamp-correlated. Re-counting on the correct boot: **115** occurrences,
    not 16 — 21 under `kwin_wayland` (the session this investigation is scoped to), 94 under
    `kwin_x11` (the brief NVIDIA-testing session, not yet normalized by duration). Real bug, both
    backends, count previously undercounted for an unknown reason. Full detail: NOTES.md, "Cross-
    referencing the kernel trace against KWin's offscreen-framebuffer errors hit a real boundary."
  - **[2026-09-25] One real same-boot hit found (07:19:01, kwin_wayland), but two trace attempts
    (a 60s targeted one, a 15-min opportunistic one 07:26-07:41) both missed overlapping it —
    genuinely a timing/luck problem given the error's irregular recurrence, not a method flaw.**
    `/tmp/fabulor_correlate_trace.dat` (the 15-min attempt) preserved but unused, no matching error
    inside its window. Full detail: NOTES.md, "First real same-boot KWin offscreen-framebuffer
    hit..."
  - **[2026-09-25] CLOSED — overlap finally achieved (4th attempt, a 30-min trace), correlation
    checked properly, and the result is negative.** 8 KWin errors landed inside a 30-min trace
    window (14:04-14:34). A naive first pass (error windows vs. whole-trace percentiles) looked
    suggestive but was a methodological trap — redone against a matched random-window baseline
    from the SAME trace, KWin-error windows (mean 147.1ms max plane-update gap) are
    indistinguishable from ordinary moments (baseline mean 150.9ms, median 181.3ms). **The KWin
    offscreen-framebuffer error does not correlate with compositor-level plane-update stalls.**
    Combined with the earlier finding that it fires with Fabulor not even running, this rules out
    the KWin bug as the mechanism behind the Stats > Tags > Library severity ranking. This
    sub-investigation is closed — no further kernel-trace/KWin-error correlation attempts planned.
    The severity ranking itself (established via 5 other measurement layers, above) stands
    unexplained at the mechanism level; whatever causes it is not this. Full detail: NOTES.md,
    "KWin offscreen-framebuffer / kernel-trace correlation attempt CONCLUDED".

### Book Detail paint-suppression — moved to its own branch, needs a proper A/B before any decision
- [2026-09-24] The whole paint-suppression thread (event-repaint-cost fix for Book Detail's
  slide, four live-found-and-fixed regressions, an incomplete Transparent-mode attempt) was
  moved off `main` to the **`book-detail-paint-suppression` branch** (commits `c640885` through
  `5dce8f9`) — `main` reset to `1307b02` (pre-thread), with the one unrelated fix in that range
  (theme name "Dorian Grey" → "Dorian Gray", `da54c0d`) cherry-picked back onto `main` as
  `19bfdbc`. Nothing lost; full history intact on the branch.
  - **Why**: after four rounds of live-found regressions (opaque-pop, frost geometry,
    recent-history overlap, gutter exclusion — see NOTES.md) plus a fifth, still-open one
    (Transparent-mode backdrop compositing shipped a NEW hover/click-leak-through-panel bug in
    BOTH modes, and a moving-background regression specific to Transparent), Pryme could not
    reach a confident keep/revert decision from where things stood — every measurement approach
    built this session had already failed to correlate with felt jank, so there was no reliable
    data to weigh the confirmed visual costs against. Verbatim: "I can't decide if I should keep
    this mechanism or go back to less fragile native paint mode... I don't have reliable data...
    Moving these changes to a branch and revert the main to pre-fix would enable us to do A/B
    tests easier."
  - **One clear, already-settled finding from this session, independent of the A/B question**:
    Frosty mode's grab-based backdrop is a REAL, CONFIRMED visual improvement on its own merit,
    separate from whatever paint-suppression itself does. Pryme's own explanation: the OLD
    Frosty behavior faded the gutter/progress-bar area in gradually (a fade the eye adjusts to,
    reads as normal), while a plain paint-suppression proxy without backdrop compositing made
    that same area pop in abruptly (no fade) — jarring specifically BECAUSE it broke the
    expected fade pattern. The whole-area-grab-every-10s fix (this session's final iteration)
    restores a clean, non-abrupt appearance and is "worth keeping on its own merit," Pryme's own
    words — independent of whether paint suppression helps overall jank at all.
  - **The A/B plan for next session, Pryme's own design, not yet built**: keep Frosty mode on
    the grab/paint-suppression mechanism (confirmed visual win, see above); keep Transparent
    mode on NATIVE painting (no proxy, no suppression — it never had a backdrop-compositing
    problem to begin with, and the grab attempt made it strictly worse: a moving background
    where the underlay used to stay fixed, which no other panel in the app does). **Also switch
    Opaque mode to the grab mechanism** (Pryme's own addition to the plan) — Opaque never had a
    translucency/backdrop problem either way, so switching it costs nothing conceptually and
    gives the CLEANEST isolated test of paint-suppression alone (Opaque-native vs. Opaque-grab,
    zero backdrop-compositing complexity in either arm). Comparing felt jank Frosty-vs-Transparent
    (or Opaque-grab-vs-Opaque-native) on the SAME build, switched live, sidesteps the
    cross-build/cross-session trust problem every one of this session's own instrumented
    measurements ran into ("your tests never coincided with what I saw to win my trust on them
    either").
  - **Two known, separate bugs surfaced by this thread, not yet investigated, tracked here so
    they aren't lost**:
    1. A hover-state leak: a Stats tab under the mouse lights up briefly when Book Detail
       closes, in BOTH Frosty and Transparent modes with the grab mechanism active. Pryme's own
       note: this is the SAME SHAPE as an already-known, already-partially-fixed class of bug in
       `transport_bar_blur.py`'s hide/show grab machinery (real clicks/hover landing on
       invisibly-uncovered widgets — see that file's own "INPUT-LEAK FIX" 2026-08-01 comments) —
       "I was able to highlight (and if I remember correctly, even click the transport buttons
       when there was a panel above it)" from an earlier, related investigation. Worth checking
       whether the EXISTING mouse-transparency compensation in `_grab_and_blur` (which already
       exists for the transport-bar's OWN hide/show cycle) is being bypassed or insufficiently
       applied for Book Detail's frost-refresh call specifically, rather than assuming a wholly
       new bug.
    2. Book Detail's slide feels jankier specifically opened from/for a heavily-tagged (~84
       books) context vs. a lightly-tagged one (first reported 2026-09-23, still unconnected to
       any mechanism traced so far). Pryme's own new hypothesis: this may point at Tags'
       widget-per-thumb architecture (`_TagBookThumb`, one real `QWidget` per book in a tag's
       detail grid) rather than anything about Book Detail's OWN slide — i.e. opening Book
       Detail FROM a heavily-populated Tags grid may be paying a cost related to what's
       UNDERNEATH it, not the panel itself. This would connect directly to the already-scoped,
       deliberately-deferred "Tags widget-per-thumb → delegate-model migration" effort (see
       CLAUDE.md's Stats delegate-migration precedent, and this session's much-earlier note that
       this refactor is "a whole work by itself on a new branch... worth doing on its own
       merit"). Not yet tested even informally — a real next step would be checking whether the
       jankiness scales with Tags' own grid population cost specifically, independent of the
       paint-suppression question entirely.
  - **Standing caveat on ALL of tonight's performance work, Pryme's own, worth keeping in view**:
    every measurement, the whole bisect, and this entire paint-suppression thread were built and
    tested on ONE machine (one laptop, one desktop environment — Wayland/KWin). There is no data
    on whether any of this generalizes to other systems, compositors, or hardware — it's
    possible this class of jank is specific to this one environment and not worth chasing
    further as a general Fabulor problem. Not resolved either way; flagged so it isn't
    forgotten as a real possibility before sinking more time into single-machine investigation.

### Transport-bar blur got visibly stuck in the background — one-off, not reproducible, cause unknown
- [2026-09-23] Pryme's own report, verbatim: "I was trying to open Settings or the Library, my
  finger slipped and I pressed right click too fast by mistake. Blur got stuck in the background. I
  can't reproduce it again as I don't know how it happened exactly. A race for sure." Screenshot
  showed the transport bar/cover area frozen with an old blurred frame composited behind the live
  UI, inconsistent with the panel actually open at the time. Surfaced during the same session as the
  general-sluggishness investigation (see the entry below) but is a DIFFERENT kind of symptom — a
  genuine stuck/stale visual state, not felt jank — and is being tracked separately rather than
  folded into that inconclusive investigation.
  - **Not something to chase by reading code and guessing.** Per CLAUDE.md's own standing rule
    ("never substitute a plausible explanation for a checked one") and this exact file's history
    with `transport_bar_blur.py` (a documented, previously-fragile area — see the "Hover-flicker"/
    grab-feedback-loop entries already in NOTES.md), a fix attempted without first reproducing the
    actual mechanism would be exactly the kind of unverified patch this codebase has been burned by
    before. Pryme's own framing: log it, don't attempt a fix without knowing the mechanism.
  - **The actual TODO item: build a synthetic rapid-click stress harness**, not a fix. Needs a
    script (or an in-app diagnostic mode) that fires rapid right-click/panel-open events at
    load-boundary moments — right before, during, and right after a panel's slide animation starts/
    finishes, right before/after `frost_panel_backdrop`'s one-shot grab fires, right at a book-switch
    boundary — specifically trying to catch a race between two panel-open requests or a grab firing
    against a half-torn-down panel state. `is_overlay_open_or_committed()` (`panels.py`) is
    supposed to prevent exactly this class of double-open race (see CLAUDE.md's "DO NOT add an
    overlay-open path that skips `is_overlay_open_or_committed()`" rule) — if a real repro is found,
    check whether it's a gap in that gate specifically, or something in `transport_bar_blur.py`'s
    own hide/show/grab sequence racing against a panel teardown that the gate doesn't cover.
  - No repro yet. Do not schedule fix work until one exists.

### General app sluggishness — intermittent stutter, cause NOT found despite four measurement approaches and a two-month bisect
- [2026-09-22/23] Superseded both of this section's prior entries ("Transport-bar blur's
  `_grab_and_blur` occasionally spikes..." and "Book Detail open cost — confirmed dominated by
  app-wide eventFilter overhead...") — both were provisional leads from mid-investigation that did
  NOT hold up once tested directly against Pryme's live verdicts. Full trace, all four measurement
  attempts, and the six-commit bisect: **NOTES.md, "General app sluggishness investigation"
  (2026-09-22/23)**.
  - Symptom, Pryme's own precise description: intermittent VISUAL STUTTER/JANK during panel-open/
    close slides — explicitly not overall duration, not input lag, not general unresponsiveness.
  - Four different measurements were tried (wall-clock panel-open duration; per-frame
    `QPropertyAnimation.valueChanged` tick-gap; own-process CPU% via `os.times()`; external
    `kwin_wayland`-vs-Fabulor compositor-load sampling) — **every one failed to correlate with a
    live verdict**, including one case where the SINGLE WORST measured frame-gap in a batch was on
    the one book Pryme rated smoothest.
  - A `git worktree`-isolated bisect spanning six commits from tonight back to 2026-07-19 (the last
    commit before the transport-bar blur system existed at all) found the SAME qualitative
    "sometimes smooth, sometimes janky, Stats-worse-than-Tags" pattern at every point tested,
    including the oldest, pre-blur one — arguing against a discrete code regression as the
    explanation. Pryme's own call ending the bisect: "if 7-19 is confusing rather than clean all
    around, that is telling by itself. We won't get anywhere by bisecting further."
  - **The `event.type()` caching fix** (`MainWindow.eventFilter`/`BookDetailPanel.eventFilter`,
    `app.py`/`book_detail_panel.py`) and the `valueChanged`/CPU%/loadavg additions to
    `install_panel_timing_probe` (`panels.py`) both shipped this session regardless — real,
    tested, harmless improvements that survive the investigation's inconclusive outcome, but
    neither explained the symptom.
  - **Genuinely open, not yet investigated**: whether the intermittency correlates with something
    outside every measurement tried (thermal throttling, background I/O, other desktop processes,
    though a structured test with other apps closed still showed "janky everywhere"); whether a
    fundamentally different measurement layer (real screen-capture frame timing, a GPU/compositor
    trace tool external to both Fabulor and Qt) would see something none of tonight's four
    Qt/process-level probes could; whether Pryme's own perception/attention to the issue has
    changed independent of the app's actual behavior (raised, never resolved). Do not re-run any of
    the four failed measurement approaches expecting a different result without new information —
    see NOTES.md for exactly what each one showed.

### Book Detail slide paint-suppression — mechanism landed on its own branch; the real A/B answer is "source, not mode"
- [2026-09-23/24, commits `c640885`, `991d71c`] `PanelManager._wire_slide_paint_suppression`
  (`panels.py`) suppresses Book Detail's per-frame slide repaint cost via a static-pixmap proxy —
  full mechanism, four live-found regressions and their fixes in **NOTES.md, "Book Detail slide
  paint-suppression"**. `[FROST-DEBUG]` diagnostic logging was TEMPORARY and has since been
  removed (see the same session's later commits). The progress-bar-area exclusion decision
  (RESOLVED, not a gap) is unchanged.
- [2026-09-24/25] **The follow-up A/B test is done — see NOTES.md, "Book Detail backdrop-mode A/B
  test."** A real harness (`tools/book_detail_backdrop_ab_test.py`) drove the real app via real
  simulated input across 3 backdrop modes × 3 open-sources, 540 total clean cycles across a
  heavy-load and a cold-idle pass. **Conclusion: backdrop mode barely moves wall-clock time.**
  What DOES move it, consistently, in every mode and under every load condition tested, is which
  panel Book Detail opens FROM: **Stats-sourced opens run ~50-150ms slower than Library- or
  Tags-sourced opens** — this is the exact original report that started the whole investigation
  ("Book details panel opens slower in Stats"), now independently confirmed with real numbers by
  a test built to answer a different question. The earlier "jankier over the 84-book dummy tag"
  observation (below) is superseded by this — it was never really about tag SIZE, it tracks
  which PANEL Book Detail opened from.
  - A small cProfile-enabled diagnostic pass (27 opens, `FABULOR_BOOKDETAIL_PROFILE=1`) found
    Frosty/Opaque and Transparent are slow over Stats for two DIFFERENT reasons, not a
    contradiction (a real correction happened mid-investigation — see NOTES.md for the full
    trace): Frosty/Opaque pay extra `_grab_and_blur` cost compositing through Stats' own
    already-active `visual_area` blur (a documented, existing architectural cost — see
    `_book_detail_frost_rect`'s own docstring); Transparent pays real, unsuppressed live-paint
    cost from Stats' own heavier widget tree. Both point at the same root: **Stats' own panel
    architecture costs more to render than Library's or Tags' does**, independent of backdrop
    mode.
  - [2026-09-25] **Root cause found — see NOTES.md, "Why Stats-sourced Book Detail opens cost
    more."** `StatsRowDelegate.paint()` was checked and ruled out (real but small — fresh
    `QFont`/`QFontMetrics` construction per row, 0.031s/24 calls, not the dominant cost). The
    real mechanism: `StatsPanel.eventFilter` and `hover_tracker.py`'s `ScrollHoverTracker`/
    `GridHoverTracker` both install via `QApplication.instance().installEventFilter(self)`
    (app-wide) rather than scoped to their own widget the way `LibraryPanel` does
    (`self._list_view.viewport().installEventFilter(self)`) — and because Book Detail occludes
    rather than hides its underlay, Stats' `hideEvent` never fires while Book Detail is open, so
    its app-wide filter stays fully installed and taxes EVERY event anywhere in the app for the
    panel's whole open duration. **Correction (2026-09-25): Stats installs exactly ONE app-wide
    filter of its own (`StatsPanel.eventFilter`), not two — `StatsRowListView` never uses
    `hover_tracker.py` at all, confirmed by grep. Tags installs two (`TagManagerWidget`'s own +
    whichever `hover_tracker` class is active). Stats' single filter still outpaces Tags' two
    combined in raw call volume, so filter COUNT alone doesn't explain the full cost ordering —
    see NOTES.md for the corrected picture.**
  - [2026-09-25, commit `e55fdb6`] **SHIPPED**: the same occlusion-guard shape already proven for
    Tags (early-return in `eventFilter` when `book_detail_panel.isVisible()`), applied to
    `StatsPanel.eventFilter`. Risk traced first (the filter's only job — dismissing the "Reset all
    stats" 7s confirmation — already has an independent hard-timeout `QTimer`, so silencing it
    while occluded can't strand anything). Verified with two independent full 270-cycle A/B runs:
    **Stats-sourced Book Detail opens are consistently faster** — ~51-58ms in Transparent mode,
    ~18-21ms in Frosty/Opaque, reproduced closely across both runs. See NOTES.md, "`StatsPanel.
    eventFilter` occlusion guard shipped," for full numbers and the honest caveat: the same two
    runs ALSO showed Library/Tags (a code path this guard never touches) consistently slower by a
    similar margin, with no confirmed cause found (thermal/memory/competing-process all ruled
    out) — kept the guard anyway per Pryme's own call, since it can't logically cause a slowdown
    in code it doesn't touch.
  - **[2026-09-25] Upgraded from "open question" to confirmed, higher-priority, still-open bug —
    this is not just a Book-Detail-open-cost theory anymore.** A live bisect (see NOTES.md,
    "General app sluggishness: live bisect finds a real, precisely-dated regression") pinned
    `hover_tracker.py`'s `ScrollHoverTracker`/`GridHoverTracker` as the exact cause of a real,
    felt Playback-smoothness regression — not confined to Tags or Book Detail. Origin commit
    `a4e3d65` (2026-07-31): both trackers are constructed in `TagManagerWidget._build_ui()`
    (called once from `__init__`, i.e. app startup) and each installed a PERMANENT app-wide
    `QApplication.instance().installEventFilter(self)` with no removal, walking every Qt event
    anywhere in the app — including plain Playback interactions with zero relation to Tags —
    for the whole session, whether or not Tags was ever opened. `4fecc29` (2026-09-22) paired
    `install_filter()`/`remove_filter()` to `showEvent`/`hideEvent`, live-confirmed as a real,
    large improvement ("definitely better than bad 07-31"). **But the fix pairs to
    show/hide, not occlusion** — same gap `e55fdb6` already fixed for `StatsPanel.eventFilter`
    specifically, never applied here. Book Detail occludes rather than hides Tags, so with Tags
    open behind Book Detail, both trackers' filters stay live. This plausibly explains a real,
    smaller residual Pryme reported at the 09-22 checkpoint ("slightly worse than good 07-31 —
    subtle").
  - **[2026-09-25] SHIPPED**: occlusion guard applied to `ScrollHoverTracker.eventFilter`/
    `GridHoverTracker.eventFilter` (`hover_tracker.py`), mirroring `e55fdb6` exactly — both
    reach `book_detail_panel` via `self.parent().window()` (these are `QObject`s, not
    `QWidget`s, so `.parent()` reaches the owning `TagManagerWidget` first, mirroring that
    file's own existing `self.window().book_detail_panel` lookup). 707/707 tests pass, no
    regressions. **Also a real, important confound surfaced and checked before shipping** (see
    NOTES.md for full detail): the historical bisect that pinned `a4e3d65` ran every "old"
    build on TODAY's kernel/Mesa, never the version actually live at that commit's date.
    Checked `/var/log/zypp/history*` directly — openSUSE Tumbleweed kernel updated ~13 times
    and Mesa-libGL1 updated on a similar cadence between June and now, with real version bumps
    landing on 07-30 (one day before the pinned regression), 08-02, 08-05, and 08-14 (all
    inside or adjacent to the bisect's own window). The code-level bug is real and now fixed
    regardless, but system drift cannot be ruled out as ALSO contributing to the felt
    slowdown. Live-tested post-fix: "Playback opens normally... possible [improvement]... still
    not perfectly smooth" — the expected, honest result given the confound, not a sign the fix
    failed. No further action planned on this specific thread unless new evidence reopens it.
  - **[2026-09-25] Tags > Stats > Library Book Detail jank ordering QUANTIFIED and root-caused
    at the mechanism level — genuinely understood now, but NOT closed.** 21 real, live-logged
    Book Detail opens (via the existing `_wire_timing_probe`/`_wire_event_filter_cost_probe`
    instrumentation, reading `platformdirs.user_log_dir("fabulor")`'s `fabulor.log` directly —
    NOT stdout, which the app never writes to): Library avg jank ratio 0.39/82% CPU, Stats
    0.66/99% CPU, Tags 0.82/103% CPU. Matches Pryme's very first report of the whole night.
    Isolated benchmark (`QApplication.sendEvent` through a bare `QObject.eventFilter`, no probe,
    no guard): **~2.3µs/event with zero app-wide filters installed vs. ~17.35µs/event with one**
    — a ~15µs marginal cost per installed app-wide filter, PER EVENT, that is fixed PySide6/Qt
    C++↔Python marshalling overhead, paid regardless of what the filter's Python body does.
    Library has zero app-wide filters active; Stats has one (occlusion-guarded); Tags has up to
    TWO simultaneously (`TagManagerWidget.eventFilter` + one hover tracker, both
    occlusion-guarded this session) — each independently taxing every one of the hundreds of
    app-wide events that fire during a single panel slide. This is why the occlusion guard above
    helps (each filter is cheap once occluded) but cannot close the gap to Library (Qt still
    dispatches to every installed filter at all, guard or no guard). **Not started, and not a
    small follow-up**: closing this further needs either a hover-tracking mechanism that doesn't
    require an app-wide filter at all (the module's own `hover_tracker.py` docstring already
    records that the obvious narrower-scope alternative — viewport/scroll-area level — was tried
    and confirmed NOT to work, since row/cell events land on the rows themselves, not any
    ancestor a narrower filter could watch), or reducing how many app-wide filters can be live at
    once (would need checking against every live-reported bug each filter currently fixes — Tab/
    Backtab interception, click-outside detection, keyboard handling — before removing any of
    them). Full measurement detail in NOTES.md.
  - **[2026-09-25] Correction, same night, caught by Pryme directly: the mechanism above explains
    only the TAGS-specific escalation, not the original Stats-vs-Library gap.** Pryme: "we had
    these issues, especially the book details slowness, before these filters were implemented
    though" — correct. This session's own earlier bisect data (`6002e4d`, 2026-06-11, seven
    weeks before `a4e3d65`/the hover trackers existed) already had Pryme reporting Book Detail
    "just as bad as today when opened from the Stats, but better from the Library and the Tags"
    — Tags was BETTER than Stats at that point, the opposite of tonight's ordering. The real
    fit for the ORIGINAL gap: `StatsPanel.eventFilter` (a separate, Stats-specific app-wide
    filter, unrelated to the hover trackers) was introduced by `8257546` at 01:41 on the SAME
    day as the `6002e4d` build tested (confirmed via `git merge-base --is-ancestor`, i.e.
    already present in that build) — plausibly the real, seven-week-older cause of Stats being
    worse than Library, independent of anything shipped tonight. The hover trackers (07-31) are
    a separate, later effect that pushed TAGS specifically from better-than-Stats to worse than
    both — not a restatement of the same cause. `StatsPanel.eventFilter`'s own real per-call cost
    (as opposed to the generic ~15µs synthetic-filter benchmark above) has not been separately
    measured. Full correction in NOTES.md.
  - **[2026-09-25] Third correction, same night: a controlled retest shows "Tags worst" itself
    doesn't hold up.** Extended `_book_detail_probe_context()` (`panels.py`) to log open/close
    direction and, for Tags, the exact tag name + live book count, then had Pryme redo the test
    deliberately varying tag size (3/4/19/84 books). Isolated to opens only: Library still
    clearly best (0.56 jank ratio), but Stats (0.64 jank, 102.6% CPU) vs. Tags (0.76 jank, 98.0%
    CPU) now DISAGREE across metrics — jank ratio says Tags worse, CPU% says Stats worse. Worse
    for the size theory: Tags' jank ratio does NOT scale with book count at all (3 books = 0.84
    jank, the WORST; 19 books = 0.69, the BEST; 84 books = 0.78, in between) — directly confirms
    Pryme's own observation that grid size isn't what's driving Tags' variance. **Standing
    conclusion, honestly: Library is reliably best; Stats-vs-Tags cannot currently be ordered
    with confidence; tag size is ruled out as Tags' variance driver.** Not yet identified: the
    actual driver of Tags' open-to-open variance. 707/707 tests pass after the probe extension.
    Full data and analysis in NOTES.md.

### Book Detail panel's tab bar — not wired into the shared `_kbdnav_active_panel_key` mechanism
- [2026-09-15, scope corrected 2026-09-17] Still true and unrelated to the (now implemented, see
  TODO_ARCHIVE.md) tag chip grid navigation: Book Detail's own tab bar was never wired into the
  shared `_kbdnav_active_panel_key` mechanism (`MainWindow`) the way
  Settings/Speed/Sleep/Sprint/Stats were, so it gets no `kbdnav` property or arrow-key handler for
  switching tabs by arrow key specifically (Left/Right via `keyPressEvent`'s own `_cycle_tab`
  still works today, just not through the shared mechanism) — cosmetic/consistency gap, not a
  functional block. Small enough to fold into whatever next touches this file's keyboard
  handling, rather than warranting its own dedicated pass.

### Cover/metadata scan gaps (batch logged 2026-09-17, need reproduction)
- [2026-11-18] SMALL, not urgent: `db.py`'s path-prefix queries (`restore_books_under_path`,
  `remove_scan_location`, `get_visible_book_paths_under`, and the one at ~line 590) match with
  `path LIKE (prefix + '/%')`. The separator is right, but `_` in `LIKE` matches any single
  character, so a location or folder name containing `_` also matches siblings that differ only at
  that position (`/a/Book_1/%` matches `/a/BookX1/...`). Rare in practice. Fix: `substr(path, 1,
  len) = prefix` or `LIKE ... ESCAPE`. Found while writing the book-identity spec, whose own new SQL
  avoids `LIKE` (spec 4.4).
- [2026-09-17, SEQUENCED behind the ID refactor 2026-09-18] POSSIBLE BUG, needs repro: changing a
  book's cover image file outside the app is not reflected in the library after a rescan — only
  after a full app restart. Suggests the cover cache (`_cover_cache`/`_sized_cover_cache`, see
  CLAUDE.md's cover-caching rules) isn't being invalidated on a rescan-detected cover change, only
  ever read fresh at process start. Needs a live repro (change a cover file, rescan, observe) before
  diagnosing further. **Deliberately deferred until after the content-hash book-identity refactor
  (see the folder-move item below) lands, Pryme's own call, 2026-09-18: the cache is keyed by
  `book_id`, and any fix here needs to reliably tell "same book, cover file changed" apart from
  "different book, coincidentally same path" — exactly the identity ambiguity the ID refactor
  exists to resolve. Fixing this first risks either a narrow patch that gets thrown away once the
  refactor lands, or accidentally reinforcing more path-keyed logic that then has to be unwound.**
- [2026-09-17, ESCALATED to BLOCKING 2026-09-18, IN PROGRESS 2026-11-18 on `feature/book-identity`]
  **Design: [review/Spec_261118_book_identity.md](review/Spec_261118_book_identity.md).** Correction
  from the 2026-11-18 repro: history is not deleted but detached onto the old, now-hidden row; the
  fix keeps the integer `books.id` and relinks the row's path instead of content-hash re-keying.
  Original entry: BUG: moving a book's folder to a different path is
  not picked up by the scanner — the book has to be manually deleted from the library and rescanned
  from the new location. **Confirmed live by Pryme (2026-09-18): tags and listening sessions do NOT
  survive that manual delete-and-rescan — real data loss on an ordinary user action (reorganizing
  folders), not just an inconvenience.** Planned fix direction (Pryme's own call, 2026-09-18): move
  the library's identity model from path-keyed to an ID based on a content hash, so a book is
  recognized as the same book after a folder move/rename regardless of its current path. This is a
  large refactor — path is currently the identity key threaded through `books`/`book_tags`/
  `listening_sessions`/`book_events`/`book_covers`/`book_files`, the scanner's `known_paths` dedup,
  every soft-delete flag (`is_deleted`/`is_excluded`/`is_missing`), and the stats queries' `book_id`
  vs. `book_path` dual-write pattern (see CLAUDE.md's "DO NOT join `book_events` directly..." and
  the soft-delete-flags section) — touches most of `db.py` and `library/scanner.py`. Needs its own
  dedicated design/implementation session, not a quick patch. **Reminder for whoever picks this up:
  the "cover image changed outside the app" item directly above this one was deliberately sequenced
  to follow this refactor rather than being fixed independently — once book identity survives a
  path change, revisit that item as a natural, much simpler follow-up.** **Also read the
  2026-10-20 entry directly below before designing the ID:** it is the inverse of this bug, and
  it constrains what the content hash may cover. **The refactor must also produce the per-book
  freshness check ("has this book's content changed?"), not only identity** — the change-aware
  scan entry below depends on it and should not grow its own.
- [2026-10-20, DOCUMENT ONLY — no fix until the identity design is settled, Pryme's call] BUG:
  metadata changed inside an M4B outside the app is not always picked up. Pryme's live case: he
  recreated several M4Bs with a corrected narrator tag, folder and file names unchanged. Deleted the
  old folders, rescanned, put the new folders (same names) back — the app still showed the old
  narrator. Pryme's read: the DB already holds that folder path's metadata and doesn't care what's
  inside the files. **This is the inverse of the folder-move bug above, and the same root:** path is
  identity, so moved content looks like a new book (history lost), and changed content at an
  unchanged path looks like the same, unchanged book (new metadata ignored).
  - **Verified in code (2026-10-20, read only, no repro run):** a non-force scan skips every path
    already in the DB, whatever its flags (`scanner.py:121`, `known_paths` from the unfenced
    `get_all_book_paths()`) — tags are never re-read for a known path. Adding a scan location runs
    a NON-force scan (`library_controller.py:89`/`:124`); only the Rescan button forces
    (`:134`/`:136`). A forced rescan does re-read tags, but the upsert keeps the old narrator when
    `narrator_locked` is set (any earlier in-app edit of that field locks it) or when the new tag is
    empty (`COALESCE(NULLIF(excluded.narrator, ''), books.narrator)`, `db.py:355`/`:377`; title/
    author/year have the same lock guard).
  - **Not verified:** which kind of scan Pryme's sequence actually ran at each step, whether those
    books had a locked narrator, and whether the edited tag is one the scanner's narrator priority
    chain reads at all. Any of the three alone would explain it; a repro with the log open would
    tell them apart.
  - Same cache question as the cover item above: even when the DB row does update, check whether
    anything already in memory (library model, Book Detail) shows the stale value until restart.
  - **Design input for the identity refactor:** a content hash fixes the folder move only if it
    survives the edits a user legitimately makes. If the hash covers the whole file, re-tagging or
    re-muxing an M4B changes it and the book would read as NEW — losing its history the same way a
    folder move does today. So the refactor has to answer two questions, not one: "is this the same
    book?" (identity — needs something stable across moves AND re-tags) and "has this book's content
    changed?" (freshness — e.g. file size + mtime per file, to decide when to re-read tags without a
    full forced rescan). It also has to decide what a re-read does to locked fields: today a lock
    silently wins over the file, which is right for a user's in-app edit but wrong if the user
    fixed the tag in the file on purpose. The scan-design discussion that started here now has its
    own entry below ("Change-aware scanning + a Full scan affordance").
- [2026-12-23, after 2026-12-30] **Delete `fabulorenv-conda/`** (the old conda venv, kept for
  rollback) if the system-Python venv has caused no problems by then: `rm -rf fabulorenv-conda`.
  Pryme's call; the rebuild itself is in TODO_ARCHIVE.md.
- [2026-12-22, DEPENDS ON the identity refactor] Notice moved book folders without a Rescan: a
  failed-open retry, a small scan at launch, then a watch on the scan locations.
  **Design: [review/Spec_261222_folder_watch.md](review/Spec_261222_folder_watch.md)** (revised
  after review the same day). Why: a relink only happens at a scan, so renaming the playing book's
  folder without a Rescan fails at its next file open (Doctor Zhivago at a VT boundary, The God
  Engines on a long MP3 seek, live 2026-12-22), and a moved last-played book needs Rescan +
  relaunch. Scope (Pryme): watch the location paths only, not inside book folders (Qt's directory
  watch doesn't see tag edits). Order: write `content_sig` at extraction (no backfill), split
  `run_scan`, failed-open retry + "let it play" for a deleted playing book (also on Rescan), launch
  small scan with last-book restore, then the watcher. Blocked on Pryme's live check that a deleted
  file keeps playing through the FUSE NTFS mount (before the retry step). Replaces the earlier
  "folder watch ditched" decision (CLAUDE_CHAT_INDEX.md).
- [2026-12-22] BUG, confirmed in code, not yet seen live: listening after a Restart isn't recorded
  until the next pause and play. The Restart branch of `toggle_play_pause` closes the session and
  reloads the book playing (`load_book(start_paused=False)` + `ungate_play`), but nothing on that
  path calls `session_recorder.open()`; the only opens are in the resume branch, the sleep and
  sprint starts, slider release and a forced-play chapter pick. Fix: open the session once the
  restarted book plays. Found by the folder-watch spec review (step 3), not fixed then by request.
  Related, seen in the real-app test driver (2026-12-22), unverified at a real end of book: a
  Restart pressed on a paused book (not at EOF) came back paused, since `load_book(start_paused=
  False)` doesn't clear mpv's pause (Pryme's finding in the step 3 review). Check whether a
  Restart at EOF plays before fixing both together.
- [2026-12-22] Low priority: full support for non-UTF-8 (e.g. Latin-1) file and folder names on
  Linux. Python reads them as text with surrogate characters and SQLite rejects those. Since
  2026-12-22 such books are skipped with a `[SCAN-SKIP]` warning instead of failing: a book folder
  with such a name (skipped in Phase 1, counted in `skipped_dirs`) and a multi-file book with such
  audio names. A Latin-1 cover image and a single-file book with a Latin-1 audio name are indexed
  normally (`0e18964`). Before that, one such folder made the scan's final write raise: nothing was
  saved and `finished` was never emitted, so no later scan could start (confirmed by Pryme; every
  scan now finishes, reporting "Scan failed." on an unexpected exception). Full support would store
  such paths as `os.fsencode` bytes, touching every path column. Rare on a drive written from
  Linux; more likely with files copied from old Windows/FAT media.
- [2026-12-22] Low priority, not a playback bug: stale `book_files` rows. They are rewritten only
  when a folder still has more than one audio file (`scanner.py`, `len(audio_files) > 1 and
  book_files`), so a two-file book reduced to one keeps a row for the lost file (and a multi-file
  book whose files all lose their duration keeps stale rows). Playback is unaffected:
  `_resolve_playlist` returns a lone audio file before reading `book_files` (Pryme checked a two-file
  book reduced to one). Fix when convenient: delete the book's rows when the extraction produces
  none.
- [2026-10-20, DEPENDS ON the identity refactor above — kept separate on purpose] Change-aware
  scanning + a "Full scan" affordance. Not a release blocker on its own (speed/UX, no data loss),
  but it builds on the freshness check the refactor must produce, so design the two in the same
  session and ship them as two steps: identity + freshness first, then this. Split rather than
  merged into the Blocking item so Blocking reflects only the data-loss risk, and so the
  refactor (already most of `db.py` + the scanner, in a regression-prone area) doesn't also
  carry UI work.
  **The problem (Pryme, 2026-10-20 — open, not decided).** Pryme's problem with
  today's scanner: the Rescan button re-extracts EVERY book, so a 3000-book library waits for
  3000+1 to add one book — but scanning only new folders isn't right either, since a user may
  genuinely want everything re-read. Two buttons (soft "changes only" + full) were considered and
  disliked: overkill for a regular user, who won't know which does what. A startup soft-scan
  existed earlier and was removed — it hitched the flow animation, and it was never a real
  answer anyway (changes made while the app stays open went unseen until a manual scan).
  **Claude's proposal (unmeasured):** one Scan button that is change-aware. Every scan already
  walks every folder (Phase 1, a directory listing); the cost is Phase 2, which opens every audio
  file (mutagen, cover extraction, thumbnails). With a per-book freshness fingerprint stored at
  extraction time (file list + size + mtime per file), Phase 2 runs only for new folders and
  folders whose fingerprint changed; missing-folder detection (a set difference, cheap) runs on
  every scan instead of force-only. That makes the one button both fast and correct, so the user
  never has to choose. A full re-read stays available as a repair tool, not a peer of Scan — e.g.
  a "Full scan" (name and placement settled below — the "Rebuild library" wording first floated
  here was rejected), somewhere out of the everyday path. Must be
  measured at 3000-5000 books (CLAUDE.md scale rule) before trusting "the walk is cheap" —
  especially on a USB drive or network mount, where per-folder listing is not free. Caveat the
  fingerprint can't see: a tag edited in place with mtime preserved (some taggers can do this);
  the repair tool covers that.
  - **Full-scan affordance (Pryme + Claude, 2026-10-20 — direction agreed, details open).** The
    Library settings tab has no room for another row (confirmed by Pryme's screenshot — the tab is
    full down to the Excluded Books section). Agreed shape: **two ways in, one for those in the
    know.** (1) Discoverable: after every scan, the status banner (the "Library updated: N books."
    strip) reports what changed — e.g. "2 added · 1 removed" — and offers a differently styled
    "Full scan" call to action on its right. It shows after a no-change scan too, which is exactly
    when someone expected a change and didn't get one. Precedent: the banner already carries an
    inline action (the EOF revert button). (2) Direct: right-click on Rescan opens a one-item
    "Full scan" menu — hidden, but fine as a shortcut once the banner path exists, and it covers
    wanting a full scan without sitting through the quick one first. Rejected: a split-button
    sliver on Rescan (cramped in a 300px row, and puts a slow rare action one mis-click from the
    everyday one); a hover popup (Pryme isn't a fan).
    - **Naming:** NOT "Rebuild library" (implies starting over, i.e. excluded books coming back)
      and NOT "Re-read all books" (in an audiobook app it reads as telling the listener to
      re-listen — Pryme's catch). Working name: "Full scan".
    - **Excluded books stay excluded** under a full scan — Pryme's call, and it's what today's
      forced Rescan already does (`is_excluded` is sticky through upserts; only the Excluded Books
      popup restores). Full scan = today's forced Rescan semantics, nothing more.
    - **Unchecked:** whether the banner fits a counts message plus an action at 300px wide, and
      how long it stays visible after a scan. Pryme still weighing whether the two-step banner
      path is too cumbersome.
    - **SUPERSEDED 2026-11-18 (Pryme):** no Full scan button on the post-scan banner (running a
      quick scan first to reach it is odd). Right-click on Rescan runs a Full scan directly, no
      menu. Discoverability: a one-time hint popup explaining the right-click, with a Dismiss link;
      once dismissed it never shows again. The banner may still report counts. Not designed
      further yet.
  - **Fingerprint checks at the moments that matter (Pryme, 2026-12-22).** Moved here from the
    folder-watch spec when watching inside book folders was dropped (Qt's directory watch doesn't
    see tag edits). Compare a book's `content_sig` with its folder and re-read it only if it
    changed: when Book Detail opens or the book loads (one folder, off the main thread), and on
    Rescan for the whole library. Catches edits made while Fabulor was closed too. Gap: the
    Library list can show an old title or cover until one of those runs. A background check at
    launch only if measured cheap on the real drive.
    - **Measured and planned 2026-12-23** (`review/Report_261223_fingerprint_check_cost.md`,
      `review/Plan_261223_change_aware_rescan.md`): checking all 474
      folders takes 0.16 s warm on Pryme's drive, 0.504 s cold, and 0.3 s for 5000 synthetic
      books. Approved with changes 2026-12-23; steps 1-5 and 7 built, step 6 (the locked-field
      notice) is its own round. Plan: a launch-time check of every book on its
      own thread outside the scanner (replaces the one-day `compare_recent`), Rescan as the same
      check plus new and missing books with counts, right-click for a Full scan, `"!"`-marked
      fingerprints for unreadable books, a second time-shift-proof fingerprint for FAT/exFAT, the
      loaded book's labels and cover updated after a re-read, and the locked-field notice.
  - **A changed file tag vs a locked field (Pryme, 2026-12-22; record only, don't build yet).** The
    lock wins. Book Detail shows the file's value with a one-click accept, but only when that value
    has changed since it was last read, not whenever it differs from the locked one. Needs the
    last-read file value stored per field. Accept takes the file's value and removes the lock.
    Dismiss hides the notice until the file's value changes again.
- [2026-09-17] TEST, minor: add a deliberately corrupted image file as a book's cover and confirm
  the app handles it gracefully (no crash, some sane fallback) rather than assuming it does. Not a
  known bug — a gap in test coverage to close.

### Carousel/blur edge cases around book removal (batch logged 2026-09-17, need reproduction)
- [2026-09-17] BUG, visual, minor, needs repro: the no-book carousel's blur shows half-static/
  half-scrolling when the currently-active book is deleted. Also check what happens if that book's
  path is later rescanned (does the carousel recover cleanly, or does the stale-half persist).
  Possibly related to the already-tracked "Garbled backdrop after excluding the playing book from
  Book Detail" entry (see "Blur grab hide/show side effects" above) — that entry's own symptom
  (frosted region half-stale, half-live after excluding the playing book) sounds similar enough
  that these may be the same underlying issue reached via a different removal path (deleted outright
  vs. excluded from Book Detail); check for overlap before treating as fully separate.

### VT missing-file handling — design already covers most of this (see "VT / seek / progress tracking")
- [2026-09-17] Pryme's own restated version of the already-designed-but-unimplemented VT
  missing-file handling: count and compare audio files before loading, show a sticky banner on
  discovery, enter no-book mode, offer to rescan-and-rebuild or remove. This matches the existing
  "VT missing-file handling — consolidated design" entry's three parts almost exactly (load-time
  count comparison, sticky banner with Dismiss/Rescan actions, unload-on-discovery) — see that
  entry (VT / seek / progress tracking, and its fuller Pending write-up) rather than duplicating a
  second design here. Logged as a pointer, not a new entry, so the existing design stays the single
  source of truth for this feature.

### Not-yet-decided small features (batch logged 2026-09-17)
- [2026-09-17] Custom mouse pointers — feature, visual, minor. No design yet.
  - [2026-11-16] Tooltip clearance must follow the pointer's size. The in-window tooltip
    (`ui/app_tooltip.py`) sits a fixed `_BELOW_CURSOR = 20` px below the cursor hotspot (or
    `_ABOVE_CURSOR = 6` above it), sized for a default arrow. Pryme's large system pointer
    overlaps the tooltip's top edge (screenshots 2026-11-16, Heatmap). When custom pointers
    land, derive these two offsets from the app's own pointer image (its height below the
    hotspot) instead of the constants. Deferred until then on purpose: the right numbers
    depend on the pointer design.
- [2026-09-17] A fourth theme-shuffle mode that updates the theme pool based on the current book's
  cover colors (distinct from the existing "Cover art based theme" Off/With pool/Exclusive modes,
  which apply the cover's colors directly rather than using them to pick pool members) — feature,
  visual, minor, not decided.
- [2026-09-17] Hide the Themes-tab interval row entirely when only one theme is selected in the
  pool (an interval is meaningless with nothing to rotate to) — feature, visual, minor, not decided.
- [2026-09-17] Volume slider color steps based on the current volume level (e.g. color shifts as
  volume increases) — feature, visual, minor, not decided.
- [2026-09-17] Series information in Book Detail, after the Year field — feature, QOL, not decided.
  Library has the horizontal space; Book Detail's Year field is fixed-width and short enough that it
  works invisibly-until-populated, but Series would face the same "empty most of the time" problem
  without an obvious place to hide when unused. Needs feasibility/layout thinking before deciding,
  not just a yes/no.

### Listening Sprint backward-seek compensation doesn't net forward+backward excursions
- [2026-08-11] The pure tick-to-tick `_last_known_pos` diff in `SprintPanel.update_sprint_state`
  can't tell a genuine rewind from "seeked forward then came back" — seeking forward 20 minutes then
  back to the same spot on a 10-minute sprint currently inflates it to ~30 minutes, since the diff
  has no memory of the position before the forward jump. Needs the detector to track more than one
  prior sample (e.g. a high-water mark, or the position at each direction change) rather than a
  single previous-tick value. Deliberately shipped gated behind a config toggle
  (`sprint_backward_seek_compensation`, default Off) rather than fixed — see NOTES.md 2026-08-11 for
  the full mechanism and the earlier (already-fixed) wall-clock/audio-position unit-mismatch bug in
  the same feature.

### Right-click / theme-restyle performance
- [2026-08-02] Theme-apply ordering/deferral proposed for book-switch flow stutter (cover-theme on) — directional (A→B stutters, B→A doesn't), root cause not instrumented yet
- [2026-08-02] **ROOT CAUSE FOUND:** ANY `mw.setStyleSheet()` call costs **~436ms live** (offscreen harness reads ~25% high) regardless of argument — full sheet, 1 rule, identical string, and EMPTY string all measure the same; Qt does not no-op an identical sheet and clearing is not cheaper. Cost tracks VISIBILITY (~22% higher with the four heavy panels shown, at identical widget count). **(A), (E) and (F) are all now dead** — splitting the sheet saves nothing, emptying the root saves nothing (the 8ms figure was a measurement error), and E's guard sites fire only 1-5×/session while the existing no-op guard already catches 44. **The "depth is the multiplier" framing needs re-checking**: `review/Investigation_260802_restyle_cost_depth_and_narrowing.md` (same day, later) measured depth flat over a 2-month window across this exact codebase — re-verify against current widget-tree depth before treating depth reduction as the remaining lever; the Stats delegate migration (2026-08-05..09) may have already addressed the VISIBILITY lever instead. See NOTES.md 2026-08-02
- [2026-08-02] Settings dismiss with a preview showing blocks ~600ms before the slide starts (vs ~1.2ms without) — same root call; a timer-fallback fix is NON-VIABLE (the wait is synchronous; the snapback fade never renders a frame)
- [2026-08-02] Stats refactor has TWO restyle levers, not one: reduce nesting DEPTH **and** reduce how many widgets are VISIBLE at once (~22% swing on its own, measured at identical widget count) — but see the depth re-check note directly above before assuming depth is still the open half
- [2026-08-01] NEXT: first restyle after launch is 87ms, every later one ~410ms — a deterministic 4.7x step, reproduced across launches; bisect what runs in between (deferred pass / load_book / LibraryPanel.refresh 382 books / cover art)
- [2026-08-01] Blur on/off and fade 0/750/1500 RULED OUT by a 120-sample matrix — the ~580ms floor is independent of both
- [2026-08-01] RE-MEASURED at ~700-900ms, ~3x the figure below: `mw.setStyleSheet(base)` ~460ms + settings/speed/sleep panels ~215ms = 95% of it (NOTES.md)
- [2026-07-29] App-wide performance pass needed — theme restyle measured ~205-265ms per hover/click
- [2026-07-28] ~250ms full restyles during ordinary interaction — caller not yet identified
- [2026-07-20, untriaged, to be measured] General responsiveness reported slow after the
  (now-closed) theme-bleed fix — Pryme's plan is to measure it at some point to check if it's
  responsive enough, not yet done

### Blur grab hide/show side effects
- [2026-08-18] **`chapter_preview_label` frost redraw: faint border can linger after the preview
  fully fades, even after the fresh-grab fix (`0d39b38`).** Deprioritized by Pryme, not chased
  further this session — confirmed live to cause no further update/hitching cost, and not visible
  under a real (non-transparent) panel background, so the cosmetic residual itself is the only open
  question. If picked up: the fresh-grab-on-clear fix (see `_paint_preview_label`'s epsilon branch,
  `transport_bar_blur.py`) replaced a stale-snapshot restore and fixed most cases, but Pryme reported
  it "still there" at least once after that fix was live — not yet traced to why the fresh grab
  itself would leave a residual (candidates, none checked: the grab landing on a frame that hasn't
  fully settled post-fade; the rate-limit window (`_SUPPRESS_PREVIEW_S`, 0.080s) delaying the clear
  tick long enough that something else re-composites over it first). Full trace: NOTES.md, 2026-08-18.

- [2026-08-14] **Re-measure `_GRAB_FEEDBACK_SUPPRESS_S`.** Live again as of the 2026-08-15 revert
  above — the panel hide/show cycle this guard was sized against is back (it was briefly absent
  2026-08-14–15 while the grab source was content_container). Not re-tuned in the 2026-08-15 revert,
  deliberately, so this measurement is still needed: re-run the `FABULOR_GRAB_TRACE=1` accepted-paint
  histogram against the current code (`main_window` grab, panel hide restored) and confirm the 50ms
  deadline still misses by the same 8-15ms margin the 2026-08-14 measurement found, before deciding
  whether to widen it or replace it with state-based suppression.

- [2026-08-14, pre-existing, not a regression] The padding comment in `_grab_and_blur` claims 4x
  blur radius "fully converges corner alpha to 255"; measured corner alpha is actually **253** at
  DPR=1 — verified identical on the pre-change code path, so this is an inaccuracy in the original
  2026-07-19 measurement, not something this change introduced. Center alpha is a correct 255. Left
  alone as out of scope; worth a look only if edge tinting is ever reported.

- [2026-08-15] **Re-measure per-source suppress windows after the panel-hide removal.**
  `_SUPPRESS_MARQUEE_S=100ms` (and the other three windows) are test values chosen to match the
  category table handed down for this pass, not calibrated against a live histogram the way
  `_GRAB_FEEDBACK_SUPPRESS_S` originally was. Re-run `FABULOR_GRAB_TRACE=1` against real usage
  (marquee running, time labels during playback, slider during a real chapter) before treating any
  of the four as settled. Related to, but distinct from, the existing `_GRAB_FEEDBACK_SUPPRESS_S`
  re-measurement entry above — that guard gates whether a SCHEDULED grab executes; the per-source
  windows gate whether a dirty event schedules one at all. Both may need separate tuning passes.

- [2026-08-15] **Implement proportional slider rate.** `_DirtyRectTracker.set_chapter_duration()`
  exists as a stub (`self._chapter_duration_s`, written but never read) — the slider category is
  fixed at the `_SUPPRESS_SLIDER_S` (200ms) floor regardless of chapter length. The real formula
  (`_slider_suppress_s()`, linear scale between a 120s-or-shorter floor and a 1800s-or-longer
  ceiling of 15s) was specified but deliberately not wired in this pass. Blocked on an injection
  point: confirmed at Checkpoint A that `PanelManager` has no chapter-change signal and holds no
  player reference, so chapter duration cannot reach `set_chapter_duration()` without either (a) a
  new signal path added to `PanelManager` (explicitly out of scope — "do not add a new signal
  path"), or (b) a forwarding call from `app.py`'s real chapter-change path
  (`player.chapter_changed` → `_update_chapter_label_from_index`, app.py:483), which was out of
  scope for this pass ("app.py is not touched"). Whoever picks this up needs to either extend scope
  to app.py for one forwarding call, or get a different injection point approved first.

### Garbled backdrop after excluding the playing book from Book Detail (SYMPTOM FIXED, ROOT CAUSE UNCONFIRMED, 2026-08-14)

**STATUS (updated 2026-08-14, end of session):** the artifact no longer reproduces on branch
`fix/book-detail-blur-park` — Pryme confirmed it gone. It is kept open because the fix was arrived
at by *acting on* the lead below, never by probing the clip rect to confirm that lead was the
mechanism. So the symptom is gone and the diagnosis is still an inference.

What landed, both on this branch:
- `63838bc` — recomputes the blur clips and drops the parked frame when the layout reflows under an
  open panel. This is the "clip boundary in the wrong place" lead described at the bottom of this
  entry, acted on directly.
- `d52be3a` — fades the `visual_area` blur back in when the layout reflowed under the panel, fixing
  the crisp-then-snap that surfaced once the clip was corrected.

**Before closing this, do the probe the entry already asks for**: log the `visual_area` clip rect
and blur radius at removal time, and confirm they were in fact wrong pre-`63838bc` in the way
predicted. Without that, a future regression here will re-open a bug whose cause was never actually
verified — and this session already recorded three separate mechanisms that were probe-confirmed to
execute correctly while the artifact persisted, so "the fix worked" is weaker evidence here than
usual.

---

**Original entry (2026-08-14), kept verbatim for the ruled-out list:**
**Repro:** play a book, open Stats, wait for the blur to settle, open Book Detail on that book,
exclude it via the trash button (Book Detail stays open — `_on_book_detail_removed` only closes it
for `context=='library'`), then close the panel.

**Symptom (Pryme's words):** the top part scrolls without blur while the bottom is stale from the
open, showing the half speed button and the transport buttons blurred. Then it catches up and shows
the full blurred scrolling carousel. Only the garbling is wrong — the frosted scrolling afterwards
is correct.

**Three candidate mechanisms were each ruled out BY PROBE, not by reasoning.** Do not re-propose
any of them without new evidence:
1. *The carousel's own blur clip* — `blurred_panel()` returned the underlay (Stats) instead of Book
   Detail, giving an empty clip. Fixed, artifact unchanged. Reverted (`7251782`).
2. *The parked transport frame* — `force_refresh_now` no-ops while parked, so the frozen frame
   survived. Fixed via a `_parked_frame_invalid` flag; probe confirmed the branch fires
   (`parked=True`, no follow-up grab) and the artifact was unchanged. Reverted (`b15b76a`).
3. *The Book Detail panel frost* — `frost_panel_backdrop` grabs once at slide-finish and never
   refreshes. Dropping it on invalidation was implemented and probe-confirmed to run
   (`frosted_panel='book_detail_panel'`, cleared, never re-grabbed). Artifact unchanged. Not
   committed.

**So the image is held by something not yet identified.** Unchecked candidates: Book Detail's own
QSS background (`QWidget#book_detail_panel`, themes.py ~4019 — the panel sets
`WA_StyledBackground`), the `visual_area` clip rect during that specific transition, or a cached
pixmap elsewhere.

**CORRECTION (same session, after comparing against `main`): this is NOT reachable on main.** An
earlier version of this entry claimed it was; that was an assumption, never tested, and it is
wrong. Checked live on `main`: panel closes, carousel scrolls sharp, blur fades in cleanly — late,
but coherent, and Pryme calls it acceptable-if-not-ideal. The artifact is branch-specific.

**What that comparison points at, and it is the most promising lead — but UNVERIFIED.** `main`'s
`_suspend_blur_for_book_detail` does four things at open; the branch keeps only the first two
(`b94a315` deliberately removed the other two):

    self._clear_transport_bar_blur()      # branch: park_for_panel() instead
    self.blur_animation.stop()            # branch: kept
    self.blur_effect.setBlurRadius(0)     # branch: REMOVED
    self._clear_visual_area_clip()        # branch: REMOVED

So on the branch, when the book is excluded, the `visual_area` blur is still LIVE at radius 10 with
its clip still describing the Stats panel — which is gone, with the carousel now in that region.
"Top part scrolling without blur, bottom stale" reads like a clip boundary in the wrong place
rather than a frozen snapshot, which would also explain why all three snapshot fixes above changed
nothing. **Probe the clip rect and radius at removal time before writing any fix.**

Note the tension if that lead is right: removing those two lines is exactly what fixed the original
crisp-flash complaint (`b94a315`), so the fix is NOT to restore them. It would be to clear or
recompute the clip when the underlay goes away.

**The deeper question Pryme raised, worth settling first: why is anything grabbed here at all?**
`ClippedBlurEffect` is a live paint-time effect that follows moving content — it is what keeps the
carousel scrolling frosted on `main`. The grab-and-blur overlay exists only because `visual_area` is
inset 10px and does not contain the transport bar, and because a panel parented to `main_window`
sits in a different subtree — i.e. it is a workaround for widget-tree geometry, not a statement
about how blur should work. For Book Detail over Stats, most of the frosted region
(`QRect(0, 56, 270, 498)`) is territory the live effect already covers correctly. Pryme's summary:
*"there is nothing to grab cleanly here, it is scrolling all the time, and the grab rect is
colliding."* Measure which parts of that rect are genuinely outside `visual_area`'s reach (x=0..10,
x=260..270, and the transport bar) before assuming a grab is needed for the middle at all.

**Agreed fallback if a proper fix does not land:** accept `main`'s behaviour for this one
transition — crisp, then blur fading in — for the no-book carousel state after a book is removed
from Stats. Not ideal, but coherent, and strictly better than the patchwork.

**Next step should be to colour the widgets, not to read more code** — this is precisely the case
CLAUDE.md's "colour widgets first when a bug is about which widget owns which pixel" bullet covers,
and four inference-led attempts in one session each produced a correct-but-irrelevant fix. The two
probes that were actually run (a stack trace on `hide_for_panel`, a state dump at
`force_refresh_now`) each settled their question immediately.

**Branch-specific** — see the CORRECTION above. Introduced by this branch's blur-park work, most
likely by `b94a315` leaving a live `visual_area` blur and clip where `main` had already zeroed
both. Do not treat it as pre-existing.

### Book Detail frost — stale content on the frosted side (found live 2026-08-14)
Both reported with the panel alpha dropped to make the two sides comparable. The frosted region
shows a stale snapshot while the un-frosted right gutter (x=270..300, live since `0a0ed3c`) updates
correctly — the contrast is what made these visible, so they are not regressions from that fix.
- [2026-08-14] **Transport button hover/press state sticks.** Hover the speed button and leave: the
  frosted side stays highlighted while the gutter side reverts. Also the reverse (pressed on the
  live side, unhighlighted on the frosted side). Dropping the hover style while a panel is open in
  blur mode would mask it, but is explicitly NOT the direction wanted.
- [2026-08-14] **Next-chapter tooltip is stale.** Hovering Next shows the next chapter's title; the
  frosted side keeps or omits it depending on what was on screen at grab time. Rare enough to be
  low priority, and does not need to be 100% live.
- **Mechanism, established 2026-08-14 (an earlier draft of this entry got it wrong).**
  `frost_panel_backdrop` installs no `_DirtyRectTracker`, calls `frost.setPixmap(blurred)` exactly
  once, and nothing else in the file touches that pixmap — the frost really is fully STATIC, as its
  docstring says. The ticking remaining-time text is NOT the frost refreshing. A live geometry probe
  against the real `MainWindow` shows **five tracked widgets straddle the frost's x=270 right edge**,
  so each is split between a frozen left part and a live right part:

  | widget | x..right | frosted | live gutter |
  |---|---|---|---|
  | `speed_button` | 230..290 | 230..270 | 270..290 |
  | `next_button` | 244..290 | 244..270 | 270..290 |
  | `chap_duration_label` | 242..290 | 242..270 | 270..290 |
  | `total_time_label` | 210..290 | 210..270 | 270..290 |
  | `chapter_progress_slider` | 10..290 | 10..270 | 270..290 |

  The ticking text is `total_time_label`'s last 20px showing through the un-frosted gutter.

  **CORRECTION (2026-08-14, same day):** an earlier version of this entry went on to claim the seam
  "is why the symptom reads as half the button is stuck", i.e. that it explained the reported
  hover bug. **It does not.** The hover/press symptom is the shared `_grab_and_blur` hide/show
  loop, it affects every panel, and it has its own entry above (2026-08-01, measured 2026-08-14).
  Book Detail's frost does not use the shared overlay at all. The geometry above is real and
  worth keeping — the seam genuinely splits five widgets — but it is a *separate, cosmetic*
  issue from the hover bug, and the two were conflated for most of a session.
- **Why the obvious fix is blocked.** Adding a tracker to the frost re-arms `_grab_and_blur`, whose
  hide/show cycle re-exposes the tracked widgets and triggers the next grab — the ~64ms
  self-sustaining loop measured 2026-07-27 and **re-confirmed live 2026-08-14** (225 grabs/21s
  sustained; the 50ms guard is cleared by 8-15ms every cycle — see NOTES.md's top entry). An
  earlier draft of this entry claimed that loop had been fixed on 2026-07-20 and the blocker was
  stale; **that was wrong and is retracted.** The blocker is live. Needs either a refresh path that
  skips hide/show, or targeted invalidation on the specific events that matter. Not a small change.
- **And refreshing on hover would not look right even if it were cheap.** With the seam mid-button,
  the live 20px follows Qt's own paint schedule while the frosted 40px follows the refresh path —
  two writers on one widget, load-dependent. Same shape as `stash@{0}`'s undiagnosed intermittency.
- **Option not previously considered: move the seam instead of chasing it.** The 270px width exists
  to keep the carousel's right edge live and scrolling, but the carousel occupies y≈56..300 while
  every straddling widget sits at y≥356. A 300px-wide frost below y=356, keeping 270px above it,
  puts all five widgets wholly on the frosted side. That does not make hover live — it makes the
  staleness uniform, which is the tradeoff the design already accepts, instead of a visible seam
  across a single button. Needs Pryme's read on whether the seam or the staleness is the real
  complaint; they point at different fixes.
- Acceptable target per Pryme: does not have to be fully live, just not visibly stuck.

### Theme color/data
- [2026-07-21] "Cover art based theme": hover should preview the cover-derived theme regardless
  of the current Off/With pool/Exclusive mode (right-click-to-activate-from-Off half fixed
  2026-09-17 — see TODO_ARCHIVE.md; not yet live-verified by Pryme)
- [2026-06-19] Remove theme inheritance from "The Color Purple"

### Chapter list / library click
- [2026-07-21, de-escalated 2026-11-09] Chapter list highlight fluctuates and scrolls to bottom
  on click — not seen since well before 2026-09-17 and not in the six weeks after; likely fixed by
  `787bfaa`. Low priority: close outright if it stays quiet
- [2026-07-21] `SUSPECT_MASKED_STASH` diagnostic marker has a false-positive gap (diagnostic-only)

### VT / seek / progress tracking
- [2026-07-18] `closeEvent` can save near-zero progress on a SIGTERM race (narrow, not confirmed to matter)
- [2026-07-14, confirmed live 2026-09-17] VT missing-file handling — consolidated design, not yet
  implemented. Pryme reproduced the documented gap directly: deleting a file mid-VT-book shows the
  missing-file banner correctly, but navigating TO that chapter resets to the book's start (the
  cross-file jump in `seek_async` commits `_current_vt_index`/`_file_offset` and calls
  `instance.play()` with no `os.path.exists` pre-check — confirmed at player.py:992-1006, unlike
  the same-file branch's existing check at :975); using the chapter list to skip PAST the missing
  chapter works. This matches part 2 of the design below exactly. **This remains the eventual/
  bigger design (load-time check, sticky banner, Dismiss/Rescan) — see the separate INTERIM fix
  entry below for a smaller, immediately-shippable fix to just the corruption/reset symptom,
  worked out in a follow-up conversation the same night.**

- [2026-09-17] **INTERIM FIX (smaller than the consolidated design above, not a replacement for
  it) — "never load a missing file; always skip forward to the next present one, always notify."**
  Worked out with Pryme specifically because he's "not keen on refusing to play the whole book"
  for what could be an unimportant missing chapter (author's note, biography, end credits), and
  explicitly rejected silent skip-ahead as worse than an alarming-but-honest stop (a listener not
  looking at the screen could miss a whole chapter with no idea it happened). Unifies FOUR distinct
  code paths under one rule — three of them currently uncovered by any existence check at all, and
  the fourth (the same-file case, already shipped) currently does something more drastic
  (whole-book exclusion) than this design calls for:
  1. **Load-time, first VT file missing** (`_resolve_playlist`, `player.py:404-450`) — currently no
     existence check on `db_files[0]['file_path']` before returning it as the file to load.
  2. **Natural end-of-file advance** (`_advance_or_finish`, `player.py:367-390`) — currently no
     existence check on `next_file['file_path']` before `self.instance.play(...)`. The MORE
     common trigger than a deliberate jump (every listener who reaches that point hits it, not
     just someone who clicks ahead) — was nearly designed to "stop at the boundary" instead of
     skip, then unified to match the other three call sites for consistency rather than leaving an
     inconsistent exception; flagged here in case that unification is revisited.
  3. **Deliberate jump onto a missing file** (`seek_async` VT cross-file branch, `player.py:992-
     1007`) — the originally-reported bug. Unlike the other three, this one has a genuine "stay
     put" option: refuse the jump, leave `_current_vt_index`/`_file_offset`/playback state
     completely untouched (per Pryme: "leave playback state as-is" — paused stays paused, playing
     keeps playing from the old position), just show the notice. Does NOT reset to book start.
  4. **Same-file seek onto a missing file** (`seek_async` same-file branch, `player.py:975`,
     ALREADY SHIPPED as of July) — currently routes through `_abandon_seek_missing_file()` →
     `load_failed("File missing.")` → `_mark_book_missing()`, which excludes the WHOLE BOOK from
     the library for one missing file. Explicitly brought into the same "skip forward + notify,
     book stays loaded" rule rather than left as the more drastic pre-existing behavior — confirmed
     with Pryme directly rather than assumed, since it means changing already-shipped behavior.

  **Shared primitive needed:** a `_find_next_present_vt_file(start_idx) -> int | None` walk over
  `_virtual_timeline`, returning the first index at/after `start_idx` whose file passes
  `os.path.exists`, or `None` if nothing from there on exists (book effectively ends at that
  point — needs its own decision on what happens then, not yet worked out).

  **Notice mechanism:** reuse the `load_failed` signal but with a NEW reason string distinct from
  the existing `"File missing."` (which `_on_load_failed` in app.py currently routes to
  `_mark_book_missing` — that routing must NOT fire for this new reason, or it reintroduces the
  exact whole-book exclusion this fix removes). Needs to be a persistent banner naming the skipped
  chapter, not a transient toast — deliberately per Pryme's "never silently skip" requirement.

  **Scope note, said plainly by Pryme:** this is explicitly NOT the fully-designed load-time
  count-and-compare check from part 1 of the consolidated design above ("not keen on" a bigger
  overhaul right now) — this fix never proactively checks for missing files before they're
  actually about to be loaded; it only ensures that whenever the normal playback flow is ABOUT to
  load one, it skips forward instead. A VT book with every file already gone before the user ever
  opens it still behaves however case 1 above resolves (skip forward through the whole book,
  eventually finding nothing — see the shared primitive's own open "what then" question).

  **This touches `seek_async`/`_advance_or_finish`/`_resolve_playlist` — the exact "Seek/position
  tracking — VT+Undo is the known-fragile zone" CLAUDE.md rule.** Four independently-reverted
  attempts in this same zone are already on record. Needs its own investigate-then-plan session,
  not a quick patch, and must be live-verified against VT cross-file seeking, Undo, and the
  existing missing-file live repro (delete a file mid-VT-book) specifically — not just a clean
  unit-test pass — before being considered done. NOT started; design only, worked out via
  conversation, not yet reduced to a concrete implementation plan.

### Seek-landing precision at chapter boundaries — GROUPED, deliberately not picked up piecemeal
**Read [SEEK_CONSTANTS.md](SEEK_CONSTANTS.md) and NOTES.md's 2026-07-14
`_PAUSED_SEEK_UNDERSHOOT_COMP` boundary-crossing-gate writeup FIRST, before touching any entry
below.** All six items share one underlying fact: mpv's seek landing is imprecise at a chapter
boundary (overshoots ~0.09s while playing, undershoots ~0.37s while paused — see
`SEEK_CONSTANTS.md`'s measurement table), and every attempted fix so far has been a per-symptom
epsilon/offset patch rather than a fix to the underlying imprecision. One such patch
(`_PAUSED_SEEK_UNDERSHOOT_COMP` boundary-gating, 2026-07-14) was implemented, unit-tested, and
found STRUCTURALLY WRONG before being fully reverted — not a tuning miss, a category error (it
checked the inflated mpv *command* against a boundary instead of tracking the caller's actual
*intent*, discarding information — "was this seek meant to land exactly, or is approximate fine"
— that only exists at the call site). The corrected direction that investigation converged on:
pass an explicit intent signal into `seek_async` at the call site, not infer it from arithmetic
after the fact. Decided 2026-09-16 (Pryme): this whole cluster should be picked up as ONE
dedicated investigation against that corrected direction, not fixed symptom-by-symptom — grouping
these entries here is prep for that session, not a signal any one of them is ready to fix in
isolation.
- [2026-09-16] Chapter-start narration clipping ("apter two" instead of "Chapter two") — likely the
  same root cause as the entry below, corroborating 2026-09-16 sighting via smart rewind/Prev
- [2026-07-22] Intermittent chapter-number flicker on backward seek to a boundary — possibly a
  distinct undershoot magnitude (~0.435s) from the characterized 0.37s; more captures needed
- [2026-07-13] Chapter-elapsed label reads ~1s short near a chapter boundary
- [2026-07-12] Chapter-slider load-time retrace disagrees with the restore seek by 0.35s
- [2026-07-12] `_PAUSED_SEEK_UNDERSHOOT_COMP` applied unconditionally, not gated on boundary
  proximity — the 2026-07-14 reverted attempt; canonical writeup, read before re-attempting
- [2026-07-14] Right-click a chapter notch while paused can leave a small residual clip (notch-click
  starts playback, so the paused-undershoot compensation's benefit is only partial) — minor,
  deferred; see TESTING.md's "Undo / right-click notch (paused embedded)" checklist

### Panel focus / keyboard navigation
- [2026-09-22] General app slowness suspected tied to the keyboard-navigation event-filter stack
  added over the prior two weeks (traveling focus marker, hover-pickup polling, GridHoverTracker,
  the per-panel eventFilters this all layered on). A `cProfile` capture of a live Book Detail open
  (openable from Library, Stats, OR Tags — `PanelManager.active_full_panel()` checks all six panel
  types as a possible underlay; see TODO_ARCHIVE.md's now-closed "Book Detail slide-in..." entry)
  showed 43-64% of the open window's wall time spent walking the app-wide `eventFilter` chain
  (MainWindow's permanent filter + whichever panel-specific filters are currently installed, e.g.
  Stats' own stays live as Book Detail's underlay since Book Detail layers on top rather than
  replacing it — plus PySide's own per-call `QEvent.type()`/enum/shiboken feature-import overhead)
  — not application logic, and not specific to Book Detail; this cost is paid on every Qt event
  anywhere in the app.

  **Root cause of the raw event VOLUME (5,873 filtered events in one ~0.5s open), checked directly
  rather than assumed: NOT book/tag/library count** — confirmed by re-deriving the number rather
  than guessing. Two independent multipliers: (1) how many separate `eventFilter` objects are
  stacked and each independently re-walk the SAME event (`installEventFilter`/`removeEventFilter`
  audited across the codebase: most panel-specific filters correctly install on `showEvent`/remove
  on `hideEvent` — Sprint/Sleep/Tags(panel)/Stats/BookDetail all do this — but `ScrollHoverTracker`/
  `GridHoverTracker` (`hover_tracker.py`, constructed once inside `TagManagerWidget.__init__` at
  app startup) install in `__init__` and are NEVER removed, so both stay permanently live for the
  app's entire session regardless of whether the Tags panel is ever opened); (2) the raw Qt event
  count generated during the ~0.5s slide window, which is dominated by the ALREADY-DOCUMENTED
  transport-bar blur/frost grab's repeated hide/show cycling of the underlay to capture a clean
  backdrop (`transport_bar_blur.py`'s `_grab_and_blur`, CLAUDE.md: "hides and re-shows the active
  panel roughly every ~65-200ms") — a pre-existing mechanism, not something new from the last two
  weeks' keyboard-nav work. Each hide/show cycle fires a burst of Show/Hide/Enter/Leave/Paint
  events that every stacked filter has to see and immediately discard.

  So the two suspects are NOT the same thing: the recent keyboard-nav work added MORE stacked
  filters (raising multiplier (1)), while the blur/frost grab (pre-existing) is a candidate for
  what's driving the raw event volume (multiplier (2)) each filter has to chew through — UNCONFIRMED,
  not settled either way. Pryme did an informal check the same session (blur toggled off in
  Settings, several Book Detail opens tried that way) and did not notice a clear difference — but
  flagged this himself as "not extensive, not conclusive... I wouldn't lean too much into it without
  a real test with real numbers." Also noted: Sprint/Speed/Settings (simple panels, none of which
  frost/grab the way Book Detail does) have ALSO felt less smooth recently, which cuts against blur/
  frost being the dominant or sole driver — but this is also an informal observation, not measured.
  Pryme's own current best guess, also unconfirmed: the two things that changed most recently are
  more tags/tagged-books and the full keyboard-navigation rollout — see the two concrete follow-ups
  below, both more directly actionable than the blur question. A real A/B (blur on vs. off, same
  panel, same conditions, `FABULOR_PANEL_TIMING=1` wall-clock numbers on both sides) is still the
  way to actually settle the blur/frost question, whenever someone picks this up.

  **Two concrete follow-ups Pryme named (1 done, 2 not started):**
  1. **DONE (`4fecc29`, 2026-09-22, the same day this was logged): fix the tracker leak.** Both
     trackers now install on `TagManagerWidget.showEvent` (only the visible sub-view's) and are
     removed on `hideEvent` and on list/detail switches. Audited 2026-11-09: every other app-wide
     filter is paired with show/hide or permanent by design (`MainWindow`, `scrollbar_jump`).
     Original text: Give `ScrollHoverTracker`/
     `GridHoverTracker` the same `showEvent`/`hideEvent` install/remove pattern every other
     panel-specific filter already uses correctly (Sprint/Sleep/Stats/BookDetail all do this) —
     mechanical, well-precedented, should shrink the filter-stack depth for every panel's open/close,
     not just Book Detail's.
  2. **Migrate Tags from widget-per-thumb to a delegate model, matching Stats' own August migration**
     (`StatsRowModel`/`StatsRowDelegate`, see CLAUDE.md's Stats Panel section). `TagManagerWidget`
     (`tag_manager.py`, 2094 lines) is still entirely widget-per-row/widget-per-thumb — every
     `_TagBookThumb` shown in a tag's detail grid is a real `QWidget` instance, each independently
     receiving its own share of Qt's paint/enter/leave/focus event traffic, unlike a delegate-painted
     `QAbstractItemView` which has no per-item widgets at all. This is a genuinely large undertaking
     (Stats' own migration spanned Day/Week/Month across two separate August sessions) — not
     scoped or started this session, deliberately left as its own future investigation rather than
     begun at the tail end of this one.
  `FABULOR_BOOKDETAIL_PROFILE=1`/`FABULOR_PANEL_TIMING=1` (`panels.py`) are both still in the tree,
  off by default, ready to reuse for measuring either follow-up's actual impact once implemented.
- [2026-07-31] ScrollHoverTracker.suspend() is the hook for mouse/keyboard highlight coexistence
  — worth confirming the shipped Stats/Tags hover-pickup mechanism (`_pickup_cursor_anchor`/
  `GridHoverTracker`, 2026-09-15) actually routes through `suspend()` as this entry predicted,
  or used a different mechanism instead.
- [2026-07-11] History tab delete-session animation — TEST FIRST, not a fix item. Worked on after
  `b20a1ff` (2026-08-12) unblocked it; not perfectly smooth, but Pryme judged it acceptable
  (2026-11-09). Re-check live when touching History; act only if it has regressed
- [2026-07-10] PageUp/PageDown jump distance in the library list — undecided

### Volume / transport UI
- [2026-11-16] Play silently does nothing after the audio server restarts (lost audio stream, no warning)
- [2026-12-21] Earbud/media-key control via MPRIS (double tap → skip, triple tap → rewind) — feature, not designed

### Misc UI polish
- [2026-07-30] In-app help section — the home for all reference material, incl. search operators
- [2026-11-02] README screenshots from a legal demo library (LibriVox / public-domain covers)
- [2026-07-03] Excluding the currently-playing book behaves differently for M4B vs VT — design decision

### Cleanup / process
- [2026-06-25] Pre-release cleanup pass (remove Q-key shortcut, stray debug prints, check bundled SQLite version)

### Big deferred architecture
- [2026-07-14] Incremental `@Property` color animation instead of whole-theme stylesheet swap (40-80h, high risk)
- [2026-07-14] Close the P1↔P2 race precondition structurally (insurance, not a live bug)
- [2026-07-14] App-start flow-animation baseline roughness (Regime A) — standalone ~70ms hitch

## Pending

- **[2026-12-21] Earbud gestures and media keys via MPRIS — feature, not designed.** Pryme asked
  whether earbud gestures (double tap → skip forward, triple tap → rewind) could control Fabulor.
  Answer (from general knowledge of the Linux stack, not tested on this machine): yes, built into
  Fabulor, no separate helper. A grep on 2026-12-21 found no MPRIS, D-Bus or media-key code in
  `src/`. How it works:
  - The earbud's firmware turns taps into Bluetooth AVRCP commands (Play/Pause, Next, Previous,
    sometimes volume). Fabulor never sees "double tap", only the command. Which gesture sends which
    command is the earbud's choice; many models let it be changed in their phone app, and some
    gestures (noise cancelling, voice assistant) never leave the earbud.
  - BlueZ turns AVRCP into media keys, and KDE routes media keys to the player registered over
    MPRIS (`org.mpris.MediaPlayer2.Player` on D-Bus). So Fabulor must register an MPRIS player.
    mpv's own MPRIS support is a separate Lua plugin and isn't active with embedded libmpv.
    PySide6's QtDBus covers it, so no new dependency.
  - Fabulor decides what Next/Previous mean: skip/rewind (the usual audiobook choice), chapter,
    or long skip. Could be a setting.
  - The same work gives KDE's media widget, lock-screen controls, keyboard media keys, and
    title/cover/position shown by the desktop.

  **To check before building:** whether AVRCP commands arrive while the earbuds are in call mode
  (HFP) and not only in listening mode (A2DP) — varies by model. Earbud skips should go through
  `handle_forward`/`handle_rewind` so repeated skips build up toward Undo like the buttons and keys
  do. Counting repeated commands inside Fabulor (two quick Nexts meaning something else) would
  delay every single Next, so not planned. A Windows build would need the separate
  SystemMediaTransportControls equivalent.

- **[2026-11-16] Play silently does nothing after the audio server restarts.** Seen live: the book
  wouldn't play, and Next/Prev left the chapter slider pinned at full. The log showed mpv
  accepting every seek and reporting `paused=False`, but `time_pos` never advanced past each seek
  target. Cause, from the system journal and `pw-dump`: WirePlumber was SIGKILLed and restarted at
  02:42:03 while Fabulor sat paused. Afterwards Fabulor's PipeWire client (pid 5179, `fabulor`)
  still existed but had no audio stream node, so mpv's audio output had nothing to write to and
  its clock stopped. A restart of Fabulor is the workaround. No exception, warning or `load_failed`
  was logged. Not reproduced on purpose yet; the chapter-slider-at-full display and the
  `_sync_chapter_ui ... prev_ui_row=1` line repeating every tick were not traced and are assumed
  to follow from the stalled position.
  **Idea, not designed:** detect it and tell the listener instead of failing silently. Candidate
  signals: mpv's `current-ao` property going empty, or the position not moving for a few seconds
  while unpaused. Possible recovery: re-create the audio output (an mpv `ao-reload` command), or
  at least show a banner saying to restart. Note that anything touching mpv's setup falls under
  CLAUDE.md's MPV-initialization rule: say what would change and wait for confirmation.
  Not blocking: needs the audio server to restart mid-session.

- **[2026-11-02] README screenshots from a legal demo library.** The README (`72106c5`) has no
  screenshots. Pryme won't publish them with his real library, even self-made audiobooks: real
  titles and covers could read as promoting piracy. Plan:
  - **Audio:** LibriVox recordings (free, public domain, openly distributed), so there's no piracy
    question. They include multi-file folders and M4B versions, so they show the app properly.
  - **Covers:** LibriVox's own art (believed public domain like the recordings; verify on their
    site before publishing), original pre-1930 first-edition covers (public domain in the US; scans
    on Project Gutenberg / the Internet Archive), Fabulor's generated no-cover placeholders (own
    design, and a feature worth showing), or custom covers made for the purpose.
  - **Setup:** keep the demo apart from the real library. Fabulor uses one database in its data
    folder, so move that folder aside (or use a separate user account), add only the demo folder,
    take the shots, restore. Stats start empty for the demo, so listen to the demo books for a
    while first if the Stats screens should have data.
  - **Shots:** a theme or two, the library, stats. Then add the image markup to the README.

- **[2026-08-02] Theme-apply ordering/deferral for book-switch flow stutter (cover-theme on).**
  Confirmed directional: Book A (80% progress) → Book B (11.5%) stutters during the flow animation;
  the reverse (B→A) does not. Root cause not yet instrumented — likely tied to `_apply_stylesheets`
  paying its full ~640ms pipeline (see 2026-08-02 narrowing report) synchronously during/near the
  flow animation window, but the directional asymmetry is unexplained and must be captured before
  any fix is attempted.

  **Proposed design (not yet built, needs instrumentation first):** reframe from "skip invisible
  work" (dirty-flag idea, rejected — on a book-switch everything genuinely needs repainting
  eventually, so nothing is actually skippable) to **ordering/deferral** — apply what's visible
  now, queue what isn't, drain the queue once the flow animation completes.
  - **Immediate tier** (runs synchronously, feeds the flow animation / visible chrome): step 1
    (`mw.setStyleSheet(base)`), title/content, icons, sidebar/chapter-UI if visible, library_panel
    if visible. Matches the report's existing "visible surfaces" ~278ms bucket.
  - **Deferred tier** (queued, not skipped): settings/speed/sleep panels, stats/book_detail
    panels, the TAIL (`_refresh_panel_visuals`, `theme_applied.emit`,
    `update_theme_list_visuals`). Drains once flow-animation-complete fires — there is already a
    completion signal for this, since it's the same event that was colliding with theme
    application before the 2026-07-2x flow-animation fixes.
  - **Panel-open-during-drain interrupt case** — two options, decide by measurement not guess:
    (a) defer the panel open until the queue drains (simplest, but adds latency to a
    user-initiated action — usually the thing to protect most), or (b) jump the queue: apply just
    that panel's slice immediately out of order, open it, resume draining the rest (more
    responsive, more moving parts). Pryme's instinct is (a) will rarely if ever be perceptible —
    build (a) first, measure, only build (b) if the wait is shown to be noticeable.

  **Before building anything:** instrument to explain the A→B vs B→A asymmetry specifically —
  worth checking whether it correlates with which theme is already applied vs. being applied (i.e.
  whether cost differs between "restyle to theme already partially warm" vs "cold"), since that
  could either explain the direction or turn out unrelated. Do not assume the ordering/deferral
  design fixes the directional bug until the asymmetry itself is understood — it may be a separate,
  compounding issue.

  Not scheduled — instrumentation-first per standing methodology, own session.

- **[2026-07-29] App-wide performance pass needed; theme restyle cost is one confirmed contributor.**
  While instrumenting the right-click investigation above, a WARNING-level probe
  (`[SETSTYLE-PROBE]` in `theme_manager.py`'s `_apply_stylesheets`) measured the real, DEBUG-off cost
  of `mw.setStyleSheet(get_base_stylesheet(...))` — the synchronous restyle that fires on every theme
  hover-preview and click — at a consistent **~205-265ms** across 55 clean samples (one hover/click
  cycle each), no new themes added and no obvious stylesheet bloat to explain it. This is notably
  higher than the ~143ms figure `tools/click_test.py`'s docstring cites (source/conditions for that
  older number unknown — not confirmed to be a logging-overhead artifact; DEBUG-on measurements this
  session ran 212-281ms, DEBUG-off 205-265ms, so DEBUG logging is not the main driver of the
  discrepancy). This single call is one piece of a restyle pipeline that in earlier sessions measured
  550-600ms total per hover-preview cycle end to end. Needs its own investigation/pass, scoped
  separately from any specific bug — likely candidates worth checking first: whether
  `get_base_stylesheet`'s generated QSS string has grown, whether `setStyleSheet`'s repolish cost
  scales with total widget count (relevant given CLAUDE.md's "test at 10x library size" rule elsewhere
  in the codebase), and whether this cost is inherent to Qt's stylesheet engine at this app's window
  complexity or genuinely regressed from a past baseline. `[SETSTYLE-PROBE]` is left in place
  (WARNING-level, harmless) and can be reused directly for before/after comparisons.

- **[2026-07-28] OPEN — ~250ms full restyles during ordinary interaction; the earlier "fixed" claim
  was measured on an IDLE app.** `a41698c` genuinely fixed a 3/sec storm (a restyle wrongly placed
  on the settings visual-sync path). It was then verified by counting restyles over 25 idle seconds
  — zero, because nothing was happening. The user doubted it; re-measured under real interaction,
  **23 full restyles at ~250ms each in two minutes**, bursts 1.5-2.5s apart, ~160-186ms of each
  being `mw.setStyleSheet(base)`.
  **Caller unidentified:** none of the 23 has a `[BLEED-TRACE] _on_theme_changed`,
  `_toggle_sidebar ENTRY` or `complete_main_fade ENTRY` alongside it, so the obvious paths are out.
  Predates tonight's work; very likely what reads as a rough panel slide. Lesson recorded in
  NOTES.md: measuring a cost on an idle app answers nothing — the same trap as the 2026-07-27
  blur-grab measurement.

- **[2026-07-20, untriaged, plan set 2026-09-17] General responsiveness was reported slow after
  the theme-bleed fix landed — not soak-related (the bleed itself is now closed, see
  TODO_ARCHIVE.md, weeks of soak confirmed by Pryme 2026-09-17), separate open question.**
  Candidate follow-up (not started): the new responsiveness complaint may be the hover gate's
  decline path adding overhead elsewhere, or may be unrelated. Pryme's plan (2026-09-17): "We can
  measure it at some point to determine if it is responsive enough" — this needs a live-profiling
  pass to actually quantify current responsiveness before deciding whether it's a real regression
  worth chasing or was never as bad as the original report suggested; not scheduled yet.

- **[2026-06-19] Remove theme inheritance from "The Color Purple."** Every theme currently resolves
  via `_resolve_theme()` as `THEMES["The Color Purple"].copy()` overlaid with the requested theme's
  own dict — any key a theme doesn't define falls back to Purple's literal value, not to that
  theme's own derived fallback (e.g. an accent-derived color). `_NO_BASE_INHERIT_KEYS` in
  `themes.py` is a manually-maintained escape hatch for keys where this is wrong, and it's easy to
  forget to update when adding a new optional key (see CLAUDE.md rule on `_NO_BASE_INHERIT_KEYS`,
  added 2026-06-19). Made sense early when Purple was a stable default; doesn't anymore — Purple
  probably won't even ship as the default theme. Target design: no theme inherits literal values
  from another theme; every key is either required (defined in all themes) or has a documented
  code-level fallback chain, never "whatever the base template happened to set."
  **Blocked on:** user's planned full pass over every theme (adding keys where current fallbacks
  don't look right) — doing the inheritance refactor before that pass would only have a partial
  picture of which keys actually need it. Revisit once that pass is done.

- **[2026-07-22] Investigate intermittent chapter-number flicker on backward seek to boundary — repros via
  both Prev key and chapter-list click; UI briefly shows previous chapter before correcting.
  Low-frequency (weeks between occurrences), instrumentation already in place. See NOTES.md
  for captured instance + working theory (mpv settle undershoot, ~0.435s, outside
  `_CHAPTER_BOUNDARY_EPSILON`). Do not fix speculatively — needs more captures first.**
  **May be distinct from the `787bfaa` fix — the 2026-07-22 working theory was settle undershoot
  (landing short of the boundary), not the stale post-settle sample `787bfaa` targets. Monitor; do
  not assume closed.** Part of the "Seek-landing precision at chapter boundaries" group (see that
  heading in the summary index) — read `SEEK_CONSTANTS.md` before touching this.

- **[2026-07-21, not reproduced in a long time as of 2026-09-17] Chapter list: clicking a chapter
  sometimes made the current-chapter highlight fluctuate between chapter rows and scroll the list
  to the bottom — visual bug, likely already fixed.** User-reported, intermittent ("sometimes"),
  never reproduced under instrumentation, no confirmed root cause at the time (candidate areas
  flagged for whenever it resurfaces: `chapter_list.py`'s selection/scroll handling on click, and
  whether this interacts with `_on_time_pos_change`'s chapter-walk-driven `chapter_changed` emits
  racing the click's own selection — see the CLAUDE.md chapter-navigation rules — but that was
  always a guess, not confirmed). **Likely closed by `787bfaa`** — same mechanism, same code path
  (chapter-list clicks route through `activate_chapter_index` → `seek_async`, same as Prev/Next)
  confirmed in the chapter-flicker investigation. **2026-09-17: Pryme reports he "can't produce [it]
  for a long time," probably fixed** — real evidence toward closing this, but not the formal
  instrumented re-verification this entry has always asked for before removal (the bug was
  intermittent enough originally that a stretch of non-reproduction isn't automatically proof).
  Leave open one more round; if it still doesn't resurface, close outright rather than requiring a
  deliberate repro attempt that may never come.

- **[2026-07-21] `SUSPECT_MASKED_STASH` diagnostic marker has a false-positive gap — deal with
  later, not a functional bug.** Confirmed via a real 15-minute live session (03:00–03:15) after
  the guard-masking + hover-confinement fixes landed: the marker fired `True` 15 times, but every
  one was `hover=True` (an ordinary, correct hover no-op, not the actual bug — which is `hover=False`
  + the marker). The marker doesn't distinguish "guard blocked a real pending apply" from "guard
  correctly no-op'd a redundant hover re-entry," because only non-hover applies update the
  `_theme_ever_applied` comparison value it checks against. Diagnostic-precision issue only — does
  not affect app behavior, both real fixes are confirmed working via the same session's log. Full
  detail: NOTES.md, "Guard-masking bug ... and hover-preview confinement" entry, 2026-07-21.

- **[2026-07-18] `closeEvent` can save a near-zero progress if SIGTERM/close lands between
  `load_book` and the VT restore-seek landing — found via a 400-cycle cold-launch stress test,
  narrow and not confirmed to matter in real usage.** Test: 5 VT + 5 M4B books, 40 cold launches
  each (`entr -r` restart via touching `book_quotes.py`, ~2s between touches), cover-theme ON,
  checking DB `progress` for corruption after every launch. Result: 398/400 clean; 2 anomalies, both
  isolated single-event drops that then held perfectly stable for the rest of that book's 40-launch
  batch (no repeating/systematic corruption). One (Colorless Tsukuru Tazaki, launch 24) was traced
  to a burst of `seek_async` calls ~10.75s apart milliseconds apart — stray wheel-scroll input
  landing on the progress slider during this interactive session, not an app bug. The other
  (Austerlitz, launch 2) is real: the first Austerlitz launch's `load_book` fired but
  `_restore_position` had not yet run when `entr` sent SIGTERM (~1.4s later) for the next cycle;
  `closeEvent` (`app.py:3370`) unconditionally calls `_save_current_progress()` whenever
  `current_file` is set, with no check for whether the VT restore-seek actually landed, so it saved
  the just-loaded (~0) position over the real 10420.78s. **Caveat from the user, load-bearing:**
  this test's rapid restart cadence doesn't reproduce the original bug's shape — the original issue
  was progress restoring correctly in the GUI and then *later* dropping to zero, not a load
  interrupted before restore ever ran. Real usage doesn't SIGTERM the app mid-book-load, so it's
  unclear this narrow race is worth pursuing on its own. Not triaged as a priority; revisit only if
  a similar shape shows up from real usage, not from stress-test cadence alone.

- **[2026-07-14, confirmed live 2026-09-17] VT missing-file handling — consolidated design
  (supersedes three earlier, narrower entries from the same night: the cross-file
  chapter-cycling bug, the discovery-timing/banner-permanence gaps, and the original "richer
  design deferred" sketch — all folded into one plan since they turned out to be facets of the
  same design, not separate problems).** Current shipped behavior (same-file missing-file case
  only): unload + `is_missing`, reusing the existing M4B runtime path. Below is the actual intended
  design, decided in conversation but NOT implemented — needs its own session, deliberately kept
  off this branch to avoid sidetracking from the drift-adjacent fixes it exists for.
  **2026-09-17: Pryme reproduced part 2's exact gap live** — deleted a file mid-VT-book; the
  missing-file banner appeared correctly, but navigating directly TO the now-missing chapter
  resets playback to the book's start rather than showing the error, while skipping past it via
  the chapter list works fine. This matches the diagnosis below almost exactly: `seek_async`'s VT
  cross-file branch (`player.py:992-1006`) has no `os.path.exists` check before committing
  `_current_vt_index`/`_file_offset` and calling `instance.play()`, unlike the same-file branch's
  existing check (`player.py:975`).

  **1. Load-time check (closes the M4B/VT discovery-timing asymmetry — mostly decided, one open
  question).** M4B is a single file: if it's missing, the book can't even load, so the failure is
  exposed immediately and unconditionally. VT is a folder of files: today, the book loads fine
  even if a file is already gone, because nothing checks at load time — a missing file is only
  discovered *reactively*, contingent on some later action (Play, Next, a seek/skip) happening to
  target it. This means a VT book can sit in the library for an arbitrary stretch — across
  sessions, across restarts — reporting as a normal, fully playable book while a file is silently
  gone. Decided direction: at load time, compare the file count the book was built/scanned with
  (`book_files` row count in the DB) against the count of matching audio files actually present in
  the folder (not a full per-file `os.path.exists` sweep — a single directory listing/glob + count
  comparison, cheap regardless of file count, unlike hundreds of individual stat calls). **Open
  question, not yet resolved:** is a listdir+count comparison actually fast enough to add zero
  perceptible load-time latency, including on slow/network-mounted storage or very large VT books?
  Needs to be measured against a real large book (Zhivago, 260 files, is the natural test case)
  before trusting it — this is the one piece of the design that's still genuinely open; everything
  else below is decided pending implementation.

  **2. Post-load discovery (file goes missing after the book already loaded/played once) — the
  bug this actually started from.** `seek_async`'s cross-file `else` branch (`player.py`
  ~820-833, `self.instance.play(target_file['file_path'])`) has no existence check and commits
  `_current_vt_index`/`_file_offset` to the target BEFORE confirming it loaded. When the file is
  missing, mpv's ERROR end-file fires, and `_on_end_file`'s ERROR-path reset (already shipped)
  clears seek state but never touches `_current_vt_index`/`_file_offset` — leaving them pointing
  at a file that was never actually loaded. Live-reproduced result: banner shows mpv's own generic
  error text (not "File missing."); Play does nothing; Next/Prev cycle a fixed subset of the
  book's chapters forever, permanently unable to reach the missing file or anything past it; no
  freeze, no crash. Full mechanism, traced step-by-step, in NOTES.md "VT cross-file missing-file
  jump corrupts `_current_vt_index`/`_file_offset` — DIAGNOSED, NOT FIXED" (2026-07-14) — that
  writeup also settles that no rollback/snapshot mechanism is needed: a pre-check
  (`os.path.exists`, same shape as the already-shipped same-file fix) before committing any state
  resolves the "file doesn't exist" case cleanly, since nothing is ever committed to roll back. A
  file that exists but is corrupt/unreadable (passes `os.path.exists`, still fails at
  `instance.play()`) is the one remaining case needing `_on_end_file`'s ERROR path to recognize a
  VT cross-file jump was in flight and route it into the same handling as (3) below, rather than
  leaving `_current_vt_index`/`_file_offset` stranded. Loose thread, not yet reconciled: a second,
  earlier live test (moved a different file, skipped over it, played the first file successfully,
  then some later navigation triggered an unload the user couldn't precisely reconstruct) is very
  likely this exact bug — but was never deliberately re-reproduced against this now-understood
  mechanism, so treat it as likely-explained, not confirmed, until someone runs that exact sequence
  again on purpose.

  **3. What happens on discovery — decided, and deliberately the SMALL version of this design.**
  Explicitly rejected: blocking playback/UI until the user chooses an action. That was floated and
  immediately ruled out — it would mean disabling the overall progress slider, the chapter slider,
  every transport button, and the chapter list, which is a large, risky surface for what looks
  like a small edge case, and isn't worth the blast radius. **Decided instead: unload the book
  immediately** (reusing the exact same `_mark_book_missing` → `_on_book_removed` path already
  shipped tonight — nothing new needed here), **and show a sticky banner with two actions: Dismiss
  (= exclude — closing the banner without choosing Rescan is equivalent to accepting the
  exclusion) and Rescan.** Banner must not auto-hide, needs a real close button, and — restart
  behavior carried over from the earlier draft of this entry — should never reappear at app start
  just because the book is already excluded; the book should simply already be excluded (via the
  self-healing `is_missing` flag) and the app comes up in its normal state, silently. **Rescan
  means: re-scan just that book's folder** (not a full naming-pattern-style rebuild, not
  timeline-renumbering) — missing files stay missing, but the rest of the book plays normally
  around the gap; this reuses the scanner's existing per-folder rescan machinery rather than
  building something new. **Cover-art flash concern, already raised and already answered:** the
  user doesn't want the excluded/reloaded book's cover art visibly popping in the main UI while
  this resolves — same reasoning as why the existing library-panel slide already hides book-switch
  transitions from view. The intended fix (matching an existing app pattern, not a new one) is to
  route the Rescan-and-reload through the library panel slide, the same way a normal book switch
  already avoids showing intermediate cover-art states in the open.

  **Net effect of this design vs. today's shipped behavior:** (1) closes the "sits broken
  indefinitely" discovery gap for the common case (missing before the book is ever loaded); (2)
  fixes the specific cycling/stuck-book corruption for the case a file goes missing after load;
  (3) gives the user a real choice (exclude vs. rescan-and-keep-playing-around-the-gap) instead of
  today's unconditional silent exclusion, without taking on the blocked-UI design that was
  considered and rejected as disproportionate risk for the size of the problem.

- **[2026-07-13] Chapter-elapsed label reads ~1s short for up to `_CHAPTER_WALK_TOLERANCE` after
  crossing a chapter boundary (chapter-relative display only; absolute position is exact).**
  Surfaced (NOT caused) by the `_logical_pos` seek-drift fix — with absolute position now exact,
  this pre-existing chapter-display artifact became cleanly visible instead of being drowned in the
  old compounding drift (per the user: "it was worse before, drifting all around, impossible to
  tell them apart"). Mechanism: `_sync_chapter_ui` (`app.py`, ~line 1987) resolves the current
  chapter with the tolerance-padded walk `chap.time <= pos + _CHAPTER_WALK_TOLERANCE` (0.5s), then
  computes `c_elapsed = max(0, pos - chap_start)`. When a skip/seek lands within ~0.5s BEFORE a
  boundary, the walk already resolves to the NEXT chapter (tolerance), so `c_elapsed` clamps toward
  0 while the true position is still just short of the boundary — a chapter-relative offset up to
  ~1s (the chapter-remaining label uses `end - pos` with no tolerance, so the two can disagree at
  the seam). **Confirmed observationally NOT the drift bug:** absolute total-elapsed / total-
  remaining / chapter-remaining all read reliably ("10s is 10s, 30s is 30s"); the step size is
  steady (5s skips land 5s apart), it only shifts ~1s at a boundary crossing and stays consistent
  within the new chapter. Also: this touches `_CHAPTER_WALK_TOLERANCE` and the chapter-walk block,
  both of which the drift-fix plan explicitly did NOT touch (heavily-scarred epsilon zone). **Its
  own investigate-first cycle** — the tolerance exists to stop paused Next/Prev sticking (see the
  constant's own comment in `player.py`), so narrowing/removing it for the display walk risks
  reintroducing that; a display-only fix (e.g. resolve the chapter-elapsed label's chapter without
  the tolerance, or clamp `c_elapsed` differently at the seam) is the likely direction but needs
  its own repro + verification against the stuck-Next/Prev symptom. Not blocking the drift fix.
  Part of the "Seek-landing precision at chapter boundaries" group (see that heading in the summary
  index) — read `SEEK_CONSTANTS.md` before touching this.

- **[2026-07-12] Chapter-slider load-time retrace: the flow-animation target and the actual
  restore seek disagree by `_CHAPTER_BOUNDARY_EPSILON` (0.35s).** Found while investigating the
  compounding seek-drift bug (branch `fix/seek-drift-logical-position`, not yet merged) — this
  started as a hypothesis (originally called "Finding 5" on that branch) that the retrace was the
  same `_logical_pos`-fixable raw-`time_pos` residual as the drift bug, but that hypothesis was
  **disproven by live log data, not assumption**: every captured book-load restore-seek settles
  with zero residual (`_is_embedded_m4b` isn't set yet when `_restore_position`'s seek runs, so the
  paused-undershoot compensation never applies to it — separate quirk, not this bug). The REAL
  cause, traced after that disproof: `_on_file_loaded_populate_chapters` (`app.py:1574`,
  `_on_file_loaded_populate_chapters`) computes the CHAPTER SLIDER's flow-animation target with
  `_CHAPTER_BOUNDARY_EPSILON` (+0.35s) baked in unconditionally for every non-VT book
  (`seek_offset = 0.0 if VT else _CHAPTER_BOUNDARY_EPSILON`), while `_restore_position`'s actual
  seek (`app.py:1665`, `seek_async(book_data.progress)`) deliberately omits any offset — per its
  own comment, restore is not chapter navigation and has no boundary to clear. **The bug is that
  these two independently-computed values disagree, not that either is individually wrong for its
  own purpose** — the animation target assumes a chapter-navigation-style landing offset that the
  real seek was never going to produce. On a short chapter (5-25s, confirmed live) the mismatch is
  a large, highly visible fraction of the slider's width: the slider animates to
  `progress + 0.35`, then visibly retraces back to the true `progress` once the 200ms timer starts
  reading the real (unoffset) position. **This is a separate, third bug from the compounding-drift
  fix on that branch and is NOT fixed by `_logical_pos`** — neither of the two mismatched values
  reads `player.time_pos`, so nothing about the drift-fix branch's `time_pos`-getter change touches
  this at all. If revisited: `_on_file_loaded_populate_chapters` should not apply
  `_CHAPTER_BOUNDARY_EPSILON` when computing the load/restore animation target, mirroring
  `_restore_position`'s own no-epsilon reasoning. **Correction (2026-09-16): the "Finding 5" trace
  this cited (`SEEK_DRIFT_MEASUREMENTS.md` on branch `fix/seek-drift-logical-position`) is a dead
  reference — that branch is already merged and deleted, and the file has no commit history
  anywhere in the repo (`git log --all -- SEEK_DRIFT_MEASUREMENTS.md` returns nothing; confirmed
  via `git branch -a`). Re-derive from `app.py:1574` vs `app.py:1665` (the two line numbers cited
  above) rather than looking for that file — see `SEEK_CONSTANTS.md`'s own "dead link" note on the
  same file for the parallel case.** Part of the "Seek-landing precision at chapter boundaries"
  group (see that heading in the summary index).

- **[2026-07-12] `_PAUSED_SEEK_UNDERSHOOT_COMP` (0.37s) is applied unconditionally to every paused
  embedded-M4B seek, not gated on chapter-boundary proximity. Still UNFIXED — a fix attempt was
  made and reverted 2026-07-14; read that writeup FIRST, it is not this entry's original framing.**
  Found while investigating the compounding seek-drift bug (branch `fix/seek-drift-logical-position`,
  not yet merged). The constant's ORIGINAL purpose (CLAUDE.md, Session 3, 2026-06-13) was
  chapter-boundary landing precision — Prev/Next skipping a chapter's first word, or paused
  Prev/Next re-resolving the chapter just left. But the actual gate in `seek_async`
  (`if self._is_embedded_m4b and self._cached_pause:`) checks only file format and pause state — no
  boundary-proximity check at all. It fires on every paused seek, including genuinely mid-chapter
  ones (`seek_within_chapter` via a chapter-slider click, `_restore_position` on book-load) that
  have nothing to do with chapter navigation. Real but NOT compounding/urgent — a single bounded
  per-seek error, not a progressive drift.

  **2026-07-14 attempt — implemented, unit-tested, found structurally wrong, fully reverted (no
  code merged to `main`).** A "gate on whether the compensated command crosses a `_chapter_list`
  boundary" design was built, then failed its own test for ordinary chapter navigation, then was
  traced to a category error, not a tuning problem: the gate checked whether the artificially
  inflated mpv COMMAND crosses a boundary, when the whole point of the compensation is that the
  command and mpv's real landing are different numbers by design (the command is inflated
  specifically because mpv undershoots it back down). A bare position number can't recover whether
  a given seek's crossing was INTENDED (chapter nav, labeled skips — every "must land exactly"
  caller) or accidental (only freeform slider drag/click has no stated numeric contract, and is
  the one "approximate is acceptable" case) — that information exists at the call site and is
  discarded before it reaches `seek_async` today. **Full mechanism, the two-category model, and the
  corrected direction for a next attempt (destination seeks should pass an explicit intent signal
  to `seek_async`, not have it inferred from arithmetic) are written up in NOTES.md,
  "`_PAUSED_SEEK_UNDERSHOOT_COMP` boundary-crossing gate — IMPLEMENTED, TESTED, FOUND STRUCTURALLY
  WRONG, REVERTED" (2026-07-14) — read that before attempting this again; do not restart from this
  entry's original 07-12 framing or from the abandoned plan file
  (`.claude/plans/come-to-think-of-silly-sun.md`, which reflects the now-known-wrong design and is
  NOT a blueprint).** Also separately confirmed and worth carrying forward: the visual "sliver,
  retraces" drift on short chapters is a DISPLAY/ANIMATION-timing problem distinct from landing
  precision — even a perfect seek-precision fix would not by itself resolve it. `seek_async` remains
  exactly the heavily-scarred, repeatedly-reverted function the "Seek/position tracking — VT+Undo
  is the known-fragile zone" CLAUDE.md rule is about; any future attempt needs its own
  investigate-then-plan cycle, live-verified against the exact stuck-Next/Prev bug this constant
  was built to fix, same as before. **This is the anchor entry for the "Seek-landing precision at
  chapter boundaries" group** (see that heading in the summary index) — the other entries in that
  group are downstream symptoms/sightings of the same underlying imprecision, and a future
  investigation should tackle all of them together against the corrected "explicit intent signal"
  direction above, not just re-attempt this one constant's gating in isolation. Also read
  `SEEK_CONSTANTS.md` for the full constant-interaction map before changing anything in this area.

- **[2026-09-16] Chapter-start narration clipping — corroborating sighting, part of the "Seek-landing
  precision at chapter boundaries" group above, no new information beyond confirming the issue is
  still live.** Surfaced during live testing of an unrelated smart-rewind fix (see CLAUDE.md's
  "Smart rewind on resume" section, 2026-09-16): landing exactly at a chapter's nominal start —
  via smart rewind's chapter-start clamp, the `|<`/Prev button, or ordinary chapter nav through
  `_chapter_seek_offset()` — can clip the first fraction of a second of narration (e.g. "apter two"
  instead of "Chapter two"). Confirmed to reproduce identically via plain Prev with smart rewind not
  involved, so it is not a smart-rewind bug. This matches the ORIGINAL purpose statement of
  `_PAUSED_SEEK_UNDERSHOOT_COMP` in the entry directly above ("Prev/Next skipping a chapter's first
  word") almost exactly — very likely the same root cause, not a new issue. No fix attempted; folded
  into this group rather than opened as a separate investigation.

- **[2026-07-14] Right-click a chapter notch while paused can leave a small residual clip on books
  with audio at the very chapter start — minor, deferred.** Notch-click starts playback as part of
  the seek, so `_PAUSED_SEEK_UNDERSHOOT_COMP`'s paused-seek compensation only partially covers the
  landing (by the time compensation would fully apply, playback has already begun). See TESTING.md's
  "Undo / right-click notch (paused embedded)" checklist, which marks this as a known, accepted gap
  rather than a checklist failure. Part of the "Seek-landing precision at chapter boundaries" group.

- **[2026-07-31] DESIGN: `ScrollHoverTracker.suspend()` is the coexistence hook for mouse vs.
  keyboard highlighting.** `ui/hover_tracker.py` keeps the hovered row as explicit state
  (`hovered_row`) rather than leaving it implicit in Qt's styling, and exposes `suspend(bool)` so
  keyboard navigation can take ownership of the selection without a second highlight rendering.
  Written for the eventual Stats/Tags keyboard nav, which has since shipped via a different
  mechanism (`_pickup_cursor_anchor`/`GridHoverTracker`, 2026-09-15) — worth confirming whether
  that mechanism actually routes through `suspend()` as this entry predicted, or supersedes it.

  The Library-specific instance of this same problem (mouse resting over a row producing two
  highlights during PageUp/PageDown, and `Alt+Enter` opening the mouse's book instead of the
  keyboard-selected one) is now FIXED — see TODO_ARCHIVE.md, "[2026-09-08, FIXED 2026-09-18]
  Library keyboard nav didn't yield to mouse hover during pagination." The remaining open question
  here is narrower: whether `ScrollHoverTracker.suspend()` itself is the mechanism other panels
  should converge on, or whether the poll-based design Stats/Library both ended up using instead
  should be considered the standard going forward.

- **[2026-07-10] DECIDE: PageUp/PageDown jump distance in the library list.** `52b7abb` fixed
  PageUp/PageDown/Home/End so the viewport actually follows the selection (they were never
  broken navigation-wise, just invisible — `setAutoScroll(False)` ate the native scroll-follow).
  Left as Qt's native page-jump distance, unexamined. Native Qt typically pages by roughly one
  viewport's worth of rows, which may or may not be the right feel per view mode (five very
  different row heights: List's ~28px rows vs. Square's ~95px cells vs. 1-per-row's ~159px).
  Decide whether to override the jump distance (and if so, to what — e.g. a fixed row count, or
  something tied to `ITEM_DIMENSIONS`/`cols` like the existing wheel-scroll fix's
  `rows_per_screen * cell_h` computation) or leave native behavior alone. Not yet tested live
  across all five modes to see whether native feels right or wrong anywhere.

- **[2026-07-03] DECIDE: excluding the currently-playing book behaves differently for M4B vs VT.**
  Not a bug to fix — a design decision to make later. When the loaded/playing book is excluded
  (user-trash) or flagged missing while playing, single-file **M4B** books keep playing (only the
  library row disappears); **VT** (multi-file MP3) books drop to the no-book-loaded screen. Both
  are "correct" in isolation — the divergence is the open question. Observed while verifying the
  `is_missing OR is_excluded` teardown fix (`a48dc3d`, 2026-07-03); the fix itself is format-
  agnostic (it just decides *whether* teardown fires), so this divergence lives downstream in how
  playback survives an excluded/missing book, not in `_on_scan_finished`. Known and deliberately
  tolerated: an M4B continuing to play a since-removed book hurts nothing and only holds memory
  already loaded, so it's been left as-is. Decide later whether to (a) make both formats keep
  playing, (b) make both drop to no-book, or (c) formally document the split as intended. No action
  until then; captured so it isn't rediscovered as a "bug" and reflexively "fixed."

- **[2026-07-30] In-app help section.** The intended home for all in-app reference material.
  Raised while looking for somewhere to document the library search operators (`#tag`, `_prefix`,
  `@author`, `=year`, `>year`, `<year`, ranges — shipped 2026-07-30, `456796c`), which currently
  exist only in `KEYBINDINGS.md`. That is the same state that let `_` be forgotten by its own
  author for months.

  **Two placements were tried and rejected on evidence, not theory:**
  - A tooltip on the search field. Built, then removed the same session (`6f82141`) — the full
    operator set needs eight rows, which in a 300px-wide window either renders outside the app
    or covers the library behind it. Both observed live.
  - Settings > Library. Measured at ~120px tall for eight rows at settings body-font size, versus
    a folder-list box capped at 70px in a tab already holding five sections plus the Excluded
    Books line. Would have needed the `ExcludedBooksSection`/`ExcludedBooksPopup` popup pattern,
    and the tab has no room even for the toggle line.

  The Controls tab had been informally reserved for this, but controls are settled and it is the
  wrong home for reference material generally.

  Blocked on: nothing technical — it is a design/scope decision about what the help surface is
  (a panel? a popup? its own overlay?) and it should be built once, after the feature set stops
  moving, so it can cover everything at once rather than growing per-feature.

- **[2026-06-25] Pre-release cleanup pass (bundle into one commit, not piecemeal).** Narrowed
  2026-07-15 after audit — the third original sub-item (switch VT playlist-resolution temp files
  from `delete=False` to `delete=True`) is stale: that `ffmetadata`/`concat` tempfile mechanism in
  `_resolve_playlist` no longer exists, removed in `95ab53e` before this entry was even written.
  Remaining:
  - Remove the `Q`-key quote-rotation shortcut (`app.py`, testing-only — already flagged inline as
    `# TODO: remove before release — testing only`).
  - Remove stray debug `print()`/timing instrumentation left in `player.py` (`[load_book]`,
    `[VT-DESYNC]`, metadata-extraction-error, af-command-error) — the original sub-item named
    `_close_session`/`_on_file_ready`/`_on_book_selected_from_library` specifically, but session-close
    logic has since moved into `SessionRecorder.close()`, so those exact function names are gone;
    the underlying ask (strip leftover debug prints before release) still applies to what's there now.
  - **[2026-10-30] Check the shipped build's SQLite is not 3.51.0 or 3.51.1.** Those versions
    deadlock when one thread opens a connection to a WAL database while another closes one
    (lock-order bug in the unix VFS, fixed in 3.51.2). `db.py` opens and closes a connection per
    query from both the main thread and the playlist resolver, so a build carrying them can hang at
    startup at random. Seen once on the dev machine (2026-10-30 19:41; see CLAUDE.md's TEMPORARY
    conda section). A packaged build ships the build Python's `libsqlite3`, so check
    `python -c "import sqlite3; print(sqlite3.sqlite_version)"` in the build environment.
  See NOTES.md "Cleanup Deferrals — Pre-existing, Deliberate" (~line 2108) for original context.

- **[FUTURE REDESIGN, 2026-07-14] Incremental/`@Property` color animation instead of whole-theme
  stylesheet swap + overlay punch-through — explicitly SEPARATE from Findings 1/2/3 and from the
  RANK-1 fix; not investigated, not designed, out of scope for now.** Raised by Pryme while the
  cold-launch theme work was in flight. The reasoning worth preserving: the current architecture can
  only change colors by regenerating and re-applying whole stylesheets — a full-widget-tree
  `_apply_stylesheets` pass — which is precisely the ~400ms synchronous main-thread cost that is the
  measured root of Race 3, Regime B, and RANK-1 in the first place (median 318ms, pipeline median
  442ms, max 759ms; `mw.setStyleSheet(base)` alone is ~180ms because Qt re-polishes every
  descendant — see `review/Report_260714_synchronous_main_thread_work.md`). An incremental approach
  — animating individual colors via `@Property` on the widgets that need them, rather than swapping
  the whole stylesheet and masking the transition with a full-window overlay — might not need that
  pass at all, which would dissolve the cost rather than sequence around it.
  **Known prior art / why this is big, not a quick win:** NOTES.md 2026-06-19 ("Main-window theme
  fade interrupt ... full color-animation rework DEFERRED") records that this exact rework was
  **started in a prior session and abandoned as ~40–80h with high regression risk** — every
  QSS-styled widget (buttons + their `:hover`/`:pressed`/`:disabled` states, panel chrome, Themes-tab
  pool items, gradients, cover-derived colors) would need converting from QSS-driven coloring to
  custom-paint `@Property` coloring, because QSS pseudo-states have no custom-paint equivalent and
  would each be reimplemented by hand. The cheaper middle path (snap panel chrome instantly, keep
  slider tweens) was **explicitly rejected by Pryme** — instant theme snaps read as jarring/violent,
  which is the whole reason the overlay fade exists. Also relevant: `ClickSlider` ALREADY paints from
  `@Property` colors rather than QSS at paint time — it is the one widget class where this model is
  already proven in-tree (and, not coincidentally, the one whose colors can get stranded — see the
  2026-06-19 entry).
  **Status:** a real, recorded idea with a real prior estimate against it. Do NOT fold into
  Findings 1/2/3 or the RANK-1 fix — if it is ever picked up it needs its own investigate-then-plan
  cycle sized against that 40–80h prior estimate, not a mid-fix scope expansion.

- **[RANK-2, 2026-07-14] Close the P1↔P2 race precondition structurally (insurance, not a live-bug
  fix) — deferred, deliberately separate from the RANK-1 theme-apply fix.** The structural hazard:
  a Qt-queued writer (`_vt_restore_pending`, written via the `book_ready`→`_on_file_ready`
  QueuedConnection at `app.py:389`) racing an mpv-thread reader (`_on_file_loaded`'s read of it),
  exposed whenever ANY ~100ms+ synchronous main-thread op starves the Qt queue in that window. Today
  the only such op is theme-apply (fixed narrowly by RANK-1), but the pattern re-opens for the next
  heavy sync op anyone adds later (a heavier chapter populate, a sync DB migration, etc.). Feasibility
  already investigated (see `review/Report_260714_theme_apply_safety_feasibility.md`, RANK-2 section):
  - **VT path:** both `book_ready` emit sites (`ungate_play`, `_on_playlist_resolved`) run on the Qt
    main thread, so a Direct (non-queued) connection COULD run `_restore_position`/`defer_vt_restore`
    synchronously before the subsequent `_apply_pending_cover_theme`, removing the race precondition
    entirely for VT. **But** `book_ready`/`_on_file_ready` is a single shared connection (can't be
    Direct-for-VT / Queued-for-non-VT without a second signal or per-emit juggling), the VT emit is
    deliberately placed BEFORE `instance.play()` (CLAUDE.md book_ready invariant), and making restore
    synchronous there changes the timing the shipped VT fixes (`_on_vt_file_switched` gated clear,
    `_on_end_file` ERROR reset, `_logical_pos`) were verified against — so it TOUCHES the blast radius
    of the VT-fragile zone even without editing those functions.
  - **Non-VT path:** `book_ready` is emitted from the mpv thread, so the QueuedConnection is
    MANDATORY thread-marshaling — the precondition cannot be removed at all; non-VT's only protection
    is "don't run a long sync op in the window" (i.e. the RANK-1 fix).
  - **Why deferred, not done now:** it's insurance against a hypothetical future sync op, not a live
    bug (RANK-1 closes all three currently-observed victims); its cheapest shape still re-architects a
    connection in the highest-risk zone in the codebase. If ever attempted, it needs its own
    investigate-then-plan cycle and the full VT+Undo verification bar (`tools/fs_race_harness.py`,
    `tools/vt_restore_race_harness.py`, live checklist) re-run — NOT bundled with RANK-1. Captured
    here so this structural risk is dated and tracked, not left buried in a review report.

- **[RANK-LOW, MEASURED 2026-07-14] App-start flow-animation baseline roughness (Regime A) — a
  standalone ~70ms hitch at animation start, independent of everything else.** Present on EVERY cold
  launch of EVERY book type, cover on or off, with no theme apply anywhere near the window (worst
  frame gap ~70–76ms median, never observed >108ms). A synchronous burst at animation start:
  chapter-list `populate` + repeated `_update_chapter_label_from_index setCurrentRow` calls + the
  first mpv `time_pos` samples, all landing in the animation's first ~50–90ms. Real but
  sub-perceptible-to-mild — a rough *start*, not a freeze. **Independent of P1/P2/P3 (confirmed by
  measurement — occurs on M4B and MP3, which have no `_vt_restore_pending`/`file_switched` at all)
  and independent of the RANK-1 theme-apply hazard.** This is the ONLY part of the old combined
  "flow-animation stutter" item that is a genuine standalone animation-timing bug — it is what the
  original 2026-07-13 trace-only investigation correctly found (it was right about this, blind to
  Regime B). **Verification bar for any fix touching this or near-app-start VT load timing:** re-run
  `tools/fs_race_harness.py`, `tools/vt_restore_race_harness.py`, and the VT+Undo checklist, since
  any timing change near app-start VT loading risks interacting with the `_vt_restore_pending`/
  `file_switched`-guard fixes. Full detail in NOTES.md (2026-07-14) and
  `review/Data_260714_flow_animation_stutter.md`.

  *Historical note: these two entries replace a single 2026-07-13 "first-app-launch-only VT
  flow-animation stutter" item that was traced (code-reading only) to the progress slider's own
  `QPropertyAnimation` glide and believed to be one isolated bug. The 2026-07-14 live measurement
  found it was two genuinely different bugs with different ranks — keeping them as one entry would
  recreate the "one bug wearing two names" confusion the investigation resolved. The original trace
  was right about Regime A and blind to Regime B; its "the trace found nothing, not a live-forced
  test showed nothing" caveat is what prompted the measurement that split them.*

- **Dead-code cleanup: `QComboBox`/`QScrollArea`/`theme_selector_container` rules in
  settings stylesheet.** Surfaced during the same stylesheet-split investigation.
  These selectors (`QComboBox` and all sub-selectors, `QScrollArea`,
  `QWidget#theme_selector_container`, `QScrollArea QWidget#qt_scrollarea_viewport`)
  don't match any widget currently constructed in Settings, Speed, or Sleep — no
  `QComboBox` or `QScrollArea` is built anywhere in these three panels today. Left
  in place (bucketed as settings-specific, no-op either way) during the split rather
  than investigated. Needs its own pass to confirm they're genuinely dead (not
  matching something constructed dynamically or in a code path not checked) and, if
  so, remove them. Not urgent — no live effect either way.

## In Progress

(none)
