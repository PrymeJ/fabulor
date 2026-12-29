"""HeardLedger: Listening Sprint backward-seek compensation (2026-12-29).

The 2026-08-11 tick-to-tick diff turned "seek forward 20 minutes, then back to the same
spot" into a 20-minute extension. These tests drive the ledger with 200ms ticks, as
app.py's _sync_playback_state does, and check the debt it reports against what the user
would really hear twice. Pure logic: no Qt, no mpv."""
import pytest

from fabulor.sprint_ledger import HeardLedger

TICK = 0.2


class Clock:
    """Feeds a ledger tick by tick and adds up the debt it reports."""

    def __init__(self, pos=1000.0, speed=1.0):
        self.ledger = HeardLedger()
        self.t = 0.0
        self.pos = pos
        self.speed = speed
        self.debt = 0.0
        self._tick(paused=False)

    def _tick(self, paused):
        self.debt += self.ledger.update(self.t, self.pos, self.speed, paused)

    def play(self, seconds):
        for _ in range(round(seconds / TICK)):
            self.t += TICK
            self.pos += TICK * self.speed
            self._tick(paused=False)

    def seek(self, delta, paused=False):
        """A skip somewhere inside a tick; unless paused, the tick's audio plays too."""
        before = self.debt
        self.t += TICK
        self.pos += delta + (0 if paused else TICK * self.speed)
        self._tick(paused)
        return self.debt - before

    def wait_paused(self, seconds):
        for _ in range(round(seconds / TICK)):
            self.t += TICK
            self._tick(paused=True)


def test_forward_then_back_to_the_same_spot_adds_nothing():
    # The live report: 10-minute sprint, forward 20 minutes, back to the same spot.
    c = Clock()
    c.play(60)
    c.seek(+20 * 60)
    c.play(1)
    c.seek(-20 * 60 - 1)
    # Only the 1s played after the forward seek will be heard again; the old diff added
    # the whole 20 minutes.
    assert c.debt == pytest.approx(1.0, abs=TICK + 1e-6)


def test_forward_then_back_without_any_playback_between_adds_nothing():
    c = Clock()
    c.play(60)
    c.seek(+20 * 60)
    c.seek(-20 * 60)
    assert c.debt == pytest.approx(0.0)


def test_a_genuine_rewind_adds_the_rewound_audio():
    c = Clock()
    c.play(60)
    c.seek(-30)
    assert c.debt == pytest.approx(30.0)


@pytest.mark.parametrize("speed", [1.0, 2.0])
@pytest.mark.parametrize("listened", [0, 5, 60])
@pytest.mark.parametrize("pause", [0, 0.4, 0.8, 3])
def test_ten_skips_back_in_a_row_each_add_in_full(speed, listened, pause):
    # Pryme's live report: soon after the start, each 5s skip added a random 0 to 3s (the
    # time since the previous skip), because only audio the sprint had played counted.
    c = Clock(speed=speed)
    c.play(listened)
    for _ in range(10):
        assert c.seek(-5 * speed) == pytest.approx(5.0 * speed)
        c.play(pause)


def test_a_rewind_past_the_sprint_start_adds_in_full():
    c = Clock()
    c.play(20)
    assert c.seek(-60) == pytest.approx(60.0)


def test_seeking_forward_again_past_the_sprint_start_pays_all_of_it_back():
    c = Clock()
    c.play(5)
    c.seek(-60)
    c.seek(+60)
    assert c.debt == pytest.approx(0.0, abs=TICK + 1e-6)


@pytest.mark.parametrize("speed", [1.0, 2.0])
@pytest.mark.parametrize("paused", [False, True])
def test_a_skip_forward_over_rewound_audio_takes_off_its_own_length(speed, paused):
    # Pryme: a 5s skip took off 5.2, the tick's playback included.
    c = Clock(speed=speed)
    c.play(60)
    c.seek(-60 * speed)
    for _ in range(5):
        assert c.seek(+5 * speed, paused) == pytest.approx(-5.0 * speed)


@pytest.mark.parametrize("skips", [1, 4])
def test_rewinding_and_skipping_forward_again_leaves_only_what_played(skips):
    c = Clock()
    c.play(60)
    for _ in range(skips):
        c.seek(-5)
    for _ in range(skips):
        c.seek(+5)
    # Every skip's tick plays 0.2s; all but the first and last of that is heard twice.
    assert 0 <= c.debt <= 2 * skips * TICK - TICK + 1e-6


def test_small_backward_jitter_adds_only_itself():
    c = Clock()
    c.play(10)
    c.t += TICK
    c.pos -= 0.05
    c._tick(paused=False)
    assert c.debt == pytest.approx(0.05)


def test_seeking_forward_over_the_rewound_audio_pays_the_debt_back():
    c = Clock()
    c.play(60)
    c.seek(-30)
    c.seek(+30)
    assert c.debt == pytest.approx(0.0, abs=TICK + 1e-6)


def test_relistening_then_rewinding_again_adds_up_to_what_is_heard_twice():
    # Rewind 30, re-hear 10, rewind 30 more: the user will hear 10 + 50 = 60s again.
    c = Clock()
    c.play(120)
    c.seek(-30)
    c.play(10)
    c.seek(-30)
    assert c.debt == pytest.approx(60.0)


def test_two_rewinds_in_a_row_add_both():
    c = Clock()
    c.play(120)
    c.seek(-30)
    c.seek(-30)
    assert c.debt == pytest.approx(60.0)


def test_a_seek_while_paused_is_a_jump_not_playback():
    c = Clock()
    c.play(60)
    c.wait_paused(1)
    c.seek(+0.5, paused=True)  # inside the playback slack, but paused
    c.seek(-0.5, paused=True)
    assert c.debt == pytest.approx(0.0)


def test_a_regular_skip_forward_is_a_jump_not_heard_audio():
    c = Clock()
    c.play(30)
    c.seek(+10)  # default skip: not played, so not heard
    c.play(5)
    c.seek(-15)  # back over 5s heard + 10s skipped
    assert c.debt == pytest.approx(5.0, abs=TICK + 1e-6)


def test_a_late_tick_still_counts_as_playback():
    # A UI stall (a restyle can block ~0.4s) delays a tick; the audio still played.
    c = Clock()
    c.play(10)
    c.t += 0.6
    c.pos += 0.6
    c.debt += c.ledger.update(c.t, c.pos, c.speed, False)
    assert len(c.ledger.ranges) == 1
    assert c.seek(-11) == pytest.approx(11.0)


def test_faster_playback_still_counts_as_playback():
    c = Clock(speed=3.0)
    c.play(20)  # 60s of audio
    c.seek(-60)
    assert c.debt == pytest.approx(60.0)


def test_heard_ranges_merge_into_one_while_playing_continuously():
    c = Clock()
    c.play(30)
    assert len(c.ledger.ranges) == 1
    assert c.ledger.ranges[0] == (float("-inf"), pytest.approx(1030.0))


def test_reset_forgets_everything():
    c = Clock()
    c.play(60)
    c.ledger.reset()
    assert c.ledger.ranges == []
    assert c.ledger.update(c.t, c.pos - 30, 1.0, False) == 0.0
