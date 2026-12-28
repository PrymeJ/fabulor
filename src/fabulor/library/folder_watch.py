"""The folder watcher (review/Spec_261222_folder_watch.md 5.3): a book copied, renamed, moved
or deleted in a scan location shows up without a Rescan.

Two parts:
- ``WatchCore`` holds every rule and all per-folder state. It has no Qt and no disk access
  of its own: the clock, the watch calls, the disk work and the scanner are passed in, so
  the unit tests drive it with a fake clock and fake snapshots (tests/test_folder_watch.py).
- ``FolderWatcher`` is the Qt shell: a QFileSystemWatcher, one single-shot timer rearmed to
  the core's next due time, and QThreadPool tasks for the disk work (a stat on a dead FUSE
  mount can hang, so never on the main thread). Nothing here opens the database: database
  work stays in the scanner's small scans, and the list of missing books comes from a
  function the app passes in, run on a pool thread.

What is watched: the locations' roots (and their parents), folders being copied in, and the
folder of every book flagged missing that still exists (sync_missing). A root's listing says
nothing about the last kind: on a FUSE drive .fuse_hidden files keep a deleted book's folder in
place, so files copied back into it change only the folder itself.

Connected in app.py (MainWindow._start_folder_watch): started held before the launch scan,
released when it ends, stopped at quit.
"""
import hashlib
import logging
import os
from dataclasses import dataclass, field

from . import relink
from .scanner import ABANDONED_TEMP_S, NO_AUDIO_LIMIT_S, folder_snapshot, last_change

logger = logging.getLogger(__name__)

DEBOUNCE_S = 1.0             # root events, shared by all roots (a move between locations)
SNAPSHOT_FAST_S = 5.0        # a folder being copied, its first minute
SNAPSHOT_SLOW_S = 10.0       # ... after that, while it keeps changing
FAST_PHASE_S = 60.0
CONFIRM_S = 5.0              # a folder event moves its next snapshot this close
IDLE_POLL_S = 30.0           # empty and pending folders, and the re-check
EMPTY_LIMIT_S = NO_AUDIO_LIMIT_S    # an empty folder (Dolphin's "New Folder"), or a flagged
                             # book's folder still without audio, is dropped after this
PENDING_LIMIT_S = 3600.0     # a pending book, counted from its folder's last change
UNREADABLE_RETRY_S = ABANDONED_TEMP_S   # scanner.UNREADABLE_QUIET_S: try a pending book again
RETRY_MARGIN_S = 1.0
RECHECK_S = 600.0            # the re-check window, restarted whenever the folder changes
FLAG_AFTER_S = 30.0          # a gone row is flagged once it has been gone this long
EXISTENCE_S = 10.0           # while a location is absent
ROOT_CHECK_S = 60.0          # every root's device and inode, all the time (item 8)
LOST_CHECK_S = 1.0           # while a request is unanswered: is the scanner still on it?

# folder_snapshot of a folder with no entries at all.
EMPTY_SNAPSHOT = hashlib.sha1(b"").hexdigest()


@dataclass
class _Track:
    """An unknown folder, or a flagged book's, still empty or being written."""
    path: str
    loc: str
    snap: object = None
    has_audio: bool = False
    unfinished: bool = True
    changed: float = 0.0          # the folder's last change (newest mtime/ctime), else when seen
    since: float = 0.0            # when tracking began
    next_due: float = 0.0
    state: str = "copying"        # copying | awaiting (a scan was asked to insert it) | pending
    retry_at: object = None       # a pending book's one retry, at its 10-minute mark
    aged: bool = False            # ``changed`` has come from the disk at least once
    retried: bool = False         # the 10-minute retry was made since the folder last changed
    returning: bool = False       # a flagged book's folder: known to be a book, audio or not


@dataclass
class _Recheck:
    """A book inserted recently (correction 3): re-read if its folder changes and settles."""
    path: str
    deadline: float
    next_due: float
    last: object = None
    dirty: bool = False


@dataclass
class _Root:
    loc: str
    ident: object = None          # (st_dev, st_ino) recorded when its watch was added
    absent: bool = False


@dataclass
class _Scheduled:
    debounce_at: object = None
    fired: set = field(default_factory=set)


class WatchCore:
    """Every rule of the watcher. Callers:
    - ``backend``: ``addPath(path) -> bool``, ``removePath(path)`` (QFileSystemWatcher).
    - ``fs``: ``snapshot(path)`` -> (has_audio, snapshot, unfinished, age) or None if it
      doesn't list, ``age`` being the seconds since the folder's last change (newest mtime or
      ctime of it and its entries; None if unknown: an age, so the core's clock can be
      monotonic); ``ident(path)`` -> (st_dev, st_ino) or None if it doesn't list. Both
      run inside ``run_async``.
    - ``run_async(fn, callback)``: fn on a pool thread, callback(result) on this thread.
    - ``scanner``: ``start_small(locations, ready, wait, flag_gone, reread)``.
    - ``reread(paths)``: told which known books it asked the scanner to re-read (their
      folder changed and settled within the re-check window).
    - ``clock()``: seconds (monotonic).
    - ``missing()``: the paths of every book flagged missing. Runs inside ``run_async``.
    """

    def __init__(self, backend, fs, run_async, scanner, clock, reread=None, missing=None):
        self._backend, self._fs, self._run_async = backend, fs, run_async
        self._scanner, self._clock = scanner, clock
        self._reread = reread or (lambda paths: None)
        self._roots = {}          # loc -> _Root
        self._parents = {}        # parent -> set of locs
        self._tracks = {}         # path -> _Track
        self._rechecks = {}       # path -> _Recheck
        self._gone = {}           # path -> when first reported gone and unflagged
        self._flag_sent = {}      # path -> when a flag_gone=True request was made for it
        self._reread_sent = {}    # path -> snapshot a re-read was asked for, until answered
        self._lost_check_at = None
        self._sched = _Scheduled()
        self._held = False
        self._running = False
        self._snapshot_busy = False
        self._ident_busy = False
        self._ident_wanted = set()
        self._root_check_at = None
        self._existence_at = None
        self._missing_paths = missing
        self._missing = {}            # a missing book's watched folder -> its (st_dev, st_ino)
        self._missing_stale = set()   # had an event: its watch may have ended, so add it again
        self._missing_busy = False
        self._missing_again = False
        self._missing_at = None       # the list couldn't be read: when to try again

    # --- watches --------------------------------------------------------------------------

    def _watch(self, path):
        """Every addPath is preceded by removePath for the same path: a renamed and
        recreated folder leaves Qt holding a dead watch whose addPath returns False (4.3)."""
        self._backend.removePath(path)
        return bool(self._backend.addPath(path))

    def _unwatch(self, path):
        self._backend.removePath(path)

    # --- locations ------------------------------------------------------------------------

    def start(self, locations, held=True):
        """Watch the roots, before the launch scan lists them (correction 2). Their events
        are held until ``release()``, then handled as one debounced scan."""
        self._running = True
        self._held = held
        for loc in locations:
            self.add_location(loc, scan=False)
        self._root_check_at = self._clock() + ROOT_CHECK_S

    def release(self):
        """The launch scan has ended: held root events become one debounced scan."""
        self._held = False
        if self._sched.fired:
            self._sched.debounce_at = self._clock() + DEBOUNCE_S

    def add_location(self, loc, scan=True):
        """A location added in Settings (right after add_scan_location), or at start."""
        if loc in self._roots:
            return
        root = self._roots[loc] = _Root(loc)
        parent = os.path.dirname(os.path.normpath(loc))
        if parent and parent != loc:
            if parent not in self._parents:
                self._watch(parent)
                self._parents[parent] = set()
            self._parents[parent].add(loc)
        if self._watch(loc):
            self._want_ident([loc])
        else:
            self._set_absent(root)
        if scan and not root.absent:
            self._scan([loc])
        self.sync_missing()

    def remove_location(self, loc):
        root = self._roots.pop(loc, None)
        if root is None:
            return
        self._unwatch(loc)
        self._forget_missing(loc)
        for parent, locs in list(self._parents.items()):
            locs.discard(loc)
            if not locs:
                self._unwatch(parent)
                del self._parents[parent]
        for path in [p for p in self._tracks if relink.is_under(p, loc)]:
            self._drop(path, "location removed")
        for path in [p for p in self._rechecks if relink.is_under(p, loc)]:
            del self._rechecks[path]
        for gone in (self._gone, self._flag_sent, self._reread_sent):
            for path in [p for p in gone if relink.is_under(p, loc)]:
                del gone[path]
        self._sched.fired.discard(loc)

    def stop(self):
        """At quit: every watch removed, nothing more scheduled."""
        self._running = False
        for path in set(self._tracks) | set(self._missing):
            self._unwatch(path)
        self._missing.clear()
        self._missing_stale.clear()
        self._missing_at = None
        for loc in self._roots:
            self._unwatch(loc)
        for parent in self._parents:
            self._unwatch(parent)
        self._tracks.clear()
        self._rechecks.clear()
        self._gone.clear()
        self._flag_sent.clear()
        self._reread_sent.clear()
        self._lost_check_at = None
        self._roots.clear()
        self._parents.clear()
        self._sched = _Scheduled()

    def _set_absent(self, root):
        """A root that doesn't list: its watch goes, its books are left alone (the scanner
        never flags under an unreachable location), and the existence check starts."""
        self._unwatch(root.loc)
        if not root.absent:
            logger.warning(f"[WATCH] location {root.loc!r} doesn't list; checking every "
                           f"{EXISTENCE_S:.0f}s")
        root.absent = True
        root.ident = None
        self._forget_missing(root.loc)
        self._sched.fired.discard(root.loc)
        if self._existence_at is None:
            self._existence_at = self._clock() + EXISTENCE_S

    def _loc_of(self, path):
        for loc in self._roots:
            if relink.is_under(path, loc):
                return loc
        return None

    # --- missing books --------------------------------------------------------------------

    def sync_missing(self):
        """Watch the folder of every missing book that still exists, and stop watching the
        others. Asked for after anything that can flag or unflag a book: every scan, a failed
        open, a location added, and the start. No time limit. An event there brings a small
        scan of its location (on_directory_changed), which decides as for any flagged book:
        without audio in its folder it stays missing."""
        if not self._running or self._missing_paths is None:
            return
        if self._missing_busy:
            self._missing_again = True
            return
        self._missing_busy, self._missing_at = True, None
        listed, fs = self._missing_paths, self._fs
        locs = [loc for loc, root in self._roots.items() if not root.absent]
        stale, self._missing_stale = self._missing_stale, set()

        def look():
            idents = {p: fs.ident(p) for p in listed()
                      if any(relink.is_under(p, loc) for loc in locs)}
            return {"idents": {p: i for p, i in idents.items() if i is not None}}
        self._run_async(look, lambda found: self._on_missing(found, stale))

    def _on_missing(self, found, stale):
        self._missing_busy = False
        if not self._running:
            return
        idents = found.get("idents")
        if idents is None:                      # the database was busy, say
            self._missing_stale |= stale
            self._missing_at = self._clock() + EXISTENCE_S
            return
        for path in [p for p in self._missing if p not in idents]:
            del self._missing[path]             # back in the library, or its folder is gone
            if path not in self._tracks:
                self._unwatch(path)
        added = 0
        for path, ident in idents.items():
            if self._missing.get(path) == ident and path not in stale:
                continue
            loc = self._loc_of(path)
            if loc is None or self._roots[loc].absent:
                continue
            added += path not in self._missing
            if self._watch(path):
                self._missing[path] = ident
            else:
                self._missing.pop(path, None)
                logger.warning(f"[WATCH] can't watch the missing book's folder {path!r}")
        if added:
            logger.warning(f"[WATCH] {added} missing book folder(s) still exist; watching "
                           f"{len(self._missing)}")
        if self._missing_again:
            self._missing_again = False
            self.sync_missing()

    def _forget_missing(self, loc):
        """``loc`` went away or was remounted: the watches under it are dead. The next
        sync_missing (its scan, once it lists) adds them again."""
        for path in [p for p in self._missing if relink.is_under(p, loc)]:
            del self._missing[path]
            if path not in self._tracks:
                self._unwatch(path)

    # --- events ---------------------------------------------------------------------------

    def on_directory_changed(self, path):
        """An event is checked against a listing, never trusted for its path: a watch
        follows its folder through a rename (probe, 5.3)."""
        if not self._running:
            return
        now = self._clock()
        root = self._roots.get(path)
        if root is not None and not root.absent:
            self._sched.fired.add(path)
            if not self._held:
                self._sched.debounce_at = now + DEBOUNCE_S
            return
        if path in self._parents:
            self._want_ident(sorted(self._parents[path]))     # the roots' existence only
            return
        if path in self._missing:
            self._missing_stale.add(path)
        track = self._tracks.get(path)
        if track is not None:
            if track.state != "awaiting":
                track.next_due = min(track.next_due, now + CONFIRM_S)
        elif path in self._missing:
            # A missing book's folder changed: a small scan of its location, like a change
            # to the location's root.
            self._sched.fired.add(self._loc_of(path))
            if not self._held:
                self._sched.debounce_at = now + DEBOUNCE_S

    def on_scan_result(self, result):
        """A small scan's report (ScannerWorker.result)."""
        if not self._running:
            return
        now = self._clock()
        mentioned = set()
        for _book_id, old, new in result.get("relinked", []):
            self._gone.pop(old, None)
            self._flag_sent.pop(old, None)
            mentioned.add(new)
            if new in self._tracks:
                self._drop(new, "relinked")
        for path in result.get("inserted", []):
            mentioned.add(path)
            if path in self._tracks:
                self._drop(path, "inserted")
        # A re-read folder the watcher saw arrive (a flagged book coming back as a copy) is
        # newly added to the disk, like an inserted one; a tag edit's re-read never is.
        arrived = [p for p in result.get("reread", []) if p in self._tracks]
        for path in result.get("reread", []) + result.get("unflagged", []):
            mentioned.add(path)
            if path in self._tracks:
                self._drop(path, "re-read" if path in result.get("reread", []) else "unflagged")
        # Only newly added books get the re-check window (Pryme, 2026-12-24), as protection
        # against a copy read before its last files arrived: inserted ones, and a flagged
        # book coming back (Pryme, 2026-12-23). A re-read of a known folder (a tag edit, a
        # changed book) doesn't start it; the change check keeps what is visible current.
        self.start_rechecks(result.get("inserted", []) + arrived,
                            result.get("read_snapshots"))
        # A re-read asked for and answered: done, or skipped because the folder changed again
        # (asked again once it holds still).
        asked = set() if result.get("request") is None else set(
            result["request"].get("reread", []))
        for path in asked | set(result.get("reread", [])):
            self._reread_sent.pop(path, None)
        for path in result.get("reread_skipped", []):
            r = self._rechecks.get(path)
            if r is not None:
                r.dirty, r.next_due = True, now + CONFIRM_S
        for path in result.get("held", []):
            mentioned.add(path)
            if path in self._tracks:
                self._drop(path, "held back (another drive's copy still exists)")
        for path in result.get("pending", []):
            mentioned.add(path)
            self._set_pending(path, now)
        snapshots = result.get("snapshots", {})
        for path in result.get("unsettled", []):
            mentioned.add(path)
            self._track(path, snapshots.get(path), now)
        for path in result.get("returning", []):
            if path in self._tracks:
                self._tracks[path].returning = True
        request = result.get("request")
        for path in result.get("flagged", []):
            self._gone.pop(path, None)
            self._flag_sent.pop(path, None)
        if request is not None and request.get("flag_gone") is True:
            # That request has run: what it didn't flag isn't gone any more.
            for path in list(self._flag_sent):
                loc = self._loc_of(path)
                if request["locations"] is None or loc in request["locations"]:
                    del self._flag_sent[path]
        for path in result.get("gone_unflagged", []):
            if path not in self._flag_sent:
                self._gone.setdefault(path, now)
        answered = None if request is None else set(request.get("ready", []))
        for path, track in self._tracks.items():
            if (track.state == "awaiting" and path not in mentioned
                    and (answered is None or path in answered)):
                track.state = "copying"         # the scan stopped, or its location went
                track.next_due = now + CONFIRM_S
        self.sync_missing()

    def on_scan_failed(self, *_args):
        """A small scan failed: it sends no result, so its requests are made again."""
        if self._running:
            self._retry_unanswered("the scan failed")
            self.sync_missing()

    def _outstanding(self):
        return bool(self._flag_sent) or bool(self._reread_sent) or any(
            t.state == "awaiting" for t in self._tracks.values())

    def _arm_lost_check(self):
        if self._lost_check_at is None and self._outstanding():
            self._lost_check_at = self._clock() + LOST_CHECK_S

    def _retry_unanswered(self, why):
        """Every request still waiting for an answer is made again: awaiting folders go back
        to copying (their next snapshot asks again), and gone rows waiting for a flag are due
        at once."""
        now = self._clock()
        n = 0
        for track in self._tracks.values():
            if track.state == "awaiting":
                track.state, track.next_due = "copying", now
                n += 1
        for path in self._flag_sent:
            self._gone[path] = now - FLAG_AFTER_S
        n += len(self._flag_sent)
        self._flag_sent.clear()
        for path in self._reread_sent:
            r = self._rechecks.get(path)
            if r is not None:
                r.dirty, r.next_due = True, now
        n += len(self._reread_sent)
        self._reread_sent.clear()
        self._lost_check_at = None
        if n:
            logger.warning(f"[WATCH] {n} request(s) unanswered ({why}); asking again")

    def start_rechecks(self, paths, snapshots=None):
        """Books just inserted by any scan (correction 3): re-checked for RECHECK_S,
        restarted whenever the folder changes. ``snapshots`` {path: snapshot taken before
        the scan read its files} is the baseline: a folder read half-copied that finished
        before the scan reported it differs from it at once, so it is re-read (Pryme,
        2026-12-23: a baseline taken after the report would be the finished folder)."""
        now = self._clock()
        snapshots = snapshots or {}
        for path in paths:
            r = self._rechecks.get(path)
            if r is None:
                self._rechecks[path] = _Recheck(path, deadline=now + RECHECK_S, next_due=now,
                                                last=snapshots.get(path))
            else:
                r.deadline = now + RECHECK_S
                if snapshots.get(path) is not None:
                    r.last, r.next_due = snapshots[path], now

    # --- tracked folders ------------------------------------------------------------------

    def _track(self, path, snap, now):
        loc = self._loc_of(path)
        if loc is None:
            return
        track = self._tracks.get(path)
        if track is None:
            self._tracks[path] = _Track(path, loc, snap=snap, changed=now, since=now,
                                        next_due=now + SNAPSHOT_FAST_S)
            self._watch(path)       # early notice of a new file; the snapshots decide
            return
        if track.state != "copying":
            track.state = "copying"
            track.retry_at, track.retried = None, False
        if snap is not None:
            track.snap = snap
        track.next_due = min(track.next_due, now + SNAPSHOT_FAST_S)

    def _set_pending(self, path, now):
        """Settled, but its audio couldn't be read or has no length. Tried again when the
        folder changes, and once at the 10-minute mark from its last change (a finished book
        with one bad file goes in then: scanner UNREADABLE_QUIET_S), for up to an hour."""
        if path not in self._tracks:
            self._track(path, None, now)
        track = self._tracks.get(path)
        if track is None:
            return
        track.state = "pending"
        track.retry_at = (None if track.retried
                          else track.changed + UNREADABLE_RETRY_S + RETRY_MARGIN_S)
        # Not yet read from the disk: its last change (so its retry time) comes from its
        # first snapshot, taken now.
        track.next_due = now + IDLE_POLL_S if track.aged else now

    def _drop(self, path, why):
        self._tracks.pop(path, None)
        if path not in self._missing:           # a missing book's folder stays watched
            self._unwatch(path)
        logger.warning(f"[WATCH] stopped tracking {path!r}: {why}")

    def _interval(self, track, now):
        if track.state == "pending" or (track.snap == EMPTY_SNAPSHOT):
            return IDLE_POLL_S
        return SNAPSHOT_FAST_S if now - track.since < FAST_PHASE_S else SNAPSHOT_SLOW_S

    def _on_track_snapshot(self, track, state, now, ready):
        if state is None:
            self._drop(track.path, "no longer lists")       # gone, or renamed away
            return
        has_audio, snap, unfinished, age = state
        if track.snap is None and track.state == "pending":
            track.snap = snap                   # its first snapshot is a baseline, not a change
        same = snap == track.snap
        if age is not None:
            # From the folder's last change, not from when tracking began (correction 5).
            track.changed = now - age if not track.aged else max(track.changed, now - age)
            track.aged = True
        elif not same:
            track.changed = now
        track.has_audio, track.unfinished = has_audio, unfinished
        if track.state == "pending" and track.retry_at is not None:
            track.retry_at = track.changed + UNREADABLE_RETRY_S + RETRY_MARGIN_S
        if not same:
            track.snap = snap
            if track.state == "pending":
                track.state, track.retry_at = "copying", None    # it changed: try again
                track.retried = False
            track.next_due = now + self._interval(track, now)
            return
        if track.state == "pending":
            if now - track.changed > PENDING_LIMIT_S:
                self._drop(track.path, "audio still unreadable an hour after its last change")
                return
            if track.retry_at is not None and now >= track.retry_at:
                track.retry_at, track.retried = None, True
                ready[track.path] = snap
                return
            track.next_due = now + IDLE_POLL_S
            if track.retry_at is not None:
                track.next_due = min(track.next_due, track.retry_at)
            return
        if has_audio and not unfinished:
            ready[track.path] = snap                         # two snapshots the same
            return
        # A returning book isn't judged "not a book" while only its cover has arrived.
        if snap == EMPTY_SNAPSHOT or (track.returning and not has_audio and not unfinished):
            if now - track.changed > EMPTY_LIMIT_S:
                self._drop(track.path, "still empty" if snap == EMPTY_SNAPSHOT
                           else "a missing book's folder, still without audio")
                return
        elif not has_audio and not unfinished:
            self._drop(track.path, "unchanged, no audio: not a book")
            return
        track.next_due = now + self._interval(track, now)

    def _on_recheck_snapshot(self, r, state, now, reread):
        if state is None:
            self._rechecks.pop(r.path, None)
            return
        has_audio, snap, unfinished, _age = state
        if r.last is None:
            r.last = snap
            r.next_due = now + (CONFIRM_S if r.dirty else IDLE_POLL_S)
            return
        if snap != r.last:
            r.last, r.dirty = snap, True
            r.deadline = now + RECHECK_S
            r.next_due = now + CONFIRM_S
            return
        if r.dirty and has_audio and not unfinished:
            r.dirty = False
            r.deadline = now + RECHECK_S
            reread.append(r.path)
        r.next_due = now + (CONFIRM_S if r.dirty else IDLE_POLL_S)

    # --- the clock ------------------------------------------------------------------------

    def next_wakeup(self):
        """The earliest time something is due, or None."""
        if not self._running:
            return None
        times = [self._sched.debounce_at, self._root_check_at, self._existence_at,
                 self._lost_check_at, self._missing_at]
        if not self._snapshot_busy:
            times += [t.next_due for t in self._tracks.values() if t.state != "awaiting"]
            times += [t.retry_at for t in self._tracks.values()
                      if t.state == "pending" and t.retry_at is not None]
            times += [r.next_due for r in self._rechecks.values()]
        times += [r.deadline for r in self._rechecks.values() if not r.dirty]
        if self._gone:
            times.append(min(self._gone.values()) + FLAG_AFTER_S)
        times = [t for t in times if t is not None]
        return min(times) if times else None

    def tick(self):
        """Do whatever is due."""
        if not self._running:
            return
        now = self._clock()
        if self._sched.debounce_at is not None and now >= self._sched.debounce_at:
            self._sched.debounce_at = None
            fired, self._sched.fired = sorted(self._sched.fired), set()
            if fired:
                self._scan(fired)
        if self._gone:
            due = [p for p, t in self._gone.items() if now - t >= FLAG_AFTER_S]
            if due:
                for p in due:
                    del self._gone[p]
                    self._flag_sent[p] = now
                locs = sorted({loc for loc in map(self._loc_of, due) if loc is not None})
                if locs:
                    logger.warning(f"[WATCH] {len(due)} book(s) gone for "
                                   f"{FLAG_AFTER_S:.0f}s; asking to flag them")
                    self._scanner.start_small(locations=locs, ready={}, wait=False,
                                              flag_gone=True)
                    self._arm_lost_check()
        for path, r in list(self._rechecks.items()):
            if not r.dirty and now >= r.deadline:
                del self._rechecks[path]
        if self._lost_check_at is not None and now >= self._lost_check_at:
            self._lost_check_at = None
            pending = getattr(self._scanner, "has_pending_work", None)
            if self._outstanding() and pending is not None and not pending():
                # Nothing running or queued, and no answer: the request was lost (stop()
                # clears the queue, Pryme 2026-12-23).
                self._retry_unanswered("no scan running or queued")
            self._arm_lost_check()
        if self._root_check_at is not None and now >= self._root_check_at:
            self._root_check_at = now + ROOT_CHECK_S
            self._want_ident([loc for loc, root in self._roots.items() if not root.absent])
        if self._existence_at is not None and now >= self._existence_at:
            absent = [loc for loc, root in self._roots.items() if root.absent]
            self._existence_at = now + EXISTENCE_S if absent else None
            self._want_ident(absent)
        if self._missing_at is not None and now >= self._missing_at:
            self.sync_missing()
        self._start_snapshots(now)

    def _scan(self, locations):
        """The watcher's small scans don't wait: ready folders go in, the rest come back as
        unsettled (5.3). flag_gone=None: the scanner holds gone rows while folders settle."""
        self._scanner.start_small(locations=list(locations), ready={}, wait=False,
                                  flag_gone=None)

    # --- disk work ------------------------------------------------------------------------

    def _start_snapshots(self, now):
        """One task for every due folder in turn, so 50 folders don't put 50 tasks in the
        pool. Snapshots stat files only."""
        if self._snapshot_busy:
            return
        tracks = [t.path for t in self._tracks.values()
                  if t.state != "awaiting" and (now >= t.next_due or (
                      t.state == "pending" and t.retry_at is not None and now >= t.retry_at))]
        rechecks = [r.path for r in self._rechecks.values() if now >= r.next_due]
        paths = sorted(set(tracks) | set(rechecks))
        if not paths:
            return
        self._snapshot_busy = True
        fs = self._fs
        self._run_async(lambda: {p: fs.snapshot(p) for p in paths},
                        lambda states: self._on_snapshots(states, set(tracks), set(rechecks)))

    def _on_snapshots(self, states, tracks, rechecks):
        self._snapshot_busy = False
        if not self._running:
            return
        now = self._clock()
        ready, reread = {}, []
        for path in sorted(tracks):
            track = self._tracks.get(path)
            if track is not None and track.state != "awaiting":
                self._on_track_snapshot(track, states.get(path), now, ready)
        for path in sorted(rechecks):
            r = self._rechecks.get(path)
            if r is not None:
                self._on_recheck_snapshot(r, states.get(path), now, reread)
        if ready:
            for path in ready:
                self._tracks[path].state = "awaiting"
            locs = sorted({self._tracks[p].loc for p in ready})
            logger.warning(f"[WATCH] {len(ready)} folder(s) settled; asking to insert them")
            self._scanner.start_small(locations=locs, ready=ready, wait=False, flag_gone=None)
            self._arm_lost_check()
        if reread:
            logger.warning(f"[WATCH] {len(reread)} recently added book(s) changed; re-reading")
            snaps = {p: self._rechecks[p].last for p in sorted(reread)}
            self._reread_sent.update(snaps)
            self._scanner.start_small(locations=[], ready={}, wait=False, flag_gone=None,
                                      reread=snaps)
            self._arm_lost_check()
            self._reread(sorted(reread))

    def _want_ident(self, locs):
        """Each root's device and inode (and whether it lists), on a pool thread."""
        self._ident_wanted |= set(locs)
        if self._ident_busy or not self._ident_wanted:
            return
        self._ident_busy = True
        wanted, self._ident_wanted = sorted(self._ident_wanted), set()
        fs = self._fs
        self._run_async(lambda: {loc: fs.ident(loc) for loc in wanted}, self._on_idents)

    def _on_idents(self, idents):
        self._ident_busy = False
        if not self._running:
            return
        rescan = []
        for loc, ident in idents.items():
            root = self._roots.get(loc)
            if root is None:
                continue
            if ident is None:
                if not root.absent:
                    self._set_absent(root)
                continue
            if root.absent:
                # Back: watched again, then a small scan of that location.
                if self._watch(loc):
                    logger.warning(f"[WATCH] location {loc!r} lists again")
                    root.absent, root.ident = False, ident
                    rescan.append(loc)
                continue
            if root.ident is None:
                root.ident = ident
            elif root.ident != ident:
                # A remount, or the root renamed and recreated: its watch is dead.
                logger.warning(f"[WATCH] location {loc!r} changed device or inode; "
                               f"watching it again")
                self._watch(loc)
                self._forget_missing(loc)
                root.ident = ident
                rescan.append(loc)
        if not any(root.absent for root in self._roots.values()):
            self._existence_at = None
        if rescan:
            self._scan(sorted(rescan))
        if self._ident_wanted:
            self._want_ident([])


class DiskAccess:
    """The disk work WatchCore asks for, run on pool threads."""

    def __init__(self, audio_exts):
        self._audio_exts = audio_exts

    def snapshot(self, path):
        import time
        snap = folder_snapshot(path, self._audio_exts)
        if snap is None:
            return None
        changed = last_change(path)
        return (*snap, None if changed is None else max(0.0, time.time() - changed))

    @staticmethod
    def ident(path):
        try:
            st = os.stat(path)
            with os.scandir(path) as it:
                next(it, None)
        except OSError:
            return None
        return st.st_dev, st.st_ino


try:
    from PySide6.QtCore import QFileSystemWatcher, QObject, QRunnable, QThreadPool, QTimer, Signal
except ImportError:      # pragma: no cover - the app always has PySide6
    QObject = object


class _Relay(QObject):
    done = Signal(object, object)       # callback, result


class _Task(QRunnable):
    def __init__(self, fn, callback, relay):
        super().__init__()
        self._fn, self._callback, self._relay = fn, callback, relay

    def run(self):
        try:
            result = self._fn()
        except Exception:
            logger.exception("[WATCH] disk task failed")
            result = None
        self._relay.done.emit(self._callback, result)


class FolderWatcher(QObject):
    """The Qt shell around WatchCore. ``reread_requested`` carries known books whose folder
    changed and settled within their re-check window, after the scanner was asked to
    re-read them.

    Give it a parent, or delete it on the main thread: it sits in a reference cycle (the
    core holds its signal), so Python's collector would delete it later on any thread, and
    its QFileSystemWatcher's socket notifier deleted off the main thread crashes the main
    loop (a test's core dump, 2026-12-23)."""

    reread_requested = Signal(list)

    def __init__(self, scanner, audio_exts, clock=None, parent=None, missing=None):
        super().__init__(parent)
        import time
        self._qt_watch = QFileSystemWatcher(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timer)
        self._relay = _Relay()
        self._relay.done.connect(self._on_done)
        self._clock = clock or time.monotonic
        self.core = WatchCore(self._qt_watch, DiskAccess(audio_exts), self._run_async,
                              scanner, self._clock, reread=self.reread_requested.emit,
                              missing=missing)
        self._qt_watch.directoryChanged.connect(self._on_directory_changed)

    def _run_async(self, fn, callback):
        QThreadPool.globalInstance().start(_Task(fn, callback, self._relay))

    def _on_done(self, callback, result):
        callback(result if result is not None else {})
        self._rearm()

    def _on_directory_changed(self, path):
        self.core.on_directory_changed(path)
        self._rearm()

    def _on_timer(self):
        self.core.tick()
        self._rearm()

    def _rearm(self):
        due = self.core.next_wakeup()
        if due is None:
            self._timer.stop()
            return
        self._timer.start(max(0, int((due - self._clock()) * 1000)))

    # The core's public calls, each followed by a rearm.

    def start(self, locations, held=True):
        self.core.start(locations, held)
        self._rearm()

    def release(self):
        self.core.release()
        self._rearm()

    def add_location(self, loc, scan=True):
        self.core.add_location(loc, scan)
        self._rearm()

    def remove_location(self, loc):
        self.core.remove_location(loc)
        self._rearm()

    def on_scan_result(self, result):
        self.core.on_scan_result(result)
        self._rearm()

    def start_rechecks(self, paths, snapshots=None):
        self.core.start_rechecks(paths, snapshots)
        self._rearm()

    def on_inserted_books(self, inserted):
        """A full scan's inserted books, {path: snapshot before its files were read}."""
        self.core.start_rechecks(list(inserted), inserted)
        self._rearm()

    def sync_missing(self):
        self.core.sync_missing()
        self._rearm()

    def on_scan_failed(self, *args):
        self.core.on_scan_failed(*args)
        self._rearm()

    def stop(self):
        self._timer.stop()
        self.core.stop()
