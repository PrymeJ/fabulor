"""FolderWatcher (review/Spec_261222_folder_watch.md 5.3): every rule of WatchCore, driven by a
fake clock, fake watches and fake snapshots; DiskAccess on real temp folders; and the Qt shell
once, with a real QFileSystemWatcher."""
import os
import time

import pytest

from fabulor.library import folder_watch as fw
from fabulor.library.folder_watch import DiskAccess, WatchCore

LOC = "/lib/books"
LOC2 = "/lib/more"
BOOK = LOC + "/A - Book"


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Backend:
    def __init__(self):
        self.log, self.dead = [], set()

    def addPath(self, path):
        self.log.append(("add", path))
        return path not in self.dead

    def removePath(self, path):
        self.log.append(("remove", path))

    def watched(self):
        on = set()
        for op, path in self.log:
            (on.add if op == "add" else on.discard)(path)
        return on - self.dead


class FS:
    """snapshot(path) -> states[path] (a state, None, or a callable of the call count)."""

    def __init__(self):
        self.states, self.idents, self.calls = {}, {}, []

    def snapshot(self, path):
        self.calls.append(path)
        s = self.states.get(path)
        return s(self.calls.count(path)) if callable(s) else s

    def ident(self, path):
        return self.idents.get(path, (1, hash(path) & 0xFFFF))


class Scanner:
    def __init__(self):
        self.calls = []
        self.busy = False

    def has_pending_work(self):
        return self.busy

    def start_small(self, locations=None, ready=None, wait=True, flag_gone=None, reread=None):
        call = {"locations": locations, "ready": dict(ready or {}), "wait": wait,
                "flag_gone": flag_gone}
        if reread:
            call["reread"] = dict(reread)
        self.calls.append(call)
        self.busy = True                         # running or queued until a test says not


def _core(locations=(LOC,), held=False, missing=None):
    clock, backend, fs, scanner, reread = Clock(), Backend(), FS(), Scanner(), []
    core = WatchCore(backend, fs, lambda fn, cb: cb(fn()), scanner, clock,
                     reread=reread.extend, missing=missing)
    core.start(list(locations), held=held)
    core.t = clock
    core.backend, core.fs, core.scanner, core.rereads = backend, fs, scanner, reread
    return core


def _run(core, seconds):
    """Advance the clock, ticking at each due time, as the Qt shell's timer does."""
    end = core.t.t + seconds
    for _ in range(10000):
        due = core.next_wakeup()
        if due is None or due > end:
            break
        core.t.t = max(core.t.t, due)
        core.tick()
    core.t.t = end


def _state(snap="s1", audio=True, unfinished=False, age=0.0):
    return audio, snap, unfinished, age


def _tracked(core, path=BOOK, snap="s1"):
    core.on_scan_result({"unsettled": [path], "snapshots": {path: snap}})


def _inserts(core):
    return [c for c in core.scanner.calls if c["ready"]]


# --- watches ----------------------------------------------------------------------------

def test_every_add_is_preceded_by_a_remove_of_the_same_path():
    core = _core((LOC, LOC2))
    core.fs.states[BOOK] = _state()
    _tracked(core)
    log = core.backend.log
    for i, (op, path) in enumerate(log):
        if op == "add":
            assert i > 0 and log[i - 1] == ("remove", path)
    # Roots, their one shared parent, and the tracked folder; never a known book folder.
    assert core.backend.watched() == {LOC, LOC2, "/lib", BOOK}


def test_root_events_are_held_until_the_launch_scan_ends():
    core = _core((LOC, LOC2), held=True)
    core.on_directory_changed(LOC)
    core.on_directory_changed(LOC2)
    _run(core, 5)
    assert core.scanner.calls == []
    core.release()
    _run(core, 0.9)
    assert core.scanner.calls == []
    _run(core, 0.2)
    assert core.scanner.calls == [{"locations": [LOC, LOC2], "ready": {}, "wait": False,
                                   "flag_gone": None}]


def test_root_events_share_one_debounce():
    core = _core((LOC, LOC2))
    core.on_directory_changed(LOC)
    _run(core, 0.8)
    core.on_directory_changed(LOC2)              # a move between locations: one scan
    _run(core, 0.8)
    assert core.scanner.calls == []
    _run(core, 0.3)
    assert [c["locations"] for c in core.scanner.calls] == [[LOC, LOC2]]


# --- a new folder ------------------------------------------------------------------------

def test_two_snapshots_the_same_make_a_folder_ready():
    core = _core()
    core.fs.states[BOOK] = lambda n: _state("s%d" % min(n, 1))     # changes once, then holds
    _tracked(core, snap="s0")
    _run(core, 5)
    assert _inserts(core) == []
    _run(core, 5)
    assert _inserts(core) == [{"locations": [LOC], "ready": {BOOK: "s1"}, "wait": False,
                               "flag_gone": None}]
    _run(core, 60)
    assert len(_inserts(core)) == 1, "asked once, until the scan reports back"
    core.on_scan_result({"inserted": [BOOK]})
    assert BOOK not in core.backend.watched()


@pytest.mark.parametrize("audio,unfinished", [(True, True), (False, False)])
def test_no_insert_without_audio_or_with_an_unfinished_temporary_file(audio, unfinished):
    core = _core()
    core.fs.states[BOOK] = _state("s1", audio=audio, unfinished=unfinished)
    _tracked(core)
    _run(core, 30)
    assert _inserts(core) == []


def test_a_settled_folder_with_files_but_no_audio_is_not_a_book():
    core = _core()
    core.fs.states[BOOK] = _state("s1", audio=False)
    _tracked(core)
    _run(core, 5)
    assert BOOK not in core._tracks and BOOK not in core.backend.watched()


def test_an_empty_folder_waits_30_minutes_from_its_last_change():
    core = _core()
    t0 = core.t.t
    core.fs.states[BOOK] = lambda n: _state(fw.EMPTY_SNAPSHOT, audio=False, age=core.t.t - t0)
    _tracked(core, snap=fw.EMPTY_SNAPSHOT)
    _run(core, 1700)
    assert BOOK in core._tracks
    _run(core, 200)
    assert BOOK not in core._tracks


def _returning(core, snap):
    core.on_scan_result({"unsettled": [BOOK], "returning": [BOOK], "snapshots": {BOOK: snap}})


def test_a_returning_book_with_only_its_cover_is_not_dropped_mid_copy():
    core = _core()
    t0 = core.t.t
    core.fs.states[BOOK] = lambda n: _state("cover", audio=False, age=core.t.t - t0)
    _returning(core, "cover")
    _run(core, 1700)
    assert BOOK in core._tracks and _inserts(core) == []
    core.fs.states[BOOK] = _state("cover+audio")
    _run(core, 30)
    assert [c["ready"] for c in _inserts(core)] == [{BOOK: "cover+audio"}]


def test_a_returning_book_without_audio_is_dropped_30_minutes_after_its_last_change():
    core = _core()
    t0 = core.t.t
    core.fs.states[BOOK] = lambda n: _state("cover", audio=False, age=core.t.t - t0)
    _returning(core, "cover")
    _run(core, 1900)
    assert BOOK not in core._tracks and BOOK not in core.backend.watched()


def test_snapshots_back_off_after_the_first_minute():
    core = _core()
    core.fs.states[BOOK] = lambda n: _state("s%d" % n)             # keeps changing
    start = core.t.t
    times = []
    core.fs.snapshot = (lambda orig: lambda p: times.append(core.t.t - start) or orig(p))(
        core.fs.snapshot)
    _tracked(core, snap="s0")
    _run(core, 120)
    gaps = [b - a for a, b in zip(times, times[1:])]
    early = [g for t, g in zip(times, gaps) if t < 55]
    late = [g for t, g in zip(times, gaps) if t > 65]
    assert set(early) == {fw.SNAPSHOT_FAST_S} and set(late) == {fw.SNAPSHOT_SLOW_S}


def test_a_folder_event_brings_its_next_snapshot_within_5_s():
    core = _core()
    core.fs.states[BOOK] = lambda n: _state("s%d" % n)
    _tracked(core, snap="s0")
    _run(core, 100)                              # in the 10 s back-off now
    before = len(core.fs.calls)
    nxt = core._tracks[BOOK].next_due
    core.on_directory_changed(BOOK)
    assert core._tracks[BOOK].next_due == min(nxt, core.t.t + fw.CONFIRM_S)
    _run(core, fw.CONFIRM_S)
    assert len(core.fs.calls) == before + 1


def test_a_folder_that_stops_listing_is_dropped_at_once():
    core = _core()
    core.fs.states[BOOK] = None
    _tracked(core)
    _run(core, 5)
    assert BOOK not in core._tracks and BOOK not in core.backend.watched()


def test_an_unmentioned_awaiting_folder_goes_back_to_copying():
    core = _core()
    core.fs.states[BOOK] = _state()
    _tracked(core)
    _run(core, 5)
    assert core._tracks[BOOK].state == "awaiting"
    core.on_scan_result({"request": {"locations": [LOC], "ready": [BOOK],
                                     "flag_gone": None}})      # stopped by a Rescan, say
    assert core._tracks[BOOK].state == "copying"
    _run(core, 5)
    assert len(_inserts(core)) == 2


def test_relinked_and_held_folders_stop_being_tracked():
    core = _core()
    for p in (BOOK, BOOK + "2"):
        core.fs.states[p] = _state()
        _tracked(core, p)
    core.on_scan_result({"relinked": [(1, LOC + "/old", BOOK)], "held": [BOOK + "2"]})
    assert core._tracks == {}


# --- pending -----------------------------------------------------------------------------

def test_a_pending_book_is_tried_once_more_at_its_10_minute_mark():
    """Pryme: a pending book with one bad file needs a retry at the 10-minute mark; nothing
    in its folder changes, so no event will trigger it."""
    core = _core()
    t0 = core.t.t - 120                                   # last changed 2 minutes ago
    core.fs.states[BOOK] = lambda n: _state("s1", age=core.t.t - t0)
    _tracked(core)
    _run(core, 5)
    core.on_scan_result({"pending": [BOOK]})
    n = len(_inserts(core))
    _run(core, fw.UNREADABLE_RETRY_S - 120 - 5)
    assert len(_inserts(core)) == n
    _run(core, 5)
    assert len(_inserts(core)) == n + 1
    assert _inserts(core)[-1]["ready"] == {BOOK: "s1"}
    core.on_scan_result({"pending": [BOOK]})              # no readable audio at all
    _run(core, 1200)
    assert len(_inserts(core)) == n + 1, "one retry per change, not a loop"


def test_a_pending_book_that_changes_is_tried_again():
    core = _core()
    core.fs.states[BOOK] = _state("s1")
    _tracked(core)
    _run(core, 5)
    core.on_scan_result({"pending": [BOOK]})
    n = len(_inserts(core))
    core.fs.states[BOOK] = _state("s2")
    _run(core, 30)
    assert core._tracks[BOOK].state == "copying"
    _run(core, 30)
    assert len(_inserts(core)) == n + 1


def test_the_pending_hour_counts_from_the_folders_last_change():
    """Correction 5: not from when tracking began."""
    core = _core()
    t0 = core.t.t - 3000
    core.fs.states[BOOK] = lambda n: _state("s1", age=core.t.t - t0)
    core.on_scan_result({"pending": [BOOK]})              # pending before any snapshot
    _run(core, 1)
    assert _inserts(core)[-1]["ready"] == {BOOK: "s1"}, "past its 10-minute mark: retried"
    core.on_scan_result({"pending": [BOOK]})
    _run(core, 589)
    assert BOOK in core._tracks
    _run(core, 60)
    assert BOOK not in core._tracks


# --- the re-check ------------------------------------------------------------------------

def test_a_recently_added_book_that_changes_and_settles_is_re_read():
    core = _core()
    core.start_rechecks([BOOK])
    core.fs.states[BOOK] = _state("s1")
    _run(core, 90)                                        # polled at 0, 30, 60, 90
    core.fs.states[BOOK] = _state("s2")                   # a second batch of files
    _run(core, 30)                                        # the poll at 120 sees the change
    assert core.rereads == []
    _run(core, fw.CONFIRM_S)                              # and 5 s later it holds still
    assert core.rereads == [BOOK]


def test_the_re_check_window_is_10_minutes_restarted_by_a_change():
    core = _core()
    core.start_rechecks([BOOK])
    core.fs.states[BOOK] = _state("s1")
    _run(core, 500)
    core.fs.states[BOOK] = _state("s2")
    _run(core, 300)
    assert BOOK in core._rechecks, "the change restarted the window"
    _run(core, fw.RECHECK_S)
    assert BOOK not in core._rechecks
    n = len(core.fs.calls)
    _run(core, 600)
    assert len(core.fs.calls) == n, "no polling after the window"


def test_the_re_check_never_watches_the_book_folder():
    core = _core()
    core.start_rechecks([BOOK])
    core.fs.states[BOOK] = _state("s1")
    _run(core, 60)
    assert BOOK not in core.backend.watched()


def test_inserted_books_start_their_re_check():
    core = _core()
    core.on_scan_result({"inserted": [BOOK]})
    assert BOOK in core._rechecks


# --- gone rows ---------------------------------------------------------------------------

def test_gone_rows_are_flagged_at_the_30_s_mark():
    core = _core()
    core.on_scan_result({"gone_unflagged": [BOOK]})
    _run(core, 29)
    assert core.scanner.calls == []
    _run(core, 2)
    assert core.scanner.calls == [{"locations": [LOC], "ready": {}, "wait": False,
                                   "flag_gone": True}]


def test_a_gone_row_relinked_meanwhile_is_not_flagged():
    core = _core()
    core.on_scan_result({"gone_unflagged": [BOOK]})
    core.on_scan_result({"relinked": [(1, BOOK, LOC + "/B")]})
    _run(core, 60)
    assert [c for c in core.scanner.calls if c["flag_gone"]] == []


# --- locations ---------------------------------------------------------------------------

def test_an_absent_location_is_checked_every_10_s_and_scanned_when_back():
    clock, backend, fs, scanner = Clock(), Backend(), FS(), Scanner()
    backend.dead.add(LOC)
    fs.idents[LOC] = None
    core = WatchCore(backend, fs, lambda fn, cb: cb(fn()), scanner, clock)
    core.t = clock
    core.start([LOC], held=False)
    assert core._roots[LOC].absent
    checks = []
    fs.ident = (lambda orig: lambda p: checks.append(clock.t) or orig(p))(fs.ident)
    _run(core, 25)
    assert len(checks) == 2 and scanner.calls == []
    backend.dead.discard(LOC)
    fs.idents[LOC] = (1, 2)
    _run(core, 10)
    assert backend.log[-2:] == [("remove", LOC), ("add", LOC)]
    assert scanner.calls == [{"locations": [LOC], "ready": {}, "wait": False,
                              "flag_gone": None}]
    assert core._existence_at is None


def test_the_slow_root_check_catches_a_new_device_or_inode():
    """Item 8: an unmount, or a root renamed and recreated, may send no event."""
    core = _core()
    _run(core, 1)                                         # its ident recorded
    core.fs.idents[LOC] = (9, 9)
    _run(core, fw.ROOT_CHECK_S)
    assert core.backend.log[-2:] == [("remove", LOC), ("add", LOC)]
    assert [c["locations"] for c in core.scanner.calls] == [[LOC]]


def test_a_root_that_stops_listing_leaves_its_books_alone():
    core = _core()
    core.fs.states[BOOK] = _state()
    core.fs.idents[LOC] = None
    _run(core, fw.ROOT_CHECK_S + 1)
    assert core._roots[LOC].absent and LOC not in core.backend.watched()
    core.on_directory_changed(LOC)                        # a stale event: ignored
    _run(core, 5)
    assert core.scanner.calls == []


def test_a_parent_event_checks_the_roots_under_it_and_never_scans():
    core = _core()
    _run(core, 1)
    core.fs.idents[LOC] = None                            # the root renamed away
    core.on_directory_changed("/lib")
    assert core._roots[LOC].absent
    assert core.scanner.calls == []


def test_removing_a_location_drops_everything_under_it():
    core = _core((LOC, LOC2))
    core.fs.states[BOOK] = _state("s1", audio=False, unfinished=True)
    _tracked(core)
    core.start_rechecks([LOC + "/B"])
    core.on_scan_result({"gone_unflagged": [LOC + "/C"]})
    core.remove_location(LOC)
    assert core._tracks == {} and core._rechecks == {} and core._gone == {}
    assert core.backend.watched() == {LOC2, "/lib"}
    core.remove_location(LOC2)
    assert core.backend.watched() == set()


def test_stop_removes_every_watch_and_schedules_nothing():
    core = _core((LOC, LOC2))
    core.fs.states[BOOK] = _state("s1", unfinished=True)
    _tracked(core)
    core.stop()
    assert core.backend.watched() == set() and core.next_wakeup() is None


# --- DiskAccess on real folders ----------------------------------------------------------

def test_disk_access_reports_temporary_files_fuse_hidden_and_age(tmp_path):
    d = tmp_path / "A - Book"
    d.mkdir()
    (d / "01.mp3").write_bytes(b"x")
    disk = DiskAccess({".mp3"})
    has_audio, snap, unfinished, age = disk.snapshot(str(d))
    assert has_audio and not unfinished and 0 <= age < 60
    (d / ".fuse_hidden0001").write_bytes(b"y")
    assert disk.snapshot(str(d))[1] == snap, ".fuse_hidden files are ignored"
    (d / "02.mp3.part").write_bytes(b"z")
    assert disk.snapshot(str(d))[2] is True
    old = time.time() - fw.ABANDONED_TEMP_S - 60
    os.utime(d / "02.mp3.part", (old, old))
    assert disk.snapshot(str(d))[2] is False, "an abandoned temporary file no longer holds it"
    assert disk.snapshot(str(tmp_path / "nope")) is None
    assert disk.ident(str(tmp_path / "nope")) is None
    st = os.stat(d)
    assert disk.ident(str(d)) == (st.st_dev, st.st_ino)


def test_a_snapshot_equals_the_scanners(tmp_path):
    """The scanner inserts a ready folder only if its own snapshot matches the watcher's."""
    from fabulor.library.scanner import ScannerWorker, folder_snapshot
    d = tmp_path / "A - Book"
    d.mkdir()
    (d / "01.mp3").write_bytes(b"x")
    assert DiskAccess(ScannerWorker.AUDIO_EXTS).snapshot(str(d))[1] == \
        folder_snapshot(str(d), ScannerWorker.AUDIO_EXTS)[1]


# --- the Qt shell ------------------------------------------------------------------------

def test_the_qt_shell_turns_a_new_folder_into_one_scan(tmp_path):
    from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    app = QCoreApplication.instance() or QApplication([])
    loc = tmp_path / "books"
    loc.mkdir()
    scanner = Scanner()
    watcher = fw.FolderWatcher(scanner, {".mp3"})
    watcher.start([str(loc)], held=False)
    (loc / "A - Book").mkdir()
    deadline = time.monotonic() + 5
    while not scanner.calls and time.monotonic() < deadline:
        loop = QEventLoop()
        QTimer.singleShot(50, loop.quit)
        loop.exec()
    watcher.stop()
    from PySide6.QtCore import QThreadPool
    import shiboken6
    QThreadPool.globalInstance().waitForDone(2000)
    shiboken6.delete(watcher)            # on the main thread (see test_watch_integration)
    assert scanner.calls == [{"locations": [str(loc)], "ready": {}, "wait": False,
                              "flag_gone": None}]
    assert app is not None


def test_re_read_books_are_dropped_and_re_checked():
    """Pryme, 2026-12-23: a flagged book coming back as a copy is re-read once settled; it
    must get the re-check, like an inserted one."""
    core = _core()
    core.fs.states[BOOK] = _state()
    _tracked(core)
    core.on_scan_result({"reread": [BOOK]})
    assert BOOK not in core._tracks and BOOK in core._rechecks
    core.on_scan_result({"unflagged": [LOC + "/B"]})
    assert LOC + "/B" not in core._rechecks, "unchanged: nothing to re-check"


# --- lost and failed requests (Pryme, 2026-12-23) ----------------------------------------

def _awaiting(core):
    core.fs.states[BOOK] = _state()
    _tracked(core)
    _run(core, 5)
    assert core._tracks[BOOK].state == "awaiting"


def test_a_dropped_insert_request_is_made_again():
    """scanner.stop() clears the queued request: no result ever arrives."""
    core = _core()
    _awaiting(core)
    core.scanner.busy = True                     # its scan is queued or running
    _run(core, 10)
    assert core._tracks[BOOK].state == "awaiting" and len(_inserts(core)) == 1
    core.scanner.busy = False                    # ...and the queue was cleared
    _run(core, 1.5)
    assert len(_inserts(core)) == 2


def test_a_failed_scan_is_asked_again():
    core = _core()
    _awaiting(core)
    core.scanner.busy = True
    core.on_scan_failed("boom")
    _run(core, 0.1)
    assert len(_inserts(core)) == 2


def test_another_scans_result_leaves_a_request_waiting():
    core = _core()
    _awaiting(core)
    core.scanner.busy = True
    core.on_scan_result({"request": {"locations": [LOC2], "ready": [], "flag_gone": None}})
    assert core._tracks[BOOK].state == "awaiting"


def test_a_lost_flag_request_is_made_again():
    """_gone was emptied when the request was made, before the scan had done it."""
    core = _core()
    core.on_scan_result({"gone_unflagged": [BOOK]})
    _run(core, 31)
    flags = lambda: [c for c in core.scanner.calls if c["flag_gone"]]
    assert len(flags()) == 1
    core.scanner.busy = False                    # the queue was cleared
    _run(core, 1.5)
    assert len(flags()) == 2, "nothing ran or was queued: asked again"
    core.on_scan_result({"request": {"locations": [LOC], "ready": [], "flag_gone": True},
                         "flagged": [BOOK]})
    _run(core, 60)
    assert len(flags()) == 2 and core._gone == {} and core._flag_sent == {}


def test_a_flag_request_answered_without_flagging_is_done():
    """The scan found the folder again: nothing to flag, nothing to ask again."""
    core = _core()
    core.on_scan_result({"gone_unflagged": [BOOK]})
    core.scanner.busy = True
    _run(core, 31)
    core.on_scan_result({"request": {"locations": [LOC], "ready": [], "flag_gone": True}})
    core.scanner.busy = False
    _run(core, 60)
    assert len([c for c in core.scanner.calls if c["flag_gone"]]) == 1


def test_a_held_scans_gone_report_does_not_restart_a_sent_flag():
    core = _core()
    core.on_scan_result({"gone_unflagged": [BOOK]})
    core.scanner.busy = True
    _run(core, 31)
    core.on_scan_result({"request": {"locations": [LOC], "ready": [], "flag_gone": None},
                         "gone_unflagged": [BOOK]})
    assert BOOK in core._flag_sent and BOOK not in core._gone


# --- the re-check's baseline (Pryme, 2026-12-23) -----------------------------------------

def test_the_re_check_starts_from_the_snapshot_taken_before_the_read():
    """A folder read half-copied that finished before the scan reported it: the finished
    folder must not become the baseline."""
    core = _core()
    core.fs.states[BOOK] = _state("finished")
    core.on_scan_result({"inserted": [BOOK], "read_snapshots": {BOOK: "half"}})
    _run(core, 0.1)                              # the first poll: differs from "half"
    assert core.rereads == []
    _run(core, fw.CONFIRM_S)                     # and holds still
    assert core.rereads == [BOOK]


def test_without_a_read_snapshot_the_first_poll_is_the_baseline():
    core = _core()
    core.fs.states[BOOK] = _state("s1")
    core.start_rechecks([BOOK])
    _run(core, 120)
    assert core.rereads == []


# --- re-reads go to the scanner (connected 2026-12-23) -----------------------------------

def _changed_and_settled(core):
    core.start_rechecks([BOOK])
    core.fs.states[BOOK] = _state("s1")
    _run(core, 0.1)
    core.fs.states[BOOK] = _state("s2")
    _run(core, fw.IDLE_POLL_S + fw.CONFIRM_S)
    assert core.rereads == [BOOK]


def test_a_re_read_is_asked_of_the_scanner_with_the_snapshot_that_held_still():
    core = _core()
    _changed_and_settled(core)
    assert core.scanner.calls[-1] == {"locations": [], "ready": {}, "wait": False,
                                      "flag_gone": None, "reread": {BOOK: "s2"}}
    assert core._reread_sent == {BOOK: "s2"}
    core.on_scan_result({"reread": [BOOK], "read_snapshots": {BOOK: "s2"},
                         "request": {"locations": [], "ready": [], "flag_gone": None,
                                     "reread": [BOOK]}})
    assert core._reread_sent == {}


def test_a_lost_re_read_request_is_asked_again():
    core = _core()
    _changed_and_settled(core)
    n = len(core.scanner.calls)
    core.scanner.busy = False                    # stop() dropped it: no answer will come
    _run(core, fw.LOST_CHECK_S + 0.1)            # the next snapshot, unchanged, asks again
    assert core.scanner.calls[n:] == [{"locations": [], "ready": {}, "wait": False,
                                       "flag_gone": None, "reread": {BOOK: "s2"}}]


def test_a_skipped_re_read_is_asked_again_once_the_folder_holds_still():
    core = _core()
    _changed_and_settled(core)
    core.fs.states[BOOK] = _state("s3")          # it changed again before the scan ran
    core.on_scan_result({"reread_skipped": [BOOK],
                         "request": {"locations": [], "ready": [], "flag_gone": None,
                                     "reread": [BOOK]}})
    assert core._reread_sent == {}
    _run(core, fw.CONFIRM_S + 0.1)               # sees s3 (changed) ...
    _run(core, fw.CONFIRM_S + 0.1)               # ... then s3 again: asks
    assert core.scanner.calls[-1]["reread"] == {BOOK: "s3"}


# --- the change check's handoffs (review/Plan_261223_change_aware_rescan.md) -----------

def test_only_newly_added_books_get_the_re_check():
    """The 10-minute re-check protects against a copy read before its last files arrived:
    newly added books only (Pryme, 2026-12-24). A re-read (a tag edit, a changed book)
    doesn't start it."""
    core = _core()
    other = LOC + "/B - Other"
    core.on_scan_result({"reread": [BOOK], "inserted": [other],
                         "request": {"locations": [], "ready": [], "flag_gone": None,
                                     "reread": [BOOK]}})
    assert BOOK not in core._rechecks
    assert other in core._rechecks


# --- missing books whose folder still exists (Pryme, 2026-12-28) ------------------------

def _missing_core(paths=(BOOK,), **kw):
    listed = list(paths)
    core = _core(missing=lambda: list(listed), **kw)
    core.listed = listed
    return core


def test_an_event_in_a_missing_books_folder_scans_its_location():
    core = _missing_core()
    assert BOOK in core.backend.watched()
    core.on_directory_changed(BOOK)
    _run(core, 5)
    assert core.scanner.calls == [{"locations": [LOC], "ready": {}, "wait": False,
                                   "flag_gone": None}]


def test_events_before_the_launch_scan_ends_are_held():
    core = _missing_core(held=True)
    core.on_directory_changed(BOOK)
    _run(core, 5)
    assert core.scanner.calls == []
    core.release()
    _run(core, 5)
    assert [c["locations"] for c in core.scanner.calls] == [[LOC]]


def test_only_missing_books_that_still_exist_under_a_location_are_watched():
    core = _missing_core(paths=())
    core.fs.idents[BOOK + "2"] = None
    core.listed += [BOOK, BOOK + "2", "/elsewhere/C - Book"]
    assert BOOK not in core.backend.watched()
    core.sync_missing()                                 # as after a failed open
    assert set(core._missing) == {BOOK}
    assert BOOK in core.backend.watched()
    assert not {BOOK + "2", "/elsewhere/C - Book"} & core.backend.watched()


def test_a_missing_book_is_watched_with_no_time_limit():
    """The snapshots stop 30 minutes after the last change; the watch doesn't."""
    core = _missing_core()
    t0 = core.t.t
    core.fs.states[BOOK] = lambda n: _state("cover", audio=False, age=core.t.t - t0)
    _returning(core, "cover")
    _run(core, 7 * 24 * 3600)
    assert BOOK not in core._tracks and BOOK in core.backend.watched()
    before = len(core.scanner.calls)
    core.on_directory_changed(BOOK)
    _run(core, 5)
    assert len(core.scanner.calls) == before + 1


def test_a_book_that_is_back_is_no_longer_watched():
    core = _missing_core()
    core.fs.states[BOOK] = _state()
    _returning(core, "s1")
    core.listed.clear()
    core.on_scan_result({"reread": [BOOK]})
    assert core._missing == {} and BOOK not in core.backend.watched()


def test_a_watch_that_may_have_ended_is_added_again_by_the_next_scan():
    """A folder deleted and recreated leaves a dead watch behind the same path."""
    core = _missing_core()
    core.on_directory_changed(BOOK)
    core.backend.log.clear()
    core.on_scan_result({})
    assert core.backend.log == [("remove", BOOK), ("add", BOOK)]
    core.on_scan_result({})
    assert len(core.backend.log) == 2, "only once"
    core.fs.idents[BOOK] = (9, 9)                       # recreated, no event seen
    core.on_scan_result({})
    assert len(core.backend.log) == 4


def test_a_list_that_cant_be_read_is_read_again():
    core = _core(missing=lambda: [BOOK])
    real, core._run_async = core._run_async, lambda fn, cb: cb({})      # what _Task sends
    core.sync_missing()
    assert BOOK in core.backend.watched(), "a failed read stops watching nothing"
    core._missing.clear()
    core._run_async = real
    _run(core, fw.EXISTENCE_S)
    assert BOOK in core._missing


def test_missing_books_follow_their_location_away_and_back():
    core = _missing_core()
    core.fs.idents[LOC] = None
    _run(core, fw.ROOT_CHECK_S)
    assert core._missing == {} and BOOK not in core.backend.watched()
    core.fs.idents[LOC] = (2, 2)
    _run(core, fw.EXISTENCE_S)
    core.on_scan_result({})                             # its scan
    assert BOOK in core.backend.watched()
    core.remove_location(LOC)
    assert core._missing == {} and BOOK not in core.backend.watched()
