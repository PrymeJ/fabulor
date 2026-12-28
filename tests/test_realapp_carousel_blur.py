"""Removing the playing book under an open Frosty panel, in the REAL MainWindow (offscreen).

Reproduced 2026-12-28: under the panel, the no-book carousel scrolled unblurred in its upper part
and stood still in its lower part. Two causes, one test each way they showed:
- the transport bar's blur was re-grabbed over the area of controls that had just been hidden,
  leaving a picture of the carousel frozen on top of it;
- the carousel's own blur clip was read while it was still off-screen, or part-way in.

Every case runs in its own process (tests/realapp_carousel_blur_driver.py), a few at a time.
Skipped when libmpv isn't installed.
"""
import concurrent.futures
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_carousel_blur_driver.py")
CASES = ("volume_on", "volume_0", "tags_sliding_in", "stats_sliding_out", "detail_exclude")
STALL_S = 60

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

# A 90%-width panel (270 of 300 px) over the 166 px high carousel, which starts at x = 0, and
# over visual_area, which starts at x = 10 and is 454 px high with no book.
CAROUSEL_CLIP = [0, 0, 270, 166]
COVER_CLIP = [0, 0, 260, 454]


def _run(case, root):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, DRIVER, case, str(root)], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return {"error": (proc.stdout + proc.stderr)[-4000:]}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    roots = {c: tmp_path_factory.mktemp(c) for c in CASES}
    workers = min(3, max(1, (os.cpu_count() or 2) - 2))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(zip(CASES, pool.map(lambda c: _run(c, roots[c]), CASES)))


def _case(results, name):
    r = results[name]
    assert "error" not in r, r.get("error")
    assert r["unloaded"], r
    assert r.get("hit", True), "the slide was over before the removal"
    return r


def test_no_picture_of_the_hidden_controls_is_left(results):
    r = _case(results, "volume_on")
    assert r["before"]["overlay"], "there was no blur to go stale"
    assert r["after"]["overlay"] is None, r
    assert r["after"]["carousel_clip"] == CAROUSEL_CLIP, r
    assert r["after"]["clip"] == COVER_CLIP, r
    assert r["moving"] == 1.0, r


def test_at_volume_0_the_blur_shrinks_to_the_mute_icon(results):
    r = _case(results, "volume_0")
    after = r["after"]
    assert after["chrome"], "the mute icon should still be visible"
    assert after["chrome"] != r["before"]["chrome"], r
    assert after["overlay"] == after["chrome"], r
    assert after["overlay_pixmap"] == after["snapshot"] == after["chrome"][2:], r
    assert after["carousel_clip"] == CAROUSEL_CLIP, r
    assert r["moving"] == 1.0, r


def test_removal_while_tags_slides_in(results):
    r = _case(results, "tags_sliding_in")
    assert r["while_sliding"] == ["[null, null]"], "blurred ahead of the panel"
    assert r["after"]["carousel_clip"] == CAROUSEL_CLIP, r
    assert r["after"]["clip"] == COVER_CLIP, r
    assert r["after"]["radius"] == r["after"]["carousel_radius"] == 8, r


def test_removal_while_stats_slides_out_blurs_nothing(results):
    r = _case(results, "stats_sliding_out")
    assert r["seen"] == ["[null, null]"], r
    assert r["after"]["radius"] == r["after"]["carousel_radius"] == 0, r


def test_the_blur_stays_up_while_book_detail_closes(results):
    r = _case(results, "detail_exclude")
    assert r["carousel_in"] and r["samples_during_slide"] > 5 and r["samples_after"] > 5, r
    assert r["seen"] == [json.dumps([10.0, 10.0, COVER_CLIP, CAROUSEL_CLIP])], r
    assert r["before"]["clip"][2] == COVER_CLIP[2], "the strip beside Stats changed"
    assert r["after"]["overlay"] is None, r
    assert r["moving"] == 1.0, r
