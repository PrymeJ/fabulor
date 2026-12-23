"""relink.convert_position and layouts (folder-watch spec 5.3, correction 1): a saved
position follows its file and offset when a book's files change."""
from fabulor.library.relink import (convert_position, layout_changed, layout_from_rows,
                                    layout_names)

A, B, C = ("01.mp3", 60.0), ("02.mp3", 60.0), ("03.mp3", 60.0)


def test_a_file_added_before_the_playing_one_keeps_file_and_offset():
    # Pryme's case: 02.mp3 alone, then 01.mp3 arrives. At 30 s into 02.mp3.
    assert convert_position([B], [A, B], 30.0) == 90.0


def test_a_file_added_after_the_playing_one_changes_nothing():
    assert convert_position([A, B], [A, B, C], 70.0) == 70.0


def test_a_file_added_in_the_middle():
    assert convert_position([A, C], [A, B, C], 70.0) == 130.0


def test_the_playing_file_removed_goes_to_the_start_of_the_next():
    assert convert_position([A, B, C], [A, C], 90.0) == 60.0


def test_the_last_file_removed_while_playing_it_goes_to_the_start_of_the_last():
    assert convert_position([A, B, C], [A, B], 150.0) == 60.0


def test_a_longer_file_shifts_what_follows():
    assert convert_position([A, B], [("01.mp3", 80.0), B], 70.0) == 90.0


def test_a_shorter_file_clamps_the_offset():
    assert convert_position([A, B], [("01.mp3", 20.0), B], 50.0) == 20.0


def test_past_the_old_end_is_the_start_of_the_next_file():
    """The player at the end of its old last file: that is where the new file begins."""
    assert convert_position([A, B], [A, B, C], 120.0) == 120.0
    assert convert_position([B], [A, B, C], 60.0) == 120.0


def test_an_unstarted_book_stays_unstarted():
    assert convert_position([B], [A, B], 0.0) == 0.0


def test_a_single_file_by_length_when_its_name_is_unknown():
    # An unloaded book: the books row has no file name, only the length.
    old = [(None, 3600.0)]
    new = [("01.mp3", 1200.0), ("02.mp3", 3600.5)]
    assert convert_position(old, new, 100.0) == 1300.0


def test_no_unique_length_match_keeps_the_position_and_logs():
    old = [(None, 60.0)]
    new = [("01.mp3", 60.0), ("02.mp3", 60.5)]
    logged = []
    assert convert_position(old, new, 30.0, logged.append) == 30.0
    assert logged


def test_single_file_to_single_file_clamps():
    assert convert_position([(None, 100.0)], [("a.m4b", 80.0)], 90.0) == 80.0


def test_layout_from_rows():
    rows = [{"file_path": "/b/02.mp3", "duration_ms": 2000, "sort_order": 1},
            {"file_path": "/b/01.mp3", "duration_ms": 1000, "sort_order": 0}]
    assert layout_from_rows(rows, 99) == [("01.mp3", 1.0), ("02.mp3", 2.0)]
    assert layout_from_rows([], 99) == [(None, 99.0)]


def test_layout_changed_and_names():
    assert not layout_changed([(None, 60.0)], [("a.mp3", 60.2)])
    assert layout_changed([B], [A, B])
    assert layout_changed([A, B], [A, ("02.mp3", 61.0)])
    assert layout_names([("a.m4b", 5.0)]) == ()
    assert layout_names([A, B]) == ("01.mp3", "02.mp3")
