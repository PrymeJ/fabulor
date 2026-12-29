"""A single-file book whose audio name isn't valid UTF-8 plays like any other (2026-12-29).

It was in the Library but nothing played: python-mpv's play() raises on such a path, and the
signal that carried it to the Qt thread had already replaced the bad bytes."""
import ctypes.util
import os
from types import SimpleNamespace

import pytest

from fabulor.player import Player, _mpv_path

from test_realapp_open_recovery import _run

ODD = os.fsdecode(b"/books/caf\xe9.mp3")


def test_only_an_odd_name_is_sent_as_bytes():
    assert _mpv_path("/books/café.mp3") == "/books/café.mp3"
    assert _mpv_path(ODD) == b"/books/caf\xe9.mp3"


@pytest.fixture
def odd_names_allowed(tmp_path):
    try:
        open(os.fsencode(str(tmp_path)) + b"/caf\xe9", "wb").close()
    except OSError:
        pytest.skip("filesystem rejects non-UTF-8 file names")


@pytest.mark.parametrize("named, matches", [(b"caf\xe9", True), (b"other", False)])
def test_a_cue_names_the_file_in_latin1(tmp_path, odd_names_allowed, named, matches):
    cue = tmp_path / "book.cue"
    cue.write_bytes(b'FILE "' + named + b'.m4b" MP4\n  TRACK 01 AUDIO\n'
                    b'    TITLE "One"\n    INDEX 01 00:00:00\n'
                    b'  TRACK 02 AUDIO\n    TITLE "Two"\n    INDEX 01 05:00:00\n')
    audio = type(tmp_path)(os.fsdecode(os.fsencode(str(tmp_path)) + b"/caf\xe9.m4b"))
    chapters = Player._parse_cue(SimpleNamespace(), cue, audio, 600.0)
    assert bool(chapters) is matches


@pytest.mark.skipif(ctypes.util.find_library("mpv") is None, reason="libmpv not installed")
@pytest.mark.parametrize("kind", ["mp3", "cue"])
def test_play_seek_close_reopen_resume(tmp_path_factory, odd_names_allowed, kind):
    r = _run(f"non_utf8_{kind}", tmp_path_factory)
    assert r["errors"] == []
    assert r["loaded"] and r["played"] and r["short_seek"] and r["long_seek"]
    assert r["chapters"] == (["Part 1", "Part 2", "Part 3"] if kind == "cue" else [])
    assert r["closed_at"] == pytest.approx(253, abs=5)
    for where in ("config", "db"):
        assert r["stored"][where] == pytest.approx(r["closed_at"], abs=1)
    assert r["reloaded"] and r["restored_at"] == pytest.approx(r["closed_at"], abs=1)
    assert r["paused"] is False and r["resumed_at"] > r["restored_at"] + 0.5
    assert r["missing"] is False
