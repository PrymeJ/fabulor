"""A long MP3 seek reloads the file with ``loadfile ... start=``, whose arguments differ before
and after mpv 0.38 (an index argument was added). Sending the newer form to 0.37 raised, and
nothing cleared the state set for the reload: playback paused, the bars frozen (2026-12-29)."""
import ctypes.util
import os

import pytest

from fabulor.player import Player

from test_realapp_open_recovery import _run


class _Mpv:
    chapter_list = []

    def __init__(self, version, refuse=False):
        self.mpv_version_tuple, self.refuse = version, refuse
        self.sent, self.seeks, self.pause = [], [], False

    def command(self, *args):
        self.sent.append(args)
        if self.refuse:
            raise ValueError("Invalid value for mpv parameter")

    def command_async(self, *args):
        self.seeks.append(args)


def _player(mpv, path="/b/a.mp3", paused=False):
    p = Player(db=None, config=None)
    p.instance, p._play_target = mpv, path
    p._cached_duration, p._cached_time_pos, p._cached_pause = 600.0, 5.0, paused
    return p


@pytest.mark.parametrize("version, index", [
    ((0, 37, 0), ()), ((0, 38, 0), ("0",)), ((0, 42, 0), ("0",)), ((1, 0, 0), ("0",))])
@pytest.mark.parametrize("name, sent", [
    ("/b/a.mp3", "/b/a.mp3"), (os.fsdecode(b"/b/caf\xe9.mp3"), b"/b/caf\xe9.mp3")])
def test_the_arguments_match_the_mpv_version(version, index, name, sent):
    mpv = _Mpv(version)
    _player(mpv, name).seek_async(200.0)
    assert mpv.sent == [("loadfile", sent, "replace", *index, "start=200.0")]


@pytest.mark.parametrize("paused", [False, True])
def test_a_refused_reload_seeks_in_place_and_leaves_nothing_behind(paused):
    mpv = _Mpv((0, 42, 0), refuse=True)
    p = _player(mpv, paused=paused)
    p.seek_async(200.0)
    assert mpv.seeks == [("seek", 200.0, "absolute+exact")]
    assert mpv.pause is paused
    assert not p.mp3_seek_reload_pending and not p.mp3_seek_visual_lock
    p._on_time_pos_change("time-pos", 200.1)
    assert not p.is_seeking and p._seek_target is None


def test_a_refused_reload_in_a_multi_file_book_seeks_inside_its_file():
    mpv = _Mpv((0, 42, 0), refuse=True)
    p = _player(mpv)
    p._file_offset = 1000.0
    p._mp3_stop_and_load(1200.0, file_path="/b/2.mp3", local_pos=200.0)
    assert mpv.seeks == [("seek", 200.0, "absolute+exact")]
    assert p._seek_target == 1200.0 and p.time_pos == 1200.0


@pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")
@pytest.mark.parametrize("kind", ["native", "refused"])
def test_long_seeks_and_the_restore_land_in_the_real_app(tmp_path_factory, kind):
    r = _run(f"long_mp3_seek_{kind}", tmp_path_factory)
    assert r["errors"] == []
    assert r["loaded"] and r["played"]
    assert r["sent"] == (4 if r["mpv"] >= [0, 38, 0] else 3)
    for key, pos, paused in (("playing", 200, False), ("paused", 400, True),
                             ("restored", 400, True)):
        s = r[key]
        assert pos - 1 <= s["pos"] <= pos + 5 and pos - 1 <= s["raw"] <= pos + 5, key
        assert s["paused"] is paused, key
        assert not (s["seeking"] or s["reload_pending"] or s["lock"]), key
    assert r["playing_later"]["raw"] > r["playing"]["raw"] + 0.5
    assert r["stored"]["config"] == pytest.approx(400, abs=2)
