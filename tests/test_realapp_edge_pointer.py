"""The pointer keeps its shape at the edge of a row while the blur takes its pictures, with the
mouse between two pixels, in the REAL MainWindow (offscreen).

A picture hides and shows the panel, and Qt then looks under the rounded place of the mouse: a
mouse 0.4 px above a row got the row's hand, and the arrow back with the next move (found live
2027-01-02, Tags and Stats Day). Runs in its own process (tests/realapp_edge_pointer_driver.py),
which looks for the edges itself. Skipped without libmpv.
"""
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

DRIVER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "realapp_edge_pointer_driver.py")

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")


def test_the_pointer_is_steady_between_two_pixels(tmp_path):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(tmp_path / name)
        env[f"XDG_{name.upper()}_HOME"] = str(tmp_path / name)
    os.makedirs(tmp_path / "home")
    env.update(HOME=str(tmp_path / "home"), QT_QPA_PLATFORM="offscreen")
    proc = subprocess.run([sys.executable, DRIVER, str(tmp_path)], env=env, capture_output=True,
                          text=True, timeout=130)
    lines = [line for line in proc.stdout.splitlines() if line.startswith("RESULT ")]
    assert lines, (proc.stdout + proc.stderr)[-4000:]
    r = json.loads(lines[0][len("RESULT "):])
    assert r.pop("errors") == []
    led, after = r.pop("keys")
    assert led is not None and after == led, "a picture handed the list from the keys to the mouse"
    for name in ("tags", "stats", "sleep", "sprint"):
        assert r[name]["edges"] >= 2, (name, "no edge found, so nothing was checked")
    for name, panel in r.items():
        assert panel["changed"] == [], name
        assert panel["late_hand"] == [], (name, "the shape didn't follow a real move")
