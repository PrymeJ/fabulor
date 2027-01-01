"""Short skips in a book of several big MP3s (Pryme, "Test 9 - Big files", 2026-12-31): in the second and
later files each one loaded the file again, and one made while a file was still opening was lost.
In the real window: test_realapp_held_skips.py, and the big2/big3 cases of test_realapp_cut_files.py."""
import threading
import types

import pytest

from fabulor.player import Player
from test_vt_seek import _FakeEndFileEvent, _no_output_watch  # noqa: F401

LENGTH = 6000.0
BIG = 96_000_000


class _Mpv:
    mpv_version_tuple = (0, 42, 0)
    chapter_list = []

    def __init__(self, path):
        self.path, self.pause, self.duration = path, False, LENGTH
        self.seeks, self.loads, self.opened = [], [], []

    def command_async(self, *args):
        if args[0] == "seek":
            self.seeks.append(args[1])

    def command(self, *args):
        self.loads.append(args)

    def play(self, path):
        self.opened.append(path)
        self.path = path


@pytest.fixture
def book(monkeypatch):
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("os.path.getsize", lambda path: BIG)
    p = Player(db=None, config=None)
    p._virtual_timeline = [{"file_path": f"{n}.mp3", "cumulative_start": n * LENGTH,
                            "duration": LENGTH} for n in range(3)]
    p._chapter_list = [{"time": n * LENGTH, "title": ""} for n in range(3)]
    p._book_duration = 3 * LENGTH
    p._file_open = p._was_loaded = True
    p.failures = []
    p.load_failed.connect(p.failures.append)
    return p


def at(p, pos):
    """The book plays there, with that file open."""
    p._current_vt_index = int(pos // LENGTH)
    p._file_offset = p._current_vt_index * LENGTH
    p.instance, p._cached_pause = _Mpv(f"{p._current_vt_index}.mp3"), False
    p._on_time_pos_change("time-pos", pos - p._file_offset)
    assert p.time_pos == pos
    return p.instance


def opens(p, path=None):
    if path:
        p.instance.path = path
    p._on_file_loaded(types.SimpleNamespace())


def lands(p, local):
    p._on_time_pos_change("time-pos", local)
    assert not p.is_seeking and p._seek_target is None


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("step, reloads", [(5, 0), (-5, 0), (60, 0), (-60, 0), (61, 1), (-61, 1),
                                           (3000, 1), (-2000, 1)])
def test_only_a_jump_over_a_minute_loads_the_file_again(book, index, step, reloads):
    mpv = at(book, index * LENGTH + 2500.0)
    book.seek_async(book.time_pos + step)
    assert len(mpv.loads) == reloads and mpv.opened == []
    assert mpv.seeks == ([] if reloads else [2500.0 + step])
    assert book.time_pos == index * LENGTH + 2500.0 + step


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize("step", [10, -10])
def test_held_skips_mpv_has_not_answered_yet_are_no_jump(book, index, step):
    mpv = at(book, index * LENGTH + 2500.0)
    for _ in range(30):
        book.seek_async(book.time_pos + step)
    assert mpv.loads == [] and mpv.seeks[-1] == 2500.0 + 30 * step


def test_a_small_file_never_loads_again(book, monkeypatch):
    monkeypatch.setattr("os.path.getsize", lambda path: 1000)
    mpv = at(book, 8500.0)
    book.seek_async(10500.0)
    assert mpv.loads == [] and mpv.seeks == [4500.0]


@pytest.mark.parametrize("paused", [False, True])
def test_skips_while_the_next_file_opens_all_count(book, paused):
    mpv = at(book, 6005.0)
    book._cached_pause = mpv.pause = paused
    for _ in range(5):
        book.seek_async(book.time_pos - 10)
    assert (mpv.opened, mpv.seeks, mpv.loads) == (["0.mp3"], [], [])
    assert book.time_pos == 5955.0
    opens(book)
    assert mpv.seeks == [5955.0] and book.time_pos == book._seek_target == 5955.0
    lands(book, 5955.0)
    book.seek_async(book.time_pos - 10)
    assert mpv.seeks == [5955.0, 5945.0] and mpv.loads == [] and mpv.pause is paused


def test_a_jump_while_the_file_opens_does_not_load_it_twice(book):
    mpv = at(book, 6005.0)
    book.seek_async(5995.0)
    book.seek_async(2000.0)
    assert mpv.loads == []
    opens(book)
    assert mpv.seeks == [2000.0] and book.time_pos == 2000.0


def test_a_skip_back_over_the_boundary_while_the_file_opens(book):
    mpv = at(book, 5995.0)
    book.seek_async(6005.0)
    book.seek_async(5985.0)                      # Undo, or a skip back
    opens(book)
    assert mpv.opened == ["1.mp3", "0.mp3"] and mpv.seeks == [5985.0]
    assert book.time_pos == 5985.0
    lands(book, 5985.0)


def test_a_skip_while_the_book_plays_on_into_the_next_file(book):
    mpv = at(book, 5999.5)
    book._advance_or_finish()
    assert mpv.opened == ["1.mp3"]
    book.seek_async(6010.0)
    assert mpv.seeks == []
    opens(book)
    assert mpv.seeks == [10.0] and book.time_pos == 6010.0
    lands(book, 10.0)


def test_a_file_that_fails_after_more_skips_leaves_the_book_where_it_was(book):
    mpv = at(book, 5995.0)
    book.seek_async(6005.0)
    book.seek_async(6015.0)
    book._on_end_file(_FakeEndFileEvent(4))
    assert book.time_pos == 5995.0 and not book.is_seeking and len(book.failures) == 1
    book.seek_async(5985.0)                      # the file before is opened again for it
    opens(book)
    assert mpv.opened == ["1.mp3", "0.mp3"] and mpv.seeks == [5985.0]
    book.seek_async(5975.0)
    assert mpv.seeks == [5985.0, 5975.0]


def test_a_skip_in_a_file_that_is_gone_stands_nowhere_new(book, monkeypatch):
    mpv = at(book, 8000.0)
    monkeypatch.setattr("os.path.exists", lambda path: False)
    book.seek_async(8005.0)
    assert book.failures == ["File missing."] and not book.is_seeking
    assert mpv.seeks == mpv.loads == []


# --- the hand-over between the two threads ------------------------------------------------------

def _trap(monkeypatch, name, when, hit):
    """Call hit() once, right after ``name`` was set to a value ``when`` accepts."""
    done = []

    def put(self, value):
        self.__dict__["_t" + name] = value
        if not done and when(value):
            done.append(1)
            hit()

    monkeypatch.setattr(Player, name, property(lambda self: self.__dict__.get("_t" + name), put),
                        raising=False)
    return done


@pytest.mark.parametrize("point", ["taken", "marked", "target", "sent"])
def test_a_skip_during_the_hand_over_is_never_lost(book, monkeypatch, point):
    """The file has opened, and _on_file_loaded is at this point when a skip comes. mpv must get the
    skip's place last, and it must be the one that is shown."""
    mpv = at(book, 6005.0)
    book.seek_async(5995.0)
    skips = []

    def skip():
        t = threading.Thread(target=lambda: book.seek_async(5985.0))
        t.start()
        t.join(0.2)                              # it has to wait for the hand-over to end
        skips.append(t)

    if point == "sent":
        real = mpv.command_async

        def command_async(*args):
            real(*args)
            if args[:2] == ("seek", 5995.0):
                skip()
        mpv.command_async = command_async
    else:
        name, value = {"taken": ("_pending_local_pos", None), "marked": ("_is_vt_file_switch", False),
                       "target": ("_seek_target", 5995.0)}[point]
        book.__dict__["_t" + name] = book.__dict__.pop(name)
        _trap(monkeypatch, name, lambda v: v == value, skip)
    opens(book)
    assert len(skips) == 1
    skips[0].join(5)
    assert not skips[0].is_alive()
    assert mpv.seeks == [5995.0, 5985.0]
    assert book.time_pos == book._seek_target == 5985.0 and book.is_seeking
    assert book._pending_local_pos is None and not book._is_vt_file_switch


@pytest.mark.parametrize("point", ["_seek_target", "_logical_pos"])
def test_a_file_that_opens_during_a_skip_does_not_take_its_place_back(book, monkeypatch, point):
    """The other way round: the skip has begun when the file opens."""
    mpv = at(book, 6005.0)
    book.seek_async(5995.0)
    threads = []

    def load():
        t = threading.Thread(target=lambda: opens(book))
        t.start()
        t.join(0.2)
        threads.append(t)

    book.__dict__["_t" + point] = book.__dict__.pop(point)
    _trap(monkeypatch, point, lambda v: v == 5985.0, load)
    book.seek_async(5985.0)
    assert len(threads) == 1
    threads[0].join(5)
    assert mpv.seeks[-1] == 5985.0
    assert book.time_pos == book._seek_target == 5985.0


# --- a long seek's reload, overtaken by a seek into another file ---------------------------------

def test_a_seek_into_another_file_during_a_reload_is_taken_when_it_opens(book):
    mpv = at(book, 8000.0)
    book.seek_async(10000.0)
    assert book.mp3_seek_reload_pending
    book.seek_async(3000.0)
    opens(book)                                  # mpv dropped the reload: file 0 opens
    assert mpv.seeks == [3000.0] and book.time_pos == 3000.0 and book.is_seeking
    assert not book.mp3_seek_reload_pending and not book.mp3_seek_visual_lock and not mpv.pause
    lands(book, 3000.0)
    book.seek_async(3010.0)
    assert mpv.seeks == [3000.0, 3010.0]


def test_the_reloaded_file_does_not_take_the_other_files_place(book):
    mpv = at(book, 8000.0)
    book.seek_async(10000.0)
    book.seek_async(3000.0)
    opens(book, "1.mp3")                         # the reload was done after all
    assert mpv.seeks == []
    opens(book, "0.mp3")
    assert mpv.seeks == [3000.0] and book.time_pos == 3000.0


# --- a cut file's end, and a held place ----------------------------------------------------------

@pytest.mark.parametrize("index", [0, 1, 2])
def test_short_skips_from_a_cut_files_end(book, index):
    """Half of the file is there. mpv stands at 3000, the book at the place asked for."""
    start = index * LENGTH
    mpv = at(book, start + 2900.0)
    mpv.duration = 3000.0
    book._on_duration_change("duration", 3000.0)
    book.seek_async(start + 4500.0)
    assert len(mpv.loads) == 1
    opens(book)
    mpv.pause = True

    def stands():
        book._on_time_pos_change("time-pos", 3000.0)
        book._advance_or_finish()
        return book.seek_fell_short and not book.eof_reached and book._current_vt_index == index

    assert stands()
    for step in (-5, -5, 5, 10):
        was = book.time_pos
        book.seek_async(was + step)
        assert stands() and book.time_pos == was + step
        assert book.stopped_short[0] == index
    assert len(mpv.loads) == 1 and mpv.opened == []
    book.seek_async(start + 1000.0)              # a jump, into what is there
    assert len(mpv.loads) == 2
    opens(book)
    lands(book, 1000.0)
    assert not book.seek_fell_short and book.time_pos == start + 1000.0


@pytest.mark.parametrize("path, target", [("a.mp3", 4995.0), ("a.mp3", 5030.0), ("a.m4b", 4995.0)])
def test_short_skips_from_a_held_place(path, target):
    """One file, cut 1 s past the saved place: held at 5000, mpv at 0. A skip into what is there
    goes to it without loading the file again, one past it leaves the place held."""
    p = Player(db=None, config=None)
    p.instance = mpv = _Mpv(path)
    p._play_target, p._file_open = path, True
    p._on_duration_change("duration", 5001.0)
    p.hold_place(5000.0, 6000.0)
    p._on_time_pos_change("time-pos", 0.0)
    p.seek_async(target)
    assert mpv.loads == []
    if target < 5000:
        assert mpv.seeks == [target] and p.held_place is None and p.time_pos == target
        lands(p, target)
        p.seek_async(target - 100)
        assert len(mpv.loads) == (path == "a.mp3")
    else:
        assert mpv.seeks == [] and p.held_place is not None and p.time_pos == 5000.0


def test_a_dropped_file_opened_again_still_loads_at_its_place(book):
    """Not a skip: the book shows the place, but mpv has the file open at its start."""
    mpv = at(book, 10000.0)
    book._reopening, book._reopen_pos = True, 10000.0
    book._logical_pos, book._is_vt_file_switch = 10000.0, True
    opens(book)
    assert len(mpv.loads) == 1 and book.time_pos == 10000.0
    opens(book)
    assert not book._is_vt_file_switch and not book.mp3_seek_reload_pending
    book.seek_async(10010.0)
    assert mpv.seeks == [4010.0]
