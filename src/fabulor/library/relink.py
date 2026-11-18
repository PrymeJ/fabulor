"""Book identity across folder moves: the matching rule.

Pure functions, no database or Qt. The scanner hands in the folders this scan found that
have no ``books`` row ("new folders", as extracted metadata dicts) and the rows whose folder is
gone ("gone rows"), and gets back which pairs are the same book. Spec:
review/Spec_261118_book_identity.md section 3.

The rule, in short: a pair is the same book when the durations agree within ±2 s (both over
60 s) AND the authors or the titles agree. It relinks only when the match is unique both ways.
Every test is yes/no, OR-ed across the value pairs each side offers; nothing is scored or
summed, so a fact that appears in two pairs (an untagged folder's title IS its folder name)
cannot count twice.
"""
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


def titles_match(a, b):
    """Yes/no: similarity ≥ 0.8, or one title's words are all in the other (≥ 2 words).
    An empty title never matches (SequenceMatcher("", "") is 1.0)."""
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return False
    if difflib.SequenceMatcher(None, na, nb).ratio() >= TITLE_SIMILARITY:
        return True
    ta, tb = set(na.split()), set(nb.split())
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(small) >= 2 and small <= big


def authors_match(a, b):
    """Yes/no: the same set of name words, non-empty."""
    na, nb = normalize(a), normalize(b)
    return bool(na) and bool(nb) and set(na.split()) == set(nb.split())


def durations_match(a, b):
    try:
        a, b = float(a or 0), float(b or 0)
    except (TypeError, ValueError):
        return False
    return a > MIN_DURATION_S and b > MIN_DURATION_S and abs(a - b) <= DURATION_TOLERANCE_S


def _new_pairs(meta):
    return [(meta.get("title"), meta.get("author")),
            folder_pair(meta.get("folder_name_raw") or os.path.basename(meta.get("path", "")))]


def _gone_pairs(row):
    return [(row.get("title"), row.get("author")),
            folder_pair(row.get("folder_name_raw") or os.path.basename(row.get("path", "")))]


def title_evidence(meta, row):
    return any(titles_match(nt, gt) for nt, _ in _new_pairs(meta) for gt, _ in _gone_pairs(row))


def name_evidence(meta, row):
    """Test 2 of the rule: same author or same title, for any of the four combinations of
    the new folder's (tags, folder name) and the gone row's (stored, folder name) values."""
    for nt, na in _new_pairs(meta):
        for gt, ga in _gone_pairs(row):
            if authors_match(na, ga) or titles_match(nt, gt):
                return True
    return False


def is_same_book(meta, row):
    return durations_match(meta.get("duration"), row.get("duration")) and name_evidence(meta, row)


def match(new_folders, gone_rows):
    """Decide relinks and earlier-copy candidates for one scan.

    ``new_folders``: extracted metadata dicts (path, folder_name_raw, title, author, duration).
    ``gone_rows``: books rows as dicts (id, path, folder_name_raw, title, author, duration).

    Returns (relinks, candidates):
      relinks    — [(meta, row)], each the only match of the other, both ways;
      candidates — [(meta, row, reason)] for pairs that share a TITLE but did not relink:
                   "duration_mismatch" (durations differ) or "ambiguous" (same book by the
                   rule, but not unique). Author-only pairs are never recorded.
    """
    hits = {}       # new path -> [gone ids]
    hits_back = {}  # gone id -> [new paths]
    for meta in new_folders:
        for row in gone_rows:
            if is_same_book(meta, row):
                hits.setdefault(meta["path"], []).append(row["id"])
                hits_back.setdefault(row["id"], []).append(meta["path"])

    relinks = []
    relinked_paths = set()
    rows_by_id = {r["id"]: r for r in gone_rows}
    for meta in new_folders:
        ids = hits.get(meta["path"], [])
        if len(ids) == 1 and len(hits_back[ids[0]]) == 1:
            relinks.append((meta, rows_by_id[ids[0]]))
            relinked_paths.add(meta["path"])

    candidates = []
    for meta in new_folders:
        if meta["path"] in relinked_paths:
            continue
        for row in gone_rows:
            if not title_evidence(meta, row):
                continue
            if row["id"] in hits.get(meta["path"], []):
                candidates.append((meta, row, "ambiguous"))
            elif not durations_match(meta.get("duration"), row.get("duration")):
                candidates.append((meta, row, "duration_mismatch"))
    return relinks, candidates


def matched_paths(new_folders, gone_rows):
    """Paths of new folders that match ANY gone row, unique or not. A cancelled scan holds
    these back: uniqueness can't be judged on a partial set (spec 3.5)."""
    return {meta["path"] for meta in new_folders
            if any(is_same_book(meta, row) for row in gone_rows)}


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
