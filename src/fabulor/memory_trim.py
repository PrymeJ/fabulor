"""Gives freed memory back to the system a few seconds after a change of book, or after covers
were dropped (ui/cover_memory.py).

mpv frees what it read of the last book, but the C library keeps that memory for later, mostly in
pools the next book doesn't use: about 250 MB more with every book (measured 2027-01-01,
review/Report_270101_memory_use.md). `malloc_trim` returns it. It exists in glibc only: on
Windows, macOS and musl this does nothing.
"""
import ctypes
import logging
import time

from PySide6.QtCore import QAbstractAnimation, QObject, QTimer

logger = logging.getLogger(__name__)

WAIT_MS = 3000          # after the book is in: its flow, its notches and its cover are done by then
RECHECK_MS = 500


def find_malloc_trim():
    """glibc's malloc_trim, or None where there is none."""
    try:
        trim = ctypes.CDLL(None).malloc_trim
    except (OSError, AttributeError, TypeError):        # TypeError: CDLL(None) on Windows
        return None
    trim.argtypes, trim.restype = [ctypes.c_size_t], ctypes.c_int
    return trim


def in_motion(mw) -> bool:
    """Something slides or fades in the window, or may at any moment: an open panel (they have
    fades of their own), a change of book. The 4 s pulse of a running Sleep timer or Sprint
    doesn't count: it has no end, so nothing would ever be returned while one runs.
    A new slide or fade of the window goes in this list."""
    return mw.panel_manager.is_any_panel_visible() or _moving(mw)


def _moving(mw) -> bool:
    if mw._switch.is_active or mw.library_panel._ui_busy():
        return True
    own = [mw.progress_slider._reveal_anim, mw.chapter_progress_slider._reveal_anim,
           mw.undo_anim, mw._banner_anim, mw.vol_fade_anim, mw.preview_anim, mw.blur_animation,
           mw.chapter_list_widget._anim, mw._carousel_slide_anim, getattr(mw, "_pct_label_anim", None)]
    return any(a is not None and a.state() == QAbstractAnimation.State.Running for a in own)


def only_library_open(mw) -> bool:
    """in_motion is True for any open panel. Covers are dropped while the Library is open, and it can
    stay open for long, so for them an open Library in which nothing moves is fine too."""
    pm = mw.panel_manager
    return (pm.active_full_panel() == "library" and not pm.sidebar_expanded
            and mw.library_panel.at_rest() and not _moving(mw))


class MemoryTrim(QObject):
    def __init__(self, in_motion, parent=None, only_library_open=lambda: False):
        super().__init__(parent)
        self._in_motion = in_motion
        self._only_library_open = only_library_open
        self._covers_dropped = False
        self._trim = find_malloc_trim()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._try)

    def after_book_change(self):
        """A book is in. Another one before the time is up starts the wait again."""
        if self._trim is not None:
            self._timer.start(WAIT_MS)

    def after_covers_dropped(self):
        """More may follow for a minute (the idle preload), so the wait isn't started again."""
        self._covers_dropped = True
        if self._trim is not None and not self._timer.isActive():
            self._timer.start(WAIT_MS)

    def stop(self):
        self._timer.stop()

    def _try(self):
        # On the main thread on purpose: nothing can start to move while it runs.
        if self._in_motion() and not (self._covers_dropped and self._only_library_open()):
            self._timer.start(RECHECK_MS)
            return
        self._covers_dropped = False
        started = time.perf_counter()
        self._trim(0)
        logger.debug(f"[MEMORY-TRIM] took {(time.perf_counter() - started) * 1000:.1f} ms")
