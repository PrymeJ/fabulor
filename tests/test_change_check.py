"""The change check's main-thread side (library/change_check.py): what it submits, in what
order, and where each result goes. A fake checker thread, scanner, watcher and database."""
import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from fabulor.library.change_check import LAUNCH_TAG, SINGLE_CHECK_S, ChangeCheck

LOC = "/lib"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Checker:
    def __init__(self):
        self.submitted, self.results, self.paused, self.dev = [], [], None, None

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
        return [dict(r) for r in self.rows if paths is None or r["path"] in paths]

    def get_location_identity(self, loc):
        return ("dev", loc)

    def set_fingerprints(self, rows):
        self.written.extend(rows)


def _row(name, played=None, sig="s", shape="h"):
    return {"id": 0, "path": f"{LOC}/{name}", "content_sig": sig, "content_shape": shape,
            "last_played": played}


def _cc(rows, loaded=None, clock=None):
    db, sc, w, ch = DB(rows), Scanner(), Watcher(), Checker()
    t = clock or [0.0]
    cc = ChangeCheck(db, sc, w, (".mp3",), busy=lambda: False,
                     playing_path=lambda: loaded, locations=lambda: [LOC],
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
