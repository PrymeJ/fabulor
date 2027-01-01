"""Freed memory goes back to the system after a change of book, never while something moves, and
not at all where the C library has no malloc_trim. And mpv's limits on what it reads ahead.

The real window (tests/realapp_memory_trim_driver.py) tries every 15 ms through a change of book,
panels, a theme fade and a banner, and looks for running animations by its own means.
"""
import ctypes
import ctypes.util
import json
import os
import subprocess
import sys

import pytest
from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from fabulor import memory_trim
from fabulor.memory_trim import MemoryTrim, find_malloc_trim

HERE = os.path.dirname(os.path.abspath(__file__))
needs_mpv = pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")


@pytest.fixture
def made(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(memory_trim, "WAIT_MS", 40)
    monkeypatch.setattr(memory_trim, "RECHECK_MS", 10)
    calls, moving = [], [False]
    monkeypatch.setattr(memory_trim, "find_malloc_trim", lambda: calls.append)
    t = MemoryTrim(lambda: moving[0])
    yield t, calls, moving
    t.stop()
    app.processEvents()


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def test_once_after_a_change_of_book(made):
    t, calls, _ = made
    wait(60)
    assert calls == []                      # nothing without a change of book
    t.after_book_change()
    assert calls == []
    wait(150)
    assert calls == [0]


def test_quick_changes_of_book_make_one(made):
    t, calls, _ = made
    for _ in range(4):
        t.after_book_change()
        wait(10)
    wait(150)
    assert calls == [0]


def test_waits_for_what_moves(made):
    t, calls, moving = made
    moving[0] = True
    t.after_book_change()
    wait(200)
    assert calls == []
    moving[0] = False
    wait(60)
    assert calls == [0]


@pytest.mark.parametrize("error", (AttributeError, OSError, TypeError))
def test_does_nothing_without_malloc_trim(monkeypatch, error):
    class Missing:
        def __init__(self, *_a):
            if error is not AttributeError:
                raise error

    monkeypatch.setattr(ctypes, "CDLL", Missing)
    assert find_malloc_trim() is None
    app = QCoreApplication.instance() or QCoreApplication([])
    t = MemoryTrim(lambda: pytest.fail("asked"))
    t.after_book_change()
    assert not t._timer.isActive()
    app.processEvents()


@pytest.mark.skipif(not sys.platform.startswith("linux") or not ctypes.util.find_library("c"),
                    reason="glibc only")
def test_the_real_one_is_found_and_runs():
    trim = find_malloc_trim()
    if trim is None:
        pytest.skip("not glibc")
    assert trim(0) in (0, 1)


@needs_mpv
def test_every_new_mpv_has_the_limits(monkeypatch):
    from fabulor import player as player_mod
    real = player_mod.MPV
    monkeypatch.setattr(player_mod, "MPV", lambda *a, **k: real(*a, **{**k, "ao": "null"}))
    p = player_mod.Player(None)
    for _ in range(2):
        p._ensure_mpv()
        assert p.instance["demuxer-max-bytes"] == 32 * 1024 * 1024
        assert p.instance["demuxer-max-back-bytes"] == 16 * 1024 * 1024
        p.terminate()


@needs_mpv
def test_never_during_a_slide_or_fade_in_the_real_window(tmp_path):
    env = dict(os.environ)
    for name in ("config", "data", "cache", "state", "home"):
        os.makedirs(tmp_path / name)
        env[f"XDG_{name.upper()}_HOME"] = str(tmp_path / name)
    env.update(HOME=str(tmp_path / "home"), QT_QPA_PLATFORM="offscreen")
    proc = subprocess.run([sys.executable, os.path.join(HERE, "realapp_memory_trim_driver.py"),
                           str(tmp_path)], env=env, capture_output=True, text=True, timeout=100)
    line = next((x for x in proc.stdout.splitlines() if x.startswith("RESULT ")), None)
    assert line, (proc.stdout + proc.stderr)[-4000:]
    r = json.loads(line[7:])
    for step, got in r.items():
        assert got["moved"] or step == "still", f"{step}: nothing moved, so nothing was tested"
        assert got["during"] == [], step
        assert got["after"], f"{step}: never ran once it was still"


def test_dropped_covers_do_not_restart_the_wait(made):
    t, calls, _ = made
    for _ in range(12):
        t.after_covers_dropped()
        wait(10)
    assert calls                                  # they go on dropping: it still comes


def test_an_open_library_at_rest_is_enough_for_dropped_covers_only(made):
    t, calls, moving = made
    moving[0] = True
    t._only_library_open = lambda: True
    t.after_book_change()
    wait(120)
    assert calls == []
    t.after_covers_dropped()
    wait(120)
    assert calls == [0]
