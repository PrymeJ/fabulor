"""The change check (review/Plan_261223_change_aware_rescan.md sections 1 and 7): compare each
book's folder with its stored fingerprint, and re-read only the changed ones.

Three parts:
- ``check_folder``: one folder against its stored fingerprint. Pure filesystem work, shared by
  the checker thread and the scanner's Rescan check, so both judge a folder the same way.
- ``FreshnessChecker``: one long-lived Python thread (not the scanner's QThread, so the
  scanner stays free for a failed-open retry or the watcher). It never touches Qt or the
  database: results go into a plain queue that a main-thread timer drains (``drain``). At
  quit, ``stop`` waits at most a second; a thread still stuck on a dead drive is a daemon and
  its queue is never read again, so nothing it finds later reaches Qt.
- ``RereadQueue``: hands changed books to the scanner 20 at a time, each batch its own small
  scan and commit, and only while the scanner has nothing running or queued (Pryme: 500
  retagged books must not become one scan, and a failed-open retry must not wait for them
  all). Qt-free; the app pumps it.
"""
import logging
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass

from .open_check import _reachable
from .scanner import (REREAD_NOW, SHORTENED_MARK, ScannerWorker, fingerprint_unchanged,
                      folder_fingerprint, folder_snapshot, last_change, quiet_in, sig_mark)

logger = logging.getLogger(__name__)

# A changed folder touched this recently, or holding a temporary file, may still be being
# written: it goes to the watcher's re-check instead of an immediate re-read (Pryme).
COPYING_RECENT_S = 60.0
# A Rescan's recently touched folders: two snapshots this far apart. One that held still with
# no temporary file is re-read at once, a folder still changing waits for the watcher
# (Pryme, 2026-12-23: people edit a tag and press Rescan straight away).
RESCAN_SETTLE_S = 2.0
# A folder slower than this is on slow media; if the playing book shares its device, the
# checker then sleeps as long again, so it takes at most half the drive's time.
SLOW_FOLDER_S = 0.020
# Folders in a row that can't be listed before the location's root is checked again.
FAILS_BEFORE_ROOT_CHECK = 3
# A location's reachability is re-checked after this long.
LOCATION_CHECK_S = 60.0


@dataclass
class CheckItem:
    """A book to check: its folder, its location (with the filesystem identity recorded at
    that location's last walk), and its stored fingerprint and shape. Built on the main
    thread from the database (db.get_fingerprint_rows)."""
    path: str
    loc: str
    recorded: object
    stored_sig: object
    stored_shape: object
    tag: object = None


@dataclass
class LocationProbe:
    """Is a location that couldn't be reached back? Answered as ("location", loc, ok, None)."""
    loc: str
    recorded: object


def is_copying(folder, audio_exts, now=None):
    """A temporary file touched within the abandoned limit (folder_snapshot's unfinished), or
    a newest mtime or ctime under COPYING_RECENT_S old. A folder that can't be read counts as
    copying: the watcher's re-check finds out."""
    now = time.time() if now is None else now
    snap = folder_snapshot(folder, audio_exts, now=now)
    if snap is None or snap[2]:
        return True
    changed = last_change(folder)
    return changed is None or now - changed < COPYING_RECENT_S


def settle_recent(paths, audio_exts, wait_s=None, stop=None):
    """(held, moving) for a Rescan's recently touched folders: every folder snapshotted, one
    wait of ``wait_s`` (RESCAN_SETTLE_S) for all of them, then snapshotted again. ``held``:
    the same both times, readable and with no temporary file; the rest are ``moving``.
    None if ``stop`` returned True during the wait."""
    wait_s = RESCAN_SETTLE_S if wait_s is None else wait_s
    first = {p: folder_snapshot(p, audio_exts) for p in paths}
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        if stop is not None and stop():
            return None
        time.sleep(min(0.1, max(0.0, end - time.monotonic())))
    held, moving = [], []
    for p in paths:
        a, b = first[p], folder_snapshot(p, audio_exts)
        ok = a is not None and b is not None and not b[2] and a[1] == b[1]
        (held if ok else moving).append(p)
    return held, moving


def check_folder(path, stored_sig, stored_shape, audio_exts, stop=None, now=None):
    """(kind, data) for one book folder:
    - ("unlistable", None): it can't be listed, or a file vanished while it was read;
    - ("unchanged", shape): the fingerprint is the stored one (marked or not); ``shape`` is
      the folder's, to store if the stored shape differs (a row read before shapes existed);
    - ("shifted", (sig, shape)): the fingerprint differs but the shape is the stored one: the
      file times moved by whole quarter hours (a FAT/exFAT clock shift). The values to store;
    - ("changed", copying): re-read it; ``copying`` (is_copying) sends it to the watcher's
      re-check instead of an immediate re-read.
    """
    fp = folder_fingerprint(path, audio_exts, stop=stop)
    if fp is None or fp[0] is None:
        return "unlistable", None
    sig, shape = fp
    if fingerprint_unchanged(stored_sig, sig):
        if (sig_mark(stored_sig) == SHORTENED_MARK
                and not quiet_in(path, ScannerWorker.UNREADABLE_QUIET_S)):
            return "changed", False     # a shorter file has held still: believe it now
        return "unchanged", shape
    if stored_shape and shape == stored_shape and stored_sig:
        new_sig = sig_mark(stored_sig) + sig
        return "shifted", (new_sig, shape)
    return "changed", is_copying(path, audio_exts, now=now)


class FreshnessChecker:
    """The checker thread. ``submit`` adds work (single checks at the front); ``drain``, on
    the main thread, returns what was found since the last call, as (kind, path, data, tag):
    the kinds of check_folder, plus ("unreachable", loc, None, None) when a location can't be
    reached, ("skipped", path, None, tag) for each of its books left unchecked,
    ("location", loc, ok, None) answering ``probe_locations``, and ("done", None, counts, tag)
    when the last item of a tag is finished.

    ``set_paused`` holds it before the next folder; ``set_playing_dev`` names the playing
    book's device for the slow-drive throttle; ``stop`` cancels and joins for up to 1 s."""

    def __init__(self, audio_exts, check=check_folder, reachable=_reachable,
                 clock=time.monotonic, dev_of=None):
        self._exts = audio_exts
        self._check = check
        self._reachable = reachable
        self._clock = clock
        self._dev_of = dev_of or _st_dev
        self._out = queue.Queue()
        self._work = deque()
        self._probes = deque()          # LocationProbe, answered before the next book
        self._queued = set()
        self._tags = {}                 # tag -> [remaining, counts]
        self._cond = threading.Condition()
        self._cancel = threading.Event()
        self._go = threading.Event()    # set = not paused
        self._go.set()
        self._playing_dev = None
        self._locs = {}                 # loc -> (reachable, checked_at)
        self._fails = {}                # loc -> folders in a row that couldn't be listed
        self._thread = None
        self._stopped = False
        self._checking_s = 0.0          # time spent checking folders (round J: the passes'
                                        # gap counts this, not pauses or throttle waits)

    # --- the main thread ------------------------------------------------------------------

    def submit(self, items, front=False):
        """Queue books to check. A book already waiting isn't queued twice (a single check
        moves it to the front)."""
        if self._stopped:
            return
        with self._cond:
            if front:
                for item in reversed(items):
                    if item.path in self._queued:
                        # Already waiting (in the launch pass): move that item, keeping its
                        # tag, so the pass still counts it.
                        old = next(w for w in self._work if w.path == item.path)
                        self._work.remove(old)
                        self._work.appendleft(old)
                        continue
                    self._work.appendleft(item)
                    self._queued.add(item.path)
                    self._count_tag(item.tag)
            else:
                for item in items:
                    if item.path in self._queued:
                        continue
                    self._work.append(item)
                    self._queued.add(item.path)
                    self._count_tag(item.tag)
            self._cond.notify()
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="fabulor-freshness",
                                            daemon=True)
            self._thread.start()

    def probe_locations(self, probes):
        """Check whether these locations can be reached again, on the thread (a dead mount
        can hang a stat). Not counted in ``pending``: no book is waiting on it."""
        if self._stopped or not probes:
            return
        with self._cond:
            self._probes.extend(probes)
            self._cond.notify()
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="fabulor-freshness",
                                            daemon=True)
            self._thread.start()

    def _count_tag(self, tag):
        if tag is not None:
            self._tags.setdefault(tag, [0, {}])[0] += 1

    def set_paused(self, paused):
        if paused:
            self._go.clear()
        else:
            self._go.set()

    def set_playing_dev(self, dev):
        self._playing_dev = dev

    def checking_time(self):
        """Seconds spent checking folders so far (not paused, not throttled)."""
        return self._checking_s

    def pending(self):
        with self._cond:
            return len(self._work)

    def drain(self):
        out = []
        while True:
            try:
                out.append(self._out.get_nowait())
            except queue.Empty:
                return out

    def stop(self, timeout=1.0):
        """Cancel, wake the thread and join it for up to ``timeout``. Returns True if it
        ended. Either way nothing more is queued or drained: a thread stuck on a dead drive
        finishes its stat into a queue nobody reads."""
        self._stopped = True
        self._cancel.set()
        self._go.set()
        with self._cond:
            self._work.clear()
            self._probes.clear()
            self._cond.notify_all()
        if self._thread is None:
            return True
        self._thread.join(timeout)
        alive = self._thread.is_alive()
        if alive:
            logger.warning(f"[CHECK] still on the drive after {timeout:.1f}s at quit; "
                           f"left behind (a daemon, nothing it finds is read)")
        self._out = queue.Queue()
        return not alive

    # --- the thread -----------------------------------------------------------------------

    def _put(self, kind, path, data, tag):
        if not self._cancel.is_set():
            self._out.put((kind, path, data, tag))

    def _finish_tag(self, tag, kind):
        if tag is None or tag not in self._tags:
            return
        entry = self._tags[tag]
        entry[0] -= 1
        entry[1][kind] = entry[1].get(kind, 0) + 1
        if entry[0] <= 0:
            del self._tags[tag]
            self._put("done", None, entry[1], tag)

    def _next(self):
        with self._cond:
            while not self._work and not self._probes and not self._cancel.is_set():
                self._cond.wait()
            if self._cancel.is_set():
                return None
            if self._probes:
                return self._probes.popleft()
            item = self._work.popleft()
            self._queued.discard(item.path)
            return item

    def _location_ok(self, loc, recorded):
        now = self._clock()
        known = self._locs.get(loc)
        if known is not None and now - known[1] < LOCATION_CHECK_S:
            return known[0]
        ok = bool(self._reachable(loc, recorded))
        self._locs[loc] = (ok, now)
        if not ok:
            self._abandon(loc)
        return ok

    def _abandon(self, loc):
        """Drop the location's waiting books for now: nothing is judged while it's gone."""
        logger.warning(f"[CHECK-UNREACHABLE] {loc!r}: not reachable; its books are not checked")
        with self._cond:
            dropped = [w for w in self._work if w.loc == loc]
            self._work = deque(w for w in self._work if w.loc != loc)
            for w in dropped:
                self._queued.discard(w.path)
        self._put("unreachable", loc, None, None)
        for w in dropped:
            self._put("skipped", w.path, None, w.tag)
            self._finish_tag(w.tag, "skipped")

    def _run(self):
        stop = self._cancel.is_set
        while True:
            item = self._next()
            if item is None:
                return
            while not self._go.wait(0.1):
                if stop():
                    return
            if stop():
                return
            if isinstance(item, LocationProbe):
                ok = bool(self._reachable(item.loc, item.recorded))
                self._locs[item.loc] = (ok, self._clock())
                if ok:
                    self._fails[item.loc] = 0
                self._put("location", item.loc, ok, None)
                continue
            if not self._location_ok(item.loc, item.recorded):
                self._put("skipped", item.path, None, item.tag)
                self._finish_tag(item.tag, "skipped")
                continue
            t0 = self._clock()
            try:
                kind, data = self._check(item.path, item.stored_sig, item.stored_shape,
                                         self._exts, stop=stop)
            except Exception:                       # never let one folder end the thread
                logger.exception(f"[CHECK] {item.path!r}: check raised")
                kind, data = "unlistable", None
            took = self._clock() - t0
            self._checking_s += took
            if stop():
                return
            if kind == "unlistable":
                n = self._fails.get(item.loc, 0) + 1
                self._fails[item.loc] = n
                if n >= FAILS_BEFORE_ROOT_CHECK:
                    self._fails[item.loc] = 0
                    self._locs.pop(item.loc, None)
                    self._location_ok(item.loc, item.recorded)
            else:
                self._fails[item.loc] = 0
            self._put(kind, item.path, data, item.tag)
            self._finish_tag(item.tag, kind)
            if took > SLOW_FOLDER_S and self._playing_dev is not None:
                if self._dev_of(item.loc) == self._playing_dev:
                    self._cancel.wait(took)        # share a slow drive with playback


def _st_dev(path):
    try:
        return os.stat(path).st_dev
    except OSError:
        return None


class RereadQueue:
    """Changed books waiting for a re-read, handed to the scanner in batches of BATCH. A
    batch starts only while the scanner has nothing running or queued, so any other request
    (a failed-open retry, the watcher) runs before the next batch.

    The app calls ``pump`` on a timer, and ``on_result``/``on_finished`` from the scanner's
    small-scan signals. ``on_result`` returns the paths a batch answered, (reread, skipped):
    a skipped book can't be read or has a copy in progress; the change check checks it again.

    A book asked for while its batch runs is read again once that batch has answered it
    (round K): the scanner takes a book's fingerprint before reading its files, so a save
    landing during the read would otherwise leave the book read before the save, and no
    event would come to check it again."""
    BATCH = 20

    def __init__(self, scanner, batch=None):
        self._scanner = scanner
        self._batch = batch or self.BATCH
        self._paths = deque()
        self._waiting = set()
        self._in_flight = set()
        self._again = set()             # in flight, and asked for again meanwhile

    def add(self, paths, front=False):
        self._again.update(p for p in paths if p in self._in_flight)
        new = [p for p in paths if p not in self._waiting and p not in self._in_flight]
        if front:
            for p in reversed(new):
                self._paths.appendleft(p)
        else:
            self._paths.extend(new)
        self._waiting.update(new)

    def __len__(self):
        return len(self._paths) + len(self._in_flight)

    def busy(self):
        return bool(self._paths or self._in_flight)

    def pump(self):
        """Start the next batch if the scanner is idle. Returns the batch, or None."""
        if self._in_flight or not self._paths or self._scanner.has_pending_work():
            return None
        batch = []
        while self._paths and len(batch) < self._batch:
            p = self._paths.popleft()
            self._waiting.discard(p)
            batch.append(p)
        self._in_flight = set(batch)
        logger.warning(f"[CHECK] re-reading {len(batch)} changed book(s); "
                       f"{len(self._paths)} waiting")
        self._scanner.start_small(locations=[], ready={}, wait=False, flag_gone=None,
                                  reread={p: REREAD_NOW for p in batch})
        return batch

    def on_result(self, result):
        reread = [p for p in result.get("reread", []) if p in self._in_flight]
        skipped = [p for p in result.get("reread_skipped", []) if p in self._in_flight]
        self._in_flight -= set(reread) | set(skipped)
        again = [p for p in reread if p in self._again]
        self._again -= set(reread) | set(skipped)
        if again:
            logger.warning(f"[CHECK] {len(again)} book(s) asked for during their re-read: "
                           f"re-reading again")
            self.add(again, front=True)
        return reread, skipped

    def on_finished(self, _processed, cancelled):
        """A batch's scan ended. Books it didn't answer (it was stopped, or failed) go back to
        the front, unless a full scan is about to read everything anyway."""
        if not self._in_flight:
            return
        left, self._in_flight = sorted(self._in_flight), set()
        self._again -= set(left)
        if self._scanner.is_full_scan_running():
            return
        self.add(left, front=True)

    def __contains__(self, path):
        return path in self._waiting or path in self._in_flight

    def discard(self, paths):
        """Drop books that haven't been re-read (a cancelled Rescan). A batch already
        running finishes, but its books aren't put back."""
        paths = set(paths)
        self._paths = deque(p for p in self._paths if p not in paths)
        self._waiting -= paths
        self._in_flight -= paths
        self._again -= paths

    def clear(self):
        self._paths.clear()
        self._waiting.clear()
        self._in_flight.clear()
        self._again.clear()
