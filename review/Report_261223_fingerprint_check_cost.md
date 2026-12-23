# Report: what checking every book's fingerprint costs (2026-12-23)

Measured at `3cc3fbe` (branch `feature/book-identity`) for the change-aware Rescan plan
(`review/Plan_261223_change_aware_rescan.md`). Script: `tools/fingerprint_cost.py`, read-only:
it lists the locations and stats files, reads no file content, and opens the database with
`mode=ro`. Runs are listed in the order they ran.

A fingerprint is `content_sig`: a hash of the sorted (name, size, mtime) of a book folder's audio
and image files. Two ways of computing it were timed:
- **sig**: today's code (`Path.iterdir`, then `is_file()` and `stat()` per file: two stats);
- **scandir**: the same hash with `os.scandir`, one stat per file. Same results on every folder.

## Pryme's library, warm

`/mnt/DriveD`: NTFS through ntfs-3g (FUSE) on a Samsung 870 EVO SATA SSD. Two locations, 474
folders, 2527 files (450 folders hold under 5 files; two hold over 100).

| Run | sig, s | scandir, s | per folder p50 / p95 / max, ms (scandir) |
|---|---|---|---|
| 1 | 0.41 | 0.16 | 0.22 / 0.47 / 13.4 |
| 2 | 0.31 | 0.17 | 0.30 / 0.41 / 15.7 |
| 3 | 0.32 | 0.17 | 0.24 / 0.46 / 19.0 |

Listing the two location roots: 1 ms. For comparison, Pryme's full Rescan of 471 folders took
49 s (about 100 ms a book, nearly all of it reading tags and covers), so the check is about 300
times cheaper than a re-read, warm.

What the check found (the same in every run):
- 470 folders match their stored fingerprint.
- 1 differs: `FakeAuthor - Fakebook`, an 18-byte `.m4b` whose stored fingerprint is empty (the
  scanner stores "" when a file can't be read). Under "re-read what differs" it would be
  re-read at every launch. The plan covers it.
- 3 aren't books (no audio at the top level, only subfolders: the Realm of the Elderlings,
  Black Company and Amber compilations). Listed and skipped, as today.

## Pryme's library, cold (Pryme's run, 2026-12-23)

After dropping the kernel's caches (`sync; echo 3 | sudo tee /proc/sys/vm/drop_caches`), the check
took **0.504 s** for the 474 folders: median 0.79 ms a folder, slowest 38 ms.
The warm run straight after it took 0.189 s. So cold costs about 2.5 times warm on this SSD,
and even cold the whole library checks in half a second, about 100 times less than the 49 s
full Rescan.

<details><summary>The command used</summary>

A cold run needs the kernel's caches dropped, which takes root. **Command for Pryme**, with
Fabulor closed (closing it isn't required for the drop, but a running Fabulor warms the drive):

```bash
cd ~/Coding/Python/fabulor
sync; echo 3 | sudo tee /proc/sys/vm/drop_caches
fabulorenv/bin/python tools/fingerprint_cost.py ~/.local/share/fabulor/library.db 2 --variant scandir
sync; echo 3 | sudo tee /proc/sys/vm/drop_caches
fabulorenv/bin/python tools/fingerprint_cost.py ~/.local/share/fabulor/library.db 2 --variant sig
```

The first line of each pair is the cold run, the second warm. ntfs-3g may keep a cache of its
own inside its process, which dropping the kernel's caches doesn't touch (unverified). The
coldest case is a fresh mount, `sudo umount /mnt/DriveD && sudo mount /mnt/DriveD`, before the
same commands.

</details>

## 5000 synthetic books

5000 folders in two locations on tmpfs, files-per-folder mix like Pryme's: 90% hold 1-4 files,
8% hold 5-30, 2% hold 50-150; half have a `cover.jpg`. 30,635 files, all sparse (sizes up to
100 MB, nothing written).

| Run | sig, s | scandir, s | per folder p50 / p95 / max, ms (scandir) |
|---|---|---|---|
| 1 | 0.84 | 0.30 | 0.04 / 0.17 / 1.0 |
| 2 | 0.90 | 0.35 | 0.04 / 0.18 / 1.5 |
| 3 | 1.07 | 0.30 | 0.04 / 0.16 / 1.5 |

tmpfs has no disk and no FUSE, so this is the CPU cost alone: a floor. Scaled by Pryme's warm
NTFS figure (0.36 ms a folder), 5000 books are about 1.8 s warm.

**Main thread while the check runs in a Python thread** (5000 folders, the main thread
sleeping 5 ms in a loop and timing each wake-up): worst gap 5.7 ms with scandir and 11.3 ms with
sig, against 5.2 ms idle. Stat calls release the GIL; the hashing is too short to matter.

## The slow case: estimates, not measured

No hard drive, flash drive or network share was available here.
- **Hard drive, cold:** a folder's listing and its files' records are about one to three
  random reads, about 10 ms each, so 10-30 ms a folder: about 5-15 s for 500 books and
  1-2.5 minutes for 5000. A drive that has spun down adds 5-10 s to the first one.
- **USB flash drive:** random reads of about 1 ms (cheap sticks are slower), so 5-20 s for 5000.
- **Network share:** each stat is a round trip; it depends entirely on the share.

The design therefore assumes minutes for a full check of a large library on a slow drive:
background, interruptible, ordered so the books that matter are checked first, and never
holding up playback or the scanner. Warm and on an SSD it is under 2 s for 5000.

## Recommendations carried into the plan

1. Compute fingerprints with `os.scandir`: about half the time, same values (the scanner too).
2. Check in a background thread outside the scanner.
3. Store unreadable books' fingerprints so they compare equal while unchanged.
