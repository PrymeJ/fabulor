"""open_check.STALE (Pryme, 2026-12-23): a folder with several audio files whose stored rows
are none or only some of them, which the player can't open; and the scanner's REREAD_NOW
request that re-reads such a book."""
from fabulor.library import open_check
from fabulor.library.scanner import REREAD_NOW, merge_small_requests

from test_scanner_relink import _write_mp3


def _check(d, rows):
    inputs = {"location": None, "recorded": None, "files": [str(d / r) for r in rows]}
    return open_check.check_inputs(inputs, str(d))


def _folder(tmp_path, names):
    d = tmp_path / "book"
    d.mkdir()
    for n in names:
        _write_mp3(d / n, 5)
    return d


def test_several_files_and_no_rows_is_stale(tmp_path):
    assert _check(_folder(tmp_path, ["01.mp3", "02.mp3"]), []) == open_check.STALE


def test_rows_for_only_some_files_is_stale(tmp_path):
    d = _folder(tmp_path, ["01.mp3", "02.mp3", "03.mp3"])
    assert _check(d, ["01.mp3", "02.mp3"]) == open_check.STALE


def test_rows_for_every_file_is_ok(tmp_path):
    d = _folder(tmp_path, ["01.mp3", "02.mp3"])
    assert _check(d, ["01.mp3", "02.mp3"]) == open_check.OK


def test_a_stored_file_gone_is_still_missing(tmp_path):
    # A folder being moved away loses its files one by one: not re-read (its rows would
    # shrink and the copy could no longer relink).
    d = _folder(tmp_path, ["01.mp3", "03.mp3"])
    assert _check(d, ["01.mp3", "02.mp3"]) == open_check.MISSING


def test_one_file_with_old_rows_is_ok(tmp_path):
    # The player plays a lone file without reading the rows.
    assert _check(_folder(tmp_path, ["01.mp3"]), ["01.mp3", "02.mp3"]) == open_check.OK


def test_without_the_per_file_part_it_is_never_stale(tmp_path):
    d = _folder(tmp_path, ["01.mp3", "02.mp3"])
    inputs = {"location": None, "recorded": None, "files": []}
    assert open_check.check_inputs(inputs, str(d), files=False) == open_check.OK


def _req(reread):
    return {"locations": None, "ready": {}, "wait": False, "flag_gone": None,
            "reread": reread, "reread_settled": [],
            "check_all": False}


def test_an_app_reread_is_not_replaced_by_a_watcher_snapshot():
    merged = merge_small_requests(_req({"/b": REREAD_NOW}), _req({"/b": "snap", "/c": "s"}))
    assert merged["reread"] == {"/b": REREAD_NOW, "/c": "s"}
    merged = merge_small_requests(_req({"/b": "snap"}), _req({"/b": REREAD_NOW}))
    assert merged["reread"] == {"/b": REREAD_NOW}
