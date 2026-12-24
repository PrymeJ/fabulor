# Report 2026-12-24: frame gaps with the change check's passes

Measured at commit `c49a6fc` (branch `book-identity-passes-connection`, the passes connected),
live on Pryme's machine (Wayland, on screen). Raw data:
`review/Data_261224_change_check_frame_gaps.json` (book paths removed). Tool:
`tools/change_check_frame_probe.sh` / `.py`.

**Verdict: the passes are not connected.** Round F item 3's rule: if the check makes book
switches or panel slides worse than the normal variation between runs, don't connect it.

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

- **Multi-file switches, cover theme off:** the median worst gap goes from 33-39 ms to 392 ms
  with the passes. Without them, about one switch in 20 already has a gap of that size (the
  p95 column), so the passes turn an occasional freeze into the usual case.
- **Panel slides:** the gap p95 median rises by about 3 ms in all four cells (11.6-11.8 to
  14.4-15.2), while the two batches without the check differ by 0.2 ms at most. Small, but
  consistent and outside the variation.
- **M4B switches** change little (worst median 38.5/49.5 → 53.5 with the theme off). With the
  cover theme on, every switch already has a gap of about 400 ms (the cover theme's restyle),
  which hides any difference.

## Cause: not found

The passes found no changed books during the 720 actions (no `[CHECK]` re-read lines in the
probe's log), so re-reads aren't the cost. Leads, none checked:
- the checker thread learns it should pause only at its next 100 ms drain tick
  (`ChangeCheck._tick` sets `checker.set_paused`), so it keeps stat-ing folders into the
  start of a switch;
- 392 ms is close to the cost of a full window restyle (about 436 ms live, CLAUDE.md), which
  would mean something restyles during a multi-file switch when the passes run.

The probe starts a pass just before each action, so these are worst cases; how often a real
switch lands in a running pass was not measured.
