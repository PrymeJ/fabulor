"""Which saved places are held because the book's files don't reach them (Player.place_out_of_reach).
In the real window: test_realapp_cut_files.py."""
import types

import pytest

from fabulor.player import Player
from test_vt_seek import _FakeMpv, _no_output_watch  # noqa: F401


def player(reads=None, finished=False, kept_end=None):
    kept = None if kept_end is None else {"file": "01.mp3", "offset": 80.0, "end": kept_end}
    p = Player(db=types.SimpleNamespace(is_book_finished=lambda i: finished),
               config=types.SimpleNamespace(get_kept_position=lambda i: kept))
    p._cached_duration = reads
    return p


@pytest.mark.parametrize("pos, stored, reads, finished, kept_end, held", [
    (80, 100, 100, False, None, False),          # healthy
    (0, 100, 50, False, None, False),            # not started
    (30, 100, 50, False, None, False),           # cut, but past the place
    (80, 100, 50, False, None, True),            # cut
    (80, 100, 81, False, None, True),            # cut just past it: a seek there is refused
    (80, 100, 50, True, None, True),             # finished once, listened to again
    (99.5, 100, 50, True, None, False),          # finished, at its end: stays there
    (98.03, 100.05, 100.0, False, None, False),  # healthy, mpv measures a little less
    (101.5, 100, 101.5, False, None, False),     # healthy at its end, mpv measures more
    (104, 100, 104, False, None, False),
    (80, 50, 50, False, 50, True),               # cut and accepted
    (80, 50, 50, True, 50, True),
    (50.5, 50, 50, True, 50, True),              # only just past it
    (100.2, 100, 100, True, 50, False),          # whole again since: that kept place is old
    (130, 47, 47, False, None, True),            # reads as too short
    (130, 47, 47, True, None, False),            # the same, finished: at its end
    (80, 50, None, False, 50, True),             # mpv's length not known yet
    (80, 100, None, False, None, False),
])
def test_which_places_are_held(pos, stored, reads, finished, kept_end, held):
    book = types.SimpleNamespace(id=1, progress=pos, duration=stored)
    assert bool(player(reads, finished, kept_end).place_out_of_reach(book)) is held


def test_a_held_place_stands_until_a_seek_that_can_land():
    p = player(50.0)
    p.instance = _FakeMpv(path="01.mp3")
    p.hold_place(80.0, 100.0)
    p._on_time_pos_change("time-pos", 0.0)
    p._on_time_pos_change("time-pos", 7.0)
    p.pause = False
    p._advance_or_finish()
    p.seek_async(90.0)
    assert (p.time_pos, p.duration, p.eof_reached, p.is_seeking) == (80.0, 100.0, False, False)
    assert p.instance.commands == [] and p.held_place is not None
    p.seek_async(30.0)
    assert (p.time_pos, p.duration, p.held_place) == (30.0, 50.0, None) and p.is_seeking


def three_files(monkeypatch, stored=60.0, at=0, size=1000):
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("os.path.getsize", lambda path: size)
    p = player()
    p._virtual_timeline = [{"file_path": f"{n}.mp3", "cumulative_start": n * stored,
                            "duration": stored} for n in range(3)]
    p._book_duration = 3 * stored
    p._current_vt_index, p._file_offset = at, at * stored
    p.instance = _FakeMpv(path=f"{at}.mp3")
    p._file_open, p._chapter_list = True, []
    return p


def ends(p, length, at):
    """mpv stands at the end of the open file, paused."""
    p.instance.duration, p.instance.pause = length, True
    p._on_duration_change("duration", length)
    p._on_time_pos_change("time-pos", at)
    p._advance_or_finish()


@pytest.mark.parametrize("length, target, goes_on", [(30.0, 110.0, False), (30.0, 80.0, True),
                                                     (60.0, 110.0, True), (59.0, 118.5, True)])
@pytest.mark.parametrize("echo", [False, True])
def test_only_a_cut_file_with_the_seek_past_its_end_is_no_end(monkeypatch, echo, length, target,
                                                              goes_on):
    """echo: mpv 0.37 first reports the place asked for as its position, so the seek settles."""
    p = three_files(monkeypatch, at=1)
    p._sought = p._seek_target = target
    p._is_seeking = True
    if echo:
        p._on_time_pos_change("time-pos", target - 60.0)
        assert not p.is_seeking
    ends(p, length, length)
    assert (p._current_vt_index == 2) is goes_on
    assert p.seek_fell_short is not goes_on


@pytest.mark.parametrize("target, index", [(110.0, 1), (170.0, 2)])
def test_a_seek_from_another_file_past_a_cut_settles_on_the_echo(monkeypatch, target, index):
    p = three_files(monkeypatch)
    p.seek_async(target)
    p._on_time_pos_change("time-pos", 55.0)          # a late sample of the file before
    p.instance.path = f"{index}.mp3"
    p._on_file_loaded(None)
    p._on_time_pos_change("time-pos", 50.0)
    assert not p.is_seeking and p._seek_target is None
    ends(p, 30.0, 30.0)
    assert (p._current_vt_index, p.eof_reached, p.time_pos) == (index, False, target)
    p.seek_async(target - 40.0)                      # into what is there: its end is an end
    p._on_time_pos_change("time-pos", 10.0)
    ends(p, 30.0, 30.0)
    assert p._current_vt_index == 2 and p.eof_reached is (index == 2)


def test_a_long_seek_in_a_big_cut_file_lands_when_it_is_loaded_again(monkeypatch):
    p = three_files(monkeypatch, stored=6000.0, at=2, size=96_000_000)
    p.instance.mpv_version_tuple = (0, 42, 0)
    p.instance.command = lambda *args: None
    p._on_time_pos_change("time-pos", 500.0)
    p.seek_async(16500.0)
    assert p.mp3_seek_reload_pending
    p._on_file_loaded(None)
    assert not p.is_seeking
    p._on_duration_change("duration", None)
    p._on_time_pos_change("time-pos", 4500.0)        # the place asked for, then the cut end
    p._on_time_pos_change("time-pos", 3000.0)
    ends(p, 3000.0, 3000.0)
    assert (p.eof_reached, p.time_pos, p.seek_fell_short) == (False, 16500.0, True)


def test_a_healthy_file_that_reads_as_too_short_ends_where_its_sound_does(monkeypatch):
    """Varying bitrate, no length header: 417 s stored, mpv says 118, and it is 104.7. A seek to
    its last 2 s is played, so what follows is a real end though mpv's length is short of it."""
    p = three_files(monkeypatch, stored=417.0, at=1)
    p.seek_async(417.0 + 103.5)
    p._on_time_pos_change("time-pos", 103.5)
    p._on_time_pos_change("time-pos", 103.48)        # the landing
    p._on_time_pos_change("time-pos", 104.1)
    ends(p, 104.7, 104.7)
    assert p._current_vt_index == 2 and not p.seek_fell_short


class Host:
    """The window, as UnreadableFileNotice sees it."""
    def __init__(self, p):
        self.p, self._wants_playing, self.resumed, self.banner = p, True, 0, None

    def _current_book_id(self): return 1
    def unreadable_may_judge(self): return True
    def unreadable_files_all_read(self): return True
    def unreadable_banner_up(self): return self.banner is not None
    def audio_banner_blocked_by(self): return None
    def audio_banner_text(self): return None
    def unreadable_show_banner(self, text): self.banner = text
    def unreadable_change_banner(self, text): self.banner = text
    def unreadable_hide_banner(self): self.banner = None
    def unreadable_stopped(self): self._wants_playing = False

    def _resume_playback(self):
        self.resumed += 1
        self.p._cached_pause = False


@pytest.mark.parametrize("ticks", [0, 1])
@pytest.mark.parametrize("then", ["undo", "undo, paused", "undo to another end", "nothing"])
def test_undo_before_the_banner_plays_on(monkeypatch, ticks, then):
    from fabulor.unreadable_file import UnreadableFileNotice
    p = three_files(monkeypatch, at=1)
    p._on_duration_change("duration", 30.0)
    at_end = [True]
    p.instance.command_async = lambda *a: types.SimpleNamespace(
        done=lambda: True, result=lambda answer="yes" if at_end[0] else "no": answer)
    host = Host(p)
    notice = UnreadableFileNotice(host, p)
    p._sought = p._logical_pos = 110.0               # asked for, and settled on mpv's echo
    p._cached_pause = True
    ends(p, 30.0, 30.0)
    for _ in range(ticks):
        notice.tick()
    if then != "nothing":
        p._sought = p._logical_pos = p._last_raw_global = 70.0
        at_end[0] = then == "undo to another end"
        host._wants_playing = then != "undo, paused"
    for _ in range(6):
        notice.tick()
    assert host.resumed == (then == "undo")
    assert (host.banner is not None) is (then in ("nothing", "undo to another end"))


def test_the_pause_of_a_long_seek_from_an_end_is_no_end(monkeypatch):
    """The reload pauses mpv while it still stands at the end the seek leaves."""
    p = three_files(monkeypatch, stored=6000.0, at=1, size=96_000_000)
    p.instance.mpv_version_tuple = (0, 42, 0)
    p.instance.command = lambda *args: None
    p.instance.time_pos = p.instance.duration = 3000.0
    p._on_time_pos_change("time-pos", 3000.0)
    p.seek_async(7200.0)
    p._on_pause_test("pause", True)
    assert (p._current_vt_index, p.time_pos, p.eof_reached) == (1, 7200.0, False)


# --- Undo after leaving a held place (2026-12-31): it asked for a seek that is refused, and nothing
# happened, with the place already saved over.

def left_a_held_place(to=30.0):
    p = player(50.0)
    p.instance = _FakeMpv(path="01.mp3")
    p.hold_place(80.0, 100.0)
    p.save_seek_position(80.0, to, 3, threshold=0)
    p.seek_async(to)
    return p


def test_undo_holds_the_place_again_with_the_reload_still_under_way():
    p = left_a_held_place()
    p._mp3_seek_reload_pending = p._mp3_seek_was_playing = True      # Undo 100 ms after the click
    commands = len(p.instance.commands)
    assert p.undo_seek() is True
    p._on_file_loaded(None)
    p._on_time_pos_change("time-pos", 30.0)
    assert (p.time_pos, p.duration, p.held_place) == (80.0, 100.0, (80.0, 100.0))
    assert p.instance.pause is True and not p.is_seeking
    assert len(p.instance.commands) == commands


def test_undo_is_a_plain_seek_once_the_place_reads():
    p = left_a_held_place()
    p._cached_duration = 100.0
    assert p.undo_seek() is False
    assert p.held_place is None and p._seek_target == 80.0


@pytest.mark.parametrize("save_first", [True, False])        # the bar, and the skip buttons
def test_a_small_seek_leaves_the_held_place_undos_target(save_first):
    p = left_a_held_place()
    if save_first:
        p.save_seek_position(30.0, 20.0, 3, threshold=0)
    p.seek_async(20.0)
    if not save_first:
        p.save_seek_position(30.0, 20.0, 3, threshold=0)
    assert p.undo_seek() is True and p.held_place == (80.0, 100.0)


def test_the_place_is_dropped_by_a_new_target_the_offers_end_and_another_book():
    p = left_a_held_place()
    p._last_undo_click_time -= 10                            # the window is over
    p.seek_async(20.0)
    p.save_seek_position(30.0, 20.0, 3, threshold=0)
    assert p._left_place is None
    p.undo_seek()
    assert (p.held_place, p.time_pos) == (None, 30.0), "back to where the second seek began"

    p = left_a_held_place()
    p.forget_left_place()
    assert p.undo_seek() is False and p.held_place is None
    p = left_a_held_place()
    p.forget_undo()
    assert p.undo_seek() is False and p.time_pos == 30.0


@pytest.mark.parametrize("length, under_way", [(60.0, True), (30.0, False)])
def test_only_a_seek_past_a_cut_lets_the_bars_move_before_it_lands(monkeypatch, length, under_way):
    p = three_files(monkeypatch, at=1)
    p._on_duration_change("duration", length)
    p.seek_async(110.0)
    assert p.is_seeking and p.seek_under_way is under_way


@pytest.mark.parametrize("multi", [False, True])
def test_undo_puts_a_finished_book_back_at_its_end_without_a_seek(monkeypatch, multi):
    p = three_files(monkeypatch, at=2) if multi else player(180.0)
    p.instance = _FakeMpv(path="2.mp3")
    p._file_open, p._eof, p._logical_pos = True, True, 180.0
    p.save_seek_position(180.0, 20.0, 3, threshold=0)
    p.seek_async(20.0)
    assert not p.eof_reached
    asked = (list(p.instance.commands), list(p.instance.play_calls))
    assert p.undo_seek() is True                     # 100 ms later: the seek is still under way
    p._on_file_loaded(None)
    p._on_time_pos_change("time-pos", 20.0)
    assert (p.eof_reached, p.time_pos, p.is_seeking) == (True, 180.0, False)
    assert (p.instance.commands, p.instance.play_calls) == asked and p.instance.pause is True


def test_a_book_that_was_not_finished_gets_no_end_from_undo():
    p = player(180.0)
    p.instance = _FakeMpv(path="1.mp3")
    p._logical_pos = 179.0
    p.save_seek_position(179.0, 20.0, 3, threshold=0)
    p.seek_async(20.0)
    assert p.undo_seek() is False
    assert not p.eof_reached and p.instance.commands[-1][1] == 20.0
