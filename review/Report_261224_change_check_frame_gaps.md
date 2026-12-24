# Report 2026-12-24: frame gaps with the change check's passes

Measured at commit `c49a6fc` (branch `book-identity-passes-connection`, the passes connected),
live on Pryme's machine (Wayland, on screen). Raw data:
`review/Data_261224_change_check_frame_gaps.json` (book paths removed). Tool:
`tools/change_check_frame_probe.sh` / `.py`.

**Verdict (corrected 2026-12-24, round G): the 392 ms was an artefact of the probe, not the
check.** The first version of this report read it as the passes slowing multi-file switches and
kept them unconnected. Pryme split the data by whether the cover-theme setting changed since
the previous action (re-checked here, same numbers): the probe shuffled theme on/off between
actions, and a theme-off switch right after a theme-on action restyles the window (about
400 ms). With the setting unchanged, multi-file theme-off switches have a median worst gap of
33 / 28 ms without the check (n=16 / 21) and 30 ms with it (n=10); with it just changed,
391 / 407 ms without and 421 ms with (n=14 / 9 / 20). The "on" cell simply drew more changes.
**Slides do show the check:** the gap p95 median rose about 3 ms. Re-measured after the
pause fix with a corrected probe (section "Second run"): switches unaffected; slides still
worse when the passes run as the app would start them (worst gap +10-15 ms), so they stayed
unconnected. **Third run (round H), after the pause was made to cover the blur and a pass to
start cheaply after the landing frame: slides and blurs within the normal variation; the
passes are connected.**

## Setup

- A copy of Pryme's library database and config in a scratch HOME (470 books; 16 multi-file,
  443 M4B). The real book folders were only read: every file under the scan locations had the
  same size and mtime afterwards (`library_unchanged: true`). Deletes outside the scratch
  folder were refused; mpv ran with `ao=null`.
- A 5 ms timer on the main thread; a gap between two firings is time the main thread was
  busy. Per action: its longest gap ("worst") and the 95th percentile of its gaps ("gap p95").
- **switch**: open the Library, pick a book, wait for the slide-out, the load and the flow
  animation, plus 0.5 s. **slide**: open Stats and close it.
- Cells: action × book kind (6 multi-file, 6 M4B books) × cover theme (on, off) × check
  (off, off-again, on), 30 actions each, 720 in all, in one shuffled interleaved order.
  "off-again" is a second batch without the check: its difference from "off" is the run-to-run
  variation. "on": the passes running, plus a pass over every book started just before the
  action (the worst case).

## Results (ms)

| cell (action, kind, cover theme, check) | worst max | worst p95 | worst median | gap p95 median |
|---|---:|---:|---:|---:|
| switch, multi, on, off | 774.4 | 535.1 | 402.6 | 7.8 |
| switch, multi, on, off-again | 636.3 | 458.7 | 390.0 | 7.8 |
| switch, multi, on, **on** | 492.3 | 458.8 | 396.3 | 7.9 |
| switch, multi, off, off | 630.2 | 418.2 | 38.8 | 6.7 |
| switch, multi, off, off-again | 485.9 | 433.3 | 33.1 | 6.8 |
| switch, multi, off, **on** | 470.3 | 456.8 | **391.6** | 7.0 |
| switch, m4b, on, off | 539.6 | 523.8 | 414.9 | 7.7 |
| switch, m4b, on, off-again | 537.7 | 489.3 | 403.2 | 7.4 |
| switch, m4b, on, **on** | 611.2 | 526.5 | 423.9 | 7.3 |
| switch, m4b, off, off | 499.8 | 433.0 | 38.5 | 6.5 |
| switch, m4b, off, off-again | 540.4 | 509.4 | 49.5 | 6.7 |
| switch, m4b, off, **on** | 526.9 | 517.6 | 53.5 | 6.9 |
| slide, multi, on, off | 42.9 | 38.6 | 30.9 | 11.8 |
| slide, multi, on, off-again | 36.4 | 34.3 | 30.8 | 11.7 |
| slide, multi, on, **on** | 47.0 | 38.1 | 32.9 | **14.7** |
| slide, multi, off, off | 40.6 | 36.7 | 30.9 | 11.8 |
| slide, multi, off, off-again | 38.1 | 34.5 | 29.9 | 11.6 |
| slide, multi, off, **on** | 61.6 | 38.7 | 32.7 | **14.4** |
| slide, m4b, on, off | 35.8 | 34.0 | 30.4 | 11.6 |
| slide, m4b, on, off-again | 39.9 | 35.7 | 31.2 | 11.7 |
| slide, m4b, on, **on** | 46.0 | 39.3 | 31.9 | **14.8** |
| slide, m4b, off, off | 367.0 | 60.6 | 30.2 | 11.8 |
| slide, m4b, off, off-again | 45.2 | 36.3 | 30.4 | 11.7 |
| slide, m4b, off, **on** | 49.0 | 40.7 | 33.7 | **15.2** |

## What it shows

- **Book switches:** no effect of the check once the theme-setting changes are taken out (see
  the verdict). Every cell's worst gap is dominated by whether the previous action left the
  cover theme in the other state.
- **Panel slides:** the gap p95 median rises by about 3 ms in all four cells (11.6-11.8 to
  14.4-15.2), while the two batches without the check differ by 0.2 ms at most. Small, but
  consistent and outside the variation.

## Cause of the slide cost (first run's reading)

The passes found no changed books during the 720 actions (no `[CHECK]` re-read lines). The
lead was the checker thread running during the slide: it learned it should pause only at its
next 100 ms drain tick (`ChangeCheck._tick`). That was fixed (`ChangeCheck.pause_if_busy`,
commit `0f95238`), and the second run below still shows a slide cost, so this was not the
whole cause.

## Second run (2026-12-24/25, round G)

After the pause fix, with the connection (`c49a6fc`) in the working tree. Probe redesigned
(`tools/change_check_frame_probe.py`, `--summary` prints both tables): the cover-theme
setting runs in four blocks (off, on, on, off), each starting with one unmeasured switch, so
no measured action pays for a theme change. Inside a block, action x book kind x check are
shuffled, 15 per block, so 30 per cell. Checks: off and off-again (passes off), **on** (as
the app runs them: start_passes() and the timer, view_changed() when the Library, Stats, Tags
or Book Detail has slid in), and **forced** (as on, plus a pass over every book started just
before the action, outside the measured window). 960 actions, about 65 minutes. Raw data:
`review/Data_261225_change_check_frame_gaps.json` (book paths removed).

One disturbance: The Golden Notebook's .m4b and cover changed on disk at 23:22, mid-run, at
a time Fabricator was open; Fabulor writes nothing into book folders. The scratch copy's row
shows it was re-read, so one or two actions included a re-read.

Median worst gap and median gap p95, as differences from the "off" batch (ms):

| action, kind, theme | off worst | off-again | **on** | forced | off gap p95 | off-again | **on** | forced |
|---|---|---|---|---|---|---|---|---|
| switch, multi, off | 35.6 | -2.5 | +1.0 | -0.9 | 6.7 | -0.1 | -0.2 | -0.1 |
| switch, m4b, off | 39.1 | +1.8 | -1.8 | -1.2 | 5.9 | +0.2 | +0.3 | +0.5 |
| switch, multi, on | 440.6 | +57.1 | -7.4 | +22.4 | 8.1 | -0.1 | +0.0 | -0.6 |
| switch, m4b, on | 537.4 | -6.1 | -30.6 | -12.5 | 7.2 | +0.4 | +0.5 | +0.0 |
| slide, multi, off | 32.0 | +0.3 | **+15.2** | +2.7 | 12.1 | -0.3 | **+3.1** | +3.0 |
| slide, m4b, off | 33.1 | -1.4 | **+13.4** | +2.5 | 12.5 | -0.2 | **+2.8** | +3.4 |
| slide, multi, on | 34.6 | -2.5 | **+10.4** | +1.6 | 12.3 | +0.1 | **+1.6** | +2.7 |
| slide, m4b, on | 31.5 | +0.1 | **+14.6** | +4.5 | 12.1 | -0.4 | **+2.8** | +2.8 |

With the cover theme on, every switch has a gap of 440-540 ms (the cover theme's restyle at
each load), in every check cell alike.

**Switches: no effect.** Every check cell is within the off / off-again variation. In the
app-like cell a pass overlapped a switch rarely (6-8% of its ticks for multi-file, 0-3% for
M4B).

**Slides: the app-like cell is worse, so the passes stay unconnected** (round G item 5's
rule). The median worst gap rises 10-15 ms in all four cells where off and off-again differ
by 2.5 ms at most; the gap p95 rises 1.6-3.1 ms where they differ by 0.4 at most. A pass
ran during about 64% of each slide action: Stats' slide-in ends with view_changed(), which
starts a pass over every book.

**Lead (corrected in round H):** the forced cell's worst gap rose only 1.6-4.5 ms, and its
pass was started before the measured window. In the app-like cell the start happened inside
it, on the main thread, at the moment the slide-in ends (when the panel's blur starts). Timed
on the scratch copy (474 books, offscreen, so read as a ratio): fetching the rows took 1.6 ms
and building the items 6 ms, most of it finding each row's location: about half of the
10-15 ms. This section first said the rest was not explained. Pryme found it: the pause did
not cover the blur. `_change_check_should_wait` used `_ui_busy()`, whose panel check
(`is_any_panel_animating()`) leaves `blur_animation` out, so the checker thread ran through
the whole blur-in that starts as the slide lands. A real-app test confirms it: with the
blur on and the checker kept busy, 51 folders were checked during the blur without the fix,
none with it. Both causes were fixed together before the third run, so their shares were not
measured separately.

## Third run (2026-12-25, round H)

After four changes: the pause covers the blur (`3b92236`); view_changed() waits for the
slide's finished handlers to return and then for nothing to animate; a pass is built in
slices of about 2 ms from 100-row paged reads, holding while anything is busy; and a
prefix-based location lookup replaces the per-book commonpath (`7785778`). The connection was
in the working tree. After the run the slices were made smaller (1 ms, 50-row pages), since
2 ms steps reached 3.4-6.8 ms at 5000 books over 15 runs: now 1.4 ms median, 2.6 ms p99, the
longest per run 2.3-3.0 ms with two at 4.1 and 4.6 ms (offscreen, pure Python, so close to
live). Smaller steps can only shorten the gaps measured here. Raw data:
`review/Data_261225_change_check_slide_phases.json`.

Slides only (switches were clean in the second run), blur on (frosty), Stats opened and
closed. Every 5 ms tick gap is put in a phase, the busier of its two ends: sliding,
blurring (the blur alone), or still. Two variants: close 0.3 s after the slide-in (as
before), or stay open 4 s so that a pass really starts. Cells off / off-again / on, 30 each,
shuffled; 180 slides. The scratch library's files were unchanged afterwards.

Median worst gap and median gap p95 per phase, as differences from "off" (ms):

| stay, phase | off worst | off-again | **on** | off gap p95 | off-again | **on** |
|---|---|---|---|---|---|---|
| short, sliding | 40.7 | -0.7 | -0.8 | 12.9 | -0.3 | +0.4 |
| short, blurring | 29.6 | +0.9 | +0.0 | 25.8 | -0.8 | -0.4 |
| short, still | 5.8 | +0.0 | +0.5 | 5.6 | +0.0 | +0.0 |
| long, sliding | 41.7 | +3.0 | -1.1 | 15.1 | -1.4 | -0.7 |
| long, blurring | 39.6 | +0.9 | -1.5 | 30.7 | -0.8 | -1.3 |
| long, still | 42.5 | -2.4 | -2.9 | 6.0 | -0.0 | -0.0 |

**Sliding and blurring: within the off / off-again variation in both variants, so the
passes are connected** (`f5f8e01`, one commit, revertable).

**Still:** in the long variant the checker started 14,217 folders, almost all in the still
phase (about 2.8 s per slide), and the still phase looks the same with and without it. Its
worst gap is about 40 ms in every cell, off included: something else in an open Stats panel
causes it, not the check (not looked into). In the short variant the still phase is only the
0.3 s after closing; the "on" cell's worst there was at most 18.8 ms against 6.9 / 9.1 ms
without, over 30 actions.

Three folder checks, out of 14,247, started on a tick marked blurring. The real-app test
allows a folder that had already passed the pause flag when the blur began (within 5 ms);
whether these three were that was not checked.
