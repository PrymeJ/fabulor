"""The next-chapter hint in the blur on Settings' Themes tab, in the REAL MainWindow (offscreen).

That tab draws the controls instead of photographing them. The hint went missing there while it
was held, and flashed when the mouse left, for two reasons:
- Qt draws a widget with a graphics effect in the wrong place, or not at all, in a nested
  render(), so the hint wasn't in the drawn picture;
- each redraw replaced the overlay's whole picture, with the hint painted on it still recorded
  as being there.

The hint is held while the book plays, because playing is what keeps redrawing the picture.
Runs in its own process (tests/realapp_themes_blur_driver.py). Skipped without libmpv.
"""
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_themes_blur_driver.py")
STALL_S = 60
MIN_SHARE = 0.5         # of the hint's area; its box fills all of it
EDGE = 3                # px the hint's soft edge may differ from the label's own rect
MAX_SOURCE_OFF = 16     # out of 255: text antialiasing differs a little, a missing hint a lot

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    root = tmp_path_factory.mktemp("themes_blur")
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, DRIVER, str(root)], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            r = json.loads(line[len("RESULT "):])
            assert r["themes_tab"] and r["played"] > 0.5, r
            assert r["hint"][2] - r["hint"][0] > 100, "too little of the hint is under the panel"
            return r
    pytest.fail((proc.stdout + proc.stderr)[-4000:])


def _in_place(sample, hint):
    return (sample["share"] >= MIN_SHARE
            and all(abs(a - b) <= EDGE for a, b in zip(sample["box"], hint)))


def test_the_held_hint_stays_in_the_blur_at_its_place(result):
    assert all(_in_place(s, result["hint"]) for s in result["held"]), result


def test_the_held_hint_survives_a_full_redraw(result):
    assert _in_place(result["after_full_redraw"], result["hint"]), result


def test_the_drawn_controls_match_a_grab_under_the_hint(result):
    assert result["source_off"] <= MAX_SOURCE_OFF, result


def test_the_hint_is_gone_after_the_mouse_leaves(result):
    assert result["let_go"]["share"] == 0, result
