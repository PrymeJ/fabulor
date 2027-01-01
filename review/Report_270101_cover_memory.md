# Report: a limit on the covers in memory (2027-01-01)

Built on `feat/cover-memory-limit` (`396003f`). Follows `Report_270101_memory_use.md`, finding 3. Measured offscreen on copies of the library (485 visible
books) and on made-up libraries of 2,000 and 5,000 books with its covers. Offscreen times read high.

## What was decided (Pryme)

- **A library that fits in the limit behaves exactly as before:** everything stays loaded, nothing is dropped. Only larger ones are limited.
- **The limit is an eighth of the computer's memory:** about 500 books with 4 GB, 1,000 with 8 GB, 2,000 with 16 GB, in every view.
- **Placeholders while a cover loads, no soft covers.** Tried on 5,000 books: "actually worse than the placeholders. They make covers look like
  moving with a zoom effect."
- **No setting in the app.** `cover_memory_mb` in the settings file overrides the limit. The idea of a visible one is in TODO.md.

## Memory, whole app

| Books | One view | All views | One view, 8 GB computer's limit | All views, same limit |
|---|---|---|---|---|
| 485 | 580 MB | 810 MB | the same | the same |
| 1,000 | 820 MB | 1,160 MB | the same | the same |
| 2,000 | 1,450 MB | 2,060 MB | 1,110 MB | 1,160 MB |
| 5,000 | about 3.4 GB (calculated) | about 4.6 GB (calculated) | 1,150 MB | 1,250 MB |

That is the prototype. The built version: 5,000 books loaded in one view, 1,251 MB, 1,341 MB at the highest; 485 books, 649 MB, limit never reached. Without giving
freed memory back (`malloc_trim`), the prototype went to 1.9 GB.

## Loading

- One cover takes about 1.5 ms (Library thumbnails) to 15 ms (custom covers), mostly decoding. They are on the system drive, not on DriveD.
- The idle preload takes about 8 to 13 s for 485 books and 64 to 69 s for 5,000, and starts after 5 s without a click or key.

## Looking a cover's file up in the background makes blanks

The first prototype dropped covers at a fixed count and looked each cover's file up off the main thread, to avoid short stalls. It showed 339 to 370
placeholders in a fast scroll where the app shows 5 to 15. The lookup on the main thread is what hides them: it holds the page back for the few ms the covers
need. With today's code and an instant lookup there were 149 to 181. **Leave the lookup where it is unless the page waits some other way.**

## The scrollbar click

Pryme: a click on the scrollbar flashes more than Page Down or the wheel. Qt repaints the scrollbar before its press handler returns, and that draws
everything that is waiting, so the new page is drawn inside the click. Every placeholder was drawn there (11.0 of 11.0 per click). Page Down draws a moment later.

| 12 clicks in Square, nothing loaded before | Before | Now |
|---|---|---|
| down, 0.2 s apart | 120 placeholders | 0 to 30 |
| up, 0.2 s apart | 120 | 33 to 37 |
| held for 2 s | 10 to 23 | 0 |

**Switching off the list's updates until the covers are in makes the whole panel flash** with its background, on the wheel and while dragging. It looked perfect when only missing covers
were counted; grabbing real frames from the window showed it.

## Two traps in measuring

- Qt's default timers bunch clicks that should come every 0.2 s into groups of five. Use `Qt.TimerType.PreciseTimer`.
- PySide looks an overridden method up once. A `paint` patched in after the window exists is never called, and a counter in it reads 0. Patch first, and keep a control that must count something.
