"""library.open_retry.OpenRetry with a fake scanner (spec section 5.0)."""
from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from fabulor.library.open_retry import OpenRetry


class FakeScanner(QObject):
    books_relinked = Signal(list)
    small_scan_started = Signal()
    small_scan_finished = Signal(int, bool)
    finished = Signal(int, bool)

    def __init__(self, busy=False):
        super().__init__()
        self.busy = busy           # a scan already running: the request is queued
        self.full_queued = False
        self.requests = 0

    def start_small(self):
        self.requests += 1
        if not self.busy:
            self.small_scan_started.emit()

    def is_full_scan_running(self):
        return self.full_queued


def _retry(busy=False):
    QApplication.instance() or QApplication([])
    scanner = FakeScanner(busy)
    retry = OpenRetry(scanner)
    results = []
    retry.resolved.connect(lambda t, b, p: results.append((t, b, p)))
    return scanner, retry, results


def test_relinked_ends_at_once():
    scanner, retry, results = _retry()
    token = retry.start(7)
    assert scanner.requests == 1
    scanner.books_relinked.emit([(3, "/a", "/b"), (7, "/lib/Old", "/lib/New")])
    assert results == [(token, 7, "/lib/New")]
    assert not retry.active
    scanner.small_scan_finished.emit(1, False)
    assert len(results) == 1, "resolved once"


def test_not_relinked():
    scanner, retry, results = _retry()
    token = retry.start(7)
    scanner.small_scan_finished.emit(0, False)
    assert results == [(token, 7, None)]


def test_an_older_small_scan_does_not_answer():
    scanner, retry, results = _retry(busy=True)
    token = retry.start(7)
    scanner.small_scan_finished.emit(0, False)          # the one already running
    assert results == []
    scanner.small_scan_started.emit()                   # ours, from the queue
    scanner.small_scan_finished.emit(0, False)
    assert results == [(token, 7, None)]


def test_cancelled_by_a_rescan_that_relinks():
    scanner, retry, results = _retry()
    token = retry.start(7)
    scanner.full_queued = True
    scanner.small_scan_finished.emit(0, True)
    assert results == []
    scanner.books_relinked.emit([(7, "/lib/Old", "/lib/New")])
    assert results == [(token, 7, "/lib/New")]


def test_cancelled_by_a_rescan_that_does_not_relink():
    scanner, retry, results = _retry()
    token = retry.start(7)
    scanner.full_queued = True
    scanner.small_scan_finished.emit(0, True)
    scanner.finished.emit(5, False)
    assert results == [(token, 7, None)]


def test_cancelled_with_no_rescan_is_not_relinked():
    scanner, retry, results = _retry()
    token = retry.start(7)
    scanner.small_scan_finished.emit(0, True)
    assert results == [(token, 7, None)]


def test_dropped_small_scan_times_out():
    scanner, retry, results = _retry(busy=True)
    retry.TIMEOUT_MS = 100
    token = retry.start(7)                               # queued, then dropped: never starts
    loop = QEventLoop()
    QTimer.singleShot(400, loop.quit)
    loop.exec()
    assert results == [(token, 7, None)]


def test_cancel_emits_nothing_and_ignores_late_answers():
    scanner, retry, results = _retry()
    retry.start(7)
    retry.cancel()
    scanner.books_relinked.emit([(7, "/lib/Old", "/lib/New")])
    scanner.small_scan_finished.emit(0, False)
    assert results == [] and not retry.active


def test_a_new_retry_replaces_the_old_one():
    scanner, retry, results = _retry()
    first = retry.start(7)
    second = retry.start(9)
    assert second != first
    scanner.books_relinked.emit([(7, "/lib/Old", "/lib/New")])
    assert results == [], "the replaced retry's book doesn't resolve the new one"
    scanner.small_scan_finished.emit(0, False)
    assert results == [(second, 9, None)]


def test_with_the_real_scanner_a_renamed_book_resolves_relinked(tmp_path):
    import shutil
    from fabulor.db import LibraryDB
    from fabulor.library.scanner import LibraryScanner, ScannerWorker
    from test_scanner_relink import _write_mp3

    QApplication.instance() or QApplication([])
    db = LibraryDB(str(tmp_path / "library.db"))
    loc = tmp_path / "books"
    loc.mkdir()
    db.add_scan_location(str(loc))
    book = loc / "A - One"
    book.mkdir()
    _write_mp3(book / "01.mp3", 70)
    ScannerWorker(str(db.db_path)).run_scan()
    book_id = db.get_book_id(str(book))
    renamed = loc / "A - One (Unabridged)"
    shutil.move(str(book), str(renamed))

    scanner = LibraryScanner(str(db.db_path))
    retry = OpenRetry(scanner)
    results = []
    retry.resolved.connect(lambda t, b, p: results.append((t, b, p)))
    token = retry.start(book_id)
    loop = QEventLoop()
    poll = QTimer()
    poll.timeout.connect(lambda: results and not scanner.is_running() and loop.quit())
    poll.start(10)
    QTimer.singleShot(10000, loop.quit)
    loop.exec()
    assert results == [(token, book_id, str(renamed))]


def test_no_timeout_while_a_full_scan_runs():
    """Pryme, 2026-12-22: with a shortened timeout a renamed book was unloaded while the
    Rescan was still working. The timeout starts once that scan has finished."""
    scanner, retry, results = _retry(busy=True)
    retry.TIMEOUT_MS = 100
    scanner.full_queued = True                     # a Rescan is running / queued
    token = retry.start(7)
    loop = QEventLoop()
    QTimer.singleShot(400, loop.quit)
    loop.exec()
    assert results == [], "no timeout during the full scan"
    scanner.full_queued = False
    scanner.finished.emit(5, False)                # it finished; our small scan can run
    loop = QEventLoop()
    QTimer.singleShot(400, loop.quit)
    loop.exec()
    assert results == [(token, 7, None)], "times out after it, if the small scan never runs"
