"""The change check's main-thread side (review/Plan_261223_change_aware_rescan.md sections 1
and 7): feeds the FreshnessChecker thread from the database, drains its results on a 100 ms
timer, stores clock-shifted fingerprints, and sends changed books to the RereadQueue (or to
the watcher's re-check when a folder is still being written).

The app supplies three callables: ``busy()`` (pause while true: an animation, a book
loading, a full scan), ``playing_path()`` (the loaded book, checked first and used for the
slow-drive throttle) and ``locations()`` (the scan locations)."""
import logging
import os
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import open_check
from .freshness import (CheckItem, FreshnessChecker, LocationProbe, RereadQueue,
                        settle_recent)

logger = logging.getLogger(__name__)

DRAIN_MS = 100
SINGLE_CHECK_S = 30.0          # a book is checked on load or Book Detail at most this often
LAUNCH_TAG = "launch"
WATCH_OPEN_MS = 3000           # the book open in Book Detail is checked this often
RETURN_CHECK_MS = 10000        # a location that couldn't be reached is tried again this often
RETURN_TAG = "returned"        # the books of a location that came back


class ChangeCheck(QObject):
    # A tag's last book was checked: (tag, {kind: count}).
    tag_done = Signal(str, dict)
    # A location couldn't be reached; its books weren't checked.
    location_unreachable = Signal(str)
    # Paths found changed: (paths, still being written). For the Rescan's count.
    found_changed = Signal(list, bool)
    # The re-read queue emptied (every changed book has been re-read or handed over).
    rereads_idle = Signal()

    def __init__(self, db, scanner, watcher, audio_exts, busy, playing_path, locations,
                 parent=None, checker=None, clock=time.monotonic):
        super().__init__(parent)
        self._db = db
        self._scanner = scanner
        self._watcher = watcher
        self._busy = busy
        self._playing_path = playing_path
        self._locations = locations
        self._clock = clock
        self._audio_exts = audio_exts
        self.checker = checker or FreshnessChecker(audio_exts)
        self.rereads = RereadQueue(scanner)
        self._items = {}                     # path -> CheckItem, while it's being checked
        self._last_single = {}               # path -> when it was last checked on its own
        self._launch_done = False
        self._open_tags = set()              # tags whose "done" hasn't been drained yet
        self._playing_dev_for = None
        self._stopped = False
        self._was_rereading = False
        self._timer = QTimer(self)
        self._timer.setInterval(DRAIN_MS)
        self._timer.timeout.connect(self._tick)
        # The book open in Book Detail (watch_open): its poll, the polls in flight, and the
        # settle threads' answers (path, held), appended from those threads.
        self._watch_path_fn = None
        self._watch_timer = QTimer(self)
        self._watch_timer.setInterval(WATCH_OPEN_MS)
        self._watch_timer.timeout.connect(self._watch_tick)
        self._watch_checks = set()
        self._settling = set()
        self._settled = []
        self._settled_lock = threading.Lock()
        # Locations that couldn't be reached: their books were skipped, and are all checked
        # once a probe finds the location again. _probing: probes not yet answered.
        self._gone_locs = set()
        self._probing = set()
        self._return_timer = QTimer(self)
        self._return_timer.setInterval(RETURN_CHECK_MS)
        self._return_timer.timeout.connect(self._return_tick)
        scanner.small_scan_result.connect(self._on_scan_result)
        scanner.small_scan_finished.connect(self._on_scan_finished)

    # --- what to check ----------------------------------------------------------------------

    def _make_items(self, rows, tag):
        locs = self._locations()
        identity = {}
        items = []
        for r in rows:
            loc = open_check.location_of(r["path"], locs)
            if loc is None:
                continue                      # its location was removed: not ours to judge
            if loc not in identity:
                identity[loc] = self._db.get_location_identity(loc)
            items.append(CheckItem(r["path"], loc, identity[loc], r["content_sig"],
                                   r["content_shape"], tag))
        return items

    def start_launch_pass(self):
        """Every book, once per launch: the loaded book first, then the recently played
        (newest first), then the rest by location and path."""
        if self._launch_done or self._stopped:
            return
        self._launch_done = True
        rows = self._db.get_fingerprint_rows()
        loaded = self._playing_path()
        played = sorted((r for r in rows if r["last_played"] and r["path"] != loaded),
                        key=lambda r: r["last_played"], reverse=True)
        played_paths = {r["path"] for r in played}
        rest = sorted((r for r in rows if r["path"] != loaded
                       and r["path"] not in played_paths), key=lambda r: r["path"])
        first = [r for r in rows if r["path"] == loaded]
        items = self._make_items(first + played + rest, LAUNCH_TAG)
        logger.warning(f"[CHECK] launch pass: {len(items)} book(s)")
        self._submit(items)

    def check_book(self, path):
        """One book (on load, on Book Detail), at the front, at most every SINGLE_CHECK_S."""
        if self._stopped or not path:
            return
        now = self._clock()
        last = self._last_single.get(path)
        if last is not None and now - last < SINGLE_CHECK_S:
            return
        rows = self._db.get_fingerprint_rows(paths=[path])
        if not rows:
            return
        self._last_single[path] = now
        self._submit(self._make_items(rows, None), front=True)

    def check_locations(self, locations, tag):
        """Every book under ``locations`` (None: all), counted under ``tag``. Returns how
        many were queued; a tag_done follows unless that is 0."""
        rows = self._db.get_fingerprint_rows(locations=locations)
        items = self._make_items(rows, tag)
        self._submit(items)
        return len(items)

    def watch_open(self, path_fn):
        """Book Detail is open: check its book (``path_fn()``, None once the panel is
        closed) every WATCH_OPEN_MS, off the main thread and without the SINGLE_CHECK_S
        limit, so an edit made while it shows appears within seconds (Pryme, 2026-12-24).
        A changed folder touched recently gets a Rescan's short settle first."""
        if self._stopped:
            return
        self._watch_path_fn = path_fn
        if not self._watch_timer.isActive():
            self._watch_timer.start()

    def _watch_tick(self):
        path = self._watch_path_fn() if self._watch_path_fn is not None else None
        if self._stopped or not path:
            self._watch_timer.stop()
            self._watch_path_fn = None
            return
        if (self._busy() or path in self._watch_checks or path in self._settling
                or path in self.rereads or path in self._items):
            return                            # paused, or the last poll isn't finished
        rows = self._db.get_fingerprint_rows(paths=[path])
        if not rows:
            return
        self._watch_checks.add(path)
        self._submit(self._make_items(rows, None), front=True)

    def _settle_then_reread(self, path):
        """A polled folder changed while it was touched recently: snapshot it twice,
        RESCAN_SETTLE_S apart, on a short thread; held still, it is re-read (unsettled, so
        the watcher re-checks it too); still changing, the next poll tries again."""
        self._settling.add(path)
        exts, stop = self._audio_exts, lambda: self._stopped

        def run():
            result = settle_recent([path], exts, stop=stop)
            with self._settled_lock:
                self._settled.append((path, bool(result and result[0])))
        threading.Thread(target=run, name="detail-settle", daemon=True).start()

    def _return_tick(self):
        """Try each location that couldn't be reached again, on the checker thread."""
        if self._stopped:
            self._return_timer.stop()
            return
        locs = set(self._locations())
        self._gone_locs &= locs                # a removed location is no longer ours
        if not self._gone_locs:
            self._return_timer.stop()
            return
        if self._busy():
            return
        wanted = sorted(self._gone_locs - self._probing)
        if not wanted:
            return
        self._probing.update(wanted)
        self.checker.probe_locations(
            [LocationProbe(loc, self._db.get_location_identity(loc)) for loc in wanted])
        if not self._timer.isActive():
            self._timer.start()

    def _location_back(self, loc):
        """A location came back: every book under it is checked, since its books were
        skipped (the launch pass, or a drive that dropped out halfway)."""
        self._gone_locs.discard(loc)
        if not self._gone_locs:
            self._return_timer.stop()
        if loc not in self._locations():
            return
        n = self.check_locations([loc], RETURN_TAG)
        logger.warning(f"[CHECK] location {loc!r} is back: checking its {n} book(s)")

    def recheck(self, paths):
        """Books still being written: the watcher re-reads them once they hold still."""
        if paths:
            self._watcher.recheck_changed(list(paths))

    def reread_now(self, paths, unsettled=()):
        """Re-read these books first (a Rescan's changed books), in batches. ``unsettled``:
        those touched recently, which the watcher still re-checks after their re-read."""
        self.rereads.add(list(paths), front=True, unsettled=unsettled)
        if paths and not self._timer.isActive() and not self._stopped:
            self._timer.start()

    def _submit(self, items, front=False):
        if not items:
            return
        for it in items:
            self._items.setdefault(it.path, it)
            if it.tag is not None:
                self._open_tags.add(it.tag)
        self.checker.submit(items, front=front)
        if not self._timer.isActive():
            self._timer.start()

    # --- the main-thread timer --------------------------------------------------------------

    def _tick(self):
        if self._stopped:
            return
        self.checker.set_paused(bool(self._busy()))
        self._update_playing_dev()
        shifted, changed_now, copying = [], [], []
        for kind, path, data, tag in self.checker.drain():
            item = self._items.pop(path, None) if path is not None else None
            if kind != "changed":
                self._watch_checks.discard(path)
            if kind == "unchanged":
                if item is not None and data and data != item.stored_shape:
                    shifted.append((path, item.stored_sig, data, item.stored_sig))  # seed
            elif kind == "shifted":
                logger.warning(f"[FP-SHIFT] {path!r}: file times moved by whole quarter "
                               f"hours; fingerprint updated, no re-read")
                shifted.append((path, data[0], data[1],
                                item.stored_sig if item is not None else data[0]))
            elif kind == "changed":
                watched = path in self._watch_checks
                self._watch_checks.discard(path)
                if watched and data:
                    self._settle_then_reread(path)
                    continue
                (copying if data else changed_now).append(path)
            elif kind == "unreachable":
                self._gone_locs.add(path)
                if not self._return_timer.isActive() and not self._stopped:
                    self._return_timer.start()
                self.location_unreachable.emit(path)
            elif kind == "location":
                self._probing.discard(path)
                if data and path in self._gone_locs:
                    self._location_back(path)
            elif kind == "done":
                self._open_tags.discard(tag)
                logger.warning(f"[CHECK] {tag}: {data}")
                self.tag_done.emit(tag, data)
        if shifted:
            self._db.set_fingerprints(shifted)
        with self._settled_lock:
            settled, self._settled = self._settled, []
        for path, held in settled:
            self._settling.discard(path)
            if held:
                logger.warning(f"[CHECK] open book {path!r} changed and held still: re-reading")
                self.reread_now([path], unsettled=[path])
        if changed_now:
            logger.warning(f"[CHECK] {len(changed_now)} changed book(s) to re-read")
            loaded = self._playing_path()
            front = [p for p in changed_now if p == loaded]
            self.rereads.add(front, front=True)
            self.rereads.add([p for p in changed_now if p != loaded])
            self.found_changed.emit(changed_now, False)
        if copying:
            logger.warning(f"[CHECK] {len(copying)} changed book(s) still being written; "
                           f"re-read once they hold still: {copying!r}")
            self._watcher.recheck_changed(copying)
            self.found_changed.emit(copying, True)
        self.rereads.pump()
        rereading = self.rereads.busy()
        if self._was_rereading and not rereading:
            self.rereads_idle.emit()
        self._was_rereading = rereading
        if (not rereading and not self._items and not self._open_tags
                and not self._settling and not self._probing
                and self.checker.pending() == 0):
            self._timer.stop()

    def _update_playing_dev(self):
        path = self._playing_path()
        if path == self._playing_dev_for:
            return
        self._playing_dev_for = path
        dev = None
        if path:
            try:
                dev = os.stat(path).st_dev
            except OSError:
                dev = None
        self.checker.set_playing_dev(dev)

    # --- the scanner's answers --------------------------------------------------------------

    def _on_scan_result(self, result):
        _reread, skipped = self.rereads.on_result(result)
        if skipped:
            # Changed again, or a copy in progress, by the time the batch ran.
            self._watcher.recheck_changed(skipped)

    def _on_scan_finished(self, processed, cancelled):
        self.rereads.on_finished(processed, cancelled)
        if self.rereads.busy() and not self._timer.isActive() and not self._stopped:
            self._timer.start()

    def is_rereading(self):
        return self.rereads.busy()

    def is_active(self):
        """Books still being checked, or changed books still waiting to be re-read."""
        return bool(self.rereads.busy() or self._items or self.checker.pending())

    def stop(self, timeout=1.0):
        """At quit: no more draining, cancel and join the thread for up to ``timeout``."""
        self._stopped = True
        self._timer.stop()
        self._watch_timer.stop()
        self._return_timer.stop()
        self.rereads.clear()
        return self.checker.stop(timeout)
