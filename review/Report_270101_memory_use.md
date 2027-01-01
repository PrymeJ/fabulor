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

## Proposal (not built)

- **Step 1, small:** both options from the "both" row. The two mpv options go next to `demuxer-lavf-o` in `_ensure_mpv`, so they need Pryme's explicit
  OK. The trim runs once, a while after a book has loaded, and only where `malloc_trim` exists (glibc). To check first: held skips and
  cross-file skips on DriveD, which the 50 MB behind may be helping, and that no slide or fade is running when the trim does.
- **Step 2, its own task:** a limit on both cover caches, which the 5,000-book rule asks for. Keep the pictures used last, for
  example 400 (230 MB), and only the scaled ones of the current view. What to settle: the idle preloader warms the whole library on purpose, and a
  dropped cover flashes the placeholder while it loads again (`.claude/rules/covers-and-workers.md`). The preloader would warm up to the limit
  around the place the list stands.

Not measured: the app on the real screen, and a session of hours.
