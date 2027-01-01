"""The covers held in memory, and their limit.

Two kinds are kept: the full pictures (up to 320x480, about 0.57 MB each) and the copies shrunk to
a Library view's cell. They were never dropped, which at 5,000 books is several GB
(review/Report_270101_cover_memory.md). Now both share one limit, an eighth of the computer's
memory. **While everything fits, nothing is dropped and every lookup answers as it did before.**

Once the limit has been reached, the covers not used for longest go first, in this order: full
pictures, copies for other views, copies for the current view. Never one that is on screen, and
never one a Stats list holds: Stats asks for its covers only when its list is rebuilt, so one
dropped from under it would stay a placeholder. From then on a shrunk copy also counts as loaded:
the Library draws nothing else, and Stats and Tags draw 47 px.

Main thread only, like the two caches before it. No disk, no database, no Qt widgets here.
"""
import ctypes
import logging
import os
from collections import OrderedDict
from collections.abc import MutableMapping

logger = logging.getLogger(__name__)

SHARE = 8                       # one part in this many of the computer's memory
ASSUMED_MEMORY = 8 * 2**30      # where the system won't say
SMALLEST_LIMIT = 50 * 2**20     # a few screens of covers
DROP_TO = 0.98                  # go a little under, so that not every new cover has to look for room


def total_memory() -> int:
    """The computer's memory in bytes, or ASSUMED_MEMORY where it can't be read."""
    try:
        if os.name == "nt":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (n, ctypes.c_ulonglong) for n in ("total", "free", "page_total", "page_free",
                                                      "virtual_total", "virtual_free", "extended")]
            status = Status(length=ctypes.sizeof(Status))
            size = status.total if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else 0
        else:
            size = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        size = 0
    return size if size > 0 else ASSUMED_MEMORY


def _bytes(pixmap) -> int:
    return pixmap.width() * pixmap.height() * 4


class _Covers(MutableMapping):
    """A dict of pixmaps, least recently used first, that reports its size to the shared limit."""

    def __init__(self, memory):
        self._memory = memory
        self._kept: OrderedDict = OrderedDict()
        self.bytes = 0

    def __getitem__(self, key):
        pixmap = self._kept[key]
        self._kept.move_to_end(key)
        return pixmap

    def __setitem__(self, key, pixmap):
        self._forget(key)
        self._kept[key] = pixmap
        self.bytes += _bytes(pixmap)
        self._memory._make_room(key)

    def __delitem__(self, key):
        if key not in self._kept:
            raise KeyError(key)
        self._forget(key)

    def _forget(self, key):
        pixmap = self._kept.pop(key, None)
        if pixmap is not None:
            self.bytes -= _bytes(pixmap)

    def __contains__(self, key):                # asking isn't using
        return key in self._kept

    def __iter__(self):                         # a copy: reading a value moves it to the end
        return iter(list(self._kept))

    def __len__(self):
        return len(self._kept)

    def clear(self):
        self._kept.clear()
        self.bytes = 0


class CoverMemory:
    def __init__(self, limit: int | None = None):
        self.limit = limit or total_memory() // SHARE
        self.full = _Covers(self)               # {book_id: QPixmap}
        self.scaled = _Covers(self)             # {(book_id, width, height): QPixmap}
        self.reached = False                    # the limit has been reached once: see the module's text
        self.cell = lambda: None                # (width, height) of the Library's current view, or None
        self.in_use = []                        # callables: ids of books whose covers must stay
        self.on_dropped = lambda: None
        self._sizes: set = set()                # every (width, height) seen among the shrunk copies

    def set_limit(self, megabytes: int | None) -> None:
        """A limit from the settings file, or None for the automatic one."""
        self.limit = max(SMALLEST_LIMIT, megabytes * 2**20) if megabytes else total_memory() // SHARE
        logger.info(f"[COVER-MEMORY] limit {self.limit / 2**20:.0f} MB ({'set' if megabytes else 'automatic'})")

    def new_scaled(self) -> _Covers:
        """An empty cache of shrunk copies, for a new delegate."""
        self.scaled = _Covers(self)
        self._sizes = set()
        return self.scaled

    # ── Looking covers up ────────────────────────────────────────────────────

    def for_library(self, book_id):
        """What the Library can draw for this book in its current view, or None."""
        pixmap = self.full.get(book_id)
        if pixmap is None and self.reached:
            cell = self.cell()
            if cell is not None:
                pixmap = self.scaled.get((book_id, *cell))
        return pixmap

    def any_size(self, book_id):
        """A picture of this book for a small thumbnail (Stats, Tags), or None."""
        pixmap = self.full.get(book_id)
        if pixmap is None and self.reached:
            for size in self._sizes:
                pixmap = self.scaled.get((book_id, *size))
                if pixmap is not None:
                    break
        return pixmap

    # ── The limit ────────────────────────────────────────────────────────────

    @property
    def bytes(self) -> int:
        return self.full.bytes + self.scaled.bytes

    def room_for(self, count: int) -> int:
        """How many of ``count`` books the idle preload may load: all of them if that fits. Once the
        limit has been reached, a fifth is left for what else is held (other views, Stats)."""
        cell = self.cell()
        each = cell[0] * cell[1] * 4 * 1.1 if cell else 320 * 480 * 4
        if not self.reached and count * each <= self.limit:
            return count
        return min(count, int(self.limit * 0.8 / each))

    def _make_room(self, new) -> None:
        if isinstance(new, tuple):
            self._sizes.add(new[1:])
        if self.bytes <= self.limit:
            return
        if not self.reached:
            self.reached = True
            logger.info(f"[COVER-MEMORY] limit of {self.limit / 2**20:.0f} MB reached with "
                        f"{len(self.full)} covers and {len(self.scaled)} shrunk copies")
        keep = {book_id for ids in self.in_use for book_id in ids()}
        cell, goal, before = self.cell(), self.limit * DROP_TO, self.bytes
        for covers, may_go in ((self.full, lambda k: k not in keep),
                               (self.scaled, lambda k: k[1:] != cell and k[0] not in keep),
                               (self.scaled, lambda k: k[0] not in keep)):
            for key in covers:
                if self.bytes <= goal:
                    break
                if key != new and may_go(key):
                    del covers[key]
        if self.bytes < before:
            self.on_dropped()


COVERS = CoverMemory()
