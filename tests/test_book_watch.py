"""The book-folder watch (round J, src/fabulor/library/book_watch.py): the rules with a fake
backend, and the inotify backend on a temp folder."""
import errno
import os
import sys
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from fabulor.library import book_watch
from fabulor.library.book_watch import BookWatcher, InotifyBackend, is_ignored_name


@pytest.fixture
def app():
    return QCoreApplication.instance() or QCoreApplication([])


def pump(seconds, until=None):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
        if until is not None and until():
            return True
    return until() if until is not None else None


class FakeBackend(book_watch.WatchBackend):
    def __init__(self, refuse=(), absent=()):
        self.refuse, self.absent = set(refuse), set(absent)
        self.watched, self.added = set(), []
        self.queue, self.cond = [], threading.Condition()

    def add(self, folder):
        self.added.append(folder)
        if folder in self.refuse:
            return errno.ENOSPC, True
        if folder in self.absent:
            return errno.ENOENT, False
        self.watched.add(folder)
        return None

    def remove(self, folder):
        self.watched.discard(folder)

    def push(self, *events):
        with self.cond:
            self.queue.extend(events)
            self.cond.notify_all()

    def wake(self):
        with self.cond:
            self.cond.notify_all()

    def wait(self, timeout):
        with self.cond:
            if not self.queue:
                self.cond.wait(0.05 if timeout is None else min(timeout, 0.05))
            out, self.queue = self.queue, []
            return out

    def close(self):
        pass


def _watcher(paths, backend):
    w = BookWatcher(backend, lambda: list(paths))
    got, lost = [], []
    w.changed.connect(got.append)
    w.lost.connect(lost.append)
    return w, got, lost


def test_hidden_and_temp_names_are_ignored():
    for name in (".book.m4b.tmp", "._fab_tmp_1798223729659.m4b", ".fuse_hidden0001",
                 "~lock.m4b", "cover.jpg.part", "01.mp3.crdownload", "x.TMP", "a.swp"):
        assert is_ignored_name(name), name
    for name in ("book.m4b", "01.mp3", "cover.jpg", "folder.png", "book.cue"):
        assert not is_ignored_name(name), name


def test_a_burst_of_events_is_one_check_per_folder(app):
    be = FakeBackend()
    w, got, lost = _watcher(["/l/A", "/l/B"], be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    be.push(("/l/A", ".a.tmp", "change"), ("/l/A", "01.mp3", "change"),
            ("/l/A", "01.mp3", "change"), ("/l/B", "cover.jpg", "change"))
    assert pump(2, lambda: sum(len(g) for g in got) >= 2)
    pump(0.5)
    assert sorted(p for g in got for p in g) == ["/l/A", "/l/B"]
    w.stop()


def test_events_for_temp_names_alone_start_no_check(app):
    be = FakeBackend()
    w, got, lost = _watcher(["/l/A"], be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    be.push(("/l/A", "._fab_tmp_1.m4b", "change"), ("/l/A", ".x.tmp", "change"))
    pump(0.8)
    assert got == []
    w.stop()


def test_resync_adds_new_folders_and_drops_old_ones(app):
    paths = ["/l/A", "/l/B"]
    be = FakeBackend()
    w, got, lost = _watcher(paths, be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    assert be.watched == {"/l/A", "/l/B"}
    paths[:] = ["/l/B", "/l/C"]                     # A relinked to C
    w.resync()
    assert pump(2, lambda: w.resyncs >= 2)
    assert be.watched == {"/l/B", "/l/C"}
    w.stop()


def test_a_folder_not_there_is_watched_once_it_is_back(app):
    be = FakeBackend(absent={"/d/A"})
    w, got, lost = _watcher(["/d/A"], be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    assert not w.is_watched("/d/A") and lost == []   # not there is not refused
    be.absent.clear()                                # the drive is back; its scan resyncs
    w.resync()
    assert pump(2, lambda: w.is_watched("/d/A"))
    w.stop()


def test_a_watch_ended_by_the_system_is_added_again_at_the_next_resync(app):
    be = FakeBackend()
    w, got, lost = _watcher(["/d/A"], be)
    w.start()
    assert pump(2, lambda: w.is_watched("/d/A"))
    be.watched.discard("/d/A")
    be.push(("/d/A", None, "gone"))                  # unmounted
    assert pump(2, lambda: not w.is_watched("/d/A"))
    w.resync()
    assert pump(2, lambda: w.is_watched("/d/A"))
    w.stop()


def test_refused_watches_ask_for_a_check_of_everything_once(app):
    be = FakeBackend(refuse={"/l/B"})
    w, got, lost = _watcher(["/l/A", "/l/B"], be)
    w.start()
    assert pump(2, lambda: lost == ["refused"])
    w.resync()
    assert pump(2, lambda: w.resyncs >= 2)
    pump(0.2)
    assert lost == ["refused"]                       # the same refusal isn't reported again
    w.stop()


def test_an_overflow_asks_for_a_check_of_everything(app):
    be = FakeBackend()
    w, got, lost = _watcher(["/l/A"], be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    be.push((None, None, "overflow"))
    assert pump(2, lambda: lost == ["overflow"])
    w.stop()


def test_adding_watches_waits_while_paused_but_events_still_come(app, monkeypatch):
    monkeypatch.setattr(book_watch, "ADD_SLICE", 1)
    paths = ["/l/A"]
    be = FakeBackend()
    w, got, lost = _watcher(paths, be)
    w.start()
    assert pump(2, lambda: w.resyncs >= 1)
    w.set_paused(True)
    paths.append("/l/B")
    w.resync()
    pump(0.3)
    assert "/l/B" not in be.watched                  # held
    be.push(("/l/A", "01.mp3", "change"))            # read and reported during the hold
    assert pump(2, lambda: got == [["/l/A"]])
    w.set_paused(False)
    assert pump(2, lambda: "/l/B" in be.watched)
    w.stop()


# --- the inotify backend, on a real folder -------------------------------------------------

linux = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="inotify")


def _events(be, seconds=1.0):
    out, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        out += be.wait(0.1)
    return out


@linux
def test_inotify_reports_a_replace_an_in_place_write_and_a_delete(tmp_path):
    d = tmp_path / "Book"
    d.mkdir()
    (d / "01.mp3").write_bytes(b"x" * 100)
    (d / "cover.jpg").write_bytes(b"j")
    be = InotifyBackend()
    assert be.add(str(d)) is None
    tmp = d / ".01.mp3.tmp"
    tmp.write_bytes(b"y" * 100)
    os.replace(tmp, d / "01.mp3")
    ev = _events(be, 0.4)
    assert (str(d), "01.mp3", "change") in ev
    with open(d / "01.mp3", "r+b") as fh:
        fh.write(b"z")
    assert (str(d), "01.mp3", "change") in _events(be, 0.4)
    os.unlink(d / "cover.jpg")
    assert (str(d), "cover.jpg", "change") in _events(be, 0.4)
    be.close()


@linux
def test_inotify_ends_the_watch_of_a_moved_folder(tmp_path):
    d = tmp_path / "Book"
    d.mkdir()
    be = InotifyBackend()
    assert be.add(str(d)) is None
    os.rename(d, tmp_path / "Book 2")
    assert (str(d), None, "gone") in _events(be, 0.4)
    (tmp_path / "Book 2" / "01.mp3").write_bytes(b"x")
    assert not [e for e in _events(be, 0.3) if e[2] == "change"]   # not under the old name
    be.close()


@linux
def test_inotify_tells_a_missing_folder_from_a_refused_one(tmp_path):
    be = InotifyBackend()
    err = be.add(str(tmp_path / "nope"))
    assert err is not None and err[1] is False
    be.close()


@linux
def test_inotify_wake_returns_wait_at_once(tmp_path):
    be = InotifyBackend()
    threading.Timer(0.1, be.wake).start()
    t0 = time.monotonic()
    assert be.wait(5) == []
    assert time.monotonic() - t0 < 1.0
    be.close()


def test_a_watcher_stopped_before_it_starts_never_starts(app):
    be = FakeBackend()
    w, got, lost = _watcher(["/l/A"], be)
    w.stop()
    w.start()
    assert w._thread is None and be.added == []


def test_ready_comes_once_every_folder_has_its_watch(app):
    """Round K: the launch pass waits for this, so a file changed after its folder was
    checked is still seen by the folder's watch."""
    be = FakeBackend()
    w, got, lost = _watcher(["/l/A", "/l/B"], be)
    ready = []
    w.ready.connect(lambda: ready.append(set(be.watched)))
    assert w.start() is True
    assert pump(2, lambda: ready)
    assert ready == [{"/l/A", "/l/B"}]
    w.resync()
    assert pump(2, lambda: w.resyncs >= 2)
    pump(0.1)
    assert len(ready) == 1, "only after the first resync"
    w.stop()


def test_ready_comes_even_if_the_book_folders_cant_be_read(app):
    def wanted():
        raise RuntimeError("no database")
    w = BookWatcher(FakeBackend(), wanted)
    ready = []
    w.ready.connect(lambda: ready.append(1))
    w.start()
    assert pump(2, lambda: ready)
    w.stop()


def test_start_says_whether_ready_will_come(app):
    assert BookWatcher(None, lambda: []).start() is False
    w = BookWatcher(FakeBackend(), lambda: [])
    w.stop()
    assert w.start() is False
