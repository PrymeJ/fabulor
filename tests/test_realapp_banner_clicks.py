"""A click on the status banner does nothing to panels or popups, and its controls still work, in
the REAL MainWindow (offscreen, real mpv).

Pryme, 2026-12-30: during a scan, a click on the banner's bottom edge closed the open panel.
Nothing on the banner takes such a press, so it went on to MainWindow.mousePressEvent, which only
spared the panels' own geometry. The chapter list and the expanded Excluded Books list are closed
by the app-wide event filter instead; the chapter list's branch also ate the click, so the
banner's buttons needed a second one.

Each group runs in its own process (tests/realapp_banner_clicks_driver.py), two at a time. Skipped without libmpv.
"""
import concurrent.futures
import ctypes.util
import json
import os
import subprocess
import sys

import pytest

from realapp_banner_clicks_driver import GROUPS

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_banner_clicks_driver.py")
STALL_S = 75

pytestmark = pytest.mark.skipif(ctypes.util.find_library("mpv") is None,
                                reason="libmpv not installed")


def _run(group, root):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state"):
        os.makedirs(root / name)
        env[f"XDG_{name.upper()}_HOME"] = str(root / name)
    os.makedirs(root / "home")
    env.update(HOME=str(root / "home"), QT_QPA_PLATFORM="offscreen",
               REALAPP_STALL_S=str(STALL_S))
    proc = subprocess.run([sys.executable, DRIVER, str(root), group], env=env,
                          capture_output=True, text=True, timeout=STALL_S + 30)
    for line in proc.stdout.splitlines():
        if line.startswith("RESULT "):
            return json.loads(line[len("RESULT "):])
    return {"error": (proc.stdout + proc.stderr)[-4000:]}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    roots = {g: tmp_path_factory.mktemp(g.replace(" ", "_")) for g in GROUPS}
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        return dict(zip(GROUPS, pool.map(lambda g: _run(g, roots[g]), GROUPS)))


@pytest.mark.parametrize("group", [g for g in GROUPS if g != "controls"])
def test_a_click_anywhere_on_the_banner_closes_nothing(results, group):
    r = results[group]
    assert "error" not in r, r["error"]
    assert list(r["opened"]) == list(GROUPS[group]) and all(r["opened"].values()), r["opened"]
    assert not r["missed"] and r["clicks"] >= 15 * len(GROUPS[group]), r
    assert not any(r["closed"].values()), {k: v for k, v in r["closed"].items() if v}
    assert not any(r["outside"].values()), "a click beside the banner still closes it"


def test_the_banner_controls_work_at_the_first_click_and_close_nothing(results):
    r = results["controls"]
    assert "error" not in r, r["error"]
    for name, controls in r["controls"].items():
        assert controls == {what: [True, True] for what in ("cancel", "close", "revert", "link")}, (
            "[it worked, the panel stayed open]", name, controls)
    assert len(r["controls"]) == 2
