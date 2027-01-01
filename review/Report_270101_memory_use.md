# Report: what the app's memory goes to (2027-01-01)

Measured at `ce1226a` (`fix/zero-time-is-not-progress`), mpv 0.42, no app code changed. Pryme's running app held 1.5 GB after about
25 minutes. Script: `tools/memory_probe.py`, the real window on a scratch copy of the library (584 pictures, hidden books included),
offscreen and silent. The real files are only read.

## Findings

1. **mpv reads 150 MB ahead and keeps 50 MB behind**, for every book: about three hours of it. Only on DriveD. The same file on `/home` (btrfs)
   is read 1 second ahead. DriveD is NTFS through ntfs-3g (FUSE); that mpv treats FUSE as a slow, network-like drive is the likely reason, not checked
   in its source.
2. **That memory isn't given back.** At a change of book mpv frees it, but the C library keeps it, mostly in per-thread pools the
   next book doesn't reuse. After six books:

   | | in memory | of it in use |
   |---|---|---|
   | as it is, first draw of six books | 2082 MB | 400 MB |
   | the same, after `malloc_trim(0)` once | 656 MB | 410 MB |
   | as it is, second draw | 975 MB | 400 MB |

   How much stays depends on the books. Panels and theme changes add nothing (8 panels, 12 themes: 1 MB).
3. **Covers** are the rest: 333 MB for 584 pictures, plus 37 MB for the scaled ones of one view, 136 MB once every view was scrolled. Nothing is ever
   dropped. **At 5,000 books that is 2.9 GB, and up to 1.2 GB more for the scaled ones.** As files the same pictures are 42 KB each (210 MB for
   5,000), and one takes 1.7 ms to load.

## What was tried (six books, first draw)

| | at the end | note |
|---|---|---|
| as it is | 2082 MB | |
| `demuxer-max-bytes` 32 MiB, `demuxer-max-back-bytes` 16 MiB | 724 MB | 32 MB is still over half an hour at 128 kbps |
| `malloc_trim(0)` after each change of book | 557 MB | 25 to 65 ms each |
| **both** | **346 MB** | the trim takes 6 to 12 ms then |
| `cache=no` | 485 MB | no protection against a slow drive |
| `MALLOC_ARENA_MAX=2` | 865 MB | has to be set before the process starts |

## Proposal (step 1 built later the same day, see the end)

- **Step 1, small:** both options from the "both" row. The two mpv options go next to `demuxer-lavf-o` in `_ensure_mpv`, so they need Pryme's explicit
  OK. The trim runs once, a while after a book has loaded, and only where `malloc_trim` exists (glibc). To check first: held skips and
  cross-file skips on DriveD, which the 50 MB behind may be helping, and that no slide or fade is running when the trim does.
- **Step 2, its own task:** a limit on both cover caches, which the 5,000-book rule asks for. Keep the pictures used last, for
  example 400 (230 MB), and only the scaled ones of the current view. What to settle: the idle preloader warms the whole library on purpose, and a
  dropped cover flashes the placeholder while it loads again (`.claude/rules/covers-and-workers.md`). The preloader would warm up to the limit
  around the place the list stands.

Not measured: the app on the real screen, and a session of hours.

## Step 1 as built (`fix/memory-read-ahead-and-trim`, `b55735b`)

Memory with the app's own trim, 3 s after each book (`tools/memory_probe.py`, with and without `--before`), after each of six books:

| | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| before | 832 MB | 1000 MB | 1246 MB | 1195 MB | 1395 MB | 1643 MB |
| after | 425 MB | 310 MB | 320 MB | 384 MB | 308 MB | 334 MB |

The trim took 9 to 14 ms. "Before" is lower than the 2082 MB above; each book stays open longer here, but whether that is why wasn't checked.

**Skips.** From the command until mpv plays on at the new place. Median, old and new in turns, at 1x, the real window on real DriveD books, offscreen and silent.
mpv's position comes every 50 ms or so, so smaller differences mean nothing.

| | before | after |
|---|---|---|
| Left or Right held 4 s, then let go (all five books) | 0.03 to 0.05 s | 0.05 s |
| one long skip back, 1 minute | 0.05 to 0.08 s | 0.05 s |
| long skip back held | 0.03 to 0.05 s | 0.03 to 0.05 s |
| 15 to 90 minutes, M4B ("Against the Day", "Solenoid") | 0.05 to 0.10 s | 0.05 to 0.08 s |
| 15 to 90 minutes, one big MP3 ("Torpedo Juice", loads the file again) | 0.28 to 0.83 s | 0.28 to 0.85 s |
| 15 to 90 minutes, several MP3s ("Shadow Country") | 0.55 to 0.85 s | 0.62 to 0.81 s |
| 15 to 90 minutes, many small MP3s ("The Tunnel") | 0.06 to 0.22 s | 0.06 to 0.20 s |
| over a file's end, "Shadow Country" (24 each) | 0.08 s | 0.07 s |
| back over it, "Shadow Country" (24 each) | 0.84 s | 0.87 s |
| over and back, "The Tunnel" (24 each) | 0.07 and 0.19 s | 0.07 and 0.17 s |
| over and back, "Against the Day" (4 each) | 0.63 and 0.57 s | 0.55 and 0.59 s |

The books were dropped from the system's file cache before each run, which helped only in part: a second read after it was still faster than the first.

