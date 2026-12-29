"""Which audio a Listening Sprint has actually played, for backward-seek compensation.

Pure logic, no Qt or mpv, so it can be tested on its own (tests/test_sprint_ledger.py).

Backward-seek compensation extends a sprint by the audio the user will hear a SECOND time.
The first version (2026-08-11) diffed each 200ms tick against the previous one and credited
every backward move in full. It had no memory of how the position got where it was, so
seeking forward 20 minutes and back to the same spot credited 20 minutes for audio that was
never heard at all: a 10-minute sprint became a 30-minute one (TODO_ARCHIVE.md, NOTES.md
2026-08-11).

This ledger keeps the ranges of audio the sprint has really played. A move is classified
from the tick it arrived on:
- playback: forward, and no further than the wall-clock time since the last tick allows at
  the current speed (plus slack). The range it covered is added to the heard ranges.
- a backward jump: the HEARD part of the span jumped back over is audio that will be heard
  again. It is returned as a positive amount (debt).
- a forward jump: the heard part of the span jumped over is re-listening the user skipped
  after all, so it is returned as a negative amount (the debt is paid back).

Seeking forward 20 minutes and back jumps over 20 minutes of unheard audio both ways, so
both moves return 0. Rewinding 30s returns 30; seeking forward past those 30s again
returns -30. Positions are global audio seconds (`player.time_pos`).
"""

# Extra audio seconds a forward move may cover beyond what the tick's wall-clock interval
# allows at the current speed and still count as playback. Covers timer jitter and mpv's
# sample granularity. A deliberate skip (10s by default) is well past it.
PLAYBACK_SLACK_S = 1.0


class HeardLedger:
    def __init__(self):
        self.reset()

    def reset(self):
        # Sorted, non-overlapping [start, end) ranges of audio played during this sprint.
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
            return 0.0
        delta = pos - last_pos
        if delta == 0:
            return 0.0
        if delta < 0:
            return self.overlap(pos, last_pos)
        dt = max(0.0, current_time - last_time) if last_time is not None else 0.0
        playback_limit = dt * (speed or 1.0) + PLAYBACK_SLACK_S
        if not is_paused and delta <= playback_limit:
            self._add(last_pos, pos)
            return 0.0
        return -self.overlap(last_pos, pos)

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
