"""mpv names a seek's target at once and then decodes its way there, for seconds in a big file with
few known places. The app must not take that for a lost sound output. Real mpv, ao=null."""
import ctypes.util
import time
from types import SimpleNamespace

import pytest

from fabulor.audio_recovery import AudioRecovery, IDLE

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

HOURS = 12
FRAME = bytes([0xFF, 0xF3, 0x10, 0xC4]) + bytes(22)       # 8 kbps, 22.05 kHz mono, 26.1 ms


def _wait(cond, s):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.02)
    return cond()


def test_a_seek_of_several_seconds(monkeypatch, tmp_path):
    from fabulor import player as player_mod
    real = player_mod.MPV
    monkeypatch.setattr(player_mod, "MPV", lambda *a, **k: real(*a, **{**k, "ao": "null"}))
    monkeypatch.setattr(player_mod, "_SEEK_INDEX_BYTES", 64 * 1024)      # few places: a slow seek
    book = tmp_path / "long.mp3"
    book.write_bytes(FRAME * int(HOURS * 3600 / (576 / 22050)))
    p = player_mod.Player(None)
    try:
        p._ensure_mpv()
        p._observe_output()
        p.load_undecided = False
        p.instance["start"] = str(HOURS * 3600 - 60)
        p.instance.pause = False
        p.instance.command("loadfile", str(book))
        assert _wait(lambda: (p.raw_position or 0) > HOURS * 3600 - 59.5, 30)
        assert not p.mpv_seeking
        found, checked = [], []
        host = SimpleNamespace(
            audio_should_be_moving=lambda: not p.is_seeking and p._seek_target is None,
            audio_pause_session=lambda at: found.append(at),
            audio_banner_text=lambda: None, audio_hide_banner=lambda: None,
            audio_paused=lambda: False, audio_book_id=lambda: 7)
        rec = AudioRecovery(host, p, check=lambda *a: checked.append(a))
        target = HOURS * 3600 * 0.3
        p._is_seeking, p._seek_target = True, target
        p.instance.command_async("seek", target, "absolute+exact")
        still = 0
        for _ in range(60):
            rec.tick()
            time.sleep(0.2)
            still += p.mpv_seeking
            if still and not p.mpv_seeking:
                break
        assert still >= 12, "the seek was too quick to show anything"
        assert not p.is_seeking                          # the app took it for landed long before
        assert (found, checked, rec.state) == ([], [], IDLE)
    finally:
        p.terminate()
