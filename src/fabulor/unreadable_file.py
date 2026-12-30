"""UnreadableFileNotice: playback has stopped at a file that can't be read.

Two ways it stops, both seen in the real window with damaged test files (2026-12-30):
- the file no longer opens: mpv reports it, and MainWindow calls ``failed_to_open``;
- the file was already open: mpv plays the part that reads, then pauses itself well before the
  file's length. Nothing reports that, so ``tick`` looks for it.

The banner stays until its ✕ is clicked: no timeout, and it comes back after any other message
(Pryme, 2026-12-30). It goes with the book, too. Skipping is the listener's: once a seek has left
the spot, playback carries on, because nobody pressed Pause. It never marks a book finished.

It also goes by itself once the file is fixed (Pryme, 2026-12-30): the file opens again, or the
book's re-read could read every file.
"""
import logging

logger = logging.getLogger(__name__)

TEXT = "Can't read this file."                              # while stopped at it
TEXT_PASSED = "There was a file that couldn't be read."     # once past it: "this" would be wrong
TEXTS = (TEXT, TEXT_PASSED)

# mpv's own words (mpv_error_string) for a file it can't open or play.
MPV_REASONS = ("unrecognized file format", "no audio or video data played", "loading failed")

_STOPPED_TICKS = 2       # mpv's pause and its other properties arrive one after another
_MOVED_S = 0.5


class UnreadableFileNotice:
    def __init__(self, host, player):
        self._host = host
        self._player = player
        self._book_id = None         # the book the banner is about
        self._due = False            # the banner is wanted, on screen or waiting for its turn
        self._stopped_at = None      # (file index, position): carry on once a seek leaves it
        self._dead = False           # the file didn't open: mpv has none
        self._bad = (None, 0.0)      # (file index, position) of the last stop
        self._passed = False         # playback is somewhere else since
        self._unread = False         # the stored fingerprint says that a file couldn't be read
        self._ticks = 0
        self._question = None        # "is mpv at an end?", asked and not answered yet

    @property
    def due(self):
        return self._due

    @property
    def dead(self):
        """Playback stopped because a file didn't open, and no other has been opened since."""
        return self._dead and not self._player._file_open

    def failed_to_open(self, reason, playing):
        """An open failed though the book's files are all there. True if this notice covers it."""
        if reason not in MPV_REASONS:
            return False
        # Skipped from one bad file into another: still nobody has pressed Pause.
        playing = playing or self._stopped_at is not None
        self._dead = True
        self._stop("doesn't open: " + reason, playing)
        if playing and self._player._file_open:
            self._stopped_at = (None, 0.0)       # a skip has opened another file already
        return True

    def play_pressed(self):
        """Play while no file is open. True if taken: the book is opened again where it stopped,
        which shows the banner again if the file still can't be read."""
        if not self.dead or self._host._current_book_id() != self._book_id:
            return False
        self._stopped_at = None
        self._host.unreadable_try_again()
        return True

    def dismissed(self):
        self._due = False
        self._host.unreadable_hide_banner()

    def book_reread(self):
        """The loaded book's files were read again. One that didn't open, or that the re-read
        before this one couldn't read, is fixed if this one read them all."""
        if self._book_id is None or self._host._current_book_id() != self._book_id:
            return
        if self._host.unreadable_files_all_read():
            if self._dead or self._unread:
                self._fixed("the re-read could read every file")
        else:
            self._unread = True

    def _fixed(self, why):
        self._unread = False         # not _dead: until a file opens, Play has to open the book
        if self._due:
            logger.warning(f"[UNREADABLE] book_id={self._book_id} file={self._bad[0]} fixed: {why}")
            self.dismissed()

    def tick(self):
        if self._book_id is not None and self._host._current_book_id() != self._book_id:
            self._forget()
        if self._stopped_at is not None:
            self._carry_on_after_a_skip()
        elif self._host._wants_playing and self._at_rest():
            self._look_for_a_stop()
        else:
            self._ticks, self._question = 0, None
        if not self._due:
            return
        self._look_if_passed()
        if not self._due:
            return
        text = TEXT_PASSED if self._passed else TEXT
        if self._host.unreadable_banner_up():
            self._host.unreadable_change_banner(text)
        elif self._host.audio_banner_blocked_by() is None \
                and self._host.audio_banner_text() is None:
            self._host.unreadable_show_banner(text)

    def _look_if_passed(self):
        p = self._player
        # Not p.settled: a seek target can be left over in a file that plays (TODO.md, 2026-12-31).
        if (p.is_seeking or p._is_vt_file_switch or p._pending_local_pos is not None
                or p._vt_restore_pending is not None or not p.position_known
                or not self._host.unreadable_may_judge()):
            return
        index, pos = self._bad
        if self._dead and p._current_vt_index == index:
            self._fixed("it opens again")
        elif p._current_vt_index != index or abs((p.time_pos or 0.0) - pos) > _MOVED_S:
            self._passed = True

    def _forget(self):
        self._book_id = self._stopped_at = None
        self._dead = False
        if self._due:
            self.dismissed()

    def _stop(self, why, playing):
        p = self._player
        self._ticks, self._question = 0, None
        self._book_id = self._host._current_book_id()
        self._due = True
        self._bad = (p._current_vt_index, p.time_pos or 0.0)
        self._passed = False
        self._unread = not self._host.unreadable_files_all_read()
        self._stopped_at = self._bad if playing else None
        logger.warning(f"[UNREADABLE] book_id={self._book_id} file={p._current_vt_index} "
                       f"pos={p.time_pos}: {why}")
        self._host.unreadable_stopped()

    def _at_rest(self):
        """The loaded book's file is open, paused, and nothing about its position is under way."""
        p = self._player
        return bool(p.instance and p.pause and not p.silent
                    and p.settled and p.position_known and not p.eof_reached
                    and self._host.unreadable_may_judge())

    def _look_for_a_stop(self):
        """mpv paused at the end of what it can read, though playback is wanted. A real end is
        the player's: it has moved to the next file, or says eof_reached."""
        at_end = self._mpv_at_end()
        if at_end is not None:
            self._ticks = self._ticks + 1 if at_end else 0
        if self._ticks >= _STOPPED_TICKS:
            self._dead = False
            self._stop("mpv stopped before the file's end", True)

    def _mpv_at_end(self):
        """mpv's own eof-reached, or None until it answers. Never waited for: mpv may be stuck
        opening its sound output, as after a change of file (Player.watch_output_open)."""
        if self._question is None:
            self._question = self._player.instance.command_async(
                "expand-text", "${=eof-reached}")
        if not self._question.done():
            return None
        question, self._question = self._question, None
        try:
            return question.result() == "yes"
        except Exception:                # shutting down
            return False

    def _carry_on_after_a_skip(self):
        if self._host._wants_playing:            # Play was pressed, or the skip started it
            self._stopped_at = None
            return
        if not self._at_rest() or self._player.sleep_fired:
            return
        index, pos = self._stopped_at
        moved = (self._player._current_vt_index != index
                 or abs((self._player.time_pos or 0.0) - pos) > _MOVED_S)
        if not moved:
            self._question = None
        elif self._mpv_at_end() is False:
            self._stopped_at = None
            logger.warning(f"[UNREADABLE] book_id={self._book_id}: skipped to "
                           f"{self._player.time_pos}; playing on")
            self._host._resume_playback()
