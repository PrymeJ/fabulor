"""Undo right after a jump of over a minute in a big MP3: the jump is still loading the file again, and
mpv drops a seek then. The bar showed the old place and the sound played from the jump's (2027-01-01)."""
import ctypes.util
import threading
import time
import types

import pytest

from fabulor.player import Player
from test_skips_across_files import _Mpv, _trap
from test_vt_seek import _no_output_watch  # noqa: F401

LENGTH = 6000.0
FRAME = bytes([0xFF, 0xF3, 0x10, 0xC4]) + bytes(22)       # 8 kbps, 22.05 kHz mono, 26.1 ms


@pytest.fixture(params=["single", "multi"])
def jumping(request, monkeypatch):
    """The player at 2500 s (of its second file), a jump to 5000 s loading the file again."""
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("os.path.getsize", lambda path: 96_000_000)
    p = Player(db=None, config=None)
    p._file_open = p._was_loaded = True
    p.base = 0.0
    if request.param == "multi":
        p.base = LENGTH
        p._virtual_timeline = [{"file_path": f"{n}.mp3", "cumulative_start": n * LENGTH,
                                "duration": LENGTH} for n in range(3)]
        p._current_vt_index, p._file_offset, p._book_duration = 1, LENGTH, 3 * LENGTH
    p._play_target, p._chapter_list = "1.mp3", []
    p.instance, p._cached_pause = _Mpv("1.mp3"), False
    p._on_duration_change("duration", LENGTH)
    p._on_time_pos_change("time-pos", 2500.0)
    p.seek_async(p.base + 5000.0)
    assert p.mp3_seek_reload_pending and p.instance.seeks == []
    p._on_duration_change("duration", None)              # mpv has no file for now
    return p


def opens(p):
    p._on_duration_change("duration", LENGTH)
    p._on_file_loaded(types.SimpleNamespace())
    assert not p.mp3_seek_reload_pending


def lands(p, local):
    p._on_time_pos_change("time-pos", local)
    assert not p.is_seeking and p._seek_target is None and p.time_pos == p.base + local


def test_undo_is_taken_when_the_file_is_open(jumping):
    p = jumping
    p.seek_async(p.base + 2500.0)
    assert p.instance.seeks == [] and len(p.instance.loads) == 1
    assert p.time_pos == p.base + 2500.0 and p.is_seeking
    opens(p)
    assert p.instance.seeks == [2500.0] and p.instance.pause is False
    assert p.time_pos == p._seek_target == p.base + 2500.0
    p._on_time_pos_change("time-pos", 5000.0)            # where the file opened
    assert p.is_seeking and p.time_pos == p.base + 2500.0
    lands(p, 2500.0)


def test_a_late_sample_of_the_place_left_does_not_end_it(jumping):
    p = jumping
    p.seek_async(p.base + 2500.0)
    p._on_time_pos_change("time-pos", 2500.1)            # from before the jump
    opens(p)
    assert p.instance.seeks == [2500.0] and p.is_seeking
    lands(p, 2500.0)


def test_the_newest_place_counts(jumping):
    p = jumping
    for pos in (2500.0, 2510.0, 2600.0):
        p.seek_async(p.base + pos)
    opens(p)
    assert p.instance.seeks == [2600.0]
    lands(p, 2600.0)
    p.seek_async(p.base + 2605.0)
    assert p.instance.seeks == [2600.0, 2605.0]


def test_it_does_not_count_for_a_later_jump(jumping):
    p = jumping
    opens(p)
    assert p.instance.seeks == [] and p.time_pos == p.base + 5000.0
    p.seek_async(p.base + 1000.0)
    opens(p)
    assert p.instance.seeks == [] and p.time_pos == p.base + 1000.0


def test_a_place_in_the_files_last_two_seconds_is_still_refused(jumping):
    p = jumping
    if p.base:
        pytest.skip("there it goes into the next file")
    p.seek_async(LENGTH - 1)
    opens(p)
    assert p.instance.seeks == [] and p.time_pos == 5000.0


def test_undo_into_another_file_wins(jumping):
    p = jumping
    if not p.base:
        pytest.skip("one file")
    p.seek_async(p.base + 2500.0)
    p.seek_async(50.0)                                   # file 0
    opens(p)
    assert p.instance.opened == ["0.mp3"] and p.instance.seeks == [50.0]
    assert p.time_pos == 50.0


@pytest.mark.parametrize("point", [
    ("_mp3_seek_reload_pending", lambda v: v is False), ("_reload_then", lambda v: v is None),
    ("_is_seeking", lambda v: v is False), ("_seek_target", lambda v: v is None)],
    ids=lambda p: p[0])
def test_a_seek_in_the_middle_of_the_hand_over_is_never_lost(jumping, monkeypatch, point):
    """On the main thread, at each step of _on_file_loaded on mpv's. Within a minute of the place
    before it, so that it never loads the file once more."""
    p = jumping
    threads, near = [], 2530.0 if point[0] == "_reload_then" else 5030.0

    def seek():
        t = threading.Thread(target=lambda: p.seek_async(p.base + near))
        t.start()
        t.join(0.2)                                      # held off by the lock, or through
        threads.append(t)

    if point[0] == "_reload_then":
        p.seek_async(p.base + 2500.0)
    p.__dict__["_t" + point[0]] = p.__dict__.pop(point[0])
    _trap(monkeypatch, point[0], point[1], seek)
    opens(p)
    assert len(threads) == 1
    threads[0].join(5)
    assert p.instance.seeks[-1] == near and len(p.instance.loads) == 1
    assert p.is_seeking and p._seek_target == p.time_pos == p.base + near


@pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")
def test_with_real_mpv(monkeypatch, tmp_path):
    from fabulor import player as player_mod
    real = player_mod.MPV
    monkeypatch.setattr(player_mod, "MPV", lambda *a, **k: real(*a, **{**k, "ao": "null"}))
    book = tmp_path / "long.mp3"
    book.write_bytes(FRAME * int(6 * 3600 / (576 / 22050)))
    p = player_mod.Player(None)

    def until(cond, s=10):
        end = time.monotonic() + s
        while not cond() and time.monotonic() < end:
            time.sleep(0.005)
        return cond()

    try:
        p._ensure_mpv()
        p._play_target = str(book)
        p.instance.command("loadfile", str(book))
        assert until(lambda: p._file_open and p.raw_position is not None and p._cached_duration)
        p.pause = True
        here = 3000.0
        p.seek_async(here)
        assert until(lambda: not p.is_seeking and not p.mp3_seek_reload_pending)
        for after in (0, 0, 0.005, 0.02, 0.05, 0.2):
            p.seek_async(12000.0)
            time.sleep(after)
            p.seek_async(here)
            assert until(lambda: not p.is_seeking and not p.mp3_seek_reload_pending)
            time.sleep(0.3)                              # what mpv itself says, settled
            assert p.instance.time_pos == pytest.approx(here, abs=1), after
            assert p.time_pos == pytest.approx(here, abs=1), after
    finally:
        p.terminate()
