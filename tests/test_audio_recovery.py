"""The sound output going away and coming back (audio_output.py, audio_recovery.py; NOTES.md,
2026-12-29 and 2026-12-30). Pure logic with stand-ins: the real servers were restarted in an isolated session."""
import socket
import subprocess
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from fabulor import audio_output, audio_recovery as ar
from fabulor.audio_output import NO_OUTPUT, READY, UNKNOWN, OutputCheck, StuckWatch
from fabulor.audio_output import check_output as real_check_output     # conftest replaces it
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
    assert real_check_output() == expected


def test_check_output_without_pactl(monkeypatch):
    _pactl(monkeypatch, None, path=None)
    assert real_check_output() == UNKNOWN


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
    for raw in (1200.2, 1200.4, 1200.6, 1200.8, 1201.0):
        assert not d.moving
        d.feed(raw)
    assert d.moving


# Steps of the position per 200 ms tick, in ms, right after a reopen, from Pryme's log of
# 2026-12-30 (at 1.5x). The dead ones are silent streams the old test (any change is movement,
# three in a row) called "sound is back".
DEAD = {
    "06:01:36": "0 -.1 0 0 0 .1 -.1 .1 0 -.2 .1 -.1 .1 0 0 -.1 0 .1 -.1 0 0 0 0 0 0",
    "06:03:31": ".1 0 -.1 .1 .01 .01 0 .01 0 .1 -.1 0 0 .1 0 0 0 -.1 .2 -.1 0 0 0 0 0 0",
    "06:03:38": "0 0 0 0 0 0 0 0 .1 0 36.1 0 0 0 0 0 0 0 -.1 -.1 .1 0 0 0 38.5",
    "06:04:27": "40 -.2 0 .1 0 -.1 1.5 -1.4 0 0 .1 -.1 -.1 .01 .01 .01 .1 -.1 0 .1 -.1 .1 -.1",
    "one buffer": "650 -.3 .1 .01 .01 .01 -.1 0 .1 0 0 .01 .01 .01 0 0"}
ALIVE = {
    "05:59:24": "372.8 448 298.6 298.6 448 298.6 373.4 298.7",
    "06:03:07": "224.1 373.5 298.5 373.4 298.7 373.3 373.3 298.8",
    "0.5x": "100 75 125 100 100 100",
    "a late start and one empty tick": "0 0 75 300 0 300 300 300"}


def _replay(steps):
    d, raw, seen = FreezeDetector(), 2272.8, set()
    d.feed(raw)
    for step in steps.split():
        raw += float(step) / 1000
        d.feed(raw)
        seen |= {name for name in ("moving", "frozen") if getattr(d, name)}
    return seen


@pytest.mark.parametrize("when", DEAD)
def test_a_dead_streams_jitter_is_a_freeze_and_not_playback(when):
    assert _replay(DEAD[when]) == {"frozen"}


@pytest.mark.parametrize("when", ALIVE)
def test_real_playback_is_recognised(when):
    assert _replay(ALIVE[when]) == {"moving"}


# --- AudioRecovery ----------------------------------------------------------------------------

class Rig:
    """A window and a player in one; ``answers`` are the output checks' results in order,
    the last one repeating. mpv is modelled by ``ao``, ``paused`` and ``raw``."""

    def __init__(self, *answers, playing=True):
        self.t = 0.0
        self.raw, self.moving, self.step = 50.0, True, 0.2
        self.ao, self.silent, self.paused, self.wants = "pulse", False, not playing, playing
        self.load_undecided, self.settled, self.position_known = False, True, True
        self.mpv_seeking = False
        self.answers = list(answers) or [READY]
        self.opens = True                    # does going back to the real output work?
        self.reopened, self.switched, self.reseeks, self.did = 0, 0, 0, []
        self.banner, self.shown, self.free, self.session = None, [], True, playing
        self.jitter = False                  # a dead stream's position trembles
        self.blocker = "a flow animation"    # while not free
        self.rec = AudioRecovery(self, self, check=self._answer, clock=lambda: self.t)

    def _answer(self, token, done):
        done(token, self.answers.pop(0) if len(self.answers) > 1 else self.answers[0])

    # player
    raw_position = property(lambda s: s.raw)
    time_pos = property(lambda s: s.raw)
    current_output = property(lambda s: s.ao)
    pause = property(lambda s: s.paused)
    sound_open = property(lambda s: s.ao == "pulse" and s.opens)

    def reload_output(self):
        self.reopened += 1
        self.on_reopen()

    def on_reopen(self):
        self.moving = True

    def go_silent(self): self.ao, self.silent, self.paused = "null", True, True
    def open_sound(self): self.ao, self.switched = "pulse", self.switched + 1
    def end_silence(self): self.silent = False
    def retry_seek(self): self.reseeks += 1

    # window
    def audio_should_be_moving(self): return not self.paused and not self.silent
    def audio_paused(self): return self.paused
    def audio_wants_playing(self): return self.wants
    def audio_may_switch(self): return self.settled
    def audio_book_id(self): return 7

    def audio_play(self):
        assert not self.silent and self.ao == "pulse"
        self.paused, self.session, self.moving = False, True, self.opens
        self.rec.play_pressed()              # MainWindow._set_wants_playing does this

    def audio_pause_session(self, at): self.did.append(("pause", at)); self.session = False
    def audio_resume_session(self): self.session = True
    def audio_gave_up(self): self.wants = False
    def audio_banner_text(self): return self.banner
    def audio_banner_blocked_by(self): return None if self.free else self.blocker
    def audio_show_banner(self, text): self.banner = text; self.shown.append(text)
    def audio_hide_banner(self): self.banner = None

    def run(self, seconds):
        for _ in range(round(seconds * 5)):
            self.t += 0.2
            if self.moving and not self.paused:
                self.raw += self.step
            elif self.jitter and not self.paused:
                self.raw += 0.0004 if round(self.t * 5) % 7 else -0.0024
            self.rec.tick()
            assert self.paused or self.ao != "null", "unpaused on the silent output"
            assert not (self.session and self.silent), "listening to silence"

    def freeze(self):
        self.run(1)
        self.moving = False

    def pick(self, silent):
        """Another book: MainWindow closes the session; Player._start_book then decides."""
        self.rec.book_picked(self.wants)
        self.wants, self.session, self.paused = False, False, True
        self.run(0.4)                        # the panel slides out
        if silent and not self.silent:
            self.go_silent()
        self.load_undecided = False

    def drop(self):
        """What MainWindow does with a dropped book."""
        self.go_silent()
        self.rec.book_dropped(self.wants)

    def play(self):
        self.wants = True
        if not self.silent:
            self.paused = False
        self.rec.play_pressed()

    def press_pause(self):
        self.wants, self.paused = False, True
        self.rec.pause_pressed()


def test_healthy_playback_is_left_alone():
    r = Rig()
    r.run(60)
    r.play()
    r.run(5)
    assert (r.reopened, r.switched, r.did, r.shown) == (0, 0, [], [])
    assert r.rec.state == ar.IDLE and not r.rec._banner_due and r.session


def _seek(r, seconds):
    """mpv names the target at once, then stands still until it has decoded its way there."""
    r.raw, r.moving, r.mpv_seeking = r.raw - 1000, False, True
    r.run(seconds)
    r.mpv_seeking = False


def test_a_slow_seek_is_not_lost_sound():
    r = Rig()
    r.run(1)
    _seek(r, 12)
    r.moving = True
    r.run(5)
    assert (r.reopened, r.did, r.shown, r.silent) == (0, [], [], False)
    assert r.rec.state == ar.IDLE and r.session


def test_sound_lost_during_a_seek_is_found_once_the_seek_is_done():
    r = Rig(NO_OUTPUT)
    r.run(1)
    _seek(r, 6)
    assert r.did == [] and not r.silent
    r.run(2.4)
    assert r.silent and r.did and r.did[0][0] == "pause"
    r.run(2)
    assert r.banner == ar.TEXT_WAITING


def test_a_seek_that_never_ends_doesnt_hide_lost_sound():
    r = Rig(NO_OUTPUT)
    r.run(1)
    _seek(r, 14)
    assert not r.silent
    r.mpv_seeking = True
    r.run(4)
    assert r.silent and r.banner == ar.TEXT_WAITING


def test_each_seek_gets_its_own_time():
    r = Rig()
    for _ in range(3):
        r.moving = True
        r.run(2)
        _seek(r, 12)
    assert r.did == [] and r.reopened == 0


def test_frozen_book_whose_output_is_already_back_is_reopened():
    r = Rig()
    r.freeze()
    r.run(1.8)
    assert r.reopened == 0
    before = datetime.now()
    r.run(3)
    assert r.reopened == 1 and r.rec.state == ar.IDLE and r.shown == [] and not r.silent
    (what, at), = r.did
    assert what == "pause" and at <= before and r.session


def test_frozen_without_an_output_waits_in_silence_then_plays():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(60)
    assert r.silent and r.paused and r.reopened == r.switched == 0
    assert r.banner == ar.TEXT_WAITING and r.shown == [ar.TEXT_WAITING]
    r.answers = [READY]
    r.run(7)
    assert (r.switched, r.ao, r.paused, r.silent, r.banner) == (1, "pulse", False, False, None)
    assert r.session and r.rec.state == ar.IDLE


def test_a_paused_book_stays_paused_and_quiet_all_the_way():
    r = Rig(NO_OUTPUT, playing=False)
    r.drop()
    r.run(30)
    assert r.silent and r.shown == []
    r.answers = [READY]
    r.run(7)
    assert (r.ao, r.paused, r.silent, r.shown) == ("pulse", True, False, [])


def test_play_and_pause_while_waiting():
    r = Rig(NO_OUTPUT, playing=False)
    r.go_silent()                            # loaded while there was no output
    r.run(3)
    assert r.shown == []
    r.play()
    r.run(1)
    assert r.banner == ar.TEXT_WAITING and r.paused
    r.press_pause()
    r.run(3)
    r.play()
    r.run(3)
    r.press_pause()
    r.pick(silent=True)
    r.press_pause()
    r.run(3)
    assert r.banner == ar.TEXT_WAITING and r.shown == [ar.TEXT_WAITING]    # it never moved
    r.answers = [READY]
    r.run(7)
    assert r.paused and r.ao == "pulse" and r.banner is None


def test_pause_before_the_banner_came_up_keeps_it_away():
    r = Rig(NO_OUTPUT)
    r.free = False
    r.freeze()
    r.run(5)
    r.press_pause()
    r.free = True
    r.run(5)
    assert r.silent and r.shown == []


def test_after_another_message_the_banner_comes_back_also_when_paused():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.banner, r.free = None, False           # "Scan cancelled." took its place
    r.press_pause()
    r.run(3)
    assert r.banner is None
    r.free = True
    r.run(1)
    assert r.banner == ar.TEXT_WAITING
    r.banner, r.free, r.answers = None, False, [READY]
    r.run(7)
    r.free = True
    r.run(3)
    assert r.banner is None                  # the sound came back meanwhile


def test_a_pause_while_the_tries_run_leaves_the_banner_until_an_output_is_there():
    """The output opens but nothing plays; paused between two tries, then it is gone again."""
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.audio_play = lambda: (setattr(r, "paused", False), setattr(r, "moving", False))
    r.answers = [READY]
    while r.rec.kind != ar.FROZEN or r.rec.state != ar.WAITING:
        r.run(0.2)
    r.answers = [NO_OUTPUT]
    r.press_pause()
    r.run(10)
    assert r.silent and r.banner == ar.TEXT_WAITING and r.shown == [ar.TEXT_WAITING]
    r.answers = [READY]
    r.run(7)
    assert r.banner is None and r.paused


def test_giving_up_replaces_the_text_and_pause_leaves_it():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.opens, r.answers = False, [READY]
    r.run(120)
    r.press_pause()
    r.run(5)
    assert r.shown == [ar.TEXT_WAITING, ar.TEXT_NO_SOUND] and r.banner == ar.TEXT_NO_SOUND


def test_a_pick_that_finds_an_output_hides_the_banner_once_it_is_open():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.pick(silent=True)
    r.silent, r.ao, r.opens = False, "pulse", False      # Player._start_book, not open yet
    r.rec.book_picked(False)
    r.load_undecided = False
    r.run(3)
    assert r.banner == ar.TEXT_WAITING
    r.opens = True
    r.run(0.2)
    assert r.banner is None


def test_play_finds_an_output_that_went_away_during_the_pause():
    r = Rig(NO_OUTPUT, playing=False)
    r.moving = False
    r.run(10)
    assert not r.silent                      # nothing tells us, and nothing needs it yet
    r.play()
    assert r.silent and r.paused
    r.run(1)
    assert r.banner == ar.TEXT_WAITING


def test_a_late_wrong_answer_to_plays_own_check_doesnt_stop_playback():
    r = Rig(playing=False)
    late = []
    r.rec._check = lambda token, done: late.append((token, done))
    r.play()
    r.run(2)
    late[0][1](late[0][0], NO_OUTPUT)        # pactl timed out, but the book plays
    assert not r.silent and not r.paused
    r.run(5)
    assert r.shown == [] and r.rec.state == ar.IDLE


def test_the_banner_waits_for_animations():
    r = Rig(NO_OUTPUT)
    r.free = False
    r.freeze()
    r.run(10)
    assert r.shown == []
    r.free = True
    r.run(0.2)
    assert r.shown == []                     # the theme fade starts a moment after the flow
    r.run(0.2)
    assert r.banner == ar.TEXT_WAITING


def test_a_pick_leaves_the_banner_up_and_the_wait_running():
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.pick(silent=True)
    r.run(5)
    assert r.shown == [ar.TEXT_WAITING] and r.banner == ar.TEXT_WAITING
    r.answers = [READY]
    r.run(7)
    assert r.banner is None and r.paused and r.ao == "pulse"


@pytest.mark.parametrize("was_playing", [True, False])
def test_a_pick_before_the_freeze_was_noticed(was_playing):
    """The banner was due but not up: only then does an ordinary pick show it."""
    r = Rig(NO_OUTPUT, playing=was_playing)
    r.pick(silent=True)
    r.run(5)
    assert r.shown == ([ar.TEXT_WAITING] if was_playing else [])


def test_a_late_answer_on_a_working_system_shows_nothing():
    r = Rig(READY)
    r.pick(silent=True)
    r.play()
    r.run(10)
    assert (r.ao, r.paused, r.shown) == ("pulse", False, [])


def test_three_tries_then_the_banner_and_play_tries_again():
    r = Rig()
    r.opens = False
    r.drop()
    r.run(120)
    assert r.switched == 3 and r.rec.state == ar.GAVE_UP and r.banner == ar.TEXT_NO_SOUND
    assert r.silent and not r.wants
    r.opens = True
    r.play()
    r.run(3)
    assert (r.ao, r.paused, r.silent, r.banner) == ("pulse", False, False, None)


def test_the_give_up_text_asks_for_play_only_while_play_is_what_it_takes():
    assert ar.TEXT_NO_SOUND == "No sound. Press Play to retry."
    r = Rig(UNKNOWN)
    r.freeze()
    r.run(5)
    r.opens = False
    r.play()
    r.run(1)
    assert r.switched == 1 and r.banner == ar.TEXT_WAITING
    r.run(30)
    assert r.banner == ar.TEXT_NO_SOUND and not r.wants
    r.play()                                 # and every time again
    r.run(1)
    assert r.switched == 2


def test_giving_up_during_a_reload_leaves_the_button_on_play():
    mw = window("audio_gave_up", "_set_wants_playing")
    waiting = {"playing": True}
    mw._waiting_state_for = lambda book_id: waiting
    mw.audio_gave_up()
    assert waiting == {"playing": False} and mw._wants_playing is False
    mw.audio_recovery.pause_pressed.assert_not_called()


def test_a_pick_after_giving_up_starts_afresh():
    r = Rig()
    r.opens = False
    r.drop()
    r.run(120)
    r.pick(silent=True)
    r.opens = True
    r.run(5)
    assert r.ao == "pulse" and not r.silent and r.banner is None


def test_an_output_that_goes_away_again_counts_as_a_try():
    r = Rig()
    r.opens = False
    r.drop()
    for _ in range(3):
        r.run(1.4)
        r.drop()                             # mpv dropped it while opening the output
    assert r.switched <= 3 and r.rec.state == ar.GAVE_UP


def test_frozen_three_times_gives_up_in_silence():
    r = Rig()
    r.on_reopen = lambda: None
    r.freeze()
    r.run(120)
    assert r.reopened == 3 and r.rec.state == ar.GAVE_UP
    assert r.silent and r.banner == ar.TEXT_NO_SOUND


def test_a_trembling_dead_stream_uses_the_tries_up_too():
    """It counted as "sound is back" each time, so the count started again: no end to it."""
    r = Rig()
    r.on_reopen, r.jitter = lambda: None, True
    r.freeze()
    r.run(120)
    assert r.reopened == 3 and r.rec.state == ar.GAVE_UP and r.banner == ar.TEXT_NO_SOUND
    assert not r.session


def test_a_seek_that_never_lands_isnt_asked_again_for_ever(caplog):
    r = Rig(NO_OUTPUT)
    r.freeze()
    r.run(5)
    r.settled, r.rec.state = False, ar.GAVE_UP
    r.run(60)
    assert r.reseeks == AudioRecovery.MAX_RESEEKS == 2
    assert sum("not asked again" in m for m in caplog.messages) == 1
    r.settled = True
    r.run(1)
    r.settled = False                        # another seek gets its own two
    r.run(60)
    assert r.reseeks == 4
    r.drop()                                 # and so does a book that is opened again
    r.run(60)
    assert r.reseeks == 6


def _banner_lines(caplog):
    return [m.split("| ")[1] for m in caplog.messages if "banner" in m]


def test_the_banner_and_what_holds_it_back_are_logged_once_each(caplog):
    r = Rig(NO_OUTPUT)
    r.free = False
    r.freeze()
    r.run(5)
    r.blocker = "another message ('Loading library... (1/62)')"
    r.run(1)
    r.blocker = "another message ('Loading library... (9/62)')"
    r.run(1)
    r.free = True
    r.run(5)
    r.answers = [READY]
    r.run(7)
    assert _banner_lines(caplog) == [
        "banner due, held back by a flow animation",
        "banner due, held back by another message ('Loading library... (1/62)')",
        f"banner shown: {ar.TEXT_WAITING!r}",
        "banner hidden: the sound is back"]


def test_a_banner_that_isnt_needed_any_more_is_logged_too(caplog):
    r = Rig(NO_OUTPUT)
    r.free = False
    r.freeze()
    r.run(5)
    r.press_pause()
    assert _banner_lines(caplog)[-1] == "banner no longer due: paused before it came up"
    r.play()
    r.free = True
    r.run(2)
    r.banner, r.free, r.answers = None, False, [READY]   # another message has its place
    r.run(7)
    assert _banner_lines(caplog)[-1].startswith("banner over while another message was up")


def test_without_pactl_only_play_opens_an_output():
    r = Rig(UNKNOWN)
    r.freeze()
    r.run(30)
    assert (r.reopened, r.switched) == (0, 0) and r.silent
    assert r.rec.state == ar.GAVE_UP and r.banner == ar.TEXT_NO_SOUND
    r.play()
    r.run(3)
    assert r.switched == 1 and not r.paused and r.ao == "pulse"


def test_the_output_isnt_changed_under_a_seek_or_a_load():
    r = Rig(READY, playing=False)
    r.settled = False
    r.drop()
    r.run(5)
    assert r.switched == 0 and r.reseeks == 1    # a seek that doesn't land is asked again
    r.settled = True
    r.run(1)
    assert r.switched == 1
    r = Rig(READY, playing=False)
    r.settled = False
    r.drop()
    r.run(AudioRecovery.UNSETTLED_S + 2)
    assert r.switched == 1                       # but it can't hold the sound up for ever


def test_a_late_check_result_is_ignored_once_the_book_is_gone():
    r = Rig()
    late = []
    r.rec._check = lambda token, done: late.append((token, done))
    r.freeze()
    r.run(3)
    r.rec.book_removed()
    late[0][1](late[0][0], NO_OUTPUT)
    assert not r.silent and r.reopened == 0 and r.rec.state == ar.IDLE


def test_every_step_is_logged_with_position_and_output(caplog):
    r = Rig(NO_OUTPUT, READY)
    r.freeze()
    r.run(8)
    lines = [m for m in caplog.messages if "[AUDIO-RECOVERY]" in m]
    assert all("pos=5" in m and "current-ao='" in m for m in lines)
    for step in ("DETECTED", "waiting", "back to it", "sound is back"):
        assert any(step in m for m in lines), step


# --- Player -----------------------------------------------------------------------------------

class FakeMpv:
    def __init__(self):
        self.sent = []
        self.path, self.pause, self.ao = "book.m4b", False, "pulse"
        self.chapter_list = []
        self.duration = 100.0
        self.mpv_version_tuple = (0, 40, 0)
        self._event_thread = SimpleNamespace(is_alive=lambda: False)

    def play(self, path):
        self.sent.append(("play", path))

    def command(self, *a):
        self.sent.append(a)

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
    p._logical_pos, p._kept_duration, p._was_loaded = 152.0, 600.0, True
    p.watch_output_open = lambda seconds=4.0: None
    return p


class End:
    def __init__(self, text): self.text = text
    data = SimpleNamespace(reason=4)
    def as_dict(self): return {"file_error": self.text.encode(), "reason": b"error"}


def test_output_failure_means_no_position_but_seeks_are_kept(player):
    assert player.position_known
    player._on_end_file(End(Player.AUDIO_OUTPUT_FAILED))
    player._cached_duration = None                       # mpv has no file
    assert not player.position_known and player.can_seek and player.duration == 600.0
    player.seek_async(300.0)
    player.seek_async(player.time_pos + 10)              # the next skip counts from there
    assert player.instance.sent == [] and not player._is_seeking
    assert player.time_pos == player._failed_seek_target == 310.0


def _dropped(player):
    player._on_end_file(End(Player.AUDIO_OUTPUT_FAILED))
    player._cached_duration = None
    player.instance.sent.clear()


def test_a_dropped_file_reopens_silent_and_paused_where_it_was(player):
    ready = []
    player.book_ready.connect(lambda: ready.append(1))
    _dropped(player)
    player.reopen_silently(152.0)
    assert player.instance.ao == "null" and player.instance.pause is True and player.silent
    assert player.instance.sent == [("loadfile", "book.m4b")] and player.time_pos == 152.0
    player._cached_duration = 600.0
    player._on_file_loaded(None)
    assert ("seek", 152.0, "absolute+exact") in player.instance.sent
    assert player._seek_target == 152.0 and player.position_known
    assert ready == []                                   # not a load: no flow, no restore


def test_a_seek_before_the_file_is_open_again_wins(player):
    _dropped(player)
    player.reopen_silently(152.0)
    player.seek_async(400.0)
    assert player.time_pos == 400.0
    player._cached_duration = 600.0
    player._on_file_loaded(None)
    assert [c for c in player.instance.sent if c[0] == "seek"] == [
        ("seek", 400.0, "absolute+exact")]


def _multi(player):
    player._virtual_timeline = [
        {"file_path": f"{i}.mp3", "cumulative_start": i * 100.0, "duration": 100.0}
        for i in range(3)]
    player._book_duration = 300.0
    player._chapter_list = [{"time": i * 100.0, "title": str(i)} for i in range(3)]
    player._logical_pos = 50.0


def test_a_multi_file_book_reopens_in_the_file_sought_to(player, monkeypatch):
    monkeypatch.setattr("os.path.exists", lambda path: True)
    monkeypatch.setattr("os.path.getsize", lambda path: 1000)
    _multi(player)
    _dropped(player)
    player.seek_async(230.0)                             # before MainWindow handled the drop
    player.reopen_silently(player._failed_seek_target)
    assert player.instance.sent == [("loadfile", "2.mp3")] and player._current_vt_index == 2
    switched = []
    player.file_switched.connect(lambda: switched.append(1))
    player.instance.path, player._cached_time_pos = "2.mp3", 0.0
    player._on_file_loaded(None)
    assert ("seek", 30.0, "absolute+exact") in player.instance.sent and switched == [1]
    assert not player._is_vt_file_switch


def test_reopening_near_the_books_end_doesnt_lose_the_position(player):
    """seek_async refuses the last 2 s; the reopened file would then sit at 0."""
    _dropped(player)
    player.reopen_silently(599.0)
    assert player.time_pos == 597.5


def test_nothing_unpauses_the_player_on_the_silent_output(player):
    player.go_silent()
    player.pause = False
    assert player.instance.pause is True and player.pause is True
    player._mp3_seek_reload_pending, player._mp3_seek_was_playing = True, True
    player._on_file_loaded(None)                         # a long MP3 seek's reload
    assert player.instance.pause is True
    _multi(player)
    player._advance_or_finish()                          # the next file of the book
    assert player.instance.pause is True and ("play", "1.mp3") in player.instance.sent
    player.end_silence()
    player.pause = False
    assert player.instance.pause is False


def test_the_pause_of_going_silent_isnt_a_files_end(player):
    _multi(player)
    player.go_silent()
    player.instance.time_pos, player.instance.duration = 99.5, 100.0
    player._on_pause_test("pause", True)
    assert player._current_vt_index == 0


def test_changing_the_output_goes_back_to_the_exact_spot(player):
    player.go_silent()
    assert player.instance.sent == [("seek", 152.0, "absolute+exact")]
    player._on_time_pos_change("time-pos", 152.0)        # it lands
    player._on_time_pos_change("time-pos", 152.0)
    player.instance.sent.clear()
    player.open_sound()
    assert player.instance.ao == "pulse" and player.silent and not player.sound_open
    assert player.instance.sent == [("seek", 152.0, "absolute+exact")]
    assert player.time_pos == 152.0 and not player.settled
    player._on_output_change("current-ao", "null")
    assert not player.sound_open
    player._on_output_change("current-ao", "pulse")
    assert player.sound_open


def test_a_seek_that_never_landed_is_asked_again(player):
    player.go_silent()
    player.instance.sent.clear()
    player.retry_seek()
    assert player.instance.sent == [("seek", 152.0, "absolute+exact")]
    player._on_time_pos_change("time-pos", 152.0)
    player.retry_seek()
    assert len(player.instance.sent) == 1


@pytest.mark.parametrize("answer, silent, start_paused, ao, paused", [
    (NO_OUTPUT, False, True, "null", True),
    (None, False, True, "null", True),                   # no answer in time
    (NO_OUTPUT, False, False, "null", True),             # a Restart: still paused
    (READY, False, True, "pulse", True),
    (UNKNOWN, False, True, "pulse", True),               # can't check: as it always was
    (READY, True, True, "pulse", True),                  # after a wait
    (UNKNOWN, True, True, "pulse", True),
    (READY, True, False, "pulse", False)])
def test_which_output_a_load_gets(player, answer, silent, start_paused, ao, paused):
    if silent:
        player.go_silent()
    player._file_open = False
    player._output_check = SimpleNamespace(wait=lambda s: answer)
    player._start_paused, player.load_undecided = start_paused, True
    player._start_book("new.m4b")
    assert (player.instance.ao, player.instance.pause) == (ao, paused)
    assert player.silent is (ao == "null") and not player.load_undecided
    assert ("play", "new.m4b") in player.instance.sent


def test_a_healthy_load_doesnt_touch_the_output(player):
    player.instance.ao = "as constructed"
    player._output_check = SimpleNamespace(wait=lambda s: READY)
    player._start_paused = True
    player._start_book("new.m4b")
    assert player.instance.ao == "as constructed"


def test_an_output_check_never_holds_a_load_up(monkeypatch):
    monkeypatch.setattr(audio_output, "check_output", lambda: time.sleep(0.5) or READY)
    check, start = OutputCheck(), time.monotonic()
    assert check.wait(0.03) is None and time.monotonic() - start < 0.3
    assert _until(lambda: check.result == READY)


def test_a_new_mpv_isnt_silent(player):
    player.go_silent()
    player.instance.terminate = player.instance.wait_for_shutdown = lambda: None
    player.terminate()
    assert not player.silent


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
    del player.watch_output_open                         # the real one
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


def window(*names, **player):
    mw = MagicMock()
    for name in names:
        setattr(mw, name, types.MethodType(getattr(MainWindow, name), mw))
    mw.player = SimpleNamespace(**{
        "position_known": True, "can_seek": True, "silent": False, "settled": True,
        "_was_loaded": True, "reopen_silently": MagicMock(), "is_initialized": True, "time_pos": 0.05, "duration": 600.0, "is_seeking": False,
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
    mw.unreadable_banner_up = lambda: False
    mw.unreadable_file.play_pressed = lambda: False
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
    {"_is_vt_file_switch": True}, {"_play_gated": True}, {"instance": None}, {"silent": True},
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
    assert mw._take_dropped_book(reason, 7) is False
    mw.player.reopen_silently.assert_not_called()
    mw.audio_recovery.book_dropped.assert_not_called()


@pytest.mark.parametrize("seek, time_pos, loaded, expected", [
    (300.0, 153.0, True, 300.0), (None, 153.0, True, 153.0), (None, None, True, 152.0),
    (None, 0.025, False, None)])             # never got ready: its own restore still follows
def test_dropped_book_position(seek, time_pos, loaded, expected):
    mw = window("_take_dropped_book", time_pos=time_pos, _failed_seek_target=seek,
                _was_loaded=loaded)
    mw._was_playing = lambda: True
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is True
    mw.player.reopen_silently.assert_called_once_with(expected)
    mw.audio_recovery.book_dropped.assert_called_once_with(True)


def test_a_reload_after_a_relink_is_taken_but_a_running_check_is_left_alone():
    mw = window("_take_dropped_book", _failed_seek_target=60.0)
    mw._waiting_state_for = lambda book_id: {"playing": True}
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is False
    mw._reload_pending = pending = {"book_id": 7, "playing": True}
    assert mw._take_dropped_book(Player.AUDIO_OUTPUT_FAILED, 7) is True
    assert mw._reload_pending is pending             # it ends when the file has opened


def silent_window(*names, wants=False):
    mw = window("_set_wants_playing", "_was_playing", "_start_listening", "_play_is_wanted",
                *names, silent=True, pause=True)
    mw._wants_playing, mw._last_pause_timestamp = wants, None
    return mw


@pytest.mark.parametrize("command", ["button", "play", "play_pause"])
def test_play_on_the_silent_output_only_records_the_wish(command):
    mw = silent_window("toggle_play_pause", "_toggle_while_silent", "_on_media_command",
                       "_is_playing_for_media_controls")
    mw.toggle_play_pause() if command == "button" else mw._on_media_command(command)
    assert mw._wants_playing and mw.player.pause is True and mw._play_is_wanted()
    mw.session_recorder.open.assert_not_called()
    mw.session_recorder.resume.assert_not_called()
    mw.player.seek_async.assert_not_called()             # no smart rewind either
    mw.audio_recovery.play_pressed.assert_called_once()
    mw._on_media_command = types.MethodType(MainWindow._on_media_command, mw)
    mw._is_playing_for_media_controls = types.MethodType(
        MainWindow._is_playing_for_media_controls, mw)
    mw._on_media_command("play")                         # already wanted: nothing to do
    assert mw._wants_playing
    mw._on_media_command("pause")
    assert not mw._wants_playing
    mw.audio_recovery.pause_pressed.assert_called_once()


@pytest.mark.parametrize("started", ["_on_sleep_timer_started", "_on_sprint_started"])
def test_a_timer_started_on_the_silent_output_opens_no_session(started):
    mw = silent_window(started)
    getattr(mw, started)()
    assert mw._wants_playing
    mw.session_recorder.open.assert_not_called()
    mw.session_recorder.resume.assert_not_called()


def test_a_load_says_nothing_to_the_banner():
    mw = silent_window()
    mw._set_wants_playing(True, pressed=False)
    mw._set_wants_playing(False, pressed=False)
    mw.audio_recovery.play_pressed.assert_not_called()
    mw.audio_recovery.pause_pressed.assert_not_called()


@pytest.mark.parametrize("silent", [True, False])
def test_a_seek_made_while_waiting_isnt_moved_by_smart_rewind(silent):
    mw = window("_drop_failed_seek", "_forget_smart_rewind_if_silent", silent=silent)
    mw._last_pause_timestamp = 123.0
    mw._drop_failed_seek()
    assert mw._last_pause_timestamp == (None if silent else 123.0)


def test_the_real_play_starts_when_the_sound_is_back():
    mw = window("audio_play", "_resume_playback", "_set_wants_playing", "_start_listening",
                pause=True, apply_smart_rewind=MagicMock(return_value=False))
    mw.session_recorder.is_active = False
    mw._last_pause_timestamp, mw._resume_check_token = None, 0
    app_mod_run, app_mod.run_check_async = app_mod.run_check_async, lambda *a: None
    try:
        mw.audio_play()
    finally:
        app_mod.run_check_async = app_mod_run
    assert mw.player.pause is False and mw._wants_playing
    mw.session_recorder.open.assert_called_once()


@pytest.mark.parametrize("busy, named", [
    (None, None), ("flow", "a flow animation"), ("chapter", "a flow animation"),
    ("fade", "a theme fade"), ("switch", "a book switch"), ("drain", "a book switch"),
    ("panel", "a sliding panel"), ("another message", "another message ('Marked as finished.')"),
    ("pending", None)])      # a cancelled Full scan leaves this until the next Library close
def test_what_the_banner_never_covers(busy, named):
    from PySide6.QtCore import QAbstractAnimation
    anim = lambda on: SimpleNamespace(state=lambda: (
        QAbstractAnimation.State.Running if on else QAbstractAnimation.State.Stopped))
    mw = window("audio_banner_blocked_by", "audio_banner_text")
    mw.status_banner.isVisible.return_value = busy == "another message"
    mw.status_label.text.return_value, mw._banner_sliding_out = "Marked as finished.", False
    mw._reveal_pending = mw._switch.file_ready_deferred = False
    mw._switch.is_active, mw._switch.chaps_deferred = busy == "switch", busy == "drain"
    mw._pending_cover_pixmap = object() if busy == "pending" else None
    mw.progress_slider._flow_anim = anim(busy == "flow")
    mw.chapter_progress_slider._flow_anim = anim(busy == "chapter")
    mw.theme_manager._fade_anim = anim(busy == "fade")
    mw.panel_manager._any_panel_animating.return_value = busy == "panel"
    assert mw.audio_banner_blocked_by() == named


@pytest.mark.parametrize("change, left, sliding", [
    (dict(show_banner=False), ar.TEXT_WAITING, None),                       # an old prompt's end
    (dict(text="Loading library... (1/9)"), ar.TEXT_WAITING, None),         # a quiet scan
    (dict(text="Done.", auto_hide=True), ar.TEXT_WAITING, None),
    (dict(text=ar.TEXT_NO_SOUND), ar.TEXT_NO_SOUND, None),
    (dict(text="Scan cancelled.", show_banner=True, auto_hide=True), "Scan cancelled.", "in"),
    ("the sound is back", ar.TEXT_WAITING, "out"),
])
def test_only_a_new_message_or_the_sound_takes_the_banner_down(change, left, sliding):
    mw = window("_update_status_banner_ui", "_dismiss_status_banner", "audio_hide_banner",
                "audio_banner_text")
    label = [ar.TEXT_WAITING]
    mw.status_label.text.side_effect = lambda: label[0]
    mw.status_label.setText.side_effect = lambda t: label.__setitem__(0, t)
    mw.status_banner.isVisible.return_value = True
    mw._banner_sliding_out = mw._audio_banner_ending = False
    if change == "the sound is back":
        mw.audio_hide_banner()
    else:
        mw._update_status_banner_ui(**change)
    assert label[0] == left
    assert mw._slide_banner_in.called is (sliding == "in")
    assert mw._slide_banner_out.called is (sliding == "out")
    assert mw.status_hide_timer.start.called is (sliding == "in")
