"""The sound output going away and coming back (audio_output.py, audio_recovery.py; NOTES.md,
2026-12-29). Pure logic with stand-ins: the real servers were restarted in an isolated session."""
import socket
import subprocess
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fabulor import audio_output, audio_recovery as ar
from fabulor.audio_output import NO_OUTPUT, READY, UNKNOWN, StuckWatch
from fabulor.audio_recovery import AudioRecovery, FreezeDetector
from fabulor.player import Player
from fabulor.session_recorder import SessionRecorder


# --- audio_output -----------------------------------------------------------------------------

DUMMY = "35\tauto_null\tPipeWire\tfloat32le 2ch 48000Hz\tIDLE\n"
REAL = "52\talsa_output.pci-0000_00.analog-stereo\tPipeWire\ts32le 2ch 48000Hz\tRUNNING\n"


@pytest.mark.parametrize("listing, real", [
    ("", False), (DUMMY, False), (REAL, True), (DUMMY + REAL, True), ("nonsense\n", False)])
def test_only_a_sink_other_than_the_dummy_counts(listing, real):
    assert audio_output.has_real_sink(listing) is real


def _pactl(monkeypatch, result, path="/usr/bin/pactl"):
    monkeypatch.setattr(audio_output.shutil, "which", lambda name: path)

    def run(*a, **k):
        assert k["timeout"] <= 2
        if isinstance(result, Exception):
            raise result
        return result
    monkeypatch.setattr(audio_output.subprocess, "run", run)


@pytest.mark.parametrize("result, expected", [
    (SimpleNamespace(returncode=0, stdout=REAL), READY),
    (SimpleNamespace(returncode=0, stdout=DUMMY), NO_OUTPUT),
    (SimpleNamespace(returncode=1, stdout=""), NO_OUTPUT),
    (subprocess.TimeoutExpired("pactl", 2), NO_OUTPUT),      # WirePlumber frozen
    (OSError(), NO_OUTPUT)])
def test_check_output(monkeypatch, result, expected):
    _pactl(monkeypatch, result)
    assert audio_output.check_output() == expected


def test_check_output_without_pactl(monkeypatch):
    _pactl(monkeypatch, None, path=None)
    assert audio_output.check_output() == UNKNOWN


def test_cut_closes_only_the_pulse_connection(tmp_path):
    (tmp_path / "pulse").mkdir()
    pairs = []
    for name in ("pulse/native", "other"):
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(str(tmp_path / name))
        srv.listen()
        cli = socket.socket(socket.AF_UNIX)
        cli.connect(str(tmp_path / name))
        cli.settimeout(0.2)
        pairs.append((cli, srv.accept()[0], srv))
    assert audio_output.cut_pulse_connections() == 1
    assert pairs[0][0].recv(1) == b""
    with pytest.raises(TimeoutError):
        pairs[1][0].recv(1)
    for group in pairs:
        for s in group:
            s.close()


def _until(cond, s=2.0):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_stuck_watch_cuts_when_mpv_stops_answering(monkeypatch):
    monkeypatch.setattr(StuckWatch, "LIMIT_S", 0.2)
    alive, cuts = [True], []
    watch = StuckWatch(30.0, lambda: alive[0], cut=lambda: cuts.append(1) or 1,
                       check=lambda: NO_OUTPUT)
    assert _until(lambda: cuts)
    alive[0] = False
    assert _until(lambda: not watch.active)


@pytest.mark.parametrize("result", [READY, UNKNOWN])
def test_stuck_watch_leaves_a_slow_device_alone(monkeypatch, result):
    monkeypatch.setattr(StuckWatch, "LIMIT_S", 0.1)
    monkeypatch.setattr(StuckWatch, "_RECHECK_S", 0.05)
    alive, cuts, checks = [True], [], []
    watch = StuckWatch(30.0, lambda: alive[0], cut=lambda: cuts.append(1),
                       check=lambda: checks.append(1) or result)
    assert _until(lambda: len(checks) > 3)
    assert not cuts
    monkeypatch.setattr(StuckWatch, "LIMIT_UNKNOWN_S", 0.2)
    assert _until(lambda: cuts, 1.0) == ([1] if result == UNKNOWN else [])
    alive[0] = False


def test_a_watch_knows_when_mpv_is_not_answering():
    watch = StuckWatch(0.0, lambda: False)
    assert watch.answering
    watch.asked()
    assert watch.answering                               # it has only just been asked
    watch._asked -= 0.5
    watch.asked()                                        # a later ping doesn't restart it
    assert not watch.answering
    watch.replied()
    assert watch.answering


def test_a_watch_is_extended_until_it_has_ended():
    watch = StuckWatch(0.0, lambda: True, cut=lambda: None)
    assert _until(lambda: not watch.active)
    assert not watch.extend(5)
    alive = [True]
    watch = StuckWatch(0.3, lambda: alive[0], cut=lambda: None)
    assert watch.extend(30)
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        watch.replied()
        time.sleep(0.02)
    assert watch.active
    alive[0] = False


def test_stuck_watch_ends_by_itself_when_mpv_answers():
    cuts = []
    watch = StuckWatch(0.0, lambda: True, cut=lambda: cuts.append(1))
    assert _until(lambda: not watch.active)
    assert not cuts


# --- FreezeDetector ---------------------------------------------------------------------------

def test_freeze_needs_two_seconds_of_ticks():
    d = FreezeDetector()
    for _ in range(FreezeDetector.FREEZE_TICKS):
        d.feed(10.0)
        assert not d.frozen
    d.feed(10.0)
    assert d.frozen and FreezeDetector.FREEZE_TICKS == 10


def test_a_seek_in_a_frozen_book_is_not_movement():
    d = FreezeDetector()
    for raw in (10.0, 400.0, 20.0, 900.0, 1200.0):
        d.feed(raw)
    assert not d.moving
    for raw in (1200.2, 1200.4, 1200.6):
        d.feed(raw)
    assert d.moving


# --- AudioRecovery ----------------------------------------------------------------------------

class Rig:
    """A window and a player in one; ``answers`` are the output checks' results in order,
    the last one repeating."""

    def __init__(self, *answers):
        self.t = 0.0
        self.raw, self.paused, self.moving, self.step = 50.0, False, True, 0.2
        self.output_was_open, self.current_output, self.time_pos = True, "pulse", 50.0
        self.answers = list(answers) or [READY]
        self.reopened, self.reloads, self.banner, self.did = 0, [], None, []
        self.reload_works = True
        self.rec = AudioRecovery(self, self, check=self._answer, clock=lambda: self.t)

    def _answer(self, token, done):
        done(token, self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])

    # player
    raw_position = property(lambda s: s.raw)
    pause = property(lambda s: s.paused)

    def reload_output(self):
        self.reopened += 1
        self.on_reopen()

    def on_reopen(self):
        self.moving = True

    # window
    def audio_should_be_moving(self):
        return not self.paused and self.rec.kind != ar.DROPPED

    def audio_paused(self): return self.paused
    def audio_book_id(self): return 7
    def audio_pause_session(self, at): self.did.append(("pause", at))
    def audio_resume_session(self): self.did.append("resume")
    def audio_reload_book(self, pos): self.reloads.append((pos, self.rec.wait_state["playing"]))
    def audio_reload_done(self): return self.reload_works
    def audio_gave_up_on_book(self): self.did.append("gave up")
    def audio_hold_position(self, book_id, pos): self.did.append(("hold", pos))
    def audio_show_banner(self, text): self.banner = text
    def audio_hide_banner(self, text): self.banner = None

    def run(self, seconds):
        for _ in range(round(seconds * 5)):
            self.t += 0.2
            if self.moving and not self.paused:
                self.raw += self.step
            self.rec.tick()

    def freeze(self):
        self.run(1)
        self.moving = False


def test_healthy_playback_is_left_alone():
    r = Rig()
    r.run(60)
    assert r.reopened == 0 and r.did == [] and r.rec.state == ar.IDLE


def test_frozen_book_gets_its_output_reopened():
    r = Rig()
    r.freeze()
    r.run(1.8)
    assert r.reopened == 0
    before = datetime.now()
    r.run(3)
    assert r.reopened == 1 and r.rec.state == ar.IDLE and r.banner is None
    (what, at), resumed = r.did
    assert (what, resumed) == ("pause", "resume") and at <= before


def test_output_is_never_reopened_while_there_is_none():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(60)
    assert r.reopened == 0 and r.banner == ar.TEXT_WAITING
    r.answers = [READY]
    r.run(7)
    assert r.reopened == 1 and r.banner is None and r.rec.state == ar.IDLE


def test_three_tries_then_the_banner():
    r = Rig()
    r.on_reopen = lambda: None
    r.freeze()
    r.run(120)
    assert r.reopened == 3 and r.banner == ar.TEXT_NO_SOUND and r.rec.state == ar.GAVE_UP
    r.moving = True                      # it came back some other way
    r.run(1)
    assert r.banner is None and r.rec.state == ar.IDLE and r.did[-1] == "resume"


def test_frozen_without_pactl_goes_straight_to_the_banner():
    r = Rig(UNKNOWN)
    r.freeze()
    r.run(5)
    assert r.reopened == 0 and r.banner == ar.TEXT_NO_SOUND


def test_a_dropped_book_isnt_reloaded_without_pactl():
    """The reload opens an output too, so it needs the check as much as ao-reload does."""
    r = Rig(UNKNOWN)
    r.rec.take_dropped_book(7, 152.0, True)
    r.run(30)
    assert r.reloads == [] and r.rec.state == ar.GAVE_UP
    assert r.banner == ar.TEXT_NO_SOUND and r.did[-1] == "gave up" and r.rec.pos == 152.0


def test_a_paused_book_is_not_frozen_and_pausing_stops_the_wait():
    r = Rig(NO_OUTPUT)
    r.paused = True
    r.run(30)
    assert r.did == []
    r.paused = False
    r.freeze()
    r.run(4)
    assert r.banner == ar.TEXT_WAITING
    r.paused = True
    r.run(1)
    assert r.banner is None and r.rec.state == ar.IDLE


def test_a_late_check_result_is_ignored_after_cancel():
    r = Rig()
    late = []
    r.rec._check = lambda token, done: late.append((token, done))
    r.freeze()
    r.run(3)
    r.rec.cancel()
    late[0][1](late[0][0], READY)
    assert r.reopened == 0 and r.rec.state == ar.IDLE


@pytest.mark.parametrize("playing", [True, False])
def test_dropped_book_reloads_where_it_was_and_as_it_was(playing):
    r = Rig(NO_OUTPUT, NO_OUTPUT, READY)
    r.moving = False
    r.rec.take_dropped_book(7, 152.0, playing)
    assert r.rec.holds_dropped_book and r.reloads == [] and r.banner == ar.TEXT_WAITING
    r.run(4)
    assert r.reloads == [(152.0, playing)] and r.rec.state == ar.IDLE and r.banner is None


def test_a_book_whose_output_never_opened_waits_too():
    """Launched, or picked, while there was no output (Pryme, 2026-12-29)."""
    r = Rig(NO_OUTPUT)
    r.output_was_open = False
    r.rec.take_dropped_book(7, 152.0, False)
    r.run(30)
    assert r.reloads == [] and r.banner == ar.TEXT_WAITING
    r.answers = [READY]
    r.run(7)
    assert r.reloads == [(152.0, False)] and r.rec.state == ar.RELOADING
    r.output_was_open = True
    r.run(1)
    assert r.rec.state == ar.IDLE and r.banner is None


@pytest.mark.parametrize("opened", [True, False])
def test_a_late_failure_of_a_given_up_reload_doesnt_start_the_count_again(opened):
    """A reload timed out, and its failure came in afterwards: still three tries in all."""
    r = Rig()
    r.reload_works, r.output_was_open = False, opened
    r.rec.take_dropped_book(7, 152.0, True)
    for _ in range(20):
        r.run(16)                            # past RELOAD_S
        r.rec.take_dropped_book(7, 0.0, True)
    assert [p for p, _ in r.reloads] == [152.0] * 3
    assert r.rec.state == ar.GAVE_UP and r.banner == ar.TEXT_NO_SOUND


def test_dropped_book_gives_up_after_three_reloads_and_play_tries_again():
    r = Rig()
    r.reload_works = False
    r.rec.take_dropped_book(7, 152.0, True)
    r.run(120)
    assert len(r.reloads) == 3 and r.banner == ar.TEXT_NO_SOUND and r.did[-1] == "gave up"
    assert not r.rec.holds_dropped_book
    assert r.rec.retry_dropped() and ("hold", 152.0) in r.did
    assert len(r.reloads) == 4


def test_a_reload_that_loses_its_output_again_counts_as_a_try():
    r = Rig()
    r.reload_works = False
    r.rec.take_dropped_book(7, 152.0, True)
    r.output_was_open = False
    for _ in range(3):
        r.rec.take_dropped_book(7, 0.0, True)
        r.run(1.4)
    assert [p for p, _ in r.reloads] == [152.0] * 3 and r.rec.state == ar.GAVE_UP


def test_a_reload_failing_for_another_reason_is_handed_over():
    r = Rig()
    r.reload_works = False
    r.rec.take_dropped_book(7, 152.0, True)
    r.rec.forget_reload()
    r.run(60)
    assert len(r.reloads) == 1 and r.rec.state == ar.IDLE


def test_every_step_is_logged_with_position_and_output(caplog):
    r = Rig(NO_OUTPUT, READY)
    r.freeze()
    r.run(6)
    lines = [m for m in caplog.messages if "[AUDIO-RECOVERY]" in m]
    assert all("pos=50.0" in m and "current-ao='pulse'" in m for m in lines)
    for step in ("DETECTED", "waiting", "ao-reload", "sound is back"):
        assert any(step in m for m in lines), step


# --- Player -----------------------------------------------------------------------------------

class FakeMpv:
    def __init__(self):
        self.sent = []
        self._event_thread = SimpleNamespace(is_alive=lambda: False)

    def command_async(self, *a):
        self.sent.append(a)
        return SimpleNamespace(add_done_callback=lambda cb: None)


@pytest.fixture
def player():
    p = Player(db=None, config=None)
    p.instance = FakeMpv()
    p._play_target = "book.m4b"
    p._cached_duration, p._cached_time_pos, p._file_open = 600.0, 152.0, True
    p._is_seeking, p._seek_target = False, None
    return p


class End:
    def __init__(self, text): self.text = text
    data = SimpleNamespace(reason=4)
    def as_dict(self): return {"file_error": self.text.encode(), "reason": b"error"}


def test_output_failure_means_no_position_and_no_seeks(player):
    assert player.position_known
    player._on_end_file(End(Player.AUDIO_OUTPUT_FAILED))
    assert not player.position_known
    player.seek_async(300.0)
    assert player.instance.sent == [] and player._seek_target is None and not player._is_seeking


def test_position_is_unknown_without_a_length(player):
    player._cached_duration = None
    assert not player.position_known


def test_writes_are_queued_only_while_an_output_is_being_opened(player):
    player.pause = True
    assert player.instance.pause is True and player.instance.sent == []
    player._output_watch = SimpleNamespace(answering=True)
    player.pause = False
    assert player.pause is True                          # what mpv last reported
    player._output_watch.answering = False
    player.pause = False
    player.speed = 1.5
    assert player.instance.pause is True                 # not waited for
    assert ("set", "pause", "no") in player.instance.sent
    assert ("set", "speed", "1.5") in player.instance.sent
    assert player.pause is False


def test_every_book_load_is_watched_and_one_watch_serves_them_all(player, monkeypatch):
    made = []

    class Watch:
        def __init__(self, seconds, alive): made.append(self); self.active, self.extended = True, 0
        def extend(self, seconds): self.extended += 1; return self.active
        def replied(self, *_): pass
        def asked(self): pass
    monkeypatch.setattr("fabulor.player.StuckWatch", Watch)
    monkeypatch.setattr("fabulor.player.QTimer", MagicMock())
    player.instance.play = lambda target: player.instance.sent.append(("play", target))
    player._play_file("/a.m4b")
    player._play_file("/b.m4b")
    assert len(made) == 1 and made[0].extended == 1
    assert ("play", "/b.m4b") in player.instance.sent
    made[0].active = False                               # ended: the next load needs its own
    player._play_file("/c.m4b")
    assert len(made) == 2
    player.instance = FakeMpv()                          # a new mpv: the old watch isn't on it
    player.watch_output_open()
    assert len(made) == 3


# --- Listening time ---------------------------------------------------------------------------

def test_frozen_time_is_not_listening():
    rec = SessionRecorder.__new__(SessionRecorder)
    rec._pause_timer = SimpleNamespace(start=lambda *a: None, stop=lambda: None)
    rec._session_listened_seconds = 0.0
    now = datetime.now()
    rec._session_segment_start = now - timedelta(seconds=60)
    rec.pause(now - timedelta(seconds=50))
    assert rec._session_listened_seconds == pytest.approx(10, abs=0.1)
    rec._session_segment_start = now
    rec.pause(now - timedelta(seconds=5))                # never negative
    assert rec._session_listened_seconds == pytest.approx(10, abs=0.1)


# --- MainWindow -------------------------------------------------------------------------------
# Unbound methods on a stand-in, like test_open_recovery.py.

import types                                                     # noqa: E402
from fabulor import app as app_mod                               # noqa: E402
from fabulor.app import MainWindow                               # noqa: E402
from fabulor.library import open_check                           # noqa: E402


def window(*names, **player):
    mw = MagicMock()
    for name in names:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw.player = SimpleNamespace(**{
        "position_known": True, "is_initialized": True, "time_pos": 0.05, "duration": 600.0, "is_seeking": False,
        "eof_reached": False, "mp3_seek_reload_pending": False, "speed": 1.0, "pause": False,
        "instance": object(), "raw_position": 10.0, "_seek_target": None,
        "_is_vt_file_switch": False, "_play_gated": False, "_failed_seek_target": None,
        "AUDIO_OUTPUT_FAILED": Player.AUDIO_OUTPUT_FAILED, "seek_async": MagicMock(), **player})
    mw.current_file, mw._last_saved_pos, mw._load_pos_known = "/b", 152.0, True
    mw._guard_on_for = lambda book_id: mw._open_guard is not None
    mw._position_trusted = lambda: True
    mw._open_guard = mw._reload_pending = None
    mw._waiting_state_for = lambda book_id: None
    mw._current_book_id = lambda: 7
    mw._in_stored_layout = lambda pos: pos
    mw._switch.in_deadzone = False
    return mw


@pytest.mark.parametrize("known", [False, True])
def test_position_is_saved_only_with_a_file_open_and_a_known_length(known):
    mw = window("_save_current_progress", "_get_current_position", position_known=known)
    mw._current_book = SimpleNamespace(path="/b")
    mw.player._logical_pos = mw.player._cached_time_pos = 0.05
    mw._save_current_progress()
    assert mw.db.update_progress.called is known
    assert mw.config.set_last_position.called is known
    assert mw._get_current_position() == (0.05 if known else 152.0)


@pytest.mark.parametrize("duration", [None, 0.0])
def test_forward_does_nothing_while_the_length_is_unknown(duration):
    mw = window("handle_forward", time_pos=152.0, duration=duration)
    mw.handle_forward()
    mw.player.seek_async.assert_not_called()


def test_forward_still_skips():
    mw = window("handle_forward", time_pos=152.0)
    mw.config.get_skip_duration.return_value = 10
    mw.handle_forward()
    mw.player.seek_async.assert_called_once_with(162.0)


@pytest.mark.parametrize("change", [
    {}, {"pause": True}, {"eof_reached": True}, {"is_seeking": True}, {"_seek_target": 5.0},
    {"position_known": False}, {"raw_position": None}, {"mp3_seek_reload_pending": True},
    {"_is_vt_file_switch": True}, {"_play_gated": True}, {"instance": None},
    "in_deadzone", "guard", "waiting"])
def test_when_the_position_must_be_moving(change):
    mw = window("audio_should_be_moving", **(change if isinstance(change, dict) else {}))
    if change == "in_deadzone":
        mw._switch.in_deadzone = True
    elif change == "guard":
        mw._open_guard = {"pos": 1.0}
    elif change == "waiting":
        mw._waiting_state_for = lambda book_id: {"playing": True}
    assert mw.audio_should_be_moving() is (change == {})


@pytest.mark.parametrize("reason", ["File missing.", "unrecognized file format",
                                    "no audio files in folder"])
def test_a_missing_or_broken_file_never_enters_the_recovery(reason):
    mw = window("_take_dropped_book")
    mw.audio_recovery.holds_dropped_book = False
    assert mw._take_dropped_book(reason, 7) is False
    mw.audio_recovery.take_dropped_book.assert_not_called()
    mw.audio_recovery.holds_dropped_book = True         # it broke while being brought back
    assert mw._take_dropped_book(reason, 7) is False
    mw.audio_recovery.forget_reload.assert_called_once()


@pytest.mark.parametrize("seek, time_pos, expected", [
    (300.0, 153.0, 300.0), (None, 153.0, 153.0), (None, None, 152.0)])
def test_dropped_book_position(seek, time_pos, expected):
    mw = window("_take_dropped_book", time_pos=time_pos, _failed_seek_target=seek)
    mw.audio_recovery.holds_dropped_book = False
    mw._playing_at_failure = lambda: False
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is True
    mw.audio_recovery.take_dropped_book.assert_called_once_with(7, expected, False)


@pytest.mark.parametrize("time_pos", [None, 0.0, 0.025])
def test_a_book_that_never_got_ready_keeps_its_stored_position(time_pos):
    """A launch with no output: the player is at the file's start (an MP3's isn't exactly 0)."""
    mw = window("_take_dropped_book", time_pos=time_pos)
    mw.audio_recovery.holds_dropped_book = False
    mw._load_pos_known, mw._stored_position = False, lambda book_id: 150.0
    mw._playing_at_failure = lambda: False
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is True
    mw.audio_recovery.take_dropped_book.assert_called_once_with(7, 150.0, False)


def test_a_reload_after_a_relink_is_taken_but_a_running_check_is_left_alone():
    mw = window("_take_dropped_book", _failed_seek_target=60.0)
    mw.audio_recovery.holds_dropped_book = False
    mw._waiting_state_for = lambda book_id: {"playing": True}
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is False
    mw.audio_recovery.take_dropped_book.assert_not_called()
    mw._reload_pending = {"book_id": 7, "playing": True}
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is True
    mw.audio_recovery.take_dropped_book.assert_called_once_with(7, 60.0, True)
    assert mw._reload_pending is None


@pytest.mark.parametrize("result", [open_check.OK, open_check.MISSING])
def test_dropped_book_is_checked_before_its_reload(monkeypatch, result):
    mw = window("audio_reload_book", "_on_audio_reload_checked")
    monkeypatch.setattr(app_mod, "run_check_async", lambda db, path, tok, cb: cb(tok, result))
    monkeypatch.setattr(app_mod, "QTimer", SimpleNamespace(singleShot=lambda ms, fn: None))
    mw._audio_reload_token = mw._failed_check_token = 0
    rec = mw.audio_recovery
    rec.state, rec.book_id, rec.wait_state = ar.RELOADING, 7, {"playing": False}
    mw.audio_reload_book(152.0)
    if result == open_check.OK:
        mw._reload_current.assert_called_once_with("/b", False, 152.0)
        rec.forget_reload.assert_not_called()
    else:
        mw._reload_current.assert_not_called()
        rec.forget_reload.assert_called_once()
        assert mw._on_failed_open_checked.call_args[0][1] == result
