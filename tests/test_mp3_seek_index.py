"""ffmpeg's list of places read in an MP3 must not be thinned out, or a skip back far from where
the file was opened decodes hours of audio first (NOTES.md, 2027-01-01). Real mpv, ao=null."""
import ctypes.util
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

HOURS = 12
FRAME = bytes([0xFF, 0xF3, 0x10, 0xC4]) + bytes(22)       # 8 kbps, 22.05 kHz mono, 26.1 ms


@pytest.fixture
def player(monkeypatch):
    from fabulor import player as player_mod
    real = player_mod.MPV
    monkeypatch.setattr(player_mod, "MPV", lambda *a, **k: real(*a, **{**k, "ao": "null"}))
    p = player_mod.Player(None)
    yield p
    p.terminate()


def test_every_new_mpv_keeps_the_whole_list(player):
    for _ in range(2):
        player._ensure_mpv()
        assert player.instance["demuxer-lavf-o"] == {"indexmem": str(256 * 1024 * 1024)}
        player.terminate()
        assert player.instance is None


def test_a_jump_far_back_in_a_long_mp3_lands_at_once(player, tmp_path):
    book = tmp_path / "long.mp3"
    book.write_bytes(FRAME * int(HOURS * 3600 / (576 / 22050)))
    player._ensure_mpv()
    mpv, landed = player.instance, threading.Event()
    mpv.event_callback("playback-restart")(lambda _event: landed.set())
    mpv.pause = True
    end, target = HOURS * 3600 - 60, HOURS * 3600 * 0.4
    mpv["start"] = str(end)              # loadfile's own options moved between mpv 0.37 and 0.38
    mpv.command("loadfile", str(book))
    assert landed.wait(30)
    assert mpv.time_pos == pytest.approx(end, abs=1)
    landed.clear()
    started = time.monotonic()
    mpv.command_async("seek", target, "absolute+exact")
    assert landed.wait(30), "still decoding its way to the target"
    assert time.monotonic() - started < 3             # over 10 s when thinned out
    assert mpv.time_pos == pytest.approx(target, abs=1)
