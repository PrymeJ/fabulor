"""The book-folder watch (round J): a changed book is re-read within seconds, whatever is on
screen and however large the library.

Every book folder is watched for a file written and closed, moved in or out, or deleted. An
event only means "check this folder": the folder goes to ChangeCheck.check_books(), so the
fingerprint, the settle, locks and notices work as for any check. Hidden and temp names are
ignored (an editor's or Fabricator's temp file; its rename over the real file is reported
under the real name), and a burst of events for one folder becomes one check, GROUP_S after
its last event.

Two parts:
- a backend, the platform's watch API behind four calls (add, remove, wait, wake): Linux
  has InotifyBackend (inotify through ctypes); make_backend() returns None elsewhere, and
  the passes alone keep books up to date there until a backend is written;
- BookWatcher, one thread that keeps the set of watches equal to the library's book folders
  (resync(), asked for after anything that can change it) and reports changed folders on
  the main thread.

A queue overflow, or watches refused by the system (the per-user limit, say), are logged and
reported with ``lost``: the app checks every book once (ChangeCheck.check_all), since events
may be missing. A folder that isn't there (a drive gone) is simply not watched; the next
resync, after the drive is back and scanned, watches it again.

Probed on Pryme's machine (2026-12-25, NTFS over FUSE on /mnt/DriveD): a temp file renamed
over the book's file, an in-place mutagen save, a cover rewritten in place or renamed over,
Fabricator's save sequence (ffmpeg to ``._fab_tmp_*``, renamed over), a deleted file and a
10 s write (one event, at its end) were all reported, within 0.12 s.
"""
import ctypes
import ctypes.util
import errno
import logging
import os
import select
import struct
import sys
import threading
import time

from PySide6.QtCore import QObject, Signal

logger = logging.getLogger(__name__)

GROUP_S = 0.3            # one check per folder, this long after its last event
ADD_SLICE = 50           # watches added between looks at the pause flag

# Names that are never a book's own file: hidden (dot) names, which covers Fabricator's
# "._fab_tmp_*", mutagen-free editors' ".name.tmp" and FUSE's ".fuse_hidden*", and the
# usual temp and partial-download endings.
_TEMP_ENDINGS = (".tmp", ".temp", ".part", ".partial", ".crdownload", ".download", ".swp",
                 ".swx", "~", ".kate-swp")


def is_ignored_name(name):
    """A hidden or temp name: its events never start a check."""
    if not name or name.startswith((".", "~")):
        return True
    return name.lower().endswith(_TEMP_ENDINGS)


class WatchBackend:
    """A platform's folder watch. ``wait`` returns a list of (folder, name, kind) with kind
    one of "change" (a file in ``folder`` was written, moved or deleted), "gone" (the watch
    on ``folder`` ended: it was moved, deleted or unmounted) or "overflow" (events were lost;
    folder None). All calls but ``wake`` are made from the watcher's thread."""

    def add(self, folder):
        """Watch ``folder``. None when watched, else (errno, refused): ``refused`` is True
        when the system turned it down (a limit, a permission), False when it isn't there."""
        raise NotImplementedError

    def remove(self, folder):
        raise NotImplementedError

    def wait(self, timeout):
        """Block until events arrive, ``wake`` is called, or ``timeout`` seconds pass
        (None: no limit). Returns the events."""
        raise NotImplementedError

    def wake(self):
        """From any thread: make ``wait`` return now."""
        raise NotImplementedError

    def close(self):
        raise NotImplementedError


class InotifyBackend(WatchBackend):
    IN_MODIFY = 0x002                # not watched: CLOSE_WRITE marks a finished write
    IN_CLOSE_WRITE = 0x008
    IN_MOVED_FROM = 0x040
    IN_MOVED_TO = 0x080
    IN_DELETE = 0x200
    IN_DELETE_SELF = 0x400
    IN_MOVE_SELF = 0x800
    IN_UNMOUNT = 0x2000
    IN_Q_OVERFLOW = 0x4000
    IN_IGNORED = 0x8000
    IN_ONLYDIR = 0x01000000
    MASK = (IN_CLOSE_WRITE | IN_MOVED_FROM | IN_MOVED_TO | IN_DELETE | IN_DELETE_SELF
            | IN_MOVE_SELF | IN_ONLYDIR)
    _HEADER = struct.Struct("iIII")

    def __init__(self):
        self._libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6", use_errno=True)
        self._libc.inotify_add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
        self._libc.inotify_rm_watch.argtypes = [ctypes.c_int, ctypes.c_int]
        fd = self._libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        if fd < 0:
            e = ctypes.get_errno()
            raise OSError(e, os.strerror(e))
        self._fd = fd
        self._wake_r, self._wake_w = os.pipe2(os.O_NONBLOCK | os.O_CLOEXEC)
        self._by_wd = {}
        self._by_path = {}

    def add(self, folder):
        wd = self._libc.inotify_add_watch(self._fd, os.fsencode(folder), self.MASK)
        if wd < 0:
            e = ctypes.get_errno()
            return e, e not in (errno.ENOENT, errno.ENOTDIR)
        old = self._by_wd.get(wd)
        if old is not None and old != folder:
            self._by_path.pop(old, None)       # the same folder under a new name
        self._by_wd[wd] = folder
        self._by_path[folder] = wd
        return None

    def remove(self, folder):
        wd = self._by_path.pop(folder, None)
        if wd is not None:
            self._by_wd.pop(wd, None)
            self._libc.inotify_rm_watch(self._fd, wd)

    def wake(self):
        try:
            os.write(self._wake_w, b"x")
        except OSError:
            pass                               # the pipe is full: a wake is already due

    def wait(self, timeout):
        try:
            ready, _, _ = select.select([self._fd, self._wake_r], [], [], timeout)
        except (OSError, ValueError):
            return []
        if self._wake_r in ready:
            try:
                while os.read(self._wake_r, 4096):
                    pass
            except OSError:
                pass
        if self._fd not in ready:
            return []
        out = []
        while True:
            try:
                buf = os.read(self._fd, 65536)
            except BlockingIOError:
                break
            except OSError:
                break
            if not buf:
                break
            i, h = 0, self._HEADER
            while i + h.size <= len(buf):
                wd, mask, _cookie, length = h.unpack_from(buf, i)
                name = buf[i + h.size:i + h.size + length].rstrip(b"\0")
                i += h.size + length
                if mask & self.IN_Q_OVERFLOW:
                    out.append((None, None, "overflow"))
                    continue
                folder = self._by_wd.get(wd)
                if folder is None:
                    continue
                if mask & self.IN_IGNORED:
                    # The kernel ended the watch (folder deleted, drive unmounted, or ours).
                    self._by_wd.pop(wd, None)
                    if self._by_path.get(folder) == wd:
                        self._by_path.pop(folder, None)
                    out.append((folder, None, "gone"))
                elif mask & (self.IN_MOVE_SELF | self.IN_DELETE_SELF | self.IN_UNMOUNT):
                    # Moved: the watch would follow the folder under its old name. Dropped;
                    # the relink's resync watches the new path.
                    self.remove(folder)
                    out.append((folder, None, "gone"))
                else:
                    out.append((folder, os.fsdecode(name), "change"))
            if len(buf) < 65536 - 4096:
                break
        return out

    def watched(self):
        return set(self._by_path)

    def close(self):
        for fd in (self._fd, self._wake_r, self._wake_w):
            try:
                os.close(fd)
            except OSError:
                pass


def make_backend():
    """The platform's backend, or None where there is none yet (then only the passes)."""
    if sys.platform.startswith("linux"):
        try:
            return InotifyBackend()
        except OSError as e:
            logger.warning(f"[WATCH] inotify unavailable: {e}")
    return None


class BookWatcher(QObject):
    """One thread: keeps a watch on every book folder ``wanted()`` returns (called on the
    thread; it reads the database) and reports changed folders.

    ``changed(list)``: folders to check, on the main thread. ``lost(str)``: events may have
    been missed (an overflow, or watches refused): check everything once. ``set_paused``
    holds the adding of watches between slices (the change check's pauses: an animation,
    a book loading); events are still read and reported meanwhile."""

    changed = Signal(list)
    lost = Signal(str)
    # The first resync has ended: every folder that could be watched is (round K: the
    # launch pass starts then, so a file changed after its check is seen by its watch).
    ready = Signal()

    def __init__(self, backend, wanted, clock=time.monotonic, parent=None):
        super().__init__(parent)
        self._backend = backend
        self._wanted = wanted
        self._clock = clock
        self._lock = threading.Lock()
        self._resync = False
        self._stopping = False
        self._go = threading.Event()
        self._go.set()
        self._thread = None
        self._watched = set()         # folders with a watch
        self._absent = set()          # wanted, not there (a drive gone): tried at each resync
        self._refused = {}            # folder -> errno, turned down by the system
        self._pending = {}            # folder -> time of its last event
        self.resyncs = 0              # finished resyncs (tests wait on it)
        self.reported = 0             # folders reported
        self._ready_sent = False

    # --- the main thread ------------------------------------------------------------------

    def start(self):
        """Start watching. Returns True if a thread runs (``ready`` follows), False if there
        is nothing to watch with (no backend) or it was stopped."""
        if self._thread is not None:
            return True
        if self._backend is None or self._stopping:
            return False
        self._resync = True
        self._thread = threading.Thread(target=self._run, name="book-watch", daemon=True)
        self._thread.start()
        return True

    def _send_ready(self):
        if not self._ready_sent:
            self._ready_sent = True
            self.ready.emit()

    def resync(self):
        """The set of book folders may have changed: books added, moved, relinked, deleted
        or flagged, a location added or removed, a drive gone or back."""
        if self._backend is None:
            return
        with self._lock:
            self._resync = True
        self._backend.wake()

    def set_paused(self, paused):
        if paused:
            self._go.clear()
        elif not self._go.is_set():
            self._go.set()
            if self._backend is not None:
                self._backend.wake()       # a held resync carries on now

    def watched_count(self):
        with self._lock:
            return len(self._watched)

    def is_watched(self, folder):
        with self._lock:
            return folder in self._watched

    def stop(self, timeout=1.0):
        self._stopping = True
        self._go.set()
        if self._backend is not None:
            self._backend.wake()
        if self._thread is not None:
            self._thread.join(timeout)
        if self._backend is not None and (self._thread is None or not self._thread.is_alive()):
            self._backend.close()

    # --- the thread -----------------------------------------------------------------------

    def _run(self):
        try:
            while not self._stopping:
                with self._lock:
                    resync, self._resync = self._resync, False
                if resync:
                    self._do_resync()
                    continue                   # another resync may have been asked for
                timeout = None
                if self._pending:
                    first = min(self._pending.values())
                    timeout = max(0.0, first + GROUP_S - self._clock())
                events = self._backend.wait(timeout)
                self._take(events)
                self._report_due()
        except Exception:
            logger.exception("[WATCH] the watch thread failed")
            self._send_ready()
            self.lost.emit("the watch thread failed")

    def _take(self, events):
        now = self._clock()
        for folder, name, kind in events:
            if kind == "overflow":
                logger.warning("[WATCH] event queue overflow: checking every book")
                self.lost.emit("overflow")
            elif kind == "gone":
                with self._lock:
                    self._watched.discard(folder)
                self._absent.add(folder)
            elif not is_ignored_name(name):
                self._pending[folder] = now

    def _report_due(self):
        now = self._clock()
        due = [f for f, t in self._pending.items() if now - t >= GROUP_S]
        if not due:
            return
        for f in due:
            del self._pending[f]
        self.reported += len(due)
        logger.debug(f"[WATCH] changed: {due!r}")
        self.changed.emit(sorted(due))

    def _do_resync(self):
        t0 = time.perf_counter()
        try:
            wanted = set(self._wanted())
        except Exception:
            logger.exception("[WATCH] couldn't read the book folders")
            self._send_ready()
            return
        with self._lock:
            stale = self._watched - wanted
        for folder in stale:
            self._backend.remove(folder)
        with self._lock:
            self._watched -= stale
        self._absent &= wanted
        for f in [f for f in self._refused if f not in wanted]:
            del self._refused[f]
        todo = sorted(wanted - self._watched)
        added, newly_refused = 0, {}
        for i, folder in enumerate(todo):
            if i % ADD_SLICE == 0:
                self._hold_while_paused()     # an animation or a book load: events only
                if self._stopping:
                    return
                self._drain_quick()
            err = self._backend.add(folder)
            if err is None:
                with self._lock:
                    self._watched.add(folder)
                self._absent.discard(folder)
                self._refused.pop(folder, None)
                added += 1
            elif err[1]:
                if folder not in self._refused:
                    newly_refused[folder] = err[0]
                self._refused[folder] = err[0]
            else:
                self._absent.add(folder)
        self.resyncs += 1
        self._send_ready()
        took = time.perf_counter() - t0
        if added or stale or newly_refused:
            logger.warning(f"[WATCH] resync: {len(self._watched)} watched (+{added}, "
                           f"-{len(stale)}), {len(self._absent)} not there, "
                           f"{len(self._refused)} refused, {took:.3f}s")
        if newly_refused:
            names = sorted({errno.errorcode.get(e, str(e)) for e in newly_refused.values()})
            logger.warning(f"[WATCH] {len(newly_refused)} watch(es) refused ({', '.join(names)}):"
                           f" checking every book; the passes cover these")
            self.lost.emit("refused")

    def _hold_while_paused(self):
        """While paused, keep reading and reporting events; set_paused(False) wakes it."""
        while not self._go.is_set() and not self._stopping:
            timeout = None
            if self._pending:
                timeout = max(0.0, min(self._pending.values()) + GROUP_S - self._clock())
            self._take(self._backend.wait(timeout))
            self._report_due()

    def _drain_quick(self):
        """During a long resync, events already queued still count."""
        self._take(self._backend.wait(0))
        self._report_due()
