"""The change check (review/Plan_261223_change_aware_rescan.md sections 1 and 7):
check_folder on real folders, the checker thread with fake checks (order, pause, quit while
stuck on a drive, a location that is gone or drops out, the slow-drive throttle), and the
RereadQueue's batches against a fake scanner."""
import os
import threading
import time

from fabulor.library.freshness import (CheckItem, FreshnessChecker, LocationProbe, RereadQueue,
                                       check_folder)
from fabulor.library.scanner import REREAD_NOW, ScannerWorker, folder_fingerprint

from test_scanner_relink import _write_mp3

AUDIO = ScannerWorker.AUDIO_EXTS
LATER = time.time() + 600          # "now" for a folder whose last change is long past


def _book(tmp_path, name="A - Book"):
    d = tmp_path / name
    d.mkdir()
    _write_mp3(d / "01.mp3", 40)
    return d


# --- check_folder -----------------------------------------------------------------------

def test_check_folder_kinds(tmp_path):
    d = _book(tmp_path)
    sig, shape = folder_fingerprint(d, AUDIO)
    assert check_folder(d, sig, shape, AUDIO, now=LATER) == ("unchanged", shape)
    assert check_folder(d, "!" + sig, None, AUDIO, now=LATER) == ("unchanged", shape)
    assert check_folder(d, "", None, AUDIO, now=LATER) == ("changed", False)
    assert check_folder(d, None, None, AUDIO, now=LATER) == ("changed", False)
    assert check_folder(tmp_path / "gone", sig, shape, AUDIO) == ("unlistable", None)
    # An hour's clock shift: the stored values are rewritten, no re-read.
    for f in d.iterdir():
        st = f.stat()
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 3600 * 10 ** 9))
    new_sig, _ = folder_fingerprint(d, AUDIO)
    assert check_folder(d, sig, shape, AUDIO, now=LATER) == ("shifted", (new_sig, shape))
    assert check_folder(d, "!" + sig, shape, AUDIO, now=LATER) == (
        "shifted", ("!" + new_sig, shape))


def test_a_changed_folder_being_written_goes_to_the_recheck(tmp_path):
    d = _book(tmp_path)
    sig, shape = folder_fingerprint(d, AUDIO)
    _write_mp3(d / "02.mp3", 40)
    assert check_folder(d, sig, shape, AUDIO) == ("changed", True)        # just written
    assert check_folder(d, sig, shape, AUDIO, now=LATER) == ("changed", False)
    (d / "03.mp3.part").write_bytes(b"\0" * 100)
    assert check_folder(d, sig, shape, AUDIO, now=time.time() + 120) == ("changed", True)


# --- the checker thread -----------------------------------------------------------------

def _items(paths, loc="/loc", tag=None):
    return [CheckItem(p, loc, None, "s", None, tag) for p in paths]


def _wait(cond, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


def _collect(checker, until, timeout=3.0):
    got = []

    def done():
        got.extend(checker.drain())
        return until(got)
    assert _wait(done, timeout), got
    return got


def test_order_single_checks_first_and_a_done_report(tmp_path):
    seen = []
    gate = threading.Event()

    def check(path, *_a, **_k):
        gate.wait(2)
        seen.append(path)
        return "unchanged", "h"
    c = FreshnessChecker(AUDIO, check=check, reachable=lambda *_: True)
    c.submit(_items(["/loc/a", "/loc/b", "/loc/c"], tag="launch"))
    c.submit(_items(["/loc/c"]), front=True)         # already waiting: moved, tag kept
    c.submit(_items(["/loc/x"]), front=True)
    gate.set()
    got = _collect(c, lambda g: any(k == "done" for k, *_ in g))
    # "/loc/a" may already have been taken before the single checks arrived.
    assert sorted(seen) == ["/loc/a", "/loc/b", "/loc/c", "/loc/x"]
    assert seen.index("/loc/x") < seen.index("/loc/b")
    assert seen.index("/loc/c") < seen.index("/loc/b")
    done = [d for k, _p, d, t in got if k == "done"]
    assert done == [{"unchanged": 3}]
    c.stop()


def test_paused_holds_before_the_next_folder():
    seen = []
    c = FreshnessChecker(AUDIO, check=lambda p, *a, **k: (seen.append(p), ("unchanged", 1))[1],
                         reachable=lambda *_: True)
    c.set_paused(True)
    c.submit(_items(["/loc/a", "/loc/b"]))
    time.sleep(0.3)
    assert seen == []
    c.set_paused(False)
    assert _wait(lambda: len(seen) == 2)
    c.stop()


def test_quit_while_stuck_on_a_drive_returns_within_a_second_and_reports_nothing():
    stuck = threading.Event()

    def check(path, *_a, stop=None, **_k):
        stuck.set()
        time.sleep(3)                     # a stat on a dead drive: can't be interrupted
        return "changed", False
    c = FreshnessChecker(AUDIO, check=check, reachable=lambda *_: True)
    c.submit(_items(["/loc/a", "/loc/b"]))
    assert stuck.wait(2)
    t0 = time.monotonic()
    assert c.stop(timeout=1.0) is False
    assert time.monotonic() - t0 < 1.3
    time.sleep(2.5)                       # the stuck stat returns
    assert c.drain() == []                # ...into a queue nobody reads
    c.submit(_items(["/loc/c"]))          # and nothing new starts
    assert c.drain() == []


def test_quit_between_files_stops_at_once(tmp_path):
    d = tmp_path / "many"
    d.mkdir()
    for i in range(50):
        (d / f"{i:02}.mp3").write_bytes(b"\0" * 10)
    calls = []
    c = FreshnessChecker(AUDIO, reachable=lambda *_: True)
    stop_now = threading.Event()

    def check(path, sig, shape, exts, stop=None):
        def stop2():
            calls.append(1)
            if len(calls) == 5:
                stop_now.set()
            return stop()
        return check_folder(path, sig, shape, exts, stop=stop2)
    c._check = check
    c.submit([CheckItem(str(d), str(tmp_path), None, "s", None)])
    assert stop_now.wait(2)
    assert c.stop(timeout=1.0) is True


def test_an_unreachable_location_is_skipped_and_reported():
    seen = []
    c = FreshnessChecker(AUDIO, check=lambda p, *a, **k: (seen.append(p), ("changed", False))[1],
                         reachable=lambda loc, rec: loc == "/up")
    c.submit(_items(["/down/a", "/down/b"], loc="/down", tag="t")
             + _items(["/up/c"], loc="/up", tag="t"))
    got = _collect(c, lambda g: any(k == "done" for k, *_ in g))
    assert seen == ["/up/c"]
    assert ("unreachable", "/down", None, None) in got
    # Each skipped book is reported, so the main thread stops waiting on it.
    assert sorted(p for k, p, *_ in got if k == "skipped") == ["/down/a", "/down/b"]
    assert [d for k, _p, d, _t in got if k == "done"] == [{"skipped": 2, "changed": 1}]
    c.stop()


def test_a_location_that_drops_out_halfway_is_abandoned():
    """Three folders in a row that can't be listed: the root is checked again, and if it's
    gone, the rest of that location isn't judged. Nothing is flagged or re-read."""
    up = {"/loc": True}
    seen = []

    def check(path, *_a, **_k):
        seen.append(path)
        if len(seen) == 3:
            up["/loc"] = False                    # the drive is pulled
        if len(seen) <= 2:
            return "unchanged", "h"
        return "unlistable", None
    c = FreshnessChecker(AUDIO, check=check, reachable=lambda loc, rec: up[loc])
    c.submit(_items([f"/loc/{i:02}" for i in range(20)], tag="t"))
    got = _collect(c, lambda g: any(k == "done" for k, *_ in g))
    assert len(seen) == 5                          # 2 fine, 3 failures, then abandoned
    assert ("unreachable", "/loc", None, None) in got
    assert not any(k == "changed" for k, *_ in got)
    # Every book has an answer: 5 checked, the other 15 reported skipped.
    answered = [p for k, p, *_ in got if k not in ("unreachable", "done")]
    assert sorted(answered) == [f"/loc/{i:02}" for i in range(20)]
    assert sum(k == "skipped" for k, *_ in got) == 15
    c.stop()


def test_a_probe_answers_whether_a_location_is_back_without_counting_as_pending():
    up = {"/loc": False}
    c = FreshnessChecker(AUDIO, check=lambda *a, **k: ("unchanged", "h"),
                         reachable=lambda loc, rec: up[loc])
    c.submit(_items(["/loc/a"], tag="t"))
    _collect(c, lambda g: any(k == "done" for k, *_ in g))
    c.probe_locations([LocationProbe("/loc", None)])
    assert c.pending() == 0
    assert _collect(c, lambda g: any(k == "location" for k, *_ in g)) == [
        ("location", "/loc", False, None)]
    up["/loc"] = True
    c.probe_locations([LocationProbe("/loc", None)])
    assert _collect(c, lambda g: any(k == "location" for k, *_ in g)) == [
        ("location", "/loc", True, None)]
    # The answer replaces the cached "unreachable": the books are checked at once.
    c.submit(_items(["/loc/a"]))
    assert _collect(c, lambda g: any(k == "unchanged" for k, *_ in g))
    c.stop()


def test_slow_drive_shared_with_playback_is_throttled():
    def check(path, *_a, **_k):
        time.sleep(0.03)
        return "unchanged", "h"
    for playing_dev, expect_slow in ((7, True), (8, False), (None, False)):
        c = FreshnessChecker(AUDIO, check=check, reachable=lambda *_: True,
                             dev_of=lambda loc: 7)
        c.set_playing_dev(playing_dev)
        t0 = time.monotonic()
        c.submit(_items([f"/loc/{i}" for i in range(10)], tag="t"))
        _collect(c, lambda g: any(k == "done" for k, *_ in g))
        took = time.monotonic() - t0
        assert (took > 0.55) == expect_slow, (playing_dev, took)
        c.stop()


# --- the re-read batches ----------------------------------------------------------------

class _Scanner:
    def __init__(self):
        self.requests, self.busy, self.full = [], False, False

    def has_pending_work(self):
        return self.busy

    def is_full_scan_running(self):
        return self.full

    def start_small(self, **kw):
        self.requests.append(kw)
        self.busy = True


def test_batches_of_twenty_one_at_a_time():
    sc = _Scanner()
    q = RereadQueue(sc)
    paths = [f"/l/{i:03}" for i in range(45)]
    q.add(paths)
    assert q.pump() == paths[:20]
    req = sc.requests[0]
    assert req["reread"] == {p: REREAD_NOW for p in paths[:20]}
    assert req["reread_settled"] == paths[:20] and req["locations"] == []
    assert q.pump() is None                         # the batch is running
    sc.busy = False
    assert q.pump() is None                         # its answer hasn't come
    q.on_result({"reread": paths[:19], "reread_skipped": [paths[19]]})
    sc.busy = True                                  # a retry got in meanwhile
    assert q.pump() is None
    sc.busy = False
    assert q.pump() == paths[20:40]
    sc.busy = False
    q.on_result({"reread": paths[20:40]})
    assert q.pump() == paths[40:]


def test_recently_touched_books_are_not_passed_as_settled():
    sc = _Scanner()
    q = RereadQueue(sc)
    q.add(["/l/a", "/l/b", "/l/c"], front=True, unsettled=["/l/b"])
    assert q.pump() == ["/l/a", "/l/b", "/l/c"]
    assert sc.requests[0]["reread_settled"] == ["/l/a", "/l/c"]
    q.on_result({"reread": ["/l/a", "/l/b", "/l/c"]})
    sc.busy = False
    q.add(["/l/b"])                                 # a later, ordinary re-read is settled
    q.pump()
    assert sc.requests[1]["reread_settled"] == ["/l/b"]


def test_a_stopped_batch_goes_back_to_the_front():
    sc = _Scanner()
    q = RereadQueue(sc)
    q.add([f"/l/{i:02}" for i in range(25)])
    first = q.pump()
    q.on_result({"reread": first[:5]})
    q.on_finished(5, True)                          # stopped by a Rescan's full scan
    sc.busy = False
    assert q.pump() == first[5:] + ["/l/20", "/l/21", "/l/22", "/l/23", "/l/24"]
    sc.busy = False
    sc.full = True
    q.on_finished(0, True)                          # a full scan reads them all anyway
    assert len(q) == 0


def test_front_and_no_duplicates():
    sc = _Scanner()
    q = RereadQueue(sc, batch=2)
    q.add(["/a", "/b"])
    q.add(["/b", "/c"], front=True)
    assert q.pump() == ["/c", "/a"]
