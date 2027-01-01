"""A right click on the progress bar goes there and plays. Over a minute away in a big MP3 the seek loads
the file again, and the reload used to put back the pause from before the click when it finished
after the click's own unpause (2026-12-31; on mpv 0.37 on some machines every time)."""
import ctypes.util
import types

import pytest

from fabulor.player import Player
from test_realapp_open_recovery import _run


class _Mpv:
    """``between``: called once, just before the next write of ``pause`` takes effect."""
    path, chapter_list, mpv_version_tuple = "1.mp3", [], (0, 42, 0)

    def __init__(self):
        self._pause, self.between = True, None

    @property
    def pause(self):
        return self._pause

    @pause.setter
    def pause(self, value):
        between, self.between = self.between, None
        if between:
            between()
        self._pause = value

    def command(self, *args):
        pass

    def command_async(self, *args):
        pass


@pytest.fixture(params=["single", "multi"])
def reloading(request, monkeypatch):
    """-> start(playing): the player, with a long seek's reload under way."""
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("os.path.getsize", lambda path: 96_000_000)

    def start(playing):
        p = Player(db=None, config=None)
        p.instance, p._play_target, p._file_open = _Mpv(), "1.mp3", True
        p._cached_duration, p._chapter_list = 6000.0, []
        here = 100.0
        if request.param == "multi":
            p._virtual_timeline = [{"file_path": f"{n}.mp3", "cumulative_start": n * 6000.0,
                                    "duration": 6000.0} for n in range(3)]
            p._current_vt_index, p._file_offset, p._book_duration = 1, 6000.0, 18000.0
            here = 6100.0
        p._on_time_pos_change("time-pos", 100.0)
        p.instance.pause = p._cached_pause = not playing
        p.seek_async(here + 3000)
        assert p.mp3_seek_reload_pending and p.instance.pause
        return p
    return start


def loaded(p):
    p._on_file_loaded(types.SimpleNamespace())
    assert not p.mp3_seek_reload_pending


@pytest.mark.parametrize("before", [False, True])
@pytest.mark.parametrize("wanted", [False, True])
@pytest.mark.parametrize("order", ["asked first", "loaded first", "during"])
def test_what_was_asked_for_last_holds(reloading, before, wanted, order):
    """Play or Pause after the seek, before, after and in the middle of the reload's own write."""
    p = reloading(playing=before)
    if order == "asked first":
        p.pause = not wanted
    if order == "during":
        p.instance.between = lambda: setattr(p, "pause", not wanted)
    loaded(p)
    if order == "loaded first":
        p.pause = not wanted
    assert p.instance.pause is not wanted


@pytest.mark.parametrize("before", [False, True])
def test_a_seek_alone_keeps_the_play_state(reloading, before):
    p = reloading(playing=before)
    loaded(p)
    assert p.instance.pause is not before


def test_an_earlier_play_or_pause_does_not_count_for_a_later_reload(reloading):
    p = reloading(playing=True)
    loaded(p)
    p.pause = False
    p._cached_pause = p.instance.pause = True        # paused since, by mpv's own report
    p.seek_async(p.time_pos - 2000)
    loaded(p)
    assert p.instance.pause


def test_a_play_while_there_is_no_sound_output_starts_nothing(reloading):
    p = reloading(playing=False)
    p._silent = True
    p.pause = False
    loaded(p)
    assert p.instance.pause


@pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")
@pytest.mark.parametrize("kind", ["single", "multi"])
def test_a_right_click_plays_in_both_orders_in_the_real_app(tmp_path_factory, kind):
    log = _run(f"right_click_{kind}", tmp_path_factory)["log"]
    assert len(log) == (8 if kind == "single" else 16)
    for s in log:
        plays = "right" in s["what"] or "playing" in s["what"]
        assert s["paused"] is s["shown"] is (not plays), s
        assert s["wants"] is s["counting"] is plays, s
        assert -1 <= s["pos"] - s["asked"] <= 5, s
        assert (s["moved"] > 0.2) is plays, s
        other = "another file" in s["what"] or "back" in s["what"]
        assert ("reload" in s["events"]) is not other, s
        if s["order"]:
            at = {e: s["events"].index(e) for e in ("unpaused", "loaded")}
            assert (at["unpaused"] < at["loaded"]) is (s["order"] == "unpause first"), s
