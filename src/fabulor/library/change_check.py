"""The change check's main-thread side (review/Plan_261223_change_aware_rescan.md sections 1
and 7): feeds the FreshnessChecker thread from the database, drains its results on a 100 ms
timer, stores clock-shifted fingerprints, and sends changed books to the RereadQueue.

One rule decides what is checked (Pryme, 2026-12-24): whatever is visible keeps itself up
to date. While the Library, Stats, Tags or Book Detail is open, every book is checked: once
when the panel has slid in (view_changed), then in repeated passes, the book in Book Detail
first. With only the main window showing, just the loaded book is. The next pass starts
PASS_GAP_S after the last one ended, or PASS_FACTOR times the time that pass spent checking
folders if longer (round J). The folder watch (book_watch.py) finds changes as they happen
and sends them to check_books(); the passes are the safety net for drives whose changes it
can't see (network drives) and for watches the system refused. Nothing is checked while the window is minimised. A changed
book touched in the last minute gets a Rescan's short settle (RESCAN_SETTLE_S) first; one
still changing is checked again until it holds still: at once the first time, then every
SETTLE_RETRY_S while it keeps changing or holds a temporary file (round K). A pass that finds nothing does nothing on
the main thread but drain its results: no signal, no refresh. Connected in round H,
after the third live frame measurement found slides and blurs unchanged by them
(review/Report_261224_change_check_frame_gaps.md, "Third run").

The app supplies four callables: ``busy()`` (pause while true: an animation, a book
loading, a full scan), ``playing_path()`` (the loaded book, used for the slow-drive
throttle), ``locations()`` (the scan locations) and ``visible()`` (None while minimised,
else ("all" or "one", the book to check first))."""
import logging
import os
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal

from . import open_check
from .freshness import (CheckItem, FreshnessChecker, LocationProbe, RereadQueue,
                        settle_recent)
from .scanner import folder_snapshot

logger = logging.getLogger(__name__)

DRAIN_MS = 100
LAUNCH_TAG = "launch"
PASS_GAP_S = 10.0              # at least this long between the end of a pass and the next
PASS_FACTOR = 5                # ... or this many times the time the last pass spent
                               # checking, if longer (round J: the folder watch finds changes;
                               # the passes are the safety net for network drives and watches
                               # the system refused)
BUSY_RETRY_MS = 500            # a pass due during an animation is tried again this often
VIEW_RETRY_MS = 50             # a view change waits this often for animations to end
BUILD_STEP_MS = 1.0            # a pass is built in steps of about this long (round H): with
BUILD_PAGE = 50                # 50-row pages, steps of 1.4 ms median, 2.6 ms p99 at 5000 books
BUILD_RETRY_MS = 50            # building waits this often while anything is busy
RETURN_CHECK_MS = 10000        # a location that couldn't be reached is tried again this often
RETURN_TAG = "returned"        # the books of a location that came back
WATCH_LOST_TAG = "watch-lost"  # every book, after the watch overflowed or was refused
SETTLE_RETRY_S = 10.0          # a folder still changing after its settle, again, or holding a
                               # temporary file, is checked again this long after (round K)


class ChangeCheck(QObject):
    # A tag's last book was checked: (tag, {kind: count}).
    tag_done = Signal(str, dict)
    # A location couldn't be reached; its books weren't checked.
    location_unreachable = Signal(str)
    # Paths found changed: (paths, still being written). For the Rescan's count.
    found_changed = Signal(list, bool)
    # The re-read queue emptied (every changed book has been re-read or handed over).
    rereads_idle = Signal()
    # A location that couldn't be reached is back (the folder watch resyncs).
    location_back = Signal()

    def __init__(self, db, scanner, audio_exts, busy, playing_path, locations,
                 parent=None, checker=None, clock=time.monotonic, visible=None):
        super().__init__(parent)
        self._db = db
        self._scanner = scanner
        self._busy = busy
        self._playing_path = playing_path
        self._locations = locations
        self._clock = clock
        self._audio_exts = audio_exts
        self.checker = checker or FreshnessChecker(audio_exts)
        self.rereads = RereadQueue(scanner)
        self._items = {}                     # path -> CheckItem, while it's being checked
        self._launch_done = False
        self._open_tags = set()              # tags whose "done" hasn't been drained yet
        self._playing_dev_for = None
        self._stopped = False
        self._was_rereading = False
        self._timer = QTimer(self)
        self._timer.setInterval(DRAIN_MS)
        self._timer.timeout.connect(self._tick)
        # The passes over what is visible: the paths of the running pass not yet answered,
        # when it started, its scope, and the timer for the next one.
        self._visible = visible or (lambda: ("one", self._playing_path()))
        self._pass_paths = set()
        self._pass_started = None
        self._pass_checking_at = None
        self._pass_scope = None
        self._passes_on = False
        self._pass_timer = QTimer(self)
        self._pass_timer.setSingleShot(True)
        self._pass_timer.timeout.connect(self._start_pass)
        # A pass is built in slices across timer ticks (round H item 3): _build holds where
        # it got to (None when not building). A view change is handled after the slide's
        # finished handlers have returned and nothing is animating (round H item 2).
        self._build = None
        self._build_timer = QTimer(self)
        self._build_timer.setSingleShot(True)
        self._build_timer.timeout.connect(self._build_step)
        self._view_pending = False
        self._view_timer = QTimer(self)
        self._view_timer.setSingleShot(True)
        self._view_timer.timeout.connect(self._view_tick)
        # Changed folders being settled, and the settle threads' answers (path, held),
        # appended from those threads.
        self._settling = set()
        self._settled = []
        self._settled_lock = threading.Lock()
        # Folders that didn't hold still: how many settles in a row, and when each is
        # checked again (round K: none was checked again with only the main window showing,
        # so a second save during the settle was never read).
        self._unsettled = {}
        self._retry_due = {}
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._retry_tick)
        # Locations that couldn't be reached: their books were skipped, and are all checked
        # once a probe finds the location again. _probing: probes not yet answered.
        self._gone_locs = set()
        self._probing = set()
        self._return_timer = QTimer(self)
        self._return_timer.setInterval(RETURN_CHECK_MS)
        self._return_timer.timeout.connect(self._return_tick)
        self.watcher = None              # the BookWatcher, paused with the checker
        scanner.recheck_later.connect(self._reread_later)
        self._reread_due = {}            # path -> when a shorter file is to be read again
        scanner.small_scan_result.connect(self._on_scan_result)
        scanner.small_scan_finished.connect(self._on_scan_finished)

    # --- what to check ----------------------------------------------------------------------

    def _make_items(self, rows, tag, index=None, identity=None):
        index = index or open_check.LocationIndex(self._locations())
        identity = {} if identity is None else identity
        items = []
        for r in rows:
            loc = index.location_of(r["path"])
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
        """One book at the front of the queue (the book just loaded). A book already waiting
        moves to the front instead."""
        if self._stopped or not path:
            return
        rows = self._db.get_fingerprint_rows(paths=[path])
        if rows:
            self._submit(self._make_items(rows, None), front=True)

    def check_books(self, paths):
        """Folders the watch saw change (round J): each to the front of the queue, as
        check_book. Paths that aren't books (not in the database) are left out."""
        if self._stopped or not paths:
            return
        rows = self._db.get_fingerprint_rows(paths=list(paths))
        if rows:
            self._submit(self._make_items(rows, None), front=True)

    def check_all(self, why):
        """The watch may have missed events (a queue overflow, refused watches): every book
        once, as a Rescan's check does. Not repeated while one is still running."""
        if self._stopped or WATCH_LOST_TAG in self._open_tags:
            return
        n = self.check_locations(None, WATCH_LOST_TAG)
        logger.warning(f"[CHECK] watch {why}: checking all {n} book(s)")

    def _set_paused(self, busy, hidden=False):
        self.checker.set_paused(busy or hidden)
        if self.watcher is not None:
            self.watcher.set_paused(busy)

    def pause_if_busy(self):
        """An animation or a book load has just begun: hold the thread before its next
        folder now, not at the next drain tick, up to DRAIN_MS later (round G item 4: the
        thread competing for the interpreter lock during a slide cost about 3 ms of frame
        gap). Only pauses; the drain tick resumes it once nothing is busy."""
        if not self._stopped and self._busy():
            self._set_paused(True)
            if not self._timer.isActive():
                self._timer.start()            # so the tick resumes it, work or not

    # --- the passes over what is visible --------------------------------------------------

    def start_passes(self):
        """Begin the repeated passes (after the launch pass has started)."""
        if self._stopped or self._passes_on:
            return
        self._passes_on = True
        self._schedule(PASS_GAP_S)

    def view_changed(self):
        """A panel has finished sliding in, or a book was loaded: check what now shows. Not
        on the frame the panel lands: its finished handlers start the blur, so this waits
        for them to return and then for nothing to be animating (round H item 2). Then the
        first book (Book Detail's, or the loaded one) goes to the front, and a pass over
        every book starts unless one is already running."""
        if self._stopped or not self._passes_on:
            return
        self._view_pending = True
        if not self._view_timer.isActive():
            self._view_timer.start(0)

    def _view_tick(self):
        if self._stopped or not self._passes_on or not self._view_pending:
            self._view_pending = False
            return
        if self._busy():
            self._view_timer.start(VIEW_RETRY_MS)
            return
        self._view_pending = False
        v = self._visible()
        if v is None:
            return
        scope, first = v
        if self.pass_running():
            if first:
                self.check_book(first)
            if scope == "all" and self._pass_scope != "all":
                self._pass_scope = "all-next"      # the next pass starts as soon as this ends
            return
        self._start_pass()

    def pass_running(self):
        """A pass is being built or has books not yet answered."""
        return self._build is not None or bool(self._pass_paths)

    def _schedule(self, seconds):
        if not self._stopped:
            self._pass_timer.start(int(seconds * 1000))

    def _start_pass(self):
        if self._stopped or self.pass_running():
            return
        v = self._visible()
        if v is None:
            self._schedule(PASS_GAP_S)             # minimised: look again later
            return
        if self._busy():
            self._pass_timer.start(BUSY_RETRY_MS)
            return
        scope, first = v
        self._pass_started = self._clock()
        self._pass_checking_at = self._checking_time()
        self._pass_scope = scope
        index = open_check.LocationIndex(self._locations())
        identity = {}
        if first:
            # The first book at the front, before the rest is built.
            rows = self._db.get_fingerprint_rows(paths=[first])
            items = self._make_items(rows, None, index, identity)
            self._pass_paths.update(it.path for it in items)
            self._submit(items, front=True)
        if scope == "all":
            self._build = {"after": "", "index": index, "identity": identity, "skip": first}
            self._build_timer.start(0)             # the first slice on the next turn
        else:
            self._pass_built()

    def _build_step(self):
        """Read and submit pages of the pass for about BUILD_STEP_MS, then yield to the event
        loop. Waits while anything is busy and carries on afterwards."""
        b = self._build
        if self._stopped or b is None:
            return
        if self._busy():
            self._build_timer.start(BUILD_RETRY_MS)
            return
        t0 = time.perf_counter()
        while True:
            rows = self._db.get_fingerprint_page(b["after"], BUILD_PAGE)
            if not rows:
                self._build = None
                self._pass_built()
                return
            b["after"] = rows[-1]["path"]
            rows = [r for r in rows if r["path"] != b["skip"]]   # already at the front
            items = self._make_items(rows, None, b["index"], b["identity"])
            self._pass_paths.update(it.path for it in items)
            self._submit(items)
            if (time.perf_counter() - t0) * 1000 >= BUILD_STEP_MS:
                break
        self._build_timer.start(0)

    def _pass_built(self):
        """Building ended: a pass with nothing left to answer is done now."""
        if not self._pass_paths:
            self._pass_done()

    def _pass_answered(self, path):
        if path not in self._pass_paths:
            return
        self._pass_paths.discard(path)
        if self._pass_paths or self._build is not None:
            return
        self._pass_done()

    def _pass_done(self):
        if self._pass_started is None:
            self._schedule(PASS_GAP_S)
            return
        took = self._clock() - self._pass_started
        checking = self._checking_time() - (self._pass_checking_at or 0.0)
        again_now = self._pass_scope == "all-next"
        self._pass_started = self._pass_checking_at = self._pass_scope = None
        logger.debug(f"[CHECK] pass done in {took:.3f}s, {checking:.3f}s of it checking")
        self._schedule(0 if again_now else max(PASS_GAP_S, PASS_FACTOR * checking))

    def _checking_time(self):
        get = getattr(self.checker, "checking_time", None)
        return get() if get is not None else 0.0

    def check_locations(self, locations, tag):
        """Every book under ``locations`` (None: all), counted under ``tag``. Returns how
        many were queued; a tag_done follows unless that is 0."""
        rows = self._db.get_fingerprint_rows(locations=locations)
        items = self._make_items(rows, tag)
        self._submit(items)
        return len(items)

    def settle_then_reread(self, paths):
        """Changed folders touched recently (a Rescan's still-being-written ones)."""
        for path in paths:
            self._settle_then_reread(path)
        if paths and not self._timer.isActive() and not self._stopped:
            self._timer.start()

    def _settle_then_reread(self, path):
        """A changed folder touched recently: snapshot it twice, RESCAN_SETTLE_S apart, on a
        short thread; held still, it is re-read; still changing, it is checked again
        (_after_settle). A second event while it settles is left to this settle: a write
        before its second snapshot makes it unsettled, so it is checked again."""
        if path in self._settling:
            return
        self._settling.add(path)
        exts, stop = self._audio_exts, lambda: self._stopped

        def run():
            result = settle_recent([path], exts, stop=stop)
            held = bool(result and result[0])
            temp = False
            if not held and result is not None:
                snap = folder_snapshot(path, exts)
                temp = bool(snap is not None and snap[2])
            with self._settled_lock:
                self._settled.append((path, held, temp))
        threading.Thread(target=run, name="detail-settle", daemon=True).start()

    def _after_settle(self, path, held, temp):
        if held:
            self._unsettled.pop(path, None)
            logger.warning(f"[CHECK] {path!r} changed and held still: re-reading")
            self.reread_now([path])
            return
        n = self._unsettled.get(path, 0) + 1
        self._unsettled[path] = n
        if n == 1 and not temp:
            logger.warning(f"[CHECK] {path!r} still changing after the settle: checking again")
            self.check_book(path)
        else:
            why = "holds a temporary file" if temp else f"still changing ({n} settles)"
            logger.warning(f"[CHECK] {path!r} {why}: checking again in {SETTLE_RETRY_S:.0f}s")
            self.check_later(path)

    def check_later(self, path, seconds=SETTLE_RETRY_S):
        """Check one book again after ``seconds`` (a folder still changing, or a re-read the
        scanner skipped). An earlier time already set is kept."""
        if self._stopped or not path:
            return
        due = self._clock() + seconds
        self._retry_due[path] = min(due, self._retry_due.get(path, due))
        self._arm_retry()

    def _reread_later(self, later):
        """Books with a file that had just got shorter ({path: seconds}): read them again
        then. Straight to the scanner, not through a check: their files may not change again,
        and if one did, the scanner asks for another wait."""
        for path, seconds in later.items():
            due = self._clock() + seconds + 1.0
            self._reread_due[path] = due
            QTimer.singleShot(int((seconds + 1.0) * 1000), self,
                              lambda p=path, d=due: self._reread_shorter(p, d))

    def _reread_shorter(self, path, due):
        if self._stopped or self._reread_due.get(path) != due:
            return                       # quitting, or a later read set another time
        del self._reread_due[path]
        self.reread_now([path])

    def _arm_retry(self):
        if self._stopped or not self._retry_due:
            self._retry_timer.stop()
            return
        wait = max(0.0, min(self._retry_due.values()) - self._clock())
        self._retry_timer.start(int(wait * 1000))

    def _retry_tick(self):
        if self._stopped:
            return
        now = self._clock()
        due = sorted(p for p, t in self._retry_due.items() if t <= now)
        for p in due:
            del self._retry_due[p]
        if due:
            self.check_books(due)
        self._arm_retry()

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
        self.location_back.emit()
        n = self.check_locations([loc], RETURN_TAG)
        logger.warning(f"[CHECK] location {loc!r} is back: checking its {n} book(s)")

    def reread_now(self, paths):
        """Re-read these books first (a Rescan's changed books), in batches."""
        self.rereads.add(list(paths), front=True)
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
        busy = bool(self._busy())
        self._set_paused(busy, self._visible() is None)
        self._update_playing_dev()
        shifted, changed_now, copying = [], [], []
        answered = []
        for kind, path, data, tag in self.checker.drain():
            item = self._items.pop(path, None) if path is not None else None
            if path is not None and kind not in ("unreachable", "location"):
                answered.append(path)
            if kind in ("unchanged", "shifted", "unlistable"):
                self._unsettled.pop(path, None)
            if kind == "unchanged":
                if item is not None and data and data != item.stored_shape:
                    shifted.append((path, item.stored_sig, data, item.stored_sig))  # seed
            elif kind == "shifted":
                logger.warning(f"[FP-SHIFT] {path!r}: file times moved by whole quarter "
                               f"hours; fingerprint updated, no re-read")
                shifted.append((path, data[0], data[1],
                                item.stored_sig if item is not None else data[0]))
            elif kind == "changed":
                (copying if data else changed_now).append(path)
                if not data:
                    self._unsettled.pop(path, None)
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
        for path, held, temp in settled:
            self._settling.discard(path)
            self._after_settle(path, held, temp)
        if changed_now:
            logger.warning(f"[CHECK] {len(changed_now)} changed book(s) to re-read")
            loaded = self._playing_path()
            front = [p for p in changed_now if p == loaded]
            self.rereads.add(front, front=True)
            self.rereads.add([p for p in changed_now if p != loaded])
            self.found_changed.emit(changed_now, False)
        if copying:
            logger.warning(f"[CHECK] {len(copying)} changed book(s) touched recently; "
                           f"settling first: {copying!r}")
            for path in copying:
                self._settle_then_reread(path)
            self.found_changed.emit(copying, True)
        for path in answered:
            self._pass_answered(path)
        self.rereads.pump()
        rereading = self.rereads.busy()
        if self._was_rereading and not rereading:
            self.rereads_idle.emit()
        self._was_rereading = rereading
        if (not busy and not rereading and not self._items and not self._open_tags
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
        # A book skipped by its batch (unreadable, or a temporary file in it by the time it
        # ran) is checked again after SETTLE_RETRY_S: no pass may be coming (round K).
        _reread, skipped = self.rereads.on_result(result)
        for path in skipped:
            logger.warning(f"[CHECK] {path!r}: its re-read was skipped; checking again in "
                           f"{SETTLE_RETRY_S:.0f}s")
            self.check_later(path)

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
        self._pass_timer.stop()
        self._build_timer.stop()
        self._view_timer.stop()
        self._build = None
        self._return_timer.stop()
        self._retry_timer.stop()
        self._retry_due.clear()
        self.rereads.clear()
        return self.checker.stop(timeout)
