"""The limit on covers in memory (ui/cover_memory.py): nothing changes below it; above it the covers
not used for longest go, in the documented order, and never one that is in use.

The real window, with a small limit: tests/realapp_cover_memory_driver.py.
"""
import json
import os
import subprocess
import sys
import ctypes.util

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QApplication

from fabulor.ui import cover_memory
from fabulor.ui.cover_memory import CoverMemory

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = 10 * 10 * 4
CELL = (5, 5)
SMALL = 5 * 5 * 4


@pytest.fixture(scope="module", autouse=True)
def app():
    yield QApplication.instance() or QApplication([])


def full():
    return QPixmap(10, 10)


def small(size=CELL):
    return QPixmap(*size)


def memory(limit):
    m = CoverMemory(limit)
    m.cell = lambda: CELL
    return m


def test_nothing_is_dropped_while_everything_fits():
    dropped = []
    m = memory(10 * FULL + 10 * SMALL)
    m.on_dropped = lambda: dropped.append(1)
    for i in range(10):
        m.full[i] = full()
        m.scaled[(i, *CELL)] = small()
    assert len(m.full) == len(m.scaled) == 10 and m.bytes == m.limit
    assert not m.reached and dropped == []


def test_below_the_limit_a_shrunk_copy_alone_does_not_count_as_loaded():
    m = memory(10 * FULL)
    m.scaled[(1, *CELL)] = small()
    assert m.for_library(1) is None and m.any_size(1) is None


def test_full_pictures_go_first_and_the_shrunk_copy_stands_in():
    m = memory(8 * FULL)
    for i in range(20):
        m.full[i] = full()
        m.scaled[(i, *CELL)] = small()
    assert m.reached and m.bytes <= m.limit
    assert len(m.scaled) == 20 and len(m.full) in (2, 3)
    assert 0 not in m.full and m.for_library(0).width() == 5 and m.any_size(0).width() == 5


def test_other_views_copies_go_before_this_views():
    m = memory(10 * SMALL)
    for i in range(6):
        m.scaled[(i, *CELL)] = small()
    for i in range(6):
        m.scaled[(i, 6, 4)] = small((6, 4))
    assert all((i, *CELL) in m.scaled for i in range(6))
    assert sum((i, 6, 4) in m.scaled for i in range(6)) < 6
    m.cell = lambda: (9, 9)                              # another view: nothing to draw there
    assert m.for_library(0) is None and m.any_size(0) is not None


def test_the_ones_not_used_for_longest_go_first():
    m = memory(4 * FULL)
    for i in range(4):
        m.full[i] = full()
    assert m.for_library(0) is not None                  # used: now the newest
    m.full[4] = full()
    assert 0 in m.full and 1 not in m.full


def test_asking_whether_a_cover_is_there_is_not_using_it():
    m = memory(4 * FULL)
    for i in range(4):
        m.full[i] = full()
    assert 0 in m.full
    m.full[4] = full()
    assert 0 not in m.full


def test_covers_in_use_are_never_dropped():
    m = memory(3 * FULL)
    m.in_use = [lambda: [0, 1], lambda: [2]]
    for i in range(30):
        m.full[i] = full()
        m.scaled[(i, 6, 4)] = small((6, 4))
    assert all(i in m.full for i in range(3))


def test_what_was_just_loaded_stays_even_when_nothing_else_can_go():
    m = memory(2 * FULL)
    m.in_use = [lambda: [0, 1]]
    for i in range(3):
        m.full[i] = full()
    assert sorted(m.full) == [0, 1, 2]


def test_the_count_follows_replacing_removing_and_clearing():
    m = memory(100 * FULL)
    m.full[1] = full()
    m.full[1] = QPixmap(20, 10)
    assert m.bytes == 2 * FULL
    m.full[2] = full()
    del m.full[2]
    assert m.full.pop(7, None) is None and m.full.pop(1).width() == 20 and m.bytes == 0
    with pytest.raises(KeyError):
        del m.full[1]
    m.full[3] = full()
    assert [p.width() for p in m.full.values()] == [10]  # reading while going through them
    m.full.clear()
    assert m.bytes == 0 and len(m.full) == 0


def test_idle_preload_takes_all_books_or_what_fits():
    m = memory(1000 * SMALL)
    assert m.room_for(500) == 500
    assert m.room_for(900) == 900                        # it just fits: all of it
    m.reached = True
    assert 700 < m.room_for(900) < 800
    assert 700 < m.room_for(5000) < 800
    m.cell = lambda: None                                # List: only full pictures
    assert m.room_for(5000) == 0


@pytest.mark.parametrize("stored,expected", [(None, None), ("automatic", None), ("0", None),
                                             ("-5", None), ("", None), ("600", 600), (600, 600)])
def test_the_settings_value(stored, expected):
    from fabulor.config import Config
    config = Config()
    if stored is not None:
        config.settings.setValue("cover_memory_mb", stored)
    assert config.get_cover_memory_mb() == expected


def test_the_automatic_limit_is_an_eighth_of_the_memory(monkeypatch):
    monkeypatch.setattr(cover_memory, "total_memory", lambda: 16 * 2**30)
    m = CoverMemory()
    assert m.limit == 2 * 2**30
    m.set_limit(600)
    assert m.limit == 600 * 2**20
    m.set_limit(1)
    assert m.limit == cover_memory.SMALLEST_LIMIT
    m.set_limit(None)
    assert m.limit == 2 * 2**30


def test_memory_that_cannot_be_read_counts_as_8_gb(monkeypatch):
    assert cover_memory.total_memory() > 2**28
    def fail(_name):
        raise ValueError
    monkeypatch.setattr(cover_memory.os, "sysconf", fail, raising=False)
    monkeypatch.setattr(cover_memory.os, "name", "posix")
    assert cover_memory.total_memory() == 8 * 2**30


# ── The real window ──────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def result(tmp_path_factory):
    if ctypes.util.find_library("mpv") is None:
        pytest.skip("libmpv not installed")
    root = tmp_path_factory.mktemp("cover_memory")
    env = dict(os.environ, HOME=str(root), QT_QPA_PLATFORM="offscreen")
    for name in ("CONFIG", "DATA", "CACHE", "STATE"):
        folder = root / name.lower()
        folder.mkdir()
        env[f"XDG_{name}_HOME"] = str(folder)
    proc = subprocess.run([sys.executable, os.path.join(HERE, "realapp_cover_memory_driver.py"),
                           str(root)], env=env, capture_output=True, text=True, timeout=120)
    lines = [l for l in proc.stdout.splitlines() if l.startswith("RESULT ")]
    assert lines, proc.stdout[-2000:] + proc.stderr[-4000:]
    out = json.loads(lines[-1][7:])
    assert out["errors"] == []
    return out


def test_a_library_that_fits_keeps_every_cover(result):
    r = result["fits"]
    assert r["full"] == result["books"] and not r["reached"]
    assert r["views_dropped"] == 0


def test_a_larger_library_stays_within_the_limit_with_no_blanks_at_rest(result):
    r = result["over"]
    assert r["reached"] and r["most"] <= r["limit"]
    assert r["blank_at_rest"] == []


def test_covers_on_screen_and_in_stats_lists_survive_the_idle_preload(result):
    assert result["preload"] == {"library": [], "stats": []}


def test_a_changed_cover_is_shown_when_only_its_shrunk_copy_was_left(result):
    assert result["changed"] == {"only_copy": True, "before": "red", "after": "blue"}


def test_the_player_gets_a_full_picture_or_nothing(result):
    assert result["player_gets"] is None


def test_scrollbar_click_draws_nothing_inside_the_click_and_moves_a_page(result):
    r = result["click"]
    assert r["drawn_inside"] == 0 and r["moved_inside"] == 0
    assert r["moved"] == r["page"] > 0
    assert r["native_drawn_inside"] > 0                  # the check can see it: Qt's own click does


def test_covers_dropped_with_the_library_open_give_memory_back_once_it_rests(result):
    assert result["trim"] == {"while_scrolling": 0, "at_rest": True}
