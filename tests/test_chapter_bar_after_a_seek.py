"""The chapter bar after a jump to a chapter's start, drawn after every sample by the real
MainWindow._sync_chapter_ui from a real Player (no mpv).

In some books mpv repeats the target and then starts 0.44 to 0.61 s before it: the bar was drawn
for the end of the chapter before, and flashed full (2027-01-02, The Eternal Husband and His
Master's Voice). The samples are from that day's log."""
from types import SimpleNamespace

import pytest

import fabulor.player as player_mod
from fabulor.app import MainWindow
from test_seek_state import make_player, setup_non_vt, setup_vt

CHAPTERS = [0.0, 16735.67, 17736.945, 18708.972]
TARGET = 17736.855                      # the start, less the 0.09 s mpv overshoots
LATE = [0.0, 0.00007, -0.435044, -0.349771, -0.264304, -0.093689, -0.008316, 0.077, 0.16]


class _Label:
    def __init__(self):
        self.value = ""

    def setText(self, text):
        self.value = text

    def text(self):
        return self.value


class _Window:
    """What _sync_chapter_ui reads from the window."""
    _sync_chapter_ui = MainWindow._sync_chapter_ui

    def __init__(self, player):
        self.player = player
        self._switch = SimpleNamespace(flow_pending_chapter=False)
        self.chapter_list_widget = SimpleNamespace(currentRow=lambda: -1)
        self.chapter_progress_slider = SimpleNamespace(setValue=lambda v: setattr(self, "bar", v))
        self.chap_elapsed_label, self.chap_duration_label = _Label(), _Label()
        self.is_chapter_slider_dragging = self.show_remaining_time = False
        self.bar = None

    def _pending_seek_display(self):
        return None

    def draw(self):
        self._sync_chapter_ui(self.player.time_pos, 22258.0, 1.0)
        return self.bar, self.chap_elapsed_label.value


@pytest.fixture
def clock(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(player_mod.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture
def book():
    p = make_player()
    p._cached_duration = 22258.0
    p._cached_pause = False
    setup_non_vt(p, CHAPTERS)
    return p, _Window(p)


def _jump(p, target):
    p._is_seeking, p._seek_target = True, target


def _bars(p, w, clock, target, samples, step=0.05):
    shown = []
    for s in samples:
        p._on_time_pos_change("time-pos", target + s - p._file_offset)
        shown.append(w.draw())
        clock[0] += step
    return shown


@pytest.mark.parametrize("samples", [LATE, [0.0] + LATE[2:], [0.0, 0.0, 0.0] + LATE[2:],
                                     [0.0, 0.0, -0.61, -0.5, -0.4, -0.3, -0.2, -0.1, 0.0, 0.1]])
@pytest.mark.parametrize("start", [16735.58, 18000.0])      # Next, and Previous or a click in the list
def test_the_bar_starts_at_the_new_chapter_and_never_goes_back(book, clock, samples, start):
    p, w = book
    p._on_time_pos_change("time-pos", start)
    _jump(p, TARGET)
    shown = _bars(p, w, clock, TARGET, samples)
    bars = [b for b, _ in shown]
    assert max(bars) <= 2 and bars == sorted(bars), bars
    assert {text for _, text in shown} == {"00:00:00"}


def test_the_position_itself_is_left_alone(book, clock):
    """Saving, Undo and skips use time_pos, which this must not change."""
    p, w = book
    _jump(p, TARGET)
    _bars(p, w, clock, TARGET, LATE[:3])
    assert p.time_pos == pytest.approx(TARGET - 0.435, abs=0.001)
    assert p.place_to_show(p.time_pos) == TARGET


def test_it_can_not_hold_the_bar_for_long(book, clock):
    """mpv that stays before the target: after the limit the bar shows the real position."""
    p, w = book
    _jump(p, TARGET)
    assert _bars(p, w, clock, TARGET, LATE[:3])[-1][0] == 0
    clock[0] += player_mod._LANDING_LIMIT_S
    assert w.draw()[0] > 990


def test_a_new_jump_a_little_way_back_is_shown(book, clock):
    p, w = book
    _jump(p, 17800.0)
    _bars(p, w, clock, 17800.0, [0.0, 0.0, 0.1])
    _jump(p, 17799.5)
    _bars(p, w, clock, 17799.5, [0.0, 0.0])
    assert p.place_to_show(p.time_pos) == 17799.5


def test_undo_to_the_middle_of_a_chapter(book, clock):
    p, w = book
    _jump(p, TARGET)
    _bars(p, w, clock, TARGET, LATE)
    _jump(p, 17000.0)
    bars = [b for b, _ in _bars(p, w, clock, 17000.0, LATE)]
    assert max(bars) - min(bars) <= 1 and abs(bars[0] - 263) <= 1, bars


def test_a_multi_file_book_at_a_files_start(clock):
    p = make_player()
    p._cached_duration, p._cached_pause = 1000.0, False
    setup_vt(p, [1000.0, 1000.0, 1000.0], 1)
    w = _Window(p)
    _jump(p, 1000.35)
    bars = [b for b, _ in _bars(p, w, clock, 1000.35, [0.0, 0.0, -0.9, -0.5, 0.0, 0.1])]
    assert max(bars) <= 1, bars
    # Played into the next file, with no jump: nothing is held.
    clock[0] += 60
    p._file_offset, p._current_vt_index = 2000.0, 2
    assert p.place_to_show(1999.9) == 1999.9


def test_another_book_forgets_the_landing(book, clock, tmp_path):
    p, w = book
    _jump(p, TARGET)
    _bars(p, w, clock, TARGET, LATE[:2])
    try:
        p.load_book(str(tmp_path / "gone.m4b"))
    except Exception:
        pass
    assert p._landed is None
