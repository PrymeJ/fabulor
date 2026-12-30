"""The change check's main-thread side (library/change_check.py): what it submits, in what
order, and where each result goes. A fake checker thread, scanner, watcher and database."""
import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from fabulor.library import change_check as cc_mod
from fabulor.library.change_check import (LAUNCH_TAG, PASS_FACTOR, PASS_GAP_S, RETURN_TAG,
                                         SETTLE_RETRY_S, ChangeCheck)

LOC = "/lib"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


class Checker:
    def __init__(self):
        self.submitted, self.results, self.paused, self.dev = [], [], None, None
        self.probes = []
        self.checking = 0.0

    def checking_time(self):
        return self.checking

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
    recheck_later = Signal(dict)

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


class DB:
    def __init__(self, rows):
        self.rows, self.written = rows, []

    def get_fingerprint_rows(self, locations=None, paths=None):
        return [dict(r) for r in self.rows if (paths is None or r["path"] in paths)
                and (locations is None
                     or any(r["path"].startswith(loc + "/") for loc in locations))]

    def get_fingerprint_page(self, after, limit):
        rows = sorted((dict(r) for r in self.rows), key=lambda r: r["path"])
        return [r for r in rows if r["path"] > after][:limit]

    def get_location_identity(self, loc):
        return ("dev", loc)

    def set_fingerprints(self, rows):
        self.written.extend(rows)


def _built(cc):
    """Run the queued slices of the pass being built (the timer's job in the app)."""
    while cc._build is not None:
        cc._build_step()


def _row(name, played=None, sig="s", shape="h", loc=LOC):
    return {"id": 0, "path": f"{loc}/{name}", "content_sig": sig, "content_shape": shape,
            "last_played": played}


def _cc(rows, loaded=None, clock=None, locations=(LOC,), visible=None, busy=None):
    db, sc, ch = DB(rows), Scanner(), Checker()
    t = clock or [0.0]
    cc = ChangeCheck(db, sc, (".mp3",), busy=busy or (lambda: False),
                     playing_path=lambda: loaded, locations=lambda: list(locations),
                     checker=ch, clock=lambda: t[0], visible=visible)
    return cc, db, sc, None, ch, t


@pytest.fixture
def settle(monkeypatch):
    """settle_recent replaced: each call records its paths and answers ``held``."""
    calls, held = [], [True]

    def fake(paths, exts, wait_s=None, stop=None):
        calls.append(list(paths))
        return [held[0] for _ in paths]
    monkeypatch.setattr(cc_mod, "settle_recent", fake)
    return calls, held


def _drain_settles(cc):
    import time
    for _ in range(100):
        if not cc._settling:
            return
        time.sleep(0.01)
        cc._tick()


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


def test_a_single_book_goes_first_with_no_time_limit(app):
    cc, db, sc, w, ch, t = _cc([_row("A")])
    cc.check_book(f"{LOC}/A")
    assert ch.submitted[-1][:2] == ([f"{LOC}/A"], True)
    cc.check_book(f"{LOC}/A")                              # no 30 s limit any more
    assert len(ch.submitted) == 2
    cc.check_book(f"{LOC}/unknown")                        # not in the library: nothing
    assert len(ch.submitted) == 2


def test_results_go_where_they_belong(app, settle):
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
    # The loaded book's re-read goes first; one batch is started.
    assert list(sc.calls[0]["reread"]) == [f"{LOC}/L", f"{LOC}/B"]
    assert done == [(LAUNCH_TAG, {"changed": 3})]
    # Touched recently: the short settle first, then a re-read of its own.
    _drain_settles(cc)
    assert settle[0] == [[f"{LOC}/C"]]
    assert f"{LOC}/C" in cc.rereads


def test_a_skipped_batch_book_is_left_to_the_next_pass_and_the_next_batch_waits(app):
    cc, db, sc, w, ch, t = _cc([_row(f"{i:02}") for i in range(25)])
    cc.start_launch_pass()
    ch.results = [("changed", f"{LOC}/{i:02}", False, LAUNCH_TAG) for i in range(25)]
    cc._tick()
    first = list(sc.calls[0]["reread"])
    assert len(first) == 20
    sc.small_scan_result.emit({"reread": first[1:], "reread_skipped": first[:1]})
    assert first[0] not in cc.rereads
    cc._tick()
    assert len(sc.calls) == 1, "the scanner is still busy"
    sc.pending = False
    sc.small_scan_finished.emit(19, False)
    cc._tick()
    assert list(sc.calls[1]["reread"]) == [f"{LOC}/{i:02}" for i in range(20, 25)]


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


def test_a_pass_whose_book_is_on_a_missing_location_ends_and_comes_again(app):
    rows = [_row("A"), _row("X", loc=GONE)]
    cc, db, sc, w, ch, t = _cc(rows, locations=(LOC, GONE),
                               visible=lambda: ("one", f"{GONE}/X"))
    cc.start_passes()
    cc._start_pass()
    assert ch.submitted[-1][0] == [f"{GONE}/X"]
    ch.results = [("unreachable", GONE, None, None), ("skipped", f"{GONE}/X", None, None)]
    cc._tick()
    assert not cc._pass_paths and cc._pass_timer.isActive()   # not left waiting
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
    db, sc, ch = DB([_row("X", loc=GONE)]), Scanner(), Checker()
    cc = ChangeCheck(db, sc, (".mp3",), busy=lambda: False, playing_path=lambda: None,
                     locations=lambda: list(locs), checker=ch)
    ch.results = [("unreachable", GONE, None, None)]
    cc._tick()
    locs.remove(GONE)
    cc._return_tick()
    assert ch.probes == [] and not cc._return_timer.isActive()



# --- the passes over what is visible (round F, 2026-12-24) ----------------------------------

def _visible(state):
    return lambda: state[0]


def test_main_window_only_checks_just_the_loaded_book(app):
    state = [("one", f"{LOC}/L")]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("L")], visible=_visible(state))
    cc.start_passes()
    assert cc._pass_timer.isActive() and cc._pass_timer.interval() == PASS_GAP_S * 1000
    cc._start_pass()
    assert ch.submitted[-1][0] == [f"{LOC}/L"]
    cc.stop()


def test_an_open_panel_checks_every_book_book_detail_first(app):
    state = [("all", f"{LOC}/C")]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B"), _row("C")], visible=_visible(state))
    cc.start_passes()
    cc.view_changed()                                  # the panel slid in
    assert ch.submitted == []                          # not on the frame it lands
    cc._view_tick()                                    # the next event-loop turn
    _built(cc)
    assert ch.submitted[0][:2] == ([f"{LOC}/C"], True)  # Book Detail's book at the front
    assert ch.submitted[1][0] == [f"{LOC}/A", f"{LOC}/B"]   # then the rest, once each
    cc.stop()


def test_the_next_pass_waits_10_s_or_5_times_its_checking_time(app):
    """Round J: only the time spent checking folders counts, not pauses or waits."""
    state = [("all", None)]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B")], visible=_visible(state))
    cc.start_passes()
    cc._start_pass()
    _built(cc)
    t[0] = 30.0                                        # long, mostly paused:
    ch.checking = 0.4                                  # 0.4 s checking -> 10 s floor
    ch.results = [("unchanged", f"{LOC}/A", "h", None), ("unchanged", f"{LOC}/B", "h", None)]
    cc._tick()
    assert cc._pass_timer.interval() == PASS_GAP_S * 1000
    cc._start_pass()
    _built(cc)
    t[0] = 34.0
    ch.checking = 3.4                                  # 3 s more checking: 15 s
    ch.results = [("unchanged", f"{LOC}/A", "h", None), ("unchanged", f"{LOC}/B", "h", None)]
    cc._tick()
    assert PASS_FACTOR == 5
    assert cc._pass_timer.interval() == round(PASS_FACTOR * 3.0 * 1000)
    cc.stop()


def test_a_pass_that_finds_nothing_does_nothing_on_the_main_thread(app):
    """No signal, no re-read, no database write: nothing for the app to refresh, restyle or
    repaint (round F item 3)."""
    state = [("all", None)]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B")], visible=_visible(state))
    fired = []
    for sig in (cc.tag_done, cc.found_changed, cc.rereads_idle, cc.location_unreachable):
        sig.connect(lambda *a, _s=sig: fired.append(a))
    cc.start_passes()
    cc._start_pass()
    _built(cc)
    ch.results = [("unchanged", f"{LOC}/A", "h", None), ("unchanged", f"{LOC}/B", "h", None)]
    cc._tick()
    assert fired == [] and sc.calls == [] and db.written == []
    assert not cc._timer.isActive()                     # the drain timer stops too
    cc.stop()


def test_no_pass_while_minimised_or_busy(app):
    state = [None]
    busy = [False]
    cc, db, sc, w, ch, t = _cc([_row("A")], visible=_visible(state), busy=lambda: busy[0])
    cc.start_passes()
    cc._start_pass()
    assert ch.submitted == [] and cc._pass_timer.isActive()
    cc._tick()
    assert ch.paused is True                            # a running pass pauses too
    state[0] = ("one", f"{LOC}/A")
    busy[0] = True
    cc._start_pass()
    assert ch.submitted == [] and cc._pass_timer.interval() == cc_mod.BUSY_RETRY_MS
    busy[0] = False
    cc._start_pass()
    assert ch.submitted[-1][0] == [f"{LOC}/A"]
    cc.stop()


def test_a_panel_opening_during_a_one_book_pass_starts_an_all_pass_after_it(app):
    state = [("one", f"{LOC}/A")]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B")], visible=_visible(state))
    cc.start_passes()
    cc._start_pass()
    state[0] = ("all", None)
    cc.view_changed()
    cc._view_tick()
    ch.results = [("unchanged", f"{LOC}/A", "h", None)]
    cc._tick()
    assert cc._pass_timer.interval() == 0               # straight away
    cc._start_pass()
    _built(cc)
    assert ch.submitted[-1][0] == [f"{LOC}/A", f"{LOC}/B"]
    cc.stop()


def test_a_changed_book_touched_recently_settles_then_is_re_read(app, settle):
    state = [("one", f"{LOC}/A")]
    cc, db, sc, w, ch, t = _cc([_row("A")], visible=_visible(state))
    cc.start_passes()
    cc._start_pass()
    ch.results = [("changed", f"{LOC}/A", True, None)]
    cc._tick()
    _drain_settles(cc)
    assert settle[0] == [[f"{LOC}/A"]]
    assert list(sc.calls[-1]["reread"]) == [f"{LOC}/A"]
    cc.stop()


def test_a_book_still_changing_after_the_settle_is_checked_again_at_once(app, settle):
    """Round K: a second save during the settle left the book unsettled, and with only the
    main window showing no pass came to check it again. Now it is checked again at once."""
    settle[1][0] = False
    state = [("one", f"{LOC}/A")]
    cc, db, sc, w, ch, t = _cc([_row("A")], visible=_visible(state))
    cc.start_passes()
    cc._start_pass()
    ch.results = [("changed", f"{LOC}/A", True, None)]
    cc._tick()
    _drain_settles(cc)
    assert sc.calls == [] and f"{LOC}/A" not in cc.rereads
    assert ch.submitted[-1][:2] == ([f"{LOC}/A"], True)
    assert not cc._retry_timer.isActive()
    # Held still at the second settle: re-read.
    settle[1][0] = True
    ch.results = [("changed", f"{LOC}/A", True, None)]
    cc._tick()
    _drain_settles(cc)
    assert list(sc.calls[-1]["reread"]) == [f"{LOC}/A"]
    assert cc._unsettled == {}
    cc.stop()


def test_a_book_that_keeps_changing_is_checked_every_10_s(app, settle):
    settle[1][0] = False
    cc, db, sc, w, ch, t = _cc([_row("A")])
    for n in range(3):
        ch.results = [("changed", f"{LOC}/A", True, None)]
        cc._tick()
        _drain_settles(cc)
        if n == 0:
            assert ch.submitted[-1][0] == [f"{LOC}/A"]       # the first: at once
            continue
        before = len(ch.submitted)
        assert cc._retry_timer.isActive()
        assert cc._retry_timer.interval() == SETTLE_RETRY_S * 1000
        t[0] += SETTLE_RETRY_S - 0.5
        cc._retry_tick()
        assert len(ch.submitted) == before, "not before 10 s"
        t[0] += 0.5
        cc._retry_tick()
        assert ch.submitted[-1][:2] == ([f"{LOC}/A"], True)
    assert cc._unsettled[f"{LOC}/A"] == 3
    cc.stop()


def test_a_book_holding_a_temp_file_is_checked_again_after_10_s(app, settle, monkeypatch):
    settle[1][0] = False
    monkeypatch.setattr(cc_mod, "folder_snapshot", lambda p, e: (True, "x", True))
    cc, db, sc, w, ch, t = _cc([_row("A")])
    ch.results = [("changed", f"{LOC}/A", True, None)]
    cc._tick()
    _drain_settles(cc)
    assert ch.submitted == [] and cc._retry_timer.isActive()
    t[0] += SETTLE_RETRY_S
    cc._retry_tick()
    assert ch.submitted[-1][0] == [f"{LOC}/A"]
    cc.stop()


def test_a_re_read_the_scanner_skipped_is_checked_again_after_10_s(app):
    cc, db, sc, w, ch, t = _cc([_row("A")])
    cc.reread_now([f"{LOC}/A"])
    cc._tick()
    assert list(sc.calls[-1]["reread"]) == [f"{LOC}/A"]
    sc.small_scan_result.emit({"reread": [], "reread_skipped": [f"{LOC}/A"]})
    assert cc._retry_timer.isActive()
    t[0] += SETTLE_RETRY_S
    cc._retry_tick()
    assert ch.submitted[-1][0] == [f"{LOC}/A"]
    cc.stop()


def test_a_book_asked_for_during_its_own_re_read_is_read_again(app):
    """Round K: the scanner fingerprints a book before reading its files, so a save that
    lands during the read leaves it read before the save. RereadQueue.add ignored a book in
    flight; now it is read again once its batch has answered it."""
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B")])
    cc.reread_now([f"{LOC}/A", f"{LOC}/B"])
    cc._tick()
    assert sorted(sc.calls[0]["reread"]) == [f"{LOC}/A", f"{LOC}/B"]
    cc.reread_now([f"{LOC}/A"])                       # the save's settle ends mid-batch
    sc.small_scan_result.emit({"reread": [f"{LOC}/A", f"{LOC}/B"], "reread_skipped": []})
    assert f"{LOC}/A" in cc.rereads and f"{LOC}/B" not in cc.rereads
    sc.pending = False
    sc.small_scan_finished.emit(2, False)
    cc._tick()
    assert list(sc.calls[1]["reread"]) == [f"{LOC}/A"]
    sc.small_scan_result.emit({"reread": [f"{LOC}/A"], "reread_skipped": []})
    sc.pending = False
    sc.small_scan_finished.emit(1, False)
    cc._tick()
    assert len(sc.calls) == 2 and not cc.rereads.busy(), "only once more"
    cc.stop()


def test_pause_if_busy_holds_the_thread_at_once_and_only_pauses(app):
    """Round G item 4: an animation or a load pauses the thread the moment it starts, not
    at the next drain tick; pause_if_busy never resumes it (the tick does)."""
    busy = [False]
    cc, db, sc, w, ch, t = _cc([_row("a")], busy=lambda: busy[0])
    ch.paused = None
    cc.pause_if_busy()
    assert ch.paused is None, "not busy: nothing changes"
    busy[0] = True
    cc.pause_if_busy()
    assert ch.paused is True
    busy[0] = False
    cc.pause_if_busy()
    assert ch.paused is True, "only the drain tick resumes"
    cc._tick()
    assert ch.paused is False


# --- Round H: a pass starts after the landing frame, and is built in slices ---------------

def test_a_view_change_waits_for_the_landing_frame_and_for_animations(app):
    state = [("all", None)]
    busy = [True]                                      # the blur started in the handlers
    cc, db, sc, w, ch, t = _cc([_row("A")], visible=_visible(state), busy=lambda: busy[0])
    cc.start_passes()
    cc.view_changed()
    assert ch.submitted == [] and cc._view_timer.isActive()
    cc._view_tick()
    assert ch.submitted == [] and cc._view_timer.interval() == cc_mod.VIEW_RETRY_MS
    busy[0] = False
    cc._view_tick()
    _built(cc)
    assert ch.submitted[-1][0] == [f"{LOC}/A"]
    cc.stop()


def test_a_pass_is_built_in_slices_and_waits_while_busy(app, monkeypatch):
    monkeypatch.setattr(cc_mod, "BUILD_PAGE", 1)
    monkeypatch.setattr(cc_mod, "BUILD_STEP_MS", 0.0)  # one page per step
    state = [("all", None)]
    busy = [False]
    cc, db, sc, w, ch, t = _cc([_row("A"), _row("B"), _row("C")], visible=_visible(state),
                               busy=lambda: busy[0])
    cc.start_passes()
    cc._pass_timer.stop()                              # as when its timer has fired
    cc._start_pass()
    assert ch.submitted == [] and cc.pass_running()    # building starts on the next turn
    cc._build_step()
    assert [s[0] for s in ch.submitted] == [[f"{LOC}/A"]]
    # A's answer arrives while B and C aren't built yet: the pass isn't over.
    ch.results = [("unchanged", f"{LOC}/A", "h", None)]
    cc._tick()
    assert cc.pass_running() and not cc._pass_timer.isActive()
    busy[0] = True                                     # an animation starts: building waits
    cc._build_step()
    assert len(ch.submitted) == 1 and cc._build_timer.interval() == cc_mod.BUILD_RETRY_MS
    busy[0] = False
    cc._build_step()
    cc._build_step()
    cc._build_step()                                   # the empty page ends the build
    assert [s[0] for s in ch.submitted] == [[f"{LOC}/A"], [f"{LOC}/B"], [f"{LOC}/C"]]
    assert cc._build is None
    ch.results = [("unchanged", f"{LOC}/B", "h", None), ("unchanged", f"{LOC}/C", "h", None)]
    cc._tick()
    assert not cc.pass_running() and cc._pass_timer.isActive()
    cc.stop()


def test_a_pass_whose_books_all_answered_while_building_ends_when_built(app, monkeypatch):
    monkeypatch.setattr(cc_mod, "BUILD_PAGE", 1)
    monkeypatch.setattr(cc_mod, "BUILD_STEP_MS", 0.0)
    state = [("all", None)]
    cc, db, sc, w, ch, t = _cc([_row("A")], visible=_visible(state))
    cc.start_passes()
    cc._pass_timer.stop()                              # as when its timer has fired
    cc._start_pass()
    cc._build_step()
    ch.results = [("unchanged", f"{LOC}/A", "h", None)]
    cc._tick()
    assert cc.pass_running()
    cc._build_step()                                   # nothing more: done
    assert not cc.pass_running() and cc._pass_timer.isActive()
    cc.stop()


def test_building_a_pass_of_5000_books_takes_short_steps(app, tmp_path, monkeypatch):
    """Starting and building a pass over 5000 books happens in short steps (round H item
    3). Counted in work, not wall time (round K: comparing times was flaky): the step's
    clock is a fake one that moves 0.3 ms for each page read, so a step reads a fixed number
    of pages whatever the machine, and starting the pass reads no page and never the whole
    table."""
    from fabulor.db import LibraryDB
    real = LibraryDB(db_path=str(tmp_path / "lib.db"))
    locs = [f"/books/loc{i}" for i in range(4)]
    with real._get_conn() as c:
        c.executemany("INSERT INTO books (path, title) VALUES (?, ?)",
                      [(f"{locs[i % 4]}/Book {i:05d}", f"B{i}") for i in range(5000)])
    now = [0.0]
    import time as _time
    from types import SimpleNamespace
    monkeypatch.setattr(cc_mod, "time", SimpleNamespace(
        perf_counter=lambda: now[0], monotonic=_time.monotonic, sleep=_time.sleep))
    reads = {"pages": 0, "rows": 0, "whole": 0}

    class CountingDB:
        def __getattr__(self, name):
            return getattr(real, name)

        def get_fingerprint_page(self, after, limit):
            reads["pages"] += 1
            now[0] += 0.0003
            rows = real.get_fingerprint_page(after, limit)
            reads["rows"] += len(rows)
            return rows

        def get_fingerprint_rows(self, locations=None, paths=None):
            if paths is None:
                reads["whole"] += 1
            return real.get_fingerprint_rows(locations=locations, paths=paths)

    ch = Checker()
    cc = ChangeCheck(CountingDB(), Scanner(), (".mp3",), busy=lambda: False,
                     playing_path=lambda: None, locations=lambda: list(locs), checker=ch,
                     visible=lambda: ("all", f"{locs[0]}/Book 00000"))
    cc.start_passes()
    cc._pass_timer.stop()
    cc._start_pass()
    steps = [dict(reads)]
    while cc._build is not None:
        before = dict(reads)
        cc._build_step()
        steps.append({k: reads[k] - before[k] for k in reads})
    assert sum(len(s[0]) for s in ch.submitted) == 5000
    assert steps[0]["pages"] == 0 and reads["whole"] == 0, steps[0]
    per_step = cc_mod.BUILD_STEP_MS / 0.3            # pages in one step's budget
    assert all(s["pages"] <= int(per_step) + 1 for s in steps[1:]), steps
    assert all(s["rows"] <= (int(per_step) + 1) * cc_mod.BUILD_PAGE for s in steps), steps
    assert len(steps) > 20, len(steps)
    cc.stop()


def test_a_book_with_a_shorter_file_is_read_again_when_it_has_held_still(app, monkeypatch):
    """scanner.recheck_later: its files may never change again, so no check would find it."""
    timers = []
    monkeypatch.setattr(cc_mod.QTimer, "singleShot",
                        lambda ms, *a: timers.append((ms, a[-1])))
    cc, _db, scanner, *_ = _cc([_row("a")])
    timers.clear()
    scanner.recheck_later.emit({f"{LOC}/a": 500.0})
    scanner.recheck_later.emit({f"{LOC}/a": 600.0})      # changed again: a later time
    assert [ms for ms, _ in timers] == [501_000, 601_000]
    timers[0][1]()
    cc._tick()
    assert scanner.calls == [], "the earlier time no longer counts"
    timers[1][1]()
    cc._tick()
    assert [list(c["reread"]) for c in scanner.calls] == [[f"{LOC}/a"]]
