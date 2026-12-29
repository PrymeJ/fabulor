"""A multi-file seek never lands in a file's last 2 s (Player._vt_keep_off_file_ends): forward
it goes to the next file's start plus 0.05 s, backward just before the zone, and the last file
keeps today's refusal. Pryme, 2026-12-23: opening at 119 in files of 60, 60 and 30 s played
02.mp3 from its start."""
import pytest

from fabulor.player import _NEXT_FILE_MARGIN_S as M, Player


@pytest.fixture(autouse=True)
def _no_output_watch(monkeypatch):
    """The fake mpv has no event thread for StuckWatch; test_audio_recovery.py covers it."""
    monkeypatch.setattr(Player, "watch_output_open", lambda self, seconds=4.0: None)


class _Mpv:
    def __init__(self):
        self.seeks, self.plays, self.pause = [], [], False

    def command_async(self, *args):
        self.seeks.append(args[1])

    def play(self, path):
        self.plays.append(path)


def _player(at, files=(60.0, 60.0, 30.0)):
    p = Player(db=None, config=None)
    p.instance = _Mpv()
    p._play_target = "x.m4a"
    timeline, cum = [], 0.0
    for i, d in enumerate(files):
        timeline.append({"file_path": __file__,
                         "cumulative_start": cum, "duration": d})
        cum += d
    p._virtual_timeline = timeline
    p._chapter_list = [{"time": f["cumulative_start"]} for f in timeline]
    p._book_duration = cum
    i = p._resolve_vt_index(at)
    p._current_vt_index, p._file_offset = i, timeline[i]["cumulative_start"]
    p._cached_time_pos = at - p._file_offset
    p._logical_pos = at
    return p


@pytest.mark.parametrize("start,target,landed,index", [
    (0.0, 119.0, 120.0 + M, 2),          # opening at 119: the start of 03, not of 02
    (100.0, 118.5, 120.0 + M, 2),        # a skip forward into the zone
    (100.0, 117.9, 117.9, 1),            # just outside it: untouched
    (50.0, 59.0, 60.0 + M, 1),           # forward into its own file's zone: the next file
])
def test_forward_goes_to_the_next_files_start(start, target, landed, index):
    p = _player(start)
    p.seek_async(target)
    assert p._seek_target == pytest.approx(landed)
    assert p._current_vt_index == index


def test_repeated_short_rewinds_are_not_trapped():
    """From just after 03's start, 1 s rewinds: the first lands just before 02's zone, the
    next ones keep going back."""
    p = _player(120.5)
    seen = []
    for _ in range(4):
        p.seek_async(p.time_pos - 1.0)
        seen.append(round(p._seek_target, 2))
        p._logical_pos = p._seek_target            # the seek settled there
    assert seen == [round(120.0 - 2.0 - M, 2), round(117.95 - 1, 2), round(116.95 - 1, 2),
                    round(115.95 - 1, 2)]
    assert p._current_vt_index == 1


def test_the_last_files_end_is_still_refused():
    p = _player(140.0)
    p.seek_async(149.0)
    assert p.instance.seeks == [] and p.instance.plays == []
    assert not p.is_seeking


def test_a_file_shorter_than_the_zone_is_passed_over_forward():
    p = _player(0.0, files=(60.0, 1.5, 60.0))
    p.seek_async(59.0)
    assert p._seek_target == pytest.approx(61.5 + M)
    assert p._current_vt_index == 2
