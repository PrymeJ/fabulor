"""Backward-seek compensation in the real app: skipping back soon after a sprint starts.

Pryme, 2026-12-29, at 1x: 5s skips added a random 0 to 3s and a 1 min skip 1 or 2s, so the
sprint ran down while rewinding as if the book were being listened to."""
import ctypes.util

import pytest

from test_realapp_open_recovery import _run

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


@pytest.mark.parametrize("speed, gap", [("1", "0.4"), ("1", "0.8"), ("2", "0.4")])
def test_skips_back_in_a_row_add_in_full(tmp_path_factory, speed, gap):
    r = _run(f"sprint_skips_{speed}_{gap}", tmp_path_factory)
    assert r["played"]
    # Seconds of listening, whatever the speed: a skip is 5s long at any speed.
    assert len(r["short"]) == 10
    assert r["short"] == pytest.approx([5.0] * 10, abs=0.25)
    assert sum(r["short"]) == pytest.approx(50.0, abs=1.0)
    assert r["short_forward"] == pytest.approx(-5.0, abs=0.25)
    assert r["long"] == pytest.approx([60.0] * 2, abs=0.5)
    assert r["forward_and_back"] == pytest.approx(0.0, abs=1.5)     # not 20 minutes
