"""Which audio counts as already heard in a Listening Sprint, for backward-seek compensation.

Pure logic, no Qt or mpv, so it can be tested on its own (tests/test_sprint_ledger.py).

Backward-seek compensation extends a sprint by the audio the user will hear a SECOND time.
The first version (2026-08-11) diffed each 200ms tick against the previous one and credited
every backward move in full. It had no memory of how the position got where it was, so
seeking forward 20 minutes and back to the same spot credited 20 minutes for audio that was
never heard at all: a 10-minute sprint became a 30-minute one (TODO_ARCHIVE.md, NOTES.md
2026-08-11).

This ledger keeps the ranges of audio that count as heard: everything before the sprint's
starting position, plus what the sprint has really played. (Counting only what the sprint had
played, as its first version did, made a rewind soon after the start add next to nothing:
found live by Pryme, 2026-12-29.) A move is classified from the tick it arrived on:
- playback: forward, and no further than the wall-clock time since the last tick allows at
  the current speed (plus slack). The range it covered is added to the heard ranges.
- a backward jump: the HEARD part of the span jumped back over is audio that will be heard
  again. It is returned as a positive amount (debt), plus what played during that tick, so
  a 5s skip returns 5s and not 4.8.
- a forward jump: the heard part of the span jumped over is re-listening the user skipped
  after all, so it is returned as a negative amount (the debt is paid back), never more
  than the length of the skip.

Seeking forward 20 minutes and back jumps over 20 minutes of unheard audio both ways, so
both moves return 0. Rewinding 30s returns 30; seeking forward past those 30s again
returns -30. Positions are global audio seconds (`player.time_pos`).
"""

# Extra audio seconds a forward move may cover beyond what the tick's wall-clock interval
# allows at the current speed and still count as playback. Covers timer jitter and mpv's
# sample granularity. A deliberate skip (10s by default) is well past it.
PLAYBACK_SLACK_S = 1.0

# A backward move shorter than this is a jitter in mpv's samples, not a skip.
JITTER_S = 0.5

# The most wall-clock time one tick may add to a skip.
MAX_TICK_S = 1.0


class HeardLedger:
    def __init__(self):
        self.reset()

    def reset(self):
        # Sorted, non-overlapping [start, end) ranges of heard audio. The first tick adds
        # everything before the position the sprint started at.
        self._ranges = []
        self._last_pos = None
        self._last_time = None

    @property
    def ranges(self):
        return list(self._ranges)

    def update(self, current_time, pos, speed, is_paused):
        """Record one tick. Returns the change in re-listen debt, in AUDIO seconds:
        positive after a backward jump over heard audio, negative after a forward jump
        over it, 0 otherwise."""
        if pos is None:
            return 0.0
        last_pos, last_time = self._last_pos, self._last_time
        self._last_pos, self._last_time = pos, current_time
        if last_pos is None:
            self._ranges = [(float("-inf"), pos)]
            return 0.0
        dt = max(0.0, current_time - last_time)
        # Audio that played during this tick, before or after a skip that landed in it.
        played = 0.0 if is_paused else min(dt, MAX_TICK_S) * (speed or 1.0)
        delta = pos - last_pos
        if delta == 0:
            return 0.0
        if delta < 0:
            heard = self.overlap(pos, last_pos)
            if heard and delta < -JITTER_S:
                heard += played
            return heard
        playback_limit = dt * (speed or 1.0) + PLAYBACK_SLACK_S
        if not is_paused and delta <= playback_limit:
            self._add(last_pos, pos)
            return 0.0
        # The span also holds the tick's playback: never take off more than the skip itself.
        # Capped, not subtracted: at the end of the heard audio the overlap already stops
        # short of that playback, and subtracting would count it twice.
        return -min(self.overlap(last_pos, pos), delta - played)

    def overlap(self, a, b):
        """Seconds of [a, b) that lie inside the heard ranges."""
        total = 0.0
        for r0, r1 in self._ranges:
            lo, hi = max(a, r0), min(b, r1)
            if hi > lo:
                total += hi - lo
        return total

    def _add(self, a, b):
        merged = []
        for r0, r1 in self._ranges:
            if r1 < a or r0 > b:
                merged.append((r0, r1))
            else:
                a, b = min(a, r0), max(b, r1)
        merged.append((a, b))
        merged.sort()
        self._ranges = merged
