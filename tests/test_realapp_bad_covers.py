"""A damaged cover picture costs a book its picture and nothing else, in the REAL MainWindow
(offscreen, real mpv). TODO.md, "Cover test gap", 2026-09-17: nothing had ever checked it.

One process (tests/realapp_bad_covers_driver.py) for all of them. Skipped without libmpv.
"""
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

from realapp_bad_covers_driver import COVERS

HERE = os.path.dirname(os.path.abspath(__file__))
STALL_S = 75

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")

# Half a JPEG still shows what there is of it. Everything else has no picture.
LIBRARY = {"healthy": "green", "half a jpg": "red"}
# The player also looks inside the MP3 when the picture in the folder is no good; the Library
# doesn't (TODO.md, 2027-01-01).
PLAYER = {**LIBRARY, "noise, good one inside the mp3": "blue"}


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    root = tmp_path_factory.mktemp("bad_covers")
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen", REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, os.path.join(HERE, "realapp_bad_covers_driver.py"),
                           str(root)], env=env, capture_output=True, text=True,
                          timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    pytest.fail((proc.stdout + proc.stderr)[-4000:])


def test_nothing_raised_and_the_player_still_runs(result):
    assert result["errors"] == []
    assert result["playing"]
    assert not any(blank for _, blank in result["views"]) and len(result["views"]) == 5


def test_the_scan_adds_such_a_book_and_a_full_scan_keeps_it(result):
    assert result["scanned"] == sorted(COVERS)
    assert result["rescanned"] == sorted(COVERS)


@pytest.mark.parametrize("kind", COVERS)
def test_the_book_opens_and_shows_its_picture_or_the_placeholder(result, kind):
    assert result["main"][kind] == [True, PLAYER.get(kind, "placeholder")]
    assert result["library"][kind] == LIBRARY.get(kind)
    assert result["detail"][kind] == [True, False], "Book Detail opens and paints"


def test_a_damaged_picture_cannot_be_added_by_hand(result):
    for kind, (told, added) in result["added"].items():
        assert (told, added) == (["Could not read image."], 0), kind
    assert result["good added"] == [[], 1]


def test_a_chosen_picture_that_breaks_later(result):
    assert result["chosen"] == ["yellow", "placeholder"]
