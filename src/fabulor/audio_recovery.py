"""Keeps a book usable while there is no sound output, and brings the sound back
(NOTES.md, 2026-12-29 and 2026-12-30).

How the output goes away, all of it silent before this:

- FROZEN (WirePlumber restarted while playing): mpv keeps the file and says it is playing, but
  its stream is gone, so its raw position stands still. mpv reports nothing (current-ao stays
  "pulse"), so the standing position is the only sign.
- DROPPED (PipeWire restarted): mpv couldn't reopen its output and unloaded the file. It says
  so (Player.AUDIO_OUTPUT_FAILED), and MainWindow has the player open it again silently.
- SILENT from the start: a book loaded while there was no output (Player._start_book).

Opening an output that isn't there hangs mpv, so while there is none the player sits on mpv's
own silent output: paused, the book open, every seek real. This class then asks for an output
until there is one (audio_output.check_output, on a thread), goes back to it, and starts
playback if Play was pressed. A frozen stream with an output already back only needs mpv's
ao-reload.

The banner is about the wait, not about a book. It shows only if something was playing when the
sound went or Play was pressed, only once a check has found no output, and never over a flow
animation or a theme fade. Once it has been shown it stays until the sound output is back, also
through Pause: its going away has to mean that and nothing else (Pryme, 2026-12-30).

Driven by MainWindow's 200 ms tick. Every step logs one [AUDIO-RECOVERY] line.
"""
import logging
import re
import threading
import time
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from . import audio_output

logger = logging.getLogger(__name__)

IDLE, CHECKING, WAITING, REOPENING, SWITCHING, GAVE_UP = (
    "idle", "checking", "waiting", "reopening", "switching", "gave up")
FROZEN, SILENT = "frozen", "silent"

TEXT_WAITING = "Waiting for the sound output…"
TEXT_NO_SOUND = "No sound. Press Play to retry."
TEXTS = (TEXT_WAITING, TEXT_NO_SOUND)


class FreezeDetector:
    """Counts UI ticks, not seconds, so a suspend (or a blocked main thread) isn't a freeze.

    A dead stream's position isn't perfectly still: it takes one buffer (up to 0.65 s, in one
    tick), then jitters by under 0.002 s, with a rare step of 0.04. So each position is compared
    with the last one that was clearly further on, and only several such ticks in a row are
    playback (a tick at 0.5x is 0.1 s). Measured 2026-12-30, NOTES.md."""

    FREEZE_TICKS = 10            # 2 s
    MOVING_TICKS = 5             # 1 s; one still tick in between is let pass
    _MIN_STEP_S = 0.05
    _MAX_STEP_S = 5.0            # further than 200 ms of playback at any speed: a seek

    def __init__(self):
        self.reset()

    def reset(self):
        self._raw = None
        self._still = 0
        self._moved = 0
        self.moved_at = None     # datetime of the last movement (or of the first look)

    def feed(self, raw):
        step = None if self._raw is None else raw - self._raw
        if step is not None and abs(step) < self._MIN_STEP_S:
            self._still += 1                 # measured from the same spot: slow drift adds up
            if self._still > 1:
                self._moved = 0
            return
        self._moved = self._moved + 1 if step is not None and 0 < step < self._MAX_STEP_S else 0
        self._still = 0
        self.moved_at = datetime.now()
        self._raw = raw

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
    VERIFY_S = 5.0               # playback that hasn't moved by then didn't come back
    SWITCH_S = 15.0              # for the real output to open
    UNSETTLED_S = 10.0           # a seek that takes longer than this no longer holds it up
    RESEEK_TICKS = 15            # 3 s: longer than an exact seek in a long VBR file takes
    MAX_RESEEKS = 2              # an mpv that is stuck gets nothing out of more
    SLOW_SEEK_TICKS = 75         # 15 s: how long a seek excuses a position that stands still
    QUIET_TICKS = 2              # the theme fade starts just after the flow ends

    _checked = Signal(int, str)

    def __init__(self, host, player, check=None, clock=time.monotonic):
        """``host``: MainWindow, or anything with the audio_* methods it defines for this."""
        super().__init__()
        self._host, self._player = host, player
        self._check = check or self._check_on_thread
        self._clock = clock
        self._detector = FreezeDetector()
        self._seek_ticks = 0         # how long mpv has been busy with a seek
        self._token = 0
        self.state, self.kind = IDLE, None
        self._tries = self._checks = 0
        self._due = 0.0
        self._unsettled = 0          # ticks the seek under way has taken
        self._reseeks = 0            # and how often it was asked again
        self._ready_at = None        # an output was found, but a seek or load is under way
        self._asked = False          # Play after giving up: try even if it can't be checked
        self._on_play = False        # the running check is Play's own, not a wait's
        self._session_paused = False
        self._played_at = None       # when audio_play last started it
        self._text = None            # what the banner says, once a check found no output
        self._banner_due = False     # and whether anyone is waiting to hear something
        self._shown = False          # it has been up in this wait: only _finish takes it down
        self._quiet = 0
        self._blocked = None         # what keeps a due banner away, as last logged
        self._checked.connect(self._on_checked)

    # --- What the window tells it -----------------------------------------------------------

    def book_picked(self, was_playing):
        """Another book. The wait and its banner stay; the count starts again."""
        if self.state != IDLE:
            self._log("another book was picked")
        self._stop()
        self._banner_due = self._banner_due or was_playing
        self._player.load_undecided = True   # load_book is queued: a tick may come first

    def book_removed(self):
        self._finish("the book was removed")

    def book_dropped(self, playing):
        """mpv unloaded the book because its output failed; it is being reopened silently."""
        self._log(f"DETECTED dropped book (playing={playing})")
        self._banner_due = self._banner_due or playing
        self._pause_session()
        self._unsettled = self._reseeks = 0  # reopening it seeks afresh
        self.kind = SILENT
        if self.state in (SWITCHING, REOPENING):
            self._failed_try()               # the output went away again: that try is spent
        elif self.state == IDLE:
            self._begin_silent()             # else a check is running or due, or it gave up

    def play_pressed(self):
        """Play is wanted. Healthy playback clears this again at the next tick."""
        self._banner_due = True
        if self._text == TEXT_NO_SOUND:
            self._text = TEXT_WAITING        # it asks for the Play that was just pressed
        if self.state == GAVE_UP:
            self._log("Play pressed after giving up: trying again")
            self._tries = self._checks = 0
            self._asked = True
            self._start_check()
        elif self.state == IDLE and not self._player.silent:
            # The output may have gone while the book was paused, which nothing reports. The
            # position alone would take over 2 s to show it.
            self._on_play = True
            self._start_check()

    def pause_pressed(self):
        """Paused before the banner came up: it doesn't need to. One already shown stays."""
        if self._banner_due and self._text and not self._shown:
            self._log("banner no longer due: paused before it came up")
        self._banner_due = self._shown

    # --- The tick ---------------------------------------------------------------------------

    def tick(self):
        if self._player.load_undecided:
            return                           # the load is about to choose its output
        if self._player.silent:
            self._tick_silent()
        else:
            self._tick_sound()
        self._tick_banner()

    def _tick_silent(self):
        if self.state == IDLE:
            self._log("no sound output: the book waits, paused")
            self._begin_silent()
            return
        p = self._player
        if p.settled:
            self._unsettled = self._reseeks = 0
        elif self._reseeks <= self.MAX_RESEEKS:
            self._unsettled += 1
            if self._unsettled >= self.RESEEK_TICKS:
                self._unsettled = 0
                self._reseeks += 1
                if self._reseeks <= self.MAX_RESEEKS:
                    p.retry_seek()
                else:
                    self._log("the seek still hasn't landed: not asked again")
        if self.state == WAITING and self._clock() >= self._due:
            self._start_check()
        elif self.state == SWITCHING:
            if p.sound_open and p.settled:
                self._sound_is_open()
            elif self._clock() >= self._due:
                self._failed_try()

    def _sound_is_open(self):
        self._player.end_silence()
        if not self._host.audio_wants_playing():
            self._log("sound output is back; the book stays paused")
            self._finish("the sound output is back")
            return
        self._log("sound output is back: playing")
        self.kind, self.state, self._due = FROZEN, REOPENING, self._clock() + self.VERIFY_S
        self._session_paused, self._played_at = False, datetime.now()     # audio_play starts it
        self._detector.reset()
        self._host.audio_play()

    def _tick_sound(self):
        if ((self.kind == SILENT or (self.state == IDLE and self._player.position_known
                                     and (self._text or self._banner_due)))
                and (self._player.sound_open or not self._shown)):
            # A load found an output, or nothing was wrong in the first place. A banner that is
            # up waits until that output is really open.
            self._finish("there is a sound output")
            return
        if not self._host.audio_should_be_moving():
            # Paused, loading, seeking, at the end... An output being reopened is let finish.
            self._detector.reset()
            if self.kind == FROZEN and self._host.audio_paused() and self.state != REOPENING:
                if not self._shown:
                    self._finish("paused")   # the next Play detects it again
                elif self.state == WAITING and self._clock() >= self._due:
                    self._start_check()      # the banner is up: find out if the sound is back
            elif self.state == REOPENING and self._clock() >= self._due:
                self._finish("the output was reopened; nothing plays")
            return
        # A slow seek stands still like a dead stream. Only for so long: whether mpv ever ends a
        # seek on a dead one isn't known, and then the loss must still be found.
        self._seek_ticks = self._seek_ticks + 1 if self._player.mpv_seeking else 0
        if self.state == IDLE and 0 < self._seek_ticks <= self.SLOW_SEEK_TICKS:
            self._detector.reset()
            return
        self._detector.feed(self._player.raw_position)
        if self._detector.moving:
            if self.kind == FROZEN:
                self._log("sound is back")
                self._finish("the sound is back")
        elif self.state == IDLE and self._detector.frozen:
            self._on_frozen()
        elif self.state == WAITING and self._clock() >= self._due:
            self._start_check()
        elif self.state == REOPENING and self._clock() >= self._due:
            self._failed_try()

    def _on_frozen(self):
        self.kind = FROZEN
        self._tries = self._checks = 0
        self._banner_due = True
        self._pause_session()
        self._log("DETECTED frozen playback: checking for an output")
        self._start_check()

    def _begin_silent(self):
        self.kind = SILENT
        self._tries = self._checks = 0
        self._start_check()

    def _pause_session(self):
        # The time since the position stood still isn't listening.
        self._host.audio_pause_session(self._detector.moved_at or self._played_at)
        self._session_paused = True

    # --- The banner -------------------------------------------------------------------------

    def _tick_banner(self):
        wanted = self._text if self._banner_due else None
        if wanted is None or self._host.audio_banner_text() == wanted:
            self._quiet, self._blocked = 0, None
            return
        blocked = self._host.audio_banner_blocked_by()
        key = blocked and re.sub(r"\d+", "", blocked)      # a scan's counter isn't news
        if key != self._blocked:
            self._blocked = key
            if blocked:
                self._log(f"banner due, held back by {blocked}")
        self._quiet = 0 if blocked else self._quiet + 1
        if self._quiet >= self.QUIET_TICKS:
            self._quiet = 0
            self._log(f"banner shown: {wanted!r}")
            self._shown = True
            self._host.audio_show_banner(wanted)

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
        if token != self._token or self.state != CHECKING or self._player.load_undecided:
            if token == self._token and self.state == CHECKING:
                self._wait(0)                # a load came in between: it chooses first
            return
        self._checks += 1
        if self._on_play:
            self._on_play = False
            if result != audio_output.NO_OUTPUT or self._detector.moving:
                self._stop()                 # fine, or it plays and the answer was only late
                return
            self._log("Play pressed, but there is no output")
            self._pause_session()
        if result == audio_output.NO_OUTPUT:
            if self._checks == 1:
                self._log("no output yet: waiting")
            self._ready_at = None
            self._text = TEXT_WAITING
            self._go_silent()
            self._wait(self.SLOW_RECHECK_S if self._checks > self.SLOW_AFTER else self.RECHECK_S)
        elif result == audio_output.UNKNOWN and not self._asked:
            self._log("pactl isn't installed, so opening an output isn't safe")
            self._give_up()
        elif not self._player.silent:
            self._tries += 1
            self._log(f"output {result}: ao-reload, try {self._tries}")
            self.state, self._due = REOPENING, self._clock() + self.VERIFY_S
            self._detector.reset()
            self._player.reload_output()
        elif not self._may_switch():
            self._wait(0)                    # looked at again on the next tick
        else:
            self._tries += 1
            self._asked, self._ready_at = False, None
            self._log(f"output {result}: back to it, try {self._tries}")
            self.state, self._due = SWITCHING, self._clock() + self.SWITCH_S
            self._player.open_sound()

    def _may_switch(self):
        if self._ready_at is None:
            self._ready_at = self._clock()
        return (self._host.audio_may_switch()
                or self._clock() - self._ready_at >= self.UNSETTLED_S)

    def _go_silent(self):
        """Frozen, or a try that failed: the book waits on the silent output."""
        if not self._player.silent or self.state == SWITCHING:
            self._player.go_silent()
        self.kind = SILENT

    def _failed_try(self):
        self._log(f"try {self._tries} didn't work")
        self._pause_session()
        if self._tries >= self.MAX_TRIES:
            self._give_up()
            return
        if self.state == SWITCHING:
            self._go_silent()
        self._wait(self.RECHECK_S)

    def _wait(self, seconds):
        self.state, self._due = WAITING, self._clock() + seconds

    def _give_up(self):
        self._log("GAVE UP")
        self._go_silent()
        self.state, self._text, self._asked = GAVE_UP, TEXT_NO_SOUND, False
        self._host.audio_gave_up()

    def _stop(self):
        self._token += 1                     # a check still running is ignored
        self.state, self.kind = IDLE, None
        self._tries = self._checks = 0
        self._ready_at = None
        self._asked = self._on_play = self._session_paused = False
        self._detector.reset()

    def _finish(self, why):
        """Over: the sound is back, or there is no book."""
        if self._host.audio_banner_text() is not None:
            self._log(f"banner hidden: {why}")
        elif self._shown:
            self._log(f"banner over while another message was up: {why}")
        resume = self._session_paused and self._detector.moving
        self._stop()
        self._text, self._banner_due, self._shown = None, False, False
        self._quiet, self._blocked = 0, None
        self._host.audio_hide_banner()
        if resume:
            self._host.audio_resume_session()

    def _log(self, action):
        p = self._player
        logger.warning(f"[AUDIO-RECOVERY] book_id={self._host.audio_book_id()} kind={self.kind} "
                       f"pos={p.time_pos} raw={p.raw_position} current-ao={p.current_output!r} "
                       f"paused={p.pause} | {action}")
