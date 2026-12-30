"""Book identity across folder moves: the matching rule.

Pure functions, no database or Qt. The scanner hands in the folders this scan found that
have no ``books`` row ("new folders", as extracted metadata dicts) and the rows whose folder is
gone ("gone rows"), and gets back which pairs are the same book. Spec:
review/Spec_261118_book_identity.md section 3.

First, a pair whose files have the same readable fingerprint (content_sig: every file's name,
size and modification time) is the same book, if that fingerprint is unique both ways: a
renamed or moved folder keeps all three, whatever its name or tags say (round F, 2026-12-24:
an untagged book renamed completely used to come back as a new book). No length and no name
test. A fingerprint shared by two new folders or two gone rows decides nothing, and those
pairs go to the rule below with everything else.

The rule, in short: a pair is the same book when the durations agree within ±2 s (both over
60 s) AND the authors or the titles agree. It relinks only when the match is unique both ways.
Every test is yes/no, OR-ed across the value pairs each side offers; nothing is scored or
summed, so a fact that appears in two pairs (an untagged folder's title IS its folder name)
cannot count twice.
"""
import bisect
import difflib
import os
import re
import unicodedata

DURATION_TOLERANCE_S = 2.0
MIN_DURATION_S = 60.0
TITLE_SIMILARITY = 0.8

# Values the app made up when tags were missing. They are not evidence: two untagged books
# would otherwise "share" an author. "Unknown Author" is the scanner's fallback, "Unknown"
# Book's default title. An empty or missing value is treated the same way.
_STAND_INS = {"", "unknown author", "unknown"}

_AUDIO_EXT_RE = re.compile(r"\.(m4b|m4a|mp3|flac)\s*$", re.IGNORECASE)
_BRACKETS_RE = re.compile(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}")
_NON_WORD_RE = re.compile(r"[^\w]+")


def normalize(value):
    """Casefold, strip diacritics, drop a trailing audio extension, bracketed text and
    punctuation. Brackets go because a rename that only changes them (a narrator tag, an
    "(Unabridged)") must still match; editions that differ only in brackets are still told
    apart by duration and uniqueness. Returns "" for a stand-in value."""
    if not value:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).casefold()
    text = _AUDIO_EXT_RE.sub("", text)
    text = _BRACKETS_RE.sub(" ", text)
    text = _NON_WORD_RE.sub(" ", text).strip()
    text = " ".join(text.split())
    return "" if text in _STAND_INS else text


def folder_pair(folder_name):
    """(title, author) as the scanner reads a folder name with no tags: "Author - Title",
    else the whole name as the title and no author."""
    name = folder_name or ""
    if " - " in name:
        author, title = name.split(" - ", 1)
        return (title, author)
    return (name, "")


def _titles_match_norm(na, nb):
    if not na or not nb:
        return False
    if difflib.SequenceMatcher(None, na, nb).ratio() >= TITLE_SIMILARITY:
        return True
    ta, tb = set(na.split()), set(nb.split())
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(small) >= 2 and small <= big


def _authors_match_norm(na, nb):
    return bool(na) and bool(nb) and set(na.split()) == set(nb.split())


def titles_match(a, b):
    """Yes/no: similarity ≥ 0.8, or one title's words are all in the other (≥ 2 words).
    An empty title never matches (SequenceMatcher("", "") is 1.0)."""
    return _titles_match_norm(normalize(a), normalize(b))


def authors_match(a, b):
    """Yes/no: the same set of name words, non-empty."""
    return _authors_match_norm(normalize(a), normalize(b))


def durations_match(a, b):
    try:
        a, b = float(a or 0), float(b or 0)
    except (TypeError, ValueError):
        return False
    return a > MIN_DURATION_S and b > MIN_DURATION_S and abs(a - b) <= DURATION_TOLERANCE_S


def _pairs(record):
    """The two (title, author) value pairs a record offers, normalized: its stored or
    extracted values, and its folder name read the way the scanner reads it."""
    folder = folder_pair(record.get("folder_name_raw") or os.path.basename(record.get("path", "")))
    return [(normalize(record.get("title")), normalize(record.get("author"))),
            (normalize(folder[0]), normalize(folder[1]))]


def _duration(record):
    try:
        return float(record.get("duration") or 0)
    except (TypeError, ValueError):
        return 0.0


# The scanner marks a fingerprint taken while some file couldn't be read with this prefix
# (scanner.UNREADABLE_MARK, which is this value).
UNREADABLE_MARK = "!"


def readable_sig(sig):
    """A real fingerprint: non-empty and not marked unreadable."""
    return bool(sig) and not str(sig).startswith(UNREADABLE_MARK)


def _by_sig(records):
    out = {}
    for r in records:
        sig = r.get("content_sig")
        if readable_sig(sig):
            out.setdefault(sig, []).append(r)
    return out


def fingerprint_pairs(new_folders, gone_rows):
    """[(meta, row)] for every readable fingerprint held by exactly one new folder and
    exactly one gone row."""
    gone_by = _by_sig(gone_rows)
    return [(metas[0], gone_by[sig][0]) for sig, metas in _by_sig(new_folders).items()
            if len(metas) == 1 and len(gone_by.get(sig, ())) == 1]


_ARTICLES = {"the", "a", "an"}


def _title_keys(pairs):
    """Bucket keys for the earlier-copy search: the first four letters of the first word
    that isn't an article, per title. A prefilter only; the real test runs after it."""
    keys = set()
    for title, _ in pairs:
        words = [w for w in title.split() if w not in _ARTICLES] or title.split()
        if words:
            keys.add(words[0][:4])
    return keys


def _name_evidence(new_pairs, gone_pairs):
    for nt, na in new_pairs:
        for gt, ga in gone_pairs:
            if _authors_match_norm(na, ga) or _titles_match_norm(nt, gt):
                return True
    return False


def _title_evidence(new_pairs, gone_pairs):
    return any(_titles_match_norm(nt, gt) for nt, _ in new_pairs for gt, _ in gone_pairs)


def title_evidence(meta, row):
    return _title_evidence(_pairs(meta), _pairs(row))


def name_evidence(meta, row):
    """Test 2 of the rule: same author or same title, for any of the four combinations of
    the new folder's (tags, folder name) and the gone row's (stored, folder name) values."""
    return _name_evidence(_pairs(meta), _pairs(row))


def is_same_book(meta, row):
    return durations_match(meta.get("duration"), row.get("duration")) and name_evidence(meta, row)


def _same_book_hits(new_folders, gone_rows):
    """{new path: [gone ids]} for every pair that is the same book by the rule. Only pairs
    inside the ±2 s duration window are compared, via a duration-sorted list: a scan where
    thousands of folders moved at once (a renamed location) stays near-linear."""
    gone_sorted = sorted((g for g in gone_rows if _duration(g) > MIN_DURATION_S), key=_duration)
    durs = [_duration(g) for g in gone_sorted]
    gone_pairs = {g["id"]: _pairs(g) for g in gone_sorted}
    hits = {}
    for meta in new_folders:
        d = _duration(meta)
        if d <= MIN_DURATION_S:
            continue
        lo = bisect.bisect_left(durs, d - DURATION_TOLERANCE_S)
        hi = bisect.bisect_right(durs, d + DURATION_TOLERANCE_S)
        if lo == hi:
            continue
        new_pairs = _pairs(meta)
        for g in gone_sorted[lo:hi]:
            if _name_evidence(new_pairs, gone_pairs[g["id"]]):
                hits.setdefault(meta["path"], []).append(g["id"])
    return hits


def match(new_folders, gone_rows):
    """Decide relinks and earlier-copy candidates for one scan.

    ``new_folders``: extracted metadata dicts (path, folder_name_raw, title, author, duration).
    ``gone_rows``: books rows as dicts (id, path, folder_name_raw, title, author, duration).

    Returns (relinks, candidates):
      relinks    — [(meta, row)], each the only match of the other, both ways;
      candidates — [(meta, row, reason)] for pairs that share a TITLE but did not relink:
                   "duration_mismatch" (durations differ) or "ambiguous" (same book by the
                   rule, but not unique). Author-only pairs are never recorded. Found through
                   a title-key index (first four letters of the first non-article word); a
                   same-title pair whose titles start differently is not recorded, which only
                   costs a suggestion in the deferred earlier-copies tab, never a relink.
    """
    fingerprinted = fingerprint_pairs(new_folders, gone_rows)
    if fingerprinted:
        done_paths = {meta["path"] for meta, _ in fingerprinted}
        done_ids = {row["id"] for _, row in fingerprinted}
        relinks, candidates = match([m for m in new_folders if m["path"] not in done_paths],
                                    [g for g in gone_rows if g["id"] not in done_ids])
        return fingerprinted + relinks, candidates

    hits = _same_book_hits(new_folders, gone_rows)
    hits_back = {}
    for path, ids in hits.items():
        for gid in ids:
            hits_back.setdefault(gid, []).append(path)

    rows_by_id = {r["id"]: r for r in gone_rows}
    relinks = []
    relinked_paths = set()
    for meta in new_folders:
        ids = hits.get(meta["path"], [])
        if len(ids) == 1 and len(hits_back[ids[0]]) == 1:
            relinks.append((meta, rows_by_id[ids[0]]))
            relinked_paths.add(meta["path"])

    index = {}
    gone_pairs = {}
    for g in gone_rows:
        gone_pairs[g["id"]] = _pairs(g)
        for key in _title_keys(gone_pairs[g["id"]]):
            index.setdefault(key, []).append(g)

    candidates = []
    for meta in new_folders:
        if meta["path"] in relinked_paths:
            continue
        new_pairs = _pairs(meta)
        seen = set()
        for key in _title_keys(new_pairs):
            for row in index.get(key, ()):
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                if not _title_evidence(new_pairs, gone_pairs[row["id"]]):
                    continue
                if row["id"] in hits.get(meta["path"], []):
                    candidates.append((meta, row, "ambiguous"))
                elif not durations_match(meta.get("duration"), row.get("duration")):
                    candidates.append((meta, row, "duration_mismatch"))
    return relinks, candidates


def same_book_hits(new_folders, rows):
    """{new path: [row ids]} for every (new folder, row) pair that is the same book by the
    rule, unique or not. Same index as match()."""
    return _same_book_hits(new_folders, rows)


def matched_paths(new_folders, gone_rows):
    """Paths of new folders that match ANY gone row, unique or not. A cancelled scan holds
    these back: uniqueness can't be judged on a partial set (spec 3.5). A shared readable
    fingerprint counts as a match too."""
    gone_sigs = set(_by_sig(gone_rows))
    return (set(_same_book_hits(new_folders, gone_rows))
            | {m["path"] for m in new_folders if readable_sig(m.get("content_sig"))
               and m.get("content_sig") in gone_sigs})


def is_under(path, folder):
    """True if ``path`` is ``folder`` or inside it. A bare startswith would put
    "/Audiobooks/Dune Messiah/cover.jpg" under "/Audiobooks/Dune" (spec 4.4)."""
    try:
        return os.path.commonpath([os.path.abspath(path), os.path.abspath(folder)]) == \
            os.path.abspath(folder)
    except ValueError:
        return False


def swap_prefix(path, old, new):
    """``path`` with its ``old`` folder prefix replaced by ``new``; unchanged if not under it."""
    if not path or not is_under(path, old):
        return path
    rel = os.path.relpath(path, old)
    return new if rel == "." else os.path.join(new, rel)


# --- Positions across a change of a book's files (folder-watch spec 5.3, correction 1) ------
#
# A layout is a book's files in play order: [(file name, length in seconds)]. A multi-file
# book's comes from its book_files rows; a single-file book has none, so its layout is one
# entry, whose name is unknown (None) when it comes from the books row alone.

def layout_from_rows(rows, duration):
    """A layout from book_files rows (dicts with file_path, duration_ms, sorted by
    sort_order), or, with no rows, a single file of ``duration`` whose name is unknown."""
    if rows:
        rows = sorted(rows, key=lambda r: r.get("sort_order", 0))
        return [(os.path.basename(r["file_path"]), (r["duration_ms"] or 0) / 1000.0)
                for r in rows]
    return [(None, float(duration or 0.0))]


def layout_names(layout):
    """The file names of a layout, for "did the file list change": () for a single file,
    whose one name is never compared (the books row doesn't keep it, and the scanner and
    mpv measure its length differently)."""
    return () if len(layout) <= 1 else tuple(name for name, _ in layout)


def layout_changed(old, new, tolerance=0.5):
    """True if the files differ: a name, the count, or a length by more than ``tolerance``
    (both layouts measured by the scanner). A single file's unknown name matches any."""
    if len(old) != len(new):
        return True
    for (on, ol), (nn, nl) in zip(old, new):
        if on is not None and nn is not None and on != nn:
            return True
        if abs(ol - nl) > tolerance:
            return True
    return False


def file_order_key(name):
    """The scanner's order for a book's audio files (it sorts Path objects): the order of
    its book_files rows. convert_position places a removed file by this same key."""
    from pathlib import PurePath
    return PurePath(name)


# The player won't seek within this far of a file's end (mpv hangs there): a cross-file seek
# to such a target is abandoned and the file plays from its start (player.py's near-EOF
# guards, 2.0 s). A converted position this close to a file's end goes to the next file.
NEAR_FILE_END_S = 2.0
# Past the next file's start, so the player's lookup can't land a hair short of it, in the
# previous file (it sums cumulative_start_ms/1000; a layout sums float lengths).
NEXT_FILE_MARGIN_S = 0.05


def _off_file_end(new, pos):
    """``pos`` in the ``new`` layout, moved to just past the next file's start if it is
    within NEAR_FILE_END_S of its file's end and a next file exists, and to just past its
    own file's start if it sits on that boundary."""
    start = 0.0
    for i, (_, length) in enumerate(new):
        end = start + length
        if pos < end or i == len(new) - 1:
            if end - pos < NEAR_FILE_END_S and i < len(new) - 1:
                return end + NEXT_FILE_MARGIN_S
            if i > 0 and pos - start < NEXT_FILE_MARGIN_S:
                return start + NEXT_FILE_MARGIN_S   # on a boundary: clearly in this file
            return pos
        start = end
    return pos


def convert_position(old, new, pos, log=None):
    """See _convert_position; the result is kept off the last NEAR_FILE_END_S of a file
    that has a next one (Pryme, 2026-12-23: 60/60/30 s files at 119 opened at 60.0, and
    the end-of-book reload at the old end, 120.0, played on from 60)."""
    return convert_kept(old, new, pos, None, log)[0]


# A position this close to where a cut file ends is where the cut left it.
KEPT_NEAR_S = 2.0


def kept_place(new, kept):
    """Where ``kept`` is in the files ``new``, or None: its file is gone or still too short."""
    start = 0.0
    for name, length in new:
        if name == kept["file"] or len(new) == 1:
            return start + kept["offset"] if length >= kept["offset"] else None
        start += length
    return None


def convert_kept(old, new, pos, kept, log=None):
    """convert_position, remembering a position its file got too short for (Pryme,
    2026-12-30: a copy that fails partway must not cost the place in the book).
    Returns (position, kept).

    Past the end of the last file the position simply stays. In an earlier file it can't
    (those seconds are the next file's), and the player saves the book's end once a book
    opens past it, so ``kept`` = {"file", "offset", "end"} says where in its file the
    position was and where that file now ends. When the files change again and that file is
    long enough, a position still at that end goes back; one the listener has moved since
    is converted as usual, and ``kept`` is dropped."""
    if not pos or pos <= 0 or not old or not new:
        return pos, None
    if kept and abs(pos - kept["end"]) < KEPT_NEAR_S:
        start = 0.0
        for name, length in new:
            if name == kept["file"] or len(new) == 1:
                if length >= kept["offset"]:
                    return _off_file_end(new, start + kept["offset"]), None
                kept = {**kept, "end": start + length}
                break
            start += length
        return _off_file_end(new, _convert_position(old, new, pos, log)[0]), kept
    result, kept = _convert_position(old, new, pos, log)
    return (_off_file_end(new, result) if result > 0 else result), kept


def _convert_position(old, new, pos, log=None):
    """``pos`` (seconds into the book under the ``old`` layout) under the ``new`` layout: the
    same file, found by name, at the same offset. Returns (position, kept): if the file is
    now too short for it, the position is that file's end (the last file: it stays, past the
    end) and ``kept`` is convert_kept's; else ``kept`` is None.

    - Past the old end: the last file, at its offset.
    - The old file's name isn't in the new layout, in this order (Pryme, 2026-12-23: files
      renamed in place, or MP3s replaced by one M4B, must not reset a position to 0):
      1. exactly one new file matches the old file's length: that file, same offset;
      2. the layouts share no names, or their totals match within DURATION_TOLERANCE_S:
         the position is kept, clamped to the new total (the same audio, renamed or
         re-encoded; also a book whose stale rows from an earlier conversion are still in
         the DB);
      3. otherwise the file really was removed: the start of the first new file after it in
         the scanner's order (file_order_key), else the start of the last file.
    - The old file's name is unknown (a single-file book read from its books row): the one
      new file whose length matches the old book's, within DURATION_TOLERANCE_S. None, or
      more than one: the position is kept (clamped to the new end) and ``log`` is told.
    A position of 0 or less stays as it is: an unstarted book must not look started."""
    start, index = 0.0, len(old) - 1
    for i, (_, length) in enumerate(old):
        if pos < start + length or i == len(old) - 1:
            index = i
            break
        start += length
    name, old_len = old[index]
    offset = max(0.0, pos - start)
    new_total = sum(length for _, length in new)

    starts, s = [], 0.0
    for _, length in new:
        starts.append(s)
        s += length

    target = None
    if name is None:
        hits = [j for j, (_, length) in enumerate(new)
                if abs(length - old_len) <= DURATION_TOLERANCE_S]
        if len(hits) == 1:
            target = hits[0]
        elif len(new) == 1:
            target = 0
        else:
            if log is not None:
                log(f"no single new file matches the old length {old_len:.1f}s "
                    f"({len(hits)} do); position {pos:.1f} kept")
            return min(pos, new_total), None
    else:
        names = [n for n, _ in new]
        old_total = sum(length for _, length in old)
        if name in names:
            target = names.index(name)
        else:
            hits = [j for j, (_, length) in enumerate(new)
                    if abs(length - old_len) <= DURATION_TOLERANCE_S]
            shared = {n for n, _ in old} & {n for n in names if n is not None}
            if len(hits) == 1:
                target = hits[0]
            elif not shared or abs(old_total - new_total) <= DURATION_TOLERANCE_S:
                if log is not None:
                    log(f"{name!r} not in the new files, which "
                        f"{'share no names' if not shared else 'have the same total'}; "
                        f"position {pos:.1f} kept")
                return min(pos, new_total), None
            else:
                key = file_order_key(name)
                later = [j for j, n in enumerate(names)
                         if n is not None and file_order_key(n) > key]
                return (starts[later[0]] if later else starts[-1]), None
    length = new[target][1]
    end = starts[target] + length
    kept = None
    if length < offset <= old_len:
        kept = {"file": new[target][0], "offset": offset, "end": end}
        if log is not None:
            log(f"{new[target][0]!r} is now {length:.1f}s, too short for the position at "
                f"{offset:.1f}; remembered in case it grows back")
    if target == len(new) - 1:
        return starts[target] + offset, kept
    return starts[target] + min(offset, length), kept
