# Report: MP3s that read as too short or too long, and what a check costs (2027-01-01)

Measured at `ce1226a`, no app code changed. Every MP3 in the library's 485 visible books was read, and nothing written: 744 files, 12.2 GB, 5 of them Pryme's
made-up unreadable ones.

## Findings

- **One real book is affected: John Saul, "Creature".** Stored as 2:50:29 (10,229 s), really 3:01:13 (10,873 s): 10 min 44 s are missing. Its frames are
  64 kbps with a quarter at 48, and it has no length header. The frame count, a full decode with ffmpeg and mpv agree on the true
  length to the second, but mpv only says it after a seek; on opening it says 10,229 too.
- **Files with a length header are all right.** 402 files (397 constant, 5 varying bitrate): none is off by more than 1 s.
- **Files without one:** 337. Apart from "Creature" one is off by more than 2 s: "The Wonderful Wizard of Oz", 3:49:29 stored and 20.6 s longer. Its bitrate is constant, but its
  frames aren't padded to it, so the estimate is 0.15% low. Harmless.

## A check that costs little

1. Only files mutagen calls `BitrateMode.UNKNOWN`: exactly the 337 without a header.
2. Read 8 KB at 40 even places and compare the bitrates of the frames found. All the same: done.
3. Otherwise count every frame, in plain Python.

| | |
|---|---|
| Steps 1 and 2, files not in the system's cache | 3.2 s for 337 files, under 10 ms each |
| the same, cached | 1.2 s |
| Files that went on to step 3 | 2: "Creature" (1.2 s) and a 6-minute file where one place looked like a frame by chance (0.06 s; its length stays right) |
| Every frame of all 337 files (5.9 GB), in C, two at a time | 11 s on this SSD |

A full scan takes about 100 ms a book, so the check adds up to a tenth, and nothing for files with a header. At 5,000 single-file books without one it
would add under a minute, in the background. On a hard drive 40 places in a file mean 40 head moves, maybe half a second a file (estimated,
not measured).

It catches the made-up files of the tests (130 s read as 47, and 105 s read as 118), a file that changes at every frame, and a single differing
stretch of 1% of the file, wherever it lies (20 of 20).

## Proposal (not built)

- **The scanner** does the check and stores the true length.
- **The player** is the harder half: mpv still says 10,229 s on opening, so the bar, the book's end and the place-out-of-reach check have to
  use the stored length when it is longer and the file is known to lack a header. That touches `Player.duration`, `_ends_before_sought` and `hold_place`, so VT and Undo
  come first. Worth checking before building that: whether an exact seek right after opening makes mpv find the true length by itself, as it did
  here (it then reads the file up to that place).
- With one real book in 485 it isn't urgent. Re-encoding or re-muxing that one file (`ffmpeg -i in.mp3 -c copy out.mp3` writes a length header)
  fixes it without any code.
