"""The mouse cursor keeps its shape while the blur grabs the window under a still pointer, in the
REAL MainWindow (offscreen).

A grab takes the panel out of the way, 5-15 times a second, and the cursor is pinned meanwhile:
- without a pin, a hand over a Stats row flickered to the arrow of what lies under the panel
  (2026-07-21);
- pinned to the shape of the widget under the pointer, it flickered where the window was still
  showing another one: the scan banner slid in over the remaining-time label (2026-12-30).

Runs in its own process (tests/realapp_cursor_driver.py). Skipped without libmpv.
"""
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_cursor_driver.py")
STALL_S = 60
HAND = "PointingHandCursor"

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


@pytest.mark.parametrize("backdrop", ["frosty", "transparent", "opaque"])
def test_the_cursor_is_steady_under_a_still_pointer(tmp_path, backdrop):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(tmp_path / name)
        env[f"XDG_{name.upper()}_HOME"] = str(tmp_path / name)
    os.makedirs(tmp_path / "home")
    env.update(HOME=str(tmp_path / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, DRIVER, str(tmp_path), backdrop], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, (proc.stdout + proc.stderr)[-4000:]
    r = json.loads(lines[0][len("RESULT "):])
    assert r.pop("on the label") == HAND
    assert set(r) == {"stats row", "book detail", "theme swatch", "theme interval", "banner"}
    for name, w in r.items():
        assert len(w["shown"]) == 1, (name, w)
        if backdrop == "frosty":
            assert w["grabs"] >= 3 and w["in_grabs"] == w["shown"], (name, w)
        else:
            assert w["grabs"] == 0, (name, "only Frosty grabs", w)
    for name in ("stats row", "book detail", "theme interval"):
        assert r[name]["shown"] == [HAND], (name, r[name])
    assert r["theme swatch"]["under"] == "ThemeItem"
    assert r["theme swatch"]["shown"] == [r["theme swatch"]["widget_cursor"]]
    # The banner's own is an arrow; the hand stays until the pointer moves.
    assert r["banner"]["widget_cursor"] == "ArrowCursor" and r["banner"]["shown"] == [HAND]
