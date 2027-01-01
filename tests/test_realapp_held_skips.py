"""Held skips in a multi-file book of big MP3s, in the REAL MainWindow with real mpv: none loads a file
again, none is lost at a file boundary, and Undo goes back to where they began (2027-01-01). Each
scenario runs tests/realapp_driver.py in its own process, on made-up MP3s."""
import ctypes.util

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


@pytest.mark.parametrize("state", ["playing", "paused"])
@pytest.mark.parametrize("part, names", [
    ("inside", ["inside 1"] * 2 + ["inside 2"] * 2 + ["inside 3"] * 2 + ["button", "jump"]),
    ("across", ["across", "undo after", "undo while opening"] * 3)])
def test_held_skips_and_undo(tmp_path_factory, part, names, state):
    log = _run(f"held_skips_{part}_{state}", tmp_path_factory)["log"]
    assert [s["what"] for s in log] == names
    for s in log:
        assert s["settled"] and s["paused"] is (state == "paused"), s
        # Playback goes on while the skips are made, and until the place is read.
        ahead = s["took"] + 1.5 if state == "playing" else 0.1
        assert -0.1 <= s["shown"] - s["asked"] <= ahead, s
        assert abs(s["mpv"] - s["now"]) < 0.6, s
        assert abs(s["bar"] - s["now"]) < 10, s
        assert s["file"] == int(s["now"] // 2750) + 1 and s["chapter"].endswith(str(s["file"])), s
        assert s["reloads"] == (s["what"] == "jump"), s
        if s["what"].startswith("undo"):
            assert s["skips"] == 1, s
        if s["what"] == "undo after":
            assert s["offered"], s
