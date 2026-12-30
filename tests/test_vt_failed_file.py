"""A multi-file book after one of its files didn't open: position, seeks, Next and Previous.
Real-window counterparts: the skip_* scenarios in test_realapp_unreadable.py (2026-12-30)."""
import types

import pytest

from fabulor.player import Player
from test_vt_seek import _FakeEndFileEvent, _FakeMpv, _no_output_watch  # noqa: F401

FILES = [{"file_path": f"{n}.mp3", "cumulative_start": n * 100.0, "duration": 100.0}
         for n in range(4)]
ERROR = 4


@pytest.fixture
def player():
    p = Player(db=None, config=None)
    p._virtual_timeline = FILES
    p._chapter_list = [{"time": f["cumulative_start"]} for f in FILES]
    p._book_duration = 400.0
    p.instance = _FakeMpv(path="0.mp3")
    p.failures = []
    p.announced = []
    p.load_failed.connect(p.failures.append)
    p.chapter_changed.connect(p.announced.append)
    p._was_loaded = True
    return p


def at(p, pos):
    """The book at rest at a position, its file open."""
    p._current_vt_index = int(pos // 100)
    p._file_offset = p._current_vt_index * 100.0
    p._cached_time_pos = pos - p._file_offset
    p._logical_pos = pos


def fail(p):
    p._on_end_file(_FakeEndFileEvent(ERROR))


def opens(p):
    p._on_file_loaded(event=types.SimpleNamespace())


def played_into(p, index):
    """The book played up to this file, and it doesn't open."""
    at(p, index * 100.0 - 0.1)
    p._current_vt_index = index
    p._file_offset = index * 100.0
    p._on_time_pos_change("time-pos", 99.9)      # late sample of the file before
    fail(p)


def test_nothing_changes_while_every_file_opens(player):
    at(player, 150.0)
    player.next_chapter()
    assert player._vt_failed_at is None and player._chapter_nav_pos() == player.time_pos
    opens(player)
    player._on_time_pos_change("time-pos", player._seek_target - 200.0)
    assert not player.is_seeking and player._current_vt_index == 2
    player.previous_chapter()
    assert player._vt_failed_at is None and player.failures == []


def test_a_late_sample_of_the_file_before_leaves_no_seek_target_behind(player):
    """Next twice, the second in the new file's first second: a last sample of that file, read
    with the next one's offset, is within a second of the target (Pryme's log, 2026-12-31)."""
    at(player, 100.4)
    player.next_chapter()
    player._on_time_pos_change("time-pos", 0.4)      # file 1's: the seek counts as landed
    opens(player)
    assert player.is_seeking and player.time_pos == player._seek_target
    player._on_time_pos_change("time-pos", 0.0)
    player._file_open = True
    assert not player.is_seeking and player._seek_target is None
    assert player.time_pos == pytest.approx(200.35)


def test_a_seek_within_an_open_file_opens_nothing(player, tmp_path):
    f = tmp_path / "1.mp3"
    f.write_bytes(bytes(1000))
    player._virtual_timeline = [dict(e) for e in FILES]
    player._virtual_timeline[1]["file_path"] = str(f)
    at(player, 150.0)
    player.seek_async(120.0)
    assert player.instance.play_calls == [] and len(player.instance.commands) == 1


def test_playing_into_a_bad_file_stops_at_its_start(player):
    played_into(player, 1)
    assert player.time_pos == 100.0 and not player.is_seeking
    assert player.failures and player.announced[-1] == 1


def test_late_samples_after_the_failure_change_nothing(player):
    played_into(player, 1)
    chapters = list(player.announced)
    player._on_time_pos_change("time-pos", 99.9)
    assert player.time_pos == 100.0 and player.announced == chapters


def test_a_failed_seek_leaves_the_book_where_it_was(player):
    at(player, 50.0)
    player.seek_async(250.0)
    fail(player)
    assert player.time_pos == 50.0 and not player.is_seeking and player.announced[-1] == 0


def test_two_seeks_at_once_into_bad_files_return_to_where_the_first_began(player):
    at(player, 50.0)
    player.seek_async(150.0)
    player.seek_async(250.0)
    fail(player)
    assert player.time_pos == 50.0


def test_a_seek_into_the_failed_file_tries_to_open_it(player):
    played_into(player, 1)
    assert player.can_seek
    player.seek_async(130.0)
    assert player.instance.play_calls == ["1.mp3"]
    fail(player)
    assert player.time_pos == 100.0 and not player.is_seeking and len(player.failures) == 2


def test_a_file_that_opens_ends_it(player):
    played_into(player, 1)
    player.seek_async(130.0)
    opens(player)
    assert player._vt_failed_at is None and player.is_seeking and player._seek_target == 130.0
    player._on_time_pos_change("time-pos", 30.0)
    assert not player.is_seeking and player.time_pos == 130.0


def test_a_skip_made_as_a_file_fails_still_settles(player):
    at(player, 50.0)
    player.seek_async(150.0)
    player.seek_async(250.0)
    fail(player)                                 # the first one's failure arrives late
    opens(player)
    player._on_time_pos_change("time-pos", 50.0)
    assert not player.is_seeking and player.time_pos == 250.0


def test_next_and_previous_get_past_two_bad_files_in_a_row(player):
    played_into(player, 1)
    player.next_chapter()
    fail(player)
    assert player.time_pos == 100.0
    player.next_chapter()
    assert player.instance.play_calls == ["2.mp3", "3.mp3"]

    opens(player)
    player._on_time_pos_change("time-pos", player._seek_target - 300.0)
    at(player, 350.0)
    player.instance.play_calls.clear()
    for _ in range(2):
        player.seek_async(player._chapter_nav_pos() - 100.0)
        fail(player)
        assert player.time_pos == pytest.approx(350.0)
    assert player.instance.play_calls == ["2.mp3", "1.mp3"]


@pytest.mark.parametrize("saved, opened, reported", [(250.0, ["2.mp3"], 0), (30.0, [], 1)])
def test_a_bad_first_file_matters_only_to_a_position_in_it(player, monkeypatch, saved, opened,
                                                           reported):
    monkeypatch.setattr("fabulor.player.os.path.exists", lambda path: True)
    player._was_loaded = False
    player._vt_restore_pending = saved
    fail(player)
    assert player.instance.play_calls == opened and len(player.failures) == reported
    assert player.time_pos == saved


def test_a_first_file_that_is_gone_is_reported(player):
    player._was_loaded = False
    player._vt_restore_pending = 250.0
    fail(player)
    assert player.instance.play_calls == [] and len(player.failures) == 1
    assert player.time_pos == 250.0


def test_a_lost_sound_output_is_not_a_bad_file(player):
    at(player, 150.0)
    player._on_end_file(_FakeEndFileEvent(ERROR, Player.AUDIO_OUTPUT_FAILED.encode()))
    assert player._vt_failed_at is None and player.time_pos == 150.0


def test_a_new_book_starts_clean(player, monkeypatch):
    played_into(player, 1)
    for name in ("_ensure_mpv", "_observe_output"):
        monkeypatch.setattr(player, name, lambda: None)
    monkeypatch.setattr("fabulor.player.OutputCheck", lambda: None)
    monkeypatch.setattr("fabulor.player.threading.Thread",
                        lambda *a, **k: types.SimpleNamespace(start=lambda: None))
    player.load_book("/nowhere")
    assert player._vt_failed_at is None and player._seek_from is None
