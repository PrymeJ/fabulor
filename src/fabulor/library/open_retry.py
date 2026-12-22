"""The failed-open retry (review/Spec_261222_folder_watch.md section 5.0).

``OpenRetry`` asks the scanner for a small scan and tells its owner, once, whether the book
was relinked. It never waits forever: a cancelled small scan with no full scan to follow, a
small scan that never runs (Cancel drops the queue), or no answer within the timeout all
resolve as "not relinked". Every retry has a token; anything about an older one is ignored.

``run_check_async`` runs ``open_check.check_openable`` on the thread pool and delivers the
result, with its token, on the main thread.
"""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal

import logging

from . import open_check

logger = logging.getLogger(__name__)

NOT_RELINKED = None


class OpenRetry(QObject):
    """One retry at a time. ``resolved(token, book_id, new_path)``: ``new_path`` is the
    book's new folder if a scan relinked it, else None. Emitted exactly once per retry,
    unless the retry is cancelled first."""
    resolved = Signal(int, int, object)

    TIMEOUT_MS = 60_000     # beyond the small scan's 30 s settle limit; final value with step 5

    def __init__(self, scanner, parent=None):
        super().__init__(parent)
        self._scanner = scanner
        self._token = 0
        self._book_id = None
        self._small_started = False     # a small scan began after this retry asked for one
        self._waiting_for_full = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        scanner.books_relinked.connect(self._on_relinked)
        scanner.small_scan_started.connect(self._on_small_started)
        scanner.small_scan_finished.connect(self._on_small_finished)
        scanner.finished.connect(self._on_full_finished)

    @property
    def active(self):
        return self._book_id is not None

    @property
    def token(self):
        return self._token

    @property
    def book_id(self):
        return self._book_id

    def start(self, book_id):
        """Start a retry for ``book_id`` (replacing any running one). Returns its token."""
        self._token += 1
        self._book_id = book_id
        self._small_started = False
        self._waiting_for_full = False
        self._arm_timeout()
        logger.warning(f"[OPEN-RETRY] start token={self._token} book_id={book_id}")
        self._scanner.start_small()
        return self._token

    def _arm_timeout(self):
        """The timeout runs only while no full scan is: a Rescan (running, or queued ahead
        of the small scan) can take far longer than it, and its relinks count. It starts
        again once that scan has finished and the small scan can run."""
        if self._scanner.is_full_scan_running():
            self._timer.stop()
        else:
            self._timer.start(self.TIMEOUT_MS)

    def cancel(self):
        """The user moved on: forget this retry, emit nothing."""
        self._token += 1
        self._book_id = None
        self._timer.stop()

    def _resolve(self, new_path):
        token, book_id = self._token, self._book_id
        logger.warning(f"[OPEN-RETRY] resolved token={token} book_id={book_id} "
                       f"new_path={new_path!r}")
        self._book_id = None
        self._timer.stop()
        self.resolved.emit(token, book_id, new_path)

    def _on_relinked(self, pairs):
        if not self.active:
            return
        for book_id, _old, new in pairs:
            if book_id == self._book_id:
                self._resolve(new)
                return

    def _on_small_started(self):
        if self.active:
            self._small_started = True

    def _on_small_finished(self, _processed, cancelled):
        logger.warning(f"[OPEN-RETRY] small scan finished cancelled={cancelled} "
                       f"active={self.active} ours={self._small_started}")
        if not self.active or not self._small_started:
            return          # an older small scan, started before this retry asked
        if cancelled and self._scanner.is_full_scan_running():
            self._waiting_for_full = True       # a Rescan stopped it; its relinks count
            self._timer.stop()
            return
        self._resolve(NOT_RELINKED)

    def _on_full_finished(self, _processed, _cancelled):
        if not self.active:
            return
        if self._waiting_for_full:
            self._resolve(NOT_RELINKED)
        else:
            self._arm_timeout()                 # our small scan can run now

    def _on_timeout(self):
        if not self.active:
            return
        if self._scanner.is_full_scan_running():
            self._timer.stop()                  # rearmed when that scan finishes
            return
        self._resolve(NOT_RELINKED)


class _CheckSignals(QObject):
    """Lives on the main thread. The worker emits ``done``; ``_deliver`` is a method of this
    QObject, so the call is queued to the main thread (a plain function or lambda slot may
    run on the emitting thread instead)."""
    done = Signal(int, str)

    def __init__(self, callback):
        super().__init__()
        self._callback = callback
        self.done.connect(self._deliver)

    def _deliver(self, token, result):
        _live.discard(self)
        self._callback(token, result)


class _CheckTask(QRunnable):
    def __init__(self, db_path, path, files, token, signals):
        super().__init__()
        self._db_path, self._path, self._files = db_path, path, files
        self._token, self._signals = token, signals

    def run(self):
        from ..db import LibraryDB
        try:
            result = open_check.check_openable(LibraryDB(self._db_path), self._path, self._files)
        except Exception:
            result = open_check.MISSING
        self._signals.done.emit(self._token, result)


_live = set()     # keeps each _CheckSignals alive until its result is delivered


def run_check_async(db_path, path, token, callback, files=True):
    """Run the check on the thread pool; ``callback(token, result)`` on the main thread
    (the signals object lives there, so the delivery is queued to it)."""
    signals = _CheckSignals(callback)
    _live.add(signals)
    QThreadPool.globalInstance().start(_CheckTask(db_path, path, files, token, signals))
