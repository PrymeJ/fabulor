import logging
import threading
import os
import re
import hashlib
import platformdirs
import mutagen
from pathlib import Path
from PIL import Image
from PySide6.QtCore import QObject, Signal, QThread
from PySide6.QtGui import QImage
from ..db import FILE_RULES, LibraryDB
from . import relink

logger = logging.getLogger(__name__)


def _fs_identity(path):
    """(st_dev, f_fsid) of the filesystem holding ``path``; either may be None/0.

    f_fsid identifies the filesystem itself (btrfs: UUID + subvolume, ext4: UUID), so it
    survives reboots and plug order, but it is 0 on FUSE (Pryme's NTFS drive). st_dev is the
    device number: stable for an internal disk, anonymous per mount on btrfs. Neither alone
    is enough; see _same_filesystem and review/Spec_261118_book_identity.md section 3.1."""
    try:
        st_dev = os.stat(path).st_dev
    except OSError:
        return (None, None)
    try:
        fs_id = os.statvfs(path).f_fsid
    except (OSError, AttributeError):
        fs_id = 0
    # f_fsid is an unsigned 64-bit value and uses the top bit on btrfs; SQLite integers
    # are signed 64-bit, so store the same 64 bits as a signed number (equality is all
    # that is ever asked of it).
    if fs_id >= 1 << 63:
        fs_id -= 1 << 64
    return (st_dev, fs_id)


def _same_filesystem(recorded, current):
    """True if ``current`` is the filesystem ``recorded`` at the location's last walk that
    found folders. Either value matching is enough. A zero f_fsid is "no information", never
    a match (0 == 0 would make any two FUSE filesystems the same one). Nothing recorded means
    False: an empty location that was never seen with books is left alone."""
    rec_dev, rec_fsid = recorded
    cur_dev, cur_fsid = current
    if rec_fsid and cur_fsid and rec_fsid == cur_fsid:
        return True
    return rec_dev is not None and cur_dev is not None and rec_dev == cur_dev


_IMAGE_EXTS = {'.jpg', '.jpeg', '.png'}


# A stored fingerprint starting with this mark means "the files were these, and some couldn't
# be read" (change-aware Rescan plan, section 3). Not a readable fingerprint: is_readable_sig.
UNREADABLE_MARK = relink.UNREADABLE_MARK   # "!"
# After UNREADABLE_MARK: "a file had just got shorter and may still be being copied; its old
# length was kept" (ScannerWorker._keep_stored). Such a book is read again once its folder
# has been unchanged for UNREADABLE_QUIET_S (freshness.check_folder).
SHORTENED_MARK = UNREADABLE_MARK + "~"
# content_shape keeps mtimes modulo 15 minutes, so a FAT/exFAT time-zone or DST shift (a whole
# number of quarter hours) leaves it unchanged (plan, section 4).
SHAPE_MODULO_NS = 900 * 10 ** 9


def _fingerprint_entry_wanted(name, wanted):
    return (os.path.splitext(name)[1].lower() in wanted and not is_hidden_name(name)
            and not is_temporary_name(name))


def _hash_fingerprint(stats):
    """(content_sig, content_shape) from (name, size, mtime_ns) triples. Built as bytes with
    os.fsencode: a file name that isn't valid UTF-8 (a Latin-1 name on Linux) arrives as a
    str with surrogate characters, and str.encode() raises on those. For a valid UTF-8 name
    the bytes, and so the hash, are the same as encoding the str."""
    sig, shape = [], []
    for name, size, mtime_ns in stats:
        head = os.fsencode(name) + b"\0" + str(size).encode() + b"\0"
        sig.append(head + str(mtime_ns).encode())
        shape.append(head + str(mtime_ns % SHAPE_MODULO_NS).encode())
    return (hashlib.sha1(b"\n".join(sorted(sig))).hexdigest(),
            hashlib.sha1(b"\n".join(sorted(shape))).hexdigest())


def content_fingerprint(files, audio_exts):
    """(content_sig, content_shape) of a book folder's audio and image files, from a list of
    its files (Paths). content_sig is a hash of the sorted (name, size, mtime_ns) triples;
    names, not paths, so moving the folder on the same filesystem keeps it. Used to tell
    "unchanged" from "changed" (spec 2026-11-18 section 8, folder-watch spec 4.1); not used
    for identity. content_shape is the same with mtimes modulo 15 minutes (SHAPE_MODULO_NS).
    (None, None) if a file can't be stat'ed (it vanished mid-scan)."""
    wanted = audio_exts | _IMAGE_EXTS
    stats = []
    try:
        for f in files:
            if _fingerprint_entry_wanted(f.name, wanted):
                st = f.stat()
                stats.append((f.name, st.st_size, st.st_mtime_ns))
    except OSError:
        return None, None
    return _hash_fingerprint(stats)


def content_sig(files, audio_exts):
    """content_fingerprint's first half: the fingerprint, or None."""
    return content_fingerprint(files, audio_exts)[0]


def folder_fingerprint(folder, audio_exts, stop=None):
    """(content_sig, content_shape) of a folder, listed with os.scandir: one stat a file
    instead of Path.iterdir's two, the same values as content_fingerprint (measured,
    review/Report_261223_fingerprint_check_cost.md). None if the folder can't be listed, or
    ``stop()`` became true between two files (the checker at quit); (None, None) if a file
    vanished while it was read."""
    wanted = audio_exts | _IMAGE_EXTS
    stats = []
    try:
        it = os.scandir(folder)
    except OSError:
        return None
    try:
        with it:
            for e in it:
                if stop is not None and stop():
                    return None
                if _fingerprint_entry_wanted(e.name, wanted) and e.is_file():
                    st = e.stat()
                    stats.append((e.name, st.st_size, st.st_mtime_ns))
    except OSError:
        return None, None
    return _hash_fingerprint(stats)


def is_readable_sig(sig):
    """A stored fingerprint of a book whose files were all read: non-empty and without
    UNREADABLE_MARK. The one test for "is this a real fingerprint" (Pryme, 2026-12-23: a
    marked value is true as a string, and would have let a half-copied book in)."""
    return bool(sig) and not sig.startswith(UNREADABLE_MARK)


def stored_sig(sig, all_read):
    """The value to store for a fingerprint taken at a read: the fingerprint itself if every
    file was read, else marked (so an unreadable book doesn't look changed at every launch,
    and doesn't look readable either). "" if there is no fingerprint."""
    if not sig:
        return ""
    return sig if all_read else UNREADABLE_MARK + sig


def fingerprint_unchanged(stored, current):
    """True if a folder's current fingerprint matches what was stored at its last read,
    marked or not. An empty or missing stored value never matches (read it once)."""
    if not stored or not current:
        return False
    return bare_sig(stored) == current


def sig_mark(stored):
    """The mark a stored fingerprint starts with: SHORTENED_MARK, UNREADABLE_MARK or ""."""
    for mark in (SHORTENED_MARK, UNREADABLE_MARK):
        if stored and stored.startswith(mark):
            return mark
    return ""


def bare_sig(stored):
    return stored[len(sig_mark(stored)):]


def quiet_in(folder, quiet_s):
    """Seconds until ``folder`` has been unchanged for ``quiet_s`` (last_change), 0.0 if it
    already has. A change dated in the future (a wrong clock) doesn't count, or it would
    never be quiet."""
    import time
    changed = last_change(folder)
    if changed is None:
        return 0.0
    age = time.time() - changed
    return max(0.0, quiet_s - age) if age > -60.0 else 0.0


# Temporary names a copy writes under before renaming a file into place (folder-watch spec
# 5.3). Provisional until Pryme's Dolphin copy is recorded: a KIO copy from a local disk to
# the NTFS drive (2026-12-23) wrote every file under its final name, no .part.
_TEMP_SUFFIXES = ('.part', '.crdownload', '.tmp', '.partial', '.download', '.filepart',
                  '.!qb', '.opdownload')
_RSYNC_TEMP = re.compile(r'^\..+\.[A-Za-z0-9]{6}$')    # rsync's hidden ".name.XXXXXX"
# A temporary file untouched this long is abandoned (a cancelled copy) and no longer holds
# the folder back; the folder is judged by its other files.
ABANDONED_TEMP_S = 600.0
# How long after its last change a folder without audio may still be a book arriving: a
# flagged book's folder here (_run_small_scan), and what the watcher keeps tracking.
NO_AUDIO_LIMIT_S = 1800.0


# A re-read request's snapshot meaning "read it now, whatever its snapshot", as long as it has
# audio and no copy is in progress: the app's re-read of a book that failed to open because
# its stored rows don't match its folder (open_check.STALE).
REREAD_NOW = "*"


def is_temporary_name(name):
    """A name a copy writes under before renaming the file into place. Used only to tell
    that a copy is still in progress (folder_snapshot); whether a file belongs to the book
    is is_hidden_name and is_book_audio."""
    lower = name.lower()
    return lower.endswith(_TEMP_SUFFIXES) or bool(_RSYNC_TEMP.match(name))


def is_hidden_name(name):
    """A hidden file or folder: its name starts with '.' (Pryme, 2026-12-23). A hidden file
    is never book audio, cover art or a cue file: macOS leaves "._01.mp3" resource-fork
    files beside the real ones on NTFS, exFAT and USB drives, and rsync and Fabricator write
    to hidden temporary names. A hidden folder directly inside a location is never a book
    (".Trash-1000"). Names starting with '_' are not hidden. The one check shared by the
    scanner, content_sig, Player._resolve_playlist and open_check, so they all agree."""
    return name.startswith('.')


def is_book_audio(name, audio_exts):
    """An audio file of the book: an audio extension, not hidden, not a temporary name."""
    return (os.path.splitext(name)[1].lower() in audio_exts and not is_hidden_name(name)
            and not is_temporary_name(name))


def folder_snapshot(folder, audio_exts, now=None):
    """(has_audio, snapshot, unfinished) of a folder being copied in, or None if it can't be
    listed (folder-watch spec 5.3, Pryme's rule: finished when two snapshots about 5 s apart
    are the same).

    The snapshot covers every entry: (name, kind, size, mtime_ns) for files of any
    extension, and subfolder names. Not content_sig, which keeps only audio and images:
    with it, a multi-file book copying its next file under a temporary name looks finished.
    ``unfinished``: a temporary file (is_temporary_name) touched within ABANDONED_TEMP_S.
    ``.fuse_hidden…`` files are ignored altogether: they are deleted files the FUSE drive
    couldn't remove (spec 5.1), not a copy in progress. ``has_audio`` counts audio files
    under their final names only."""
    import time
    now = time.time() if now is None else now
    entries, has_audio, unfinished = [], False, False
    try:
        with os.scandir(folder) as it:
            for e in it:
                if e.name.startswith('.fuse_hidden'):
                    continue
                name = os.fsencode(e.name)
                if e.is_dir(follow_symlinks=False):
                    entries.append(name + b"\0d")
                    continue
                st = e.stat(follow_symlinks=False)
                entries.append(b"\0".join((name, b"f", str(st.st_size).encode(),
                                           str(st.st_mtime_ns).encode())))
                if is_temporary_name(e.name):
                    if now - st.st_mtime < ABANDONED_TEMP_S:
                        unfinished = True
                elif is_book_audio(e.name, audio_exts):
                    has_audio = True
    except OSError:
        return None
    return has_audio, hashlib.sha1(b"\n".join(sorted(entries))).hexdigest(), unfinished


def last_change(folder):
    """The newest of mtime and ctime over a folder and its entries (seconds), or None if it
    can't be listed. ctime too: a copy keeps the source's mtime (Dolphin, ``cp -p``), but
    ctime is when the file was written here (checked on Pryme's NTFS drive)."""
    try:
        st = os.stat(folder)
        newest = max(st.st_mtime, st.st_ctime)
        with os.scandir(folder) as it:
            for e in it:
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                newest = max(newest, st.st_mtime, st.st_ctime)
    except OSError:
        return None
    return newest


# flag_gone: True flags gone rows, False reports them unflagged, None (the default) decides
# by the scan: a waiting scan flags, a no-wait scan holds them while folders are unsettled.
_FLAG_RANK = {False: 0, None: 1, True: 2}


def merge_small_requests(queued, new):
    """One small-scan request out of a queued one and a new one (folder-watch spec 5.3,
    Pryme's correction 4: the queue used to be a flag, and lost what each caller asked for).
    Locations are joined, and "all" (None) absorbs the rest. Ready snapshots are merged, the
    newer one winning for the same folder. ``wait`` holds if either asked for it, so a
    failed-open retry queued with a watcher scan still settles new folders. ``flag_gone``:
    the stronger request wins, True over None over False. Holding is a deferral that a later
    scan can make up; a request to flag (a retry, the watcher's 30 s mark) must not be lost
    to a later request that would have held, or the gone rows wait for another event.
    ``reread`` ({path: snapshot}) is merged like ``ready``; ``check_all`` (a Rescan's
    fingerprint check) holds if either asked for it."""
    if queued is None:
        return dict(new)
    if queued["locations"] is None or new["locations"] is None:
        locations = None
    else:
        locations = sorted(set(queued["locations"]) | set(new["locations"]))
    return {"locations": locations, "ready": {**queued["ready"], **new["ready"]},
            "wait": queued["wait"] or new["wait"],
            "flag_gone": max(queued["flag_gone"], new["flag_gone"], key=_FLAG_RANK.get),
            # An app re-read (REREAD_NOW) isn't replaced by a watcher's snapshot.
            "reread": {p: (REREAD_NOW if REREAD_NOW in (queued.get("reread", {}).get(p),
                                                        new.get("reread", {}).get(p)) else snap)
                       for p, snap in {**queued.get("reread", {}),
                                       **new.get("reread", {})}.items()},
            "check_all": queued.get("check_all", False) or new.get("check_all", False)}


class ScannerWorker(QObject):
    progress = Signal(int, int)  # processed, total
    finished = Signal(int, bool) # total_processed, cancelled
    # [(book_id, old_path, new_path)] after a scan relinked moved folders to their existing
    # rows. Emitted after the commit, before finished. Spec 4.1: the main thread swaps the
    # loaded book's in-memory paths.
    books_relinked = Signal(list)
    # An unexpected exception ended the scan. Emitted (with a one-line reason) just before
    # finished(processed, True), so the main thread can report a failure rather than a
    # success or a user cancel. finished is still emitted exactly once.
    failed = Signal(str)
    # [(book_path, active_cover_file)] for relinked books whose active cover file changed,
    # after books_relinked: the Library caches pictures by book id and must reload them.
    covers_changed = Signal(list)
    # [(book_id, old_layout, new_layout)] for books whose files changed in this scan (a file
    # added, removed or a different length), after the commit and after their saved positions
    # were converted in the DB and config (folder-watch spec 5.3, correction 1). The main
    # thread reloads the loaded book if it is one of them.
    files_changed = Signal(list)
    # {path: seconds} for books whose shorter file wasn't believed yet (_keep_stored): read
    # them again then. After the commit, from full and small scans.
    recheck_later = Signal(dict)
    # The full scan's inserted books, {path: snapshot taken before its files were read},
    # emitted before finished: the watcher starts their re-check (spec 5.3, correction 3).
    inserted_books = Signal(dict)
    # The small scan's report, emitted just before finished: lists of what it relinked
    # ((book_id, old_path, new_path)), inserted, re-read, flagged missing, held back
    # (spec 4.2) and left unsettled. Launch uses it to skip a refresh when nothing
    # changed; the watcher uses "unsettled" to schedule another scan (a long copy sends
    # no further events). Spec 5.3 adds "pending" (settled, but its audio couldn't be
    # read or has no length: not inserted), "gone_unflagged" (gone rows left unflagged
    # because folders are still being copied) and "snapshots" ({path: snapshot} for the
    # unsettled folders, so the watcher can take over without starting from nothing).
    result = Signal(dict)

    def __init__(self, db_path, force_refresh=False, locations=None, ready=None, wait=True,
                 flag_gone=None, reread=None, check_all=False):
        super().__init__()
        self.db_path = db_path
        self._running = threading.Event()
        self._running.set()
        self.force_refresh = force_refresh
        self._locations = locations  # None = use all configured locations
        # Small scans only (spec 5.3). wait=False: a watcher's scan, which inserts only the
        # folders in ``ready`` ({path: snapshot} the watcher saw hold still) whose snapshot
        # is still the same, and reports every other new folder as unsettled instead of
        # waiting. flag_gone: True flags gone rows, False reports them instead, None (the
        # default) flags unless this is a no-wait scan with folders still unsettled.
        self._ready = dict(ready or {})
        self._inserted = {}
        self._wait = wait
        self._flag_gone = flag_gone
        # The watcher's re-check (spec 5.3, correction 3): known books to re-read,
        # {path: snapshot the watcher saw hold still}. Re-read only if the folder still has
        # that snapshot; otherwise reported as reread_skipped (it changed again).
        self._reread = dict(reread or {})
        # A Rescan (Plan_261223 section 2): after the small scan's own work, compare every
        # known book under the reachable locations with its stored fingerprint, and report
        # the changed ones (re-read by the app's batches) and those still being written.
        self._check_all = check_all

    def stop(self):
        self._running.clear()

    def _finish(self, processed, cancelled):
        """Emit finished at most once per scan. The QThread only quits on finished
        (LibraryScanner.start), so a scan that never emits it leaves is_running() True
        and blocks every later scan."""
        if self._finished_sent:
            return
        self._finished_sent = True
        self.finished.emit(processed, cancelled)

    def run_scan(self):
        """A scan always finishes. An unexpected exception anywhere in the scan is logged
        with its traceback and reported through failed, then finished(processed, True).
        Found 2026-12-22: one book folder with a non-UTF-8 name made apply_scan_writes
        raise, nothing was saved, finished was never emitted and is_running() stayed True."""
        self._guarded(self._run_scan)

    def run_small_scan(self):
        """The small scan (review/Spec_261222_folder_watch.md section 3): list the location
        roots, open only unknown folders and folders of books flagged missing, settle the
        new folders, relink or insert them, then flag what is still gone. Finishes like
        run_scan, always, exactly once; finished arrives when the scan is "finished" in
        the spec's sense (every new folder settled and matched, or the limit passed)."""
        self._guarded(self._run_small_scan)

    def _guarded(self, body):
        self._finished_sent = False
        self._processed = 0
        try:
            body()
        except Exception as e:
            logger.exception("[SCAN-FAILED] the scan raised; nothing after the failure was written")
            self.failed.emit(f"{type(e).__name__}: {e}")
            self._finish(self._processed, True)

    AUDIO_EXTS = {'.m4b', '.mp3', '.flac', '.m4a'}
    # Small scan settling (spec 4.1 and section 3 step 4). Provisional: the final values
    # come from the spec's section 7 measurements on Pryme's drive.
    SETTLE_INTERVAL_S = 5.0   # a folder is settled when unchanged across two checks this far apart
    SETTLE_LIMIT_S = 30.0     # after this, gone rows are flagged even if a folder is still settling
    # A new book with some unreadable audio goes in once it has been unchanged this long
    # (spec 5.3): long enough that it isn't still being copied.
    UNREADABLE_QUIET_S = ABANDONED_TEMP_S

    def _run_scan(self):
        """The full scan: discover, flag missing, extract, write. Split into steps on
        2026-12-22 so the small scan (folder-watch spec section 3) can reuse them; the
        order and every decision below are unchanged."""
        db = LibraryDB(self.db_path)
        locations = self._locations if self._locations is not None else db.get_scan_locations()

        found = self._discover(db, locations)
        if found is None:
            # Must still emit finished (cancelled=True) — the only thing that
            # tells the QThread to quit is worker.finished.connect(thread.quit)
            # in LibraryScanner.start(). Skipping the emit here left the thread
            # running forever, blocking any new scan from starting.
            self._finish(0, True)
            return
        book_dirs, skipped_dirs, walked_locations = found

        # Optimization: Get all known paths first to avoid re-extracting tags
        known_paths = db.get_all_book_paths()
        reread = self._flag_missing(db, book_dirs, skipped_dirs, walked_locations)

        pending, processed, stopped = self._extract(db, book_dirs, known_paths, reread)
        if stopped:
            # A cancelled scan must still emit finished (cancelled=True), not just
            # `return` bare — the only thing that tells the QThread to quit is
            # worker.finished.connect(thread.quit) in LibraryScanner.start(). Skipping
            # the emit here left the thread running forever, blocking any new scan
            # from starting (found live: cancel a scan, then try to start another —
            # it silently no-oped because is_running() stayed True). The cancelled
            # flag itself is what lets _on_scan_finished skip overwriting the "Scan
            # cancelled." banner with "Library updated: N books." — flush any pending
            # batch first so cancelling mid-scan doesn't lose books already extracted.
            # This also covers a stop inside the LAST book, where the loop ran out
            # before its top-of-loop check could see it (relinks held back either way).
            self._write_results(db, pending, known_paths, cancelled=True)
            self._emit_inserted()
            self._finish(processed, True)
            return

        self._write_results(db, pending, known_paths, cancelled=False)
        self._emit_inserted()
        self._finish(processed, False)

    def _emit_inserted(self):
        if self._inserted:
            self.inserted_books.emit(dict(self._inserted))

    def _run_small_scan(self):
        import time
        db = LibraryDB(self.db_path)
        locations = self._locations if self._locations is not None else db.get_scan_locations()
        known_paths = db.get_all_book_paths()
        flagged = db.get_missing_book_paths()
        result = {"relinked": [], "inserted": [], "reread": [], "flagged": [],
                  "held": [], "unsettled": [], "pending": [], "gone_unflagged": [],
                  "snapshots": {}, "unflagged": [], "reread_skipped": [],
                  # Flagged books among "unsettled": the watcher keeps tracking them while
                  # they hold files but no audio, where an unknown folder is "not a book".
                  "returning": [],
                  # {path: snapshot before its files were read} for inserted and re-read
                  # books: the re-check's baseline.
                  "read_snapshots": {},
                  # What this scan was asked (the watcher matches results to its requests).
                  "request": {"locations": None if self._locations is None
                              else list(self._locations),
                              "ready": sorted(self._ready), "flag_gone": self._flag_gone,
                              "reread": sorted(self._reread),
                              "check_all": self._check_all},
                  # A Rescan's fingerprint check: books to re-read, books still being
                  # written, and the locations that couldn't be reached.
                  # "recent": changed books touched within COPYING_RECENT_S that held still
                  # (also in "changed"); their re-read isn't settled.
                  "changed": [], "copying": [], "unreachable": [], "recent": []}

        listed, skipped, new_dirs, reread_dirs, walked = self._list_locations(
            db, locations, known_paths, flagged)
        result["unreachable"] = [loc for loc in locations if loc not in walked]
        gone = set()
        for loc in walked:
            gone |= db.get_non_deleted_book_paths_under(loc) - listed - skipped

        # First pass: a new folder whose fingerprint equals a gone row's (a rename, nothing
        # being written) goes into a first batch with the flagged books to re-read, and is
        # written before waiting for anything else, so a rename never waits on an unrelated
        # copy. Folders sharing that fingerprint stay in the same batch, so the matcher's
        # uniqueness rule still sees all of them.
        # A shape match counts too: the same files with their times moved by whole quarter
        # hours (a FAT/exFAT drive after a DST or time-zone change; plan section 4).
        gone_sigs = set(db.get_content_sig_map(gone).values())
        gone_shapes = set(db.get_content_shape_map(gone).values())
        first, rest, previous = [], [], {}
        for folder in new_dirs:
            state = self._folder_state(folder)
            if state is None:
                continue
            has_audio, sig, snap, unfinished, shape = state
            if has_audio and ((sig and sig in gone_sigs) or (shape and shape in gone_shapes)):
                first.append(folder)
            else:
                rest.append(folder)
                previous[str(folder)] = (snap, unfinished)

        # A flagged book found again (spec 3.1): unflagged at once if its fingerprint is the
        # stored one (the same files came back: a remount, a move back). Otherwise it may be
        # a copy still being written (Pryme, 2026-12-23: a re-read of the first of two files
        # kept the book at 30 s), so it settles like a new folder and is re-read after.
        # Without audio it stays flagged and unchanged (a re-read would clear the flag and
        # zero its duration, so it could never relink). But a copy from another drive makes
        # the folder before its audio, and nothing written inside it touches the watched
        # root: if it changed recently it is reported, never waited for, so the watcher
        # tracks it (Pryme, 2026-12-28: such a book stayed missing until a Rescan).
        stored_sigs = db.get_content_sig_map([str(d) for d in reread_dirs])
        stored_shapes = db.get_content_shape_map([str(d) for d in reread_dirs])
        reread_later, no_audio_yet = [], {}
        for folder in reread_dirs:
            state = self._folder_state(folder)
            if state is None:
                continue
            has_audio, sig, snap, unfinished, shape = state
            if not has_audio:
                changed = last_change(folder)
                if changed is not None and time.time() - changed < NO_AUDIO_LIMIT_S:
                    no_audio_yet[str(folder)] = snap
                continue
            same = sig and stored_sigs.get(str(folder)) == sig
            shifted = (not same and sig and shape
                       and stored_shapes.get(str(folder)) == shape)
            if not unfinished and (same or shifted):
                if shifted:
                    # The clock moved, the files didn't: keep the fingerprint current.
                    db.set_fingerprints([(str(folder), sig, shape)])
                    logger.warning(f"[FP-SHIFT] {str(folder)!r}: file times moved by whole "
                                   f"quarter hours; fingerprint updated")
                db.set_book_missing(str(folder), False)
                result["unflagged"].append(str(folder))
                logger.warning(f"[SMALL-SCAN] {str(folder)!r} is back, unchanged; unflagged")
            else:
                reread_later.append(folder)
                rest.append(folder)
                previous[str(folder)] = (snap, unfinished)

        processed = 0
        reread = {str(d) for d in reread_later}
        done, n = self._small_batch(db, first, known_paths, set(), result)
        processed += n
        if not done:
            return self._small_end(result, processed, True)

        # The watcher's re-reads: known books that changed and held still. Not waited for:
        # one that changed again since is reported, and the watcher asks once it holds.
        asked = []
        for path, snap in sorted(self._reread.items()):
            if path not in known_paths or path in flagged:
                continue                  # gone from the DB, or handled as a flagged book
            state = self._folder_state(Path(path))
            if (state is not None and state[0] and not state[3]
                    and (snap == REREAD_NOW or (snap is not None and state[2] == snap))):
                asked.append(Path(path))
            else:
                result["reread_skipped"].append(path)
        done, n = self._small_batch(db, asked, known_paths, {str(d) for d in asked}, result)
        processed += n
        if not done:
            return self._small_end(result, processed, True)

        if self._wait:
            settled, unsettled, stopped = self._settle(rest, previous)
        else:
            settled, unsettled, stopped = self._ready_now(rest, previous)
        result["unsettled"] = sorted([*unsettled, *no_audio_yet])
        result["snapshots"] = {p: previous[p][0] for p in unsettled if p in previous}
        result["snapshots"].update(no_audio_yet)
        result["returning"] = sorted((set(unsettled) & reread) | set(no_audio_yet))
        if stopped:
            return self._small_end(result, processed, True)
        done, n = self._small_batch(db, settled, known_paths,
                                    {str(d) for d in settled} & reread, result)
        processed += n
        if not done:
            return self._small_end(result, processed, True)

        # Flagged only now, after the new folders settled (or the limit passed): flagging
        # a renamed folder's old row first would unload the playing book before the
        # relink could land. A row flagged here can still relink on a later scan. The
        # list is re-checked first, since the wait can be long: a path that exists again
        # isn't gone, a location that went away leaves its books alone, and a row that
        # is already flagged isn't rewritten (it stays a relink candidate regardless).
        relinked_old = {old for _, old, _ in result["relinked"]}
        reachable = {loc for loc in walked if self._still_reachable(db, loc)}
        flagged_now = db.get_missing_book_paths()
        to_flag = sorted(
            p for p in gone - relinked_old - flagged_now
            if not os.path.exists(p) and any(relink.is_under(p, loc) for loc in reachable))
        # A watcher's scan doesn't wait, so by default, while folders are still being
        # copied, it leaves gone rows alone (one may be the old row of a folder being moved
        # across drives) and reports them; the watcher asks again with flag_gone=True at the
        # 30 s mark, which flags whatever is still copying. A flagged book without audio yet
        # (no_audio_yet) holds nothing: its path is known, so it can't be a gone row's move.
        if self._flag_gone is None:
            hold = not self._wait and bool(unsettled)
        else:
            hold = not self._flag_gone
        if hold:
            result["gone_unflagged"] = to_flag
            to_flag = []
        if to_flag:
            db.mark_books_missing(to_flag)
        result["flagged"] = to_flag
        if self._check_all:
            if not self._check_known(db, reachable, result):
                return self._small_end(result, processed, True)
            # A location that dropped out during the scan is reported, not judged.
            result["unreachable"] = [loc for loc in locations if loc not in reachable]
        return self._small_end(result, processed, False)

    def _check_known(self, db, locations, result):
        """A Rescan's change check: every known book under ``locations`` (reachable), not
        read by this scan, against its stored fingerprint (freshness.check_folder, the same
        judgement as the launch pass). Clock-shifted fingerprints and missing shapes are
        stored here; changed books go to result["changed"]. Those touched within
        COPYING_RECENT_S are snapshotted twice, RESCAN_SETTLE_S apart, with one wait for all
        of them: held still with no temporary file, they are changed too (and listed in
        result["recent"], so their re-read isn't settled); still changing, they go to
        result["copying"]. Returns False if the scan was stopped."""
        from .freshness import check_folder, settle_recent
        read = (set(result["inserted"]) | set(result["reread"])
                | {new for _, _, new in result["relinked"]} | set(result["flagged"]))
        rows = [r for r in db.get_fingerprint_rows(locations=sorted(locations))
                if r["path"] not in read]
        stop = lambda: not self._running.is_set()
        writes, recent = [], []
        for r in rows:
            if stop():
                return False
            kind, data = check_folder(r["path"], r["content_sig"], r["content_shape"],
                                      self.AUDIO_EXTS, stop=stop)
            if kind == "unchanged" and data and data != r["content_shape"]:
                writes.append((r["path"], r["content_sig"], data, r["content_sig"]))
            elif kind == "shifted":
                logger.warning(f"[FP-SHIFT] {r['path']!r}: file times moved by whole quarter "
                               f"hours; fingerprint updated, no re-read")
                writes.append((r["path"], data[0], data[1], r["content_sig"]))
            elif kind == "changed":
                (recent if data else result["changed"]).append(r["path"])
        if writes:
            db.set_fingerprints(writes)
        if recent:
            # Touched recently (a tag just edited, or a copy): one short wait for all of them.
            settled = settle_recent(recent, self.AUDIO_EXTS, stop=stop)
            if settled is None:
                return False
            held, moving = settled
            result["changed"].extend(held)
            result["recent"] = held
            result["copying"].extend(moving)
        logger.warning(f"[RESCAN-CHECK] {len(rows)} book(s) checked: "
                       f"{len(result['changed'])} changed, {len(result['copying'])} still "
                       f"being written")
        return True

    def _small_end(self, result, processed, cancelled):
        """Report what the small scan did (result, before finished), then finish."""
        self.result.emit(result)
        self._finish(processed, cancelled)

    def _list_locations(self, db, locations, known_paths, flagged):
        """List each location root; open only unknown folders and flagged books' folders.
        Returns (listed, skipped, new_dirs, reread_dirs, walked); reread_dirs holds every
        flagged book whose folder is listed, with or without audio."""
        listed, skipped = set(), set()
        new_dirs, reread_dirs, walked = [], [], []
        for loc in locations:
            root = Path(loc)
            if not root.exists():
                continue
            try:
                entries = [e for e in root.iterdir()
                           if e.is_dir() and not is_hidden_name(e.name)]
            except OSError:
                continue          # unreachable, not empty (same rule as the full scan)
            found = False
            loc_new, loc_reread = [], []
            for entry in entries:
                path = str(entry)
                try:
                    path.encode('utf-8')
                except UnicodeEncodeError:
                    logger.warning("[SCAN-SKIP] %r: folder name isn't valid UTF-8; skipped", path)
                    skipped.add(path)
                    found = True
                    continue
                listed.add(path)
                if path in known_paths:
                    # A known folder is never opened: assumed still a book. (A known
                    # folder emptied of audio waits for a Rescan; spec section 3 step 1.)
                    found = True
                    if path in flagged:
                        # With or without audio: _run_small_scan re-reads only one that
                        # holds audio, and reports one that may still be arriving.
                        loc_reread.append(entry)
                else:
                    loc_new.append(entry)     # tracked even while empty (spec 4.1)
                    try:
                        found = found or self._has_audio(entry)
                    except OSError:
                        skipped.add(path)
                        found = True
            if self._location_reachable(db, loc, found):
                walked.append(loc)
                new_dirs += loc_new
                reread_dirs += loc_reread
        return listed, skipped, new_dirs, reread_dirs, walked

    def _still_reachable(self, db, loc):
        """Re-check, without recording anything, that a location walked earlier in this
        scan is still reachable: it exists, can be listed, and if it has no folders it is
        the same filesystem as recorded (the empty-location rule)."""
        root = Path(loc)
        try:
            if not root.exists():
                return False
            has_dirs = any(e.is_dir() for e in root.iterdir())
        except OSError:
            return False
        return has_dirs or _same_filesystem(db.get_location_identity(loc), _fs_identity(loc))

    def _small_batch(self, db, dirs, known_paths, reread, result):
        """Extract, hold back, write and record one batch. Returns (done, processed);
        done is False if the scan was stopped, and then nothing of this batch is written
        (the next scan does it)."""
        if not dirs:
            return True, 0
        pending, processed, stopped = self._extract(db, dirs, known_paths, reread)
        if stopped:
            return False, processed
        # Spec 5.3: a new folder whose audio couldn't all be read, or has no length, isn't
        # inserted while it may still be copying; it stays pending (the watcher tries again
        # when it changes). Once it has some readable length and hasn't changed for
        # UNREADABLE_QUIET_S, it goes in as a Rescan would put it (Pryme: a finished book
        # with one bad file must not be dropped). No readable audio at all stays out.
        # Rows already known (re-reads, relinks to a known row) are unaffected.
        import time
        now = time.time()
        unreadable = set()
        for m in pending:
            if m["path"] in known_paths or (is_readable_sig(m.get("content_sig"))
                                            and m.get("duration")):
                continue
            changed = last_change(m["path"])
            if (m.get("duration") and changed is not None
                    and now - changed >= self.UNREADABLE_QUIET_S):
                logger.warning(f"[SMALL-PARTIAL] {m['path']!r}: some audio unreadable, "
                               f"unchanged for {self.UNREADABLE_QUIET_S:.0f}s; inserted")
                continue
            unreadable.add(m["path"])
        if unreadable:
            for p in sorted(unreadable):
                logger.warning(f"[SMALL-PENDING] {p!r}: audio unreadable or without length; "
                               f"not inserted")
            pending = [m for m in pending if m["path"] not in unreadable]
            result["pending"] += sorted(unreadable)
        new = [m for m in pending if m["path"] not in known_paths]
        held = self._held_back(db, new)
        if held:
            pending = [m for m in pending if m["path"] not in held]
        triples = self._write_results(db, pending, known_paths, cancelled=False)
        relinked_new = {new_path for _, _, new_path in triples}
        result["relinked"] += triples
        result["inserted"] += [m["path"] for m in new
                               if m["path"] not in held and m["path"] not in relinked_new]
        result["reread"] += [m["path"] for m in pending if m["path"] in known_paths]
        result["held"] += sorted(held)
        listed = set(result["inserted"]) | set(result["reread"])
        result["read_snapshots"].update({m["path"]: m.get("read_snapshot") for m in pending
                                         if m["path"] in listed})
        return True, processed

    def _held_back(self, db, new):
        """Spec 4.2: hold back a new folder that may be the copy half of a move across
        drives: the same book as a row whose folder still exists **on a different
        filesystem** (st_dev). Such a move copies first and deletes the old folder only at
        the end, and an inserted copy is never matched again, so the history would stay
        split. The next small scan after the old folder goes relinks it; a full Rescan
        inserts it (the full scan holds nothing back).

        Not held: a copy on the same filesystem (a deliberate second copy, Pryme: it must not
        wait for a Rescan; a same-filesystem move is a rename, never a copy), and any folder
        that also matches a GONE row: that match comes first and the matcher decides, as in
        the full scan. (Found 2026-12-22: the same book known in two locations, one renamed;
        the renamed folder was held and its old row flagged missing, where a full scan
        relinks it.)"""
        if not new:
            return set()
        matches_gone = relink.matched_paths(new, self._gone_rows(db))
        candidates = [m for m in new if m["path"] not in matches_gone]
        if not candidates:
            return set()
        new_paths = {m["path"] for m in new}
        present = [r for r in db.get_relink_candidate_rows()
                   if r["path"] not in new_paths and os.path.exists(r["path"])]
        rows_by_id = {r["id"]: r for r in present}
        held = set()
        for path, ids in relink.same_book_hits(candidates, present).items():
            dev = self._st_dev(path)
            if dev is None:
                continue
            if any(self._st_dev(rows_by_id[i]["path"]) not in (None, dev) for i in ids):
                held.add(path)
        for path in sorted(held):
            logger.warning(f"[SMALL-HOLD] {path!r} is the same book as one whose folder still "
                           f"exists on another drive; held back until that folder goes or a "
                           f"Rescan runs")
        return held

    @staticmethod
    def _st_dev(path):
        try:
            return os.stat(path).st_dev
        except OSError:
            return None

    def _has_audio(self, folder):
        return any(is_book_audio(f.name, self.AUDIO_EXTS) for f in folder.iterdir() if f.is_file())

    def _folder_state(self, folder):
        """(has_audio, fingerprint, snapshot, unfinished, shape) of a folder, or None if it
        can't be listed (gone). The fingerprint (content_sig) and shape (content_shape) are
        for matching gone and flagged rows; the snapshot (folder_snapshot) for deciding the
        folder is finished."""
        fp = folder_fingerprint(folder, self.AUDIO_EXTS)
        if fp is None:
            return None
        snap = folder_snapshot(folder, self.AUDIO_EXTS)
        if snap is None:
            return None
        has_audio, snapshot, unfinished = snap
        return has_audio, fp[0], snapshot, unfinished, fp[1]

    def _ready_now(self, folders, previous):
        """The watcher's scan (wait=False): a folder goes in only if the watcher passed it
        as ready and its snapshot, taken again just now, is still the one the watcher saw
        hold still, with audio and no unfinished temporary file. Everything else is
        reported as unsettled, without waiting. Returns (settled, unsettled, stopped)."""
        settled, unsettled = [], []
        for folder in folders:
            path = str(folder)
            snap, unfinished = previous.get(path, (None, True))
            state = self._folder_state(folder)
            has_audio = state is not None and state[0]
            if (has_audio and not unfinished and snap is not None
                    and self._ready.get(path) == snap):
                settled.append(folder)
            elif state is not None and (has_audio or self._recently_changed(folder)):
                unsettled.append(path)    # no audio and not recent: not a book arriving
        return settled, sorted(unsettled), False

    def _recently_changed(self, folder):
        """A folder without audio is waited for only if its own mtime is within
        SETTLE_LIMIT_S: files may still be arriving. An older one is ignored this scan."""
        import time
        try:
            return time.time() - folder.stat().st_mtime < self.SETTLE_LIMIT_S
        except OSError:
            return False

    def _settle(self, folders, previous):
        """Wait until each folder has settled (spec 4.1), up to SETTLE_LIMIT_S.

        ``previous`` holds each folder's (snapshot, unfinished) from the first pass. A folder
        holding audio is settled when its snapshot (every file, any extension: spec 5.3) is
        unchanged between two checks SETTLE_INTERVAL_S apart and it holds no unfinished
        temporary file. A folder without audio is waited for only while it is
        recent (_recently_changed); a folder that disappears is dropped. Returns
        (settled folders, unsettled paths, stopped)."""
        import time
        tracked = {str(d): d for d in folders}
        settled = []
        deadline = time.monotonic() + self.SETTLE_LIMIT_S
        first = True
        while tracked:
            if not self._running.is_set():
                return settled, [], True
            if not first:
                for path, folder in list(tracked.items()):
                    state = self._folder_state(folder)
                    if state is None:
                        del tracked[path]
                        continue
                    has_audio, _sig, snap, unfinished, _shape = state
                    if has_audio and not unfinished and previous.get(path) == (snap, False):
                        settled.append(folder)
                        del tracked[path]
                    else:
                        previous[path] = (snap, unfinished)
            for path, folder in list(tracked.items()):
                state = self._folder_state(folder)
                if state is not None and not state[0] and not self._recently_changed(folder):
                    del tracked[path]      # no audio and not recent: not a book arriving
            first = False
            remaining = deadline - time.monotonic()
            if not tracked or remaining <= 0:
                break
            end = time.monotonic() + min(self.SETTLE_INTERVAL_S, remaining)
            while time.monotonic() < end:
                if not self._running.is_set():
                    return settled, [], True
                time.sleep(min(0.05, max(0.0, end - time.monotonic())))
        unsettled = sorted(tracked)
        for path in unsettled:
            logger.warning(f"[SMALL-SCAN] {path!r} still settling after "
                           f"{self.SETTLE_LIMIT_S:.0f}s; left for the next scan")
        return settled, unsettled, False

    def _discover(self, db, locations):
        """Phase 1: Discovery (Folder = Book). Returns (book_dirs, skipped_dirs,
        walked_locations), or None if the scan was stopped while listing.

        book_dirs: folders holding audio. skipped_dirs: folders that couldn't be read or
        whose name can't be stored — never "gone". walked_locations: locations that exist
        AND are reachable (actually scanned); only their books can be flagged missing."""
        audio_exts = self.AUDIO_EXTS
        book_dirs = []
        # Accumulators for the missing-book detection in _flag_missing. Initialized here,
        # once, and only mutated (never reassigned) inside the loop.
        walked_locations = []
        skipped_dirs = set()

        for loc in locations:
            root = Path(loc)
            if not root.exists(): continue
            found_before = len(book_dirs) + len(skipped_dirs)

            try:
                for entry in root.iterdir():
                    if not self._running.is_set():
                        return None
                    if entry.is_dir() and not is_hidden_name(entry.name):
                        # A path SQLite can't store (not valid UTF-8, e.g. a Latin-1 name)
                        # would fail the whole scan's write. Skip just this folder; as a
                        # skipped dir it never reads as "gone" either. Accepted: TODO_ARCHIVE.md.
                        try:
                            str(entry).encode('utf-8')
                        except UnicodeEncodeError:
                            logger.warning("[SCAN-SKIP] %r: folder name isn't valid UTF-8; "
                                           "skipped", str(entry))
                            skipped_dirs.add(str(entry))
                            continue
                        # Check for audio files inside. A per-folder I/O error
                        # (PermissionError / flaky mount) must NOT crash the whole
                        # scan, nor be mistaken for "folder gone" by the missing
                        # detection — record it in skipped_dirs and move on.
                        try:
                            if any(is_book_audio(f.name, audio_exts) for f in entry.iterdir() if f.is_file()):
                                book_dirs.append(entry)
                        except (PermissionError, OSError):
                            skipped_dirs.add(str(entry))
                            continue
            except OSError:
                # The location itself can't be listed (PermissionError, or any OSError from
                # a failing drive): unreachable, not empty. (It used to be counted as walked,
                # so a force rescan flagged all its books missing; and a non-permission
                # OSError failed the whole scan.)
                continue

            if self._location_reachable(db, loc, len(book_dirs) + len(skipped_dirs) > found_before):
                walked_locations.append(loc)

        return book_dirs, skipped_dirs, walked_locations

    def _location_reachable(self, db, loc, found_folders):
        """Empty-location guard (2026-11-18, review/Spec_261118_book_identity.md 3.1/6).
        A location that yields no book folders is either emptied on purpose or an
        unplugged fixed mount point showing the empty directory underneath. Tell them
        apart by the filesystem recorded at its last walk that found folders."""
        current = _fs_identity(loc)
        recorded = db.get_location_identity(loc)
        if found_folders:
            # Written only when it changed: a scan that changes nothing must write nothing
            # (the launch small scan, folder-watch spec 5.2, runs on every launch).
            if tuple(recorded) != tuple(current):
                db.set_location_identity(loc, *current)
            return True
        if not _same_filesystem(recorded, current):
            if db.get_non_deleted_book_paths_under(loc):
                logger.warning(f"[LOCATION-UNREACHABLE] {loc} recorded={recorded} "
                               f"current={current}: empty, treated as unplugged; "
                               f"its books are left alone")
            return False
        return True

    def _flag_missing(self, db, book_dirs, skipped_dirs, walked_locations):
        """Missing-book detection; returns the flagged books found again (to re-read).

        Every scan since 2026-11-18 — it was force-rescan only, which left a moved book
        listed twice until a Rescan; the commit that made it force-only, 98def39, gave no
        reason, and the reasons it did record belong to the two guards below, which stay —
        see review/Spec_261118_book_identity.md section 6. A book whose folder was
        deleted from disk is never visited by Phase 1/2, so its row would sit
        untouched and stay visible forever. Flag any
        is_deleted=0 book under a SCANNED-and-REACHABLE location that wasn't
        rediscovered, setting is_missing=1 — same semantics as app.py's
        _mark_book_missing. Deliberately uses get_non_deleted_book_paths_under
        (is_deleted=0 only), NOT get_visible_book_paths_under (which also
        fences is_excluded=0/is_missing=0) — an EXCLUDED book's folder can
        still vanish, and if this check skipped excluded books, that case
        never got re-flagged is_missing at all (found 2026-06-28: this was a
        second path into the same ping-pong is_missing was added to kill —
        see CLAUDE.md). Scoped to walked_locations only: an offline/unmounted
        location (root doesn't exist, or empty on a different filesystem than
        recorded) is never in that list, so its books are never falsely flagged.
        skipped_dirs is folded into the discovered set so a transient per-folder
        error never reads as "gone"."""
        discovered = {str(d) for d in book_dirs} | skipped_dirs
        missing = set()
        for loc in walked_locations:
            missing |= (db.get_non_deleted_book_paths_under(loc) - discovered)
        if missing:
            db.mark_books_missing(sorted(missing))
        # ...and the reverse: a book flagged missing whose folder is found again is
        # re-read on any scan, not skipped as known. Its upsert clears the flag and
        # the extraction rebuilds book_files. Only clearing the flag (the first
        # version, 2026-12-22) brought back a multi-file book that had lost one file
        # with the lost file still in book_files, so it failed at the same boundary
        # again. Folders with audio only; skipped_dirs couldn't be read.
        return {str(d) for d in book_dirs} & db.get_missing_book_paths()

    def _extract(self, db, book_dirs, known_paths, reread):
        """Phase 2: Metadata Extraction. Returns (pending, processed, stopped).

        A known book is skipped unless this is a force scan or it's in ``reread``.
        ``stopped``: the scan was stopped, at the top of an iteration or inside the last
        book; the caller writes what was extracted as a cancelled scan."""
        total = len(book_dirs)
        processed = 0
        pending = []

        for book_dir in book_dirs:
            if not self._running.is_set():
                return pending, processed, True

            book_path = str(book_dir)
            if not self.force_refresh and book_path in known_paths and book_path not in reread:
                processed += 1
                self._processed = processed
                self.progress.emit(processed, total)
                continue

            try:
                # A new folder's (or a requested re-read's) snapshot, taken BEFORE its files
                # are read: the watcher's re-check compares against it, so a folder read
                # half-copied and finished before the scan reports it is still re-read
                # (Pryme, 2026-12-23). Known books in a forced Rescan aren't snapshotted.
                read_snapshot = None
                if book_path not in known_paths or book_path in reread:
                    snap = folder_snapshot(book_dir, self.AUDIO_EXTS)
                    read_snapshot = snap[1] if snap is not None else None
                metadata = self._extract_metadata(book_dir, self.AUDIO_EXTS, db)
                if metadata is not None and book_path in known_paths:
                    self._keep_stored(db, metadata)
                if metadata is not None:
                    metadata["read_snapshot"] = read_snapshot
                if metadata is None:
                    processed += 1
                    self._processed = processed
                    self.progress.emit(processed, total)
                    continue
                pending.append(metadata)
            except Exception:
                logger.exception("Error scanning %r; this book is skipped", str(book_dir))

            processed += 1
            self._processed = processed
            self.progress.emit(processed, total)

        return pending, processed, not self._running.is_set()

    def _keep_stored(self, db, meta):
        """A known book's file that couldn't be read says nothing about the book, so what was
        stored of it stays (2026-12-30: a file unreadable for a moment cost the position,
        length, title, author and cover, and dropped it from a multi-file book).

        - An unreadable file keeps its stored length and its place in the file list, so the
          layout doesn't change and no position is converted. One never read before is left
          out, as for a new book.
        - A file that got shorter while the folder changed within UNREADABLE_QUIET_S may be
          half copied (a plain MP3 reads as a valid shorter file): its stored length is kept,
          the fingerprint gets SHORTENED_MARK, and the book is read again after that time.
        - The title, author and cover stay if the file they come from couldn't be read
          (narrator and year already do, in the upsert)."""
        files = meta["audio_read"]
        stored = db.get_layout_sources([meta["path"]]).get(meta["path"])
        if stored is None:
            return
        stored_duration, rows = stored
        known = {os.path.basename(r["file_path"]): (r["duration_ms"] or 0) / 1000.0 for r in rows}
        if not rows and stored_duration:
            # A single-file book's row doesn't name its file: the only one there is now, or,
            # with others added, the only unreadable one if none of the rest is that long.
            unread = [af for af, length in files if length is None]
            if len(files) == 1:
                known[files[0][0].name] = float(stored_duration)
            elif len(unread) == 1 and not any(
                    length is not None and relink.durations_match(length, stored_duration)
                    for _, length in files):
                known[unread[0].name] = float(stored_duration)

        wait = None
        lengths = []
        for af, length in files:
            old = known.get(af.name) or None
            if length is None:
                length = old
            elif old is not None and old - length > SHORTER_BY_S:
                if wait is None:
                    wait = quiet_in(meta["path"], self.UNREADABLE_QUIET_S)
                if wait > 0:
                    logger.warning(f"[SCAN-SHORTER] {str(af)!r}: {old:.1f} -> {length:.1f}s, "
                                   f"changed just now; old length kept, read again in "
                                   f"{wait:.0f}s")
                    length = old
            lengths.append((af, length))

        if [length for _, length in lengths] != [length for _, length in files]:
            meta["duration"] = sum(length for _, length in lengths if length is not None)
            if len(files) > 1:
                meta["book_files"] = _file_rows(lengths) or None
        if wait:
            meta["recheck_in"] = wait
            sig = meta["content_sig"]
            meta["content_sig"] = SHORTENED_MARK + bare_sig(sig) if sig else sig

        if any(length is None for _, length in files):
            logger.warning(f"[SCAN-UNREAD] {meta['path']!r}: "
                           f"{sum(length is None for _, length in files)} of {len(files)} "
                           f"audio file(s) couldn't be read; what was stored of them is kept")
        book = db.get_book(meta["path"])
        if meta["title_unread"]:
            meta["title"] = book.title
        if meta["first_unread"]:
            meta["author"] = book.author
            # No tags were read, so the stored file_* values keep their own rules version.
            meta["file_rules"] = db.get_file_rules(meta["path"])
        if meta["cover_unread"] and book.cover_path:
            meta["cover_path"] = book.cover_path

    def _emit_rechecks(self, metas):
        later = {m["path"]: m["recheck_in"] for m in metas if m.get("recheck_in")}
        if later:
            self.recheck_later.emit(later)

    def _gone_rows(self, db):
        """books rows (any flags) whose folder is gone and whose parent is reachable
        (spec 3.1): the parent exists and is non-empty, or is empty but the same
        filesystem as recorded for it. A missing parent (an unmounted drive's location)
        never qualifies, so a copy elsewhere can't take over that book's history."""
        reachable = {}

        def parent_reachable(parent):
            if parent not in reachable:
                ok = False
                try:
                    if os.path.isdir(parent):
                        with os.scandir(parent) as it:
                            ok = next(it, None) is not None
                        if not ok:
                            ok = _same_filesystem(db.get_location_identity(parent),
                                                  _fs_identity(parent))
                except OSError:
                    ok = False
                reachable[parent] = ok
            return reachable[parent]

        gone = []
        for row in db.get_relink_candidate_rows():
            path = row["path"]
            if not path or os.path.exists(path):
                continue
            if parent_reachable(os.path.dirname(path.rstrip(os.sep))):
                gone.append(row)
        return gone

    def _write_results(self, db, pending, known_paths, cancelled):
        """Match new folders to gone rows, then write everything in one transaction.

        A new folder is one with no books row. Only those can be relinks; a known path is
        never re-matched. A cancelled scan holds back every new folder that matches any gone
        row (uniqueness can't be judged on a partial set) and records no candidates.
        Returns the relinks it made as (book_id, old_path, new_path)."""
        self._inserted = {}
        if not pending:
            return []
        new_folders = [m for m in pending if m["path"] not in known_paths]
        gone = self._gone_rows(db) if new_folders else []
        if cancelled:
            held = relink.matched_paths(new_folders, gone)
            for path in sorted(held):
                logger.warning(f"[RELINK-HELD] {path} matches a gone book; scan cancelled, "
                               f"held back until the next scan completes")
            writes = [m for m in pending if m["path"] not in held]
            self._inserted = {m["path"]: m.get("read_snapshot") for m in writes
                              if m["path"] not in known_paths}
            changes = self._layout_changes(db, [(m, m["path"]) for m in writes
                                                if m["path"] in known_paths])
            db.apply_scan_writes(writes, [], [], convert=self._converters(db, changes))
            self._emit_reread_covers(db, writes, known_paths)
            self._after_layout_changes(db, changes)
            self._emit_rechecks(writes)
            return []

        pairs, candidates = relink.match(new_folders, gone)
        relinked = {meta["path"] for meta, _ in pairs}
        writes = [m for m in pending if m["path"] not in relinked]
        self._inserted = {m["path"]: m.get("read_snapshot") for m in writes
                          if m["path"] not in known_paths}
        changes = self._layout_changes(
            db, [(m, m["path"]) for m in writes if m["path"] in known_paths]
            + [(meta, row["path"]) for meta, row in pairs])
        orphaned, cover_changes = db.apply_scan_writes(
            writes,
            pairs,
            [(meta["path"], row["id"], reason) for meta, row, reason in candidates],
            convert=self._converters(db, changes),
        )
        for path in orphaned:
            try:
                os.remove(path)
            except OSError:
                pass
        if pairs:
            for meta, row in pairs:
                logger.warning(f"[RELINK] book_id={row['id']} {row['path']!r} -> {meta['path']!r}")
            self.books_relinked.emit([(row["id"], row["path"], meta["path"]) for meta, row in pairs])
        if cover_changes:
            self.covers_changed.emit(cover_changes)
        self._emit_reread_covers(db, writes, known_paths)
        self._after_layout_changes(db, changes)
        self._emit_rechecks(writes)
        return [(row["id"], row["path"], meta["path"]) for meta, row in pairs]

    @staticmethod
    def _new_layout(meta):
        files = meta.get("book_files")
        if files:
            return relink.layout_from_rows(files, meta.get("duration"))
        return [(meta.get("single_file"), float(meta.get("duration") or 0.0))]

    def _layout_changes(self, db, items):
        """Books whose files change with this write (folder-watch spec 5.3, correction 1):
        [(path, old_layout, new_layout)] for each (meta, old_path) — a re-read (old_path is
        its own path) or a relink (the gone row's path). Read before the write: the old
        book_files rows are still in the DB. A meta that keeps its rows (book_files None)
        changes nothing."""
        items = [(meta, old_path) for meta, old_path in items
                 if meta.get("book_files") is not None]
        sources = db.get_layout_sources([old_path for _, old_path in items]) if items else {}
        changes = []
        for meta, old_path in items:
            if old_path not in sources:
                continue
            duration, rows = sources[old_path]
            old = relink.layout_from_rows(rows, duration)
            new = self._new_layout(meta)
            if relink.layout_changed(old, new):
                changes.append((meta["path"], old, new))
        return changes

    @staticmethod
    def _converters(db, changes):
        """``changes`` paths are the new ones; a relinked book's row still has its old path
        here, so it has no kept position to go back to (its files were just read whole)."""
        if not changes:
            return {}
        from ..config import Config
        config = Config()

        def make(path, old, new):
            def log(msg):
                logger.warning(f"[FILES-CHANGED] {path!r}: {msg}")
            book_id = db.get_book_id(path)
            kept = config.get_kept_position(book_id) if book_id is not None else None
            return lambda pos: relink.convert_kept(old, new, pos, kept, log)[0]
        return {path: make(path, old, new) for path, old, new in changes}

    def _after_layout_changes(self, db, changes):
        """After the commit: convert each changed book's position in config too, from config's
        own value (it can differ from the DB's: the player writes config every 0.1%), then
        tell the main thread (files_changed), which handles the loaded book."""
        if not changes:
            return
        from ..config import Config
        config = Config()
        report = []
        for path, old, new in changes:
            book_id = db.get_book_id(path)
            if book_id is None:
                continue
            pos = config.get_last_position(book_id)
            kept = config.get_kept_position(book_id)
            if pos and pos > 0:
                converted, now_kept = relink.convert_kept(
                    old, new, pos, kept,
                    lambda m: logger.warning(f"[FILES-CHANGED] {path!r}: {m}"))
                config.set_last_position(book_id, converted)
            else:
                converted, now_kept = pos, None
            # A place the position is at again stays until the next change: if the book is
            # loaded, its live position may still be at the cut file's end, and goes back
            # too (MainWindow._adopt_new_files).
            place = relink.kept_place(new, kept) if kept is not None else None
            back = (now_kept is None and place is not None
                    and abs(converted - place) < 0.5)
            config.set_kept_position(book_id, kept if back else now_kept)
            config.settings.sync()
            logger.warning(f"[FILES-CHANGED] book_id={book_id} {path!r}: {len(old)} -> "
                           f"{len(new)} files; saved position {pos:.1f} -> {converted:.1f}")
            report.append((book_id, old, new))
        if report:
            self.files_changed.emit(report)

    @staticmethod
    def _parse_year(val):
        if val is None:
            return None
        if isinstance(val, (list, tuple)):
            val = val[0] if val else None
        if val is None:
            return None
        if isinstance(val, (bytes, bytearray)):
            raw = val.decode('utf-8', errors='ignore')
        elif hasattr(val, 'text') and val.text:
            raw = str(val.text[0])
        else:
            raw = str(val)
        # Any four-digit year from 1000 to 2100 (round G: Book Detail accepts any year, and
        # a tag may give a first publication such as 1726). No four digits: no year.
        m = re.search(r'\d{4}', raw)
        if m:
            y = int(m.group())
            if TAG_YEAR_MIN <= y <= TAG_YEAR_MAX:
                return y
        return None

    def _emit_reread_covers(self, db, writes, known_paths):
        """Known books re-read with a new thumbnail (its bytes changed): covers_changed, so
        the app reloads their cached pictures in place, Library closed or open, after a
        small scan or a Full scan (Pryme, 2026-12-24)."""
        changed = [(m["path"], db.get_active_cover_path(m["path"])) for m in writes
                   if m.get("cover_changed") and m["path"] in known_paths]
        if changed:
            logger.warning(f"[SCAN-COVER] {len(changed)} re-read book(s) with a new cover")
            self.covers_changed.emit(changed)

    def _extract_metadata(self, book_dir, extensions, db):
        try:
            all_files = [f for f in book_dir.iterdir() if f.is_file()]
        except PermissionError:
            return None

        # The fingerprint is taken from file stats BEFORE the tags are read, so a file that
        # changes during the read differs from the stored value next time (it is re-read).
        sig, shape = content_fingerprint(all_files, extensions)
        all_read = True

        duration = 0.0
        narrator = ""
        tag_title = None
        tag_author = None
        tag_year = None
        cover_path = ""

        # Cover art comes from visible files only (a hidden "._cover.jpg" is a macOS
        # resource fork, not an image). content_sig above filters for itself.
        visible = [f for f in all_files if not is_hidden_name(f.name)]
        cover_names = {'cover', 'folder', 'front', 'art'}
        for f in visible:
            if f.suffix.lower() in {'.jpg', '.jpeg', '.png'}:
                if f.stem.lower() in cover_names:
                    cover_path = str(f)
                    break

        # No conventionally-named cover found. If the folder has exactly one
        # image file, it's almost certainly the cover (just not named per the
        # convention above) — use it. With multiple unmatched images (e.g. a
        # folder mixing numbered interior scans with one real cover), picking
        # one is a guess; leave cover_path unset and let the embedded-tag
        # fallback below handle it instead.
        if not cover_path:
            image_files = [f for f in visible if f.suffix.lower() in {'.jpg', '.jpeg', '.png'}]
            if len(image_files) == 1:
                cover_path = str(image_files[0])

        audio_files = sorted([f for f in all_files if is_book_audio(f.name, extensions)],
                             key=relink.file_order_key)
        if len(audio_files) > 1:
            # A multi-file book stores each file's path in book_files; a name that isn't
            # valid UTF-8 can't be stored. Skip only this book (accepted: TODO_ARCHIVE.md).
            try:
                for af in audio_files:
                    str(af).encode('utf-8')
            except UnicodeEncodeError:
                logger.warning("[SCAN-SKIP] %r: an audio file name isn't valid UTF-8; "
                               "book skipped", str(book_dir))
                return None
        lengths = [None] * len(audio_files)     # seconds; None: the file couldn't be read
        stopped = False
        # Every file's title and album tags, for a multi-file book's title (None: no tag),
        # and whether the file could be read at all: one that couldn't has no say (round H).
        file_titles = [None] * len(audio_files)
        file_albums = [None] * len(audio_files)
        file_read = [False] * len(audio_files)
        for idx, af in enumerate(audio_files):
            if not self._running.is_set():
                stopped = True
                break
            try:
                m = mutagen.File(af)
                # `m is not None`, NOT `if m` — mutagen.FileType subclasses dict (it IS the
                # file's tag mapping), so a real, fully-parsed, valid file with ZERO tags is a
                # perfectly normal case and evaluates as an EMPTY dict, i.e. bool(m) is False.
                # `if m and m.info:` treated that as "mutagen failed," silently discarding the
                # file's real .info (a genuine, non-null MPEGInfo/duration) whenever the file
                # simply had no ID3/tag data — root-caused live 2026-09-26 (Pryme) on a real,
                # playable, untagged MP3 (confirmed directly: mutagen.File(path) returned an
                # MP3 object with tags=None, repr '{}', bool() False, and a perfectly real
                # m.info.length of ~14030s) — and the SAME failure hit multiple files in one
                # other real book (Shadow Country's 4 MP3 parts) the very first time this
                # branch's own new logging ran, meaning this was silently losing duration data
                # for more than the one book that originally surfaced it. `m is None` is
                # mutagen's actual "could not identify/open this file" signal; `m.info` being
                # falsy after that is still checked for correctness (a real file whose format
                # mutagen recognizes but truly has no parseable stream info).
                if m is not None and m.info:
                    duration += m.info.length
                    lengths[idx] = m.info.length
                else:
                    all_read = False
                    # Genuinely rare now that the `if m` truthiness bug above is fixed (see that
                    # branch's own comment) — this fires only for mutagen's actual failure case,
                    # `m is None` (file genuinely unopenable/unidentifiable), or the rarer case of
                    # a recognized format with truly no parseable stream info. Before the fix
                    # above, THIS branch is what silently ate a real, playable, untagged MP3's
                    # duration (confirmed live 2026-09-26, Pryme — see NOTES.md "Book Detail
                    # duration bleed / tab-row height" investigation): `duration` stayed 0.0 for
                    # the whole book, no exception raised, and nothing else ever re-derived it —
                    # the book still got created via the folder-name fallback below, just
                    # permanently missing a duration with no trail explaining why. This logging
                    # is what caught it: re-scanning the restored file surfaced this exact log
                    # line for it and, in the same run, for four more files in a SEPARATE,
                    # unrelated book (Shadow Country) that had never been reported as having any
                    # problem — meaning the `if m` bug was silently losing duration data more
                    # broadly than the one book that happened to surface it. Kept here
                    # (now genuinely rare rather than the common case) so any FUTURE real mutagen
                    # failure still leaves a trail instead of reverting to silence.
                    logger.warning(
                        "[SCAN-DURATION] mutagen could not extract usable info for %s "
                        "(m=%r, m_is_none=%s) — this file will not contribute to the book's "
                        "duration or be added to book_files",
                        af, m, m is None)

                if m is not None:
                    file_read[idx] = True
                if m is not None and getattr(m, 'tags', None):
                    file_titles[idx] = _tag_text(m.tags, ('\xa9nam', 'TIT2'))
                    file_albums[idx] = _tag_text(m.tags, ('\xa9alb', 'TALB'))

                # Eagerly grab narrator from tags of the first track
                if idx == 0 and hasattr(m, 'tags') and m.tags:
                    # Check common narrator tags (m4b/mp3)
                    # Support ID3 (TCOM, TEXT) and MP4 (\xa9nrt, \xa9wrt)
                    for tag in ['TXXX:narrator', 'TCOM', 'TEXT', 'composer', 'writer', '\xa9nrt', '\xa9wrt']:
                        if tag in m.tags:
                            val = m.tags[tag]
                            if isinstance(val, (list, tuple)) and len(val) > 0:
                                narrator = str(val[0])
                            elif hasattr(val, 'text') and val.text: # ID3 frames
                                narrator = str(val.text[0])
                            else:
                                narrator = str(val)
                            break

                    # If no external cover found, check for embedded tags to use as hint
                    if not cover_path:
                        if hasattr(m, 'tags') and m.tags and ('covr' in m.tags or any(k.startswith('APIC') for k in m.tags.keys())):
                            cover_path = str(af)

                    # Attempt to extract title and author from tags
                    # M4B/MP4 keys: \xa9nam (title), \xa9ART (author)
                    # MP3/ID3 keys: TIT2 (title), TPE1 (author)
                    if '\xa9nam' in m.tags: tag_title = str(m.tags['\xa9nam'][0])
                    elif 'TIT2' in m.tags: tag_title = str(m.tags['TIT2'])

                    if '\xa9ART' in m.tags: tag_author = str(m.tags['\xa9ART'][0])
                    elif 'TPE1' in m.tags: tag_author = str(m.tags['TPE1'])

                    if tag_year is None:
                        for ytag in ['TDOR', '----:com.apple.iTunes:originaldate',
                                     '----:com.apple.iTunes:ORIGINALDATE',
                                     '\xa9day', 'originaldate', 'original_release_date',
                                     'TDRC', 'TYER', 'date']:
                            if ytag in m.tags:
                                tag_year = self._parse_year(m.tags[ytag])
                                if tag_year:
                                    break
            except Exception:
                # Same silent-loss shape as the else-branch above, just for a genuine exception
                # (mutagen raising outright) rather than a falsy-but-non-raising result — this
                # file also drops out of `duration`/`book_files` with, previously, no trail at
                # all. logger.exception (not .warning) so the traceback is captured too, since an
                # unexpected exception here is more likely to point at a real, fixable parsing
                # bug than the else-branch's "just an unparseable file" case.
                logger.exception(
                    "[SCAN-DURATION] exception extracting metadata from %s — this file will "
                    "not contribute to the book's duration or be added to book_files", af)
                all_read = False
                continue

        if len(audio_files) > 1:
            read = [i for i, ok in enumerate(file_read) if ok]
            tag_title = multi_file_title([file_titles[i] for i in read],
                                         [file_albums[i] for i in read])

        if stopped:
            # The scan was stopped before every file was read. Write nothing for this book,
            # not even book_files, the thumbnail or the cover row: a partial read would
            # leave a known book with a short duration and a cut file list, and insert a
            # renamed one as a new book that is then never relinked.
            return None

        # book_files go to the DB in the scan's transaction (apply_scan_writes), not here:
        # a re-read's saved position is converted from the old rows to the new ones in that
        # same transaction (folder-watch spec 5.3, correction 1), and a scan stopped before
        # writing leaves the old rows with the old position. A book down to one file loses
        # its rows ([]), else the player kept playing the old list. None: leave the rows
        # (several audio files, none readable).
        audio_read = list(zip(audio_files, lengths))
        if len(audio_files) > 1:
            files_for_db = _file_rows(audio_read) or None
        else:
            files_for_db = []

        # Thumbnail Caching
        cover_changed = cover_made = False
        if cover_path:
            try:
                cache_dir = Path(platformdirs.user_cache_dir("fabulor", "fabulor")) / "thumbnails_v2"
                cache_dir.mkdir(parents=True, exist_ok=True)

                # Unique identifier based on path hash for the cache filename
                book_id_hash = hashlib.md5(str(book_dir).encode()).hexdigest()
                thumb_path = cache_dir / f"{book_id_hash}.jpg"

                img = QImage()
                if os.path.splitext(cover_path)[1].lower() in {'.jpg', '.jpeg', '.png'}:
                    # Read the bytes in Python: QImage.load() can't open a name that isn't
                    # valid UTF-8 (a Latin-1 name), and the fallback below would then try
                    # to store that name, which SQLite can't hold.
                    with open(cover_path, 'rb') as fh:
                        img.loadFromData(fh.read())
                else:
                    m_cover = mutagen.File(cover_path)
                    if m_cover and m_cover.tags:
                        data = None
                        if 'covr' in m_cover.tags: data = m_cover.tags['covr'][0]
                        else:
                            for key in m_cover.tags.keys():
                                if key.startswith('APIC'):
                                    data = m_cover.tags[key].data
                                    break
                        if data: img.loadFromData(data)

                if not img.isNull():
                    # Format_RGBA8888 is mandatory before constBits(): it is the only
                    # QImage format guaranteed to be tightly packed (bytesPerLine ==
                    # width*4) with no row padding, which Image.frombuffer requires.
                    # Do not skip this conversion or reorder it after constBits() —
                    # either produces silently corrupted (sheared/garbled) thumbnails.
                    qimg = img.convertToFormat(QImage.Format.Format_RGBA8888)
                    pil_img = Image.frombuffer(
                        "RGBA", (qimg.width(), qimg.height()),
                        bytes(qimg.constBits()), "raw", "RGBA", 0, 1,
                    )
                    # LANCZOS over BOX: better edge/text preservation at this ~1.5-2.5x
                    # downscale ratio. thumbnail() is in-place and aspect-preserving.
                    pil_img.thumbnail((320, 480), Image.Resampling.LANCZOS)
                    pil_img = pil_img.convert("RGB")
                    # Written only when its bytes differ: a re-read of an unchanged cover
                    # (every book on a Full scan) leaves the file alone, and a changed one
                    # is reported so the app reloads its cached pictures (cover_changed).
                    import io
                    buf = io.BytesIO()
                    pil_img.save(buf, "JPEG", quality=88, optimize=True)
                    data = buf.getvalue()
                    try:
                        with open(thumb_path, "rb") as fh:
                            same = fh.read() == data
                    except OSError:
                        same = False
                    if not same:
                        with open(thumb_path, "wb") as fh:
                            fh.write(data)
                        cover_changed = True
                    cover_path = str(thumb_path)
                    cover_made = True
            except Exception:
                pass

        # Fallback Logic: If tags are missing, parse the main folder name
        if tag_title and tag_author:
            title, author = tag_title, tag_author
        else:
            name = book_dir.name
            folder_author, folder_title = "Unknown Author", name
            if " - " in name:
                parts = name.split(" - ", 1)
                folder_author, folder_title = parts[0], parts[1]
            
            title = tag_title or folder_title
            author = tag_author or folder_author

        # A cover whose thumbnail failed keeps its own path. If that name isn't valid UTF-8,
        # SQLite can't store it and the whole book would fail to index: go without a cover.
        if cover_path:
            try:
                cover_path.encode('utf-8')
            except UnicodeEncodeError:
                logger.warning("[SCAN-COVER] cover %r has a non-UTF-8 name and no thumbnail; "
                               "indexed without a cover", cover_path)
                cover_path = ""

        # Upsert into book_covers as locked slot 0 if not already present
        if cover_path:
            book_dir_str = str(book_dir)
            existing = db.get_covers_for_book(book_dir_str)
            locked_exists = any(c['is_locked'] for c in existing)
            if not locked_exists:
                db.upsert_cover(
                    book_path=book_dir_str,
                    file_path=cover_path,
                    is_locked=True,
                    is_active=True,
                    fit_mode='fit',
                    sort_order=0
                )

        return {
            "path": str(book_dir),
            "folder_name_raw": book_dir.name,
            "title": title, "author": author,
            "narrator": narrator, "duration": duration, "cover_path": cover_path,
            "year": tag_year,
            # What the tags said, for the file-details notice (Plan_261224 section 5): the
            # tags alone, never the folder-name fallback above.
            "file_title": tag_title, "file_author": tag_author,
            "file_narrator": narrator or None, "file_year": tag_year,
            "file_rules": FILE_RULES,
            # Marked when a file couldn't be read (stored_sig): the book doesn't look
            # readable, yet isn't re-read at every check while its files stay the same.
            # "" (not None) if there is no fingerprint, so the stored value is cleared.
            "content_sig": stored_sig(sig, all_read),
            "content_shape": shape if sig else None,
            "book_files": files_for_db,
            # The one audio file's name (single-file books): its layout for a position
            # conversion (relink.convert_position).
            "single_file": audio_files[0].name if len(audio_files) == 1 else None,
            # The thumbnail's bytes changed (or it is new): cached pictures must be reloaded.
            "cover_changed": cover_changed,
            # For _keep_stored: each audio file with its length (None: unreadable), and
            # which details came from a file that couldn't be read.
            "audio_read": audio_read,
            "first_unread": bool(file_read) and not file_read[0],
            "title_unread": bool(file_read) and not (
                file_read[0] if len(file_read) == 1 else any(file_read)),
            "cover_unread": not cover_made and (
                bool(cover_path) or (bool(file_read) and not file_read[0])),
        }

SHORTER_BY_S = 0.5    # a file this much shorter than stored got shorter (relink.layout_changed)


def _file_rows(lengths):
    """book_files rows for [(Path, seconds or None)] in play order; None is left out."""
    rows, start_ms = [], 0
    for idx, (af, length) in enumerate(lengths):
        if length is None:
            continue
        ms = int(round(length * 1000, 3))
        rows.append({'file_path': str(af), 'sort_order': idx, 'duration_ms': ms,
                     'cumulative_start_ms': start_ms, 'title': af.stem})
        start_ms += ms
    return rows


TAG_YEAR_MIN, TAG_YEAR_MAX = 1000, 2100      # a year read from a tag (_parse_year)


def _tag_text(tags, keys):
    """The first of ``keys`` present in ``tags`` as text (MP4 lists, ID3 frames), stripped;
    None if absent or empty."""
    for key in keys:
        if key in tags:
            val = tags[key]
            if isinstance(val, (list, tuple)):
                val = val[0] if val else None
            text = str(val).strip() if val is not None else ""
            return text or None
    return None


def multi_file_title(titles, albums):
    """A multi-file book's title tag (Pryme, round G, 2026-12-24): the title every file
    has, if they all have the same one; else the album tag, if every file that has one
    agrees; else None (the folder name is used). A single-file book doesn't come here. Only
    the files that could be read are passed (round H): a damaged file is not "no tag"."""
    if titles and all(titles) and len(set(titles)) == 1:
        return titles[0]
    if not any(titles):
        return None                        # no title tag at all: "otherwise", the folder
    named = {a for a in albums if a}
    if len(named) == 1:
        return named.pop()
    return None


class LibraryScanner(QObject):
    """Runs one scan at a time on a worker thread: the full scan (start) or the small scan
    (start_small). Small scans report through their own signals, so the controller's
    full-scan banner and refresh never see them.

    Overlap (folder-watch spec section 3): a small scan requested while any scan runs
    happens afterwards, and several requests become one. A full scan requested during a
    small scan is queued, and the small scan is stopped so it starts promptly (the small
    scan's settle wait ends; what it had not written yet, the full scan does). A full scan
    requested during a full scan is dropped, as before."""
    progress = Signal(int, int)
    finished = Signal(int, bool)  # total_processed, cancelled
    books_relinked = Signal(list)  # relayed from ScannerWorker; arrives before finished
    covers_changed = Signal(list)  # relayed from ScannerWorker; after books_relinked
    files_changed = Signal(list)   # relayed from ScannerWorker; after covers_changed
    recheck_later = Signal(dict)   # relayed from ScannerWorker (full and small scans)
    inserted_books = Signal(dict)  # relayed from ScannerWorker (full scans); before finished
    failed = Signal(str)           # relayed from ScannerWorker; arrives before finished
    small_scan_result = Signal(dict)         # arrives before small_scan_finished
    small_scan_failed = Signal(str)          # arrives before small_scan_finished
    small_scan_finished = Signal(int, bool)
    # Emitted when a small scan actually starts, so a caller that asked for one can tell its
    # own scan from an older one that was already running (OpenRetry).
    small_scan_started = Signal()

    def __init__(self, db_path):
        super().__init__()
        self.db_path = db_path
        self._worker_thread = None
        self.worker = None
        self._mode = None             # "full" / "small" for the scan that is running
        self._queued_full = None      # (force_refresh, locations) waiting to start
        self._queued_small = None     # merged small-scan request (merge_small_requests)
        self.running_request = None   # the running small scan's request (None: full or idle)
        # True from _launch until _start_queued has handled that scan's thread. The thread
        # can end before its finished signal reaches the main thread; a start in that gap
        # used to replace _worker_thread, and _start_queued then waited, on the main thread,
        # for the NEW thread, whose quit needs the main thread: a deadlock (found
        # 2026-12-22, stack dump at wait()). Requests in the gap are queued instead.
        self._busy = False
        # True from a full scan's launch until just before its finished is relayed (on the
        # main thread). The library's "scanning" state reads this, not _busy: a finished
        # handler that queues apply_current_state with singleShot(0) runs before
        # _start_queued clears _busy, so with _busy the empty library kept showing
        # "Scanning for audiobooks…" (found 2026-12-22, 20 of 20 runs).
        self._full_active = False

    def stop(self):
        """Signals the worker to stop and prevents new starts."""
        self._queued_full = None
        self._queued_small = None
        if self.worker:
            self.worker.stop()

    def is_running(self):
        """True while any scan (full or small) is running, until its end is handled."""
        return self._busy

    def has_pending_work(self):
        """True while a scan runs or one is queued. A watcher's request made while this is
        False and never answered was lost (stop() clears the queue)."""
        return self._busy or self._queued_small is not None or self._queued_full is not None

    def is_full_scan_running(self):
        """True while a full scan runs, or one is queued behind a small scan. This, not
        is_running, is the library's "scanning" state and what disables the scan
        buttons, so a small scan never blocks a Rescan or shows "Scanning…"."""
        return self._full_active or self._queued_full is not None

    def start(self, force_refresh=False, locations=None):
        if self._busy:
            if self._mode == "small":
                self._queued_full = (force_refresh, locations)
                self.worker.stop()
            elif not self._full_active:
                # The full scan has relayed finished but its thread isn't handled yet (a
                # start from a finished handler lands here): a new request, so it runs
                # next. Such a start used to be dropped, before the queue existed too.
                self._queued_full = (force_refresh, locations)
            # A full scan requested while a full scan is active is a duplicate: dropped.
            return
        self._launch("full", force_refresh, locations)

    @property
    def mode(self):
        """"full" or "small" for the scan running now, None when idle. Read on the main
        thread by a handler of the running scan's signals (files_changed): those arrive
        before its thread's end is handled, so this still names that scan."""
        return self._mode if self._busy else None

    def start_small(self, locations=None, ready=None, wait=True, flag_gone=None, reread=None,
                    check_all=False):
        """A small scan. Requests made while a scan runs are merged into one queued request
        (merge_small_requests) that keeps every caller's locations and ready folders, and
        waits to settle if any caller asked for that (spec 5.3)."""
        request = {"locations": None if locations is None else list(locations),
                   "ready": dict(ready or {}), "wait": wait, "flag_gone": flag_gone,
                   "reread": dict(reread or {}),
                   "check_all": check_all}
        if self._busy:
            self._queued_small = merge_small_requests(self._queued_small, request)
            return
        self._launch("small", False, request["locations"], request)

    def _launch(self, mode, force_refresh, locations, request=None):
        self._busy = True
        self._mode = mode
        self._full_active = mode == "full"
        self._worker_thread = QThread()
        extra = {} if request is None else {
            "ready": request["ready"], "wait": request["wait"],
            "flag_gone": request["flag_gone"], "reread": request.get("reread", {}),
            "check_all": request.get("check_all", False)}
        self.worker = ScannerWorker(self.db_path, force_refresh=force_refresh,
                                    locations=locations, **extra)
        self.worker.moveToThread(self._worker_thread)
        self.worker.books_relinked.connect(self.books_relinked.emit)
        self.worker.covers_changed.connect(self.covers_changed.emit)
        self.worker.files_changed.connect(self.files_changed.emit)
        self.worker.recheck_later.connect(self.recheck_later.emit)
        self.worker.inserted_books.connect(self.inserted_books.emit)
        if mode == "full":
            self._worker_thread.started.connect(self.worker.run_scan)
            self.worker.progress.connect(self.progress.emit)
            self.worker.failed.connect(self.failed.emit)  # before finished, so it arrives first
            self.worker.finished.connect(self._relay_full_finished)
        else:
            self._worker_thread.started.connect(self.worker.run_small_scan)
            self.running_request = request
            self.small_scan_started.emit()
            self.worker.result.connect(self.small_scan_result.emit)
            self.worker.failed.connect(self.small_scan_failed.emit)
            self.worker.finished.connect(self.small_scan_finished.emit)
        self.worker.finished.connect(self._worker_thread.quit)
        # A bound method of this QObject (not a lambda): the call is queued to the main
        # thread, where sender() names the thread that ended.
        self._worker_thread.finished.connect(self._start_queued)
        self._worker_thread.start()

    def _relay_full_finished(self, processed, cancelled):
        """On the main thread: the full scan is no longer active, then relay finished, so
        whatever the finished handlers run already sees the library as not scanning."""
        self._full_active = False
        self.finished.emit(processed, cancelled)

    def _start_queued(self):
        """After a scan's thread ends: start a queued full scan, else a queued small one.
        Acts only on the thread that emitted finished, which has ended, so its wait()
        returns at once."""
        thread = self.sender()
        if thread is None or thread is not self._worker_thread:
            return
        thread.wait()
        self._busy = False
        self.running_request = None
        if self._queued_full is not None:
            force_refresh, locations = self._queued_full
            self._queued_full = None
            self._launch("full", force_refresh, locations)
        elif self._queued_small is not None:
            request, self._queued_small = self._queued_small, None
            self._launch("small", False, request["locations"], request)
