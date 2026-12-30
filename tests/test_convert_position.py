"""relink.convert_position and layouts (folder-watch spec 5.3, correction 1): a saved
position follows its file and offset when a book's files change."""
import pytest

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
    assert convert_position([A, B, C], [A, C], 90.0) == pytest.approx(60.05)


def test_the_last_file_removed_while_playing_it_goes_to_the_start_of_the_last():
    assert convert_position([A, B, C], [A, B], 150.0) == pytest.approx(60.05)


def test_a_longer_file_shifts_what_follows():
    assert convert_position([A, B], [("01.mp3", 80.0), B], 70.0) == 90.0


def test_a_shorter_file_clamps_the_offset():
    """Clamped to the file's end, which is the next file's start. The last file has none after
    it, so there the position stays, past the end (Pryme, 2026-12-30: a copy that fails
    partway must not cost the place in the book)."""
    assert convert_position([A, B], [("01.mp3", 20.0), B], 50.0) == pytest.approx(20.05)
    assert convert_position([B, C], [B, ("03.mp3", 20.0)], 110.0) == pytest.approx(110.0)


def test_past_the_old_end_is_the_start_of_the_next_file():
    """The player at the end of its old last file: that is where the new file begins (just
    past it, so the player's lookup lands in the new file)."""
    assert convert_position([A, B], [A, B, C], 120.0) == pytest.approx(120.05)
    assert convert_position([B], [A, B, C], 60.0) == pytest.approx(120.05)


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


def test_a_single_file_that_got_shorter_keeps_the_position():
    assert convert_position([(None, 100.0)], [("a.m4b", 80.0)], 90.0) == 90.0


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


# --- No file name matches (Pryme, 2026-12-23: 9eb9936 reset these to 0) ----------------------

OLD3 = [("01.mp3", 60.0), ("02.mp3", 60.0), ("03.mp3", 60.0)]


def test_files_renamed_in_place_keep_the_position():
    new = [("Part 1.mp3", 60.0), ("Part 2.mp3", 60.0), ("Part 3.mp3", 60.0)]
    assert convert_position(OLD3, new, 130.0) == 130.0


def test_mp3s_replaced_by_one_m4b_keep_the_position():
    assert convert_position(OLD3, [("Book.m4b", 180.0)], 130.0) == 130.0
    # The same, read from the books row (no name): the save-at-quit path.
    assert convert_position(OLD3, [(None, 180.0)], 130.0) == 130.0


def test_stale_rows_of_an_earlier_conversion_keep_the_position():
    """A book converted to one M4B earlier, whose three MP3 rows were never removed (before
    9eb9936 a book down to one file kept them): the Rescan sees 3 rows -> 1 file."""
    assert convert_position(OLD3, [("Book.m4b", 179.2)], 130.0) == 130.0


def test_a_file_added_in_front_still_converts():
    assert convert_position(OLD3[:2], [("00.mp3", 30.0)] + OLD3[:2], 70.0) == 100.0


def test_one_file_of_the_same_length_takes_the_place_of_a_renamed_one():
    old = [("01.mp3", 60.0), ("02.mp3", 45.0)]
    new = [("01.mp3", 60.0), ("02 - Chapter Two.mp3", 45.0), ("03.mp3", 30.0)]
    assert convert_position(old, new, 70.0) == 70.0


def test_a_removed_file_is_placed_in_the_scanners_order_not_as_plain_text():
    """A removed file is placed among the new files by file_order_key, the key the scanner
    sorts book_files by, so both agree on what comes after it."""
    from fabulor.library.relink import file_order_key
    old = [("a.mp3", 60.0), ("b.mp3", 61.5), ("c.mp3", 63.0)]
    new = [("a.mp3", 60.0), ("c.mp3", 63.0)]
    assert sorted(["c.mp3", "a.mp3"], key=file_order_key) == ["a.mp3", "c.mp3"]
    assert convert_position(old, new, 90.0) == pytest.approx(60.05)


# --- Near a file's end (Pryme, 2026-12-23) ---------------------------------------------------

def test_within_two_seconds_of_a_files_end_goes_to_the_next_file():
    """The player abandons a seek into a file's last 2 s and plays the file from its start:
    60/60/30 s files at 119 opened at 60.0."""
    old, new = [A, B], [A, B, ("03.mp3", 30.0)]
    assert convert_position(old, new, 119.0) == pytest.approx(120.05)
    assert convert_position(old, new, 117.5) == pytest.approx(117.5), "2.5 s before: kept"


def test_the_last_files_end_stays_where_it_is():
    assert convert_position([A], [("00.mp3", 10.0), A], 59.5) == pytest.approx(69.5)
