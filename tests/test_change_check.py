"""The change check's main-thread side (library/change_check.py): what it submits, in what
order, and where each result goes. A fake checker thread, scanner, watcher and database."""
import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from fabulor.library.change_check import LAUNCH_TAG, RETURN_TAG, SINGLE_CHECK_S, ChangeCheck

LOC = "/lib"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Checker:
    def __init__(self):
        self.submitted, self.results, self.paused, self.dev = [], [], None, None
        self.probes = []

    def probe_locations(self, probes):
        self.probes.append([p.loc for p in probes])

    def submit(self, items, front=False):
        self.submitted.append(([i.path for i in items], front, items))

    def drain(self):
        out, self.results = self.results, []
        return out

    def pending(self):
        return 0

    def set_paused(self, p):
        self.paused = p

    def set_playing_dev(self, d):
        self.dev = d

    def stop(self, timeout=1.0):
        return True


class Scanner(QObject):
    small_scan_result = Signal(dict)
    small_scan_finished = Signal(int, bool)

    def __init__(self):
        super().__init__()
        self.calls, self.pending, self.full = [], False, False

    def has_pending_work(self):
        return self.pending

    def is_full_scan_running(self):
        return self.full

    def start_small(self, **kw):
        self.calls.append(kw)
        self.pending = True


class Watcher:
    def __init__(self):
        self.rechecked = []

    def recheck_changed(self, paths):
        self.rechecked.extend(paths)


class DB:
    def __init__(self, rows):
        self.rows, self.written = rows, []

    def get_fingerprint_rows(self, locations=None, paths=None):
        return [dict(r) for r in self.rows if (paths is None or r["path"] in paths)
                and (locations is None
                     or any(r["path"].startswith(loc + "/") for loc in locations))]

    def get_location_identity(self, loc):
        return ("dev", loc)

    def set_fingerprints(self, rows):
        self.written.extend(rows)


def _row(name, played=None, sig="s", shape="h", loc=LOC):
    return {"id": 0, "path": f"{loc}/{name}", "content_sig": sig, "content_shape": shape,
            "last_played": played}


def _cc(rows, loaded=None, clock=None, locations=(LOC,)):
    db, sc, w, ch = DB(rows), Scanner(), Watcher(), Checker()
    t = clock or [0.0]
    cc = ChangeCheck(db, sc, w, (".mp3",), busy=lambda: False,
                     playing_path=lambda: loaded, locations=lambda: list(locations),
                     checker=ch, clock=lambda: t[0])
    return cc, db, sc, w, ch, t


def test_the_launch_pass_order_loaded_then_recently_played_then_by_path(app):
    rows = [_row("D"), _row("B", played="2026-12-01"), _row("A"),
            _row("C", played="2026-12-20"), _row("L", played="2026-11-01")]
    cc, *_rest = _cc(rows, loaded=f"{LOC}/L")
    ch = _rest[3]
    cc.start_launch_pass()
    cc.start_launch_pass()                                 # once per launch
    assert len(ch.submitted) == 1
    paths, front, items = ch.submitted[0]
    assert [p.rsplit("/", 1)[1] for p in paths] == ["L", "C", "B", "A", "D"]
    assert not front and {i.tag for i in items} == {LAUNCH_TAG}
    assert items[0].recorded == ("dev", LOC)


def test_a_book_outside_every_location_is_not_checked(app):
    cc, db, sc, w, ch, t = _cc([_row("A"), {**_row("X"), "path": "/elsewhere/X"}])
    cc.start_launch_pass()
    assert ch.submitted[0][0] == [f"{LOC}/A"]


def test_a_single_book_goes_first_at_most_every_30_s(app):
    cc, db, sc, w, ch, t = _cc([_row("A")])
    cc.check_book(f"{LOC}/A")
    assert ch.submitted[-1][:2] == ([f"{LOC}/A"], True)
    t[0] = SINGLE_CHECK_S - 1
    cc.check_book(f"{LOC}/A")
    assert len(ch.submitted) == 1
    t[0] = SINGLE_CHECK_S + 1
    cc.check_book(f"{LOC}/A")
    assert len(ch.submitted) == 2
    cc.check_book(f"{LOC}/unknown")                        # not in the library: nothing
    assert len(ch.submitted) == 2


def test_results_go_where_they_belong(app):
    rows = [_row("A"), _row("B"), _row("C"), _row("D", shape=None), _row("L")]
    cc, db, sc, w, ch, t = _cc(rows, loaded=f"{LOC}/L")
    cc.start_launch_pass()
    ch.results = [("shifted", f"{LOC}/A", ("s2", "h"), LAUNCH_TAG),
                  ("changed", f"{LOC}/B", False, LAUNCH_TAG),
                  ("changed", f"{LOC}/C", True, LAUNCH_TAG),
                  ("unchanged", f"{LOC}/D", "h4", LAUNCH_TAG),     # a shape to seed
                  ("changed", f"{LOC}/L", False, LAUNCH_TAG),
                  ("done", None, {"changed": 3}, LAUNCH_TAG)]
    done = []
    cc.tag_done.connect(lambda tag, counts: done.append((tag, counts)))
    cc._tick()
    # Guarded on the value that was checked, so a re-read landing meanwhile isn't undone.
    assert db.written == [(f"{LOC}/A", "s2", "h", "s"), (f"{LOC}/D", "s", "h4", "s")]
    assert w.rechecked == [f"{LOC}/C"]                     # still being written
    # The loaded book's re-read goes first; one batch is started.
    assert sc.calls[0]["reread_settled"] == [f"{LOC}/L", f"{LOC}/B"]
    assert done == [(LAUNCH_TAG, {"changed": 3})]


def test_a_skipped_batch_book_goes_to_the_watcher_and_the_next_batch_waits(app):
    cc, db, sc, w, ch, t = _cc([_row(f"{i:02}") for i in range(25)])
    cc.start_launch_pass()
    ch.results = [("changed", f"{LOC}/{i:02}", False, LAUNCH_TAG) for i in range(25)]
    cc._tick()
    first = sc.calls[0]["reread_settled"]
    assert len(first) == 20
    sc.small_scan_result.emit({"reread": first[1:], "reread_skipped": first[:1]})
    assert w.rechecked == first[:1]
    cc._tick()
    assert len(sc.calls) == 1, "the scanner is still busy"
    sc.pending = False
    sc.small_scan_finished.emit(19, False)
    cc._tick()
    assert sc.calls[1]["reread_settled"] == [f"{LOC}/{i:02}" for i in range(20, 25)]


def test_stop_drops_the_queue_and_the_timer(app):
    cc, db, sc, w, ch, t = _cc([_row("A")])
    cc.start_launch_pass()
    ch.results = [("changed", f"{LOC}/A", False, LAUNCH_TAG)]
    sc.pending = True
    cc._tick()
    cc.stop()
    assert not cc._timer.isActive() and len(cc.rereads) == 0
    cc.check_book(f"{LOC}/A")
    assert len(ch.submitted) == 1


# --- a location that can't be reached (Pryme, 2026-12-24) ---------------------------------

GONE = "/gone"


def _two_locations():
    rows = [_row("A"), _row("B"), _row("X", loc=GONE), _row("Y", loc=GONE), _row("Z", loc=GONE)]
    return _cc(rows, locations=(LOC, GONE))


def test_a_location_missing_at_launch_lets_the_check_finish(app):
    cc, db, sc, w, ch, t = _two_locations()
    cc.start_launch_pass()
    ch.results = [("unchanged", f"{LOC}/A", "h", LAUNCH_TAG),
                  ("unchanged", f"{LOC}/B", "h", LAUNCH_TAG),
                  ("unreachable", GONE, None, None)]
    ch.results += [("skipped", f"{GONE}/{n}", None, LAUNCH_TAG) for n in "XYZ"]
    ch.results += [("done", None, {"unchanged": 2, "skipped": 3}, LAUNCH_TAG)]
    cc._tick()
    assert not cc.is_active() and cc._items == {}
    assert not cc._timer.isActive()
    assert cc._return_timer.isActive()             # trying the location again


def test_a_location_that_drops_out_halfway_lets_the_check_finish(app):
    cc, db, sc, w, ch, t = _cc([_row(f"{i:02}") for i in range(6)])
    cc.start_launch_pass()
    ch.results = [("unchanged", f"{LOC}/00", "h", LAUNCH_TAG),
                  ("unlistable", f"{LOC}/01", None, LAUNCH_TAG),
                  ("unreachable", LOC, None, None)]
    ch.results += [("skipped", f"{LOC}/{i:02}", None, LAUNCH_TAG) for i in range(2, 6)]
    cc._tick()
    assert not cc.is_active()


def test_the_open_book_on_a_missing_location_is_polled_again(app):
    cc, db, sc, w, ch, t = _two_locations()
    cc.watch_open(lambda: f"{GONE}/X")
    cc._watch_tick()
    assert ch.submitted[-1][0] == [f"{GONE}/X"]
    ch.results = [("unreachable", GONE, None, None), ("skipped", f"{GONE}/X", None, None)]
    cc._tick()
    assert f"{GONE}/X" not in cc._watch_checks
    cc._watch_tick()                               # not left waiting on the first poll
    assert len(ch.submitted) == 2
    cc.stop()


def test_a_location_that_comes_back_has_its_books_checked(app):
    cc, db, sc, w, ch, t = _two_locations()
    cc.start_launch_pass()
    ch.results = [("unchanged", f"{LOC}/{n}", "h", LAUNCH_TAG) for n in "AB"]
    ch.results += [("unreachable", GONE, None, None)]
    ch.results += [("skipped", f"{GONE}/{n}", None, LAUNCH_TAG) for n in "XYZ"]
    ch.results += [("done", None, {"unchanged": 2, "skipped": 3}, LAUNCH_TAG)]
    cc._tick()
    assert not cc.is_active() and not cc._timer.isActive()
    cc._return_tick()
    assert ch.probes == [[GONE]]
    cc._return_tick()                              # one probe at a time
    assert ch.probes == [[GONE]]
    ch.results = [("location", GONE, False, None)]  # still gone
    cc._tick()
    assert len(ch.submitted) == 1 and cc._return_timer.isActive()
    cc._return_tick()
    ch.results = [("location", GONE, True, None)]   # back
    cc._tick()
    paths, _front, items = ch.submitted[-1]
    assert paths == [f"{GONE}/X", f"{GONE}/Y", f"{GONE}/Z"]
    assert {i.tag for i in items} == {RETURN_TAG}
    assert cc.is_active() and not cc._return_timer.isActive()
    ch.results = [("unchanged", f"{GONE}/{n}", "h", RETURN_TAG) for n in "XYZ"]
    ch.results += [("done", None, {"unchanged": 3}, RETURN_TAG)]
    cc._tick()
    assert not cc.is_active() and not cc._timer.isActive()


def test_a_removed_location_is_not_tried_again(app):
    locs = [LOC, GONE]
    db, sc, w, ch = DB([_row("X", loc=GONE)]), Scanner(), Watcher(), Checker()
    cc = ChangeCheck(db, sc, w, (".mp3",), busy=lambda: False, playing_path=lambda: None,
                     locations=lambda: list(locs), checker=ch)
    ch.results = [("unreachable", GONE, None, None)]
    cc._tick()
    locs.remove(GONE)
    cc._return_tick()
    assert ch.probes == [] and not cc._return_timer.isActive()
