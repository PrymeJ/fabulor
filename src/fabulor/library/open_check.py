"""Can this book be opened? One shared check (review/Spec_261222_folder_watch.md section 5,
retry detail 3 and 5.0).

Not ``os.path.exists`` on the folder: on Pryme's FUSE NTFS drive a folder deleted while a book
played stays behind, holding only ``.fuse_hidden…`` files (live check, 2026-12-22), so a folder
that exists proves nothing.

``check_openable`` returns:
  OK          — the folder can be listed and holds audio (and, with ``files=True`` and more
                than one audio file in it, every stored ``book_files`` path exists);
  MISSING     — it can't be listed, holds no audio, or a stored file is gone;
  STALE       — with ``files=True``: the folder holds more than one audio file and the stored
                ``book_files`` rows are none of them, or only some (files were added, or the
                book was read as a single file). A re-read fixes it (Pryme, 2026-12-23); the
                player can't open a multi-file folder without rows. A stored file that is gone
                stays MISSING: a folder being moved away loses its files one by one, and a
                re-read then would shrink its rows so the copy could no longer relink.
  UNREACHABLE — the book's location can't be reached (root gone, unlistable, or empty on a
                different filesystem than recorded — the scanner's empty-location rule). Its
                books must never be flagged missing.

No Qt; safe to call off the main thread with its own LibraryDB.
"""
import os
from pathlib import Path

from .relink import is_under

OK = "ok"
MISSING = "missing"
STALE = "stale"
UNREACHABLE = "unreachable"

AUDIO_EXTS = {'.m4b', '.mp3', '.flac', '.m4a'}   # same set as ScannerWorker.AUDIO_EXTS


def location_of(path, locations):
    """The scan location ``path`` lies under (the deepest one), or None."""
    under = [loc for loc in locations if is_under(path, loc)]
    return max(under, key=len) if under else None


class LocationIndex:
    """location_of for many paths against one set of locations: the locations are
    normalised once, and each path takes one abspath and a prefix test per location, with a
    separator so /A/Dune doesn't take /A/Dune Messiah (round H item 3). Same answers as
    location_of, ties included (the first of the longest, in the order given)."""

    def __init__(self, locations):
        entries = []
        for loc in locations:
            norm = os.path.abspath(loc)
            prefix = norm if norm.endswith(os.sep) else norm + os.sep
            entries.append((norm, prefix, loc))
        # sorted() is stable with reverse=True: equal lengths keep the given order.
        self._entries = sorted(entries, key=lambda e: len(e[2]), reverse=True)

    def location_of(self, path):
        p = os.path.abspath(path)
        for norm, prefix, loc in self._entries:
            if p == norm or p.startswith(prefix):
                return loc
        return None


def _reachable(loc, recorded):
    """Exists, can be listed, and if it holds no folders it is the same filesystem as
    ``recorded`` at its last walk that found folders (scanner.py's empty-location rule)."""
    from .scanner import _fs_identity, _same_filesystem
    root = Path(loc)
    try:
        if not root.exists():
            return False
        has_dirs = any(e.is_dir() for e in root.iterdir())
    except OSError:
        return False
    return has_dirs or _same_filesystem(recorded, _fs_identity(loc))


def gather_inputs(db, path):
    """Everything the check reads from the database, as plain values: call on the main
    thread. The background check then touches only the filesystem (no LibraryDB on a pool
    thread while the main thread uses the database: the SQLite 3.51.0 deadlock pattern in
    CLAUDE.md, 2026-12-22)."""
    loc = location_of(path, db.get_scan_locations())
    return {
        "location": loc,
        "recorded": db.get_location_identity(loc) if loc is not None else None,
        "files": [row["file_path"] for row in db.get_book_files(path)],
    }


def check_inputs(inputs, path, files=True):
    """The check itself, filesystem only. ``inputs`` comes from gather_inputs."""
    loc = inputs["location"]
    if loc is not None and not _reachable(loc, inputs["recorded"]):
        return UNREACHABLE
    try:
        names = [f for f in Path(path).iterdir() if f.is_file()]
    except OSError:
        return MISSING
    from .scanner import is_hidden_name
    # Hidden files never count (macOS "._01.mp3"), as in the scanner and the player.
    audio = [f for f in names if f.suffix.lower() in AUDIO_EXTS and not is_hidden_name(f.name)]
    if not audio:
        return MISSING
    # The stored rows matter only while the folder has more than one audio file, as in
    # Player._resolve_playlist, which plays a lone file without reading book_files. A book
    # reduced to one file keeps stale rows (TODO.md) and plays fine.
    if files and len(audio) > 1:
        for file_path in inputs["files"]:
            if not os.path.exists(file_path):
                return MISSING
        on_disk = {os.path.normpath(str(f)) for f in audio}
        stored = {os.path.normpath(p) for p in inputs["files"]}
        if not stored or stored < on_disk:
            return STALE
    return OK


def check_openable(db, path, files=True):
    return check_inputs(gather_inputs(db, path), path, files)
