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
from ..db import LibraryDB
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


def content_sig(files, audio_exts):
    """Fingerprint of a book folder's audio and image files: a hash of the sorted
    (name, size, mtime_ns) triples. Names, not paths, so moving the folder on the same
    filesystem keeps it. Used to tell "unchanged" from "changed" (spec 2026-11-18 section 8,
    folder-watch spec 4.1); not used for identity. Returns None if a file can't be stat'ed
    (it vanished mid-scan).

    Built as bytes with os.fsencode: a file name that isn't valid UTF-8 (a Latin-1 name
    on Linux) arrives as a str with surrogate characters, and str.encode() raises on those.
    For a valid UTF-8 name the bytes, and so the hash, are the same as encoding the str."""
    wanted = audio_exts | _IMAGE_EXTS
    entries = []
    try:
        for f in files:
            if f.suffix.lower() in wanted:
                st = f.stat()
                entries.append(b"\0".join((os.fsencode(f.name), str(st.st_size).encode(),
                                           str(st.st_mtime_ns).encode())))
    except OSError:
        return None
    return hashlib.sha1(b"\n".join(sorted(entries))).hexdigest()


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

    def __init__(self, db_path, force_refresh=False, locations=None):
        super().__init__()
        self.db_path = db_path
        self._running = threading.Event()
        self._running.set()
        self.force_refresh = force_refresh
        self._locations = locations  # None = use all configured locations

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
    SETTLE_INTERVAL_S = 2.0   # a folder is settled when unchanged across two checks this far apart
    SETTLE_LIMIT_S = 30.0     # after this, gone rows are flagged even if a folder is still settling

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
            self._finish(processed, True)
            return

        self._write_results(db, pending, known_paths, cancelled=False)

        self._finish(processed, False)

    def _run_small_scan(self):
        db = LibraryDB(self.db_path)
        locations = self._locations if self._locations is not None else db.get_scan_locations()
        known_paths = db.get_all_book_paths()
        flagged = db.get_missing_book_paths()

        listed, skipped = set(), set()
        new_dirs, reread_dirs, walked = [], [], []
        for loc in locations:
            root = Path(loc)
            if not root.exists():
                continue
            try:
                entries = [e for e in root.iterdir() if e.is_dir()]
            except PermissionError:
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

        gone = set()
        for loc in walked:
            gone |= db.get_non_deleted_book_paths_under(loc) - listed - skipped

        settled, stopped = self._settle(new_dirs, db.get_content_sig_map(gone))
        if stopped:
            self._finish(0, True)
            return

        reread = {str(d) for d in reread_dirs}
        pending, processed, stopped = self._extract(db, settled + reread_dirs, known_paths, reread)
        if stopped:
            self._write_results(db, pending, known_paths, cancelled=True)
            self._finish(processed, True)
            return
        relinked_old = self._write_results(db, pending, known_paths, cancelled=False)

        # Flagged only now, after the new folders settled (or the limit passed): flagging
        # a renamed folder's old row first would unload the playing book before the
        # relink could land. A row flagged here can still relink on a later scan.
        still_gone = gone - relinked_old
        if still_gone:
            db.mark_books_missing(sorted(still_gone))
        self._finish(processed, False)

    def _has_audio(self, folder):
        return any(f.suffix.lower() in self.AUDIO_EXTS for f in folder.iterdir() if f.is_file())

    def _settle(self, new_dirs, gone_sigs):
        """Wait until each new folder has settled (spec 4.1), up to SETTLE_LIMIT_S.

        A folder holding audio is settled when its fingerprint is unchanged between two
        checks SETTLE_INTERVAL_S apart, or at once when it equals a gone row's stored
        content_sig (a rename: nothing is being written). That skips only the wait; the
        matcher and its uniqueness rule still decide. "" never matches. A folder without
        audio never settles; a folder that disappears is dropped. Returns (settled
        folders, stopped)."""
        import time
        sigs = {s for s in gone_sigs.values() if s}
        tracked = {str(d): d for d in new_dirs}
        previous, settled = {}, []
        deadline = time.monotonic() + self.SETTLE_LIMIT_S
        while tracked:
            if not self._running.is_set():
                return settled, True
            for path, folder in list(tracked.items()):
                try:
                    files = [f for f in folder.iterdir() if f.is_file()]
                except OSError:
                    del tracked[path]
                    continue
                has_audio = any(f.suffix.lower() in self.AUDIO_EXTS for f in files)
                sig = content_sig(files, self.AUDIO_EXTS)
                if has_audio and sig and (sig in sigs or previous.get(path) == sig):
                    settled.append(folder)
                    del tracked[path]
                else:
                    previous[path] = sig
            remaining = deadline - time.monotonic()
            if not tracked or remaining <= 0:
                break
            end = time.monotonic() + min(self.SETTLE_INTERVAL_S, remaining)
            while time.monotonic() < end:
                if not self._running.is_set():
                    return settled, True
                time.sleep(min(0.05, max(0.0, end - time.monotonic())))
        for path in tracked:
            logger.warning(f"[SMALL-SCAN] {path!r} still settling after "
                           f"{self.SETTLE_LIMIT_S:.0f}s; left for the next scan")
        return settled, False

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
                    if entry.is_dir():
                        # A path SQLite can't store (not valid UTF-8, e.g. a Latin-1 name)
                        # would fail the whole scan's write. Skip just this folder; as a
                        # skipped dir it never reads as "gone" either. Full support: TODO.md.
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
                            if any(f.suffix.lower() in audio_exts for f in entry.iterdir() if f.is_file()):
                                book_dirs.append(entry)
                        except (PermissionError, OSError):
                            skipped_dirs.add(str(entry))
                            continue
            except PermissionError:
                # The location itself can't be listed: unreachable, not empty. (It used to
                # be counted as walked, so a force rescan flagged all its books missing.)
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
        if found_folders:
            db.set_location_identity(loc, *current)
            return True
        recorded = db.get_location_identity(loc)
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
                metadata = self._extract_metadata(book_dir, self.AUDIO_EXTS, db)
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
        Returns the old paths of the rows it relinked."""
        if not pending:
            return set()
        new_folders = [m for m in pending if m["path"] not in known_paths]
        gone = self._gone_rows(db) if new_folders else []
        if cancelled:
            held = relink.matched_paths(new_folders, gone)
            for path in sorted(held):
                logger.warning(f"[RELINK-HELD] {path} matches a gone book; scan cancelled, "
                               f"held back until the next scan completes")
            db.apply_scan_writes([m for m in pending if m["path"] not in held], [], [])
            return set()

        pairs, candidates = relink.match(new_folders, gone)
        relinked = {meta["path"] for meta, _ in pairs}
        orphaned = db.apply_scan_writes(
            [m for m in pending if m["path"] not in relinked],
            pairs,
            [(meta["path"], row["id"], reason) for meta, row, reason in candidates],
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
        return {row["path"] for _, row in pairs}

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
        m = re.search(r'\d{4}', raw)
        if m:
            y = int(m.group())
            if 1800 <= y <= 2030:
                return y
        return None

    def _extract_metadata(self, book_dir, extensions, db):
        try:
            all_files = [f for f in book_dir.iterdir() if f.is_file()]
        except PermissionError:
            return None

        # The fingerprint is taken from file stats BEFORE the tags are read, so a file that
        # changes during the read differs from the stored value next time (it is re-read).
        sig = content_sig(all_files, extensions)
        all_read = True

        duration = 0.0
        narrator = ""
        tag_title = None
        tag_author = None
        tag_year = None
        cover_path = ""

        cover_names = {'cover', 'folder', 'front', 'art'}
        for f in all_files:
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
            image_files = [f for f in all_files if f.suffix.lower() in {'.jpg', '.jpeg', '.png'}]
            if len(image_files) == 1:
                cover_path = str(image_files[0])

        audio_files = sorted([f for f in all_files if f.suffix.lower() in extensions])
        if len(audio_files) > 1:
            # A multi-file book stores each file's path in book_files; a name that isn't
            # valid UTF-8 can't be stored. Skip only this book (full support: TODO.md).
            try:
                for af in audio_files:
                    str(af).encode('utf-8')
            except UnicodeEncodeError:
                logger.warning("[SCAN-SKIP] %r: an audio file name isn't valid UTF-8; "
                               "book skipped", str(book_dir))
                return None
        book_files = []
        cumulative_start_ms = 0
        stopped = False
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
                    file_duration_ms = int(m.info.length * 1000)
                    book_files.append({
                        'file_path': str(af),
                        'sort_order': idx,
                        'duration_ms': file_duration_ms,
                        'cumulative_start_ms': cumulative_start_ms,
                        'title': af.stem,
                    })
                    cumulative_start_ms += file_duration_ms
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

        if stopped:
            # The scan was stopped before every file was read. Write nothing for this book,
            # not even book_files, the thumbnail or the cover row: a partial read would
            # leave a known book with a short duration and a cut file list, and insert a
            # renamed one as a new book that is then never relinked.
            return None

        if len(audio_files) > 1 and book_files:
            db.upsert_book_files(str(book_dir), book_files)

        # Thumbnail Caching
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
                    pil_img.save(str(thumb_path), "JPEG", quality=88, optimize=True)
                    cover_path = str(thumb_path)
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
            # "" (not None) when a file couldn't be read, so the stored value is cleared
            # rather than kept: an unreadable book must not look up to date.
            "content_sig": sig if (sig and all_read) else "",
        }

class LibraryScanner(QObject):
    progress = Signal(int, int)
    finished = Signal(int, bool)  # total_processed, cancelled
    books_relinked = Signal(list)  # relayed from ScannerWorker; arrives before finished
    failed = Signal(str)           # relayed from ScannerWorker; arrives before finished

    def __init__(self, db_path):
        super().__init__()
        self.db_path = db_path
        self._worker_thread = None
        self.worker = None

    def stop(self):
        """Signals the worker to stop and prevents new starts."""
        if self.worker:
            self.worker.stop()

    def is_running(self):
        """Returns True if the scanner's worker thread is currently active."""
        return self._worker_thread is not None and self._worker_thread.isRunning()

    def start(self, force_refresh=False, locations=None):
        # Prevent multiple overlapping threads
        if self._worker_thread and self._worker_thread.isRunning():
            return

        self._worker_thread = QThread()
        self.worker = ScannerWorker(self.db_path, force_refresh=force_refresh, locations=locations)
        self.worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self.worker.run_scan)
        self.worker.progress.connect(self.progress.emit)
        self.worker.books_relinked.connect(self.books_relinked.emit)
        self.worker.failed.connect(self.failed.emit)  # before finished, so it arrives first
        self.worker.finished.connect(self.finished.emit)
        self.worker.finished.connect(self._worker_thread.quit)
        self._worker_thread.start()