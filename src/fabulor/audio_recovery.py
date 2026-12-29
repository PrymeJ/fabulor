"""Brings the sound back after the audio server restarts (NOTES.md, 2026-12-29).

Two failures, both silent before this:

- FROZEN (WirePlumber restarted): mpv keeps the file and says it is playing, but its stream is
  gone, so its raw position stands still. mpv reports nothing (current-ao stays "pulse"), so
  the standing position is the only sign. Fix: mpv's ao-reload.
- DROPPED (PipeWire restarted): mpv couldn't reopen its output and unloaded the file. It says
  so (Player.AUDIO_OUTPUT_FAILED). Fix: reload the book where it was.

Neither fix may run before a real output exists: opening one while WirePlumber is down hangs
mpv. So audio_output.check_output runs first, on a thread, and Player.watch_output_open
covers the output going away right after that check.

Driven by MainWindow's 200 ms tick. Every step logs one [AUDIO-RECOVERY] line.
"""
import logging
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from . import audio_output

logger = logging.getLogger(__name__)

IDLE, CHECKING, WAITING, REOPENING, RELOADING, GAVE_UP = (
    "idle", "checking", "waiting", "reopening", "reloading", "gave up")
FROZEN, DROPPED = "frozen", "dropped"

TEXT_WAITING = "Waiting for the sound output…"
TEXT_NO_SOUND = "No sound. Restart Fabulor."


class FreezeDetector:
    """Counts UI ticks, not seconds, so a suspend (or a blocked main thread) isn't a freeze."""

    FREEZE_TICKS = 10            # 2 s. In healthy playback the raw position never repeated once.
    MOVING_TICKS = 3
    _MAX_STEP_S = 5.0            # further than 200 ms of playback at any speed: a seek

    def __init__(self):
        self.reset()

    def reset(self):
        self._raw = None
        self._still = 0
        self._moved = 0
        self.moved_at = None     # datetime of the last movement (or of the first look)

    def feed(self, raw):
        if self._raw is None or raw != self._raw:
            step = None if self._raw is None else raw - self._raw
            self._moved = self._moved + 1 if step is not None and 0 < step < self._MAX_STEP_S else 0
            self._still = 0
            self.moved_at = datetime.now()
            self._raw = raw
        else:
            self._still += 1
            self._moved = 0

    @property
    def frozen(self):
        return self._still >= self.FREEZE_TICKS

    @property
    def moving(self):
        return self._moved >= self.MOVING_TICKS


class AudioRecovery(QObject):
    MAX_TRIES = 3
    RECHECK_S = 1.0
    SLOW_RECHECK_S = 5.0         # after SLOW_AFTER checks without an output
    SLOW_AFTER = 10
    VERIFY_S = 5.0               # an ao-reload that hasn't moved the position by then failed
    RELOAD_S = 15.0

    _checked = Signal(int, str)

    def __init__(self, host, player, check=None, clock=time.monotonic):
        """``host``: MainWindow, or anything with the audio_* methods it defines for this."""
        super().__init__()
        self._host, self._player = host, player
        self._check = check or self._check_on_thread
        self._clock = clock
        self._detector = FreezeDetector()
        self._token = 0
        self.state, self.kind = IDLE, None
        self.book_id = None
        # A dropped book comes back playing or paused; Play/Pause flips it while it waits.
        self.wait_state = {"book_id": None, "playing": False, "seek_target": None}
        self.pos = None
        self._tries = self._checks = 0
        self._due = 0.0
        self._banner = None
        self._checked.connect(self._on_checked)

    # --- What the window asks -------------------------------------------------------------

    @property
    def holds_dropped_book(self):
        """The loaded book was dropped and is on its way back."""
        return self.kind == DROPPED and self.state in (CHECKING, WAITING, RELOADING)

    def cancel(self):
        """The user moved on: another book, or this one removed."""
        if self.state != IDLE:
            self._log("cancelled")
        self._finish()

    # --- The tick ---------------------------------------------------------------------------

    def tick(self):
        if self.state == WAITING and self._clock() >= self._due:
            self._start_check()
        elif self.state == RELOADING:
            self._tick_reloading()
            return
        if self.kind == DROPPED:
            return
        if not self._host.audio_should_be_moving():
            # Paused, loading, seeking, at the end... An output being reopened is let finish.
            self._detector.reset()
            if self.kind == FROZEN and self._host.audio_paused() and self.state != REOPENING:
                self._finish()               # the next Play detects it again
            elif self.state == REOPENING and self._clock() >= self._due:
                self._finish()
            return
        self._detector.feed(self._player.raw_position)
        if self._detector.moving:
            if self.kind == FROZEN:
                self._log("sound is back")
                self._finish()
                self._host.audio_resume_session()
        elif self.state == IDLE and self._detector.frozen:
            self._on_frozen()
        elif self.state == REOPENING and self._clock() >= self._due:
            self._failed_try()

    def _on_frozen(self):
        self.kind, self.book_id = FROZEN, self._host.audio_book_id()
        self._tries = self._checks = 0
        # The time since the position stood still isn't listening.
        self._host.audio_pause_session(self._detector.moved_at)
        self._log("DETECTED frozen playback: checking for an output")
        self._start_check()

    # --- A dropped book ---------------------------------------------------------------------

    def take_dropped_book(self, book_id, pos, playing):
        """mpv unloaded ``book_id`` because its output failed. Returns False if this isn't
        ours: the book's output had never opened, so it isn't a loaded book that lost it."""
        ours = self.state == RELOADING and self.book_id == book_id
        if not ours and not self._player.output_was_open:
            return False
        if ours:
            self.wait_state["playing"] = playing
            self._log("the reload lost its output")
            self._failed_try()
            return True
        # An ao-reload whose output went away under it arrives here too: keep its count.
        if self.kind != FROZEN or self.state == GAVE_UP:
            self._tries = 0
        self.kind, self.book_id, self.pos = DROPPED, book_id, pos
        self.wait_state = {"book_id": book_id, "playing": playing, "seek_target": None}
        self._checks = 0
        # mpv can block the main thread until the server is back: that time isn't listening.
        self._host.audio_pause_session(self._detector.moved_at)
        self._log(f"DETECTED dropped book (playing={playing}): checking for an output")
        self._start_check()
        return True

    def forget_reload(self):
        """The reload failed for another reason (a missing or broken file): not ours."""
        self._log("the reload failed for another reason: handing over")
        self._finish()

    def retry_dropped(self):
        """Play pressed on a dropped book after giving up. True if it was one."""
        if self.kind != DROPPED or self.state != GAVE_UP:
            return False
        self._tries = self._checks = 0
        self.wait_state["playing"] = True
        self._log("Play pressed after giving up: trying again")
        self._host.audio_hold_position(self.book_id, self.pos)
        self._start_check()
        return True

    def _tick_reloading(self):
        if self._player.output_was_open and self._host.audio_reload_done():
            self._log("book reloaded")
            self._finish()
        elif self._clock() >= self._due:
            self._failed_try()

    # --- Check, act, count ------------------------------------------------------------------

    def _start_check(self):
        self.state = CHECKING
        self._token += 1
        self._check(self._token, self._checked.emit)

    @staticmethod
    def _check_on_thread(token, done):
        def run():
            result = audio_output.check_output()
            try:
                done(token, result)
            except RuntimeError:
                pass                         # the window closed meanwhile
        threading.Thread(target=run, name="audio-output-check", daemon=True).start()

    def _on_checked(self, token, result):
        if token != self._token or self.state != CHECKING:
            return
        self._checks += 1
        if result == audio_output.NO_OUTPUT:
            if self._checks == 1:
                self._log("no output yet: waiting")
            self._show(TEXT_WAITING)
            self._wait(self.SLOW_RECHECK_S if self._checks > self.SLOW_AFTER else self.RECHECK_S)
        elif self.kind == FROZEN and result == audio_output.UNKNOWN:
            self._log("pactl isn't installed, so an ao-reload isn't safe")
            self._give_up()
        elif self.kind == FROZEN:
            self._tries += 1
            self._log(f"output {result}: ao-reload, try {self._tries}")
            self.state, self._due = REOPENING, self._clock() + self.VERIFY_S
            self._detector.reset()
            self._player.reload_output()
        else:
            self._tries += 1
            self._log(f"output {result}: reloading the book, try {self._tries}")
            self.state, self._due = RELOADING, self._clock() + self.RELOAD_S
            self._host.audio_reload_book(self.pos)

    def _failed_try(self):
        if self._tries >= self.MAX_TRIES:
            self._give_up()
        else:
            self._log(f"try {self._tries} didn't work")
            self._wait(self.RECHECK_S)

    def _wait(self, seconds):
        self.state, self._due = WAITING, self._clock() + seconds

    def _give_up(self):
        self._log("GAVE UP")
        self.state = GAVE_UP
        self._show(TEXT_NO_SOUND)
        if self.kind == DROPPED:
            self._host.audio_gave_up_on_book()

    def _finish(self):
        self._token += 1                     # a check still running is ignored
        self.state, self.kind, self.book_id, self.pos = IDLE, None, None, None
        self._detector.reset()
        if self._banner is not None:
            self._host.audio_hide_banner(self._banner)
            self._banner = None

    def _show(self, text):
        if self._banner != text:
            self._banner = text
            self._host.audio_show_banner(text)

    def _log(self, action):
        p = self._player
        logger.warning(f"[AUDIO-RECOVERY] book_id={self.book_id} kind={self.kind} "
                       f"pos={p.time_pos if self.pos is None else self.pos} "
                       f"raw={p.raw_position} current-ao={p.current_output!r} "
                       f"paused={p.pause} | {action}")
