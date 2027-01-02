import locale
import logging
import math
import os
import threading
import time
import warnings
from pathlib import Path
from PySide6.QtCore import QObject, Signal, QRunnable, QThreadPool, QTimer
from . import audio_output
from .audio_output import OutputCheck, StuckWatch
from .library.scanner import is_hidden_name   # the one hidden-name rule (Pryme, 2026-12-23)
from PySide6.QtGui import QPixmap

logger = logging.getLogger(__name__)

# Stub workaround and libmpv check logic lives here
os.environ["MPV_HOME"] = ""
try:
    from mpv import MPV
except OSError as e:
    # Match python-mpv's OWN "not found" wording, not broad component-name
    # substrings. mpv.py raises this only when ctypes.util.find_library('mpv')
    # returns None. Any other OSError here is a real CDLL load failure (missing
    # or mismatched transitive symbol, GLIBCXX version, eagerly-bound BIND_NOW
    # symbol, ...) and must surface its own message — those errors also contain
    # "libmpv" in the .so path, so the old substring match rewrote them into
    # this misleading "not found" text. Cost real debugging time on 2026-07-30,
    # when a libstdc++/GLIBCXX mismatch and a libcaca/ncurses symbol break both
    # showed up as "libmpv not found". See NOTES.md, same date.
    msg = str(e)
    if "Cannot find libmpv in the usual places" in msg:
        raise SystemExit(
            "❌ libmpv not found.\n\n"
            "Install it with:\n"
            "  • openSUSE: sudo zypper install libmpv\n"
            "  • Ubuntu: sudo apt install libmpv\n"
            "  • macOS: brew install mpv\n"
            "  • Windows: choco install mpv\n"
            "Then try again."
        )
    raise

try:
    import mutagen
except ImportError:
    mutagen = None

# Tolerance for walking chapter_list to map a position -> chapter index (display
# labels AND the current-chapter detection in next/previous_chapter). Must exceed
# mpv's PAUSED-seek undershoot: while paused, an exact seek lands ~0.37s SHORT of
# its target (measured 2026-06-13). If this tolerance is below that, the nav walk
# resolves the chapter we just left, so paused Next/Prev gets stuck re-targeting
# the same chapter and the slider freezes. 0.5 clears the ~0.37s undershoot with
# margin and is still far below the minimum real chapter spacing (~2s), so it can
# never misattribute to an adjacent chapter. This is a read-side lookup tolerance
# only — NOT a seek offset (see _EMBEDDED_CHAPTER_SEEK_OFFSET).
_CHAPTER_WALK_TOLERANCE = 0.5

# Legacy seek-target epsilon for VT/CUE chapter-boundary seeks (kept unchanged to
# preserve their audio landing). Embedded M4B uses _EMBEDDED_CHAPTER_SEEK_OFFSET
# instead. Do not reuse this for position->index walks — use
# _CHAPTER_WALK_TOLERANCE for those.
_CHAPTER_BOUNDARY_EPSILON = 0.35
# A multi-file seek kept out of a file's last 2 s lands this far into the next file
# (Player._vt_keep_off_file_ends; the same margin relink.convert_position uses).
_NEXT_FILE_MARGIN_S = 0.05
# How long a load waits, at most, for its output check (pactl: 5-15 ms). Only a load that
# isn't behind a sliding panel (a launch, a Restart) can get here before the answer.
_OUTPUT_ANSWER_S = 0.03

# SEEK-side offset applied to embedded-M4B chapter-nav targets only. Measured
# 2026-06-13 across 5 M4Bs (67 chapter seeks): mpv's exact seek overshoots the
# nominal boundary by ~0.09s (1-2 AAC frames) on its own. Adding the old +0.35
# display epsilon to seek targets skipped ~0.44s of every chapter's opening
# ("Part 3" -> "3", "Nineteen" -> "teen"). Seeking to nominal - 0.09 lets mpv's
# natural overshoot cancel it, landing ~on the true boundary. Embedded M4B only —
# VT (file-start, lands at sample 0) and CUE keep _CHAPTER_BOUNDARY_EPSILON.
_EMBEDDED_CHAPTER_SEEK_OFFSET = -0.09

# Forward correction added to an embedded-M4B seek target ONLY when paused. Measured
# 2026-06-13: while playing, mpv's exact seek lands accurately; while PAUSED it
# undershoots its target by ~0.37s (and its time-pos observer reports unstable
# intermediate values). Any paused seek to a boundary (undo, chapter-notch wheel,
# chapter nav) therefore lands in the previous chapter's tail unless compensated.
# This is applied to the mpv seek command only — _seek_target / _cached_time_pos
# keep the logical (uncompensated) position so the chapter walk and UI stay correct.
# Embedded M4B only; VT/CUE paused-seek behaviour was not characterised.
_PAUSED_SEEK_UNDERSHOOT_COMP = 0.37
_MP3_SEEK_THRESHOLD: float = 60.0  # long seeks on single VBR MP3 use stop-and-load
_OUT_OF_REACH_S: float = 2.0       # the scanner and mpv measure one file this differently at most
_VT_MP3_SIZE_THRESHOLD: int = 40 * 1024 * 1024  # 40 MB — VT files above this use stop-and-load

# ffmpeg seeks in an MP3 (any file without its own index) to the nearest place it remembers
# having read, and decodes from there. By default it remembers 1 MB of places, 19 minutes of
# audio, and when that is full it throws away every second one. So after a lot of skipping back
# in a big file a 10 s skip could take over a minute, and looked like lost sound. This is a
# limit, not an amount: about 30 MB for an MP3 of 10 hours. NOTES.md, 2027-01-01.
_SEEK_INDEX_BYTES: int = 256 * 1024 * 1024

# mpv's own limits are 150 MB ahead and 50 MB behind, and for a book on a slow kind of drive
# (DriveD) it fills them: three hours of audio for every book. 32 MB is still 30 minutes or more
# at 128 kbps. NOTES.md, 2027-01-01 (memory).
_READ_AHEAD_BYTES: int = 32 * 1024 * 1024
_KEEP_BEHIND_BYTES: int = 16 * 1024 * 1024

# _logical_pos delta-accumulation: sample-to-sample GLOBAL-position delta above which a
# raw time-pos sample is treated as a discontinuity (VT file-switch, or a rapid-seek jump
# that landed outside the is_seeking window) rather than continuous playback — on such a
# delta _logical_pos resyncs directly to the raw global value instead of accumulating.
# Measured 2026-07-12 (SEEK_DRIFT_MEASUREMENTS.md, 5879 samples / 593 settles): normal
# playback deltas cluster ~0.043s (1x) to ~0.13-0.26s (3x); the largest genuine non-seek
# motion was a 0.556s VT natural file-advance at 3x; the smallest genuine seek jump was
# ~9.4s. 2.5 sits in that clean gap — it never misclassifies high-speed playback and
# catches every file-boundary / rapid-seek discontinuity. See _on_time_pos_change.
_LOGICAL_POS_RESYNC_THRESHOLD = 2.5

# After a seek settles, mpv emits one stale time_pos sample backward into the previous
# chapter before resuming forward (~50-900ms post-settle, observed). The chapter walk in
# _on_time_pos_change reads raw value (not _logical_pos), so this sample transiently
# resolves to the wrong chapter. Suppress it within a short post-settle window, comparing
# against the ACTUAL settle target (not a high-water mark) — see _post_settle_target /
# _post_settle_deadline. Tolerance is tight because we know exactly where the settle
# landed; it only needs to cover float noise, not magnitude uncertainty.
_POST_SETTLE_BACKWARD_TOLERANCE: float = 0.05

# The same early sample for the chapter bar, which reads time_pos. mpv can repeat the target before
# it, and then _just_settled is used up and time_pos itself goes back: 0.44 to 0.61 s in some books,
# logged 2026-07-22 and 2027-01-02. Player.place_to_show gives the target instead while the
# position is at most this far before it, and for this long after the landing at most.
_LANDING_SHORT_S: float = 1.0
_LANDING_LIMIT_S: float = 1.0

def _mpv_path(path):
    """``path`` as python-mpv can send it: unchanged, or as its raw bytes when the name isn't
    valid UTF-8 (a Latin-1 name on Linux), which python-mpv's own encoding raises on."""
    try:
        path.encode('utf-8')
    except UnicodeEncodeError:
        return os.fsencode(path)
    return path


class Player(QObject):
    chapter_changed = Signal(int)
    file_loaded = Signal()
    file_switched = Signal()
    book_ready = Signal()
    load_failed = Signal(str)  # reason string from mpv end-file event
    # mpv's own reason text for a file it dropped because no output could be opened.
    AUDIO_OUTPUT_FAILED = "audio output initialization failed"
    # play_target, chapters_file ('' if none). play_target is `object`, never `str`: Qt's string
    # conversion replaces the bytes of a name that isn't valid UTF-8 (measured 2026-12-29).
    _playlist_resolved = Signal(object, str)
    _first_file_failed = Signal(str)     # to this object's own thread: _on_first_file_failed

    def __init__(self, db, config=None):
        super().__init__()
        self.db = db
        self.config = config
        self.instance = None  # deferred
        self._eof = False
        self._is_seeking = False # For UI deadzone logic
        # Plain public flag, set unconditionally at the top of every seek_async call
        # (any UI navigation action — every one routes through seek_async, confirmed
        # by direct trace: Next/Prev, chapter-list click, slider drag/wheel, skip
        # buttons, all keyboard shortcuts, no bypass anywhere). Consumed by
        # SleepTimerPanel._on_chapter_changed to tell a user-driven seek past the
        # end-of-chapter anchor apart from natural sequential playback reaching it on
        # its own — the seek SOURCE, not an inferred side effect like is_seeking's
        # timing (which settles asynchronously and is unreliable to poll for this).
        self.user_seek_pending = False
        # Plain public flag, set True by SleepTimerPanel.update_timer_state at the
        # moment either sleep mode fires (pauses playback), cleared by
        # disable_sleep_timer(). Read by _advance_or_finish's own unpause line: that
        # line exists to clear a pause _on_pause_test itself put there while probing
        # near-EOF, but it can't otherwise distinguish "I paused this" from "sleep
        # paused this" — if a chapter's (or a VT file's) end happens to land within
        # that same probe window, the VT advance would silently undo the sleep pause
        # a few dozen ms after it landed. Confirmed live 2026-08-10 (VT book, anchor
        # chapter's end coincided with a VT file boundary) — see NOTES.md.
        self.sleep_fired = False
        self._undo_pos = None # For undo seek logic
        self._last_undo_click_time = 0 # For undo seek logic
        self._base_volume = 100.0 # User's set volume (log scale)
        self._fade_ratio = 1.0   # Sleep timer fade (0.0 to 1.0)
        self._cached_time_pos: float | None = None
        self._cached_duration: float | None = None
        self._cached_pause: bool = True
        self._cached_speed: float = 1.0
        self._seek_target: float | None = None
        # The target of a seek that failed to open its file (set where the two error paths
        # clear _seek_target, cleared by load_book): the app finishes that seek after its
        # failed-open retry reloads the book (folder-watch spec 5.0, 2026-12-22). Nothing in
        # the player reads it.
        self._failed_seek_target: float | None = None
        # A file of a multi-file book didn't open: where that file starts (GLOBAL), until a file
        # opens. None in healthy playback, where nothing that reads it does anything different.
        # Next and Previous count from it; time_pos is where the book was (_file_failed).
        self._vt_failed_at: float | None = None
        self._seek_from: float | None = None        # GLOBAL: where the seek under way began
        self._first_file_failed.connect(self._on_first_file_failed)
        # Logical position tracking (drift fix). _logical_pos is the position the app
        # BELIEVES it's at — always GLOBAL (like _seek_target), decoupled from mpv's raw
        # per-seek landing imprecision. The time_pos getter returns it when set. Adopted
        # from _seek_target at settle (discarding the landing residual), advanced by raw-
        # sample DELTA during normal playback, resynced to raw on a discontinuity. See
        # _on_time_pos_change and SEEK_DRIFT_MEASUREMENTS.md.
        self._logical_pos: float | None = None       # GLOBAL space, matches _seek_target
        self._last_raw_global: float | None = None    # previous raw GLOBAL sample, for delta accumulation
        self._just_settled: bool = False               # skip the first post-settle sample's accumulation
        # Post-settle stale-backward-sample guard (see _POST_SETTLE_BACKWARD_TOLERANCE).
        self._post_settle_target: float | None = None   # local position where the last seek settled
        self._post_settle_deadline: float | None = None # time.monotonic() deadline; guard expires after this
        self._landed: tuple | None = None               # (place asked for, GLOBAL, time.monotonic() limit), see place_to_show
        # Virtual timeline state (multi-file MP3 books)
        self._virtual_timeline: list | None = None
        self._file_offset: float = 0.0
        self._book_duration: float | None = None
        self._chapter_list: list | None = None
        self._current_vt_index: int = 0
        self._pending_local_pos: float | None = None
        # VT restore-on-load race fix: holds a restore target between _restore_position's
        # request (which fires from book_ready, emitted BEFORE instance.play() for VT books —
        # see CLAUDE.md's book_ready invariant) and _on_file_loaded's VT branch actually
        # consuming it via seek_async, once mpv has confirmed the file is loaded. Deliberately
        # SEPARATE from _pending_local_pos, which is a different lifecycle (a cross-file seek
        # already in flight). Set only by defer_vt_restore — never is_seeking/_seek_target/
        # _logical_pos — at defer time; those are set only when seek_async eventually runs, same
        # as any other seek, so no new state combination is introduced.
        self._vt_restore_pending: float | None = None
        # Rendezvous flag for the same restore-on-load handoff, covering the OTHER arrival
        # order: True means "_on_file_loaded's VT branch already ran for this book-load and
        # found _vt_restore_pending still None (no restore requested yet)" — set by
        # _on_file_loaded, consumed by defer_vt_restore if/when it arrives late. Order-
        # independent by construction: whichever of the two write sites runs first leaves a
        # mark the other one checks, rather than either assuming it always runs second.
        # See NOTES.md 2026-07-16 ("Book progress silently resetting to ~0...", Bug 2 fix).
        self._vt_file_loaded_awaiting_restore: bool = False
        # The two sides run on different threads: each looks at the other's mark and leaves its
        # own under this lock, or both can find nothing and nobody seeks (2026-12-31, a healthy
        # book back at 0:00, and saved there). seek_async is called outside it. The same lock
        # covers the hand-over of a place in a file that is still opening (_pending_local_pos,
        # _is_vt_file_switch): seek_async leaves it, _on_file_loaded takes it.
        self._restore_lock = threading.Lock()
        self._is_vt_file_switch: bool = False
        self._last_vt_chapter: int = -1
        self._last_nonvt_chapter: int = 0
        self._held_play: tuple | None = None
        self._play_target: str | None = None
        self._mp3_seek_reload_pending: bool = False
        # The place (global) a seek asked for while a long seek loads the file again: mpv drops a
        # seek then, so _on_file_loaded goes there. Both under _restore_lock.
        self._reload_then: float | None = None
        self._mp3_seek_target: float = 0.0
        self._mp3_seek_was_playing: bool = False
        self._mp3_seek_visual_lock: bool = False
        self._is_embedded_m4b: bool = False
        # Sound output (audio_recovery.py). _file_open: mpv has this book's file open (False
        # from load_book until file-loaded, and after any error end-file). _output_dropped:
        # mpv unloaded it because its output failed; until the next load_book nothing can
        # seek. output_was_open: this load reached a working output (a reload has worked).
        self._file_open: bool = False
        self._output_dropped: bool = False
        self.output_was_open: bool = False
        self.current_output: str | None = None     # mpv's current-ao, from its observer
        self._output_observed = None               # the mpv instance that observer is on
        self._output_watch: StuckWatch | None = None
        self._watched_mpv = None                   # the mpv instance that watch is on
        self._output_ping: QTimer | None = None    # its own: the UI timer stops during a load
        # The silent output: mpv's ao is 'null' because there is no real one. Always paused
        # there: every unpause in this class asks _silent first, and a Play pressed meanwhile
        # is remembered by MainWindow._wants_playing, not here.
        self._silent: bool = False
        self._output_check: OutputCheck | None = None     # this load's, started by load_book
        self.load_undecided: bool = False          # load_book ran, its output isn't chosen yet
        # A dropped file being opened again (reopen_silently): seeks are held, and the last
        # one is where it opens. Written on the main thread, taken on mpv's.
        # mpv's own word that a seek isn't done. is_seeking clears as soon as mpv names the place
        # asked for, which it does at once, before it has decoded its way there.
        self.mpv_seeking: bool = False
        self._reopening: bool = False
        self._reopen_pos: float | None = None
        self._reopen_lock = threading.Lock()
        self._was_loaded: bool = False             # this book's file has loaded once
        self._kept_duration: float | None = None   # its length, while mpv has no file
        # (position, length) of a book whose saved place its files don't reach: cut short, or
        # read as too short. The position stays there, and mpv paused, until a seek that can land
        # (hold_place). None in every other book.
        self._held_place: tuple | None = None
        # The held place the last seek left: Undo holds it again (undo_seek), since a seek there
        # would be refused. It lives as long as it is Undo's target: until a new Undo target replaces
        # it, the offer ends, or another book. A later seek alone doesn't drop it.
        self._left_place: tuple | None = None
        # The position at a finished book's end that a seek left, for the same reason: mpv hangs in a
        # file's last 2 s, so Undo stands there again without a seek.
        self._left_end: float | None = None
        # The last place (global) a seek in a multi-file book asked for, until playback gets past
        # it. Not _seek_target: that is cleared as "landed" too early for a place past a cut
        # file's end (_cut_before_the_seek).
        self._sought: float | None = None
        # (file index, place) where mpv last stopped at a cut end, for UnreadableFileNotice, which
        # takes it: a skip away may come before it has looked. Nobody pressed Pause then.
        self.stopped_short: tuple | None = None
        self.restore_unchecked = None       # the book restored before mpv knew its length

    @staticmethod
    def format_time(seconds):
        """Converts seconds to HH:MM:SS format."""
        if seconds is None:
            return "00:00:00"
        seconds = max(0, seconds)
        h = int(seconds // 3600)
        m = int((seconds % 3600) // 60)
        s = int(seconds % 60)
        return f"{h:02}:{m:02}:{s:02}"

    def _ensure_mpv(self):
        if self.instance is None:
            locale.setlocale(locale.LC_NUMERIC, "C")
            self.instance = MPV(
                vo='null', ao='pulse', vid=False, ytdl=False, keep_open='always',
                audio_client_name='fabulor'
            )
            # Before the first file: it is read when a file is opened.
            self.instance['demuxer-lavf-o'] = f'indexmem={_SEEK_INDEX_BYTES}'
            self.instance['demuxer-max-bytes'] = _READ_AHEAD_BYTES
            self.instance['demuxer-max-back-bytes'] = _KEEP_BEHIND_BYTES
            self.instance.observe_property('chapter', self._on_chapter_change)
            self.instance.observe_property('pause', self._on_pause_test)  # ADD
            self.instance.observe_property('time-pos', self._on_time_pos_change)
            self.instance.observe_property('duration', self._on_duration_change)
            self.instance.observe_property('speed', self._on_speed_change)
            self.instance.event_callback('file-loaded')(self._on_file_loaded)
            self.instance.event_callback('end-file')(self._on_end_file)

    def _seek_state_trace(self, site: str) -> None:
        """TEMPORARY (Bug 2 investigation, 2026-07-16): log the current seek-state tuple with a
        sub-ms timestamp and the call site that just wrote it. The VT cross-file restore handoff
        spans two async mpv file-loaded events plus a queued-connection clear in app.py, so
        ordering below asctime's 1ms resolution is what distinguishes the candidate mechanisms.
        Remove once Bug 2 is closed (see NOTES.md 2026-07-16 / TODO.md)."""
        logger.debug(
            f"[VT-SEEK-TRACE] t={time.perf_counter():.6f} site={site} "
            f"_is_seeking={self._is_seeking} _seek_target={self._seek_target!r} "
            f"_vt_restore_pending={self._vt_restore_pending!r} "
            f"_pending_local_pos={self._pending_local_pos!r} "
            f"_current_vt_index={self._current_vt_index} _file_offset={self._file_offset!r} "
            f"_logical_pos={self._logical_pos!r} _cached_time_pos={self._cached_time_pos!r} "
            f"_is_vt_file_switch={self._is_vt_file_switch}"
        )

    def _on_time_pos_change(self, name, value):
        logger.debug(f"_on_time_pos_change: raw time_pos={value}")
        self._cached_time_pos = value            # raw mirror — unconditional, every sample, never frozen
        settled_this_call = False
        if (self._sought is not None and value is not None and self._pending_local_pos is None
                and not self._is_vt_file_switch
                and value + (self._file_offset or 0) > self._sought + 0.05):
            self._sought = None                  # reached, and played past: not mpv's echo of it
        if self._is_seeking and value is not None and self._seek_target is not None:
            global_value = value + (self._file_offset or 0)
            # TEMPORARY (Bug 2, 2026-07-16): log every settle EVALUATION, not just the taken
            # branch — a settle that keeps missing (distance never < 1.0) and one that fires
            # early on the wrong file are different mechanisms with the same end symptom.
            logger.debug(
                f"[VT-SEEK-TRACE] t={time.perf_counter():.6f} site=settle_eval "
                f"raw_value={value!r} _file_offset={self._file_offset!r} global_value={global_value!r} "
                f"_seek_target={self._seek_target!r} distance={abs(global_value - self._seek_target)!r} "
                f"will_settle={abs(global_value - self._seek_target) < 1.0}"
            )
            if abs(global_value - self._seek_target) < 1.0:
                self._is_seeking = False
                settled_this_call = True
                # Adopt the LOGICAL target exactly, discarding mpv's landing residual
                # (the ~0.09/0.37s over/undershoot). This is what stops the residual from
                # leaking into time_pos and compounding across alternating seeks. Set the
                # skip-one flag so the FIRST post-settle sample (the NEXT call) does not
                # re-add the residual via delta accumulation (a "reprime the baseline"
                # formulation was traced and found case-incompatible between same-file-paused
                # and VT cross-file — skip-one is the only case-agnostic fix; see
                # SEEK_DRIFT_MEASUREMENTS.md).
                self._logical_pos = self._seek_target
                self._just_settled = True
                self._seek_target = None
                # Reset chapter tracking counters so the subsequent position walk
                # always emits chapter_changed with the settled chapter. Without this,
                # if the final chapter == last tracked chapter (updated during intermediate
                # seek events that were blocked by the is_seeking label gate), the
                # curr != _last_*_chapter check would be False and no emit would fire —
                # leaving the chapter label showing the wrong book's chapter.
                self._last_nonvt_chapter = -1
                self._last_vt_chapter = -1
                self._seek_state_trace("settle_branch_CLEARED_is_seeking")
                # Arm the post-settle stale-backward-sample guard against the ACTUAL
                # local settle position (not global — see _POST_SETTLE_BACKWARD_TOLERANCE).
                self._post_settle_target = value
                self._post_settle_deadline = time.monotonic() + 0.25
                self._landed = (self._logical_pos, time.monotonic() + _LANDING_LIMIT_S)
        # Logical-position maintenance. Runs AFTER the settle branch and BEFORE the chapter
        # walk (which must keep reading RAW value/global_pos). Only maintained while NOT
        # mid-seek — during a seek's intermediate samples _logical_pos holds the value set
        # at the seek write site until the settle re-adopts _seek_target. On the SETTLE call
        # itself (settled_this_call) the settle branch already set _logical_pos, so we only
        # re-baseline _last_raw_global here — the _just_settled skip is consumed on the NEXT
        # call, which is the first post-settle sample. _last_raw_global is re-baselined in
        # every branch to THIS sample's raw global (no separate trailing update to sequence).
        #
        # VT restore-on-load (formerly a KNOWN OUT-OF-SCOPE GAP, fixed via _vt_restore_pending
        # / defer_vt_restore — see TODO.md history and CLAUDE.md's VT+Undo fragile-zone rule):
        # _restore_position no longer calls seek_async directly for a VT book's initial
        # restore. It defers via Player.defer_vt_restore, and _on_file_loaded's VT branch
        # issues the real seek only once mpv has actually loaded the first file — so by the
        # time _on_vt_file_switched (app.py) fires and clears is_seeking, either no restore
        # was ever pending (already consumed) or seek_async has already set is_seeking/
        # _seek_target together in the same call that issued the seek. There is no longer a
        # window where a restore seek is "still pending" (requested but not yet issued) for
        # this block to race against. VT MID-PLAYBACK seeks (the validated Finding 2/8 path)
        # settle exactly as before and are unaffected by this fix.
        #
        # `and not self._eof` (2026-09-21): a book restored at/near its own end
        # (app.py's _restore_position) sets _logical_pos = duration directly, WITHOUT
        # is_seeking=True — deliberately, since a real seek this close to EOF is the
        # documented mpv-hang hazard this whole restore path exists to avoid (see that
        # method's own comment). But this block's OWN job is to keep _logical_pos honestly
        # tracking mpv's real raw stream over time via delta-accumulation, resyncing on any
        # large jump (_LOGICAL_POS_RESYNC_THRESHOLD) — and the first raw sample mpv reports
        # after a fresh load is always near 0 (mpv starts every file there regardless of
        # this flag), which is a huge jump from `duration`. Without this guard, that very
        # first post-restore sample silently resyncs _logical_pos back to ~0 within one
        # tick (confirmed live via [PERSIST-TRACE] logging, 2026-09-21) — even though
        # is_seeking correctly stayed False and no seek was ever "stranded." Seeding
        # _last_raw_global to mask this was tried and does NOT work: the very next sample's
        # delta against that seeded value is itself a huge, real jump, so the discontinuity
        # branch (line ~309 below) resyncs anyway, just one tick later. There is no seed
        # value that survives this block's own resync logic — the block has to be told
        # explicitly "this position is deliberately decoupled from mpv right now," which is
        # exactly what _eof=True already means. While _eof is True, _logical_pos stays
        # frozen wherever it was last set (this restore-time synthesis, or a genuine
        # _advance_or_finish natural completion, which already correctly tracks up to
        # duration via normal accumulation before _eof ever flips True — this guard changes
        # nothing for that case, since nothing needs to keep updating an already-correct
        # value). The guard lifts the instant _eof clears (any real seek_async call, which
        # sets self._eof = False as one of its very first assignments — see every seek_async
        # branch above), so normal tracking resumes immediately and unmodified.
        if (value is not None and not self._is_seeking and not self._eof
                and self._held_place is None
                and self._vt_failed_at is None):     # else a late sample of the file before
            global_value = value + (self._file_offset or 0)
            if settled_this_call:
                pass                                       # settle branch owns _logical_pos this call
            elif self._at_a_cut_end(value, global_value):
                self._just_settled = False                 # the place asked for stands
            elif self._logical_pos is None or self._last_raw_global is None:
                self._logical_pos = global_value          # first sample / post-reset — resync
            elif self._just_settled:
                self._just_settled = False                # skip exactly the first post-settle sample:
                pass                                       # _logical_pos holds the adopted target
            else:
                delta = global_value - self._last_raw_global
                if abs(delta) > _LOGICAL_POS_RESYNC_THRESHOLD:
                    self._logical_pos = global_value      # discontinuity (VT switch / rapid seek) — resync
                else:
                    self._logical_pos += delta            # normal playback — accumulate
            self._last_raw_global = global_value
        # Suppress the stale post-settle backward sample (see _POST_SETTLE_BACKWARD_TOLERANCE)
        # from reaching the chapter walk below. Compares against the actual settle target,
        # not a high-water mark, so this only rejects the transient artifact — a genuine
        # backward seek (Prev, chapter[1]->[0], etc.) settles to its own target and is never
        # backward relative to itself. Runs after _cached_time_pos / _logical_pos maintenance
        # above (both already updated for this sample) — only the chapter walk is skipped.
        if (value is not None
                and self._post_settle_deadline is not None
                and time.monotonic() < self._post_settle_deadline
                and self._post_settle_target is not None
                and value < self._post_settle_target - _POST_SETTLE_BACKWARD_TOLERANCE):
            return
        # `and not self._eof` on both branches below (2026-09-21): a book restored at
        # synthesized EOF (app.py's _restore_position, near-EOF branch) never issues a
        # real seek — mpv still loads the file fresh and reports its own genuine first
        # raw sample (~0.0), completely independent of is_seeking/_eof/_logical_pos, none
        # of which this chapter walk reads. That raw ~0.0 resolves to chapter 0 (since
        # _last_*_chapter was reset to -1 by load_book, 0 != -1 unconditionally on the
        # first sample), firing a genuine chapter_changed(0) — QueuedConnection, so it is
        # delivered a tick or two LATER, landing after _on_file_loaded_populate_chapters's
        # own correct _update_chapter_label_from_index(last_index) call and silently
        # overwriting it back to chapter 0 for one visible frame before the NEXT correct
        # walk (this same block, next real sample) corrects it again. Confirmed via
        # [CHAPFLASH-TRACE]/live log, 2026-09-21: index=43 (correct) -> index=0 (this
        # emit, ~32ms later) -> index=43 again (~700ms later, next tick). Live report:
        # "It first shows the chapter[0] briefly for a split second while loading before
        # settling to the final chapter... If I press < and go back 5 seconds, it doesn't
        # show chapter[0]... So I am guessing that there is a guard for this which
        # doesn't apply when the file is at EOF" — exactly right: a real seek (the < case)
        # sets is_seeking=True, and _update_chapter_label_from_index's own guard already
        # suppresses every intermediate chapter_changed emit until settle; the synthesized
        # EOF restore path never sets is_seeking (no real seek is issued — see that
        # method's own comment), so nothing suppressed this one. This mirrors the
        # "logical-position maintenance" block's own `not self._eof` guard above (same
        # underlying fact: a raw mpv sample must not overwrite state a synthesized-or-
        # genuine EOF has deliberately decoupled from mpv's real position) — extended here
        # because that guard only covered _logical_pos, not this separate chapter-walk-
        # and-emit block, which reads raw `value` directly and has no _eof awareness of
        # its own. Lifts the instant _eof clears, same as the block above.
        #
        # VT: use self._chapter_list directly — it holds the virtual timeline chapter
        # data (exact DB times, global positions). self._file_offset translates the
        # local mpv time_pos into the global VT position.
        if self._eof or self._vt_failed_at is not None or self._held_place is not None:
            pass
        elif self._virtual_timeline is not None and self._chapter_list and value is not None:
            global_pos = (value or 0.0) + self._file_offset
            curr = 0
            for i, chap in enumerate(self._chapter_list):
                if chap.get('time', 0) <= global_pos:
                    curr = i
            logger.debug(
                f"_on_time_pos_change: VT walk local={value} file_offset={self._file_offset} "
                f"global={global_pos} -> chapter={curr} (prev={self._last_vt_chapter})"
            )
            if curr != self._last_vt_chapter:
                self._last_vt_chapter = curr
                self.chapter_changed.emit(curr)
        # Non-VT: self.chapter_list (property) returns _chapter_list for embedded M4B
        # (cached snapshot set by cache_chapter_list() at load) or _chapter_list for CUE,
        # so instance.chapter_list is never read live during playback. The inconsistency
        # with the VT branch above (which reads _chapter_list directly) is intentional.
        elif self.chapter_list and value is not None:
            curr = 0
            for i, chap in enumerate(self.chapter_list):
                if chap.get('time', 0) <= value + _CHAPTER_WALK_TOLERANCE:
                    curr = i
            tolerance_boundary = curr > 0 and self.chapter_list[curr].get('time', 0) > value
            logger.debug(
                f"_on_time_pos_change: non-VT walk pos={value} tolerance={_CHAPTER_WALK_TOLERANCE} "
                f"-> chapter={curr} (prev={self._last_nonvt_chapter}) "
                f"tolerance_affected_outcome={tolerance_boundary}"
            )
            if curr != self._last_nonvt_chapter:
                self._last_nonvt_chapter = curr
                self.chapter_changed.emit(curr)

    def _on_duration_change(self, name, value):
        self._cached_duration = value
        if value:
            self._kept_duration = value

    # --- Sound output (audio_recovery.py; NOTES.md, 2026-12-29) ------------------------------

    def _observe_output(self):
        if self._output_observed is not self.instance:
            self._output_observed = self.instance
            self.mpv_seeking = False
            self.instance.observe_property('current-ao', self._on_output_change)
            self.instance.observe_property('seeking', self._on_seeking_change)

    def _on_output_change(self, name, value):
        self.current_output = value
        if self._real_output_open and self._file_open:
            self.output_was_open = True

    def _on_seeking_change(self, name, value):
        self.mpv_seeking = bool(value)

    @property
    def _real_output_open(self):
        return self.current_output not in (None, '', 'null')

    @property
    def raw_position(self):
        """mpv's own position in the current file, not the believed one (time_pos)."""
        return self._cached_time_pos

    @property
    def position_known(self):
        """False when time_pos must not be saved: mpv has no file open, or its length isn't
        known. After an output failure time_pos kept its last value and a skip moved it to
        0.05, which was then saved over the real position (2026-12-29)."""
        return self._file_open and bool(self.duration)

    @property
    def can_seek(self):
        """A seek made now counts: a file is open, a dropped one is on its way back, or a
        multi-file book is stopped at a file that didn't open and may have others."""
        return self.position_known or bool(
            (self._seeks_held or self._vt_failed_at is not None) and self.duration)

    @property
    def _seeks_held(self):
        return self._output_dropped or self._reopening

    @property
    def silent(self):
        """mpv is on its silent output, paused. Playback can't start until end_silence."""
        return self._silent

    @property
    def settled(self):
        """Nothing about the position is on its way, so the output may be changed."""
        return (self._file_open and not self.load_undecided and not self._seeks_held
                and not self._is_seeking and self._seek_target is None
                and not self._mp3_seek_reload_pending and not self._is_vt_file_switch
                and self._vt_restore_pending is None and self._pending_local_pos is None)

    def go_silent(self):
        """There is no output: pause, and let mpv use its own silent one, which never blocks.
        The book stays open and can be seeked. The constructor's ao is untouched, so a new
        mpv starts on the real output."""
        if not self.instance:
            return
        pos = self.time_pos
        was_silent, self._silent = self._silent, True       # before the pause: _on_pause_test
        self._set_mpv('pause', True)
        self._cached_pause = True
        if not was_silent:
            logger.warning("[AUDIO-RECOVERY] mpv's output -> null, paused")
        # Set even if already silent: an attempt to go back (open_sound) may have changed it.
        self._set_mpv('ao', 'null')
        self._seek_in_place(pos)

    def open_sound(self):
        """Back to the real output, still paused. end_silence once it is open and settled."""
        if not self.instance:
            return
        pos = self.time_pos
        self.output_was_open = False
        self.watch_output_open(8.0)
        logger.warning(f"[AUDIO-RECOVERY] mpv's output -> pulse at {pos}")
        self._set_mpv('ao', 'pulse')
        self._seek_in_place(pos)

    @property
    def sound_open(self):
        """open_sound worked: this file plays into a real output now, not only earlier."""
        return self.output_was_open and self._real_output_open and self._file_open

    def end_silence(self):
        """The real output is open: playback may start again."""
        self._silent = False

    def _seek_in_place(self, pos):
        """Changing the output moves mpv about 0.2 s on: go back to ``pos``, in the file that is
        open. Not seek_async, which may load a file or move a position near a file's end."""
        if pos is None or not self._file_open or self._eof or self._seeks_held:
            return
        local, length = pos, self._cached_duration
        if self._virtual_timeline is not None:
            entry = self._virtual_timeline[self._current_vt_index]
            local, length = pos - entry['cumulative_start'], entry['duration']
        if local < 0 or not length or length - local < 2.5:
            return                               # mpv hangs on a seek into a file's last 2 s
        self._is_seeking = True
        self._seek_target = self._logical_pos = self._sought = pos
        if self._is_embedded_m4b:
            local += _PAUSED_SEEK_UNDERSHOOT_COMP
        self.instance.command_async('seek', local, 'absolute+exact')

    def retry_seek(self):
        """A seek on the silent output that hasn't landed: ask again. mpv can load a reopened
        file twice, when its first load was already queued as the output failed, and the
        second one starts at 0 (seen once, 2026-12-30)."""
        if (self._silent and self._is_seeking and self._seek_target is not None
                and not self._mp3_seek_reload_pending and not self._is_vt_file_switch):
            logger.warning(f"[AUDIO-RECOVERY] the seek to {self._seek_target:.2f} hasn't "
                           f"landed: again")
            self._seek_in_place(self._seek_target)

    def reopen_silently(self, pos):
        """mpv dropped the file together with its output: open it again on the silent one,
        paused at ``pos``. Nothing about the book is lost, so this isn't a load. ``pos`` None:
        this load never got as far as a position, and its own restore still follows."""
        self.go_silent()
        with self._reopen_lock:
            self._reopening = self._was_loaded or pos is not None
            self._reopen_pos = None
            self._output_dropped = False
        self._failed_seek_target = None
        self._pending_local_pos = self._reload_then = None
        self._mp3_seek_reload_pending = self._mp3_seek_visual_lock = False
        if pos is not None and not self._eof:
            self._hold_seek(pos)
        path = self._play_target
        if self._virtual_timeline is not None:
            if self._reopen_pos is not None:
                self._current_vt_index = self._resolve_vt_index(self._reopen_pos)
            entry = self._virtual_timeline[self._current_vt_index]
            self._file_offset = entry['cumulative_start']
            self._is_vt_file_switch = True
            path = entry['file_path']
        logger.warning(f"[AUDIO-RECOVERY] reopening the dropped file at {self._reopen_pos}")
        # Queued, not instance.play(): mpv may still be stuck in an open it had begun.
        self.watch_output_open()
        self.instance.command_async('loadfile', _mpv_path(path))

    def _hold_seek(self, pos):
        """A seek while mpv has no file: remember it. The last one is where the file opens."""
        pos = max(0.05, pos)
        if self.duration:
            pos = max(0.05, min(pos, self.duration - 2.5))   # seek_async refuses the last 2 s
        if self._virtual_timeline is not None:
            pos = self._vt_keep_off_file_ends(pos)
        with self._reopen_lock:
            if self._output_dropped:
                self._failed_seek_target = pos
            elif self._reopening:
                self._reopen_pos = self._seek_target = pos
                self._is_seeking = True
            else:
                return False                     # it opened a moment ago: an ordinary seek
            self._eof = False
            self._logical_pos = pos
            self._last_raw_global = None
            self._just_settled = False
        logger.warning(f"[AUDIO-RECOVERY] holding {pos:.2f} until the file is open")
        return True

    def reload_output(self):
        """Have mpv open its sound output again. Only once a real output exists."""
        if self.instance:
            self.watch_output_open()
            self.instance.command_async('ao-reload')

    def watch_output_open(self, seconds=4.0):
        """For ``seconds``, and longer while mpv doesn't answer: free mpv if it gets stuck
        opening its output, and send this class's writes without waiting for it."""
        instance = self.instance
        if instance is None:
            return
        watch = self._output_watch
        if watch is not None and self._watched_mpv is instance and watch.extend(seconds):
            return
        self._output_watch = StuckWatch(seconds, instance._event_thread.is_alive)
        self._watched_mpv = instance
        if self._output_ping is None:
            self._output_ping = QTimer(self)
            self._output_ping.setInterval(200)
            self._output_ping.timeout.connect(self._ping_output_watch)
        self._output_ping.start()
        self._ping_output_watch()

    def _ping_output_watch(self):
        watch = self._output_watch
        if watch is None:
            return
        if not watch.active or self.instance is None:
            self._output_watch = None
            self._output_ping.stop()
            return
        watch.asked()
        self.instance.command_async('ignore').add_done_callback(watch.replied)

    def _set_mpv(self, name, value):
        """Set an mpv property. While an output is being opened mpv may not answer, so the
        write is queued instead of waited for (the volume is written on every UI tick)."""
        if self._output_watch is not None:
            text = ('yes' if value else 'no') if isinstance(value, bool) else str(value)
            self.instance.command_async('set', name, text)
        else:
            setattr(self.instance, name, value)

    def _on_speed_change(self, name, value):
        if value is not None:
            self._cached_speed = value

    def _cut_before_the_seek(self):
        """mpv is at the end of a multi-file book's file because the last seek pointed past it: the
        file was cut short. Not an end: going on would lose the place, or in the last file mark
        the book finished. On mpv's thread.

        Whether that seek still counts as under way says nothing: mpv 0.37 first reports the
        place asked for as its position, and a long seek in a big file reloads it, so both
        look landed (2026-12-31)."""
        return (self._sought is not None and self._pending_local_pos is None
                and self._ends_before_sought(self.instance.duration))

    def _ends_before_sought(self, length):
        sought = self._sought                    # once: a new book clears it on the main thread
        if self._virtual_timeline is None or sought is None:
            return False
        entry = self._virtual_timeline[self._current_vt_index]
        return bool(length and entry['duration'] - length > _OUT_OF_REACH_S
                    and length - (sought - entry['cumulative_start']) < 2.0)

    def _at_a_cut_end(self, value, global_value):
        """This sample is where a cut file ends, not where the last seek pointed (past it). It
        would pull the position back there. mpv's length can come just after the sample."""
        if (self._virtual_timeline is None or self._sought is None
                or self._sought - global_value <= _LOGICAL_POS_RESYNC_THRESHOLD):
            return False
        length = self._cached_duration
        return length is None or (length - value < 2.0 and self._ends_before_sought(length))

    def place_to_show(self, pos):
        """`pos` for the chapter bar: the place asked for while mpv, just after a seek, is still
        shortly before it. At a chapter's start that is the end of the chapter before, and the bar
        flashed full. For showing only: nothing may be saved or sought from it."""
        landed = self._landed                   # set on mpv's thread
        if landed is not None and landed[0] - _LANDING_SHORT_S < pos < landed[0] and time.monotonic() < landed[1]:
            return landed[0]
        return pos

    @property
    def seek_under_way(self):
        """is_seeking, except for a seek past a cut file's end: that never lands, and mpv stands
        still. time_pos is the place asked for, so the bars can show it."""
        return self._is_seeking and not self.seek_fell_short

    @property
    def stands_elsewhere(self):
        """mpv isn't at time_pos and won't get there, so its samples say nothing about the book's
        place: that is past a cut."""
        return self._held_place is not None or self.seek_fell_short

    @property
    def seek_fell_short(self):
        """_cut_before_the_seek for the main thread: it doesn't ask mpv, which may not answer."""
        return (self._pending_local_pos is None and not self._is_vt_file_switch
                and self._ends_before_sought(self._cached_duration))

    def _advance_or_finish(self):
        """Called when current file/stream reaches its end.
        For VT books: advance to next file or set _eof if last.
        For all other books: set _eof."""
        if self._held_place is not None or self.restore_unchecked is not None:
            return                               # a restore past a cut file's end, not the book's
        if self._cut_before_the_seek():
            logger.warning(f"[OUT-OF-REACH] file {self._current_vt_index} ends before "
                           f"{self._sought}: not its real end")
            self.stopped_short = (self._current_vt_index, self._sought)
            return
        if self._virtual_timeline is not None:
            next_idx = self._current_vt_index + 1
            if next_idx < len(self._virtual_timeline):
                next_file = self._virtual_timeline[next_idx]
                self._begin_opening(next_idx, None)
                self.instance.play(next_file['file_path'])
                # Don't clear a pause the sleep timer just set — see sleep_fired's
                # docstring in __init__. This unpause exists to lift the pause
                # _on_pause_test itself applied to probe near-EOF; it must not also
                # lift a pause that landed here coincidentally from sleep firing at
                # (or very near) the same VT file boundary.
                if self.instance.pause and not self.sleep_fired and not self._silent:
                    self.instance.pause = False
            else:
                self._eof = True
        else:
            self._eof = True

    def _on_pause_test(self, name, value):
        self._cached_pause = value
        if value and not self._silent and self._held_place is None:   # those aren't a file's end
            if self._is_vt_file_switch or self._mp3_seek_reload_pending:
                return  # transient pause during file load — ignore
            pos = self.instance.time_pos
            dur = self.instance.duration
            if pos is not None and dur is not None and pos >= dur - 1.5:
                self._advance_or_finish()

    _AUDIO_EXTENSIONS = {'.m4b', '.mp3', '.m4a', '.flac'}

    def _resolve_playlist(self, path: str) -> tuple:
        # Hidden files are never the book's audio or cue (macOS "._01.mp3" partners):
        # the same rule as the scanner and open_check (Pryme, 2026-12-23).
        files = sorted(
            f for f in Path(path).iterdir()
            if f.is_file() and f.suffix.lower() in self._AUDIO_EXTENSIONS
            and not is_hidden_name(f.name)
        )
        if not files:
            return (path, None)
        if len(files) == 1:
            audio_file = files[0]
            if audio_file.suffix.lower() in ('.m4b', '.m4a'):
                chapter_source = self._get_chapter_source_setting()
                if chapter_source == 'cue':
                    cue_files = [f for f in Path(path).iterdir()
                                 if f.suffix.lower() == '.cue' and not is_hidden_name(f.name)]
                    cue_path = self._select_cue_file(cue_files, path)
                    if cue_path:
                        book = self.db.get_book(path)
                        file_duration = book.duration if book and book.duration else None
                        chapters = self._parse_cue(cue_path, audio_file, file_duration)
                        if chapters:
                            self._chapter_list = chapters
            return (str(audio_file), None)

        db_files = self.db.get_book_files(path)
        if not db_files:
            return (path, None)

        timeline = []
        chapter_list = []
        total_duration = 0.0
        for row in db_files:
            start_s = row['cumulative_start_ms'] / 1000.0
            dur_s = row['duration_ms'] / 1000.0
            timeline.append({
                'file_path': row['file_path'],
                'cumulative_start': start_s,
                'duration': dur_s,
            })
            chapter_list.append({
                'time': start_s,
                'title': row['title'] or '',
            })
            total_duration = start_s + dur_s
        self._virtual_timeline = timeline
        self._chapter_list = chapter_list
        self._book_duration = total_duration
        self._file_offset = 0.0
        return (db_files[0]['file_path'], None)

    def _get_chapter_source_setting(self) -> str:
        if self.config is not None:
            return self.config.get_chapter_list_source()
        return 'embedded'

    def _select_cue_file(self, cue_files: list, folder_path: str):
        if not cue_files:
            return None
        if len(cue_files) == 1:
            return cue_files[0]
        # Multiple CUE files: try to match stem against folder name pattern "Author - Title"
        folder_name = Path(folder_path).name.lower()
        parts = folder_name.split(' - ', 1)
        candidates = [parts[-1].strip()] if len(parts) == 2 else [folder_name]
        for cue in cue_files:
            stem = cue.stem.lower()
            if any(stem == c or stem in c or c in stem for c in candidates):
                return cue
        return None

    def _parse_cue(self, cue_path, audio_file, file_duration: float | None = None) -> list | None:
        try:
            text = cue_path.read_text(encoding='utf-8-sig', errors='replace')
        except OSError:
            return None

        # Decoded like the text above, so a Latin-1 name in both still matches.
        audio_stem = os.fsencode(audio_file.stem).decode('utf-8', errors='replace').lower()
        chapters = []
        current_title = ''
        file_validated = False

        for line in text.splitlines():
            stripped = line.strip()
            upper = stripped.upper()

            if upper.startswith('FILE '):
                # Extract filename between quotes or as bare token
                if '"' in stripped:
                    fname = stripped.split('"')[1]
                else:
                    fname = stripped.split()[1]
                if Path(fname).stem.lower() != audio_stem:
                    return None
                file_validated = True
                continue

            if upper.startswith('TITLE '):
                raw = stripped[6:].strip()
                current_title = raw.strip('"')
                continue

            if upper.startswith('INDEX 01 '):
                ts = stripped.split()[-1]  # MM:SS:FF
                parts = ts.split(':')
                if len(parts) != 3:
                    continue
                try:
                    mm, ss, ff = int(parts[0]), int(parts[1]), int(parts[2])
                except ValueError:
                    continue
                # FF is CD frames (nominally 0-74, 75fps); be lenient with non-standard values
                time_s = mm * 60 + ss + ff / 75.0
                chapters.append({'title': current_title, 'time': time_s})
                current_title = ''

        if not file_validated or len(chapters) < 2:
            return None
        if chapters[0]['time'] != 0.0:
            return None
        if any(chapters[i]['time'] <= chapters[i - 1]['time'] for i in range(1, len(chapters))):
            return None
        if file_duration is not None and any(chap['time'] >= file_duration for chap in chapters):
            return None
        return chapters

    def load_book(self, path, start_paused=True):
        logger.debug(f"[BOOKSWITCH-TRACE] load_book: entry path={path!r} start_paused={start_paused} "
                     f"pre_reset _vt_restore_pending={self._vt_restore_pending} "
                     f"_play_gated(before)={getattr(self, '_play_gated', None)}")
        self._ensure_mpv()
        self._observe_output()
        self._file_open = False
        self._output_dropped = False
        self.output_was_open = False
        self._reopening, self._reopen_pos = False, None
        self._was_loaded = False
        self._kept_duration = self._held_place = self.restore_unchecked = self._sought = None
        self._left_place = self._left_end = None
        self.stopped_short = None
        # Is there an output? Asked now, off the main thread: the panel's slide-out leaves
        # plenty of time for the answer (5-15 ms).
        self._output_check = OutputCheck()
        self.load_undecided = True
        self._is_seeking = True
        self._eof = False
        self._start_paused = start_paused
        self._play_gated = True
        # Pre-arm the near-EOF-restore synthesis HERE, synchronously, before any
        # mpv load/play is even scheduled — closes a genuine cross-thread race
        # found live 2026-09-21: python-mpv runs its event loop (and therefore
        # every observe_property callback, including _on_time_pos_change) on its
        # OWN background thread, entirely independent of Qt's queued-signal
        # chain. app.py's _restore_position (which also synthesizes _eof=True
        # for this exact case — see that method's own extensive comment) is
        # only reached via book_ready -> _on_file_ready, a QueuedConnection on
        # the Qt thread. For a VT book, book_ready fires BEFORE instance.play()
        # is ever called (see _on_playlist_resolved/ungate_play), so
        # _restore_position always wins the race — no samples exist yet to
        # race against. For non-VT (M4B/CUE/single-file), book_ready is only
        # emitted from _on_file_loaded — the mpv event-thread's OWN
        # file-loaded handler — so mpv's first raw time-pos sample (delivered
        # on that same background thread, moments earlier or later depending
        # on scheduling) can arrive and be processed BEFORE app.py's queued
        # _restore_position ever runs, with _eof still reading False. Confirmed
        # via live [CHAPFLASH3-TRACE]/id() logging: same Player object,
        # _restore_position's own "SET _eof=True" debug line firing BEFORE a
        # raw sample's debug line by wall-clock time, yet that raw sample's own
        # _eof read still False — a data race, not just an ordering mistake
        # (see CLAUDE.md's "never substitute a plausible explanation for a
        # checked one" — three earlier fixes at _on_time_pos_change's own
        # chapter-walk block, all correct in isolation, were insufficient
        # because none of them closed this thread race). Live report,
        # 2026-09-21: "Flash gone for VT, not gone for M4B" — exactly the VT/
        # non-VT book_ready-ordering asymmetry above predicts.
        #
        # Fix: resolve the SAME near-EOF check _restore_position performs,
        # synchronously, right here — before _resolve_playlist's QRunnable
        # worker (which is what eventually calls instance.play(), the true
        # start of any possible mpv sample) is even constructed, let alone
        # started. This is strictly BEFORE the earliest point any mpv thread
        # activity for this book can begin, so it cannot lose the race by
        # construction, not by timing luck. Cheap and safe to call
        # synchronously (self.db is already used this way throughout
        # player.py, e.g. _resolve_playlist's own CUE-duration lookup a few
        # lines below). _restore_position (app.py) still runs afterward and
        # re-applies the identical state — harmless and idempotent, kept as
        # the sole authority for _eof_event_written/_logical_pos so this
        # duplication stays minimal and single-purpose (only _eof, only to
        # win the race for the one consumer — the chapter walk — that a late
        # _restore_position arrival cannot protect).
        if self.db is not None:
            try:
                pre_book = self.db.get_book(path)
            except Exception:
                pre_book = None
            if pre_book and pre_book.duration and pre_book.progress is not None:
                if (pre_book.duration - pre_book.progress < 2.0
                        and not self.place_out_of_reach(pre_book, loaded=False)):
                    self._eof = True
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                self._playlist_resolved.disconnect(self._on_playlist_resolved)
            except RuntimeError:
                pass
        self._playlist_resolved.connect(self._on_playlist_resolved)

        player = self

        class _ResolveWorker(QRunnable):
            def run(self):
                # Defensive: path can vanish between the caller's existence check and
                # this worker actually running (race window). Without this catch, any
                # OSError from Path(path).iterdir() propagates out of QRunnable.run(),
                # is swallowed by Qt's thread pool, and _playlist_resolved never fires —
                # the load dies silently and playback continues on whatever was already
                # loaded. Catch broadly: the goal is "don't die silently on the thread,"
                # not "handle specific error types differently."
                try:
                    play_target, chapters_file = player._resolve_playlist(path)
                except Exception as e:
                    print(f"[load_book] _resolve_playlist failed for {path!r}: {e!r}")
                    return
                player._playlist_resolved.emit(play_target, chapters_file or "")

        # Reset virtual timeline state for new book
        self._virtual_timeline = None
        self._file_offset = 0.0
        self._book_duration = None
        self._chapter_list = None
        self._is_embedded_m4b = False
        self._current_vt_index = 0
        self._pending_local_pos = None
        self._vt_restore_pending = None
        self._vt_file_loaded_awaiting_restore = False
        self._is_vt_file_switch = False
        self._last_vt_chapter = -1
        self._last_nonvt_chapter = -1
        self._play_target = None
        self._mp3_seek_reload_pending = False
        self._reload_then = None
        self._mp3_seek_visual_lock = False
        # Clear cached mpv state so stale values from previous book can't leak
        # into saves before the new book's file is loaded.
        self._cached_time_pos = None
        self._cached_duration = None
        self._seek_target = None
        self._failed_seek_target = None
        self._vt_failed_at = self._seek_from = None
        self._logical_pos = None          # new book — getter falls back to raw until first seek/sample
        self._last_raw_global = None
        self._just_settled = False
        self._post_settle_target = None
        self._post_settle_deadline = self._landed = None

        self._seek_state_trace("load_book_after_state_reset")

        QThreadPool.globalInstance().start(_ResolveWorker())

    def swap_book_paths(self, old_folder, new_folder):
        """The loaded book's folder moved (the scanner relinked it): rewrite the paths this
        player will open LATER — _play_target (reopened by an MP3 stop-and-load long seek),
        every VT file, and a still-gated _held_play. Nothing is reloaded and no seek state
        is touched: playback continues on mpv's open file handle, which a same-filesystem
        move keeps valid, and the next file open reads the new path. Without this a VT
        cross-file seek would find its file missing and unload the book
        (review/Spec_261118_book_identity.md section 4.1). Returns how many paths changed."""
        from .library.relink import swap_prefix
        changed = 0

        def swap(p):
            nonlocal changed
            q = swap_prefix(p, old_folder, new_folder)
            if q != p:
                changed += 1
            return q

        if self._play_target:
            self._play_target = swap(self._play_target)
        if self._virtual_timeline:
            for entry in self._virtual_timeline:
                entry['file_path'] = swap(entry['file_path'])
        if self._held_play:
            target, chapters_file = self._held_play
            self._held_play = (swap(target), swap(chapters_file) if chapters_file else chapters_file)
        return changed

    def _on_playlist_resolved(self, play_target, chapters_file):
        self._play_target = play_target
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            try:
                self._playlist_resolved.disconnect(self._on_playlist_resolved)
            except RuntimeError:
                pass
        # play_target is a directory only when _resolve_playlist found no audio
        # files in the folder — the folder exists but has no playable content.
        # Don't hand this to mpv (it would error as "Unrecognized file format");
        # emit load_failed directly so the app can soft-delete the book.
        if os.path.isdir(play_target):
            self.load_failed.emit("no audio files in folder")
            return
        logger.debug(f"[BOOKSWITCH-TRACE] _on_playlist_resolved: play_target={play_target!r} "
                     f"_play_gated={self._play_gated} _virtual_timeline_set={self._virtual_timeline is not None}")
        if not self._play_gated:
            # Gate already lifted before resolve finished — play immediately.
            self.instance.chapters_file = chapters_file or None
            if self._virtual_timeline is not None:
                # VT book: fire book_ready now (Qt thread, VT data ready)
                logger.debug("[BOOKSWITCH-TRACE] _on_playlist_resolved: emitting book_ready (ungated branch)")
                self.book_ready.emit()
            self._start_book(play_target)
        else:
            logger.debug("[BOOKSWITCH-TRACE] _on_playlist_resolved: gated, stashing _held_play")
            self._held_play = (play_target, chapters_file)

    def _start_book(self, path):
        """Open a newly loaded book, on the real output only if there is one. No answer yet
        counts as none: opening one that isn't there froze the window for 1.5 s (2026-12-30).
        If there is one after all, AudioRecovery goes back to it. Without pactl it can't be
        checked, and the book opens on the real one as it always did."""
        result = self._output_check.wait(_OUTPUT_ANSWER_S) if self._output_check else None
        if result in (None, audio_output.NO_OUTPUT):
            logger.warning(f"[AUDIO-RECOVERY] loading on the silent output: check={result}")
            self.go_silent()
        elif self._silent:
            self.watch_output_open()
            self._set_mpv('ao', 'pulse')
            self._silent = False
            if not self._start_paused and self._held_place is None:
                self._set_mpv('pause', False)
        self.load_undecided = False
        self._play_file(path)
        if self._start_paused or self._silent:
            self._set_mpv('pause', True)

    def _play_file(self, path):
        """instance.play(), which raises on a name that isn't valid UTF-8.

        Watched: a book in another sample rate or channel count makes mpv open its output
        again, and while there is no output that blocked the window for 30 s (2026-12-29)."""
        self.watch_output_open()
        target = _mpv_path(path)
        if isinstance(target, bytes):
            self.instance.command('loadfile', target)
        else:
            self.instance.play(target)

    def ungate_play(self):
        """Call after panel animation finishes (or immediately for non-library loads)."""
        logger.debug(f"[BOOKSWITCH-TRACE] ungate_play: entry _held_play_is_none={self._held_play is None}")
        self._play_gated = False
        if self._held_play is None:
            return
        play_target, chapters_file = self._held_play
        self._held_play = None
        self.instance.chapters_file = chapters_file or None
        if self._virtual_timeline is not None:
            # VT book: fire book_ready now (Qt thread, VT data ready)
            logger.debug("[BOOKSWITCH-TRACE] ungate_play: emitting book_ready (held-play branch)")
            self.book_ready.emit()
        self._start_book(play_target)

    def _on_chapter_change(self, name, value):
        # For non-VT non-CUE (embedded M4B), _on_time_pos_change handles chapter
        # tracking via position walk. The native mpv chapter property update is async
        # and races with _on_time_pos_change — it fires after _is_seeking is already
        # cleared, so the _is_seeking guard here can't protect against the stale value.
        # Suppressing it entirely avoids the snap-back on chapter navigation.
        return
    def _on_file_loaded(self, event):
        try:
            loaded = self.instance.path or ""
        except Exception:
            loaded = ""
        self._seek_state_trace(f"_on_file_loaded_ENTRY(loaded={os.path.basename(loaded)!r})")
        self._vt_failed_at = None
        with self._reopen_lock:
            if self._reopening:                  # before it: a skip is held until then
                self._is_vt_file_switch = False
            reopened, self._reopening = self._reopening, False
            reopen_pos, self._reopen_pos = self._reopen_pos, None
        if reopened:
            self._was_loaded = self._file_open = True
            if reopen_pos is not None:
                # May move on to another file of the book. time_pos is already there; mpv isn't.
                self.seek_async(reopen_pos, moved_from=self._file_offset or 0.0)
            if self._virtual_timeline is not None:
                self._vt_file_loaded_awaiting_restore = False
                self.file_switched.emit()
            return                               # not a load: no book_ready
        if self._mp3_seek_reload_pending:
            with self._restore_lock:             # one hold, up to and including the seek: below
                self._mp3_seek_reload_pending = False
                then, self._reload_then = self._reload_then, None
                if then is not None:
                    # Undo, say, right after the long seek. All set again: a late sample of the
                    # place left, which Undo asks for, can have settled it already.
                    self._is_seeking = True
                    self._seek_target = self._sought = self._logical_pos = then
                    self.instance.command_async('seek', then - (self._file_offset or 0.0),
                                                'absolute+exact')
                else:
                    self._is_seeking = False
                    # Adopt the logical target: this reload path returns early and NEVER reaches
                    # the _on_time_pos_change settle, so _logical_pos must be adopted here or it
                    # stays stale at the pre-seek value. Read _seek_target into a local FIRST so
                    # this does not depend on line ordering vs. the clear below.
                    _reload_target = self._seek_target
                    self._seek_target = None
                    if _reload_target is not None:
                        self._logical_pos = _reload_target
                        self._just_settled = True   # skip the first post-reload sample
            self._seek_state_trace(f"_on_file_loaded_mp3_reload(then={then!r})")
            playing = self._mp3_seek_was_playing
            self.instance.pause = self._silent or not playing
            if self._mp3_seek_was_playing != playing:    # Play or Pause came in between
                self.instance.pause = self._silent or playing
            self._mp3_seek_visual_lock = False
            if not self._reload_gave_way(loaded):
                return
        if self._virtual_timeline is not None:
            self._check_loaded_file(loaded)
        # One hold, up to and including the seek: a skip on the main thread either comes before,
        # and is the place taken here, or after, when the file counts as open and mpv gets its
        # seek after this one. In between it would be lost.
        with self._restore_lock:
            pending, self._pending_local_pos = self._pending_local_pos, None
            self._is_vt_file_switch = False
            if pending is not None:
                # Set with the target below, since only a running seek settles. It can have ended
                # early: the file before failed (_on_end_file), or a late sample of it, read with
                # this file's offset, was within 1 s of the target.
                self._is_seeking = True
                # Defensive EOF guard: mpv hangs silently if seeked within ~2s of a
                # file's duration. `pending` is a local offset into the just-switched
                # VT file; a cross-file seek normally lands near that file's start so
                # this is not hit in practice, but the guard keeps the path safe if
                # future VT logic ever lets the target land near EOF. Mirrors the
                # same-file branch in seek_async. On skip, clear seek state so the
                # slider isn't left waiting on a seek that never issues.
                target_file = (self._virtual_timeline[self._current_vt_index]
                               if self._virtual_timeline is not None else None)
                self._seek_state_trace(
                    f"_on_file_loaded_pending_local_pos_STAGE(pending={pending!r} "
                    f"target_file_dur={target_file['duration'] if target_file else None!r} "
                    f"near_eof_abandon={bool(target_file is not None and target_file['duration'] - pending < 2.0)})"
                )
                if target_file is not None and target_file['duration'] - pending < 2.0:
                    self._is_seeking = False
                    self._seek_target = None
                    self._seek_state_trace("_on_file_loaded_nearEOF_ABANDON_CLEARED_is_seeking")
                    # Cross-file seek abandoned (target within 2s of the file's EOF): no seek
                    # issues. Reset _logical_pos so the getter falls back to the raw path for the
                    # freshly-loaded file rather than reporting a stale pre-switch logical value.
                    # This is a DIFFERENT lifecycle moment from load_book's reset (that's book
                    # selection; this is mid-VT-playback abandon) — see watch item in the plan.
                    self._logical_pos = None
                    self._last_raw_global = None
                    self._just_settled = False
                else:
                    # _seek_target must be GLOBAL: the settle in _on_time_pos_change compares
                    # abs((value + _file_offset) - _seek_target) < 1.0. Storing the LOCAL
                    # `pending` here (the previous behaviour) made that distance ~the file's
                    # cumulative_start, so a cross-file seek NEVER settled and is_seeking stuck
                    # True forever → permanent chapter-UI freeze (captured 2026-06-15, VT books).
                    # The mpv command stays LOCAL (`pending`); only the logical target is global.
                    # Use the timeline entry (self-consistent with _current_vt_index) not the bare
                    # _file_offset field, so it can't drift if that field is ever stale.
                    target_offset = target_file['cumulative_start'] if target_file is not None else (self._file_offset or 0)
                    self._seek_target = pending + target_offset
                    self._logical_pos = pending + target_offset  # GLOBAL, same as _seek_target
                    self._seek_state_trace("_on_file_loaded_ISSUING_crossfile_seek")
                    self.instance.command_async('seek', pending, 'absolute+exact')
        self._file_open = self._was_loaded = True
        if self._real_output_open:
            self.output_was_open = True      # kept from the last file: no change to observe
        if self._virtual_timeline is not None:
            # VT restore-on-load race fix: mpv has now actually loaded this file (this method
            # only runs off mpv's own file-loaded event), so it's safe to issue a deferred
            # restore-seek here — unlike when _restore_position originally requested it, back
            # when book_ready fired (pre-play(), see the book_ready invariant in CLAUDE.md).
            # Only ever non-None on the very first file-load after a fresh load_book/
            # defer_vt_restore call; cleared immediately by seek_async, so later natural
            # file-advances see None and this is a no-op for them — no extra "is this the
            # first file" guard needed.
            with self._restore_lock:
                pending_target, self._vt_restore_pending = self._vt_restore_pending, None
                self._vt_file_loaded_awaiting_restore = pending_target is None
            if pending_target is not None:
                logger.debug(f"[VT-RESTORE-CONSUME] consuming deferred restore target={pending_target}")
                self._seek_state_trace(f"_on_file_loaded_VT_restore_CONSUMING(target={pending_target!r})")
                self.seek_async(pending_target)
                self._seek_from = pending_target     # not the 0:00 the first file opened at
                self._seek_state_trace("_on_file_loaded_VT_restore_after_seek_async")
            else:
                # Bug 2 fix (2026-07-16): the restore hasn't been requested yet for this
                # file-load (under main-thread contention, _restore_position can run AFTER
                # this method, not before it — see NOTES.md). Mark it owed instead of
                # concluding "nothing to do": defer_vt_restore checks this flag and issues
                # the seek itself if it arrives late, since this branch won't run again for
                # this file-load to consume a _vt_restore_pending stashed after the fact.
                logger.debug("[BOOKSWITCH-TRACE] _on_file_loaded: VT branch, "
                             "_vt_restore_pending is None — marking awaiting_restore, no seek issued yet")
                self._seek_state_trace("_on_file_loaded_VT_MARKED_awaiting_restore")
            # file_switched is a QueuedConnection to app._on_vt_file_switched — that slot runs
            # on a LATER event-loop turn, reading whatever _seek_target is by then, not now.
            self._seek_state_trace("_on_file_loaded_EMITTING_file_switched(queued->_on_vt_file_switched)")
            self.file_switched.emit()
        else:
            self.book_ready.emit()

    def _reload_gave_way(self, loaded):
        """The file that opened isn't the one a long seek loaded again: a seek into another file
        came before that was done. Without this its place was never taken, and the book counted as
        still opening a file."""
        return (self._is_vt_file_switch
                and loaded == self._virtual_timeline[self._current_vt_index]['file_path'])

    def _check_loaded_file(self, loaded):
        """Tripwire: a seek into another file assumes _current_vt_index is the file mpv just loaded
        (true while VT loads are serialized — verified 2026-06-15). If that ever stops holding,
        fail loudly here rather than silently freeze."""
        path = self._virtual_timeline[self._current_vt_index]['file_path']
        if (self._pending_local_pos is not None and loaded
                and os.path.basename(loaded) != os.path.basename(path)):
            print(f"[VT-DESYNC] loaded={os.path.basename(loaded)} != "
                  f"target_idx={self._current_vt_index} "
                  f"path={os.path.basename(path)} — VT load no longer serialized!", flush=True)

    def _on_end_file(self, event):
        data = event.data  # MpvEventEndFile struct with integer reason field
        reason_int = data.reason if data else -1
        # MpvEventEndFile constants: EOF=0, RESTARTED=1, ABORTED=2, QUIT=3, ERROR=4, REDIRECT=5
        if reason_int == 4:  # ERROR
            error_str = event.as_dict().get('file_error', b'').decode('utf-8', errors='replace')
            detail = error_str if error_str else 'unknown error'
            self._file_open = False
            self._reopening = False
            if detail == self.AUDIO_OUTPUT_FAILED:
                self._output_dropped = True
            vt_failed = (self._virtual_timeline is not None
                         and detail != self.AUDIO_OUTPUT_FAILED)
            was_seeking = self._is_seeking and self._seek_target is not None
            if not vt_failed:
                self.load_failed.emit(detail)
            # A seek issued against this file (VT cross-file `instance.play(...)`, or
            # `_advance_or_finish`'s next-file play) never gets a file-loaded event on
            # ERROR, so _on_time_pos_change's settle branch never runs and any pending
            # seek state would otherwise strand `is_seeking=True` forever — a permanent
            # freeze with no recovery, now that _on_vt_file_switched's clear is gated on
            # _seek_target is None (see NOTES.md "_on_file_loaded's general... race",
            # 2026-07-13). Same fields/shape as the near-EOF seek-abandon reset in
            # _on_file_loaded (~568-577), guarded here explicitly by `_is_seeking`: that
            # original reset has no such guard because it lives inside
            # `if self._pending_local_pos is not None:`, which only a genuinely-in-flight
            # cross-file seek ever sets — the guard is implicit in the caller there. This
            # method has no equivalent surrounding guarantee (it's reached from ANY
            # file-load failure, including a natural EOF-advance's play() failing with
            # nothing pending), so the check is made explicit here instead of assumed.
            if self._is_seeking:
                self._is_seeking = False
                self._failed_seek_target = self._seek_target
                self._seek_target = None
                self._logical_pos = None
                self._last_raw_global = None
                self._just_settled = False
                self._seek_state_trace("_on_end_file_ERROR_CLEARED_is_seeking")
            if vt_failed:
                self._file_failed(detail, was_seeking)
        if reason_int == 0:
            self._advance_or_finish()

    def _file_failed(self, detail, was_seeking):
        """A file of a multi-file book didn't open. The believed position is where the book was: at
        this file's start if it played up to it, or where the seek into it began. Before, it was
        this file's start plus the last sample of the file before (a file too far), or None.
        Set before load_failed, which the window handles by reading it."""
        start = self._virtual_timeline[self._current_vt_index]['cumulative_start']
        self._logical_pos = (self._seek_from if was_seeking and self._seek_from is not None
                             else start)
        self._last_raw_global = None
        self._just_settled = False
        self._is_vt_file_switch = False
        self._vt_failed_at = start
        # Samples between the change of file and its failure read a file too far, and may have
        # named that chapter.
        self._last_vt_chapter = -1
        for i, chap in enumerate(self._chapter_list or []):
            if chap.get('time', 0) <= self._logical_pos + _CHAPTER_WALK_TOLERANCE:
                self._last_vt_chapter = i
        if self._last_vt_chapter >= 0:
            self.chapter_changed.emit(self._last_vt_chapter)
        if self._was_loaded:
            self.load_failed.emit(detail)
        else:
            self._first_file_failed.emit(detail)

    def _on_first_file_failed(self, detail):
        """A multi-file book always opens its first file, then goes to the saved position. If that
        is in another file, this damaged one isn't needed: go there. Else the book is stopped at
        the saved position. On the main thread, after the restore has asked for that position
        (book_ready was queued before the file was opened)."""
        with self._restore_lock:
            pos, self._vt_restore_pending = self._vt_restore_pending, None
        if self._vt_failed_at is None:
            return                               # another file or book has opened since
        if pos is not None:
            # A file that is gone is for the window: the book may have moved, or its drive be off.
            there = os.path.exists(self._virtual_timeline[self._current_vt_index]['file_path'])
            index = self._resolve_vt_index(self._vt_keep_off_file_ends(pos))
            if there and index != self._current_vt_index:
                logger.warning(f"[VT-FAILED] the first file doesn't open ({detail}); going on "
                               f"to the saved position {pos:.2f}")
                self.seek_async(pos)
                self._seek_from = pos
                return
            self._logical_pos = pos
        self.load_failed.emit(detail)

    def _chapter_nav_pos(self):
        """Where Next and Previous count from in a multi-file book: the position, or the file
        that didn't open. The position stays before that file, so counting from there would
        try the same file again and never get past it."""
        return self.time_pos or 0 if self._vt_failed_at is None else self._vt_failed_at

    def extract_cover(self, file_path):
        """Extracts cover art from file tags."""
        if not mutagen:
            return QPixmap()

        pixmap = QPixmap()
        # Handle the "Folder = Book" logic
        target_file = file_path
        if os.path.isdir(file_path):
            audio_exts = {'.m4b', '.mp3', '.flac', '.m4a'}
            files = sorted([f for f in os.listdir(file_path) if os.path.splitext(f)[1].lower() in audio_exts and not is_hidden_name(f)])
            if not files: return pixmap
            target_file = os.path.join(file_path, files[0])

        try:
            audio = mutagen.File(target_file)
            if audio is None:
                return pixmap
            if audio and audio.tags:
                if 'covr' in audio.tags:
                    data = audio.tags['covr'][0]
                    pixmap.loadFromData(data)
                else:
                    for key in audio.tags.keys():
                        if key.startswith('APIC'):
                            pixmap.loadFromData(audio.tags[key].data)
                            break
        except Exception as e:
            print(f"Metadata extraction error: {e}")
        return pixmap
    
    @property
    def is_initialized(self): return bool(self.instance)

    # Playback Control Proxies
    @property
    def pause(self): return self._cached_pause
    @pause.setter
    def pause(self, value): 
        if self.instance:
            if self._silent and not value:
                logger.warning("[AUDIO-RECOVERY] stays paused: there is no sound output")
                return
            if self._held_place is not None and not value:
                return                           # mpv stands elsewhere: Play opens the file again
            # A long seek's reload puts this back when it is done, on mpv's thread: it must be what
            # was asked for last, not what was true before the seek (a right click seeks, then
            # plays). Set before mpv's own: _on_file_loaded looks again after it has written.
            self._mp3_seek_was_playing = not value
            self._set_mpv('pause', value)
            if self._output_watch is not None and not self._output_watch.answering:
                # mpv's own report will come late, and Play/Pause must still toggle. Only
                # then: the app takes this for what mpv really does, and a value set early
                # during an ordinary load made a reloaded MP3 stay paused.
                self._cached_pause = value

    @property
    def time_pos(self):
        # _logical_pos (drift fix) is the app's believed position, decoupled from mpv's raw
        # per-seek landing residual — it is ALWAYS GLOBAL (no _file_offset add). When set, it
        # is authoritative; the raw fallback below only runs before the first sample/seek of a
        # book (when _logical_pos is None). See _on_time_pos_change / SEEK_DRIFT_MEASUREMENTS.md.
        if self._logical_pos is not None:
            return self._logical_pos
        if self._cached_time_pos is None:
            return None
        if self._virtual_timeline is not None:
            return self._file_offset + self._cached_time_pos
        return self._cached_time_pos
    @time_pos.setter
    def time_pos(self, value):
        if self.instance:
            self.instance.time_pos = value
            self._eof = False

    def _vt_keep_off_file_ends(self, pos: float) -> float:
        """A multi-file seek never lands in a file's last 2 s, where mpv hangs and the
        near-EOF guards drop the seek: opening at 119 in files of 60, 60 and 30 s played
        02.mp3 from its start (Pryme, 2026-12-23; mpv 0.37 and 0.42). Forward, it goes to the
        next file's start plus _NEXT_FILE_MARGIN_S, which playback would reach within 2 s
        anyway. Backward (a target before the believed position), it goes just before that
        zone instead: sent to the next file, a rewind from just after a file's start would
        land back where it came from, and repeated rewinds could never leave that file.
        The last file keeps today's behaviour (the guards refuse the seek)."""
        vt = self._virtual_timeline
        current = self.time_pos
        backward = current is not None and pos < current
        for _ in range(len(vt)):
            i = self._resolve_vt_index(pos)
            f = vt[i]
            if f['duration'] - (pos - f['cumulative_start']) >= 2.0 or i + 1 >= len(vt):
                return pos
            if backward:
                moved = f['cumulative_start'] + max(0.0, f['duration'] - 2.0 - _NEXT_FILE_MARGIN_S)
            else:
                moved = vt[i + 1]['cumulative_start'] + _NEXT_FILE_MARGIN_S
            logger.warning(f"[VT-FILE-END] seek {pos:.2f} is within 2 s of file {i}'s end; "
                           f"{'back' if backward else 'forward'} to {moved:.2f}")
            if backward:
                return moved
            pos = moved
        return pos

    def _resolve_vt_index(self, global_pos: float) -> int:
        for i in range(len(self._virtual_timeline) - 1, -1, -1):
            if global_pos >= self._virtual_timeline[i]['cumulative_start']:
                return i
        return 0

    def _mp3_stop_and_load(self, target_pos: float, file_path: str | None = None, local_pos: float | None = None) -> None:
        """Reload MP3 at target_pos to avoid VBR stream-scan latency on long seeks.

        For single-file books, file_path/local_pos are None and target_pos is global == local.
        For VT same-file seeks, file_path is the VT file and local_pos is the offset within it;
        _cached_time_pos is set to local_pos so time_pos getter (_file_offset + _cached_time_pos)
        returns the correct global position without double-counting the offset.
        """
        was_playing = not self._cached_pause
        self._reload_then = None
        self._mp3_seek_reload_pending = True
        self._mp3_seek_was_playing = was_playing
        self._eof = False
        self._is_seeking = True
        self._seek_target = self._sought = target_pos
        self._logical_pos = target_pos    # GLOBAL, same as _seek_target (independent of _cached_time_pos)
        self._cached_time_pos = local_pos if local_pos is not None else target_pos
        self._mp3_seek_visual_lock = True
        load_path = file_path if file_path is not None else self._play_target
        start_pos = local_pos if local_pos is not None else target_pos
        self.instance.pause = True
        args = [_mpv_path(load_path), 'replace']
        if self.instance.mpv_version_tuple >= (0, 38, 0):
            args.append('0')    # the index argument; before 0.38 the options come third
        args.append(f'start={start_pos}')
        try:
            self.instance.command('loadfile', *args)
        except Exception as e:
            # mpv refused the command, so the file is still loaded and no file-loaded or
            # end-file event will come to clear the state above: undo the reload's part of it
            # and seek in place (slower on a long VBR file). is_seeking and _seek_target stay:
            # they are this seek's, and its settle clears them.
            logger.warning(f"[MP3-RELOAD] loadfile refused ({e!r}); seeking in place")
            self._mp3_seek_reload_pending = False
            self._mp3_seek_visual_lock = False
            self.instance.command_async('seek', start_pos, 'absolute+exact')
            self.instance.pause = self._silent or not was_playing

    def defer_vt_restore(self, pos: float) -> None:
        """Stash a VT restore-on-load target to be issued later by _on_file_loaded's VT
        branch, once mpv has actually loaded the book's first file. Fixes the race where
        _restore_position's seek_async call (triggered by book_ready, which fires BEFORE
        instance.play() for VT books) could reach mpv before the file was loaded, and be
        silently dropped. Deliberately does nothing else in the stash branch: no is_seeking,
        no _seek_target, no _logical_pos — those are set only when seek_async eventually
        runs, same as any other seek, so no new state combination is introduced. See
        CLAUDE.md's VT+Undo fragile-zone rule and NOTES.md for the full reasoning.

        Order-independent handoff (2026-07-16, Bug 2 fix): the ORIGINAL assumption here was
        that this method always runs BEFORE _on_file_loaded's VT branch for the same
        file-load. Under main-thread contention that can be false — _on_file_loaded can fire
        first, find _vt_restore_pending still None, and mark
        _vt_file_loaded_awaiting_restore instead of issuing a seek (see that branch's
        comment). If that flag is set when THIS call runs, it means the consumer already
        ran and won't run again for this file-load — so issue the seek directly here instead
        of stashing for a consumer that will never come. See NOTES.md 2026-07-16.
        """
        with self._restore_lock:
            file_loaded = self._vt_file_loaded_awaiting_restore
            self._vt_file_loaded_awaiting_restore = False
            if not file_loaded:
                self._vt_restore_pending = pos
        if file_loaded:
            logger.debug(f"[VT-RESTORE-CONSUME] defer_vt_restore: file already loaded and "
                         f"awaiting restore, issuing seek directly target={pos}")
            self._seek_state_trace(f"defer_vt_restore_LATE_issuing_seek(pos={pos!r})")
            self.seek_async(pos)
            self._seek_from = pos
            self._seek_state_trace("defer_vt_restore_LATE_after_seek_async")
            return
        logger.debug(f"[BOOKSWITCH-TRACE] defer_vt_restore: setting _vt_restore_pending={pos}")
        self._seek_state_trace(f"defer_vt_restore_SET_pending(pos={pos!r})")

    def place_out_of_reach(self, book, loaded=True):
        """Does the book's saved place lie past what can be read of it (Pryme, 2026-12-31)? A seek
        there is refused, and the book would open at 0:00, which the next save writes over it.
        Two ways:
        - the file reads as shorter than stored, and ends before the place, or less than 2 s
          after it. It was cut, and the scan hasn't accepted that yet;
        - the place is past the end of everything: a cut the scan has accepted, or a file whose
          length reads as too short. A finished book stands at its end, which can read as
          past it: that one is only held if its files are known to have got shorter.
        ``loaded`` False: asked before the player has anything of this book."""
        pos, stored = book.progress or 0.0, book.duration or 0.0
        if pos <= 0 or not stored:
            return False
        reads = stored
        if loaded:
            reads = (self._book_duration if self._virtual_timeline is not None
                     else self._cached_duration) or stored
        past = pos - max(reads, stored)
        if past > 0.05:
            kept = self.config.get_kept_position(book.id)
            if kept is not None and abs(kept["end"] - stored) < _OUT_OF_REACH_S:
                return True                      # the scan put it aside, and it is still short
            if past > _OUT_OF_REACH_S:
                return not self.db.is_book_finished(book.id)
        return (stored - reads > _OUT_OF_REACH_S and reads - pos < 2.0
                and stored - pos >= 2.0)                 # else it stood at its end already

    @property
    def held_place(self):
        return self._held_place

    def hold_place(self, pos, length):
        """Stand at ``pos``, which the book's files don't reach, paused. mpv stays where the file
        opened. ``length``: what the bars count from."""
        logger.warning(f"[OUT-OF-REACH] the saved place {pos:.2f} is past what can be read "
                       f"({self._cached_duration}); held")
        self._held_place = (pos, max(length or 0.0, pos))
        self._eof = False
        self._stand(pos)

    def _stand(self, pos):
        """The position is ``pos``, with mpv paused somewhere else. A seek still on its way (a
        reload, or another file being opened) ends there without moving the position or
        playing."""
        self._mp3_seek_was_playing = False
        self._pending_local_pos = None
        self._is_seeking = self._just_settled = False
        self._seek_target = self._last_raw_global = self._sought = None
        self._logical_pos = pos
        if self.instance:
            self._set_mpv('pause', True)

    def can_reach(self, pos):
        """False for a seek that would leave a held place for one that can't be read either."""
        return self._held_place is None or self._reaches(pos)

    def _reaches(self, pos):
        """Can the end of what is read of this book take a seek to ``pos``? mpv hangs in a file's
        last 2 s."""
        length = (self._book_duration if self._virtual_timeline is not None
                  else self._cached_duration)
        return bool(length) and length - pos >= 2.0

    def _abandon_seek_missing_file(self) -> None:
        """A VT cross-file seek targeted a file that no longer exists on disk. The
        caller has already set is_seeking/_seek_target/_logical_pos for a seek that
        will now never be issued and can never settle — reset the same fields
        _on_end_file's ERROR-path reset uses for the same underlying reason (a seek
        that will never settle), then report it via load_failed so the app layer can
        mark the book missing, matching _on_end_file's ERROR-path precedent
        (player.py ~625-627). See NOTES.md "VT missing-file exception strands seek
        state" (2026-07-14).
        """
        self._is_seeking = False
        self._failed_seek_target = self._seek_target
        self._seek_target = None
        self._logical_pos = None
        self._last_raw_global = None
        self._just_settled = False
        self._seek_state_trace("_abandon_seek_missing_file_CLEARED_is_seeking")
        self.load_failed.emit("File missing.")

    def _begin_opening(self, index, local_pos, target=None):
        """mpv is about to be told to open this file of the book, for a seek to ``target`` (at
        ``local_pos`` in the file) or, without one, because the file before it ended. In one hold
        of the lock: _on_file_loaded, on mpv's thread, must not see half of it."""
        with self._restore_lock:
            if target is not None:
                self._eof = False
                self._is_seeking = True
                self._seek_target = self._sought = self._logical_pos = target    # GLOBAL
            self._pending_local_pos = local_pos
            self._reload_then = None             # a later seek, into another file
            self._current_vt_index = index
            self._file_offset = self._virtual_timeline[index]['cumulative_start']
            self._is_vt_file_switch = True

    def seek_async(self, pos: float, moved_from: float | None = None) -> None:
        """Non-blocking seek. For virtual timeline books, resolves file and local offset.
        How far it goes decides whether a big MP3 is loaded again. That is counted from the place
        shown, or from ``moved_from``. Not from mpv's own position: it is counted within the
        file, lags behind held skips, and stands elsewhere at a cut or a held place."""
        if not self.instance:
            return
        self.user_seek_pending = True
        if moved_from is None:
            moved_from = self.time_pos or 0.0
        self.restore_unchecked = None            # a later seek counts, not the restore
        if self._seeks_held and self._hold_seek(pos):
            return                               # no file: a seek could never settle
        if self._held_place is not None:
            if not self.can_reach(pos):
                self._is_seeking, self._seek_target = False, None    # _hold_seek's, if any
                self._logical_pos = self._held_place[0]
                return
            self._left_place, self._held_place = self._held_place, None
        if self._eof:
            self._left_end = self.time_pos
        if self._silent:
            logger.warning(f"[AUDIO-RECOVERY] seek to {pos:.2f} on the silent output")
        # Any real seek supersedes a still-pending VT restore-on-load target — last write
        # wins, with no extra coordination flag. Covers a manual seek (chapter click, undo,
        # slider drag) arriving during the brief window before _on_file_loaded's VT branch
        # would otherwise have issued the deferred restore. Placed after the instance guard
        # above: if there's no mpv instance, this call is a complete no-op, so there's nothing
        # to supersede and _vt_restore_pending should be left untouched.
        if self._vt_restore_pending is not None:
            logger.debug(f"[BOOKSWITCH-TRACE] seek_async: CLOBBERING pending restore target="
                         f"{self._vt_restore_pending} with new seek pos={pos} (last-write-wins)")
        self._vt_restore_pending = None
        current_pos = self._cached_time_pos or 0.0
        direction = 'forward' if pos >= current_pos else 'back'
        logger.debug(
            f"seek_async: entry target={pos} current={current_pos} direction={direction} "
            f"paused={self._cached_pause}"
        )
        # Floor the target. _EMBEDDED_CHAPTER_SEEK_OFFSET is negative, so a nav to
        # chapter 0 (nominal ~0.0) would otherwise produce a negative absolute seek;
        # mpv treats a negative/zero absolute seek as undefined and can land at EOF
        # (observed: "previous chapter" near book start jumping to 100%/finished).
        # A small positive floor keeps the seek inside the file at the very start.
        if pos < 0.05:
            pos = 0.05
        if self._virtual_timeline is not None:
            if self._seek_target is None:
                self._seek_from = self.time_pos
            pos = self._vt_keep_off_file_ends(pos)
            if self.seek_fell_short:
                # Leaving a cut end. mpv may not have reported its stop there: right after a
                # reload that pause and the reload's own can arrive as one.
                self.stopped_short = (self._current_vt_index, self._sought)
            target_idx = self._resolve_vt_index(pos)
            target_file = self._virtual_timeline[target_idx]
            local_pos = pos - target_file['cumulative_start']
            self._seek_state_trace(
                f"seek_async_VT_entry(target_idx={target_idx} current_idx={self._current_vt_index} "
                f"same_file={target_idx == self._current_vt_index} local_pos={local_pos!r})"
            )
            # A file that didn't open isn't there to seek in: open it, as for a change of file.
            if target_idx == self._current_vt_index and self._vt_failed_at is None:
                if local_pos >= target_file['duration']:
                    return  # past end — no state mutation, let natural EOF handle it
                if target_file['duration'] - local_pos < 2.0:
                    # Checked BEFORE the is_seeking/_seek_target assignment below, not
                    # after — this used to sit after that assignment, so a scrub landing
                    # inside this file's own last ~2s left is_seeking stranded True with
                    # _seek_target pinned at the never-issued target (no real mpv seek
                    # ever went out to settle from), freezing the chapter/total-time
                    # labels and the chapter slider until the NEXT seek_async call
                    # happened to overwrite the stuck state. Live report, 2026-09-21:
                    # "If the scrub duration is longer than the remaining time, it
                    # freezes the remaining chapter time, remaining total time and the
                    # chapter slider on click to skip or mouse wheel scroll until I
                    # click again." Same class of bug as _restore_position's near-EOF
                    # fix (app.py) — same file, self-inflicted rather than caused by an
                    # external caller. Matches the non-VT branch's already-correct shape
                    # (its own near-EOF guard, below, runs before its own assignment).
                    #
                    # Regression found the SAME day this guard shipped (live report,
                    # 2026-09-21): "Mouse wheel scroll forward doesn't always tide over
                    # to the next chapter, but act as no-op in the same chapter when it
                    # near the end. VT only." Cause: the chapter-slider wheel handler
                    # (app.py wheelEvent) deliberately computes new_pos = min(current_pos
                    # + skip, chap_end) — landing EXACTLY on the next chapter's start
                    # boundary rather than overshooting past it. When that boundary sits
                    # near (but not past — see the >= guard above) THIS file's own end
                    # (a chapter boundary that is NOT also a file boundary — VT chapters
                    # and files are not 1:1), this guard turned a legitimate "advance
                    # into the next file" request into a silent no-op, because a plain
                    # early return here has no way to express "the target is fine, it
                    # just isn't reachable as a same-file seek." Whereas skipping the
                    # seek at RESTORE time (app.py's _restore_position) is correct — the
                    # book is already sitting at that position, nothing needs to move —
                    # a live wheel-scroll request that resolves to the same file index
                    # only because it's mpv-hang-adjacent genuinely wants to land in the
                    # NEXT file, not go nowhere. Redirect there directly (mirrors the
                    # cross-file branch below) instead of returning, UNLESS this is
                    # already the last file in the timeline — there is no next file to
                    # redirect into, and genuine natural EOF is the correct outcome.
                    if target_idx + 1 < len(self._virtual_timeline):
                        next_file = self._virtual_timeline[target_idx + 1]
                        self._begin_opening(target_idx + 1, 0.0,
                                            next_file['cumulative_start'])
                        self._seek_state_trace(
                            "seek_async_VT_samefile_NEAR_END_redirected_to_next_file"
                        )
                        self.watch_output_open()     # its format may differ: _play_file
                        self.instance.play(next_file['file_path'])
                        return
                    return  # last file in the timeline — genuinely too close to EOF
                with self._restore_lock:
                    self._eof = False
                    self.is_seeking = True
                    self._seek_target = self._sought = pos
                    self._logical_pos = pos    # GLOBAL, same as _seek_target
                    opening = self._is_vt_file_switch and target_idx == self._current_vt_index
                    if opening:                # _on_file_loaded goes there: mpv drops a seek now
                        self._pending_local_pos = local_pos
                    elif self._mp3_seek_reload_pending:      # the same
                        opening, self._reload_then = True, pos
                self._seek_state_trace("seek_async_VT_samefile_SET_is_seeking")
                if opening:
                    return
                if not os.path.exists(target_file['file_path']):
                    self._abandon_seek_missing_file()
                    return
                if (target_file['file_path'].lower().endswith('.mp3')
                        and abs(pos - moved_from) > _MP3_SEEK_THRESHOLD
                        and os.path.getsize(target_file['file_path']) > _VT_MP3_SIZE_THRESHOLD
                        and 2.0 < local_pos < target_file['duration'] - 5.0
                        and not self._mp3_seek_reload_pending):
                    self._mp3_stop_and_load(pos, file_path=target_file['file_path'], local_pos=local_pos)
                    return
                logger.debug(
                    f"seek_async: VT same-file branch local_pos={local_pos} "
                    f"final_seek_target={pos}"
                )
                self.instance.command_async('seek', local_pos, 'absolute+exact')
            else:
                self._begin_opening(target_idx, local_pos, pos)
                logger.debug(
                    f"seek_async: VT cross-file branch target_idx={target_idx} "
                    f"local_pos={local_pos} final_seek_target={pos}"
                )
                self._seek_state_trace("seek_async_VT_crossfile_SET_is_seeking_before_play")
                self.watch_output_open()             # its format may differ: _play_file
                self.instance.play(target_file['file_path'])
                self._seek_state_trace("seek_async_VT_crossfile_after_play")
        else:
            # mpv has no length while it loads the file again.
            dur = self._cached_duration or (self._mp3_seek_reload_pending and self._kept_duration)
            if dur and dur - pos < 2.0:
                # No-op return: this branch never reaches the is_seeking/_seek_target
                # assignment below. A caller MUST NOT pre-set self.is_seeking = True before
                # calling seek_async — this method is the sole owner of setting
                # is_seeking/_seek_target together, and only on a path that actually issues
                # a seek. A caller that pre-sets is_seeking and then hits this early return
                # strands is_seeking at True forever (settle in _on_time_pos_change requires
                # _seek_target is not None to ever clear it) — this exact bug shipped once
                # via app.py's _restore_position (2026-09-19, "Resuming an M4B after
                # unfinishing it freezes the app"), and again SELF-INFLICTED within the VT
                # same-file branch above, which had the identical guard-after-assignment
                # ordering mistake (2026-09-21). See that method's own guard for the fix.
                return  # too close to EOF — let natural EOF handle it
            with self._restore_lock:
                if self._mp3_seek_reload_pending:    # mpv drops a seek now: _on_file_loaded goes there
                    self._eof = False
                    self._is_seeking = True
                    self._seek_target = self._sought = self._logical_pos = self._reload_then = pos
                    return
            if (self._play_target is not None
                    and self._play_target.lower().endswith('.mp3')
                    and abs(pos - moved_from) > _MP3_SEEK_THRESHOLD
                    and not self._mp3_seek_reload_pending):
                self._mp3_stop_and_load(pos)
                return
            # Paused embedded-M4B seeks undershoot by ~0.37s; nudge the mpv command
            # forward to land on target. Logical state below keeps the true pos.
            seek_pos = pos
            undershoot_comp_applied = False
            if self._is_embedded_m4b and self._cached_pause:
                seek_pos = pos + _PAUSED_SEEK_UNDERSHOOT_COMP
                undershoot_comp_applied = True
                dur = self._cached_duration
                if dur and dur - seek_pos < 2.0:
                    seek_pos = pos  # don't push the compensated target into the EOF deadzone
                    undershoot_comp_applied = False
            logger.debug(
                f"seek_async: non-VT branch mpv_command_pos={seek_pos} "
                f"undershoot_comp_applied={undershoot_comp_applied} "
                f"final_seek_target={pos}"
            )
            self.instance.command_async('seek', seek_pos, 'absolute+exact')
            self._eof = False
            self.is_seeking = True
            self._seek_target = pos
            self._logical_pos = pos    # GLOBAL (== local for non-VT); independent of _cached_time_pos below
            self._cached_time_pos = pos
            if self._chapter_list:
                curr = 0
                for i, chap in enumerate(self._chapter_list):
                    if chap.get('time', 0) <= pos + _CHAPTER_WALK_TOLERANCE:
                        curr = i
                logger.debug(
                    f"seek_async: CUE optimistic walk pos={pos} tolerance={_CHAPTER_WALK_TOLERANCE} "
                    f"-> chapter={curr} (prev={self._last_nonvt_chapter})"
                )
                if curr != self._last_nonvt_chapter:
                    self._last_nonvt_chapter = curr
                    self.chapter_changed.emit(curr)

    @property
    def is_seeking(self): return self._is_seeking
    @is_seeking.setter
    def is_seeking(self, val): self._is_seeking = val

    @property
    def mp3_seek_visual_lock(self) -> bool:
        return self._mp3_seek_visual_lock

    @property
    def mp3_seek_reload_pending(self) -> bool:
        return self._mp3_seek_reload_pending

    @property
    def duration(self):
        if self._held_place is not None:
            return self._held_place[1]
        if self._virtual_timeline is not None:
            return self._book_duration
        if not self._cached_duration and self._seeks_held:
            return self._kept_duration
        return self._cached_duration
    @property
    def seekable(self): return bool(self.instance.seekable) if self.instance else False
    @property
    def chapter(self):
        if self._virtual_timeline is not None and self._chapter_list:
            pos = self.time_pos or 0.0
            curr = 0
            for i, chap in enumerate(self._chapter_list):
                if chap.get('time', 0) <= pos:
                    curr = i
            return curr
        return self.instance.chapter if self.instance else None
    @chapter.setter
    def chapter(self, value): 
        if self.instance:
            self.instance.chapter = value
            self._eof = False

    @property
    def chapters(self):
        if self._virtual_timeline is not None:
            return len(self._chapter_list) if self._chapter_list else 0
        return self.instance.chapters if self.instance else 0
    @property
    def chapter_list(self):
        if self._chapter_list is not None:
            return self._chapter_list
        return self.instance.chapter_list if self.instance else []

    def cache_chapter_list(self):
        """Snapshot instance.chapter_list into _chapter_list for embedded M4B books.
        Called once at load from app.py after mpv signals file-loaded (stable point).
        Eliminates the live C-layer read race where _sync_chapter_ui reads transiently
        inconsistent boundary data from the mpv thread during/after a seek."""
        if self._chapter_list is None and self._virtual_timeline is None and self.instance:
            raw = self.instance.chapter_list
            if raw:
                self._chapter_list = list(raw)  # snapshot — detached from mpv's memory
                self._is_embedded_m4b = True

    @property
    def speed(self): return self._cached_speed
    @speed.setter
    def speed(self, value):
        if self.instance:
            self._set_mpv('speed', value)
            self._cached_speed = value

    @property
    def volume(self): return self.instance.volume if self.instance else 100
    @volume.setter
    def volume(self, value):
        self._base_volume = value
        self._update_mpv_volume()

    def set_volume_from_slider(self, value: int):
        """Translates linear slider value (0-100) to logarithmic volume."""
        if value <= 0:
            self._base_volume = 0
        else:
            # Logarithmic scale: makes the lower end of the slider more granular
            self._base_volume = 100 * (math.log10(value) / 2.0)
        self._update_mpv_volume()

    def set_fade_ratio(self, ratio: float):
        """Applies a multiplier to the current volume (e.g., for sleep fade)."""
        self._fade_ratio = max(0.0, min(1.0, ratio))
        self._update_mpv_volume()

    def _update_mpv_volume(self):
        """Internal sync of actual engine volume."""
        if self.instance:
            self._set_mpv('volume', self._base_volume * self._fade_ratio)

    def apply_audio_processing(self, mono=False, swap=False, balance=0.0, voice_boost=False,
                                eq_100=0.0, eq_300=0.0, eq_1000=0.0, eq_3000=0.0, eq_8000=0.0):
        if not self.instance: return

        filters = []
        for freq, gain in ((100, eq_100), (300, eq_300), (1000, eq_1000), (3000, eq_3000), (8000, eq_8000)):
            if not math.isclose(gain, 0.0, abs_tol=0.01):
                filters.append(f"equalizer=f={freq}:width_type=o:width=2:g={gain:.1f}")

        if voice_boost:
            filters.append("equalizer=f=500:width_type=o:width=2:g=3")
            filters.append("equalizer=f=2000:width_type=o:width=2:g=5")
            filters.append("equalizer=f=4000:width_type=o:width=2:g=3")

        if mono:
            # mpv has its own NATIVE filter also named "pan" (legacy MPlayer libaf,
            # incompatible coefficient syntax) that silently shadows ffmpeg's "pan" of
            # the same name — an unqualified "pan=..." resolves to the native one and
            # mpv rejects ffmpeg-style c0=.../c1=... options with a bare -12 COMMAND
            # error (confirmed live 2026-09-18, reproduced against a real ao='pulse'
            # instance; mpv --af=help lists both "pan" and "lavfi" separately). The
            # "lavfi=[...]" wrapper routes explicitly through libavfilter so ffmpeg's
            # pan syntax is the one actually used.
            filters.append("lavfi=[pan=mono|c0=0.5*c0+0.5*c1]")
        elif swap or balance != 0.0:
            l_mul = 1.0 if balance <= 0 else max(0.0, 1.0 - balance)
            r_mul = 1.0 if balance >= 0 else max(0.0, 1.0 + balance)

            if swap:
                filters.append(f"lavfi=[pan=stereo|c0={r_mul:.2f}*c1|c1={l_mul:.2f}*c0]")
            else:
                filters.append(f"lavfi=[pan=stereo|c0={l_mul:.2f}*c0|c1={r_mul:.2f}*c1]")

        try:
            send = (self.instance.command_async if self._output_watch is not None
                    else self.instance.command)
            send('af', 'clr', '')
            for f in filters:
                send('af', 'add', f)
        except Exception as e:
            print(f"af command error: {e}")

    @property
    def eof_reached(self):
        return self._eof

    def terminate(self):
        if self.instance:
            instance = self.instance
            self.instance = None
            self._silent = False                 # a new mpv starts on the real output
            instance.terminate()
            instance.wait_for_shutdown()

    def _chapter_seek_offset(self) -> float:
        """Seek-side offset for a chapter-boundary target. Embedded M4B uses
        _EMBEDDED_CHAPTER_SEEK_OFFSET (mpv overshoots ~0.09s on its own, so we seek
        slightly early to land on the boundary). CUE/VT keep the legacy
        _CHAPTER_BOUNDARY_EPSILON. Embedded M4B detected via _is_embedded_m4b flag."""
        if self._is_embedded_m4b:
            return _EMBEDDED_CHAPTER_SEEK_OFFSET
        return _CHAPTER_BOUNDARY_EPSILON

    def activate_chapter_index(self, idx: int) -> float | None:
        """Navigate to chapter `idx` by seeking to its boundary. Public entry point
        for chapter-list clicks across ALL book types (embedded M4B, CUE, VT), so the
        UI does not branch on private attributes. Uses the same canonical target form
        as previous_chapter/next_chapter — `nominal + self._chapter_seek_offset()` —
        where the offset is mode-aware (embedded: -0.09 to cancel mpv's overshoot;
        VT/CUE: +_CHAPTER_BOUNDARY_EPSILON). Routing through seek_async (rather than
        the native `self.chapter = idx`) sets _seek_target, so the UI's is_seeking
        guard clears on settle and the chapter slider/labels refresh. Returns the
        seek target, or None if idx is out of range."""
        chaps = self.chapter_list or []
        curr_time = self.time_pos or 0.0
        curr_idx = 0
        for i, chap in enumerate(chaps):
            if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                curr_idx = i
        logger.debug(
            f"activate_chapter_index: entry requested_idx={idx} current_idx={curr_idx}"
        )
        if not (0 <= idx < len(chaps)):
            return None
        target = chaps[idx].get('time', 0.0) + self._chapter_seek_offset()
        self.seek_async(target)
        return target

    # Logical Seek helpers
    def previous_chapter(self):
        if self._virtual_timeline is not None and self._chapter_list:
            curr_time = self._chapter_nav_pos()
            curr_chap = 0
            for i, chap in enumerate(self._chapter_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            logger.debug(f"previous_chapter: entry (VT) current_idx={curr_chap}")
            chap_start = self._chapter_list[curr_chap].get('time', 0)
            # In the FIRST chapter there is no "previous chapter" to step back to, so the
            # 2s restart-vs-previous threshold does not apply: Prev always rewinds to the
            # book start (0:00). Without this, sitting in the first 2s of chapter 0 made
            # Prev a no-op, leaving 0:01 awkward to clear to 0:00.
            if curr_chap == 0:
                logger.debug("previous_chapter: (VT) at chapter 0 -> target_idx=0 target=0.0")
                self.seek_async(0.0)
                return 0.0
            threshold = 2.0 * (self.speed or 1.0)
            if curr_time < chap_start + threshold:
                target = self._chapter_list[curr_chap - 1].get('time', 0) + _CHAPTER_BOUNDARY_EPSILON
                logger.debug(
                    f"previous_chapter: (VT) within {threshold}s of chapter start -> "
                    f"target_idx={curr_chap - 1} target={target}"
                )
                self.seek_async(target)
                return target
            else:
                logger.debug(
                    f"previous_chapter: (VT) restart current chapter -> "
                    f"target_idx={curr_chap} target={chap_start}"
                )
                self.seek_async(chap_start)
                return chap_start
        else:
            curr_time = self.time_pos or 0
            chap_list = self.chapter_list or []
            curr_chap = 0
            for i, chap in enumerate(chap_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            logger.debug(f"previous_chapter: entry current_idx={curr_chap}")
            chap_start = chap_list[curr_chap].get('time', 0) if chap_list and curr_chap < len(chap_list) else 0
            # First chapter: no previous chapter, so the 2s threshold doesn't apply —
            # Prev always rewinds to the book start (0:00). (See VT branch above.)
            if curr_chap == 0:
                logger.debug("previous_chapter: at chapter 0 -> target_idx=0 target=0.0")
                self.seek_async(0.0)
                return 0.0
            threshold = 2.0 * (self.speed or 1.0)
            if curr_time < chap_start + threshold:
                nominal = chap_list[curr_chap - 1].get('time', 0)
                target = nominal + self._chapter_seek_offset()
                logger.debug(
                    f"previous_chapter: within {threshold}s of chapter start -> "
                    f"target_idx={curr_chap - 1} target={target}"
                )
                self.seek_async(target)
                return target
            else:
                target = chap_start + self._chapter_seek_offset()
                logger.debug(
                    f"previous_chapter: restart current chapter -> "
                    f"target_idx={curr_chap} target={target}"
                )
                self.seek_async(target)
                return target

    def next_chapter(self):
        if self._eof:
            return
        if self._virtual_timeline is not None and self._chapter_list:
            curr_time = self._chapter_nav_pos()
            curr_chap = 0
            for i, chap in enumerate(self._chapter_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            logger.debug(f"next_chapter: entry (VT) current_idx={curr_chap}")
            if curr_chap >= len(self._chapter_list) - 1:
                logger.debug("next_chapter: (VT) already at last chapter -> no-op")
                return
            target = self._chapter_list[curr_chap + 1].get('time', 0) + _CHAPTER_BOUNDARY_EPSILON
            logger.debug(f"next_chapter: (VT) target_idx={curr_chap + 1} target={target}")
            self.seek_async(target)
            return target
        else:
            chap_list = self.chapter_list or []
            curr_time = self.time_pos or 0
            curr_chap = 0
            for i, chap in enumerate(chap_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            logger.debug(f"next_chapter: entry current_idx={curr_chap}")
            if not chap_list or curr_chap >= len(chap_list) - 1:
                logger.debug("next_chapter: no chapters or already at last chapter -> no-op")
                return
            next_chap = curr_chap + 1
            nominal = chap_list[next_chap].get('time', 0)
            target = nominal + self._chapter_seek_offset()
            logger.debug(f"next_chapter: target_idx={next_chap} target={target}")
            self.seek_async(target)
            return target

    def seek_within_chapter(self, fraction: float):
        """
        Seeks to a position within the current chapter.
        fraction is 0.0-1.0.
        """
        if not self.instance or not self.duration:
            return

        if self._virtual_timeline is not None and self._chapter_list:
            curr_time = self.time_pos or 0
            curr_chap = 0
            for i, chap in enumerate(self._chapter_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            tolerance_boundary = curr_chap > 0 and self._chapter_list[curr_chap].get('time', 0) > curr_time
            logger.debug(
                f"seek_within_chapter: (VT) walk pos={curr_time} tolerance={_CHAPTER_WALK_TOLERANCE} "
                f"-> chapter={curr_chap} tolerance_affected_outcome={tolerance_boundary}"
            )
            dur = self.duration
            start = self._chapter_list[curr_chap].get('time', 0)
            end = self._chapter_list[curr_chap + 1].get('time', dur) if curr_chap + 1 < len(self._chapter_list) else dur
            chap_dur = end - start
            if chap_dur > 0:
                new_pos = start + fraction * chap_dur
                self.seek_async(new_pos)
                return new_pos
        else:
            curr_time = self.time_pos or 0
            chap_list = self.chapter_list or []
            curr_chap = 0
            for i, chap in enumerate(chap_list):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_chap = i
            tolerance_boundary = curr_chap > 0 and chap_list[curr_chap].get('time', 0) > curr_time
            logger.debug(
                f"seek_within_chapter: walk pos={curr_time} tolerance={_CHAPTER_WALK_TOLERANCE} "
                f"-> chapter={curr_chap} tolerance_affected_outcome={tolerance_boundary}"
            )
            if chap_list and curr_chap < len(chap_list):
                dur = self.duration
                start = chap_list[curr_chap].get('time', 0)
                end = chap_list[curr_chap + 1].get('time', dur) if curr_chap + 1 < len(chap_list) else dur
                chap_dur = end - start
                if chap_dur > 0:
                    new_pos = start + fraction * chap_dur
                    self.seek_async(new_pos)
                    return new_pos

    def apply_smart_rewind(self, last_pause_ts: float, wait_min: int, rewind_sec: int) -> bool:
        """
        Calculates and applies smart rewind logic.
        Rewinds based on how long the user was away, clamped to the start of the
        chapter playback was paused in — smart rewind never crosses back into a
        previous chapter.
        Returns True if a rewind seek was issued, False otherwise.
        """
        if not self.instance or not last_pause_ts or wait_min <= 0 or rewind_sec <= 0:
            return False

        away_duration = time.time() - last_pause_ts
        if away_duration >= (wait_min * 60):
            speed = self.speed or 1.0
            rewind_amt = rewind_sec * speed
            curr_time = self.time_pos or 0

            # Respect chapter boundaries. Per CLAUDE.md's "DO NOT use self.player.chapter"
            # rule, the current chapter must be derived by walking chapter_list against
            # time_pos with _CHAPTER_WALK_TOLERANCE — self.chapter (mpv's native property,
            # or the VT getter with no tolerance) is not reliable here, same as everywhere
            # else in the app that needs "which chapter is this position in".
            start_limit = 0
            chaps = self.chapter_list or []
            curr_idx = 0
            for i, chap in enumerate(chaps):
                if chap.get('time', 0) <= curr_time + _CHAPTER_WALK_TOLERANCE:
                    curr_idx = i
            if chaps and curr_idx < len(chaps):
                start_limit = chaps[curr_idx].get('time', 0)

            new_pos = max(start_limit, curr_time - rewind_amt)
            self.seek_async(new_pos)
            # is_seeking is set True inside seek_async already
            return True
        return False

    def save_seek_position(self, old_pos: float, new_pos: float, duration_limit: int,
                            threshold: float = 0.0) -> bool:
        """
        Tracks the position to undo back to, and reports whether the undo
        affordance should be shown for this seek.

        The anchor (`_undo_pos`) is captured on every call within a coalescing
        spree, REGARDLESS of whether this individual seek clears `threshold` —
        only the decision to show the overlay is gated on distance. This is
        what lets a spree of small seeks (e.g. repeatedly hitting Next through
        several short chapters) that individually never cross `threshold`
        still register a single undo point at the spree's true start, once
        their CUMULATIVE distance from that start does. Without this, a caller
        gating its own call to this method on the single seek's displacement
        (the pre-2026-09-16 shape) could skip capturing the anchor on every
        press of a short-chapter spree, so the anchor a later, qualifying
        press captured was some mid-spree position, not the position before
        the spree began — undo then landed on the wrong chapter. See
        CLAUDE.md's "Undo must anchor to a seek spree's start" rule for the
        live repro (this is unrelated to smart rewind — a separate feature
        fixed in the same session).

        Returns True if the undo affordance should be shown/refreshed for
        `new_pos`.
        """
        if duration_limit == 0: return False
        now = time.time()
        anchor_is_live = self._undo_pos is not None and (now - self._last_undo_click_time <= duration_limit)
        if not anchor_is_live:
            # Spree just starting (or the prior one expired) — this seek's own
            # start position becomes the new anchor, captured unconditionally.
            self._undo_pos = old_pos
            if self._left_place is not None and self._left_place[0] != old_pos:
                self._left_place = None
        self._last_undo_click_time = now
        return abs(new_pos - self._undo_pos) > threshold

    def undo_seek(self):
        """Seeks back to the last saved undo position. True if the book stands there without a
        seek, which would be refused: it can't be read there, or it is a finished book's end."""
        pos, left, end = self._undo_pos, self._left_place, self._left_end
        self.forget_undo()
        if not self.instance or pos is None:
            return False
        if (left is not None and left[0] == pos and not self._seeks_held
                and not self._reaches(pos)):
            self.hold_place(*left)
            return True
        if end is not None and end == pos and not self._seeks_held:
            self._eof = True                     # first: mpv's samples no longer count
            self._stand(pos)
            return True
        self.seek_async(pos)
        self.forget_undo()                       # what this seek left is nothing to undo
        return False

    def forget_undo(self):
        """Undo was used, or its book is gone."""
        self._undo_pos = None
        self.forget_left_place()

    def forget_left_place(self):
        """Undo is no longer offered."""
        self._left_place = self._left_end = None
