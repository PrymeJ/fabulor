"""In-memory path swap when the scanner relinks the loaded book — spec section 4.1.

No reload, no unload: the player's later-opened paths, MainWindow.current_file and
_current_book, the Library's playing path and an open Book Detail follow the new folder.
Driven with fakes (no mpv, no QApplication), the same pattern as test_restore_position_eof.
"""
from types import SimpleNamespace

from fabulor.app import MainWindow
from fabulor.player import Player


def _player_with(play_target=None, vt=None, held=None):
    p = Player.__new__(Player)
    p._play_target = play_target
    p._virtual_timeline = vt
    p._held_play = held
    return p


def test_player_swaps_vt_paths_and_play_target():
    vt = [{"file_path": "/lib/Old/01.mp3", "cumulative_start": 0.0},
          {"file_path": "/lib/Old/02.mp3", "cumulative_start": 100.0}]
    p = _player_with("/lib/Old/01.mp3", vt, ("/lib/Old/01.mp3", "/lib/Old/book.cue"))
    assert p.swap_book_paths("/lib/Old", "/lib/New") == 5
    assert [e["file_path"] for e in vt] == ["/lib/New/01.mp3", "/lib/New/02.mp3"]
    assert vt[1]["cumulative_start"] == 100.0
    assert p._play_target == "/lib/New/01.mp3"
    assert p._held_play == ("/lib/New/01.mp3", "/lib/New/book.cue")


def test_player_swap_respects_the_folder_boundary():
    p = _player_with("/lib/Dune Messiah/01.mp3")
    assert p.swap_book_paths("/lib/Dune", "/lib/Dune (2021)") == 0
    assert p._play_target == "/lib/Dune Messiah/01.mp3"


def test_player_swap_with_nothing_loaded():
    assert _player_with().swap_book_paths("/lib/Old", "/lib/New") == 0


class _Recorder:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        return lambda *a: self.calls.append((name, a))


def _main_window(current_file, current_book):
    mw = SimpleNamespace()
    mw.current_file = current_file
    mw._current_book = current_book
    mw.player = _player_with(current_file + "/01.mp3",
                             [{"file_path": current_file + "/01.mp3"}])
    mw.library_panel = _Recorder()
    mw.book_detail_panel = _Recorder()
    mw.db = SimpleNamespace(get_book_by_id=lambda i: SimpleNamespace(id=i, path="/lib/New"))
    # Read since 2026-12-22 (folder-watch spec 5.0): the path last given to the player
    # follows the relink, and the relink is noted for the failed-open check.
    mw._player_book = current_file
    mw._relinked_since_load = set()
    mw._launch_scan_active = False           # read since 2026-12-23 (folder-watch spec 5.2)
    mw._launch_restore = None
    return mw


def test_loaded_book_relinked_swaps_everything_in_memory():
    mw = _main_window("/lib/Old", SimpleNamespace(id=7, path="/lib/Old"))
    MainWindow._on_books_relinked(mw, [(7, "/lib/Old", "/lib/New")])
    assert mw.current_file == "/lib/New"
    assert mw._current_book.path == "/lib/New" and mw._current_book.id == 7
    assert mw.player._play_target == "/lib/New/01.mp3"
    assert mw.player._virtual_timeline[0]["file_path"] == "/lib/New/01.mp3"
    assert ("set_playing_path", ("/lib/New",)) in mw.library_panel.calls
    assert ("on_book_relinked", ("/lib/Old", "/lib/New")) in mw.book_detail_panel.calls
    assert mw._player_book == "/lib/New" and mw._relinked_since_load == {7}


def test_other_book_relinked_leaves_the_loaded_book_alone():
    mw = _main_window("/lib/Playing", SimpleNamespace(id=1, path="/lib/Playing"))
    MainWindow._on_books_relinked(mw, [(7, "/lib/Old", "/lib/New")])
    assert mw.current_file == "/lib/Playing"
    assert mw.player._play_target == "/lib/Playing/01.mp3"
    # Since 2026-12-23 every relinked book's Library row gets its new path at once; the
    # loaded book's playing path is untouched.
    assert mw.library_panel.calls == [("on_book_relinked", (7,))]
    assert ("on_book_relinked", ("/lib/Old", "/lib/New")) in mw.book_detail_panel.calls


def test_book_detail_follows_a_relink():
    from fabulor.ui.book_detail_panel import BookDetailPanel
    panel = SimpleNamespace(_book_path="/lib/Old", _book_data={"path": "/lib/Old", "id": 7},
                            _cover_panel=SimpleNamespace(_book_path="/lib/Old"))
    BookDetailPanel.on_book_relinked(panel, "/lib/Old", "/lib/New")
    assert panel._book_path == "/lib/New"
    assert panel._book_data["path"] == "/lib/New"
    assert panel._cover_panel._book_path == "/lib/New"
    BookDetailPanel.on_book_relinked(panel, "/lib/Other", "/lib/X")  # not this book: no-op
    assert panel._book_path == "/lib/New"
