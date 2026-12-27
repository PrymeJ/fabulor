"""Round J: a changed book reaches the screen or the database within 6 s, whatever is on
screen and whatever the library's size, with the passes off so the folder watch alone finds
it. Runs tests/realapp_watch_driver.py against the REAL MainWindow in its own process, HOME
and every XDG folder in a temp directory. Each case is done with a replaced file and with an
in-place edit; the seconds are printed (pytest -s) and listed in the failure message."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
DRIVER = os.path.join(HERE, "realapp_watch_driver.py")
LIMIT_S = 6.0

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"),
                                reason="the folder watch has a Linux backend only")


def _run(n, tmp_path, *extra):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    for key, sub in (("HOME", "home"), ("XDG_CONFIG_HOME", "config"),
                     ("XDG_DATA_HOME", "data"), ("XDG_CACHE_HOME", "cache"),
                     ("XDG_STATE_HOME", "state")):
        os.makedirs(tmp_path / sub)
        env[key] = str(tmp_path / sub)
    env.pop("PROBE_SCRATCH", None)
    proc = subprocess.run([sys.executable, DRIVER, "synthetic", str(n), str(tmp_path), *extra],
                          env=env, cwd=HERE, capture_output=True, text=True, timeout=1500)
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")), None)
    assert line, f"no result (rc {proc.returncode}):\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}"
    return json.loads(line[len("RESULT "):])


@pytest.mark.parametrize("n", [20, 500, 5000])
def test_a_changed_book_is_shown_within_6_s(n, tmp_path):
    r = _run(n, tmp_path)
    assert r["watching"] and r["loaded_ok"], r
    assert r["watched"] == n
    print(f"\n{n} books: watching after {r['watch_start_s']} s")
    slow = {}
    for case, t in r["cases"].items():
        print(f"  {case:32} db {t['db_s']}  shown {t['shown_s']}")
        for key in ("db_s", "shown_s"):
            if key == "shown_s" and case.startswith("many_"):
                continue
            if t[key] is None or t[key] >= LIMIT_S:
                slow[f"{case} {key}"] = t[key]
    assert not slow, f"over {LIMIT_S} s at {n} books: {slow}; all: {r['cases']}"


@pytest.mark.parametrize("n", [20, 5000])
def test_a_second_write_while_the_first_settles_or_is_re_read_is_not_lost(n, tmp_path):
    """Round K, only the main window showing: a second save 0.5-2 s after the first, tags
    then a cover, a save while the book's own re-read runs, a leftover temporary file: each
    in the database within 6 s of the last write. A temporary file still being written is
    checked every 10 s, not every 2 s, and the book is read once it has gone."""
    r = _run(n, tmp_path, "k")
    assert r["watching"] and r["loaded_ok"], r
    print(f"\n{n} books:")
    slow = {}
    for case, t in r["cases"].items():
        print(f"  {case:32} {t}")
        if case == "fresh_temp_file":
            continue
        if t["db_s"] is None or t["db_s"] >= LIMIT_S:
            slow[case] = t["db_s"]
    assert not slow, f"over {LIMIT_S} s at {n} books: {slow}; all: {r['cases']}"
    for how in ("inplace", "replace"):
        assert r["cases"][f"save_during_reread|{how}"]["held"], "the re-read wasn't held"
    fresh = r["cases"]["fresh_temp_file"]
    assert 2 <= fresh["settles_in_25s"] <= 4, fresh
    assert not fresh["read_while_temp"], fresh
    assert fresh["after_temp_gone_s"] is not None and fresh["after_temp_gone_s"] < 15, fresh
