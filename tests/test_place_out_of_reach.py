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


@pytest.mark.parametrize("length, target, goes_on", [(30.0, 110.0, False), (30.0, 80.0, True),
                                                     (60.0, 110.0, True), (59.0, 118.5, True)])
def test_only_a_cut_file_with_the_seek_past_its_end_is_no_end(length, target, goes_on):
    p = player()
    p._virtual_timeline = [{"file_path": f"{n}.mp3", "cumulative_start": n * 60.0,
                            "duration": 60.0} for n in range(3)]
    p._current_vt_index, p._file_offset = 1, 60.0
    p.instance = _FakeMpv(path="1.mp3")
    p.instance.duration, p.instance.pause = length, True
    p._is_seeking, p._seek_target = True, target
    p._advance_or_finish()
    assert (p._current_vt_index == 2) is goes_on
