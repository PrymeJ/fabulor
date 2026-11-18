# Spec — book identity survives a folder move (2026-11-18)

Branch `feature/book-identity`, written against `c2eee33`. Covers TODO.md's Blocking item "Moving a
book's folder loses its tags and listening history", and lays the groundwork the three "Worth
fixing" scanner items depend on (cover and metadata changed outside the app, change-aware scanning).
Decisions below were made with Pryme on 2026-11-18 unless marked open.

## 1. What actually happens today (reproduced)

Repro against a temp DB and library (scratchpad script, not committed): a two-file book with a
session, a tag and a finished event, folder renamed, then scanned.

- **Routine scan** (adding a location, non-force): the new path is unknown, so it is inserted as a
  new row (id 2). The old row (id 1) stays visible. The book is listed twice; id 2 has no history.
- **Rescan** (force): the old row is flagged `is_missing=1` and hidden. Id 2 still has no history.
- **Trash the old row + Rescan** (Pryme's workaround): same as above, old row also excluded.

Nothing is deleted. Sessions, tags and events stay attached to id 1 by `book_id`. The loss is
**detachment**: the history sits on a hidden row. Pryme's real DB had 26 hidden rows with a visible
same-title twin, 4 of them holding data; they were cleared on 2026-11-18 (backup
`library.db.bak-2026-11-18-orphans`, Pryme's call, data not worth keeping).

## 2. Identity is already the integer `books.id`

- `listening_sessions`, `book_events`, `book_tags` carry `book_id` (migrations in `_create_tables`);
  Pryme's DB has zero null `book_id` rows and zero rows whose `book_path` disagrees with its book's
  `path`. Stats queries group by `book_id`.
- `book_covers` and `book_files` are keyed by `book_path` only.
- Text `book_path` copies are still read in places: `get_paths_for_tag_prefix`, `add_book_tag`'s
  per-book limit count, `get_overall_stats`' `COUNT(DISTINCT book_path)`, title fallbacks
  (`COALESCE(b.title, be.book_path)`).
- QSettings keys `pos_{path}`, `speed_{path}`, `last_book` are path-keyed (`config.py`).
- The covers caches (`_cover_cache`, `_sized_cover_cache`) are keyed by `book_id`.

**So no re-keying.** A move is fixed by the scanner recognising it and **updating the old row's
path in place**, keeping its `id`. Everything keyed by `book_id` (history, caches) follows for free;
the path-keyed remainder is rewritten in the same transaction (section 4).

## 3. The matching rule

### 3.1 Who is compared

Only **gone rows** against **new folders**, within one scan:

- **New folder**: a discovered folder whose path is not in `books` (not in `known_paths`).
- **Gone row**: a `books` row whose folder does not exist **and whose parent folder does** (the
  parent is the scan location: books are one level deep). Any flag combination qualifies:
  visible, `is_missing`, `is_excluded`, `is_deleted`. The parent-exists test is the same safety as
  today's `walked_locations` guard: an unplugged drive's books are never gone, so they can never be
  matched (and stolen by a copy elsewhere). It also lets a book move between locations, and covers
  a move made while the app was closed.

Folder names and titles do not select candidates. Three "Pachinko" folders that all exist are
never compared at all.

### 3.2 When a pair is the same book

Both must hold:

1. **Duration within ±2 s.** Both durations must be > 60 s (a zero/unknown duration never
   matches — `scanner.py` silently produced 0.0 for untagged MP3s until 2026-09-26).
2. **Same author, or the same title** under normalisation (casefold, diacritics stripped, `.m4b`
   etc. extension stripped, bracketed text removed, punctuation dropped):
   - author token sets equal and non-empty, **or**
   - title similarity ≥ 0.8 (`difflib.SequenceMatcher` ratio), **or**
   - one title's token set ⊆ the other's, with at least 2 tokens.

**Why both** (measured on Pryme's DB, 620 books): duration alone within ±2 s pairs 12 books with
different titles, and 7 are unrelated ("The Tunnel" / "Raw", "Nightwood" / "The Woman in the
Dunes", "The Crying of Lot 49" / "True Grit"). Every unrelated pair scored ≤ 0.42 title similarity
with different authors; every genuine same-book pair passed the second test ("Night at the
Circus" / "Nights at the Circus", "My Antonia.M4B" / "My Ántonia", "The White King (assembled)",
and "The Golden Notebook Doris Lessing" with an empty author via the token-subset test).

**Why ±2 s**: a 130-MP3 → single-M4B remux (Austerlitz) matched to the second; Inherent Vice
differed by 1 s. Re-tagging does not change duration.

**Not stable, deliberately not used**: file count (Austerlitz 130 → 1), file size and mtime
(re-tagging rewrites the file), folder name (renames).

### 3.3 Uniqueness

A pair relinks only if the match is unique both ways: the new folder matches exactly one gone row,
and that gone row matches exactly one new folder. Otherwise nothing is relinked and every new
folder becomes a new book (e.g. one folder copied to two places). Guessing would hang history on
the wrong copy.

### 3.4 Different durations are different books

Pryme's rule: an English and a Danish "Pachinko" share author and title but are different books,
so a duration mismatch never merges, even when author and title match. The cost: a book the user
remade (re-muxed with parts removed, new narrator) starts with fresh history. Recovering it needs
the manual merge in section 6. These pairs are **recorded**, never acted on.

## 4. What a relink does (one transaction)

For a matched (gone row `old`, new folder at `new_path`):

1. `books.path = new_path` on `old`'s row; the extracted metadata is applied through the same
   lock-guarded upsert logic as any rescan (locks still win; see section 7).
2. `is_missing = 0`, `is_deleted = 0`. **`is_excluded` stays as it was** (Pryme, 2026-11-18: no
   surprises). A trashed book whose folder is later moved stays trashed; it shows in Excluded Books
   at its new path and restores as before. Without relinking it would reappear as a new visible
   book — today's behaviour, which silently undoes the trash.
3. Rewrite `book_path` text to `new_path` in `listening_sessions`, `book_events`, `book_tags`,
   `book_covers`. `book_files` is rebuilt by the normal extraction (`upsert_book_files` deletes and
   reinserts), with the old `book_path` rows deleted.
4. The scanner thumbnail is regenerated under the new path's hash; the locked slot-0 cover row is
   repointed to it. User covers keep their files (the DB stores full paths).
5. The worker emits `books_relinked([(book_id, old_path, new_path)])`. On the main thread the app:
   - moves the QSettings keys `pos_{old}` → `pos_{new}` and `speed_{old}` → `speed_{new}`;
   - updates `last_book` if it was `old_path`;
   - if the relinked book is the loaded one: updates `current_file` and the player's VT
     `file_path` strings by prefix swap (no seek or state change). **Open — see section 8.**

QSettings is touched only on the main thread, never from the worker.

## 5. Missing detection on every scan — crosses a CLAUDE.md rule

Relinking needs gone rows found on routine scans too, or a moved book is listed twice until a
Rescan. CLAUDE.md's soft-delete section lists "runs ONLY on `force_refresh=True`" as a load-bearing
guard. Checked per the "a rationale you inferred is not one that was recorded" rule: the commit
that introduced it (`98def39`, 2026-06-26) states it is load-bearing but gives no reason. The
reasons it records belong to the other guard (reachable locations only, `skipped_dirs` folded into
`discovered`), which stays. Proposed: run missing detection on every scan, keeping both of those
guards, and update the CLAUDE.md rule in the same commit. **Needs Pryme's OK before building.**

Cost: a set difference over paths already loaded; no per-file I/O beyond Phase 1's existing walk.

## 6. Possible earlier copies — recorded now, UI deferred

When a new folder and a gone row share author or title (the 3.2 test 2) but fail 3.2 test 1 or
3.3, write a row to a new table:

```
book_copy_candidates(new_book_id, old_book_id, reason TEXT, created_at TEXT,
                     resolved INTEGER NOT NULL DEFAULT 0,
                     PRIMARY KEY (new_book_id, old_book_id))
```

`reason`: `duration_mismatch` or `ambiguous`.

**Deferred UI** (Pryme, 2026-11-18): a Book Detail tab that stays hidden unless the book has
unresolved candidates. It lists each earlier copy (title, duration, path, session/tag counts) with
Merge / Keep separate. No popup and no scan-time prompt. A scan can surface many at once, and the
user is never interrupted. Merge = move the old row's sessions/events/tags/covers to the new
`book_id` and delete the old row; Keep separate = `resolved = 1`.

## 7. Freshness fingerprint — stored now, used by the next step

New column `books.content_sig TEXT`: a hash of the sorted `(relative filename, size, mtime_ns)`
for the folder's audio and image files, written at extraction. Relative names, so a move on the
same filesystem leaves it unchanged (a copy that resets mtimes reads as changed, which only costs a
re-read). Not used for identity (section 3.2).

The change-aware scan step uses it to skip unchanged folders in Phase 2. It is also what the two
"changed outside the app" items need: a changed fingerprint means re-read tags and evict the
book's entries from both cover caches. Open there, not here: whether a re-read from a deliberately
fixed file should override a metadata lock (today the lock always wins).

## 8. Open questions

1. **Section 5**: OK to run missing detection on every scan?
2. **Relinking the loaded book** (4.5): prefix-swap the player's VT paths, or unload it? A moved
   file can keep playing on Linux (mpv's open handle survives a same-filesystem move), but the next
   VT file switch would read the old path. The prefix swap touches only path strings in
   `_virtual_timeline`, no seek state, but it is inside `player.py`. Unloading is safer and
   rarer-is-fine: moving a book's folder mid-listen is unusual.
3. **Gone rows that are `is_deleted`** (location removed from the scan list): a location removed,
   then its books moved into a remaining location. Included by 3.1 as written, since their parent
   folder may still exist. Confirm.

## 9. Implementation order

1. Migration: `content_sig`, `book_copy_candidates`. Tests: the folder-move repro as a pytest
   (`tests/test_scanner_relink.py`), including the measured edge cases (unrelated same-duration
   pair, Golden Notebook subset, copy to two places, excluded book moved, move between locations,
   unplugged location).
2. Missing detection on every scan (after section 5's OK).
3. Matcher + relink transaction + candidate recording, in the scanner/`db.py`.
4. `books_relinked` signal and the main-thread QSettings / loaded-book handling.
5. Live verification: move a real book folder (multi-file and M4B) with history and a tag; rename
   one; move one between locations; move a trashed one; then Library, Book Detail, Stats.
6. Scale check: a synthetic 3000–5000-book library for the matcher and the every-scan missing
   detection (CLAUDE.md scale rule).

Later, separate steps: change-aware Phase 2 skipping (section 7) with the Full scan affordance
(TODO.md); the cover and metadata re-read; the earlier-copies tab.
